"""Explicit instructions in the script that restrict reading later material."""
import re


READ_GATE = re.compile(
    r"(?:(?:不要|切勿|不得|禁止|请勿|不可).{0,16}(?:翻页|翻到|翻阅|下一页|下一幕|往下读)|(?:确认|回答|完成|揭晓).{0,18}(?:之后|以后|后|才).{0,7}(?:翻页|翻开|翻到|打开下一|阅读下一))"
)

HOST_LABELS = {
    "主持人", "主持人手册", "主持人真相", "主持人专用", "主持人复盘", "主持人材料",
    "主持人专页", "主持人解答", "主持人专阅", "主持人答案", "作者真相", "案件真相",
    "复盘真相", "复盘答案", "结案真相", "真相", "谜底", "解答",
}
HOST_ACCESS = re.compile(
    r"(?:(?:仅供|只供|限|仅限|只限|仅|只)(?:由|给)?主持人(?:可见|可读|阅读|查看|查阅|阅览|翻阅|使用|掌握|知晓)?"
    r"|主持人(?:独阅|专阅|专读|专用|专属|可见|阅览|阅读)(?:部分|材料|附件|附录|内容)?)"
)
READER_ACCESS = re.compile(
    r"(?:(?:仅供|只供|只限|仅限|仅|只|限)(?:发给|送给|交给|对|给)?[^，。！？；：:]{1,30}"
    r"(?:可见|可读|可看|阅读|查看|查阅|阅览|翻阅|使用|知晓|掌握|专有|独享|专属)"
    r"|(?:私人|私密|私发|私聊|私信)(?:材料|附录|附件|内容|消息|线索|信件)?"
    r"|(?:仅发给|仅交给|仅送给|只发给|只交给)[^，。！？；：:]{1,25}"
    r"|(?:发给|给)[^，。！？；：:]{1,20}的(?:私信|私函|密信|私密线索)|[^，。！？；：:]{1,20}的私信)"
)


def classify_heading(line):
    """Return 'host', 'restricted', or None for a distribution label at a line boundary."""
    title = line.strip()
    mark = re.fullmatch(r"#{1,6}\s+(.+?)(?:\s+#+)?", title)
    if mark:
        title = mark[1].strip()
    wraps = {"【": "】", "（": "）", "[": "]", "(": ")"}
    if title[:1] in wraps:
        closer = wraps[title[0]]
        closing = title.find(closer, 1)
        if closing >= 0:
            inner = title[1:closing].strip()
            if title[closing + 1:].strip().strip("：:"):
                # Preserve inline bracketed restrictions + content for line review.
                return "restricted" if classify_heading(inner) else None
            title = inner
    title = title.rstrip("：:").strip()
    # A section's name may precede its audience qualifier. A prose sentence
    # merely mentioning the host must not become a distribution marker.
    suffix = re.fullmatch(r"([^。！？；\n【（]+?)[（【]([^（）【】]+)[）】]", title)
    if suffix:
        name = suffix[1].strip()
        if mark or re.fullmatch(r"[^，。！？；]{0,14}(?:材料|附件|附录|备注|线索|记录|补充|手记|说明|结局|答案|真相|复盘)", name):
            qualified = classify_heading(suffix[2])
            if qualified:
                return qualified
    label = re.split(r"[：:]", title, maxsplit=1)[0].strip()
    if label != title and label == "主持人":
        return None  # A named speaker in a dialogue, e.g. “主持人：请坐。”
    if label in HOST_LABELS or HOST_ACCESS.fullmatch(label):
        return "host"
    if READER_ACCESS.fullmatch(label):
        return "restricted"
    if re.fullmatch(r"主持人(?:的)?[^，。！？；：:]{0,12}(?:附录|备忘录?|手记|资料|说明|指引|备注|提示|专栏)", label):
        return "restricted"
    return None
