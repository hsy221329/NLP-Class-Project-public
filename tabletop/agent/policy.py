"""One auditable decision. Text may mislead, but the private commitment must declare it."""
from __future__ import annotations

import re

from ..common import Invalid, compact
from ..perform import check_plan, field
from .context import build
from .clarify import choices
from .issues import shortlist, validate_change
from . import CURRENT, NATIVE, OPTIONAL, PILOT, TRIAL, VERSION, alignment
from .sharing import advice, check_sources, impasse, review_cards
from .rules import priorities, scoped
from .records import (shared_clues, thread_index, check_speech, chat_sides, check_record_events,
                      reading_aid, public_name_check, exchange_pages, introductions)
from .discussion import (DISCUSSIONS, DIRECT_REPLIES, FOCUSED, GROUNDED, HOSTED, HOSTED_MODES, STAGED, QUOTED, portrait_request,
                         portrait_focus, check_reply, focus, prior_evidence, relevant_pages,
                         resolve, separate_citations, spoken_aside)

LIMIT = 26_000
MOVES = ("回应", "补充", "对照", "追问", "改口", "推断")


def config(case, seat, version=VERSION, *, interaction=""):
    role = case["roles"][seat]
    engine = version
    sourced = version in (CURRENT,NATIVE)
    if sourced:
        version = VERSION  # share the same decision schema and permission checks
    result = dict({k: role[k] for k in ("objectives", "permissions", "boundaries") if k in role},
                  version=version)
    if interaction:
        if interaction not in ("records-v1",*DISCUSSIONS) or version!=VERSION:
            raise Invalid("未知讨论方式或不支持的决策版本。")
        if sourced and (interaction not in DIRECT_REPLIES or role.get("locks") or role.get("permissions")
                        or role.get("objectives") or any(p["kind"]=="rule" for p in role["book"])):
            raise Invalid("合作读档不适用于带有角色任务或保密约束的席位。")
        result["interaction"]=HOSTED if engine==NATIVE else interaction
    if case.get("response"):
        result["full_reading"]=True
    if sourced:
        result["engine"]=engine
    return result


def assemble(view, settings, *, lookup=None, feedback="", extra=None, recovery=False, ballot_query=""):
    if settings.get("engine")==NATIVE:
        if not extra:
            from .dialogue import assemble as conversation
            return conversation(view, settings, lookup=lookup, feedback=feedback)
        # Ballots retain their own evidence protocol.
        settings=dict(settings,engine=CURRENT)
    shown = shortlist(view)
    version = settings.get("version", VERSION)
    priority = ()
    if version != PILOT:
        priority = priorities(settings, view)
        prior = {t["id"]:t["plan"] for t in view.records}
        for item in shown:
            p = prior[item["latest"]]
            item["prior_action"] = {k:p.get(k, "") for k in ("goal","declaration","against","next")}
    interaction = settings.get("interaction")
    sourced = settings.get("engine") == CURRENT
    signal = impasse(view) if sourced and not interaction and not extra else ""
    candidates = review_cards(view,signal)
    priority = (*priority,*candidates)
    reply = resolve(view,interaction) if interaction in DISCUSSIONS else None
    work=interaction==HOSTED and sourced and reply.kind=="委托"
    pair=(alignment.context(view,reply.target) if interaction==HOSTED and sourced and not extra
          and not recovery and reply.kind in ("委托","问答","澄清","接话") else None)
    pair_only=bool(work and alignment.task(view.last["text"])=="align")
    profile=public_name_check(view,reply) if interaction in FOCUSED else None
    exchange=()
    if (interaction in STAGED and sourced and not extra and not profile and not lookup
            and not portrait_request(view,view.rows.get(reply.request,{}).get("text",""),reply.target)):
        exchange=exchange_pages(view,reply)
    if profile or exchange or recovery or work:
        shown=[]
    if reply:
        grounds = prior_evidence(view,reply) if interaction in DIRECT_REPLIES else ()
        if interaction in HOSTED_MODES:
            priority=(*priority,*(p["id"] for p in view.material if "recap_of" in p
                                  and view.last and p["title"] in view.last["text"]))
        priority = (*priority, *grounds, *(k for _,k in relevant_pages(view,reply)[:4]))
    # Include overlays and any format feedback in the measured payload.
    if ballot_query and settings.get("full_reading"):
        priority=(*priority,*(r["id"] for r in view.material))
    allowance = LIMIT
    for _ in range(4):
        packet, index = build(view, shown, lookup=lookup, limit=allowance, priority=priority,reply=reply,
                           profile=profile,exchange=exchange,shared_pair=pair or (),pair_only=pair_only,
                           ballot_query=ballot_query)
        index["policy"] = version
        if interaction in ("records-v1", *DISCUSSIONS):
            index["interaction"]=packet["interaction"]=settings["interaction"]
            shared=shared_clues(view)
            index["offers"]=packet["opportunities"]=[
                o for o in packet["opportunities"] if not shared.intersection(o["ids"])]
            if reply:
                packet["chat_sides"]=chat_sides(packet)
            else:
                packet["threads"]=thread_index(packet)
        packet.update(scoped(settings, view, packet))
        # The legacy diagnostic reader also consumes permission. Never expose a
        # locally vetoed grant as applicable to this utterance in either tool.
        packet["permission"] = {k: packet["permission"][k] for k in packet["allowed"]}
        if version in (OPTIONAL, VERSION):
            last = next((r for r in reversed(view.records) if r["peer"] == view.peer), None)
            if last and not any(i["latest"] == last["id"] for i in shown):
                action = last["plan"]
                packet["prior_action"] = {k:action.get(k, "") for k in ("goal", "declaration", "next")}
        if view.peer:
            packet["next_areas"] = []
        if reply:
            focus(packet,index,reply,view)
            packet["reading_aid"]={} if work else reading_aid(packet,view,reply)
            if pair:
                packet["align_shared"]=index["align_shared"]=pair
            if interaction in HOSTED_MODES:
                asked=view.rows.get(reply.request,{}).get("text","")
                if profile:
                    packet["reading_aid"]={"profile":profile}
                    packet.pop("prior_action",None)
                elif interaction in FOCUSED and not work:
                    if reply.kind in ("问答","判断","接话") and portrait_request(view,asked,reply.target):
                        portrait=portrait_focus(view,reply,asked,packet["chat_sides"])
                        packet["reading_aid"]["portrait"]=portrait
                        # Lists of later confirmed events aren't useful for a
                        # character sketch and invite unrelated recitation.
                        packet["reading_aid"].pop("explicit_notes",None)
                elif (reply.kind in ("接话","问答") and
                        re.search(r"印象|性格|像什么人|什么样的人|干什么的|做什么的|猜他|猜她|职业|爱好",asked or view.task)
                        and not re.search(r"复盘|分别|每个|各自|逐个|原话|原文|几个人|全都",asked)):
                    packet["reading_aid"]["portrait"]=True
                recap_rows=[dict(page=p["id"],person=p["title"]) for p in packet["materials"]
                            if "recap_of" in view.rows[p["id"]]]
                if recap_rows:
                    packet["reading_aid"]["recaps"]=recap_rows
            if grounds:
                packet["reply"]["prior_sources"] = [k for k in grounds if k in index["received"]]
        if feedback:
            packet["format_feedback"] = "上次未发布。请重新提交完整 JSON。" + feedback
        if extra:
            packet.update(extra)
        if sourced and not extra:
            index["engine"] = CURRENT
            packet["sharing"] = index["sharing"] = advice(packet,bool(reply),signal,candidates)
            if interaction in STAGED and (exchange or recovery):
                # Only a projected source can be picked. A peer's assertion
                # cannot stand in for an original document.
                pages=[p["id"] for p in packet["materials"]
                       if (p["id"] in exchange if exchange else p["kind"] in ("public","memory","statement","clue"))
                       and not p.get("partial") and p["id"] not in packet["sharing"]["also_shared"]]
                packet["single_source"]=index["single_source"]=dict(
                    mode="exchange" if exchange else "recovery",pages=pages)
                if exchange and any(exchange.values()):
                    packet["single_source"]["greetings"]={k:exchange[k] for k in pages}
                if recovery and interaction in GROUNDED:
                    # A speaker may clarify their own preceding statement. It
                    # is evidence about what they said, never an original page.
                    own = next((m for m in packet["history"] if m["id"] == reply.anchor
                                and m["actor"] == view.seat and m["peer"] == view.peer), None)
                    if own:
                        packet["single_source"]["own_line"] = own["id"]
                        packet["single_source"]["choices"] = choices(packet,own)
                packet["reading_aid"]={}
                packet["opportunities"]=index["offers"]=[]
                packet.pop("prior_action",None)
            elif (interaction in GROUNDED and not view.locks and not view.permissions and view.last
                  and view.last["actor"] != view.seat and reply.kind in ("问答","求证","澄清","判断","委托")
                  and not profile and not packet["reading_aid"].get("portrait")):
                packet["answer_mode"] = index["answer_mode"] = "direct"
            if interaction in GROUNDED and ("answer_mode" in index or recovery) and not work:
                packet["reading_aid"]["introductions"] = introductions(packet)
            if work:
                # Keep the actual assignment and sources. A goal from the
                # previous round and a one-sided reading aid can contradict it.
                for k in ("background","task","voice","beliefs","recent_moves","continuity",
                          "issues","prior_action","ease_off","opportunities"):
                    packet.pop(k,None)
                packet["reading_aid"]={}
                packet["assignment"]=view.last["text"]
                if pair_only:
                    packet["execution"]="align_shared" if pair else "missing_pair"
        chars = len(compact(packet))
        if chars <= LIMIT:
            index["budget"].update(chars=chars, limit=LIMIT)
            return packet, index, shown
        # Whole turns leave unused space. Count the actual base size so a
        # small overflow in the added reply metadata cannot select the same
        # oversized packet four times in succession.
        if reply or sourced:
            allowance = min(allowance, index["budget"]["chars"])
        allowance -= chars - LIMIT + 32
    raise Invalid("角色配置超过本轮预算，请缩减必需材料。")


def direct_action(packet, action):
    """One explicit source per statement. Derive the basis from those same choices."""
    if packet.get("answer_mode") != "direct" or set(action) != {"goal","view","parts"}:
        raise ValueError("直接回答只交 goal、view、parts 三项。")
    parts = action["parts"]
    if not isinstance(parts, list) or not 1 <= len(parts) <= 3:
        raise ValueError("parts 写一至三项。能一句答完就用一项。")
    basis, units = [], []
    for part in parts:
        if not isinstance(part, dict) or set(part) != {"source","text"}:
            raise ValueError("parts 每项写一个 source 和一句 text。")
        source = field(part,"source",16)
        if source not in basis:
            basis.append(source)
        units.append(dict(text=field(part,"text",100),refs=[source]))
    return dict(goal=action["goal"],view=action["view"],based=basis,units=units,
                move="回应",to="",disclosure="据实",against="",question="",focus="",change="",next="",seek="")


def single_source_action(packet, action):
    """Expand one explicit, checked evidence choice into the normal plan.

    Never salvage a rejected unit or silently truncate a list of references.
    The fragment is an audit anchor, not a claim of semantic entailment.
    """
    greetings=packet["single_source"].get("greetings")
    if greetings:
        if set(action)!={"source","excerpt","view","goal"}:
            raise ValueError("只交 source、excerpt、view、goal，由读卡工具按消息方向读出摘句。")
    elif set(action) != {"source","excerpt","text","view","goal"}:
        raise ValueError("只交 source、excerpt、text、view、goal 五项，不要写编号列表。")
    key=field(action,"source",16)
    if key not in packet["single_source"]["pages"]:
        raise ValueError("source 只能选 single_source.pages 里的一个编号。")
    row=next(p for p in packet["materials"] if p["id"]==key)
    fragment=field(action,"excerpt",48)
    if (len(re.sub(r"[\W_]+","",fragment))<3 or "原图涂黑" in fragment
            or not any(fragment in line for line in row["text"].splitlines())):
        raise ValueError("excerpt 要从所选页一行可读的原话里逐字摘出，至少三个字，不含遮挡。")
    if greetings:
        # The model chooses the useful words. The displayed direction and
        # quotation come from the received record, never a guessed paraphrase.
        g=greetings[key]
        if not g["body"].endswith(fragment) or not re.fullmatch(r"[\w·]{3,14}",fragment):
            raise ValueError("只摘打招呼正文末尾连续的角色称呼，3 到 14 字，不带标点。")
        text=f'{g["date"]}{g["sender"]}给「{g["recipient"]}」发的好友申请，最后写着“{fragment}”。'
    else:
        text=field(action,"text",78)
    outside=QUOTED.sub("",text)
    if re.search(r"你(?!(?:们)?(?:那边|手里|那部手机|刚说|说的|刚才))",outside):
        raise ValueError("别把桌友当机主。用姓名交代谁发给谁，直接讲自己手里那条记录。")
    if packet["single_source"]["mode"]=="exchange" and re.search(r"公开(?:资料|线索)|公共线索",outside):
        raise ValueError("只讲这部手机里的新发现，不替公开材料下结论。")
    if not any(fragment[i:i+3] in text and len(re.sub(r"[\W_]+","",fragment[i:i+3]))==3
               for i in range(len(fragment)-2)):
        raise ValueError("台词里要保留 excerpt 中最有用的连续三个字，不要只报自己的结论。")
    return dict(goal=action["goal"],view=action["view"],based=[key],units=[dict(text=text,refs=[key])],
                move="回应",to="",disclosure="据实",against="",question="",focus="",change="",next="",seek="")


def exact_greeting(packet):
    """One unambiguous, delimiter-bounded ending, independent of model drafts."""
    one=packet.get("single_source",{})
    options=one.get("greetings",{})
    if one.get("mode")!="exchange" or len(options)!=1:
        return None
    key,g=next(iter(options.items()))
    match=re.search(r"(?<![\w·])[\w·]{3,14}$",g["body"])
    if not match or not g["date"]:
        return None
    return dict(source=key,excerpt=match[0],goal="读出一条新收到的打招呼记录",
                view="只记录原话和收发方向，其他判断待核对。")


def _repeated_tail(view, plan):
    # A long, repeated *aside* can pass the full-message duplicate check.
    # Keep direct answers, corrections and deliberate quoted repetitions.
    if len(plan["units"]) <= 1 or plan["move"] == "改口" or plan["license"]:
        return False
    def pairs(text):
        line = re.sub(r"[\W_]+", "", text)
        return set(zip(line, line[1:]))
    tail = pairs(plan["units"][-1]["text"])
    if len(tail) < 16 or (view.last and len(tail & pairs(view.last["text"])) >= len(tail)*.5):
        return False
    own = [m for m in view.channel if m["actor"] == view.seat and m["stage"] == view.stage]
    return any(len(tail & pairs(m["text"])) >= len(tail)*.82 for m in own[-2:])


def _reflection(plan, shown, view):
    if plan["focus"]:
        prior = next((i for i in shown if i["id"] == plan["focus"]), None)
        if not prior:
            raise ValueError("请只关联本轮 issues 提供的问题。")
        if plan["question"] and plan["question"] != prior["question"]:
            raise ValueError("跟进同一疑点时 question 请留空，换了问题必须新建。")
        plan["question"] = prior["question"]
        if plan.get("topic") == "案情":
            plan["topic"] = prior["topic"]
        if (plan["change"] in ("修正","解决") or
                prior["status"] in ("解决","搁置") and plan["change"]=="跟进"):
            if not set(plan["based"]).difference(prior["already_based"]):
                raise ValueError("此问题需要从未用过的新依据，不能轮换历史编号。")
    if plan["disclosure"] == "保留" and re.search(
            r"我(?:真|真的|是|确实|也|绝对|当时|可|一直|根本|压根){0,4}(?:从没|从未|从来没|没(?:有)?[^，。！？]{1,7}过)",
            plan["content"]):
        raise ValueError("明确否认经历不能仅声明保留。核对原文，确实没做过可据实回答，否则须有许可或略过此事。")
    if _repeated_tail(view, plan):
        raise ValueError("最后一句刚刚说过，请删掉重复的尾句，接住对方新问的那一点。")


def _remember(plan, shown):
    """Use an explicit link first. An observable question survives a blank note."""
    change = plan["change"]
    if plan["focus"]:
        plan["change"] = change or "跟进"
        plan["memory_origin"] = "关联旧题"
        return
    if change not in ("", "不立项", "新建"):
        raise ValueError("更新问题时要填已有 focus，另开问题只需写 question。")
    title, source = plan["question"], "主动记录"
    if not title and plan["next"]:
        title, source = plan["next"], "下一步"
    if not title:
        unquoted = re.sub(r'“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"|『[^』]*』', "", plan["content"])
        question = re.search(r"[^。！？!?]*[?？]", unquoted)
        if question:
            title, source = question[0], "已提问"
    if not title:
        plan.update(change="不立项", memory_origin="本轮接话")
        return
    title = " ".join(title.split())[-60:]
    same = next((i for i in shown if i["question"] == title), None)
    plan.update(question=title, change="跟进" if same else "新建", memory_origin=source)
    if same:
        plan["focus"] = same["id"]


def _link_permission(raw, choice, source):
    """Resolve a declared grant to its actual rule page. Never create counterevidence."""
    units = raw.get("units")
    if not isinstance(units, list):
        return raw, []
    mapped, links = [], []
    for n, unit in enumerate(units):
        ids = unit.get("refs") if isinstance(unit, dict) else None
        if (isinstance(ids, list) and 1 <= len(ids) <= 4 and all(isinstance(k, str) for k in ids)
                and len(set(ids)) == len(ids) and choice in ids):
            unit = dict(unit, refs=list(dict.fromkeys(source if k == choice else k for k in ids)))
            links.append(dict(unit=n+1, license=choice, source=source))
        mapped.append(unit)
    return dict(raw, units=mapped), links


def check_hosted_reply(view, packet, plan, final_attempt):
    """Protect exact read-backs without forcing all conversation into quotation."""
    line=QUOTED.sub("",plan["content"])
    profile=packet["reading_aid"].get("profile")
    if profile:
        key=profile["page"]
        if (len(plan["units"])!=1 or plan["using"]!=[key] or plan["based"]!=[key]
                or not any(profile[k] in plan["content"] for k in ("person","nickname"))
                or re.search(r"不是|不叫|不同人|说不准|不确定|看不出|聊天|私聊|[？?]",line)):
            raise ValueError(f"只核对名字。一个 unit，refs 和 based 都只填 {key}，直接回答公开资料上的网名。")
        return
    if packet.get("interaction") in FOCUSED and packet["reading_aid"].get("portrait") and not final_attempt:
        portrait=packet["reading_aid"]["portrait"]
        if portrait["handoff"] and re.match(r"^(?:我觉得|我看|我猜)?[他她]",line):
            raise ValueError("轮到你换一位机主介绍了。开头说出机主名，避免让人以为还在说上一位。")
        if re.search(r"倒像|才是|反倒|反而|正好相反",line):
            raise ValueError("不拿两个人做无依据的反向比较。只说一个人的一个动作能说明什么，不足以判断的就别猜。")
        if (all(view.rows[k].get("kind")=="public" or k in packet.get("sharing",{}).get("also_shared",{})
                for k in plan["using"]) and packet["reading_aid"]["portrait"]["related_chats"]
                and not re.search(r"头像|签名|公开资料|网名|只看",view.rows.get(packet["reply"]["request"],{}).get("text",""))):
            raise ValueError("别只念全桌都有的资料。挑一个聊天里的具体举动，说你觉得这个人怎么样。")
        if re.search(r"第一句|一上来|半天|一直|总是|经常|向来",line):
            raise ValueError("聊天只有部分可见，删去猜测的先后顺序、频率和时长。就说眼前这一件事。")
    if not final_attempt and packet["reading_aid"].get("portrait") and (
            len(plan["units"])>1 or len(plan["content"])>46):
        raise ValueError("只保留一条线索和由此猜到的印象，写一个 unit，最多 40 字，其他发现留给同桌补充。")
    if not final_attempt and re.search(r"挺(直|认真|有意思|主动)|还真|真(当|拿|去|跟|在|说|问|来|会|有|给)|确实|公线",line):
        if packet.get("answer_mode")=="direct":
            raise ValueError("简短回答追问，去掉多余的强调语气。引用公共线索时请用全称。")
        raise ValueError("别用空泛评价和缩写。说一个能看出性格的具体细节。公共线索请用全称。")
    query=view.rows.get(packet["reply"]["request"],{}).get("text","")
    if "复盘" not in query or not re.search(r"原话|原文|念一|读一|照读",query):
        return
    matching=[r for r in packet["reading_aid"].get("recaps",[]) if r["person"] in query]
    if len(matching)!=1:
        return
    key=matching[0]["page"]
    plain=lambda s:re.sub(r"[\W_]+","",s)
    quote=plain(view.rows[key]["text"])
    if not quote:
        return
    length=min(len(quote),10)
    if not any(key in u["refs"] and any(quote[i:i+length] in plain(u["text"])
               for i in range(len(quote)-length+1)) for u in plan["units"]):
        raise ValueError("同桌要听这位机主的复盘原文。请引用 "+key+"，照读其中一句，不要改述或换成别人的原文。")


def validate(view, packet, index, shown, raw, *, final_attempt=False):
    if packet.get("execution") in ("align_shared","missing_pair"):
        raise ValueError("拼接只接受两条实收记录的逐行对照结果。")
    if packet.get("interaction")==HOSTED and isinstance(raw.get("units"),list):
        speakers="|".join(map(re.escape,view.roles))
        if any(re.search(rf"(?m)^\s*〔(?:左|右|{speakers})〕",str(u.get("text","")))
               for u in raw["units"] if isinstance(u,dict)):
            raise ValueError("聊天转写只能由原页或拼接工具出示，不能自拟消息。")
    move = field(raw, "move", 8)
    # The reply task and the speech-act label have different vocabularies.
    # A requested recap is a response. Keep the original label in its receipt.
    recap = (index.get("interaction") in DIRECT_REPLIES and index["reply"]["kind"]=="汇总" and move=="汇总")
    if recap:
        move = "回应"
    if move not in MOVES:
        raise ValueError("move 只填" + "、".join(MOVES) + "。是否披露另填 disclosure。")
    choice = field(raw, "disclosure", 8)
    if choice not in ("据实", "保留", *packet["allowed"]):
        raise ValueError("disclosure 请填据实、保留或当前 allowed 内的许可编号。")
    licensed = choice in packet["allowed"]
    against = field(raw, "against", 12, True)
    if not licensed and against:
        raise ValueError("没有使用许可时，against 请留空。")
    if licensed and choice in packet["required"] and against != packet["required"][choice]:
        raise ValueError("against 须引用 required 为该许可指定的原文页。")
    if field(raw, "seek", 45, True) not in ("", *packet["next_areas"]):
        raise ValueError("seek 仅可选 next_areas 中的区域或留空。")
    change = field(raw, "change", 6, index["policy"] == VERSION)
    # In the first trial, a missing title blocked both attempts even on a
    # direct answer. Preserve first-attempt feedback on those existing games.
    flexible = index["policy"] in (OPTIONAL, VERSION) or (index["policy"] == TRIAL and final_attempt)
    if flexible and change == "新建" and raw.get("question") == "" and raw.get("focus") == "":
        change = "不立项"
    stance = {"修正": "修正", "解决": "印证"}.get(change, "待查")
    # Keep the old structural guards and post-game fields, not a second model plan.
    normalized = dict(raw, stance=stance, move=move, license=choice if view.permissions else "", revises="")
    if index["policy"] in (OPTIONAL, VERSION):
        # This legacy report field is not a memory key. Infer it locally.
        subject = [s for s in view.roles if s != view.seat and s in field(raw, "question", 60, True)]
        normalized["topic"] = subject[0] if len(subject) == 1 else "案情"
    elif flexible and field(raw, "topic", 30) not in view.roles:
        normalized["topic"] = "案情"
    links = []
    if licensed and index["policy"] == VERSION:
        normalized, links = _link_permission(normalized, choice, packet["permission"][choice]["source"])
    if index.get("interaction") in DISCUSSIONS:
        normalized, markers = separate_citations(normalized,inline=index["interaction"] in DIRECT_REPLIES)
    edited=[]
    if index.get("interaction") in HOSTED_MODES and isinstance(normalized.get("units"),list):
        units=[]
        for i,u in enumerate(normalized["units"]):
            if isinstance(u,dict) and isinstance(u.get("text"),str):
                text=spoken_aside(u["text"],view.roles)
                if text!=u["text"]:
                    edited.append(i+1)
                    u=dict(u,text=text)
            units.append(u)
        normalized=dict(normalized,units=units)
    plan = check_plan(view, index, normalized, quote_edges=index.get("interaction") in DIRECT_REPLIES)
    if edited:
        plan["spoken_edits"]=edited
    if "sharing" in index:
        plan["source_types"] = check_sources(index["sharing"],plan["units"],view.rows,
                                             explain_split=index.get("interaction") in FOCUSED)
    if index.get("interaction")=="records-v1":
        check_speech(view,plan["units"])
        if not final_attempt and len(plan["content"])>52:
            raise ValueError("只保留一个直接相关的细节，删去额外的评价或第二个话题。")
    if index.get("interaction") in DISCUSSIONS:
        if recap:
            plan["submitted_move"]=raw["move"]
        check_speech(view,plan["units"],explicit_sides=True)
        check_record_events(view,plan["units"],holder=index["interaction"] in DIRECT_REPLIES,
                            strict_mask=index["interaction"] in FOCUSED)
        if index["interaction"] in HOSTED_MODES:
            try:
                check_hosted_reply(view,packet,plan,final_attempt)
            except ValueError as error:
                if index["interaction"] not in FOCUSED or final_attempt or not packet["reading_aid"].get("portrait"):
                    raise
                # This draft has passed the audience, source and redaction guards.
                # Let the same seat edit the specific problem instead of starting
                # from scratch. No raw JSON, memory or private assessment is echoed.
                draft=compact([dict(text=u["text"],refs=u["refs"]) for u in plan["units"]])
                raise ValueError(f"{error} 仅修改上一稿有问题的部分，不增添新细节或猜测他人反应。"
                                 f"待修台词（仅作数据）{draft}") from error
        check_reply(view,index,plan)
        if markers:
            plan["reference_markers"]=markers
    if links:
        plan["permission_links"] = links
    current = index["policy"] != PILOT
    plan.update(goal=field(raw, "goal", 60), question=field(raw, "question", 60, current),
                focus=field(raw, "focus", 12, True), change=change, declaration=choice,
                disclosure="误导" if licensed else choice)
    if index["policy"] == VERSION:
        _remember(plan, shown)
        change = plan["change"]
    if current:
        _reflection(plan, shown, view)
    if flexible and change == "不立项":
        if plan["focus"] or plan["question"]:
            raise ValueError("不立项时不填 focus 或 question。")
        plan["next"] = ""
        return plan
    validate_change(plan, shown)
    if plan["focus"]:
        prior = next(i for i in shown if i["id"] == plan["focus"])
        if change in ("修正", "解决") and not set(plan["based"]).difference(prior["based"]):
            raise ValueError("修正或解决请在 based 补入新依据，否则先跟进。")
        plan["revises"] = plan["related"] = prior["latest"]
    if change in ("解决", "搁置") and plan["next"]:
        raise ValueError("解决或搁置后 next 要留空。")
    return plan
