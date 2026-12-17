"""One-use tasks for independently reading real flags and matched control utterances."""
import argparse
import secrets

from audit.history import History, require
from audit.evidence import trace
from audit.labels import RUBRIC,packet,validate
from audit.replay import replay
from tabletop.common import RUNTIME, compact, digest, read_json, save_json


def request(turn,fragment,rid):
    body=packet(turn,fragment)
    return dict(id=rid,messages=[dict(role="system",content=RUBRIC),dict(role="user",content=compact(body))])


def read(folder,turn):
    out=[]
    for task in read_json(folder/"tasks.json"):
        if (task["game"],task["key"])!=(turn.moment.game_id,turn.moment.key):
            continue
        rid=task["id"]
        file=folder/(rid+".reply.json")
        result=dict(id=rid,worker=task["worker"],model=task["model"],fragment=task["fragment"],
                    game=task["game"],key=task["key"],evidence_sha=digest(trace(turn)))
        if not file.is_file():
            out.append(dict(result,error="尚未回交"))
            continue
        reply=read_json(file)
        expected=request(turn,task["fragment"],rid)
        require(digest(expected)==task["sha"] and expected==read_json(folder/(rid+".ask.json"))
                and reply["id"]==rid,"评审资料与发言记录不符")
        try:
            answer=validate(packet(turn,task["fragment"]),reply["content"])
            out.append(dict(result,**answer,reply_sha=digest(reply)))
        except ValueError as exc:
            out.append(dict(result,error=str(exc),reply_sha=digest(reply)))
    return out
