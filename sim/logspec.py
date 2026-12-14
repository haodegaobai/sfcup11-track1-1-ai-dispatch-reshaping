# -*- coding: utf-8 -*-
"""日志长表结构 + 强制校验（对应 docs/日志字段规范_v2.md）"""
from __future__ import annotations

COLUMNS = [
    "task_id", "flow", "stage", "type", "high_value", "owner",
    "t_trigger", "t_done", "dur_sec", "is_fallback", "fallback_reason",
    "fallback_handling_sec", "confirm_accepted", "boundary", "note",
]

MANUAL_OWNERS = {"human", "agent+human_confirm", "human_takeover", "fallback_takeover"}
AUTONOMOUS_OWNER = "agent"
FALLBACK_OWNERS = {"fallback_takeover"}
FALLBACK_REASONS = {
    "accuracy_check_failed", "high_value_guard", "weather_global_event",
    "customer_special_request", "sla_risk", "confirm_rejected",
}
BOUNDARIES = {"B0", "B1", "B2", "B3", "B4", "B5", "B6"}
TYPES = {"normal", "addr_change", "no_answer", "reject"}
EPS = 1e-9

# 日志校验项计数（与论文 §3.3「15 项」一致；增删检查时必须同步更新论文与本文档）
CHECK_COUNT = 15


def row(task_id: int, flow: str, stage: str, type_: str, high_value: bool,
        owner: str, t_trigger: float, dur: float, *,
        is_fallback: bool = False, fallback_reason: str = "",
        fallback_handling_sec: float = 0.0, confirm_accepted=None,
        boundary: str = "B0", note: str = "") -> dict:
    """构造一行日志；dur 是本次决策耗时，t_done 由 trigger+dur 推出。"""
    return {
        "task_id": task_id, "flow": flow, "stage": stage, "type": type_,
        "high_value": bool(high_value), "owner": owner,
        "t_trigger": round(float(t_trigger), 3),
        "t_done": round(float(t_trigger) + float(dur), 3),
        "dur_sec": round(float(dur), 3),
        "is_fallback": bool(is_fallback),
        "fallback_reason": fallback_reason,
        "fallback_handling_sec": round(float(fallback_handling_sec), 3),
        "confirm_accepted": confirm_accepted,
        "boundary": boundary, "note": note,
    }


def validate(rows: list[dict]) -> list[str]:
    """不通过则抛异常（原型必须在写日志前调用）。返回问题列表。"""
    problems: list[str] = []
    per_task_match: dict[int, int] = {}

    for i, r in enumerate(rows, start=1):
        tag = f"第{i}行(task {r.get('task_id')})"
        if set(r.keys()) != set(COLUMNS):
            problems.append(f"{tag}: 字段集合不符")
            continue
        if r["flow"] not in {"current", "reshaped"}:
            problems.append(f"{tag}: flow 非法")
        if r["stage"] not in {"match", "anomaly"}:
            problems.append(f"{tag}: stage 非法")
        if r["type"] not in TYPES:
            problems.append(f"{tag}: type 非法")
        if r["owner"] not in MANUAL_OWNERS | {"engine", AUTONOMOUS_OWNER}:
            problems.append(f"{tag}: owner 非法 {r['owner']}")
        if r["boundary"] not in BOUNDARIES:
            problems.append(f"{tag}: boundary 非法")
        if r["t_done"] < r["t_trigger"] - EPS:
            problems.append(f"{tag}: t_done < t_trigger")
        if abs(r["dur_sec"] - (r["t_done"] - r["t_trigger"])) > 1e-6:
            problems.append(f"{tag}: dur_sec 与时间戳不一致")
        if r["is_fallback"]:
            if r["owner"] not in FALLBACK_OWNERS:
                problems.append(f"{tag}: is_fallback=True 但 owner={r['owner']}")
            if r["fallback_reason"] not in FALLBACK_REASONS:
                problems.append(f"{tag}: 回退原因非法")
        else:
            if r["fallback_reason"]:
                problems.append(f"{tag}: 非回退行却有回退原因")
        if r["owner"] == "agent+human_confirm" and r["confirm_accepted"] is None:
            problems.append(f"{tag}: 人工确认行缺 confirm_accepted（D-2）")
        if r["stage"] == "anomaly" and r["type"] == "normal" and not r["high_value"]:
            problems.append(f"{tag}: normal 任务不应有异常环节")
        if r["high_value"] and r["flow"] == "reshaped" and r["owner"] == AUTONOMOUS_OWNER:
            problems.append(f"{tag}: 高价值件不得自主执行")
        if r["stage"] == "match":
            per_task_match[r["task_id"]] = per_task_match.get(r["task_id"], 0) + 1

    for tid, cnt in per_task_match.items():
        if cnt != 1:
            problems.append(f"task {tid}: match 环节出现 {cnt} 次（应为 1）")
    if problems:
        raise ValueError("日志校验未通过:\n  " + "\n  ".join(problems[:20]))
    return []
