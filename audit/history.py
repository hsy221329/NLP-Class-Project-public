"""Accepted events and pre-utterance prefixes, independent of a model or a release.

There can be multiple attempts at one revision. A failure, an orphaned prepare
or the revision at which someone submitted a flag cannot select a turn.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath
import re

from tabletop.common import digest, read_json
from tabletop.game import new_game, observe, player_key, same_script
from tabletop.provider import ROUND
from tabletop.view import append_speech


class Mismatch(ValueError):
    """No inference is permitted across a gap in the record."""


def require(condition, problem):
    if not condition:
        raise Mismatch(problem)


def verify_manifest(root):
    """Check local damage, not authorship. A manifest is not a signature."""
    record=read_json(root / "manifest.json")
    require(isinstance(record,dict) and "files" in record,
            "这份清单不含逐文件摘要，不能作为回传包核验")
    entries = record["files"]
    require(isinstance(entries, dict) and entries, "空清单")
    for rel, sha in entries.items():
        path = PurePosixPath(rel)
        require(not path.is_absolute() and ".." not in path.parts and "\\" not in rel
                and ":" not in rel, "清单路径无效")
        file = root / path
        require(file.is_file() and file.absolute() == file.resolve() and
                hashlib.sha256(file.read_bytes()).hexdigest() == sha, "封存文件缺失或摘要不符")
    return frozenset(entries)


@dataclass(frozen=True)
class Event:
    name: str
    data: dict

    @property
    def rev(self):
        return self.data["new_rev"]


@dataclass(frozen=True)
class Moment:
    """The only state passed to the first-pass verifier, plus this event."""
    game_id: str
    key: str
    before: dict
    event: Event

    @property
    def message(self):
        return self.event.data["message"]

    @property
    def turn(self):
        return self.event.data.get("turn")


class History:
    def __init__(self, folder, *, requests=None, _nested=False):
        self.folder = Path(folder).absolute()
        self.game_id = self.folder.name
        require(bool(re.fullmatch(r"[0-9a-f]{28}", self.game_id)), "请使用完整局号目录")
        self.root = self.folder.parent.parent
        self.files = None
        if (self.root / "manifest.json").is_file():
            self.files = verify_manifest(self.root)
        # Never search another archive or the developer's ledger to fill holes.
        self.requests = Path(requests).absolute() if requests else (
            self.root / "requests" if self.files or (self.root / "requests").exists()
            else self.root / ROUND / "requests")
        self.case = self.read(self.folder / "script.json")
        self.state = self.read(self.folder / "state.json")
        require(same_script(self.case, self.state), "本局剧本或席位次序不符")
        if (self.folder / "session.json").exists():
            session = self.read(self.folder / "session.json")
            require(session["game_id"] == self.game_id and
                    all(session[k] == self.state[k] for k in ("case", "edition", "human", "mode")),
                    "开局登记与存档不符")
        self.events, self.failures = {}, []
        self.keys = {}
        self.origin=None
        self._nested=_nested
        self._load_path()
        self._verify_states()
        self.calls = None
        if (self.folder / "calls.json").exists():
            calls = self.read(self.folder / "calls.json")
            self.calls = {r["id"]: r for r in calls}
            require(len(calls) == len(self.calls), "回传调用编号重复")
        self.reconciled = self._reconcile()

    def _reconcile(self):
        """Check failed branches against the actual state before that attempt.

        A server can stop between a dispatch and an event. Report that gap
        separately. A completed response for a known failure cannot disappear
        from its call list or appear twice, even if all individual hashes match.
        """
        completed={}
        events={e.name:e for e in self.events.values()}
        for e in self.failures:
            rev=e.data["rev"]
            require(e.name not in events and type(rev) is int and rev in self.hashes
                    and int(e.name.split("-")[0])==rev+1 and e.data["before"]==self.hashes[rev],
                    "失败操作与发言前态不符")
            events[e.name]=e
        for name,e in events.items():
            record=e.data.get("turn") or e.data.get("vote") or e.data
            for call in record.get("calls",()):
                key=call["id"]
                require(key not in completed and call["label"].startswith(f"play/{self.game_id}/{name}/"),
                        "重复或跨操作调用")
                completed[key]=call
        totals=Counter()
        index=self.calls
        remote=self.state.get("transport") in ("openlux","deepseek")
        if index is None and (remote or self.state.get("transport")=="relay"):
            index={}
            for path in sorted((self.folder/"relay").glob("*.json")):
                key=path.stem
                require(bool(re.fullmatch("[a-f0-9]{24}",key)), "接席索引编号异常")
                row=self.read(path)
                folder=self.requests/key
                require(row["id"]==key and self.read(folder/"dispatch.json")==row,
                        "接席登记与派发记录不符")
                if (folder/"receipt.json").is_file():
                    meta=self.read(folder/"receipt.json")
                    require(all(meta.get(k)==v for k,v in row.items()),"接席回执与派发记录不符")
                    row=dict(meta,status=("settled" if self.state.get("transport")=="deepseek" else "metered") if remote else "local")
                else:
                    row=dict(row,status="no_reply" if (folder/"failure.json").is_file() else "interrupted")
                index[key]=row
        if index is None:
            return {"no_reverse_index":1}
        require(completed.keys()<=index.keys(),"操作回执未列入本局请求索引")
        for key,row in index.items():
            parts=row["label"].split("/")
            require(len(parts)>=5 and parts[:2]==["play",self.game_id] and
                    re.fullmatch("[0-9a-f]{24}",key),"请求索引含有异局记录")
            if key in completed:
                fields=("label","request_sha","model")
                if remote:
                    require(row["status"]==("settled" if self.state.get("transport")=="deepseek" else "metered"),
                            "请求缺少用量")
                    fields+=("response_sha","transport","finish","usage")
                elif row["status"]=="local":
                    fields+=("response_sha","transport","finish")
                require(row["status"] in ("local","settled","metered") and
                        all(row[k]==completed[key][k] for k in fields),"请求索引和操作中的回执不符")
            elif parts[2]=="host":
                totals["host_calls"]+=1
            elif row["status"] not in ("local","settled","metered"):
                totals["incomplete_dispatches"]+=1
            else:
                require(parts[2] not in events,"已有返回的请求未列入对应操作")
                totals["unlinked_calls"]+=1
        return dict(totals)

    def read(self, path):
        if self.files is not None:
            require(path.is_relative_to(self.root) and path.relative_to(self.root).as_posix() in self.files,
                    "回传清单未涵盖本文件")
        require(path.is_file() and path.resolve() == path.absolute(), "证据缺失或路径不符")
        return read_json(path)

    def _load_path(self):
        index = defaultdict(list)
        for child in sorted((self.folder / "events").iterdir()) if (self.folder / "events").exists() else ():
            if not re.fullmatch(r"[0-9]{5,}-[0-9a-f]{12}", child.name):
                continue
            if (child / "failure.json").exists():
                self.failures.append(Event(child.name, self.read(child / "failure.json")))
            if (child / "prepared.json").exists():
                event = Event(child.name, self.read(child / "prepared.json"))
                index[event.rev, event.data["after"]].append(event)
        current = digest(self.state)
        for rev in range(self.state["rev"], 0, -1):
            options = index[rev, current]
            require(len(options) == 1, f"r{rev} 找不到唯一的生效操作")
            event = options[0]
            require(event.data["rev"] == rev - 1 and int(event.name.split("-")[0]) == rev,
                    f"r{rev} 操作序号不符")
            self.events[rev] = event
            current = event.data["before"]
            if event.data["type"]=="continue":
                gid=event.data.get("source","")
                require(not self._nested and not self.files and re.fullmatch("[0-9a-f]{28}",gid)
                        and gid!=self.game_id,"副本来源无效")
                self.origin=History(self.folder/"origin"/"games"/gid,_nested=True)
                require(self.origin.state["rev"]==rev-1 and digest(self.origin.state)==current,
                        "副本与原局前缀不符")
                self.keys=self.origin.keys.copy()
                break
        self.orphans = sum(map(len, index.values())) - len(self.events)
        if (self.folder / "accepted.json").exists():
            require(self.read(self.folder / "accepted.json") ==
                    {str(k): e.name for k, e in self.events.items()}, "回传生效索引不符")

    def _start(self):
        state = self.state
        start = new_game(self.case, state["human"], state["mode"], seed=state["seed"])
        for field in ("agent_engine", "policy_revision", "transport", "strategy", "routing_version","reading_version","round_tasks","table_model","site_release"):
            if field in state:
                start[field] = state[field]
        return start

    def _apply(self, state, event):
        data = event.data
        op = data["type"]
        if op=="continue":
            from tabletop.continuation import project_copy
            start=self._start()
            require(self.origin and digest(start)==data.get("initial")
                    and state==self.origin.state,"副本初态不符")
            resumed=project_copy(self.origin.case,state,self.case,start)
            state.clear()
            state.update(resumed)
            return
        require(op in ("open_book", "start", "next", "say", "step", "draw", "draw_all", "checkpoint", "solve", "count"),
                "未知操作")
        require(("message" in data) == (op in ("say", "step")) and ("turn" in data) == (op == "step"),
                "操作与发言不符")
        if op == "open_book":
            state["discussion"] = self.state["discussion"]
        if op in ("start", "next"):
            state["opened"] = True
            state["stage"] += op == "next"
            announcements = [a for a in self.state.get("announcements", ()) if a["stage"] <= state["stage"]]
            if announcements:
                state["announcements"] = announcements
        if "dealt" in data:
            require(len(state["draws"]) <= data["dealt"] <= len(self.state["draws"]), "发放数量不符")
            state["draws"] = self.state["draws"][:data["dealt"]]
            require(all(r["stage"] <= state["stage"] for r in state["draws"]), "前缀出现后续搜证")
        if "message" in data:
            m = data["message"]
            expected = append_speech(state, m["actor"], m["peer"], m["text"],
                                     target=m["target"], quote=m["quote"], cite=m.get("cite"))
            require(expected == m and (op == "say") == (m["actor"] == state["human"]),
                    "发言人、幕次、频道或编号不符")
        if "turn" in data:
            t = data["turn"]
            require((t["id"], t["seat"], t["peer"], t["stage"], t["text"]) ==
                    (m["id"], m["actor"], m["peer"], m["stage"], m["text"]), "执行记录与发布不符")
            state["turns"].append(t)
        if op == "checkpoint":
            from tabletop.checkpoints import publish
            publish(self.case,state,data.get("section"),True)
        if op == "solve":
            state["ballot"] = self.state["ballot"]
            state["closed"] = state["mode"] == "practice"
        if op == "count":
            state["votes"].append(data["vote"])
            state["closed"] = len(state["votes"]) + 1 == len(state["seats"])
        state["rev"] = event.rev

    def _verify_states(self):
        state = dict(self.origin.state) if self.origin else self._start()
        after = digest(state)
        self.hashes = self.origin.hashes.copy() if self.origin else {0: after}
        for rev in range(state["rev"]+1, self.state["rev"]+1):
            event = self.events[rev]
            require(after == event.data["before"], f"r{rev} 前态不符")
            self._apply(state, event)
            after = digest(state)
            require(after == event.data["after"], f"r{rev} 重建结果不符")
            self.hashes[rev] = after
            if msg := event.data.get("message"):
                if not msg["peer"] or state["human"] in (msg["peer"], msg["actor"]):
                    key = player_key(msg, state["human"])
                    require(key not in self.keys, "同频道重复消息编号")
                    self.keys[key] = rev
        require(after == digest(self.state), "末态与事件不符")

    def prefix(self, rev):
        require(type(rev) is int and rev in self.hashes, "快照版本不在本局")
        if self.origin and rev<=self.origin.state["rev"]:
            return self.origin.prefix(rev)
        state = dict(self.origin.state) if self.origin else self._start()
        for i in range(state["rev"]+1, rev + 1):
            self._apply(state, self.events[i])
        require(digest(state) == self.hashes[rev], "发言前缀无法复原")
        return state

    def moment(self, key):
        if self.origin and key in self.origin.keys:
            return self.origin.moment(key)
        require(key in self.keys, "该席位没有这条发言。私聊请指定 另一方/W序号")
        rev = self.keys[key]
        return Moment(self.game_id, key, self.prefix(rev - 1), self.events[rev])

    def feedback(self):
        """Anchor and target are different. Do not guess a target from free text."""
        for path in sorted((self.folder / "feedback").glob("*.json")):
            row = self.read(path)
            require(row.get("game_id", self.game_id) == self.game_id and
                    row["human"] == self.state["human"] and row["edition"] == self.state["edition"],
                    "反馈和局号、席位或版本不符")
            submitted = row["rev"]
            state = self.prefix(submitted)
            require(row["stage"] == state["stage"], "反馈与提交幕次不符")
            issues = []
            opened = row.get("opened_rev")
            if opened is None:
                issues.append("未记录打开时刻")
            elif type(opened) is not int or not 0 <= opened <= submitted:
                issues.append("打开时刻无效")
                opened = None
            ref = row.get("ref")
            anchor = ref["key"] if ref else ""
            if ref:
                script=self.origin.case if self.origin and submitted<=self.origin.state["rev"] else self.case
                match = [m for m in observe(script, state)["messages"] if m["key"] == anchor]
                require(len(match) == 1 and all(match[0].get(k) == ref.get(k)
                        for k in ("id", "actor", "peer", "stage", "text", "target", "quote", "cite")),
                        "反馈引用与提交时视图不符")
                if opened is not None and self.keys[anchor] > opened:
                    issues.append("打开时标记的发言尚未出现")
            for part, rev in (("snapshots", submitted), ("opened", opened)):
                file = self.folder / part / path.name
                if file.exists():
                    require(rev is not None and digest(self.read(file)) == self.hashes[rev], "反馈快照不符")
                elif part == "snapshots":
                    issues.append("提交时刻按事件重建")
            yield dict(id=path.stem, anchor=anchor, opened=opened, submitted=submitted,
                       category=row["category"], by=row.get("by", ""), note=row["note"], issues=issues)
