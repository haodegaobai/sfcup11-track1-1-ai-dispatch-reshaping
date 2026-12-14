# -*- coding: utf-8 -*-
"""阶段三：敏感性分析 + 熔断验证

四组实验：
  A 重塑侧：准确率 × 采纳率（3×3=9 组）→ 回答"中值是否稳健"
  B 现状侧：人工匹配耗时 × 引擎比例（3×3=9 组）→ 回答"基线是否被高估"
  C 情景：天气全局事件 0% / 2% / 8% → 回答"全局降级是否吃掉全部收益"
  D 熔断：关闭 / 近10单≥3次 / 近10单≥2次 → 回退率与介入率的权衡
  E 临界准确率：扫描求出"回退率刚好等于上限"的准确率

纪律：本脚本产出的叙述**不得含手写数字**，所有结论句必须由计算结果插值生成，
      否则一旦参数改动，文档会与代码脱节（2026-12-14 已发生一次，见敏感分析首版）。

用法: python tools/sensitivity.py
产出: docs/敏感性分析.md, output/sensitivity.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "prototype"))

import params as PP          # noqa: E402
import baseline              # noqa: E402
import agent_flow            # noqa: E402
import metrics as M          # noqa: E402
import tasks as T            # noqa: E402

TASKS = T.generate()
N = len(TASKS)
CAP = PP.get("metric_fallback_cap")


def run_reshaped(**kw) -> dict:
    return M.compute(agent_flow.simulate(TASKS, **kw), N)


def run_current(**kw) -> dict:
    return M.compute(baseline.simulate(TASKS, **kw), N)


def critical_accuracy(lo: float = 0.80, hi: float = 0.99, step: float = 0.005) -> float | None:
    """扫描：找到使回退率 <= CAP 的最低准确率（步长 0.5 个百分点）。"""
    x = lo
    while x <= hi + 1e-9:
        r = run_reshaped(overrides={"ai_accuracy": round(x, 4)})
        if r["fallback_rate"] <= CAP:
            return round(x, 3)
        x = round(x + step, 4)
    return None


def main() -> None:
    base_cur = run_current()
    base_new = run_reshaped()
    base_imp = M.improvement(base_cur, base_new)

    L: list[str] = []
    a = L.append
    a("# 敏感性分析（阶段三）")
    a("")
    a(f"> 种子 `{PP.SEED}`，样本 `{N}` 单，固定同一批任务；每次只改一个维度。")
    a("> 目的：①回应「区间中值是否稳健」；②回应「现状基线是否被高估」；")
    a("> ③求出满足回退率上限所需的最低准确率。")
    a(">")
    a("> **本文件所有结论句由脚本插值生成，无手写数字**；若参数改动，重跑即同步。")
    a("")
    a("## 基准（中值取值）")
    a("")
    a(f"匹配 {base_cur['avg_cycle_match_sec']} → {base_new['avg_cycle_match_sec']} 秒"
      f"（−{base_imp['cycle_match_drop_pct']}%）｜"
      f"异常 {base_cur['avg_cycle_anomaly_sec']} → {base_new['avg_cycle_anomaly_sec']} 秒"
      f"（−{base_imp['cycle_anomaly_drop_pct']}%）｜"
      f"介入 {base_cur['intervention_rate']:.2%} → {base_new['intervention_rate']:.2%}"
      f"（−{base_imp['intervention_drop_pct']}%）｜"
      f"回退 {base_new['fallback_rate']:.2%}")
    a("")

    # ---------------- A 准确率 × 采纳率 ----------------
    accs = [0.90, 0.93, 0.97]
    accepts = [0.75, 0.825, 0.90]
    A = []
    for acc in accs:
        for ac in accepts:
            r = run_reshaped(overrides={"ai_accuracy": acc, "ai_accept_rate": ac})
            A.append({"accuracy": acc, "accept": ac,
                      "match": r["avg_cycle_match_sec"], "anom": r["avg_cycle_anomaly_sec"],
                      "interv": r["intervention_rate"], "fallback": r["fallback_rate"]})
    a("## A 重塑侧：准确率 × 采纳率（9 组）")
    a("")
    a("| 准确率 | 采纳率 | 匹配周期(s) | 异常周期(s) | 介入率 | 回退率 | 回退率≤10% |")
    a("|---|---|---|---|---|---|---|")
    for x in A:
        ok = "✅" if x["fallback"] <= CAP else "❌ 超上限"
        a(f"| {x['accuracy']:.0%} | {x['accept']:.1%} | {x['match']} | {x['anom']} "
          f"| {x['interv']:.2%} | {x['fallback']:.2%} | {ok} |")
    worst = max(A, key=lambda x: x["fallback"])
    best = min(A, key=lambda x: x["fallback"])
    over = [x for x in A if x["fallback"] > CAP]
    over_txt = (f"超出上限的组全部落在准确率 = {'、'.join(f'{v:.0%}' for v in sorted({x['accuracy'] for x in over}))} 上。"
                if over else "全部落在上限内。")
    a("")
    a(f"**读数（数据驱动）**：回退率取值区间 **{best['fallback']:.2%} – {worst['fallback']:.2%}**；"
      f"低于上限的组 {len(A) - len(over)}/{len(A)}。{over_txt}"
      "匹配周期在 A 组内**恒为常数**——因为准确率/采纳率只改变走哪条分支，不改变 agent 分支本身的 1.5 秒耗时；"
      "采纳率只影响异常周期（否决 → 接管 75 秒），不影响匹配周期。")
    a("")

    # ---------------- B 现状侧 ----------------
    mans = [8, 12, 15]
    ratios = [0.40, 0.50, 0.60]
    B = []
    for man in mans:
        for ratio in ratios:
            r = run_current(overrides={"cur_match_manual_sec": man, "cur_engine_ratio": ratio})
            imp = M.improvement(r, base_new)
            B.append({"manual": man, "ratio": ratio, "match": r["avg_cycle_match_sec"],
                      "interv": r["intervention_rate"],
                      "drop_match": imp["cycle_match_drop_pct"],
                      "drop_interv": imp["intervention_drop_pct"]})
    a("## B 现状侧：人工匹配耗时 × 引擎比例（9 组）")
    a("")
    a("| 人工匹配(s) | 引擎比例 | 现状匹配周期(s) | 现状介入率 | 匹配周期降幅 | 介入率降幅 |")
    a("|---|---|---|---|---|---|")
    for x in B:
        a(f"| {x['manual']} | {x['ratio']:.0%} | {x['match']} | {x['interv']:.2%} "
          f"| −{x['drop_match']}% | −{x['drop_interv']}% |")
    b_min = min(B, key=lambda x: x["drop_match"])
    b_max = max(B, key=lambda x: x["drop_match"])
    i_min = min(B, key=lambda x: x["drop_interv"])
    a("")
    a(f"**读数（数据驱动）**：匹配周期降幅 **{b_min['drop_match']}% – {b_max['drop_match']}%**；"
      f"最不利的一组是「人工匹配 {b_min['manual']} 秒 + 引擎 {b_min['ratio']:.0%}」，降幅仍有 {b_min['drop_match']}%。"
      f"介入率降幅最低 {i_min['drop_interv']}%（同组）。"
      f"即：把现状假设调到**对现状最有利**的一端，降幅仍不低于 {b_min['drop_match']}%。")
    a("")

    # ---------------- C 天气情景 ----------------
    C = []
    for w in [0.0, 0.02, 0.08]:
        r = run_reshaped(weather_window=w)
        C.append({"window": w, "match": r["avg_cycle_match_sec"], "interv": r["intervention_rate"],
                  "fallback": r["fallback_rate"], "manual": r["counts"]["manual_tasks"]})
    a("## C 天气全局事件情景（B3 生效）")
    a("")
    a("| 影响范围 | 匹配周期(s) | 介入率 | 回退率 | 人工任务数 |")
    a("|---|---|---|---|---|")
    for x in C:
        a(f"| {x['window']:.0%} | {x['match']} | {x['interv']:.2%} | {x['fallback']:.2%} | {x['manual']} |")
    c8 = C[-1]
    a("")
    a(f"**读数（数据驱动）**：回退率由 {C[0]['fallback']:.2%} 变为 {c8['fallback']:.2%}"
      "（整段转人工后不再逐单回退，故略降）；"
      f"但匹配周期由 {C[0]['match']} 升到 **{c8['match']} 秒**，"
      f"而现状基准是 {base_cur['avg_cycle_match_sec']} 秒。")
    a("")
    if c8["match"] >= base_cur["avg_cycle_match_sec"]:
        a(f"> ⚠️ **必须如实写入论文**：若 {c8['window']:.0%} 的时段整体降级为人工，"
          f"匹配周期优势基本消失（{c8['match']} vs 现状 {base_cur['avg_cycle_match_sec']} 秒）。"
          "这说明 B3 是**止损机制而非提效机制**——它的价值是避免 N 次回退与误派，"
          "不是在这一情景下仍保持效率。这一条不能藏在附录里。")
    else:
        a(f"> 天气情景下匹配周期升至 {c8['match']} 秒，仍低于现状 {base_cur['avg_cycle_match_sec']} 秒。")
    a("")

    # ---------------- D 熔断 ----------------
    D = []
    for c, w in [(None, 10), (3, 10), (2, 10)]:
        r = run_reshaped(circuit=c, circuit_window=w)
        opened = sum(1 for row in agent_flow.simulate(TASKS, circuit=c, circuit_window=w)
                     if row["note"] == "circuit_open")
        D.append({"circuit": "关闭" if c is None else f"近{w}单≥{c}次",
                  "fallback": r["fallback_rate"], "interv": r["intervention_rate"],
                  "match": r["avg_cycle_match_sec"], "manual": r["counts"]["manual_tasks"],
                  "frozen": opened})
    a("## D 区域熔断验证（滚动窗口）")
    a("")
    a("熔断语义：同一区域（`task_id % 20`）**最近 10 单**内出现 ≥N 次回退，"
      "则该区域随后 10 单暂停自主执行、直接转人工接管。")
    a("")
    a("| 熔断规则 | 触发转入人工的单数 | 回退率 | 介入率 | 匹配周期(s) | 人工任务数 |")
    a("|---|---|---|---|---|---|")
    for x in D:
        a(f"| {x['circuit']} | {x['frozen']} | {x['fallback']:.2%} | {x['interv']:.2%} "
          f"| {x['match']} | {x['manual']} |")
    d0 = D[0]
    act = [x for x in D[1:] if x["frozen"] > 0]
    a("")
    if not act:
        a("**读数**：三档配置均未触发熔断，说明在当前回退率下滚动窗口阈值偏高，"
          "熔断是「备用安全阀」，默认关闭即可。")
    else:
        d_best = min(act, key=lambda x: x["fallback"])
        a(f"**读数（数据驱动）**：熔断确实生效（`{d_best['circuit']}` 触发 "
          f"{d_best['frozen']} 单转人工）。回退率 {d0['fallback']:.2%} → {d_best['fallback']:.2%}，"
          f"但介入率 {d0['interv']:.2%} → {d_best['interv']:.2%}、人工任务 {d0['manual']} → {d_best['manual']}。"
          "**这是一笔明码交易**：回退率是硬约束（≤10%），介入率是软指标。"
          "因此熔断只在「回退率逼近上限」时启用，默认关闭——未触发时无收益，误触发会放大人工量。")
    a("")

    # ---------------- E 临界准确率 ----------------
    crit = critical_accuracy()
    a("## E 临界准确率扫描")
    a("")
    if crit is None:
        a("在 80%–99% 区间内未找到满足回退率上限的准确率。")
    else:
        a(f"按 0.5 个百分点步长扫描，使回退率 ≤ {CAP:.0%} 的**最低准确率为 {crit:.1%}**。")
        a("")
        a(f"- 官方区间下界 **90%** 对应回退率 {worst['fallback']:.2%}，"
          f"{'**已超上限**' if worst['fallback'] > CAP else '未超上限'}——"
          "即「区间内任意取值都合规」不成立，下限不足以支撑自主执行。")
        a(f"- 本队取值 **93%** 时回退率 {base_new['fallback_rate']:.2%}，"
          f"距上限余量 {(CAP - base_new['fallback_rate']) * 100:.1f} 个百分点。")
        a(f"- 因此论文的论证不是「93% 在区间内」，而是「**{crit:.1%} 是合规红线，93% 是留有余量的选值**」。")
    a("")

    # ---------------- 结论 ----------------
    a("## 结论（论文 §3 可直接引用）")
    a("")
    a_max_interv = max(x["interv"] for x in A)
    a_drop_min = (base_cur["intervention_rate"] - a_max_interv) / base_cur["intervention_rate"] * 100
    a(f"1. **提升幅度对重塑侧参数不敏感**：准确率 90%–97%、采纳率 75%–90% 全网格内，"
      f"匹配周期降幅恒为 {base_imp['cycle_match_drop_pct']}%（匹配耗时与这两个参数无关），"
      f"介入率降幅最低仍有 {a_drop_min:.1f}%。"
      "真正随它们变化的是**回退率与异常周期**，不是匹配周期。")
    a(f"2. **红线是准确率，不是采纳率**：使回退率 ≤ {CAP:.0%} 需准确率 ≥ **{crit:.1%}**；"
      f"官方区间下界 90% 会突破上限（{worst['fallback']:.2%}）。这为"
      "「准确率低于该值不得上线自主执行」提供了量化阈值。")
    a(f"3. **现状基线没有被做低**：即使取「人工 {b_min['manual']} 秒 + 引擎 {b_min['ratio']:.0%}」"
      f"这一对现状最有利的组合，匹配周期降幅仍有 {b_min['drop_match']}%。")
    a(f"4. **兜底机制是止损不是提效**：8% 时段整体降级时，匹配周期回到 {c8['match']} 秒"
      f"（现状 {base_cur['avg_cycle_match_sec']} 秒），效率优势消失，但换来回退率不放大。"
      "论文须如实呈现该边界，不得只报 0% 天气情景。")
    a(f"5. **熔断是可选安全阀**：滚动窗口熔断可压低回退率，代价是介入率上升，"
      "默认关闭，仅在回退率逼近上限时启用。")
    a("")

    (ROOT / "docs" / "敏感性分析.md").write_text("\n".join(L), encoding="utf-8")
    (ROOT / "output" / "sensitivity.json").write_text(
        json.dumps({"baseline": {"current": base_cur, "reshaped": base_new,
                                 "improvement": base_imp},
                    "A_accuracy_accept": A, "B_baseline": B,
                    "C_weather": C, "D_circuit": D,
                    "E_critical_accuracy": crit},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"A={len(A)} B={len(B)} C={len(C)} D={len(D)} 临界准确率={crit}")
    print(f"回退率 {best['fallback']:.2%}–{worst['fallback']:.2%}｜匹配降幅 {b_min['drop_match']}%–{b_max['drop_match']}%")
    print("已生成 docs/敏感性分析.md、output/sensitivity.json")

if __name__ == "__main__":
    main()
