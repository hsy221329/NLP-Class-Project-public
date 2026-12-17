"""Align two ALREADY shared transcripts. This module never opens a case or a phone.

The first input is what a player posted, not a verified copy of their book.
The other must be an earlier whole-page action on that same channel.
"""
from dataclasses import dataclass
import re

from . import phone_pages as pages
from ..common import digest

MASK="〔原图涂黑〕"
JOIN=re.compile(r"拼(?:接|成|一?[下遍]|起来|回|好|出|合|到一起|在一起|一块)|合(?:并|成一|起来|在一起)|"
                r"还原.{0,15}(?:对话|聊天|这[两段页])|(?:对话|聊天).{0,8}还原|交[错替].{0,5}(?:排|放)|"
                r"(?:补齐|补全|串起|连起).{0,8}(?:这段|两边|双方|聊天|对话)")
STOP=re.compile(r"(?:别|不必|不用|不要|不想|无需|暂不|没让|不需要).{0,10}(?:拼|合并|还原|补|串)|"
                r"(?:怎么|如何|为什么).{0,6}(?:拼|合并|还原)|(?:拼|合并|还原).{0,6}(?:对吗|对不对|的意思|什么意思)|"
                r"只(?:要|告诉|说|列|给|想|看|回|需)|别全文|不要全文|别贴|不用贴|能说明|意味着|有什么|谁[给约说]|"
                r"公共线索|公开线索|时间线|总结|概括|分析|推测|解释|判断|翻译|给结论|告诉我|帮我看|谁说|怎么看")
WORK=re.compile(r"请你|帮(?:我|忙|咱们|大家)|麻烦|能否|可不可以|能不能|"
                r"(?:把|给我|按|帮着).{0,35}(?:列|排|分|算|说|写|标|对比|找|摘|归|整|提取|核实|还原|重组|对照)|"
                r"列[出个一下]|按.{0,5}顺序|摘出|提取|逐[句条行项]|对比一下|复述一下")


def task(text):
    """A request may end with a full stop. Never route on a pasted bubble."""
    line=pages.QUOTED.sub("",text.partition(pages.HEADER)[0])
    if wants_record(line) and JOIN.search(line):
        if (re.search(r"对话|聊天|记录|两[页边份张段条]|原文|这段|双方|黑条|涂黑",line)
                or re.fullmatch(r".{0,12}(?:拼一[下遍]|拼起来|拼接|合并一下)[！!。吧呀啊 ]*",line)):
            return "align"
    return "work" if WORK.search(line) else ""


def wants_record(line):
    if STOP.search(line) or pages.PRIVATE.search(line):
        return False
    if re.search(r"(?<!帮)(?<!给)我(?:们)?(?:已经|自己|来|先|打算|准备|想试试|试着|拼)|拼起来了|拼好了",line):
        return False
    return bool(re.search(r"请|能否|麻烦|帮|给我|能不能|能把|可不可以|我要你|你把|你再|你来|还原出来|"
                          r"(?:^|[，。；\s])(?:把|将|拼|合并|还原|按|一人一句|轮流|交替)",line))


@dataclass(frozen=True)
class Bubble:
    sender: str
    text: str
    line: int
    date: str
    greeting: bool


def _bubbles(text, right, left):
    lines=text.splitlines()
    date=""
    result=[]
    for i,line in enumerate(lines):
        if pages.DATE.fullmatch(line.strip()):
            date=line.strip()
        if m:=pages.BUBBLE.fullmatch(line.strip()):
            greeting=i+1<len(lines) and lines[i+1].startswith("〔系统〕以上是打招呼")
            result.append(Bubble(right if m[1]=="右" else left,m[2],i+1,date,greeting))
    return result


def _compatible(a,b):
    if a.sender!=b.sender or (a.date and b.date and a.date!=b.date) or a.greeting!=b.greeting:
        return False
    return MASK in (a.text,b.text) or a.text==b.text or a.greeting


def _offset(a,b):
    """Choose a unique best contiguous overlap, never skip a bubble in the middle."""
    candidates=[]
    for offset in range(1-len(b),len(a)):
        overlap=[(a[i],b[i-offset]) for i in range(max(0,offset),min(len(a),offset+len(b)))]
        if not all(_compatible(x,y) for x,y in overlap):
            continue
        exact=sum(x.text==y.text!=MASK and len(x.text)>=3 for x,y in overlap)
        anchor=any(x.greeting and y.greeting for x,y in overlap)
        complementary=sum((x.text==MASK)!=(y.text==MASK) for x,y in overlap)
        if not exact and not anchor and (complementary<min(len(a),len(b),2) or len(overlap)<min(len(a),len(b),3)):
            continue
        # A matching greeting or literal bubble is a stronger anchor than
        # alternating black bars. Equal candidates require clarification.
        candidates.append(((anchor,exact,len(overlap)),offset))
    candidates.sort(reverse=True)
    if not candidates or (len(candidates)>1 and candidates[0][0]==candidates[1][0]):
        return None
    return candidates[0][1]


def pair(first,second,roles):
    """Return provenance with original line numbers, never guess missing words."""
    one,two=first["actor"],second["actor"]
    if (one==two or first["stage"]!=second["stage"] or (first["peer"],second["peer"]) not in
            (("",""),(two,one)) or first["text"].count(pages.HEADER)!=1):
        return None
    raw=first["text"][first["text"].index(pages.HEADER):].strip()
    # A player may write the request after the last copied bubble.
    if not pages._single_chat(raw,roles[two]) and pages.request(first["text"]):
        raw=raw.rpartition("\n")[0]
    if (not pages._single_chat(raw,roles[two]) or not pages._single_chat(second["text"],roles[one])
            or any(pages.owner(roles,roles[n])!=n for n in (one,two))):
        return None
    a=_bubbles(raw,one,two)
    b=_bubbles(second["text"],two,one)
    offset=_offset(a,b)
    if offset is None:
        return None
    start=first["text"].partition(pages.HEADER)[0].count("\n")
    lines=[]
    proof=[]
    missing=disputed=0
    previous_date=()
    for i in range(min(0,offset),max(len(a),len(b)+offset)):
        x=a[i] if 0<=i<len(a) else None
        y=b[i-offset] if 0<=i-offset<len(b) else None
        date=next((r.date for r in (x,y) if r and r.date),"")
        if date:
            md=tuple(map(int,re.findall(r"\d+",date)))
            if md<previous_date:
                return None
            previous_date=md
        visible=[m.text for m in (x,y) if m and m.text!=MASK]
        sender=(x or y).sender
        if len(set(visible))>1:
            disputed+=1
            lines.append(f"〔{sender} · 两端显示不同〕\n{one}侧　{x.text}\n{two}侧　{y.text}")
        else:
            missing+=int(not visible)
            lines.append(f"〔{sender}〕{visible[0] if visible else '〔两页均无可见文字〕'}")
        proof.append([start+x.line if x else None,y.line if y else None])
    return dict(refs=[first["id"],second["id"]],lines=proof,text="\n".join(lines),
                missing=missing,disputed=disputed,count=len(lines))


def find(channel, published, last):
    """Bind two posts through their exchange, restricted to this channel and stage."""
    if not last or not channel:
        return None
    # Keep unrelated exchanges and quoted messages out of the work area.
    quote=last.get("quote")
    matches=[]
    prior={}
    for previous,b in zip(channel,channel[1:]):
        prior[previous["id"]]=previous
        a=prior.get(published.get(b["id"]) or previous["id"])
        if not a:
            continue
        if (b["id"] not in published or a["actor"]!=last["actor"] or b["stage"]!=last["stage"]
                or (quote and quote not in (a["id"],b["id"])) or
                (last.get("target") and last["target"]!=b["actor"])):
            continue
        if b["id"]==last["id"] or a["id"]==last["id"]:
            continue
        if not quote and b["id"] not in {m["id"] for m in channel[-7:]}:
            continue
        matches.append((a,b))
    if not matches:
        return None
    if len(matches)>1 and not quote and matches[-1][1]!=channel[-2]:
        return None
    return matches[-1]


def quoted_pair(view,target):
    """Include the already visible attachment on a quoted post, regardless of wording.

    Read access alone never authorizes an action to send it.
    """
    last=view.last
    if (not last or not last.get("quote") or last["actor"]==view.seat or target not in ("",view.seat)
            or view.locks or view.permissions):
        return None
    published={t["id"]:t["plan"].get("responding_to") for t in view.records
               if t["peer"]==view.peer and t["stage"]==view.stage and t["plan"].get("local_action")=="show_page"}
    found=find(view.channel,published,last)
    if found and pair(*found,view.roles):
        return [m["id"] for m in found]


def context(view,target):
    last=view.last
    if (not last or last["actor"]==view.seat or target not in ("",view.seat)
            or view.locks or view.permissions or pages.HEADER in last["text"]
            or not wants_record(pages.QUOTED.sub("",last["text"]))):
        return None
    published={t["id"]:t["plan"].get("responding_to") for t in view.records if t["peer"]==view.peer and t["stage"]==view.stage
               and t["plan"].get("local_action")=="show_page"}
    found=find(view.channel,published,last)
    if not found:
        return None
    a,b=found
    others=[n for n in view.roles if n not in (a["actor"],b["actor"]) and n in last["text"]]
    if others or (task(last["text"])!="align" and
                  not re.search(r"两[页边份段]|双方|对话|聊天|交替|轮流|一人一句|气泡|穿插|黑条",last["text"])):
        return None
    if pair(a,b,view.roles):
        return [a["id"],b["id"]]


def execute(view,packet,index):
    """Validate the selected tool against its received rows again at execution."""
    keys=packet.get("align_shared")
    if not keys or keys!=context(view,packet["reply"]["target"]) or not set(keys)<=set(index["received"]):
        raise ValueError("没有能配对的两页已分享记录。")
    rows={m["id"]:m for m in packet["history"]}
    if any(k not in rows or rows[k]["text"]!=view.rows[k]["text"] for k in keys):
        raise ValueError("拼接材料与当时的原话不一致。")
    result=pair(rows[keys[0]],rows[keys[1]],view.roles)
    if not result:
        raise ValueError("两页不能唯一对齐。")
    text=result.pop("text")
    plan=pages.record_action(view,keys,text,"align_shared")
    plan.update(goal="按双方已分享的气泡顺序拼接",view="只核对已分享的部分，不推断被遮住的字。",
                alignment=result,page_digest=digest(text))
    return plan


def previews(visible,turns):
    """Read-only convenience for existing saves. Never changes a turn or exposes a book."""
    player=visible["human"]
    links={(t["seat"],t["peer"],t["id"]):t["plan"].get("responding_to") for t in turns
           if t["plan"].get("local_action")=="show_page"}
    rooms={}
    for m in visible["messages"]:
        room=m["peer"] if m["actor"]==player else m["actor"] if m["peer"] else ""
        rows=rooms.setdefault((room,m["stage"]),[])
        source=links.get((m["actor"],m["peer"],m["id"]))
        request=next((r for r in reversed(rows) if not source or source==r["id"]),None)
        if (m.get("presentation")=="transcript" and request and request["actor"]==player
                and (result:=pair(request,m,visible["case"]["roles"]))):
            m["preview"]={k:v for k,v in result.items() if k!="lines"}
        elif (m.get("presentation")=="clarification" and len(rows)>=2 and rows[-2].get("preview")
              and rows[-2]["actor"]==m["actor"] and rows[-1]["actor"]==player
              and rows[-1]["quote"] in ("",rows[-2]["id"]) and task(rows[-1]["text"])=="align"):
            # The failed utterance remains as it was. This opens a separate reader.
            m["preview"]=rows[-2]["preview"]
        rows.append(m)
