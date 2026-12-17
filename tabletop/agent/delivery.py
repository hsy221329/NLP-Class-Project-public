"""Live delivery contract. Only the engine can put text in a source card.

Ordinary speech, optional metadata and documents have independent validity.
The old passages renderer is retained for exact replay of pre-3.9 decisions.
"""
from __future__ import annotations

import re
from ..common import compact, digest
from . import passages, phone_pages, situation
from .discussion import HOSTED
from .sharing import is_public

VERSION = "table39"
PLAYER = "player-v1"
CONTRACTS = (VERSION, PLAYER)


def directory(packet):
    """An unresolved nickname must not become a seat just because the strings match."""
    for side in packet["chat_sides"]:
        row=next(r for r in packet["materials"] if r["id"]==side["page"])
        tag=row["text"].splitlines()[0].removeprefix(phone_pages.HEADER).strip()
        seat=phone_pages.owner(packet["roles"],tag)
        side["left"]=seat if seat!=packet["you"] else ""
    return passages.directory(packet)


def label_pages(packet):
    """Keep the literal orientation adjacent to each page without rewriting its text.
    """
    labels={}
    for row in packet["聊天索引"]:
        if row.get("左") and row.get("右"):
            labels[row["page"]]=dict(左侧显示名=row["左"],右侧手机=row["右"])
    packet["materials"]=[dict(**labels[r["id"]],**r) if r["id"] in labels else r
                         for r in packet["materials"]]


def source_map(packet, *, directions_only=False):
    """Index the *delivered* pages by pair and origin, independently of the dialogue.

    A screenshot can name a device without being a page dealt to that seat.
    Empty columns are scoped to this input, never to all phones in the game.
    """
    groups={}
    pages={r["id"]:r for r in packet["materials"]}
    public=passages.public_sources(packet)
    for rec in packet["聊天索引"]:
        key=rec["page"]
        if not rec.get("左") or not rec.get("右"):
            continue
        guide=f'{rec["来源"]}，左是{rec["左"]}，右是{rec["右"]}'
        if directions_only:
            pages[key]=dict(pages[key],读法=guide)
            continue
        # Copy only this receipt. Mutating the candidate would retain old
        # annotations across the budget loop and a later, smaller selection.
        # Associate each readable line with its source speaker. Short anchors
        # avoid another full copy of the transcript in the context window.
        anchors=[[rec[b[1]],b[2][:12]] for line in pages[key]["text"].splitlines()
                 if (b:=phone_pages.BUBBLE.fullmatch(line)) and "〔原图涂黑〕" not in b[2]]
        pages[key]=dict(pages[key],读法=guide,发话人与句首=anchors)
        pair=tuple(sorted((rec["左"],rec["右"])))
        group=groups.setdefault(pair,dict(双方=list(pair),个人页=[],公共线索=[]))
        group["公共线索" if key in public else "个人页"].append(key)
    packet["materials"]=list(pages.values())
    return list(groups.values())


def quote_links(packet, text):
    """Find literal quotes in visible bubbles. Return all possible pages/senders.

    This does not infer who authored a paraphrase or what a blacked-out line
    might have said. It works even when the earlier speaker misattributed it.
    """
    pieces=list(dict.fromkeys(QUOTE.findall(text)))[:8]
    if not pieces:
        return []
    pages={r["id"]:r for r in packet["materials"]}
    result=[]
    for rec in packet.get("聊天索引",[]):
        for line in pages[rec["page"]]["text"].splitlines():
            bubble=phone_pages.BUBBLE.fullmatch(line)
            if not bubble or not rec.get(bubble[1]) or "〔原图涂黑〕" in bubble[2]:
                continue
            for q in pieces:
                if q in bubble[2]:
                    link=dict(引语开头=q[:16],页=rec["page"],发话人=rec[bubble[1]])
                    if link not in result:
                        result.append(link)
    return result


def available(view, packet, *, moments=False):
    """List complete transcribed chats and optional feed pages on a cooperative, unrestricted table.

    A clue for a subset, dialogue/whispers, rule, profile or note is never
    selectable. A duplicated personal record cannot pass as independent proof.
    """
    if view.permissions or view.locks or packet.get("publication")!=passages.VERSION:
        return {}
    own=view.rows
    shared={r["text"] for r in view.material if is_public(r,view.roles)}
    public=passages.public_sources(packet)
    choices={}
    for r in packet["materials"]:
        key=r["id"]
        feed=(moments and r.get("owner")==view.seat and r["kind"]=="memory"
              and not r.get("partial") and r["text"].startswith("〔朋友圈"))
        if (key not in own or not (feed or passages._record(r))
                or any(r.get(f)!=own[key].get(f) for f in ("owner","kind","stage","title","text","partial"))):
            continue
        if key in public:
            choices[key]="公共线索 · "+r["title"]
        elif (r["kind"]=="memory" and r["owner"]==view.seat and r["text"] not in shared
              and (feed or r["text"].startswith(phone_pages.HEADER))):
            choices[key]=view.seat+"的手机 · "+r["title"]
    return choices


def _select(value, allowed, flags, label):
    if isinstance(value,str):
        value=[value]
    if not isinstance(value,list):
        flags.append(label+"格式错误，已忽略")
        return []
    result=[]
    for k in value:
        if isinstance(k,str) and k in allowed:
            if k not in result:
                result.append(k)
        elif label+"不在可用范围，已忽略" not in flags:
            flags.append(label+"不在可用范围，已忽略")
    return result


def metadata(raw,index,flags,lines=None):
    """Bad optional metadata cannot grant access, change the channel or veto speech."""
    values=raw.get("refs",[])
    if lines:
        if isinstance(values,str):
            values=[values]
        if isinstance(values,list):
            values=[key.partition(".")[0] if isinstance(key,str) and key in lines else key
                    for key in values]
    return _select(values,index["received"],flags,"引用")


def _bubbles(page):
    """Readable verbatim lines in original order. Never resolve a displayed alias."""
    if page["text"].startswith("〔朋友圈"):
        # Retain the literal attribution on comments and image descriptions.
        # Never synthesize a speaker from the phone holder or from a nickname.
        dates=re.findall(r"(?m)^(\d{1,2}月\d{1,2}日)",page["text"])
        date=dates[0] if len(dates)==1 else ""
        start=0
        for num,source in enumerate(page["text"].splitlines(keepends=True),1):
            line=source.rstrip("\r\n")
            if (num>1 and line.strip() and line not in ("收起",date) and "〔原图涂黑〕" not in line):
                yield f'{page["id"]}.{num}',"朋友圈",line,(start,line,date)
            start+=len(source)
        return
    left,right=page.get("左侧显示名"),page.get("右侧手机")
    if not left or not right:
        return
    date=""
    start=0
    for num,source in enumerate(page["text"].splitlines(keepends=True),1):
        line=source.rstrip("\r\n")
        if phone_pages.DATE.fullmatch(line):
            date=line
        b=phone_pages.BUBBLE.fullmatch(line)
        if b and "〔原图涂黑〕" not in b[2]:
            speaker=left if b[1]=="左" else right
            yield f'{page["id"]}.{num}',speaker,b[2],(start,line,date)
        start+=len(source)


def line_index(packet,limit):
    # Optional, symmetric aid. Fit after all required pages, dialogue and goals.
    for width in (32,12,0):
        choices={key:(speaker if speaker=="朋友圈" else speaker+"说")+("「"+body[:width]+("…" if len(body)>width else "")+"」" if width else "")
                 for page in packet["materials"] if page["id"] in packet.get("可附原文",{})
                 for key,speaker,body,_ in _bubbles(page)}
        if choices and len(compact(dict(packet,可出示=choices)))<=limit:
            packet["可出示"]=choices
            break


_DIGITS=str.maketrans("一二三四五六七八九","123456789")


def reading_desk(packet,limit):
    """Return a few literal line hits next to the reader's question, never a conclusion."""
    request=packet.get("本轮来话",{})
    words=request.get("原话","")
    current=next((m for m in packet["history"] if m["id"]==packet.get("now")),{})
    if current.get("text")==words:
        words+=" "+current.get("cite",{}).get("text","")
    if not words or not packet.get("可出示"):
        return
    def chunks(text):
        return {s[i:i+n] for s in re.findall(r"\w+",text.casefold())
                for n in (2,3,4) for i in range(len(s)-n+1)}
    # A vocative alone should not pull every mention of that name into focus.
    query=words
    for seat in packet["roles"]:
        query=query.replace(seat," ")
    ask=chunks(query)
    pages=set(re.findall(r"第\s*(\d+)\s*页",words.translate(_DIGITS)))
    hits=[]
    for page in packet["materials"]:
        number=re.fullmatch(r"第\s*(\d+)\s*页",page["title"])
        explicit=bool(number and number[1] in pages)
        for key,speaker,text,_ in _bubbles(page):
            if key not in packet["可出示"]:
                continue
            common=chunks(text)&ask
            if explicit or (not pages and any(len(t)>=3 for t in common)):
                score=sum(len(t)-1 for t in common)/(len(text)+12)**0.5
                if speaker=="朋友圈":
                    hits.append((score,dict(行=key,来源=speaker,原文=text)))
                    continue
                recipient=page["左侧显示名"] if speaker==page["右侧手机"] else page["右侧手机"]
                hits.append((score,dict(行=key,发信人=speaker,收信端=recipient,原文=text)))
    desk={"发言席":"持有"+packet["you"]+"资料的读者","提问席":"持有"+request["来自"]+"资料的读者"}
    shared={r["text"]:r["id"] for r in packet["materials"] if r.get("owner")=="*"}
    duplicates={p["id"]:shared[p["text"]] for p in packet["materials"]
                if p.get("owner")!="*" and p.get("text") in shared}
    if duplicates:
        desk["与公共材料同文"]=duplicates
    if hits:
        desk["与来话字面重合或同页"]=[h for _,h in sorted(hits,key=lambda r:r[0],reverse=True)[:3]]
    if len(compact(dict(packet,桌上对话=desk)))<=limit:
        packet["桌上对话"]=desk


def for_reader(packet,strategy):
    """Lossless actor labels on the model wire. Keep canonical IDs for local tools.

    The alternate keys are shorter by exactly the added label lengths.
    A reader's nickname never replaces a literal device name inside a document.
    """
    if strategy not in situation.READER_VERSIONS or "聊天索引" not in packet:
        return packet
    wire=packet.copy()
    wire["history"]=[]
    for entry in packet["history"]:
        row={"读者":"拿"+entry["actor"]+"手机",**entry}
        del row["actor"]
        wire["history"].append(row)
    if "本轮来话" in packet:
        line=packet["本轮来话"].copy()
        line["席"]=line.pop("来自")+"席"
        wire["本轮来话"]=line
    return wire


def documents(view,packet,index,raw,flags):
    show=raw.get("show") if index.get("strategy") in situation.EXCERPTS else None
    if not raw.get("attach") and not show:
        return []
    permitted={}
    if (index.get("interaction")==HOSTED and index["sharing"]["mode"]=="cooperative"
            and not view.permissions and not view.locks):
        offered=packet.get("可附原文",{})
        groups=index["sharing"]["sources"]
        for k,label in available(view,packet,moments=index.get("strategy") in situation.IDEAS).items():
            if (k in index["received"] and offered.get(k)==label
                    and k in groups.get("shared",[])+groups.get("personal",[])
                    and k not in index["sharing"]["also_shared"]):
                permitted[k]=label
    chosen=_select(raw.get("attach",[]),permitted,flags,"附件")
    pages={r["id"]:r for r in packet["materials"]} if index.get("strategy") in situation.EXCERPTS else {}
    rows=view.rows
    cards=[]
    for k in chosen:
        body=rows[k]["text"]
        page=pages.get(k,{})
        label=permitted[k]
        if page.get("左侧显示名") and page.get("右侧手机"):
            label+=" · 左 "+page["左侧显示名"]+" / 右 "+page["右侧手机"]
        cards.append(dict(ref=k,label=label,text=body,sha=digest(body)))
    if show:
        posted=set()
        for item in (show if isinstance(show,list) else [show]):
            if isinstance(item,str) and item in packet.get("可出示",{}):
                k=item.partition(".")[0]
                if k not in permitted:
                    flags.append("未出示无法核实来源的摘句")
                    continue
                found=next((pos for key,_,_,pos in _bubbles(pages[k]) if key==item),None)
            else:
                flags.append("未出示无法核实来源的摘句")
                continue
            if k in chosen:
                continue
            page=pages[k]
            feed=page["text"].startswith("〔朋友圈")
            if not found or not (feed or page.get("左侧显示名") and page.get("右侧手机")):
                flags.append("未出示无法唯一定位的聊天原话")
                continue
            start,line,date=found
            if (k,start) in posted:
                continue
            posted.add((k,start))
            sides="朋友圈" if feed else "左 "+page["左侧显示名"]+" / 右 "+page["右侧手机"]
            label=" · ".join(x for x in (permitted[k].split(" · ")[0],date,sides) if x)
            cards.append(dict(ref=k,label=label,text=line,offset=start,sha=digest(line)))
    return cards


def compose(comment,cards):
    return "\n".join(x for x in [comment,*["【"+c["label"]+"】\n"+c["text"] for c in cards]] if x)


def visible(plan):
    """Only already-published words may cross the API. Keep source IDs and audits local."""
    cards=plan.get("documents",[])
    result={}
    if cards:
        comment=plan["comment"]
        if (compose(comment,cards)!=plan["content"]
                or any(digest(c["text"])!=c["sha"] for c in cards)):
            return {}
        result.update(comment=comment,excerpts=[dict(label=c["label"],text=c["text"]) for c in cards])
    if plan.get("reported"):
        result["reported"]=True
    return result


QUOTE=re.compile(r'[“「『"]([^”」』"\n]{5,160})[”」』"]')


def audit(comment,packet,keys,flags):
    """Review hints only. Quoting a page does not establish truth or intention."""
    if not comment:
        return False
    marked=bool(passages.MARK.search(passages._norm(comment)))
    if marked:
        flags.append("发言含玩家自行转写的内容，未作为原件展示")
    if not keys:
        flags.append("本次发言未列依据")
    rows=packet["materials"]
    for piece in QUOTE.findall(comment)[:8]:
        hits=[r for r in rows if piece in r["text"]]
        if hits and not any(r["id"] in keys for r in hits):
            flags.append("引语见于未列出的材料，请检查出处")
        if hits and all(is_public(r,packet["roles"]) for r in hits):
            if any(r["id"] in keys and not is_public(r,packet["roles"]) and r["title"]
                   and "".join(r["title"].split()) in "".join(comment.split()) for r in rows):
                flags.append("引语仅在实收的公共材料中逐字匹配，核对所称个人页与说话人")
    flags[:]=list(dict.fromkeys(flags))
    return marked
