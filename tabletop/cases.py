"""Canonical play format. Only this module and the host read full case files."""
from __future__ import annotations

from pathlib import Path
import re

from .common import LIBRARY, digest, read_json
from .deal import remaining_feasible
from .importer import compile_case
from .publication import corrections_for, ordinary_page, release_rule, statement_scans

CASES = LIBRARY / "examples"
ID = re.compile(r"^[a-z][a-z0-9_-]{0,48}$")
RECONSTRUCTION = "reconstruction-v1"
ROLE_SHEET = "role-sheet-v1"
SHEETS = (RECONSTRUCTION, ROLE_SHEET)
BOOK_KINDS = ("memory", "rule")
SOURCE_KINDS = ("public", "statement", "clue")


def scan_key(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def string(value, limit=8000):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit and "\x00" not in value


def names(arr, options):
    return isinstance(arr, list) and bool(arr) and all(x in options for x in arr) and len(set(arr)) == len(arr)


def validate(case):
    from .agent.rules import validate_case

    require(isinstance(case, dict) and case.get("format") == 3, "需要 format 3 案件")
    require(ID.fullmatch(case["id"]), "案件代号应为小写英文开头")
    for field in ("title", "summary", "question"):
        require(string(case[field], 900), f"缺少或过长的 {field}")
    roles, stages = case["roles"], case["stages"]
    require(isinstance(roles, dict) and 2 <= len(roles) <= 12, "角色数应在 2 到 12 之间")
    require(isinstance(stages, list) and 1 <= len(stages) <= 15, "需要 1 到 15 幕")
    require(len({s["name"] for s in stages}) == len(stages), "各幕不能重名")

    def in_range(n):
        return type(n) is int and 1 <= n <= len(stages)

    require(all(string(r, 18) and r == r.strip() and
                re.fullmatch(r"[\w· .-]+", r) and r not in {"__proto__", "constructor", "prototype"}
                for r in roles), "角色名只使用中英文、数字、点、空格和短横线")
    require(isinstance(case["releases"], list), "缺少发放表")
    host_scans = statement_scans(case)
    for seat, role in roles.items():
        require(string(role["tag"], 50) and string(role["voice"], 260), f"{seat} 缺少公开身份或扮演提示")
        require(isinstance(role["book"], list) and any(p["stage"] == 1 for p in role["book"]),
                f"{seat} 首幕需要角色页")
        for p in role["book"]:
            require(in_range(p["stage"]) and p["kind"] in BOOK_KINDS and string(p["text"])
                    and string(p["title"], 90) and string(p["ref"], 250), f"{seat} 角色页无效")
            require("scan" not in p or scan_key(p["scan"]), f"{seat} 角色页原图编号无效")
            require(ordinary_page(p,host_scans), "主持页应按发放表授权，不能混入角色页。")
        for guard in role.get("locks", []):
            require(set(guard) <= {"pattern","through","except_pair","label"} and
                    string(guard["pattern"], 300) and string(guard["label"], 100)
                    and in_range(guard["through"]) and
                    ("except_pair" not in guard or guard["except_pair"] in roles),
                    f"{seat} 的保密项无效")
            re.compile(guard["pattern"])
        for permission in role.get("permissions", []):
            require(set(permission) == {"scope","quote"} and string(permission["scope"],150) and
                    string(permission["quote"],150) and any(permission["quote"] in p["text"] and
                    p["kind"] == "rule" for p in role["book"]), f"{seat} 的误导许可须有规则原文")
    validate_case(case)
    corrections = corrections_for(case)
    for p in case["releases"]:
        audience = p["audience"]
        require(p["kind"] in SOURCE_KINDS and string(p["text"]) and string(p["title"], 90)
                and string(p["ref"], 250) and in_range(p["stage"]), "发放表内容无效")
        require("scan" not in p or scan_key(p["scan"]), "发放页原图编号无效")
        require("after_start" not in p or type(p["after_start"]) is bool, "after_start 应为布尔值")
        require(release_rule(p, corrections), "请核对主持材料的用途和发放时机。未注明用途的主持页须有本版原页勘误。")
        require(p["kind"]=="statement" or ordinary_page(p,host_scans), "主持原图不能作为其他材料发放。")
        require(audience == "*" or (p["kind"] == "clue" and names(audience, roles)), "发放对象无效")
    pools = case["pools"]
    require(isinstance(pools, dict) and isinstance(case["deck"],list), "缺少搜证设置")
    for pool, spec in pools.items():
        require(string(pool,40) and pool==pool.strip() and set(spec) <= {"from","exclude"}
                and in_range(spec.get("from", 1)) and
                ("exclude" not in spec or spec["exclude"] in roles), "牌堆限制无效")
    require(len({c["id"] for c in case["deck"]}) == len(case["deck"]), "线索卡代号重复")
    for card in case["deck"]:
        require(ordinary_page(card,host_scans), "主持页应按发放表授权，不能混入线索卡。")
        require(card["pool"] in pools and string(card["id"], 60) and string(card["title"], 90)
                and string(card["text"]) and string(card["ref"], 250), "线索卡内容无效")
    for i, stage in enumerate(stages, 1):
        require(string(stage["name"], 60) and string(stage["prompt"], 600), "缺少阶段标题或任务")
        order = stage.get("order", list(roles))
        require(names(order, roles) and set(order)==set(roles), "搜证次序须包含所有角色且无重复")
        used = set()
        for group in stage.get("draw", []):
            require(names(group["pools"], pools) and not used.intersection(group["pools"])
                    and type(group["count"]) is int and 1 <= group["count"] <= 30, "同一幕不可重复分组")
            used.update(group["pools"])
            for pool, cap in group.get("caps", {}).items():
                require(pool in group["pools"] and type(cap) is int and 0 <= cap <= group["count"], "区域上限无效")
    require(remaining_feasible(case, []), "牌堆不足，无法按幕分给每一席")
    options = case["options"]
    require(isinstance(options, list) and len(options) >= 2 and
            all(string(x, 80) and x==x.strip() for x in options) and
            len(set(options)) == len(options), "结案至少需要两个不重复且首尾无空白的选项")
    answer = case["answer"]
    require((answer.get("target") is None or answer["target"] in options)
            and string(answer["text"], 50000), "结案页缺少还原或目标错误")
    if case.get("response")==ROLE_SHEET:
        require(case.get("reading")!="original" and len(options)==3
                and stages[-1]["prompt"].splitlines()==options and answer.get("target") is None,
                "角色还原须对应末幕三问。")
    elif "response" in case:
        require(case["response"]==RECONSTRUCTION and case.get("reading")=="original"
                and len(options)==3 and stages[-1]["prompt"].splitlines()==options
                and answer.get("target") is None and isinstance(answer.get("chapters"),list)
                and 0<len(answer["chapters"])<=20 and all(isinstance(r,dict)
                    and set(r)=={"title","ref","text"} and string(r["title"],90)
                    and string(r["ref"],120) and string(r["text"],10000) for r in answer["chapters"]),
                "还原题和复盘章节需要与原题一一核对。")
    return case


def catalog_entry(case):
    """Allow-list only. No private titles, future stage text, card identities, or answer."""
    entry = dict(id=case["id"], title=case["title"], summary=case["summary"],
                 roles={k:v["tag"] for k,v in case["roles"].items()}, stages=len(case["stages"]),
                 duration=case.get("duration", ""), cards=len(case["deck"]),
                 genre=case.get("genre", "推理"), question=case["question"])
    if case.get("reading") == "original":
        entry["reading"] = "original"
        entry["question"] = ""
    if case.get("response") in SHEETS:
        entry["response"]=case["response"]
    return entry


def catalog(folder=CASES):
    out = []
    for path in sorted(folder.glob("*.json")):
        c = validate(read_json(path))
        require(c["id"] == path.stem, "文件名与案件代号不同")
        out.append(c)
    return {c["id"]: c for c in sorted(out, key=lambda c:c.get("order", 100))}


def table_guides(scripts, folder=CASES):
    """Optional public table rules, scoped to an exact edition. Never part of the book."""
    result = {}
    for code, case in scripts.items():
        path = folder/"guides"/(code+".json")
        if not path.is_file():
            continue
        g = read_json(path)
        edition = digest(case)
        require(isinstance(g,dict) and isinstance(g.get("editions"),list)
                and all(isinstance(k,str) and re.fullmatch("[0-9a-f]{64}",k) for k in g["editions"])
                and edition in g["editions"],
                f"{code} 的玩法说明与原册版本不一致，请重新核对。")
        require(string(g.get("goal"),90) and string(g.get("sharing"),60)
                and isinstance(g.get("rounds"),list) and len(g["rounds"])==len(case["stages"])
                and all(string(t,110) for t in g["rounds"]), "请逐轮填写公开目标。")
        require(g.get("mode") in ("standard","records-v1"),"不支持这种讨论方式。")
        if g["mode"]=="records-v1":
            require(not any(r.get("locks") or r.get("permissions") or r.get("boundaries") or r.get("objectives")
                            or any(p["kind"]=="rule" for p in r["book"]) for r in case["roles"].values()),
                    "合作读档模式不适用于带有保密或个人任务的角色本。")
        for approved in g["editions"]:
            require(approved not in result,"同一版本不能使用两份玩法说明。")
            result[approved] = {k:g[k] for k in ("goal","sharing","mode","rounds")}
        if "hosting" in g:
            # A hosting plan may contain embargoed material. Never inherit it just
            # because an older edition has the same public goals.
            from .host import validate_plan
            result[edition]["hosting"] = validate_plan(g["hosting"],case,g["mode"])
        # Keep in-progress saves on their own publication schedule. A previous
        # book is validated against its exact original guide, never the new one.
        for key in g["editions"]:
            archive=folder/"guides"/"previous"/(key+".json")
            if key==edition or not archive.is_file():
                continue
            old=read_json(archive)
            book,guide=validate(old["case"]),old["guide"]
            require(book["id"]==code and digest(book)==key and guide["mode"]==g["mode"]
                    and key in guide["editions"],"旧版原册和主持流程不匹配。")
            from .host import validate_plan
            result[key]={k:guide[k] for k in ("goal","sharing","mode","rounds")}
            result[key]["hosting"]=validate_plan(guide["hosting"],book,guide["mode"])
    return result


def from_markdown(folder: Path, code, *, question="你认为谁最值得调查？", options=None,
                  target=None, summary=None):
    """Compile the existing attributed casepack interchange format. No script-specific logic."""
    pack = compile_case(folder)
    names_ = pack["roles"]
    roles = {n:dict(tag="当事人", voice="像桌游同伴一样自然地说话。", book=[]) for n in names_}
    stages = [dict(name=n, prompt="请结合手上的材料，交流各自的发现。") for n in pack["stages"]]
    releases, solution = [], []
    for p in pack["sources"]:
        ref = f"{p['path']} L{p['line_start']}–{p['line_end']}"
        i = pack["stages"].index(p["stage"])+1
        row = dict(stage=i, ref=ref, text=p["text"], title=Path(p["path"]).stem)
        kind = p["kind"]
        if kind == "host_truth":
            solution.append(p["text"])
        elif kind in ("role_memory","role_rule"):
            require(len(p["audience"]) == 1, "个人页需单一角色")
            name = p["audience"][0]
            is_rule = kind == "role_rule"
            roles[name]["book"].append(dict(row, kind="rule" if is_rule else "memory",
                                            title="扮演约定" if is_rule else "个人经历"))
        else:
            mapped = {"public_statement":"statement", "clue":"clue","public_fact":"public"}[kind]
            audience = "*" if set(p["audience"]) == set(names_) else p["audience"]
            if kind == "public_statement":
                # The compiler has checked an explicitly public claim. It is
                # neither setup (eligible for host help) nor a verified fact.
                row["publication"] = kind
            releases.append(dict(row, kind=mapped, audience=audience))
    initial = next((s["text"] for s in releases if s["stage"]==1 and s["kind"]=="public"), "")
    case = dict(format=3,id=code,title=pack["title"],summary=summary or initial[:360], roles=roles,
                stages=stages, question=question, options=options or names_, releases=releases,
                answer=dict(target=target, text="\n\n".join(solution)),pools={},deck=[])
    return validate(case), pack["warnings"]
