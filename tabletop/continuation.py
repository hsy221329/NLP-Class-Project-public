"""Project an existing quick table into a new edition without replaying its actors."""
from copy import deepcopy

from .cases import require
from .common import digest
from .edition import EARLY_QUICK
from .game import observe,phase,same_script
from .view import material


def _page_map(before,after):
    # IDs are seat-local positions. Adding a private page or a public release
    # moves them. Never correlate two different seats, or match by title alone.
    def key(row):
        return digest({k:v for k,v in row.items() if k!="id"})
    current={}
    for row in after:
        current.setdefault(key(row),[]).append(row["id"])
    links={}
    for row in before:
        options=current.get(key(row),[])
        require(len(options)==1,"旧记录在新版中没有唯一对应页。")
        links[row["id"]]=options[0]
    return links


def project_copy(old,source,book,empty):
    """The source remains the only authority on past calls and original page IDs."""
    require(same_script(old,source) and same_script(book,empty) and not empty["rev"]
            and not empty["messages"] and not empty["turns"] and not empty["opened"]
            and source["edition"]==EARLY_QUICK and book["id"]=="july21"
            and source["stage"]==2 and phase(old,source)=="talk"
            and not source["draws"] and not source.get("checkpoints")
            and source["edition"]!=empty["edition"],"仅支持从旧快速版第二轮复制到新版空桌。")
    require(all(source.get(k)==empty.get(k) for k in (
        "case","human","mode","seats","transport","table_model","round_tasks","agent_engine")),
        "原桌与新桌的席位、玩法或模型不一致。")
    state=deepcopy(empty)
    state.update(stage=source["stage"],opened=True,rev=source["rev"]+1)
    for k in ("messages","discussion","announcements"):
        state[k]=deepcopy(source[k])
    maps={s:_page_map(material(old,source,s,include_scans=True),
                      material(book,state,s,include_scans=True)) for s in source["seats"]}
    for t in source["turns"]:
        links=maps[t["seat"]]
        def translate(key):
            if key.startswith(("B","F")):
                return links[key]
            return key
        plan=deepcopy(t["plan"])
        for k in ("using","based","skipped","withheld","passed"):
            if k in plan:
                plan[k]=[translate(v) for v in plan[k]]
        for u in plan["units"]:
            u["refs"]=[translate(v) for v in u["refs"]]
        for doc in plan.get("documents",[]):
            doc["ref"]=links[doc["ref"]]
        for q in plan.get("quote_links",[]):
            q["页"]=links[q["页"]]
        # Keep only state needed for future dialogue, not a synthetic request.
        row={k:deepcopy(t[k]) for k in ("id","stage","peer","seat","text","selection")}
        routing={k:deepcopy(t["input"][k]) for k in ("delivery","reply") if k in t["input"]}
        state["turns"].append(dict(row,kind="inherited",plan=plan,input=routing,calls=[]))
    require(observe(book,state)["messages"]==observe(old,source)["messages"],
            "复制前后的本席发言或附件不一致。")
    return state
