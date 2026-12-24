# -*- coding: utf-8 -*-
"""任务生成器：1000 单，固定种子，可复现（坑#4）"""
from __future__ import annotations

import random
from dataclasses import dataclass

import params as PP


@dataclass(frozen=True)
class Task:
    task_id: int
    type: str          # normal / addr_change / no_answer / reject
    high_value: bool
    injected: bool     # 是否固定注入的高价值件（坑#4：不用于估计自然发生率）

    @property
    def is_anomaly(self) -> bool:
        return self.type != "normal"


def require_batch(batch):
    """公开的成对试验和空间演示要求一个非空、无重复编号的任务序列。"""
    batch = tuple(batch)
    if not batch:
        raise ValueError("任务批次不能为空")
    seen = set()
    for t in batch:
        if type(t.task_id) is not int or t.task_id <= 0 or t.task_id in seen:
            raise ValueError(f"任务编号须为唯一正整数: {t.task_id}")
        seen.add(t.task_id)
    return batch


def generate(n: int = PP.N_TASKS, seed: int = PP.SEED,
             inject: int = PP.HIGH_VALUE_INJECT) -> list[Task]:
    """按 §四 的发生率逐单抽签；再固定注入 inject 单高价值件保证闭环可验证。

    抽签顺序：先定 type，再独立抽 high_value —— 两者独立（论文需声明该独立性假设，
    见踩坑 #9）。注入单优先选择 normal 任务，避免与异常分支纠缠（D-7）。
    """
    if type(n) is not int or type(inject) is not int or not 0 <= inject <= n:
        raise ValueError("任务数和注入数应为非负整数且 inject ≤ n")
    rnd = random.Random(seed)
    p_addr = PP.get("anom_addr")
    p_reject = PP.get("anom_reject")
    p_no_answer = PP.get("anom_no_answer")
    p_hv = PP.get("anom_high_value")

    tasks: list[Task] = []
    for i in range(1, n + 1):
        r = rnd.random()
        if r < p_addr:
            t = "addr_change"
        elif r < p_addr + p_reject:
            t = "reject"
        elif r < p_addr + p_reject + p_no_answer:
            t = "no_answer"
        else:
            t = "normal"
        hv = rnd.random() < p_hv
        tasks.append(Task(i, t, hv, False))

    # 固定注入：无条件注入 inject 单（不因自然抽样到高价值件而跳过），
    # 目的只有一个——保证"接管/确认闭环"在小样本下可验证（坑#4）。
    # 注入单不计入自然发生率的估计。
    need = inject
    for idx, t in enumerate(tasks):
        if need <= 0:
            break
        if t.type == "normal" and not t.high_value:
            tasks[idx] = Task(t.task_id, t.type, True, True)
            need -= 1
    if need:
        raise ValueError("可注入的非高价值常规任务不足")
    return tasks


def summarize(tasks: list[Task]) -> dict:
    return {
        "total": len(tasks),
        "normal": sum(t.type == "normal" for t in tasks),
        "addr_change": sum(t.type == "addr_change" for t in tasks),
        "no_answer": sum(t.type == "no_answer" for t in tasks),
        "reject": sum(t.type == "reject" for t in tasks),
        "anomaly": sum(t.is_anomaly for t in tasks),
        "anomaly_rate": round(sum(t.is_anomaly for t in tasks) / len(tasks), 4) if tasks else None,
        "high_value": sum(t.high_value for t in tasks),
        "high_value_injected": sum(t.injected for t in tasks),
    }


if __name__ == "__main__":
    ts = generate()
    import json
    print(json.dumps(summarize(ts), ensure_ascii=False, indent=2))
