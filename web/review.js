import {$,$$,api,option,snippet} from "./ui.js";

// The closed table only lists lines this ticket received. A flag locates a line,
// not necessarily the object of criticism. Only an explicit click runs replay.
export function mountReview(turns,ticket,feedback=[]){
  const dialog=$("#modal"), panel=document.createElement("section");
  const marked=new Set(feedback.map(f=>f.anchor).filter(Boolean));
  const first=turns.find(t=>marked.has(t.key));
  const choices=turns.map(t=>option(
    `${marked.has(t.key)?"⚑ ":""}${t.key.split("/").at(-1)} · ${t.speaker}（${t.private?"私聊":"全桌"}）${snippet(t.text,22)}`,t.key
  )).join("");
  panel.id="turnReview";
  panel.innerHTML=`<h3>局后诊断 · 逐句核查</h3>
    <label for="reviewTurn">选一条你收到的角色发言</label>
    <select id="reviewTurn">${choices}</select>
    <blockquote id="reviewLine"></blockquote>
    <div ${feedback.length?"":"hidden"}>
      <label for="reviewFlag">附上相关反馈</label>
      <select id="reviewFlag">
        <option value="">这条发言上的标记</option>
        ${feedback.map(f=>option(`${f.anchor||"整局"} · ${f.category}　${snippet(f.note,30)}`,f.id)).join("")}
      </select>
    </div>
    <p class="muted">回看发言前的实收原文、听众和许可，核对草稿与发布。旗帜标出当时选中的句子，反馈也可能在说前面的话。报告含剧透和私聊，请勿转发。</p>
    <div class="reviewActions" id="reviewActions">
      <button type="button" class="primary" id="reviewOffline">离线核对</button>
    </div>
    <p id="reviewStatus" role="status"></p>
    <div class="reviewActions" id="reviewLinks" hidden>
      <a id="reviewOpen" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">打开报告 ↗</a>
      <a id="reviewDownload" download="发言核查.html">下载到本机</a>
    </div>`;
  $(".ballots, .sheetAnswers, #answerHeading",dialog).before(panel);
  const get=id=>$("#"+id,panel);
  const select=get("reviewTurn"),flag=get("reviewFlag"),status=get("reviewStatus");
  const open=get("reviewOpen"),download=get("reviewDownload"),links=get("reviewLinks");
  let url=null;
  function forget(){
    if(url)URL.revokeObjectURL(url);
    url=null;
    links.hidden=true;
    for(const a of [open,download])a.removeAttribute("href");
  }
  function choose(){
    forget();
    status.textContent="";
    get("reviewLine").textContent=turns[select.selectedIndex].text;
  }
  async function review(){
    const turn=select.value;
    if(select.disabled)return;
    const controls=$$("select,button",panel);
    controls.forEach(x=>x.disabled=true);
    status.textContent="正在核对本机记录…";
    try{
      const result=await api("review",{turn,live:false,flag:flag.value},ticket);
      if(!dialog.open||!panel.isConnected||select.value!==turn)return;
      if(!result.html||result.status!=="offline")throw new Error("报告未生成，请稍后重试。");
      forget();
      url=URL.createObjectURL(new Blob([result.html],{type:"text/html;charset=utf-8"}));
      open.href=download.href=url;
      download.download="发言核查-"+turn.replaceAll("/","-")+".html";
      links.hidden=false;
      status.textContent="已完成本机核对，未计费。若新页未打开，可用下方链接。";
      open.click();
    }catch(err){
      status.textContent=err.message+(links.hidden?"":" 下方仍是上一次报告。");
    }finally{
      controls.forEach(x=>x.disabled=false);
    }
  }
  select.onchange=()=>{flag.value="";choose()};
  flag.onchange=choose;
  get("reviewOffline").onclick=review;
  dialog.addEventListener("close",function cleanup(){
    if(dialog.open&&panel.isConnected)return;
    forget();
    panel.remove();
    dialog.removeEventListener("close",cleanup);
  });
  if(first)select.value=first.key;
  choose();
}
