"""Evidence display adapter for cooperative reading.

A printed page, a published comparison, and ordinary prose have different
provenance. Only this adapter can turn a request into a source display.
There is no model-supplied content argument to a display operation.
"""
from dataclasses import dataclass
import re
from . import alignment, phone_pages
from .situation import OFFERS
from .discussion import HOSTED

READING_V2="reading-v2"
READING_VERSION="reading-v3"


class SourceDisplay(ValueError):
    """A speaker draft used a layout reserved for the document renderer."""


def wants_original(text):
    """Separate requests to see a source from discussion of the evidence."""
    head=phone_pages.QUOTED.sub("",text.partition(phone_pages.HEADER)[0]).strip()
    if (phone_pages.NEGATIVE.search(head) or phone_pages.PRIVATE.search(head)
            or re.search(r"别|不要|不用|不需|无需|不想|不能|只要|只说|只发|摘[录句]|概括|总结|分析|[一这哪]句|部分|为什么|真假|怎么判断",head)):
        return False
    return bool(re.search(r"(?:^|[，,。！？\s])(?:请|麻烦|能不能|可以)?(?:你|大家)?"
                         r"(?:我要|我想看|想看看|看一下|看看|贴出?|发(?:一下|给|来|出来|张|份)|给我|传来|晒晒|我需要|来份|有没有)"
                         r"(?:一下|一下子|你那边的?|你手上的?|这[个张页]|那[个张页]|对应的?|刚才的?)?\s*"
                         r"(?:原始(?:线索|证据|记录|聊天)|聊天原文|原页|整页|聊天记录原件|原文)"
                         r"(?=我看看|看看|吗|呢|吧|[。？！?，,、\s]|$)",head))


def accepts_page(action):
    """Never silently replace a refusal, excerpt or private offer with a full page."""
    line=action.get("text")
    return (isinstance(line,str) and bool(line.strip()) and not action.get("attach")
            and not action.get("show") and not phone_pages.PRIVATE.search(line)
            and not re.search(r"不|没|拒绝|保密|先别|无法|找不到|只有|仅|只发|不能|稍后",line))


def whole_request(text,seat="",*,reading=READING_VERSION):
    """A request for the entire cited record, with no new subject or scope.

    Match the whole instruction. Quoted examples, extra conditions, requests
    for a passage or a different conversation stay with the player model.
    """
    head,_,paste=text.partition(phone_pages.HEADER)
    if paste and (not re.search(r"例如|比如",head) or phone_pages.PRIVATE.search(paste)
                  or phone_pages.NEGATIVE.search(paste)):
        return False
    head=re.sub(r"\s+","",head)
    if seat:
        head=re.sub(r"^[@＠]?"+re.escape(seat)+r"[，,：:]","",head)
    if phone_pages.PRIVATE.search(head) or phone_pages.QUOTED.search(head):
        return False
    # The pasted example is a format sample only, never the source to release.
    if paste:
        head=re.split("例如|比如",head,maxsplit=1)[0].rstrip("，,。")
    head=re.sub(r"^(?:看不懂|好难看懂|没看懂|别概括|不要概括|不用解释|别总结)[，,。]","",head)
    # A second-person reader has been asked to inspect, not to publish.
    if reading==READING_V2:
        head=re.sub(r"^(?:请|麻烦|能不能|能否|可以|能)?你?(?:把|将)?","",head)
        head=re.sub(r"(?:我看看|给我看看|看看)?[啊呢吗么吧呀。！!？?]*$","",head)
    else:
        head=re.sub(r"^(?:请|麻烦|能不能|能否|可以|能)?","",head)
        if head.startswith(("你看","你想","你要","你能","你可以")):
            return False
        head=re.sub(r"^你?(?:把|将)?","",head)
        head=re.sub(r"(?:(?<!给)我看看|看看)?[啊呢吗么吧呀。！!？?]*$","",head)
    head=re.sub(r"(?:完整|全部|整段|直接|原样|逐字)[的地]?","",head)
    source=r"(?:原始(?:线索|证据|记录|聊天记录)|原文|原页|整页|(?:微信)?聊天记录(?:的?原[文件])?|聊天原文)"
    previous=r"(?:你?(?:刚才|刚刚|上面)(?:说的|提到的|发的)?|你那边的?)?"
    page=r"[那这]一?[段张页份]的?"
    document=previous+rf"(?:(?:{page})?{source}|[那这]一?页)"
    give=r"(?:给我)?(?:发|贴|复制|出示|分享|提供|传)(?:出来|过来|一下|给大家|给我|我|来)?"
    see=r"(?:我需要|我?想看看?|我想要|我要|只要|有没有|给我看看?|给我|看一下|看看)(?:一下)?"
    if reading!=READING_V2:
        give=r"(?:给我)?(?:转?发|贴|复制|出示|分享|提供|传)(?:出|出来|过来|一下|给大家|给我|我|来|到?群里)?|给我"
        see=rf"我(?:能|可以|能不能)看(?:看|一下)?|{see}"
    return bool(re.fullmatch(rf"(?:{give}|{see}){document}|{document}(?:{give})",head))


def _previous_page(view,packet,index,*,current=False):
    """A direct request about a previous single cited page in this room."""
    last=view.last
    if last.get("cite") or last["target"] not in ("",view.seat):
        return
    anchor=last["quote"]
    if not current and (not anchor or last["target"]!=view.seat):
        return
    if not anchor and not last["target"] and not re.search(r"刚才|刚刚|上面|[这那上]一?[页段张]",last["text"]):
        return
    if not anchor and len(view.channel)>=2:
        anchor=view.channel[-2]["id"]
    if not any(m["id"]==anchor and m["actor"]==view.seat and m["stage"]==view.stage
               and bool(m["peer"])==bool(view.peer) for m in packet["history"]):
        return
    plan=next((t["plan"] for t in view.records if t["id"]==anchor
               and t["stage"]==view.stage and t["peer"]==view.peer),{})
    keys=plan.get("using",[])
    if len(keys)!=1 or keys[0] not in packet.get("可附原文",{}):
        return
    key=keys[0]
    row=view.rows.get(key,{})
    if (row.get("owner")==view.seat and row["text"].startswith(phone_pages.HEADER)
            and len(row["text"])<=1100 and row["text"]==next((p["text"] for p in packet["materials"]
                if p["id"]==key),None)):
        result=phone_pages._plan(view,index,key,row["text"],"show_page")
        if current:
            result["responding_to"]=anchor
        return result


@dataclass(frozen=True)
class Exhibits:
    choices: dict
    immediate: dict | None = None
    published: dict | None = None
    requested: bool = False

    def attach_requested(self,action,packet):
        """Only the model's own unambiguous chat selection can supply a missing attachment."""
        if not self.requested or not accepts_page(action):
            return action
        ids=action.get("refs")
        if (isinstance(ids,list) and len(ids)==1 and isinstance(ids[0],str)
                and ids[0] in packet.get("可附原文",{}) and any(
                    p["id"]==ids[0] and p["text"].startswith(phone_pages.HEADER) for p in packet["materials"])):
            return dict(action,attach=ids)
        return action

    @property
    def instruction(self):
        if "show_page" in self.choices:
            return '\n如果玩家只想交换对应的整页原文，可返回 {"tool":"show_page"}，不自行生成原页。'
        return ""

    def select(self, action):
        if set(action)=={"tool"} and isinstance(action["tool"],str):
            return self.choices.get(action["tool"])

    def redisplay(self, action):
        # No release of previously private material on a failed generation.
        # Never take a summary, transcript or memory update from the draft.
        keys=action.get("refs",[])
        if (self.published and isinstance(keys,list) and all(isinstance(k,str) for k in keys)
                and set(keys)==set(self.published["using"])):
            return dict(self.published,presentation_origin="existing_display")


def prepare(view, player, packet, index, *, reading=None):
    """Recompute eligibility from this attempt's received text and channel."""
    if (index.get("interaction")!=HOSTED or view.locks or view.permissions or not view.last
            or view.last["actor"]!=player or player==view.seat):
        return Exhibits({})
    payload=dict(packet,reply=index["reply"])
    choices={}
    immediate=published=None
    text=view.last["text"]
    current=reading in (READING_V2,READING_VERSION)
    requested=whole_request(text,view.seat,reading=reading) if current else index.get("strategy") in OFFERS and wants_original(text)
    if current:
        if requested and phone_pages.HEADER not in text:
            immediate=_previous_page(view,packet,index,current=True)
    elif (requested
            and phone_pages.HEADER not in view.last["text"]
            and re.fullmatch(r"(?:[^，,。？?]{1,12}[，,。]\s*)?(?:我想看|想看看|有没有|能不能给我|给我|请发|发一下|请贴|我需要)"
                             r"(?:一下|那[个张页]|这[个张页])?(?:原始线索|原始证据|原文|原页|整页)(?:我看看|看看|吗|吧|呢|[。?？！! ])*",
                             view.last["text"].strip())):
        immediate=_previous_page(view,packet,index)
    page=phone_pages.read_page(view,payload,index,bind=True)
    if page:
        choices["show_page"]=page
        line=view.last["text"]
        if line.startswith(phone_pages.INVITE+"\n") or phone_pages.PICK.fullmatch(line):
            immediate=page
    if payload.get("align_shared"):
        display=alignment.execute(view,payload,index)
        choices["align_shared"]=display
        if (packet.get("preview") and alignment.task(view.last["text"])=="align"
                and packet["preview"]["text"]==display["content"]):
            published=display
    return Exhibits(choices,immediate,published,requested)
