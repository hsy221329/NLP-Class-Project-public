"""Compare a private edit to the evidence previously cited for one root.

A row is an occurrence. A new speaker can make the same statement; an actor
repeating a claim through a different envelope need not change its content.
Neither a distinct occurrence nor a fresh statement establishes truth.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import events

# Erase only terminal declarative punctuation. Preserve questions, negation,
# interior punctuation (including transcriptions), case, and order.
_END=re.compile(r"[。！!]+$")
_QUOTE=re.compile(r"""(?P<intro>[^。！？?!，,：:「『“‘"\n]{0,42})[，,：:\s]*[「『“‘"](?P<words>.+)[」』”’"]\s*[。！!]*""",re.S)
_REPORT=re.compile(r"(?:说|讲|写|念|读|复述|转述|提到|原文|原话|消息)(?:的|过|了|是|着|道|过的|的是|得)?$")


def normalized(s):
    return _END.sub("",s.strip()).strip()


def quotation(text):
    """Only an entire, explicitly framed quotation. No fuzzy paraphrases."""
    match=_QUOTE.fullmatch(text.strip())
    if not match:
        return ""
    intro=match["intro"].strip()
    if not intro or _REPORT.search(intro):
        return normalized(match["words"])
    return ""


@dataclass(frozen=True)
class Change:
    source:str
    kind:str
    fresh:bool
    parent:str=""

    def record(self):
        return dict(source=self.source,kind=self.kind,new=self.fresh,parent=self.parent)


def changes(view,keys,prior,*,dependencies=True):
    """Partition evidence by channel-local provenance, keeping every citation.

    Parents belong to the old basis of this issue, or another cited row.
    A quote supported only by that old basis is dependent, not a second
    assertion. Mixed and paraphrased reports remain the actor's judgement.
    """
    rows=view.rows
    before=prior["already_based"] if prior else []
    past=[rows[k] for k in before if k in rows]
    def origin(r):
        # D/W ids are pair-local. Never index or compare another View.
        if "actor" in r:
            return ("话语",r["actor"],r["peer"])
        return ("材料",r["kind"],r["id"])
    def words(r):
        return r["text"].strip() if "actor" not in r else normalized(r["text"])
    def same(r,c):
        return origin(r)==origin(c) and words(r)==words(c)
    for key in keys:
        row=rows[key]
        if row.get("actor")==view.seat or row.get("kind")=="rule":
            yield Change(key,"本人发言或规则",False)
            continue
        old=next((p for p in past if same(row,p)),None)
        if old:
            yield Change(key,"同源重复",False,old["id"])
            continue
        if "actor" not in row:
            yield Change(key,"新材料",True)
            continue
        if dependencies and (quote:=quotation(row["text"])):
            previous=next((p for p in past if normalized(p["text"])==quote),None)
            if previous:
                yield Change(key,"仅引旧文",False,previous["id"])
                continue
            parent=next((k for k in keys if k!=key and normalized(rows[k]["text"])==quote),"")
            yield Change(key,"仅引他文",True,parent)
            continue
        other=next((p for p in past if "actor" in p and words(p)==words(row)),None)
        if other:
            yield Change(key,"换人或换频道同文",True,other["id"])
            continue
        yield Change(key,"新说法",True)


def question_only(text):
    parts=[text[a:b].strip() for a,b in events.slices(text) if text[a:b].strip()]
    return bool(parts) and all(s.endswith(("？","?")) and "提问" in events.cues(s) for s in parts)
