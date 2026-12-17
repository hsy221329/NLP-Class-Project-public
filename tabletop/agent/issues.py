"""Replay a seat's own decisions. A retrieval hint never changes a decision."""
from __future__ import annotations

import re

from ..continuity import ADJUST, exchanges
from ..retrieval import REVISE, affinity
from ..view import View


STATUS = {"新建": "待查", "跟进": "待查", "修正": "修正", "解决": "解决", "搁置": "搁置"}
INACTIVE = ("解决", "搁置")


def validate_change(plan, shown):
    """Validate against the displayed options after the planner checks raw references."""
    question, focus, change = (plan.get(k) for k in ("question", "focus", "change"))
    if (not isinstance(question, str) or not question.strip() or
            not question.isprintable() or len(question) > 60):
        raise ValueError("question 请用一行写清核查的问题，限 60 字")
    if not isinstance(change, str) or change not in STATUS:
        raise ValueError("change 只填新建、跟进、修正、解决或搁置")
    if change == "新建":
        if focus != "":
            raise ValueError("新建问题时 focus 必须留空")
        return
    prior = next((item for item in shown if item["id"] == focus), None)
    if prior is None:
        raise ValueError("focus 请填展示的问题 id，另查一件事可新建")
    if prior["status"] in INACTIVE and change in ("跟进", "修正"):
        based = plan.get("based")
        if not isinstance(based, list) or not any(
                isinstance(i, str) and i.strip() and i not in prior["based"] for i in based):
            raise ValueError("重开已解决或搁置的问题，based 请给出至少一条新增依据")


def rebuild(view: View) -> dict[str, dict]:
    """Use explicit links only. Old revises points at a turn, new focus at a root."""
    issues, roots = {}, {}
    entries=((turn,i,p) for turn in view.records
             for i,p in enumerate([turn["plan"],*turn["plan"].get("alternatives",())],1))
    for turn,i,plan in entries:
        at=turn["id"]
        key=at if i==1 else f"{at}~{i}"
        if not plan.get("view") or plan.get("change") == "不立项":
            continue
        peer = turn["peer"]
        if "change" in plan:
            change = plan["change"]
            root = plan["focus"] if change != "新建" else ""
            if roots.get((peer, root)) != root:
                root = ""
        else:
            root = roots.get((peer, plan.get("revises", "")))
            if root and issues[root]["topic"] != plan["topic"]:
                root = ""
            change = "修正" if plan.get("stance") == "修正" else "跟进"
        if not root:
            root, change = key, "新建"
        roots[peer, key] = root
        issue = issues.setdefault(root, dict(id=root, history=[]))
        based = list(plan["based"])
        issue["history"].append(dict(at=at, change=change, based=based.copy()))
        title = plan.get("question")
        if not title:
            # Legacy plans allowed 100/110 characters and several lines. Keep
            # view and next unabridged; only the inherited display title is short.
            title = "".join(c if c.isprintable() else " " for c in (plan.get("next") or plan["view"]))
            title = title.strip()[:60] or "案情"
        issue.update(question=title,
                     latest=at, stage=turn["stage"], topic=plan["topic"], view=plan["view"],
                     based=based, status=STATUS[change], stance=plan.get("stance", "待查"),
                     next=plan.get("next", ""))
    return issues


def _signals(issue, lines, materials, reply, clean):
    """Return candidates in recency order within each kind, without guessing truth."""
    query = clean(" ".join(issue[k] for k in ("question", "view", "next")))
    anchors = {event["at"] for event in issue["history"]} | set(issue["based"])
    for msg in reversed(lines):
        text = msg["text"]
        answers = msg["id"] == reply or msg.get("quote") in anchors
        if not answers and affinity(query, clean(text)) < .2:
            continue
        if ADJUST.search(text) or REVISE.search(text):
            yield 3, msg["id"], "可能有人改口"
        elif answers:
            yield 2, msg["id"], "可能有人回应"
        else:
            yield 1, msg["id"], "有相似说法"
    # In this engine the stage's draws and releases precede all its talk.
    for row in reversed(materials):
        if row["stage"] <= issue["stage"] or row["kind"] not in ("card", "clue"):
            continue
        if affinity(query, clean(row.get("title", "") + " " + row["text"])) >= .2:
            yield 2, row["id"], "可能有新线索"


def shortlist(view: View, limit=5) -> list[dict]:
    """Only same-channel issues are editable. Keep the full history off the prompt."""
    lines = view.channel
    positions = {m["id"]: i for i, m in enumerate(lines)}
    replies = exchanges(lines)
    # A correction can otherwise keep outranking every new lead for the whole game.
    last = next((m for m in reversed(lines) if m["actor"] == view.seat), None)
    if not last or (limit is not None and limit <= 0):
        return []
    fresh = {m["id"] for m in lines[positions[last["id"]] + 1:]}
    fresh.update(r["id"] for r in view.material if r["stage"] > last["stage"])
    names = re.compile("|".join(map(re.escape, sorted(view.roles, key=len, reverse=True))))

    def clean(text):
        return names.sub(" ", text)

    options = []
    for issue in rebuild(view).values():
        at = issue["latest"]
        if at not in positions:
            continue
        later = [m for m in lines[positions[at] + 1:] if m["actor"] != view.seat]
        hints = _signals(issue, later, view.material, replies.get(at), clean)
        best = sorted(hints, key=lambda h: (h[1] in fresh, h[0]), reverse=True)[:3]
        active = issue["status"] not in INACTIVE
        trigger = "仍待核查" if active else "有新依据才重开"
        if best:
            trigger = best[0][2] + "，可能误配，请核对原文"
        history = issue.pop("history")
        issue["already_based"] = list(dict.fromkeys(k for event in history for k in event["based"]))
        issue.update(signals=[h[1] for h in best], trigger=trigger)
        fresh_signal = bool(best) and best[0][1] in fresh
        rank = (fresh_signal, active, best[0][0] if best else 0, positions[at])
        options.append((rank, issue))
    options.sort(key=lambda option: option[0], reverse=True)
    return [issue for _, issue in options[:limit]]
