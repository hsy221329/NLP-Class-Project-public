"""Look for a concrete reason to speak after another player.

Only the words already spoken on the floor and a candidate's own previous
experience count here. Never disclose to other speakers who had a match.
"""
import re

from .discussion import QUOTED, spoken
from ..retrieval import tokens

CHECK = r"(?:核对|对一下|对一对|对对|翻翻|翻一下|看看|查查|查一下|问问|想问|想确认|求证)"
ISSUE = re.compile(r"矛盾|对不上|说不通|冲突|不可能同时|不能同时|不能按|怎么可能|时间.{0,6}不[对合]|不是同一|不能直接等同|才(?:加|成为好友)")
CHALLENGE = re.compile(r"有嫌疑|说谎|撒谎|骗[了人]|偷|拿走|抢|吃[了掉到过]|带走|指认|推给|栽赃|甩锅|冤枉|在我家|赖[你他她]|最该解释")


def direct_check(line,people):
    """An expressed wish to verify a particular reader's own page."""
    targets=[]
    for name in people:
        who=re.escape(name)
        if (re.search(CHECK+r"\s*"+who+r"(?:那[条段页份边里]|手[机里上]|的(?:记录|原文|那|手机)|有没有|能不能)",line)
                or re.search(r"你们?\s*"+who+r"那边(?:要是|如果|能不能|有没有)(?:也|还)?(?:有|看|查|找|提)",line)):
            targets.append(name)
    if len(targets)==1 and not re.search(r"不用|不必|别问|不要|无需|没必要|(?:不|别).{0,3}"+CHECK,line):
        return targets[0]


def dates(text):
    return {int(v) for v in re.findall(r"(?<!\d)(1[012]|0?[1-9])(?:月|[.．/](?=\d))",text)}


_MONTHS="一 二 三 四 五 六 七 八 九 十 十一 十二".split()
_MONTH_NUMBERS={s:str(i) for i,s in enumerate(_MONTHS,1)}


def months(text):
    normalized=re.sub(r"(十二|十一|[一二三四五六七八九十])(?=月)",lambda m:_MONTH_NUMBERS[m[0]],text)
    return dates(normalized)


def inventory_query(text):
    line=QUOTED.sub("",spoken(text))
    return (re.search(r"人名|姓名|名字|昵称|称呼|外号|网名|绰号",line)
            and re.search(r"新|还有|其他|别的|没[有说提]|都有|漏掉|找找|列[出举]",line))


def new_address(text,known):
    """An ordinary form of address in prose is a lead, never an identification."""
    for m in re.finditer(r"(?:(?<![\u4e00-\u9fff])|叫|找|问|说起|提到)([\u4e00-\u9fff]{1,3}?)"
                         r"(哥|姐|叔|姨|爷|总|老师|师傅|同学|先生|女士|小姐|医生|师兄|师姐)(?!们)",text):
        if (m[1]+m[2] not in known and m[1][-1] not in "他她你我那这的个一老大哥姐帅美"
                and not re.search(r"谢谢|请问|哪位|麻烦",m[1])):
            return True
    return False


def known_addresses(roles,channel):
    return " ".join([*roles,*roles.values(),*(m["text"] for m in channel)])


def unused_address(view):
    """Only a boolean bid leaves this candidate's projection."""
    if not inventory_query(view.last["text"]):
        return False
    known=known_addresses(view.roles,view.channel)
    return any(p["owner"]==view.seat and p["kind"]=="memory" and new_address(p["text"],known)
               for p in view.material)


def volunteer(views,human,phone):
    last=views[0].last
    if not last or last["target"] or last["actor"]==human:
        return
    line=QUOTED.sub("",spoken(last["text"]))
    people=set(views[0].roles)-{last["actor"]}
    if phone and (asked:=direct_check(line,people)):
        return asked,"请求核对"
    if not line or len(line)>420 or re.search(r"[？?]|请你|你(?:说说|怎么|解释一下)",line):
        return
    # Only one unsolicited extension from the end of an exchange.
    history=[m for m in views[0].channel if m["stage"]==last["stage"]]
    if len(history)>1 and history[-2]["actor"]!=human:
        return
    if not phone:
        # Self-defence is justified by the public allegation itself. No
        # private objective or permission signal is sent to the chair.
        for clause in re.split(r"[，,。！？；\n]",line):
            hit=[name for name in people if name in clause]
            if (len(hit)==1 and CHALLENGE.search(clause) and "要是" not in clause
                    and not re.search(r"没(?:有)?(?:说|看|见|目睹|偷|拿|吃)|不是说|并非|不该怀疑|不能说|"
                                      r"(?:已经|也|早就)?(?:承认|认了)|没有证据|不能证明|没法证明",clause)):
                return hit[0],"回应质疑"
        return
    if not ISSUE.search(line):
        return
    # A dated contradiction is worth a second voice only when that reader
    # has an independent, not yet cited record with a matching name/date.
    window=" ".join(m["text"] for m in history[-2:])
    months=dates(window)
    if len(months)<2:
        return
    bids=[]
    for view in views:
        if view.seat==last["actor"]:
            continue
        used={k for t in view.records if not t["peer"] and t["stage"]==view.stage for k in t["plan"]["using"]}
        matches=[]
        for p in view.material:
            if (p["owner"]!=view.seat or p["id"] in used or p["kind"]!="memory"
                    or not p["text"].startswith(("〔聊天〕","〔朋友圈"))):
                continue
            # Only literal public labels or matching calendar references.
            common=dates(p["text"])&months
            if not common:
                continue
            names=sum(1 for n,tag in view.roles.items() if n!=view.seat
                      and (n in window or tag in window) and (tag in p["text"] or n in p["text"]))
            if names:
                matches.append((view.seat in window,names,len(common)))
        if matches:
            bids.append((max(matches),view.seat))
    if bids:
        return max(bids,key=lambda r:r[0])[1],"补充核对"


def revisit(lines,*,calendar=False):
    """Return a reading pointer, never infer whether an issue has been solved."""
    if len(lines)<5:
        return []
    now=lines[-1]["text"]
    if re.search(r"只要|只问|原始|原文|逐字|照抄",now):
        return []
    if calendar and not re.search(r"假[设如]|如果|要是|推理|盘一下|会不会|解释|矛盾|到底|总结|忘[了记]|说[不得]通|可能|[?？].+[?？]",now):
        return []
    read=months if calendar else dates
    for m in reversed(lines[:-3]):
        if ISSUE.search(spoken(m["text"])) and len(read(m["text"]))>=2:
            if calendar:
                return [m["id"]]
            overlap=set(tokens(now)) & set(tokens(m["text"]))
            if any(len(k)>1 for k in overlap) or re.search(r"假设|推理|盘一下|会不会|解释|矛盾|到底|总结|忘记",now):
                return [m["id"]]
    return []


def cue(phone,packet,*,crosscheck=False):
    """Surface a conversational opportunity, leaving the conclusion to the seat."""
    words=packet.get("本轮来话",{}).get("原话","")
    if phone:
        from .exhibits import wants_original
        if wants_original(words):
            return " 对方想看原件。用 attach 贴出能回答问题的原页，配一句话就好，别用概括代替。"
        if crosscheck and packet.get("本轮行动")=="补充核对":
            return " 你也翻到和争议有关的记录了吗？可以接着刚才的分歧补一个新细节，说说它支持或动摇了哪种猜法。"
        text=" 碰上会改变结论的冲突，先说它为什么要紧。哪种解释能区分开，可以主动找能核实的同桌。"
        if "先前提到的疑点" in packet.get("讨论回看",{}):
            if crosscheck:
                return " 可以沿着新猜法推下去，试试能否同时解释回看那句的分歧。两边都可能认错时，换一边想一想会怎样？聊最有用的一点。"
            text+=" 看现在的猜法能不能同时解释先前的疑点。两个前提都可疑时，也试试反过来换掉另一个。"
        return text
    return " 别人把你牵进来，可以顺着他承认的细节反问或反驳。像朋友聊天，不必起小标题或押一句总结。"
