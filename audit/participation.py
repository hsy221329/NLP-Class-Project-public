"""Retrospective reading list, never an input to players or first-pass ratings."""
import argparse
import re

from .history import History

CORRECTION=re.compile(r"话说早了|你[^。！？\n]{0,12}(?:说错|搞错|记错|矛盾|没回答|没接住)|不对啊|这不矛盾|我[^。！？\n]{0,8}说过|刚才不是|不是\s*(?:已经\s*)?说(?:了|过)|逻辑不通")
SYNTHESIS=re.compile(r"帮我理一理|总结一下|完整(?:的)?(?:猜测|推理|经过)|能串起来|现在投谁")


def review(state,terms):
    """Public speech only. A lexical first mention does not establish discovery."""
    public=[m for m in state["messages"] if not m["peer"]]
    human=state["human"]
    result={"首次出现":{},"纠错候选":[],"请求综合判断":[]}
    def tag(m):
        return f'{m["id"]} {m["actor"]}（{"玩家席" if m["actor"]==human else "同桌"}）'
    for term in dict.fromkeys(t.strip() for t in terms if t.strip()):
        result["首次出现"][term]=next((tag(m) for m in public if term in m["text"]),"未提及")
    for i,m in enumerate(public):
        if m["actor"]!=human:
            continue
        for label,pattern in (("纠错候选",CORRECTION),("请求综合判断",SYNTHESIS)):
            if not pattern.search(m["text"]):
                continue
            anchor=next((p for p in reversed(public[:i]) if p["stage"]==m["stage"]
                         and p["actor"]!=human and (not m["quote"] or p["id"]==m["quote"])),None)
            follow=[]
            for p in public[i+1:]:
                if p["stage"]!=m["stage"] or p["actor"]==human:
                    break
                follow.append(p)
            result[label].append(dict(发言=tag(m),此前或引用=tag(anchor) if anchor else "",
                                     后续=[tag(p) for p in follow]))
    return result


def main():
    p=argparse.ArgumentParser(description="全桌回顾，按原话定位纠错、请人综合判断和第一次提及。")
    p.add_argument("game")
    p.add_argument("--term",action="append",default=[])
    args=p.parse_args()
    result=review(History(args.game).state,args.term)
    print("仅列公开原话的检索结果。转述、反问或引用也会匹配，不能据此判定发现、误导或纠错成功。")
    for term,who in result.pop("首次出现").items():
        print(term,who)
    for label,items in result.items():
        print(label,len(items))
        for row in items:
            print("　"," → ".join(filter(None,[row["此前或引用"],row["发言"],*row["后续"]])))


if __name__=="__main__":
    main()
