"""Human-initiated side-by-side reading, separate from all player projections."""
import re

from .agent import alignment, phone_pages
from .common import Invalid
from .view import material


def _chats(case,state,seat):
    return [p for p in material(case,state,seat) if p["owner"]==seat and p["kind"]=="memory"
            and not p.get("partial") and p["text"].startswith(phone_pages.HEADER)]


def _thread(pages,tag,seat,peer):
    blocks=[p for p in pages if p["text"].splitlines()[0]==phone_pages.HEADER+tag]
    if not all(phone_pages._single_chat(p["text"],tag) for p in blocks):
        return [],[]
    # Page breaks differ on the two devices. Keep original line provenance.
    ids=[(p["id"],i) for p in blocks for i,_ in enumerate(p["text"].splitlines(),1)]
    text="\n".join(p["text"].rstrip("\n") for p in blocks)
    return alignment._bubbles(text,seat,peer),ids


def stitch(case,state,key):
    if case["id"]!="july21" or not isinstance(key,str) or not re.fullmatch(r"B[1-9][0-9]*",key):
        raise Invalid("请从本人手机的聊天页打开。")
    seat=state["human"]
    pages=_chats(case,state,seat)
    selected=next((p for p in pages if p["id"]==key and alignment.MASK in p["text"]),None)
    if not selected:
        raise Invalid("请选择带黑条的聊天页。")
    tags={n:r["tag"] for n,r in case["roles"].items()}
    tag=selected["text"].splitlines()[0][len(phone_pages.HEADER):]
    peer=phone_pages.owner(tags,tag)
    if not peer or peer==seat or phone_pages.owner(tags,tags[seat])!=seat:
        raise Invalid("没有可双向对照的聊天。")
    own,lines=_thread(pages,tag,seat,peer)
    other,source=_thread(_chats(case,state,peer),tags[seat],peer,seat)
    offset=alignment._offset(own,other) if own and other else None
    if offset is None:
        raise Invalid("两端记录无法唯一对齐，已保留原来的遮挡。")
    # No orphan lines, tool tips, other dates, or text from the counterpart
    # outside the matching redactions can cross this boundary.
    fills=[]
    missing=0
    for i,x in enumerate(own):
        if x.text!=alignment.MASK:
            continue
        j=i-offset
        y=other[j] if 0<=j<len(other) else None
        if not y or y.sender!=peer or x.sender!=peer or alignment.MASK in y.text:
            missing+=1
            continue
        page,line=lines[x.line-1]
        src,n=source[y.line-1]
        fills.append(dict(page=page,line=line,text=y.text,source=src,source_line=n))
    return dict(tag=tag,fills=fills,missing=missing)
