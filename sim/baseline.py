# -*- coding: utf-8 -*-
"""现状流程模拟器（§二 参数）

建模规则（论文 §2 必须原样说明）：
1. 每个任务都有"匹配"环节；异常任务在匹配后再产生"异常重调度"环节。
2. 常规任务：规则引擎以 cur_engine_ratio 的概率自动匹配（cur_engine_sec），
   其余转人工（cur_match_manual_sec）。
3. 异常任务：匹配与重调度全部由人工完成，规则引擎不介入（保守：异常件信息不全，
   固定规则无法处理）。
4. 高价值件：现状同样由人工处理（§四 "须人工确认签收或特殊流程"）。
   签收确认发生在派送环节，不计入决策周期；因此现状流不额外增加决策环节。
5. 不计排队：同一批任务并发处理，t_trigger 仅用于形成时间轴，
   决策周期 = 处理时长（与 §六 示例口径一致）。该假设在论文"局限"中声明。
"""
from __future__ import annotations

import random

import params as PP
from logspec import row
from tasks import Task


FLOW = "current"
TICK = 0.5  # 任务到达间隔（秒），仅用于时间轴，不影响周期均值


def simulate(tasks: list[Task], seed: int = PP.SEED,
             overrides: dict | None = None) -> list[dict]:
    rnd = random.Random(seed + 1)
    config = PP.simulation_params((
        "cur_engine_ratio", "cur_engine_sec", "cur_match_manual_sec",
        "cur_anomaly_manual_sec",
    ), overrides)
    engine_ratio = config["cur_engine_ratio"]
    engine_sec = config["cur_engine_sec"]
    manual_sec = config["cur_match_manual_sec"]
    anomaly_sec = config["cur_anomaly_manual_sec"]

    rows: list[dict] = []
    for t in tasks:
        t0 = (t.task_id - 1) * TICK
        note = "injected_high_value" if t.injected else ""

        # ---- 匹配环节 ----
        if t.is_anomaly:
            owner, dur, boundary = "human", manual_sec, "B0"
        elif t.high_value:
            owner, dur, boundary = "human", manual_sec, "B1"
        elif rnd.random() < engine_ratio:
            owner, dur, boundary = "engine", engine_sec, "B0"
        else:
            owner, dur, boundary = "human", manual_sec, "B0"
        rows.append(row(t.task_id, FLOW, "match", t.type, t.high_value, owner,
                        t0, dur, boundary=boundary, note=note))

        # ---- 异常环节 ----
        if t.is_anomaly:
            rows.append(row(t.task_id, FLOW, "anomaly", t.type, t.high_value,
                            "human", t0 + dur, anomaly_sec, boundary="B0", note=note))
    return rows
