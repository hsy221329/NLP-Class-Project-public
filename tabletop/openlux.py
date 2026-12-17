"""Project-bound OpenLux transports. No global API configuration or model fallback."""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import re
import secrets
import time

from .common import RUNTIME, Invalid, compact, digest, read_json, save_json, unique_keys

MODEL = "claude-sonnet-5-5"
FORMAT = "openlux-messages/1"
ROUND = RUNTIME / "openlux" / "local"
CLAUDE = {
    MODEL:"Claude Sonnet 5.5",
    "claude-opus-5-5":"Claude Opus 5.5",
    "claude-haiku-5-5":"Claude Haiku 5.5",
    "claude-sonnet-4-6":"Claude Sonnet 4.6",
    "claude-opus-4-6":"Claude Opus 4.6",
}
GPT = {
    "gpt-5.5":"GPT-5.5", "gpt-5.4-mini":"GPT-5.4 mini", "gpt-5.4":"GPT-5.4",
    "gpt-6.1-sol":"GPT-6.1 Sol","gpt-6.3-astra":"GPT-6.3 Astra",
}
MODELS = {**CLAUDE,**GPT}
ENDPOINT = "api.openlux.ai"
STOP = "OpenLux 有请求缺少用量回执，已暂停派发。请核对本轮用量后再继续。"


def credential():
    key=os.environ.get("OPENLUX_API_KEY","").strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise Invalid("未提供个人 OpenLux 密钥。可在本机用 --ask-key openlux 启动。")
    return key


def body(system, packet, maximum, model=MODEL):
    # The Messages endpoint counts internal generation in its output limit.
    # A short ballot also needs headroom. Top-level system is never sent as a player message.
    limit=max(1800,min(maximum,2600))
    messages=[dict(role="user",content=compact(packet))]
    if model in GPT:
        return dict(model=model,max_output_tokens=limit,store=False,reasoning={"effort":"low"},
                    instructions=system,input=messages)
    if model not in CLAUDE:
        raise Invalid("模型未开放。")
    return dict(model=model,max_tokens=limit,output_config={"effort":"low"},
                system=system,messages=messages)


def exchange(request):
    key = credential()
    wire = compact(request)
    if key in wire or re.search(r"sk-[a-zA-Z0-9_-]{24,}",wire):
        raise Invalid("发言中可能含密钥，已取消发送。")
    conn = http.client.HTTPSConnection(ENDPOINT, timeout=100)
    try:
        gpt=request["model"] in GPT
        auth={"Authorization":"Bearer "+key} if gpt else {"x-api-key":key,"anthropic-version":"2023-06-01"}
        start=time.monotonic()
        conn.request("POST","/v1/responses" if gpt else "/v1/messages",wire.encode("utf-8"),
                     {**auth,"Content-Type":"application/json"})
        sent=time.monotonic()
        reply = conn.getresponse()
        headers=time.monotonic()
        if reply.status != 200:
            # Never persist or echo gateway error bodies or authorization headers.
            raise Invalid(f"OpenLux 返回 HTTP {reply.status}。已暂停派发，请核查请求。")
        data = reply.read(2_000_001)
        received=time.monotonic()
        if len(data)>2_000_000 or key.encode() in data:
            raise Invalid("OpenLux 返回异常，已暂停。")
        raw=json.loads(data.decode("utf-8"),object_pairs_hook=unique_keys)
        # Local phase durations only. Response headers do not identify
        # the start of generation, especially for a buffered proxy.
        if isinstance(raw,dict):
            raw["_local_ms"]=dict(send=round((sent-start)*1000),wait=round((headers-sent)*1000),
                                  read=round((received-headers)*1000))
        return raw
    finally:
        conn.close()


def collect(data, model=MODEL):
    returned=data.get("model","")
    if not re.fullmatch(re.escape(model)+r"(?:-\d{4}-?\d{2}-?\d{2})?",returned):
        raise Invalid("返回的模型标识与所选模型不同，已暂停。")
    usage = {k:data["usage"][k] for k in ("input_tokens","output_tokens",
             "cache_creation_input_tokens","cache_read_input_tokens") if k in data["usage"]}
    if (not {"input_tokens","output_tokens"}<=usage.keys() or
            any(type(x) is not int or x<0 for x in usage.values())):
        raise Invalid(STOP)
    if model in GPT:
        text="".join(b["text"] for item in data["output"] if item.get("type")=="message"
                     for b in item["content"] if b.get("type")=="output_text")
        stop=data.get("status")
        allowed=("completed","incomplete","failed","cancelled")
    else:
        text="".join(b["text"] for b in data["content"] if b.get("type")=="text")
        stop=data.get("stop_reason")
        allowed=("end_turn","max_tokens","stop_sequence","refusal","pause_turn")
    if stop not in allowed:
        raise Invalid("OpenLux 没有返回完整的状态。")
    return dict(model=model,returned_model=returned,transport=FORMAT,content=text,usage=usage,
                codec=CODEC,
                finish="stop" if stop in ("end_turn","completed") else stop,stop_reason=stop)


CODEC="json-newlines/1"


def unpack(text,codec=None):
    # Preserve original text on disk. Strip only one complete Markdown fence.
    wrapped = re.fullmatch(r"\s*\x60{3}(?:json)?\s*(\{.*\})\s*\x60{3}\s*",text,re.S|re.I)
    raw=wrapped[1] if wrapped else text
    if codec is None:
        return raw
    if codec!=CODEC:
        raise Invalid("无法复原此模型回复格式。")
    # Never guess missing quotes, choose between objects, or change a string's
    # content. A bare LF or tab is recoverable if the whole object parses uniquely.
    try:
        value=json.loads(raw,object_pairs_hook=unique_keys,strict=False)
        if isinstance(value,dict) and not re.search(r"[\x00-\x08\x0b-\x1f]",raw):
            return compact(value)
    except (ValueError,RecursionError):
        pass
    return raw


def _reviewed_timeout(book,rid):
    """An operator can leave one identified timeout open while resuming other play.

    A review is a local decision for this dispatch, never a payment receipt.
    A new or changed dispatch still blocks. No browser action writes reviews.
    """
    if not re.fullmatch(r"[a-f0-9]{24}",rid):
        return False
    try:
        start=read_json(book/(rid+".start"))
        record=read_json(book.parent/"pending-review"/(rid+".json"))
        return (isinstance(start,dict) and isinstance(record,dict)
                and start.get("id")==rid and start.get("transport")==FORMAT
                and record.get("dispatch_sha")==digest(start)
                and record.get("decision")=="resume-other-requests"
                and record.get("billing")=="unknown" and record.get("error")=="TimeoutError"
                and record.get("id")==rid and record.get("round")==book.parent.name
                and bool(record.get("continuation")))
    except (OSError, ValueError):
        return False


class OpenLuxRoles:
    transport = "openlux"
    def __init__(self, home, model):
        if model not in MODELS:
            raise Invalid("模型未开放。")
        self.model=model
        self.directory = Path(home)
        self.book = ROUND / "dispatches"
        self.book.mkdir(parents=True, exist_ok=True)

    def availability(self):
        try:
            credential()
        except Invalid as exc:
            return str(exc)
        starts = set(p.stem for p in self.book.glob("*.start"))
        done = set(p.stem for p in self.book.glob("*.usage"))
        if done-starts or any(not _reviewed_timeout(self.book,rid) for rid in starts-done):
            return STOP
        return ""

    def ask(self,label,system,packet,*,maximum=640,temperature=.5,thinking=False):
        from .store import acquire
        match = re.fullmatch(r"play/([a-f0-9]{28})/[0-9]+-[0-9a-f]+/(plan|ballot)/[12]",label)
        if not match or not packet.get("you") or thinking:
            raise Invalid("此通道只接收游戏席位发言和独立投票。")
        request = body(system,packet,maximum,self.model)
        if re.search(r"sk-[a-zA-Z0-9_-]{24,}",compact(request)):
            raise Invalid("发言中可能含密钥，未派发。")
        game = self.directory / "games" / match[1]
        state=read_json(game/"state.json")
        if state.get("transport")!=self.transport or state.get("table_model",MODEL)!=self.model:
            raise Invalid("对局通道不相符。")
        with acquire(self.book):
            reason = self.availability()
            if reason:
                raise Invalid(reason)
            rid=secrets.token_hex(12)
            folder=self.directory/"requests"/rid
            base=dict(id=rid,label=label,model=self.model,transport=FORMAT,
                      request_sha=digest(request),created=time.time())
            save_json(folder/"input.json",request,create=True)
            save_json(folder/"dispatch.json",base,create=True)
            save_json(game/"relay"/(rid+".json"),base,create=True)
            save_json(self.book/(rid+".start"),base,create=True)
            start=time.monotonic()
            try:
                raw=exchange(request)
                result=collect(raw,self.model)
                meta=dict(base,response_sha=digest(result),usage=result["usage"],
                          finish=result["finish"],ms=round((time.monotonic()-start)*1000))
                if "_local_ms" in raw:
                    meta["network_ms"]=raw["_local_ms"]
                save_json(folder/"output.json",result,create=True)
                save_json(folder/"receipt.json",meta,create=True)
                save_json(self.book/(rid+".usage"),meta,create=True)
            except Exception as exc:
                save_json(folder/"failure.json",dict(error=type(exc).__name__),create=True)
                if isinstance(exc,Invalid):
                    raise
                raise Invalid(STOP) from None
            return unpack(result["content"],result.get("codec")),meta
