"""Check and retain short evidence spans privately, without judging entailment."""
from __future__ import annotations

import unicodedata


PROMPT = """
本轮只拿一个具体事实跟人交换，先挑一句相应的原话再开口。每个 units 元素现在要按这个顺序写
{"refs":["编号"], "pin":"从这些编号之一的 text 里连续照摘的短语", "text":"你愿意公开说出的台词"}
pin 是私下的取证记录，尽量取能说明主语和动作的 6 到 22 个原字。不要改写、拼接、翻译数字或省略中间字，不用标题。提问摘引发疑问的那句。推测摘依据。允许的掩饰摘你要保留或否认的事实，别把秘密顺嘴讲出来。每句都要有 pin，它不会交给听众。
只讲原文撑得住的那一点。别人说过的事，接话时用“你刚说”或人名带一下。对自己的经历，原文没说的前因后果、持续多久、谁在场、有没有人碰过，都别顺手填。具体答到被问的那一点就收住。若要推断，留一句猜测，或问一个能分清两种可能的问题。不要拿猜测当问题的前提。不要每次都追问。拿手里的一个新细节接别人，十几字也可以。不要总结案情、不用念出摘录。"""


def letters(text):
    return "".join(c for c in unicodedata.normalize("NFKC",text)
                   if not c.isspace() and not unicodedata.category(c).startswith("P"))


def locate(rows, refs, pin):
    """Positions index characters after punctuation, spacing and width normalization."""
    if not isinstance(pin,str) or len(pin)>80:
        raise ValueError("pin 需要一小段原话。")
    key=letters(pin)
    if key:
        for ref in refs:
            body=letters(rows[ref]["text"])
            start=body.find(key)
            if start>=0 and (len(key)>=4 or key==body):
                return dict(ref=ref,start=start,end=start+len(key),pin=pin)
    raise ValueError("pin 没在该句 refs 原文中找到。请连续照摘四字以上，保留原数字写法。")


def bind(view,plan,raw):
    """Only approved, already in-scope refs can support a published unit."""
    pool=list(raw["units"])
    anchors=[]
    for unit in plan["units"]:
        i=next(i for i,r in enumerate(pool)
               if unit["refs"]==r["refs"] and unit["text"]==r["text"].strip())
        anchors.append(locate(view.rows,unit["refs"],pool.pop(i).get("pin")))
    return anchors
