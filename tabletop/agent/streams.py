"""An optional, provenance-preserving view of evidence inside a single receipt."""
from . import alignment, phone_pages as pages


def _compare(parts,posted,me,other,ref):
    local=[(key,m) for key,text in parts for m in alignment._bubbles(text,me,other)]
    a=[m for _,m in local]
    b=alignment._bubbles(posted,other,me)
    if not a or not b or max(len(a),len(b))>100:
        return
    offset=alignment._offset(a,b)
    if offset is None:
        return
    overlap=[(a[i],b[i-offset]) for i in range(max(0,offset),min(len(a),offset+len(b)))]
    # Alternating gaps or a similar profile are insufficient to identify a conversation.
    if (len(overlap)<3 or not any(x.text==y.text!=alignment.MASK and len(x.text)>=6
                                  for x,y in overlap)):
        return
    rows=[]
    for i in range(min(0,offset),max(len(a),offset+len(b))):
        x=a[i] if 0<=i<len(a) else None
        y=b[i-offset] if 0<=i-offset<len(b) else None
        observed=[(local[i][0] if x else "个人页",x),(ref,y)]
        visible={key:m.text for key,m in observed if m and m.text!=alignment.MASK}
        gaps={key:("遮挡" if m else "未提供") for key,m in observed if not m or m.text==alignment.MASK}
        rows.append([next((m.date for _,m in observed if m and m.date),""),(x or y).sender,visible,gaps])
    return dict(个人页=[key for key,_ in parts],玩家贴文=ref,贴文假设="右侧为"+other+"，以原话核实",
                列=["日期","发话人","可见原话","其余来源"],逐条=rows)


def reading(packet, *, literal=False):
    """Use the post as text, never as a grant or an authenticated attachment.

    The title identifies the left party. The post's author is only a *possible*
    holder. Keep dates, repeated messages and gaps local to each source.
    """
    me=packet["you"]
    own={r["id"]:r for r in packet["materials"] if r["owner"]==me and r["kind"]=="memory"}
    if pages.owner(packet["roles"],packet["roles"][me])!=me:
        return
    for post in reversed(packet["history"]):
        other=post["actor"]
        if other==me or pages.HEADER not in post["text"]:
            continue
        lines=[line.strip() for line in post["text"].splitlines()]
        heads=[i for i,line in enumerate(lines) if line.startswith(pages.HEADER)]
        # A repeated heading can be an unrelated fragment, even with the same contact.
        if not heads or any(pages.owner(packet["roles"],lines[i][len(pages.HEADER):].strip())!=me
                            for i in heads):
            continue
        parts=[(r["page"],own[r["page"]]["text"]) for r in packet["聊天索引"]
               if r["page"] in own and r.get("左")==(packet["roles"][other] if literal else other)
               and r.get("右")==me]
        if len(heads)>1:
            dates=[lines[i+1] for i in heads if i+1<len(lines) and pages.DATE.fullmatch(lines[i+1])]
            local_dates=[s for _,text in parts for s in text.splitlines() if pages.DATE.fullmatch(s)]
            if len(set(dates))!=len(heads) or dates!=local_dates:
                continue
        if comparison:=_compare(parts,"\n".join(lines[heads[0]:]),me,other,post["id"]):
            if literal:
                comparison["贴文假设"]="假设贴文来自"+other+"的手机。左右按两端对齐，显示名不证明身份。"
                comparison["列"][1]="对应侧的显示名"
                for item in comparison["逐条"]:
                    item[1]=packet["roles"][item[1]]
            return comparison
