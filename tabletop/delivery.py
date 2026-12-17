"""Surface realization candidates. Preserve the approved proposition when an anchor changes."""
from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher
import re

from .retrieval import times

VOICE_TIGHT = """你为正在玩中文剧本杀的玩家做一次轻微口语润色。输出 JSON {"text":"台词"}。
只编辑 public_meaning。它已经是本人第一人称的台词。当面和朋友一起玩，语气放松，保留一点个性。允许原句照用，允许缩短重复措辞。不能加入新细节、新问题或旁白。绝不能换人、改时间顺序、增减否定、添加因果。原句的“你”指 reply_to，不能改成“我”。不明确的称呼可以直接用人名。拿到关于某人的线索不等于亲眼看见。不确定的不要说死。说到线索，说你查到什么即可。别念材料编号，不要审讯、教训、总结、强行对比或重复开场白。最多一个问题。"""


def close_packet(view,plan):
    return dict(you=view.seat,hearers=view.audience,reply_to=plan["to"],
                public_meaning=plan["content"],voice=view.voice)


def drift(view,plan,line):
    """A conservative refusal to paraphrase. No claim to detect semantic equivalence."""
    before=plan["content"]
    if line==before:
        return []
    flags=[]
    if Counter(times(line))!=Counter(times(before)):
        flags.append("时刻变化")
    # Preserve named people and first/second person anchors in sequence, even on omissions.
    people="|".join(re.escape(x) for x in sorted(view.roles,key=len,reverse=True))
    names=re.compile(people+"|我们|你们|自己|我|你|他|她")
    if names.findall(line)!=names.findall(before):
        flags.append("人物指代变化")
    polarity=re.compile("并非|不能|从未|没有|没|不|未|一直|从来|只有|好像|可能|听说|似乎|大概|亲眼")
    if polarity.findall(line)!=polarity.findall(before):
        flags.append("限定语变化")
    if Counter(re.findall(r"\d+|[一二三四五六七八九十两]+",line))!=Counter(
            re.findall(r"\d+|[一二三四五六七八九十两]+",before)):
        flags.append("数字变化")
    diff=SequenceMatcher(None,before,line,autojunk=False)
    if diff.ratio()<.68 or any(end-start>=10 for op,_,_,start,end in diff.get_opcodes() if op!="equal"):
        flags.append("大段增改")
    return flags
