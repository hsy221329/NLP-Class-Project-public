"""Private reading overlays. Do not add these pages to any agent or action history."""
import re

from .common import read_json
from .cases import scan_key
from .publication import statement_scans


def overlays(root, state, case, visible, *, warmup):
    # The host has already verified this saved edition. Bind the rendering to
    # that edition AND to the ticket owner's role; never use client page paths.
    edition = state.get("edition")
    if warmup or not scan_key(edition):
        return {}
    path = root / (edition + ".json")
    if not path.is_file():
        return {}
    # A role-book overlay can never replace an F release or unlock a future
    # chapter by giving it an appendix title. Text and JPEG use this same list.
    size = len(case["roles"][state["human"]]["book"])
    host_scans = statement_scans(case)
    result = {}
    for key, page in read_json(path).get(state["human"], {}).items():
        if (not re.fullmatch(r"B[1-9][0-9]*", key) or not isinstance(page, dict)
                or set(page) - {"page", "text", "bold", "scan", "title"}
                or not {"page", "text", "bold", "scan"} <= page.keys()
                or not scan_key(page["scan"]) or page["scan"] in host_scans):
            continue
        if "title" in page:
            if state["stage"] < 1 or key in visible or int(key[1:]) <= size:
                continue
        elif key not in visible:
            continue
        result[key] = page
    return result


def decorate(root, state, view, case):
    rows = {p["id"]: p for p in view["materials"]}
    extra = overlays(root, state, case, rows, warmup=view["phase"]=="warmup")
    for key, source in extra.items():
        if "title" in source:
            page = dict(id=key, kind="memory", title=source["title"], owner=state["human"],
                        stage=1, ref=f'{state["human"]} · 原本第 {source["page"]} 页', appendix=True)
            view["materials"].append(page)
        else:
            page = rows[key]
        page.update(facsimile=True, scan=True, bold=source["bold"], text=source["text"])
