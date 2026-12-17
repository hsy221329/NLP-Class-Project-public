"""Choose the table's model once. Role calls are the only metered operations."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import re
import sqlite3

from . import openlux, provider
from .common import LIBRARY, Invalid, compact, digest, read_json, save_json

DIRECT = {provider.MODEL:"DeepSeek Flash",provider.PRO:"DeepSeek V4 Pro"}
INDEX = {**openlux.MODELS,**DIRECT}
DIRECT_FORMAT = "deepseek-direct/1"


def route(model):
    if not isinstance(model,str) or model not in INDEX:
        raise Invalid("请选择列表里的模型。")
    return "deepseek" if model in DIRECT else "openlux"


def description(model):
    return dict(id=model,label=INDEX[model],provider="DeepSeek" if model in DIRECT else "OpenLux")


class PersonalLedger(provider.Ledger):
    def available(self):
        if not provider.key_present():
            return "未提供个人 DeepSeek 密钥。可在本机用 --ask-key deepseek 启动。"
        summary=self.summary()
        if summary["pending"]:
            return provider.HALT
        if summary["upper_cny"]>=summary["cap_cny"]:
            return "本地估算额度已到。"
        return ""


class DirectRoles:
    """Fixed DeepSeek model including multi-page synthesis and ballots."""
    def __init__(self,home,model,ledger,*,transport=None):
        self.model=model
        self.directory=Path(home)
        self.ledger=ledger
        self.transport=transport

    def ask(self,label,system,packet,*,maximum=640,temperature=.5,thinking=False):
        match=re.fullmatch(r"play/([a-f0-9]{28})/[0-9]+-[0-9a-f]+/(plan|ballot)/[12]",label)
        if not match or not packet.get("you") or thinking or self.model not in DIRECT:
            raise Invalid("只开放所选模型的游戏发言和投票。")
        game=self.directory/"games"/match[1]
        state=read_json(game/"state.json")
        if state.get("transport")!="deepseek" or state.get("table_model")!=self.model:
            raise Invalid("本次模型与开局选择不符。")
        if re.search(r"sk-[a-zA-Z0-9_-]{24,}",compact(packet)):
            raise Invalid("发言中可能含密钥，未派发。")
        if reason:=self.ledger.available():
            raise Invalid(reason)
        gateway=provider.Gateway(self.ledger,self.transport or provider._chat,planner=self.model)
        raw,meta=gateway.ask(label,system,packet,maximum=maximum,temperature=temperature)
        rid=meta["id"]
        source=self.ledger.directory/"requests"/rid
        dest=self.directory/"requests"/rid
        original=read_json(source/"input.json")
        reply=read_json(source/"output.json")
        if digest(original)!=meta["request_sha"] or digest(reply)!=meta["response_sha"]:
            raise Invalid("DeepSeek 用量与原始回执不符。")
        with closing(sqlite3.connect(self.ledger.path.as_uri()+"?mode=ro",uri=True)) as db:
            created,=db.execute("SELECT created FROM calls WHERE id=? AND status='settled'",(rid,)).fetchone()
        meta.update(transport=DIRECT_FORMAT,created=created)
        summary={k:meta[k] for k in ("id","label","model","transport","request_sha","created")}
        save_json(dest/"input.json",original,create=True)
        save_json(dest/"output.json",reply,create=True)
        save_json(dest/"dispatch.json",summary,create=True)
        save_json(dest/"receipt.json",meta,create=True)
        save_json(game/"relay"/(rid+".json"),summary,create=True)
        return raw,meta


class ModelMenu:
    transport="menu"

    def __init__(self,home):
        self.home=Path(home)
        self.deepseek=PersonalLedger(LIBRARY/"runtime"/provider.ROUND)
        self.lux=openlux.OpenLuxRoles(home,openlux.MODEL)

    def options(self):
        notices=dict(openlux=self.lux.availability(),deepseek=self.deepseek.available())
        return [dict(description(model),notice=notices[route(model)]) for model in INDEX]

    def select(self,model):
        if route(model)=="deepseek":
            return DirectRoles(self.home,model,self.deepseek)
        return openlux.OpenLuxRoles(self.home,model)
