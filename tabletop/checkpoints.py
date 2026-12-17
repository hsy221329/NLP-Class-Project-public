"""Release one sealed chapter at a time. Keep answers out of earlier prefixes.

The save contains only the commit revisions. Resolve texts against the same
pinned script at observation, request construction and offline replay.
"""
from .common import Invalid, digest


def offered(case,state):
    from .edition import FULL
    if (state["edition"]!=FULL or state["stage"]!=2 or not state["opened"]
            or state["closed"] or state["ballot"]):
        return False
    return len(state.get("checkpoints",()))<4


def publish(case,state,number,confirm):
    if (not offered(case,state) or type(number) is not int or confirm is not True
            or number!=1+len(state.get("checkpoints",())) or digest(case)!=state["edition"]):
        raise Invalid("请按顺序确认向全桌公开当前段的答案。")
    state.setdefault("checkpoints",[]).append(state["rev"]+1)


def issued(case,state,offset):
    if not (stamps:=state.get("checkpoints")):
        return
    from .edition import FULL
    if (state["edition"]!=FULL or digest(case)!=FULL or state["stage"]!=2
            or not isinstance(stamps,list) or len(stamps)>4
            or any(type(r) is not int or not 0<r<=state["rev"] for r in stamps)
            or stamps!=sorted(set(stamps))):
        raise Invalid("阶段复盘与这份对局进度不符。")
    for number,rev in enumerate(stamps,1):
        # Index zero is round one. Index five and the timeline stay sealed.
        row=case["answer"]["chapters"][number]
        yield dict(row,id=f"F{offset+number}",kind="statement",stage=2,owner="*",
                   title="主持人已公开复盘 · "+row["title"],section=number,issued_rev=rev)
