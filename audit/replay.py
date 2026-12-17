"""Offline replay from a verified prefix. No gateway with network access is constructed."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from tabletop.agent import CURRENT, NATIVE, invitations, runtime
from tabletop.agent.discussion import HOSTED, STAGED, synthesis
from tabletop.agent.policy import config
from tabletop.agent.turn import produce, vote
from tabletop.common import compact, digest, unique_keys
from tabletop.provider import MODEL, PRO
from tabletop.publication import ORIGINAL_REPLAY
from tabletop.relay import FORMAT, envelope
from tabletop import openlux
from tabletop.models import DIRECT_FORMAT
from tabletop.view import project
from .history import History, Moment, require


@dataclass(frozen=True)
class Attempt:
    meta: dict
    packet: dict
    raw: str
    integrity: str

    @property
    def action(self):
        try:
            data = json.loads(self.raw, object_pairs_hook=unique_keys)
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    @property
    def phase(self):
        return self.meta["label"].split("/")[-2]

    @property
    def sources(self):
        return {r["id"]: r for k in ("materials", "history") for r in self.packet.get(k, ())}


def read_attempt(history, event, meta):
    """Bind receipt to game + event + original request, irrespective of acceptance."""
    rid = meta["id"]
    require(bool(re.fullmatch(r"[0-9a-f]{24}", rid)), "调用编号无效")
    prefix = f"play/{history.game_id}/{event.name}/"
    require(meta["label"].startswith(prefix) and re.fullmatch(
        r"(?:plan|ballot|voice|short/plan)/[12]", meta["label"][len(prefix):]), "请求属于另一局或另一次操作")
    if history.calls is not None:
        entry = history.calls.get(rid)
        require(entry and all(entry[k] == meta[k] for k in ("request_sha", "label", "model"))
                and entry["status"] in ("settled", "local", "metered"), "调用与回传清单不符")
        if meta.get("transport")==openlux.FORMAT:
            require(entry["status"]=="metered" and entry.get("upper_cny") is None
                    and all(entry.get(k)==meta[k] for k in ("response_sha","finish","transport","usage")),
                    "OpenLux 用量记录与回传清单不符")
        if meta.get("transport")==FORMAT:
            require(entry["status"]=="local" and entry.get("upper_cny")==0
                    and all(entry.get(k)==meta[k] for k in ("response_sha","finish","transport")),
                    "本机接席回执与回传清单不符")
    folder = history.requests / rid
    request = history.read(folder / "input.json")
    require(digest(request) == meta["request_sha"] and request["model"] == meta["model"], "输入摘要不符")
    remote=meta.get("transport")==openlux.FORMAT
    require(remote==(history.state.get("transport")=="openlux"), "调用渠道与本局不符")
    direct=meta.get("transport")==DIRECT_FORMAT
    require(direct==(history.state.get("transport")=="deepseek"),"直连渠道与本局不符")
    if remote or direct:
        require(meta["model"]==history.state.get("table_model",openlux.MODEL),"模型与开局选择不符")
    messages=request["input"] if remote and meta["model"] in openlux.GPT else request["messages"]
    packet = json.loads(messages[0 if remote else 1]["content"], object_pairs_hook=unique_keys)
    result = history.read(folder / "output.json")
    integrity = "manifest" if history.files else "legacy-no-response-hash"
    if "response_sha" in meta:
        require(digest(result) == meta["response_sha"], "返回摘要不符")
        integrity = "response_sha"
    require(result["model"] == meta["model"], "返回模型不符")
    if remote:
        require(result.get("transport")==openlux.FORMAT and "response_sha" in meta
                and result.get("finish")==meta["finish"] and result.get("usage")==meta["usage"],
                "OpenLux 回执与结果不符")
        raw=openlux.unpack(result["content"],result.get("codec"))
    elif meta.get("transport") == FORMAT:
        require(request.get("transport") == result.get("transport") == FORMAT and
                result.get("finish") == meta["finish"] and "response_sha" in meta,
                "本地席位返回与回执不符")
        raw = result["content"]
    else:
        choice = (result.get("choices") or [{}])[0]
        require(choice.get("finish_reason") == meta["finish"] and result["usage"] == meta["usage"],
                "返回与统计回执不符")
        raw = choice.get("message", {}).get("content")
    return Attempt(meta, packet, raw if isinstance(raw, str) else "", integrity)


def _online_body(label, system, packet, maximum, temperature, thinking):
    model = PRO if "/plan/" in label and synthesis(packet) else MODEL
    body = dict(model=model, messages=[dict(role="system", content=system),
                dict(role="user", content=compact(packet))], thinking={"type": "disabled"},
                response_format={"type": "json_object"}, stream=False,
                temperature=temperature, max_tokens=maximum)
    if thinking:
        body.pop("temperature")
        body.update(thinking={"type": "enabled"}, reasoning_effort="low", max_tokens=max(2600, maximum))
    return body


class Recorded:
    def __init__(self, history, event, calls):
        self.label = f"play/{history.game_id}/{event.name}"
        require(len({m["id"] for m in calls}) == len(calls), "一次操作出现重复调用")
        self.attempts = [read_attempt(history, event, m) for m in calls]
        self.position = 0

    def ask(self, label, system, packet, *, maximum, temperature, thinking=False):
        require(self.position < len(self.attempts), "回放请求次数超出原记录")
        attempt = self.attempts[self.position]
        self.position += 1
        meta = dict(attempt.meta)
        meta.pop("reject", None)
        if meta.get("transport")==openlux.FORMAT:
            body=openlux.body(system,packet,maximum,meta["model"])
        elif meta.get("transport") == FORMAT:
            body = envelope(meta["model"], system, packet, maximum=maximum,
                            temperature=temperature, thinking=thinking)
        else:
            body = _online_body(label, system, packet, maximum, temperature, thinking)
            if meta.get("transport")==DIRECT_FORMAT:
                body["model"]=meta["model"]
        require(label == meta["label"] and digest(body) == meta["request_sha"] and packet == attempt.packet,
                "从发言前缀复原的请求与原输入不符")
        return attempt.raw, meta

    def check(self):
        require(self.position == len(self.attempts), "有未复现的调用")


@dataclass(frozen=True)
class Turn:
    moment: Moment
    view: object
    attempts: list[Attempt]
    decision: Attempt | None
    settings: dict
    route_recorded: bool

    @property
    def plan(self):
        return self.moment.turn["plan"]


def replay(history: History, key: str) -> Turn:
    if history.origin and key in history.origin.keys:
        return replay(history.origin,key)
    moment = history.moment(key)
    # Legacy replay switches belong to this reconstruction only. A later
    # inspector must see the original, hash-verified pre-utterance state.
    case, state = history.case, dict(moment.before)
    turn = moment.turn
    require(turn and state["mode"] == "live", "该条是玩家话语或预写台词")
    index, why = turn["input"], turn["selection"]
    if "routing_version" in state:
        require(why.get("routing")==state["routing_version"],"接话规则与开局记录不符")
    version = state["agent_engine"]
    if version == CURRENT and index.get("engine") == NATIVE:
        version = state["agent_engine"] = NATIVE
    interaction = index.get("interaction", "")
    if not state.get("policy_revision") and interaction not in STAGED:
        state["_replay_original_releases"] = ORIGINAL_REPLAY
    route = moment.event.data.get("route")
    selected = route if route is not None else dict(
        seat=turn["seat"] if why["reason"] == "玩家点名" else "",
        peer=turn["seat"] if turn["peer"] else "", optional=why.get("optional", False))
    view, selection = runtime.choose(case, state, selected["seat"], selected["peer"], selected["optional"],
                                     interaction=interaction, legacy_routing="routing" not in why,
                                     routing=why.get("routing", invitations.VERSION))
    require(view and selection == why and (view.seat, view.peer) == (turn["seat"], turn["peer"]),
            "发言路由未能复原")
    settings = runtime.writer_settings(case, view, version, interaction, why, delivery=index.get("delivery"),
                                       grounding=index.get("grounding"),state=state)
    settings["role_format"] = index.get("role_format")
    if "publication" not in index:
        settings.pop("publication", None)
    if version == NATIVE and index.get("think"):
        settings.update(think=True, legacy_think="think_limit" not in index)
    recorded = Recorded(history, moment.event, turn["calls"])

    def checkpoint(row):
        path = history.folder / "events" / moment.event.name / "decision.json"
        require(row == history.read(path), "行动和写盘记录不符")

    reconstructed = produce(view, settings, recorded, recorded.label, checkpoint, player=state["human"])
    recorded.check()
    require(dict(reconstructed, id=turn["id"], selection=selection) == turn and
            moment.message["target"] == turn["plan"]["to"] and not moment.message["quote"],
            "核验结果与发布不符")
    decision = next((a for a in recorded.attempts if a.meta["id"] == turn["plan_request"]), None)
    if turn["kind"] == "local":
        require(not turn["plan_request"] and all(a.meta.get("reject") for a in recorded.attempts),
                "本地操作误连模型采纳稿")
    else:
        require(decision and decision.phase == "plan" and not decision.meta.get("reject"), "找不到采纳的决策")
    return Turn(moment, view, recorded.attempts, decision, settings, route is not None)


def replay_ballot(history, rev):
    """Verify a single vote, using only the voter's projection at this revision."""
    event = history.events[rev]
    state, case = history.prefix(rev - 1), history.case
    row = event.data["vote"]
    voted = {r["seat"] for r in [state["ballot"], *state["votes"]]}
    seat = next(s for s in state["seats"] if s not in voted)
    view = project(case, state, seat)
    recorded = Recorded(history, event, row["calls"])
    result = vote(view, config(case, seat, state["agent_engine"]), case["options"], case["question"],
                  recorded, recorded.label, protocol=row.get("protocol"), phone=row.get("reader") == HOSTED,
                  strategy=state.get("strategy"))
    if row.get("reader"):
        result["reader"] = row["reader"]
    recorded.check()
    require(result == row, "投票未能复原")
    return recorded.attempts
