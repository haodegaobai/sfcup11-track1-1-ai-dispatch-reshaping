# -*- coding: utf-8 -*-
"""从日志长表计算 §五 四项指标（唯一口径实现，禁止在别处另写一套）"""
from __future__ import annotations

import pandas as pd

from logspec import COLUMNS, MANUAL_OWNERS, validate


def to_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=COLUMNS)
    df.insert(0, "log_line", range(2, len(df) + 2))  # CSV 行号（含表头，第1行为表头）
    return df


def eligible_match(r):
    return r["stage"] == "match" and (r["owner"] == "fallback_takeover"
                                     or (r["owner"] == "agent" and r["type"] == "normal"))


def compute(rows: list[dict], total_tasks: int, *, expected_tasks=None, expected_flow=None, scenario=None) -> dict:
    validate(rows, total_tasks=total_tasks, expected_tasks=expected_tasks, expected_flow=expected_flow, scenario=scenario)
    df = to_frame(rows)
    df["elapsed"] = df.t_done - df.t_trigger
    m = df[df.stage == "match"]
    a = df[df.stage == "anomaly"]
    n_match = int(m.task_id.nunique())
    n_anom = int(a.task_id.nunique())

    # 1) 匹配周期：全部任务的匹配环节（首次决策口径）；无样本返回 None（审计 23）
    cycle_match = float(m.elapsed.sum() / n_match) if n_match else None

    # 1b) 含回退接管的累计匹配周期：每任务首次匹配耗时 + 该任务回退接管额外耗时
    #     （B1；不含排队与派送；现状无回退时与首次匹配相同）
    fb_by_task = df.groupby("task_id")["fallback_handling_sec"].sum()
    m_rec = m.elapsed + m.task_id.map(fb_by_task).fillna(0.0)
    match_recovery = float(m_rec.sum() / n_match) if n_match else None

    # 2) 异常周期：仅异常任务子集（分母=出现异常环节的任务数）；无样本返回 None
    cycle_anomaly = float(a.elapsed.sum() / n_anom) if n_anom else None

    # P95（经验分位，线性插值；审计 B2）：无样本返回 None
    def p95(s) -> float | None:
        return round(float(s.quantile(0.95)), 3) if len(s) else None

    # 3) 人工介入率：按任务去重；无任务返回 None
    manual_tasks = set(df.loc[df.owner.isin(MANUAL_OWNERS), "task_id"])
    intervention = len(manual_tasks) / total_tasks if total_tasks else None

    # 4) 回退率：分母=「由智能体自主决策」的任务（含后来被回退的）
    #    判据看匹配环节：owner=agent 且非异常（异常单必经人工确认），或已被回退
    #    高价值件 owner=agent+human_confirm，天然不进分母（§五：确认单不进分母）
    #    无自主任务时分母为 0，回退率返回 None（不写作 0，避免被误判为达标；审计 23）
    auto_ids = {r["task_id"] for r in rows if eligible_match(r)}
    fb_rows = df[(df.is_fallback) & (df.owner == "fallback_takeover")]
    fallback_tasks = set(fb_rows.task_id)
    fallback = len(fallback_tasks) / len(auto_ids) if auto_ids else None
    auto_tasks = auto_ids

    # 辅助：采纳率与回退额外成本
    conf = df[df.confirm_accepted.notna()]
    accept = float(conf.confirm_accepted.sum() / len(conf)) if len(conf) else None
    fb_extra = float(df.fallback_handling_sec.sum())

    def lines(mask) -> str:
        if not len(df[mask]):
            return "无"
        idx = df[mask].log_line
        return f"{idx.min()}–{idx.max()}（共 {len(idx)} 行）"

    return {
        "total_tasks": total_tasks,
        "avg_cycle_match_sec": None if cycle_match is None else round(cycle_match, 3),
        "match_recovery_sec": None if match_recovery is None else round(match_recovery, 3),
        "p95_cycle_match_sec": p95(m.elapsed),
        "p95_match_recovery_sec": p95(m_rec),
        "avg_cycle_anomaly_sec": None if cycle_anomaly is None else round(cycle_anomaly, 3),
        "p95_cycle_anomaly_sec": p95(a.elapsed),
        "intervention_rate": None if intervention is None else round(intervention, 4),
        "fallback_rate": None if fallback is None else round(fallback, 4),
        "accept_rate": None if accept is None else round(accept, 4),
        "fallback_extra_sec": round(fb_extra, 1),
        "counts": {
            "match_tasks": n_match,
            "anomaly_tasks": n_anom,
            "manual_tasks": len(manual_tasks),
            "autonomous_tasks": len(auto_tasks),
            "fallback_tasks": len(fallback_tasks),
            "confirm_cases": int(len(conf)),
            "confirm_accepted": int(conf.confirm_accepted.sum()) if len(conf) else 0,
            "engine_tasks": int(df.loc[df.owner == "engine", "task_id"].nunique()),
            "agent_only_tasks": len(auto_tasks - manual_tasks),
        },
        "log_positions": {
            "match": lines(df.stage == "match"),
            "anomaly": lines(df.stage == "anomaly"),
            "manual": lines(df.owner.isin(MANUAL_OWNERS)),
            "fallback": lines(df.is_fallback),
            "confirm": lines(df.confirm_accepted.notna()),
        },
    }


def improvement(cur: dict, new: dict) -> dict:
    def drop(a, b) -> float | None:
        return round((a - b) / a * 100, 1) if a and b is not None else None
    return {
        "cycle_match_drop_pct": drop(cur["avg_cycle_match_sec"], new["avg_cycle_match_sec"]),
        "match_recovery_drop_pct": drop(cur["match_recovery_sec"], new["match_recovery_sec"]),
        "cycle_anomaly_drop_pct": drop(cur["avg_cycle_anomaly_sec"], new["avg_cycle_anomaly_sec"]),
        "intervention_drop_pct": drop(cur["intervention_rate"], new["intervention_rate"]),
    }
