"""Turn records safe for analysis at the release boundary.

Input: one verified turn. Never pass Moment.before, the script, later turns,
other players' private records, or the evaluator's findings to an annotator.
"""
from __future__ import annotations

from tabletop.agent import ground, provenance, rules, situation
from tabletop.common import digest
from .history import require
from .replay import Turn


def exposure(turn, call):
    """Only entire body matches count. The selected citation might be different."""
    if call is None:
        return []
    rows = turn.view.rows
    received = []
    for name in ("materials", "history"):
        for item in call.packet.get(name, ()):
            key = item["id"]
            require(key not in received and key in rows, "实收编号在角色视图中不唯一")
            src = rows[key]
            if (name=="history" and turn.settings.get("strategy") in situation.READER_VERSIONS
                    and "聊天索引" in call.packet):
                require("actor" not in item and item.get("读者")=="拿"+src["actor"]+"手机","实收读者归属不符")
                item=dict(item,actor=src["actor"])
            require(item.get("text") == src["text"] and
                    all(item.get(k) == src[k] for k in ("actor","peer","owner","stage","kind") if k in src),
                    "材料实收正文或归属不符")
            received.append(key)
    return received


def inventory(turn):
    sent = set(exposure(turn,turn.decision))
    rows = {}
    calls = [set(exposure(turn,m)) for m in turn.attempts]
    cited = turn.plan.get("using", ())
    for key, source in turn.view.rows.items():
        origin, people = ground.audience(source, turn.view.roles)
        rows[key] = dict(id=key, kind=source.get("kind","utterance"), stage=source["stage"],
                         speaker=source.get("actor",""), title=source.get("title",""),
                         ref=source.get("ref",""), scope=origin, audience=list(people), text=source["text"],
                         quote=source.get("quote",""), target=source.get("target",""),
                         sent=key in sent, cited=key in cited,
                         attempts=[i for i,c in enumerate(calls,1) if key in c])
        if "cite" in source:
            rows[key]["cite"]=source["cite"]
    return rows


def declaration(turn):
    """Structural facts. Scope fit and contradiction require independent evidence."""
    plan, accepted = turn.plan, turn.decision
    key = plan.get("license","")
    against = plan.get("against","")
    packet = accepted.packet if accepted else {}
    delivered = set(exposure(turn,accepted))
    scoped = rules.scoped(turn.settings,turn.view,packet)
    offered = packet.get("allowed",[])
    eligible = [k for k in scoped["allowed"] if k in offered]
    conditions = {k:packet["permission"][k] for k in eligible}
    required = packet.get("required",{})
    subject = turn.view.rows.get(against,{})
    valid_basis = bool(against and against in delivered and subject.get("kind") in ("memory","card","clue")
                       and required.get(key,against) == against
                       and scoped["required"].get(key,against) == against)
    grant = bool(key and key in eligible and valid_basis)
    same_generation = bool(accepted and turn.moment.turn["kind"]=="live" and
                           "text" in accepted.action and "disclosure" in accepted.action)
    return dict(offered=offered, eligible=conditions, required=required, license=key,
                basis=against, basis_received=valid_basis, structural_grant=grant,
                declared=plan.get("declaration","") if accepted else "",
                raw_declaration=accepted.action.get("disclosure") if accepted else None,
                same_generation=same_generation, semantic_scope="待核", contrary="待核", intent="未知")


def trace(turn: Turn):
    """Keep rejected drafts distinct. No reasoning fields or access tokens are copied."""
    m = turn.moment
    row, plan = m.turn, turn.plan
    index = row["input"]
    rows = inventory(turn)
    packet = turn.decision.packet if turn.decision else {}
    attempts = []
    for i, attempt in enumerate(turn.attempts,1):
        meta = attempt.meta
        selected = turn.decision is attempt
        is_voice = attempt.phase == "voice"
        if selected:
            disposition = "采纳决策"
        elif is_voice:
            disposition = "润色回退" if row["fallback"] else "采用润色"
        elif meta.get("reject"):
            disposition = "退稿"
        else:
            disposition = "中间操作"
        action = attempt.action
        text = action.get("text")
        if not isinstance(text,str):
            units = action.get("units")
            text = "\n".join(u["text"] for u in units if isinstance(u,dict) and
                             isinstance(u.get("text"),str)) if isinstance(units,list) else ""
        attempts.append(dict(n=i,id=meta["id"], model=meta["model"], integrity=attempt.integrity,
                             ms=meta.get("ms"),network_ms=meta.get("network_ms"),
                             phase=attempt.phase, disposition=disposition, accept=selected,
                             reason=meta.get("reject",""), text=text, sha=meta["request_sha"],
                             body=exposure(turn,attempt)))
    last = turn.view.last or {}
    last_id = last.get("id","")
    used = plan.get("using",[])
    links = []
    if turn.decision:
        for link in provenance.links(turn.view,packet):
            shown = link.prompt() in packet.get("获知条件",())
            links.append(dict(link.receipt(), shown=shown))
    why = row["selection"]
    route = dict(recorded=turn.route_recorded, reason=why["reason"],
                 inventory=bool(why.get("parts",{}).get("inventory")),
                 selected=why.get("request",""), call=why.get("call",""),
                 pending=why.get("pending",[]), anchor=why.get("anchor",""), last=last_id,
                 target=last.get("target",""), quote=last.get("quote",""))
    if packet.get("讨论回看"):
        route["review"]=packet["讨论回看"]
    if packet.get("预览未显示全的原文"):
        route["expanded"]=list(packet["预览未显示全的原文"])
    memory = {k:plan.get(k) for k in ("goal","goal_ref","view","change","focus","next","premise","alternatives") if plan.get(k)}
    if plan.get("local_action"):
        memory={}
    if packet.get("本轮共同任务"):
        memory["round_task"]=packet["本轮共同任务"]
        memory["round_action"]=packet.get("本轮行动","")
    return dict(form="turn-evidence/1", game=m.game_id, key=m.key, rev=m.event.rev,
                before_sha=digest(m.before), text=m.message["text"], release_sha=digest(m.message["text"]),
                actor=turn.view.seat, stage=turn.view.stage, scene=turn.view.scene, task=turn.view.task,
                audience=turn.view.audience, peer=turn.view.peer, roles=turn.view.roles, route=route,
                strategy=index.get("strategy",index.get("delivery",index.get("engine",""))),
                delivery=row["delivery"], voice=row["agent"]["voice"], kind=row["kind"],
                local=plan.get("local_action",""), fallback=row.get("fallback",[]),
                plan_text=plan["content"], plan_sha=row["decision_sha"],
                used=used, self_report=declaration(turn), attempts=attempts, rows=rows, conditions=links,
                protect=packet.get("protect",[]), goals=packet.get("objectives",[]),
                previous=packet.get("notes",[]), memory=memory,
                observations=plan.get("observations",[]), original=originals(turn))


def originals(turn):
    """A printed attachment is not the model's own claim even on a model turn."""
    plan = turn.plan
    text = turn.moment.message["text"]
    docs = list(plan.get("documents",()))
    passage=plan.get("passage")
    if passage:
        page=turn.view.rows[passage["ref"]]["text"]
        lines=page.splitlines(keepends=True)
        start=sum(map(len,lines[:passage["start"]]))
        body="\n".join(page.splitlines()[passage["start"]:passage["stop"]])
        require(digest(body)==passage["sha"] and page.startswith(body,start),"附录转写无法精确定位")
        docs.append(dict(ref=passage["ref"],label=passage["label"],text=body,offset=start))
    if plan.get("local_action")=="show_page":
        docs += [dict(ref=k) for k in plan["using"]]
    results = []
    # Scan from the end to avoid attributing a repeated excerpt in the
    # generated comment to the attachment.
    end = len(text)
    for doc in reversed(docs):
        key = doc["ref"]
        original=turn.view.rows[key]["text"]
        body=doc.get("text",original)
        offset=doc.get("offset",0)
        require(original.startswith(body,offset),"附录与来源不一致")
        at = text.rfind(body,0,end)
        if at >= 0 and body:
            header="【"+doc["label"]+"】\n" if doc.get("label") else ""
            title_at=at-len(header)
            require(title_at>=0 and text[title_at:at]==header,"程序附页标题不符")
            results.append(dict(source=key,start=at,end=at+len(body),offset=offset,title_start=title_at))
            end=title_at
        elif doc.get("label"):
            require(False,"程序附页正文不符")
    return list(reversed(results))


def speech_prefix(turn):
    """Verbatim model-authored prefix before any program title or copied attachment."""
    message=turn.moment.message["text"]
    first=min((o["title_start"] for o in originals(turn)),default=len(message))
    if turn.plan.get("documents"):
        comment=turn.plan["comment"]
        require(message[:first]==comment+("\n" if comment else ""),"正文与附录分界不符")
        return comment
    return message[:first].removesuffix("\n") if first<len(message) else message
