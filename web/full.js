import {button,esc,icon,modal} from "./ui.js";

export const full=s=>s?.case?.response==="reconstruction-v1";
export const sheets=s=>full(s)||s?.case?.response==="role-sheet-v1";
const published=s=>s.materials.filter(p=>p.section);
export function revealLink(s){
  if(!full(s)||s.stage!==2||s.phase!=="talk")return "";
  const n=published(s).length;
  return button("stages",icon("rewind",15)+(n===4?"回看复盘":"阶段复盘"),"link checkpointLink");
}
const warning="会向全桌和 AI 玩家公开本段的推理过程，揭晓当前轮次的部分答案和真相。每段涉及多个问题，可能提前揭开还没讨论到的内容。公开后无法撤回。";
export function stages(s,ui,selected){
  const rows=published(s),next=rows.length+1;
  const row=rows.find(r=>r.section===selected);
  if(row){
    modal("阶段复盘 · 第 "+row.section+" 段",`<div class="dialogBody">
      <div class="kicker">全桌已收到 · ${esc(row.ref)}</div>
      ${ui.predictions[row.section]?.trim()?`<div class="prediction"><b>我当时的判断 · 仅自己可见</b><p class="pre">${esc(ui.predictions[row.section])}</p></div>`:""}
      <p class="pre">${esc(row.text)}</p>
      <div class="dialogFoot">${button("stages","复盘目录","soft")}${button("dismiss","继续讨论","primary")}</div></div>`);
    return;
  }
  modal("第二轮 · 阶段复盘",`<div class="dialogBody">
    <p>可以继续自由讨论，直接交卷。前四段可按顺序逐段复盘，随时可以停。第五段和完整时间线留到结案。</p>
    ${rows.length?`<div class="checkpointList">${rows.map(r=>button("readSection","第 "+r.section+" 段 · 已公开 "+icon("right",14),"soft",`data-n="${r.section}"`)).join("")}</div>`:""}
    ${s.actions.includes("checkpoint")?`<section class="spoiler"><strong>第 ${next} 段 · 含剧透</strong><p>${warning}</p></section>
      <div class="privatePreview">${button("previewSection",icon("lock",14)+"先看本段问题（含提示，仅自己）","link",`data-n="${next}"`)}<div role="status"></div></div>
      <label for="prediction">揭晓前记下我的判断（选填，仅保存在本机）</label>
      <textarea id="prediction" data-section="${next}" maxlength="1400" rows="3" placeholder="我现在最有把握的是……">${esc(ui.predictions[next]||"")}</textarea>
      <div class="dialogFoot">${button("dismiss","继续讨论","soft")}${button("confirmSection","准备公开第 "+next+" 段","primary",`data-n="${next}"`)}</div>`:
      `<div class="dialogFoot">${button("dismiss","继续讨论","primary")}</div>`}
    </div>`);
}
export function confirmSection(n){
  modal("确认向全桌公开第 "+n+" 段？",`<div class="dialogBody">
    <p>${warning}</p><p>你的私人笔记不会发给其他人。揭晓后仍可继续讨论。</p>
    <div class="dialogFoot">${button("dismiss","暂不公开","soft")}${button("revealSection","确认公开本段答案","primary",`data-n="${n}"`)}</div>
    </div>`);
}

export function answerSheet(s,ui){
  modal("封存判断 · 三问还原",`<div class="dialogBody">
    <p>写下你自己的判断和依据。至少答一题，拿不准的地方可以留空。返回讨论会保留草稿。</p>
    ${s.options.map((title,i)=>`<label for="answer${i}">${esc(title)}</label>
      <textarea id="answer${i}" data-answer="${i}" rows="${i?3:5}" maxlength="1400">${esc(ui.answers[i]||"")}</textarea>`).join("")}
    <p class="muted">${s.mode==="live"?"其余玩家各自交卷，互相看不到答卷。":"演练只记录你的答卷。"}提交后无法继续讨论，收齐后揭晓本局还原。</p>
    <div class="dialogFoot">${button("dismiss","再想想","soft")}${button("commitVote","提交判断"+icon("ballot"),"primary")}</div></div>`);
}

export function compareSheets(s){
  const count=published(s).length;
  return `<p class="muted">${!full(s)?"展开每一问，对照收卷前各自掌握的情况。":count?"交卷前已向全桌公开了第二轮前 "+count+" 段复盘。":"第二轮交卷前未公开阶段答案。"}</p>
  ${s.options.map((q,i)=>`<details class="sheetAnswers"><summary>${esc(q)}</summary>
    ${s.result.votes.map(v=>`<h4>${v.seat===s.human?"我 · ":""}${esc(v.seat)}${full(s)?"的手机":""}</h4><p class="pre">${esc(v.answers[i]||"未作答")}</p>`).join("")}</details>`).join("")}`;
}
export function chapters(s){
  const n=published(s).length;
  return s.result.answer.chapters.map((ch,i)=>`<details class="chapter"><summary>${esc(ch.title)}${i>0&&i<=n?" · 已公开":""}</summary>
      <small>${esc(ch.ref)}</small><p class="pre">${esc(ch.text)}</p></details>`).join("")+"<h3>完整故事时间线</h3>";
}
