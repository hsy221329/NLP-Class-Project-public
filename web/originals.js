// The server resolves B/F numbers against the current seat and stage. Never give
// the browser a file name, another seat's manifest or the whole book at once.
import {api,button,esc,icon,modal,notice} from "./ui.js";

let ticket=null;
let expandedPages={},saveReader=()=>{};
const loaded=new Map();
export function bindReader(value,ui={},save=()=>{}){
  if(value!==ticket){
    loaded.clear();
    ticket=value;
  }
  // Only remember the display choice in this seat's existing preferences.
  // All book pages share one mode. Clues can be opened independently.
  expandedPages=ui.expandedPages??={};
  saveReader=save;
}
const displayKey=id=>id.startsWith("B")?"book":id;

export const original=s=>s.case.reading==="original";

class SourceSheet extends HTMLElement{
  connectedCallback(){
    if(!this.closest(".sheetPan[hidden]"))this.load();
  }
  async load(){
    const id=this.dataset.id,key=ticket;
    if(!key||!id||this.loading||this.querySelector("img"))return;
    this.loading=true;
    this.textContent="正在取原页…";
    if(!loaded.has(id))loaded.set(id,api("page",{id},key));
    const pending=loaded.get(id);
    try{
      const {src}=await pending;
      if(key!==ticket||!this.isConnected)return;
      if(!src.startsWith("data:image/jpeg;base64,"))throw Error();
      const img=new Image();
      img.alt=this.dataset.alt;
      img.src=src;
      await img.decode();
      if(key===ticket&&this.isConnected)this.replaceChildren(img);
    }catch{
      if(loaded.get(id)===pending)loaded.delete(id);
      if(key!==ticket||!this.isConnected)return;
      const row=this.closest(".bookScan");
      if(!row){this.textContent="原页未能加载。请重新打开这一页。";return}
      if(this.closest(".sheetPan[hidden]"))return;
      // Do not save a failed scan as the player's preference for every page.
      showMode(row,"text");
      row.querySelector(".scanNotice").hidden=false;
    }finally{
      this.loading=false;
    }
  }
}
customElements.define("source-sheet",SourceSheet);

// Match original characters, never HTML. Union overlapping ranges and split
// them at line boundaries so a heading cannot break the markup or copying.
export function markedText(page){
  const {text,bold=[]}=page,weight=new Uint8Array(text.length);
  for(const phrase of bold){
    if(!phrase)continue;
    for(let i=text.indexOf(phrase);i>=0;i=text.indexOf(phrase,i+phrase.length)){
      weight.fill(1,i,i+phrase.length);
    }
  }
  let start=0;
  return text.split("\n").map(line=>{
    let html="",from=0;
    for(let i=1;i<=line.length;i++){
      if(i<line.length&&weight[start+i]===weight[start+from])continue;
      const part=esc(line.slice(from,i));
      html+=weight[start+from]?`<strong>${part}</strong>`:part;
      from=i;
    }
    start+=line.length+1;
    const time=line.match(/^>>\s*(\d{1,2}:\s*\d{2})\s*$/);
    return time?`<b class="sheetTime" data-clock="${time[1].replace(/\s/g,"")}">${html}</b>`:html;
  }).join("\n");
}

const modes={image:"原图",text:"文字",both:"对照"};
function bookScan(page,picture){
  const preferred=Object.hasOwn(modes,expandedPages.facsimile)?expandedPages.facsimile:"image";
  const mode=page.scan?preferred:"text";
  const options=Object.entries(modes).map(([key,label])=>
    button("readerMode",label,"",`data-mode="${key}" aria-pressed="${mode===key}" ${!page.scan&&key!=="text"?"disabled":""}`)).join("");
  return `<div class="sheetBlock bookScan" data-page="${esc(page.id)}">
    <div class="sheetTools">
      <div role="group" aria-label="阅读方式">${options}</div>
      ${button("copySheet",icon("copy",15)+"复制本页","",`title="复制本页文字 · ${esc(page.ref)}" aria-live="polite"`)}
    </div>
    <div class="scanNotice" role="status" ${page.scan?"hidden":""}>${page.scan?"原图加载失败，已切到文字。点「原图」重试。":"本页暂时只有文字版。"}</div>
    <div class="sheetTranscript" ${mode==="image"?"hidden":""}>
      <div class="sheetText" tabindex="0">${markedText(page)}</div>
    </div>
    <div class="sheetPan" ${mode==="text"?"hidden":""}>${picture}</div>
  </div>`;
}

function showMode(row,mode){
  row.querySelector(".sheetTranscript").hidden=mode==="image";
  row.querySelector(".sheetPan").hidden=mode==="text";
  for(const b of row.querySelectorAll("[data-mode]"))b.setAttribute("aria-pressed",String(b.dataset.mode===mode));
  if(mode!=="text"){
    row.querySelector(".scanNotice").hidden=true;
    row.querySelector("source-sheet").load();
  }
  row.closest(".pageText,.sheetView").scrollTop=0;
}

export function readerMode(el){
  // Rail and large reader share the seat's choice, even across page turns.
  expandedPages.facsimile=el.dataset.mode;
  for(const row of document.querySelectorAll(".notebook .bookScan,dialog[open] .bookScan"))showMode(row,expandedPages.facsimile);
  saveReader();
}

export function jumpToTime(clock){
  const page=document.querySelector(".notebook .pageText");
  if(!page)return;
  const heading=Array.from(page.querySelectorAll(".sheetTime,h4"))
    .find(x=>(x.dataset.clock||x.textContent.replace(/\s/g,""))===clock);
  if(!heading)return;
  // A one-off timeline jump should not change subsequent pages to text.
  if(heading.closest(".sheetTranscript[hidden]"))showMode(heading.closest(".bookScan"),"text");
  heading.classList.add("timeMark");
  heading.scrollIntoView({block:"start"});
}

export function sheet(page,action="openSheet"){
  const open=expandedPages[displayKey(page.id)]===true;
  const label=action==="zoomSheet"?"缩放原页":"放大原页";
  const ref=esc(page.ref),id=esc(page.id);
  const scan=button(action,`<source-sheet data-id="${id}" data-alt="${ref}"></source-sheet>`,
    "sheet",`data-id="${id}" aria-label="${label} · ${ref}" title="${label}"`);
  if(page.facsimile&&page.text?.trim())return bookScan(page,scan);
  const picture=`<div class="sheetPan">${scan}</div>`;
  // The seat projection already pairs the authorised image with its transcript.
  // Keep the text inside this one page, outside both the image button and its loader.
  if(!page.text?.trim())return picture;
  const text=esc(page.text).replace(/〔[^〔〕\n]+〕/g,"<span>$&</span>");
  return `<div class="sheetBlock" data-page="${id}">
    <div class="sheetTools" role="group" aria-label="${ref} · 文字工具">
      ${button("toggleSheetText","文字版"+icon("down",14),"",`aria-expanded="${open}" title="查看或收起本页转写"`)}
      ${page.exchange?button("exchangePage","请对照","",`data-id="${id}" title="填入本页转写，请${esc(page.exchange.seat)}对照。确认后再发送"`):""}
      ${button("copySheet",icon("copy",15)+"复制本页","",`title="复制本页文字 · ${ref}" aria-live="polite"`)}
    </div>
    <div class="sheetTranscript" ${open?"":"hidden"}>
      <div class="sheetText" tabindex="0">${text}</div>
      ${page.text.includes("〔")?"<small>〔 〕内为转写标注，细节以原图为准。</small>":""}
    </div>
    ${picture}
  </div>`;
}

function setSheetText(block,open){
  const key=displayKey(block.dataset.page);
  expandedPages[key]=open;
  // Keep the rail in sync when toggled in the enlarged reader.
  for(const row of document.querySelectorAll(".sheetBlock")){
    if(displayKey(row.dataset.page)!==key)continue;
    row.querySelector(".sheetTranscript").hidden=!open;
    row.querySelector('[data-do="toggleSheetText"]').setAttribute("aria-expanded",String(open));
  }
  saveReader();
  // Opening from a sticky bar or the next card peeking in at the bottom
  // should reveal the first lines of text, without moving the game behind it.
  if(open){
    const box=block.closest(".pageText,.materialList,.sheetView");
    const view=box.getBoundingClientRect(),panel=block.querySelector(".sheetTranscript").getBoundingClientRect();
    if(block.getBoundingClientRect().top<view.top||panel.top+Math.min(panel.height,120)>view.bottom){
      const card=block.closest(".clue,.publicSheets>div")||block;
      box.scrollTop+=card.getBoundingClientRect().top-view.top;
    }
  }
}

export function toggleSheetText(el){
  setSheetText(el.closest(".sheetBlock"),el.getAttribute("aria-expanded")!=="true");
}

export function copySheet(el){
  const block=el.closest(".sheetBlock");
  const group=el.hasAttribute("data-all-records")&&el.closest(".attachedRecords");
  const excerpt=el.closest(".attachedRecord")?.querySelector(".recordLines");
  const body=group||excerpt||(block?block.querySelector(".sheetText"):
    el.closest(".pairReader")?.querySelector(".pairText")||el.closest(".msg").querySelector(".bubble"));
  const text=group?Array.from(group.querySelectorAll(".recordLines"),line=>line.textContent).join("\n"):body.textContent;
  return copyText(el,text,group?null:body);
}

// Formatted pages need the original line breaks, not the combined text of DOM nodes.
export async function copyText(el,text,body=null){
  const label=el.dataset.copyLabel??=el.textContent;
  try{
    await navigator.clipboard.writeText(text);
  }catch{
    if(!el.isConnected||!el.getClientRects().length)return;
    if(!body){
      // Keep the manual fallback free of page labels and copy buttons too.
      modal(el.hasAttribute("data-all-records")?"复制全部原文":"复制本页",'<div class="dialogBody"><p>浏览器未允许自动复制。请按 Ctrl+C 或长按复制。</p><textarea readonly id="copyRecords" aria-label="全部原文" rows="8"></textarea></div>');
      const field=document.getElementById("copyRecords");
      field.value=text;field.select();
      return;
    }
    const block=body.closest(".sheetBlock");
    if(block?.classList.contains("bookScan"))showMode(block,"text");
    else if(block)setSheetText(block,true);
    body.focus({preventScroll:true});
    window.getSelection().selectAllChildren(body);
    notice("浏览器未允许自动复制。已选中本页文字，请按 Ctrl+C 或长按复制。",5500);
    return;
  }
  if(!el.isConnected)return;
  el.innerHTML=icon("check",15)+"已复制";
  clearTimeout(el.resetCopy);
  el.resetCopy=setTimeout(()=>{el.innerHTML=icon("copy",15)+esc(label)},1800);
}

export function openSheet(s,el){
  const page=s.materials.find(p=>p.id===el.dataset.id&&p.scan);
  if(page)modal(page.ref,`<div class="sheetView">${sheet(page,"zoomSheet")}</div>`,"sheetDialog");
}

export function zoomSheet(el){
  const box=el.closest(".sheetView,.pageText");
  const pan=el.closest(".sheetPan");
  const fracY=(box.scrollTop+box.clientHeight/2)/box.scrollHeight;
  const fracX=(pan.scrollLeft+pan.clientWidth/2)/pan.scrollWidth;
  el.classList.toggle("magnified");
  box.scrollTop=box.scrollHeight*fracY-box.clientHeight/2;
  pan.scrollLeft=pan.scrollWidth*fracX-pan.clientWidth/2;
}

export function originalIntro(s,pages){
  return `<section class="welcome originalWelcome">
    <div class="pad">
      <div class="kicker">${icon("book",17)} ${esc(s.case.title)}　/　${esc(s.case.genre)}</div>
      <h2>主持人开场</h2>
      <p class="lead">${esc(s.case.summary)}</p>
      ${s.materials.some(p=>p.kind==="public")?button("host",icon("people",17)+"查看开场公示"+icon("right",15),"link openPublic"):""}
      <div class="originalDeal">
        <div><small>${s.guide?.mode==="records-v1"?"你拿到的是"+esc(s.human)+"的手机":esc(s.human)+"　·　人物本"}</small>
          <strong>${esc(s.case.roles[s.human])}</strong>
          <span>本次选用 ${pages.length} 页，保留原册页码</span></div>
        ${button("bigBook",icon("expand",16)+"打开原册","soft")}
      </div>
      <div class="originalActions">
        <span>${icon("layers",16)} 进入讨论后发放第一轮线索</span>
        ${button("start","读好了，开始讨论"+icon("next"),"primary")}
      </div>
    </div></section>`;
}
