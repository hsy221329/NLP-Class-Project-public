import {$,icon,notice} from "./ui.js";

// Dictation only edits the current draft. Never queue a message, change its
// audience, send audio to the game, or reuse stale browser callbacks.
let active=null;
const fallback="也可点输入框，用系统听写或键盘输入。";
const errors={
  "not-allowed":"麦克风权限未开启，请检查浏览器的网站权限。",
  "service-not-allowed":"浏览器未允许语音识别。",
  "audio-capture":"未能打开麦克风，请检查输入设备。",
  "no-speech":"没听清，请再试一次。",
  network:"浏览器无法连接语音识别服务。",
  "language-not-supported":"浏览器暂不支持中文听写。"
};
function display(session,message){
  const {button,status}=session;
  button.setAttribute("aria-pressed",String(active===session));
  button.title=active===session?"结束听写，转为草稿":"语音输入 · 浏览器可能联网识别，转写后自行发送";
  button.setAttribute("aria-label",active===session?"结束听写":"语音输入");
  button.innerHTML=icon(active===session?"stop":"mic",19);
  status.textContent=message;
  status.hidden=!message;
}
function close(session,warning=""){
  if(active!==session)return;
  active=null;
  clearTimeout(session.timer);
  display(session,"");
  if(warning)notice(warning,4800);
}
export function cancelSpeech(){
  const session=active;
  if(!session)return;
  close(session);
  try{session.recognition.abort()}catch{}
}
export function dictating(){return !!active}
export function dictate(button){
  if(active){
    const session=active;
    if(session.stopping){cancelSpeech();return}
    session.stopping=true;
    display(session,"正在转写，再点可取消");
    session.timer=setTimeout(()=>{if(active===session){cancelSpeech();notice("转写超时，原草稿已保留。")}},8000);
    try{session.recognition.stop()}catch{cancelSpeech()}
    return;
  }
  const API=window.SpeechRecognition||window.webkitSpeechRecognition;
  const draft=$("#draft"),status=$("#dictationStatus");
  if(!draft||!status)return;
  if(!API){notice("当前浏览器不支持语音识别。"+fallback,5000);return}
  try{
    const recognition=new API();
    const session={recognition,button,status};
    active=session;
    recognition.lang="zh-CN";
    recognition.interimResults=true;
    recognition.continuous=false;
    display(session,"等待麦克风，浏览器可能联网识别");
    recognition.onstart=()=>{
      if(active===session&&!session.stopping)display(session,"正在听，停顿或点停键结束 · Esc 取消");
    };
    recognition.onresult=e=>{
      if(active!==session||draft!==$("#draft")||!draft.isConnected)return;
      const results=Array.from(e.results);
      const words=results.map(x=>x[0].transcript).join("").trim();
      if(!results.length||!words)return;
      if(!results.every(r=>r.isFinal)){status.textContent=words;return}
      close(session);
      try{recognition.stop()}catch{}
      if(draft.value.length+words.length>draft.maxLength){
        notice("草稿放不下这段语音，原文已保留。请分段听写。",5000);return;
      }
      const at=draft.value.length;
      draft.setRangeText(words,at,at,"end");
      draft.dispatchEvent(new Event("input",{bubbles:true}));
      draft.focus({preventScroll:true});
      draft.scrollTop=draft.scrollHeight;
    };
    recognition.onerror=e=>close(session,(errors[e.error]||"听写未完成。")+fallback);
    recognition.onend=()=>close(session,"没有收到完整转写，草稿未变。");
    recognition.start();
  }catch{
    cancelSpeech();notice("无法开始语音输入。"+fallback);
  }
}
window.addEventListener("pagehide",cancelSpeech);
document.addEventListener("visibilitychange",()=>{if(document.hidden)cancelSpeech()});
