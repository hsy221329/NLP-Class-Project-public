"""Evidence of access, not a world model or a license to disclose.

Rows are rebuilt from a projected prefix. One row describes one *wording*;
two inconsistent reports, even about the same actor/time, remain distinct.
No mutation, new model call, global game state, or other player's plan.
"""
from collections import defaultdict
from dataclasses import dataclass
import re

from ..common import ROOT, compact, digest, read_json
from ..retrieval import times, retrieve

VERSION = "audience-v2"
VERSIONS = ("audience-v1", VERSION)
_GUIDES=read_json(ROOT/"tabletop"/"agent"/"discretion.json")


def configure(view, settings, version):
    if version not in VERSIONS:
        raise ValueError("未知的听众记录版本")
    settings["grounding"]=version
    # A change to a different seat, a future page, or the solution cannot
    # change this speaker's input. Unrecognized books get the generic policy.
    guide=_GUIDES.get(view.seat,{})
    book=[p["text"] for p in view.material if p["id"].startswith("B")]
    rules=guide["rules"] if guide.get("book")==digest(book) else []
    settings["discretion"]=[r for r in rules if view.stage<=r.get("through",view.stage)]

# These are text anchors for retrieval, never proofs of identity or truth.
_BREAK = re.compile(r"[^\n。！？!?；;]+[。！？!?；;]?")
_DATE = re.compile(r"\d{1,2}\s*月\s*\d{1,2}\s*日")
_PLACE = re.compile(r"地下室|[一二三四五]楼|车库|走廊|楼梯|餐厅|办公室|大厅|客厅|杂物间|房间|花园|密室|门口|别墅|前台|后台|医院|学校")
_REL = re.compile(r"父亲|母亲|女友|男友|父子|女朋友|男朋友|朋友|恋人|同事|同学|老师|搭档|主持人|好友")
_THING = re.compile(r"邮件|录像|摄像头|监控|手机|通讯器|手环|钥匙|日记|文件夹|朋友圈|微信|邀请|申请|角色|纸条|信封|账本|照片|地图|车票")
_PRESUME = re.compile(r"(?:你们?|大家|各位)(?:自己|本来|应该|心里|也|都|明明|肯定|早就|早|当然|比我|更|最|很|一直){0,5}(?:清楚|知道|明白|都懂|心知肚明)")
_QUOTED = re.compile(r'“[^”]*”|「[^」]*」|"[^"]*"')


@dataclass(frozen=True)
class Entry:
    source: str
    position: int
    words: str
    speaker: str
    scope: str
    recipients: tuple
    people: tuple
    dates: tuple
    minutes: tuple
    locations: tuple
    relations: tuple
    objects: tuple

    @property
    def key(self):
        # Keep negations, questions, direction and time. No fuzzy dedup of truth.
        return self.words.strip()


def audience(row, roster):
    if "actor" in row:
        if row["peer"]:
            return "私聊说法", (row["actor"],row["peer"])
        return "全桌说法", tuple(roster)
    owner=row["owner"]
    if owner=="*" or (isinstance(owner,list) and set(owner)==set(roster)):
        return "公共原件", tuple(roster)
    if isinstance(owner,list):
        return "限发原件", tuple(owner)
    return "本人原件", (owner,)


def entries(rows, roster):
    """Sparse rows; the verbatim clause carries the action, modality and polarity."""
    for row in rows:
        scope, recipients=audience(row,roster)
        if row.get("kind")=="rule":
            continue
        heading=()
        date=()
        for match in _BREAK.finditer(row["text"]):
            words=match[0].strip()
            if not words:
                continue
            # Only an explicit header within this page can scope the following lines.
            if row.get("kind")=="memory":
                if _DATE.fullmatch(words):
                    date,heading=(words,),()
                if words.startswith(">>"):
                    heading=times(words)
            yield Entry(row["id"],match.start(),words,row.get("actor",""),scope,recipients,
                        tuple(n for n in roster if n in words),tuple(_DATE.findall(words)) or date,
                        times(words) or heading,tuple(_PLACE.findall(words)),tuple(_REL.findall(words)),
                        tuple(_THING.findall(words)))


def ledger(rows, roster):
    """For each exact span keep separate columns for originals and claims, per listener."""
    matrix=defaultdict(lambda:defaultdict(lambda:{"原件":[],"说法":[]}))
    for entry in entries(rows,roster):
        for seat in entry.recipients:
            bucket=matrix[entry.key][seat]["说法" if entry.speaker else "原件"]
            if entry.source not in bucket:
                bucket.append(entry.source)
    return {k:dict(v) for k,v in matrix.items()}


def recall(view, query):
    """Find older *reported* links, including a matching clock in different notation."""
    if not query or len(view.dialogue)<5:
        return ()
    names={n for n in view.roles if n in query}
    tokens=set(times(query))
    topics=set(_REL.findall(query)+_PLACE.findall(query)+_THING.findall(query))
    scores={}
    for fact in entries(view.dialogue[:-3],view.roles):
        features=set(fact.relations+fact.locations+fact.objects)
        score=3*len(tokens.intersection(fact.minutes))+2*len(topics & features)
        if score:
            score+=len(names.intersection((*fact.people,fact.speaker)))
            scores[fact.source]=max(scores.get(fact.source,0),score)
    return sorted(scores,key=scores.get,reverse=True)[:2]


def _warnings(packet, settings):
    # Activate private reminders only with the owner's actual words in this input.
    for rule in settings.get("discretion",()):
        matches=[]
        for anchor in rule["anchors"]:
            page=next((p for p in packet["materials"] if p["owner"]==packet["you"]
                       and p["kind"] in ("rule","memory") and anchor in p["text"]),None)
            if not page:
                break
            matches.append(page["id"])
        else:
            yield {"依据":list(dict.fromkeys(matches)), "留意":rule["hint"]}


def attach(packet, settings, limit, *, caution_only=False):
    """Small projection, using only sources actually delivered. Never evict a rule or quote."""
    current=packet.get("本轮来话",{})
    others=[name for name in packet["hearers"] if name!=packet["you"]]
    scope={}
    def fit(key,value):
        if not value:
            return
        scope[key]=value
        if len(compact(dict(packet,听众依据=scope)))>limit:
            del scope[key]

    fit("仅自己提醒",list(_warnings(packet,settings)))
    if caution_only:
        if scope:
            packet["听众依据"]=scope
        return
    visible=[]; private=[]; claims=[]; pair=[]
    for row in packet["materials"]+packet["history"]:
        tag,recipients=audience(row,packet["roles"])
        if tag=="全桌说法":
            claims.append(row["id"])
        elif tag=="私聊说法":
            pair.append(row["id"])
        elif row["kind"]!="rule":
            (visible if set(others).issubset(recipients) else private).append(row["id"])
    fit("本次听众都领过",visible)
    fit("勿当作共识的原件",private)
    if settings.get("grounding")==VERSION:
        by_speaker=defaultdict(list)
        for row in packet["history"]:
            if not row["peer"]:
                by_speaker[row["actor"]].append(row["id"])
        fit("全桌发言按原说话人",dict(by_speaker))
    else:
        fit("全桌听过的发言",claims)
    fit("仅此二人听过",pair)
    # Link only literal repetitions of one statement; a link never declassifies a page.
    private_set=set(private)
    matrix=ledger(packet["materials"]+packet["history"],packet["roles"])
    linked=[]
    for words,cells in matrix.items():
        if len(words)<6 or len(words)>74 or not others:
            continue
        src=[k for k in cells.get(packet["you"],{}).get("原件",[]) if k in private_set]
        if not src or not all(cells.get(n,{}).get("说法") for n in others):
            continue
        linked.append([src[0],cells[others[0]]["说法"][-1],words])
    if linked:
        scores=retrieve([dict(id=i,text=t[2]) for i,t in enumerate(linked)],current.get("原话",""))
        fit("同字句待核对主语", [linked[i] for i in sorted(scores,key=scores.get,reverse=True)[:2]])
    if scope:
        packet["听众依据"]=scope
        if current:
            packet["本轮来话"]=packet.pop("本轮来话")


def instruction(phone, version=VERSION):
    general="""
先从听众能接上的一点说起。听过某句话不代表相信、看过原件或知道那页其他内容。没铺垫的事别说成“你也知道”或替对方认定他知道什么。新信息先交代你怎么知道，分不清就问。几件独立的事可分行说。"""
    if phone:
        return general+"查手机时能主动分享自己看见的那一段，报清是哪部手机；私聊只在原频道用。"
    if version==VERSION:
        return general+("说「你之前说过」须有那人自己的发言。抽到线索只说明玩家拿到卡，不能据此断言角色去过现场、翻过房间。"
                        "能叫出姓名不等于相识。私人经历默认对方不知。挑一个能公开的动机，留住能让人反推秘密的细节、私下判断和任务。")
    return general+"角色表用来点名，不代表角色彼此认识。私人经历先按听众不知情考虑。选择一个符合身份、能说的理由；会让人反推出秘密的细节也要保留。别把私下判断、行动目的或保密要求念出来。"


def audit(packet, settings, text):
    """Review signals only. Do not reject an answer or infer intent from a wording cue."""
    plain=_QUOTED.sub("",text)
    reports=[]
    if _PRESUME.search(plain):
        reports.append("预设听众知情，需回看此前是否有铺垫")
    active={r["留意"] for r in _warnings(packet,settings)}
    for item in settings.get("discretion",()):
        if item["hint"] in active and item.get("risk") and re.search(item["risk"],plain):
            reports.append("可能间接暴露任务秘密，需核对具体主语与语境")
            break
    return reports
