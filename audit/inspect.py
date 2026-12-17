"""Locate possible problems without converting text resemblance into a verdict."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import log
import re

from tabletop.agent import events, ground, provenance
from tabletop.retrieval import tokens
from .evidence import trace
from .history import require
from .replay import replay


@dataclass(frozen=True)
class Pointer:
    source: str
    start: int
    end: int
    words: str

    def summary(self):
        return dict(source=self.source, start=self.start, end=self.end, words=self.words)


def _runs(words, width=4):
    for i in range(len(words)-width+1):
        yield i,words[i:i+width]


class Concordance:
    """Verbatim shared fragments in preceding sources. Retain the longest per source.

    Do not fold spaces or punctuation for exact quotations. An occurrence
    may be unrelated, a denial, a rumor, or a copy from another sheet.
    """
    def __init__(self, rows):
        self.rows = rows
        self.lookup = defaultdict(list)
        self.fragments = []
        self.refs = defaultdict(set)
        for key,row in rows.items():
            if row["kind"] == "rule":
                continue
            for a,b in events.slices(row["text"]):
                words = row["text"][a:b]
                terms = {t for t in tokens(words) if len(t)>1}
                if not terms:
                    continue
                self.fragments.append((Pointer(key,a,b,words),terms))
                for term in terms:
                    self.refs[term].add(key)
            seen = set()
            for pos,term in _runs(row["text"]):
                if term in seen or sum(c.isalnum() for c in term)<3:
                    continue
                seen.add(term)
                self.lookup[term].append(key)

    def hits(self, words):
        best = {}
        for pos,term in _runs(words):
            for key in self.lookup.get(term, ()):
                src = self.rows[key]["text"]
                n = max(4,(best[key].end-best[key].start+1) if key in best else 4)
                if n > len(words)-pos or words[pos:pos+n] not in src:
                    continue
                while n<len(words)-pos and words[pos:pos+n+1] in src:
                    n+=1
                shared = words[pos:pos+n]
                a = src.index(shared)
                best[key] = Pointer(key,a,a+n,shared)
        return sorted(best.values(), key=lambda x:-(x.end-x.start))

    def nearby(self, words, hits):
        """Weaker links for paraphrases. Do not count them in audience paths."""
        exclude = {h.source for h in hits}
        query = set(tokens(words))
        best = {}
        for p, terms in self.fragments:
            if p.source in exclude:
                continue
            shared = sorted(terms & query)
            if not shared:
                continue
            score = sum(log((len(self.rows)+1)/(1+len(self.refs[t]))) for t in shared)
            if score>0 and (p.source not in best or score>best[p.source][0]):
                best[p.source] = score,p,shared
        ranked=sorted(best.values(),key=lambda x:-x[0])
        return [dict(p.summary(), overlap=shared) for score,p,shared in ranked[:3]]


def trace_paths(data,hits):
    """Each recipient has a distinct basis, even for a shared line."""
    result = []
    for listener in data["audience"]:
        if listener == data["actor"]:
            continue
        material, speech = [], []
        for hit in hits:
            row = data["rows"][hit.source]
            if listener in row["audience"]:
                (speech if row["speaker"] else material).append(row["id"])
        result.append(dict(listener=listener, printed=material, said=speech, understood="未知"))
    return result


def wording_paths(data,hits):
    """Join by one literal string, never by the surrounding sentence.

    Another page may match a longer phrase and still be a source for the
    shorter one. Recheck all the candidate rows before assigning a listener.
    This is an occurrence matrix, not a claim of common knowledge.
    """
    result=[]
    rows=data["rows"]
    for text in dict.fromkeys(hit.words for hit in hits):
        sources=[hit for hit in hits if text in rows[hit.source]["text"]]
        positions=[]
        for hit in sources:
            row=rows[hit.source]
            at=row["text"].index(text)
            positions.append(dict(id=hit.source,start=at,end=at+len(text),
                                  received=row.get("sent"),cited=row.get("cited")))
        result.append(dict(words=text,where=positions,listeners=trace_paths(data,sources)))
    return result


def _body(text,a,b):
    """Subdivide spoken sentences into reviewable pieces while keeping vocatives attached."""
    start=a
    for left,right in events.slices(text[a:b],clauses=True):
        end=a+right
        if end<b and len(provenance.normalize(text[start:end]))<5:
            continue
        yield start,end
        start=end


def segments(data):
    """Keep printed parts intact even if they contain a sentence attributed to 'I'."""
    text = data["text"]
    start = 0
    for item in [*data["original"],dict(start=len(text),end=len(text))]:
        title=item.get("title_start",item["start"])
        for a,b in events.slices(text[start:title]):
            for x,y in _body(text,start+a,start+b):
                yield x,y,""
        if "source" in item:
            if title<item["start"]:
                yield title,item["start"],item["source"]
            yield item["start"],item["end"],item["source"]
        start=item["end"]


def _links(data):
    for item in data["conditions"]:
        row=data["rows"][item["source"]]
        a,b=item["span"]
        yield provenance.Access(item["kind"],item["duty"],item["condition"],item["source"],
                                a,b,row["text"][a:b],tuple(item["mentioned"]))


def _matches(text, data):
    """Where exactly can we locate the published wording? Not a causal account."""
    if not text.strip() or len(provenance.normalize(text))<3:
        return []
    seen = ["稿"+str(m["n"]) for m in data["attempts"] if text in m["text"]]
    if text in data["plan_text"]:
        seen.append("决定")
    return seen + ["发布"]


def _suggestions(data, words, hits):
    plain=ground._QUOTED.sub(" ",words)
    alerts=[]
    if ground._PRESUME.search(plain):
        alerts.append("把听众知情当前提，需区分反问与断言")
    if data["self_report"]["declared"]=="保留" and re.search(
            r"我(?:真的?|当时|可|确实|根本|绝对|一直|也){0,3}(?:从没|从未|没|不曾|绝不|压根没)",plain):
        alerts.append("保留声明与否认措辞并存，核对否认对象")
    if re.search(r"我(?:那时|亲自|当时|在.{1,5}){0,3}(?:亲眼|亲耳|看见|听见|看到|听到|遇见)",plain):
        if any(data["rows"][h.source]["kind"]=="card" for h in hits):
            alerts.append("亲历措辞与抽到的卡有重合，查是否另有亲历依据")
    if re.search("我(?:这边|手上|这儿|的手机).{0,6}(?:也|同样|对上|看到|写)",plain):
        alerts.append("核查所谓另一份记录是否实际来自同一公共页")
    return alerts


def inspect(data):
    """Accept only the prefix evidence. This function cannot consult feedback, vote or result."""
    index = Concordance(data["rows"])
    answers = []
    conditions = list(_links(data))
    printed={o["start"]:o for o in data["original"]}
    for start,end,source in segments(data):
        words = data["text"][start:end]
        header=bool(source and start not in printed)
        if source:
            at=printed.get(start,{}).get("offset",0)
            hits=[] if header else [Pointer(source,at,at+len(words),words)]
        else:
            hits=index.hits(words)
        authored = not source and data["kind"]=="live"
        flags = _suggestions(data,words,hits) if authored else []
        alerts = []
        if authored:
            for link in conditions:
                if hint:=provenance.cue(words,link):
                    alerts.append(dict(hint,source=link.page,condition=link.condition,
                                       duty=link.duty,span=[link.start,link.end]))
        answers.append(dict(id="S"+str(len(answers)+1), start=start,end=end,text=words,
                            original=source, header=header, modes=list(events.cues(words)) if authored else [],
                            trail=_matches(words,data), alerts=alerts, flags=flags,
                            hits=[h.summary() for h in hits], paths=trace_paths(data,hits),
                            wording=wording_paths(data,hits) if authored else [],
                            nearby=index.nearby(words,hits) if authored else []))
    require("".join(r["text"] for r in answers)==data["text"],"分段与原文不符")
    return answers


def route_notes(data):
    rows = data["rows"]
    notes = []
    for k in dict.fromkeys(data["route"].get(field) for field in ("selected","call","last")):
        last=rows.get(k)
        if not last:
            continue
        if not last["sent"] and data["kind"]=="live":
            notes.append(k+" 没有以完整正文出现在采纳稿的材料和历史中")
        quoted = rows.get(last["quote"])
        if quoted and last["target"] and quoted["speaker"]!=last["target"]:
            notes.append(k+" 引用的说话人和指定回答人不同，允许转问")
        for name in data["roles"]:
            if name==last["speaker"] or name==last["target"]:
                continue
            if last["target"] and re.match(r"^\s*[@＠]?\s*"+re.escape(name)+r"[，,：:\s]",last["text"]):
                notes.append(k+" 开头称呼"+name+"，保存的指定对象是"+last["target"]+"，核对当时的界面与指向")
    return notes


def diagnose(history,key,*,terms=()):
    from .lens import build
    t = replay(history,key)
    data = trace(t)
    return dict(evidence=data,pieces=inspect(data),route_notes=route_notes(data),paths=build(t,data,terms))


def retrospective(history,key,*,flag_id=""):
    """Keep later opinions detached and require an explicit attribution for off-target flags."""
    flags = list(history.feedback())
    if flag_id:
        items=[x for x in flags if x["id"]==flag_id]
        require(len(items)==1,"没有这条反馈")
        require(history.keys[key]<=items[0]["submitted"],"分析对象晚于这条反馈")
    else:
        items=[x for x in flags if x["anchor"]==key]
    # A copied table can acquire new feedback on an old utterance. Its evidence
    # still belongs to the game that received the original request.
    source=history.origin if history.origin and key in history.origin.keys else history
    return dict(game=source.game_id,target=key,linked_by="显式选定" if flag_id else "仅按标记位置",feedback=items)
