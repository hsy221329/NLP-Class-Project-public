import {starter} from "./guide.js";
import {$, esc,number,avatar,icon,button,btnIcon,brand,cover,pick,modal,option,snippet} from "./ui.js";
import {pages,cards,briefs,other,notebook} from "./notebook.js";
import {full,sheets,revealLink,answerSheet,chapters,compareSheets} from "./full.js";
import {mountReview} from "./review.js";
import {original,originalIntro} from "./originals.js";
import {warmup,readingIntro,recapButton} from "./host.js";
import {gameCode,gameMode,listenLabel,releaseMenu,exportHint} from "./lobby.js";

export const peers=s=>Object.keys(s.case.roles).filter(r=>r!==s.human);
export const usingNative=(s,ui)=>s.engine==="agent38"||!!s.reply_upgrade&&ui.newDialogue;
export function draftHint(s,ui){
  if(s.phase!=="talk")return "可以先写草稿，进入讨论后发送…";
  if(ui.room)return "只和"+ui.room+"说…";
  if(ui.quote?.key&&ui.quote.mode!=="cite")return "回复这条发言…";
  if(ui.target)return "请"+ui.target+"接话…";
  return usingNative(s,ui)?"发给全桌，可用 @名字 点一位或多位…":"分享发现，或直接问一个人…";
}
const attr=m=>`data-key="${esc(m.key)}"`;
const phones=s=>s.guide?.mode==="records-v1";
const seatLabel=(s,n)=>esc(n)+(phones(s)?"的手机":"");
const role=(s,n)=>`${avatar(n,s.case.roles)} <strong>${seatLabel(s,n)}</strong>`;
const first=(s,room)=>s.messages.filter(m=>other(s,m)===room);
const stageTag=(s,i)=>original(s)?esc(s.stages[i-1].name):`第 ${i} 幕 · ${esc(s.stages[i-1].name)}`;

export function replyBadge(s,ui){
  if(s.mode==="practice"||s.model)return gameMode(s);
  if(s.local_roles)return "本机接席";
  if(s.openlux)return "OpenLux";
  if(s.reply_upgrade)return ui.newDialogue?"DeepSeek · v"+(s.host?.version||"3.8"):"DeepSeek · 旧版接话";
  if(s.host?.version)return "DeepSeek · v"+s.host.version;
  return s.engine==="agent38"?"DeepSeek · v3.8":s.engine==="agent35"?"DeepSeek · v3.5":"DeepSeek";
}

function phaseBar(s,ui,releases){
  const p=s.phase;
  const stageActs={
    warmup:button("openBook","翻看手机"+icon("next"),"primary"),
    reading:button("start",(s.draw.quota?"开始搜证":"进入讨论")+icon("next"),"primary"),
    draw:button("pickCards",icon("draw")+"继续搜证　"+s.draw.count+"/"+s.draw.quota,"primary"),
    talk:s.stage<s.stages.length?button("advance",(original(s)?"进入下一轮":"进入下一幕")+icon("next"),"primary"):button("solve",icon("ballot")+(original(s)||sheets(s)?"提交判断":"投票结案"),"primary"),
    voting:button("count",sheets(s)?"继续收卷":"继续计票","primary"),
    closed:button("ending","查看结局"+icon("right"),"primary")
  };
  const badge=esc(replyBadge(s,ui));
  return `<header class="gameTop">
    <div class="headStart">${brand()}<span class="vbar"></span>
       <div class="gameName"><strong>${esc(s.case.title)}</strong>
       ${s.mode==="live"?`<span class="liveDot" title="${badge}">${badge}</span>`:""}</div>
    </div>
    <div class="stages">
    ${s.host?.profiles&&["warmup","reading"].includes(p)?`<span class="now"><i>${icon(p==="warmup"?"people":"book",15)}</i>${p==="warmup"?"开场破冰":"读本"}</span><i class="thread"></i>`:""}
    ${s.stages.map((x,i)=>`<span class="${i<s.stage-1||s.phase==="closed"?"done":i===s.stage-1&&(!s.host?.profiles||!["warmup","reading"].includes(p))?"now":""}">
     <i>${i<s.stage-1||s.phase==="closed"?icon("check",13):number(i+1)}</i>${esc(x.name)}</span>`).join('<i class="thread"></i>')}
    <i class="thread"></i><span class="${["closed","voting"].includes(p)?"now":""}"><i>${icon("ballot",14)}</i>结案</span></div>
    <div class="headEnd">${btnIcon("help","help","玩法与规则")}${btnIcon("games","rewind","我的对局")}${btnIcon("feedback","report","本局反馈")}${button("archiveHere","归档或重开","link archiveTop")}${stageActs[p]}${releaseMenu(releases,s.game_release)}</div>
  </header>`;
}

function intro(s,ui){
  if(s.phase==="warmup")return warmup(s,ui);
  if(s.host?.profiles)return readingIntro(s,pages(s).length);
  if(original(s))return originalIntro(s,pages(s));
  const n=pages(s).length;
  const rules=pages(s).filter(p=>p.kind==="rule");
  const me=s.case.roles[s.human];
  return `<section class="welcome"><div class="heroBand"><img src="${cover(s.case)}" alt="">
    <div><div class="mono">${esc(s.case.title)}　/　入场</div>
    <h1>你是${esc(s.human)}</h1><p>${esc(me)}</p></div></div>
    <div class="pad">
     <p class="lead">${esc(s.case.summary)}</p>
     <div class="readTip">${icon("lock",16)} 只有你能看见以下内容</div>
     <h3>你的任务</h3>
     <p class="pre">${esc(rules.map(r=>r.text.replace(/^[\s\S]*?你的任务\s*/,"").split(/你（.{1,18}）的部分证据/)[0].trim()).join("\n")||s.case.question)}</p>
     <h3>同桌玩家</h3>
     <div class="cast">${peers(s).map(n=>`<div>${role(s,n)}<span>${esc(s.case.roles[n])}</span></div>`).join("")}</div>
     <h3>开局约定</h3>
     ${briefs(s).map(p=>`<p>${esc(p.text)}</p>`).join("")}
     <p>角色情报各不相同，可以公聊或私下讨论。${sheets(s)?"末幕各席独立回答三问，交齐后可以逐题对照。":"你的判断只能提交一次，投票后再看还原。"}</p>
     <div class="introBottom">${button("bigBook",icon("book")+`打开角色本 · ${n} 页`,"soft")}${button("start",(s.draw.quota?"读好了，去搜证":"读好了，开始讨论")+icon("next"),"primary")}</div>
    </div></section>`;
}

function drawPanel(s){
  const d=s.draw;
  const recent=cards(s).filter(c=>c.stage===s.stage && c.kind==="card");
  return `<div class="drawRoom"><div class="pad">
    <div class="kicker"><i></i>${stageTag(s,s.stage)} · 搜证</div>
    <h1>去哪里调查？</h1>
    <p>${esc(d.hint||"点击任一区域，取得一张线索卡。")} 这里只显示你还能调查的区域。</p>
    ${s.messages.length?button("lookBack",icon("rewind",14)+"翻看上幕口供","link lookBack"):""}
    <div class="quota"><span>已获得 ${d.count} / ${d.quota}</span><div>${Array.from({length:d.quota},(_,j)=>`<i class="${j<d.count?"filled":""}"></i>`).join("")}</div></div>
    <div class="pools">${d.options.map(n=>button("draw",`${Object.hasOwn(s.case.roles,n)?avatar(n,s.case.roles,"lg"):`<span class="avatar lg symbol">${icon("layers",23)}</span>`}<b>${esc(n)}</b><em>抽一张 ${icon("right",13)}</em>`,"pool",`data-name="${esc(n)}"`)).join("")}</div>
    <div class="autoDraw">${button("drawAll","帮我抽完本轮","link")}</div>
    <h3>这一幕的发现</h3>
    <div class="newFinds">${recent.map(c=>`<div><b>${esc(c.subject)}</b><p class="pre">${esc(c.text)}</p></div>`).join("")||'<p class="muted">选好区域后，新线索会在这里出现。搜证结束就能和其他人讨论。</p>'}</div>
    </div></div>`;
}

function chatLines(text,label=""){
  const names=label.match(/ · 左 (.+?) \/ 右 (.+)$/u);
  return text.split("\n").map(line=>{
    const mark=line.match(/^〔(左|右)〕/);
    if(!mark)return '<span class="chatMeta">'+esc(line)+'</span>';
    const side=mark[1]==="右"?"right":"left";
    const name=names?names[side==="left"?1:2]:"";
    return '<span class="chatLine '+side+'" data-speaker="'+esc(name)+'"><small>'+esc(mark[0])+'</small>'+esc(line.slice(mark[0].length))+'</span>';
  }).join("\n");
}
function attachedRecord(p,offset){
  const chat=/^〔[左右]〕/m.test(p.text);
  return '<div class="attachedRecord"><div class="recordLabel"><strong>'+esc(p.label)+'</strong>'+
    button("copySheet",icon("copy",14)+"复制原文","quickReply",'aria-live="polite"')+
    '</div><div class="recordLines quoteSource'+(chat?' chatRecord':'')+'" data-offset="'+offset+'" tabindex="0">'+
    (chat?chatLines(p.text,p.label):esc(p.text))+'</div></div>';
}

// Preserve transcript bytes. Only lay out ordinary AI speech, using escaped
// text, a small emphasis syntax and visual breaks outside quoted material.
export function speech(text){
  const inline=line=>esc(line).replace(/\*\*([^*\n]{1,90})\*\*/g,"<strong><span hidden>**</span>$1<span hidden>**</span></strong>");
  const lines=text.split("\n");
  if(lines.length===1&&text.length>=100){
    let end=0;
    const stack=[], pairs={"“":"”","‘":"’","「":"」","『":"』","（":"）",'"':'"'};
    const blocks=[];
    for(let i=0;i<text.length;i++){
      const c=text[i];
      if(c===stack.at(-1))stack.pop();
      else if(pairs[c])stack.push(pairs[c]);
      if(!stack.length&&/[。！？；]/.test(c)&&i-end>=29&&text.length-i>10){
        blocks.push(text.slice(end,i+1));end=i+1;
      }
    }
    if(end)return [...blocks,text.slice(end)].map(line=>'<span class="speechPart">'+inline(line)+'</span>').join("");
  }
  return lines.map(line=>/^\s*[-*•]\s+/.test(line)
    ? '<span class="speechItem">'+inline(line)+'</span>':inline(line)).join("\n");
}
const selectable=(html,offset=0)=>html?'<div class="quoteSource" data-offset="'+offset+'">'+html+'</div>':"";
function messageBody(m,mine){
  const pages=m.excerpts;
  const comment=pages?.length?m.comment:m.text;
  const notice=m.reported&&comment?'<small class="reportNotice">玩家转述 · 未核对</small>':"";
  if(pages?.length){
    const copyAll=pages.length>1?'<div class="recordLabel"><span>'+pages.length+' 份原文</span>'+
      button("copySheet",icon("copy",14)+"复制全部原文","quickReply",'data-all-records aria-live="polite"')+'</div>':"";
    let pos=comment.length;
    const records=pages.map(p=>{
      // The server verifies comment + headers + documents before publishing.
      const head="【"+p.label+"】\n";
      const start=m.text.indexOf(head+p.text,pos)+head.length;
      pos=start+p.text.length;
      return attachedRecord(p,start);
    });
    const long=pages.length>2||pages.length>1&&pages.reduce((n,p)=>n+p.text.length,0)>220;
    const body=long?records[0]+'<details class="restRecords"><summary>另有 '+(records.length-1)+
      ' 份原文 · 展开核对</summary>'+records.slice(1).join("")+'</details>':records.join("");
    return notice+selectable(speech(comment))+'<div class="attachedRecords">'+body+copyAll+'</div>';
  }
  // Older receipts can include prose on either side of a single excerpt.
  const p=m.passage;
  if(p)return selectable(esc(p.before))+attachedRecord(p,m.text.indexOf(p.text,p.before.length))+
    selectable(esc(p.after),m.text.length-p.after.length);
  if(m.presentation==="transcript"&&/^〔[左右]〕/m.test(m.text))
    return '<div class="quoteSource chatRecord" data-offset="0">'+chatLines(m.text)+'</div>';
  return notice+selectable(mine||m.presentation||/〔(?:聊天|左|右|系统)/.test(m.text)?esc(m.text):speech(m.text));
}

function message(s,ui,m){
  const mine=m.actor===s.human;
  const cite=m.quote?s.messages.find(x=>x.id===m.quote && (!x.peer || other(s,x)===other(s,m))):null;
  const marked=ui.marks.includes(m.key);
  const a=attr(m);
  return `<article class="msg ${mine?"mine":""} ${marked?"marked":""}" data-message="${esc(m.key)}">
   ${avatar(m.actor,s.case.roles)}
   <div class="bubbleCol">
    <div class="lineMeta"><strong>${seatLabel(s,m.actor)}${mine?" · 我":""}</strong><span>${esc(m.id)}</span>
    ${!mine&&s.mode==="practice"?'<em class="practiceLine">预写台词</em>':""}
    ${m.peer?icon("lock",12):m.target?`<em class="${m.target===s.human?"highlight":""}">请${m.target===s.human?"你":esc(m.target)}接话</em>`:""}
    ${m.presentation==="transcript"?'<em class="pageSource">手机原页转写</em>':m.presentation==="clarification"?'<em>待核对</em>':""}
    ${m.presentation==="transcript"?button("copySheet",icon("copy",15)+"复制本页","quickReply",'aria-live="polite"'):""}
    ${m.presentation==="alignment"?'<em class="pageSource">两页拼接 · 仅据双方贴文</em>'+button("copySheet",icon("copy",15)+"复制对话","quickReply",'aria-live="polite"'):""}
    ${!mine&&s.phase==="talk"?button("reply",icon("reply",14)+"回复","quickReply",
      `${a} aria-label="回复${esc(m.actor)}的${esc(m.id)}" title="引用这句，默认请${esc(m.actor)}回答${m.peer?"":"，正文可另点名"}"`):""}</div>
    <div class="bubble">${cite?button("locate",`${esc(cite.actor)}　${esc(snippet(m.cite?.text||cite.text,72))}`,"inlineQuote",attr(cite)):""}${messageBody(m,mine)}</div>
    ${m.preview?button("viewPair",icon("book",15)+"查看两页拼接 · "+m.preview.count+" 条","quickPair",a):""}
   </div>
   <div class="messageTools">
    ${s.phase==="talk"?btnIcon("cite","quote","引用 · 可先选中文字，不指定接话人",a):""}
    ${btnIcon("mark","save",marked?"取消收藏":"收藏原话",a)}
    ${btnIcon("feedback","report","反馈这条发言",a)}</div>
  </article>`;
}
export function viewPair(m){
  const p=m?.preview;
  if(!p)return;
  const note=[p.missing?`${p.missing} 处两页都看不清`:"",p.disputed?`${p.disputed} 处两端文字不同，保留两个版本`:""].filter(Boolean);
  const lines=esc(p.text).replace(/(^|\n)(〔[^\n〕]+〕)/g,"$1<strong>$2</strong>");
  modal("两页拼接",`<div class="dialogBody pairReader">
    <div class="pairHead"><strong>${esc(p.refs.join(" ＋ "))}　·　${p.count} 条</strong>
    ${button("copySheet",icon("copy",15)+"复制对话","soft",'aria-live="polite"')}</div>
    <p>只按这两条已分享的转写排列。姓名指手机里的发言人，文字以截图为准。${esc(note.join("，"))}</p>
    <div class="pairText" tabindex="0">${lines}</div>
    </div>`,"paired");
}
export function transcript(s,ui){
 const history=first(s,ui.room);
 let stage=0;
 let content="";
 for(const m of history){
   if(m.stage!==stage){
     stage=m.stage;
     content+=`<div class="divider"><span>${stageTag(s,stage)}</span></div>`;
   }
   content+=message(s,ui,m);
 }
 if(stage!==s.stage)content+=`<div class="divider"><span>${stageTag(s,s.stage)}</span></div>`;
 if(!ui.room&&stage!==s.stage&&s.phase==="talk")content+=`<div class="stagePrompt"><div class="kicker">${icon("eye",18)} ${original(s)?"主持人原题":"本幕话题"}</div><p class="pre">${esc(s.prompt)}</p>
   ${s.host?.profiles&&s.stage===1?'<small class="originalGloss">线上说明　题目里的「你们」指各位机主。说说你从哪条记录看出来的。</small>':""}
   ${s.host?.profiles&&s.stage===1&&Object.values(ui.impressions).some(t=>t.trim())?button("openNotes","查看我的开场猜测"+icon("right",14),"link"):""}
   ${recapButton(s)}
   ${briefs(s).length&&original(s)?button("host",(s.stage===1?"查看开场公示":full(s)?"回看本轮原题":"查看前情摘录")+icon("right",14),"link"):""}
   ${cards(s).filter(c=>c.stage===s.stage).length?button("finds",(original(s)?"查看本轮线索":"翻看这一幕的线索")+icon("right",14),"link"):""}</div>`;
 if(s.phase==="draw")content+=`<div class="emptyChat">搜证结束后可继续讨论。<br>${button("pickCards","返回搜证","soft")}</div>`;
 if(!history.length&&s.phase==="talk")content+=`<div class="emptyChat">${ui.room?
   `${icon("lock",21)}<strong>这里只有你和${esc(ui.room)}</strong>私聊原话不会自动带回全桌。`:
   `<strong>谁先开个头？</strong>${s.mode==="practice"?"试着发一句话，或看看预写台词。":"没想好说什么？点「听他们聊」，想插话随时发。"}<br>${button("listen",icon("play",15)+listenLabel(s),"soft")}${s.mode==="live"?'<div class="firstTips">'+(s.spellings?'<span>名字难打？打拼音也能点名。</span>':'')+'<span>点「回复」请原作者接话。选中一段再引用，大家都能接。</span></div>':""}`}</div>`;
 if(s.phase==="closed")content+=`<div class="divider"><span>本局已结案</span></div>`;
 return content;
}

function tabs(s,ui){
 return `<div class="roomBar"><div class="channels">
  ${button("room",icon("people",17)+"全桌",pick(ui.room,""),'data-name=""')}
  ${peers(s).map(n=>button("room",icon("lock",13)+esc(n),pick(ui.room,n),`data-name="${esc(n)}" title="和${esc(n)}私聊"`)).join("")}
  </div><div class="chatActions">
    <button type="button" id="denseGoals" aria-expanded="false">目标</button>
    <button type="button" id="denseToggle" aria-pressed="false" title="聊天区太小？切换紧凑阅读，Esc 退出">${icon("expand",15)}<span>紧凑阅读</span></button>
    ${btnIcon("search","search","查找原话")}</div></div>`;
}

function goalBar(s){
  if(s.phase==="closed")return "";
  const g=s.guide;
  const goal=g?.goal||s.case.question;
  const focus=g?.current||s.prompt;
  if(!goal&&!focus)return "";
  return `<section class="goalBar" aria-label="玩法说明与目标">
    ${goal?`<div><b>整局目标</b><span>${esc(goal)}</span></div>`:""}
    ${focus&&goal!==focus?`<div><b>${s.phase==="warmup"?"破冰":s.phase==="reading"?"读本":"本轮"}</b><span>${esc(focus)}</span></div>`:""}
    ${g?.sharing?`<small>${icon("people",14)}${esc(g.sharing)}</small>`:""}
  </section>`;
}

export function replyPreview(ui,line,respondents){
  if(!line)return "";
  const direct=ui.quote.mode!=="cite";
  const same=direct&&(!respondents||respondents===line.actor);
  const who=esc(line.actor);
  return `<div class="replying${direct?" directed":""}">
    ${icon(same?"reply":"quote",15)}<b>${same?"回复":"引用"}${who} · ${esc(line.id)}</b>
    <span>${esc(snippet(ui.quote.cite?.text||line.text,76))}</span>
    ${btnIcon("unquote","close",direct?"取消回复":"取消引用")}</div>`;
}

export function composer(s,ui){
  if(s.phase==="closed")return `<div class="closedBar">${button("home","回到选本","soft")}${button("ending",(sheets(s)?"答卷和还原":"投票和还原")+icon("next"),"primary")}</div>`;
  if(s.phase==="voting")return `<div class="closedBar"><span>已收 ${s.voted+1} / ${Object.keys(s.case.roles).length} ${sheets(s)?"份答卷":"票"}</span>${button("count",sheets(s)?"继续收卷":"继续计票","primary")}</div>`;
  const quote=ui.quote&&s.messages.find(m=>m.key===ui.quote.key&&other(s,m)===ui.room);
  const draft=Object.hasOwn(ui.drafts,ui.room)?ui.drafts[ui.room]:"";
  const room=ui.room;
  const can=s.phase==="talk";
  return `<section class="compose ${room?"private":""} ${!can?"draftOnly":""}">
    ${can&&s.mode==="live"&&s.reply_upgrade&&!s.model&&!s.local_roles&&!s.openlux?`<div class="replyModes">
      <label title="只用于接下来的回复，不改动旧记录"><input id="newDialogue" type="checkbox" ${ui.newDialogue?"checked":""}>使用新版接话 · v${esc(s.host?.version||"3.8")}</label>
    </div>`:""}
    <div id="reference" aria-live="polite">${replyPreview(ui,quote)}</div>
    <div class="spelling" ${can?"":"hidden"}>
      ${can&&s.spellings?`<button data-do="helpNames" aria-expanded="false" title="点选姓名，或用拼音直接点名"><span>名字难打？</span>试试拼音</button><div id="nameHints" hidden></div>`:""}
      ${can?button("chatTips",icon("compass",14)+"新手指引","chatTips",'aria-haspopup="dialog"'):""}
      <div class="replyHint"><span aria-live="polite"></span></div>
    </div>
    <div id="dictationStatus" role="status" hidden></div>
    <div class="inputRow"><textarea id="draft" rows="2" maxlength="1100" placeholder="${esc(draftHint(s,ui))}" aria-label="发言">${esc(draft)}</textarea>
      ${can?button("dictate",icon("mic",19),"square mic",'aria-pressed="false" aria-label="语音输入" title="语音输入 · 浏览器可能联网识别，转写后自行发送"'):""}
      ${button("send",icon("send",20),"send",`aria-label="发送" title="发送 · Enter" ${!can||!draft.trim()?"disabled":""}`)}</div>
    <div class="composeFoot">
     ${!can?'<span class="muted">草稿只在本机保存</span>':room?`<span>${icon("lock",14)} 仅${esc(room)}可见</span>${button("room","回到全桌","link",'data-name=""')}`:
       `<div class="hgroup"><select id="target" aria-label="优先接话的人">${option("自由接话","",ui.target)}${peers(s).map(n=>option("请"+n+"接话",n,ui.target)).join("")}</select>
       <select id="auto" aria-label="自动接话条数">${[0,1,2,3].map(n=>option(n?`${s.mode==="live"?"最多":"自动"} ${n} 条`:"手动接话",n,ui.auto)).join("")}</select></div>
       <div class="hgroup">${button("step","接一句","link") }${button("listen",icon("play",14)+listenLabel(s),"soft")}</div>`}
     ${room&&can?button("step","让对方接话","soft"):""}
    </div>
  </section>`;
}

function practiceBanner(liveEnabled){
  return `<div id="practiceBanner" role="note">
    <strong>离线演练</strong><span>仅预写台词，无 AI 回复</span>
    ${liveEnabled?button("liveLobby","回大厅选「真实对局」","link"):'<span>请从真实对局入口开新局</span>'}
  </div>`;
}

export function table(s,ui,liveEnabled=false,releases){
  const inTalk=["talk","voting","closed"].includes(s.phase)||(s.phase==="draw"&&ui.lookBack);
  const finds=cards(s).filter(c=>c.stage===s.stage).length;
  return `<div class="table ${ui.collapsed?"collapsed":""} ${ui.mobileOpen?"drawerOpen":""}">
    ${phaseBar(s,ui,releases)}
    <div class="workspace">
     <button type="button" class="scrim" data-do="toggleSide" aria-label="关闭手册"></button>
     <aside class="notebook">${notebook(s,ui)}</aside>
     <section class="floor" aria-label="当前剧本">
       ${s.mode==="practice"?practiceBanner(liveEnabled):""}
       <div class="floorHeader"><div class="seatMe">${button("toggleSide",icon("book",17)+"手册"+(finds?`<b title="本幕线索">${finds}</b>`:""),"soft mobileBook")}${role(s,s.human)}<span>${esc(s.case.roles[s.human])}</span></div>
       <div>${revealLink(s)}${s.host?button("askHost",icon("chat",15)+"问主持人","link hostAccess"):""}${original(s)?(s.host?"":button("host","主持人","link")):button("goal","我的任务","link")}<small>${s.phase==="warmup"?"开场破冰":s.host?.profiles&&s.phase==="reading"?"读本":esc(s.scene)+" · "+s.stage+"/"+s.stages.length}</small></div></div>
       ${goalBar(s)}
       ${inTalk?tabs(s,ui):""}
       <div class="scrollZone ${inTalk?"chat":""}" id="scrollZone" tabindex="0">${inTalk?transcript(s,ui):["warmup","reading"].includes(s.phase)?starter(s,ui)+intro(s,ui):drawPanel(s)}</div>
       <div id="activity" aria-live="polite"></div>
       <div id="compose">${!["warmup","reading"].includes(s.phase)?composer(s,ui):""}</div>
     </section>
    </div>
  </div>`;
}

export function advance(s){
 const n=s.stages[s.stage];
 if(original(s)){
   modal("进入"+esc(n.name),`<div class="dialogBody"><p>${full(s)?"确认后向全桌揭晓第一轮三问的阶段判断，解锁后续原页。无法退回本轮。":s.host?.recap_pending?"确认后会揭晓第一轮人物复盘，无法退回本轮。":""}已领取的原页和聊天记录仍可以查看。</p>
    <div class="dialogFoot">${button("dismiss","再聊一会儿","soft")}${button("next","确认进入"+icon("next"),"primary")}</div></div>`);
   return;
 }
 modal("进入下一幕",`<div class="dialogBody"><h3>${esc(n.name)}</h3><p>当前口供和手中材料都会保留。${n.quota?`每人可以再抽 ${n.quota} 张卡。`:"按本幕约定发放新材料。"}进入后无法回到本幕。</p>
  <div class="dialogFoot">${button("dismiss","再聊一会儿","soft")}${button("next","确认进入"+icon("next"),"primary")}</div></div>`);
}
export function solve(s,ui){
 if(sheets(s))return answerSheet(s,ui);
 modal("封存判断",`<div class="dialogBody"><h3>${esc(s.case.question)}</h3>
   <div class="voteGrid">${s.options.map(x=>`<label><input type="radio" name="suspect" value="${esc(x)}" ${x===ui.choice?"checked":""}>${esc(x)}</label>`).join("")}</div>
   <label for="reason">你的依据和仍没想通的事</label>
   ${phones(s)?'<p class="muted">哪条记录能确认机主本人，哪条能确认当天拿到的角色？如果关键记录只有你看过，可以先回去跟大家说。</p>':""}
   <textarea id="reason" maxlength="1400" rows="5" placeholder="可选，提交后可以回头对照。">${esc(ui.reason||"")}</textarea>
   <p class="muted">${s.mode==="live"?"提交后其他角色独立投票，看不到你的选择。":"演练中只有你投票。"}提交后无法继续讨论。</p>
   <div class="dialogFoot">${button("dismiss","再想想","soft")}${button("commitVote","提交判断"+icon("ballot"),"primary")}</div></div>`);
}
export function ending(s,ticket,canCall,info={}){
 const r=s.result,a=r.answer;
 const mine=r.votes[0],answer=a.target;
 const headline=sheets(s)?"三问还原 · 答卷已收齐":answer?(answer===mine.choice?"你的判断与还原一致":"你的判断与还原不同"):"这份谜题留给你判断";
 const report=r.resolution||(r.practice?"离线演练，其他席位没有投票。":r.majority?"过半数选择了「"+r.majority+"」。":"没有选项获得过半数票。");
 modal("结案记录",`<div class="dialogBody resultBody">
   <div class="kicker">${esc(s.case.title)}　/　${esc(s.human)} ${gameCode(s)}</div>
   <h2>${headline}</h2><p>${esc(report)}</p>
   ${r.tally&&!r.practice&&!sheets(s)?`<p class="muted">${Object.entries(r.tally).map(([k,n])=>esc(k)+" "+n+" 票").join("　·　")}</p>`:""}
   <div class="dialogFoot saveActions">${button("feedback",icon("report",16)+"写反馈","soft")}${button("compareAnswer",icon("book",16)+(original(s)?"对照原作复盘":"对照剧本还原"),"soft")}</div>
   ${info.group_edition?`<p class="muted">${exportHint(info)}</p>`:""}
   ${sheets(s)?compareSheets(s):`${r.practice?"":'<h3>各席投票</h3><p class="muted">以下是玩家在揭晓答案前提交的判断。即使投中了，理由也可能有误。</p>'}
   <div class="ballots">${r.votes.map(v=>`<div>${role(s,v.seat)}<span>${icon("next",15)} ${esc(v.choice)}${v.confidence?" · "+esc(v.confidence):""}</span><p>${esc(v.reason||"未填写理由")}</p>
     ${v.doubt?`<p class="muted">仍有疑问　${esc(v.doubt)}</p>`:""}</div>`).join("")}</div>`}
   <details><summary>本机复盘编号</summary><p>供研究者在本机定位反馈与发言记录。编号不能用于登录。</p><code>${esc(r.review_id)}</code>
   <p class="muted">${info.group_edition?"导出反馈时会自动包含对局编号，无需手动复制。":r.practice?"演练使用预写台词，没有模型草稿。":"可直接在上方选择一条角色发言，在本机查看逐句报告。报告含剧透与私聊。"}</p></details>
   <h3 id="answerHeading" tabindex="-1">${original(s)?"原作复盘":"剧本还原"} ${answer?"· "+esc(answer):""}</h3>
   ${s.materials.filter(p=>p.publication==="solution").map(p=>`<details open><summary>补充复盘 · ${esc(p.title)}</summary><p class="muted">${esc(p.ref)}</p><p class="pre">${esc(p.text)}</p></details>`).join("")}
   ${full(s)?chapters(s):""}
   ${original(s)&&a.ref?`<p class="muted">${esc(a.ref)}</p>`:""}
   <p class="pre">${esc(a.text)}</p>
   ${a.endings?`<details><summary>查看剧本的不同结局</summary><p>需结合本局揭露的秘密自行对照。</p><p class="pre">${esc(a.endings)}</p></details>`:""}
   <div class="dialogFoot saveActions">${button("dismiss","回看原话","soft")}${button("home","返回选本","soft")}${button("archiveHere","归档或重开","primary")}</div>
 </div>`,"ending");
 if((info.review_available??!info.group_edition)&&s.phase==="closed"&&s.mode==="live"&&!r.practice&&r.review_turns?.length){
   mountReview(r.review_turns,ticket,r.review_flags||[]);
 }
}
