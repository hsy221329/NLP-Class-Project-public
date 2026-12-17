"""A public request has a span, addressees and a response cardinality.

Extract once per address, then resolve the outstanding set. A mention by
itself or an optional call for one volunteer never adds a group obligation.
No game terms, private evidence, actor state or answer-derived features.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import address
from .discussion import QUOTED,spoken

_BREAK=re.compile(r"[。！？!?；;\n]")
_CLOSE=re.compile(r"算了|改问|换问|撤回刚才|取消|不用(?:了|回答|答|说|回)?[，,。；;！!\s]|先别答")
_ANY=re.compile(r"(?:选|找|推|派|挑).{0,3}(?:一个|一位|代表|个人)|(?:任意|随便|随意)?哪位|只要一|一个人.{0,4}就|"
                r"其中一|(?:谁|有一个人)(?:愿意|先|方便|能|来|有空)|不用.{0,6}都|那位.{0,10}就行")
_EACH=re.compile(r"各自|每人|每位|各[说答选挑报]|分别|一人一")
_ABOUT=re.compile(r"^(?:的|谁先|谁是|谁跟|谁和|哪一个|哪个人|[他她]们|[他她]俩|那两位.{0,3}(?:到|在)|要是|是不是一起)")
_ADDR=re.compile(r"^(?:(?:那|还有|换|轮到|再|然后|接着|最后|先|接下来|还是|现在|请|麻烦|帮我)\s*)+")
_HOST=re.compile(r"(?:说|问|转告|写|原文|原话|提到|告诉我|记录)(?:过|的|着|是)?[：:，,]?\s*$")
_PAUSE=re.compile(r"^\s*[,，:：\s]")
_DIRECT=re.compile(r"^(?:你|您|能否|能不能|请|麻烦|帮|各|分别|轮流|每人|一人|两位|二位|一起|都|先|再|接着)")
_TURN=re.compile(r"^(?:你|您)?(?:先|再|接着|然后|最后|随后|也|还有|轮到|打头|收尾)")
_STATEMENT=re.compile(r"^[^?？。！,，]{0,7}(?:的是|说是|说过|说了|提到|刚说|写着|告诉了)")
_TASK=re.compile(r"^(?:直接|先|再|接着|最后|现在|都|一起|各|帮忙|给我|请|麻烦|帮我|能不能|可以|也|来|你们?)*"
                 r"(?:说说|说下|说一|讲讲|讲下|看看|看下|查查|核对|回答|复述|念|贴|读|补充|解释|报|告诉我|说吧|怎么想|怎么看)")


@dataclass(frozen=True)
class Act:
    people: tuple
    span: tuple
    cardinality: str


def scan(text,names):
    """Offsets refer to the quotation-masked public speech, not the original."""
    aliases,find,group,_=address._roster(tuple(sorted(names)))
    line=QUOTED.sub("…",spoken(text))
    close=list(_CLOSE.finditer(line))
    offset=close[-1].end() if close else 0
    words=line[offset:].strip("，,。：: ")
    found=[]
    # First token after the clause boundary must actually name a seat.
    for m in re.finditer(r"(?:^|(?<=[，,。！？!?；;：:\n])|\s{2,})\s*",words):
        i=m.end()
        prefix=_ADDR.match(words[i:])
        j=i+(prefix.end() if prefix else 0)
        chain=group.match(words[j:])
        single=find.match(words,j)
        if not chain and not single:
            continue
        ordered=prefix and _TURN.match(prefix[0]) and single
        if chain and not (ordered and words[single.end():].startswith(("，",","))):
            raw=chain["list"]
            start=j+chain.end()
        else:
            raw=single[0]
            start=single.end()
        if found and j<found[-1].span[1]:
            continue
        people=tuple(dict.fromkeys(aliases[k] for k in find.findall(raw)))
        found.append(Act(people,(i,start),"mentioned"))
    for idx,act in enumerate(found):
        i,start=act.span
        stop=found[idx+1].span[0] if idx+1<len(found) else len(words)
        segment=words[start:stop]
        tail=segment.lstrip("，,：: ")
        plural=len(act.people)>1
        direct=_DIRECT.match(tail) or re.search("请|麻烦",words[i:start])
        pause=_PAUSE.match(segment)
        finish=_BREAK.search(tail)
        body=tail[:finish.end() if finish else None]
        if _HOST.search(words[:i]) or _ABOUT.match(tail) or tail.startswith(("不用","不必","别答")):
            continue
        if plural and not _EACH.search(body) and (_ANY.search(segment) or address._ONE.search(body)):
            yield Act(act.people,act.span,"one")
            continue
        task=bool(_TASK.match(tail) or address._ASK.match(tail))
        question=address._INQUIRE.search(body)
        if plural:
            if (task and (pause or direct) or direct and (question or address._SPEAK.search(body))
                    or pause and question and not re.search("谁先|哪位|谁和谁",body)):
                yield Act(act.people,act.span,"each")
        elif (not _STATEMENT.match(tail) or tail.startswith(("你","您"))) and (
                task and (pause or direct or _TASK.match(tail)) or direct and question or pause and (question or direct)
                or _TURN.match(words[i:]) or _TURN.match(tail) and (address._SPEAK.search(body)
                or idx>0 and re.fullmatch(r"(接着|最后|收尾|再来)[。！!\s]*",body))):
            yield Act(act.people,act.span,"each")


def parse(text,names,base):
    if len(names)<2 or base[1] or re.search("[@＠]",QUOTED.sub("",spoken(text))):
        return base
    acts=list(scan(text,names))
    required=tuple(dict.fromkeys(s for a in acts if a.cardinality=="each" for s in a.people))
    if len(required)>1:
        return required,False
    if any(a.cardinality=="one" for a in acts) or _CLOSE.search(QUOTED.sub("",spoken(text))):
        return (),False
    return base
