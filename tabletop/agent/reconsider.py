"""Rebuild a seat's reading aids from the evidence actually in the request.

Pointers carry no verdict. An objection, a concession and a second witness
are all different events. None closes a question automatically.
"""
import re

from ..common import compact
from ..retrieval import tokens
from .discussion import spoken, QUOTED
from .delivery import _bubbles


INVENTORY = re.compile(r"还有|哪些|都有谁|有没有|找找|全[部列]|所有|列[出一]|叫什么|昵称|称呼|名字|提到过")
COMPARE = re.compile(r"完整|串起来|理一理|结案|交卷|投谁|更像|最有可能|怎么解释|说不通|矛盾|你们觉得|总结")
DISPUTE = re.compile(r"[？?]|矛盾|说不通|不一定|不代表|反过来|凭什么|可[是你]|但[是你]|没[有看见]|不认|不同意|难道|谁说|为什么")


def _words(row):
    return QUOTED.sub("",spoken(row["text"]))


def pairs(lines,seat):
    """Candidate conversational contrasts, with an explicit quote preferred.
    No inference about agreement, sincerity or the subject of a quotation.
    """
    by_id={m["id"]:m for m in lines}
    candidates=[]
    for i,m in enumerate(lines):
        if not i:
            continue
        prev=by_id.get(m.get("quote")) or lines[i-1]
        if prev["actor"]==m["actor"]:
            continue
        if not m.get("quote") and not DISPUTE.search(_words(m)):
            continue
        candidates.append((prev["actor"]==seat or m["actor"]==seat,[prev["id"],m["id"]]))
    # Reserve a place for an older exchange involving me even after others speak.
    own=next((pair for mine,pair in reversed(candidates[:-1]) if mine),None)
    rows=[pair for _,pair in candidates[-2:]]
    return [own,*rows] if own and own not in rows else rows


def crosscheck(lines,packet):
    """One recent utterance per other speaker and its lexical neighbours.
    Original text stays in history. A match conveys no claim of identity."""
    pages=[p for p in packet["materials"] if p["kind"] in ("memory","card","clue")]
    seen={packet["you"]}
    matches={}
    for m in reversed(lines[:-1]):
        if m["actor"] in seen:
            continue
        words=set(tokens(m["text"]))
        ranked=sorted(((len(words.intersection(tokens(p["text"]))),p["id"]) for p in pages),
                      key=lambda r:-r[0])
        related=[k for n,k in ranked[:2] if n>=2]
        if related:
            matches[m["id"]]=related
            seen.add(m["actor"])
    return matches


GAP=re.compile(r"没(?:有)?(?:人|谁|亲眼|目击|看|见|法|证据|定|认|实锤)|不能(?:定|硬|直接|证明)|还(?:缺|差|不|需)|缺口|悬着|先空|不清楚|不好说|不确定|得看")


def repeated_gap(lines):
    """Surface recurring uncertainty about overlapping phrases, not a solution.
    Only after different speakers have returned to it. A new question comes first.
    """
    if not lines or re.search(r"[？?]|请问|帮我|给我|哪页",_words(lines[-1])):
        return []
    mentions=[]
    for m in lines[-6:]:
        for clause in re.split(r"[。；！？\n]",_words(m)):
            if GAP.search(clause):
                terms={t for t in tokens(GAP.sub("",clause)) if len(t)>1}
                mentions.append((m,terms))
    for m,terms in reversed(mentions):
        if m is not lines[-1]:
            continue
        for prior,other in reversed(mentions):
            if prior["actor"]!=m["actor"] and len(terms&other)>=2:
                return [prior["id"],m["id"]]
    return []


def review(view,packet,limit,*,align=False,revisit=False,initiative=False,calendar=False,reading=None):
    # In a whisper "peer" is relative to its author, not to the reading seat.
    lines=[m for m in packet["history"] if m["stage"]==view.stage
           and (not view.peer and not m["peer"] or
                view.peer and {m["actor"],m["peer"]}=={view.seat,view.peer})]
    if not lines:
        return
    incoming=packet.get("本轮来话",{}).get("原话","")
    query=QUOTED.sub("",spoken(incoming))
    shared=len({m["actor"] for m in lines})>=min(3,len(view.audience))
    late=view.stage>1 and shared and len(lines)>=2*len(view.audience)
    compare=bool(COMPARE.search(query)) or late
    pointers=pairs(lines,view.seat)
    info={}
    if initiative:
        from .opportunities import revisit as recall
        if earlier:=recall(lines,calendar=calendar):
            info["先前提到的疑点"]=earlier
    if compare:
        info["讨论进展"]="有人请综合判断" if COMPARE.search(query) else "本轮已有多轮来回"
    if pointers and (compare or len(lines)>2):
        info["可对照的来回"]=pointers
    if align and (compare or pointers) and (related:=crosscheck(lines,packet)):
        info["说法与材料有相同字词"]=related
    if revisit and late and (gap:=repeated_gap(lines)):
        info["反复提到的疑点"]=gap
    if reading and "聊天索引" in packet:
        from .opportunities import inventory_query,known_addresses,new_address
        if inventory_query(query):
            # Recompute only from this writer's received, quotable lines.
            # Never forward a bid, private detail or a preferred solution.
            known=known_addresses(view.roles,lines)
            ids=[k for p in packet["materials"] if p["owner"]==view.seat
                 for k,_,body,_ in _bubbles(p) if k in packet.get("可出示",{}) and new_address(body,known)]
            if ids:
                info={"待核称呼所在行":ids}
    if info and len(compact(dict(packet,讨论回看=info)))<=limit:
        packet["讨论回看"]=info
    if "聊天索引" not in packet or not (INVENTORY.search(query) or "待核称呼所在行" in info):
        return
    # The short picker favours the beginnings of posts. Restore every cut
    # passage verbatim when possible, never match a predetermined person.
    snippets=packet.get("可出示",{})
    truncated={key:body for p in packet["materials"] for key,_,body,_ in _bubbles(p)
               if key in snippets and body not in snippets[key]}
    if truncated and len(compact(dict(packet,预览未显示全的原文=truncated)))<=limit:
        packet["预览未显示全的原文"]=truncated


def guide(phone,packet,*,compare=False):
    review=packet.get("讨论回看",{})
    text=" 同一条推断里的前提要对得上。"
    if phone:
        text+=" 找人或查漏时，正文里顺带提到的称呼也算线索。说没有前扫一遍各类原文，分清没提过、没显示账号和还没认出是谁。"
    else:
        text+=" 当事人会为自己辩解。没亲眼看见也能推断，听完看对方解释了什么、什么还说不通。"
    if compare:
        if not phone:
            text+=" 按你的处境挑想说的，别为解释一个细节把想藏的事全交代了。"
        if review.get("说法与材料有相同字词"):
            text+=" 把同桌说过的和手上原文合起来试试，字面相似不代表同一件事。两边同时成立吗？碰到矛盾可以直接说给大家听。"
        if review.get("反复提到的疑点"):
            text+=" 大家卡在同一处了。试着倒推：如果当事人的解释全是真的，眼前的结果怎么来的？拿另一种经过比一比，挑你最信的说说理由。已说定的部分不用复述。"
        elif review.get("讨论进展"):
            text+=" 聊到这儿可以试着定个最说得通的版本。换个说法或拿掉一句可疑的证词，还有什么解释得通？不必等本人承认。只说最值得接的一点，问细节仍先答。"
        return text
    if review.get("可对照的来回"):
        text+=" 可以回看之前的分歧，想想新说法有没有独立依据，值得再追的可记进 ideas。"
    if review.get("讨论进展"):
        text+=" 话题合适时给个倾向，哪种经过更能解释现有细节？不用等谁认账，也可以推翻旧猜想。直接问细节仍先答细节。"
    return text
