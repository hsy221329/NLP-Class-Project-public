"""Source attribution and disclosure advice for a single projected seat.

The recipient of a page, a person mentioned on that page, and today's
listeners are independent. No access to the case answer or other seats.
"""
import re

from ..perform import guard
from ..retrieval import retrieve
from .records import QUOTE


def is_public(row, roles):
    owner = row.get("owner")
    return owner == "*" or (isinstance(owner, list) and set(owner) == set(roles))


def partition(packet):
    """Classify only rows actually sent. Exact public duplicates are not secrets."""
    groups = {}
    pages = packet["materials"]
    public = {p["text"]:p["id"] for p in pages if is_public(p, packet["roles"])}
    copies = {}
    for p in pages:
        if p["kind"] == "rule":
            tag = "rules"
        elif is_public(p, packet["roles"]):
            tag = "shared"
        elif isinstance(p["owner"], list):
            tag = "limited"
        elif p["kind"] == "card":
            tag = "drawn"
        else:
            tag = "personal"
        groups.setdefault(tag, []).append(p["id"])
        if tag in ("personal", "limited", "drawn") and p["text"] in public:
            copies[p["id"]] = public[p["text"]]
    for m in packet["history"]:
        groups.setdefault("whisper" if m["peer"] else "table", []).append(m["id"])
    return groups, copies


STUCK = re.compile(r"卡住了?|没(?:有)?(?:新)?(?:线索|思路|头绪)了|原地打转|聊不下去|"
                   r"谁(?:还)?有(?:新|别的|其他)(?:发现|线索)|给点(?:新)?(?:提示|线索)")


def impasse(view):
    """A narrow, observable signal. No elapsed-turn trigger, no private spillover."""
    if not view.last or view.peer:
        return ""
    tail = [m for m in view.channel[-5:] if m["stage"] == view.stage]
    if STUCK.search(QUOTE.sub("", tail[-1]["text"])):
        return "请求新线索"
    if len(tail) >= 3 and tail[-1]["text"].rstrip().endswith(("？", "?")):
        normalize = lambda m: re.sub(r"\W", "", m["text"])
        key = normalize(tail[-1])
        if len(key) >= 5 and any(m["actor"] == tail[-1]["actor"] and normalize(m) == key
                                 for m in tail[:-2]):
            return "同一问题再次提出"
    return ""


def review_cards(view, signal, *, purpose=""):
    """Rank unused observations to inspect, never unlock or publish them."""
    if not signal:
        return []
    used = {key for t in view.records if not t["peer"] for key in t["plan"].get("using", [])}
    shared = {p["text"] for p in view.material if is_public(p,view.roles)}
    rows = []
    for p in view.material:
        if (p["kind"] != "card" or p["id"] in used or p.get("partial")
                or p["owner"] != view.seat or p["text"] in shared):
            continue
        try:
            guard(view, p["text"])
        except ValueError:
            continue
        rows.append(p)
    if not rows:
        return []
    query = " ".join(m["text"] for m in view.channel[-4:] if m["stage"] == view.stage)
    scores = retrieve(rows, query+" "+purpose if purpose else query)
    return sorted(scores, key=scores.get, reverse=True)[:2]


def advice(packet, cooperative, signal, candidates):
    groups, copies = partition(packet)
    return dict(mode="cooperative" if cooperative else "role", sources=groups, signal=signal,
                also_shared=copies,review=[k for k in candidates if k in groups.get("drawn", ()) and k not in copies])


GUIDE = """
先看 sharing.sources，按来源分句写 units。shared 是全桌材料，limited 是定向发放，personal 是本人材料，drawn 是自己搜到的卡，rules 是本人的任务页。also_shared 标明哪些个人页有全桌同文版，优先引用全桌版。table 和 whisper 只是桌友在公聊和本次私聊里的说法。分到谁手里、内容涉及谁、谁可以听，分别判断。不能把转述讲成自己查到的，也不能把自己的材料说成全桌都有。不要念分类名和编号。"""
COOPERATIVE = """
个人信息页只说明机主资料。问某场活动的人数时，先讲明确参加的，再讲还缺谁的凭据。只报有依据的下限，不能拿通讯录里或主持人发的资料页上的人数作参加人数。不要凭谐音或名字没出现在资料页上就排除某人。
可以主动分享手上可见的记录，私聊原话仍只留在私聊。用公共线索回答时顺口指出出处，比如“公共线索最后写了…”“大家那张图上…”。别用“我这边能对上”介绍公共线索。公线能回答就停，不必再报手机里没有什么。手里另有能解答问题的细节才补，另写一段点明哪部手机。两种材料分开引，别给每句都加同样的开头。说到名单只用机主名字，别把桌友“你”算进去。一页出现过的人不一定都参加了游戏，逐个核对群聊名、日期、系统提示前后的原话。避免加“确实”。"""
ROLE = """
私人材料能否说、说多少，先看 protect、角色任务、当前听众和阶段。可只给不伤任务的一处事实，保留敏感部分。保留不授权说假话，误导仍须有具体许可。即使有许可也不能捏造卡面、听众或他人原话。"""
NUDGE = """
桌上有人表示卡住或重提问题。先回答他。若需要推动讨论，可核对 review 里的未用卡，只挑一个不触犯角色任务的细节，或拿公开事实换一个查法。没人要求汇总时别连报几张卡。候选不代表可以公开。宁可保留，也不要为推进而泄密。"""


def prompt(packet):
    info = packet.get("sharing")
    if not info:
        return ""
    style = COOPERATIVE if info["mode"] == "cooperative" else ROLE
    return GUIDE + style + (NUDGE if info["signal"] and info["mode"] == "role" else "")


PUBLIC = re.compile(r"公[共有开]?的?(?:线索?|卡|图|材料|信息|资料|截图|证据)|公示|公开发|"
                    r"全桌|(?:大家|咱们|我们|每个人|所有人|人手).{0,6}(?:都有|都能看|那张|那条|发的|收到|能看|有一)|"
                    r"发给(?:所有人|大家|咱们|我们)|主持人发的")
HAND = re.compile(r"我(?:这边|这里|这儿|手里|手上|拿的|这部|这台|的手机|的卡|搜到|查到|抽到|翻到)|"
                  r"我(?:只|就)?(?:看到|看见|找到|翻到)的?是")
READER_LIST = re.compile(r"(?:看到|看见|有|包括|算上|是|、|加上)[你我](?=、|和|跟|俩)|、[你我](?:了|[，。]|$)")
READER_EVENT = re.compile(r"(?:加|约|邀请|联系)[我你](?:的?时候|时|那天|那条|好友|微信|去玩|去打)")
FIRST_HAND = re.compile(r"我(?:亲眼|亲自|这部手机|手上这张|抽到|搜到|这边查到|手里的卡)")
ATTENDANCE = re.compile(r"(?:人数|到场|参加|参与|上车|那局|那场|去的|去了).{0,9}[一二两三四五六七八九十\d]+[位个人]|"
                        r"[一二两三四五六七八九十\d]+个?人.{0,5}(?:去过|去了|到场|参加|上车)")
SCOPE = {"personal", "drawn", "limited"}


def check_sources(sharing, units, rows, *, explain_split=False):
    """Test attribution cues, not truth, entailment, motive or permission."""
    groups = sharing["sources"]
    tags = {key: tag for tag, ids in groups.items() for key in ids}
    phone = sharing["mode"] == "cooperative"
    scopes = []
    for unit in units:
        refs = unit["refs"]
        source = {tags[k] for k in refs}
        scopes.append(sorted(source))
        text = QUOTE.sub("", unit["text"])
        public = "shared" in source or any(k in sharing["also_shared"] for k in refs)
        personal = any(tags[k] in SCOPE and k not in sharing["also_shared"] for k in refs)
        if phone and READER_LIST.search(text):
            raise ValueError("故事里的名单要用机主名，不要把桌边的你我算进去。请核对该分句实际引用的聊天页。")
        if phone and READER_EVENT.search(text):
            raise ValueError("加好友或被邀请的是机主。请用机主名，除非逐字念引号里的原话。")
        if phone and ATTENDANCE.search(text) and all(
                rows[k]["text"].lstrip().startswith(("个人信息","个人资料")) for k in refs):
            raise ValueError("这段只引了个人资料，不能拿资料页数当出席人数。只说有活动记录支持的部分。")
        if source <= {"table","whisper"} and FIRST_HAND.search(text):
            raise ValueError("只引用了桌友的说法，别写成自己亲眼见到或拿到了卡。请注明转述或引用实际材料。")
        if phone and public and personal:
            if explain_split:
                # Give the retry a usable citation shape using only ids already
                # submitted in the offending unit. Never guess which fact to cut.
                public_id=next(sharing["also_shared"].get(k,k) for k in refs
                               if tags[k]=="shared" or k in sharing["also_shared"])
                own_id=next(k for k in refs if tags[k] in SCOPE and k not in sharing["also_shared"])
                raise ValueError(
                    f'同一句混引了公开页 {public_id} 和个人页 {own_id}。简单回答只保留能答题的那一项。'
                    '若两项都要说，分开写成两个对象，例如 '
                    f'[{{"text":"公开资料上的发现。","refs":["{public_id}"]}},'
                    f'{{"text":"手机里另一个发现。","refs":["{own_id}"]}}]。'
                    '按原文替换示意文字。不要把两个编号放在同一个 refs 里。')
            raise ValueError("公共资料和手中记录请分成两段 units，各引各的出处。")
        if "shared" in source and not personal and HAND.search(text) and not PUBLIC.search(text):
            raise ValueError("这段引的是全桌材料。说清是公线或大家收到的图，别说成自己手里的发现。")
        if personal and not public and PUBLIC.search(text) and not re.search(r"[?？]|没写|没说|不在", text):
            raise ValueError("这段没有引用公共资料。不要把个人材料说成全桌都有。")
        if phone and any(tags[k]=="shared" and rows[k].get("kind")=="clue" for k in refs) and not PUBLIC.search(text):
            raise ValueError("用公共线索作答时请点明出处，如“公线里写了”或“大家那张图上”。")
    return scopes
