"""Recognize joint requests, separate from who the story is about.

Only consumes a public roster and the player's own utterance. Keep the older
grammar as the tie-breaker for single questions and corrections. No model,
card content, author tags, or future messages are used.
"""
from __future__ import annotations

from functools import lru_cache
import re

from .discussion import QUOTED, spoken

GROUPS=("两个","两位","两人","二位","俩","两边","两部","两家","三位","仨","三人","三个")
_GROUP="(?:"+"|".join(GROUPS)+")"
# Indicative questions ("谁先到") can sound like requests. Look for response
# acts, participant pronouns, or genuinely distributive instructions.
_VERBS=(r"(?:贴|发|给|翻|找|讲|说|报|列|回答|答一|回一|回下|出示|核对|确认|交代|"
        r"复述|解释|补充|查|对一|整理|还原|抄|看|读|说下|介绍|分享|帮忙|帮我|谈谈|来一)")
_GROUP_NOUN=re.compile(rf"^(?:(?:那|这|你们?|麻烦)?{_GROUP}|你们|你俩|你仨|各位)")
_ASK=re.compile(rf"^(?:请|麻烦|能不能|可不可以|可以|能否|能|帮忙|帮我|给我|来|都|先|各自|各|每人|一人|分别|轮流|一起){{0,5}}{_VERBS}")
_EACH=re.compile(r"^(?:请|想请|麻烦|能不能|可以|能|能否)?(?:每人|分别|各自|一人|轮流|各|逐个)")
_ONE=re.compile(r"选一(?:人|位|个)|随(?:便|意)(?:挑|找|选)?一(?:个|位|人)|(?:任|只)(?:选|要|挑|请)?(?:其一|一人|一个|一位)|谁(?:愿意|方便|能|来|有空)|其中(?:的)?一(?:人|位|个)|(?:派|推)个代表|一个人(?:就|来|回|答)|不用(?:都|各自)|二选一")
_UNDO=re.compile(r"(?:我)?(?:只问|其实问的是|改问|问错了|算了|不用答|先别答|不必回答|不问了|别抢答|别回答|不用回)")
_REPORTED=re.compile(r"(?:说过|说|写着|原话|转述|记着|问过|提到|复制)(?:是|的)?[：:，,]?\s*$")
_JOIN=r"(?:\s*(?:、|，|,|和|跟|与|还有|以及|及|&|＋|\+)\s*|\s+)"


@lru_cache(maxsize=32)
def _roster(names):
    aliases={s:s for s in names}
    # A short title is usable only with a unique referent.
    teachers=[s for s in names if s.endswith("老师")]
    if len(teachers)==1:
        aliases["老师"]=teachers[0]
    name="(?:"+"|".join(map(re.escape,sorted(aliases,key=lambda k:-len(k))))+")"
    start=r"(?:^|[，,。！!？?；;：:\n])\s*"
    directive=r"(?:(?:可不可以|能不能|我想|再|想|先)?(?:有请|请问|请|麻烦|让|问一下|我问|我想问|我请|我想请|问的是))?"
    phone=r"(?:(?:负责|拿着|拿|看|管|持有|用|查|翻|守着)\s*)?"
    item=rf"(?:{phone}{name}(?:的?手机(?:的|那边)?|那边)?)"
    return (aliases, re.compile(name), re.compile(start+rf"(?P<ask>{directive})\s*(?P<list>{item}(?:{_JOIN}{item})+)"),
            re.compile(start+rf"(?P<ask>{directive})(?P<name>{name})\s*[，,：:]?\s*(?:你)?"
                       rf"(?P<when>先|再|然后|接着|随后|也|最后|来)?(?:按[^，。！？]{{1,12}}?)?(?P<verb>{_VERBS})"))


def joint(text,names,earlier):
    """Return a joint request or an explicit abstention. Respect manual routing upstream."""
    words=QUOTED.sub("…",spoken(text))
    if len(names)<2 or re.search(r"[@＠]",words) or earlier[1]:
        return earlier
    aliases,find,group,solo=_roster(tuple(sorted(names)))
    hints=[]
    for match in group.finditer(words):
        raw=match["list"]
        people=tuple(dict.fromkeys(aliases[s] for s in find.findall(raw)))
        if len(people)<2:
            continue
        lead=match["ask"]
        body=words[match.end():]
        tail=body.lstrip("，,：: \t")
        sentence=re.split(r"[。！？!?；;\n]",tail,maxsplit=1)[0]
        # The mention lies inside a quotation, a disjunction, or a correction.
        if (_ONE.search(sentence) or _UNDO.search(body) or _REPORTED.search(words[:match.start()+1])
                or tail.startswith(("的","谁","哪个","哪位","不需要","不用","不用答","别","先别"))):
            if set(earlier[0])==set(people):
                earlier=((),False)
            continue
        title=_GROUP_NOUN.match(tail)
        if title:
            tail=tail[title.end():].lstrip("，,：: \t")
        direct=bool(lead and lead not in ("请问","问一下","问的是"))
        separated=bool(re.match(r"^\s*[，,：:]",body))
        ask=bool(_ASK.match(tail) and (title or direct or separated or _EACH.match(tail)))
        if ask or (_EACH.match(tail) and (title or separated or direct) and re.search(r"[?？吗呢]",tail)):
            hints.append((match.start(),people))
    parts=[]
    for m in solo.finditer(words):
        if m["when"] or m["ask"]:
            parts.append((m.start(),aliases[m["name"]]))
    ordered=tuple(dict.fromkeys(n for _,n in parts))
    if len(ordered)>1 and not _ONE.search(words) and not _UNDO.search(words):
        hints.append((parts[0][0],ordered))
    return (max(hints,key=lambda h:h[0])[1],False) if hints else earlier

# A paired question can appear in different clauses. Require an actual
# address and an answerable predicate for *each* named listener.
_CLAUSE=re.compile(r"[，,。？?！!；;：:\n]|\s{2,}")
_SPEAK=re.compile(r"说|讲|答|谈|报|补|念|贴|解释|交代|读|分享|告诉|还原|复述|列出|核对|回忆|介绍|描述|展示")
_INQUIRE=re.compile(r"[？?]|吗|呢|谁|哪|几点|几时|多少|怎么|如何|有没有|能否|是不是|为何|啥|什么")
_TIMING=re.compile(r"^(先来|先|再来|再|接着|然后|其次|随后|最后|打头|收尾|跟上|轮到|到|也)")
_WITHDRAW=re.compile(r"不用|先听|不要说|别说|别回|不必|等等|改口|算了|先别|撤回|我自己|转告")
_REPORTING=re.compile(r"说的是|问的是|写的是|看到的是|抄的是|原文是|原话是|发给我的|刚才(?:还|也)?说|说过")
_LIMITED=re.compile(r"谁(?:先|最后|第一个)|到底谁|哪个(?:人)?先|[选挑推]一?个(?:人)?(?:代表|出来)|任意一个|不用你们都|有人能|哪一位|还是|只需要|只有一位")


def distributed(text,names,baseline):
    """A list of local requests, not a list of all people mentioned."""
    words=QUOTED.sub("…",spoken(text))
    if (len(names)<2 or baseline[1] or re.search(r"[@＠]",words) or
            _ONE.search(words) or _UNDO.search(words) or _LIMITED.search(words)):
        return baseline
    aliases,find,group,_=_roster(tuple(sorted(names)))
    lines=[p.strip() for p in _CLAUSE.split(words) if p.strip()]
    starts=[]
    for i,part in enumerate(lines):
        front=_TIMING.match(part)
        offset=front.end() if front else 0
        seat=find.match(part,offset)
        if not seat:
            continue
        name=aliases[seat[0]]
        after=part[seat.end():].strip()
        if after.startswith(("和","跟","与","的","、","以及","还有")):
            continue
        starts.append((i,name,front[0] if front else "",after))
    requests=[]
    for j,(i,name,when,tail) in enumerate(starts):
        stop=starts[j+1][0] if j+1<len(starts) else len(lines)
        details=([tail] if tail else [])+lines[i+1:stop]
        body="，".join(details[:3])
        if _WITHDRAW.search(body) or _REPORTING.search(body):
            continue
        if order:=_TIMING.match(tail):
            when=order[0]
        if not body and when and requests:
            requests.append(name)
            continue
        # A holder addressed by title may speak in the second person.
        second=body.startswith(("你","您")) and not body.startswith(("你们","你俩"))
        direct=not tail and body.startswith(("请","麻烦","帮","能","可以"))
        if not (when or second or direct):
            continue
        if (_SPEAK.search(body) or second and _INQUIRE.search(body) or direct and _ASK.match(body)
                or when and requests and body==when):
            requests.append(name)
    unique=tuple(dict.fromkeys(requests))
    if len(unique)>=2 and set(baseline[0]).issubset(unique):
        return unique,False
    # Resolve an earlier list only if the new distributive question has
    # exactly one antecedent and does not change to a different addressee.
    groups=list(group.finditer(words))
    if len(groups)==1 and not baseline[0]:
        call=groups[0]
        tail=words[call.end():]
        audience=tuple(dict.fromkeys(aliases[n] for n in find.findall(call["list"])))
        if (len(audience)>1 and re.match(r"^\s*[,，:：]",tail)
                and not _REPORTING.search(words[:call.start()])
                and re.search(r"(?:你俩|你们|两位)[^。！？?]{0,20}(?:各自?|分别|都|每人)",tail)
                and (_INQUIRE.search(tail) or _SPEAK.search(tail))):
            return audience,False
    return baseline
