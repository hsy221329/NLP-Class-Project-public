"""Local role transport for protocol-limited playtests.

No network, provider SDK, account, key or billing state. A worker receives one
system message and *only* the seat packet. This is protocol isolation, not an
OS sandbox. An unanswered request fails rather than substituting a character.
"""
from __future__ import annotations

from pathlib import Path
import re
import secrets
import time

from .common import Invalid, compact, digest, read_json, save_json

FORMAT = "role-relay/1"


def envelope(model, system, packet, *, maximum, temperature, thinking=False):
    return dict(transport=FORMAT, model=model, maximum=maximum, temperature=temperature,
                thinking=thinking, messages=[dict(role="system", content=system),
                                             dict(role="user", content=compact(packet))])


class LocalRoles:
    local_roles = True

    def __init__(self, directory, respond=None, *, model="Codex · 独立席位", timeout=420):
        self.directory = Path(directory)
        self.model = model
        self.respond = respond
        self.timeout = timeout

    def ask(self, label, system, packet, *, maximum=640, temperature=.5, thinking=False):
        match = re.fullmatch(r"play/([a-f0-9]{28})/[0-9]+-[0-9a-f]+/(plan|ballot)/[12]", label)
        if not match or not packet.get("you"):
            raise Invalid("本地接席只处理角色发言和独立投票。")
        request = envelope(self.model, system, packet, maximum=maximum,
                           temperature=temperature, thinking=thinking)
        rid = secrets.token_hex(12)
        folder = self.directory / "requests" / rid
        save_json(folder / "input.json", request, create=True)
        base = dict(id=rid, label=label, model=self.model, transport=FORMAT,
                    request_sha=digest(request), created=time.time())
        save_json(folder / "dispatch.json", base, create=True)
        # Bind even unanswered requests to their own game, without scanning
        # other seats or opening the metered transport's ledger on export.
        game = self.directory / "games" / match[1]
        if game.is_dir():
            save_json(game / "relay" / (rid+".json"), base, create=True)
        start = time.monotonic()
        try:
            if self.respond:
                raw = self.respond(request["messages"])
            else:
                raw = self._receive(match[1], rid, request, packet)
            if not isinstance(raw, str):
                raise Invalid("本地席位未返回原始文本。")
            result = dict(model=self.model, transport=FORMAT, content=raw, finish="stop")
            save_json(folder / "output.json", result, create=True)
        except Exception as exc:
            save_json(folder / "failure.json", dict(error=type(exc).__name__), create=True)
            raise Invalid("本地席位没有及时交回回复。已保留上一条发言，可以重试。") from None
        meta = dict(base, response_sha=digest(result), finish=result["finish"],
                    ms=round((time.monotonic() - start) * 1000))
        save_json(folder / "receipt.json", meta, create=True)
        return raw, meta

    def _receive(self, game_id, rid, request, packet):
        # Different games and whisper pairs get different inboxes even for the
        # same speaker. No other actor's notes or decision metadata goes here.
        chamber = [packet["you"], sorted(packet["hearers"]) if packet.get("private") else []]
        room = digest([game_id, chamber])[:16]
        box = self.directory / "seats" / room
        prompt = box / (rid + ".ask.json")
        answer = box / (rid + ".reply.json")
        save_json(prompt, dict(id=rid, messages=request["messages"]), create=True)
        print("接席", room, rid, packet["you"], "两人" if chamber[1] else "全桌", flush=True)
        stop = time.monotonic() + self.timeout
        try:
            while time.monotonic() < stop:
                if answer.exists():
                    item = read_json(answer)
                    if item.get("id") != rid:
                        raise Invalid("本次回复缺少对应编号。")
                    return item["content"]
                time.sleep(.25)
            raise TimeoutError
        finally:
            save_json(box / (rid + ".end.json"), dict(id=rid), create=True)
