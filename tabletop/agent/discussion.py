"""Resolve a conversational turn before consulting individual evidence.

Resolution depends only on the active channel. The same decision is available
to the chair, the selected player, the input budgeter and offline replay.
"""
import re
from dataclasses import asdict, dataclass

from ..retrieval import QUESTION, retrieve
from . import alignment, phone_pages


REVISION = "records-v3"
HOSTED = "records-v9"
EXCHANGE_READERS = ("records-v8", HOSTED)
GROUNDED = ("records-v7", *EXCHANGE_READERS)
# v6 is the first reader using the corrected publication schedule.
STAGED = ("records-v6", *GROUNDED)
FOCUSED = ("records-v5", *STAGED)
HOSTED_MODES = ("records-v4", *FOCUSED)
DIRECT_REPLIES = (REVISION, *HOSTED_MODES)
DISCUSSIONS = ("records-v2", *DIRECT_REPLIES)
LENGTH = {"接话":42, "澄清":48, "求证":60, "问答":64, "判断":72, "合答":90, "汇总":145, "委托":200}
QUOTED = re.compile(r'“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"|『[^』]*』')
SUMMARY = re.compile(r"总结|汇总|梳理|捋[捋一下清]|理一[理下]|整理|盘一[盘下]|串起来|从头盘|复述一下全部")
CHECK = re.compile(r"对不对|是不是|对[吧吗么不]|没错吧|能确定|没错吗|是吧|能说明|成立吗|能确认|没理解错")
GROUP = re.compile(r"哪几|哪些|分别|几个人|都有谁|谁和谁|都是谁|还有谁|其他人呢|一共几")
CLARIFY = re.compile(r"上[一个]?[句条]|刚[才刚]你|你刚|你说的|你的意思|啥意思|什么意思|怎么讲|怎么说的|"
                     r"何出此言|凭什么|怎么知道|这话|这句|这点|那句|怎么得出|不能说明|你怎么|你凭|你指")
TABLE = re.compile(r"你们|大家|各位|谁来|谁能|有没有人|哪位|还有谁|谁有|谁知道")
# Elliptical requests need the preceding claim. A freestanding question like
# "为什么小吴后来没去" can still be answered by anyone with relevant evidence.
EVIDENCE = re.compile(
    r"(?:那|所以|这个|这句|这话|这|那句|你|你是|你这)?"
    r"(?:为什么|为啥|凭啥|凭什么|怎么知道的?|怎么确定的?|依据|证据|有啥依据|有什么证据|"
    r"哪(?:一)?(?:条|句|页|段)(?:写的|说的|提到的)?|原话(?:怎么说的?|是什么)?|"
    r"从哪(?:里|儿|一?条|一?句|一?页)?(?:看出来|看到|得出|知道)(?:的)?)"
    r"[呢吗嘛呀啊哦吧啦诶哈]*")
UNANSWERED = re.compile(
    r"(?:你们?)?(?:怎么|这)?(?:还|又|一直|刚才|根本|也|都|是)*没(?:有)?(?:正面|直接)?"
    r"(?:回答|答)(?:我|到|上|刚才|上一个|之前|的|那个|这个)*(?:问题|提问)?[呢呀啊吧嘛]*"
    r"|(?:别|不要)(?:再)?(?:绕了?|复读了?|重复了?|岔开话题|转移话题)[啊呀嘛]*"
    r"|(?:你|你这)?(?:不|又|还|是|在)*(?:重复|复读|答非所问)[了啊呀嘛吗吧]*")


def _short_request(text):
    return re.sub(r"[\s，,。！!？?…~～]+","",text)


PORTRAIT = re.compile(r"印象|性格|像什么人|[怎什]么样的人|怎样的人|形象|干什么的|做什么的|猜他|猜她|职业|爱好")
MORE = re.compile(r"(?:好吧?|那|行吧?|嗯|还有|再说说)*"
                  r"(?:其他人|其余人|别人|另外几位|其他几位|剩下的|下一个|换个人)(?:呢|嘛|吗|啊|呀)?")


def portrait_request(view, text, target=""):
    """Treat a handoff in the introductions as one person's turn, not a census."""
    if re.search(r"复盘|分别|每个|各自|逐个|原话|原文|几个人|全都|汇总|总结|都有谁|依据是什么",text):
        return False
    if PORTRAIT.search(text):
        return True
    if not PORTRAIT.search(view.task):
        return False
    line=_short_request(text)
    if MORE.fullmatch(line) or (target and re.fullmatch(
            rf"(?:{MORE.pattern})?{re.escape(target)}呢?",line)):
        return True
    if re.search(r"别念|不要念|念线索|有用的(?:信息|东西)|给(?:出|点)?你?的?判断|别读资料",text):
        return True
    # Pass the floor around the first circle. Do not turn confirmations,
    # rebuttals or a private aside into a new introduction.
    current=[m for m in view.channel if m["stage"]==view.stage]
    first_turn=not any(m["actor"]==view.seat for m in current)
    return (not view.peer and first_turn and len(current)<len(view.roles)
            and not QUESTION.search(text) and not re.search(
                r"说一下|念一下|看看|查一下|请问|核对|不对|你刚|我问|你说|参加|几人|主持人|在场",text))


def portrait_focus(view, reply, asked, sides):
    """Introductions pass the floor. Only an actual request changes the subject."""
    text=QUOTED.sub("",asked)
    requested=bool(re.search(r"[？?吗呢]|你(?:们)?(?:觉得|看|猜|认为)|说说|讲讲|评价一下|"
                             r"什么样|怎样|怎么样|干什么|做什么|怎么看|给(?:出|点)?你?的?判断",text))
    handoff=not requested or bool(MORE.fullmatch(_short_request(text)))
    # Vocatives usually address a reader, e.g. “小宋，你觉得小吴怎么样？”
    if reply.target:
        text=re.sub(r"^(?:[@＠]|请问)?"+re.escape(reply.target)+r"[,，:：\s]+","",text)
    named=[n for n,tag in view.roles.items() if n in text or (tag and tag in text)]
    subject=view.seat if handoff else named[0] if len(named)==1 else ""
    if not subject and not named and not handoff and reply.anchor:
        anchor=view.rows[reply.anchor]["text"]
        mentioned=[n for n in view.roles if n in anchor]
        if len(mentioned)==1:
            subject=mentioned[0]
    subject=subject or view.seat
    return dict(person=subject,related_chats=[s["page"] for s in sides if subject in (s["left"],s["right"])],
                handoff=handoff)


def synthesis(packet):
    """Distinguish inference about a person from reading a field on their profile."""
    if not isinstance(packet,dict) or packet.get("interaction") not in DISCUSSIONS:
        return False
    if packet["interaction"] in FOCUSED:
        aid=packet.get("reading_aid",{})
        if aid.get("profile"):
            return False
        if aid.get("portrait"):
            return True
    if packet["interaction"] in GROUNDED:
        # A follow-up requires reconciling a prior claim with the source.
        # Keep open handoffs and simple lookups on the ordinary reader.
        if packet.get("single_source",{}).get("mode") == "recovery":
            return True
        if packet.get("answer_mode") == "direct" and packet["reply"].get("anchor"):
            return True
    return packet["reply"]["kind"] in ("汇总","合答","判断","委托")


@dataclass(frozen=True)
class Reply:
    kind: str = "接话"
    request: str = ""
    anchor: str = ""
    target: str = ""
    route: str = ""

    def packet(self):
        return asdict(self)

    def required(self):
        return tuple(k for k in (self.request, self.anchor) if k)


def _call(line, names):
    # Search all seats at each strength before considering a weaker cue.
    n = "(" + "|".join(map(re.escape, sorted(names, key=lambda k:(-len(k),k)))) + ")"
    start = r"(?:^|[，,。！？\s])"
    addressed = re.search(r"[@＠]\s*"+n, line)
    if addressed:
        return addressed[1], "点名"
    ask = (start+r"(?:我(?:刚才|刚刚|上[一个]?[句条])?(?:想|要|是在|在)?问(?:的|得)?(?:是)?"
           r"|(?:这|上)句(?:是)?问(?:的)?(?:是)?|问一下|请问)\s*"+n)
    if m := re.search(ask+r"(?:那边|那位|本人)?[啊呀呢哦啦了的，。？！!?\s]*$",line):
        return m[1], "纠正对象"
    if m := re.search(ask+r"(?:那边|那位|那部手机|本人|来答|回答|你|[，,。；！!？?：:\s])",line):
        return m[1], "指定回答"
    if m := re.search(start+r"(?:请|让|换)?(?:拿着?)?"+n+
                      r"(?:的手机(?:的)?(?:那位|那边)?|那边)?(?:你|呢|来答|回答|来说|来讲|说说|怎么看|能不能|能说|帮忙|能看到|那边|[，,：:\s]|[？?]$)",line):
        return m[1], "称呼"
    return "", ""


def _kind(text):
    if SUMMARY.search(text) and not re.search(r"(?:不要|别|不用)(?:再)?(?:总结|梳理|整理|捋)", text):
        return "汇总"
    if GROUP.search(text) or len(re.findall(r"[？?]+", text)) > 1:
        return "合答"
    if CLARIFY.search(text) or "还是" in text and re.search(r"是|到底|究竟", text.replace("还是","")):
        return "澄清"
    if CHECK.search(text):
        return "判断"
    if QUESTION.search(text) or re.search(r"啥|几位|为何|哪[个位些天]|解释一下|说一下|能不能|说说",text):
        return "问答"
    return "接话"


def spoken(text):
    """Only the player's own words can address a seat. Preserve the actual
    message unchanged in history. A pasted page can still be matched by ID."""
    before, _, _ = text.partition(phone_pages.HEADER)
    return re.sub(r"(?m)^[ \t]*(?:〔[^〕\n]+〕|>).*$", "", before).strip()


def resolve(view, revision=REVISION, *, scoped=False):
    last = view.last
    if not last:
        return Reply()
    channel = view.channel
    current = [m for m in channel if m["stage"] == view.stage]
    task=alignment.task(last["text"]) if revision==HOSTED else ""
    pasted = None
    if revision in EXCHANGE_READERS and task!="align":
        pasted=phone_pages.request(last["text"]) or phone_pages.followup(view)
    def words(text):
        return QUOTED.sub("", spoken(text) if scoped else text).strip()
    line = words(pasted[0] if pasted else last["text"])
    actor = last["actor"]
    target, route = _call(line, set(view.roles)-{actor})
    repair = route == "纠正对象"
    if last["target"]:
        target, route = last["target"], "指定席位"
    if "cite" in last:
        if view.peer:
            target,route=(view.seat if actor==view.peer else view.peer),"私聊"
        kind=_kind(line)
        if task=="align" or task and kind in ("接话","问答","汇总"):
            kind="委托"
        return Reply("问答" if kind=="接话" else kind,last["id"],last["quote"],target,route or "仅引用")
    if pasted:
        anchor=last["quote"]
        if view.peer:
            target,route=(view.seat if actor==view.peer else view.peer),"私聊"
        elif not target and anchor and view.rows[anchor]["actor"]!=actor:
            target,route=view.rows[anchor]["actor"],"引用"
        elif not target and (other:=phone_pages.owner(view.roles,pasted[1])) and other!=actor:
            target,route=other,"核对聊天"
        return Reply("问答",last["id"],anchor,target,route)
    if (revision in EXCHANGE_READERS and not target and not view.peer and len(current)>1
            and current[-2]["actor"]!=actor and current[-2].get("target")==actor
            and phone_pages.PICK.fullmatch(line)):
        return Reply("问答",last["id"],current[-2]["id"],current[-2]["actor"],"选择原页")
    request = last
    prev = current[:-1]
    latest = revision in DIRECT_REPLIES
    if latest and UNANSWERED.fullmatch(_short_request(line)):
        # A correction about a missed answer refers to a *question*, not to
        # the last filler utterance by that player. Never search other rooms.
        names = set(view.roles)-{actor}
        for i in range(len(prev)-1,-1,-1):
            asked = prev[i]
            question = words(asked["text"]) if scoped else QUOTED.sub("",asked["text"])
            if asked["actor"] != actor or UNANSWERED.fullmatch(_short_request(question)):
                continue
            original, how = _call(question,names)
            kind = "求证" if EVIDENCE.fullmatch(_short_request(question)) else _kind(question)
            if kind == "接话" or how == "纠正对象":
                continue
            target = target or asked["target"] or original
            anchor = next((m for m in reversed(prev[i+1:]) if m["actor"] != actor and
                           (not target or m["actor"] == target)),None)
            if view.peer:
                target = view.seat if actor == view.peer else view.peer
            return Reply(kind, asked["id"], asked["quote"] or
                         (anchor["id"] if anchor else ""), target or (anchor["actor"] if anchor else ""),
                         "补答原题")
    # "I was asking X" repairs the addressee, not the content of the question.
    if repair:
        for i in range(len(prev)-1, -1, -1):
            if prev[i]["actor"] != actor:
                continue
            old = words(prev[i]["text"]) if scoped else prev[i]["text"]
            if _call(old,set(view.roles)-{actor})[1] != "纠正对象":
                request, prev, route = prev[i], prev[:i], "纠正对象"
                line = words(request["text"])
                break
    kind = _kind(line)
    if revision==HOSTED and request is last and not repair:
        if task=="align" or (task and kind in ("接话","问答","汇总")):
            kind="委托"
        elif kind=="接话" and (last["target"] or last["quote"]) and phone_pages.HEADER not in line:
            kind="问答"
    if latest and EVIDENCE.fullmatch(_short_request(line)):
        kind = "求证"
    quote = last["quote"] or request["quote"]
    anchor = next((m for m in view.dialogue if m["id"] == quote), None)
    if anchor and not target and anchor["actor"] != actor and kind != "汇总":
        target, route = anchor["actor"], "引用"
    previous = prev[-1] if prev and prev[-1]["actor"] != actor else None
    if previous and kind != "汇总" and not anchor:
        follow = (kind in ("澄清","求证","委托") or re.search(r"你(?!们)|^那[呢为你]|^然后呢", line) or
                  (kind in ("判断","问答") and line.startswith(("那","所以","也就是","这就"))))
        if follow or kind in ("判断","合答") or route == "纠正对象":
            anchor = previous
        group = TABLE.search(line) if latest else re.search(r"你们|大家|各位|谁来|哪位", line)
        if follow and not target and not group:
            target, route = previous["actor"], "追问前句"
    if view.peer:
        target, route = (view.seat if actor == view.peer else view.peer), "私聊"
    if revision in FOCUSED and kind=="合答" and portrait_request(view,line,target):
        kind="问答"
    return Reply(kind,request["id"],anchor["id"] if anchor else "",target,route)


def prior_evidence(view, reply):
    """Fetch this player's actual prior sources, never another seat's plan."""
    if not reply.anchor or reply.kind not in ("求证","澄清"):
        return ()
    previous = next((t for t in view.records if t["id"] == reply.anchor and t["peer"] == view.peer), None)
    if not previous:
        return ()
    rows = view.rows
    return tuple(k for k in previous["plan"].get("using",()) if k in rows)


def relevant_pages(view, reply):
    """Rank only this seat's own evidence. No global collection of private texts."""
    rows = view.rows
    query = " ".join(rows[k]["text"] for k in reply.required())
    pages = [p for p in view.material if p["kind"] in ("card","memory","clue") and p["owner"] != "*"]
    scores = retrieve(pages, query)
    return sorted(((v,k) for k,v in scores.items() if v > 0), reverse=True)


def focus(packet, index, reply, view):
    """One goal replaces competing heuristic hints, without changing evidence."""
    packet["reply"] = index["reply"] = reply.packet()
    packet["addressed"] = index["addressed"] = reply.target
    if not reply.request:
        return
    rows = {m["id"]:m for m in packet["history"]}
    question = rows[reply.request]
    packet["attention"].update(actual_question=[question["text"]] if reply.kind != "接话" else [],
                                related_testimony=reply.anchor, respond_to=question["actor"])
    if reply.kind != "接话" or reply.route == "纠正对象":
        packet["opportunities"] = index["offers"] = []
        packet.pop("prior_action", None)
    packet["earlier_missing"] = len(view.dialogue) - len(rows)


def separate_citations(raw, *, inline=False):
    """Keep redundant reference markers in the audit, outside spoken dialogue.

    Only normalize identifiers declared on that exact unit. Unbound tokens
    and quoted text still go through the normal guards.
    """
    units = raw.get("units")
    if not isinstance(units,list):
        return raw, []
    markers, cleaned = [], []
    for pos, unit in enumerate(units):
        if isinstance(unit,dict) and isinstance(unit.get("text"),str) and isinstance(unit.get("refs"),list):
            spans = [m.span() for m in QUOTED.finditer(unit["text"])]
            pattern = r"[(（]\s*(?P<note>[DBWFC][1-9]\d*)\s*[)）]"
            if inline:
                pattern += r"|(?<![a-zA-Z0-9])(?P<inline>[DBWFC][1-9]\d*)(?=里|上写|中提|里面)"
            def remove(match):
                key = match[match.lastgroup]
                if key not in unit["refs"] or any(lo<=match.start()<hi for lo,hi in spans):
                    return match[0]
                markers.append(dict(unit=pos+1,source=key,offset=match.start()))
                if match.lastgroup=="inline":
                    label = {"B":"这一页","C":"这张卡","F":"这份材料","D":"那句发言","W":"那句私聊"}[key[0]]
                    markers[-1]["label"] = label
                    return label
                return ""
            unit = dict(unit,text=re.sub(pattern,remove,unit["text"]))
        cleaned.append(unit)
    return dict(raw,units=cleaned),markers


def spoken_aside(text, names):
    """Drop only an unquoted emphatic particle in a narrow reported-action frame.

    Keep questions, negations, uncertainty, and the booklet verbatim. An
    occurrence inside a word such as 认真、较真 or 当真 is not a particle.
    """
    if "真" not in text or re.search(r"[?？]|吗|是不是|难道|没想到|如果|要是|到底|真的|没真|才真",text):
        return text
    quotes=list(QUOTED.finditer(text))
    if re.search(r"[“”「」『』‘’\"]",QUOTED.sub("",text)):
        return text
    subjects="|".join(re.escape(n) for n in names)
    pattern=r"("+subjects+r"|他|她|[0-9]{1,2}[号日])(?:还)?真(?=(?:做|拿|当|去|说|问|给|加|发|约|回)了)"
    return re.sub(pattern,lambda m:m[0] if any(q.start()<=m.start()<q.end() for q in quotes) else m[1],text)


def check_reply(view, index, plan):
    """Only enforce observable requirements. A source count is not a truth test."""
    reply = index["reply"]
    if plan["withheld"]:
        raise ValueError("回答中有被拦下的部分，请删掉编号等，重新用口语完整回答。")
    if index.get("interaction") in DIRECT_REPLIES and reply["route"]=="补答原题" and reply["anchor"]:
        missed = view.rows[reply["anchor"]]
        if (missed["actor"] == view.seat and len(missed["text"])>=8 and
                _short_request(missed["text"]) == _short_request(plan["content"])):
            raise ValueError("桌友说刚才那句没答到问题。请补上原问题里漏掉的部分，没看到就说明是哪一处。")
    if reply["kind"] != "汇总":
        return
    available = {m["id"]:m["actor"] for m in view.dialogue
                 if m["id"] in index["received"] and m["id"] not in (reply["request"],view.last["id"])}
    speakers = {available[k] for k in plan["using"] if k in available}
    # Distinct primary records may also answer a synthesis question directly.
    # Never force a citation to an unrelated greeting or a player's guess.
    primary = {p["id"] for p in view.material}.intersection(plan["using"])
    if len(set(available.values())) >= 2 and len(speakers) + len(primary) < 2:
        raise ValueError("请综合不同来源，前面谈过的内容和手头的原文都可以用。编号只放在 refs 里。")
