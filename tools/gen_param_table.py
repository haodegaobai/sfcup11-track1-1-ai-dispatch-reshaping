# -*- coding: utf-8 -*-
"""
从 sim/params.py 生成 docs/参数取值决策表.md
用法: python tools/gen_param_table.py
纪律: 决策表是派生文件，不要手改；要改参数请改 params.py 后重跑本脚本。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))

import params as PP  # noqa: E402

GROUP = {
    "scene": "§一 末端调度场景",
    "cur": "§二 现状调度规则（构造现状模拟）",
    "ai": "§三 AI 智能体能力（重塑后流程）",
    "anom": "§四 异常场景",
    "metric": "§五 指标与运行设定",
}


def group_of(pid: str) -> str:
    for k, name in GROUP.items():
        if pid.startswith(k + "_"):
            return name
    return "其他"


def fmt_range(p: dict) -> str:
    if p.get("low") is None:
        return "—"
    low, high = p["low"], p["high"]
    # 只有单位是占比才按百分比渲染；早前按 low<1 判断，把 0.5–2.0 秒渲染成 50%–200%（审计 L3）
    if p.get("unit") in {"占比", "比例"}:
        return f"{low:.1%} – {high:.1%}"
    return f"{low} – {high}"


def fmt_value(p: dict) -> str:
    v = p["value"]
    if isinstance(v, float) and 0 < v < 1 and p["rule"] != "scenario_switch":
        return f"{v:.1%}" if p["id"].startswith(("anom_", "ai_accept", "ai_accuracy", "cur_engine", "cur_intervention", "metric_")) else f"{v}"
    return str(v)


RULE_CN = {
    "measured": "实测",
    "midpoint": "区间中值",
    "example_§6": "§六示例值",
    "scenario_switch": "情景开关",
    "team_set": "团队设定",
}

# 敏感性覆盖映射（真源在 sim/params.py，审计 M4：避免两处真源）
COVERAGE = PP.SENS_COVERAGE
UNCOVER_REASON = PP.SENS_UNCOVERED_REASON


def coverage_of(p: dict) -> str:
    if p.get("sens") is None:
        return "—"
    return COVERAGE.get(p["id"], "未覆盖（见表尾）")


def main() -> None:
    issues = PP.validate()
    lines: list[str] = []
    a = lines.append

    a("# 参数取值决策表（赛题1.1）")
    a("")
    a("> 本表由 `sim/params.py` **自动生成**，请勿手工编辑。改参数请改 `params.py` 后重跑：")
    a("> `python tools/gen_param_table.py`")
    a("")
    a(f"- 参数总数：**{len(PP.PARAMS)}**")
    a(f"- 其中「团队假设」：**{sum(1 for p in PP.PARAMS if p['assumption'])}** 条（论文中须逐条标注）")
    a(f"- 固定随机种子：`SEED = {PP.SEED}`；样本量：`N_TASKS = {PP.N_TASKS}`")
    a(f"- 自检结果：{'**通过**' if not issues else '**发现问题（见文末）**'}")
    a("")
    a("取值规则只有五种，不允许出现第六种：")
    a("`measured` 实测 ｜ `midpoint` 区间中值 ｜ `example_§6` §六示例值 ｜ "
      "`scenario_switch` 情景开关 ｜ `team_set` 团队设定")
    a("")

    current = None
    for p in PP.PARAMS:
        g = group_of(p["id"])
        if g != current:
            current = g
            a(f"## {g}")
            a("")
            a("| 参数 | 区间 | 取值 | 规则 | 敏感性档 | 覆盖 | 假设 | 状态 |")
            a("|---|---|---|---|---|---|---|---|")
        sens = "—" if not p.get("sens") else " / ".join(str(s) for s in p["sens"])
        a(f"| {p['name']}<br>`{p['id']}` | {fmt_range(p)} | **{fmt_value(p)}** {p['unit'] if p['unit'] != '—' else ''} "
          f"| {RULE_CN[p['rule']]} | {sens} | {coverage_of(p)} | {'是' if p['assumption'] else '否'} | {p['status']} |")
    a("")

    a("## 取值理由（逐条，论文脚注可直接引用）")
    a("")
    for p in PP.PARAMS:
        tag = "**【团队假设】** " if p["assumption"] else ""
        a(f"**{p['name']}** `{p['id']}`")
        a("")
        a(f"- 来源：{p['src']}")
        a(f"- 取值：{fmt_value(p)} {p['unit'] if p['unit'] != '—' else ''}（{RULE_CN[p['rule']]}）")
        a(f"- 理由：{tag}{p['reason']}")
        a("")

    if issues:
        a("## 自检未通过项")
        a("")
        for i in issues:
            a(f"- [ ] {i}")
        a("")

    a("## 敏感性覆盖说明")
    a("")
    a("已执行组见 `docs/敏感性分析.md`（A 准确率×采纳率、B 现状侧、C 天气、D 熔断、E 临界准确率、F 时间参数）。")
    a("下列参数带建议档位但未做独立扫描：")
    a("")
    for p in PP.PARAMS:
        if p.get("sens") and p["id"] not in COVERAGE:
            a(f"- `{p['id']}`（{p['name']}）：{UNCOVER_REASON.get(p['id'], '见参数说明')}")
    a("")

    out = ROOT / "docs" / "参数取值决策表.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"已生成: {out}")
    print(f"参数 {len(PP.PARAMS)} 条，自检 {'通过' if not issues else '有 ' + str(len(issues)) + ' 项问题'}")


if __name__ == "__main__":
    main()
