// Display only control names. Opening a tip never looks up a page or takes a turn.
import {button,esc,icon,modal} from "./ui.js";

function tips(s){
  const phone=s.case.id==="july21", talk=s.phase==="talk";
  const scan=s.materials.some(p=>p.scan&&p.text);
  const names=talk?Object.keys(s.spellings||{}).length:
    s.mode==="live"&&["takeout","awakening","july21"].includes(s.case.id);
  const copy=["copy","复制本页","在页顶复制全文，不会发送。"];
  const pair=["layers","拼接黑条","讨论时从手册补看，仅自己可见，关闭恢复遮挡。"];
  const compact=["expand","紧凑阅读","在聊天区上方切换，一屏多看几句。"];
  const invite=["people","试试拼音","名字难打？输拼音也能点名。"];
  const listen=s.mode==="practice"
    ?["play","看示例","在全桌讨论时播放预写台词。"]
    :["play","听他们聊","没想好说什么？让同桌先聊。"];
  const quote=["quote","回复与引用","「回复」请原作者接话。选中文字再点「引用选段」，不指定谁回答。"];
  const notes=["save","收藏原话","点发言旁的书签，回到手册的「笔记」就能找到原话。"];
  const book=["book","翻看手册","从手册切换角色本、线索和笔记。点页码旁的放大键可大字阅读。"];
  const materials=[copy];
  if(scan)materials.push(["book","看清原图",phone?"点截图放大。切到「文字版」就能选中原文。":"点原页放大，用「文字」或「对照」核对转写。"]);
  else materials.push(book);
  if(phone){
    if(!talk||s.can_stitch)materials.push(pair);
    if(!talk||s.materials.some(p=>p.exchange))materials.push(["reply","请对照","部分聊天页可把原文和对照请求放入草稿，确认后再发。"]);
    materials.push(["layers","查看两页拼接","双方贴出对应原文后，点消息下方的按钮，只拼已贴出的内容。"]);
    if(!talk||s.materials.some(p=>p.owner===s.human&&p.text?.startsWith("〔朋友圈")))
      materials.push(["forward","分享朋友圈","「分享整页」和「引用选段」都会先把内容放进草稿。"]);
  }else if(s.case.id==="awakening"){
    materials.push(["time","时间线","切到手册的「时间线」，点时间回看对应原文。"]);
  }
  const chat=[["play",listen[1],"全桌讨论时点输入框下方的按钮。只想听一位就点「接一句」。"],quote];
  if(names)chat.push(["people",invite[1],"输入拼音点名，也可点输入框上方的按钮选人。右侧会预览谁先答。"]);
  chat.push(["mic","语音输入","点麦克风听写，修改草稿后再发送。浏览器可能联网识别。"],
    ["lock","私聊","点聊天区上方的名字，只和那一位说话。各频道分别保存草稿。"]);
  if(s.host&&s.coaching)chat.push(["chat","帮我试推","私下向主持人说出猜想，点回复下的「帮我试推」核对。"]);
  const tools=[["expand",compact[1],"在聊天区上方收起目标，放宽气泡。再点一次或按 Esc 退出。"],
    ["grip","调整大小","右上角调字号。拖动输入框上沿改变高度，双击上沿复原。"],
    notes,["search","查找原话","点聊天区的放大镜，按关键词、发言人或频道查找。"],
    ["report","留反馈","点发言旁的小旗标记这一句。右上角的小旗记录整局感受，归档前记得保存。"]];
  const highlights=[copy,phone?pair:names?invite:quote,listen,compact];
  return {highlights,groups:[["读本与线索",materials],["和同桌讨论",chat],["阅读与回看",tools]]};
}

function item([symbol,title,body]){
  return `<li>${icon(symbol,16)}<div><b>${esc(title)}</b>${esc(body)}</div></li>`;
}

export function starter(s,ui){
  const {highlights}=tips(s);
  return `<section class="starter" aria-label="新手指引">
    <div class="starterTop">
      ${button("toggleGuide",icon("compass",18)+'新手指引'+icon("down",14)+'<span>'+(ui.guideFolded?"展开":"收起")+'</span>',"starterToggle",
        `aria-controls="firstSteps" aria-expanded="${!ui.guideFolded}"`)}
      ${button("chatTips","全部技巧"+icon("right",14),"allTips",'aria-haspopup="dialog"')}
    </div>
    <ul id="firstSteps" class="tipList" ${ui.guideFolded?"hidden":""}>${highlights.map(item).join("")}</ul>
  </section>`;
}

export function toggleGuide(el,ui){
  const folded=ui.guideFolded=!ui.guideFolded;
  el.setAttribute("aria-expanded",String(!folded));
  el.querySelector("span").textContent=folded?"展开":"收起";
  document.getElementById("firstSteps").hidden=folded;
}

export function showTips(s){
  const {groups}=tips(s);
  modal("新手指引",`<div class="dialogBody">
    ${groups.map(([title,items])=>`<section><h3>${title}</h3><ul class="tipList">${items.map(item).join("")}</ul></section>`).join("")}
    ${button("help","查看本局玩法与规则"+icon("right",14),"link")}
  </div>`,"guideDialog");
}
