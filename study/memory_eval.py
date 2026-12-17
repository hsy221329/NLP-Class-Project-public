"""Replay the evidence attribution benchmark with the 80 saved model replies."""
import json
from pathlib import Path
from statistics import mean

from .next_turn import CASES, prepare_scene

GROUPS = {"full": "完整历史", "recent": "最近四条", "early": "旧笔记", "current": "当前笔记"}


def check_case(key, case):
    inputs = case["inputs"]
    first, followup = (int(n) - 1 for n in key)
    if case["kind"] != CASES[first] or set(inputs) != set(case["answers"]) or set(inputs) != set(GROUPS):
        raise ValueError(f"{key} 条件不全")
    history = inputs["full"]["对话"]
    if len(history) != 18:
        raise ValueError(f"{key} 对话长度不符")
    # Recreate the two note policies with the same initial utterances and update.
    for group, version in (("early", "leads-v6"), ("current", "seat-v21")):
        packet = prepare_scene(first, version, topic=(first + 2 * followup) % 5,
                               team=(first + followup) % 3)["packet"]
        original = [[m["actor"], m["text"]] for m in packet["history"][:4]]
        notes = [{k: n[k] for k in ("prior", "status")} for n in packet["notes"]]
        if history[:4] != original or inputs[group]["旧笔记"] != notes:
            raise ValueError(f"{key} {group} 与实验记录不符")
    for group, body in inputs.items():
        expected = history if group == "full" else history[-4:]
        if body["对话"] != expected or (group in ("recent", "full") and body["旧笔记"]):
            raise ValueError(f"{key} 历史窗口不符")


def main():
    data = json.loads(Path(__file__).with_name("memory_answers.json").read_text(encoding="utf-8"))
    cases = data["cases"]
    if set(cases) != {f"{i}{j}" for i in range(1, 6) for j in range(1, 5)}:
        raise ValueError("需要完整的 20 组场景")
    for key, case in cases.items():
        check_case(key, case)
    print(data["model"], "离线复核，完整名单命中数 / 总数，回答不足次数，平均材料字符数")
    for group, label in GROUPS.items():
        hits = unknown = 0
        lengths = []
        for case in cases.values():
            answer = case["answers"][group].strip().rstrip("。")
            names = [] if answer == "无人" else answer.split("、")
            hits += sorted(names) == sorted(case["gold"])
            unknown += answer == "不足"
            lengths.append(len(json.dumps(case["inputs"][group], ensure_ascii=False, separators=(",", ":"))))
        print(label, f"{hits}/{len(cases)}", unknown, f"{mean(lengths):.1f}")


if __name__ == "__main__":
    main()
