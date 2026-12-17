"""The state machine shared by browser, protocol players and simulations.

Mutations run on a private working copy. The store publishes it atomically after success.
No vote, private note or developer evaluation is in a View.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import secrets

from . import deal, checkpoints
from .agenda import address, bid
from .cases import catalog_entry, SHEETS, ROLE_SHEET
from .common import Invalid, bounded, digest
from .perform import live_turn, ballot
from .view import append_speech, material, project, visible_messages


def new_game(case, human, mode, *, seed=None):
    if mode not in ("live","practice") or human not in case["roles"]:
        raise Invalid("请选择有效的席位和模式。")
    if seed is not None and type(seed) not in (str,int):
        raise Invalid("重放种子需为整数或字符串。")
    return dict(format=3, case=case["id"], edition=digest(case), seats=list(case["roles"]),
                mode=mode, human=human,
                stage=1, opened=False, closed=False, ballot=None, votes=[],
                messages=[], draws=[], turns=[], rev=0,
                seed=secrets.token_hex(16) if seed is None else str(seed))


def same_script(case, state):
    # Standard JSON object hashes are order independent. Seating order matters
    # to bidding ties, dealing and ballots, so pin it explicitly on new games.
    names=list(case["roles"])
    return (case["id"]==state["case"] and state["edition"]==digest(case)
            and state.get("seats",names)==names)


def phase(case, state):
    if state["closed"]:
        return "closed"
    if state["ballot"]:
        return "voting"
    if not state["opened"]:
        return "reading"
    if deal.active(case,state):
        return "draw"
    return "talk"


def player_key(msg, human):
    if not msg["peer"]:
        return msg["id"]
    other=msg["actor"] if msg["actor"]!=human else msg["peer"]
    return other+"/"+msg["id"]


def sheet(seat,answers):
    reason="\n".join(mark+(a or "未作答") for mark,a in zip("①②③",answers))
    return dict(seat=seat,choice="分项还原",reason=reason,answers=answers)


def public_result(case, state):
    if not state["closed"]:
        return None
    votes=[state["ballot"], *state["votes"]]
    if case.get("response") in SHEETS:
        practice=state["mode"]=="practice"
        return dict(votes=[{k:v[k] for k in ("seat","choice","reason","answers")} for v in votes],
                    majority=None,tally={},answer=case["answer"],practice=practice,
                    resolution=("演练只记录你的答卷。" if practice else "各席在揭晓之前独立作答。")
                    +("先对照各席的说法，再看节选还原。本桌不自动判分。" if case["response"]==ROLE_SHEET
                      else "按题对照各自的判断，再看原作复盘。本桌不自动判分。"))
    counts=Counter(v["choice"] for v in votes if v["choice"] in case["options"])
    majority=next((k for k,v in counts.items() if v*2>len(case["roles"])),None)
    practice=state["mode"]=="practice"
    if practice:
        note="演练中只有你交票，本桌不计多数。"
    elif majority:
        note=f"「{majority}」得到 {counts[majority]} / {len(votes)} 票，成为本桌的多数判断。"
    else:
        note=f"没有选项达到过半所需的 {len(case['roles'])//2+1} 票。本桌以各自的判断结案。"
    if case["answer"].get("endings"):
        note+=("投票只记录选择，未判定秘密是否揭开。请对照剧本中的结局条件。"
               if majority else "本桌未自动选定剧情分支。下方保留作者写的各个结局供对照。")
    return dict(votes=[{k:v[k] for k in ("seat","choice","reason","confidence","doubt") if k in v} for v in votes],
                majority=majority,tally=dict(counts),resolution=note,answer=case["answer"],practice=practice)


def observe(case, state):
    seat=state["human"]
    i=state["stage"]
    s=case["stages"][i-1]
    mode=phase(case,state)
    messages=visible_messages(state,seat)
    # Annotate only messages already in this player's projection. The stored
    # text, AI context, private action metadata and old receipts stay untouched.
    local={(t["seat"],t["peer"],t["id"]):a for t in state["turns"]
           if (a:=t.get("plan",{}).get("local_action"))}
    passages={(t["seat"],t["peer"],t["id"]):t["plan"] for t in state["turns"]
              if any(t["plan"].get(k) for k in ("passage","documents","reported"))}
    def display(m):
        item=dict(m,key=player_key(m,seat))
        if action:=local.get((m["actor"],m["peer"],m["id"])):
            item["presentation"]={"show_page":"transcript","align_shared":"alignment"}.get(action,"clarification")
        plan=passages.get((m["actor"],m["peer"],m["id"]))
        if plan and plan["content"]==m["text"]:
            from .agent import delivery, passages as legacy
            if plan.get("passage"):
                if segment:=legacy.visible(plan):
                    item["passage"]=segment
            else:
                item.update(delivery.visible(plan))
        return item
    quota=deal.quota(s)
    drawn=len([d for d in state["draws"] if d["seat"]==seat and d["stage"]==i])
    sources=list(material(case,state,seat,include_scans=True))
    for row in sources:
        if "scan" in row:
            row["scan"]=True
    actions=dict(reading=["start"],draw=["draw","draw_all"],talk=["say","step",
                 "next" if i<len(case["stages"]) else "solve"],voting=["count"],closed=[])
    if checkpoints.offered(case,state):
        actions["talk"].append("checkpoint")
    result=dict(rev=state["rev"],case=catalog_entry(case),human=seat,mode=state["mode"],
                phase=mode,stage=i,scene=s["name"],prompt=s["prompt"],
                stages=[{"name":x["name"],"quota":deal.quota(x)} for x in case["stages"]],
                actions=actions[mode],materials=sources,
                messages=[display(m) for m in messages],
                draw=dict(quota=quota,count=drawn,hint=s.get("hint",""),options=
                          deal.choices(case,state) if mode=="draw" else []),
                options=case["options"] if i==len(case["stages"]) else [],
                voted=len(state["votes"]),result=public_result(case,state))
    if i==len(case["stages"]) and case.get("reading")=="original":
        result["case"]["question"]=case["question"]
    return deepcopy(result)


def choose(case, state, requested="", peer=""):
    """No omniscient judge. Choose among bids, subject to an explicit invitation."""
    human=state["human"]
    candidates=[s for s in case["roles"] if s!=human]
    if (requested and requested not in candidates) or (peer and peer not in candidates):
        raise Invalid("请选择同桌的其他角色。")
    if peer and requested and peer!=requested:
        raise Invalid("私聊只能让对方回应。")
    if peer or requested:
        view=project(case,state,peer or requested,human if peer else "")
        return view,{"reason":"私聊" if peer else "玩家点名"}
    bids=[]
    for seat in candidates:
        view=project(case,state,seat)
        score,parts=bid(view,updated=True)
        bids.append((score,view,parts))
    score,view,parts=max(bids,key=lambda item:item[0])
    return view,dict(reason="角色竞选",score=score,parts=parts)


def _step(case,state,action,gateway,label,checkpoint):
    peer=bounded(action.get("peer",""),18,empty=True)
    requested=bounded(action.get("seat",""),18,empty=True)
    view,why=choose(case,state,requested,peer)
    if state["mode"]=="live":
        turn=live_turn(view,gateway,label,checkpoint=checkpoint,policy="board",framed=True,paced=True,continuity=True)
    else:
        from .practice import rehearse
        turn=rehearse(case,view)
    turn["selection"]=why
    target=turn["plan"]["to"]
    msg=append_speech(state,view.seat,view.peer,turn["text"],target=target)
    turn["id"]=msg["id"]
    state["turns"].append(turn)


def _say(case,state,action,*,infer_target=True):
    human=state["human"]
    peer=bounded(action.get("peer",""),18,empty=True)
    target=bounded(action.get("target",""),18,empty=True)
    text=bounded(action.get("text"),1100)
    quote=bounded(action.get("quote",""),24,empty=True)
    if peer and target and peer!=target:
        raise Invalid("私聊的接话人应是对方。")
    for other in (peer,target):
        if other and (other==human or other not in case["roles"]):
            raise Invalid("请选择同桌的其他人。")
    target=peer or target or (address(text,case["roles"],human) if infer_target else "")
    append_speech(state,human,peer,text,target=target,quote=quote,cite=action.get("cite"))


def _count(case,state,gateway,label):
    # Seal the human ballot first. Only the same pre-vote dialogue goes to each NPC.
    voters={b["seat"] for b in [state["ballot"],*state["votes"]]}
    if state["mode"]=="practice":
        state["closed"]=True
        return
    seat=next(s for s in case["roles"] if s not in voters)
    view=project(case,state,seat)
    vote=ballot(view,case["options"],case["question"],gateway,label)
    state["votes"].append(vote)
    if len(voters)+1==len(case["roles"]):
        state["closed"]=True


def apply(case, state, action, *, gateway=None, label="game", checkpoint=None, infer_target=True):
    if not isinstance(action,dict) or not isinstance(action.get("type"),str):
        raise Invalid("缺少动作。")
    op=action["type"]
    if op not in observe(case,state)["actions"]:
        raise Invalid("这一步已经完成或尚未开放，请刷新后再试。")
    if op in ("start","next"):
        if op=="next":
            state["stage"]+=1
        state["opened"]=True
        deal.auto(case,state)
    elif op=="draw":
        deal.draw(case,state,bounded(action.get("pool"),40))
        deal.auto(case,state)
    elif op=="draw_all":
        deal.auto(case,state,include_human=True)
    elif op=="say":
        _say(case,state,action,infer_target=infer_target)
    elif op=="step":
        _step(case,state,action,gateway,label,checkpoint)
    elif op=="checkpoint":
        checkpoints.publish(case,state,action.get("section"),action.get("confirm"))
    elif op=="solve":
        if case.get("response") in SHEETS:
            raw=action.get("answers")
            if not isinstance(raw,list) or len(raw)!=len(case["options"]):
                raise Invalid("请按原题分项填写答卷。")
            answers=[bounded(x,1400,empty=True) for x in raw]
            if not any(answers):
                raise Invalid("至少写下一项判断。暂时没想通也可以写下疑点。")
            state["ballot"]=sheet(state["human"],answers)
        else:
            choice=bounded(action.get("choice"),80)
            if choice not in case["options"]:
                raise Invalid("请选择一项结案判断。")
            state["ballot"]=dict(seat=state["human"],choice=choice,
                                 reason=bounded(action.get("reason",""),1400,empty=True))
        if state["mode"]=="practice":
            state["closed"]=True
    elif op=="count":
        _count(case,state,gateway,label)
    state["rev"]+=1
    return observe(case,state)
