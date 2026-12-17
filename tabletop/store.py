"""Immutable revision history, seat capabilities and pre-utterance commitments on local disk."""
from __future__ import annotations

import base64
from contextlib import contextmanager, nullcontext
import hashlib
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import threading
import time

from .cases import catalog_entry, scan_key
from .common import ORIGINALS, RUNTIME, Invalid, bounded, digest, read_json, save_json
from .game import apply, new_game, observe, same_script
from .perform import Rejected
from .provider import LOCK, key_present
from .view import material
from . import host as facilitator
from . import facsimile, releases
from .agent import invitations, situation


MAX_PAGE_BYTES = 12 * 1024 * 1024


FEEDBACK_GROUPS={
    "接话": ["没答到问题","接错人或漏答","重复或跑题","太长或抢话","语气像 AI"],
    "推理": ["忽略本轮任务","只复述没推进","推断跳步","过度怀疑","混淆场景或身份"],
    "依据": ["读错原文或方向","虚构事实","出处不清","预设别人知情","泄露秘密"],
    "体验": ["原文与排版","操作或等待","有帮助","其他"],
}
FEEDBACK_TAGS={t for group in FEEDBACK_GROUPS.values() for t in group}
TRIAL_ITEMS={"initiative":"同桌会主动补充线索或新推断","natural":"接话自然，像在跟真人玩",
             "burden":"需要我不断纠错或带着大家往前走"}


def trial_rating(data):
    """Voluntary, detached user ratings. No inferred identity or default score."""
    if (not isinstance(data,dict) or set(data)!={"code",*TRIAL_ITEMS}
            or not isinstance(data["code"],str) or not re.fullmatch(r"P(?:0[1-9]|[1-9][0-9])",data["code"])
            or any(type(data[k]) is not int or not 1<=data[k]<=5 for k in TRIAL_ITEMS)):
        raise Invalid("请填组内匿名编号（如 P01）和三项 1 至 5 分的评价，或清空评分后只保存反馈。")
    return data


LEGACY_TAGS={"事实疑点","没接上话","重复追问","语气出戏","界面问题"}


def _jpeg(data):
    """Check JPEG framing through the first scan, without decoding pixels."""
    if not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
        return False
    pos, frame = 2, False
    while pos + 4 < len(data) and data[pos] == 255:
        pos += 1
        if data[pos] == 255:
            continue
        marker = data[pos]
        size = int.from_bytes(data[pos+1:pos+3], "big")
        end = pos + 1 + size
        if size < 2 or end >= len(data) - 2:
            return False
        if marker in (0xc0, 0xc1, 0xc2):  # Start of frame, baseline or progressive DCT
            if (frame or size < 11 or size != 8 + 3 * data[pos+8] or
                    b"\0\0" in (data[pos+4:pos+6], data[pos+6:pos+8])):
                return False
            frame = True
        elif marker == 0xda:  # Start of scan
            return (frame and size >= 8 and size == 6 + 2 * data[pos+3]
                    and data.find(b"\xff\xd9", end) == len(data) - 2)
        elif not (0xe0 <= marker <= 0xef or marker in (0xc4, 0xdb, 0xdd, 0xfe)):
            return False
        pos = end
    return False


def _original(root, key):
    if not scan_key(key):
        raise ValueError
    path = root / f"{key}.jpg"
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_PAGE_BYTES
            or path.resolve(strict=True) != path.absolute()):
        raise ValueError
    with path.open("rb") as src:
        if not os.path.samestat(info, os.fstat(src.fileno())):
            raise ValueError
        data = src.read(info.st_size + 1)
    if len(data) != info.st_size or hashlib.sha256(data).hexdigest() != key or not _jpeg(data):
        raise ValueError
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


class Conflict(Invalid):
    pass


def capability(ticket):
    if not isinstance(ticket,str) or not re.fullmatch(r"[0-9a-f]{64}",ticket):
        raise Invalid("本机未找到这张席位。请从原浏览器继续游戏。")
    return hashlib.sha256(ticket.encode()).hexdigest()[:28]


@contextmanager
def acquire(folder):
    # Database is a cross-process mutex only. A crash releases the OS file lock.
    db=sqlite3.connect(folder/"busy.sqlite3",timeout=.05)
    try:
        try:
            db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            raise Conflict("上一轮还在进行，请等它结束。") from None
        yield
    finally:
        db.rollback()
        db.close()


class Store:
    def __init__(self, cases, *, games=None, gateway=None, allow_live=False, agent=None, originals=None, guides=None,
                 group=None, strategy=situation.DEFAULT):
        self.agent=agent
        self.group=group
        if strategy and strategy not in situation.PROFILES:
            raise Invalid("未知的角色行动版本。")
        self.strategy=strategy
        self.notes_lock=threading.RLock()
        self.cases=cases
        self.games=Path(games or RUNTIME/"games")
        self.originals=Path(originals or ORIGINALS)
        self.guides=guides or {}
        self.archived=set()
        if self.games==RUNTIME/"games":
            for path in (RUNTIME/"archives").glob("*/manifest.json"):
                meta=read_json(path)
                if meta.get("retire") is True:
                    self.archived.add(meta["game"])
        self.games.mkdir(exist_ok=True,parents=True)
        self.has_archive=any(self.games.glob("*/archive.json"))
        self.gateway=gateway
        self.allow_live=allow_live
        self.local_roles=bool(getattr(gateway, "local_roles", False))
        self.menu=getattr(gateway,"transport",None)=="menu"
        self.transport="relay" if self.local_roles else "provider"

    def info(self):
        live=bool(self.allow_live and self.gateway and (self.group or key_present()))
        explanation=""
        if self.allow_live and self.menu:
            choices=self.gateway.options()
            available=[r["id"] for r in choices if not r["notice"]]
            default="gpt-5.5" if "gpt-5.5" in available else next(iter(available),"")
            live=bool(default)
            if not live:
                explanation="本机模型暂不可用，请核对凭据和用量回执。"
        elif self.allow_live and self.local_roles:
            live=True
        elif live:
            # A request in flight in this server is not a failed settlement.
            with LOCK:
                balance=self.gateway.ledger.summary()
            live=not balance["pending"] and balance["upper_cny"]<balance["cap_cny"]
            if balance["pending"]:
                explanation="有一笔模型用量尚未核清，已暂停新调用。可离线演练、看封局或回查已有口供。"
            elif not live:
                explanation="本轮模型调用额度已用完。仍可离线演练和复盘。"
        entries=[]
        for case in self.cases.values():
            entry=catalog_entry(case)
            if self.guides and (g:=self.guides.get(digest(case))):
                entry["table_mode"]=g["mode"]
            entries.append(entry)
        result=dict(cases=entries,live=live,feedback_groups=FEEDBACK_GROUPS,host_version=facilitator.VERSION,releases=list(releases.HISTORY))
        result["review_available"]=not bool(self.group)
        result["trial_items"]=TRIAL_ITEMS
        if self.local_roles:
            result["local_roles"]=True
        if self.menu and self.allow_live:
            result.update(models=choices,default_model=default)
        if self.group:
            result.update(group_edition=True, service_id=self.group["service_id"])
        elif getattr(self,"classroom_id",None):
            result.update(group_edition=True, service_id=self.classroom_id)
            if self.menu and not live:
                from .openlux import STOP
                if any(row["notice"]==STOP for row in choices):
                    explanation=STOP
                else:
                    result["session_setup"]=True
                    explanation="要用 AI，请在启动窗口输入自己的 OpenLux 密钥并回车，再回到这里点「真实对局」。"
        if self.archived or self.has_archive:
            result["archive_filter"]=True
        if live and self.agent:
            result["engine"]=self.agent
        if explanation:
            result["live_notice"]=explanation
        return result

    def create(self, data):
        code=bounded(data.get("case"),49)
        if code not in self.cases:
            raise Invalid("没有找到这个剧本。")
        case=self.cases[code]
        seat=bounded(data.get("human"),18)
        mode=data.get("mode")
        if mode=="live":
            info=self.info()
            if not info["live"]:
                raise Invalid(info.get("live_notice","真实模型未就绪，请检查本机密钥或当前调用额度。"))
            if self.menu:
                from .models import route
                model=data.get("model")
                route(model)
                item=next((r for r in info["models"] if r["id"]==model),None)
                if not item or item["notice"]:
                    raise Invalid(item["notice"] if item else "没有这个模型。")
        if "model" in data and (not self.menu or mode!="live"):
            raise Invalid("本模式不允许选择在线模型。")
        state=new_game(case,seat,mode)
        if mode=="live" and self.agent:
            state["agent_engine"]=self.agent
        if not self.group:
            state["site_release"]=releases.HISTORY[0]["version"]
            state["policy_revision"]=facilitator.VERSION
            state["transport"]="practice" if mode=="practice" else self.transport
            if mode=="live" and self.menu:
                state.update(transport=route(model),table_model=model)
            if mode=="live" and self.agent:
                from .agent import NATIVE
                if self.agent==NATIVE:
                    state["routing_version"]=(invitations.RESPONSIVE if self.strategy in situation.OFFERS else
                                              invitations.FLOOR if self.strategy in situation.REVISIONS else
                                              invitations.ADDRESS if self.strategy in (situation.PLAYER_TURN,situation.PLAY) else
                                              invitations.SPOKEN if self.strategy==situation.CONTRIBUTION else
                                              invitations.ALIASES if self.strategy==situation.HYPOTHETICAL else invitations.MULTIPLE)
                    if self.strategy:
                        state["strategy"]=self.strategy
                    if case["id"]=="july21" and self.strategy==situation.CROSSCHECK:
                        from .agent.exhibits import READING_VERSION
                        state["reading_version"]=READING_VERSION
                    if self.strategy in situation.SHARED:
                        from .agent.rounds import pin
                        state["round_tasks"]=pin(case,self.guides.get(state["edition"],{}))
        ticket=secrets.token_hex(32)
        folder=self.games/capability(ticket)
        folder.mkdir()
        # A save pins its exact script, even if the catalog is updated tomorrow.
        save_json(folder/"script.json",case,create=True)
        release=self.group["release"] if self.group else facilitator.VERSION
        save_json(folder/"session.json",dict(game_id=folder.name,release=release,game_release=releases.game_release(state),
                  created=time.time(),edition=state["edition"],case=code,human=seat,mode=mode),create=True)
        self._save(folder,state)
        return dict(ticket=ticket,state=self._guide(folder,case,state,observe(case,state)))

    def _originals(self,case):
        if self.originals==ORIGINALS and case["id"]=="jgv_full":
            return RUNTIME/"originals"
        return self.originals

    def _guide(self,folder,case,state,view):
        # Keep future questions, persona prompts and every other role out of the response.
        if state.get("agent_engine"):
            from .agent import CURRENT, NATIVE
            view["engine"]=state["agent_engine"]
            if self.agent==NATIVE and state["agent_engine"]==CURRENT and state["mode"]=="live":
                view["reply_upgrade"]=NATIVE
            if view["phase"]=="talk" and (view["engine"]==NATIVE or view.get("reply_upgrade")==NATIVE):
                route=state.get("routing_version",invitations.VERSION)
                view["routing_version"]=route
                invite=invitations.active(view["messages"],view["stage"],view["human"],view["case"]["roles"],
                                          version=route)
                if invite and invite.pending and len(invite.seats)>1:
                    view["invitation"]=dict(request=invite.request,call=invite.call,pending=list(invite.pending))
        g=self.guides.get(state["edition"])
        if g:
            view["guide"]=dict(mode=g["mode"],goal=g["goal"],sharing=g["sharing"],
                               current=g["rounds"][state["stage"]-1])
            if "round_tasks" in state:
                view["guide"]["current"]=state["round_tasks"][state["stage"]-1]
        result=facilitator.decorate(folder,state,view,g or {})
        result["game_release"]=releases.game_release(state)
        if case["id"]=="july21" and result["phase"]=="talk":
            result["can_stitch"]=True
        if state.get("site_release") in ("v4.5.0","v4.4.2","v4.4.3","v4.4.4","v4.4.5","v4.4.6","v4.4.7") and view["phase"]=="talk":
            public=[m for m in view["messages"] if not m["peer"]]
            result["spellings"]=invitations.spellings(view["case"]["roles"],[*view["materials"],*public])
            result["coaching"]=True
        if state.get("transport")=="relay":
            result["local_roles"]=True
        if state.get("transport") in ("openlux","deepseek"):
            from .models import description,openlux
            model=state.get("table_model",openlux.MODEL)
            desc=description(model)
            result.update(model=model,model_label=desc["label"],model_provider=desc["provider"])
        result["game_id"]=folder.name[:12]
        if not self.group and result["phase"]=="closed" and state["mode"]=="live":
            # Only the seat at the end of this table may cross-reference
            # its flags. Nothing here enters project() or an actor request.
            flags=[]
            for path in (folder/"feedback").glob("*.json"):
                note=read_json(path)
                if note["game_id"]==folder.name and note["human"]==state["human"]:
                    flags.append(dict(id=path.stem,rev=note["rev"],category=note["category"],
                                      anchor=(note.get("ref") or {}).get("key",""),note=note["note"][:64]))
            result["result"]["review_flags"]=sorted(flags,key=lambda f:(f["rev"],f["id"]))
        if (folder/"archive.json").is_file():
            result["archived"]=True
            notes=[read_json(f) for f in (folder/"feedback").glob("*.json")]
            result["feedback"]=sorted(notes,key=lambda r:r["time"])
        facsimile.decorate(self._originals(case),state,result,case)
        if (result["phase"]=="talk" and state["mode"]=="live" and g and g["mode"]=="records-v1"):
            from .agent import CURRENT, NATIVE, alignment, phone_pages
            from .agent.discussion import HOSTED_MODES
            if state.get("agent_engine") in (CURRENT,NATIVE) and state.get("discussion") in HOSTED_MODES:
                phone_pages.invites(result)
                alignment.previews(result,state["turns"])
        return result

    @staticmethod
    def _save(folder,state):
        # State grows with conversations. Save once atomically, plus a compact append-only journal.
        save_json(folder/"state.json",state)

    def _load(self,ticket):
        folder=self.games/capability(ticket)
        if folder.name in self.archived:
            raise Invalid("本局已归档，原记录和反馈保存在本机。请回选座页开新局。")
        if not (folder/"state.json").is_file():
            raise Invalid("找不到原局，请使用开局时的浏览器和端口。")
        state=read_json(folder/"state.json")
        case=read_json(folder/"script.json")
        if state.get("format")!=3 or not same_script(case,state):
            raise Invalid("存档版本或剧本校验不匹配，未修改原局。")
        # Access follows the current catalog. A listed game still uses its pinned script.
        if case["id"] not in self.cases:
            raise Invalid("此剧本当前未开放，原记录保留在本机。请返回大厅。")
        if not self.group and state.get("policy_revision")!=facilitator.VERSION:
            raise Invalid("存档属于其他版本，请使用对应的程序回看。")
        if state.get("routing_version",invitations.VERSION) not in invitations.VERSIONS:
            raise Invalid("本局接话版本无法复原，未修改存档。")
        if state.get("transport") in ("openlux","deepseek"):
            from .models import route,openlux
            if not self.menu or route(state.get("table_model",openlux.MODEL))!=state["transport"]:
                raise Invalid("本局的模型通道与当前服务不一致。")
        elif state.get("transport") in ("provider","relay") and self.allow_live and (
                self.menu or state["transport"]!=self.transport):
            raise Invalid("本局采用其他接席方式，请按原方式启动。")
        return folder,case,state

    def _review_id(self,folder,view):
        if view["phase"]=="closed":
            view["result"]["review_id"]=folder.name
            if not self.group and view["mode"]=="live":
                view["result"]["review_turns"]=[
                    dict(key=m["key"],speaker=m["actor"],private=bool(m["peer"]),text=m["text"])
                    for m in view["messages"] if m["actor"]!=view["human"]]
        return view

    def get(self,ticket):
        folder,case,state=self._load(ticket)
        return self._review_id(folder,self._guide(folder,case,state,observe(case,state)))

    @staticmethod
    def _active(folder):
        if (folder/"archive.json").exists():
            raise Conflict("本局已归档。刷新后可以回看记录，或重新开局。")

    def archive_status(self,ticket):
        gid=capability(ticket)
        return dict(archived=gid in self.archived,frozen=(self.games/gid/"archive.json").is_file())

    def archive(self,ticket,data):
        folder=self.games/capability(ticket)
        if not folder.is_dir() or set(data)!={"rev"} or type(data["rev"]) is not int:
            raise Invalid("请在原对局中归档。")
        with acquire(folder), self.notes_lock:
            _,_,state=self._load(ticket)
            if data["rev"]!=state["rev"]:
                raise Conflict("对局有新进展，刷新确认后再归档。")
            path=folder/"archive.json"
            if not path.exists():
                save_json(path,dict(game_id=folder.name,rev=state["rev"],time=time.time()),create=True)
            self.has_archive=True
            return dict(archived=True)

    def host(self,ticket,data):
        folder=self.games/capability(ticket)
        if not folder.is_dir():
            raise Invalid("找不到原局，请使用开局时的浏览器和端口。")
        # A free-text classification can be slow. Only revealing a new hint
        # writes data and needs to serialize against a concurrent stage change.
        journal=bool(self.group or getattr(self,"classroom_id",None))
        with acquire(folder) if journal or "hint" in data else nullcontext():
            _,case,state=self._load(ticket)
            self._active(folder)
            if type(data.get("rev")) is not int or data["rev"]!=state["rev"]:
                raise Conflict("对局进度已更新，请刷新后再问。")
            view=self._guide(folder,case,state,observe(case,state))
            gateway=self.gateway if self.allow_live and state["mode"]=="live" and not (self.local_roles or self.menu) else None
            def check_revision():
                self._active(folder)
                if read_json(folder/"state.json")["rev"]!=state["rev"]:
                    raise Conflict("对局进度已更新，请按当前进度再问。")
            answer=facilitator.ask(folder,view,self.guides.get(state["edition"],{}),data,gateway,
                                   check_revision=check_revision)
            check_revision()
            if journal:
                question=data.get("question") or data.get("topic") or data.get("coach") or ("提示 "+str(data.get("hint","")))
                save_json(folder/"host"/(secrets.token_hex(12)+".json"),
                          dict(rev=state["rev"],stage=state["stage"],time=time.time(),level=data.get("level"),
                               question=question,answer=answer),create=True)
            return answer

    def address(self,ticket,data):
        """Read-only preview on loopback. No event, model call or stored draft."""
        if set(data)!={"text","stage","peer"} or data["peer"]!="" or type(data["stage"]) is not int:
            raise Invalid("接话预览只用于全桌发言。")
        text=bounded(data["text"],1100)
        folder,case,state=self._load(ticket)
        self._active(folder)
        if (state["stage"]!=data["stage"] or not state.get("agent_engine")
                or observe(case,state)["phase"]!="talk"):
            raise Conflict("请在当前讨论中预览接话人。")
        from .agent.discussion import QUOTED, spoken, _call
        names=set(case["roles"])-{state["human"]}
        route=state.get("routing_version",invitations.VERSION)
        people,_=invitations.parse(text,names,version=route)
        # A reply to a quotation supplies a default speaker. An explicit
        # vocative can override it even without a joint invitation.
        if not people and names:
            seat,_=_call(QUOTED.sub("",spoken(text)).strip(),names)
            people=(seat,) if seat else ()
        return dict(called=list(people),version=route)

    def stitch(self,ticket,data):
        from .reading_help import stitch
        if not isinstance(data,dict) or set(data)!={"id","stage","confirm"} or data["confirm"] is not True:
            raise Invalid("请先确认仅自己查看拼接。")
        folder,case,state=self._load(ticket)
        self._active(folder)
        if (type(data["stage"]) is not int or state["stage"]!=data["stage"]
                or observe(case,state)["phase"]!="talk"):
            raise Conflict("请在本轮讨论中重新选择。")
        return stitch(case,state,data["id"])

    def page(self,ticket,data):
        """Resolve the local page number against this save's pinned script and seat."""
        try:
            if (not isinstance(data,dict) or set(data)!={"id"} or not isinstance(data["id"],str)
                    or not re.fullmatch(r"[BF][1-9][0-9]*",data["id"])):
                raise ValueError
            _,case,state=self._load(ticket)
            rows=material(case,state,state["human"],include_scans=True)
            warmup=facilitator.warmup(state,self.guides.get(state["edition"],{}))
            if warmup:
                rows=(p for p in rows if p["kind"]=="public" and p["owner"]=="*")
            visible={p["id"]:p.get("scan") for p in rows}
            key=visible.get(data["id"])
            page=facsimile.overlays(self._originals(case),state,case,visible,warmup=warmup).get(data["id"])
            if page:
                key=page["scan"]
            root=self._originals(case)
            if (root==ORIGINALS and case["id"]=="july21" and key
                    and not (root/(key+".jpg")).is_file()):
                # A new page can live in the v4 image store. Its exact digest
                # must already have passed the pinned, seat-specific lookup.
                root=RUNTIME/"originals"
            return dict(src=_original(root,key))
        except (OSError,ValueError,RuntimeError):
            raise Invalid("这张原页暂不可用。") from None

    def mutate(self,ticket,data):
        sid=capability(ticket)
        folder=self.games/sid
        if not folder.is_dir():
            raise Invalid("本机未找到这个席位。")
        with acquire(folder):
            _,case,state=self._load(ticket)
            self._active(folder)
            if type(data.get("rev")) is not int or data["rev"]!=state["rev"]:
                raise Conflict("当前对局已经前进，请刷新后再试。")
            if state["mode"]=="live" and data.get("type") in ("count","step") and not self.allow_live:
                raise Invalid("当前服务未启用真实模式，原局已保留。")
            action_id=f"{state['rev']+1:05d}-{secrets.token_hex(6)}"
            folder_event=folder/"events"/action_id
            label=f"play/{sid}/{action_id}"
            journal=dict(rev=state["rev"],type=data.get("type"),before=digest(state),time=time.time())
            if data.get("type")=="step" and state.get("policy_revision"):
                seat,peer=data.get("seat",""),data.get("peer","")
                if isinstance(seat,str) and isinstance(peer,str) and type(data.get("optional",False)) is bool:
                    journal["route"]=dict(seat=seat.strip()[:18], peer=peer.strip()[:18],
                                          optional=data.get("optional",False))
            def write_plan(row):
                save_json(folder_event/"decision.json",row,create=True)
            try:
                run=apply
                options={}
                if "agent_engine" in state:
                    from .agent import SUPPORTED
                    from .agent.runtime import advance
                    if state["agent_engine"] not in SUPPORTED:
                        raise Invalid("该对局的决策版本不受支持，未修改原存档。")
                    run=advance
                    if data.get("type")=="step":
                        options["think"]=data.get("think",False)
                    if data.get("type") in ("say","step") and data.get("dialogue"):
                        from .agent import CURRENT, NATIVE
                        if self.agent!=NATIVE or data["dialogue"]!=NATIVE or state["agent_engine"]!=CURRENT:
                            raise Invalid("该局不支持所选的接话版本。")
                        options["dialogue_version"]=NATIVE
                    guide=self.guides.get(state["edition"])
                    if guide and guide["mode"]=="records-v1":
                        from .agent.discussion import HOSTED, HOSTED_MODES, REVISION
                        mode=state.get("discussion",REVISION)
                        # Only new utterances use the revised reader. Never rewrite
                        # the book receipt, existing decisions or the archived prefix.
                        options["interaction"]=HOSTED if mode in HOSTED_MODES else mode
                hosting=self.guides.get(state["edition"],{})
                if facilitator.warmup(state,hosting) and data.get("type")!="open_book":
                    raise Invalid("请先翻看手机，再开始讨论。")
                if data.get("type")=="open_book":
                    if not facilitator.warmup(state,hosting):
                        raise Invalid("现在没有待领取的手机。")
                    from .agent.discussion import HOSTED
                    state["discussion"]=HOSTED
                    state["rev"]+=1
                    result=observe(case,state)
                else:
                    gateway=self.gateway
                    if self.menu and state["mode"]=="live":
                        from .openlux import MODEL
                        gateway=self.gateway.select(state.get("table_model",MODEL))
                    result=run(case,state,data,gateway=gateway,label=label,checkpoint=write_plan,**options)
                    if data.get("type")=="next" and hosting.get("hosting"):
                        facilitator.announce(state,hosting)
                        result=observe(case,state)
                self._guide(folder,case,state,result)
                if "yield_reason" in result:
                    return result
            except Invalid as ex:
                save_json(folder_event/"failure.json",
                    dict(journal,error=str(ex),calls=getattr(ex,"trace",[])),create=True)
                raise
            # Record the accepted projection, not arbitrary client-supplied fields.
            journal.update(after=digest(state),new_rev=state["rev"])
            if data["type"] in ("step","say"):
                journal["message"]=state["messages"][-1]
            if data["type"]=="step":
                journal["turn"]=state["turns"][-1]
            if data["type"]=="checkpoint":
                journal["section"]=len(state["checkpoints"])
            if data["type"]=="count":
                journal["vote"]=state["votes"][-1]
            if data["type"] in ("draw","draw_all","start","next"):
                journal["dealt"]=len(state["draws"])
            save_json(folder_event/"prepared.json",journal,create=True)
            self._save(folder,state)
            return self._review_id(folder,result)

    def review(self,ticket,data):
        """Only a closed seat can select one of its own received model utterances."""
        if self.group:
            raise Invalid("组内试玩版保留局后还原，研究诊断在收回记录后统一进行。")
        from audit.history import History
        from audit.inspect import diagnose, retrospective
        from audit.report import render
        flag=data.get("flag","")
        if (set(data)-{"flag"}!={"turn","live"} or data["live"] is not False
                or not isinstance(flag,str) or flag and not re.fullmatch(r"[0-9a-f]{20}",flag)
                or not isinstance(data["turn"],str) or not 0<len(data["turn"])<=60):
            raise Invalid("请选择一条本局发言，当前版本仅支持离线核对。")
        folder,case,state=self._load(ticket)
        view=observe(case,state)
        if view["phase"]!="closed" or view["mode"]!="live":
            raise Invalid("仅可核对已经结案的接席对局。")
        selected=[m for m in view["messages"]
                  if m["key"]==data["turn"] and m["actor"]!=view["human"]]
        if len(selected)!=1:
            raise Invalid("请选择这张席位收到的角色发言。")
        try:
            # Closed turns are immutable. Even frozen archives can be read
            # without acquiring a write lock or opening a billing ledger.
            with self.notes_lock:
                h=History(folder)
                key=data["turn"]
                if h.hashes[h.state["rev"]]!=digest(state):
                    raise Invalid("发言和本机记录不一致，已停止核对。")
                result=diagnose(h,key)
                later=retrospective(h,key,flag_id=flag)
                return dict(status="offline",html=render(result,later))
        except Invalid:
            raise
        except (OSError,ValueError,KeyError,TypeError,IndexError,StopIteration):
            raise Invalid("未能核实本机记录，请保留原局并检查诊断文件。") from None

    def report(self,ticket,data):
        """Feedback writes a detached note. It never changes dialogue state or agent input."""
        folder,case,state=self._load(ticket)
        key=bounded(data.get("key",""),60,empty=True)
        tags=data.get("categories",[data.get("category")])
        menu=FEEDBACK_TAGS|LEGACY_TAGS
        if (not isinstance(tags,list) or not tags or len(tags)>len(menu)
                or not all(isinstance(t,str) and t in menu for t in tags) or len(set(tags))!=len(tags)):
            raise Invalid("请选择反馈类型。")
        category=" · ".join(tags)
        source=bounded(data.get("by","player"),80)
        note=bounded(data.get("note",""),1200,empty=True)
        messages=observe(case,state)["messages"]
        ref=next((m for m in messages if m["key"]==key),None)
        if key and not ref:
            raise Invalid("这条发言不在当前席位的范围内。")
        record=dict(rev=state["rev"],time=time.time(),human=state["human"],by=source,
                    category=category,note=note,ref=ref,stage=state["stage"],edition=state["edition"])
        if "categories" in data:
            record["categories"]=tags
        if "rating" in data:
            if key or state["mode"]!="live" or not state["turns"]:
                raise Invalid("请在真实对局接话后，用右上角的本局反馈记录体验。")
            record["rating"]=trial_rating(data["rating"])
        name=secrets.token_hex(10)+".json"
        # A flag can be saved while the next actor is still writing. Its snapshot and
        # reference use the same immutable revision, independent of that later turn.
        with self.notes_lock:
            self._active(folder)
            opened=data.get("opened_rev")
            if type(opened) is int and 0<=opened<=state["rev"]:
                record["opened_rev"]=opened
            record["game_id"]=folder.name
            save_json(folder/"snapshots"/name,state,create=True)
            save_json(folder/"feedback"/name,record,create=True)
        return {"ok": True}
