import {toggleGuide,showTips} from "./guide.js";
import {$,$$,icon,button,dismiss,modal,notice,api,esc,read,store,bindStorage,slot,productName} from "./ui.js";
import {lobby,library,remember,saves,help,confirmArchive,readArchive,gameInfo,
  availableModel,preferredModel,canPlayLive,canRestart,modelNotice} from "./lobby.js";
import {showBook,showGoal,search,results,pages,notebook,other} from "./notebook.js";
import {table,transcript,replyPreview,advance,solve,ending,viewPair,replyBadge,draftHint,usingNative} from "./table.js";
import {feedback,closeFeedback} from "./feedback.js";
import {quotedFollowup,outgoing,selectionTool} from "./reply.js";
import {bindReader,openSheet,zoomSheet,toggleSheetText,copySheet,copyText,original,readerMode,jumpToTime} from "./originals.js";
import {full,sheets,stages,confirmSection} from "./full.js";
import {askHost,submitHost,showRecap,oldQuick,quickCard} from "./host.js";
import {dictate,cancelSpeech,dictating} from "./dictation.js";
import {choosePair,stitch} from "./reading.js";
import {mountLayout} from "./layout.js";

let info,s,ticket,ui,choice,player,mode,model;
let busy=false,phaseText="",paused=false,queue=null,sending=null;
let retry=null;
const root=$("#app");
const narrow=()=>matchMedia("(max-width: 880px)").matches;
// Pin resume buttons to what was actually drawn. Another tab may reorder
// the shared shelf between opening it and clicking a row.
let topSave, libraryItems=[], archiveChoice=null;
const archived=new Set();
const onShelf=g=>info.cases.some(c=>c.id===g.id)&&!archived.has(g.ticket);
const shelf=()=>saves().filter(onShelf);
function redraw(){
  const items=shelf();
  topSave=items.find(g=>!g.archived&&g.phase!=="closed");
  root.innerHTML=lobby(info,choice,player,mode,items.length,topSave,model);
}
function tabSeat(){
  try{return sessionStorage.getItem(slot("seat"))??read("active","")}
  catch{return read("active","")}
}
function setTabSeat(key){
  try{sessionStorage.setItem(slot("seat"),key)}
  catch{notice("浏览器无法记住本标签页，刷新前请留意对局名称。")}
}
function chooseMode(value){
  mode=value==="live"&&canPlayLive(info)?"live":"practice";
  try{sessionStorage.setItem(slot("lobbyMode"),mode)}catch{}
}
function newGame(g){
  if(!canRestart(info,g))throw Error("所选模式或模型当前不可用，请重新选择。");
  const data={case:g.id,human:g.human,mode:g.mode};
  if(g.mode==="live"&&g.model)data.model=g.model;
  return api("new",data);
}
const showEnding=()=>ending(s,ticket,info.live,info);
const defaults=()=>({room:"",target:"",tab:"book",page:0,filter:"",marks:[],notes:"",drafts:{},auto:2,
  quote:"",replyDrafts:{},choice:"",reason:"",answers:["","",""],predictions:{},collapsed:false,mobileOpen:false,
  impressions:{},hostDraft:"",hostLog:[],newDialogue:false});
const saveUI=()=>{
  if(!ticket)return;
  const {mobileOpen,room,quote,target,lookBack,...data}=ui;
  // Persist coordinates, never a second copy of a private quotation.
  if(ui.drafts[room]?.trim()&&quote?.key)ui.replyDrafts[room]=quote;
  else delete ui.replyDrafts[room];
  data.replyDrafts=Object.fromEntries(Object.entries(ui.replyDrafts).map(([name,entry])=>{
    if(!entry?.cite?.text)return [name,entry];
    const {start,text}=entry.cite;
    return [name,{...entry,cite:{start,length:Array.from(text).length}}];
  }));
  data.retry=retry?.rev===s.rev?retry:null;
  store("book."+ticket,data);
};
function showLobby(){
  cancelSpeech();
  closeFeedback();
  clearTimeout(addressSlot?.timer);
  addressSlot=null;
  dismiss();
  bindReader(null);
  if(ticket&&read("active","")===ticket)store("active",null);
  setTabSeat("");
  s=null;ticket=null;queue=null;ui=defaults();
  lobbyTitle();
  document.body.className="lobbyMode";
  redraw();
  window.scrollTo(0,0);
}

async function load(){
  info=await api("info");
  // A running 4.3.0 process serves updated JS from disk before it restarts.
  // Keep its retired catalog entry and its release description off the page.
  if(info.releases?.[0]?.version==="v4.3.0"){
    info.cases=info.cases.filter(c=>c.id!=="jgv_full");
    info.releases[0]={version:"v4.3.0",parent:"v4.2.0",title:"主持流程与交卷隔离",
      change:"各席独立提交判断，保留每一步收到的材料。"};
  }
  // A previous server may still be serving this shared web folder.
  info.cases=info.cases.filter(c=>!["jgv_full","after_applause","weigh_house"].includes(c.id));
  if(info.releases)info.releases=info.releases.map(r=>r.version==="v4.4.0"?
    {...r,change:"新增《熏鸡去哪了》，四人分两幕对口供，独立答三问。"}:r);
  bindStorage(info);
  if(!info.cases.length)throw new Error("尚未安装剧本。");
  // The public landing page accepts only the root path on entry from
  // another site. Keep book selection in the browser, never in that GET.
  const requested=new URLSearchParams(location.hash.slice(1)).get("case")??
    new URLSearchParams(location.search).get("case");
  const selected=info.cases.find(c=>c.id===requested);
  chooseCase((selected||info.cases[0]).id);
  model=preferredModel(info,read("lobbyModel",""));
  mode=canPlayLive(info)?"live":"practice";
  try{if(sessionStorage.getItem(slot("lobbyMode"))==="practice")mode="practice"}catch{}
  // A case link always opens seat selection, even if the last game ended.
  // A public short code selects only a ticket already present in this browser.
  const code=new URLSearchParams(location.hash.slice(1)).get("resume");
  const matches=code&&/^[a-f0-9]{12}$/.test(code)?shelf().filter(g=>g.game_id===code):[];
  let saved=requested===null?(code?matches.length===1?matches[0].ticket:"":tabSeat()):"";
  let resumed=false;
  if(info.archive_filter||shelf().some(g=>g.archived)){
    const keys=new Set(shelf().map(g=>g.ticket));
    const frozen=new Set(),active=new Set();
    if(saved)keys.add(saved);
    await Promise.all([...keys].map(async key=>{
      try{
        const status=await api("archived",{},key);
        if(status.archived)archived.add(key);
        else if(status.frozen)frozen.add(key);
        else if(status.frozen===false&&status.archived===false)active.add(key);
      }
      catch{/* Let the normal resume action report a stale ticket. */}
    }));
    if(frozen.size)markFrozen(frozen);
    const restored=shelf().filter(g=>g.archived&&active.has(g.ticket));
    if(restored.length){
      if(!saved&&!code&&requested===null&&restored.length===1){
        saved=restored[0].ticket;
        resumed=true;
      }
      store("saves",saves().map(g=>active.has(g.ticket)?{...g,archived:false}:g));
    }
  }
  const previous=saves().find(g=>g.ticket===saved);
  if(saved&&!previous?.archived&&!archived.has(saved)&&(!previous||onShelf(previous))){
    try{
      await resume(saved);
      if((code||resumed)&&oldQuick(s))
        notice("已回到原局。点「问主持人」可以查看缺少的公开线索，只有你能看见。",8500);
      return;
    }
    catch{notice("没能恢复上次的席位，可以在「我的对局」重试。")}
  }
  showLobby();
  if(code&&!matches.length)notice("当前浏览器找不到这个局号。请在开局的 Chrome 中继续。");
  if(requested!==null&&!selected)notice("本机没有安装这个剧本，请重新选本。");
}
function lobbyTitle(){
  document.title=info.cases.find(c=>c.id===choice).title+" · 选座｜"+productName;
  history.replaceState(null,"",location.pathname+"#case="+encodeURIComponent(choice));
}
function chooseCase(id){
  choice=id;player=Object.keys(info.cases.find(c=>c.id===id).roles)[0];
}
function enter(state,key){
  closeFeedback();
  choice=state.case.id;
  player=state.human;
  s=state;ticket=key;
  ui={...defaults(),...read("book."+ticket,{})};
  bindReader(ticket,ui,saveUI);
  retry=ui.retry?.rev===s.rev?ui.retry:null;
  restoreReply();
  setTabSeat(ticket);
  if(location.search||location.hash)history.replaceState(null,"",location.pathname);
  store("active",ticket);
  remember(ticket,s);
  dismiss();paused=false;queue=null;
  document.body.className="gameMode";
  document.title=`${s.case.title} · ${s.human}｜${productName}`;
  render();
  if(s.phase==="closed")showEnding();
  if(s.phase==="voting")notice(sheets(s)?"你的判断已经封存，点「继续收卷」收齐其余答卷。":"你的判断已经封存，点「继续计票」收齐其余投票。");
}
async function resume(key){
  const state=await api("state",{},key);
  if(!info.cases.some(c=>c.id===state.case.id))return showLobby();
  if(state.archived){
    markFrozen(new Set([key]));
    if(!s||ticket===key)showLobby();
    readArchive(state,info);return;
  }
  enter(state,key);
  if(info.session_setup&&state.mode==="live"&&state.phase!=="closed")
    notice("这是在线对局。请在本次启动窗口输入自己的 OpenLux 密钥并回车，刷新后继续。",8500);
}
function markFrozen(keys){
  const records=saves();
  if(records.some(g=>keys.has(g.ticket)&&!g.archived))
    store("saves",records.map(g=>keys.has(g.ticket)?{...g,archived:true}:g));
  if(keys.has(read("active","")))store("active",null);
}
function openLibrary(history=false){
  libraryItems=shelf();
  library(libraryItems,s,info,history);
}
function chooseArchive(index){
  if(busy||$("#submitNote")?.disabled){notice("等本次操作结束后再归档。");return}
  // Freeze the identity and revision shown to the player. A simultaneous
  // change in a second tab must not archive a later, unseen turn.
  const g=index===undefined&&s?gameInfo(ticket,s):libraryItems[index];
  if(!g||g.archived)return;
  archiveChoice=g;
  const drafts=(g.ticket===ticket?ui:read("book."+g.ticket,{}))?.feedbackDrafts;
  const script=canRestart(info,g)&&info.cases.find(c=>c.id===g.id);
  confirmArchive(g,script,Object.values(drafts||{}).some(d=>d.note?.trim()));
}
async function archiveGame(restart){
  if(!archiveChoice||!$("#modal.archiveConfirm[open]"))return;
  const g=archiveChoice;
  // A new game has its own ticket. Do not edit the source seat or lobby selection.
  const human=$("#modal [name=restartSeat]:checked")?.value;
  if(restart){
    const script=info.cases.find(c=>c.id===g.id);
    if(!canRestart(info,g)||!script){notice("当前不能重开，原局未归档。");return}
    if(!human||!Object.hasOwn(script.roles,human)){notice("请先选择新局的席位。");return}
  }
  await action("正在归档…",async()=>{
    const result=await api("archive",{rev:g.rev},g.ticket);
    if(!result.archived)throw Error("未完成归档，请回到本局重新确认。");
    archiveChoice=null;
    markFrozen(new Set([g.ticket]));
    if(ticket===g.ticket||!ticket)showLobby();
    else dismiss();
    if(restart){
      try{
        const d=await newGame({...g,human});
        enter(d.state,d.ticket);
        notice("原局已归档。新局席位为"+s.human+"。");
      }catch(e){
        notice("原局已归档。新局未能打开，可从大厅重新选本。"+e.message,7500);
      }
    }else{
      openLibrary(true);
      notice("已归档，可回看这局的发言与反馈。");
    }
  });
}
window.addEventListener("storage",event=>{
  if(!s||event.key!==slot("saves"))return;
  if(saves().some(g=>g.ticket===ticket&&g.archived)&&!busy){
    showLobby();notice("另一标签页已归档本局。可在「我的对局 → 已归档」回看。");
  }
});
const sendingDraft=text=>!!sending&&sending.peer===ui.room&&sending.text===text;
function outstanding(peer){
  if(peer||!usingNative(s,ui))return null;
  return s.invitation?.pending?.length?s.invitation:null;
}
function handoff(){
  if(s?.phase!=="talk"||s.mode!=="live"||ui.room||!usingNative(s,ui))return null;
  const last=s.messages.findLast(m=>!m.peer&&m.stage===s.stage);
  return last&&last.actor!==s.human&&last.target&&last.target!==s.human&&last.target!==last.actor?last:null;
}
function answeringHandoff(){
  if(ui.room||!usingNative(s,ui)||s.mode!=="live")return false;
  const [ask,answer]=s.messages.filter(m=>!m.peer&&m.stage===s.stage).slice(-2);
  return !!answer&&ask.actor!==s.human&&ask.target===answer.actor&&answer.actor!==s.human;
}
function pendingAnswer(){
  if(busy||s?.phase!=="talk")return null;
  const last=s.messages.findLast(m=>other(s,m)===ui.room);
  if(!last||last.stage!==s.stage||last.actor!==s.human)return null;
  const failed=retry?.key===last.key&&retry.rev===s.rev;
  const seat=failed?retry.seat:last.target;
  // Reloading a table must not hide the route back to an unanswered invitation.
  // Older pages never saved a free-table failure. Offer a neutral way to
  // request a turn for a pending question without inferring a failed check.
  if(!failed&&!seat&&!ui.room&&!(s.mode==="live"&&ui.auto&&/[?？]$/.test(last.text.trim())))return null;
  return {last,seat,failed};
}
let stepStarted=null;
const elapsed=()=>Math.floor((performance.now()-stepStarted)/1000)+"s";
function startTimer(){
  if(s.mode!=="live")return ()=>{};
  stepStarted=performance.now();
  const interval=setInterval(()=>{
    const timer=$("#activity .elapsed");
    if(timer&&timer.textContent!==elapsed())timer.textContent=elapsed();
    const delay=$("#activity .slow");
    if(delay)delay.hidden=performance.now()-stepStarted<15000;
  },200);
  return ()=>{clearInterval(interval);stepStarted=null};
}
function busyBar(){
  const el=$("#activity");
  if(!el)return;
  el.innerHTML=busy?`<div class="wait"><span class="pulse"></span><span>${esc(phaseText)}</span>${stepStarted!==null?`<span class="elapsed" role="timer" aria-live="off">${elapsed()}</span><small class="slow" ${performance.now()-stepStarted>=15000?"":"hidden"}>仍在等这条回复，无需重发</small>`:""}
    ${queue?`<span>本句后插话给${esc(queue.peer||"全桌")}</span>`:""}
    ${s.phase==="talk"?button("pause",paused&&!queue?"本句后暂停":queue?"取消排队":"暂停","link"):""}</div>`:"";
  const pending=!busy&&outstanding(ui.room);
  const answer=pendingAnswer();
  if(pending){
    el.innerHTML=`<div class="answerAgain"><span>${esc(pending.request)} · 等${esc(pending.pending.join("、"))}回答</span>
      ${button("continueInvite","请"+esc(pending.pending[0])+"接话","link",'title="继续这一问，只请下一位回答"')}</div>`;
  }else if(answer){
    const {last,seat,failed}=answer,who=ui.room||seat;
    el.innerHTML=`<div class="answerAgain"><span>${esc(last.id)} 已发送${failed?"，暂未收到回复":""}</span>
      ${button("retryAnswer",icon("rewind",14)+(who?"请"+esc(who)+"回答":"重新接话"),"link",`data-key="${esc(last.key)}" title="只请求一次回答，不会重发你的话"`)}</div>`;
  }else if(!busy&&handoff()){
    const {actor,target}=handoff();
    el.innerHTML=`<div class="answerAgain"><span>${esc(actor)} 想听听 ${esc(target)} 的看法</span>
      ${button("takeFloor","让"+esc(target)+"接话","link",'title="只请对方接一句，你也可以直接发言"')}</div>`;
  }
  const send=$('[data-do="send"]');
  if(send){
    $("#draft").placeholder=draftHint(s,ui);
    showReply(reference(ui.quote?.key));
    const text=$("#draft").value.trim();
    send.disabled=s.phase!=="talk"||!text||!!queue||sendingDraft(text);
    send.title=busy?"等本句结束后插话":"发送 · Enter";
  }
  if($("#newDialogue"))$("#newDialogue").disabled=busy;
  $$('[data-do="listen"],[data-do="step"],[data-do="advance"],[data-do="solve"],[data-do="count"],[data-do="draw"],[data-do="drawAll"]').forEach(x=>x.disabled=busy);
}
function render({stay=false}={}){
  cancelSpeech();
  const prev=$("#scrollZone")?.scrollTop||0;
  const oldRail=$(".pageText,.materialList")?.scrollTop||0;
  root.innerHTML=table(s,ui,canPlayLive(info),info.releases);
  mountLayout();
  const scroll=$("#scrollZone");
  if(stay)scroll.scrollTop=prev;
  else if(scroll.classList.contains("chat"))scroll.scrollTop=scroll.scrollHeight;
  if(stay&&$(".pageText,.materialList"))$(".pageText,.materialList").scrollTop=oldRail;
  busyBar();
}
function rail(){
  $(".notebook").innerHTML=notebook(s,ui);
  $(".table").classList.toggle("drawerOpen",ui.mobileOpen);
  $(".table").classList.toggle("collapsed",ui.collapsed);
  saveUI();
}
function refreshChat(scrollDown=true){
  const box=$("#scrollZone");
  if(!box?.classList.contains("chat"))return;
  const nearEnd=box.scrollHeight-box.scrollTop-box.clientHeight<100;
  const pos=box.scrollTop;
  box.innerHTML=transcript(s,ui);
  if(scrollDown&&nearEnd){
    box.scrollTop=box.scrollHeight;
    // Keep the heading and first bubble in view even on a tall transcript.
    const last=box.lastElementChild;
    if(last?.querySelector(".pageSource")&&last.offsetHeight>box.clientHeight)
      box.scrollTop+=last.getBoundingClientRect().top-box.getBoundingClientRect().top-6;
  }
  else box.scrollTop=pos;
  busyBar();
}
function reference(key){
  return key&&s.messages.find(m=>m.key===key&&other(s,m)===ui.room);
}
function restoreReply(){
  const saved=ui.replyDrafts[ui.room];
  const line=s.phase==="talk"&&saved?.stage===s.stage&&ui.drafts[ui.room]?.trim()&&reference(saved.key);
  ui.quote=line?saved:"";
  if(line&&saved.cite?.length){
    const {start,length}=saved.cite;
    saved.cite={start,text:Array.from(line.text).slice(start,start+length).join("")};
  }
}
// Only public drafts with a possible name need the loopback parser. Share
// one immutable result between preview and send, including a queued reply.
let addressSlot=null,composing=null;
function addressFor(text){
  const names=Object.keys(s.case.roles).filter(n=>n!==s.human);
  if(s.phase!=="talk"||!s.routing_version||!usingNative(s,ui)||ui.room||ui.target||
     ui.quote?.manual||!names.some(n=>text.includes(n)||n.endsWith("老师")&&text.includes("老师")||
       s.spellings?.[n]?.some(x=>text.toLowerCase().includes(x))))return null;
  if(addressSlot?.text===text&&addressSlot.ticket===ticket&&addressSlot.stage===s.stage)return addressSlot;
  const item={text,ticket,stage:s.stage,version:s.routing_version};
  item.get=()=>item.promise??=api("address",{text,stage:item.stage,peer:""},item.ticket).then(value=>{
    if(value.version!==item.version)throw new Error("接话版本已变化，请刷新本局。");
    return item.called=value.called;
  }).catch(error=>{item.promise=null;throw error});
  return item;
}
function showReply(line){
  const bar=$("#reference"),draft=$("#draft");
  if(!bar||!draft||draft===composing)return;
  const item=addressFor(draft.value);
  if(addressSlot!==item){clearTimeout(addressSlot?.timer);addressSlot=item}
  if(item&&!item.called&&!item.timer){
    item.timer=setTimeout(async()=>{
      if(item!==addressSlot)return;
      try{await item.get()}catch{item.error=true}
      if(item===addressSlot&&s&&$("#draft")?.value===item.text)showReply(reference(ui.quote?.key));
    },180);
  }
  const route=outgoing(s,ui,draft.value,line,item?.called??(s.routing_version?[]:undefined));
  const direct=line&&ui.quote.mode!=="cite";
  const pending=item&&!item.called;
  // Retain only a still plausible preview while the same address is being edited.
  // Sending always awaits the parser for the exact final draft.
  const hint=$(".replyHint span");
  const previous=hint.dataset.who||"";
  const keep=pending&&!item.error&&previous&&previous.split("、").every(n=>
    [n,...(s.spellings?.[n]||[])].some(alias=>draft.value.toLowerCase().includes(alias.toLowerCase())));
  const who=keep?previous:pending?"":route?.respondents||item?.called?.join("、");
  const label=!keep&&pending&&direct?(item.error?"未能预览接话人":"正在核对点名…"):
      who&&(direct||!ui.room)?(direct?"请":"优先请")+who+"回答":"";
  const key=JSON.stringify([line?.key,ui.quote?.mode,ui.quote?.cite,label]);
  if(bar.dataset.route===key)return;
  const chat=$("#scrollZone");
  const followEnd=chat&&chat.scrollHeight-chat.clientHeight-chat.scrollTop<3;
  bar.dataset.route=key;
  bar.innerHTML=replyPreview(ui,line,who);
  hint.dataset.who=who||"";
  hint.textContent=label;
  hint.title=label;
  $(".replyHint").classList.toggle("shown",!!label);
  if(followEnd)chat.scrollTop=chat.scrollHeight;
}
function setReference(line,mode="",cite){
  ui.quote=line?{key:line.key,mode,stage:s.stage,manual:ui.target,cite}:mode==="dismissed"?{mode}:"";
  // Keep the textarea mounted so selecting/cancelling a reply never disturbs
  // the draft, caret or an in-progress Chinese input composition.
  showReply(line);
  $("#draft").placeholder=draftHint(s,ui);
}
const selected=selectionTool(reference);
function pickLine(el,mode){
  const line=reference(el.dataset.key);
  if(!line||s.phase!=="talk"||(mode==="reply"&&line.actor===s.human))return;
  if(queue){notice("已有发言排队，请先取消排队。");return}
  if(mode==="reply"&&busy)paused=true;
  const part=mode==="cite"?selected(line.key):undefined;
  if(el.id==="quoteSelection"&&!part)return;
  setReference(line,mode,part);saveUI();
  if(part)document.getSelection()?.removeAllRanges();
  $("#draft").focus({preventScroll:true});
}
function nameHints(all=false){
  const draft=$("#draft"),box=$("#nameHints"),toggle=$("[data-do=helpNames]");
  if(!box||!draft)return;
  const end=draft.selectionStart,part=draft.value.slice(0,end).match(/[a-z]+$/i)?.[0]||"";
  const hits=Object.entries(s.spellings).filter(([,names])=>all||part.length>=2&&names[0].startsWith(part.toLowerCase()));
  box.innerHTML=hits.map(([name,[py]])=>button("fillName",esc(name)+` <small>${esc(py)}</small>`,"",
      `data-name="${esc(name)}" data-part="${py.startsWith(part.toLowerCase())?part:""}"`)).join("");
  box.hidden=!hits.length;
  toggle.setAttribute("aria-expanded",String(!!hits.length));
}
function sharePost(el){
  const p=s.materials.find(p=>p.id===el.dataset.id),draft=$("#draft");
  if(!draft||s.phase!=="talk"||s.case.id!=="july21"||p?.owner!==s.human||
      p.kind!=="memory"||!p.text.startsWith("〔朋友圈"))return;
  const section=el.closest(".pageText"),selection=document.getSelection();
  let body=p.text;
  if(el.dataset.part){
    const area=section.querySelector(".sheetText");
    const range=selection?.rangeCount?selection.getRangeAt(0):null;
    const picked=range&&area?.contains(range.commonAncestorContainer)?range.toString().trim():"";
    if(!picked||!p.text.includes(picked)){
      notice("请在本页文字里选中一段原文。看原图时请先切到「文字」。");return;
    }
    // Preserve the displayed author or reply chain if only a comment was selected.
    const prefix=range.cloneRange();
    prefix.selectNodeContents(area);
    prefix.setEnd(range.startContainer,range.startOffset);
    const at=prefix.toString().length+range.toString().indexOf(picked);
    if(!p.text.startsWith(picked,at)){notice("选段的位置已变化，请重新选取。");return}
    const before=p.text.slice(p.text.lastIndexOf("\n",at-1)+1,at);
    const tag=before.match(/^.{1,35}?[：:]\s*/u)?.[0]||"";
    body=(tag?tag+(before===tag?"":"…"):"")+picked;
  }
  const date=p.text.match(/^\d{1,2}月\d{1,2}日/m)?.[0];
  const source=[s.human+"的手机","朋友圈",date,p.title,el.dataset.part?"摘录":"整页"].filter(Boolean).join(" · ");
  const post=[source,...body.split("\n")].map(x=>"> "+x).join("\n");
  const next=(draft.value?draft.value+"\n":"")+post+"\n";
  if(next.length>draft.maxLength){notice("草稿放不下这整段，请选短一点的原文。");return}
  if($("#modal").open)dismiss();
  ui.drafts[ui.room]=next;ui.mobileOpen=false;saveUI();render({stay:true});
  const current=$("#draft");
  current.focus({preventScroll:true});current.setSelectionRange(next.length,next.length);
  current.scrollTop=current.scrollHeight;
  notice("已加入"+(ui.room?"与"+ui.room+"的私聊":"全桌")+"草稿，确认后再发送。");
}
function suggestReply(text){
  if(ui.quote?.mode==="dismissed"&&!text.trim())setReference(null);
  if(s.phase!=="talk"||ui.room||ui.target||!ui.auto||(ui.quote&&ui.quote.mode!=="suggest"))return;
  const line=quotedFollowup(s,text);
  if(line?.key!==ui.quote?.key)setReference(line,"suggest");
}
function follow(name){
  paused=true;ui.room=name;ui.target="";ui.mobileOpen=false;restoreReply();
  const top=$(".pageText,.materialList")?.scrollTop||0;
  render();
  if($(".pageText,.materialList"))$(".pageText,.materialList").scrollTop=top;
}
function showPage(n){
  ui.tab="book";ui.page=Math.max(0,Math.min(n,pages(s).length-1));rail();
  if($("#modal").open&&$("#modal").classList.contains("reader"))showBook(s,ui);
}
function showTab(id){
  ui.tab=id;ui.collapsed=false;ui.mobileOpen=narrow();ui.filter="";rail();
}
async function act(type,props={}){
  const before=s.rev;
  if((type==="step"||type==="say") && s.reply_upgrade && ui.newDialogue) props={...props,dialogue:s.reply_upgrade};
  const next=await api("action",{...props,rev:before,type},ticket);
  // A yield is transient. Keep the last published state and its save timestamp.
  if(type==="step"&&next.rev===before&&Object.hasOwn(next,"yield_reason"))return false;
  s=next;
  remember(ticket,s);
  return true;
}
function changeStatus(text){
  phaseText=text;busyBar();
}
async function recover(error){
  if(s&&ticket){
    try{
      const actual=await api("state",{},ticket);
      if(actual.archived){
        markFrozen(new Set([ticket]));
        showLobby();readArchive(actual,info);return;
      }
      if(actual.rev!==s.rev){
        s=actual;ui.target="";restoreReply();remember(ticket,s);render();
      }
    }catch{}
  }
  if(queue)queue=null;
  notice(error.message==="Failed to fetch"?"暂时连不上本机服务。请检查启动窗口，稍后刷新。":error.message,7200);
}
async function action(text,run){
  if(busy){notice("本句结束后就可以操作。");return}
  busy=true;paused=false;changeStatus(text);
  try{await run()}
  catch(error){await recover(error)}
  finally{busy=false;busyBar()}
}
async function phaseMove(op,params={}){
  await action("正在更新本局…",async()=>{
    dismiss();
    await act(op,params);
    ui.tab=op==="open_book"?"book":original(s)&&op==="next"?"host":"cards";ui.filter="";ui.quote="";ui.room="";ui.target="";ui.mobileOpen=false;ui.lookBack=false;
    if(op==="open_book"){ui.page=0;ui.collapsed=false}
    if(op==="next"&&full(s)){
      ui.page=Math.max(0,pages(s).findIndex(p=>p.stage===s.stage));
      ui.tab="book";ui.collapsed=false;
    }
    ui.replyDrafts={};saveUI();render();
    if(op==="next")showRecap(s,ui);
    if(s.phase==="talk"&&["draw","draw_all"].includes(op)&&narrow())showTab("cards");
  });
}
function readMessage(){
  const draft=$("#draft")?.value;
  if(!draft?.trim()||s.phase!=="talk")return null;
  const line=reference(ui.quote?.key),item=addressFor(draft);
  const message=outgoing(s,ui,draft,line,item?.called??(s.routing_version?[]:undefined));
  if(message&&item&&!item.called&&line&&ui.quote.mode!=="cite"){
    // A fast Enter may beat the preview. Resolve the captured draft before
    // dispatch; later edits and room switches must never redirect it.
    const state=s,{room,target,quote,auto}=ui;
    message.resolve=async()=>outgoing(state,{room,target,quote,auto},draft,line,await item.get());
  }
  if(!message)notice("这句原话不在当前频道，请重新选择。");
  return message;
}
async function sendMessage(){
  if(composing&&composing===$("#draft"))return;
  if(dictating()){notice("请先结束听写，确认草稿后再发送。");return}
  const message=readMessage();
  if(!message||sendingDraft(message.text))return;
  const pending=pendingAnswer();
  if(pending&&pending.last.text.trim()===message.text&&
     (!message.target||pending.seat===message.target)&&(!message.quote||pending.last.quote===message.quote&&JSON.stringify(message.cite)===JSON.stringify(pending.last.cite))){
    notice("这句话已经发过了。点输入框上方的按钮就能请对方回答。");
    return;
  }
  if(busy){
    if(!queue){queue=message;paused=true;busyBar()}
    return;
  }
  await converse(message,message.replies);
}
async function converse(message,n,requested=""){
  const initialRoom=message?.peer??ui.room;
  let yielded=false;
  await action("正在落座…",async()=>{
    let peer=initialRoom;
    let target=requested||message?.target||"";
    for(;;){
      if(message){
        sending=message;
        changeStatus("正在发送…");
        try{
          if(message.resolve){
            message=await message.resolve();
            target=message.target;n=message.replies;
          }
          await act("say",{peer,target,quote:message.quote,cite:message.cite,text:message.text});
        }
        finally{sending=null}
        if(ui.drafts[peer]===message.draft)ui.drafts[peer]="";
        if(ui.replyDrafts[peer]===message.reference)delete ui.replyDrafts[peer];
        if(ui.room===peer){
          if($("#draft").value===message.draft)$("#draft").value="";
          if(ui.quote===message.reference){
            setReference(null);
            ui.target="";
            if($("#target"))$("#target").value="";
          }
          refreshChat();$("#scrollZone").scrollTop=$("#scrollZone").scrollHeight;
        }
        saveUI();
      }
      for(let i=0;i<n&&!paused;i++){
        const step={seat:target,peer};
        if(s.mode==="live"&&i>0&&!peer&&!target)step.optional=true;
        const who=peer||target||outstanding(peer)?.pending[0];
        const stopTimer=startTimer();
        const status=s.mode==="practice"?"正在显示预写台词":
          (s.model_label||(s.local_roles?"本机玩家":"AI"))+(who?" · "+who:"")+" 接话中";
        changeStatus(status+(n>1?`　${i+1}/${n}`:""));
        let advanced;
        try{advanced=await act("step",step)}
        catch(error){
          const last=s.messages.findLast(m=>other(s,m)===peer);
          if(last?.actor===s.human&&last.stage===s.stage){
            retry={key:last.key,rev:s.rev,seat:target||last.target};
            saveUI();
          }
          throw error;
        }finally{stopTimer()}
        if(!advanced){
          // Only end this run of replies. An interruption may already be queued.
          yielded=!paused&&!queue&&ui.room===peer;
          break;
        }
        const last=s.messages.at(-1);
        if(ui.room===peer)refreshChat();
        else notice(peer?"收到一条来自"+peer+"的私聊。":"全桌有新消息。");
        target="";
        // A short supporting bubble is part of the reply. Give long records reading time.
        const showedRecord=last.presentation||last.passage||last.reported||
          last.excerpts?.some(p=>p.text.includes("\n")||p.text.length>120)||last.excerpts?.length>1;
        const stopAtPage=showedRecord&&!handoff()&&!answeringHandoff();
        if(paused||ui.room!==peer||(!outstanding(peer)&&(stopAtPage||last.target===s.human)))break;
        if(i<n-1)await new Promise(resolve=>setTimeout(resolve,900));
      }
      if(!queue)break;
      message=queue;queue=null;paused=false;
      peer=message.peer;target=message.target;n=message.replies;
    }
  });
  if(yielded){
    const hint=document.createElement("div");
    hint.className="turnHint";
    hint.textContent="换你说说？也可以点「接一句」。";
    $("#activity").append(hint);
    setTimeout(()=>hint.remove(),3600);
  }
}
async function vote(first){
  if(first&&sheets(s)&&!ui.answers.some(a=>a.trim())){notice("至少写一项判断，也可以写下还没想通的地方。");return}
  if(first&&!sheets(s)&&!ui.choice){notice("先选一项你的判断。");return}
  await action("正在封存判断…",async()=>{
    dismiss();
    if(first)await act("solve",sheets(s)?{answers:ui.answers}:{choice:ui.choice,reason:ui.reason});
    render();
    while(s.phase==="voting"){
      changeStatus(`${sheets(s)?"其他玩家正在独立交卷":"其他角色正在独立投票"}　${s.voted+1}/${Object.keys(s.case.roles).length}`);
      await act("count");
      render();
    }
    if(s.phase==="closed")showEnding();
  });
}

function queryHost(el){
  const seat=ticket;
  return submitHost(s,ui,ticket,el,()=>{if(ticket===seat)saveUI()},()=>ticket===seat?s:null);
}
const commands={
  liveLobby:()=>{
    if(busy){notice("本句结束后再离桌，进度会保留。");return}
    chooseMode("live");
    showLobby();
    const focus=$("#model")||$("#enter");
    focus.focus({preventScroll:true});
    focus.scrollIntoView({block:"center"});
  },
  home:()=>{if(!busy)showLobby();else notice("发言结束后再离桌，进度会保留。")},
  games:()=>openLibrary(),historyShelf:()=>openLibrary(true),help:()=>help(s,info),dismiss,
  archiveHere:()=>chooseArchive(),archiveSaved:el=>chooseArchive(+el.dataset.i),
  archiveOnly:()=>archiveGame(false),archiveRestart:()=>archiveGame(true),
  case:el=>{chooseCase(el.dataset.id);lobbyTitle();redraw()},
  seat:el=>{player=el.dataset.name;redraw()},
  live:async()=>{
    if(info.session_setup){
      const latest=await api("info");
      if(s||busy)return;
      if(latest.service_id!==info.service_id)throw Error("本机启动目录已更换，请刷新页面。");
      info=latest;
      model=preferredModel(info,read("lobbyModel",""));
      if(!canPlayLive(info))notice(info.live_notice,6500);
    }
    chooseMode("live");redraw()
  },
  practice:()=>{chooseMode("practice");redraw()},
  new:()=>action("正在开局…",async()=>{
    const select=$("#model");
    const selected=availableModel(info,select?.value);
    if(select)select.disabled=true;
    $("#enter").disabled=true;
    try{
      const d=await newGame({id:choice,human:player,mode,model:selected?.id,model_provider:selected?.provider});
      enter(d.state,d.ticket);
    }finally{
      if(select)select.disabled=false;
      if($("#enter"))$("#enter").disabled=false;
    }
  }),
  resume:el=>action("正在恢复…",()=>resume(libraryItems[+el.dataset.i].ticket)),
  resumeTop:()=>action("正在恢复…",()=>resume(topSave.ticket)),
  toggleSide:()=>{
    if(narrow())ui.mobileOpen=!ui.mobileOpen;
    else ui.collapsed=!ui.collapsed;
    $(".table").classList.toggle("collapsed",ui.collapsed);
    $(".table").classList.toggle("drawerOpen",ui.mobileOpen);saveUI();
  },
  tab:el=>{ui.tab=el.dataset.id;rail()},
  finds:()=>showTab("cards"),
  openNotes:()=>showTab("notes"),
  bigBook:()=>showBook(s,ui),goal:()=>showGoal(s),
  sharePost,
  choosePair:()=>choosePair(s),
  stitch:el=>stitch(s,ticket,el,()=>s),
  toggleGuide:el=>{toggleGuide(el,ui);saveUI()},
  chatTips:()=>showTips(s),
  helpNames:()=>{
    const box=$("#nameHints");
    if(box.hidden)nameHints(true);
    else {box.hidden=true;$("[data-do=helpNames]").setAttribute("aria-expanded","false")}
  },
  fillName:el=>{
    const draft=$("#draft"),{part,name}=el.dataset;
    const end=draft.selectionStart;
    if(!Object.hasOwn(s.spellings,name)||draft.value.slice(end-part.length,end)!==part)return;
    if(draft.value.length-part.length+name.length>draft.maxLength)return;
    draft.setRangeText(name,end-part.length,draft.selectionEnd,"end");
    draft.dispatchEvent(new Event("input",{bubbles:true}));draft.focus({preventScroll:true});
  },
  openSheet:el=>openSheet(s,el),zoomSheet,toggleSheetText,copySheet,readerMode,
  copyBookPage:el=>{
    const book=pages(s),page=book[ui.page]||book[0];
    if(page?.id===el.dataset.id&&page.text)return copyText(el,page.text);
  },
  viewPair:el=>viewPair(reference(el.dataset.key)),
  exchangePage:el=>{
    const p=s.materials.find(m=>m.id===el.dataset.id),draft=$("#draft");
    if(!p?.exchange||s.phase!=="talk"||!draft)return;
    const {seat,invite}=p.exchange;
    if(busy||queue){notice("等这一句结束再对照吧。");return}
    if(ui.room&&ui.room!==seat){notice("这页是和"+seat+"的聊天。请先切到对应私聊或全桌。");return}
    if(draft.value||ui.quote?.key||ui.target&&ui.target!==seat){
      notice("先处理输入框里的草稿、引用或接话人，再对照这页。");return
    }
    dismiss();
    if(ui.mobileOpen){ui.mobileOpen=false;$(".table").classList.remove("drawerOpen")}
    if(!ui.room){ui.target=seat;$("#target").value=seat}
    draft.value=invite+"\n"+p.text;
    draft.dispatchEvent(new Event("input",{bubbles:true}));
    draft.focus({preventScroll:true});draft.setSelectionRange(0,0);draft.scrollTop=0;
    notice("草稿已填好，尚未发送。"+(ui.room?"仅和"+seat+"私聊。":"发出后全桌可见，由"+seat+"回答。"));
  },
  host:()=>showTab("host"),
  askHost:()=>{if(busy&&!queue)paused=true;askHost(s,ui)},
  readRules:()=>quickCard(s,ui,()=>s).catch(()=>notice("补页暂时无法加载，请刷新后重试。")),
  draftRules:async()=>{
    const before=s;
    if(!oldQuick(s)||!$("#missingRules [data-do=draftRules]"))return;
    const {card}=await import("./quickRules.js");
    if(before!==s||ui.room||busy||queue||!$("#missingRules [data-do=draftRules]"))return;
    if(ui.drafts[""]?.trim()||ui.quote||ui.target){notice("先处理全桌的草稿、引用或指定接话人。");return}
    dismiss();
    ui.mobileOpen=false;ui.drafts[""]=card;saveUI();render({stay:true});$("#draft")?.focus();
    notice("仅放入草稿。你发送后，全桌才会读到这三条原文。");
  },
  sendAsk:queryHost,quickAsk:queryHost,getHint:queryHost,tryIdea:queryHost,
  openBook:()=>phaseMove("open_book"),showRecap:()=>showRecap(s,ui),
  draftImpression:el=>{
    const name=el.dataset.name;
    if(ui.room||s.phase!=="talk"||!ui.impressions[name]?.trim())return;
    if(ui.drafts[""]?.trim()||ui.quote){notice("请先处理全桌已有的草稿或引用。");return}
    ui.drafts[""]=name+"给我的第一印象是"+ui.impressions[name].trim();
    ui.mobileOpen=false;saveUI();render({stay:true});$("#draft").focus();
  },
  pagePrev:()=>showPage(ui.page-1),pageNext:()=>showPage(ui.page+1),pageFirst:()=>showPage(0),
  jumpPage:el=>{
    showPage(+el.dataset.n);
    jumpToTime(el.dataset.clock);
  },
  start:()=>phaseMove("start"),next:()=>phaseMove("next"),
  draw:el=>phaseMove("draw",{pool:el.dataset.name}),drawAll:()=>phaseMove("draw_all"),
  lookBack:()=>{ui.lookBack=true;follow("")},
  pickCards:()=>{if(ui.lookBack){ui.lookBack=false;follow("")}else $("#scrollZone").scrollTo({top:0,behavior:"smooth"})},
  dictate,
  room:el=>follow(el.dataset.name),
  send:sendMessage,step:()=>converse(null,1,ui.target),listen:()=>converse(null,3,ui.target),
  continueInvite:()=>{if(outstanding(ui.room))return converse(null,1)},
  takeFloor:()=>{if(handoff())return converse(null,1)},
  retryAnswer:el=>{
    const answer=pendingAnswer();
    if(answer&&answer.last.key===el.dataset.key)return converse(null,1,answer.seat);
  },
  pause:()=>{paused=true;queue=null;busyBar()},
  stages:()=>stages(s,ui),readSection:el=>stages(s,ui,+el.dataset.n),
  previewSection:async el=>{
    const section=+el.dataset.n,rev=s.rev;
    el.disabled=true;
    try{
      const group=await api("host",{preview:section,rev},ticket);
      if(!el.isConnected||s.rev!==rev||group.section!==section)return;
      el.nextElementSibling.innerHTML=`<p class="pre">${esc(group.text)}</p><small>${esc(group.ref)} · 只有你可见</small>`;
      el.hidden=true;
    }finally{el.disabled=false}
  },
  confirmSection:el=>confirmSection(+el.dataset.n),
  revealSection:el=>action("主持人正在公开本段复盘…",async()=>{
    const section=+el.dataset.n;
    dismiss();
    await act("checkpoint",{section,confirm:true});
    saveUI();render({stay:true});stages(s,ui,section);
  }),
  advance:()=>advance(s),solve:()=>solve(s,ui),commitVote:()=>vote(true),count:()=>vote(false),ending:showEnding,
  compareAnswer:()=>{
    const heading=$("#answerHeading");
    heading?.focus({preventScroll:true});
    heading?.scrollIntoView({block:"start"});
  },
  feedback:el=>{if($("#modal").open)dismiss();feedback(s,el.dataset.key||"",ticket,ui,saveUI,info)},
  search:()=>search(s),
  locate:el=>{
    const m=s.messages.find(m=>m.key===el.dataset.key);if(!m)return;
    if(s.phase==="draw")ui.lookBack=true;
    dismiss();follow(other(s,m));
    const target=$$("[data-message]").find(x=>x.dataset.message===m.key);
    target?.scrollIntoView({block:"center",behavior:"smooth"});
    target?.classList.add("spotlight");
    setTimeout(()=>target?.classList.remove("spotlight"),2800);
  },
  mark:el=>{
    const key=el.dataset.key,i=ui.marks.indexOf(key);
    if(i<0)ui.marks.push(key);else ui.marks.splice(i,1);
    saveUI();refreshChat(false);if(ui.tab==="notes")rail();
    notice(i<0?"已收到「笔记」里。":"已取消收藏。");
  },
  reply:el=>pickLine(el,"reply"),
  cite:el=>pickLine(el,"cite"),
  unquote:()=>{
    ui.target="";setReference(null,"dismissed");saveUI();
    if($("#target"))$("#target").value="";
    $("#draft").focus({preventScroll:true});
  },
  reload:()=>location.reload()
};

document.addEventListener("click",async e=>{
  const el=e.target.closest("button[data-do]");
  if(!el||el.disabled)return;
  if(busy&&el.closest(".lobby"))return;
  try{await commands[el.dataset.do]?.(el)}catch(err){notice(err.message,6000)}
});
document.addEventListener("mousedown",e=>{
  if(e.target.closest("[data-do=sharePost],[data-do=fillName]"))e.preventDefault();
});
function syncDraft(el){
  nameHints();ui.drafts[ui.room]=el.value;suggestReply(el.value);saveUI();busyBar();
}
document.addEventListener("compositionstart",e=>{
  if(e.target.id==="draft")composing=e.target;
});
document.addEventListener("compositionend",e=>{
  if(composing!==e.target)return;
  composing=null;
  if(e.target===$("#draft"))syncDraft(e.target);
});
document.addEventListener("input",e=>{
 const el=e.target;
 if(el.id==="draft"&&!e.isComposing&&composing!==el)syncDraft(el);
 if(el.id==="notes"){ui.notes=el.value;saveUI()}
 if(el.dataset.impression){ui.impressions[el.dataset.impression]=el.value;saveUI()}
 if(el.id==="hostQuestion"){ui.hostDraft=el.value;saveUI()}
 if(el.dataset.answer!==undefined){ui.answers[Number(el.dataset.answer)]=el.value;saveUI()}
 if(el.id==="prediction"){ui.predictions[el.dataset.section]=el.value;saveUI()}
 if(el.id==="reason"){ui.reason=el.value;saveUI()}
 if(el.id==="searchText")results(s);
});
document.addEventListener("change",e=>{
 const el=e.target;
 if(el.id==="model"){
   const selected=availableModel(info,el.value);
   if(!selected){redraw();return}
   model=selected;
   store("lobbyModel",model.id);
   $("#modelNotice").textContent=modelNotice(model);
 }
 if(el.id==="target"){
   ui.target=el.value;
   if(ui.quote?.key){ui.quote={...ui.quote,manual:el.value};saveUI()}
   busyBar();
 }
 if(el.id==="auto"){ui.auto=+el.value;saveUI()}
 if(el.id==="newDialogue"){
   ui.newDialogue=el.checked;
   $(".gameTop .liveDot").textContent=replyBadge(s,ui);
   busyBar();
   saveUI();
 }
 if(el.id==="filterSubject"){ui.filter=el.value;rail()}
 if(el.id==="pagePick")showPage(+el.value);
 if(el.name==="suspect"){ui.choice=el.value;saveUI()}
 if(["searchActor","searchRoom"].includes(el.id))results(s);
});
document.addEventListener("keydown",e=>{
 if(e.key==="Escape"&&dictating()){cancelSpeech();return}
 if(e.key==="Escape"&&!$("#modal").open&&ui?.mobileOpen){ui.mobileOpen=false;rail()}
 if(e.isComposing||e.keyCode===229)return;
 if(e.target.id==="hostQuestion"&&e.key==="Enter"&&!e.shiftKey){
  e.preventDefault();$("#modal [data-do=sendAsk]")?.click();return;
 }
 if(e.target.id==="draft"&&e.key==="Enter"&&!e.shiftKey){
  e.preventDefault();sendMessage();
 }
 if($("#modal").open&&$("#modal").classList.contains("reader")&&!e.target.matches("select,.sheetText")&&!e.shiftKey){
  if(e.key==="ArrowRight")showPage(ui.page+1);
  if(e.key==="ArrowLeft")showPage(ui.page-1);
 }
});
load().catch(error=>{
 root.innerHTML=`<main class="loading">${esc(error.message)}${button("reload","重新连接","soft")}</main>`;
});
