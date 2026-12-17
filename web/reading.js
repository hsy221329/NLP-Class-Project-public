import {$,api,button,esc,icon,modal} from "./ui.js";

// Highlight only the printed qualifiers. Keep exact text for selection and attribution.
export function publicRules(raw){
  return esc(raw).replace(/不是所有聊天记录都会显示|B的手机也会有相关显示|除了朋友圈动态|只有两个人|5月就已经认识|5月时也添加了微信|5月1日|提到的两个人|7月21日|都出现了/g,
    term=>`<mark class="condition">${term}</mark>`);
}
$("#modal").addEventListener("close",event=>{
  const el=event.target;
  if(!el.open&&el.classList.contains("pairDialog"))el.replaceChildren();
});
const chats=s=>s.materials.filter(p=>p.owner===s.human&&p.kind==="memory"&&p.text.startsWith("〔聊天〕"));
export function choosePair(s){
  const pairs=new Map();
  for(const page of chats(s)){
    const who=page.text.split("\n")[0].slice(4);
    if(page.text.includes("〔原图涂黑〕")&&!pairs.has(who))pairs.set(who,page.id);
  }
  modal("拼接黑条",`<div class="dialogBody pairedHelp">
    <div class="privacy">${icon("lock",16)}仅自己查看 · 不发给同桌</div>
    <p>选择一段聊天，借用对方手机上已经发放的原文，补上你这边能对齐的黑条。会提前看到本来需要向同桌询问的内容，可能降低难度。</p>
    <p>系统按日期、发言方向和连续气泡核对，不推测缺字，不确认显示名背后是谁。</p>
    <div class="pairList">${Array.from(pairs,([tag,id])=>button("stitch","与 "+esc(tag)+" 的聊天"+icon("right",16),"soft",`data-id="${id}"`)).join("")}</div>
    <small>点选后才读取对应片段。关闭窗口恢复原样，原图和聊天记录始终保留。</small>
    </div>`,"pairDialog");
}
export async function stitch(s,ticket,btn,current){
  btn.disabled=true;
  let result;
  try{result=await api("stitch",{id:btn.dataset.id,stage:s.stage,confirm:true},ticket)}
  finally{btn.disabled=false}
  if(!btn.isConnected||!$("#modal").open||current()!==s)return;
  const {tag,fills,missing}=result;
  const map=new Map(fills.map(x=>[x.page+"."+x.line,x]));
  const rows=chats(s).filter(p=>p.text.split("\n")[0]==="〔聊天〕"+tag).map(p=>{
    const lines=p.text.split("\n").slice(1).map((text,i)=>{
      const line=i+2,added=map.get(p.id+"."+line);
      const bubble=/^〔(左|右)〕(.*)$/.exec(text);
      if(!bubble)return `<span class="chatMeta">${esc(text)}</span>`;
      const incoming=bubble[1]==="左";
      return `<span class="chatLine ${incoming?"":"right"} ${added?"pairedFill":""}"><small>${esc(incoming?tag:s.case.roles[s.human])}${added?" · 对方原文 "+esc(added.source)+" 第 "+added.source_line+" 行":""}</small>${esc(added?.text||bubble[2])}</span>`;
    }).join("");
    return `<span class="chatMeta pairedTitle">${esc(p.title)}</span>${lines}`;
  }).join("");
  modal("与 "+esc(tag)+" 的聊天",`<div class="pairedTop"><span>补齐 ${fills.length} 处${missing?" · 仍有 "+missing+" 处无法核对":""} · 仅自己可见</span>
     ${button("dismiss","恢复遮挡","soft")}</div>
    <div class="dialogBody pairedHelp"><p>黄色为对方手机对应的原文，按气泡顺序拼接。显示名沿用本页。</p>
    <div class="chatRecord">${rows}</div>
    <div class="pairedTop">${button("choosePair","查看其他聊天","link")}${button("dismiss","恢复遮挡","soft")}</div></div>`,"pairDialog");
}
