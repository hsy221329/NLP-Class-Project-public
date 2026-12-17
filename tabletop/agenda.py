"""Turn a scoped evidence prefix into investigation opportunities and speaker bids.

Ranking runs independently inside each seat. Only scores cross into arbitration.
Terms are heuristics, not probabilities. No privileged answer, other seat's memory
or externally supplied contradiction labels participate.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re

from .retrieval import (ACTION, HOLD, QUESTION, REVISE, affinity, retrieve,
                        timing_pair, times)
from .view import View
from .working import (HISTORY, POLICIES as MEMORY_POLICIES, context as working_context,
                      current, handled)

SLOT = "案情"
POLICIES = ("agenda","recent","bm25","full","no_beliefs","no_pairs")


@dataclass(frozen=True)
class Offer:
    kind: str
    ids: tuple
    who: str
    score: float

    def as_dict(self):
        return dict(kind=self.kind,ids=list(self.ids),who=self.who,score=round(self.score,3))


def address(text, names, actor=None):
    """Is a specific seat being addressed? Quoted names are not vocatives."""
    line = re.sub(r"“[^”]*”|「[^」]*」|‘[^’]*’|\"[^\"]*\"","",text).strip()
    for n in sorted(names,key=len,reverse=True):
        if n==actor:
            continue
        if re.search(r"(?:^|[，。？！、\s])@?"+re.escape(n)+r"(?:[，。？！、：\s]|你|呢|来说|能说|说说|怎么看|方便)",line):
            return n
    return ""


def signal(view):
    last=view.last
    if not last:
        return ""
    return last["target"] or address(last["text"],view.roles,last["actor"])


def _links(view: View):
    """Build old/new statement links from visible testimony, never decide who lied."""
    all_lines=view.dialogue
    same_channel=view.channel
    own=view.seat
    newest=same_channel[-1] if same_channel else None
    hot={m["id"] for m in same_channel[-4:]}
    recent_pairs=[set(r["plan"]["using"]) for r in view.records[-5:]]
    for index,new in enumerate(all_lines):
        if new["id"] not in hot or new["actor"]==own:
            continue
        b=new["text"]
        for old in all_lines[:index]:
            a=old["text"]
            if old["actor"]!=new["actor"] or a==b:
                continue
            if any({old["id"],new["id"]}<=pair for pair in recent_pairs):
                continue
            timing=timing_pair(a,b)
            shared=affinity(a,b)
            correction=bool(REVISE.search(b))
            if not timing and shared<(.12 if correction else .22):
                continue
            if timing and shared<.12 and not set(times(a)).intersection(times(b)):
                timing *= .42
            score=(1.2+timing+1.8*shared+.6*bool(ACTION.search(a+b))
                   +.7*bool(HOLD.search(a+b))+.7*correction)
            if new==newest or (newest and new["actor"] in newest["text"]):
                score+=1.
            kind="同一人的前后时间" if timing else "同一人补充或改口" if correction else "前后说法"
            yield Offer(kind,(old["id"],new["id"]),new["actor"],score)


def propose(view: View, *, memory=True, pairs=True, updated=False):
    """Construct a ranked agenda from follow-ups, corroboration, and unspent evidence."""
    slots = current(view) if memory else {}
    last=view.last
    channel=view.channel
    used=Counter(i for t in view.records for i in t["plan"]["using"])
    passed=Counter(i for t in view.records[-2:] for i in t["plan"].get("passed",[]))
    recent=channel[-4:]
    query=" ".join(m["text"] for m in recent)
    role_task=" ".join(p["text"].split("部分证据")[0] for p in view.material if p["kind"]=="rule")
    offers=list(_links(view)) if pairs else []
    if last and last["actor"]!=view.seat:
        if signal(view)==view.seat or view.peer:
            offers.append(Offer("回应点名",(last["id"],),last["actor"],8.0))
        if last.get("quote"):
            offers.append(Offer("有人引用旧话",(last["quote"],last["id"]),last["actor"],7.0))
    # A lead left open on a prior occasion can be reactivated by a later message or card.
    rows=view.rows
    consumed=handled(view) if updated else set()
    for slot in slots.values():
        who=slot["topic"]
        if not slot["next"] or slot["at"] not in rows:
            continue
        i=next(i for i,m in enumerate(view.dialogue) if m["id"]==slot["at"])
        for m in view.dialogue[i+1:]:
            if m["actor"]==view.seat or m["id"] in consumed:
                continue
            rel=affinity(slot["next"]+" "+slot["view"],m["text"])
            if (m["actor"]==who and rel>.04) or rel>.32:
                score=2.0+2*rel+(m["actor"]==who)+.8*(m in recent)
                offers.append(Offer("待查问题有新说法",(slot["at"],m["id"]),who,score))
    # Card ownership and subject are different. A table report never becomes a held card.
    for row in view.material:
        if row["kind"] not in ("card","clue"):
            continue
        rid=row["id"]
        subject=row.get("subject","")
        about=row["text"]
        age=view.stage-row["stage"]
        fresh=1.35*(not used[rid])+.35*(age==0)
        if used[rid]:
            fresh-=min(2.,used[rid]*.8)
        fresh-=.8*passed[rid]
        task_match=affinity(role_task,about)
        if subject in view.roles and subject in role_task:
            task_match+=.35
        base=fresh+1.55*task_match
        score=base+2.0*affinity(query,about)+.75*bool(subject and subject in query)
        if not used[rid]:
            offers.append(Offer("尚未选用的发现",(rid,),subject,score))
        if not pairs:
            continue
        for slot in slots.values():
            who=slot["topic"]
            if rid in slot["based"]:
                continue
            rel=affinity(slot["next"]+" "+slot["view"],about)
            if subject==who:
                rel+=.35
            if rel>.18:
                offers.append(Offer("发现与原判断相关",(slot["at"],rid),who,base+2.2*rel+.65))
        best=None
        for m in view.dialogue:
            if m["actor"]==view.seat:
                continue
            rel=affinity(about,m["text"])
            temporal=timing_pair(about,m["text"])
            direct=bool(subject and (subject==m["actor"] or subject in m["text"]))
            if not (rel>.1 or temporal>0 or direct):
                continue
            link=2.4*rel+.6*temporal+.8*direct+.85*(m in recent)+.45*(m==last)
            if not best or link>=best[0]:
                best=(link,m)
        if best:
            link,m=best
            offers.append(Offer("发现与口供可互查",(rid,m["id"]),m["actor"],base+link))
    # Keep one option per anchor, so near-duplicate links don't crowd out other evidence.
    ranked=sorted(offers,key=lambda o:-o.score)
    seen=set()
    for o in ranked:
        anchor=o.ids[-1] if o.kind.startswith(("前后","同一人")) else o.ids[0]
        if anchor not in seen and o.score>0:
            seen.add(anchor)
            yield o


def bid(view: View, *, updated=False):
    """Only a scalar goes to the chooser. Reasons remain in this seat's receipt."""
    channel=view.channel
    last=view.last
    own=view.seat
    since=next((i for i,m in enumerate(reversed(channel)) if m["actor"]==own),len(channel)+1)
    best=next(propose(view,updated=updated),None)
    parts=dict(turn=min(since,6)*.67, opportunity=min(6,best.score if best else 0),
               named=12 if last and signal(view)==own else 0,
               mentioned=1.4 if last and own in last["text"] else 0,
               repeat=-15 if last and last["actor"]==own else 0)
    return round(sum(parts.values()),4),{k:round(v,3) for k,v in parts.items()}


def select(view: View, policy="agenda", *, continuity=False, updated=False):
    """Return an actor input, plus an independent inventory for later receipt checks."""
    if policy in MEMORY_POLICIES:
        return working_context(view,policy)
    if policy not in POLICIES:
        raise ValueError("unknown evidence policy")
    last=view.last
    rows=view.rows
    old=current(view) if policy in ("agenda","no_pairs") else {}
    offers=list(propose(view,memory=policy!="no_beliefs",pairs=policy!="no_pairs",updated=updated))[:5] \
        if policy in ("agenda","no_beliefs","no_pairs") else []
    query=last["text"] if last else view.task
    lines=view.dialogue
    # Match the long-term budget across recency, lexical retrieval and active agenda.
    limit=HISTORY
    selected=set()
    neighbors={}
    group_replies=continuity and policy in ("agenda","no_beliefs","no_pairs")
    if continuity:
        from .continuity import exchanges
        neighbors=exchanges(lines,within_channel=updated)
    def keep(key):
        if key not in rows or "actor" not in rows[key]:
            return
        unit={key}
        if group_replies and key in neighbors:
            unit.add(neighbors[key])
        if len(selected | unit)<=limit:
            selected.update(unit)
    if last:
        keep(last["id"])
        keep(last["quote"])
    if policy=="full":
        selected={m["id"] for m in lines}
    else:
        for m in reversed(lines[-(limit if policy=="recent" else 5):]):
            keep(m["id"])
        if group_replies and last:
            # Recall one related prior exchange with the current interlocutor.
            # Preserve a possible reply even if an old question matches much better.
            candidates=[]
            for q,a in neighbors.items():
                if q in selected or last["id"]==a:
                    continue
                actors={rows[q]["actor"],rows[a]["actor"]}
                if view.seat not in actors:
                    continue
                rel=affinity(query,rows[q]["text"]+" "+rows[a]["text"])
                if last["actor"] in actors or rel>.2:
                    asked=rows[q]["actor"]==view.seat
                    candidates.append((rel+.25*(last["actor"] in actors)+.35*asked,q))
            if candidates:
                keep(max(reversed(candidates),key=lambda x:x[0])[1])
        if policy!="recent":
            for o in offers:
                for k in o.ids:
                    keep(k)
            for slot in reversed(list(old.values())):
                for k in (slot["at"],*slot["based"]):
                    keep(k)
            scores=retrieve(lines,query)
            for m in sorted(reversed(lines),key=lambda m:-scores[m["id"]]):
                keep(m["id"])
    # Never send half a pair as if both statements were present.
    offers=[o for o in offers if all(k in rows and ("actor" not in rows[k] or k in selected) for k in o.ids)]
    transcript=[m for m in lines if m["id"] in selected]
    available=set(selected)
    # Always send active rules and personal cards. Long scripts retrieve whole pages.
    fixed=[r for r in view.material if r["kind"]!="memory"]
    pages=[r for r in view.material if r["kind"]=="memory"]
    budget=11000
    if policy!="full" and sum(len(r["text"]) for r in pages)>budget:
        scores=retrieve(pages,query+" ".join(s["next"] for s in old.values()))
        for p in sorted(pages,key=lambda p:-scores[p["id"]]):
            if budget>=len(p["text"]):
                available.add(p["id"])
                budget-=len(p["text"])
    else:
        available.update(p["id"] for p in pages)
    available.update(p["id"] for p in fixed)
    material=[r for r in view.material if r["id"] in available]
    # A revision is a fallible judgment, not a new source. Omitted ids cannot be cited.
    for slot in old.values():
        slot["based"]=[i for i in slot["based"] if i in available]
    own_moves=[t["plan"]["move"] for t in view.records[-3:]]
    question_streak=0
    for m in reversed(view.channel):
        if not QUESTION.search(m["text"]):
            break
        question_streak+=1
    topic=signal(view)
    packet=dict(you=view.seat,roles=view.roles,scene=view.scene,background=view.intro,
                task=view.task,hearers=view.audience,private=bool(view.peer),voice=view.voice,
                next_areas=list(view.pools),permission=view.permissions,
                protect=[k["label"] for k in view.locks],
                materials=[{k:v for k,v in r.items() if k!="ref"} for r in material],
                beliefs=old,history=transcript,recent_moves=own_moves,
                now=last["id"] if last else "",addressed=topic,
                ease_off=(question_streak>=2 or own_moves[-2:]==["追问","追问"]),
                opportunities=[o.as_dict() for o in offers])
    index=dict(policy=policy,available=list(rows),received=[k for k in rows if k in available],
               current=packet["now"],offers=packet["opportunities"],beliefs=old,
               ease_off=packet["ease_off"],addressed=topic)
    if continuity:
        from .continuity import reminders
        sent={q:a for q,a in neighbors.items() if q in selected and a in selected}
        packet["continuity"]=reminders(dict(packet,neighbors=sent))
        index["continuity"]=packet["continuity"]
    return packet,index
