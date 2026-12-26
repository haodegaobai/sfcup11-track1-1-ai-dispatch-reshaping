# -*- coding: utf-8 -*-
"""一条命令跑完：全部任务 → 现状模拟 → 重塑原型 → 指标 → 填 §五 模板

用法:
    python tools/run_all.py
产出:
    logs/current.csv, logs/reshaped.csv, output/metrics.json,
    docs/五指标表.md（官方 §五 模板，已填，含日志位置）
"""
from __future__ import annotations

import json
from decimal import Decimal, localcontext, ROUND_HALF_UP
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "prototype"))

import pandas as pd                      # noqa: E402

import params as PP                      # noqa: E402
import baseline                          # noqa: E402
import agent_flow                        # noqa: E402
import logspec                           # noqa: E402
import metrics as M                      # noqa: E402
import tasks as T                        # noqa: E402


def write_csv(rows: list[dict], path: Path) -> None:
    df = pd.DataFrame(rows, columns=logspec.COLUMNS)
    df.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\r\n")


def excerpt_table(rows: list[dict], flow: str, limit: int = 6) -> list[str]:
    picks: list[tuple[int, dict]] = []
    seen: set[tuple] = set()
    rules = [
        ("engine", "match"), ("human", "match"), ("agent", "match"),
        ("fallback_takeover", "match"), ("agent+human_confirm", "match"),
        ("agent+human_confirm", "anomaly"), ("human_takeover", "anomaly"),
    ]
    for owner, stage in rules:
        for i, r in enumerate(rows):
            key = (r["owner"], r["stage"])
            if key in seen:
                continue
            if r["flow"] == flow and r["owner"] == owner and r["stage"] == stage:
                seen.add(key)
                picks.append((i + 2, r))   # +2：CSV 第1行为表头
                break
    out = ["| 日志行 | task_id | stage | type | high_value | owner | dur_sec | is_fallback | fallback_handling_sec | confirm_accepted | boundary |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for line_no, r in picks[:limit]:
        out.append(
            f"| {line_no} | {r['task_id']} | {r['stage']} | {r['type']} | {r['high_value']} | {r['owner']} "
            f"| {r['dur_sec']} | {r['is_fallback']} | {r['fallback_handling_sec']} "
            f"| {display(r['confirm_accepted'])} | {r['boundary']} |")
    return out


def display(value, fmt=""):
    if value is None:
        return "不适用"
    if fmt and isinstance(value,(float,int)) and not isinstance(value,bool):
        with localcontext() as ctx:
            ctx.rounding = ROUND_HALF_UP
            return format(Decimal(str(value)),fmt)
    return format(value,fmt)


def change(drop):
    return "不适用" if drop is None else f"{-drop:+.1f}%"


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def main() -> None:
    # 审计 24/D5：入口先强制参数自检，失败以非零状态退出
    issues = PP.validate()
    if issues:
        raise SystemExit("参数自检未通过:\n  " + "\n  ".join(issues))
    for d in ("logs", "output", "docs"):
        (ROOT / d).mkdir(exist_ok=True)

    tasks = T.generate()
    gen = T.summarize(tasks)

    cur_rows = baseline.simulate(tasks)
    new_rows = agent_flow.simulate(tasks)
    cur = M.compute(cur_rows, len(tasks), expected_tasks=tasks, expected_flow="current")
    new = M.compute(new_rows, len(tasks), expected_tasks=tasks, expected_flow="reshaped")

    write_csv(cur_rows, ROOT / "logs" / "current.csv")
    write_csv(new_rows, ROOT / "logs" / "reshaped.csv")

    imp = M.improvement(cur, new)

    result = {
        "seed": PP.SEED,
        "generated": gen,
        "current": cur,
        "reshaped": new,
        "improvement": imp,
    }
    (ROOT / "output" / "metrics.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # ---------------- 生成 §五 指标表 ----------------
    L: list[str] = []
    a = L.append
    a("# §五 验证指标表（官方模板·已填）")
    a("")
    a(f"- 生成时间：由 `tools/run_all.py` 自动生成 ｜ 种子 `{PP.SEED}` ｜ 样本 `{len(tasks)}` 单")
    a(f"- 日志：`logs/current.csv`（{len(cur_rows)} 行）、`logs/reshaped.csv`（{len(new_rows)} 行）")
    a(f"- 样本构成：常规 {gen['normal']}｜改址 {gen['addr_change']}｜无人接 {gen['no_answer']}｜"
      f"拒收 {gen['reject']}｜异常合计 {gen['anomaly']}（{display(gen['anomaly_rate'], '.1%')}）｜"
      f"高价值 {gen['high_value']}（其中注入 {gen['high_value_injected']}）")
    a("")
    a("CSV 表头占第 1 行。下表行号为首末跨度，匹配与异常交错，须先按下列条件筛选。")
    a("")
    a("- 首次匹配筛选 `stage=match`，异常筛选 `stage=anomaly`，分别取 `t_done - t_trigger` 的均值。")
    a("- 累计匹配在每条匹配行加 `fallback_handling_sec`。确认否决后的接管已含在原行。")
    a("- 人工介入筛选 `owner` 为 `human`、`agent+human_confirm`、`human_takeover` 或 `fallback_takeover`，对 `task_id` 去重。")
    a("- 主表回退分母只取重塑匹配中合资格常规自主任务（含 B5 事后回退，排除 B6 首次匹配），分子筛选 `is_fallback=True`。")
    a("")
    a("| 指标 | 官方公式 | 现状流程（团队模拟） | 重塑后（原型日志） | 变化 | 数据来源与日志位置 |")
    a("|---|---|---|---|---|---|")
    a(f"| 平均首次匹配决策周期 | Σ(完成−触发)/任务数 | **{display(cur['avg_cycle_match_sec'])} 秒** | "
      f"**{display(new['avg_cycle_match_sec'])} 秒** | {change(imp['cycle_match_drop_pct'])} | "
      f"现状 current.csv 第 {cur['log_positions']['match']}；重塑 reshaped.csv 第 {new['log_positions']['match']} |")
    a(f"| 平均决策周期（异常） | 同上（异常任务子集） | **{display(cur['avg_cycle_anomaly_sec'])} 秒** | "
      f"**{display(new['avg_cycle_anomaly_sec'])} 秒** | {change(imp['cycle_anomaly_drop_pct'])} | "
      f"现状 第 {cur['log_positions']['anomaly']}；重塑 第 {new['log_positions']['anomaly']} |")
    a(f"| 人工介入率 | (确认+接管任务数)/总任务数 | **{display(cur['intervention_rate'], '.2%')}** | "
      f"**{display(new['intervention_rate'], '.2%')}** | {change(imp['intervention_drop_pct'])} | "
      f"现状 {cur['counts']['manual_tasks']}/{cur['total_tasks']}；重塑 {new['counts']['manual_tasks']}/{new['total_tasks']} |")
    a(f"| 累计匹配周期（含回退接管） | (Σ匹配耗时+Σ回退接管)/任务数 | **{display(cur['match_recovery_sec'])} 秒** | "
      f"**{display(new['match_recovery_sec'])} 秒** | {change(imp['match_recovery_drop_pct'])} | "
      f"重塑回退接管 {new['fallback_extra_sec']:.0f} 秒计入 |")
    a(f"| 匹配含回退 P95 | 逐任务匹配耗时+回退接管，经验 95% 分位 | "
      f"{display(cur['p95_match_recovery_sec'])} 秒 | {display(new['p95_match_recovery_sec'])} 秒 | — | "
      f"长尾来自 {PP.get('ai_takeover_sec'):.0f} 秒接管 |")
    a(f"| 异常周期 P95 | 异常环节耗时，经验 95% 分位 | "
      f"{display(cur['p95_cycle_anomaly_sec'])} 秒 | {display(new['p95_cycle_anomaly_sec'])} 秒 | — | 长尾来自否决接管 |")
    a(f"| 回退率 | 回退任务数/自主执行任务数 | 不适用 | **{display(new['fallback_rate'], '.2%')}** | "
      f"上限 {PP.get('metric_fallback_cap'):.0%} | 重塑 第 {new['log_positions']['fallback']}｜"
      f"{new['counts']['fallback_tasks']}/{new['counts']['autonomous_tasks']} |")
    a(f"| 回退率上限 | 团队设定值及理由 | — | {PP.get('metric_fallback_cap'):.0%} | — | "
      f"`sim/params.py: metric_fallback_cap`（论证见参数决策表） |")
    a("")
    a("## 支撑数据（论文 §3 可直接引用）")
    a("")
    a("| 项 | 现状 | 重塑 |")
    a("|---|---|---|")
    a(f"| 匹配环节任务数（分母） | {cur['counts']['match_tasks']} | {new['counts']['match_tasks']} |")
    a(f"| 异常环节任务数（分母） | {cur['counts']['anomaly_tasks']} | {new['counts']['anomaly_tasks']} |")
    a(f"| 人工介入任务数 | {cur['counts']['manual_tasks']} | {new['counts']['manual_tasks']} |")
    a(f"| 全自主任务数（回退率分母） | — | {new['counts']['autonomous_tasks']} |")
    a(f"| 回退任务数 | — | {new['counts']['fallback_tasks']} |")
    a(f"| 人工确认次数 / 采纳次数 | — | {new['counts']['confirm_cases']} / {new['counts']['confirm_accepted']} "
      f"（采纳率 {display(new['accept_rate'], '.1%')}） |")
    a(f"| 回退额外耗时合计 | — | {new['fallback_extra_sec']:.0f} 秒 |")
    a("")
    a("## 口径说明（必须随表提交）")
    a("")
    a(f"1. **匹配周期分母 = 全部任务数**。高价值件保留匹配决策时点（坑#8），因此现状与重塑分母同为 "
      f"{len(tasks)}，可直接比较。")
    a("2. **异常周期分母 = 异常任务子集**（现状 "
      f"{cur['counts']['anomaly_tasks']} / 重塑 {new['counts']['anomaly_tasks']}）。回退转接管不并入异常周期（坑#3）。")
    a("3. **人工介入率按任务去重**：同一任务多个环节介入只计 1 次。")
    m_new = [r for r in new_rows if r["stage"] == "match"]
    agent_norm = sum(1 for r in m_new if r["owner"] == "agent" and r["type"] == "normal")
    anom_agent = sum(1 for r in m_new if r["owner"] == "agent" and r["type"] != "normal")
    hv_confirm = sum(1 for r in m_new if r["owner"] == "agent+human_confirm")
    n_auto = new["counts"]["autonomous_tasks"]
    n_fb = new["counts"]["fallback_tasks"]
    a(f"4. **回退率分母 = 匹配环节由智能体自主决策的任务**（含事后被回退的；异常单因必经人工确认不计入）。"
      f"重塑分母 {n_auto} = 常规自主 {agent_norm} + 回退接管 {n_fb}；"
      f"另有 {anom_agent} 条异常单匹配行 owner 虽为 agent，但异常单必经人工确认，不进分母；"
      f"{hv_confirm} 条高价值件为 agent+human_confirm，也不进分母。"
      f"若把异常单也计入分母，得 {n_fb}/{n_auto + anom_agent}={display(ratio(n_fb, n_auto + anom_agent), '.2%')}，"
      "仅为替换分母的算术对照，不是纠正值。")
    a(f"5. **回退额外耗时单列**：{new['fallback_extra_sec']:.0f} 秒，不并入首次匹配周期；"
      f"若并入，累计匹配周期为 {display(new['match_recovery_sec'])} 秒（{change(imp['match_recovery_drop_pct'])}）。")
    a_take = PP.get("ai_takeover_sec")
    a_rows = [r for r in new_rows if r["stage"] == "anomaly"]
    rej_rows = [r for r in a_rows if r.get("confirm_accepted") is False]
    keep_rows = [r for r in a_rows if r.get("confirm_accepted") is not False]
    sep_anom = ratio(sum(r["dur_sec"] for r in a_rows) - len(rej_rows) * a_take, len(a_rows))
    keep_anom = ratio(sum(r["dur_sec"] for r in keep_rows), len(keep_rows))
    a(f"6. **异常周期含否决接管成本**：异常环节确认被否决的 {len(rej_rows)} 单，"
      "其接管耗时计入异常周期，属对重塑侧更保守的报法；若按 B5 同口径把 "
      f"{a_take:.0f} 秒单列，异常周期为 {display(sep_anom, '.1f')} 秒；"
      f"若整行剔除否决行（分母改为 {len(keep_rows)}），剩余均值 "
      f"{sum(r['dur_sec'] for r in keep_rows):g}/{len(keep_rows)} 亦为 {display(keep_anom, '.1f')} 秒。")
    a("7. **现状介入率校验**：模拟得 "
      f"{display(cur['intervention_rate'], '.1%')}，与 §六 示例 {PP.get('cur_intervention_ref'):.0%} 的偏差为 "
      f"{display(None if cur['intervention_rate'] is None else (cur['intervention_rate'] - PP.get('cur_intervention_ref')) * 100, '+.1f')} 个百分点，仅作数量级对照。")
    a("")
    a("## 日志摘录（每类决策一行）")
    a("")
    a("### 现状 current.csv")
    L.extend(excerpt_table(cur_rows, "current", 4))
    a("")
    a("### 重塑 reshaped.csv")
    L.extend(excerpt_table(new_rows, "reshaped", 6))
    a("")

    (ROOT / "docs" / "五指标表.md").write_text("\n".join(L), encoding="utf-8", newline="\n")

    # ---------------- 控制台摘要 ----------------
    print("=" * 62)
    print(f"种子 {PP.SEED} ｜ 样本 {len(tasks)} 单 ｜ 异常 {gen['anomaly']} 单 ｜ 高价值 {gen['high_value']} 单")
    print("-" * 62)
    print("指标 ｜ 现状 ｜ 重塑 ｜ 变化")
    for title, key, fmt, delta in (
        ("首次匹配（秒）", "avg_cycle_match_sec", ".3f", "cycle_match_drop_pct"),
        ("累计匹配（秒）", "match_recovery_sec", ".3f", "match_recovery_drop_pct"),
        ("异常周期（秒）", "avg_cycle_anomaly_sec", ".3f", "cycle_anomaly_drop_pct"),
        ("人工介入率", "intervention_rate", ".2%", "intervention_drop_pct"),
    ):
        print(title, display(cur[key], fmt), display(new[key], fmt), change(imp[delta]), sep=" ｜ ")
    print("回退率", display(new["fallback_rate"], ".2%"), "上限", format(PP.get("metric_fallback_cap"), ".0%"))
    print("已生成 docs/五指标表.md、output/metrics.json、logs/*.csv")


if __name__ == "__main__":
    main()
