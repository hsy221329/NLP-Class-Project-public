"""Keep questions with possible replies. No semantic answer or contradiction is assumed."""
from __future__ import annotations
from collections import Counter
import re
from .retrieval import affinity

ASK=re.compile(r"[?？]|吗[。！]?$|哪[里儿一段天次个人边把来的]|谁[在把又先去看说]|几[点分]|有没有|怎么回事")
IDENTITY=re.compile(r"我(?:其实|才|就|本来|原来|并不|不)?是[^，。？]{1,16}|醒来|(?:换|变)(?:了|成)(?:一|另|他|她|男|女|别人)")
ADJUST=re.compile(r"说错|记错|搞错|纠正|认错|记岔|改口|我改一下|前面.{0,6}不对")


def exchanges(lines, *, within_channel=False):
    """Map each question to a candidate reply among its next three channel neighbors.

    Pair only within a stage and channel. An unrelated explicit target is not
    an answer. An unaddressed question gets at most one adjacent response.
    """
    if within_channel:
        # A public aside must not evict the next reply in a private thread.
        pairs={}
        for private in (False,True):
            pairs.update(exchanges([m for m in lines if bool(m["peer"])==private]))
        return {m["id"]:pairs[m["id"]] for m in lines if m["id"] in pairs}
    out={}
    for i,q in enumerate(lines):
        if not ASK.search(q["text"]):
            continue
        for m in lines[i+1:i+4]:
            if q["stage"]!=m["stage"]:
                break
            if bool(q["peer"])!=bool(m["peer"]) or q["actor"]==m["actor"]:
                continue
            if q.get("target") and m["actor"]!=q["target"]:
                continue
            if not m.get("target") or m["target"]==q["actor"] or m.get("quote")==q["id"]:
                out[q["id"]]=m["id"]
            break
    return out


def recurring(history):
    # Short exact repetitions only, never decide which fact to believe.
    counts=Counter()
    for m in history[-7:]:
        grams=set()
        for chunk in re.findall(r"[\u3400-\u9fff0-9]{4,}",m["text"]):
            for size in (4,5,6,7,8):
                grams.update(chunk[j:j+size] for j in range(len(chunk)-size+1))
        counts.update(sorted(grams))
    keys=[]
    for term,n in sorted(counts.items(),key=lambda p:(-p[1],-len(p[0]),p[0])):
        if n<2 or len(keys)==4:
            break
        if not any(term in old or old in term or
                   any(term[j:j+3] in old for j in range(len(term)-2)) for old in keys):
            keys.append(term)
    return keys


def reminders(packet):
    history=packet["history"]
    seen={m["id"]:m for m in history}
    last=seen.get(packet["now"])
    own=packet["you"]
    changed=""
    if last and last["actor"]!=own:
        if ADJUST.search(last["text"]):
            changed="有人在更正说法"
        elif IDENTITY.search(last["text"]):
            changed="可能提到身份或亲历变化"
    pairs=[[q,a] for q,a in packet["neighbors"].items() if q in seen and a in seen]
    # Reactivate one previous exchange with the current interlocutor even
    # when other evidence temporarily occupies the working agenda.
    def rank(ids):
        q,a=map(seen.get,ids)
        if not last:
            return 0
        participants={q["actor"],a["actor"]}
        return (2*(own in participants)+(last["actor"] in participants)+
                affinity(q["text"]+a["text"],last["text"]))
    return dict(possible_replies=sorted(reversed(pairs),key=rank,reverse=True)[:4],
                repeated=recurring(history),change_hint=changed)


GUIDE="""
发言前检查 continuity。possible_replies 是原来的问话和紧随其后的可能回应。先看回应讲了什么。对方已交代过的部分不要再问，若不信就说具体的新依据。repeated 是多人提过或反复提过的字眼。能补新的证据、个人经历、不同立场或修正旧话才接着说，别抢着替上一个人总结。change_hint 可能误报。若有人承认重要经历或身份变了，先按你的角色关系自然地接一下，哪怕半句，再用自己的发现核实。你自己改了口，要随口说明哪件事让你改口。新搜到的材料不能当成事发时就亲眼看到。"""


CHOICE="""
你有特别许可，按下面的规则填写 license，取代前面示意的空串。必须先选一种做法，再写台词。想讲实情填“据实”。想避开隐情只说部分真话填“保留”。决定在授权范围内故意说反话、虚构不在场或嫁祸，就填对应许可编号如 L1，哪怕 move 是回应。选编号时另加字段 against，填一个你决定隐瞒或说反的事实所在的 B、C 或 F 编号，原文必须在手。只要能守住任务，不必撒谎。不许伪造物证或捏造其他玩家说过的话。license 和 against 只供私下记录，不在台词里解释。"""
