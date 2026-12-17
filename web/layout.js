// Display preferences stay in this browser. Resizing never renders the table
// again, so the draft, text selection, selected channel and quote stay intact.
import {$,icon,read,store} from "./ui.js";

const clamp=(n,lo,hi)=>Math.min(hi,Math.max(lo,n));
const savedSize=read("textSize",100);
let size=Number.isInteger(savedSize)?clamp(savedSize,80,150):100;
let fraction=read("draftFraction",null);
if(!Number.isFinite(fraction)||fraction<=0||fraction>=1)fraction=null;

// Preserve the first visible message while reading history, or the bottom
// edge when following the conversation. A bigger font changes all line wraps.
function readingAnchor(box){
  if(!box?.clientHeight||box.scrollHeight<=box.clientHeight)return ()=>{};
  if(box.scrollHeight-box.clientHeight-box.scrollTop<3)return ()=>box.scrollTop=box.scrollHeight;
  const top=box.getBoundingClientRect().top+(parseFloat(getComputedStyle(box).scrollPaddingTop)||0);
  const row=Array.from(box.children).find(node=>node.getBoundingClientRect().bottom>top);
  const y=row?.getBoundingClientRect().top-box.getBoundingClientRect().top;
  return ()=>{if(row)box.scrollTop+=row.getBoundingClientRect().top-box.getBoundingClientRect().top-y};
}

function fontControls(resize){
  const header=$(".gameTop .headEnd");
  header.insertAdjacentHTML("afterbegin",`
    <button type="button" class="fontToggle" popovertarget="fontMenu" title="调整正文字号">字号${icon("down",13)}</button>
    <section id="fontMenu" popover aria-label="调整正文字号">
      <div><strong>正文字号</strong><button type="button" class="link">恢复默认</button></div>
      <div><button type="button" class="soft" aria-label="缩小字号">${icon("minus")}</button>
        <output aria-live="polite"></output>
        <button type="button" class="soft" aria-label="放大字号">${icon("plus")}</button></div>
      <small>聊天、手册和输入框同时调整</small>
    </section>`);
  const menu=$("#fontMenu"),[reset,minus,plus]=menu.querySelectorAll("button");
  function apply(){
    document.documentElement.style.setProperty("--textScale",size/100);
    $("output",menu).textContent=size+"%";
    minus.disabled=size<=80;
    plus.disabled=size>=150;
    reset.disabled=size===100;
  }
  menu.addEventListener("click",event=>{
    const button=event.target.closest("button");
    if(!button)return;
    const anchors=[$("#scrollZone"),$(".notebook .pageText,.notebook .materialList")].map(readingAnchor);
    size=button===reset?100:clamp(size+(button===plus?10:-10),80,150);
    apply();
    resize?.();
    anchors.forEach(restore=>restore());
    store("textSize",size);
  });
  apply();
}

function splitComposer(){
  const box=$(".compose:not(.draftOnly)");
  if(!box)return;
  box.insertAdjacentHTML("afterbegin",`<div class="draftGrip" role="separator" tabindex="0"
    aria-label="调整输入框高度" aria-orientation="horizontal" aria-controls="draft"
    title="上下拖动调整输入框高度，双击恢复默认。也可用 ↑ ↓ 调整，按 Enter 复位"></div>`);
  const grip=$(".draftGrip"),draft=$("#draft"),chat=$("#scrollZone"),floor=$(".floor");
  let drag,room,min,max;

  function sizeDraft(px){
    const atEnd=chat.scrollHeight-chat.scrollTop-chat.clientHeight<3;
    const height=Math.round(clamp(px,min,max));
    draft.style.height=height+"px";
    grip.setAttribute("aria-valuenow",height);
    grip.setAttribute("aria-valuetext",height+" 像素");
    if(atEnd)chat.scrollTop=chat.scrollHeight;
  }
  function fit(){
    // Only the textarea and chat share this space. Always reserve the actual
    // height of the phase goal, channel buttons, activity, quote and controls.
    const fixed=Array.from(floor.children).filter(el=>el!==chat)
      .reduce((sum,el)=>sum+el.getBoundingClientRect().height,0)-draft.offsetHeight;
    room=Math.floor(floor.clientHeight-fixed);
    const line=parseFloat(getComputedStyle(draft).lineHeight);
    min=Math.max(37,Math.ceil(line));
    max=Math.max(min,Math.min(room-96,Math.floor(room*.68)));
    grip.setAttribute("aria-valuemin",min);
    grip.setAttribute("aria-valuemax",max);
    sizeDraft(fraction==null?2*line:fraction*room);
  }
  function setHeight(px){
    if(max===min)return;
    const height=clamp(px,min,max);
    fraction=height/room;
    sizeDraft(height);
  }
  function reset(){
    fraction=null;
    fit();
    store("draftFraction",null);
  }
  grip.addEventListener("pointerdown",event=>{
    if(drag||event.button!==0||!event.isPrimary)return;
    event.preventDefault();
    grip.setPointerCapture(event.pointerId);
    drag={id:event.pointerId,y:event.clientY,height:draft.offsetHeight,before:fraction};
  });
  grip.addEventListener("pointermove",event=>{
    if(drag?.id===event.pointerId&&(event.clientY!==drag.y||fraction!==drag.before))
      setHeight(drag.height+drag.y-event.clientY);
  });
  grip.addEventListener("pointercancel",event=>{
    if(drag?.id!==event.pointerId)return;
    fraction=drag.before;
    drag=null;
    fit();
  });
  grip.addEventListener("lostpointercapture",event=>{
    if(drag?.id!==event.pointerId)return;
    if(fraction!==drag.before)store("draftFraction",fraction);
    drag=null;
  });
  grip.addEventListener("dblclick",reset);
  grip.addEventListener("keydown",event=>{
    const values={ArrowUp:draft.offsetHeight+20,ArrowDown:draft.offsetHeight-20,Home:min,End:max};
    if(event.key!=="Enter"&&!Object.hasOwn(values,event.key))return;
    event.preventDefault();
    if(event.key==="Enter")return reset();
    setHeight(values[event.key]);
    store("draftFraction",fraction);
  });
  const observer=new ResizeObserver(()=>{
    if(!box.isConnected)return observer.disconnect();
    requestAnimationFrame(()=>{if(box.isConnected)fit()});
  });
  for(const item of [floor,...floor.children])if(item!==chat)observer.observe(item);
  return fit;
}

let dense=read("denseChat",false)===true;
function readingMode(fit){
  const toggle=$("#denseToggle"),table=$(".table"),goals=$("#denseGoals");
  if(!toggle)return;
  const apply=(value,preview=false)=>{
    const restore=readingAnchor($("#scrollZone"));
    dense=value;
    table.classList.toggle("denseChat",value);
    table.classList.toggle("peekGoals",preview);
    goals.hidden=!value||!$(".goalBar");
    goals.setAttribute("aria-expanded",String(preview));
    toggle.setAttribute("aria-pressed",String(value));
    $("span",toggle).textContent=value?"退出紧凑":"紧凑阅读";
    toggle.title=value?"退出紧凑阅读 · Esc":"聊天区太小？切换紧凑阅读";
    fit?.();
    restore();
    store("denseChat",value);
  };
  goals.onclick=()=>apply(true,!table.classList.contains("peekGoals"));
  toggle.onclick=()=>apply(!dense);
  apply(dense);
}
document.addEventListener("keydown",e=>{
  if(e.key!=="Escape"||e.defaultPrevented||e.isComposing||e.keyCode===229||!dense||
     !$("#denseToggle")||document.querySelector("dialog[open],:popover-open,.drawerOpen,#feedbackPanel:not([hidden]),#dictationStatus:not([hidden])"))return;
  $(document.querySelector(".peekGoals")?"#denseGoals":"#denseToggle").click();
});
export function mountLayout(){
  const fit=splitComposer();
  fontControls(fit);
  readingMode(fit);
  fit?.();
}
