"""Helpers for cooperative tables whose players compare redacted message threads."""
import re

from ..retrieval import retrieve


def shared_clues(view):
    """Everyone can cite these. Ownership alone never warrants an extra turn."""
    return {r["id"] for r in view.material if r["kind"]=="clue" and r["owner"]=="*"}


EXCHANGE = re.compile(
    r"(?:那|所以|然后)?(?:你们?|大家|其他人|各位)(?:那边|那儿|手里|这边|那部手机|那台手机)?"
    r"(?:(?:的)?(?:情况|发现|线索|消息|记录)?(?:呢|怎么样|如何)|"
    r"(?:有|看到|查到|找到)(?:啥|什么|哪些)(?:别的|其他|新的|有用的)?(?:发现|线索|消息|记录|情况|补充)?)"
    r"[呀啊吗嘛么呢？?～~。！!]*$")


def _group_greeting(row, seat, dates, recent):
    """Bind a self-introduction to the bubble immediately before its system marker.

    Keep the other party's displayed name. A match to a profile is not proof
    of identity. A date elsewhere on the page does not date a greeting.
    """
    lines = row["text"].splitlines()
    other = lines[0][4:].strip()
    if not other or len(other)>32 or "涂黑" in other:
        return None
    date, found = "", []
    for line, after in zip(lines,lines[1:]):
        compact_line = re.sub(r"\s+","",line)
        if re.fullmatch(r"\d{1,2}月\d{1,2}日",compact_line):
            date = compact_line
        bubble=re.fullmatch(r"〔([左右])〕(.{0,36}我是群聊.{3,90})",line)
        if (not bubble or not after.startswith("〔系统〕以上是打招呼的内容")
                or (dates and date not in dates) or "涂黑" in line):
            continue
        body=bubble[2].rstrip("。！!，, .")
        # A lexical novelty signal, never a truth assignment.
        if _plain(body)[-3:] in _plain(recent):
            continue
        sender,recipient=(seat,other) if bubble[1]=="右" else (other,seat)
        found.append(dict(sender=sender,recipient=recipient,body=body,side=bubble[1],date=date))
    return found[0] if len(found)==1 else None


def exchange_pages(view, reply):
    """A player passing the floor wants a contribution, not another census.

    Restrict only an open invitation with its own context. Keep earlier
    questions, quotes, role play and directed follow-ups on the full reader.
    """
    if (not reply.request or reply.target or reply.anchor or view.peer or view.locks or view.permissions
            or reply.kind not in ("问答","接话") or reply.route):
        return ()
    message = view.rows[reply.request]
    text = message["text"].strip()
    if (message["quote"] or message["actor"] == view.seat
            or re.search(r"汇总|分别|每个|各自|总结|整理|原话|原文|对不对|是不是", text)):
        return ()
    parts = re.split(r"[。！!，,\s]+",text.rstrip("。！!"))
    if not EXCHANGE.fullmatch(parts[-1]) or re.search(r"[?？]", "".join(parts[:-1])):
        return ()
    if len(parts)==1 and not any(m["stage"]==view.stage for m in view.channel[:-1]):
        return ()
    public = {r["text"] for r in view.material if r["owner"]=="*"}
    chats = [r for r in view.material if r["owner"]==view.seat and r["kind"]=="memory"
             and r["text"] not in public and r["text"].startswith("〔聊天〕") and not r.get("partial")]
    recent = " ".join(m["text"] for m in view.channel[-6:] if m["stage"]==view.stage)
    # An invitation after players name their roles calls for *another*
    # introduction from that event. Avoid retrieving the best lexical echo
    # of the question. Neither titles nor solutions are supplied by the host.
    if re.search(r"角色|扮演|反串|自报|加好友",recent):
        def dates_in(line):
            return set(re.findall(r"\d{1,2}月\d{1,2}日",re.sub(r"\s+","",line)))
        dates = dates_in(text) or dates_in(view.task)
        fresh = {r["id"]:info for r in chats if (info:=_group_greeting(r,view.seat,dates,recent))}
        if fresh:
            return fresh
    return {r["id"]:None for r in chats}


def public_name_check(view, reply):
    """Resolve only a single, unambiguous name check on an issued profile.

    A role label alone isn't a receipt. Don't apply this shortcut to lookalikes,
    unissued sheets, role cards, previous claims, or a question about an event.
    """
    if not reply.request or view.locks or view.permissions:
        return None
    def clean(text):
        return re.sub(r'[\s，,。！？!?“”「」"‘’．.]+',"",text).casefold()
    question=clean(view.rows[reply.request]["text"])
    labels=[clean(tag) for tag in view.roles.values()]
    matches=[]
    for person,tag in view.roles.items():
        name,alias=clean(person),clean(tag)
        if not name or not alias or name==alias or labels.count(alias)!=1:
            continue
        a,b=re.escape(name),re.escape(alias)
        join=r"(?:就是|是不是|是|就叫|叫|指的是|的(?:微信名|网名|昵称)(?:就是|叫|是))"
        pair=rf"(?:{a}{join}{b}|{b}{join}{a}|{a}(?:跟|和){b}是(?:同)?一个人|{b}(?:跟|和){a}是(?:同)?一个人)"
        query=rf"(?:那|请问|所以|也就是说)?(?:{pair}|{a}的(?:微信名|网名|昵称)(?:叫啥|是什么|叫什么)|{b}是谁)(?:是吗|对吗|对吧|是吧|吗|吧|嘛|么|呀|啊)?"
        if not re.fullmatch(query,question):
            continue
        for row in view.material:
            if (row["owner"]=="*" and row["kind"]=="public" and row["title"]==tag
                    and not row.get("partial") and re.findall(r"^名字[ \t　]+(.+)$",row["text"],re.M)==[tag]):
                matches.append(dict(person=person,nickname=tag,page=row["id"]))
    return matches[0] if len(matches)==1 else None


def thread_index(packet):
    """Suggest pages for the last utterance, using only the delivered projection.

    A matching screen name is a retrieval key, never an assertion of identity.
    Preserve multiple candidate redactions. Do not pair two seats' private data.
    """
    last=next((m for m in packet["history"] if m["id"]==packet["now"]),None)
    if not last:
        return []
    labels=packet["roles"]
    query=last["text"]
    mentioned={k for k,name in labels.items() if k!=packet["you"] and (k in query or name in query)}
    # Do not assume every question is about the asker's own chat. In
    # particular, a new public correction can supersede a previous card.
    if not mentioned and re.search(r"公示|前情|新线索|材料|主持人|复盘|公告",query):
        return []
    targets=mentioned or {last["actor"]}
    rows=[]
    for p in packet["materials"]:
        if p["kind"]!="memory":
            continue
        lines=p["text"].splitlines()
        if not lines or not lines[0].startswith("〔聊天〕"):
            continue
        title=lines[0][4:].strip()
        if not any(labels.get(t)==title for t in targets):
            continue
        rows.append(dict(page=p["id"],chat=title,right_author=packet["you"],
                         dates=[s for s in lines if re.fullmatch(r"\d+月\d+日",s)],
                         covered=sum("〔原图涂黑〕" in s for s in lines)))
    return rows[:5]


def cue(packet):
    """One local direction for a player; never try to read the matching hidden phone."""
    current=next((m for m in packet["history"] if m["id"]==packet["now"]),None)
    role_note=""
    if current:
        other=current["actor"]
        role_note=(f"\n这两部手机的主人分别是{other}和{packet['you']}。桌友报机主名只表示拿到了那部手机。"
                   "复述聊天时，把原话里的‘我’和‘你’换成对应的机主名。用引号逐字读原话才保留原人称。")
    if not packet.get("threads"):
        statements=[p["id"] for p in packet["materials"] if p["kind"]=="statement"]
        if statements:
            return role_note+"\n先对照主持人给出的前情 " + "、".join(statements)+"，核对是否需要修正先前印象。"
        return role_note
    pages="、".join(x["page"] for x in packet["threads"])
    who=packet["you"]
    start=role_note+f"\n先翻你这部手机上相关的聊天，候选页 {pages}。右侧的话是机主{who}发的。"
    # Chat headers and black bars are not unique message IDs.
    if packet["attention"]["actual_question"]:
        return start+("对词时先读与对方那句措辞最相关的一条。涂黑处只知道方向，不能凭位置乱配。"
                      "没对准时只说候选原话，不说它一定排在谁前后。")
    return start+("顺着桌友最后那句话聊，在这段记录里找一个有关的具体细节，"
                  "不用念机主的资料页或硬切到新线索。")


QUOTE = re.compile(r'“([^”]+)”|「([^」]+)」|『([^』]+)』|"([^"]+)"')
OWNER = re.compile(r"[你我]的?(?:微信)?(?:签名|头像|拍一拍|朋友圈里|微信名)|"
                   r"(?:[你我咱](?:们)?俩|你们两个)(?:刚|还|约|去|玩|加|认识|聊|打)|"
                   r"(?:跟|和|让|怕|催|陪|约|叫|喊|带|嫌|找|哄|邀)[你我](?:聊|玩|睡|一起|去|吃|见面|打本|起床)|"
                   r"[你我](?:当时|那天|之前)?(?:回(?:了|复了|的是)?|发了|写了)(?=[，：\s]*[“「『\"])")


def _plain(line):
    return re.sub(r"[\W_]+","",line)


def check_speech(view, units, *, explicit_sides=False):
    """High-precision attribution checks, not a general test of entailment."""
    rows=view.rows
    for unit in units:
        line=unit["text"]
        outside=QUOTE.sub('“”',line)
        if OWNER.search(outside):
            raise ValueError("同桌没有参与手机里的往事。用机主姓名说清谁写了什么，别用你我代称机主。")
        evidence=[rows[r]["text"] for r in unit["refs"]]
        if not explicit_sides and any("〔原图涂黑〕" in t for t in evidence) and re.search(
                r"没(?:有)?(?:回(?:复|他|她|话|消息)?|接话|答复)(?=[，。！\s]|$)",outside):
            raise ValueError("涂黑只说明你看不到回复，不能推断对方没回。")
        for match in QUOTE.finditer(line):
            quote=_plain(next(s for s in match.groups() if s))
            if len(quote)>=5 and not any(quote in _plain(t) for t in evidence):
                raise ValueError("引号里的话对不上所引原文。请只摘一小段逐字能找到的话，别编对白。")


def chat_sides(packet):
    """Describe only delivered pages from the holder's own phone.

    Shared screenshots can come from another device. Never assign them the
    viewpoint of this holder, or identify an ambiguous nickname by guessing.
    """
    sides = []
    for p in packet["materials"]:
        header = p["text"].partition("\n")[0]
        if p["kind"] != "memory" or not header.startswith("〔聊天〕"):
            continue
        tag = header[4:].strip()
        owners = [n for n,label in packet["roles"].items() if label == tag and n != packet["you"]]
        sides.append(dict(page=p["id"], left=owners[0] if len(owners)==1 else tag, right=packet["you"]))
    return sides


def introductions(packet):
    """Bind the line immediately before the system marker to the sending side.

    Do not resolve the displayed recipient to a person by matching nicknames.
    Only delivered, complete personal pages can establish the holder's side.
    """
    result = []
    for row in packet["materials"]:
        if (row["kind"] != "memory" or row["owner"] != packet["you"] or row.get("partial")
                or not row["text"].startswith("〔聊天〕")):
            continue
        info = _group_greeting(row,packet["you"],set(),"")
        if info:
            result.append(dict(page=row["id"], **info))
    return result


def reading_aid(packet, view, reply):
    """Re-open the actual page behind a challenged remark when available.

    Pair only adjacent bubbles on one visible page. Never line up two private
    screens. A candidate is an aid to reading, not an inferred conversation.
    """
    sent = {r["id"]:r for r in packet["materials"]}
    anchor = next((t for t in view.records if t["id"] == reply.anchor and t["peer"] == view.peer),None)
    cited = set(anchor["plan"]["using"]) if anchor else set()
    notes = [dict(page=k, text=line) for k,p in sent.items() if p["kind"]=="clue"
             for line in p["text"].splitlines() if line.startswith(("（已知","【已知","已知："))]
    windows = []
    for side in packet["chat_sides"]:
        key = side["page"]
        last = None
        for n,line in enumerate(sent[key]["text"].splitlines()):
            bubble = re.match(r"〔(左|右)〕(.+)",line)
            if not bubble:
                last = None
                continue
            who = side["left" if bubble[1]=="左" else "right"]
            message = dict(sender=who)
            if bubble[2]=="〔原图涂黑〕":
                message["status"] = "有一条消息，字被涂黑"
            else:
                message["text"] = bubble[2]
            if last and last["sender"]!=who:
                windows.append(dict(id=f"{key}/{n}",page=key,pair=[last,message],
                                    text=" ".join(m.get("text","") for m in (last,message))))
            last = message
    rows = view.rows
    query = " ".join(rows[k]["text"] for k in reply.required())
    scores = retrieve(windows,query)
    candidates = sorted(windows,key=lambda w:(w["page"] in cited,scores[w["id"]]),reverse=True)
    pinned = any(w["page"] in cited for w in candidates)
    pairs = [dict(page=w["page"],adjacent=w["pair"]) for w in candidates
             if (w["page"] in cited if pinned else scores[w["id"]]>0)][:2]
    aliases = [f"{n}用的网名是「{tag}」" for n,tag in packet["roles"].items()
               if list(packet["roles"].values()).count(tag)==1]
    return dict(labels=aliases, explicit_notes=notes, anchor_pages=[k for k in sent if k in cited],
                local_pairs=pairs if reply.kind != "汇总" else [])


HOLDER_EVENT = re.compile(
    r"[你我]的?(?:微信)?朋友圈|[你我](?:那天|当时)?(?:发过|发了|发的)朋友圈|"
    r"(?:加|约|邀请|认识|联系)(?:了|的|过|上|上的|的是)[你我](?!们)|"
    r"[你我](?:那天|当时|那晚|刚好|又|还)?(?:睡着|睡了|打过本|玩过这个本|去过那|迟到了|当了主持)")


NO_ANSWER = re.compile(r"(?:没(?:有)?|一直不|根本不)(?:回(?:话|复|应|答)?|答(?:复|话)?|接(?:话|茬)?)(?!应)"
                       r"(?=[他她我你还又也就，。！？\s]|$)|(?:对方|人家|他|她)(?:压根|一直)?没理(?:会)?[他她]?")
QUALIFIED = re.compile(r"不代表|不能|看不出|不等于|我说错|不是|不说明|不能算|不能说|还是|并非|"
                       r"没法判断|无法确认|不确定|不知道|看不清|未必|是不是|[？?]")


def check_record_events(view, units, *, holder=False, strict_mask=False):
    """Keep present-day readers out of past encounters and masked replies."""
    rows = view.rows
    for unit in units:
        line = QUOTE.sub("",unit["text"])
        if holder and HOLDER_EVENT.search(line):
            raise ValueError("你和桌友只是在读记录。把转述里当事人的‘我’‘你’换成对应机主姓名，逐字读原话才用引号保留。")
        if re.search(r"(?:[他她]|机主)(?:让|喊|叫|称呼)[我你](?:叫|喊|为|老师|哥|姐|叔|阿姨)|"
                     r"(?:还|当时|那天)(?:让|要)[我你](?:叫|喊|称呼)[他她]|"
                     r"[你我](?:当时|那天|之前)?(?:加了|约了|喊了|叫了|认识了)[他她]",line):
            raise ValueError("是手机里的两个人在称呼或联系对方。用机主名转述，拿手机读消息的玩家没有经历这些事。")
        if not any("〔原图涂黑〕" in rows[k]["text"] for k in unit["refs"]):
            continue
        if strict_mask:
            for sentence in re.split(r"[。！!；]",line):
                if NO_ANSWER.search(sentence) and not QUALIFIED.search(sentence):
                    raise ValueError("有涂黑的回复。请删掉关于对方没回答、没理人的推断，只讲能读到的那一方说了什么。")
        for clause in re.split(r"[，。！？；]",line):
            if re.search(r"没见(?:着|到)?回|没打算(?:回|接)|不想(?:回|搭理|接话)|懒得(?:回|理)|"
                         r"没(?:有)?回(?:复|他|她|话|消息|字)?$|没有(?:任何)?消息|没有黑条",clause) and not re.search(
                         r"不代表|不能|看不出|不等于|我说错|我说的|不是|不说明|不能算|不能说|还是|并非",clause):
                raise ValueError("请把有回复但看不到字和没有回复分开。别把遮挡说成没见回，也别猜对方愿不愿意回。")
