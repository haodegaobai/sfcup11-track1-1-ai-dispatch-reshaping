# -*- coding: utf-8 -*-
"""从真实 CSV 抽取日志示例行，更新 docs/日志字段规范_v2.md 的示例块，并做端到端比对。

审计 22 / 40.12：示例行必须来自实际运行产物（logs/current.csv、logs/reshaped.csv），
不得手写；同时按文档定义独立复算并重放真实 CSV，与 output/metrics.json 比对。

用法: python tools/gen_log_examples.py
"""
from __future__ import annotations

import inspect
import csv
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs"
DOC = ROOT / "docs" / "日志字段规范_v2.md"
START = "<!-- LOGSPEC_EXAMPLES:START -->"
END = "<!-- LOGSPEC_EXAMPLES:END -->"

# 固定主试验的复核任务；事件描述从日志读取。
PICKS = [
    ("current.csv", "current", 4, "match"),
    ("reshaped.csv", "reshaped", 4, "match"),
    ("reshaped.csv", "reshaped", 5, "match"),
    ("reshaped.csv", "reshaped", 15, "match"),
    ("reshaped.csv", "reshaped", 15, "anomaly"),
    ("reshaped.csv", "reshaped", 2, "match"),
]


def raw_lines(name: str) -> list[str]:
    return (LOG_DIR / name).read_text(encoding="utf-8-sig").splitlines()


def pick_line(name: str, flow: str, tid: int, stage: str) -> tuple[int, str]:
    lines = raw_lines(name)
    header = lines[0].split(",")
    i_task, i_flow, i_stage = header.index("task_id"), header.index("flow"), header.index("stage")
    for i, ln in enumerate(lines[1:], start=2):
        cols = next(csv.reader([ln]))
        if cols[i_task] == str(tid) and cols[i_flow] == flow and cols[i_stage] == stage:
            return i, ln
    raise KeyError(f"{name} 中找不到 task_id={tid}, flow={flow}, stage={stage}")


def build_block() -> str:
    out = ["| 文件 | CSV 行 | task_id | stage | owner | dur_sec | 说明 |",
           "|---|---|---|---|---|---|---|"]
    raw: list[str] = []
    for name, flow, tid, stage in PICKS:
        line_no, ln = pick_line(name, flow, tid, stage)
        cols = dict(zip(raw_lines(name)[0].split(","), next(csv.reader([ln]))))
        desc = f"{cols['boundary']}，触发 {cols['t_trigger']} → 完成 {cols['t_done']} 秒"
        if cols["is_fallback"] == "True":
            desc += f"，另计接管 {cols['fallback_handling_sec']} 秒"
        if cols["confirm_accepted"]:
            desc += "，人工采纳" if cols["confirm_accepted"] == "True" else "，否决，接管已计入"
        out.append(f"| {name} | {line_no} | {tid} | {stage} | {cols['owner']} "
                   f"| {cols['dur_sec']} | {desc} |")
        raw.append(ln)
    out += [
        "",
        "```csv",
        ",".join(raw_lines("current.csv")[0].split(",")),
        *raw,
        "```",
    ]
    return "\n".join(out)


def recompute(path: Path, flow: str) -> dict:
    """按 docs §二 的定义独立复算（不 import metrics.py）。"""
    df = pd.read_csv(path, encoding="utf-8-sig")
    m = df[(df.flow == flow) & (df.stage == "match")]
    cycle_match = ((m.t_done - m.t_trigger).sum()) / m.task_id.nunique()
    a = df[(df.flow == flow) & (df.stage == "anomaly")]
    cycle_anomaly = ((a.t_done - a.t_trigger).sum()) / a.task_id.nunique() if len(a) else None
    manual = df[(df.flow == flow) & (df.owner.isin(
        ["human", "agent+human_confirm", "human_takeover", "fallback_takeover"]))]
    intervention = manual.task_id.nunique() / df[df.flow == flow].task_id.nunique()
    auto = df[(df.flow == flow) & (df.stage == "match")
              & (((df.owner == "agent") & (df.type == "normal"))
                 | (df.owner == "fallback_takeover"))]
    fallback = (auto[auto.is_fallback].task_id.nunique() / auto.task_id.nunique()
                if len(auto) else None)
    recovery = m.t_done - m.t_trigger + m.fallback_handling_sec
    return {"match_recovery_sec": round(recovery.mean(), 3),
            "p95_match_recovery_sec": round(recovery.quantile(0.95), 3),
            "p95_cycle_anomaly_sec": round((a.t_done - a.t_trigger).quantile(0.95), 3) if len(a) else None,
            "avg_cycle_match_sec": round(cycle_match, 3),
            "avg_cycle_anomaly_sec": None if cycle_anomaly is None else round(cycle_anomaly, 3),
            "intervention_rate": round(intervention, 4),
            "fallback_rate": None if fallback is None else round(fallback, 4)}


def main() -> int:
    doc = DOC.read_text(encoding="utf-8")
    if START not in doc or END not in doc:
        print("文档缺少 LOGSPEC_EXAMPLES 标记块")
        return 1
    # 文档直接使用本次执行的函数源，杜绝另维护一份公式。
    snippet = "import pandas as pd\nfrom pathlib import Path\n\n" + inspect.getsource(recompute)
    doc, count = re.subn(r"`{3}python\n.*?`{3}", lambda _: "```python\n" + snippet + "```",
                         doc, count=1, flags=re.S)
    if not count:
        raise ValueError("缺少文档公式块")
    block = build_block()
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    doc = pattern.sub(lambda _: START + "\n" + block + "\n" + END, doc, count=1)

    metrics_path = ROOT / "output" / "metrics.json"
    if not metrics_path.exists():
        print("output/metrics.json 不存在，无法执行比对（先运行 tools/run_all.py）")
        return 1
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    ok = True
    for flow, name in (("current", "current.csv"), ("reshaped", "reshaped.csv")):
        from run_all import logspec, T, M
        tasks = T.generate()
        checked = M.compute(logspec.read_csv(LOG_DIR / name), len(tasks),
                            expected_tasks=tasks, expected_flow=flow)
        if checked != metrics[flow]:
            raise ValueError(f"{flow} 落盘日志重放结果与指标不符")
        got = recompute(LOG_DIR / name, flow)
        ref = metrics[flow]
        for k, v in got.items():
            if ref.get(k) != v:
                ok = False
                print(f"不一致 {flow}.{k}: 文档公式={v} metrics.json={ref.get(k)}")
    if ok:
        DOC.write_text(doc, encoding="utf-8", newline="\n")
        print(f"已更新示例块: {DOC}")
    print("端到端比对:", "通过（CSV 时间戳、计数、累计周期与分位数 = metrics.json）" if ok else "失败")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
