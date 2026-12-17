"""Shared file and input primitives. Local run files never go under the web root."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import time

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
PORTABLE = False
LIBRARY = ROOT
ORIGINALS = RUNTIME/"originals"


class Invalid(ValueError):
    """A message that can be shown verbatim to a player."""


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def unique_keys(pairs):
    result = {}
    for key, val in pairs:
        if key in result:
            raise ValueError("JSON 键重复")
        result[key] = val
    return result


def read_json(path: Path):
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique_keys)


def save_json(path: Path, data, *, pretty=False, create=False):
    """Atomic on a single volume. When create=True never replace a previous run."""
    path.parent.mkdir(exist_ok=True, parents=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) if pretty else compact(data)
    tmp = path.with_suffix("." + secrets.token_hex(12) + ".tmp")
    try:
        with tmp.open("x", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
            f.flush()
            os.fsync(f.fileno())
        if create:
            os.link(tmp, path)
        else:
            # Windows readers can momentarily hold the destination open across rename.
            for attempt in range(7):
                try:
                    os.replace(tmp, path)
                    break
                except PermissionError:
                    if attempt==6:
                        raise
                    time.sleep(.008*2**attempt)
    finally:
        tmp.unlink(missing_ok=True)


def bounded(value, length, *, empty=False) -> str:
    if not isinstance(value, str) or len(value) > length or ("\0" in value) or (not empty and not value.strip()):
        raise Invalid(f"请检查输入内容，限 {length} 字。")
    try:
        value.encode()
    except UnicodeError:
        raise Invalid("文字编码不完整。") from None
    return value.strip()
