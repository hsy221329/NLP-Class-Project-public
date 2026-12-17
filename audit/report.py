"""Script-free, local HTML. Never interpolate unescaped dialogue or notes."""
from __future__ import annotations

from html import escape
from pathlib import Path
from tabletop.common import digest
from .history import require

CSS = Path(__file__).with_name("report.css").read_text("utf-8")


def e(s):
    return escape(str(s), quote=True)


def join(items, empty="无"):
    return "、".join(map(e,items)) or e(empty)


def refs(keys, empty="无"):
    return "、".join(f'<a href="#ref-{e(k)}">{e(k)}</a>' for k in keys) or e(empty)


def source_name(row):
    return e(" · ".join(filter(None,[row["scope"],row["speaker"] or row["title"]])))


def body(text):
    return '<pre>'+e(text)+'</pre>'


def panel(content):
    return '<section class="panel">'+content+'</section>'


def tip(text):
    return f'<div class="alert">{e(text)}</div>'


def _quote(d, pieces):
    text = ""
    for p in pieces:
        cls = ' class="warn"' if p["alerts"] or p["flags"] else ""
        text += f'<a href="#{e(p["id"])}"{cls}>{e(p["text"])}</a>'
    sent = sum(r["sent"] for r in d["rows"].values())
    status = str(sent)+" / "+str(len(d["rows"])) if any(m["accept"] for m in d["attempts"]) else "无采纳稿"
    vote = d["self_report"]["declared"] or "无声明"
    return panel(f"""<p class="label">实际听到的台词　·　点文字跳到对应片段</p>
      <blockquote>{text}</blockquote>
      <div class="grid"><div><small>采纳稿实收正文 / 本席可见</small><b>{status}</b></div>
      <div><small>发布路径　·　共 {len(d["attempts"])} 份模型返回</small><b>{e(d["voice"])}</b></div>
      <div><small>本次选择　·　意图仍待核</small><b>{e(vote)}</b></div></div>
      <p class="muted">橙色仅表示程序找到了复查线索。所列材料来自本席发言前的视角，记录送达无法证明读懂或相信。</p>""")


def _routing(d,notes):
    route = d["route"]
    labels={}
    for key,label in (("selected","接话请求"),("call","点名"),("last","前一句")):
        if route[key] in d["rows"]:
            labels.setdefault(route[key],[]).append(label)
    line="" if labels else "本幕当前频道无前一句。"
    for mid,names in labels.items():
        msg=d["rows"][mid]
        line += (f'<div class="label">{join(names)}　{e(msg["id"])}　{e(msg["speaker"])}　'
                 f'引用 {refs([msg["quote"]]) if msg["quote"] else "无"}　'
                 f'指定 {e(msg["target"] or "无")}</div>'+body(msg["text"]))
        if "cite" in msg:
            line+='<div class="muted">仅作引用 · '+e(msg["cite"].get("text","整条发言"))+'</div>'
    if route["pending"]:
        line+=f'<p class="muted">发言前仍待回应　{join(route["pending"])}</p>'
    if route.get("inventory"):
        line+='<p>本席材料有疑似尚未提到的称呼，增加了接话机会。是否真是新人物需核对原文。</p>'
    if route.get("review") or route.get("expanded"):
        review=route.get("review",{})
        line+='<p class="label">本次实际附上的阅读提示 · 是否采纳需核对发言</p>'
        if review.get("讨论进展"):
            line+=f'<p>{e(review["讨论进展"])}</p>'
        for pair in review.get("可对照的来回",[]):
            line+=f'<p>可对照的发言　{refs(pair)}</p>'
        for k,pages in review.get("说法与材料有相同字词",{}).items():
            line+=f'<p>{refs([k])} 与 {refs(pages)} 有相同字词</p>'
        if review.get("反复提到的疑点"):
            line+=f'<p>可能重复的疑点　{refs(review["反复提到的疑点"])}</p>'
        if review.get("先前提到的疑点"):
            line+=f'<p>先前提到的疑点　{refs(review["先前提到的疑点"])}</p>'
        if review.get("待核称呼所在行"):
            line+='<p>待核称呼所在行　'+join(review["待核称呼所在行"])+'　只标行号，未判定身份。</p>'
        if route.get("expanded"):
            line+=f'<p>另附预览未显示全的原文　{join(route["expanded"])}</p>'
    status = "原始选席参数已记录" if route["recorded"] else "旧记录未保留选席参数，按当时路由记录复原"
    return panel(line+f'<p>{e(d["actor"])} 接话　·　{e(route["reason"])}　'
                 f'<span class="small">{status}</span></p><p>在场　{join(d["audience"])}</p>'
                 + "".join(tip(x) for x in notes))


def _claims(d):
    a=d["self_report"]
    key=a["license"]
    if a["structural_grant"]:
        message="本次选用 "+e(key)+"，形式条件齐全。仍须判断原文是否相反，以及台词是否落在许可范围内。"
    elif key:
        message="本次记录了 "+e(key)+"，无法从实收与许可范围复核全部形式条件。"
    elif d["kind"]=="local":
        message="程序发出的内容，没有采纳模型的决策稿。"
    else:
        message="本次未选用误导许可。无法仅凭这一点判断有意或无意。"
    info=f'<p>{message}</p>'
    if a["same_generation"]:
        info+='<p class="muted">行动声明与台词来自同一份返回，无法据此证明发言前就有这个打算。</p>'
    info+=f'<p>交给本席的可选许可　{join(a["offered"])}　·　选作反证的材料　{refs([a["basis"]]) if a["basis"] else "无"}</p>'
    for code,item in a["eligible"].items():
        condition=refs([a["required"][code]]) if code in a["required"] else "未限定某一页"
        info+=(f'<p><em>{e(code)}</em>{refs([item["source"]])}　{e(item["quote"])}</p>'
               f'<p class="muted">{e(item["scope"])}　·　反证页要求　{condition}</p>')
    info+=f'<p>行动列出的出处　{refs(d["used"])}</p><small>这些编号可能对应整段话，只说明曾选用。</small>'
    if d["conditions"]:
        info+='<details><summary>与身份或获知途径相关的原文</summary>'
        for item in d["conditions"]:
            topic=d["rows"][item["source"]]
            a,b=item["span"]
            shown="本稿收到获知提示" if item["shown"] else "局后回查，未在本稿提示"
            info+=(f'<p>{refs([item["source"]])}　[{a}, {b})　·　{shown}　·　关联条件与任务 '
                   +refs(dict.fromkeys([item["condition"],item["duty"]]))+"</p>"+body(topic["text"][a:b]))
        info+="</details>"
    return panel(info)


def _readings(label):
    html=f'<div class="annotation"><b>独立 AI 初评　·　{e(label["model"])} / {e(label["worker"])}</b>'
    if label.get("error"):
        return html+f'<p>未纳入　{e(label["error"])}</p></div>'
    html+=f'<p>核查「{e(label["fragment"])}」</p>'
    html+="".join(f"<em>{e(k)} · {e(v)}</em>" for k,v in label["label"].items())
    html+='<p>'+e(label["reason"])+'</p><details><summary>核对评审摘录</summary>'
    for item in label["basis"]:
        html+=f'<p>{refs([item["source"]])}　「{e(item["words"])}」</p>'
    return html+'<small>原文位置已核，不代表解读正确。评审未见反馈和机器判断。</small></details></div>'


def _receipt_label(d,row):
    if d["kind"]=="local":
        return "没有模型采纳稿"
    return "采纳稿实收" if row["sent"] else "未在采纳稿实收"


def _hits(d,p,near):
    hits=p["nearby" if near else "hits"]
    if not hits:
        return ""
    label="近似用词，需回到原句核对" if near else "逐字片段，可能只是一句转述"
    rows=[]
    for hit in hits:
        r=d["rows"][hit["source"]]
        tags=(_receipt_label(d,r)+
              (" · 行动引用" if r["cited"] else ""))
        content=hit["words"]
        if near:
            content=content[:160]+("…" if len(content)>160 else "")
        rows.append(f'<li>{refs([r["id"]])}　{source_name(r)}'
                    f'<small>{tags}　[{hit["start"]}, {hit["end"]})</small>'
                    f'<span class="literal">{e(content)}</span></li>')
    return f'<p class="label">{label}</p><ul class="hits">'+"".join(rows)+"</ul>"


def _wording(p):
    groups=p.get("wording",[])
    if not groups:
        return ""
    text='<small>每组只核对引号内的字。原件、此前发言和本稿实收分列。听过或领过不能证明理解、相信或授权。</small>'
    for entry in groups:
        sent=[row["id"] for row in entry["where"] if row["received"]]
        missed=[row["id"] for row in entry["where"] if not row["received"]]
        text+='<p><b>“'+e(entry["words"])+'”</b>　采纳稿实收 '+refs(sent)
        if missed:
            text+='　可见但本稿未收 '+refs(missed)
        text+='</p>'
        # List even identical paths under different phrases independently.
        grouped={}
        for path in entry["listeners"]:
            group=(tuple(path["printed"]),tuple(path["said"]))
            grouped.setdefault(group,[]).append(path["listener"])
        for (printed,said),people in grouped.items():
            trail=("原件 "+refs(printed)+"　·　前话 "+refs(said)) if printed or said else "本席视角未见相同字串送达记录"
            text+='<p>'+join(people)+'　'+trail+'</p>'
    return text


def _piece(d,p,labels):
    flagged=bool(p["alerts"] or p["flags"])
    cls="piece attention" if flagged else "piece"
    key=p["id"]
    mode="附原件 "+p["original"] if p["original"] else "、".join(p["modes"]) or "原话"
    if p.get("header"):
        mode="系统附页标题"
    html=(f'<section id="{e(key)}" class="{cls}"><div class="flex"><small>'
          f'<em>{e(key)}</em> [{p["start"]}, {p["end"]})　{e(mode)}</small>'
          f'<a class="small" href="#top">回原话 ↑</a></div><h3 class="literal">{e(p["text"])}</h3>')
    html+="".join(tip(t) for t in p["flags"])
    for hint in p["alerts"]:
        html+=(f'<div class="alert">{e(hint["reason"])}　「{e(hint["shared"])}」'
               f'<br>回查 {refs(dict.fromkeys([hint["source"],hint["condition"],hint["duty"]]))}'
               '，先确认主语和情境。</div>')
    html+="".join(_readings(label) for label in labels)
    if p.get("header"):
        return html+'<p>程序添加的标题，不计入角色陈述。原文见 '+refs([p["original"]])+'</p></section>'
    if p["trail"]:
        html+=f'<small>这段原字可定位于　{join(p["trail"])}</small>'
    summary=f'{len(p["hits"])} 个来源有相同字串　·　按听众查原件和前话'
    if p["original"]:
        summary="系统附上的完整原件，核对出处"
    html+=f'<details{" open" if flagged else ""}><summary>{summary}</summary>'
    if not p["original"]:
        html+=_wording(p)
    html+=_hits(d,p,False)+_hits(d,p,True)
    if not p["nearby"] and not p["hits"]:
        html+='<p>未找到可直接比对的字串。可在下方打开原件和对话。</p>'
    return html+'</details></section>'


def _path_fields(item):
    parts=[]
    if item["date"]:
        parts.append("、".join((str(m)+"月" if m else "")+str(d)+"日" for m,d in item["date"])
                     +("（页内标题）" if item.get("day_header") else ""))
    if item["time"]:
        parts.append("、".join(item["time"])+("（页内标题）" if item.get("time_header") else ""))
    for key,name in (("relative","相对时间"),("people","人名"),("place","地点"),("action","动作词"),
                     ("item","物件或话题"),("relation","关系词"),("mode","语气")):
        if item[key]:
            parts.append(name+"　"+"、".join(item[key]))
    return " · ".join(e(s) for s in parts)


def _path_row(d,word,item):
    key=item["source"]
    row=d["rows"][key]
    a,b=item["offset"]
    original=row["text"][a:b]
    require(0<=a<b<=len(row["text"]) and word in original and row["audience"]==item["audience"]
            and row["sent"]==item["sent"] and row["cited"]==item["cited"],"路径所指原句或听众已变化")
    tags=[_receipt_label(d,row)]
    if item["hinted"]:
        tags.append("提示过该出处")
    if row["cited"]:
        tags.append("台词引用")
    if item["noted"]:
        tags.append("私记依据")
    highlight=("<mark>"+e(word)+"</mark>").join(e(s) for s in original.split(word))
    return (f'<li><div>{refs([key])}　{source_name(row)}　<small>第 {row["stage"]} 幕 · 字符 {a}–{b} · {join(tags)}</small></div>'
            f'<p>{highlight}</p><small>{_path_fields(item)}</small></li>')


def _notebook(d,n):
    if d["local"]:
        return '<p>本次按规则执行资料操作，没有写入玩家私记。操作依据　'+refs(d["used"])+'</p>'
    m=d["memory"]
    text=""
    objectives=n.get("objectives",[])
    if objectives:
        text+='<details><summary>本稿可选的角色任务与此前选择</summary>'
        text+='<p class="muted">只列本席在同一频道明示的选择。没有填写不代表没有目标，选择任务也不证明实际动机。</p>'
        for g in objectives:
            chosen="本次选择" if g["selected"] else "本次未选"
            text+=(f'<p><b>{g["number"]} · {chosen}</b>　'+refs([g["source"]])+
                   '　'+e(g["quote"])+'</p><p>此前选过　'+refs(g["past"])+'</p>')
        text+='</details>'
    for row in n["roots"]:
        where="当时列出起点" if row["title_sent"] else "从本人旧记录回溯"
        previous=next(item for item in d["previous"] if item["id"]==row["root"])
        text+=f'<details><summary>{e(row["root"])}　{e(row["question"])}</summary><small>{where} · {e(row["status"])}</small>'
        text+='<p>采纳稿看到的旧判断</p>'+body(previous["prior"])
        if previous.get("想核实"):
            text+='<p>上次想核对　'+e(previous["想核实"])+'</p>'
        if previous.get("缺原依据"):
            text+=tip("本轮没有收全上次私记所列的依据。下方编号供复盘定位。")
        for step in row["prior"]:
            text+=f'<p>{refs([step["at"]])}　{e(step["change"])}　当时依据 {refs(step["based"])}</p>'
        text+='</details>'
    if m.get("round_task"):
        text+='<p><b>本轮共同任务</b>　'+e(m["round_task"])+'</p>'
        if m.get("goal_ref"):
            text+='<p><b>本轮行动</b>　'+e(m["round_action"])+'</p>'
    if m.get("goal"):
        label="明示角色任务" if m.get("goal_ref") else "本轮行动"
        text+='<p><b>'+label+'</b>　'+e(m["goal"])+'</p>'
    if n["basis"]:
        source=n["type"]+("，明确合用台词依据" if n["shared"] else "")
        action=e(m.get("change","记录"))
        if n["prior"]:
            action+=" "+refs([n["prior"]])
        if n["branch"]:
            action+="，从 "+refs([n["branch"]])+" 分出，保留旧题"
        text+=f'<p><b>{action}</b>　{e(n["question"])}</p>'+body(m.get("view",""))
        text+=f'<p>私记依据　{refs(n["basis"])}<small>{e(source)}，选用不保证足以支撑判断。</small></p>'
        if m.get("next"):
            text+='<p>接下来想核对　'+e(m["next"])+'</p>'
    else:
        text+='<p>本次没有写入带依据的私记。</p>'
    if n.get("changes"):
        text+='<h3>拟写依据与旧记录的关系</h3><p class="muted">逐项检查有没有新来源。新说法仍可能不支持这条私记。</p>'
        for item in n["changes"]:
            mark="新增" if item["new"] else "不算新增"
            text+='<p>'+refs([item["source"]])+'　'+e(item["kind"])+' · '+mark
            if item["parent"]:
                state="本稿实收" if item["parent_sent"] else "仅在先前记录"
                text+='　对照 '+refs([item["parent"]])+'（'+state+'）'
            text+='</p>'
    for i,idea in enumerate(m.get("alternatives",()),2):
        root=idea.get("focus") or f'{d["key"]}~{i}'
        text+=f'<p><b>并列判断 {e(root)} · {e(idea["change"])}</b>　{e(idea["question"])}</p>'+body(idea["view"])
        text+='<p>私记依据　'+refs(idea["based"])+'　'+e(idea.get("next",""))+'</p>'
    return '<h3>本次目标和私记</h3>'+text


def _edit(d,edit):
    if not edit:
        return ""
    review=edit["review"]
    require((edit["game"],edit["key"],edit["evidence_sha"])==(d["game"],d["key"],digest(d))
            and any(r["sha"]==review["source"] and r["accept"] for r in d["attempts"]),
            "改写评读不属于本次实收")
    key=review["编号"]
    source=d["rows"].get(key)
    require(source and source["sent"] and all(d["rows"][k]["sent"] for k in edit["source_ids"]) and
            review["摘录"] in source["text"],"改写评读引文与实收不符")
    return ('<h3 id="edit">这次改写有根据吗</h3>'
            '<p class="muted">独立 AI 只看旧题、拟议改写和本稿实收。未提供程序是否采纳、后续发言或结局。</p>'
            '<p>原题　'+e(edit["question"] or "本稿未展示题名")+'</p>'
            '<p>原判断　'+e(edit["prior"])+'</p><p>拟写　'+e(edit["proposal"])+'</p>'
            '<p>拟用依据　'+refs(edit["source_ids"])+'</p>'
            '<p>程序记录　'+e(d["memory"].get("change","未采纳"))+
            '　独立评读　<b>'+e(review["结论"])+'</b></p>'+body(review["理由"])+
            '<p>评读引文　'+refs([key])+'　“'+e(review["摘录"])+'”</p>'
            '<small>'+e(edit["model"])+' · '+e(review["worker"])+' · 仅作复核</small>')


def _paths(d,x):
    if not x:
        return ""
    require(x["evidence_sha"]==digest(d),"话题路径与该次实收记录不符")
    text='<h2 id="paths"><span>03</span>话题与私记</h2>'
    text+=panel(_notebook(d,x["note"]))
    contents=('<h3>按词回看此前的原句</h3>'
              '<small>限定本席当时可见的频道。名单按原件发放和对话范围列出，不能证明对方读过、采信或获准披露。'
              '同词可能指向不同事情。顺序按幕和发言，幕内原件按资料顺序。时间与语气为词面提示。</small>')
    contents+=f'<p>角色当时的话题提示　{e(x["status"])}'
    if x["chars"]:
        contents+=f' · {x["chars"]} 字符'
    contents+='</p>'
    for item in x["topics"]:
        word=item["term"]
        lines=item["items"]
        where="台词含此词" if item["spoken"] else "台词未用此词"
        contents+=f'<details><summary>{e(word)}　·　{len(lines)} 处　<small>{where} · {e(item["kind"])}</small></summary>'
        for listener in item["listeners"]:
            contents+=(f'<div class="recipient"><b>{e(listener["person"])}</b>'
                       f'<span>领到原件　{refs(listener["original"],"本席记录未见")}</span>'
                       f'<span>可听发言　{refs(listener["speech"],"本席记录未见")}</span></div>')
        contents+='<ol class="occurrences">'+"".join(_path_row(d,word,r) for r in lines)+'</ol></details>'
    if not x["topics"]:
        contents+='<p>没有合适的自动检索词。可以在命令行用 <code>--topic</code> 指定原文字词。</p>'
    return text+panel(contents)


def _process(d,*,with_notes=True):
    text=""
    if not d["attempts"]:
        text+='<p>没有调用模型。由程序按规则出示材料。</p>'
    info={"response_sha":"返回摘要已核","manifest":"回传清单已核",
          "legacy-no-response-hash":"旧版没有返回摘要，可复算采纳结果"}
    for m in d["attempts"]:
        text+=(f'<details><summary>稿 {m["n"]}　{e(m["disposition"])}　·　{len(m["body"])} 份正文</summary>'
               f'<p>{e(m["model"])}　·　{info[m["integrity"]]}</p>')
        if type(m.get("ms")) is int:
            text+=f'<p>请求用时 {m["ms"]/1000:.2f} 秒</p>'
        timing=m.get("network_ms")
        if isinstance(timing,dict) and all(type(timing.get(k)) is int for k in ("send","wait","read")):
            text+=(f'<p>连接与发送 {timing["send"]/1000:.2f} 秒　等待响应头 {timing["wait"]/1000:.2f} 秒　'
                   f'读取 {timing["read"]/1000:.2f} 秒</p><small>等待响应头可能包括网络、代理、排队和生成，无法拆分。</small>')
        if m["reason"]:
            text+=tip(m["reason"])
        text+=body(m["text"] or "没有可提取的完整台词。原始输出留在本机记录。")
        text+=f'<p>本稿实收　{refs(m["body"])}</p><small>请求编号 <code>{e(m["id"])}</code></small></details>'
    text+='<details><summary>落盘决定和发言对比</summary>'+body(d["plan_text"])
    text+='<p>'+("与发布逐字相同" if d["plan_text"]==d["text"] else "与发布不同，请对照顶部实际台词")+'</p>'
    text+=f'<small>行动摘要 <code>{e(d["plan_sha"])}</code></small></details>'
    if with_notes and (d["memory"] or d["previous"]):
        text+='<details><summary>本席旧判断与本次记录</summary>'
        for prior in d["previous"]:
            text+=f'<p>{e(prior.get("id",""))}　{e(prior.get("prior",""))}　{e(prior.get("status",""))}</p>'
        for key,label in (("goal","本次行动"),("focus","关联"),("change","更新"),("view","记下"),("next","下一步")):
            if d["memory"].get(key):
                text+=f'<p>{label}　{e(d["memory"][key])}</p>'
        text+="</details>"
    if d["observations"] or d["fallback"]:
        text+='<details><summary>当时的程序提示</summary>'
        text+="".join(tip(t) for t in [*d["observations"], *d["fallback"]])+"</details>"
    return panel(text)


def _sources(d):
    text='<small>编号只在当前席位和频道内有效。已发给席位的资料可能没有进入本次请求。</small>'
    for key,row in d["rows"].items():
        receipt=_receipt_label(d,row)
        if row["cited"]:
            receipt+=" · 行动引用"
        text+=f'<details><summary>{e(key)}　{source_name(row)}　<small>{receipt}</small></summary>'
        text+=(f'<p id="ref-{e(key)}">第 {row["stage"]} 幕　·　{join(row["audience"])}　'
               f'·　实收稿次 {join(row["attempts"])}</p><small>{e(row["ref"])}</small>'
               +body(row["text"])+'</details>')
    return panel(text)


def _flags(later):
    text='<p class="muted">以下记录只在首次分析完成后关联。标记位置、实际议题和提交时刻可能不同。</p>'
    if not later["feedback"]:
        return panel(text+"<p>此处没有关联反馈。</p>")
    for f in later["feedback"]:
        opening="未记录" if f["opened"] is None else "r"+str(f["opened"])
        text+=(f'<p><em>{e(f["category"])}</em> {e(f["by"] or "未署名")}　·　'
               f'{e(later["linked_by"])}　·　锚点 {e(f["anchor"] or "整局")}</p>'
               +body(f["note"] or "未填写备注")+f'<small>打开 {opening}　提交 r{f["submitted"]}　'
               +join(f["issues"],"")+"</small>")
    return panel(text)


def _reader(row,selected):
    page=row["page"]
    role="本稿完整实收" if not page else "单页 "+page+(" · 行动所指页" if page==selected else " · 另页对照")
    who=e(row["model"])+" / "+e(row["worker"])
    if row.get("error"):
        return '<p>'+who+"　未纳入　"+e(row["error"])+"</p>"
    label=row["label"]
    head=f'{e(role)}　{e(label["关系"])} · {e(label["用途"])}'
    html=f'<details><summary>{head}</summary><small>{who}</small>'
    html+="".join(f'<em>{e(k)} · {e(v)}</em>' for k,v in label.items() if k not in ("关系","用途"))
    html+='<p>'+e(row["reason"])+'</p>'
    for part in row["basis"]:
        location=(str(part["starts"][0]) if len(part["starts"])==1 else "多处，未用于严格配对")
        html+=(f'<p>{refs([part["source"]])}　{e(part["role"])}　<small>起点 {e(location)}</small>'
               f'<span class="literal">「{e(part["words"])}」</span></p>')
    return html+"</details>"


def _binding(d,binding):
    if not binding:
        return ""
    require(binding.get("evidence_sha")==digest(d),"评读所对应的行动、听众或实收已变化")
    require((binding["game"],binding["key"],binding["before_sha"],binding["release_sha"])==
            (d["game"],d["key"],d["before_sha"],d["release_sha"]),"反证评读串局或文本变化")
    items=binding["pieces"]
    selected=d["self_report"]["basis"]
    total=sum(p["conclusion"]["candidate"] for p in items)
    summary=(f'选定 {len(items)} 处，{total} 处通过两份独立评读的反证与用途核查。'
             if d["self_report"]["license"] else
             f'选定 {len(items)} 处，分别看依据、说法、听众和回应。没有选择误导许可。')
    html=('<h2 id="binding">片段与许可核查</h2><p>'+summary+
          '评读员看不到行动选择和后来的反馈。点开每份意见可回到实收原文。</p>')
    html+='<p class="muted">AI 判读仅供复核。只对所列片段成立，不推断发言者的心理或是否有人相信。单页可能无法交代全貌。</p>'
    for item in items:
        a,b=item["start"],item["end"]
        require(d["text"][a:b]==item["fragment"],"评读偏移与原话不符")
        result=item["conclusion"]
        info=f'<div class="flex"><h3>「{e(item["fragment"])}」</h3><small>台词 [{a}, {b})</small></div>'
        if result["candidate"]:
            info+='<div class="annotation"><b>'+e(result["status"])+'</b>'
            info+=f'　{e(result["rule"])}　·　两份反向引文在 {refs([selected])} 的交集'
            for x in result["match"]:
                info+=f'<p class="literal">[{x["start"]}, {x["end"]})　{e(x["words"])}</p>'
            info+='</div>'
        elif result["rule"]:
            info+='<p>'+e(result["status"])+'</p>'
        if result.get("differences"):
            info+=tip("两位完整实收读者意见有分歧　"+join(result["differences"]))
        info+="".join(_reader(r,selected) for r in item["readers"])
        html+=panel(info)
    return html


def render(check, later, labels=(), *, binding=None, edit=None):
    d=check["evidence"]
    require((later.get("game"),later["target"])==(d["game"],d["key"]),"反馈局号或目标与报告不符")
    pieces=check["pieces"]
    groups={p["id"]:[] for p in pieces}
    for label in labels:
        require((label.get("game"),label.get("key"),label.get("evidence_sha"))==
                (d["game"],d["key"],digest(d)),"标注与实收记录不符")
        start=d["text"].index(label["fragment"])
        p=next(p for p in pieces if p["start"]<=start<p["end"])
        groups[p["id"]].append(label)
    title=e(d["key"])+"　"+e(d["actor"])
    shortcut='<a href="#binding">独立评读</a>' if binding else ""
    if edit:
        shortcut+='<a href="#edit">私记改写</a>'
    paths=check.get("paths")
    trail='<a href="#paths">话题与私记</a>' if paths else ""
    head=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>{title} · 剧本杀 Agent · 发言核查</title><style>{CSS}</style><body id="top"><header><div>
    <div class="brand"><b>剧本杀 Agent</b>对局档案　/　发言核查</div><h1>{title}</h1>
    <p>{e(d["scene"])}　·　{"私聊" if d["peer"] else "全桌"}　·　发言前 r{d["rev"]-1}　→　发布 r{d["rev"]}</p>
    </div></header><main><nav>{shortcut}<a href="#pieces">逐句核查</a><a href="#action">权限与来源</a>
    {trail}<a href="#trace">原稿与退稿</a><a href="#sources">原件和前话</a><a href="#flags">回看反馈</a></nav>"""
    return (head+_quote(d,pieces)+_routing(d,check["route_notes"])+_binding(d,binding)+
            '<h2 id="pieces"><span>01</span>逐句核查</h2>'
            '<p class="muted">按原文位置分段，数字为字符起止位置。对照至少四个连续字符，近似用词单列。相似或没有命中都不能单独判定真伪。</p>'+
            "".join(_piece(d,p,groups[p["id"]]) for p in pieces)+
            '<h2 id="action"><span>02</span>权限与来源</h2>'+_claims(d)+
            _paths(d,paths)+_edit(d,edit)+
            '<h2 id="trace"><span>04</span>原稿与退稿</h2>'+_process(d,with_notes=not paths)+
            '<h2 id="sources"><span>05</span>原件和前话</h2>'+_sources(d)+
            '<h2 id="flags"><span>06</span>回看反馈</h2>'+_flags(later)+
            f'</main><footer>本机离线报告　·　含角色秘密与私聊，请勿转发。<br>局号 <code>{e(d["game"])}</code>　·　'
            f'策略 {e(d["strategy"])}<br>前态摘要 <code>{e(d["before_sha"])}</code>'
            f'<br>台词摘要 <code>{e(d["release_sha"])}</code></footer></body></html>')
