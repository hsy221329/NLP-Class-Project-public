import {$,api,button,btnIcon,esc,icon,notice} from "./ui.js";
import {channelLabel} from "./notebook.js";
import {gameCode,exportHint} from "./lobby.js";

// Outside both the live transcript (frequent redraws) and the modal stack.
const panel=$("#feedbackPanel");
let position=null, drag=null;
const clamp=(x,max)=>Math.max(8,Math.min(x,max-8));
function place(x,y){
  if(panel.hidden)return;
  const left=clamp(x,document.documentElement.clientWidth-panel.offsetWidth);
  const top=clamp(y,window.innerHeight-panel.offsetHeight);
  panel.style.left=left+"px";
  panel.style.top=top+"px";
}
function fit(){
  const rail=$(".notebook")?.getBoundingClientRect();
  const x=rail?.width?rail.x+(rail.width-panel.offsetWidth)/2:16;
  const y=window.innerWidth<=880?innerHeight-panel.offsetHeight-16:Math.max(80,(innerHeight-panel.offsetHeight)/2);
  place(position?.x??x,position?.y??y);
}
function move(x,y){
  place(x,y);
  position={x:panel.offsetLeft,y:panel.offsetTop};
}
new ResizeObserver(fit).observe(panel);
window.addEventListener("resize",fit);
panel.addEventListener("pointerdown",e=>{
  if(!e.isPrimary||e.button!==0||!e.target.closest(".dialogBar")||e.target.closest("button"))return;
  e.preventDefault();
  drag={id:e.pointerId,x:e.clientX-panel.offsetLeft,y:e.clientY-panel.offsetTop};
  panel.setPointerCapture(e.pointerId);
  panel.classList.add("dragging");
});
panel.addEventListener("pointermove",e=>{
  if(drag?.id===e.pointerId)move(e.clientX-drag.x,e.clientY-drag.y);
});
function stopDrag(){
  if(drag&&panel.hasPointerCapture(drag.id))panel.releasePointerCapture(drag.id);
  drag=null;
  panel.classList.remove("dragging");
}
for(const name of ["pointerup","pointercancel","lostpointercapture"]){
  panel.addEventListener(name,e=>{if(e.pointerId===drag?.id)stopDrag()});
}
panel.addEventListener("keydown",e=>{
  if(e.isComposing||e.keyCode===229)return;
  if(e.key==="Escape"){e.stopPropagation();if(!$("#submitNote",panel).disabled)closeFeedback();return}
  if(e.target.id!=="feedbackTitle")return;
  const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
  if(!delta)return;
  e.preventDefault();
  move(panel.offsetLeft+24*delta[0],panel.offsetTop+24*delta[1]);
});

export function closeFeedback(){
  stopDrag();
  panel.hidden=true;
  panel.replaceChildren();
}

export function feedback(s,key,ticket,ui,saveUI,info){
  if($("#submitNote",panel)?.disabled)return;
  const m=s.messages.find(m=>m.key===key);
  if(key&&!m)return;
  // Drafts are seat-local. Two whispers can both be W1, so use the full key.
  const drafts=ui.feedbackDrafts??={};
  const draft=drafts[key];
  // The transcript may advance while a player writes or reopens a draft.
  // Older hosts did not expose a game_id or accept a second revision field.
  const opened_rev=s.game_id?(draft?.opened_rev??s.rev):undefined;
  const selected=draft?.categories||(draft?.category?[draft.category]:[]);
  const groups={...info.feedback_groups};
  const trial=!key&&info.trial_items&&s.mode==="live"&&s.messages.some(row=>row.actor!==s.human);
  const items=trial?Object.entries(info.trial_items):[];
  if(!info.feedback_groups)groups["反馈"]=["事实疑点","没接上话","重复追问","语气出戏","有帮助","界面问题","其他"];
  const old=selected.filter(tag=>!Object.values(groups).flat().includes(tag));
  if(old.length)groups["旧草稿"]=old;
  const choices=Object.entries(groups).map(([group,items])=>`<div class="tagRow">
    <span>${esc(group)}</span><div>${items.map(tag=>`<label><input type="${info.feedback_groups?"checkbox":"radio"}" name="tag"
      value="${esc(tag)}" ${selected.includes(tag)?"checked":""}><span>${esc(tag)}</span></label>`).join("")}</div></div>`).join("");
  panel.innerHTML=`<div class="dialogBar">
    <h2 id="feedbackTitle" tabindex="0" title="拖动标题栏移动，也可用方向键">${icon("grip",18)}标记反馈<small>${m?esc(m.id)+" · ":""}可拖动</small></h2>
    ${btnIcon("foldFeedback","minus","收起反馈",'aria-expanded="true"')}
    ${btnIcon("closeFeedback","close","关闭并保留草稿")}
  </div>
  <div class="dialogBody">${s.game_id?`<div class="feedbackGame">${esc(s.case.title)} · ${esc(s.human)} ${gameCode(s)}</div>`:""}
    ${m?`<div class="citation"><b>${esc(m.actor)} · ${esc(channelLabel(s,m))} · ${esc(m.id)}</b><p>${esc(m.text)}</p></div>`:""}
    ${trial?`<details id="trial" ${draft?.rating?"open":""}><summary>整局试玩评分 · 选填</summary>
      <fieldset><label>组内匿名编号<input name="code" maxlength="3" placeholder="如 P01" autocomplete="off"></label>
      <p class="muted">1 完全不同意，5 完全同意。每人沿用同一编号，不填姓名。</p>
      ${items.map(([id,label])=>`<label>${esc(label)}<select name="${esc(id)}"><option value="">未选</option>
      ${[1,2,3,4,5].map(n=>`<option>${n}</option>`).join("")}</select></label>`).join("")}
      <button type="button" class="link" id="clearTrial">清空评分</button></fieldset></details>`:""}
    <fieldset id="category"><legend>这次想记录什么？${info.feedback_groups?"<small>可多选</small>":""}</legend>${choices}</fieldset>
    <textarea id="comment" rows="4" maxlength="1200" aria-label="反馈内容" placeholder="哪里让你觉得奇怪，或对推理有帮助？"></textarea>
    <p class="muted">${exportHint(info)||"仅保存在本机。关闭后，点原处小旗可继续写。"}</p>
    <div class="dialogFoot">${button("discardFeedback","取消","soft")}${button("submitFeedback","保存反馈","primary",'id="submitNote"')}</div>
  </div>`;
  const body=$(".dialogBody",panel),note=$("#comment",panel),category=$("#category",panel);
  const toggle=$("[data-do=foldFeedback]",panel),submit=$("#submitNote",panel);
  note.value=draft?.note||"";
  const tags=()=>Array.from(category.querySelectorAll("input:checked"),e=>e.value);
  const form=$("#trial fieldset",panel);
  const rating=()=>{
    if(!form)return;
    const row={code:form.elements.code.value.trim().toUpperCase()};
    for(const [id] of items)row[id]=Number(form.elements[id].value);
    if(Object.values(row).some(Boolean))return row;
  };
  note.oninput=category.onchange=()=>{
    drafts[key]={note:note.value,categories:tags(),opened_rev,rating:rating()};
    saveUI();
  };
  if(form){
    for(const field of form.elements)if(field.name)field.value=draft?.rating?.[field.name]||"";
    form.oninput=form.onchange=note.oninput;
    $("#clearTrial",panel).onclick=()=>{
      for(const field of form.elements)if(field.name)field.value="";
      note.oninput();
    };
  }
  toggle.onclick=()=>{
    body.hidden=!body.hidden;
    toggle.innerHTML=icon(body.hidden?"plus":"minus");
    toggle.title=body.hidden?"展开反馈":"收起反馈";
    toggle.setAttribute("aria-label",toggle.title);
    toggle.setAttribute("aria-expanded",String(!body.hidden));
    fit();
  };
  $("[data-do=closeFeedback]",panel).onclick=closeFeedback;
  function discard(){
    delete drafts[key];
    saveUI();
    closeFeedback();
  }
  const cancel=$("[data-do=discardFeedback]",panel);
  cancel.onclick=discard;
  submit.onclick=async()=>{
    const close=$("[data-do=closeFeedback]",panel);
    const score=rating();
    if(score&&(!/^P(?:0[1-9]|[1-9][0-9])$/.test(score.code)||items.some(([id])=>!score[id]))){
      form.parentElement.open=true;
      notice("请补齐编号和三项评分，或点「清空评分」只存文字反馈。");return;
    }
    if(form)form.disabled=true;
    submit.disabled=cancel.disabled=close.disabled=note.disabled=category.disabled=true;
    try{
      const values=tags();
      if(!values.length)values.push("其他");
      const selection=info.feedback_groups?{categories:values}:{category:values[0]};
      await api("feedback",{key,...selection,note:note.value,opened_rev,rating:score},ticket);
      if(submit.isConnected){discard();notice("反馈已存到本机。"+(s.game_id?"对局 #"+s.game_id:""))}
    }catch(error){
      if(submit.isConnected)notice(error.message,6000);
    }finally{if(form)form.disabled=false;submit.disabled=cancel.disabled=close.disabled=note.disabled=category.disabled=false}
  };
  panel.hidden=false;
  fit();
  if(innerWidth>880)note.focus({preventScroll:true});
}
