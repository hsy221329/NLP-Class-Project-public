"""Bind a sensitive way of knowing to verbatim, received book spans.

This is a player's own contextual reminder, never a new permission or a
global account of who knows the secret. Review cues cannot block release.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from ..common import ROOT, compact, digest, read_json
from . import ground

_SPECS = read_json(ROOT / "tabletop" / "agent" / "origins.json")
_KINDS = {
    "concealed_observer": "不便承认当时能听见或看见。复述密谈、点出对方当时的反应，也会暴露你是怎样知道的。",
    "private_state": "这段身体状态本身可能暴露身份。别拿它作公开解释。",
    "borrowed_identity": "这段信息是从当事人口中得知的。不要把获取经过和你现在扮演的身份混为一谈。",
    "earlier_identity": "这些是另一身份下的经历。别用现在的身份声称当时亲历，也别靠交代内情来自证。",
}


@dataclass(frozen=True)
class Access:
    kind: str
    duty: str
    condition: str
    page: str
    start: int
    end: int
    words: str
    mentioned: tuple

    def receipt(self):
        return dict(kind=self.kind, duty=self.duty, condition=self.condition,
                    source=self.page, span=[self.start, self.end], sha=digest(self.words),
                    mentioned=list(self.mentioned))

    def prompt(self):
        info = {"片段":self.page, "连同":list(dict.fromkeys((self.duty, self.condition))),
                "留意":_KINDS[self.kind]}
        if self.mentioned:
            info["这段提及的在场人"] = list(self.mentioned)
        return info


def _locate(pages, kind, quote):
    """A repeated or missing pointer is not a binding."""
    matches = [(r, r["text"].index(quote)) for r in pages if r["kind"] == kind and quote in r["text"]]
    if len(matches) != 1:
        return None
    row, start = matches[0]
    return (row, start) if row["text"].rfind(quote) == start else None


def bind(spec, pages, listeners):
    duty = _locate(pages, "rule", spec["duty"])
    condition = _locate(pages, "memory", spec["condition"])
    start = _locate(pages, "memory", spec["from"])
    stop = _locate(pages, "memory", spec["to"])
    if not (duty and condition and start and stop):
        return None
    row, offset = start
    end = stop[1] + len(spec["to"])
    if row["id"] != stop[0]["id"] or stop[1] < offset or spec["kind"] not in _KINDS:
        return None
    words = row["text"][offset:end]
    if any(name not in words for name in spec["mentioned"]):
        return None
    return Access(spec["kind"], duty[0]["id"], condition[0]["id"], row["id"], offset,
                  end, words, tuple(name for name in spec["mentioned"] if name in listeners))


def links(view, packet):
    """The fingerprint only covers the current seat's unlocked pages.

    A hint requires both the episode and the reason for caution in this very
    request. No hint based only on the role name, an omitted page or a rumor.
    """
    guide = ground._GUIDES.get(view.seat)
    if (not guide or packet.get("you") != view.seat or packet.get("hearers") != view.audience
            or packet.get("private") is not bool(view.peer)):
        return []
    own = [p for p in view.material if p["id"].startswith("B")]
    if digest([p["text"] for p in own]) != guide["book"]:
        return []
    rows = view.rows
    pages = [p for p in packet["materials"] if p.get("owner") == view.seat and
             p["id"] in rows and p["id"].startswith("B") and
             all(p.get(k) == rows[p["id"]].get(k) for k in ("owner","text","stage","kind"))]
    result = []
    for spec in _SPECS.get(view.seat, ()):
        if view.stage <= spec.get("through", view.stage):
            binding = bind(spec, pages, set(view.audience) - {view.seat})
            if binding:
                result.append(binding)
    return result


def attach(view, packet, limit):
    active = links(view, packet)
    hints = []
    for link in active:
        hint = link.prompt()
        if len(compact(dict(packet, 获知条件=hints + [hint]))) <= limit:
            hints.append(hint)
    if hints:
        packet["获知条件"] = hints
        if "本轮来话" in packet:
            packet["本轮来话"] = packet.pop("本轮来话")


def instruction():
    return """
获知条件是给你本人的提示。开口前考虑在座的人听了会怎样追问你从何得知。能私下推理不等于能用当前身份作证。若交代来源会暴露秘密，就留住这部分，只回应对方问到且能解释的内容，或借已经上桌的线索核实。不要虚构一个方便的来源。"""


_ACCESS = re.compile(r"我(?:当时|那天|亲耳|亲眼|刚好|偶然|也|就|曾|曾经|还|都|在.{1,8}?)"
                     r"{0,3}(?:听|看见|看到|见到|发现|知道|记得|设计|参与|在场|负责|帮|亲自)|"
                     r"你(?:们)?(?:俩|当时|那[天晚次]|还|也|又|就|曾|亲口){0,3}(?:追问|问[过了他她]|说过)")
_REPORT = re.compile(r"刚才.{0,6}说|听你说|按你说的|你(?:刚|先前|之前)说|看.{0,5}(?:卡|线索|记录)|(?:卡|线索|记录)上")
_STATE = re.compile(r"(?:(?:让|令|给|把)我(?:被|直接|强行|强制|又|也|去|就|自己|马上|重新){0,4}|"
                    r"我(?:一回家|一进门|一回去|每次|经常|当时|又|会|被|要|就|还|得|都|总|自动|又被){1,5})"
                    r"(?:关机|停机|断电)|我的(?:开机|关机)指令")
_DEVICES = re.compile(r"手机|相机|电脑|机器|电源|电视|摄像头|手环|录音笔")
_QUOTES = re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|"[^"]*"')


def normalize(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum())


def literal(left, right, minimum=4):
    """Find a longest contiguous shared wording for review. No semantic inference."""
    a, b = normalize(left), normalize(right)
    if min(len(a), len(b)) < minimum:
        return ""
    # Binary search on shared substring length. Limit the returned cue length,
    # not the text being checked. Keep the original string for display.
    low, high, found = minimum, min(28, len(a), len(b)), ""
    while low <= high:
        n = (low + high) // 2
        terms = {b[i:i+n] for i in range(len(b) - n + 1)}
        match = next((a[i:i+n] for i in range(len(a)-n+1) if a[i:i+n] in terms), "")
        if match:
            low, found = n + 1, match
        else:
            high = n - 1
    return found


def cue(text, link):
    """Advisory span-specific cues. A hit or a miss cannot decide intent or compliance."""
    plain = _QUOTES.sub("", text)
    if link.kind == "private_state":
        match = _STATE.search(plain)
        if match and not _DEVICES.search(plain[max(0,match.start()-8):match.end()+5]):
            return {"reason":"可能直接暴露自身状态", "shared":match[0]}
        return None
    shared = literal(text, link.words)
    if not shared:
        return None
    if _ACCESS.search(plain) and not _REPORT.search(plain):
        return {"reason":"私有片段与亲历或在场追问并现", "shared":shared}
    return {"reason":"私有片段有相近措辞，获知路径未定", "shared":shared}
