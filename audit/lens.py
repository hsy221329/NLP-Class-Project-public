"""A release-time notebook and literal timeline built from one seat's projection.

The per-reader column is the distribution of a particular text in this room,
never a claim about an interlocutor's attention, belief or model input.
"""
from __future__ import annotations

import json
from collections import defaultdict

from tabletop.agent import events,issues,threads,situation
from tabletop.common import compact,digest
from .evidence import speech_prefix
from .history import require

VERSION="release-paths/1"


def _objectives(turn,packet):
    """Match the quoted objective and source, never compare renumbered options."""
    view=turn.view
    previous=[t for t in view.records if t["peer"]==view.peer]
    explicit=turn.plan.get("goal_ref")
    seen={r["id"] for r in packet.get("materials",())}
    result=[]
    for pos,goal in enumerate(packet.get("objectives",()),1):
        page=goal["source"]
        quote=goal["quote"]
        require(page in seen and quote in view.rows[page]["text"],"任务不是本稿实收原文")
        history=[t["id"] for t in previous if t["plan"].get("goal_ref",{}).get("source")==page
                 and t["plan"].get("goal")==quote]
        chosen=bool(explicit and explicit["number"]==pos and explicit["source"]==page
                    and turn.plan["goal"]==quote)
        result.append(dict(source=page,number=pos,quote=quote,past=history,selected=chosen))
    if explicit:
        require(sum(item["selected"] for item in result)==1,"无法对应本次明示任务")
    return result


def _entry(m,row,basis):
    fields=json.loads(compact(m.hint()))
    fields.update(stage=row["stage"],scope=row["scope"],audience=list(row["audience"]),
                  sent=row["sent"],cited=row["cited"],noted=m.source in basis)
    if m.dates and not events.days(m.words):
        fields["day_header"]=True
    if m.times and not events.clocks(m.words):
        fields["time_header"]=True
    return fields


def _note(turn,data,packet):
    p=turn.plan
    old=issues.rebuild(turn.view)
    shown=[n["id"] for n in packet.get("notes",()) if n.get("id") in old]
    editable=turn.view.channel
    allowed={m["id"] for m in editable if m["actor"]==turn.view.seat}
    split=data["strategy"] in situation.NOTEBOOKS
    # A program may record a source and a description such as "showing a
    # page". That is not a belief written by a model. Replay has already
    # reconstructed the exact local operation against this seat's packet.
    if p.get("local_action"):
        require(p.get("change")=="不立项" and not p.get("alternatives") and not p.get("focus"),
                "原件操作不能新增或修改私记")
        keys=set(p.get("based",()))|set(p.get("using",()))
        require(keys<=set(turn.moment.turn["input"]["received"]) and keys<=data["rows"].keys(),
                "原件操作出现本席当时未收到的来源")
        basis=[]
    else:
        basis=p.get("based",[]) if p.get("view") else []
    if split:
        require(all(data["rows"][k]["sent"] for k in basis),"私记出现采纳稿以外的来源")
    for alternative in p.get("alternatives",()):
        require(all(data["rows"][k]["sent"] for k in alternative["based"]),"并列判断超出实收")
        require(not alternative.get("focus") or alternative["focus"] in shown,"修订未展示的并列判断")
    changes=[]
    for item in p.get("evidence_delta",()):
        parent=item["parent"]
        require(data["rows"][item["source"]]["sent"] and (not parent or parent in data["rows"]),
                "来源对照超出当时材料")
        changes.append(dict(item,parent_sent=bool(parent and data["rows"][parent]["sent"])))
    history=[]
    for key in shown:
        entry=old[key]
        require(key.partition("~")[0] in allowed and all(h["at"] in allowed for h in entry["history"]),
                "不属于此席此频道的私记变更")
        history.append(dict(root=key,question=entry["question"],prior=entry["history"],
                            status=entry["status"],title_sent=key in packet.get("私记索引",{})))
    return dict(roots=history,question=p.get("question",""),basis=basis,changes=changes,
                objectives=_objectives(turn,packet),
                type="独立选择" if split else "旧版合用",shared=bool(p.get("shared_basis")),
                branch=p.get("branch_from",""),prior=p.get("focus",""))


def _terms(turn,packet,spoken,receipt,selected):
    # Keep the actor's actual prompts distinct from retrospective search.
    result={}
    for term in selected:
        require(isinstance(term,str) and term.strip() and len(term)<=40 and term.isprintable(),
                "查找词限 1 到 40 个可打印字符")
        result.setdefault(term,"手动")
    if selected:
        require(len(result)<=6,"一次最多查六个词")
        return result
    for link in receipt.get("links",[]):
        result.setdefault(link["term"],"曾提示")
    incoming=packet.get("本轮来话",{}).get("原话","")
    for text in (spoken,incoming):
        row=dict(id="query",actor=turn.view.seat,peer=turn.view.peer,text=text)
        for m in events.mentions([row],turn.view.roles):
            for word,kind in threads.terms(m):
                if kind not in ("人名","关系") and len(result)<6:
                    result.setdefault(word,kind)
    return result


def _route(rows,who):
    mine=[r for r in rows if who in r["audience"]]
    originals=[r["source"] for r in mine if not r["speaker"]]
    spoken=[r["source"] for r in mine if r["speaker"]]
    return dict(person=who,original=list(dict.fromkeys(originals)),speech=list(dict.fromkeys(spoken)))


def build(turn,data,selected=()):
    require((data["game"],data["key"],data["plan_sha"])==
            (turn.moment.game_id,turn.moment.key,turn.moment.turn["decision_sha"]),
            "话题记录对应另一决策")
    view=turn.view
    packet=turn.decision.packet if turn.decision else {}
    index=turn.moment.turn["input"]
    receipt=index.get("threads",{})
    note=_note(turn,data,packet)
    spoken=speech_prefix(turn)
    terms=_terms(turn,packet,spoken,receipt,selected)
    hints={(link["term"],item["source"],tuple(item["offset"]))
           for link in receipt.get("links",[]) for item in link["items"]}
    occurrences=defaultdict(list)
    # Material precedes talk within a stage. Display order among the
    # materials is layout order, not an inferred sequence of scene events.
    ordered=sorted(view.rows.values(),key=lambda r:r["stage"])
    for m in events.mentions(ordered,view.roles):
        row=data["rows"][m.source]
        require(m.words==row["text"][m.start:m.end] and view.seat in m.recipients,
                "话题原件不在本席或偏移已变")
        for word in terms:
            if word not in m.words:
                continue
            item=_entry(m,row,note["basis"])
            item["hinted"]=(word,m.source,(m.start,m.end)) in hints
            occurrences[word].append(item)
    topics=[]
    for word,field in terms.items():
        matches=occurrences[word]
        topics.append(dict(term=word,kind=field,spoken=word in spoken,items=matches,
                           listeners=[_route(matches,n) for n in view.audience]))
    return dict(version=VERSION,evidence_sha=digest(data),note=note,topics=topics,
                status=receipt.get("status","本版未启用"),chars=receipt.get("chars",0),
                recall=receipt.get("recall",{}))
