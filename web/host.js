// This module receives only the current seat's projected view. Impressions are
// local to that seat. Only an explicit compose action can copy one to the table.
import {$,api,avatar,button,btnIcon,esc,icon,modal,notice,number} from "./ui.js";
import {sheet} from "./originals.js";
import {publicRules} from "./reading.js";
import {full,sheets} from "./full.js";

const profiles=s=>s.materials.filter(p=>p.kind==="public");
const entries=(s,stage=s.stage-1)=>s.materials.filter(p=>p.recap_of===stage);
const note=(ui,name)=>Object.hasOwn(ui.impressions,name)?ui.impressions[name]:"";
const nameList=s=>Object.keys(s.case.roles);
const label=(s,name)=>esc(s.case.roles[name]);

export function profileRail(s){
  return `<div class="railHead"><span>${icon("people")} 开场公示</span><div><small>点图放大</small>${btnIcon("toggleSide","sidebar","收起手册")}</div></div>
    <div class="materialList profileRail"><div class="publicSheets">${profiles(s).map(p=>`<div><b>${esc(p.title)}</b>${sheet(p)}</div>`).join("")}</div></div>`;
}

export function warmup(s,ui){
  return `<section class="welcome originalWelcome prelude"><div class="pad">
    <div class="kicker">${icon("people",17)} 开场破冰　/　主持人原文</div>
    <h2>先看看机主的资料</h2>
    <p class="lead">${esc(s.case.summary)}</p>
    <section class="firstNotes">
      <div class="hostSplit"><h3>我的第一印象</h3><small>选填 · 只保存在本机</small></div>
      <p>${s.mode==="live"?"你和另外 "+(nameList(s).length-1)+" 位 AI 玩家各查一部手机":"每个席位查一部手机"}，不用扮演机主。点名字看公开资料，换轮时可以和原作对照。</p>
      ${nameList(s).map(name=>{
        const page=profiles(s).find(p=>p.title===s.case.roles[name]);
        return `<div class="firstRow">${button("openSheet",avatar(name,s.case.roles)+esc(name)+icon("expand",13),"showProfile",`data-id="${esc(page.id)}" title="查看${label(s,name)}的公开资料"`)}
          <input aria-label="${esc(name)}的第一印象" type="text" data-impression="${esc(name)}" maxlength="120" placeholder="职业、性格、喜好都行" value="${esc(note(ui,name))}"></div>`;
      }).join("")}
    </section>
    <div class="originalActions"><span>猜错也没关系，开场不判对错。</span>
      ${button("openBook","翻看手机"+icon("next"),"primary")}</div>
  </div></section>`;
}

export function readingIntro(s,n){
  return `<section class="welcome originalWelcome"><div class="pad">
    <div class="kicker">${icon("book",17)} 读本　/　线上玩法说明</div>
    <h2>你拿到的是${esc(s.human)}的手机</h2>
    <p class="lead">你是受邀查记录的玩家。先翻自己的手机，想想哪些记录能印证刚才的猜测。黑条挡住的那半句话，另一部手机上也许能看到。</p>
    <div class="originalDeal"><div><small>人物本 · ${full(s)?"第一轮":"原册选页"}</small><strong>${label(s,s.human)}</strong>
      <span>${full(s)?"本轮解锁":"本次选用"} ${n} 页，保留原册页码</span></div>${button("bigBook",icon("expand",16)+"打开原册","soft")}</div>
    <h3>第一轮要聊什么？</h3>
    <p>说说各位机主是什么样的人，举出一两处依据。题目里的「你们」指机主。想看同一段对话，可以报出日期，请拿着另一部手机的玩家补全。</p>
    <p class="muted">${full(s)?"还要核对每对机主互加好友的月份和彼此的关系。先按时间交流，下一轮再解锁剩余原页。":"这一局选取了原作中与 7 月 21 日有关的片段。没有收录的问题不用补答。"}</p>
    <div class="originalActions">${button("host",icon("people",17)+"查看开场公示","link openPublic")}
      ${button("start","读好了，开始讨论"+icon("next"),"primary")}</div>
  </div></section>`;
}

export function notesPanel(s,ui){
  if(!s.host?.profiles)return "";
  const notes=nameList(s).filter(n=>note(ui,n).trim());
  return `<div class="firstMemo"><h4>我的开场猜测</h4>
    ${notes.map(n=>`<div><b>${esc(n)}</b>　${esc(note(ui,n))}
      ${s.phase==="talk"&&!ui.room?button("draftImpression","放入草稿","link",`data-name="${esc(n)}"`):""}</div>`).join("")||'<p class="muted">开场没有记录猜测。</p>'}
    ${recapButton(s)}</div>`;
}

export function recapButton(s){
  return entries(s).length?button("showRecap",icon("rewind",15)+(s.host?.profiles&&!full(s)?"回看人物复盘":"回看上一轮复盘"),"soft recapLink"):"";
}

// This note belongs to the edition, outside the quoted original.
export const excerptNote=p=>p.publication==="recap"&&!p.recap_of&&!p.scan?
  '<p class="muted">选页说明　这里接续原作省略的一段讨论。下文是全桌已知的前情，可以直接用来推理。</p>':"";

export function showRecap(s,ui){
  const rows=entries(s);
  const context=s.materials.filter(p=>p.stage===s.stage&&p.publication==="recap"&&!p.recap_of&&!p.scan);
  if(!rows.length)return;
  modal(esc(s.stages[s.stage-2].name)+"复盘",`<div class="dialogBody">
    <div class="kicker">${icon("book",16)} 原作摘句 · 全桌已收到</div>
    ${context.map(p=>`<h3>${esc(p.title)}</h3>${excerptNote(p)}<p class="muted">${esc(p.ref)}</p><p class="pre">${p.title==="第一轮线索补页"?publicRules(p.text):esc(p.text)}</p>`).join("")}
    ${full(s)?'<p class="muted">这是第一轮的阶段判断。第二轮剩余手机页与新线索已经解锁，按原题继续讨论。</p>':s.host?.profiles?'<p class="muted">看看哪些和你想的一样。这里只摘录原作对人物的描述，没有提到的细节不判对错。</p>':""}
    <div class="recapRows">${rows.map(r=>`<article>
       <div class="hostSplit"><b>${esc(r.title)}</b><small>${esc(r.ref)}</small></div>
       ${note(ui,r.title).trim()?`<p class="myGuess">你当时猜　${esc(note(ui,r.title))}</p>`:""}
       <p class="pre">${esc(r.text)}</p></article>`).join("")}</div>
    <div class="dialogFoot">${button("dismiss","继续"+esc(s.scene)+icon("next",16),"primary")}</div>
  </div>`,"hostRecap");
}

const faq=s=>{
  const topics={task:"现在做什么？",players:"同桌指谁？",...s.host.questions,role:s.guide?.mode==="records-v1"?"我扮演机主吗？":"我扮演谁？",
    share:"哪些能公开？",advance:"怎么继续？",privacy:"谁能看到私聊？",reply:"怎么指定回复？",
    vote:sheets(s)?"怎么交卷？":"怎么投票？",source:"去哪看材料？"};
  if(s.host.profiles)Object.assign(topics,{review:"猜完会揭晓吗？",black:"黑条怎么看？",scope:"题号为什么跳了？"});
  if(s.host.profiles&&s.phase==="talk")topics.gap="找不到相关记录？";
  if(full(s))Object.assign(topics,{scope:"这桌怎么玩？",vote:"怎么交卷？",review:s.stage===2?"复盘会剧透吗？":"怎么复盘？"});
  return topics;
};
// Older running servers can answer only the original FAQ. This explanation
// uses the current reader's issued pages. It never looks at the transcript.
function gapHelp(s,q){
  if(!s.host.profiles||s.phase!=="talk"||!/(信息|线索|记录|证据|资料|材料|页)/.test(q)
      ||!/(没有|没看|没找|没提|查不到|找不到|不齐|不全|漏|缺|没发|没给)/.test(q)
      ||/凶手|答案|是不是|是谁|有没有第/.test(q))return "";
  return "手里没有某人的手机，和所有记录里都没提过这个人，是两回事。我看不到别人的手机，也不能替你确认猜想。"+
    (s.host.tips.length?"可以请每人说一条还没聊过、可能有关的原文，哪怕暂时对不上人。":"需要查找思路，可以私下点「给我一点提示」。");
}
function gapDetails(s,a){
  if(a.stage!==s.stage||s.phase!=="talk"||!s.host.profiles)return "";
  const extra=a.route==="unknown"?gapHelp(s,a.q):"";
  if(!extra&&!a.topics?.includes("gap"))return "";
  const pages=s.materials.filter(p=>p.kind==="memory"&&p.owner===s.human).map(p=>p.title);
  const clues=s.materials.filter(p=>p.owner==="*"&&(p.kind==="clue"||p.title==="第一轮线索补页"));
  return `${extra?`<p class="pre">补充说明　${esc(extra)}</p>`:""}
    <details class="moreQs"><summary>核对我收到的材料</summary>
    <p>${esc(s.human)}的手机　${esc(pages.join("、"))}</p>
    <p>公共线索　${esc(clues.map(p=>p.title).join("、"))}</p>
    <p>节选保留原册页码，跳号不代表加载失败。这里不统计别人的个人页。</p></details>`;
}
function history(s,ui){
  const labels={coach:"私下试推",explain:"AI 讲解",model:"旧版 AI 匹配",clarify:"需要补充",unknown:"暂时无法确认",
    unavailable:"在线答疑未完成",boundary:"答疑范围"};
  return ui.hostLog.map((a,i)=>`<article class="hostPair">
    <div class="hostQ">${esc(a.q)}</div>
    <small>${esc(a.at)} · ${esc(labels[a.route]||"本机说明")}</small>
    <p class="pre">${esc(a.text)}</p>${gapDetails(s,a)}
    ${s.coaching&&a.stage===s.stage&&a.phase==="talk"&&(a.level||0)<2?
      button("tryIdea",a.level?"再走一步 · 对照本轮公开发言":"帮我试推","link",`data-row="${i}"`):""}
    ${a.basis?.length?`<details class="moreQs"><summary>查看依据</summary>
        ${a.basis.map(line=>`<p>${esc(line)}</p>`).join("")}</details>`:""}</article>`).join("");
}
function hintBlock(s){
  const {tips,total}=s.host;
  if(!total)return "";
  return `<section class="hintBlock"><div class="hostSplit"><b>${esc(s.scene)}提示</b>
     <small>已看 ${tips.length} / ${total}</small></div>
     ${full(s)&&tips.length<total?`<p class="muted">${s.stage===1?"手册建议先讨论约 15 分钟。":"手册建议同步完信息后，卡住约 25 分钟再看配置说明，约 40 分钟再看引导。"} 一次看一组，只有你可见。</p>`:""}
     ${tips.map((h,i)=>`<div class="tipLine"><small>${number(i+1)}　${esc(h.ref?"原作引导 · "+h.ref:"线上提示")}</small>
        <p class="pre">${esc(h.text)}</p></div>`).join("")}
     ${tips.length===total?"":button("getHint",icon("eye",15)+(full(s)?(s.stage===2&&!tips.length?"看配置说明":"看下一组提示"):(tips.length?"再看一条提示":"给我一点提示")),"soft",`data-index="${tips.length+1}"`)}
   </section>`;
}
function scrollHost(end=false){
  const body=$("#hostScroll");
  if(body&&end)body.scrollTop=body.scrollHeight;
}
function nameOf(s){
  return s.phase==="warmup"?"开场破冰":s.phase==="reading"?"读本":s.phase==="closed"?"结案":s.scene;
}

// An old receipt is immutable. A human can read the omitted public rule card
// and choose whether to relay it, but it never becomes an original AI receipt.
export function oldQuick(s){
  return s?.case.id==="july21"&&s.phase==="talk"&&s.stage===2&&
    !s.materials.some(p=>p.title==="第一轮线索补页");
}
export async function quickCard(s,ui,current){
  if(!oldQuick(s))return;
  const box=$("#missingRules");
  if(!box)return;
  const {card}=await import("./quickRules.js");
  if(!box.isConnected||current()!==s)return;
  box.innerHTML=`<b>第一轮线索补页</b><p class="pre">${publicRules(card)}</p>
    <small>本次只给你查看。原局其他席位未自动收到。${ui.room?"回全桌后可以放入草稿。":""}</small>
    ${ui.room?"":button("draftRules","放入全桌草稿","soft")}`;
  box.scrollIntoView({block:"nearest"});
}

export function askHost(s,ui){
  const choices=Object.entries(faq(s));
  const added=s.materials.find(p=>p.owner==="*"&&p.title==="第一轮线索补页");
  const chip=([key,text])=>button("quickAsk",esc(text),"",`data-topic="${key}"`);
  modal("问主持人",`<div id="hostScroll">
    <div class="hostSplit"><b>${esc(nameOf(s))} · 本机答疑</b><small>${icon("lock",13)} 只有你可见</small></div>
    <p class="muted">可以问玩法、题意和已公布的规则。${s.host.profiles&&s.phase==="talk"?"找不到记录时也可以问我，核对自己收到的材料。":""}${s.coaching?"点「帮我试推」可私下核对猜想，再点一次对照本轮公开发言。不会查看私聊。":"我看不到桌上的对话。"}</p>
    <div class="quickQs">${choices.slice(0,4).map(chip).join("")}</div>
    <details class="moreQs"><summary>更多常见问题</summary><div class="quickQs">${choices.slice(4).map(chip).join("")}</div></details>
    ${added?`<details class="moreQs"><summary>查看补发的公共线索 · 全桌已收到</summary>
      <small>${esc(added.ref)}</small><p class="pre">${publicRules(added.text)}</p></details>`:""}
    <div id="hostTips">${hintBlock(s)}</div>
    <section id="hostLog" aria-live="polite">${history(s,ui)}</section>
    ${oldQuick(s)?`<section id="missingRules" class="hintBlock"><div class="hostSplit">
      <b>旧版选页补充</b>${button("readRules","查看补页","soft")}</div>
      <small>原册第一轮第 1 页节选，不含复盘。打开后只有你可见。</small></section>`:""}
    </div><div class="hostInput">
      <div class="inputRow"><textarea id="hostQuestion" rows="2" maxlength="400" aria-label="向主持人提问" placeholder="例如，我现在需要做什么？">${esc(ui.hostDraft)}</textarea>
      ${button("sendAsk",icon("send",18),"send",'aria-label="发送提问"')}</div>
      <small>主持人查阅本机规则，不调用模型。</small>
    </div>`,"askHost");
  const text=$("#hostQuestion");
  $("#hostScroll").addEventListener("toggle",event=>{
    const row=event.target;
    if(row.tagName==="DETAILS"&&row.open)row.scrollIntoView({block:"nearest"});
  },true);
  if(!matchMedia("(max-width: 690px)").matches)text.focus({preventScroll:true});
  scrollHost(ui.hostLog.length>0);
}

export async function submitHost(s,ui,ticket,el,save,current){
  const input=$("#hostQuestion");
  if(!input||input.readOnly)return;
  const isHint=el.dataset.do==="getHint", topic=el.dataset.topic;
  const idea=el.dataset.do==="tryIdea"?ui.hostLog[Number(el.dataset.row)]:null;
  const q=idea?.q||(topic?faq(s)[topic]:input.value.trim());
  if(!q&&!isHint){input.focus();return}
  const btns=[...document.querySelectorAll(".askHost button[data-do]:not([data-do=dismiss])")];
  input.readOnly=true;btns.forEach(b=>b.disabled=true);
  const send=$(".askHost .send"), old=send.innerHTML;send.textContent="…";
  const selection=idea?{coach:q,level:(idea.level||0)+1}:isHint?{hint:Number(el.dataset.index)}:topic&&topic!=="gap"?{topic}:{question:q};
  try{
    const a=await api("host",{rev:s.rev,...selection},ticket);
    const now=current();
    if(!now||now.stage!==s.stage||now.phase!==s.phase)return;
    if(a.route==="hint"){
      now.host.tips=a.tips;
      if(input.isConnected){
        $("#hostTips").innerHTML=hintBlock(now);
        $("#hostTips .tipLine:last-of-type")?.scrollIntoView({block:"nearest"});
      }
    }else{
      const fallback=!s.coaching&&(a.route==="unknown"||topic==="gap"&&!a.topics?.includes("gap")
        ||a.route==="rules"&&a.topics?.length&&a.topics.every(k=>["source","hint","scope"].includes(k)));
      const local=fallback?gapHelp(s,q):"";
      const {text,route,topics,basis}=local?{text:local,route:"rules",topics:["gap"]}:a;
      ui.hostLog=[...ui.hostLog,{q,text,route,topics,basis,level:a.level,at:nameOf(s),stage:s.stage,phase:s.phase,rev:s.rev}].slice(-16);
      const clear=!topic&&!idea&&route!=="unavailable";
      if(clear&&ui.hostDraft.trim()===q)ui.hostDraft="";
      if(input.isConnected){
        if(clear)input.value="";
        $("#hostLog").innerHTML=history(s,ui);
        scrollHost(true);
      }
    }
    save();
  }catch(e){
    if(input.isConnected)notice(e.message,5200);
  }finally{
    input.readOnly=false;send.innerHTML=old;btns.forEach(b=>b.disabled=false);
  }
}
