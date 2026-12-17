"""Run one engine-authorized action. Never expose bids or pending beliefs to a player."""
from __future__ import annotations

from .. import game
from ..agenda import propose, signal
from ..common import Invalid, bounded
from ..view import append_speech, project
from . import CURRENT, NATIVE, PILOT, VERSION, invitations, player, ground, situation
from .sharing import impasse, review_cards
from .issues import INACTIVE, shortlist
from .policy import config
from .records import shared_clues
from .discussion import DISCUSSIONS, FOCUSED, HOSTED, MORE, _short_request, portrait_request, resolve, relevant_pages
from .turn import produce, vote
from .delivery import PLAYER as DELIVERY, CONTRACTS


def bid(view, version=VERSION, interaction=""):
    last = view.last
    seat = view.seat
    since = next((n for n, m in enumerate(reversed(view.channel)) if m["actor"] == seat), len(view.channel)+1)
    # A new report, a correction or an unused card tied to the current line can
    # warrant a second unsolicited turn. Merely owning a card cannot.
    key = last["id"] if last else ""
    offers = list(propose(view, memory=False, updated=True))
    if interaction in ("records-v1",*DISCUSSIONS):
        shared=shared_clues(view)
        offers=[o for o in offers if not shared.intersection(o.ids)]
    opportunity = max((o.score for o in offers if key in o.ids and len(o.ids) > 1
                       and (version not in (VERSION,CURRENT,NATIVE) or o.kind != "前后说法")), default=0)
    follow = last and last["actor"] != seat and any(
        key in i["signals"] and (version == PILOT or i["status"] not in INACTIVE)
        for i in shortlist(view))
    parts = dict(wait=min(since, 6)*.67, named=18 if last and signal(view)==seat else 0,
                 repeat=-20 if last and last["actor"]==seat else 0, follow=3 if follow else 0,
                 linked=round(min(6, opportunity), 3),
                 initiative=round(min(3, offers[0].score), 3) if offers else 0)
    if version in (CURRENT,NATIVE) and not interaction and last and not signal(view):
        stuck = impasse(view)
        if stuck:
            parts["unused_card"] = 2.5 if review_cards(view,stuck) else 0
    return round(sum(parts.values()), 3), parts


def choose(case, state, requested, peer, optional, *, interaction="", legacy_routing=False,
           routing=None):
    if routing is None:
        routing=state.get("routing_version",invitations.VERSION)
    if routing not in invitations.VERSIONS:
        raise Invalid("无法复原此接话版本。")
    scoped = state.get("agent_engine")==NATIVE and not legacy_routing
    if scoped and not peer:
        invite = invitations.active(state["messages"],state["stage"],state["human"],case["roles"],version=routing)
        if invite and invite.pending and (not requested or requested in invite.pending):
            why = invite.selection(optional)
            if requested:
                why["reason"]="玩家点名"
            return project(case,state,requested or invite.pending[0]), why
        if invite and len(invite.seats)>1 and optional and not requested:
            return None, "点到的同桌都已发言。"
        if not requested and (exchange:=player.exchange(state,optional)):
            seat,why=exchange
            return project(case,state,seat), dict(why,routing=routing)
    if requested or peer:
        view, why = game.choose(case, state, requested, peer)
    else:
        view, why = _free_floor(case, state, optional, interaction, scoped,
                                autonomous=scoped and routing in invitations.AUTONOMOUS,
                                floor=scoped and routing in (invitations.FLOOR,invitations.RESPONSIVE),
                                responsive=scoped and routing==invitations.RESPONSIVE)
    if scoped and view is not None:
        why["routing"]=routing
    return view, why


def _free_floor(case, state, optional, interaction, scoped, *, autonomous=False, floor=False, responsive=False):
    views = [project(case, state, s) for s in case["roles"] if s != state["human"]]
    last = views[0].last
    auto = optional and last and last["actor"] != state["human"]
    # The writer and the moderator must agree who was asked, including on
    # role-play tables. Phone-specific bids still apply only on those tables.
    reader = interaction in DISCUSSIONS
    reply = resolve(views[0],interaction,scoped=scoped) if reader or state.get("agent_engine")==NATIVE else None
    if (responsive and last and last["actor"]!=state["human"] and not last["target"]
            and reply and (not reply.target or reply.route in ("追问前句","称呼"))):
        from .opportunities import volunteer
        offer=volunteer(views,state["human"],reader)
        if offer:
            name,reason=offer
            if name!=state["human"]:
                speaker=next(v for v in views if v.seat==name)
                return speaker,dict(reason=reason,request=last["id"],optional=optional)
            if auto and reason=="请求核对":
                return None,"有人在等你核对。"
    reopened=False
    if floor and last and last["actor"]!=state["human"] and reply.target!=state["human"]:
        original=reply
        reply=invitations.open_reply(reply,last)
        reopened=reply!=original
    if reply and reply.target and reply.target != state["human"] and (not auto or last["target"]):
        addressed = next(v for v in views if v.seat == reply.target)
        return addressed, dict(reason=reply.route, optional=optional, request=reply.request, anchor=reply.anchor)
    if auto and (last["target"] if reply else signal(views[0])) == state["human"]:
        return None, "有人在等你接话。"
    if reply and auto:
        # Once a direct exchange has been answered, no automatic third speaker
        # unless the answer actually hands them the floor. Manual listening stays open.
        turn = next((t for t in reversed(state["turns"]) if t["id"] == last["id"] and not t["peer"]), None)
        prior = turn and turn["input"].get("reply")
        # An open question can produce a lead worth contesting. The next seat
        # must still clear the existing bid threshold on its own visible evidence.
        open_lead=(autonomous and prior and not prior["target"] and not last["target"]
                   and turn["input"].get("delivery")==DELIVERY
                   and turn["plan"].get("next") and turn["plan"].get("view")
                   and turn["plan"].get("change") in ("新建","跟进"))
        if prior and not open_lead and (prior["kind"] != "接话" or prior["target"]):
            return None, "这句已经有人回答了。"
    bids = []
    roll_call = (interaction in FOCUSED and last and last["actor"]==state["human"]
                 and MORE.fullmatch(_short_request(last["text"]))
                 and portrait_request(views[0],last["text"]))
    for view in views:
        score, parts = bid(view, state.get("agent_engine", VERSION), interaction)
        if reader or scoped:
            # Historical offers and time spent waiting are tie breakers for
            # questions. Never let a bare mention outvote a real addressee.
            parts["named"] = 0
            if floor and last and last["actor"]!=state["human"]:
                recent=[m for m in view.channel[-3:] if m["stage"]==view.stage]
                if len(recent)==3 and all(m["actor"]!=state["human"] for m in recent):
                    speakers={m["actor"] for m in recent}
                    if len(speakers)==2 and view.seat not in speakers:
                        parts["new_voice"]=3
            if (reader and responsive and state.get("strategy")==situation.CROSSCHECK
                    and last and last["actor"]==state["human"] and not reply.target):
                from .opportunities import unused_address
                if unused_address(view):
                    parts["inventory"]=5
            if reader and reply.kind != "接话":
                best = relevant_pages(view, reply)
                parts["evidence"] = round(min(6, best[0][0]),3) if best else 0
                parts["wait"] = round(parts["wait"] * .15, 3)
                parts["initiative"] = 0
            if roll_call and not any(m["actor"]==view.seat and m["stage"]==view.stage for m in view.channel):
                parts["first_impression"] = 12
            score = round(sum(parts.values()),3)
        if auto and (parts["repeat"] or not (parts["named"] or parts["follow"] or parts["linked"] >= 3)):
            continue
        bids.append((score, view, parts))
    if not bids:
        return None, "这会儿没人有新的补充，你可以接着说。"
    score, view, parts = max(bids, key=lambda b: b[0])
    result=dict(reason="角色竞选", score=score, parts=parts, optional=optional)
    if reopened:
        result["open_floor"]=True
    return view,result


def writer_settings(case, view, version, interaction, selection, *, delivery=DELIVERY, grounding=ground.VERSION,
                    state=None):
    """Reuse the same public invitation and routing version during offline replay."""
    settings=config(case,view.seat,version,interaction=interaction)
    if state:
        # Replay the original acceptance rule even after the website upgrades.
        if state.get("site_release") in ("v4.4.7",):
            settings["speech_review"]=True
        if state.get("strategy"):
            settings["strategy"]=state["strategy"]
        if "round_tasks" in state:
            settings["round_task"]=state["round_tasks"][view.stage-1]
        if state.get("reading_version") and case["id"]=="july21" and interaction==HOSTED:
            settings["reading_version"]=state["reading_version"]
    if version==NATIVE and delivery:
        if delivery not in CONTRACTS:
            raise Invalid("未知的发言协议。")
        settings["delivery"]=delivery
        if delivery==DELIVERY and grounding:
            ground.configure(view,settings,grounding)
        if delivery==DELIVERY and selection.get("reason")=="核对回话":
            settings["return_to_lead"]=selection["anchor"]
    if version==NATIVE and settings.get("interaction")==HOSTED:
        from .passages import VERSION as publication
        settings["publication"]=publication
    if selection.get("routing") in invitations.VERSIONS:
        settings["scoped_routing"]=True
        if selection.get("routing") in (invitations.FLOOR,invitations.RESPONSIVE) and selection.get("open_floor"):
            settings["open_floor"]=True
        if (selection.get("routing")==invitations.RESPONSIVE and
                selection["reason"] in ("请求核对","回应质疑","补充核对")):
            settings["opportunity"]=selection["reason"]
        if selection.get("invited"):
            settings["invitation"]=selection
    return settings


def advance(case, state, action, *, gateway=None, label="game", checkpoint=None, interaction="", dialogue_version=None, think=False, delivery=DELIVERY):
    op = action.get("type") if isinstance(action, dict) else None
    version = state.get("agent_engine", VERSION)
    if dialogue_version is not None:
        if version!=CURRENT or dialogue_version!=NATIVE or op not in ("say","step"):
            raise Invalid("该局不支持所选的接话版本。")
        version=dialogue_version
    if state["mode"] == "live" and op == "say" and (interaction in DISCUSSIONS or version==NATIVE):
        # Only the explicit UI target is authoritative. Resolve the text once
        # at response time, so a character mentioned in a list cannot seize it.
        return game.apply(case, state, action, infer_target=False)
    if state["mode"] != "live" or op not in ("step", "count"):
        return game.apply(case, state, action, gateway=gateway, label=label, checkpoint=checkpoint)
    current = game.observe(case, state)
    if op not in current["actions"]:
        raise Invalid("这一步已经完成或尚未开放，请刷新后再试。")
    if op == "step":
        peer = bounded(action.get("peer", ""), 18, empty=True)
        requested = bounded(action.get("seat", ""), 18, empty=True)
        optional = action.get("optional", False)
        if type(optional) is not bool:
            raise Invalid("请用布尔值指定自动续听。")
        if version==NATIVE and interaction in DISCUSSIONS:
            interaction=HOSTED
        routing=dict(state,agent_engine=version) if dialogue_version else state
        view, why = choose(case, routing, requested, peer, optional,interaction=interaction,
                           routing=None if delivery==DELIVERY else invitations.PREVIOUS)
        if view is None:
            return dict(current, yield_reason=why)
        settings=writer_settings(case,view,version,interaction,why,delivery=delivery,state=state)
        if type(think) is not bool or (think and version!=NATIVE):
            raise Invalid("深度思考只支持新版接话。")
        if think:
            settings["think"]=True
        turn = produce(view, settings, gateway, label, checkpoint,player=state["human"])
        msg = append_speech(state, view.seat, view.peer, turn["text"], target=turn["plan"]["to"])
        state["turns"].append(dict(turn, id=msg["id"], selection=why))
    else:
        voters = {b["seat"] for b in [state["ballot"], *state["votes"]]}
        seat = next(s for s in case["roles"] if s not in voters)
        view = project(case, state, seat)
        current_ballot=(version==NATIVE or (version==CURRENT and any(
            t.get("input",{}).get("delivery")==DELIVERY for t in state["turns"])))
        protocol=player.CONTEXTUAL if current_ballot else None
        if state.get("strategy") in situation.TURNS:
            protocol=player.UNAIDED
        if case.get("response"):
            protocol=case["response"]
        elif (protocol==player.UNAIDED and interaction!=HOSTED and
              not set(case["options"]).intersection(case["roles"])):
            protocol=player.CAUSE
        result = vote(view, config(case, seat, version), case["options"], case["question"], gateway, label,
                      protocol=protocol,phone=interaction==HOSTED, strategy=state.get("strategy"))
        if interaction == HOSTED:
            result["reader"] = HOSTED
        state["votes"].append(result)
        state["closed"] = len(voters) + 1 == len(case["roles"])
    state["rev"] += 1
    return game.observe(case, state)
