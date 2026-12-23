# -*- coding: utf-8 -*-
"""日志长表结构 + 强制校验（对应 docs/日志字段规范_v2.md）"""
from __future__ import annotations

import math
from collections import defaultdict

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

def row(task_id: int, flow: str, stage: str, type_: str, high_value: bool,
        owner: str, t_trigger: float, dur: float, *,
        is_fallback: bool = False, fallback_reason: str = "",
        fallback_handling_sec: float = 0.0, confirm_accepted=None,
        boundary: str = "B0", note: str = "") -> dict:
    """构造一行日志；dur 是本次决策耗时，t_done 由 trigger+dur 推出。"""
    return {
        "task_id": task_id, "flow": flow, "stage": stage, "type": type_,
        "high_value": high_value, "owner": owner,
        "t_trigger": round(float(t_trigger), 3),
        "t_done": round(float(t_trigger) + float(dur), 3),
        "dur_sec": round(round(float(t_trigger) + float(dur), 3) - round(float(t_trigger), 3), 3),
        "is_fallback": is_fallback,
        "fallback_reason": fallback_reason,
        "fallback_handling_sec": round(float(fallback_handling_sec), 3),
        "confirm_accepted": confirm_accepted,
        "boundary": boundary, "note": note,
    }


def allowed_actions(r):
    """Return allowed (owner, boundary) pairs for the observed task and stage."""
    match = r["stage"] == "match"
    if r["flow"] == "current":
        if not match or r["type"] != "normal":
            return {("human", "B0")}
        if r["high_value"]:
            return {("human", "B1")}
        return {("engine", "B0"), ("human", "B0")}

    weather = {("human_takeover", "B3")}
    if r["high_value"]:
        return weather | {("agent+human_confirm" if match else "human_takeover", "B1")}
    if r["type"] != "normal":
        return weather | {("agent" if match else "agent+human_confirm", "B6")}
    return weather | {("agent", "B0"), ("human_takeover", "B5"), ("fallback_takeover", "B5")}


def validate(rows, *, total_tasks=None, expected_tasks=None, expected_flow=None, scenario=None):
    """验证单条流水线。任务清单可额外识别整单遗失、编号替换和标签篡改。"""
    if total_tasks is not None and (type(total_tasks) is not int or total_tasks < 0):
        raise ValueError("total_tasks 应为非负整数")
    if not rows and total_tasks != 0 and expected_tasks != []:
        raise ValueError("空日志没有任务清单或总数为零的依据")

    groups = defaultdict(dict)
    flow = expected_flow
    for i, r in enumerate(rows, 2):
        def require(ok, message):
            if not ok:
                raise ValueError(f"CSV 第 {i} 行: {message}")

        require(isinstance(r, dict) and set(r) == set(COLUMNS), "字段集合错误")
        tid = r["task_id"]
        require(type(tid) is int and tid > 0, "任务编号错误")
        require(r["flow"] in ("current", "reshaped"), "未知流程")
        if flow is None:
            flow = r["flow"]
        require(r["flow"] == flow, "混入另一流程")
        stage = r["stage"]
        require(stage in ("match", "anomaly") and r["type"] in TYPES, "环节或类型错误")
        require(type(r["high_value"]) is bool and type(r["is_fallback"]) is bool, "需要布尔值")
        for field in ("t_trigger", "t_done", "dur_sec", "fallback_handling_sec"):
            v = r[field]
            require(type(v) in (int, float) and math.isfinite(v) and v >= 0, f"{field} 时间非法")
        require(abs(r["t_done"] - r["t_trigger"] - r["dur_sec"]) < 1e-6, "时间差不符")
        require((r["owner"], r["boundary"]) in allowed_actions(r), "主体与边界不符")
        fallback = r["owner"] == "fallback_takeover"
        require(r["is_fallback"] == fallback, "回退标志与主体不符")
        require(r["fallback_reason"] == ("accuracy_check_failed" if fallback else ""), "回退原因不符")
        require((r["fallback_handling_sec"] > 0) == fallback, "回退接管成本不符")
        confirm = r["confirm_accepted"]
        require(type(confirm) is bool if r["owner"] == "agent+human_confirm" else confirm is None,
                "确认结果与主体不符")
        require(type(r["note"]) is str, "备注格式错误")
        require(stage not in groups[tid], "同一任务重复记录环节")
        groups[tid][stage] = r

    if total_tasks is not None and len(groups) != total_tasks:
        raise ValueError("日志任务数与分母不符")
    if expected_tasks is not None:
        inventory = {t.task_id: (t.type, t.high_value) for t in expected_tasks}
        if len(inventory) != len(expected_tasks) or inventory.keys() != groups.keys():
            raise ValueError("输入任务与日志编号不一致")
    for tid, stages in groups.items():
        match = stages.get("match")
        if match is None or ("anomaly" in stages) != (match["type"] != "normal"):
            raise ValueError(f"任务 {tid} 缺失或多出环节")
        labels = match["type"], match["high_value"]
        if expected_tasks is not None and inventory[tid] != labels:
            raise ValueError(f"任务 {tid} 标签与输入不符")
        if "anomaly" in stages:
            a = stages["anomaly"]
            if ((a["type"], a["high_value"]) != labels or a["t_trigger"] + EPS < match["t_done"]
                    or a["boundary"] != match["boundary"]):
                raise ValueError(f"任务 {tid} 异常与匹配环节不一致")
    if rows:
        # 主指标必须按真实任务、相同顺序和配置重放。无清单时只校验所给任务。
        from tasks import Task
        import baseline
        import agent_flow
        tasks = expected_tasks if expected_tasks is not None else [
            Task(tid, g["match"]["type"], g["match"]["high_value"],
                 "injected_high_value" in g["match"]["note"].split(";"))
            for tid, g in groups.items()]
        simulate = baseline.simulate if flow == "current" else agent_flow.simulate
        replay = simulate(tasks, **(scenario or {}))
        if len(replay) != len(rows):
            raise ValueError("重放记录数不符")
        for i, (actual, target) in enumerate(zip(rows, replay), 2):
            for key in COLUMNS:
                if actual[key] != target[key]:
                    raise ValueError(f"CSV 第 {i} 行与场景重放不符: {key} "
                                     f"应为 {target[key]!r}，实为 {actual[key]!r}")
    return []


def read_csv(path):
    """从落盘文件严格还原长表。拒绝多余列、伪布尔和乱序表头。"""
    import csv
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise ValueError("日志表头异常")
        rows = []
        for r in reader:
            if None in r or None in r.values():
                raise ValueError("日志字段数异常")
            r["task_id"] = int(r["task_id"])
            for key in ("t_trigger", "t_done", "dur_sec", "fallback_handling_sec"):
                r[key] = float(r[key])
            for key in ("high_value", "is_fallback", "confirm_accepted"):
                if key == "confirm_accepted" and r[key] == "":
                    r[key] = None
                elif r[key] in ("True", "False"):
                    r[key] = r[key] == "True"
                else:
                    raise ValueError(f"{key} 布尔值错误")
            rows.append(r)
    return rows
