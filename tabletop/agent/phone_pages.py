"""Local evidence actions on a cooperative phone table.

The only cross-device input is what the other player actually posted here.
A layout can rank pages, never establish the words under a black bar.
"""
import re

from ..common import digest
from ..perform import field, guard

HEADER = "〔聊天〕"
INVITE = "请把你那边对应的聊天原文也贴一下吧。"
BUBBLE = re.compile(r"〔([左右])〕\s*(.+)")
DATE = re.compile(r"\d{1,2}月\d{1,2}日")
QUOTED = re.compile(r'“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"|『[^』]*』')
OBJECT = r"(?:原文|原话|原句|聊天记录|转写|这[一整]?页)"
SHOW = r"(?:给我|给大家|发(?!的|过|了|言|现)|贴(?!的|过|了)|抄|出示|提供|读[一给]|分享|复制|(?:看[下看]|想看|能看).{0,2}你)"
VERBATIM = re.compile(SHOW+r".{0,14}"+OBJECT+r"|"+OBJECT+r".{0,10}(?:给我|贴|发[给出过一来]|抄|出示)|"
                      r"(?:按|照|仿照).{0,8}格式.{0,10}(?:给我|发|贴|抄)|"
                      r"(?:你那[里边]|你手机上|你那一页).{0,6}(?:原文|原话|转写).{0,3}(?:呢|看看|发|贴)")
COMPARE = re.compile(r"(?:我们|咱们|一起|互相|双方|来).{0,5}(?:对一下|对对|对一对|核对|对照).{0,5}(?:聊天记录|涂黑|原文)|"
                     r"(?:互换|交换).{0,5}(?:聊天记录|原文|转写)")
NEGATIVE = re.compile(r"(?:不用|不准|别|不要|不必|不需要|无需|不能|不想|不希望).{0,12}(?:原文|原话|照抄|逐字|格式|发|贴|对|公开)|"
                      r"先别说|不方便公开|只.{0,6}(?:一句|那句|一条|日期|时间|总结|概括)")
PRIVATE = re.compile(r"私[聊下信]|单独|别.{0,5}(?:公[开聊]|群里|全桌)|不.{0,6}(?:公[开聊]|群里|全桌)")
ANNOTATION = re.compile(r"〔(?:[左右]·系统|系统|页边)〕.+")
PAGE = re.compile(r"第\s*([0-9]{1,3})\s*页")
PICK = re.compile(r"(?:就|看|发|要|请发)?\s*第?\s*(\d{1,3})\s*页[吧。！! ]*")


def _wants_page(head, *, compare=False):
    # A pasted message, a quoted instruction and an offer to share one's own
    # page are not requests for another player to publish a whole page.
    if head.strip()==INVITE:
        return True
    head=QUOTED.sub("",head)
    if NEGATIVE.search(head) and not PRIVATE.search(head):
        return False
    for clause in re.split(r"[，,。！？!?；;\n]",head):
        if re.search(r"(?<!给)我(?:这边|这里|自己|来|先|刚|现在|也|可以|给你|已经|的)*"
                     r"(?:把.{0,6})?(?:发|贴|分享|抄)",clause):
            continue
        if re.search(r"(?:你|他|她|我).{0,4}(?:发|贴|抄|分享)(?:来|给我|出来)?的|谁.{0,3}(?:发|贴)的",clause):
            continue
        if VERBATIM.search(clause) or (compare and COMPARE.search(clause)):
            return True
    return False


def request(text):
    """Separate instructions from a pasted sheet before deciding who was addressed."""
    head, sep, body = text.partition(HEADER)
    if not sep or HEADER in body:
        return None
    lines = body.splitlines()
    if not lines or not lines[0].strip():
        return None
    # Also allow a question typed after a pasted page. Never execute a bubble.
    tail = lines[-1].strip()
    if not tail.startswith("〔") and len(lines)>2 and not DATE.fullmatch(tail):
        head += "\n" + lines.pop()
    if not _wants_page(head,compare=True) or not _layout(lines[1:]):
        return None
    return head.strip(), lines[0].strip(), lines[1:]


def followup(view):
    """A request for the same text can refer to a prior paste in this channel only."""
    last=view.last
    if (not last or HEADER in last["text"] or not _wants_page(last["text"]) or len(view.channel)<3):
        return None
    pasted,answer=view.channel[-3:-1]
    if (pasted["stage"]!=view.stage or pasted["actor"]!=last["actor"] or answer["actor"]==last["actor"]
            or last["quote"] not in ("",answer["id"]) or last["target"] not in ("",answer["actor"])):
        return None
    prior=request(pasted["text"])
    if prior and owner(view.roles,prior[1])==answer["actor"]:
        return last["text"],prior[1],prior[2]


def owner(roles, tag):
    found = [s for s, name in roles.items() if name == tag]
    return found[0] if len(found)==1 else ""


def _layout(lines):
    return [(m[1],m[2]) for line in lines if (m:=BUBBLE.fullmatch(line.strip()))]


def _rank(pasted, page):
    """Prefer matching dates and contiguous opposing bubbles, tolerating a page break."""
    dates = lambda lines: {x for x in lines if DATE.fullmatch(x)}
    asked, here = dates(pasted), dates(page)
    if asked and here and not asked.intersection(here):
        return None
    # Some bubbles (e.g. a friend request) are visible on both phones.
    # These must match literally. Never interpolate hidden characters.
    def matches(a,b):
        if a[0]==b[0]:
            return False
        mask="〔原图涂黑〕"
        return (a[1]==mask)!=(b[1]==mask) or (a[1]!=mask and a[1]==b[1])
    expected,actual = _layout(pasted),_layout(page)
    # Longest common contiguous run. Do not concatenate across page boundaries.
    runs, best = [0]*(len(actual)+1), 0
    for bubble in expected:
        runs = [0]+[runs[i]+1 if matches(b,bubble) else 0 for i,b in enumerate(actual)]
        best = max(best,max(runs))
    return (bool(asked & here), best) if best else None


def _plan(view, index, key, text, action, *, offered=()):
    row=view.rows[key]
    literal=action=="show_page"
    if key not in index["received"]:
        raise ValueError("未收到这条记录。")
    if literal:
        # Only this branch may deliver a full page. No model-authored text,
        # substitutions, invented attribution, reconstructed masks or user IDs.
        if (row.get("owner")!=view.seat or row.get("kind")!="memory" or row.get("partial")
                or not text.startswith(HEADER) or text!=field(row,"text",1100)
                or key not in index["sharing"]["sources"].get("personal",())
                or key in index["sharing"]["also_shared"]):
            raise ValueError("不能出示这张记录。")
    else:
        guard(view,text)
    return record_action(view,[key],text,action,offered)


def record_action(view,keys,text,action,offered=()):
    """Serialize an already checked local result, never a model draft."""
    row=view.rows[keys[0]]
    literal=action=="show_page"
    disclosure="据实" if literal else "保留"
    source="personal" if literal else "whisper" if view.peer else "table"
    return dict(topic="案情",stance="待查",view="仅出示所见原页。" if literal else "暂未确认，不作推断。",
                next="",seek="",move="回应",to=view.last["actor"] if offered else "",license="",related="",revises="",withheld=[],
                units=[dict(origins=[row.get("kind","testimony")],text=text,refs=keys)],
                using=keys,based=[*keys,*offered],content=text,skipped=[],passed=[],permission_source="",
                source_types=[[source]],goal="出示聊天原页" if literal else "说明还需核对的地方",
                question="",focus="",change="不立项",memory_origin="本轮接话",
                declaration=disclosure,disclosure=disclosure,local_action=action,
                page_digest=digest(text) if literal else "",offered_pages=list(offered))


def missing_pair(view,index):
    return _plan(view,index,view.last["id"],
                 "这两页我还对不上。点聊天页上的「请对照」把这一页发给我，等两边的原文都在这儿了再拼。",
                 "clarify_page")


def _single_chat(text, tag):
    lines=text.splitlines()
    return (text.count(HEADER)==1 and lines[0]==HEADER+tag and _layout(lines[1:])
            and all(not l or BUBBLE.fullmatch(l) or DATE.fullmatch(l) or ANNOTATION.fullmatch(l)
                    for l in lines[1:]))


def invites(visible):
    """Draft from this player's visible page and public nicknames only."""
    for p in visible["materials"]:
        if (p.get("owner")!=visible["human"] or p["kind"]!="memory" or p.get("partial")
                or not p.get("scan") or len(p["text"])+len(INVITE)+1>1100):
            continue
        tag=p["text"].partition("\n")[0].removeprefix(HEADER)
        seat=owner(visible["case"]["roles"],tag)
        if seat and seat!=visible["human"] and _single_chat(p["text"],tag):
            p["exchange"]=dict(seat=seat,invite=INVITE)


def _pages(view, packet, index):
    tag=view.roles[view.last["actor"]]
    if owner(view.roles,tag)!=view.last["actor"]:
        return []
    personal=index["sharing"]["sources"].get("personal",())
    return [p for p in packet["materials"] if p["id"] in personal
            and p["id"] not in index["sharing"]["also_shared"] and p["id"] in index["received"]
            and p["owner"]==view.seat and p["kind"]=="memory" and not p.get("partial")
            and len(p["text"])<=1100 and _single_chat(p["text"],tag)
            and not view.rows[p["id"]].get("partial") and p["text"]==view.rows[p["id"]]["text"]]


def read_page(view, packet, index, *, bind=False):
    """Return one intact page, or request disambiguation. Never read a different thread."""
    asked=view.last
    if packet["reply"]["target"] not in ("",view.seat):
        return None
    req=request(asked["text"])
    origin=asked["id"]
    if not req and (prior_request:=followup(view)):
        if any(m["id"]==view.channel[-3]["id"] and m["text"]==view.channel[-3]["text"]
               for m in packet["history"]):
            req=prior_request
            origin=view.channel[-3]["id"]
    # A printed page number is valid only in response to our own recent offer.
    previous=view.channel[-2] if len(view.channel)>1 else None
    prior=next((r["plan"] for r in reversed(view.records) if previous and previous["actor"]==view.seat
                and r["id"]==previous["id"] and r["peer"]==view.peer and r["stage"]==view.stage),{})
    pick=PICK.fullmatch(asked["text"])
    follow=pick and prior.get("offered_pages") and prior.get("to")==asked["actor"]
    if not req and not follow:
        return None
    if req and not view.peer and PRIVATE.search(QUOTED.sub("",req[0])):
        return _plan(view,index,asked["id"],"这里是全桌聊天。切到和我的私聊，再把这段发给我吧。","clarify_page")
    if req and NEGATIVE.search(QUOTED.sub("",req[0])):
        return None
    pages=_pages(view,packet,index)
    if follow:
        origin=prior.get("responding_to") or prior["using"][0]
        pages=[p for p in pages if p["id"] in prior["offered_pages"]
               and (m:=PAGE.fullmatch(p["title"])) and m[1]==pick[1]]
    elif owner(view.roles,req[1])!=view.seat:
        pages=[]
    else:
        scores={p["id"]:_rank(req[2],p["text"].splitlines()[1:]) for p in pages}
        pages=[p for p in pages if scores[p["id"]] is not None]
        if len(pages)>1:
            best=max(scores[p["id"]] for p in pages)
            if best[0] or best[1]>=3:
                pages=[p for p in pages if scores[p["id"]]==best]
    if len(pages)==1:
        page=pages[0]
        result=_plan(view,index,page["id"],page["text"],"show_page")
        if bind:
            result["responding_to"]=origin
        return result
    numbers=[m[1] for p in pages if (m:=PAGE.fullmatch(p["title"]))]
    if 1<len(numbers)==len(pages)==len(set(numbers))<=6:
        names="、".join("第"+n+"页" for n in numbers)
        result=_plan(view,index,asked["id"],f"我这边有{names}，想先看哪页？",
                     "choose_page",offered=[p["id"] for p in pages])
        if bind:
            result["responding_to"]=origin
        return result
    return _plan(view,index,asked["id"],"这段我还没对上。你能把聊天顶上的名字和日期一起贴一下吗？",
                 "clarify_page")


def unresolved(view, packet, index):
    """A failed generation can only request clarification, never release its claims."""
    kind=packet["reply"]["kind"]
    if kind=="委托":
        text="我没能把这几处记录核对清楚，先不把猜的内容混进去。"
    elif kind in ("汇总","合答"):
        text="这几条我还没理清。咱们先对哪一条？"
    elif kind=="求证":
        text="我还没找到能证明这句话的原文，先别按我说的算。"
    elif kind=="判断":
        text="我现在还拿不准，想再对一下原文。"
    else:
        text="这点我还没核实。能把你想对的那句单独贴出来吗？"
    return _plan(view,index,view.last["id"],text,"unresolved")
