# -*- coding: utf-8 -*-
"""重塑后原型：智能体自主执行 → 人工确认 → 人工接管 三级边界

边界规则（与 docs/边界规则表.md 的编号一致）
--------------------------------------------
B0  无边界触发            → 智能体自主执行
B1  高价值件（≥5000元）    → 保留匹配时点，智能体出首推 + 人工确认（禁止自主执行）
B3  天气全局事件（情景）   → 全局降级，整批转人工接管
B5  准确率校验未通过       → 自主执行后回退 → 人工接管
B6  异常类型（改址/无人接/拒收）→ 智能体生成方案 + 人工确认；确认被拒则转接管

口径要点（论文 §3 必须写）
--------------------------
1. 回退耗时 `fallback_handling_sec` 单列，**不并入**匹配/异常周期（与坑#3 同构）。
   累计匹配另加接管成本，衡量无排队的处理耗时。
2. 采纳被拒 ≠ 回退：采纳失败发生在"人工确认"分支，不计入回退率分母。
3. 回退率分母 = **匹配环节由智能体自主决策的任务**（含事后被回退的，owner 为
   `agent` 或 `fallback_takeover`；异常单因必经人工确认不计入）。
4. 高价值件保留匹配时点（坑#8），因此匹配周期分母与现状一致，均为全部任务。
5. 随机流分离：准确率与采纳率各用独立 Random（seed+3 / seed+4），且**每个任务都消
   耗两次抽签**（即使该分支不用），使天气情景（B3）与基准的逐单决策完全对齐；
   天气窗口位置用独立 Random（seed+99）选取。

异常周期口径（评审必问）
-----------------------
确认被否决的异常单，其接管耗时（75 s）**计入**异常周期，这是对重塑侧更保守的报法；
若按 B5 回退的同口径把 75 s 单列，异常周期会显著低于表中数值（论文 §3.1 注明）。
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim"))

import params as PP            # noqa: E402
from logspec import row        # noqa: E402
from tasks import Task         # noqa: E402

FLOW = "reshaped"
TICK = 0.5


def simulate(tasks: list[Task], seed: int = PP.SEED,
             weather_window: float = 0.0,
             overrides: dict | None = None,
             circuit: int | None = None,
             circuit_window: int = 10,
             circuit_cooldown: int = 10,
             stream: str = "legacy") -> list[dict]:
    """weather_window: 全局天气事件影响的连续任务比例（0 表示关闭）。
    circuit: 滚动窗口熔断阈值。语义：同一区域最近 circuit_window 次合资格常规自主决策内
             出现 >= circuit 次回退，则该区域随后 circuit_cooldown 个合资格常规单暂停自主执行（触发时清空窗口，期末截断）。
             None 表示关闭。
    注：不能用"连续 N 单"作判据——同一区域的任务在全局序列里间隔 REGION 单，
        严格要求"连续"在 7% 回退率下几乎不可能触发（概率 ~0.03%^N），
        会导致熔断形同虚设（2026-12-14 实测：三档配置结果完全相同）。
    """
    if not 0 <= weather_window <= 1:
        raise ValueError("weather_window 必须位于 [0, 1]")
    if any(type(v) is not int or v < 1 for v in (circuit_window, circuit_cooldown)):
        raise ValueError("熔断窗口与冷却长度必须为正整数")
    if circuit is not None and (type(circuit) is not int or not 1 <= circuit <= circuit_window):
        raise ValueError("熔断阈值必须位于窗口内")
    if stream not in ("legacy", "split"):
        raise ValueError("未知随机流")
    # 保留历史序列供对账。新试验把用途和完整种子一起编码，避免 s+4 与 (s+1)+3 相同。
    def rng(purpose, offset):
        return random.Random(seed + offset if stream == "legacy" else f"dispatch:{purpose}:{seed}")
    rnd_acc = rng("accuracy", 3)
    rnd_accept = rng("accept", 4)
    rnd_weather = rng("weather", 99)
    config = PP.simulation_params((
        "ai_match_sec", "ai_anomaly_sec", "ai_confirm_sec",
        "ai_takeover_sec", "ai_accuracy", "ai_accept_rate",
    ), overrides)
    ai_match = config["ai_match_sec"]
    ai_anom = config["ai_anomaly_sec"]
    confirm = config["ai_confirm_sec"]
    takeover = config["ai_takeover_sec"]
    accuracy = config["ai_accuracy"]
    accept = config["ai_accept_rate"]

    # 虚拟区域：用于"区域性熔断"，task_id % REGION 视为同一网格
    REGION = 20
    hist: dict[int, list[bool]] = {}     # 每区域最近 circuit_window 单的回退标志
    frozen_left: dict[int, int] = {}     # 每区域剩余冻结的该区域任务数

    # 天气全局事件的连续窗口（B3）：整段降级为人工接管
    weather_ids: set[int] = set()
    if tasks and weather_window > 0:
        k = max(1, int(len(tasks) * weather_window))
        start = rnd_weather.randrange(len(tasks) - k + 1)
        weather_ids = {tasks[i].task_id for i in range(start, start + k)}

    rows: list[dict] = []
    for t in tasks:
        t0 = (t.task_id - 1) * TICK
        note = "injected_high_value" if t.injected else ""

        # 每个任务固定消耗两次抽签：分支不用也消耗，保证天气/熔断等情景切换时
        # 逐单决策与基准完全一致（审计 M5）。
        u_acc = rnd_acc.random()
        u_accept = rnd_accept.random()

        # ---------- B3 全局天气事件：整段降级 ----------
        if t.task_id in weather_ids:
            rows.append(row(t.task_id, FLOW, "match", t.type, t.high_value,
                            "human_takeover", t0, takeover, boundary="B3",
                            note=(note + ";weather_global_event").strip(";")))
            if t.is_anomaly:
                rows.append(row(t.task_id, FLOW, "anomaly", t.type, t.high_value,
                                "human_takeover", t0 + takeover, takeover, boundary="B3"))
            continue

        # ---------- B1 高价值件：保留匹配时点 + 人工智能确认 ----------
        if t.high_value:
            ok = u_accept < accept
            dur = ai_match + confirm + (0 if ok else takeover)
            rows.append(row(t.task_id, FLOW, "match", t.type, t.high_value,
                            "agent+human_confirm", t0, dur,
                            confirm_accepted=ok, boundary="B1", note=note))
            if t.is_anomaly:
                rows.append(row(t.task_id, FLOW, "anomaly", t.type, t.high_value,
                                "human_takeover", t0 + dur, takeover, boundary="B1"))
            continue

        # ---------- B6 异常：智能体生成 + 人工确认 ----------
        if t.is_anomaly:
            rows.append(row(t.task_id, FLOW, "match", t.type, t.high_value,
                            "agent", t0, ai_match, boundary="B6"))
            ok = u_accept < accept
            dur = ai_anom + confirm + (0 if ok else takeover)
            rows.append(row(t.task_id, FLOW, "anomaly", t.type, t.high_value,
                            "agent+human_confirm", t0 + ai_match, dur,
                            confirm_accepted=ok, boundary="B6",
                            note="" if ok else "confirm_rejected"))
            continue

        # ---------- B0 常规：自主执行，B5 校验失败则回退 ----------
        region = t.task_id % REGION
        if circuit is not None and frozen_left.get(region, 0) > 0:
            # 熔断中：该区域暂停自主执行，直接转人工接管（不产生回退）
            frozen_left[region] -= 1
            rows.append(row(t.task_id, FLOW, "match", t.type, t.high_value,
                            "human_takeover", t0, takeover, boundary="B5",
                            note="circuit_open"))
            continue

        h = hist.setdefault(region, [])
        if u_acc < accuracy:
            h.append(False)
            if len(h) > circuit_window:
                h.pop(0)
            rows.append(row(t.task_id, FLOW, "match", t.type, t.high_value,
                            "agent", t0, ai_match, boundary="B0", note=note))
        else:
            h.append(True)
            if len(h) > circuit_window:
                h.pop(0)
            rows.append(row(t.task_id, FLOW, "match", t.type, t.high_value,
                            "fallback_takeover", t0, ai_match,
                            is_fallback=True, fallback_reason="accuracy_check_failed",
                            fallback_handling_sec=takeover, boundary="B5", note=note))
            if circuit is not None and sum(h) >= circuit:
                frozen_left[region] = circuit_cooldown
                hist[region] = []
    return rows
