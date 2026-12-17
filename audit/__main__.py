"""Standalone, read-only replay. New reports go to a unique local directory."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path
import secrets

from tabletop.common import RUNTIME, digest, save_json
from .history import History, require
from .inspect import diagnose, retrospective
from .replay import read_attempt, replay, replay_ballot
from .report import render


def verify(h):
    counts=Counter(steps=len(h.events), uncommitted=h.orphans, failures=len(h.failures))
    counts.update(h.reconciled)
    flags=list(h.feedback())
    counts["flags"]=len(flags)
    for key in h.keys:
        if not h.moment(key).turn or h.state["mode"]!="live":
            continue
        checked=diagnose(h,key)
        d=checked["evidence"]
        counts["actions"]+=1
        counts["spans"]+=len(checked["pieces"])
        counts["program"]+=d["kind"]=="local"
        counts["calls"]+=len(d["attempts"])
        counts["rejected"]+=sum(x["disposition"]=="退稿" for x in d["attempts"])
    for rev,event in h.events.items():
        if event.data["type"]=="count":
            counts["ballots"]+=1
            counts["vote_calls"]+=len(replay_ballot(h,rev))
    for failure in h.failures:
        for meta in failure.data.get("calls",()):
            read_attempt(h,failure,meta)
            counts["failed_calls"]+=1
    return dict(counts)


def write(h, key, *, label_set="", flag_id="", binding_set="",terms=()):
    check=diagnose(h,key,terms=terms)
    # These overlays may only run AFTER the first-pass record is frozen.
    check_hash=digest(check)
    labels=[]
    if label_set:
        from study.annotate import read
        require(label_set.isascii() and label_set.isalnum(),"标注组命名不符")
        labels=read(RUNTIME/"labels"/label_set,replay(h,key))
    combined=None
    if binding_set:
        from study.scopes import frozen
        from .binding import combine
        require(binding_set.isascii() and binding_set.isalnum(),"评读组命名不符")
        turn=replay(h,key)
        combined=combine(turn,frozen(RUNTIME/"binding"/binding_set,turn))
    comment=None
    late=retrospective(h,key,flag_id=flag_id)
    html=render(check,late,labels,binding=combined,edit=comment)
    require(check_hash==digest(check),"事后资料改写了首轮记录")
    root=RUNTIME/"reports"/h.game_id
    folder=root/(datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(4))
    folder.mkdir(parents=True,exist_ok=False)
    save_json(folder/"first.json",check,create=True,pretty=True)
    if combined:
        save_json(folder/"binding.json",dict(first_sha=check_hash,reading=combined),
                  create=True,pretty=True)
    if comment:
        save_json(folder/"edit.json",dict(first_sha=check_hash,reading=comment),create=True,pretty=True)
    save_json(folder/"later.json",dict(first_sha=check_hash,feedback=late,independent=labels),
              create=True,pretty=True)
    with (folder/"index.html").open("x",encoding="utf-8") as f:
        f.write(html)
    return folder/"index.html"


def main():
    p=argparse.ArgumentParser(description="在本机复核一局已结案记录。资料包含剧透与私聊。")
    p.add_argument("game",type=Path,help="原局或已解压回传中的完整 28 位局号目录")
    p.add_argument("turn",nargs="?",help="角色发言编号，私聊带对方名字，例如 山姆/W2")
    p.add_argument("--research-prefix",action="store_true",help="研究者离线复查保留的未结案前缀")
    p.add_argument("--verify",action="store_true",help="逐个复核发言、选票和留存失败回执")
    p.add_argument("--flags",action="store_true",help="列出标记及打开与提交时刻")
    p.add_argument("--flag-id",default="",help="关联其它位置反馈，仍保留原锚点")
    p.add_argument("--labels",default="",help="另附已保留的本地独立 AI 判读组")
    p.add_argument("--binding",default="",help="另附已封存的片段反证与许可评读组")
    p.add_argument("--topic",action="append",default=[],help="按字面词核对原件与发言，可重复指定最多六项")
    args=p.parse_args()
    if not (args.turn or args.verify or args.flags):
        p.error("请选择发言、--verify 或 --flags")
    if (args.flag_id or args.labels or args.binding or args.topic) and not args.turn:
        p.error("指定标注时需要发言编号")
    h=History(args.game.resolve())
    if not h.state["closed"] and not args.research_prefix:
        p.error("对局尚未结案，玩家端暂不开放诊断")
    if args.verify:
        print(h.game_id,verify(h))
    if args.flags:
        for item in h.feedback():
            print(item["id"], item["anchor"] or "整局", item["opened"], "→", item["submitted"],
                  item["by"], item["category"],item["note"][:64].replace("\n"," "))
    if args.turn:
        print(write(h,args.turn,label_set=args.labels,flag_id=args.flag_id,binding_set=args.binding,
                    terms=args.topic))


if __name__=="__main__":
    main()
