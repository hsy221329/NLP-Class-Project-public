"""Seat-private host. Rule publication, offline help and online explanations are separate."""
from __future__ import annotations

from copy import deepcopy
import secrets

from .cases import require, string, RECONSTRUCTION, ROLE_SHEET
from .common import Invalid, bounded, digest, read_json, save_json
from .view import PUBLICATION, publication_for

VERSION = "4.0.0"


def validate_plan(plan, case, mode):
    """Only an author-reviewed, exact edition can add stage releases or original hints."""
    require(isinstance(plan,dict) and set(plan)-{"setup_help"}=={"edition","profiles","rounds"}
            and plan["edition"]==digest(case) and type(plan["profiles"]) is bool
            and isinstance(plan["rounds"],list) and len(plan["rounds"])==len(case["stages"]),
            "主持流程与剧本版本或轮数不符。")
    if plan["profiles"]:
        public=[r for r in case["releases"] if r["stage"]==1 and r["kind"]=="public"
                and r["audience"]=="*" and not r.get("after_start")]
        require(mode=="records-v1" and case.get("reading")=="original"
                and len(public)==len(case["roles"])
                and {r["title"] for r in public}=={v["tag"] for v in case["roles"].values()},
                "破冰需为每部手机提供对应的公开资料页。")
    max_rows=len(case["roles"])+(2 if case.get("response")==RECONSTRUCTION else 0)
    for i,rd in enumerate(plan["rounds"]):
        require(isinstance(rd,dict) and set(rd)=={"hints","recap"} and isinstance(rd["hints"],list)
                and len(rd["hints"])<=6 and isinstance(rd["recap"],list)
                and len(rd["recap"])<=max_rows and (not rd["recap"] or i+1<len(plan["rounds"])),
                "请检查逐轮提示及换轮复盘，最终答案只在封局后揭晓。")
        for h in rd["hints"]:
            require(isinstance(h,dict) and set(h) in ({"text"},{"text","ref"}) and string(h["text"],300)
                    and ("ref" not in h or string(h["ref"],100)), "请标明提示内容与原文出处。")
        for row in rd["recap"]:
            require(isinstance(row,dict) and set(row)=={"title","ref","text"} and string(row["title"],90)
                    and string(row["ref"],100) and string(row["text"],600),"复盘需有标题、原文和出处。")
        require(len({r["title"] for r in rd["recap"]})==len(rd["recap"]), "复盘标题不能重复。")
    help_rows=plan.get("setup_help",{})
    require(isinstance(help_rows,dict) and set(help_rows)<={"seats","casting"},
            "请检查配置答疑的主题。")
    corrections=PUBLICATION.get(plan["edition"],{})
    for item in help_rows.values():
        require(isinstance(item,dict) and set(item)=={"source","question","text"} and
                string(item["source"],90) and string(item["question"],40) and string(item["text"],260),
                "配置答疑需要来源标题、问题和说明。")
        pages=[r for r in case["releases"] if r["title"]==item["source"]]
        require(len(pages)==1 and pages[0]["audience"]=="*" and pages[0]["kind"]=="statement"
                and publication_for(pages[0],corrections)=="setup",
                "配置答疑只能关联一张面向全桌的配置页。")
    return deepcopy(plan)


def _setup_help(view,guide):
    # The actual projection is authoritative, including prelude/after-start gates.
    available={m["title"] for m in view["materials"] if m["kind"]=="statement"
               and m["owner"]=="*" and m.get("publication")=="setup"}
    return {k:(row["question"],row["text"]) for k,row in guide.get("hosting",{}).get("setup_help",{}).items()
            if row["source"] in available}


def warmup(state, guide):
    return bool(guide.get("hosting",{}).get("profiles") and state["rev"]==0 and not state["opened"])


def announce(state, guide):
    """Run only after a successful next action. Freeze public text in this save."""
    plan=guide.get("hosting")
    if plan:
        if plan["edition"] != state["edition"] or not 2 <= state["stage"] <= len(plan["rounds"]):
            raise Invalid("本轮复盘与剧本版本或轮次不符。")
        # Keep the original receipt format. In this separate log recap_of
        # binds the grant to a completed round, never to the current answer.
        for row in plan["rounds"][state["stage"]-2]["recap"]:
            state.setdefault("announcements",[]).append(dict(row,stage=state["stage"],
                audience="*",kind="statement",recap_of=state["stage"]-1,indexed=True))


def _hints(view,guide):
    if view["phase"]!="talk":
        return []
    plan=guide.get("hosting")
    if plan:
        return plan["rounds"][view["stage"]-1]["hints"]
    return [dict(text="先挑一句还没有旁证的说法，问问有没有人能从另一个角度确认。"),
            dict(text="把刚才的说法分成亲眼所见、听别人说和自己的推测。找一处对不上的细节，点那句话旁的「回复」。")]


def _seen(folder,view,hints,guide):
    path=folder/"host"/f"tips-{view['stage']}.json"
    # Adding a clarification must not reset the seat's earlier hint receipts.
    plan=guide.get("hosting")
    key=digest([{k:v for k,v in plan.items() if k!="setup_help"} if plan else plan,hints])
    stamp=read_json(path) if path.exists() else {}
    count=stamp.get("count",0) if stamp.get("key")==key else 0
    return path,key,min(count,len(hints))


def decorate(folder,state,view,guide):
    """Project public opening profiles before giving access to the selected book."""
    if warmup(state,guide):
        view.update(phase="warmup",prompt="",actions=["open_book"],options=[])
        view["materials"]=[p for p in view["materials"] if p["kind"]=="public" and p["owner"]=="*"]
        view["guide"]["current"]="看公开资料，猜猜各位机主是什么样的人。想好了就翻看手机。"
    elif guide.get("hosting",{}).get("profiles") and view["phase"]=="reading":
        view["guide"]["current"]="翻一遍手里的手机，留意各位机主给你的印象。开始讨论后再领公共线索。"
    hints=_hints(view,guide)
    count=_seen(folder,view,hints,guide)[2] if hints else 0
    plan=guide.get("hosting")
    view["host"]=dict(version=VERSION,tips=deepcopy(hints[:count]),total=len(hints),
                      profiles=bool(plan and plan["profiles"]),
                      recap_pending=bool(plan and plan["rounds"][view["stage"]-1]["recap"]))
    if (help_rows:=_setup_help(view,guide)) and not guide.get("private_help"):
        view["host"]["questions"]={k:row[0] for k,row in help_rows.items()}
    return view


def handbook(v,settings=None,*,anonymous=False):
    """Construct permitted answers with public procedure and counts only."""
    p=v["phase"]
    guide=v.get("guide",{})
    records=guide.get("mode")=="records-v1"
    last=v["stage"]==len(v["stages"])
    flow=v["host"]
    name="【本席】" if anonymous else v["human"]
    others=len(v["case"]["roles"])-1
    partners=(f"另外 {others} 位 AI 玩家" if v["mode"]=="live" else f"另外 {others} 个使用预写台词的玩家席位")
    people="四位机主" if len(v["case"]["roles"])==4 else "各位机主"
    if p=="warmup":
        task="先看公开资料。头像、昵称、签名里哪一点让你有印象？年龄、职业、爱好随你挑，不用全猜。"
        advance="破冰不计分，也不用交卷。想好了就点「翻看手机」，先读自己的记录，再开始讨论。"
    elif p=="reading":
        intro="" if anonymous else f"你拿到的是{name}的"+("手机。" if records else "角色本。")
        task=intro+("先读手机原页，想想哪一条记录支持或推翻了你的第一印象。" if records
                    else "先读自己的经历和任务，想好哪些能对全桌说。")
        advance=("读完后点「开始搜证」，按本幕要求挑选调查区域。" if v["draw"]["quota"] else
                 "读完点「开始讨论」。进入讨论后，再和其他玩家交换发现。")
    elif p=="draw":
        d=v["draw"]
        task=f"这幕你还有 {d['quota']-d['count']} 张线索可拿。点可选的区域调查，也可以让系统帮你抽完。"
        advance="搜证结束会进入讨论，已抽到的材料留在「线索」里。"
    elif p=="talk":
        task=guide.get("current") or v["prompt"]
        advance=("讨论得差不多了就点「提交判断」。提交前可以改选，提交后才能看还原。" if records else
                 "想好自己的选择后，点「投票结案」。可以先写下依据，投票提交后无法更改。")
        if not last:
            advance=(f"聊过{people}，各自能举出点依据，就可以点「进入下一轮」。不要求所有人猜得一样。"
                     if flow["profiles"] else "交换完这一轮的发现，就可以点右上角换幕。想核实的事，最好在换幕前问清楚。")
            if flow["recap_pending"]:
                advance+="确认换轮后会给出本轮复盘。"
    elif p=="voting":
        task="你的判断已封存，等其他人独立提交。"
        advance="计票中断的话，点「继续计票」就能接上。"
    else:
        task="这一局已经结束。点「查看结局」可以重看投票和原作还原。"
        advance="回看原话不会改动本局，再玩请回到选本页。"
    answers={
        "task":("现在做什么？",task),
        "players":("同桌指谁？",f"「同桌」指这局跟你一起玩的{partners}。"
            +("你们各拿一部手机，一起查记录。机主是故事里使用这些手机的人。" if records else "每位玩家各自扮演一个角色。")
            +"「全桌」包括你和其他玩家。线上主持人负责解答玩法问题，不占玩家席位。"),
        "role":("要扮演机主吗？" if records else "我扮演谁？",
            f"你和其他玩家受邀一起查记录。你拿的是{name}的手机，不需要扮演{name}。剧本没有设定你认识这些机主。"+(f"原题里的「你们」指{people}。" if flow["profiles"] else "")
            if records else f"你扮演{name}。本局采用角色扮演，按角色本中的经历和任务行动。主持人不掌握角色私下具体做过什么。"),
        "share":("哪些能公开？",
            "这桌大家合作，没有个人隐藏任务。可以交流你看见的记录。公共线索和手里手机的内容分开说，黑条下的字请拿着另一部手机的玩家帮忙补。"
            if records else "公共材料可以讨论。个人经历和线索要看各自的任务、保密要求和听众。能否隐瞒或故意误导，按你自己角色本里的规定来。"),
        "advance":("怎么继续？",advance),
        "privacy":("谁能看到？","「全桌」对大家公开，私聊只在双方之间。主持人看不到你在全桌和私聊发的内容。这里的提问不进入对局，其他玩家看不到。"),
        "reply":("怎么指定谁回答？","点对方那句话旁边的「回复」，发出后只请那个人接一句。全桌回复仍然公开，需要保密就切到私聊。"),
        "channel":("怎么和其他玩家说话？","在「全桌」发言，所有玩家都能看到。切到某位玩家的名字就能和对方私聊。问主持人不占发言回合，其他玩家看不到这里的问答。"),
        "vote":("投票怎么算？","最后一轮才提交判断。"+("演练只记录你的一票。" if v["mode"]=="practice"
                 else "其他人独立投票，看不到你的选择。过半才算多数，平票也能看每个人的理由和原作还原。")),
        "source":("材料在哪里？","打开「手册」，在「线索」里看已发的卡片。"+(
             "「主持人」里能看开场公示、当轮原题和已公布的复盘。原图可以点开放大。当轮解答要等结案后才能看。" if records
             else "自己的经历和规则在「角色本」，笔记仅保存在这台设备。每张线索卡的可见范围看卡片标注。")),
        "hint":("卡住了怎么办？", "可以按下方的提示按钮，每次只看一条。不会替你做判断。" if flow["total"]>len(flow["tips"]) else
               "本轮提示已经看完了。把两条看起来冲突的记录放在一起，问问同桌分别有什么依据。" if flow["total"] else task),
        "answer":("能先确认答案吗？","具体是谁、猜得对不对，要留给你们推理。我不提前确认人选或公布答案。"+("需要方向的话，可以看本轮提示。" if flow["total"] else advance)
                  if p!="closed" else task),
    }
    if p=="talk":
        answers["pace"]=("怎么让其他人开口？",
            "全桌默认自由接话。「接一句」请一位玩家发言，「听他们聊」最多连续接三句。指定人选要先在「自由接话」里选人。私聊时点「让对方接话」。"
            "点「暂停」会等当前这句说完再停。")
    if records:
        if p=="warmup":
            answers["source"]=("公开资料在哪里？","点「我的第一印象」里的机主名字，就能放大对应的资料页。翻看手机后能看到自己分到的原页。公共线索等开始讨论再发。")
        answers["black"]=("涂黑的地方怎么看？","黑条说明这里有内容，但这部手机上看不见。按日期和上下句找持有另一部手机的人核对，不要当成对方没回。")
        answers["dm"]=("DM 是什么意思？","DM 就是主持人。记录里说的 DM 负责带故事里的那场游戏，我负责带你们查手机。")
        if flow["profiles"]:
            answers["manual"]=("这里能看组织者手册吗？",
                "这里按进度展示主持人可以读给全桌的选段。出处标注便于核对，整本手册不会发下来。"
                "上一轮复盘要等换轮后才能看，标着「选页版补充」的是游戏配置。当轮的解答留到结案。")
            if v["stage"]==1:
                answers["portrait"]=("题目里的「你们」指谁？",f"「你们」指{people}。聊聊他们各自给你的印象，比如性格、爱好、职业。破冰可以随便猜，正式讨论时再从记录里找依据。")
            elif "反串" in v["prompt"]:
                answers["term"]=("反串是什么意思？","这道题里的反串，指玩家本人性别与那天所扮演角色的性别不同。把这两项分开核对，先别急着凭头像定人。")
            answers["review"]=("猜完会告诉我吗？",
               f"破冰只看第一印象，不判对错。第一轮讨论的是{people}的形象。换轮后可以对照原作人物摘句，并非每个人的年龄、家境都有标准答案。"
               if v["stage"]==1 else "在「主持人」里点「回看人物复盘」，对照原作和自己当时的猜测。原作没写的细节不评分。"
               if any(p.get("recap_of")==v["stage"]-1 for p in v["materials"]) else "这局没有单独的人物复盘，可以翻看「主持人」里已经发出的原文。")
            answers["scope"]=("为什么题号跳了？","这是原作选页。第一轮保留人物形象题，后面的题号沿用原手册。没选入的题目和页面，本局不用补做。")
    if v["case"].get("response")==RECONSTRUCTION:
        answers.update(
            scope=("完整版怎么玩？","破冰后有两轮讨论。每轮三道原题，第一轮结束看阶段复盘，第二轮结束独立提交还原。"),
            manual=("能看组织者手册吗？","这里只发当轮原题和已解锁的阶段复盘。原作推理过程和完整时间线要等收齐答卷后才能查看。"),
            vote=("怎么交卷？","第二轮讨论结束后，点「提交判断」，按原题分别写自己的判断。可以留空不确定的部分。各席独立作答，交齐后对照原作，不自动评分。"),
            review=("怎么复盘？","换轮后在「主持人」里回看第一轮的三个问题与阶段判断。最终还原在结案后解锁。"),
            hint=("卡住了怎么办？","点提示每次只揭开一组，只有你能看见。"+("第二轮先给两部作品的配置说明，之后逐段给原作问题。" if last else "不需要提示可以直接讨论。")))
        if last:
            answers["review"]=("阶段复盘会剧透吗？","会。第二轮前四段可按顺序单独复盘，每次会向全桌和 AI 公开本段的答案与推理，不能撤回。可直接跳过，最后一段与完整时间线要等交卷后再看。")
            answers["answer"]=("能先确认答案吗？","私人提示不判对错。如需对照部分答案，可用「阶段复盘」。确认后对全桌公开，无法撤回。")
        if p=="talk":
            answers["advance"]=("怎么继续？","讨论完三个问题再点「进入下一轮」。确认后会公开第一轮的阶段判断。" if not last else answers["vote"][1])
        if p=="voting":
            answers["advance"]=("怎么继续？","你的答卷已经封存。收卷中断时点「继续收卷」就能接上。")
        if p=="closed":
            answers["task"]=("现在做什么？","本局已结束，点「查看结局」可以重看各席答卷和原作还原。")
    if v["case"].get("response")==ROLE_SHEET:
        answers["vote"]=("怎么交卷？","最后一幕点「提交判断」，按题写下判断和依据，至少答一题。"
                         +("演练只记录你的答卷。" if v["mode"]=="practice" else "每人独立填写，收齐才公开。"))
        if last and p=="talk":
            answers["advance"]=("怎么继续？",answers["vote"][1])
        if p=="voting":
            answers["advance"]=("怎么继续？","答卷已封存，点「继续收卷」收齐其余答卷。")
        if p=="closed":
            answers["task"]=("现在做什么？","点「查看结局」逐题对照各席答卷和剧本还原。")
    if records and p=="talk":
        answers["gap"]=("找不到相关记录？",
            "先分清两件事。没拿到某人的手机，只能说明你手里没有那部手机。别人说「没看到」，也可能只查了和这次活动直接有关的聊天。"
            "我不能替你查看别人的手机，也不能确认你的猜想。"
            +("可以请大家各说一条还没聊过、可能有关的原文，哪怕暂时对不上人。"
              if flow["tips"] else "想要查找思路，可以私下点「给我一点提示」。"))
    setup=_setup_help(v,settings or {})
    answers.update(setup)
    if setup and records:
        labels="、".join("「"+t+"」" for t in dict.fromkeys(
            settings["hosting"]["setup_help"][k]["source"] for k in setup))
        answers["source"]=("材料在哪里？",f"打开「我的手册」。「线索」里有已发的线索卡，点图能放大。"
                           f"「主持人」里有当轮原题、已公布的复盘和{labels}。")
    if records and not {"seats","casting"}<=setup.keys():
        answers["unlisted"]=("未公布的配置能确认吗？","目前公布的规则里没有这项说明，我还不能确认。")
    return answers


def ask(folder,view,guide,data,gateway,*,check_revision=None):
    fields=set(data)-{"rev"}
    if fields=={"coach","level"}:
        if not view.get("coaching") or view["phase"]!="talk":
            raise Invalid("只在本轮讨论中核对假设。")
        level=data["level"]
        if type(level) is not int or level not in (1,2):
            raise Invalid("请选择核对思路或对照原话。")
        from .host_practice import coach
        task=view.get("guide",{}).get("current") or view["prompt"]
        public=[m for m in view["messages"] if not m["peer"] and m["stage"]==view["stage"]]
        return coach(bounded(data["coach"],400),level,public,view["stage"],task)
    if fields=={"preview"}:
        # A separate private request, never a grant to the table. Sections
        # are one-based. In the pinned plan item zero is configuration help.
        n=data["preview"]
        if ("checkpoint" not in view["actions"] or type(n) is not int
                or n!=1+sum("section" in r for r in view["materials"])):
            raise Invalid("只能预览当前待复盘段的问题。")
        hints=_hints(view,guide)
        if n>=len(hints):
            raise Invalid("本段没有可用提示。")
        return dict(route="preview",section=n,**hints[n])
    if fields=={"hint"}:
        hints=_hints(view,guide)
        path,key,count=_seen(folder,view,hints,guide)
        n=data["hint"]
        if not hints or type(n) is not int or not 1<=n<=len(hints) or n>count+1:
            raise Invalid("请按当前轮次的顺序查看提示。")
        if n==count+1:
            save_json(path,dict(key=key,count=n))
        return dict(route="hint",index=n,tips=hints[:max(n,count)],total=len(hints))
    if fields in ({"question"},{"question","previous"}):
        question=bounded(data["question"],400)
        previous=data.get("previous",[])
        if view["mode"]=="live" and not view.get("local_roles") and not view.get("model_provider"):
            from .host_explain import explain
            return explain(question,previous,handbook(view,guide,anonymous=True),view["human"],
                           gateway,f"play/{folder.name}/host/{secrets.token_hex(12)}",check_revision)
        if previous:
            raise Invalid("演练模式不接收线上答疑上下文。")
        from .host_practice import practice_topics
        answers=handbook(view,guide)
        keys=practice_topics(question,answers)
        if view.get("coaching") and (not keys or "gap" in keys or "hint" in keys):
            ordinary=[answers[k][1] for k in keys if k!="hint"]
            if not ordinary:
                ordinary=["我能帮你核对本轮思路，不能确认猜想或翻看别人的材料。"]
            return dict(route="rules",topics=keys or ["coach"],
                        text="\n".join(ordinary+["点「帮我试推」可以私下看看怎样检验这条想法。"]))
    elif fields=={"topic"}:
        answers=handbook(view,guide)
        if not isinstance(data["topic"],str) or data["topic"] not in answers:
            raise Invalid("请选择一个当前可用的主持人问题。")
        keys=[data["topic"]]
    else:
        raise Invalid("请选择一个当前可用的主持人问题。")
    if not keys:
        return dict(route="unknown",topics=[],text="本机主持人暂时只能查常见问题。可以直接点上方的按钮。")
    return dict(route="rules",topics=keys,text="\n".join(answers[k][1] for k in keys))
