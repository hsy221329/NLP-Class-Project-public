"""Explicit rehearsal mode: only play author-approved lines. No language-model scores or fake votes."""
from __future__ import annotations

from .retrieval import affinity


def rehearse(case,view):
    lines=case["roles"][view.seat].get("practice",{}).get(str(view.stage),[])
    spoken=[m["text"] for m in view.channel if m["actor"]==view.seat]
    if not lines:
        lines=["这件事我还没想明白。你先说说自己的发现吧。","我想再听听其他人的说法。"]
    query=view.last["text"] if view.last else ""
    text=max(lines,key=lambda t:(-spoken.count(t),affinity(t,query)))
    return dict(seat=view.seat,peer=view.peer,stage=view.stage,kind="practice",calls=[],
                plan=dict(to="",using=[],view="",move="演练"),text=text)
