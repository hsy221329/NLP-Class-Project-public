"""Read only consented course returns. No chat excerpts, messages or notes are printed."""
from collections import defaultdict
import argparse
from pathlib import Path
from statistics import median

from tabletop.common import read_json
from tabletop.store import TRIAL_ITEMS, trial_rating


def collect(indices):
    # Count a resubmission once. Do not guess identities from machine, seat or game counts.
    latest={}
    for index in indices:
        for game in index["games"]:
            if game["mode"]!="live" or game.get("transport") not in ("openlux","deepseek"):
                continue
            for note in game["feedback"]:
                if "rating" not in note:
                    continue
                score=trial_rating(note["rating"])
                if (note["game_id"]!=game["game_id"] or note.get("message") or
                        note.get("rev",0)>game["rev"]):
                    raise ValueError("评分与该局不对应")
                key=(game["game_release"],game["case"],game.get("model",""),game["game_id"])
                if key in latest:
                    old=latest[key]
                    if score["code"]!=old["rating"]["code"]:
                        raise ValueError("同一局出现不同匿名编号，请核对后再统计")
                    if (note["time"],note["id"])<=(old["time"],old["id"]):
                        continue
                latest[key]=note
    return latest


def summarize(latest):
    groups=defaultdict(lambda:defaultdict(list))
    for (version,case,model,_),row in sorted(latest.items()):
        groups[version,case,model][row["rating"]["code"]].append(row["rating"])
    for key,people in groups.items():
        # Same person, multiple plays: one median per question, then one per person.
        values={k:[median(s[k] for s in scores) for scores in people.values()] for k in TRIAL_ITEMS}
        yield key,dict(games=sum(map(len,people.values())),codes=len(people),
                       median={k:median(v) for k,v in values.items()})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="读取组员同意提供的反馈目录或 index.json，按游戏版本、剧本和模型统计。")
    parser.add_argument("paths",nargs="+",type=Path)
    args=parser.parse_args()
    latest=collect(read_json(p/"index.json" if p.is_dir() else p) for p in args.paths)
    print("含评分的不同局数",len(latest),"不同匿名编号",len({r["rating"]["code"] for r in latest.values()}))
    for key,summary in summarize(latest):
        print(*key,summary)
    print("1–5 分。initiative 主动补充，natural 接话自然，burden 带队负担（越低越好）。")
    print("仅统计提供评分的在线对局。匿名编号需结合实际邀请名单核对，不能证明独立真人数量。")
