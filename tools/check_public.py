"""Inspect the index or a named Git tree. Never print matching text or credentials."""
from pathlib import PurePosixPath
import re
import subprocess
import sys

DENY = re.compile(r"(?i)(?:^|/)(?:\.env[^/]*|credentials?[^/]*|secrets?[^/]*|runtime|dist|cases|originals|private|feedback|returns|raw|__pycache__)(?:/|$)|\.(?:zip|tar|gz|7z|rar|pdf|docx|exe|dll|pem|key|p12|pfx|db|sqlite3?|log|pyc|env|local\.\w+)$")
DANGER = re.compile(
    rb"(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{16,}|"
    rb"Bearer\s+[A-Za-z0-9._=-]{16,}|AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    rb"(?i:[A-Z]:[\\/]Users[\\/]|/Users/[\w.-]+/|/home/[\w.-]+/|wxid_[a-z0-9]{6,}|xwechat_files[\\/])|"
    rb"(?<![0-9a-f])(?:[0-9a-f]{28}|[0-9a-f]{24})(?![0-9a-f]))"
)


def git(*args):
    return subprocess.check_output(["git", *args])


def check(tree=None):
    rows = git("ls-tree", "-r", "-z", tree) if tree else git("ls-files", "-s", "-z")
    checked = 0
    batch = []
    for row in rows.split(b"\0"):
        if not row:
            continue
        info, path = row.split(b"\t", 1)
        name = path.decode("utf8")
        mode, b, c = info.decode("ascii").split()
        if mode not in ("100644", "100755") or DENY.search(name) or ".." in PurePosixPath(name).parts:
            raise SystemExit("禁止或需另行审核的文件 " + name)
        if not tree and c != "0":
            raise SystemExit("存在冲突 " + name)
        batch.append((name, c if tree else b))
    blobs = subprocess.run(["git", "cat-file", "--batch"], check=True, stdout=subprocess.PIPE,
                           input="".join(oid + "\n" for _,oid in batch).encode("ascii")).stdout
    pos = 0
    for name, oid in batch:
        start = blobs.index(b"\n", pos) + 1
        obj, kind, size = blobs[pos:start].decode("ascii").split()
        if kind != "blob" or obj != oid:
            raise SystemExit("对象不符 " + name)
        data = blobs[start:start+int(size)]
        pos = start + len(data) + 1
        if len(data) > 1_000_000 or b"\0" in data or DANGER.search(data) or DANGER.search(name.encode("utf8")):
            raise SystemExit("请在本机复查文件 " + name)
        data.decode("utf8")
        checked += 1
    if not checked:
        raise SystemExit("待检查清单为空")
    print("已检查", checked, "个文本文件")


if __name__ == "__main__":
    check(sys.argv[1] if len(sys.argv) > 1 else None)
