"""The actor owns the question, current answer and next check.

No issue is auto-merged on a shared keyword. An edit refers to one root
and to evidence declared separately from the public or whispered action.
"""
from __future__ import annotations

from ..common import compact
from . import working,situation,witness

SURFACE="私记索引"
LIMIT=480

FORK_INSTRUCTION="""先接桌友的话。refs 列台词依据。另给自己留私记时用 note 写一句判断，basis 列判断所用的实收编号数组，和台词重叠可在数组里写 "refs" 一次并补其余依据，别漏掉自己亲历的部分。next 记一个能检验它的具体动作。私记与任务别念出来。
有了新判断再决定放在哪儿。默认新开一题，title 写一个短问题。若由旧题引出，可用 branch 填旧编号，旧题原样留着。只有能直接回答私记索引中“起初在查”的那句话才用 follow 填旧编号，可加 update 选跟进、修正、解决或搁置。即使最近一次旧记已经扯远，也照最初的问题分题。别把提问当证实。没有进展可以不记。"""

INSTRUCTION="""refs 只列台词依据。值得再查才写私记，另用 basis 列支撑私记的实收编号数组，note 写你对一个疑点的判断，next 写能区分两种可能的一步。别把台词、问题、你自己的旧话当成新证实。
新开疑点写 title（短问题），省略 follow。私记索引能帮你回看自己起初要查什么。只有新证据改变同一问题才填 follow 为 notes 的编号，可加 update 为跟进、修正、解决或搁置。两事碰巧有关也别拿新问题覆盖旧判断。没进展就不改。先接桌友的话，再决定是否追查自己的事。规则、私记与目标不外露。"""


def decode(value,flags):
    """Accept unambiguous shapes only. Never derive a permission from prose."""
    raw=dict(value)
    goal=raw.get("goal")
    if isinstance(goal,list) and len(goal)==1 and type(goal[0]) is int:
        raw["goal"]=goal[0]
        flags.append("读取单项任务列表")
    disclosure=raw.get("disclosure")
    if (isinstance(disclosure,dict) and set(disclosure)<={"type","note"}
            and disclosure.get("type") in ("据实","保留")):
        raw["disclosure"]=disclosure["type"]
        flags.append("读取明确的披露类型")
    fields={"title","note","basis","next","premise","follow","branch","update","done"}
    entry=raw.get("private_note")
    if isinstance(entry,dict):
        if fields.intersection(raw) or set(entry)-fields:
            flags.append("私记字段有歧义，未写入")
            for key in fields:
                raw.pop(key,None)
        else:
            raw.update(entry)
            flags.append("读取独立私记")
    return condition(raw,flags)


def condition(raw,flags):
    if "premise" in raw and raw.get("note"):
        premise,note=raw["premise"],raw["note"]
        if isinstance(premise,list) and all(isinstance(t,str) and t.strip() for t in premise):
            premise=" 且 ".join(premise)
        if (isinstance(premise,str) and premise.strip() and premise.isprintable()
                and isinstance(note,str) and note.strip()):
            # Keep the dependency even when there is no room for an optional index.
            raw["note"]="假定"+premise.strip()+"，则"+note.strip()
        else:
            raw.pop("note")
            flags.append("前提无效，未写入孤立推论")
    return raw


def attach(view,packet,shown,limit):
    """Index only roots actually being offered for editing in the same room."""
    notes={n["id"]:n for n in shown}
    history={m["id"]:m for m in packet["history"]}
    records={t["id"]:t for t in view.records if t["peer"]==view.peer}
    extra={}
    base=len(compact(packet))
    receipt={"chars":0,"included":[],"skipped":[]}
    for n in packet["notes"]:
        key=n["id"]
        item=notes[key]
        last=item["latest"]
        source=history.get(last)
        record=records.get(last)
        choices=([record["plan"],*record["plan"].get("alternatives",())] if record else [])
        plan=next((p for i,p in enumerate(choices,1)
                   if (p.get("focus") or (last if i==1 else f"{last}~{i}"))==key),{})
        if (not record or not source or source["actor"]!=view.seat or source["peer"]!=view.peer
                or source["text"]!=record["plan"].get("content")
                or key.partition("~")[0] not in records or plan.get("view")!=n["prior"]):
            raise ValueError("私记索引与同席当时的决策不符")
        # A question was expressly saved by this seat. Do not add the hidden
        # original speech or any missing evidence to an abbreviated receipt.
        row={"起初在查":item["question"],"上次改在":last}
        if plan.get("premise"):
            row["依赖的假设"]=plan["premise"]
        for i,goal in enumerate(packet["objectives"],1):
            if (goal["source"]==record["plan"].get("goal_ref",{}).get("source")
                    and goal["quote"]==record["plan"].get("goal")
                    and any(r["id"]==goal["source"] for r in packet["materials"])):
                row["上次选择的任务"]=i
        candidate={**extra,key:row}
        chars=len(compact({**packet,SURFACE:candidate}))-base
        if chars>LIMIT or chars+base>limit:
            receipt["skipped"].append(key)
            continue
        extra=candidate
        receipt["chars"]=chars
        receipt["included"].append(key)
    if extra:
        packet[SURFACE]=extra
        if "本轮来话" in packet:
            packet["本轮来话"]=packet.pop("本轮来话")
    return receipt


def prepare(plan,raw,index,*,legacy_limit=True):
    """Do not default to speech refs, exhibits, or the basis of a denial."""
    plan["based"]=[]
    if not raw.get("note"):
        return False
    basis=raw.get("basis")
    if (not isinstance(basis,list) or not basis or (legacy_limit and len(basis)>12)
            or any(not isinstance(k,str) or k not in index["received"] for k in basis)):
        plan["observations"].append("私记缺少有效的独立依据编号，保留原记录")
        return False
    plan["based"]=list(dict.fromkeys(basis))
    return True


def finish(plan,raw):
    if not plan["view"]:
        plan["based"]=[]
        return
    title=raw.get("title")
    if plan["change"]=="新建":
        if (isinstance(title,str) and title.strip() and title.isprintable() and len(title)<=60):
            plan["question"]=title.strip()
        else:
            plan["observations"].append("未指定有效的短问题，沿用私记开头")
    plan["memory_origin"]="自主分题"


def prepare_fork(plan,raw,index,shown,view):
    plan["based"]=[]
    if not raw.get("note"):
        return False
    roots={n["id"]:n for n in shown}
    follow=raw.get("follow","")
    branch=raw.get("branch","")
    update=raw.get("update","")
    done=raw.get("done")
    def refuse(reason):
        plan["observations"].append(reason+"，私记保持原样")
        plan["based"]=[]
        return False

    if (not isinstance(follow,str) or not isinstance(branch,str) or
            (follow and follow not in roots) or (branch and branch not in roots) or (branch and follow)):
        return refuse("分题和更新只能择一并指定展示过的旧题")
    if (("done" in raw and type(done) is not bool)
            or (done is True and update not in ("","解决"))
            or (done is False and update=="解决")
            or (follow and update not in ("","跟进","修正","搁置","解决"))
            or (not follow and (done or update not in ("","新建")))):
        return refuse("更新字段矛盾或缺少原题编号")
    keys=raw.get("basis")
    strategy=index.get("strategy")
    legacy=strategy==situation.FORKS
    if isinstance(keys,list) and "refs" in keys:
        if legacy and len(keys)>12:
            return refuse("私记依据过长")
        expanded=[]
        included=False
        for value in keys:
            if value=="refs":
                if legacy or not included:
                    expanded.extend(plan["using"])
                included=True
            else:
                expanded.append(value)
        keys=expanded
    if not prepare(plan,dict(raw,basis=keys),index,legacy_limit=legacy):
        return False
    delta=None
    if strategy in situation.PROVENANCE:
        delta=list(witness.changes(view,plan["based"],roots.get(follow),
                                   dependencies=strategy!=situation.SPEAKER))
        plan["evidence_delta"]=[item.record() for item in delta]
    if update=="解决" or done:
        rows=view.rows
        fresh=([i.source for i in delta if i.fresh] if delta is not None
               else working.support(view,plan,roots[follow]))
        if delta and fresh and all(i.kind=="仅引他文" for i in delta if i.fresh):
            return refuse("仅靠转引不能独立结题")
        # Only an explicit closure gets this conservative check. A question
        # can motivate a hypothesis; mixed testimony still needs later review.
        if fresh and all("actor" in rows[k] and witness.question_only(rows[k]["text"]) for k in fresh):
            return refuse("新增依据只有问句，暂不结题")
    return True


def finish_fork(plan,raw):
    if plan["change"]=="新建" and raw.get("branch"):
        plan["branch_from"]=raw["branch"]
    if plan["view"] and "refs" in raw["basis"]:
        plan["shared_basis"]=True
