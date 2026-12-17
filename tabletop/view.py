"""Build the only input boundary used by autonomous agents.

The host calls project() first. Everything downstream, including the speaker bid,
the memory index and ballot, takes this smaller type. No reference to the host survives.
"""
from __future__ import annotations
from dataclasses import dataclass
from copy import deepcopy
from typing import Any

from .common import Invalid
from .publication import (ORIGINAL_REPLAY, PUBLICATION, corrections_for, ordinary_page,
                          publication_for, release_rule, statement_scans)

Row = dict[str, Any]


@dataclass(frozen=True)
class View:
    seat: str
    peer: str
    stage: int
    scene: str
    task: str
    intro: str
    roles: dict[str,str]
    voice: str
    pools: tuple
    permissions: dict
    locks: tuple
    material: tuple[Row,...]
    dialogue: tuple[Row,...]
    records: tuple[Row,...]

    @property
    def channel(self):
        return tuple(m for m in self.dialogue if bool(m["peer"]) == bool(self.peer))

    @property
    def last(self) -> Row | None:
        channel = self.channel
        return channel[-1] if channel and channel[-1]["stage"] == self.stage else None

    @property
    def rows(self):
        return {r["id"]:r for r in (*self.material,*self.dialogue)}

    @property
    def audience(self):
        return [self.seat, self.peer] if self.peer else list(self.roles)


def in_scope(seat, peer, author, other):
    """Public may inform a whisper. A whisper can only inform the identical pair."""
    return not other or (bool(peer) and {seat,peer}=={author,other})


def visible_messages(state, seat):
    return [m for m in state["messages"] if not m["peer"] or seat in (m["actor"],m["peer"])]


def append_speech(state, actor, peer, text, *, target="", quote="", cite=None):
    allowed = [m for m in state["messages"] if in_scope(actor,peer,m["actor"],m["peer"])]
    if quote and quote not in {m["id"] for m in allowed}:
        raise Invalid("这句原话不能带到当前频道。")
    n = 1 + sum(bool(m["peer"]) == bool(peer) for m in allowed)
    msg = dict(id=("W" if peer else "D")+str(n),stage=state["stage"],actor=actor,peer=peer,
               text=text,target=target,quote=quote)
    if cite is not None:
        # An explicit neutral citation carries no implied addressee. Old replies
        # have no such field. Offsets count Unicode code points in the saved text.
        if not quote or actor!=state["human"] or not isinstance(cite,dict):
            raise Invalid("请选择当前频道中的发言再引用。")
        if cite:
            source=next(m["text"] for m in allowed if m["id"]==quote)
            start,part=cite.get("start"),cite.get("text")
            if (set(cite)!={"start","text"} or type(start) is not int or start<0
                    or not isinstance(part,str) or not part.strip() or not source.startswith(part,start)):
                raise Invalid("选段与这条原话不符，请重新选择。")
        msg["cite"]=dict(cite)
    state["messages"].append(msg)
    return msg


def material(case, state, seat, *, include_scans=False):
    """Namespaced local ids never reveal how much another player received."""
    def page(key, p, owner):
        row = dict(id=key, kind=p["kind"], stage=p["stage"], title=p["title"],
                   text=p["text"], ref=p["ref"], owner=owner)
        if p.get("partial"):
            row["partial"] = True
        if include_scans and "scan" in p:
            row["scan"] = p["scan"]  # Host only. Never passed to project().
        return row

    stage = state["stage"]
    host_scans = statement_scans(case)
    pages = sorted(case["roles"][seat]["book"], key=lambda p:p["stage"])
    for i,p in enumerate((p for p in pages if p["stage"]<=stage),1):
        if ordinary_page(p,host_scans):
            yield page(f"B{i}", p, seat)

    # Only notices already read out at a stage change become table evidence.
    # Private requests to the facilitator and unrevealed hints never enter a View.
    releases = ((s, announced) for rows, announced in
                ((case["releases"], False), (state.get("announcements", ()), True))
                for s in rows if s["stage"]<=stage and
                (not s.get("after_start") or state.get("opened")) and
                (s["audience"]=="*" or (s["kind"]=="clue" and isinstance(s["audience"],list)
                                        and seat in s["audience"])))

    # Keep pre-start page numbers stable when more first-act pages arrive.
    def order(item):
        p, _ = item
        return p["stage"], p["stage"] == 1 and p.get("after_start", False)

    corrections = corrections_for(case, state.get("edition"))
    original = not include_scans and state.get("_replay_original_releases") is ORIGINAL_REPLAY
    closed = include_scans and state.get("closed") is True and seat == state.get("human")
    # Number before withholding. A late solution must never shift later ids.
    for i,(p,announced) in enumerate(sorted(releases,key=order),1):
        if p["kind"] != "statement" and not ordinary_page(p,host_scans):
            continue
        grant = release_rule(p, corrections, announcement=announced)
        if not grant or (grant.purpose == "solution" and not closed and
                         not (original and grant.source == "erratum")):
            continue
        row = page(f"F{i}", p, p["audience"])
        if include_scans and not announced and p["kind"] == "statement":
            row["publication"] = grant.purpose
        if "recap_of" in p and (include_scans or p.get("indexed")):
            row["recap_of"] = p["recap_of"]
        yield row
    if state.get("checkpoints"):
        from .checkpoints import issued
        yield from issued(case,state,len(case["releases"])+len(state.get("announcements",())))
    cards = {c["id"]: c for c in case["deck"]}
    for i,d in enumerate((d for d in state["draws"] if d["seat"]==seat),1):
        c = cards[d["id"]]
        if not ordinary_page(c,host_scans):
            continue
        yield dict(id=f"C{i}",kind="card",stage=d["stage"],title=c["title"],
                   text=c["text"],ref=c["ref"],owner=seat,subject=c["pool"],
                   partial=c.get("partial",False))


def project(case, state, seat, peer=""):
    if seat not in case["roles"] or (peer and (peer==seat or peer not in case["roles"])):
        raise Invalid("角色或私聊对象不在这张桌上。")
    i = state["stage"]
    if any(item["stage"]>i for field in ("messages","turns","draws") for item in state[field]):
        raise Invalid("当前前缀包含后续幕的事件，不能投影。")
    role = case["roles"][seat]
    stage = case["stages"][i-1]
    sources = tuple(material(case,state,seat))
    permissions = {}
    for n,perm in enumerate(role.get("permissions",[]),1):
        page = next((p for p in sources if p["kind"]=="rule" and perm["quote"] in p["text"]), None)
        if page:
            permissions["L"+str(n)] = dict(perm,source=page["id"])
    rooms = [m for m in state["messages"] if in_scope(seat,peer,m["actor"],m["peer"])]
    mine = [dict(id=t["id"],stage=t["stage"],peer=t["peer"],plan=t["plan"])
            for t in state["turns"] if t["seat"]==seat and (not t["peer"] or t["peer"]==peer)]
    next_areas = ()
    if i < len(case["stages"]):
        next_areas = tuple(p for group in case["stages"][i].get("draw",[])
                           for p in group["pools"] if case["pools"][p].get("exclude") != seat
                           and case["pools"][p].get("from",1)<=i+1)
    locks = tuple(lock for lock in role.get("locks",[]) if i<=lock["through"] and
                  not (peer and lock.get("except_pair")==peer))
    return deepcopy(View(seat,peer,i,stage["name"],stage["prompt"],case["summary"],
                         {s:r["tag"] for s,r in case["roles"].items()},role["voice"],next_areas,
                         permissions,locks,sources,tuple(rooms),tuple(mine)))
