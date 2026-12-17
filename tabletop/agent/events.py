"""A sparse, seat-local index of mentions, not canonical world facts.

One occurrence has a source row, offsets and its actual recipients. Distinct
wordings, dates and speakers are never fused. Search hints do not decide
polarity, subject identity, truth, corroboration, or permission to disclose.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import log1p
import re
from typing import Iterable

from ..retrieval import TIME, chinese_number, retrieve, tokens
from .ground import audience


# Preserve offsets in the original string, including leading spaces and punctuation.
_PAIRS = {"“": "”", "「": "」", "『": "』", "‘": "’", '"': '"'}
_STOPS = "。！？!?；;\n"
_QUOTE = re.compile(r'“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|"[^"\n]*"')


def slices(text: str, *, clauses=False):
    """Yield nonempty [start, end) units. Concatenating them restores even malformed quotes."""
    stops = _STOPS + ("，," if clauses else "")
    start = 0
    closing = []
    for i, char in enumerate(text):
        if char == "\n":
            closing.clear()
        elif closing and char == closing[-1]:
            closing.pop()
        elif char in _PAIRS:
            closing.append(_PAIRS[char])
        if not closing and char in stops:
            yield start, i + 1
            start = i + 1
    if start < len(text):
        yield start, len(text)


@dataclass(frozen=True)
class Clock:
    start: int
    end: int
    qualifier: str = ""
    period: str = ""

    @property
    def label(self):
        def hm(n):
            return f"{(n // 60) % 24:02}:{n % 60:02}"
        tail = "" if self.start == self.end else "–" + hm(self.end)
        return hm(self.start) + tail + self.qualifier


_NUM = r"[0-9零〇一二两三四五六七八九十]{1,3}"
_DAY = re.compile(rf"(?<![0-9零〇一二两三四五六七八九十])(?:({_NUM})[ \t]*月[ \t]*)?({_NUM})[ \t]*"
                  r"(?:日|号)(?!码|线|楼|房|门|柜|箱|车|台|口|机)")
_RELATIVE = re.compile(r"前天|昨天|今天|明天|次日|当天|昨晚|今晚|昨晨|今早")
_PERIOD = re.compile(r"凌晨|清晨|早晨|早上|上午|中午|午后|下午|傍晚|晚上|夜里|今晚|昨晚")
_SUFFIX = re.compile(r"(左右|前后|之前|以前|以后|之后|多|整|前|后|许)")
_RANGE = re.compile(r"\s*(?:到|至|[-~～—–]+)\s*(?:凌晨|早上|上午|中午|下午|晚上)?\s*")


def days(words):
    result = []
    for m in _DAY.finditer(words):
        if any(re.search(r"\d", n) and not n.isdecimal() for n in m.groups() if n):
            continue
        month = chinese_number(m[1])
        day = chinese_number(m[2])
        if 0 <= month <= 12 and 0 < day <= 31:
            result.append((month, day))
    return tuple(result)


def clocks(words):
    """An unqualified '九点' stays 09:00 with no assumed AM/PM evidence."""
    result = []
    end = 0
    period = ""
    for m in TIME.finditer(words):
        before = words[end:m.start()]
        tail = words[m.end():]
        if "时" in m[0] and tail.startswith(("候", "间", "期", "钟", "代", "尚")):
            continue
        if m[0] == "一点" and (tail.startswith(("儿", "都", "也", "点")) or before.endswith(("有", "这", "那"))):
            continue
        hour = chinese_number(m[1])
        minute = chinese_number(m[2] or m[3])
        if not (0 <= hour < 24 and 0 <= minute < 60):
            continue
        periods = _PERIOD.findall(before)
        if periods:
            period = periods[-1]
        elif re.search(r"[。！？；\n]", before):
            period = ""
        if period in ("下午", "午后", "傍晚", "晚上", "今晚", "昨晚", "夜里") and 1 <= hour < 12:
            hour += 12
        elif period == "中午" and 1 <= hour <= 3:
            hour += 12
        elif period in ("凌晨", "夜里") and hour == 12:
            hour = 0
        value = 60 * hour + minute
        qualifier = _SUFFIX.match(tail)
        q = qualifier[0] if qualifier else ""
        if result and _RANGE.fullmatch(before) and result[-1].start == result[-1].end:
            first = result.pop()
            if value < first.start:
                value += 24 * 60
            result.append(Clock(first.start, value, q, first.period or period))
        else:
            result.append(Clock(value, value, q, period))
        end = m.end()
    return tuple(result)


# Lexical families are for retrieval. A verb is not a claim that its subject acted.
_ACTIONS = {
    "看": "目击|看见|看到|见到|瞧见|见过|亲眼|瞥见|注意到",
    "听": "听见|听到|响起|声响",
    "进": "进去|进了|进入|进门|进来|走进|进过|去过|到过|到达|来到|赶到|抵达|踏进",
    "出": "出去|出门|出发|离开|走出|出来|离场|走了",
    "回": "回到|回去|回来|返回|折返",
    "取": "拿到|拿走|取走|拿了|领取|取出|带走|领走|取回|取了|拿过|捡到|拾到|取过",
    "放": "放在|放进|存放|放到|留在|搁在|摆在|放了|放下|塞进|搁到|摆放",
    "交": "递给|交给|还给|给了|转交|转给|送给|退还|归还|移交|递了|交到",
    "收": "收到|收下|接过|签收|接到|拿到|收到了",
    "借": "借到|借过|借了|借给|借走|借出|借用",
    "发": "发送|发给|发了|寄出|寄给|发出|转发|来信",
    "联络": "联系|打给|打电话|拨打|拨通|来电|通话|未接|回电|回拨",
    "问": "询问|问了|问过|打听|追问",
    "约": "约了|邀请|约过|约好|喊来|叫来|约的|约人",
    "查": "检查|查看|查过|打开|翻过|翻看|核对|看过",
    "拍": "拍摄|拍下|拍了|录下|拍到|拍过|录到|拍的",
    "改": "更改|改动|修改|改过|改了|换过|换了|更换",
    "删": "删掉|删除|删了|移除|擦掉|抹掉",
    "开": "打开|开过|开门|开了|开启|解锁",
    "关": "关上|关闭|关了|锁门|锁了|锁上|锁住",
    "同在": "一起|同桌|同行|同时|都在|碰到|遇见|碰见",
}
_ACTIONS = {name: re.compile(pattern) for name, pattern in _ACTIONS.items()}
_PLACE = re.compile(
    r"地下室|地下车库|[一二三四五六七八九十1-9]楼|车库|走廊|楼梯|餐厅|办公室|大厅|客厅|"
    r"杂物间|房间|花园|密室|门口|门厅|别墅|前台|后台|医院|学校|厨房|仓库|库房|走道|"
    r"教室|教务处|值班室|休息室|会议室|舞台|书房|卧室|客房|宿舍|阳台|天台|入口|出口|"
    r"楼下|楼上|门外|门内|室内|室外|柜台|展厅|电梯|停车场|楼道|过道|更衣室|储物间|库门")
_OBJECT = re.compile(
    r"邮件|录像|摄像头|监控|手机|通讯器|手环|钥匙|日记|文件夹|朋友圈|微信|申请|角色|"
    r"纸条|信封|账本|照片|地图|车票|卡片|门卡|登记表|笔记本|书包|背包|箱子|盒子|"
    r"窗户|名牌|袋子|项链|合同|清单|头像|签名|昵称|姓名|身份|性别|标点|好友|证件|收据")
_REL = re.compile(r"父亲|母亲|父子|女友|男友|朋友|恋人|同事|同学|老师|搭档|主持人|好友")
_MODE = {
    "提问": r"^(?:请问|谁|几[时点]|哪里|怎么)|吗[？?，。]|是不是|有没有|能否|[？?]",
    "否定": r"并非|不是|不在|并不|从未|没[有能见看去听给拿收说做带去到进出发]|没有|未曾|没[来回走到]|否认",
    "推测": r"可能|好像|似乎|大概|我猜|也许|应该|怀疑|看起来|估计|推测|没准|如果|假设|或许|说不定",
    "转述": r"听说|听.{1,6}说|据说|有人说|提到|表示|告诉|声称|转述|说过|[他她你]说|的说法",
    "修正": r"其实|记错|口误|说反|更正|纠正|说错|改口|收回|刚才.{0,6}不对",
}
_MODE = {name: re.compile(pattern) for name, pattern in _MODE.items()}


def cues(words):
    """Quotation-internal words cannot flip the current speaker's stance."""
    outside = _QUOTE.sub(" ", words)
    return tuple(k for k, pat in _MODE.items() if pat.search(outside))


@dataclass(frozen=True)
class Mention:
    source: str
    start: int
    end: int
    words: str
    speaker: str
    origin: str
    recipients: tuple
    names: tuple
    dates: tuple
    relative: tuple
    times: tuple[Clock, ...]
    places: tuple
    actions: tuple
    things: tuple
    relations: tuple
    mode: tuple

    def hint(self):
        return dict(source=self.source, offset=[self.start, self.end], speaker=self.speaker,
                    people=self.names, date=self.dates, relative=self.relative,
                    time=[x.label for x in self.times], place=self.places, action=self.actions,
                    item=self.things, relation=self.relations, mode=self.mode)


def _unique(values):
    return tuple(dict.fromkeys(values))


def mentions(rows: Iterable[dict], roles):
    """Call only after project(). No hidden plan, author notes or cross-table cache."""
    for row in rows:
        if row.get("kind") == "rule":
            continue
        origin, recipients = audience(row, roles)
        speaker = row.get("actor", "")
        date_header, clock_header = (), ()
        for start, end in slices(row["text"]):
            text = row["text"][start:end]
            stripped = text.strip()
            if not stripped:
                continue
            dates, times = days(text), clocks(text)
            if "actor" not in row and row.get("kind") == "memory":
                if dates and _DAY.fullmatch(stripped):
                    date_header, clock_header = dates, ()
                if stripped.startswith(">>"):
                    clock_header = times
            yield Mention(row["id"], start, end, text, speaker, origin, recipients,
                          tuple(n for n in roles if n in text), dates or date_header,
                          _unique(_RELATIVE.findall(text)), times or clock_header,
                          _unique(_PLACE.findall(text)), tuple(k for k, p in _ACTIONS.items() if p.search(text)),
                          _unique(_OBJECT.findall(text)), _unique(_REL.findall(text)), cues(text))


def _overlap(a, b):
    return sorted(set(a).intersection(b))


def _clock_link(a: Clock, b: Clock):
    if (a.start, a.end) == (b.start, b.end):
        return 3.2, "同时刻"
    if max(a.start, b.start) <= min(a.end, b.end):
        return 2.5, "时段相交"
    if not (a.period and b.period) and abs(a.start - b.start) == 720:
        return .6, "早晚待核"
    gap = min(abs(a.start - b.end), abs(b.start - a.end))
    if gap <= 15 or a.qualifier or b.qualifier:
        return (.6, "近时刻") if gap <= 15 else (0., "")
    return -1.6, "时段不同"


def _date_link(q, m):
    if q.dates and m.dates:
        same = any(d1 == d2 and (not a or not b or a == b) for a, d1 in q.dates for b, d2 in m.dates)
        return (3., "日期相合") if same else (-5., "日期不同")
    if q.relative and m.relative:
        return (1., "时间用词相同") if _overlap(q.relative, m.relative) else (0., "")
    return 0., ""


@dataclass(frozen=True)
class Link:
    mention: Mention
    score: float
    signals: tuple

    @property
    def source(self):
        return self.mention.source


def _related(q, m):
    """Rank hints. Mismatched dates lower salience but cannot erase a contradiction."""
    score, signals = 0., []
    for group, weight, key in (("names", 1.2, "姓名"), ("places", 1.45, "地点"),
                                ("things", 1.5, "物件"), ("actions", 1., "动作"),
                                ("relations", .8, "关系")):
        shared = _overlap(getattr(q, group), getattr(m, group))
        if shared:
            score += weight * min(len(shared), 2)
            signals.append(key)
    if m.speaker and m.speaker in q.names and m.speaker not in m.names and "我" in m.words:
        score += 1.1
        signals.append("发言人")
    for benefit, why in (_date_link(q, m), max((_clock_link(x, y) for x in q.times for y in m.times),
                                              default=(0., ""))):
        score += benefit
        if why:
            signals.append(why)
    if "修正" in m.mode and score > 0:
        score += .4
    return score, tuple(signals)


def rank(rows, query, roles, *, asker=""):
    """One candidate per source. Best sentence supplies the link and original offsets."""
    if not rows or not query.strip():
        return []
    q_rows = [dict(id="?", actor=asker, peer="", text=query)]
    queries = tuple((q, set(tokens(q.words))) for q in mentions(q_rows, roles))
    if not queries:
        return []
    rows = [r for r in rows if r.get("kind") != "rule"]
    lexical = retrieve(rows, query)
    candidates = {}
    for mention in mentions(rows, roles):
        terms = set(tokens(mention.words))
        def local(q, words):
            weight, signals = _related(q, mention)
            return weight + min(1.2, .25 * len(terms & words)), signals
        best, signals = max((local(*q) for q in queries), key=lambda x: x[0])
        # A verbatim repetition of a question isn't normally its answer. Keep
        # such turns eligible for retrieval, especially when explicitly cited.
        score = 2.8 * log1p(lexical[mention.source] / 2) + best
        if "提问" in mention.mode:
            score *= .5
        if "日期不同" in signals or "时段不同" in signals:
            score *= .65
        if score <= 0:
            continue
        old = candidates.get(mention.source)
        if not old or score > old.score:
            candidates[mention.source] = Link(mention, round(score, 6), signals)
    return sorted(candidates.values(), key=lambda x: -x.score)
