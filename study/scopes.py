"""One-shot first readings of selected real releases. No network, no automatic retries."""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import secrets

from audit.binding import ARCHIVED,SCHEMA,origin,packet,rubric,validate
from audit.history import History, require
from audit.replay import replay
from tabletop.common import RUNTIME,compact,digest,read_json,save_json

def build(turn,task):
    body=packet(turn,task["fragments"],page=task["page"],rule=task["rule"],schema=task.get("schema",ARCHIVED))
    request=dict(id=task["id"],messages=[dict(role="system",content=rubric(bool(task["page"]))),
                    dict(role="user",content=compact(body))])
    return request,body


def verify_task(root,turn,task):
    rid=task["id"]
    require(isinstance(rid,str) and len(rid)==24 and all(c in "0123456789abcdef" for c in rid),
            "评读编号不符")
    require((task["game"],task["key"])==(turn.moment.game_id,turn.moment.key),"评读串局")
    request,body=build(turn,task)
    require(read_json(root/(rid+".ask.json"))==request and task["body_sha"]==digest(body)
            and task["request_sha"]==digest(request),"评读输入与首稿实收不符")
    result={k:task[k] for k in ("id","worker","model","page","rule","body_sha","request_sha")}
    reply=read_json(root/(rid+".reply.json"))
    require(reply["id"]==rid and isinstance(reply["content"],str),"评读回交编号不符")
    result["reply_sha"]=digest(reply)
    try:
        result["claims"]=validate(body,reply["content"])
    except ValueError as exc:
        result["claims"]=[]
        for f in task["fragments"]:
            start=body["发言正文"].index(f)
            result["claims"].append(dict(fragment=f,start=start,end=start+len(f),error=str(exc)))
    return result


def frozen(root,turn):
    tasks=read_json(root/"tasks.json")
    seal=read_json(root/"seal.json")
    require(seal["tasks"]==digest(tasks),"首轮任务已变更")
    jobs=[verify_task(root,turn,t) for t in tasks if (t["game"],t["key"])==(turn.moment.game_id,turn.moment.key)]
    for job in jobs:
        require(seal["readings"].get(job["id"])==digest(job),"评读稿已变更")
        task=next(t for t in tasks if t["id"]==job["id"])
        job["schema"]=task.get("schema",ARCHIVED)
        job["origin"]=origin(turn)
    return jobs
