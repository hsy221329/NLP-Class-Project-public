import {full,sheets,chapters,compareSheets} from "./full.js";
import {esc,number,avatar,icon,button,brand,cover,pick,modal,read,store} from "./ui.js";

export const saves=()=>read("saves",[]);
export function gameInfo(ticket,s){
  return {ticket,id:s.case.id,title:s.case.title,human:s.human,game_id:s.game_id,rev:s.rev,mode:s.mode,
    model:s.model,model_label:s.model_label,model_provider:s.model_provider,local_roles:s.local_roles,game_release:s.game_release};
}
export function remember(ticket,s){
  const item={...gameInfo(ticket,s),scene:s.scene,archived:!!s.archived,engine:s.engine,hostVersion:s.host?.version,
    phase:s.phase,date:new Date().toLocaleString("zh-CN",{hour12:false})};
  const records=saves();
  if(records.find(x=>x.ticket===ticket)?.archived&&!s.archived)return;
  store("saves",[item,...records.filter(x=>x.ticket!==ticket)]);
}
export const gameCode=s=>s?.game_id?`<span class="gameCode mono">#${esc(s.game_id)}</span>`:"";
export const exportHint=info=>info?.group_edition?"反馈只存本机。双击「导出反馈」，核对「反馈回传」里的最新 ZIP 后私发给组长。包含所有对局、私聊、主持答疑、模型请求与反馈。":"";

// The service owns the lineage. A saved game's release is independent of the
// current page, host rules, model and engine, even when two labels look alike.
export function releaseMenu(releases,gameRelease){
  const current=Array.isArray(releases)&&releases[0]?.version;
  if(!current)return "";
  const label="网页 "+current+(gameRelease?" · 本局 "+gameRelease:"")+" · 版本沿革";
  return `<button type="button" id="releaseToggle" popovertarget="releaseHistory" title="${esc(label)}" aria-label="${esc(label)}">
      ${gameRelease&&gameRelease!==current?"网页":""}<span class="mono">${esc(current)}</span>${icon("down",13)}</button>
    <section id="releaseHistory" popover="auto" aria-labelledby="releaseTitle">
      <header><h2 id="releaseTitle">版本沿革</h2>
        <button type="button" class="square" popovertarget="releaseHistory" popovertargetaction="hide" aria-label="收起版本沿革">${icon("close",16)}</button>
      </header>
      <div class="releaseContext"><span>网页版本 <b>${esc(current)}</b></span>
        ${gameRelease?`<span>本局版本 <b>${esc(gameRelease)}</b></span>`:""}</div>
      <div class="releaseList">${releases.filter(r=>r?.version).map((r,i)=>`<details data-version="${esc(r.version)}" ${i?"":"open"}>
        <summary><b class="mono">${esc(r.version)}</b><span>${esc(r.title)}</span>${icon("down",15)}</summary>
        ${r.parent?`<small>基于 ${esc(r.parent)}</small>`:""}
        ${r.change?`<p>${esc(r.change)}</p>`:""}
        ${r.evidence?`<p><b>验证</b>${esc(r.evidence)}</p>`:""}
        ${r.limit?`<p class="releaseLimit"><b>局限</b>${esc(r.limit)}</p>`:""}
      </details>`).join("")}</div>
    </section>`;
}

function badge(id){
 const label={parcel:"合作短谜",beacon:"轻喜剧",takeout:"极速版",july21:"快速版",awakening:"调试中"}[id];
 return label?`<small>${esc(label)}</small>`:"";
}
function playStyle(id){
 if(id==="parcel")return '<div class="playStyle"><b>初次体验 · 三人合作</b>先问同桌看到了什么，再用第二幕的记录验证猜想。离线演练使用预写台词。</div>';
 if(id==="beacon")return '<div class="playStyle"><b>四人推理 · 各有立场</b>第一幕可以私下核实说法，第二幕拿到新记录，再决定哪些证词可信。</div>';
 if(id==="takeout")return '<div class="playStyle"><b>轻喜剧 · 极速版</b>节选改编自《谁偷了朕的外卖》第二幕。先听四位同行各说各的，再对照街坊证词，独立回答三问。</div>';
 if(id==="after_applause")return '<div class="playStyle"><b>声音谜案 · 三人短局</b>热线、剪辑、播出，三个人各管一段。可以单独找人核实，第二幕再拿档案对口供。</div>';
 if(id==="weigh_house")return '<div class="playStyle"><b>生活推理 · 三人短局</b>一车梨，三双眼睛。先凭记忆对账，开箱验单后再下判断。适合第一次玩。</div>';
 return id==="july21"?
   '<div class="playStyle"><b>合作解谜 · 快速版</b>四人各查一部手机，可以分享全部线索。你们要一起找出谁反串了角色。</div>':
   id==="awakening"?'<div class="playStyle tuning"><b>角色推理 · 调试中，体验可能不稳定</b>人人都有嫌疑。按自己的任务决定说多少，也可以合作查案。角色有时会说漏秘密或接错话，欢迎标记反馈。</div>':"";
}
export const availableModel=(info,id)=>info.models?.find(m=>m.id===id&&!m.notice);
export const preferredModel=(info,id)=>availableModel(info,id)||availableModel(info,info.default_model)||info.models?.find(m=>!m.notice);
export const canPlayLive=info=>!!info.live&&(!info.models||!!preferredModel(info));
export function canRestart(info,g){
  if(g.mode==="practice")return true;
  if(!info.live)return false;
  // A saved seat must never switch providers or turn a local relay into a paid game.
  if(!info.models)return !g.model&&(!g.local_roles||!!info.local_roles);
  const model=availableModel(info,g.model);
  return !!model&&model.provider===g.model_provider;
}
export function gameMode(g){
  if(g.mode==="practice")return "离线演练";
  if(g.model)return [g.model_label||g.model,g.model_provider].filter(Boolean).join(" · ");
  if(g.local_roles)return "本机接席";
  return "真实对局";
}
const savedMode=g=>gameMode(g)+(g.mode==="live"&&g.game_release?" · "+g.game_release:"");
export const listenLabel=s=>s?.mode==="practice"?"看示例":"听他们聊";
function modelSelect(models,selected){
  const providers=[...new Set(models.map(m=>m.provider))];
  return `<select id="model" aria-label="同桌模型" aria-describedby="modelNotice">
    ${providers.map(provider=>`<optgroup label="${esc(provider)}">
      ${models.filter(m=>m.provider===provider).map(m=>`<option value="${esc(m.id)}" ${m.notice?"disabled":m.id===selected.id?"selected":""}>${esc(m.label)} · ${esc(provider)} 计费${m.notice?"（不可用 · "+esc(m.notice)+"）":""}</option>`).join("")}
    </optgroup>`).join("")}
  </select>`;
}
export const modelNotice=m=>`各席收到的材料和对话将${m.provider==="OpenLux"?"经 OpenLux ":""}发给 ${m.label}，由 ${m.provider} 按量计费。主持答疑在本机进行。`;
function playNotice(info,live,model){
  if(live&&model)return modelNotice(model);
  if(live)return info.local_roles?"本机等待各席独立作答。需有接席者在线，未接席时不会自动生成台词。":"角色材料和对话将发送到 DeepSeek，按用量计费。";
  const unavailable=info.live_notice||[...new Set(info.models?.map(m=>m.notice).filter(Boolean))].join(" ")||"未启用真实对局。";
  return (canPlayLive(info)?"":unavailable+" ")+"演练不调用 AI，只有你投票。";
}
export function lobby(info,choice,human,mode,count,recent,model=preferredModel(info)) {
  const list=info.cases, c=list.find(x=>x.id===choice);
  const enabled=canPlayLive(info),live=mode==="live"&&enabled;
  const source=c.reading==="original";
  const phones=c.table_mode==="records-v1";
  return `<header class="topbar"><div class="hgroup">${brand()}<span class="brandnote">AI 陪玩与局后诊断</span></div>
    <div class="hgroup">${button("help",icon("help")+"玩法","plain")}
    ${button("games",icon("rewind")+"我的对局"+(count?`<small>${count}</small>`:""),"soft")}${releaseMenu(info.releases)}</div></header>
    <main class="lobby">
    ${recent?button("resumeTop",`${icon("play",16)}继续上局 <strong>${esc(recent.title)}</strong> <span>${esc(recent.human)} · ${esc(recent.scene)}</span> <em>${esc(gameMode(recent))}</em> ${icon("right",16)}`,"resumeTop"):""}
    <div class="volume">
      <div class="poster">
        <img src="${cover(c)}" alt="${esc(c.title)}的场景插画">
        <div class="posterCode mono">NO. ${number(list.indexOf(c)+1)}</div>
        <footer class="${[...c.title].length>3?"longTitle":""}"><span>${esc(c.genre)}</span><strong>${esc(c.title)}</strong>
          <div class="posterLine"></div><span class="mono">${Object.keys(c.roles).length} 人　 /　 ${c.stages} 幕</span></footer>
      </div>
      <section class="openTable">
        <div class="kicker"><i></i>选择剧本</div>
        <div class="catalog">${list.map((x,i)=>button("case",`<span>${number(i+1)}</span>${esc(x.title)}${badge(x.id)}`,pick(x.id,choice),`data-id="${esc(x.id)}" aria-pressed="${x.id===choice}"`)).join("")}</div>
        <div class="caseInfo">
          <div>${icon("people",16)} ${live?"你和 "+(Object.keys(c.roles).length-1)+" 名 AI 玩家":"单人演练 · "+Object.keys(c.roles).length+" 个席位"}</div>
          <div>${icon("layers",16)} ${c.stages} ${source?"轮":"幕"}</div>
          ${c.duration?`<div>${icon("time",16)} 约 ${esc(c.duration)}</div>`:""}
        </div>
        ${playStyle(c.id)}
        ${source?`<div class="sourceLabel">${esc(c.genre)}　·　主持人开场</div>`:""}
        <p class="synopsis${source?" sourceLead":""}">${esc(c.summary)}</p>
        <div class="seatHead"><strong>${phones?"选一部手机":source?"选择你的席位":"选择你的角色"}</strong><span>${phones?"每位玩家查一部手机":source?"入场后领取对应的原册选页":"开局后只看自己的本子"}</span></div>
        <div class="seats">${Object.keys(c.roles).map(r=>button("seat",`${avatar(r,c.roles,"lg")}<span><b>${esc(r)}${phones?"的手机":""}</b><small>${esc(c.roles[r])}</small></span><i>${human===r?icon("check",14):""}</i>`,pick(human,r),`data-name="${esc(r)}" aria-pressed="${human===r}"`)).join("")}</div>
        <div class="enterBox">
          <div class="modeLine">
            <div class="switch">${button("live","真实对局",pick(live,true),`aria-pressed="${live}" ${enabled||info.session_setup?"":"disabled"}`)}${button("practice","离线演练",pick(live,false),`aria-pressed="${!live}"`)}</div>
            ${live&&model?modelSelect(info.models,model):`<small class="connection">${live?'<i class="greenDot"></i> '+(info.local_roles?"本机接席":"DeepSeek"):'仅预写台词'}</small>`}
          </div>
          <p><span id="modelNotice" aria-live="polite">${esc(playNotice(info,live,model))}</span>${info.group_edition?"本机保存对话和反馈，导出包含私聊，请勿填写个人隐私。":""}</p>
          ${button("new",(live?"":"演练 · ")+(phones?"查看"+esc(human)+"的手机":source?"入座 · "+esc(human):"以"+esc(human)+"的身份入场")+icon("next",21),"primary wide","id=enter")}
        </div>
      </section>
    </div>
    <footer class="lobbyFooter">${icon("lock",14)} 各席独立读本，存档保存在本机</footer></main>`;
}

export function library(items,active,info,history=false){
 const records=items.filter(g=>!!g.archived===history);
 const count=items.filter(g=>g.archived).length;
 modal("我的对局",`<div class="dialogBody">
  ${active?`<div class="currentSave"><span>本局　${esc(active.case.title)} · ${esc(active.human)} ${gameCode(active)}<small>${esc(savedMode(active))}</small></span>
    ${button("archiveHere","归档或重开","soft")}</div>`:""}
  <div class="saveTabs switch">
    ${button("games","未归档 · "+(items.length-count),pick(history,false),`aria-pressed="${!history}"`)}
    ${button("historyShelf","已归档 · "+count,pick(history,true),`aria-pressed="${history}"`)}</div>
  <div class="savedRows">${records.map(g=>`<div class="savedRow">
   <div class="saveList">${button("resume",`<img alt="" src="${cover(g)}"><span><b>${esc(g.title)} · ${esc(g.human)} ${gameCode(g)}</b>
   <small>${esc(savedMode(g))} · ${esc(g.scene)} · ${esc(g.date)}</small></span><em>${history?"回看":g.phase==="closed"?"看结局":"继续"}${icon("right")}</em>`,"",`data-i="${items.indexOf(g)}"`)}</div>
   ${history?"":button("archiveSaved","归档","link",`data-i="${items.indexOf(g)}" title="归档或重开《${esc(g.title)}》"`)}
   </div>`).join("")||`<p class="muted">${history?"尚无归档。归档后可在这里回看发言与反馈。":"暂无可以继续的对局。"}</p>`}</div>
  <p class="muted">对局自动保存在本机。请用原浏览器、原入口继续，清除本站数据会丢失席位。</p>
  ${info.group_edition?`<p class="muted">${exportHint(info)}</p>`:""}
  </div>`,"saveDialog");
}

export function confirmArchive(g,script,drafts){
 const phones=script?.table_mode==="records-v1";
 const seats=script?Object.keys(script.roles):[];
 modal(script?"归档或重开":"归档这局？",`<div class="dialogBody">
  <b>${esc(g.title)} · ${esc(g.human)} ${gameCode(g)}</b>
  <p>归档后这局将停止，不能继续发言或补写反馈。在「我的对局 → 已归档」可以回看聊天和已保存的反馈。</p>
  ${drafts?'<p class="draftWarning">还有未提交的反馈草稿。请先取消归档，点原处的小旗保存反馈。</p>':""}
  ${script?`<h3 id="restartLabel">${phones?"新局想拿哪部手机？":"选择新局的席位"}</h3>
    <div class="voteGrid restartSeats" role="radiogroup" aria-labelledby="restartLabel">
      ${seats.map(name=>`<label><input type="radio" name="restartSeat" value="${esc(name)}" ${name===g.human?"checked":""}>${esc(name)}${phones?"的手机":""}</label>`).join("")}
    </div>`:""}
  <p class="muted">${esc(gameMode(g))}　${script?"重开沿用本局剧本和模式"+(g.model?"，继续由 "+esc(g.model_provider)+" 按量计费。":"。"):"原模式或模型当前不可用。归档后可到大厅重新选择。"}</p>
  <div class="dialogFoot saveActions">${button("dismiss","取消","plain")}${button("archiveOnly","仅归档","soft")}${script?button("archiveRestart","归档并重开","primary"):""}</div></div>`,"archiveConfirm");
}

// Render only the ticket owner's server projection. No state or solution is
// inferred from phase, previous seats, or local storage.
export function readArchive(s,info){
 const notes=s.feedback||[];
 const who=m=>[m.id,m.actor,m.peer?"与"+(m.actor===s.human?m.peer:m.actor)+"私聊":"全桌"].map(esc).join(" · ");
 const result=s.phase==="closed"&&s.result;
 modal("归档回看",`<div class="dialogBody">
  <b>${esc(s.case.title)} · ${esc(s.human)} ${gameCode(s)}</b>
  <p class="muted">${esc(savedMode(s))} · ${esc(s.scene)} · ${result?"已结案":"未结案"} · 只读</p>
  <h3>保存的反馈 · ${notes.length}</h3>
  ${notes.map(n=>`<section class="savedNote"><b>${esc(n.category)} · ${n.ref?who(n.ref):"整局反馈"}</b>
   ${n.ref?`<details><summary>标记的原话</summary><p class="pre">${esc(n.ref.text)}</p></details>`:""}
   ${n.rating?`<p>${esc(n.rating.code)} · 主动 ${esc(n.rating.initiative)} · 自然 ${esc(n.rating.natural)} · 带队负担 ${esc(n.rating.burden)}</p>`:""}
   <p class="pre">${esc(n.note||(n.rating?"":"仅标记分类"))}</p></section>`).join("")||'<p class="muted">这局还没有保存过反馈。</p>'}
  ${info.group_edition?`<p class="muted">${exportHint(info)}</p>`:""}
  ${result?`<details class="archivedResult"><summary>查看结案判断与还原</summary>
    ${sheets(s)?compareSheets(s)+(full(s)?chapters(s):""):result.votes.map(v=>`<p><b>${esc(v.seat)} · ${esc(v.choice)}</b><br>${esc(v.reason)}</p>`).join("")}
    <p class="pre">${esc(result.answer.text)}</p></details>`:""}
  ${full(s)&&!result?s.materials.filter(p=>p.section).map(p=>`<details><summary>${esc(p.title)}</summary><p class="pre">${esc(p.text)}</p></details>`).join(""):""}
  <h3>本席发言记录 · ${s.messages.length}</h3>
  ${s.messages.map(m=>`<section class="savedTurn"><small>${esc(s.stages[m.stage-1]?.name)} · ${who(m)}</small><p class="pre">${esc(m.text)}</p></section>`).join("")||'<p class="muted">这局尚无发言。</p>'}
  <div class="dialogFoot">${button("historyShelf","返回已归档","soft")}${button("dismiss","关闭","primary")}</div>
 </div>`,"archivedGame");
}

export function help(s,info){
 const guide=s&&!["closed","voting"].includes(s.phase)?button("chatTips",icon("compass",16)+"新手指引 · 查看操作技巧"+icon("right",14),"soft"):"";
 const tips=`<h3>标记反馈与重开</h3><p>点发言旁的小旗标记那句话，可同时选择多项。右上角的小旗可写整局感受。点右上角的时钟打开「我的对局」，可以归档、换席重开或回看。${exportHint(info)}</p>`;
 const inviteHint=(s?.engine==="agent38"||s?.reply_upgrade)
  ? '<p>用新版接话时，切到「全桌」并选「自由接话」，按顺序输入 @名字 @名字 就能请多人回答。若本次只让一人先答，输入框上方会提示下一位。</p>':"";
 const readingHint='<p>选中发言或原文里的几个字，点「引用选段」。只引用不会指定接话人。想请某个人回答，可在正文里 @名字 或从「自由接话」中选人。接话中的秒数从每条回复开始等待时算起，含重试。</p><p>右上角的「字号」可调节正文大小。上下拖动输入框上沿可改变高度，双击上沿恢复默认。</p>';
 if(s?.host?.profiles){
  modal("这局怎么玩",`<div class="dialogBody helpBody">
    ${guide}
    <h3>开场 · 先猜一猜</h3>
    <p>你和其他玩家受邀一起查手机。你拿的是${esc(s.human)}的手机，不需要扮演机主。先看大家都能看到的资料，愿意的话记下猜测。开场不评分。</p>
    <h3>读本 · 对记录</h3>
    <p>点「翻看手机」领取个人原页，进入讨论再发公共线索。这桌没有隐藏任务。看不见的黑条可以跟另一端的玩家核对。</p>
    <p>点截图上方的「文字版」可选中其中几句。「复制本页」会复制整页转写。</p>
    ${readingHint}
    <h3>第一轮 · 聊机主</h3>
    <p>说说你对每个人的印象和依据。${s.case.response?"还要核对互加好友的月份和彼此的关系。":""}点「回复」引用原话，默认由原发言人接话。点「${listenLabel(s)}」可以让其他席位先说。点「问主持人」单独问流程或获取提示。</p>
    ${inviteHint}
    <h3>换轮 · 对照猜测</h3>
    <p>${s.case.response?"换轮后公布第一轮三问的阶段判断，解锁后续原页。第二轮可选「阶段复盘」，每次向全桌揭晓本段答案，不可撤回。想自己推到底可直接跳过。最后各席独立回答三问，再看完整还原。":"换轮后会公布原作中的人物描述。可以从「主持人」回看。按新一轮的原题继续推理，最后提交判断，看原作复盘。"}</p>
    ${tips}
    </div>`);
  return;
 }
 modal("怎么玩",`<div class="dialogBody helpBody">
    ${guide}
    ${!s?info.cases.map(c=>playStyle(c.id)).join(""):""}
    <h3>01　选角，读自己的剧本</h3>
    <p>你和其他人拿到的经历、线索可能不同。按自己的任务决定透露多少。拿不准的时候可以回到「角色本」，再读一次事发经过。</p>
    <h3>02　调查，交换发现</h3>
    <p>有的剧本可以自选调查区域，有的会在每一幕直接发放材料。拿到卡后，用自己的话转述。别人说的未必是真的。</p>
    <h3>03　让他们自己聊，或直接插话</h3>
    <p>追问某句话时，点发言编号旁的「回复」。默认请原发言人回答，公聊时可以点名换人。全桌回复大家都能看见，私聊回复只留在该私聊。点原话旁的 × 可取消回复，草稿会保留。</p>
    ${inviteHint}
    ${readingHint}
    <p>发给全桌默认自动接话，遇到有人点你会停下来。调整输入框下的条数，或点「${listenLabel(s)}」再听最多三条。对话上方的箭头提示在跟谁说话。点暂停只等当前这句结束。想单独聊，先切到对方的名字。</p>
    <p>切换频道时草稿分开保留。私聊原话和从中整理的判断都不会自动带到其他频道。发言旁的书签可以帮你回头核对口供。</p>
    <h3>04　封存选择，再看还原</h3>
    <p>${sheets(s)?"最后一幕有三道题，至少答一题。其他角色独立交卷，收齐后可逐题对照。":"最后一幕提交判断后，真实模式下的其他角色独立投票。"}完成后可以查看还原和原话。角色表现有疑点时，可在发言旁标记反馈，不影响对局。</p>
    ${tips}
    </div>`);
}
