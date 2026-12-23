"""复审对照：固定任务与随机流，分开记录主试验和替代假设。"""
import json
from dataclasses import replace

import pandas as pd

from run_all import ROOT, PP, T, M, agent_flow, baseline


def main():
    out = ROOT / "output"
    logs = ROOT / "logs"
    out.mkdir(exist_ok=True)
    logs.mkdir(exist_ok=True)
    tasks = T.generate()
    n = len(tasks)
    if not tasks:
        for f in ("control_matches.csv", "dispositions.csv"):
            (logs / f).unlink(missing_ok=True)
        (out / "audit_controls.json").write_text(json.dumps(
            {"status": "无输入任务", "n": 0, "type_means_sec": {}}, ensure_ascii=False), encoding="utf-8", newline="\n")
        return
    base = baseline.simulate(tasks)
    agent = agent_flow.simulate(tasks)
    for flow, rows in (("current", base), ("reshaped", agent)):
        M.compute(rows, n, expected_tasks=tasks, expected_flow=flow)

    # 仅推迟公布派后异常。现状原来跳过这些抽签，故把其抽签放在原随机流末端。
    # 重塑原已逐单预抽，沿用原顺序。两侧 t_trigger 始终采用原 task_id。
    hidden = {t.task_id for t in tasks if t.is_anomaly and not t.high_value}
    revealed_later = [replace(t, type="normal") if t.task_id in hidden else t for t in tasks]
    control = {
        "current": baseline.simulate(sorted(revealed_later, key=lambda t: t.task_id in hidden)),
        "reshaped": agent_flow.simulate(revealed_later),
    }
    detail = []
    results = {}
    for flow, original in (("current", base), ("reshaped", agent)):
        before = {r["task_id"]: r for r in original if r["stage"] == "match"}
        for r in control[flow]:
            if r["stage"] != "match":
                continue
            tid = r["task_id"]
            if tid not in hidden and before[tid] != r:
                raise ValueError(f"未纳入对照的任务发生变化: {flow} {tid}")
            detail.append({"task_id": tid, "flow": flow, "delayed_label": tid in hidden,
                           "owner_before": before[tid]["owner"], "owner_after": r["owner"],
                           "first_sec": r["t_done"] - r["t_trigger"],
                           "recovery_sec": r["fallback_handling_sec"]})
        subset = [x for x in detail if x["flow"] == flow]
        results[flow] = {"n": len(subset), "cumulative_sec": sum(
            x["first_sec"] + x["recovery_sec"] for x in subset) / n,
            "new_engine": sum(x["delayed_label"] and x["owner_after"] == "engine" for x in subset),
            "new_fallback": sum(x["delayed_label"] and x["owner_after"] == "fallback_takeover"
                                for x in subset)}
    pd.DataFrame(detail).sort_values(["task_id","flow"]).to_csv(
        logs / "control_matches.csv", index=False, encoding="utf-8-sig", lineterminator="\r\n")

    # 将原始事件与推算出的最终处置分栏，否决接管只在原行内计算一次。
    outcomes = []
    for r in agent:
        rejected = r["confirm_accepted"] is False
        outcomes.append({"task_id": r["task_id"], "stage": r["stage"], "owner_logged": r["owner"],
                         "terminal_owner_derived": "human_takeover" if rejected else r["owner"],
                         "rejected": rejected, "included_takeover_sec": PP.get("ai_takeover_sec") if rejected else 0,
                         "extra_recovery_sec": r["fallback_handling_sec"],
                         "end_if_no_wait": r["t_done"] + r["fallback_handling_sec"]})
    pd.DataFrame(outcomes).to_csv(logs / "dispositions.csv", index=False, encoding="utf-8-sig", lineterminator="\r\n")

    def manual(rows):
        return {r["task_id"] for r in rows if r["owner"] in M.MANUAL_OWNERS}

    added = manual(agent) - manual(base)
    counts = pd.Series([r["owner"] for r in agent if r["task_id"] in added and r["stage"] == "match"]).value_counts()
    anomalies = pd.DataFrame([r for r in agent if r["stage"] == "anomaly"],
                             columns=["type", "dur_sec"])
    def run(module, **overrides):
        return M.compute(module.simulate(tasks, overrides=overrides), n,
                         expected_tasks=tasks, expected_flow=module.FLOW, scenario={"overrides": overrides})
    stress = run(agent_flow, ai_takeover_sec=120)
    fast = run(baseline, cur_engine_ratio=0.6, cur_engine_sec=1, cur_match_manual_sec=8)
    weather = agent_flow.simulate(tasks, weather_window=0.08)
    affected = {r["task_id"] for r in weather if r["boundary"] == "B3"}
    def matched_weather(rows):
        return sum(PP.get("ai_takeover_sec") if r["task_id"] in affected else
                   r["t_done"] - r["t_trigger"] + r["fallback_handling_sec"]
                   for r in rows if r["stage"] == "match") / n
    joint_agent = run(agent_flow, ai_anomaly_sec=10, ai_confirm_sec=15,
                      ai_takeover_sec=120, ai_accept_rate=0.75)
    joint_current = run(baseline, cur_anomaly_manual_sec=30)
    results["joint_anomaly_sec"] = {"current": joint_current["avg_cycle_anomaly_sec"],
                                    "reshaped": joint_agent["avg_cycle_anomaly_sec"]}
    results.update({"delayed_tasks": len(hidden), "manual_added": counts.to_dict(),
                    "type_means_sec": anomalies.groupby("type")["dur_sec"].mean().to_dict() if len(anomalies) else {},
                    "takeover_120_cumulative_sec": stress["match_recovery_sec"],
                    "joint_fast_baseline_sec": fast["avg_cycle_match_sec"],
                    "same_weather_cumulative_sec": {"forced_sec": PP.get("ai_takeover_sec"),
                        "affected_tasks": len(affected), "current": matched_weather(base),
                        "reshaped": matched_weather(weather)}})
    data = json.dumps(results, ensure_ascii=False, indent=2)
    (out / "audit_controls.json").write_text(data, encoding="utf-8", newline="\n")
    print(data)


if __name__ == "__main__":
    main()
