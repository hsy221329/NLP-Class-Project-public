import {esc,icon,button,btnIcon,modal,option,pick,snippet,$,number} from "./ui.js";
import {full,revealLink} from "./full.js";
import {publicRules} from "./reading.js";
import {sheet,original,markedText} from "./originals.js";
import {profileRail,notesPanel,recapButton,excerptNote} from "./host.js";

const format = text => esc(text).split(/\n+/).map(line=>{
  if(line.startsWith("&gt;&gt;"))return `<h4>${line.slice(8).trim()}</h4>`;
  if(/^(\d+\s*月\s*\d+\s*日.*|记忆开启|最近发生的事|你的任务|你（.+）的部分证据)$/.test(line))return `<h4>${line}</h4>`;
  return `<p>${line}</p>`;
}).join("");

export const pages=s=>s.materials.filter(p=>["memory","rule"].includes(p.kind));
export const cards=s=>s.materials.filter(p=>["card","clue"].includes(p.kind)).sort((a,b)=>b.stage-a.stage || +b.id.slice(1)- +a.id.slice(1));
export const briefs=s=>s.materials.filter(p=>["public","statement"].includes(p.kind));
export const other=(s,m)=>m.peer?(s.human===m.actor?m.peer:m.actor):"";
export const channelLabel=(s,m)=>m.peer?"与"+other(s,m)+"私聊":"全桌";

function pageOptions(all,n,complete){
  if(complete){
    const dates=p=>p.text.split("\n").filter(t=>/^\d+月\d+日$/.test(t));
    return [1,2].map(stage=>{
      const entries=all.map((p,i)=>p.stage===stage?option([p.title,...new Set(dates(p))].join("　"),i,n):"").join("");
      return entries?`<optgroup label="第${stage===1?"一":"二"}轮">${entries}</optgroup>`:"";
    }).join("");
  }
  const entries=all.map((x,i)=>option(`${i+1} / ${all.length}　${x.title}`,i,n));
  const start=all.findIndex(p=>p.appendix);
  if(start<1)return entries.join("");
  return `<optgroup label="角色正文">${entries.slice(0,start).join("")}</optgroup>
    <optgroup label="原册附页">${entries.slice(start).join("")}</optgroup>`;
}

export function book(s,ui,large=false){
  const all=pages(s);
  const p=all[ui.page]||all[0], n=all.indexOf(p);
  const scanned=p.scan||p.facsimile;
  return `<section class="bookPane">
    <div class="bookBar">
      ${button("pagePrev",icon("left"),"square",`aria-label="上一页" ${n<=0?"disabled":""}`)}
      <select aria-label="跳到角色本指定页" id="pagePick" title="${esc(p.ref)}">${pageOptions(all,n,full(s))}</select>
      ${button("pageNext",icon("right"),"square",`aria-label="下一页" ${n>=all.length-1?"disabled":""}`)}
      ${large?"":btnIcon("bigBook","expand",p.scan?"放大阅读":"大字阅读")}
    </div>
    <article class="pageText${scanned?" facsimile":""}" tabindex="0">
    ${p.appendix?'<div class="appendixNotice">原册附页 · 线上流程以游戏界面为准</div>':""}
    ${s.phase==="talk"&&s.case.id==="july21"&&p.kind==="memory"&&p.owner===s.human&&p.text.startsWith("〔朋友圈")?
      `<div class="postShare">${button("sharePost","分享整页","soft",`data-id="${esc(p.id)}"`)}
       ${button("sharePost","引用选段","link",`data-id="${esc(p.id)}" data-part="1"`)}
       <small>先放入当前对话草稿</small></div>`:""}
    ${scanned?sheet(p,large?"zoomSheet":"bigBook"):`<div class="byline"><span>${esc(p.ref)}</span>
      ${button("copyBookPage",icon("copy",14)+"复制本页","link",`data-id="${esc(p.id)}" title="复制这页文字，不发送" aria-live="polite"`)}</div>
      ${p.text.startsWith("〔朋友圈")?`<div class="sheetText pre">${esc(p.text)}</div>`:format(p.text)}`}
    ${scanned?`<div class="pageCredit">${esc(p.ref)}<span>　·　${large?"点击缩放":"点击放大"}</span></div>`:""}
    <div class="pageTail">${n<all.length-1?button("pageNext","下一页"+icon("next",16),"soft"):button("pageFirst","回到第一页","soft")}</div>
    </article>
  </section>`;
}

function card(s,c){
  const shared=c.owner==="*"||Array.isArray(c.owner)&&Object.keys(s.case.roles).every(name=>c.owner.includes(name));
  const origin=shared?"全桌可见":c.kind==="card"?"我搜到的":"定向发放";
  const label={recap:"换轮复盘",setup:"选页版补充",solution:"结案后公开"}[c.publication];
  const credit=c.publication==="setup"&&s.phase!=="closed"?"选页版提供的原作配置 · 结案后可查出处":c.ref;
  return `<article class="clue"><div class="clueHead"><b>${esc(c.subject||c.title)}</b><span>${esc(label||s.stages[c.stage-1].name)} · ${origin}</span></div>
    ${excerptNote(c)}<div class="cardText">${c.scan?sheet(c):c.title==="第一轮线索补页"?`<p class="pre publicRules">${publicRules(c.text)}</p>`:format(c.text)}</div><footer>${esc(credit)}${c.partial?" · 图中文字部分可辨":""}</footer></article>`;
}

export function extractTimeline(s){
  // Direct quotations only, grouped by printed times. Keep date headings visible in context.
  const rows=[];
  for(const [page,p] of pages(s).entries()){
    // Reference pages don't continue the final timed event in the narrative.
    if(p.appendix)continue;
    const blocks=p.text.split(/(?=>>\s*\d{1,2}:\s*\d{2})/);
    for(const block of blocks){
      const m=block.match(/^>>\s*(\d{1,2}:\s*\d{2})([\s\S]*)/);
      if(m)rows.push({page,clock:m[1].replace(/\s/g,""),text:m[2].trim()});
      else if(block.trim() && rows.length && p.kind!=="rule"){
        rows.at(-1).text+="\n"+block.trim();
      }
    }
  }
  return rows;
}

export function noteBody(s,ui){
  const cs=cards(s);
  if(ui.tab==="book")return book(s,ui);
  if(original(s)&&ui.tab==="host"){
    const opening=s.phase==="reading";
    const shown=briefs(s).filter(c=>c.kind==="public");
    return `<section class="materialList originalHost">
      <h4>${opening?"主持人开场":esc(s.scene)+" · 原题"}</h4>
      <p class="pre">${esc(opening?s.case.summary:s.prompt)}</p>
      ${recapButton(s)}${revealLink(s)}
      ${!opening&&s.host?.profiles?`<details class="openingAgain"><summary>回看主持人开场原文</summary><p class="pre">${esc(s.case.summary)}</p></details>`:""}
      ${briefs(s).filter(c=>c.kind==="statement"&&!c.recap_of&&!c.section).map(c=>card(s,c)).join("")}
      ${briefs(s).filter(c=>c.section).map(c=>`<details class="openingAgain"><summary>${esc(c.title)}</summary><p class="pre">${esc(c.text)}</p></details>`).join("")}
      ${shown.length?`<h4>开场公示</h4><div class="publicSheets">${shown.map(c=>`<div><b>${esc(c.title)}</b>${c.scan?sheet(c):c.title==="第一轮线索补页"?`<p class="pre publicRules">${publicRules(c.text)}</p>`:format(c.text)}</div>`).join("")}</div>`:""}</section>`;
  }
  if(ui.tab==="cards"){
    if(full(s))cs.sort((a,b)=>b.stage-a.stage || +a.id.slice(1)- +b.id.slice(1));
    if(original(s))return `<section class="materialList">${cs.map(c=>card(s,c)).join("")||'<p class="empty">本轮尚未发放线索。</p>'}</section>`;
    const subjects=[...new Set(cs.map(c=>c.subject).filter(Boolean))];
    return `<section class="materialList">
      ${cs.length?`<div class="listHead"><span>新线索在前</span>${subjects.length?`<select id="filterSubject" aria-label="按线索对象筛选">${option("全部区域","",ui.filter)}${subjects.map(n=>option(n,n,ui.filter)).join("")}</select>`:""}</div>
      ${cs.filter(c=>!ui.filter||c.subject===ui.filter).map(c=>card(s,c)).join("")}`:'<p class="empty">搜证或进入下一幕后，新材料会出现在这里。</p>'}
      <h4>公共背景</h4><p class="introText">${esc(s.case.summary)}</p>${briefs(s).map(c=>card(s,c)).join("")}</section>`;
  }
  if(ui.tab==="timeline"){
    const timeline=extractTimeline(s);
    return `<section class="materialList"><div class="listHead">来自我的角色本 · 按原文顺序</div>
     ${timeline.length?timeline.map(t=>button("jumpPage",`<b>${esc(t.clock)}</b><span>${esc(snippet(t.text,116))}</span><small>角色本第 ${t.page+1} 页 ${icon("right",12)}</small>`,"timeItem",`data-clock="${esc(t.clock)}" data-n="${t.page}"`)).join(""):'<p class="empty">这份本子没有分时标题。你可以在「笔记」里记录事件顺序，或在对话中搜索原话。</p>'}
      </section>`;
  }
  const marked=s.messages.filter(m=>ui.marks.includes(m.key)).reverse();
  return `<section class="materialList"><div class="listHead">仅自己可见 · 自动保存于浏览器</div>
    ${notesPanel(s,ui)}
    <textarea id="notes" maxlength="9000" aria-label="我的笔记" placeholder="写下你的猜测、时间点或下一步想问的事…">${esc(ui.notes)}</textarea>
    <h4>收藏的原话 · ${marked.length}</h4>${marked.map(m=>citation(s,m,true)).join("")||'<p class="empty">点发言旁的书签，把值得回看的话留在这里。</p>'}</section>`;
}

export function notebook(s,ui){
  if(s.phase==="warmup")return profileRail(s);
  const tabs=original(s)?[["book","人物本"],["cards","线索 "+cards(s).length],["host","主持人"],["notes","笔记"]]:
    [["book","角色本"],["cards","线索 "+cards(s).length],["timeline","时间线"],["notes","笔记"]];
  return `<div class="railHead"><span>${icon("book")} 我的手册</span>
     <div>${s.can_stitch?button("choosePair","拼接黑条","link pairAccess",'title="借用另一端原文，仅自己查看"'):""}${original(s)?(s.host?button("askHost","问主持人","link"):""):button("goal","看任务","link")}${btnIcon("toggleSide","sidebar","收起手册")}</div></div>
   <div class="railTabs">${tabs.map(([key,name])=>button("tab",name,pick(ui.tab,key),`data-id="${key}"`)).join("")}</div>
   <div class="noteBody">${noteBody(s,ui)}</div>`;
}

export function showBook(s,ui){
 modal(original(s)?s.case.roles[s.human]+(full(s)?" · 手机原页":" · 原册选页"):s.human+"的角色本",book(s,ui,true),"reader");
}
export function showGoal(s){
 const list=pages(s).filter(p=>p.kind==="rule");
 modal("我的任务",`<div class="dialogBody readingGoal">${list.map(p=>p.facsimile?`<div class="pre">${markedText(p)}</div>`:format(p.text)).join("")||esc(s.case.question)}<hr><p class="muted">只有你看得到这份角色材料。</p></div>`);
}

export function citation(s,m,remove=false){
  return `<div class="citation"><div><b>${esc(m.actor)}</b> · ${esc(channelLabel(s,m))} · ${esc(s.stages[m.stage-1].name)}
  ${remove?btnIcon("mark","close","移除书签",`data-key="${esc(m.key)}"`):""}</div>
  ${button("locate",esc(m.text),"excerpt",`data-key="${esc(m.key)}"`)}</div>`;
}

export function search(s){
  modal("查找原话",`<div class="dialogBody">
    <div class="filters"><input id="searchText" autocomplete="off" placeholder="输入关键词" aria-label="关键词" autofocus><select id="searchActor" aria-label="发言人"><option value="">所有人</option>
    ${Object.keys(s.case.roles).map(n=>option(n,n,"")).join("")}</select>
    <select id="searchRoom" aria-label="搜索范围"><option value="any">各频道</option><option value="">全桌</option>
    ${Object.keys(s.case.roles).filter(n=>n!==s.human).map(n=>option("与"+n+"私聊",n,"")).join("")}</select></div>
    <div id="results"></div></div>`,"searchDialog");
  results(s);
}
export function results(s){
  const q=$("#searchText").value.trim().toLowerCase(),actor=$("#searchActor").value,room=$("#searchRoom").value;
  const list=s.messages.filter(m=>m.text.toLowerCase().includes(q)&&(!actor||m.actor===actor)&&(room==="any"||other(s,m)===room));
  $("#results").innerHTML=`<p class="muted">找到 ${list.length} 条，点击原话回到对话。</p>${list.reverse().map(m=>citation(s,m)).join("")}`;
}
