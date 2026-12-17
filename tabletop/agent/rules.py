"""Optional author constraints for one seat's private action ranking.

An objective is a verbatim passage, in author order, unlocked with its page.
A boundary can veto a projected L-number or require a particular memory page.
Neither mechanism decides whether a proposed statement fits the cited rule.
"""
from __future__ import annotations

from collections import Counter

from ..cases import require, string


def _page(pages, quote, *, stage=None, kind=None):
    """Reject ambiguous references, including repeated text on the same page."""
    if not string(quote, 150):
        return None
    found = None
    for p in pages:
        if p["kind"] not in ("memory", "rule") or (kind and p["kind"] != kind):
            continue
        if stage is not None and p["stage"] != stage:
            continue
        text = p["text"]
        if quote in text:
            if found is not None or text.find(quote) != text.rfind(quote):
                return None
            found = p
    return found


def _channel(private, audience, seat, roles):
    # Like View.audience, the complete participant list includes the speaker.
    if not (type(private) is bool and isinstance(audience, list) and seat in audience
            and all(isinstance(name, str) and name in roles for name in audience)):
        return None
    members = frozenset(audience)
    complete = len(members) == 2 if private else members == set(roles)
    if not complete or len(members) != len(audience):
        return None
    return private, members


def _grants(role):
    # project() numbers declarations before checking their stage, so gaps persist.
    return {f"L{i}": p for i, p in enumerate(role.get("permissions", []), 1)}


def validate_role(seat, role, roles):
    """Check the seat's own book and public roster. No other role's pages are needed."""
    goals = role.get("objectives", [])
    bounds = role.get("boundaries", [])
    require(isinstance(goals, list) and isinstance(bounds, list),
            f"{seat} 的 objectives 和 boundaries 应为数组。")
    seen = set()
    for i, goal in enumerate(goals, 1):
        require(isinstance(goal, dict) and set(goal) == {"stage", "quote"}
                and type(goal["stage"]) is int and goal["stage"] >= 1
                and _page(role["book"], goal["quote"], stage=goal["stage"])
                and (goal["stage"], goal["quote"]) not in seen,
                f"{seat}.objectives 第 {i} 项须唯一引用本人同幕角色页原文，限 150 字且不可重复。")
        seen.add((goal["stage"], goal["quote"]))

    grants = _grants(role)
    restricted = set()
    for i, rule in enumerate(bounds, 1):
        where = f"{seat}.boundaries 第 {i} 项"
        require(isinstance(rule, dict) and set(rule) == {"license", "quote", "against", "channels"},
                f"{where} 需填写 license、quote、against、channels。")
        key = rule["license"]
        require(isinstance(key, str) and key in grants and key not in restricted
                and rule["quote"] == grants[key]["quote"]
                and sum(g["quote"] == rule["quote"] for g in grants.values()) == 1
                and _page(role["book"], rule["quote"], kind="rule"),
                f"{where} 须绑定本角色唯一的规则引文和对应许可编号，每个编号只能限制一次。")
        restricted.add(key)
        require(_page(role["book"], rule["against"], kind="memory"),
                f"{where} 的 against 须唯一引用本人经历页原文，限 150 字。")
        channels = rule["channels"]
        require(isinstance(channels, list) and channels, f"{where} 缺少渠道和完整听众。")
        routes = set()
        for c in channels:
            require(isinstance(c, dict) and set(c) == {"private", "audience"},
                    f"{where} 每个渠道需填写 private 和 audience。")
            route = _channel(c["private"], c["audience"], seat, roles)
            require(route and route not in routes, f"{where} 须列出含本人的完整听众，渠道不可重复。")
            routes.add(route)


def validate_case(case):
    """Called after the format-3 book and original permission checks."""
    for seat, role in case["roles"].items():
        validate_role(seat, role, case["roles"])
    return case


def _received(view, packet):
    """Intersect eligible pages with the actual planner input, including its text."""
    sent = packet.get("materials")
    if not isinstance(sent, list):
        return {}
    pages = {p["id"]: p for p in view.material
             if p["kind"] in ("memory", "rule") and p["owner"] == view.seat and p["stage"] <= view.stage}
    rows = [p for p in sent if isinstance(p, dict) and isinstance(p.get("id"), str) and p["id"] in pages]
    counts = Counter(p["id"] for p in rows)
    return {p["id"]: pages[p["id"]] for p in rows if counts[p["id"]] == 1
            and type(p.get("stage")) is int
            and all(p.get(k) == pages[p["id"]][k] for k in ("owner", "kind", "stage", "text"))}


def priorities(role, view):
    """Find eligible goal pages before truncation. This list grants no permission."""
    inventory = dict(private=bool(view.peer), hearers=view.audience, you=view.seat,
                     materials=list(view.material), permission=view.permissions)
    possible = scoped(role, view, inventory)
    return list(dict.fromkeys([o["source"] for o in possible["objectives"]]
                               + list(possible["required"].values())))


def scoped(role, view, packet):
    """Project validated settings into one planning call. Never consult chat or the full book."""
    result = dict(objectives=[], allowed=[], required={})
    route = _channel(packet.get("private"), packet.get("hearers"), view.seat, view.roles)
    if packet.get("you") != view.seat or route != (bool(view.peer), frozenset(view.audience)):
        return result
    pages = _received(view, packet)
    for goal in role.get("objectives", []):
        page = _page(pages.values(), goal["quote"], stage=goal["stage"])
        if page:
            result["objectives"].append(dict(stage=page["stage"], source=page["id"], quote=goal["quote"]))

    delivered = packet.get("permission")
    if not isinstance(delivered, dict):
        return result
    grants = _grants(role)
    limits = {b["license"]: b for b in role.get("boundaries", [])}
    for key, grant in view.permissions.items():
        # The selector can share its permission mapping with the View. Compare
        # against the author's original numbered declaration independently.
        if (key not in grants or delivered.get(key) != grant or not isinstance(grant, dict)
                or not isinstance(grant.get("source"), str)):
            continue
        source = pages.get(grant["source"])
        if (not source or source["kind"] != "rule" or grant != dict(grants[key], source=source["id"])
                or grant["quote"] not in source["text"]):
            continue
        limit = limits.get(key)
        if limit:
            if grant["quote"] != limit["quote"] or not any(
                    _channel(c["private"], c["audience"], view.seat, view.roles) == route
                    for c in limit["channels"]):
                continue
            fact = _page(pages.values(), limit["against"], kind="memory")
            if not fact:
                continue
            result["required"][key] = fact["id"]
        result["allowed"].append(key)
    return result
