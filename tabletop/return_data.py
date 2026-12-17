"""Create a local, reviewable playtest return. Only explicit session files and game calls."""
from __future__ import annotations

from contextlib import closing, nullcontext
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from tempfile import TemporaryDirectory

from .common import RUNTIME, Invalid, digest, unique_keys
from .dispatch import allowed_in_play
from .game import same_script
from .host import VERSION
from .provider import ROUND, UNIT
from .relay import FORMAT
from .openlux import FORMAT as OPENLUX
from .models import DIRECT_FORMAT
from .store import acquire


# Browser storage is never read. Reject stray credentials (including ones pasted
# in feedback) rather than silently rewriting evidence and breaking its hashes.
_SENSITIVE = re.compile(
    rb'(?i)"(?:ticket|authorization|cookie|headers|password|api[_-]?key|deepseek_api_key|'
    rb'credential|environment|reasoning_content)"\s*:|sk-[a-z0-9_-]{16,}|bearer\s+[a-z0-9._-]{12,}')
_BUSY = "对局正在保存，请等回复结束后再导出。"
_BAD = "检测到异常文件或链接。未导出，请保留原资料。"


def _stat(path, *, directory=False):
    """Never follow links, junctions, non-regular files or extra hard links."""
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)
            or (not directory and info.st_nlink != 1)):
        raise Invalid(_BAD)
    return info


def _names(folder, pattern):
    if folder.exists():
        _stat(folder, directory=True)
        return sorted(p.name for p in folder.iterdir() if re.fullmatch(pattern, p.name))
    return []


def _inventory(folder):
    paths = ["session.json", "script.json", "state.json"]
    if (folder/"archive.json").exists():
        paths.append("archive.json")
    for name in _names(folder/"host", r"(?:tips-[0-9]+|[a-f0-9]{24})\.json"):
        paths.append("host/"+name)
    for name in _names(folder/"feedback", r"[a-f0-9]{20}\.json"):
        paths.append("feedback/"+name)
        if (folder/"snapshots"/name).exists():
            _stat(folder/"snapshots", directory=True)
            paths.append("snapshots/"+name)
    for event in _names(folder/"events", r"[0-9]{5,}-[a-f0-9]{12}"):
        for name in _names(folder/"events"/event, r"(?:prepared|decision|failure)\.json"):
            paths.append(f"events/{event}/{name}")
    # Reading a file can update its atime. Only compare identity and data stamps.
    result = {}
    for name in paths:
        s = _stat(folder/name)
        result[name] = (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    return result


def _load(path, game, games=()):
    info = _stat(path)
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise Invalid(_BUSY)
        data = stream.read()
    if len(data) != info.st_size:
        raise Invalid(_BUSY)
    # Include games from other versions in this installation. A player can
    # paste a credential from a different save into any editable field.
    if _SENSITIVE.search(data) or any(
            (fingerprint := hashlib.sha256(token).hexdigest()[:28]) == game or fingerprint in games
            for token in re.findall(rb"[0-9a-f]{64}", data)):
        raise Invalid("记录中疑似含凭据。已停止导出，请联系组内负责人。")
    obj = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(obj, dict):
        raise Invalid(_BAD)
    return obj, data


def _calls(base, game):
    """Read only the game's billing columns, including incomplete dispatches and host calls."""
    ledger = base/"ledger.sqlite3"
    if not ledger.exists():
        return []
    _stat(base, directory=True)
    _stat(ledger)
    with closing(sqlite3.connect(ledger.as_uri()+"?mode=ro", uri=True, timeout=.4)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT id,label,created,status,input,output,hit,elapsed,cost,request_sha
                               FROM calls WHERE label GLOB ? ORDER BY created,id""", (f"play/{game}/*",))
        result = []
        for row in rows:
            if (not re.fullmatch(r"[a-f0-9]{24}", row["id"]) or not allowed_in_play(row["label"])
                    or not re.fullmatch(r"[a-f0-9]{64}", row["request_sha"])
                    or row["status"] not in ("settled", "billing_unknown", "ledger_settlement_error",
                                              "local_write_error", "pending")):
                raise Invalid(_BAD)
            call = dict(row)
            cost = call.pop("cost")
            call["upper_cny"] = None if cost is None else cost / UNIT
            result.append(call)
        return result


def _local_calls(home, game, games=(), *, remote=False, direct=False):
    """Local request index. Distinguish paid token receipts from offline roles."""
    index = home/"games"/game/"relay"
    result=[]
    for file in _names(index,r"[a-f0-9]{24}\.json"):
        rid=file[:-5]
        row,_=_load(index/file,game,games)
        folder=home/"requests"/rid
        _stat(home/"requests",directory=True)
        _stat(folder,directory=True)
        dispatch,_=_load(folder/"dispatch.json",game,games)
        if (dispatch!=row or set(row)!={"id","label","model","transport","request_sha","created"}
                or rid!=row["id"] or row["transport"]!=(DIRECT_FORMAT if direct else OPENLUX if remote else FORMAT) or not allowed_in_play(row["label"])
                or not row["label"].startswith("play/"+game+"/")):
            raise Invalid("本机接席记录与对局不符。")
        status="interrupted"
        if (folder/"failure.json").is_file():
            status="no_reply"
        if (folder/"receipt.json").is_file():
            meta,_=_load(folder/"receipt.json",game,games)
            fields={"response_sha","finish","ms"}|({"usage"} if remote else set())
            if direct:
                fields.add("upper_cny")
            elif remote and "network_ms" in meta:
                phases=meta["network_ms"]
                if (not isinstance(phases,dict) or set(phases)!={"send","wait","read"}
                        or any(type(t) is not int or t<0 for t in phases.values())):
                    raise Invalid("请求分段耗时格式异常。")
                fields.add("network_ms")
            if (status=="no_reply" or set(meta)-set(row)!=fields
                    or any(meta.get(k)!=v for k,v in row.items())):
                raise Invalid("接席回执与原请求不符。")
            row=meta
            status="settled" if direct else "metered" if remote else "local"
        result.append(dict(row,status=status,upper_cny=row.get("upper_cny") if remote else 0))
    return sorted(result,key=lambda r:(r["created"],r["id"]))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def _json(path, value):
    _write(path, (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())


def _requests(base, game, rows, root, warnings, games):
    records = [dict(row) for row in rows]
    for row in records:
        rid = row["id"]
        folder = base/"requests"/rid
        relay=row.get("transport")==FORMAT
        remote=row.get("transport") in (OPENLUX,DIRECT_FORMAT)
        if relay and row["status"]!="local":
            warnings.append(f"{rid} 本机接席中断或未交回，无付费请求。")
        elif not relay and row["status"] != ("metered" if row.get("transport")==OPENLUX else "settled"):
            warnings.append(f"{rid} 结算状态为 {row['status']}，费用未知。")
        if not folder.exists():
            warnings.append(f"{rid} 没有找到调用资料。")
            continue
        _stat(base/"requests", directory=True)
        _stat(folder, directory=True)
        names=["input.json", "output.json", "failure.json"]
        if relay or remote:
            names.append("dispatch.json")
            if row["status"] in ("local","metered","settled"):
                names.append("receipt.json")
        for name in names:
            path = folder/name
            if not path.exists():
                if (relay or remote) and name=="output.json" and row["status"] in ("local","metered","settled"):
                    raise Invalid("本机回执缺少返回正文。")
                if name == "input.json" or (name == "output.json" and row["status"] == "settled"):
                    warnings.append(f"{rid} 缺 {name}。")
                continue
            obj, data = _load(path, game, games)
            if remote and name=="output.json" and row.get("response_sha") and (
                    digest(obj)!=row["response_sha"] or obj["usage"]!=row["usage"]):
                raise Invalid("在线模型返回或用量摘要不符。")
            if relay and name in ("input.json","output.json") and (
                    obj.get("model")!=row["model"] or obj.get("transport")!=FORMAT):
                raise Invalid("本机接席记录和模型标识不符。")
            if relay and name=="output.json" and row.get("response_sha") and digest(obj)!=row["response_sha"]:
                raise Invalid("本机接席返回摘要不符。")
            if name == "input.json":
                if digest(obj) != row["request_sha"]:
                    raise Invalid("请求与用量记录不对应，请保留本机资料。")
                row["model"] = obj.get("model")
            _write(root/"requests"/rid/name, data)
    return records


def _chain(state, events, warnings):
    # A prepared event can outlive an interrupted state write. Record the
    # accepted path independently of failed attempts and abandoned siblings.
    rev, after = state["rev"], digest(state)
    chain, hashes = {}, {rev:after}
    while rev:
        entry = events.get((rev, after))
        if not entry or entry[1]["rev"] != rev-1:
            warnings.append(f"第 {rev} 版缺少匹配的操作记录。")
            break
        name, event = entry
        chain[rev] = name
        rev, after = event["rev"], event["before"]
        hashes[rev] = after
    return chain, hashes


def _prefix(state, events, chain, hashes, rev):
    """Rebuild the revision when the player opened the form, never a later prefix."""
    if type(rev) is not int or rev not in hashes or len(chain) != state["rev"]:
        return None
    s = dict(state, rev=rev, stage=1, opened=False, closed=False, messages=[], turns=[],
             draws=[], votes=[], ballot=None)
    s.pop("discussion", None)
    s.pop("announcements", None)
    if "checkpoints" in s:
        prior=[stamp for stamp in s.pop("checkpoints") if stamp<=rev]
        if prior:
            s["checkpoints"]=prior
    for n in range(1, rev+1):
        _, event = events[n, hashes[n]]
        op = event["type"]
        if op == "open_book":
            s["discussion"] = state["discussion"]
        if op in ("start", "next"):
            s["opened"] = True
            s["stage"] += op == "next"
        if "dealt" in event:
            s["draws"] = state["draws"][:event["dealt"]]
        if "message" in event:
            s["messages"].append(event["message"])
        if "turn" in event:
            s["turns"].append(event["turn"])
        if op == "solve":
            s["ballot"] = state["ballot"]
            s["closed"] = state["mode"] == "practice"
        if "vote" in event:
            s["votes"].append(event["vote"])
            s["closed"] = n == state["rev"] and state["closed"]
    announcements = [a for a in state.get("announcements", []) if a["stage"] <= s["stage"]]
    if announcements:
        s["announcements"] = announcements
    return s if digest(s) == hashes[rev] else None


def _game(folder, base, root, release, games):
    game = folder.name
    session, _ = _load(folder/"session.json", game, games)
    if session.get("release") != release:
        return None
    if session.get("game_id") != game:
        raise Invalid("局号与开局记录不符，未导出。")
    # Reuse the game's cross-process mutex while reading an existing table.
    # A newly created, untouched game need not have a mutex database yet.
    if (folder/"busy.sqlite3").exists():
        _stat(folder/"busy.sqlite3")
        lock = acquire(folder)
    else:
        lock = nullcontext()
    with lock:
        return _save_game(folder, base, root, session, games)


def _save_game(folder, base, root, session, games):
    game = folder.name
    files = _inventory(folder)
    out = root/"games"/game
    warnings, feedback, events, receipts, failures = [], [], {}, set(), 0
    required = ("session.json", "script.json", "state.json")
    records = {}
    for name in files:
        obj, data = _load(folder/name, game, games)
        _write(out/name, data)
        if name in required or name == "archive.json":
            records[name] = obj
        elif name.startswith("feedback/"):
            if obj.get("game_id", game) != game or obj["edition"] != session["edition"]:
                raise Invalid("反馈和原局不匹配，已停止导出。")
            feedback.append(dict(id=Path(name).stem, game_id=game, opened_rev=obj.get("opened_rev"),
                                 rev=obj["rev"], stage=obj["stage"],
                                 time=obj["time"], category=obj["category"], note=obj["note"],
                                 message=(obj.get("ref") or {}).get("key")))
            if "rating" in obj:
                from .store import trial_rating
                feedback[-1]["rating"]=trial_rating(obj["rating"])
        elif name.endswith("/prepared.json"):
            k=(obj["new_rev"], obj["after"])
            if k in events:
                raise Invalid("存在相同末态的多个操作，无法确认归属。")
            events[k] = (name.split("/")[1], obj)
        elif name.endswith("/failure.json"):
            failures += 1
            receipts.update(c["id"] for c in obj.get("calls", []))
    case, state = records["script.json"], records["state.json"]
    direct=state.get("transport")=="deepseek"
    remote=direct or state.get("transport")=="openlux"
    relay=remote or state.get("transport")=="relay"
    if relay or state.get("transport")=="practice":
        base=folder.parent.parent
        def calls(home, game):
            return _local_calls(home,game,games,remote=remote,direct=direct)
    else:
        calls=_calls
    rows=calls(base,game)
    if (records["session.json"] != session or not same_script(case, state)
            or any(state[k] != session[k] for k in ("case","human","edition","mode"))
            or ("archive.json" in records and records["archive.json"]["game_id"] != game)):
        raise Invalid("开局、剧本和存档版本不一致，未导出。")
    chain, hashes = _chain(state, events, warnings)
    for item in feedback:
        key, rev, opened = item["id"], item["rev"], item["opened_rev"]
        if opened is not None and opened != rev:
            before = _prefix(state, events, chain, hashes, opened)
            if before is None or opened > rev:
                warnings.append(f"反馈 {key} 无法复原打开面板时的状态。")
            else:
                item["opened_snapshot"] = f"opened/{key}.json"
                _json(out/item["opened_snapshot"], before)
        path = out/"snapshots"/(key+".json")
        if not path.exists():
            warnings.append(f"反馈 {key} 无独立快照，可按操作记录核对。")
            continue
        snap, _ = _load(path, game, games)
        if snap["rev"] != rev or not same_script(case, snap) or digest(snap) != hashes.get(rev):
            warnings.append(f"反馈 {key} 的快照与已保存操作不匹配。")
        item["snapshot"] = f"snapshots/{key}.json"
        if opened == rev:
            item["opened_snapshot"] = item["snapshot"]
    for turn in state["turns"] + state["votes"]:
        receipts.update(c["id"] for c in turn.get("calls", []))
    missing = receipts - {r["id"] for r in rows}
    if missing:
        if relay:
            raise Invalid("原局中的回执缺少匹配的接席记录。")
        warnings.append(f"{len(missing)} 条调用回执没有匹配的用量记录。")
    _json(out/"calls.json", _requests(base, game, rows, root, warnings,games))
    _json(out/"accepted.json", dict(sorted(chain.items())))
    if _inventory(folder) != files or calls(base, game) != rows:
        raise Invalid(_BUSY)
    return dict(session, title=case["title"], stage=state["stage"], rev=state["rev"],
                transport=state.get("transport",""),model=state.get("table_model",""),
                archived="archive.json" in records, closed=state["closed"],
                messages=len(state["messages"]), calls=len(rows), failures=failures,
                feedback=sorted(feedback,key=lambda x:x["time"]), warnings=warnings)


def _index(root, games, release, now):
    from .common import read_json
    from .game import player_key
    notes = sum(len(g["feedback"]) for g in games)
    warnings = sum(len(g["warnings"]) for g in games)
    _json(root/"index.json", dict(format=1, release=release, exported=now.isoformat(),
                                  games=games, feedback_count=notes, warning_count=warnings))
    lines = ["剧本杀 Agent · 本机试玩记录", f"存档格式 {release}　共 {len(games)} 局　{notes} 条反馈　{warnings} 项待核对",
             "资料包含公私聊、角色秘密、主持答疑与模型请求，可能剧透。只在本人同意后供课程组内复核。",
             "未填写反馈的对局也在这里。个人浏览器笔记、书签和草稿不会随附。", ""]
    for g in games:
        status = ("已归档" if g["archived"] else "已结案" if g["closed"] else "进行中")
        lines.append(f"{g['game_id'][:12]}　{g.get('game_release','')}　《{g['title']}》{g['human']}　{g['model'] or g['mode']}　{status}　"
                     f"{g['messages']} 条消息　{len(g['feedback'])} 条反馈　{g['failures']} 次未完成操作")
        for f in g["feedback"]:
            if score:=f.get("rating"):
                lines.append(f"  {score['code']}　主动补充 {score['initiative']}　自然接话 {score['natural']}　带队负担 {score['burden']}（越低越好）")
            lines.append(f"  打开 r{f['opened_rev'] if f['opened_rev'] is not None else '?'} → 提交 r{f['rev']}"
                         + f" · {f['message'] or '全局'} · {f['category']}　"
                         + " ".join(f["note"].splitlines()))
        lines.extend("  待核对　"+w for w in g["warnings"])
        folder=root/"games"/g["game_id"]
        dialogue=[g["title"]+" · "+g["human"]+" · "+g["game_id"],
                  "含公私聊。小旗紧跟对应发言，整局意见在末尾。原始数据及附件以同目录 JSON 为准。"]
        def flags(key):
            for f in g["feedback"]:
                if f["message"]==key:
                    dialogue.append(f"    ★ {f['category']} · {f['note']} 〔r{f['rev']}〕")
        for m in read_json(folder/"state.json")["messages"]:
            key=player_key(m,g["human"])
            channel="私聊" if m["peer"] else "全桌"
            refs=(" → "+m["target"] if m["target"] else "")+(" · 引用 "+m["quote"] if m["quote"] else "")
            dialogue.extend(["",f"第 {m['stage']} 轮 · {channel} {key}　{m['actor']}{refs}",m["text"]])
            flags(key)
        dialogue.extend(["","整局意见"])
        flags(None)
        _write(folder/"对话与反馈.txt","\r\n".join(dialogue).encode("utf-8-sig"))
    lines.extend(["", "索引见 index.json。在 games 下按局号查找「对话与反馈.txt」，小旗紧跟对应发言。",
                  "feedback 和 snapshots 的同名文件分别记录反馈及提交时的对局。state.json 是最后保存的状态。",
                  "若打开反馈面板后又有新发言，opened 中另存打开时的状态。index.json 标明两个版本。",
                  "accepted.json 按版本号指向 events 下的已生效操作。host 下记录主持答疑及提示进度。",
                  "calls.json 列出本局请求。按 id 到 requests 下查输入、返回和失败证据。"])
    _write(root/"先看这里.txt", "\r\n".join(lines).encode("utf-8-sig"))
    hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted(root.rglob("*")) if p.is_file()}
    _json(root/"manifest.json", dict(algorithm="SHA-256", files=hashes))


def export_bundle(runtime, destination, *, release=VERSION):
    """Publish a fresh folder atomically. No network, credentials, browser state or previous exports."""
    runtime, destination = Path(runtime).absolute(), Path(destination).absolute()
    now = datetime.now().astimezone()
    try:
        destination.mkdir(exist_ok=True, parents=True)
        _stat(destination, directory=True)
        if not (runtime/"games").exists():
            raise Invalid("未找到试玩记录，请先开一局。")
        _stat(runtime, directory=True)
        result = destination / ("试玩反馈-"+now.strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(3))
        with TemporaryDirectory(dir=destination, prefix=".tmp-") as tmp:
            root = Path(tmp)/"ready"
            games = []
            all_games=frozenset(_names(runtime/"games",r"[0-9a-f]{28}"))
            for name in sorted(all_games):
                folder = runtime/"games"/name
                _stat(folder, directory=True)
                if (folder/"session.json").exists():
                    item = _game(folder, runtime/ROUND, root, release,all_games)
                    if item:
                        games.append(item)
            if not games:
                raise Invalid("未找到本版试玩记录，请先开一局。")
            if frozenset(_names(runtime/"games",r"[0-9a-f]{28}"))!=all_games:
                raise Invalid(_BUSY)
            _index(root, sorted(games, key=lambda x:x["created"]), release, now)
            if release==VERSION:
                # The copied return must also work without access to its source
                # directory. Never publish an internally contradictory index.
                from audit.history import History
                for item in games:
                    h=History(root/"games"/item["game_id"])
                    list(h.feedback())
            root.rename(result)
        return result
    except Invalid:
        raise
    except sqlite3.Error:
        raise Invalid("调用记录暂时无法读取，请等回复完成后再导出。") from None
    except (OSError, KeyError, ValueError, TypeError):
        raise Invalid("导出未完成。请确认文件夹可写且对局资料齐全，保留原目录。") from None


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description="在本机导出 v4 的指定试玩目录，含私聊和角色秘密。")
    p.add_argument("--run",help="与启动参数相同，省略时只导出默认桌")
    args=p.parse_args()
    if args.run is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,60}",args.run):
        p.error("试玩目录名不符")
    home=RUNTIME/"runs"/args.run if args.run else RUNTIME
    try:
        print(export_bundle(home,RUNTIME/"returns"))
    except Invalid as exc:
        p.error(str(exc))
