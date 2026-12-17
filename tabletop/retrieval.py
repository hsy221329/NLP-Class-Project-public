"""Sparse Chinese retrieval and typed overlap cues. No solution vocabulary or per-case lists."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from math import log1p
import re
import unicodedata

_DIGITS = "零一二三四五六七八九"
_NUM = r"(?:\d{1,2}|[零〇一二两三四五六七八九十]{1,3})"
TIME = re.compile(rf"(?<!\d)({_NUM})(?:\s*[:：]\s*({_NUM})|[点时](半|一刻|三刻|{_NUM})?分?)")
HOLD = re.compile(r"一直|都在|没.*(?:走|离|出|动|去)|始终|整晚|从未|直到|全程|之后|以后|其间|期间|以前")
REVISE = re.compile(r"更正|说错|记错|改口|刚才.+不对|应该是|其实是|不对[，。]")
QUESTION = re.compile(r"谁|哪里|哪儿|多少|[么吗呢？?]|几点|哪段|怎么|有没有|能否")
ACTION = re.compile(r"见过|看见|听见|回到|到过|去过|进去|离开|走过|拿过|碰过|碰到|见到|一直|出门|签过")


def chinese_number(s):
    if not s:
        return 0
    if s in ("半","一刻","三刻"):
        return {"半":30,"一刻":15,"三刻":45}[s]
    s=s.replace("两","二").replace("〇","零")
    if s.isdigit():
        return int(s)
    if "十" in s:
        left,right=s.split("十",1)
        return (chinese_number(left) if left else 1)*10+chinese_number(right)
    return int("".join(str(_DIGITS.index(c)) for c in s))


@lru_cache(maxsize=2048)
def times(text):
    found=[]
    for m in TIME.finditer(text):
        if text[m.end():m.end()+1] in ("候","间","期","钟") and "时" in m[0]:
            continue
        hour,minute=chinese_number(m[1]),chinese_number(m[2] or m[3])
        if hour < 24 and minute < 60:
            found.append(hour*60+minute)
    return tuple(found)


@lru_cache(maxsize=3072)
def tokens(text):
    normalized = unicodedata.normalize("NFKC",text).casefold()
    terms=[]
    for run in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+",normalized):
        if run.isascii() or len(run)==1:
            terms.append(run)
        else:
            terms.extend(run[i:i+2] for i in range(len(run)-1))
    terms.extend(f"@{t}" for t in times(normalized))
    return tuple(terms)


def retrieve(rows, query):
    """Return BM25 scores for verbatim scoped rows, k1=1.2, b=.75."""
    q=set(tokens(query))
    counts={r["id"]:Counter(tokens(r["text"])) for r in rows}
    n=len(counts)
    sizes={i:c.total() for i,c in counts.items()}
    mean=sum(sizes.values())/(n or 1) or 1
    df=Counter(term for c in counts.values() for term in c.keys() & q)
    return {i:sum(log1p((n-df[t]+.5)/(df[t]+.5))*c[t]*2.2/
                  (c[t]+1.2*(.25+.75*sizes[i]/mean)) for t in sorted(c.keys() & q))
            for i,c in counts.items()}


def affinity(a,b):
    """A soft link only. Overlap, mention or compatible time cannot prove contradiction."""
    ta,tb=set(tokens(a)),set(tokens(b))
    if not ta or not tb:
        return 0.
    return min(1.,len(ta & tb)/(min(len(ta),len(tb))**.65))


def timing_pair(a,b):
    ta,tb=times(a),times(b)
    if not ta or not tb:
        return 0
    nearby=min(abs(x-y) for x in ta for y in tb)
    if nearby>120:
        return 0
    return (1.5 if nearby==0 else 1.0 if nearby<=35 else .5) + (1.2 if HOLD.search(a+b) else 0)
