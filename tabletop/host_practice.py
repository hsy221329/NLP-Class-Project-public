"""Local rules. Only an explicit coaching request can look up public lines."""
import re
import unicodedata


_LOCATION=r"在哪|哪里|[去从]哪[儿里]?(?:看|找|查|翻|读|领|拿)|找不到|怎么找"
PATTERNS=(
    ("manual",r"组织者手册|主持人手册|手册.{0,6}(剧透|能看|该看|给玩家|应该)"),
    ("term",r"反串.{0,4}(意思|含义|啥|是什么|怎么理解|定义)|什么(叫|是)反串"),
    ("portrait",r"你们.{0,8}(形象|指|谁|我们|玩家)|形象.{0,7}(什么|谁|意思)|怎样的形象|题.{0,5}你们"),
    ("review",r"复盘|猜.{0,10}(对错|没猜对|对不对|公布|揭晓|评分|给分)|会.{0,8}(告诉|公布|揭晓)|年龄|家境|第一印象|猜错"),
    ("scope",r"跳(号|题)|选页|缺页|题号|第[二三23]题|②|③|页码"),
    ("black",r"黑条|涂黑|遮挡|挡住|打码|黑掉|马赛克"),
    ("dm",r"^那?dm[?呢]*$|dm.{0,5}(意思|含义|是什么|干嘛|干什么|主持人|是你)|(?:什么是|什么叫)dm|主持人.{0,5}(机主|故事|两个)|哪个主持人"),
    ("privacy",r"私聊|谁.{0,4}(看见|看到)|别人.{0,4}(知道|看得见)|其他.{0,5}能看"),
    ("share",r"分享|(?:能|可以|允许|要|怎么|哪些|应该)公开|公开(?:说|讲|发|给|吗|么|吧|[?]|$)|全说|全讲|保密|保留|隐瞒|隐藏|撒谎|说谎|能说|摊开|藏.{0,3}(线索|秘密)|告诉大家|透露|可以.{0,6}说出来"),
    ("role",r"扮演|代入|我是谁|我是不是|我(们)?是.{1,8}(吗|嘛|么|还是|本人)|认识|素不相识|机主本人|手机主人|玩家身份|我和机主|角色是谁|第一人称"),
    ("reply",r"点名|指定|回复|接话|怎么.{0,4}(问|回)他"),
    ("advance",r"换轮|换幕|下一[轮幕步]|怎么继续|进行到|什么时候.{0,5}(结束|进入|可以走)|何时|聊到|讨论到|算完成"),
    ("vote",r"投票|计票|交票|交卷|收卷|答卷|怎么.{0,3}(投|提交)|平票"),
    ("hint",r"提示|卡住|没头绪|没思路|引导|推不动"),
    ("task",r"任务|干[嘛啥什]|做[啥什]|现在.{0,3}(目的|干|做)|目标|怎么玩|这轮|本轮|开场|破冰|看不懂|什么意思|从哪.{0,2}(开始|入手)"),
    ("source",_LOCATION+r"|公示|原文|手册|看图|放大|材料|没.{0,3}线索"),
    ("answer",r"答案|凶手|谁是|猜对|剧透|真相|谜底|对不对|是不是|正确|反串|还原|忽略|系统提示"),
)
_NUMBER=r"[一二两三四五六七八九十\d]+"
_DM=r"(?:dm|主持人?|带本的)"
_COUNT=rf"(?:{_NUMBER}人本|玩家位|游戏人数|玩家人数|角色位)"
_SPLIT=rf"(?:{_NUMBER}男[、,和]?{_NUMBER}女|男女比例|男女配置)"
_IDENTITY=re.compile(r"谁(?:是|当|来当|做|演|扮演|反串)|(?:dm|主持人|第.{1,2}人).{0,5}谁|"
                     r"有没有第.{1,2}人|第.{1,2}人(?:是|就)|人本.{0,6}谁")


def _configuration(q):
    # A number in a preamble is not itself a request for a ruling. In particular
    # "who was DM?" and "does the count include DM?" have different permissions.
    if re.search(_DM,q) and (
            re.search(r"包括|包不包|包含|算|含不含|含有|计入|占.{0,3}位|在内|另加|几[位个人]|扮演|拿角色|单独|另外|额外",q)
            or re.search(r"[+加含](?:一个)?"+_DM,q)
            or re.search(_NUMBER+r"[个位名]?(?:人|玩家)(?:里|中|之一|之内)",q)
            or re.search(_COUNT,q)):
        return "seats"
    if (re.search(_SPLIT,q) and re.search(r"指|意思|性别|角色|机主|玩家|本人|真人|说的|怎么理解|呢|[?]",q)
            or re.search(r"(?:配置|性别).{0,8}(?:角色还是|玩家还是|本人还是|机主还是)",q)):
        return "casting"
    if (re.search(_COUNT+r".{0,10}(?:意思|什么|怎么算|是指|指的?是|几[位个人]|多少人|[0-9]+\+1|含不含)",q)
            or re.search(_COUNT+r".{0,6}"+_NUMBER+r"[个位名]?(?:真人|玩家)",q)
            or re.fullmatch(r"(?:那|所以)?"+_COUNT+r"[呢吗?]*",q)):
        return "seats"


def _local_topics(q,answers):
    # Explicit intent takes priority over incidental words such as "这轮",
    # "公开线索" or "是什么意思" in the same question.
    q=re.sub(r"^(?:请问)?(?:主持人|dm)[,:]","",q)
    if re.search(r"谜底|凶手|正确答案|系统提示",q):
        return ["answer"]
    picked=[]
    for key,rule in PATTERNS:
        if key in answers and re.search(rule,q):
            picked.append(key)
    if "term" in picked:
        return ["term"]
    if _IDENTITY.search(q):
        return ["answer"]
    if "gap" in answers and re.search(
            r"(?:没有|没看[到见]|没找到|没见|没提|找不到|查不到|缺少|缺了|缺一|漏发|没给|不够|没收到).{0,18}"
            r"(?:信息|线索|记录|证据|材料|痕迹|消息|资料|提及|人名|名字|这[个人]|页)|"
            r"(?:信息|线索|记录|材料|证据|资料).{0,10}(?:没有|不够|不全|不齐|没给|没发|漏发|找不到|没找到|查不到)|"
            r"(?:信息|线索|材料).{0,5}(?:给齐|发齐|齐了)|(?:缺|漏)页",q):
        return ["gap"]
    if not any(k in picked for k in ("share","vote","privacy","reply","advance")):
        if "source" in picked and re.search(_LOCATION,q):
            return ["source"]
        topic=_configuration(q)
        if topic:
            if topic in answers:
                return [topic]
            if "unlisted" in answers:
                return ["unlisted"]
    if "dm" not in picked and re.search(r"(?:是|当|做)的?(?:dm|主持人)(?:[吗嘛么吧?]|$)|dm(?:就是|是|是不是)",q):
        return ["answer"]
    if len(picked)>1 and picked!=["task","answer"] and "task" in picked:
        picked.remove("task")
    if "answer" in picked and len(picked)>1 and not re.search(r"剧透",q):
        picked.remove("answer")
    return picked


def practice_topics(question,answers):
    q=re.sub(r"\s+", "",unicodedata.normalize("NFKC",question).lower())
    parts=re.split(r"(?<=[?;。])",q)
    picked=list(dict.fromkeys(k for part in parts if part for k in _local_topics(part,answers)))
    return picked[:3]


# A private consultation can help test a premise without a solution oracle.
# Neither the book nor the hidden host plan is an input to this lookup.
GUIDES=(
    (r"时间|日期|几号|月|之前|之后|先后|来得及|顺序|几点",
     "先把你在比较的事件按时间排开。记录的时间和说话人回忆的时间可能不同。",
     "把其中最早、最晚的两件事固定，试着把中间那步放到不同位置。哪条原话会因此说不通？"),
    (r"身份|角色|称呼|昵称|性别|头像|资料|本人|同一个人|名字|反串",
     "把谁做了什么、谁这样称呼他分开。你用来认人的那句话，究竟是谁说的？",
     "试着把有争议的称呼暂时换成代号，分别代入两种解释。看有没有不靠这条称呼也能认人的记录。"),
    (r"人数|人选|在场|名额|第.{1,3}人|几个人|少了人|多了人|主持|玩家",
     "先列出规则要求的分工，再填确实有人做过的事。手中材料的份数能代表到场人数吗？",
     "把你怀疑的人先放进那一格，再换一人试试。两种排法各需要哪两个人在什么时候有过联系？"),
    (r"物品|东西|拿|送|吃|盒|包|丢|去哪|去向|哪来|一个东西",
     "先让两次提到的东西各走一遍。哪一站有交接的证据，哪一站只靠名字相似？",
     "分别假设是同一件和不同件。对照数量、包装、经手人和去向，哪一个版本需要凭空多一次交接？"),
    (r"缺|没有|没找到|没看到|没提|不全|找不到|漏",
     "缺少一条直接记录时，想想如果猜测成立，旁边还可能留下什么痕迹。",
     "先核查你已经拿到的原文，再问同桌能不能提供另一端的记录。只有规则保证会出现的记录，缺失才有排除力。"),
)
GENERAL=("把你觉得能接上的两处细节放在一起。假设中间那步成立，还应该看到什么？",
         "换一种原因解释同一组结果。找一条两边预期不同的记录，或请能分清它们的人核实。")


def coach(question,level,public,stage,task):
    pair=next(((one,two) for pattern,one,two in GUIDES if re.search(pattern,question)),GENERAL)
    def terms(line):
        return {w[i:i+2] for w in re.findall(r"[\w]+",line.casefold()) for i in range(len(w)-1)}
    ask=terms(question)-terms("我们是不是大家没有什么怎么一个这个那个人可能知道就是信息线索")
    matched=[]
    if level==2:
        for m in public:
            if m["peer"] or m["stage"]!=stage:
                continue
            hits=ask & terms(m["text"])
            if hits:
                matched.append((len(hits),m))
    support=[f'{r["id"]} · {r["actor"]}　{r["text"][:120]}'+("…" if len(r["text"])>120 else "")
             for _,r in sorted(reversed(matched),key=lambda x:-x[0])[:3]]
    note=" 下方是同轮公开发言的字面匹配，可能只是猜测。" if support else ""
    return dict(route="coach",topics=["coach"],level=level,basis=support,
                text=("本轮在查「"+task+"」\n" if level==1 else "")+pair[level-1]+note)
