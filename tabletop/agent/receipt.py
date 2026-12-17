"""Budget the seat's actual request, starting from the projected rows only.

The decision unit is a whole source plus the constraints and private state it
activates. Derived transcript layouts may occupy spare space after selection.
"""
from __future__ import annotations

from math import inf

from ..common import Invalid, compact
from . import delivery, ground, leads, player, provenance, situation, streams


def dependencies(view, full):
    """A sensitive episode must travel with its conditions of access.

    Bind from this seat's unlocked pages, never from an omniscient script.
    A prerequisite may itself be a protected episode. Resolve transitive
    dependencies once and tolerate cycles.
    """
    direct={}
    for link in provenance.links(view,full):
        direct.setdefault(link.page,[]).extend((link.duty,link.condition))
    closure={}
    for source in direct:
        seen={source:None}
        pending=[source]
        while pending:
            for parent in direct.get(pending.pop(),()):
                if parent not in seen:
                    seen[parent]=None
                    pending.append(parent)
        del seen[source]
        closure[source]=tuple(seen)
    return closure


def revisit(view,notes,anchor):
    """Restore the grounds for a challenged judgement, including unspoken ones.

    Traverse one issue, never a chain of other people's decisions. Expose
    whole sources through the normal budgeter, without copying any plan into
    the prompt or accepting an edit merely because it is quoted.
    """
    if not anchor:
        return
    for n in notes:
        if anchor not in (n["id"],n["latest"]):
            continue
        yield n["latest"]
        rows=view.rows
        # The latest basis may include an earlier one. Prefer the reply or
        # page that prompted the recorded change, then its immediate context.
        latest=next((t["plan"] for t in view.records if t["peer"]==view.peer and
                     t["id"]==n["latest"]),{})
        added=[r["source"] for r in latest.get("evidence_delta",()) if r["new"]]
        for key in dict.fromkeys([*added,*n["based"]]):
            if key in rows and key in n["based"]:
                yield key
                if rows[key].get("quote"):
                    yield rows[key]["quote"]
        yield n["id"]


def contribution(packet,limit):
    """Only the current channel and the actual receipt can inform a contribution.

    Index source types rather than entities. A citation is not proof that the
    audience has heard a particular assertion, nor that it understood it.
    """
    mine=[m for m in packet["history"] if m["actor"]==packet["you"] and bool(m["peer"])==packet["private"]]
    cited={k for m in mine for key in ("曾引用未核实","已贴摘句","我已贴过") for k in m.get(key,())}
    info={}
    if mine:
        info["我刚说过"]=[m["id"] for m in mine[-2:]]
    if "聊天索引" in packet:
        groups={}
        for page in packet["materials"]:
            head=page["text"].splitlines()[0]
            if page["kind"]=="public" or head.startswith("个人信息"):
                kind="主页自填"
            elif page["kind"]!="memory" or page["owner"]!=packet["you"]:
                continue
            elif head.startswith("〔聊天〕"):
                kind="聊天"
            elif head.startswith("〔朋友圈"):
                kind="动态与互动"
            else:
                kind="其余个人记录"
            groups.setdefault(kind,[]).append(page["id"])
        info["本次实收分类"]=groups
    if cited:
        info["本频道曾引用的材料"]=[p["id"] for p in packet["materials"] if p["id"] in cited]
    if info and len(compact(dict(packet,发言前回看=info)))<=limit:
        packet["发言前回看"]=info


def select(view, settings, notes, required, render, ranked, limit):
    """Try all visible rows before computing any retrieval scores.

    render() rebinds the permission, objectives, quotes and private note ids to
    the proposed selection. Never slice a source, or preserve a grant across a
    failed fit. Caller guarantees that required refers only to visible rows.
    """
    rows=view.rows
    coupled=settings.get("strategy")!=situation.COMPLETE

    compact_index=False
    def build(selection, cap=inf):
        body=render(selection)
        if compact_index:
            # These fields are duplicated by each indivisible source page.
            # Keep the side bindings and dates used to check a conversation.
            body["聊天索引"]=[{k:r[k] for k in ("page","左","右","日期") if k in r}
                               for r in body["聊天索引"]]
        player.remind(body,notes,settings,cap)
        if "聊天索引" not in body:
            provenance.attach(view,body,cap)
        agenda=leads.attach(view,body,notes,cap)
        if settings.get("grounding"):
            ground.attach(body,settings,cap,caution_only=True)
        return body,agenda,len(compact(body))

    sent={**dict.fromkeys(rows,"complete"),**required}
    packet,agenda,size=build(sent)
    mode="complete"
    if size>limit and settings.get("strategy") in (situation.LEAN,*situation.EXCERPTS) and "聊天索引" in packet:
        compact_index=True
        packet,agenda,size=build(sent)
    if size>limit:
        mode="ranked"
        paths=dependencies(view,packet) if coupled and "聊天索引" not in packet else {}
        sent=dict(required)
        packet,agenda,size=build(sent)
        if size>limit:
            # A direct request or its quote can itself be unusually large.
            # Keep explicit rules and speech even if optional pointers must go.
            packet,agenda,size=build(sent,limit)
            if size>limit:
                raise Invalid("当前发言、引用或必需规则超出上下文上限，请分段发送。")
        for key,reason in ranked().items():
            if key in sent or size+len(rows[key]["text"])>limit:
                continue
            trial={**sent,key:reason}
            for parent in paths.get(key,()):
                trial.setdefault(parent,"condition")
            candidate,index,cost=build(trial)
            if cost<=limit:
                sent,packet,agenda,size=trial,candidate,index,cost

    if "聊天索引" in packet:
        # Preserve the minimal writer's order when the comparison fits.
        pairs=streams.reading(packet,literal=settings.get("strategy") in situation.DISPLAY_NAMES)
        if pairs and len(compact(dict(packet,跨来源对照=pairs)))<=limit:
            packet["跨来源对照"]=pairs
        situation.attach(view,packet,limit,bind_request=coupled)
        if settings.get("strategy") in situation.EXCERPTS:
            delivery.line_index(packet,limit)
        for key in (leads.SURFACE,"听众依据"):
            if key in packet:
                packet[key]=packet.pop(key)
    if "本轮共同任务" in packet:
        packet["本轮共同任务"]=packet.pop("本轮共同任务")
    if "本轮来话" in packet:
        packet["本轮来话"]=packet.pop("本轮来话")
    if settings.get("strategy") in situation.EXCERPTS and "聊天索引" in packet:
        delivery.reading_desk(packet,limit)
    if settings.get("strategy") in situation.IDEAS:
        from .invitations import spellings
        # Do not alter the literal history. Resolve spellings only if the canonical
        # name is already visible in this exact receipt. No alias binds a nickname.
        speech=" ".join(row["text"] for row in packet["history"]).lower()
        hints={word:name for name,words in spellings(packet["roles"],[*packet["materials"],*packet["history"]]).items()
               for word in words if word!=name and word in speech}
        if hints and len(compact(dict(packet,称呼可能指=hints)))<=limit:
            packet["称呼可能指"]=hints
    if settings.get("strategy") in situation.IDEAS and len(notes)>2:
        # Alternatives use residual space. No note may crowd out the incoming
        # question, its sources, an explicit task or the literal quote index.
        from .working import reminders
        for item in reminders(notes[2:],sent):
            trial={k:v for k,v in packet.items() if k!=leads.SURFACE}
            trial["notes"]=[*packet["notes"],item]
            if len(compact(trial))>limit:
                continue
            player.remind(trial,notes,settings,limit)
            agenda=leads.attach(view,trial,notes,limit)
            packet=trial
    if settings.get("strategy") in (situation.CONTRIBUTION,situation.PLAYER_TURN,situation.PLAY,*situation.REVISIONS):
        contribution(packet,limit)
        if settings["strategy"] in situation.REVISIONS:
            from .reconsider import review
            review(view,packet,limit,align=settings["strategy"]!=situation.RECONSIDER,
                   revisit=settings["strategy"] in (situation.REASSESS,*situation.OFFERS),
                   initiative=settings["strategy"] in situation.OFFERS,
                   calendar=settings["strategy"]==situation.CROSSCHECK,reading=settings.get("reading_version"))
        for key in ("本轮共同任务","本轮来话"):
            if key in packet:
                packet[key]=packet.pop(key)
    return sent,packet,agenda,mode
