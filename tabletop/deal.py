"""Finite clue decks with per-round quotas. The feasibility test never inspects card text."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
import hashlib

from .common import Invalid


def _flow(edges, demand):
    capacity, links = defaultdict(int), defaultdict(list)
    for left, right, size in edges:
        if size <= 0:
            continue
        capacity[left, right] += size
        links[left].append(right)
        links[right].append(left)
    while demand:
        previous, queue = {None: None}, deque([None])
        while queue and 0 not in previous:
            src = queue.popleft()
            for dst in links[src]:
                if dst not in previous and capacity[src, dst] > 0:
                    queue.append(dst)
                    previous[dst] = src
        if 0 not in previous:
            return False
        cur, amount = 0, demand
        while cur is not None:
            amount = min(amount, capacity[previous[cur], cur])
            cur = previous[cur]
        cur = 0
        while cur is not None:
            src = previous[cur]
            capacity[src, cur] -= amount
            capacity[cur, src] += amount
            cur = src
        demand -= amount
    return True


def remaining_feasible(case, history):
    """Cover ALL still-open quotas, including future stages. None=source, 0=sink.

    Each stage partitions legal pools into disjoint groups. A group specifies
    the required number and optional per-pool caps. Cards in a pool unlock together.
    """
    left = Counter(c["pool"] for c in case["deck"])
    drawn = Counter((e["stage"], e["seat"], e["pool"]) for e in history)
    left.subtract(e["pool"] for e in history)
    if any(n < 0 for n in left.values()):
        return False
    edges = [(None, pool, n) for pool, n in left.items()]
    demand = 0
    for i, stage in enumerate(case["stages"], 1):
        for seat in case["roles"]:
            for j, group in enumerate(stage.get("draw", [])):
                needed = group["count"] - sum(drawn[i, seat, p] for p in group["pools"])
                if needed < 0:
                    return False
                if needed == 0:
                    continue
                demand += needed
                node = (i, seat, j)
                edges.append((node, 0, needed))
                for pool in group["pools"]:
                    spec = case["pools"][pool]
                    if seat == spec.get("exclude") or i < spec.get("from", 1):
                        continue
                    cap = group.get("caps", {}).get(pool, group["count"])
                    edges.append((pool, node, min(needed, cap - drawn[i, seat, pool])))
    return _flow(edges, demand)


def quota(stage):
    return sum(g["count"] for g in stage.get("draw", []))


def active(case, state):
    i = state["stage"]
    if not i or state["closed"]:
        return None
    stage = case["stages"][i-1]
    received = Counter(x["seat"] for x in state["draws"] if x["stage"] == i)
    return next((s for s in stage.get("order", case["roles"]) if received[s] < quota(stage)), None)


def choices(case, state):
    seat = active(case, state)
    if not seat:
        return []
    i = state["stage"]
    previous = state["draws"]
    here = Counter(e["pool"] for e in previous if e["stage"] == i and e["seat"] == seat)
    result = []
    for group in case["stages"][i-1]["draw"]:
        if sum(here[p] for p in group["pools"]) >= group["count"]:
            continue
        for p in group["pools"]:
            pool = case["pools"][p]
            if seat == pool.get("exclude") or pool.get("from", 1) > i:
                continue
            if here[p] >= group.get("caps", {}).get(p, group["count"]):
                continue
            opt = dict(seat=seat, stage=i, pool=p)
            if remaining_feasible(case, [*previous, opt]):
                result.append(p)
    return result


def draw(case, state, pool):
    if pool not in choices(case, state):
        raise Invalid("暂不能选这个区域。请留意本轮上限及后续席位的配额。")
    seen = {x["id"] for x in state["draws"]}
    available = (c for c in case["deck"] if c["pool"] == pool and c["id"] not in seen)
    card = min(available, key=lambda c: hashlib.sha256((state["seed"]+"|"+c["id"]).encode()).digest())
    state["draws"].append(dict(seat=active(case, state), stage=state["stage"], pool=pool, id=card["id"]))


def auto(case, state, *, include_human=False):
    """Choose legal areas only, without peeking at card contents. Follow earlier leads."""
    while (seat := active(case, state)) and (seat != state["human"] or include_human):
        i = state["stage"]
        counts = Counter(d["pool"] for d in state["draws"] if d["seat"] == seat and d["stage"] == i)
        from .working import next_search
        lead = next_search(state["turns"],seat,i)
        options = choices(case, state)
        if not options:
            raise Invalid("没有满足配额的分配方案。请检查剧本设置。")

        def priority(pool):
            # Prefer newly available areas and an explicit investigation request.
            rank = (1.9 if lead == pool else 0.0)
            if i > 1 and case["pools"][pool].get("from", 1) == i:
                rank += 2.5
            tie = hashlib.sha256(f"{state['seed']}|{i}|{seat}|{pool}".encode()).hexdigest()
            return rank - 2 * counts[pool], tie

        draw(case, state, max(options, key=priority))
