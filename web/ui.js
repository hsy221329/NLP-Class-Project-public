export const $ = (selector, root=document) => root.querySelector(selector);
export const $$ = (selector, root=document) => Array.from(root.querySelectorAll(selector));
export const esc = value => String(value ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
export const number = n => n.toString().padStart(2,"0");
export const by = (a,b) => a.localeCompare(b,"zh-CN");
const paths={
  back:'M20 12H4m7-7-7 7 7 7',
  next:'M4 12h16m-7-7 7 7-7 7',
  right:'M9 5l7 7-7 7',
  left:'M15 5l-7 7 7 7',
  down:'M5 9l7 7 7-7',
  close:'M6 6l12 12M6 18 18 6',
  check:'m4 12 5 5L20 6',
  dots:'M5 12h.1m6.9 0h.1m6.9 0h.1',
  grip:'M9 5h.2M15 5h.2M9 12h.2M15 12h.2M9 19h.2M15 19h.2',
  minus:'M5 12h14',
  book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  time:'M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9M12 7v5l3.5 2',
  notes:'M5 3h14v14l-4 4H5ZM15 21v-5h4M8 8h8m-8 4h5',
  copy:'M9 8h10a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM16 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v10a1 1 0 0 0 1 1',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Zm-2 5.5 5.5 5.5',
  mic:'M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1M12 18v4M9 22h6',
  stop:'M6 6h12v12H6z',
  send:'M12 20V4m-7 7 7-7 7 7',
  info:'M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9M12 11v5m0-9v.3',
  compass:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Zm-5-5-7 3-3 7 7-3 3-7Zm-5 5h.01',
  help:'M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9M9 9a3 3 0 1 1 4.5 2.6Q12 12 12 13.5m0 3v.3',
  chat:'M4 4h16q1 0 1 1v11q0 1-1 1h-9l-6 4v-4H4q-1 0-1-1V5q0-1 1-1Zm4 5h8m-8 4h5',
  people:'M15 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM3 20c0-7 15-7 15 0M18 5q5 3 0 6m1 4q3 1 3 5',
  lock:'M5 10h14v11H5ZM8 10V7a4 4 0 1 1 8 0v3m-4 5v2',
  layers:'m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5',
  draw:'m9 4 12 3-4 14-12-3ZM6 5H3v13m9-8 3 1m-4 3 3 1',
  report:'M5 21V4c5-4 9 4 15 0v11c-5 4-10-4-15 0',
  quote:'M13 6h6v6l-4 6m-10 0 4-6V6H3v6h6m4-6v6h6',
  reply:'M9 5 3 11l6 6M3 11h9c6 0 9 3 9 9',
  pin:'m9 3 12 12-4 1-4 4-4-5-6 6 6-6-5-4 4-4Z',
  sidebar:'M3 4h18v16H3ZM9 4v16',
  forward:'M4 7h7a8 8 0 0 1 8 8v4m0-14v5h-5M5 11V6h5M5 6l15 13',
  play:'M6 4v16l14-8Z',
  pause:'M7 5v14M17 5v14',
  rewind:'M3 11a9 9 0 1 1 1.3 6M3 5v6h6m3-3v5l4 2',
  expand:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  ballot:'M3 14v7h18v-7M6 14h12M8 4h8v10H8Zm2 5 1.5 1.5L14 8',
  plus:'M4 12h16M12 4v16',
  save:'M5 3h14v18l-7-5-7 5Z',
  eye:'M2 12Q12-2 22 12 12 26 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  pen:'M15 5l4 4M4 20l5-1L21 7l-4-4L5 15ZM4 20h16',
  menu:'M3 6h18M3 12h18M3 18h18',
  target:'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0ZM12 2v4m0 12v4M2 12h4m12 0h4m-9-10a1 1 0 1 1-2 0 1 1 0 0 1 2 0',
};
export const icon=(name,size=18)=>`<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${name==="dots"?4:1.75}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
export function button(action, label, cls="", attrs=""){
  return `<button type="button" data-do="${action}" class="${cls}" ${attrs}>${label}</button>`;
}
export const btnIcon=(action,kind,title,attrs="")=>button(action,icon(kind),"square",`title="${esc(title)}" aria-label="${esc(title)}" ${attrs}`);
export const productName="剧本杀 Agent";
export const brand=()=>button("home",'<img src="/assets/eye.svg" width="36" height="36" alt=""><b>剧本杀 <span lang="en">Agent</span></b>',"brand",`aria-label="${productName}，返回选本"`);
export const cover=c=>c.id==="takeout"?"/takeout.svg":["awakening","after_applause","weigh_house","july21"].includes(c.id)?`/assets/${c.id}.png`:"/assets/eye.svg";
export function avatar(name,roles,size=""){
  const i=Object.keys(roles).indexOf(name);
  return `<span class="avatar a${i%6} ${size}" aria-hidden="true">${esc([...name][0])}</span>`;
}
// Two local installations can reuse a port. Never offer another installation's
// seats, drafts or tickets. Presentation preferences stay browser-wide.
let scope="";
export function bindStorage(info){
  scope=info.group_edition?"group."+(info.service_id||"local")+".":"";
}
export const slot=k=>"zt3."+(["textSize","draftFraction"].includes(k)?"":scope)+k;
export const read=(k,d)=>{try{return JSON.parse(localStorage.getItem(slot(k)))??d}catch{return d}};
export function store(key,val){
  try{localStorage.setItem(slot(key),JSON.stringify(val));return true}
  catch{notice("浏览器未能保存，请检查本机存储空间。");return false}
}
export async function api(route,body,ticket){
  const headers={"Content-Type":"application/json","X-Table":"3"};
  if(ticket)headers.Authorization="Bearer "+ticket;
  let res;
  try{
    res=await fetch("/api/"+route,body===undefined?{}:{method:"POST",headers,body:JSON.stringify(body)});
  }catch(error){
    if(scope.startsWith("group.")||(+location.port>=19742&&+location.port<=19757))
      throw new Error("暂时连不上本机服务。请双击原试玩文件夹里的「开始游戏」，保留启动窗口，刷新后核对最后一条发言。");
    if(!["19647","19648","19649","19650","19651","19652","19653"].includes(location.port))throw error;
    // Never resend a possibly accepted move or model request.
    const launcher=location.port==="19653"?"启动新版.cmd":location.port==="19647"?"启动游戏.cmd":"继续旧局"+location.port+".cmd";
    throw new Error("暂时连不上本机服务。请双击 v4 文件夹里的「"+launcher+"」，回到本页刷新，核对最后一条发言再继续。");
  }
  const data=await res.json();
  if(!res.ok)throw new Error(data.error||"请求未完成，请刷新进度。");
  return data;
}
let toastTimer;
export function notice(text,delay=3800){
  const el=$("#modal").open?$("#dialogNotice"):$("#toast");
  $("#toast").hidden=true;
  el.textContent=text;el.hidden=false;
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,delay);
}
export function modal(title,html,kind=""){
  const el=$("#modal");
  el.className=kind;
  el.innerHTML=`<div class="dialogBar"><h2 id="dialogTitle">${esc(title)}</h2>${btnIcon("dismiss","close","关闭")}</div><div id="dialogNotice" role="alert" hidden></div>${html}`;
  if(!el.open)el.showModal();
  $("#toast").hidden=true;
  el.scrollTop=0;
}
export const dismiss=()=>$("#modal").close();
export const pick=(value,now)=>value===now?"active":"";
export const option=(name,value,current)=>`<option value="${esc(value)}" ${current===value?"selected":""}>${esc(name)}</option>`;
export const tag=(str)=>`<span class="mono">${esc(str)}</span>`;
export const snippet=(text,n=50)=>text.length>n?text.slice(0,n)+"…":text;
