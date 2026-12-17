"""Course checks on supplied, non-private data. No network or saved games required."""
from . import next_turn
from .request_cases import WHOLE, OTHER, MORE_WHOLE, MORE_OTHER
from tabletop.agent import exhibits, situation


def attachment(positive,negative,version):
    def count(items):
        return sum(exhibits.whole_request(q,"小梦",reading=version) for q in items)
    tp,fp=count(positive),count(negative)
    return dict(tp=tp,fp=fp,fn=len(positive)-tp,tn=len(negative)-fp,
                f1=round(2*tp/(len(positive)+tp+fp),3))


def main():
    print("同一位玩家刚引用唯一可发的聊天页。TP 为可以自动出示且被识别，FP 为误触发。")
    for label,pos,neg in (("旧回归",WHOLE,OTHER),("补充回归",MORE_WHOLE,MORE_OTHER)):
        for version in (exhibits.READING_V2,exhibits.READING_VERSION):
            print(label,version,attachment(pos,neg,version))
    print("固定私记提案，改变来源。同一对话在各策略下逐字不变。")
    tally=next_turn.experiment((*next_turn.VERSIONS,situation.DEFAULT))
    for version,c in tally.items():
        print(version,"误结",c["误结"],"/",c["应拒"],"漏记",c["漏记"],"/",c["应收"])
    print("开发回归和模板干预只测流程，无法推算真人满意度或模型推理准确率。")


if __name__=="__main__":
    main()
