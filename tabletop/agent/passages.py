"""Bounded quotations for cooperative readers. The source supplies every printed line.

An author can point at a public exhibit, or quote an exact consecutive span
of a record they received. No guessed text, interpolation, hidden context or
speaker-supplied labels become part of a certified span.
"""
import re
import unicodedata

from ..common import compact, digest
from ..perform import guard
from . import phone_pages
from .discussion import HOSTED
from .exhibits import SourceDisplay
from .sharing import is_public

VERSION = "passages-v4"
# Only document controls signal a transcript. Discussing a redaction or
# using brackets to label a list does not assert a facsimile.
MARK = re.compile(r"〔(?:[左右](?:·系统)?|系统|聊天|页边)〕")
LAYOUT = re.compile(r"^(?:〔[^〕\n]{1,36}〕|【.{1,80}】|\d{1,2}月\d{1,2}日$)")
FAIL = "刚才的转写和原件不一致。text 只写不带转写标记的说明，原文用 attach 选公共编号。没有可附的就用自己的话回答。"


def _record(row):
    return (not row.get("partial") and len(row["text"])<=1600
            and any(phone_pages.BUBBLE.fullmatch(s) for s in row["text"].splitlines()))


def public_sources(packet):
    """Public originals never imply that the current speaker owns the phone."""
    return {r["id"]:r["title"] for r in packet["materials"]
            if r["kind"]=="clue" and is_public(r,packet["roles"]) and _record(r)}


def directory(packet, *, literal=False):
    """Index both issued and personal records. Never infer a device from the current seat."""
    result=[]
    roles=packet["roles"]
    public=public_sources(packet)
    own={p["page"]:p for p in packet["chat_sides"]}
    for row in packet["materials"]:
        key=row["id"]
        if key not in public and key not in own:
            continue
        lines=row["text"].splitlines()
        entry=dict(page=key,页名=row["title"],来源="全桌公共线索" if key in public else packet["you"]+"的手机",
                   日期=[s for s in lines if phone_pages.DATE.fullmatch(s)],
                   遮挡消息数=row["text"].count("〔原图涂黑〕"))
        if key in public:
            entry["可附原文"]=key
            # A public screenshot's caption may explicitly name the device
            # and interlocutor. Bind only two distinct, unique aliases.
            m=re.search(r'在[“「]([^”」]+)[”」]的手机里[^。\n]*?和[“「]([^”」]+)[”」]的聊天记录',
                        "\n".join(s for s in lines[:2] if s.startswith("【")))
            if m and literal:
                # A display name is evidence, not an identity assignment.
                entry.update(左=m[2],右=m[1])
            elif m:
                right,left=(phone_pages.owner(roles,tag) for tag in m.groups())
                if left and right and left!=right:
                    entry.update(左=left,右=right)
        else:
            left=lines[0].removeprefix(phone_pages.HEADER).strip() if literal else own[key]["left"]
            entry.update(左=left,右=own[key]["right"])
        result.append(entry)
    return result


def request(message, previous, prior):
    """Keep the literal request. Distinguish a speaker's words from pasted records."""
    text=message["text"]
    rows=text.splitlines()
    first=next((i for i,s in enumerate(rows) if s.strip().startswith(("〔","【",">"))),None)
    result={"来自":message["actor"],"原话":text}
    if first is None:
        return result
    head="\n".join(rows[:first]).strip()
    if not head:
        return result
    tail=rows[-1].strip()
    if len(rows)>first+1 and not LAYOUT.match(tail) and not tail.startswith(">"):
        head+="\n"+tail
    result.update(附文见=message["id"])
    if prior and re.search("格式|示例|举例|样子|比如|例如",head):
        # An example of presentation is not a new topic. Its unmodified full
        # text is still available at the indicated message in history.
        result["原话"]=head
        result["此前对方的要求"]=prior
        result["附文用途"]="格式示例"
    if previous:
        result["你上一条发言"]=previous
    result["附文外的来话"]=head
    return result


def topic(packet):
    """Find a pair from the current speech act, not names inside an example.

    This only reorders attention over delivered pages. It neither grants a
    disclosure nor forces a response or a particular conclusion.
    """
    q=packet["本轮来话"]
    head=q.get("附文外的来话",q["原话"])
    roles=packet["roles"]
    def named(text):
        return {n for n,alias in roles.items() if n in text or (alias and alias in text)}
    participants=named(head)
    resumed=False
    invited=set(q.get("点名",[]))
    if len(invited)==2 and re.search("你们的|你们之间|你们俩|你俩|有关对方",head):
        participants=invited
    elif len(invited)==2 and len(participants-invited)==1 and "各自" in head:
        participants=(participants-invited)|{packet["you"]}
    elif (q.get("此前对方的要求") and not participants-{packet["you"]}
          and re.search(r"重[来说新]|再|上[一句条次]|刚才|改成|接着|继续|换个",head)):
        participants=named(q["此前对方的要求"])
        resumed=packet["you"] in participants
    if len(participants)!=2:
        return
    records=[r for r in packet["聊天索引"] if {r.get("左"),r.get("右")}==participants]
    if records:
        matches={r["page"] for r in records}
        packet["双方记录"]=records
        if resumed:
            q["继续核对"]={"双方":sorted(participants),"来源":[r["page"] for r in records]}
        if matches.issubset(public_sources(packet)):
            packet["来源核对"]="双方记录仅见于本次收到的公共线索，不是你手中手机的个人页。此前说法若冲突，以公共原文为准。"
        if packet.get("delivery"):
            return  # the live renderer already sends the source and the side index
        # Preserve exact source rows; derive speaker labels only from known
        # sides. A masked bubble is an event, never a missing reply.
        turns=[]
        rows={r["id"]:r for r in packet["materials"]}
        for rec in records:
            for line in rows[rec["page"]]["text"].splitlines():
                if m:=phone_pages.BUBBLE.fullmatch(line):
                    turns.append([rec["页名"],rec[m[1]],m[2]])
        if turns and len(compact(turns))<=2400:
            packet["按原页顺序的发话记录"]=turns


def focus(packet):
    """Omit unrelated chat pages for a resumed task with a *format* example.

    Keep all non-chat material and the exact prior request. A read-back can
    return to the unfiltered view. Do not filter a new topic, quote, channel,
    unresolved alias, or an explicit request to compare two pages.
    """
    q=packet.get("本轮来话",{})
    active=q.get("继续核对")
    if not active or packet.get("preview") or packet.get("align_shared"):
        return set()
    pair=set(active["双方"])
    return {e["page"] for e in packet["聊天索引"]
            if e.get("左") in packet["roles"] and e.get("右") in packet["roles"]
            and {e["左"],e["右"]}!=pair}


def _evidence(view, packet, index, keys):
    if (index.get("interaction")!=HOSTED or index.get("sharing",{}).get("mode")!="cooperative"
            or view.permissions or view.locks):
        return
    sources=index["sharing"]["sources"]
    rows=view.rows
    for row in packet["materials"]:
        key=row["id"]
        if (key not in keys or key not in index["received"] or key not in rows
                or not _record(row) or key in index["sharing"]["also_shared"]):
            continue
        original=rows[key]
        if any(original.get(f)!=row.get(f) for f in ("text","kind","title","owner","partial","stage")):
            continue
        if key in sources.get("shared",()) and key in public_sources(packet):
            yield row,"公共线索 · "+row["title"],True
        elif (key in sources.get("personal",()) and row["kind"]=="memory"
              and row["owner"]==view.seat and row["text"].startswith(phone_pages.HEADER)):
            # Private pages cannot be fetched by ID. Only exact lines already
            # in this draft can be printed. Never add the rest of the page.
            yield row,view.seat+"的手机",False


def _norm(s):
    return "".join(c for c in unicodedata.normalize("NFKC",s)
                   if not c.isspace() and unicodedata.category(c)!="Cf")


def _split(text):
    """One contiguous layout per message. Commentary stays outside the span."""
    lines=text.splitlines()
    marked=[i for i,line in enumerate(lines) if MARK.search(_norm(line))]
    if not marked:
        return None
    lo,hi=marked[0],marked[-1]+1
    while lo and LAYOUT.match(lines[lo-1].strip()):
        lo-=1
    return "\n".join(lines[:lo]).strip(),[s.strip() for s in lines[lo:hi] if s.strip()],"\n".join(lines[hi:]).strip()


def render(view,packet,index,text,keys,attachment):
    """Return the public string plus a reproducible source span, or no span."""
    block=_split(text)
    if attachment is None and not block:
        return text,None
    if attachment is not None and (not isinstance(attachment,str) or not attachment
                                   or attachment not in packet.get("可附原文",{})):
        raise SourceDisplay("attach 只能用当前可附原文中的一个公共编号。其他材料请用普通文字回答。")
    if attachment and attachment not in keys:
        keys.append(attachment)
    hits=[]
    complete=[]
    for row,label,public in _evidence(view,packet,index,keys):
        if attachment and (not public or row["id"]!=attachment):
            continue
        lines=row["text"].splitlines()
        if not block:
            hits.append((row,label,0,len(lines)))
            continue
        # Exact whole lines, including direction, punctuation and redactions.
        # One shared boilerplate line cannot establish provenance.
        _,wanted,_=block
        if not any((m:=phone_pages.BUBBLE.fullmatch(line)) and m[2]!="〔原图涂黑〕" for line in wanted):
            continue
        for j in range(len(lines)-len(wanted)+1):
            if [s.strip() for s in lines[j:j+len(wanted)]]==wanted:
                hits.append((row,label,j,j+len(wanted)))
        # Some drafts re-title a public conversation from the wrong phone.
        # Treat only an exact copy of its *entire* dialogue as a selection.
        # Never print the proposed title or commentary, guess a speaker,
        # publish a personal page, match a single bubble, or fill a mask.
        if public and wanted[0].startswith(phone_pages.HEADER):
            original=[s.strip() for s in lines[1:] if LAYOUT.match(s.strip())]
            if (len([s for s in original if phone_pages.BUBBLE.fullmatch(s)])>=2
                    and original==wanted[1:] and lines[0].startswith("【")):
                complete.append((row,label,0,len(lines)))
    canonical=not hits and len(complete)==1
    if canonical:
        hits=complete
    if len(hits)!=1:
        raise SourceDisplay(FAIL)
    row,label,lo,hi=hits[0]
    before,_,after=block or (text,None,"")
    if canonical:
        before=after=""
    body="\n".join(row["text"].splitlines()[lo:hi])
    header="【"+label+"】"
    content="\n".join(s for s in (before,header,body,after) if s)
    guard(view,content,shareable=True)
    return content,dict(ref=row["id"],start=lo,stop=hi,sha=digest(body),
                        label=label,before=before,after=after,canonical=canonical)


def visible(plan):
    """Project only material already published in this message, never an ID."""
    item=plan.get("passage")
    if not item:
        return None
    before,after=item["before"],item["after"]
    header=(before+"\n" if before else "")+"【"+item["label"]+"】\n"
    tail="\n"+after if after else ""
    content=plan["content"]
    body=content[len(header):len(content)-len(tail)]
    if header+body+tail!=content or digest(body)!=item["sha"]:
        return None
    return dict(before=before,after=after,label=item["label"],text=body)
