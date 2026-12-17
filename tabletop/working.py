"""Bounded per-seat working memory and the split between recall and deliberation.

The event archive is already audience-filtered by project(). A working note is
an interpretation, never a citable source. Queries do not mutate the journal.
"""
from dataclasses import dataclass, replace
from .view import View

HISTORY = 12
MAX_TOPICS = 8
KEEP_PER_SUBJECT = 2


@dataclass(frozen=True)
class MemoryPolicy:
    recall: bool  # may look outside the recent dialogue to choose sources
    show_notes: bool  # expose previously written interpretations to the planner


POLICIES = {
    "window": MemoryPolicy(False, False),
    "desk": MemoryPolicy(False, True),
    "masked": MemoryPolicy(True, False),
    "board": MemoryPolicy(True, True),
}


def current(view: View):
    """Replay revisions, bounded by subject and then overall by insertion order."""
    slots = {}
    for t in view.records:
        p = t["plan"]
        if not p.get("view"):
            continue
        if p.get("revises"):
            slots.pop(p["revises"], None)
        same = [k for k,v in slots.items() if v["topic"]==p["topic"]]
        if len(same)>=KEEP_PER_SUBJECT:
            slots.pop(same[0])
        slots[t["id"]] = dict(at=t["id"], topic=p["topic"], stage=t["stage"], view=p["view"],
                              stance=p["stance"], based=list(p["based"]), next=p["next"])
        if len(slots)>MAX_TOPICS:
            slots.pop(next(iter(slots)))
    return slots


def handled(view: View):
    """A source already acted upon should not ping the same earlier lead again.

    This suppresses that single reminder, not the question, nor a different new
    observation. Never infer that an answer was truthful or that a case is closed.
    """
    return {ref for t in view.records for name in ("based","using")
            for ref in t["plan"].get(name,())}


def next_search(turns, seat, stage):
    """Search intentions expire after the following stage. Private leads stay private."""
    return next((t["plan"]["seek"] for t in reversed(turns)
                 if t["seat"]==seat and not t["peer"] and t["stage"]==stage-1
                 and t["plan"].get("seek")), "")


def context(view: View, name):
    """Choose the raw evidence first, then independently expose or mask the notes.

    In masked, selection still uses the notes. Window/desk candidates only see
    discourse and actions within the window. An explicit latest quote wins a slot.
    """
    from .agenda import select
    policy = POLICIES[name]
    if policy.recall:
        packet, index = select(view, "agenda", continuity=True, updated=True)
    else:
        recent = list(view.dialogue[-HISTORY:])
        last = view.last
        if last:
            must = {last["id"],last.get("quote","")} - {""}
            included = {m["id"] for m in recent} | must
            while len(included)>HISTORY:
                included.remove(next(m["id"] for m in recent if m["id"] in included-must))
            recent = [m for m in view.dialogue if m["id"] in included]
        keys = {r["id"] for r in recent}
        local = replace(view, dialogue=tuple(recent),
                        records=tuple(r for r in view.records if r["id"] in keys))
        packet, index = select(local, "no_beliefs", continuity=True, updated=True)
        index["available"] = list(view.rows)
    sent = set(index["received"])
    notes = current(view) if policy.show_notes else {}
    for note in notes.values():
        ids = note["based"]
        note["based"] = [key for key in ids if key in sent]
        note["unavailable_count"] = len(ids)-len(note["based"])
    packet["beliefs"] = index["beliefs"] = notes
    index["policy"] = name
    return packet, index
