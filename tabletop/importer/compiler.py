"""Compile attributed UTF-8 Markdown/text files without paraphrasing the script."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re

from .barriers import READ_GATE, classify_heading

KINDS = frozenset(("role_memory", "role_rule", "public_fact", "public_statement", "clue", "host_truth"))
ROLE_KINDS = frozenset(("role_memory", "role_rule"))
PUBLIC_KINDS = frozenset(("public_fact", "public_statement"))
AUTO_KINDS = {"公共背景": "public_fact", "公开说法": "public_statement", "主持人真相": "host_truth"}
RULE_HEADINGS = {"任务", "角色任务", "任务目标", "你的任务", "规则", "角色规则", "披露规则", "发言规则", "保密规则", "游戏约定"}
MEMORY_HEADINGS = {"个人记忆", "角色记忆", "你的记忆", "个人经历", "你的经历", "人物背景"}
STAGE_HEADING = re.compile(r"第[一二三四五六七八九十百零两0-9]+(?:幕|轮|阶段)")
DIRECTIVE_CUE = re.compile(r"可以|不得|务必|不能|不许|不要|只许|只准|必须|须要|禁止")
MARKDOWN_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*$")
TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}


def _name(value, field):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{field} 需要非空名称，前后不能带空格")
    return value


def _names(values, field, *, allow_empty=False):
    if not isinstance(values, (list, tuple)) or (not values and not allow_empty):
        raise ValueError(f"{field} 需要名称列表")
    result = [_name(v, field) for v in values]
    if len(set(result)) != len(result):
        raise ValueError(f"{field} 包含重复名称")
    return result


def _relative_path(value):
    value = _name(value, "材料相对路径")
    if "\\" in value or PureWindowsPath(value).drive or any(p in {"", ".", ".."} for p in value.split("/")):
        raise ValueError(f"材料路径须为目录内的相对路径，分隔符用 /：{value}")
    return value


def make_source(path, line_start, line_end, text, kind, audience, stage):
    """Create a verbatim passage; line numbers are 1-based and inclusive."""
    path = _relative_path(path)
    if type(line_start) is not int or type(line_end) is not int or not 1 <= line_start <= line_end:
        raise ValueError(f"{path} 的引用行号无效")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{path}:{line_start} 的原文为空")
    if kind not in KINDS:
        raise ValueError(f"未知材料类型 {kind!r}")
    audience = _names(audience, "可见角色", allow_empty=kind == "host_truth")
    if kind == "host_truth" and audience:
        raise ValueError("主持人材料不能发送给角色")
    stage = _name(stage, "材料阶段")
    identity = json.dumps([path, line_start, line_end, text, kind, sorted(audience), stage],
                          ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {"id": "s-" + hashlib.sha256(identity).hexdigest()[:20], "kind": kind, "text": text,
            "path": path, "line_start": line_start, "line_end": line_end, "audience": audience, "stage": stage}


def make_pack(title, roles, stages, sources, warnings=()):
    """Validate passage types, role names and release stages before any role can read."""
    roles, stages = _names(roles, "角色"), _names(stages, "阶段")
    if "host" in roles:
        raise ValueError("host 已保留给主持人")
    ids = set()
    cleaned = []
    for row in sources:
        source = make_source(**{k: row[k] for k in ("path", "line_start", "line_end", "text", "kind", "audience", "stage")})
        if source["id"] != row["id"] or source["id"] in ids:
            raise ValueError(f"材料编号重复或与出处不符：{row['id']}")
        if not set(source["audience"]) <= set(roles) or source["stage"] not in stages:
            raise ValueError(f"未知角色或阶段：{source['path']}")
        if source["kind"] in PUBLIC_KINDS and set(source["audience"]) != set(roles):
            raise ValueError(f"公开材料须对全部角色可见：{source['path']}")
        ids.add(source["id"])
        cleaned.append({**row, **source})
    if not cleaned:
        raise ValueError("剧本没有可编译的原文")
    return {"schema_version": "casepack/1", "title": _name(title, "剧名"), "roles": roles, "stages": stages,
            "sources": cleaned, "warnings": list(warnings)}


def visible_sources(case, role, stage):
    """Select sources released to this role by the named stage; chronology is host-controlled."""
    if role not in case["roles"] or stage not in case["stages"]:
        raise ValueError("未知角色或阶段")
    available = set(case["stages"][:case["stages"].index(stage) + 1])
    return [r for r in case["sources"] if r["kind"] != "host_truth" and role in r["audience"] and r["stage"] in available]


def _inventory(root):
    files = {}
    def raise_error(error):
        raise error
    for directory, folders, names in os.walk(root, onerror=raise_error, followlinks=False):
        for name in sorted(folders + names):
            path = Path(directory) / name
            if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                raise ValueError(f"请直接提供材料，目录中含链接：{path.relative_to(root)}")
            if name in names:
                relative = path.relative_to(root).as_posix()
                _relative_path(relative)
                if not path.is_file():
                    raise ValueError(f"材料必须是普通文件：{relative}")
                files[relative] = path
    return files


def _auto_manifest(root, paths):
    roles, files, unknown = [], [], []
    for path in sorted(paths):
        p = Path(path)
        if p.suffix.lower() not in TEXT_EXTENSIONS:
            unknown.append(path)
        elif len(p.parts) == 2 and p.parts[0] == "角色":
            roles.append(p.stem)
            files.append({"path": path, "kind": "role_memory", "role": p.stem})
        elif len(p.parts) == 1 and p.stem in AUTO_KINDS:
            files.append({"path": path, "kind": AUTO_KINDS[p.stem]})
        else:
            unknown.append(path)
    if unknown:
        raise ValueError("文件归属或格式未指定，请添加 case.json 并声明文件或显式忽略：" + "、".join(unknown))
    return {"title": root.name, "roles": roles, "stages": ["开场"], "files": files}


def _unique_object(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError(f"清单有重复字段：{key}")
        obj[key] = val
    return obj


def _file_audience(row, roles):
    kind = row["kind"]
    if kind not in KINDS:
        raise ValueError(f"未知材料类型：{kind!r}")
    if "role" in row and "audience" in row:
        raise ValueError("同一文件只能选 role 或 audience")
    if kind == "host_truth":
        if "role" in row or row.get("audience", []) != []:
            raise ValueError("主持人真相不能分发给角色")
        return []
    if kind in PUBLIC_KINDS:
        if "role" in row or row.get("audience", "public") != "public":
            raise ValueError("公开材料的 audience 必须为 public")
        return list(roles)
    if "role" in row:
        members = [_name(row["role"], "材料归属角色")]
    elif row.get("audience") == "public" and kind == "clue":
        members = list(roles)
    else:
        members = _names(row.get("audience"), "材料可见角色")
    if not set(members) <= set(roles):
        raise ValueError(f"存在未登记的可见角色：{row['path']}")
    return members


def _heading(line, stages):
    match = MARKDOWN_HEADING.fullmatch(line)
    if match:
        return len(match[1]), re.sub(r"\s+#+$", "", match[2]).strip()
    # Standalone, unambiguous labels are also common in plain text role books.
    title = line.strip().rstrip("：:").removeprefix("【").removesuffix("】")
    key = re.split(r"[：:·—\s]+", title, maxsplit=1)[0]
    if (title in RULE_HEADINGS | MEMORY_HEADINGS | set(stages)
            or classify_heading(line) or STAGE_HEADING.fullmatch(key)):
        return 2, title
    return None


def _section_kinds(row):
    mapping = row.get("section_kinds", {})
    if not isinstance(mapping, dict):
        raise ValueError("section_kinds 需要原文标题到材料类型的映射")
    if mapping and row["kind"] not in ROLE_KINDS:
        raise ValueError("section_kinds 只适用于角色文件")
    for title, kind in mapping.items():
        _name(title, "原文标题")
        if not isinstance(kind, str) or kind not in ROLE_KINDS:
            raise ValueError("标题映射只能在 role_memory 和 role_rule 之间指定材料类型")
    return mapping


def _check_page_gates(path, text):
    lines = text.splitlines()
    last_line = next((n for n in range(len(lines) - 1, -1, -1) if lines[n].strip()), -1)
    for i, line in enumerate(lines):
        gate = READ_GATE.search(line)
        if gate is None:
            continue
        # A terminal "请勿翻到下一页。" adds no new material. Same-line answer
        # text after a gate is also blocked, including flattened OCR layouts.
        tail = line[gate.end():].strip()
        if i < last_line or not re.fullmatch(r"(?:下一页|下一幕)?[\s。！!.）)】\]*_]*", tail):
            raise ValueError(f"{path}:{i + 1} 禁翻提示后仍有材料。请按禁翻位置另存、指定发放阶段，或使用混排材料行级审查入口")


def _fact_quotes(path, values, paragraphs, content, base_kind):
    if not values:
        return []
    if base_kind not in ROLE_KINDS:
        raise ValueError("fact_quotes 只适用于角色文件")
    result = []
    for quote in values:
        first = content.find(quote)
        if first < 0 or content.find(quote, first + 1) >= 0:
            raise ValueError(f"{path} 的事实引文需要在原文件中逐字且唯一匹配")
        parent = next((p for p in paragraphs if quote in p["text"]), None)
        if parent is None or parent["kind"] != "role_rule":
            raise ValueError(f"{path} 的事实引文必须全部位于本角色单个规则段内")
        offset = parent["text"].index(quote)
        before = parent["text"][:offset]
        line_start = parent["line_start"] + len(re.findall(r"\r\n|\r|\n", before))
        line_end = line_start + len(re.findall(r"\r\n|\r|\n", quote))
        source = make_source(path, line_start, line_end, quote, "role_memory", parent["audience"], parent["stage"])
        source["fact_quote_of"] = {"source_id": parent["id"], "start": offset, "end": offset + len(quote)}
        if "headings" in parent:
            source["headings"] = parent["headings"]
        result.append(source)
    return result


def _passages(path, text, base_kind, base_audience, base_stage, stages, section_kinds):
    # Split only at physical lines and blank paragraphs; CRLF is preserved inside a quoted passage.
    lines = text.splitlines(keepends=True)
    headers = []
    paragraph = []
    start = None
    active_stage = base_stage
    host_only = base_kind == "host_truth"
    matched = set()
    used = set()

    def segment():
        kind, audience = ("host_truth", []) if host_only else (base_kind, base_audience)
        override = None
        for _, title, number, _ in headers:
            key = re.split(r"[：:·—\s]+", title, maxsplit=1)[0]
            if kind in ROLE_KINDS:
                if title in section_kinds:
                    kind = section_kinds[title]
                    override = {"heading": title, "line": number}
                elif title in RULE_HEADINGS or key in RULE_HEADINGS:
                    kind, override = "role_rule", None
                elif title in MEMORY_HEADINGS or key in MEMORY_HEADINGS:
                    kind, override = "role_memory", None
        source = make_source(path, start, start + len(paragraph) - 1, "".join(paragraph).rstrip("\r\n"), kind, audience, active_stage)
        if headers:
            source["headings"] = [{"line": number, "text": title, "raw": raw} for _, title, number, raw in headers]
        if override is not None:
            source["kind_override"] = override
            used.add(override["heading"])
        return source

    for i, line in enumerate(lines, 1):
        body = line.rstrip("\r\n")
        header = _heading(body, stages)
        if header or not body.strip():
            if paragraph:
                yield segment()
                paragraph = []
            if header:
                depth, title = header
                # A sibling Markdown heading or a plain-text section cannot reopen a
                # future act early, or switch a host appendix back to player-visible.
                key = re.split(r"[：:·—\s]+", title, maxsplit=1)[0]
                boundary = classify_heading(body)
                own_private_section = (base_kind in ROLE_KINDS and len(base_audience) == 1
                                       and title in {"私人", "私密", "私人材料", "私密材料"})
                if boundary == "restricted" and not host_only and not own_private_section:
                    raise ValueError(f"{path}:{i} 局部标题限制读者；请拆分后声明归属或使用行级审查入口")
                host_only = host_only or boundary == "host"
                if title in section_kinds:
                    if host_only or title in matched:
                        raise ValueError(f"{path}:{i} 的标题映射指向主持人范围或重复标题：{title}")
                    matched.add(title)
                release = title if title in stages else key
                if release in stages:
                    active_stage = stages[max(stages.index(release), stages.index(base_stage))]
                elif STAGE_HEADING.match(title):
                    raise ValueError(f"{path} 含尚未登记的阶段标题 {title}，请在 case.json 声明 stages")
                while headers and headers[-1][0] >= depth:
                    headers.pop()
                headers.append((depth, title, i, body))
        else:
            if not paragraph:
                start = i
            paragraph.append(line)
    if paragraph:
        yield segment()
    unused = set(section_kinds) - used
    if unused:
        raise ValueError(f"{path} 标题映射未匹配到有正文的唯一角色章节：" + "、".join(sorted(unused)))


def compile_case(directory):
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("请提供一个剧本材料目录")
    inventory = _inventory(root)
    if "case.json" in inventory:
        manifest = json.loads(inventory.pop("case.json").read_text("utf-8-sig"), object_pairs_hook=_unique_object)
    else:
        manifest = _auto_manifest(root, inventory)
    if not isinstance(manifest, dict) or set(manifest) - {"title", "roles", "stages", "files", "ignore"}:
        raise ValueError("请核对 case.json 的字段名")
    roles = _names(manifest.get("roles"), "角色")
    stages = _names(manifest.get("stages", ["开场"]), "阶段")
    specs = manifest.get("files")
    if not isinstance(specs, list) or not specs:
        raise ValueError("清单需要至少一个文件")
    ignored = {_relative_path(p) for p in _names(manifest.get("ignore", []), "忽略清单", allow_empty=True)}
    declared = set()
    sources = []
    for row in specs:
        if not isinstance(row, dict) or not {"path", "kind"} <= set(row) or set(row) - {"path","kind","role","audience","stage","section_kinds","fact_quotes"}:
            raise ValueError("请核对 files 中每个材料项的字段名")
        path = _relative_path(row["path"])
        if path not in inventory or path in declared | ignored or Path(path).suffix.lower() not in TEXT_EXTENSIONS:
            raise ValueError(f"材料不存在、重复或格式不支持：{path}")
        stage = row.get("stage", stages[0])
        if stage not in stages:
            raise ValueError(f"{path} 的发布阶段未登记")
        declared.add(path)
        audience = _file_audience(row, roles)
        content = inventory[path].read_bytes().decode("utf-8-sig")
        if row["kind"] != "host_truth":
            _check_page_gates(path, content)
        paragraphs = list(_passages(path, content, row["kind"], audience, stage, stages, _section_kinds(row)))
        if not paragraphs:
            raise ValueError(f"材料文件没有正文段落：{path}")
        sources.extend(paragraphs)
        quotes = _names(row.get("fact_quotes", []), "事实引文", allow_empty=True)
        sources.extend(_fact_quotes(path, quotes, paragraphs, content, row["kind"]))
    disagreement = set(inventory) ^ (declared | ignored)
    if disagreement:
        raise ValueError("请核对未声明或缺失的文件：" + "、".join(sorted(disagreement)))
    warnings = [f"清单明确忽略 {path}" for path in sorted(ignored)]
    for r in sources:
        if r["kind"] == "role_memory" and DIRECTIVE_CUE.search(r["text"]):
            warnings.append(f"{r['path']}:{r['line_start']}-{r['line_end']} 含义务或许可措辞；正文保留，材料类型待主持人核对")
    return make_pack(manifest.get("title", root.name), roles, stages, sources, warnings)
