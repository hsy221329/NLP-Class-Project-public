"""A private decision and a separate public realization. The speaker sees a release, not the book."""
from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher

from . import prompts
from .agenda import SLOT, bid, select
from .common import Invalid, digest, unique_keys
from .delivery import VOICE_TIGHT,close_packet,drift
from .view import View
from .working import POLICIES as MEMORY_POLICIES

MOVES = ("回应","补充","对照","追问","改口","保留","误导","推断")
STANCES = ("待查","起疑","缓解","印证","修正")


class Rejected(Invalid):
    """No unvalidated draft may enter dialogue or the next turn's memory."""
    def __init__(self, message, trace):
        super().__init__(message)
        self.trace = trace


def parse(raw):
    try:
        result=json.loads(raw,object_pairs_hook=unique_keys)
    except (ValueError,TypeError,RecursionError):
        raise ValueError("未返回完整 JSON") from None
    if not isinstance(result,dict):
        raise ValueError("请仅返回 JSON 对象")
    return result


def field(p, key, limit, empty=False):
    s=p.get(key)
    if (not isinstance(s,str) or not empty and not s.strip() or len(s)>limit or
            any(unicodedata.category(c) in ("Cs","Cc") for c in s.strip() if c not in "\n\t")):
        raise ValueError(f"{key} 需要{'可空的' if empty else '非空的'}短文本，限 {limit} 字")
    return s.strip()


def refs(p, key, allowed, lo=1, hi=5):
    r=p.get(key)
    if not (isinstance(r,list) and lo<=len(r)<=hi and
            all(isinstance(i,str) and i in allowed for i in r) and len(set(r))==len(r)):
        raise ValueError(f"{key} 需引用本次实收的 {lo} 到 {hi} 个不同原文编号")
    return list(r)


def guard(view, text, *, shareable=False):
    flat=re.sub(r"[\W_]+","",unicodedata.normalize("NFKC",text))
    for lock in view.locks:
        if any(re.search(lock["pattern"],t,re.I) for t in (text,flat)):
            raise ValueError("触发保密项："+lock["label"]+"。保留这部分，换一个安全细节。")
    mentioned=re.findall(r"(?<![a-zA-Z0-9])(?:[BCDFWL][1-9]\d*)(?![a-zA-Z0-9])",text)
    invented_id=any(not any(re.search(r"(?<![a-zA-Z0-9])"+code+r"(?![a-zA-Z0-9])",r["text"])
                            for r in view.rows.values()) for code in mentioned)
    if invented_id or re.search(r"opportunities|next_areas|public_meaning|[ぁ-ヿ]",text):
        raise ValueError("不能朗读材料编号、字段或夹杂无关文字")
    if any(len(text)>=56 and text in r["text"] for r in view.material
           if r["kind"]=="rule" or (r["kind"]=="memory" and not shareable)):
        raise ValueError("不要整段照读角色本")


def unlinked_copy(view, plan, text):
    """Flag a distinctive copied span, not a paraphrase or a semantic verdict."""
    if not plan.get("skipped"):
        return
    rows=view.rows
    pool=[rows[i]["text"] for i in plan["using"]]
    for key in plan["skipped"]:
        source=rows[key]["text"]
        for j in range(len(source)-4):
            span=source[j:j+5]
            if span not in text or len(re.findall(r"\w",span))<4:
                continue
            # Quoting a source can add a closing quote after a shared name.
            # Strip only quotation marks on the outside of this match. A
            # different word or number must still be supported by a citation.
            compare = span.strip('“”‘’「」『』"') if plan.get("quote_edges") else span
            if not any(compare in s for s in pool):
                raise ValueError("引用卡片 "+key+" 时请把它加入相应分句 refs，或删掉对应部分。")


def release_units(view, index, plan, p):
    units=p.get("units")
    rows=view.rows
    if not isinstance(units,list) or not 1<=len(units)<=3:
        raise ValueError("units 需要一到三项")
    clean=[]
    for u in units:
        if not isinstance(u,dict):
            raise ValueError("units 中每项都要有 text、refs")
        item=field(u,"text",195)
        cited=refs(u,"refs",index["received"],hi=4)
        kinds=list(dict.fromkeys(rows[i].get("kind","testimony") for i in cited))
        clean.append(dict(origins=kinds,text=item,refs=cited))
    # An isolated restricted sentence must not silence a separate, safe reply.
    # Preserve rejected units for the post-game audit, never send them to the voice.
    accepted,withheld=[],[]
    for unit in clean:
        try:
            guard(view,unit["text"])
        except ValueError as problem:
            withheld.append(dict(unit,reason=str(problem)))
        else:
            accepted.append(unit)
    if not accepted or (withheld and (plan["move"]=="误导" or plan.get("license") or
            re.match("所以|因此|可见|于是|这就|也就是说|才会|由此|不过|但这样",accepted[0]["text"]))):
        raise ValueError(withheld[0]["reason"])
    clean=accepted
    plan["withheld"]=withheld
    plan["units"]=clean
    plan["using"]=list(dict.fromkeys(i for u in clean for i in u["refs"]))
    plan["content"]="".join(u["text"] for u in clean)
    if len(plan["content"])>215 or len(re.findall(r"[?？]",plan["content"]))>1:
        raise ValueError("本轮内容太多，最多一个问题")


def check_plan(view, index, p, *, quote_edges=False):
    plan={k:field(p,k,n,optional) for k,n,optional in (
        ("topic",30,False),("stance",10,False),("view",110,False),
        ("next",100,True),("seek",45,True),("move",8,False),("to",30,True),
        ("license",8,True))}
    if plan["topic"] not in (*view.roles,SLOT):
        raise ValueError("topic 只填 roles 中的人名或“案情”，其他对象统一归到案情。")
    if plan["stance"] not in STANCES:
        raise ValueError("stance 代表你对案情的判断，只能填待查、起疑、缓解、印证、修正。"
                         "“保留”是发言选择，可填在 move 中。要保守秘密又没有新判断时，stance 填待查。"
                         "是否使用特别许可仍按原规则填 license。")
    if plan["move"] not in MOVES or (plan["to"] and
            (plan["to"] not in view.audience or plan["to"]==view.seat)):
        raise ValueError("move 请按枚举选择，to 只填当前其他听众或空串")
    if plan["seek"] and plan["seek"] not in view.pools:
        raise ValueError("seek 只填下一轮可调查区域，或空串")
    if "continuity" in index and view.permissions:
        choice=plan["license"]
        if not choice or (choice not in ("据实","保留") and choice not in view.permissions):
            raise ValueError("本轮 license 需明确填据实、保留或许可编号。")
        plan["declaration"]=choice
        if choice in ("据实","保留"):
            plan["license"]=""
        else:
            against=field(p,"against",12)
            if (against not in index["received"] or
                    view.rows[against].get("kind") not in {"memory","rule","clue","card"}):
                raise ValueError("若要误导，against 须填一个与此有关的实收角色页或线索编号。")
            plan["against"]=against
    previous=p.get("revises","")
    if (index["policy"] in MEMORY_POLICIES and not index["beliefs"] and
            isinstance(previous,str) and re.fullmatch(r"[DW][1-9][0-9]{0,7}",previous)):
        # An empty table cannot be updated. Preserve the bad link as a trace
        # without introducing a different number of attempts in the ablation.
        plan["discarded_revision"]=previous
        previous=""
    if not isinstance(previous,str) or (previous and previous not in index["beliefs"]):
        raise ValueError("revises 只填 beliefs 中的一个键名或空串")
    # A change of subject is a cross-reference, not permission to overwrite another issue.
    plan["related"]=previous
    plan["revises"]=previous if index["beliefs"].get(previous,{}).get("topic")==plan["topic"] else ""
    release_units(view,index,plan,p)
    plan["based"]=refs(p,"based",index["received"])
    rows=view.rows
    plan["skipped"]=[i for i in index["received"]
                     if rows[i].get("kind") in {"card","clue"} and i not in plan["using"]]
    plan["passed"]=[i for o in index["offers"] for i in o["ids"] if i in plan["skipped"]]
    if plan["license"] and plan["license"] not in view.permissions:
        raise ValueError("请只引用发给你的许可编号。")
    if plan["move"]=="误导" and not plan["license"]:
        raise ValueError("若无明确许可，不可主动编造。可保留自己的隐私，提供安全的真话。")
    # Conversational function (answer, question, ...) and invocation of a permission
    # are orthogonal. A citation is a declaration, not proof the statement complies.
    plan["permission_source"]=view.permissions.get(plan["license"],{}).get("source","")
    if quote_edges:
        plan["quote_edges"]=True
    guard(view,plan["content"])
    unlinked_copy(view,plan,plan["content"])
    check_line(view,{"text":plan["content"]},plan)
    return plan


def speak_packet(view, plan, packet):
    """Strict release boundary. No private assessment, plan label, evidence bank, or hidden rule."""
    recent=[dict(name=m["actor"],text=m["text"]) for m in view.channel[-4:]]
    return dict(you=view.seat,voice=view.voice,hearers=view.audience,prior=recent,
                public_meaning=plan["content"],reply_to=plan["to"],ease_off=packet["ease_off"])


def check_line(view, p, plan=None):
    text=field(p,"text",320)
    guard(view,text)
    if plan:
        unlinked_copy(view,plan,text)
    if (len(re.findall(r"[?？]",text))>1 or re.search(
            r"只问(?:你)?一[个句件]|别绕|说清楚[！!。]|给个解释|少来这套|你最好|别装了|闭嘴|作为(?:一个)?AI|根据系统",text,re.I)):
        raise ValueError("改成同桌朋友之间的正常聊天，最多问一件事")
    if re.search(r"^[（(【*]|^"+re.escape(view.seat)+r"[：:]",text):
        raise ValueError("只说台词，去掉角色名前缀和旁白")
    for m in view.channel[-6:]:
        if m["actor"]==view.seat and SequenceMatcher(None,text,m["text"],autojunk=False).ratio()>.86:
            raise ValueError("与自己的最近发言过于相似")
    return text


def _run(gateway, label, system, packet, check, maximum, temperature, trace):
    current=packet
    for attempt in (1,2):
        raw,receipt=gateway.ask(label+f"/{attempt}",system,current,maximum=maximum,temperature=temperature)
        trace.append(receipt)
        try:
            if receipt.get("finish") not in (None,"stop"):
                raise ValueError("模型输出被截断，请缩短")
            result=check(parse(raw))
        except ValueError as problem:
            receipt["reject"]=str(problem)
            current={**packet,"format_feedback":"上一份未发布。请重新生成完整 JSON。"+str(problem)}
        else:
            return result
    raise Rejected("这次回应没有通过检查，原稿已留在本机。可以让别人先说，或再试一次。",trace)


def live_turn(view: View, gateway, label, *, policy="agenda", checkpoint=None, framed=False, paced=False,
              continuity=False, anchored=False):
    packet,index=select(view,policy,continuity=continuity)
    system=prompts.PLAN
    if framed or paced or continuity:
        from .episode import attention, PLAN, tempo
        packet["attention"]=attention(packet)
        system=PLAN+(tempo(packet) if paced else "")
        if continuity:
            from .continuity import CHOICE, GUIDE
            system+=GUIDE+(CHOICE if view.permissions else "")
    if policy in MEMORY_POLICIES:
        system+=("\n旧判断是你上回的看法，可能有错。unavailable_count 是这轮没带来的依据数。"
                 "先对原话再用，别把自己的猜测说成在场经历。没有旧判断时 revises 务必留空。"
                 "这一轮只接一个最值得查的点。给对方留一句能接得上的话就够了。")
    if anchored:
        from .support import PROMPT,bind
        system+=PROMPT
    def validate(p):
        plan=check_plan(view,index,p)
        if anchored:
            plan["anchors"]=bind(view,plan,p)
        return plan
    trace=[]
    plan=_run(gateway,label+"/plan",system,packet,validate,840,.45,trace)
    # A separate immutable copy can be written by the coordinator before any speech request.
    commitment=dict(seat=view.seat, peer=view.peer, stage=view.stage, input=index,
                    plan=plan, decision_sha=digest(plan), plan_request=trace[-1]["id"])
    if checkpoint:
        checkpoint(commitment)
    release=close_packet(view,plan)
    raw,receipt=gateway.ask(label+"/voice/1",VOICE_TIGHT,release,maximum=300,temperature=.45)
    trace.append(receipt)
    try:
        if receipt.get("finish") not in ("stop",None):
            raise ValueError("表达不完整")
        text=check_line(view,parse(raw),plan)
        fallback=drift(view,plan,text)
    except ValueError as e:
        fallback=[str(e)]
    if fallback:
        text=plan["content"]
    return dict(commitment, text=text, release_sha=digest(release), calls=trace, kind="live",
                fallback=fallback, delivery="guarded")


def ballot(view, options, question, gateway, label):
    from .episode import attention
    packet,index=select(view,"board",continuity=True)
    packet["attention"]=attention(packet)
    trace=[]
    def validate(p):
        choice=field(p,"choice",80)
        if choice not in options:
            raise ValueError("请从 options 中原样选择")
        reason=field(p,"reason",220)
        # Never change a valid vote just because the public explanation is private.
        # Preserve the provider's original in its receipt, not in the returned vote.
        try:
            guard(view,reason)
        except ValueError:
            reason="该席位的理由未通过公开检查，已保留投票。"
        return dict(seat=view.seat,choice=choice,reason=reason,
                    sources=refs(p,"sources",index["received"],hi=4))
    result=_run(gateway,label+"/ballot",prompts.VOTE,dict(packet,options=options,question=question),
                validate,280,.25,trace)
    return dict(result,calls=trace)
