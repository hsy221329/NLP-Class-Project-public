// A typed quotation is only a suggestion in the composer. The game receives
// the same visible message id and seat as it would from the reply button.
export function quotedFollowup(s,text){
  const line=text.trim();
  const match=/^(?:那|所以)?(?:什么叫(?:做)?|啥叫|你(?:刚才)?说的?)\s*(?:“([^”]+)”|「([^」]+)」|"([^"]+)"|『([^』]+)』)\s*(.*)$/su.exec(line);
  if(!match)return null;
  const normalize=str=>str.replace(/[\s，,。！？!?、；;：:…]+/gu,"");
  const part=normalize(match[1]||match[2]||match[3]||match[4]);
  // Do not redirect a group discussion, an @mention, or a quote of a short name.
  const rest=normalize(match[5]);
  const clarify=/^(?:是?(?:什么|啥)意思|(?:你们?|你俩)?(?:当时)?是?怎么说的?|能解释一下吗)?[啊呀呢嘛吧]*$/u;
  if(Array.from(part).length<6||!clarify.test(rest))return null;
  if(!rest&&/^(?:那|所以)?你/.test(line))return null;
  const lines=s.messages.filter(m=>!m.peer&&m.stage===s.stage);
  const last=lines.at(-1);
  if(!last||last.actor===s.human||!normalize(last.text).includes(part))return null;
  return lines.some(m=>m.actor!==last.actor&&normalize(m.text).includes(part))?null:last;
}

// Preview only. The server rebuilds the actual queue from the unchanged
// question; browser_address312.cjs compares this preview with invites-v4.
const directRequest=/^(?:你们|你俩|两位|二位|请|能不能|能否|可以|怎么看|能.+吗|(?:各自|分别|各|一人|一起|轮流|先|来|都)?(?:说说|讲讲|看看|说一|讲一|说下|讲下|查一|对一|核对|帮我|回答一下|(?:说|给|提|列|发|写)[个份一两三下]))/u;
const pluralRequest=/(?:^|[。！？!?\n，,：:；;])\s*(?:请|麻烦|请问|能不能请|能否请)\s*(?:你们|你俩|两位|二位|各自|各位|各说|分别|每人|一人)/u;
const question=/谁|哪里|哪儿|多少|[么吗呢？?]|几点|哪段|怎么|有没有|能否/u;
const ask=/(?:能不能|能否|可以|可不可以|能|那|再|先|要不|我想|我想要)?(?:请问|请|麻烦|让|有请)|(?:我(?:上一?[句条]|刚才|刚刚)?(?:是|是在|想|要|在)?|这句|上句|是)问(?:的)?(?:是)?|问的是|问一下/u;
const join=/(?:\s*(?:、|，|,|和|跟|与|还有|以及|及|&|＋|\+)\s*|\s+)/u;

function jointAddress(names,words){
  const seat=new RegExp("(?:"+names.map(n=>n.replace(/[{}$.*+?^()|[\]\\]/gu,"\\$&")).join("|")+")","gu");
  const call=new RegExp("(?:^|[，,。！!？?；;：:\\s])("+ask.source+")?\\s*("+seat.source+"(?:"+join.source+seat.source+")+)","gu");
  let result;
  for(const m of words.matchAll(call)){
    const [,prefix="",list]=m,seats=[...new Set(list.match(seat))];
    if(seats.length<2)continue;
    const tail=words.slice(m.index+m[0].length),rest=tail.replace(/^[，,：: \t\n]+/u,"");
    const opened=!words.slice(0,m.index).trim()&&/^\s*[,，：:]/u.test(tail);
    const each=opened&&!prefix&&/^(?:各自|分别)/u.test(rest)&&question.test(rest);
    const directive=/(?:请|麻烦|让)$/u.test(prefix)&&!rest.startsWith("的");
    const bare=/^(?:那边|本人)?[啊呀呢啦哦吧，,。？！!?\s]*(?:不是你[了啊。！!]*)?$/u.test(tail);
    if(directive||directRequest.test(rest)||bare||each||(opened&&pluralRequest.test(rest)))result=seats;
  }
  return result;
}

// A reply supplies a default respondent. The quoted message remains the
// anchor even when the player calls on someone else to comment on it.
// Only interpret explicit forms of address, never mentions inside evidence.
function addressees(s,draft){
  const names=Object.keys(s.case.roles).filter(n=>n!==s.human).sort((a,b)=>b.length-a.length);
  const words=draft.split("〔聊天〕",1)[0].replace(/^[ \t]*(?:〔[^〕\n]+〕|>).*$/gmu,"")
    .replace(/“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"|『[^』]*』/gu,"…").trim();
  const tagged=new Set();
  for(const match of words.matchAll(/[@＠]\s*/gu)){
    const name=names.find(n=>words.startsWith(n,match.index+match[0].length));
    if(name)tagged.add(name);
  }
  if(tagged.size)return [...tagged];
  const group=jointAddress(names,words);
  if(group)return group;
  const head=words.replace(/^(?:请问|请|麻烦|问一下|我(?:想)?问(?:的是)?)\s*/u,"");
  const first=names.find(n=>head.startsWith(n));
  if(!first)return [];
  const tail=head.slice(first.length);
  if(!tail&&head!==words)return [first];
  return /^(?:[，,：:\s！？!?]|你(?!们)|呢|来说|来答|回答|说说|怎么看|能不能|帮忙)/u.test(tail)?[first]:[];
}

export function outgoing(s,ui,draft,line,preview){
  // The key is channel-scoped (different private chats can both have W1).
  // Refuse a stale reply rather than accidentally sending it to the table.
  if(ui.quote?.key&&(!line||line.key!==ui.quote.key||ui.quote.stage!==s.stage))return null;
  const direct=!!line&&ui.quote.mode!=="cite";
  if(direct&&(line.actor===s.human||(ui.room&&line.actor!==ui.room)))return null;
  const manual=ui.target||(direct&&ui.quote.manual);
  const called=!ui.room&&!manual?(preview??(direct?addressees(s,draft):[])):[];
  const group=called.length>1;
  const target=ui.room||group?"":manual||(direct?(called[0]||line.actor):"");
  return {text:draft.trim(),draft,peer:ui.room,quote:line?.id||"",target,
    cite:line&&!direct?(ui.quote.cite||{}):undefined,
    replies:group&&direct?Math.max(1,ui.auto):ui.room||direct?1:ui.auto,reference:ui.quote,
    respondents:group?called.join("、"):ui.room||target};
}

// One contiguous range inside a single saved speech or record. DOM offsets
// are UTF-16, while the game and the diagnostic replayer count code points.
export function selectionTool(reference){
  const action=document.createElement("button");
  action.id="quoteSelection";
  action.type="button";
  action.dataset.do="cite";
  action.textContent="引用选段";
  action.title="引用选中文字，接话人由你另选";
  action.hidden=true;
  document.body.append(action);
  let current;
  function read(){
    const selection=document.getSelection();
    if(!selection?.rangeCount||selection.isCollapsed)return;
    const range=selection.getRangeAt(0);
    const node=range.startContainer;
    const block=(node.nodeType===1?node:node.parentElement)?.closest(".quoteSource");
    const article=block?.closest(".msg[data-message]");
    if(!article?.querySelector("[data-do=cite]")||!block.contains(range.endContainer))return;
    const line=reference(article.dataset.message);
    const text=range.toString();
    if(!line||!text.trim())return;
    const before=range.cloneRange();
    before.selectNodeContents(block);
    before.setEnd(node,range.startOffset);
    const i=Number(block.dataset.offset)+before.toString().length;
    if(!Number.isInteger(i)||i<0||!line.text.startsWith(text,i))return;
    const rect=range.getBoundingClientRect();
    if(rect.bottom<0||rect.top>innerHeight||!rect.width)return;
    return {key:line.key,rect,cite:{start:Array.from(line.text.slice(0,i)).length,text}};
  }
  function place(){
    current=read();
    action.hidden=!current;
    if(!current)return;
    const {rect,key}=current;
    action.dataset.key=key;
    const x=rect.left+(rect.width-action.offsetWidth)/2;
    const y=rect.top-action.offsetHeight-6;
    action.style.left=Math.max(6,Math.min(innerWidth-action.offsetWidth-6,x))+"px";
    action.style.top=Math.max(6,y>=6?y:Math.min(innerHeight-action.offsetHeight-6,rect.bottom+6))+"px";
  }
  document.addEventListener("selectionchange",place);
  document.addEventListener("scroll",()=>{if(current)place()},true);
  window.addEventListener("resize",()=>{if(current)place()});
  // Clicking either the toolbar quote or the floating action preserves selection.
  document.addEventListener("pointerdown",e=>{
    if(current&&e.target.closest("[data-do=cite]")?.dataset.key===current.key)e.preventDefault();
  });
  return key=>current?.key===key?current.cite:undefined;
}
