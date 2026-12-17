"""Bounded last reply to a follow-up. No new inferences from rejected drafts."""
import re

from ..retrieval import retrieve
from .discussion import QUOTED


def choices(packet, own):
    """Only use a prior utterance for uncertainty, never as proof of a fact."""
    question = next(m["text"] for m in packet["history"] if m["id"] == packet["reply"]["request"])
    line = QUOTED.sub("",question)
    gap = "这点我还说不准。"
    if re.search(r"谁|哪个人|哪位",line):
        gap = "具体是谁，我也没认出来。"
    elif re.search(r"几点|哪天|什么时候",line):
        gap = "具体时间我没弄清楚。"
    elif re.search(r"为什么|为啥",line):
        gap = "为什么会这样，我还没想明白。"
    result = {"unsure":dict(source=own["id"],text=gap)}
    # Limit factual read-backs to short, intact statements on issued pages.
    # In particular, never turn an invitation or a chat header into an event.
    public = packet["sharing"]["sources"].get("shared",())
    rows = []
    for page in packet["materials"]:
        if page["id"] not in public or page.get("partial") or page["kind"] != "clue":
            continue
        for raw in page["text"].splitlines():
            if not raw.startswith(("（已知","【已知","已知：")):
                continue
            if re.search(r"如果|假如|除非|只要|只有|要是|并非|[?？]",raw):
                continue
            note = (raw.removeprefix("（已知").removeprefix("【已知").removeprefix("已知：")
                    .removesuffix("）").removesuffix("】").removesuffix("。"))
            # Split only an explicitly conjoined second statement. Each
            # candidate must occur verbatim on this single delivered page.
            for fact in note.split("，且"):
                if (not 4 <= len(fact) <= 48 or "涂黑" in fact or "〔" in fact
                        or re.search(r"[「」]|^的",fact)):
                    continue
                rows.append(dict(id=str(len(rows)),source=page["id"],text=fact))
    # An alias can find the relevant row. It cannot change the name in it.
    aliases = [alias for name,alias in packet["roles"].items() if name in line]
    scores = retrieve(rows," ".join([question,*aliases]))
    for row in sorted(rows,key=lambda x:-scores[x["id"]]):
        if scores[row["id"]] <= 0 or len(result) >= 4:
            break
        text = row["text"]
        if text in own["text"]:
            continue
        result["read"+row["id"]] = dict(source=row["source"],excerpt=text,
                                           text=f'公共线索上写的是「{text}」。')
    return result


def selection(packet, action):
    options = packet["single_source"]["choices"]
    pick = action.get("pick")
    if set(action) != {"pick"} or not isinstance(pick,str) or pick not in options:
        raise ValueError("请选择一个当前可用的短答。")
    selected = options[pick]
    source = selected["source"]
    unsure = pick == "unsure"
    return dict(goal="说明上句话的把握" if unsure else "读回与追问有关的公共原文",
                view="未能核实追问的内容。" if unsure else selected["excerpt"],
                based=[source], units=[dict(text=selected["text"],refs=[source])],
                move="回应",to="",disclosure="保留" if unsure else "据实",
                against="",question="",focus="",change="",next="",seek="")
