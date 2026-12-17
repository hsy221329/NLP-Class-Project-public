"""Expose navigation only at the end of a receipt, never as new evidence.

The base contains whole text, original speaker/direction, rules, grants,
case operations and the actor's own notes. Everything removed here can be
reconstructed from that exact receipt. The compact policy adds only pointers.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from ..common import compact
from . import threads


def core(packet):
    """An idempotent projection. Never rewrite a source or infer a permission."""
    body=deepcopy(packet)
    body.pop(threads.SURFACE,None)
    if "聊天索引" in body:
        # Direction and page dates stay available for display and quote audit.
        for row in body["materials"]:
            row.pop("发话人与句首",None)
        body.pop("本次实收对照",None)
        body.pop("招呼语的发送方向",None)
    else:
        body.pop("本席对照",None)
    scope=body.pop("听众依据",{})
    if scope.get("仅自己提醒"):
        body["听众依据"]={"仅自己提醒":scope["仅自己提醒"]}
    if "本轮来话" in body:
        body["本轮来话"]=body.pop("本轮来话")
    return body


def group(items,view):
    """Group identical paths, retaining who said a thing in which room."""
    others=[n for n in view.audience if n!=view.seat]
    groups=defaultdict(list)
    for item in items:
        if item["speaker"]:
            who="我" if item["speaker"]==view.seat else item["speaker"]
            label=who+("私聊" if item["scope"]=="私聊说法" else "公聊")
        else:
            seen=[n for n in others if n in item["recipients"]]
            access="仅我" if not seen else "在场均" if seen==others else "我和"+"、".join(seen)
            label=access+("领卡" if item["access"]=="我抽到" else "领原件")
        groups[label].append(item["source"])
    return dict(groups)


def select(view,packet,request,limit,*,focused):
    """The focused condition never exceeds the *original* serialized length."""
    before=len(compact(packet))
    base=core(packet)
    size=len(compact(base))
    room=min(limit,before,size+360)
    nav={}
    receipt=dict(request=request,links=[],same=[],dates={},recall={},status="撤去辅助索引",chars=0)
    if focused:
        matches,actions,_=threads.collect(view,base,request,normalize=True)
        receipt["status"]="未命中"
        for _,link in matches:
            if link["field"]=="人名":
                continue
            ids=group(link["items"],view)
            trail=dict(词=link["term"],**ids)
            new={**nav,"同词待核":[*nav.get("同词待核",[]),trail]}
            if len(compact({**base,threads.SURFACE:new}))<=room:
                nav=new
                receipt["links"].append(link)
            elif not nav:
                receipt["status"]="余量不足"
        if nav:
            before_actions={i["source"]:actions[i["source"]] for link in receipt["links"]
                            for i in link["items"] if i["source"] in actions}
            with_actions={**nav,"当时选择":before_actions}
            if before_actions and len(compact({**base,threads.SURFACE:with_actions}))<=room:
                nav=with_actions
                receipt["recall"]=before_actions
            base[threads.SURFACE]=nav
            receipt.update(status="已给提示",chars=len(compact(base))-size)
            if "本轮来话" in base:
                base["本轮来话"]=base.pop("本轮来话")
    after=len(compact(base))
    if after>min(limit,before):
        raise ValueError("附注超出原预算")
    return base,receipt,dict(original=before,core=size,visible=after)
