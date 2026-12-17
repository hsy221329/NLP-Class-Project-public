"""One metered DeepSeek endpoint. Costs are in 1e-8 CNY, peak rates, whole tokens.

No SDK retries. SQLite fences other processes and survives restarts. We serialize requests
so a missing receipt always stops the next dispatch, including in another playtest.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import urllib.request

from .common import LIBRARY, Invalid, compact, digest, read_json, save_json

MODEL = "deepseek-flash"
PRO = "deepseek-v4-pro"
ENDPOINT = "https://api.deepseek.com/chat/completions"
ROUND = "personal-deepseek"
UNIT = 100_000_000
RATE = (4, 200, 800)  # per million: CNY 0.04, 2, 8
RATES = {MODEL: RATE, PRO: (30, 900, 2700)}
LOCK = threading.RLock()
HALT = "有一笔调用未能确认结算，已暂停新请求。请保留现场并核对账本。"


class BillingStop(Invalid):
    pass


def key_present():
    return bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())


def fees(usage: dict, model=MODEL):
    pin = usage["prompt_tokens"]
    pout = usage["completion_tokens"]
    hit = usage.get("prompt_cache_hit_tokens", 0)
    miss = usage.get("prompt_cache_miss_tokens", pin - hit)
    if (not all(type(i) is int and i >= 0 for i in (pin, pout, hit, miss))
            or pin < 1 or hit + miss != pin or usage.get("total_tokens", pin + pout) != pin + pout):
        raise ValueError("invalid provider usage")
    rates=RATES[model]
    return hit * rates[0] + miss * rates[1] + pout * rates[2]


def reserve_units(messages, maximum, model=MODEL):
    # Conservative upper bound: one token per UTF-8 byte plus envelope space per message.
    rates=RATES[model]
    return (len(compact(messages).encode()) + 512 + 128 * len(messages)) * rates[1] + maximum * rates[2]


class Ledger:
    def __init__(self, directory: Path, cap=30 * UNIT):
        self.directory = Path(directory)
        self.path = self.directory / "ledger.sqlite3"
        self.cap = cap
        self.directory.mkdir(exist_ok=True, parents=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS calls(
                id TEXT PRIMARY KEY, label TEXT, created REAL, status TEXT,
                reserved INTEGER, cost INTEGER, input INTEGER, output INTEGER, hit INTEGER,
                elapsed INTEGER, request_sha TEXT)""")
            boundary = compact([ROUND, MODEL, RATE, cap])
            db.execute("INSERT OR IGNORE INTO settings VALUES('plan',?)", (boundary,))
            if db.execute("SELECT v FROM settings WHERE k='plan'").fetchone()[0] != boundary:
                raise BillingStop("计费配置与原账本不一致。")
            # Keep the original cap and all earlier rows. Pin the second tariff separately.
            db.execute("INSERT OR IGNORE INTO settings VALUES('additional_rate',?)",(compact([PRO,RATES[PRO]]),))
            if db.execute("SELECT v FROM settings WHERE k='additional_rate'").fetchone()[0]!=compact([PRO,RATES[PRO]]):
                raise BillingStop("额外费率与原账本不一致。")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=8)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _state(db):
        return db.execute("""SELECT count(*),coalesce(sum(cost),0),
           count(*) FILTER (WHERE status != 'settled') FROM calls""").fetchone()

    def summary(self):
        with self.connect() as db:
            count, spent, pending = self._state(db)
        return dict(calls=count, upper_cny=spent/UNIT, cap_cny=self.cap/UNIT, pending=pending)

    def reserve(self, rid, label, units, sha):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            _, spent, pending = self._state(db)
            if pending:
                raise BillingStop(HALT)
            if units <= 0 or spent + units > self.cap:
                raise BillingStop("本轮剩余额度不足以预留本次请求，已停发。")
            db.execute("INSERT INTO calls(id,label,created,status,reserved,request_sha) VALUES(?,?,?,?,?,?)",
                       (rid, label, time.time(), 'pending', units, sha))

    def fail(self, rid, kind):
        with self.connect() as db:
            db.execute("UPDATE calls SET status=? WHERE id=? AND status='pending'", (kind, rid))

    def settle(self, rid, usage, elapsed, model=MODEL):
        cost = fees(usage,model)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status,reserved FROM calls WHERE id=?", (rid,)).fetchone()
            if not row or row[0] != 'pending' or cost > row[1]:
                raise ValueError("ledger_settlement_error")
            db.execute("""UPDATE calls SET status='settled',cost=?,input=?,output=?,hit=?,elapsed=?
                          WHERE id=?""", (cost, usage["prompt_tokens"], usage["completion_tokens"],
                                          usage.get("prompt_cache_hit_tokens", 0), elapsed, rid))
        return cost


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _chat(payload):
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    req = urllib.request.Request(ENDPOINT, compact(payload).encode(),
              {"Content-Type": "application/json", "Authorization": "Bearer " + key}, method="POST")
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open(req, timeout=90) as response:
        return json.load(response)


class Gateway:
    def __init__(self, ledger=None, transport=None, *, planner=MODEL, deliberate=False):
        if planner not in RATES:
            raise ValueError("尚未核定模型计费")
        self.planner=planner
        self.deliberate=deliberate
        if ledger is None:
            ledger = Ledger(LIBRARY/"runtime"/ROUND)
        self.ledger = ledger
        self.transport = transport or _chat

    def ask(self, label, system, packet, *, maximum=640, temperature=0.5):
        """Return first content verbatim plus a public-safe receipt for the experimenter."""
        if self.transport is _chat and not key_present():
            raise Invalid("本机没有设置 DEEPSEEK_API_KEY，仍可离线体验。")
        if not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,120}", label) or not (1 <= maximum <= 4096):
            raise ValueError("invalid dispatch metadata")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": compact(packet)}]
        is_plan=bool(re.search(r"/(?:plan|ballot)/[12]$",label))
        model=self.planner if is_plan else MODEL
        body = dict(model=model, messages=messages, thinking={"type": "disabled"},
                    response_format={"type": "json_object"}, stream=False,
                    temperature=temperature, max_tokens=maximum)
        if is_plan and self.deliberate:
            body["thinking"]={"type":"enabled"}
            body["reasoning_effort"]="low"
            body.pop("temperature")
            maximum=body["max_tokens"]=max(maximum,2600)
        units = reserve_units(messages, maximum,model)
        rid = secrets.token_hex(12)
        path = self.ledger.directory/"requests"/rid
        with LOCK:
            self.ledger.reserve(rid, label, units, digest(body))
            kind = "pending"
            start = time.perf_counter()
            try:
                save_json(path/"input.json", body, create=True)
                kind = "billing_unknown"
                response = self.transport(body)
                ms = round((time.perf_counter() - start) * 1000)
                # No headers, keys or internal reasoning. Preserve unparsed content and finish reasons.
                for choice in response.get("choices", []):
                    choice.get("message", {}).pop("reasoning_content", None)
                save_json(path/"output.json", response, create=True)
                kind = "ledger_settlement_error"
                if response.get("model",model)!=model:
                    raise ValueError("unexpected provider tariff")
                cost = self.ledger.settle(rid, response["usage"], ms,model)
            except Exception:
                self.ledger.fail(rid, kind if kind != "pending" else "local_write_error")
                raise BillingStop(HALT) from None
        first = (response.get("choices") or [{}])[0]
        text = first.get("message", {}).get("content")
        receipt = dict(id=rid, label=label, ms=ms, upper_cny=cost/UNIT, model=response.get("model"),
                       usage=response["usage"], finish=first.get("finish_reason"), request_sha=digest(body),
                       response_sha=digest(response))
        return text if isinstance(text, str) else "", receipt
