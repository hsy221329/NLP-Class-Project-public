"""Public invitations survive one participant answering, but not a new question.

The seat order is derived from the player's visible words and published replies.
There is no mutable queue, and a failed generation cannot consume a seat.
"""
from dataclasses import dataclass
from functools import lru_cache
import re

from ..retrieval import QUESTION
from .discussion import QUOTED, Reply, _kind, spoken

ORIGINAL = "invites-v1"
PREVIOUS = "invites-v2"
VERSION = "invites-v4"
CONVERSATIONAL = "invites-v5"
MULTIPLE = "invites-v6"
REQUESTS = "invites-v7"
ALIASES = "invites-v8"
SPOKEN = "invites-v9"
ADDRESS = "invites-v10"
FLOOR = "invites-v11"
RESPONSIVE = "invites-v12"
AUTONOMOUS = ("invites-v3", VERSION, CONVERSATIONAL, MULTIPLE, REQUESTS, ALIASES, SPOKEN, ADDRESS, FLOOR, RESPONSIVE)
VERSIONS = (ORIGINAL, PREVIOUS, *AUTONOMOUS)

# Prefer precise forms of address. A bare predicate (“两人说过…”, “两人给谁…”)
# is too weak to grant two consecutive turns. Explicit requests can delegate
# any task, including tasks with verbs the engine has never seen.
DIRECT = re.compile(
    r"^(?:你们|你俩|两位|二位|请|能不能|能否|可以|怎么看|能.+吗|"
    r"(?:各自|分别|各|一人|一起|轮流|先|来|都)?"
    r"(?:说说|讲讲|看看|说一|讲一|说下|讲下|查一|对一|核对|帮我|回答一下|"
    r"(?:说|给|提|列|发|写)[个份一两三下]))")

# A vocative can precede an intervening explanation. The later imperative
# must still be plural and addressed to the opening list, not a reported fact.
PLURAL = re.compile(r"(?:^|[。！？!?\n，,：:；;])\s*(?:请|麻烦|请问|能不能请|能否请)"
                    r"\s*(?:你们|你俩|两位|二位|各自|各位|各说|分别|每人|一人)")


@lru_cache(maxsize=64)
def _grammar(names):
    # Match whole seat names longest first. A list of people can also be the
    # subject of a question, so require a vocative or a request around it.
    name = "(?:" + "|".join(map(re.escape, names)) + ")"
    mention = r"(?:[@＠]\s*)?" + name
    join = r"(?:\s*(?:、|，|,|和|跟|与|还有|以及|及|&|＋|\+)\s*|\s+|(?=[@＠]))"
    group = mention + "(?:" + join + mention + ")*"
    call = re.compile(
        r"(?:^|[，,。！!？?；;：:\s])"
        r"(?P<ask>(?:能不能|能否|可以|可不可以|能|那|再|先|要不|我想|我想要)?(?:请问|请|麻烦|让|有请)"
        r"|(?:我(?:上一?[句条]|刚才|刚刚)?(?:是|是在|想|要|在)?|这句|上句|是)问(?:的)?(?:是)?|问的是|问一下)?"
        r"\s*(?P<people>" + group + r")")
    return call, re.compile(name), re.compile(r"[@＠]\s*(" + name + ")")


# A pronunciation is a spelling aid, never a new character or a hidden identity.
SPELLINGS={
    "林桥":("linqiao",),"阿宁":("aning",),"小禾":("xiaohe",),
    "小满":("xiaoman",),"唐圆":("tangyuan",),"周末":("zhoumo",),"罗盘":("luopan",),
}


def spellings(roles,pages):
    known=set(roles)
    for name in SPELLINGS:
        if any(name in page["text"] or name in page.get("title","") for page in pages):
            known.add(name)
    return {name:list(words) for name,words in SPELLINGS.items() if name in known}


def _names(text,names):
    words={s:n for n in names for s in SPELLINGS.get(n,()) if s!=n}
    if not words:
        return text
    expr="|".join((r"(?<![a-z0-9_])"+re.escape(w)+r"(?![a-z0-9_])"
                   if w.isascii() else re.escape(w)) for w in sorted(words,key=len,reverse=True))
    return re.sub(expr,lambda m:words[m[0].lower()],text,flags=re.I)


def _address(text,names,*,continued=False,opening=False):
    line=_names(QUOTED.sub("…",spoken(text)),names)
    if opening and (single:=line.strip().rstrip("?!？！。").strip()) in names:
        return (single,),False
    matched=parse(line,names,version=MULTIPLE)
    if matched[0]:
        return matched
    # A direct second person or a bare "X 呢？" can address a single
    # player. Talking about X, copying a post or citing X cannot.
    call,seat,_=_grammar(tuple(sorted(names,key=lambda n:(-len(n),n))))
    options=[]
    for match in call.finditer(line):
        who=seat.findall(match["people"])
        tail=line[match.end():]
        if len(who)==1 and (re.match(r"^[，,：:\s]*你(?!们)",tail)
                or (opening and not line[:match.start()].strip()
                    and re.match(r"^[，,：:\s]+",tail)
                    and re.search(r"你(?!们)|怎么|哪|什么|[?？]",tail))
                or (continued and re.match(r"^\s*呢[？?！!]",tail))
                or re.fullmatch(r"\s*呢[？?！!\s]*",tail)
                or re.match(r"^[，,：:\s]*(?:请|说说|能不能|怎么看|帮我|来讲讲)",tail)):
            options.append(who[0])
    return ((options[0],),False) if len(set(options))==1 else matched


def parse(text, names, *, version=VERSION):
    """Return ordered recipients and whether only the addressee was corrected."""
    if not names:
        return (), False
    if version==RESPONSIVE:
        old=parse(text,names,version=FLOOR)
        if old[0]:
            return old
        # A short question about a single seat's own part. Do not turn
        # a quoted statement, a theory about someone, or a list into a call.
        line=_names(spoken(text),names).strip()
        for name in names:
            if re.fullmatch(r"(?:那|那请问|所以|那请|请问|那么)?\s*"+re.escape(name)
                            +r"\s*(?:是|拿的?是?|演的?是?|扮演的?是?|选的?是?)\s*(?:什么|哪个|哪一个|啥)角色[呢啊呀吗？?。！!\s]*",line):
                return (name,),False
        return old
    if version in (ALIASES,SPOKEN,ADDRESS,FLOOR):
        match=_address(text,names,continued=version!=ALIASES,opening=version in (ADDRESS,FLOOR))
        if version!=FLOOR or match[0]:
            return match
        # Conclusion followed by a direct question. Exclude reported speech and lists.
        line=_names(QUOTED.sub("",spoken(text)),names).strip()
        people=_grammar(tuple(sorted(names,key=lambda n:(-len(n),n))))[1].findall(line)
        if len(people)==1:
            before,_,after=line.partition(people[0])
            if (re.fullmatch(r"(?:所以|这么说|那|难道|原来|也就是说|看来|说到底|到底|该不会|还|就|真|是|[，,。\s])+",before)
                    and re.match(r"^[，,：:\s]*你(?!们)",after)
                    and re.search(r"[?？]|吗|是不是|怎么|为什么|吧\s*$",after)):
                return (people[0],),False
        return match
    if version==REQUESTS:
        from . import calls
        return calls.parse(text,names,parse(text,names,version=VERSION))
    if version==CONVERSATIONAL:
        from .address import joint
        return joint(text,names,parse(text,names,version=VERSION))
    if version==MULTIPLE:
        from .address import distributed
        return distributed(text,names,parse(text,names,version=CONVERSATIONAL))
    call, seat, tag = _grammar(tuple(sorted(names, key=lambda n: (-len(n), n))))
    # Transcribed messages and quotations are evidence, not floor requests.
    line = QUOTED.sub("…", spoken(text))
    explicit = tuple(dict.fromkeys(tag.findall(line)))
    candidates = []
    calls=list(call.finditer(line))
    for match in calls:
        people = tuple(dict.fromkeys(seat.findall(match["people"])))
        ask = match["ask"] or ""
        tail = line[match.end():]
        bare = bool(re.fullmatch(r"(?:那边|本人)?[啊呀呢啦哦吧，,。？！!?\s]*(?:不是你[了啊。！!]*)?", tail))
        repair = bare and "问" in ask and not ask.endswith(("请问","问一下"))
        if explicit:
            # An untagged name after a tagged vocative can be the subject.
            # Only individually tagged seats have explicit priority.
            if repair and set(explicit) == set(people):
                return explicit, True
            continue
        if not ask and len(people)==1:
            # A statement can address one person before the actual question
            # addresses another. A list of names or two questions is ambiguous.
            if (version in AUTONOMOUS and not candidates and match is calls[-1] and len(calls)>1
                    and not re.search(r"[?？]",line[:match.start()])
                    and re.match(r"^[，,：:\s]+你(?!们)[^。！？?]*[？?]",tail)):
                candidates.append((people,False))
            continue
        rest = tail.lstrip("，,：: \t\n")
        directive = ask.endswith(("请","麻烦","让")) and not rest.startswith("的")
        # “请问小吴和小宋谁先到” asks *about* them. “请小吴和小宋
        # 各说一句” asks *both*. Never invite a pair just for co-occurrence.
        opened=(len(people)>1 and not line[:match.start()].strip() and re.match(r"^\s*[,，：:]",tail))
        later=version!=ORIGINAL and opened and PLURAL.search(rest)
        # With an opening address and a pause, "甲和乙，分别在哪儿？" asks
        # each participant. "甲和乙分别在哪儿？" can ask *about* them.
        each=(version==VERSION and opened and not ask and rest.startswith(("分别","各自"))
              and QUESTION.search(rest))
        if not (repair or directive or DIRECT.match(rest) or later or each or (len(people)>1 and bare)):
            continue
        candidates.append((people, repair))
    if candidates:
        return candidates[-1]
    return explicit, False


@dataclass(frozen=True)
class Invitation:
    call: str
    request: str
    seats: tuple
    pending: tuple
    version: str = VERSION

    def selection(self, optional):
        return dict(reason="纠正对象" if self.call != self.request else "联合点名" if len(self.seats)>1 else "点名",
                    routing=self.version, optional=optional, request=self.request, call=self.call,
                    invited=list(self.seats), pending=list(self.pending))


def active(messages, stage, human, roles, *, version=VERSION):
    """Rebuild from a public prefix only. Private turns neither join nor cancel."""
    lines = [m for m in messages if not m["peer"] and m["stage"] == stage]
    mine = [m for m in lines if m["actor"] == human]
    if not mine or mine[-1]["target"]:
        return None  # UI reply / explicit seat always wins.
    call = request = mine[-1]
    names = set(roles) - {human}
    seats, repair = parse(call["text"], names,version=version)
    if not seats:
        return None
    if repair:
        request = next((m for m in reversed(mine[:-1]) if not parse(m["text"], names,version=version)[1]), call)
    start=lines.index(call)
    answered={m["actor"] for m in lines[start+1:]}
    if request is not call:
        prior={m["actor"] for m in lines[lines.index(request)+1:start]}
        # A correction to a fully answered question explicitly reopens it.
        if not prior.issuperset(seats):
            answered.update(prior)
    return Invitation(call["id"], request["id"], seats, tuple(s for s in seats if s not in answered),version)


def open_reply(reply,last):
    """A pronoun in a statement is not a handoff. Retain real follow-up questions."""
    if (reply.route=="追问前句" and not last["target"]
            and not re.search(r"[？?]|吗[啊呀呢]*[。！!\s]*$|请你|你(?:怎么|能不能|解释|说说|到底|觉得呢)",spoken(last["text"]))):
        return Reply("接话",reply.request,reply.anchor)
    return reply


def reply(view, selection):
    """Both the chair and the writer refer to the same original public request."""
    question = view.rows[selection["request"]]
    kind = _kind(question["text"])
    return Reply("问答" if kind == "接话" else kind, question["id"], question["quote"],
                 view.seat, selection["reason"])
