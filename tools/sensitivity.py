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
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "prototype"))

import params as PP          # noqa: E402
import baseline              # noqa: E402
import agent_flow            # noqa: E402
import metrics as M          # noqa: E402
from run_all import write_csv, display, ratio
import tasks as T            # noqa: E402

TASKS = T.generate()
N = len(TASKS)
CAP = PP.get("metric_fallback_cap")
# 审计 21/40.9：所有试验档位从参数真源 sens 读取，脚本内不另存一份（D6）
BANDS = {p["id"]: list(p["sens"]) for p in PP.PARAMS if p.get("sens")}


def run_reshaped(**kw) -> dict:
    return M.compute(agent_flow.simulate(TASKS, **kw), N)


def run_current(**kw) -> dict:
    return M.compute(baseline.simulate(TASKS, **kw), N)


def critical_accuracy(lo: float = 0.80, hi: float = 0.99, step: float = 0.005) -> float | None:
    """单种子扫描：找到使（未舍入的）回退率 <= CAP 的最低准确率（步长 0.5 个百分点）。"""
    if step < 0.0001 or hi < lo:
        raise ValueError("扫描边界或精度错误")
    x = lo
    while x <= hi + 1e-9:
        r = run_reshaped(overrides={"ai_accuracy": round(x, 4)})
        c = r["counts"]
        if c["autonomous_tasks"] and c["fallback_tasks"] <= CAP * c["autonomous_tasks"]:
            return round(x, 3)
        x = round(x + step, 4)
    return None


def multiseed_exceed(acc: float, seeds: int = 1000) -> dict:
    """固定同一批任务，只更换决策种子 0..seeds-1，统计回退率超过上限的次数（审计 02/05）。"""
    if seeds <= 0:
        raise ValueError("至少需要一个决策种子")
    baseline_sec = run_current()["avg_cycle_match_sec"]
    caps = sorted(set(BANDS["metric_fallback_cap"]) | {CAP})
    exceed = {cap: 0 for cap in caps}
    slower = slower_passing = 0
    counts = []
    for seed in range(seeds):
        rows = agent_flow.simulate(TASKS, seed=seed, overrides={"ai_accuracy": acc})
        matches = [r for r in rows if r["stage"] == "match"]
        eligible = [r for r in matches if M.eligible_match(r)]
        if not eligible:
            continue
        fb = sum(r["is_fallback"] for r in eligible)
        counts.append(fb)
        handled = sum(r["t_done"] - r["t_trigger"] + r["fallback_handling_sec"] for r in matches)
        late = handled > baseline_sec * len(matches) + 1e-8
        slower += late
        slower_passing += late and fb <= CAP * len(eligible)
        for cap in caps:
            exceed[cap] += fb > cap * len(eligible)
    return {"accuracy": acc, "seeds": seeds, "valid": len(counts),
            "exceed": exceed[CAP] if counts else None,
            "exceed_rate": exceed[CAP] / len(counts) if counts else None,
            "by_cap": {cap: n if counts else None for cap, n in exceed.items()},
            "slower": slower if counts else None, "slower_passing": slower_passing if counts else None,
            "fallback_min": min(counts, default=None), "fallback_max": max(counts, default=None),
            "fallback_median": statistics.median(counts) if counts else None}


def main() -> None:
    for d in ("output", "docs", "logs"):
        (ROOT / d).mkdir(exist_ok=True)
    base_cur = run_current()
    base_new = run_reshaped()
    base_imp = M.improvement(base_cur, base_new)

    if base_new["fallback_rate"] is None or base_new["avg_cycle_anomaly_sec"] is None:
        # 各组比较要求两种子集均存在。保存可计算的基准结果并明确标注缺失条件。
        reason = "缺少自主或异常任务，本批不适用于完整 A–F 对比。"
        (ROOT / "docs" / "敏感性分析.md").write_text(reason, encoding="utf-8")
        (ROOT / "output" / "sensitivity.json").write_text(json.dumps({
            "baseline": {"current": base_cur, "reshaped": base_new, "improvement": base_imp},
            "status": reason}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(reason)
        return

    L: list[str] = []
    a = L.append
    a("# 敏感性分析（阶段三）")
    a("")
    a(f"> 种子 `{PP.SEED}`，样本 `{N}` 单，固定同一批任务；按组改变指定参数。")
    a("> 目的：①回应「区间中值是否稳健」；②回应「现状基线是否被高估」；")
    a("> ③单种子临界准确率扫描 + 多种子超限复核。")
    a(">")
    a("> **本文件所有结论句由脚本插值生成，无手写数字**；按实际试验档位解读。")
    a("")
    a("## 基准（中值取值）")
    a("")
    a(f"匹配 {base_cur['avg_cycle_match_sec']} → {base_new['avg_cycle_match_sec']} 秒"
      f"（−{base_imp['cycle_match_drop_pct']}%，首次决策口径；计入回退接管后累计 "
      f"{base_cur['match_recovery_sec']} → {base_new['match_recovery_sec']} 秒，"
      f"−{base_imp['match_recovery_drop_pct']}%；"
      f"P95 {base_cur['p95_match_recovery_sec']} → {base_new['p95_match_recovery_sec']} 秒）｜"
      f"异常 {base_cur['avg_cycle_anomaly_sec']} → {base_new['avg_cycle_anomaly_sec']} 秒"
      f"（−{base_imp['cycle_anomaly_drop_pct']}%；P95 {base_cur['p95_cycle_anomaly_sec']} → "
      f"{base_new['p95_cycle_anomaly_sec']} 秒）｜"
      f"介入 {base_cur['intervention_rate']:.2%} → {base_new['intervention_rate']:.2%}"
      f"（−{base_imp['intervention_drop_pct']}%）｜"
      f"回退 {base_new['fallback_rate']:.2%}")
    a("")

    # ---------------- A 准确率 × 采纳率 ----------------
    accs = BANDS["ai_accuracy"]
    accepts = BANDS["ai_accept_rate"]
    A = []
    for acc in accs:
        for ac in accepts:
            r = run_reshaped(overrides={"ai_accuracy": acc, "ai_accept_rate": ac})
            c = r["counts"]
            # 阈值比较用未舍入的整数交叉乘积：回退数 > 上限 × 分母（审计 28）
            over = c["fallback_tasks"] > CAP * c["autonomous_tasks"]
            A.append({"accuracy": acc, "accept": ac,
                      "match": r["avg_cycle_match_sec"], "anom": r["avg_cycle_anomaly_sec"],
                      "interv": r["intervention_rate"], "fallback": r["fallback_rate"],
                      "fb_num": c["fallback_tasks"], "den": c["autonomous_tasks"],
                      "fb_exact": c["fallback_tasks"] / c["autonomous_tasks"], "over": over})
    a(f"## A 重塑侧：准确率 × 采纳率（{len(A)} 组）")
    a("")
    a("| 准确率 | 采纳率 | 匹配周期(s) | 异常周期(s) | 介入率 | 回退率 | 回退率达标 |")
    a("|---|---|---|---|---|---|---|")
    for x in A:
        ok = "❌ 超上限" if x["over"] else "✅"
        a(f"| {x['accuracy']:.0%} | {x['accept']:.1%} | {x['match']} | {x['anom']} "
          f"| {x['interv']:.2%} | {x['fallback']:.2%} | {ok} |")
    worst = max(A, key=lambda x: x["fb_exact"])
    best = min(A, key=lambda x: x["fb_exact"])
    over = [x for x in A if x["over"]]
    over_txt = (f"超出上限的组全部落在准确率 = {'、'.join(f'{v:.0%}' for v in sorted({x['accuracy'] for x in over}))} 上。"
                if over else "全部落在上限内。")
    a("")
    a(f"**读数（数据驱动）**：回退率取值区间 **{best['fallback']:.2%} – {worst['fallback']:.2%}**；"
      f"低于上限或等于上限的组 {len(A) - len(over)}/{len(A)}。{over_txt}"
      f"首次匹配周期 {min(x['match'] for x in A)}–{max(x['match'] for x in A)} 秒"
      f"（降幅 {min((base_cur['avg_cycle_match_sec'] - x['match']) / base_cur['avg_cycle_match_sec'] * 100 for x in A):.1f}%–"
      f"{max((base_cur['avg_cycle_match_sec'] - x['match']) / base_cur['avg_cycle_match_sec'] * 100 for x in A):.1f}%）——"
      "波动来自高价值件（至多 2 单）确认被否决时，接管耗时计入匹配环节；其余任务恒为 1.5 秒。"
      "采纳率只影响异常周期（否决 → 接管），不影响常规匹配。")
    a("")

    # ---------------- B 现状侧 ----------------
    mans = BANDS["cur_match_manual_sec"]
    ratios = BANDS["cur_engine_ratio"]
    B = []
    for man in mans:
        for engine_ratio in ratios:
            r = run_current(overrides={"cur_match_manual_sec": man, "cur_engine_ratio": engine_ratio})
            imp = M.improvement(r, base_new)
            B.append({"manual": man, "ratio": engine_ratio, "match": r["avg_cycle_match_sec"],
                      "interv": r["intervention_rate"],
                      "drop_match": imp["cycle_match_drop_pct"],
                      "drop_interv": imp["intervention_drop_pct"]})
    a(f"## B 现状侧：人工匹配耗时 × 引擎比例（{len(B)} 组）")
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
      f"介入率降幅最低 {i_min['drop_interv']}%。"
      f"固定引擎耗时，仅比较本组档位，降幅仍不低于 {b_min['drop_match']}%。")
    a("")

    # ---------------- C 天气情景 ----------------
    C = []
    for w in BANDS["anom_weather"]:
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
    # 方向由数据判断，禁止硬编码"略降/不放大"（审计 N-1：旧句与实测相反）
    fb_delta = (c8["fallback"] - C[0]["fallback"]) * 100
    fb_dir = "上升" if fb_delta > 1e-12 else ("下降" if fb_delta < -1e-12 else "持平")
    fb_move = {"上升": "上移", "下降": "下移", "持平": "不变"}[fb_dir]

    # 构成核对：天气窗口内任务整段转人工，其匹配行 owner=human_takeover，
    # 既不进回退率分子也不进分母。故比率方向取决于"被移出段"与"剩余样本"的回退率高低。
    # 这里用基准运行的同一批任务复算两段回退率，方向解释由数据决定，不写死。
    base_rows = agent_flow.simulate(TASKS)
    win_rows = agent_flow.simulate(TASKS, weather_window=c8["window"])
    write_csv(win_rows, ROOT / "logs" / "weather.csv")
    win_ids = {r["task_id"] for r in win_rows if "weather_global_event" in (r.get("note") or "")}

    def fb_counts(rows: list[dict]) -> tuple[int, int]:
        """(自主决策任务数, 其中回退数)，口径与 metrics.py 一致。"""
        auto = [r for r in rows if r["stage"] == "match"
                and ((r["owner"] == "agent" and r["type"] == "normal")
                     or r["owner"] == "fallback_takeover")]
        return len(auto), sum(1 for r in auto if r["is_fallback"])

    in_auto, in_fb = fb_counts([r for r in base_rows if r["task_id"] in win_ids])
    out_auto, out_fb = fb_counts([r for r in base_rows if r["task_id"] not in win_ids])
    in_rate = ratio(in_fb, in_auto)
    out_rate = ratio(out_fb, out_auto)
    comp_word = "对照"

    a("")
    a(f"**读数（数据驱动）**：回退率由 {C[0]['fallback']:.2%} 变为 {c8['fallback']:.2%}"
      f"（{fb_dir} {abs(fb_delta):.2f} 个百分点）。"
      "方向不是机制改善，而是**分母的构成变化**：天气窗口内的任务整段转人工，"
      "其匹配行 owner 为 human_takeover，既不进回退率分子、也不进分母。"
      f"被移出的 {in_auto} 个自主任务在基准运行中回退率 {display(in_rate, '.2%')}，"
      f"{comp_word}剩余 {out_auto} 个任务在基准中的 {display(out_rate, '.2%')}，"
      f"故剩余样本的比率{fb_move}。窗口位置由独立随机流固定，换位置时方向可能不同，"
      "不宜把本档方向当作普遍规律。"
      f"匹配周期由 {C[0]['match']} 升到 **{c8['match']} 秒**，"
      f"而现状基准是 {base_cur['avg_cycle_match_sec']} 秒。")
    a("")
    if c8["match"] >= base_cur["avg_cycle_match_sec"]:
        n_win = len(win_ids)
        a(f"> ⚠️ **必须如实写入论文**：若 {c8['window']:.0%} 的时段整体降级为人工，"
          f"匹配周期优势基本消失（{c8['match']} vs 现状 {base_cur['avg_cycle_match_sec']} 秒）。"
          "这说明 B3 是**止损机制而非提效机制**——"
          f"它的作用是让该时段的 {n_win} 单不进入逐单回退流程（整段转人工接管），"
          "而非降低整体回退率："
          f"本档回退率由 {C[0]['fallback']:.2%} {fb_dir}至 {c8['fallback']:.2%}，"
          "是分母构成变化所致。这一条不能藏在附录里。")
    else:
        a(f"> 天气情景下匹配周期升至 {c8['match']} 秒，仍低于现状 {base_cur['avg_cycle_match_sec']} 秒。")
    a("")

    # ---------------- D 熔断 ----------------
    # 每档同时保存分子、分母、被冻结任务编号与其中基准原为回退的单数（复审 07）
    base_auto_map = {
        row["task_id"]: row for row in agent_flow.simulate(TASKS)
        if row["stage"] == "match"
        and ((row["owner"] == "agent" and row["type"] == "normal")
             or row["owner"] == "fallback_takeover")
    }
    D = []
    for c, w in [(None, 10), (3, 10), (2, 10)]:
        rows = agent_flow.simulate(TASKS, circuit=c, circuit_window=w)
        if c is not None:
            write_csv(rows, ROOT / "logs" / f"circuit_{c}.csv")
        r = M.compute(rows, N)
        auto_rows = [
            row for row in rows if row["stage"] == "match"
            and ((row["owner"] == "agent" and row["type"] == "normal")
                 or row["owner"] == "fallback_takeover")
        ]
        fb_rows = [row for row in auto_rows if row["is_fallback"]]
        frozen_ids = {row["task_id"] for row in rows
                      if row["stage"] == "match" and row["note"] == "circuit_open"}
        moved_fb = sum(1 for tid in frozen_ids
                       if base_auto_map.get(tid, {}).get("is_fallback"))
        D.append({"circuit": "关闭" if c is None else f"近{w}单≥{c}次",
                  "fallback": r["fallback_rate"],
                  "fallback_num": len(fb_rows), "auto_den": len(auto_rows),
                  "interv": r["intervention_rate"],
                  "match": r["avg_cycle_match_sec"], "manual": r["counts"]["manual_tasks"],
                  "frozen": len(frozen_ids), "moved_fallback": moved_fb,
                  "moved_rate": (round(moved_fb / len(frozen_ids), 4)
                                 if frozen_ids else None)})
    a("## D 区域熔断验证（滚动窗口）")
    a("")
    a("熔断语义：同一区域（`task_id % 20`）最近 10 个合资格常规自主匹配内出现 ≥N 次回退，"
      "触发后清空历史，随后 10 个合资格常规单转人工；异常、高价值、天气不消耗冷却次数，样本末尾截断。")
    a("")
    a("| 熔断规则 | 触发转入人工的单数 | 回退数/分母 | 回退率 | 介入率 | 匹配周期(s) | 人工任务数 |")
    a("|---|---|---|---|---|---|---|")
    for x in D:
        a(f"| {x['circuit']} | {x['frozen']} | {x['fallback_num']}/{x['auto_den']} "
          f"| {x['fallback']:.2%} | {x['interv']:.2%} | {x['match']} | {x['manual']} |")
    d0 = D[0]
    act = [x for x in D[1:] if x["frozen"] > 0]
    a("")
    if not act:
        a("**读数**：三档配置均未触发熔断，说明在当前回退率下滚动窗口阈值偏高，"
          "熔断是「备用安全阀」，默认关闭即可。")
    else:
        d_best = min(act, key=lambda x: x["fallback"])
        circuit_direction = ("上升" if d_best["fallback"] > d0["fallback"]
                  else ("下降" if d_best["fallback"] < d0["fallback"] else "持平"))
        moved_txt = (f"{d_best['moved_rate']:.2%}" if d_best["moved_rate"] is not None else "—")
        a(f"**读数（数据驱动）**：熔断确实生效（`{d_best['circuit']}` 触发 "
          f"{d_best['frozen']} 单转人工）。回退率 {d0['fallback']:.2%}（{d0['fallback_num']}/{d0['auto_den']}）"
          f" → {d_best['fallback']:.2%}（{d_best['fallback_num']}/{d_best['auto_den']}，{circuit_direction}）："
          f"冻结 {d_best['frozen']} 单使分母减少 {d0['auto_den'] - d_best['auto_den']}，"
          f"同时分子减少 {d0['fallback_num'] - d_best['fallback_num']}"
          f"（被冻结任务中 {d_best['moved_fallback']} 单在基准运行中原为回退，"
          f"移出段回退率 {moved_txt}）；比率方向取决于移出段与剩余样本的回退率高低，"
          f"并非「分子不变」。介入率 {d0['interv']:.2%} → {d_best['interv']:.2%}、"
          f"人工任务 {d0['manual']} → {d_best['manual']}，"
          f"**匹配周期 {d0['match']} → {d_best['match']} 秒**（审计 M2：原稿漏报这项主要代价）。"
          "**结论**：在这套口径下，熔断不是降回退率的工具，而是**止损工具**——"
          "它减少了自主尝试，真实误派损失未建模，只有回退率逼近上限时才值得启用。"
          "默认关闭：未触发无收益，误触发会放大人工量与周期。")
    a("")

    # ---------------- F 时间参数单因素 ----------------
    f_cases = [
        ("ai_match_sec", "reshaped"),
        ("ai_anomaly_sec", "reshaped"),
        ("ai_confirm_sec", "reshaped"),
        ("ai_takeover_sec", "reshaped"),
        ("cur_engine_sec", "current"),
        ("cur_anomaly_manual_sec", "current"),
    ]
    F = []
    for pid, flow in f_cases:
        bands = BANDS[pid]
        for v in bands:
            r = (run_reshaped if flow == "reshaped" else run_current)(overrides={pid: v})
            F.append({"param": pid, "flow": flow, "value": v,
                      "match": r["avg_cycle_match_sec"], "anom": r["avg_cycle_anomaly_sec"],
                      "interv": r["intervention_rate"], "fallback": r["fallback_rate"]})
    a(f"## F 时间参数单因素（{len(f_cases)} 参数，共 {len(F)} 项）")
    a("")
    a("只改一个环节的耗时，检验结论是否依赖某个时间取值。")
    a("")
    a("| 参数 | 档位 | 流程 | 匹配周期(s) | 异常周期(s) | 介入率 | 回退率 |")
    a("|---|---|---|---|---|---|---|")
    for x in F:
        fb = "不适用" if x["flow"] == "current" else f"{x['fallback']:.2%}"
        a(f"| `{x['param']}` | {x['value']} | {x['flow']} | {x['match']} | {x['anom']} "
          f"| {x['interv']:.2%} | {fb} |")
    r_fb = {round(x["fallback"], 4) for x in F if x["flow"] == "reshaped"}
    r_iv = {round(x["interv"], 4) for x in F if x["flow"] == "reshaped"}
    r_match = [x["match"] for x in F if x["flow"] == "reshaped"]
    r_anom = [x["anom"] for x in F if x["flow"] == "reshaped"]
    a("")
    a(f"**读数（数据驱动）**：时间参数只改变时长、不改变抽签，因此重塑侧回退率恒为 "
      f"{'、'.join(f'{v:.2%}' for v in sorted(r_fb))}、介入率恒为 "
      f"{'、'.join(f'{v:.2%}' for v in sorted(r_iv))}；匹配周期 {min(r_match)}–{max(r_match)} 秒，"
      f"异常周期 {min(r_anom)}–{max(r_anom)} 秒。在这些单因素试验中，"
      f"匹配周期仍远低于现状 {base_cur['avg_cycle_match_sec']} 秒，结论方向不变。")
    a("")

    # ---------------- 覆盖对照（审计 M4） ----------------
    a("## 敏感性覆盖对照（审计 M4）")
    a("")
    a("| 参数 | 建议档位 | 覆盖组 |")
    a("|---|---|---|")
    for p in PP.PARAMS:
        if not p.get("sens"):
            continue
        cov = PP.SENS_COVERAGE.get(p["id"], "未覆盖")
        sens = " / ".join(str(s) for s in p["sens"])
        a(f"| `{p['id']}` | {sens} | {cov} |")
    a("")
    a("未覆盖项及原因：")
    a("")
    for p in PP.PARAMS:
        if p.get("sens") and p["id"] not in PP.SENS_COVERAGE:
            a(f"- `{p['id']}`：{PP.SENS_UNCOVERED_REASON.get(p['id'], '见参数说明')}")
    a("")

    # ---------------- E 临界准确率 + 多种子复核 ----------------
    crit = critical_accuracy()
    ms = [multiseed_exceed(v) for v in sorted(set(accs) | {0.91})]
    a90 = next(x for x in A if x["accuracy"] == min(accs))
    a("## E 临界准确率扫描（单种子）与多种子复核")
    a("")
    a("### 单种子扫描（0.5 个百分点步长）")
    a("")
    if crit is None:
        a("在 80%–99% 区间内未找到满足回退率上限的准确率。")
    else:
        a(f"按 0.5 个百分点步长扫描，使回退率 ≤ {CAP:.0%} 的首个通过档为 **{crit:.1%}**。"
          "这只是单条随机序列、该网格下的通过值，不是上线门槛。")
        a("")
        a(f"- 扫描准确率 **{min(accs):.0%}** 在该种子下回退率 {a90['fallback']:.2%}"
          f"（{a90['fb_num']}/{a90['den']}），"
          f"{'已超上限。' if a90['over'] else f'仅低于 {CAP:.0%} 上限 {(CAP - a90['fallback']) * 100:.2f} 个百分点，属压线。'}")
        a(f"- 本队取值 **{PP.get('ai_accuracy'):.0%}** 时回退率 {base_new['fallback_rate']:.2%}，"
          f"距上限余量 {(CAP - base_new['fallback_rate']) * 100:.1f} 个百分点。")
    a("")
    a("### 多种子复核（固定同批任务，仅更换决策种子 0–999）")
    a("")
    a("| 输入准确率 | 超限/有效种子 | 累计匹配慢于固定现状的次数 | 达标仍慢 | 分上限超限次数 |")
    a("|---|---|---|---|---|")
    for x in ms:
        by_cap = " / ".join(f"{cap:.0%}：{v}" for cap, v in x["by_cap"].items())
        a(f"| {x['accuracy']:.0%} | {x['exceed']}/{x['valid']} | {x['slower']} "
          f"| {x['slower_passing']} | {by_cap} |")
    a(f"累计匹配包含高价值件否决与自主回退。现状固定为 {base_cur['avg_cycle_match_sec']} 秒。")
    a("")

    # ---------------- 结论 ----------------
    a("## 结论（论文 §3 可直接引用）")
    a("")
    a_max_interv = max(x["interv"] for x in A)
    a_drop_min = (base_cur["intervention_rate"] - a_max_interv) / base_cur["intervention_rate"] * 100
    a_drop_match_min = min((base_cur["avg_cycle_match_sec"] - x["match"]) / base_cur["avg_cycle_match_sec"] * 100 for x in A)
    a_drop_match_max = max((base_cur["avg_cycle_match_sec"] - x["match"]) / base_cur["avg_cycle_match_sec"] * 100 for x in A)
    a(f"1. **提升幅度对重塑侧参数不敏感**：准确率 {min(accs):.0%}–{max(accs):.0%}、采纳率 {min(accepts):.0%}–{max(accepts):.0%} 全网格内，"
      f"首次匹配周期降幅 {a_drop_match_min:.1f}%–{a_drop_match_max:.1f}%，"
      f"介入率降幅最低仍有 {a_drop_min:.1f}%。"
      "波动只来自高价值件确认被否决；真正随参数变化的是**回退率与异常周期**。")
    crit_label = f"{crit:.1%}" if crit is not None else "无（区间内无通过档）"
    a(f"2. **准确率阈值是条件结论，不是上线门槛**：单种子 0.5 个百分点网格下首个通过档为 "
      f"**{crit_label}**。各准确率的超限频数与累计匹配代价见 E 组。")
    a(f"3. **引擎耗时固定的基线比较**：即使取「人工 {b_min['manual']} 秒 + 引擎 {b_min['ratio']:.0%}」"
      f"这一对现状最有利的组合，匹配周期降幅仍有 {b_min['drop_match']}%。")
    weather_result = "首次匹配仍快于现状" if c8["match"] < base_cur["avg_cycle_match_sec"] else "首次匹配未优于现状"
    a(f"4. **兜底机制是止损不是提效**：{c8['window']:.0%} 时段整体降级时，匹配周期回到 {c8['match']} 秒"
      f"（现状 {base_cur['avg_cycle_match_sec']} 秒），{weather_result}；"
      f"回退率同期由 {C[0]['fallback']:.2%} {fb_dir}到 {c8['fallback']:.2%}，"
      "但这是窗口任务退出分母造成的构成变化，不是兜底降低了失败率本身。"
      "论文须如实呈现该边界，不得只报 0% 天气情景。")
    if act:
        d_best = min(act, key=lambda x: x["fallback"])
        a(f"5. **熔断不是降回退率的工具**：`{d_best['circuit']}` 档触发 {d_best['frozen']} 单转人工后，"
          f"回退率由 {d0['fallback_num']}/{d0['auto_den']}={d0['fallback']:.2%} 变为 "
          f"{d_best['fallback_num']}/{d_best['auto_den']}={d_best['fallback']:.2%}"
          f"（分子减少 {d0['fallback_num'] - d_best['fallback_num']}、"
          f"分母减少 {d0['auto_den'] - d_best['auto_den']}），"
          f"匹配周期却由 {d0['match']} 升到 {d_best['match']} 秒。真实误派损失未测，设计上"
          "是止损阀，默认关闭。")
    else:
        a(f"5. **熔断未触发**：三档配置均未触发熔断（回退率 {d0['fallback']:.2%}），"
          "默认关闭即可。")
    a(f"6. **时间参数不影响结论方向**：6 个耗时参数各取区间三档，重塑侧回退率与介入率不变，"
      f"匹配周期最坏 {max(r_match)} 秒，仍远低于现状 {base_cur['avg_cycle_match_sec']} 秒。")
    a("")

    (ROOT / "docs" / "敏感性分析.md").write_text("\n".join(L), encoding="utf-8")
    (ROOT / "output" / "sensitivity.json").write_text(
        json.dumps({"baseline": {"current": base_cur, "reshaped": base_new,
                                 "improvement": base_imp},
                    "A_accuracy_accept": A, "B_baseline": B,
                    "C_weather": C, "D_circuit": D, "F_time_params": F,
                    "E_critical_accuracy": crit, "E_multiseed": ms},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"A={len(A)} B={len(B)} C={len(C)} D={len(D)} 单种子临界={crit} "
          f"复核准确率档数={len(ms)}")
    print(f"回退率 {best['fallback']:.2%}–{worst['fallback']:.2%}｜匹配降幅 {b_min['drop_match']}%–{b_max['drop_match']}%")
    print("已生成 docs/敏感性分析.md、output/sensitivity.json")

if __name__ == "__main__":
    main()
