"""Assemble a planner request solely from one projected seat and its issue shortlist.

The limit counts Unicode characters in compact(packet), including JSON escaping,
field names and derived hints. It excludes the system text and the local receipt.
"""
from __future__ import annotations

from copy import deepcopy

from ..agenda import select
from ..common import Invalid, bounded, compact
from ..continuity import exchanges, reminders
from ..episode import attention
from ..retrieval import QUESTION, retrieve
from ..view import View


def _lookup(view, request):
    """Search visible rows only. Exact phrases precede weaker BM25 matches."""
    if not isinstance(request, dict) or set(request) != {"tool", "query"}:
        raise Invalid("回查只接受 tool 和 query。")
    tool = request["tool"]
    query = bounded(request["query"], 40)
    if tool not in ("evidence", "dialogue", "own") or not request["query"].isprintable():
        raise Invalid("请用 evidence、dialogue 或 own 回查一行短语。")
    source = view.material if tool == "evidence" else view.dialogue
    rows = [dict(id=r["id"], text=" ".join(r[k] for k in ("title", "subject", "actor", "text") if k in r))
            for r in source if tool != "own" or r["actor"] == view.seat]
    scores = retrieve(rows, query)
    matches = []
    for row in reversed(rows):
        key = row["id"]
        exact = query.casefold() in row["text"].casefold()
        if exact or scores[key] > 0:
            matches.append((exact, scores[key], key))
    matches.sort(key=lambda item: item[:2], reverse=True)
    return dict(tool=tool, query=query, hits=[key for _, _, key in matches[:3]])


def _required(view, rows):
    reasons = {r["id"]: "rule" for r in view.material if r["kind"] == "rule"}
    if any(p["source"] not in reasons for p in view.permissions.values()):
        raise Invalid("本轮许可缺少对应的规则原文。")
    last = view.last
    question = next((m for m in reversed(view.channel)
                     if m["stage"] == view.stage and QUESTION.search(m["text"])), None)
    for m, reason in ((last, "now"), (question, "question")):
        if not m:
            continue
        reasons.setdefault(m["id"], reason)
        quote = m.get("quote")
        if quote:
            if quote not in rows or "actor" not in rows[quote]:
                raise Invalid("本轮发言引用的原话不在当前频道。")
            reasons.setdefault(quote, "quote")
    return reasons


def _candidates(view, base, issues, lookup, priority):
    """In priority order. The base window is a default, not a cap on active recall."""
    if lookup:
        for key in lookup["hits"]:
            yield key, "lookup"
    for key in priority:
        yield key, "objective"
    for issue in issues:
        for key in issue["signals"]:
            yield key, "signal"
    # Public asides can occupy every slot in the old window during a whisper.
    for m in reversed(view.channel[-5:]):
        yield m["id"], "channel"
    for issue in issues:
        for key in issue["based"]:
            yield key, "basis"
        yield issue["latest"], "revision"
    for offer in base["opportunities"]:
        for key in offer["ids"]:
            yield key, "opportunity"
    # Look beyond the ordinary page window for issues about older chapters.
    pages = [r for r in view.material if r["kind"] == "memory"]
    if issues and pages:
        scores = retrieve(pages, " ".join(i["question"] for i in issues))
        for key in sorted(scores, key=scores.get, reverse=True)[:3]:
            if scores[key] > 0:
                yield key, "question_match"
    for m in reversed(base["history"]):
        yield m["id"], "history"
    for r in reversed(base["materials"]):
        if r["kind"] != "memory":
            yield r["id"], "issued"
    for r in base["materials"]:
        if r["kind"] == "memory":
            yield r["id"], "page"


def _note(issue, sent):
    # id is an edit handle. Only the receipt can authorize a source citation.
    note = {k: issue[k] for k in ("id", "question", "topic", "stage", "status", "view")}
    for field in ("based", "signals"):
        note[field] = [k for k in issue[field] if k in sent]
    note["latest"] = issue["latest"] if issue["latest"] in sent else ""
    if "prior_action" in issue:
        action = issue["prior_action"]
        note["prior_action"] = {**action, "against":action["against"] if action["against"] in sent else ""}
    # The trigger describes the first signal, not the next one that happened to fit.
    note["trigger"] = issue["trigger"] if not issue["signals"] or issue["signals"][0] in sent else ""
    note["unavailable_count"] = (sum(len(issue[k]) - len(note[k]) for k in ("based", "signals"))
                                 + int(bool(issue["latest"]) and not note["latest"]))
    return note


def _render(base, rows, issues, lookup, neighbors, sent):
    """Recompute every dependent link after selection. Never re-pair across a gap."""
    materials, history = [], []
    missing_quotes = 0
    for key, row in rows.items():
        if key not in sent:
            continue
        if "actor" in row:
            msg = dict(row)
            if msg.get("quote") and msg["quote"] not in sent:
                msg["quote"] = ""
                msg.pop("cite",None)
                missing_quotes += 1
            history.append(msg)
        else:
            materials.append({k: v for k, v in row.items() if k != "ref"})
    packet = dict(base, history=history, materials=materials,
                  issues=[_note(i, sent) for i in issues],
                  opportunities=[o for o in base["opportunities"] if all(k in sent for k in o["ids"])])
    if lookup:
        packet["lookup"] = dict(lookup, hits=[k for k in lookup["hits"] if k in sent])
    packet["continuity"] = reminders(dict(packet, neighbors=neighbors))
    packet["attention"] = attention(packet)
    return packet, len(compact(packet)), missing_quotes


def build(view: View, issues, *, lookup=None, limit=26000, priority=(), reply=None, profile=None, exchange=(),
          shared_pair=(), pair_only=False, ballot_query=""):
    """Return (planner packet, private receipt). The caller controls lookup count."""
    if type(limit) is not int or limit <= 0 or len(issues) > 5:
        raise Invalid("请给出正整数上下文上限和至多五个问题。")
    search = _lookup(view, lookup) if lookup is not None else None
    base, _ = select(view, "no_beliefs", continuity=True, updated=True)
    rows = view.rows
    neighbors = exchanges(view.dialogue, within_channel=True)
    required = _required(view, rows)
    if ballot_query:
        # The table's last question is not the ballot. Keep rules mandatory,
        # then rank only the pages and public statements in this seat's view.
        required={k:v for k,v in required.items() if v=="rule"}
    if pair_only:
        required={k:r for k,r in required.items() if r in ("rule","now")}
    if shared_pair:
        required.update({k:"shared_pair" for k in shared_pair})
    if reply:
        for key in reply.required():
            required.setdefault(key, "reply_to")
            if not pair_only and rows[key].get("quote"):
                required.setdefault(rows[key]["quote"], "quote")
    if profile:
        # A public name check needs no private pages, even when replying to
        # an utterance that used them. Budget and receipt reflect actual input.
        required[profile["page"]]="public_profile"
    reasons = dict(required)
    if ballot_query:
        for key in priority:
            if key in rows:
                reasons.setdefault(key,"objective")
        for group in (view.material,view.dialogue):
            scores=retrieve(group,ballot_query)
            ranked=sorted(reversed(group),key=lambda r:-scores[r["id"]])
            for row in ranked[:6]:
                key=row["id"]
                if scores[key]>0:
                    reasons.setdefault(key,"ballot")
                    if row.get("quote") in rows:
                        reasons.setdefault(row["quote"],"quote")
                    if key in neighbors:
                        reasons.setdefault(neighbors[key],"reply")
    if reply and reply.kind == "汇总":
        # Preserve the recent exchange, then admit the latest statement of
        # each speaker before spending the rest on the chronological record.
        seen = set()
        for msg in reversed(view.dialogue):
            if msg["actor"] not in seen and msg["id"] not in required:
                reasons.setdefault(msg["id"], "speaker")
                seen.add(msg["actor"])
        for msg in reversed(view.channel[-5:]):
            reasons.setdefault(msg["id"], "channel")
    for key, reason in _candidates(view, base, issues, search, priority):
        if key in rows:
            reasons.setdefault(key, reason)
            if key in neighbors:
                reasons.setdefault(neighbors[key], "reply")
            quote = rows[key].get("quote")
            if quote in rows:
                reasons.setdefault(quote, "quote")
    if ballot_query:
        for row in view.material:
            reasons.setdefault(row["id"],"page")
    if reply or ballot_query:
        # The old 12-row retrieval window is useful for prioritisation but
        # must not discard the rest of a short table when space is available.
        for msg in reversed(view.dialogue):
            reasons.setdefault(msg["id"], "discussion")
            if len(reasons) >= 256:
                break

    if pair_only:
        reasons=dict(required)
    elif profile:
        reasons=dict(required)
    elif exchange:
        # Do not send profiles and the entire table's conclusions to a reader
        # who is only being asked to contribute their side of the exchange.
        reasons = dict(required)
        for m in view.channel[-3:]:
            if m["stage"] == view.stage:
                reasons.setdefault(m["id"], "channel")
        for key in exchange:
            reasons.setdefault(key, "exchange")

    def render(selected):
        return _render(base, rows, issues, search, neighbors, selected)

    sent = reasons
    packet, chars, missing = render(sent)
    if chars > limit:
        # Admit entire rows in priority order. JSON escaping, restored links and
        # page continuations all affect the size, so measure the resulting packet.
        sent = dict(required)
        packet, chars, missing = render(sent)
        if chars > limit:
            raise Invalid("上下文上限不足以完整保留本轮规则、问题和引用。")
        for key, reason in reasons.items():
            if key in sent or chars + len(rows[key]["text"]) > limit:
                continue
            trial = dict(sent)
            trial[key] = reason
            candidate, size, omitted = render(trial)
            if size <= limit:
                sent, packet, chars, missing = trial, candidate, size, omitted
    budget = dict(unit="len(compact(packet))", limit=limit, chars=chars, reasons=sent,
                  omitted=len(rows) - len(sent), over_limit=len(reasons) - len(sent),
                  missing_hits=len(search["hits"]) - len(packet["lookup"]["hits"]) if search else 0,
                  missing_quotes=missing,
                  missing_issue_refs=sum(i["unavailable_count"] for i in packet["issues"]))
    index = dict(policy="issues34", available=list(rows), received=[k for k in rows if k in sent],
                 current=packet["now"], offers=packet["opportunities"], beliefs={},
                 ease_off=packet["ease_off"], addressed=packet["addressed"],
                 continuity=packet["continuity"], budget=budget)
    # Planner-side additions must not modify View.permissions or the audit record.
    return deepcopy(packet), index
