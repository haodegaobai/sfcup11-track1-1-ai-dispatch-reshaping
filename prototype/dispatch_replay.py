"""独立的空间与容量可行性演示。与千单计时表按 task_id 关联，不改变主指标。"""
import csv
import json
import math
import random
import sys
from dataclasses import dataclass, field
from collections import Counter
from types import MappingProxyType
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
import params
import tasks


@dataclass
class Courier:
    name: str
    x: float
    y: float
    route: list = field(default_factory=list)


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


@dataclass(frozen=True)
class Order:
    task: tasks.Task
    origin: tuple
    destination: tuple | None


@dataclass(frozen=True)
class Scenario:
    orders: tuple
    draws: MappingProxyType


def make_scenario(batch, seed=params.SEED):
    """在任何容量分配之前生成所有初址和潜在改址。原始顺序保留基准坐标。"""
    batch = tasks.require_batch(batch)
    pos = random.Random(f"geo:{seed}")

    def point():
        return pos.random() * 10, pos.random() * 10

    orders = tuple(Order(t, point(), point() if t.type == "addr_change" else None)
                   for t in batch)
    # 原版只在人工确认时抽签。用固定的 12 单参照运行绑定已有事件的抽签，
    # 其他事件使用独立的任务、阶段子流。比较策略时只读，不再按事件发生次序取样。
    human = random.Random(f"dispatch-confirm:{seed}")
    draws = {}

    def remember(key):
        draws[key] = human.random()
        return draws[key]

    _run(orders, 12, remember)
    for order in orders:
        for stage in ("match", "replan"):
            key = order.task.task_id, stage
            if key not in draws:
                draws[key] = random.Random(f"review:{seed}:{key[0]}:{stage}").random()
    return Scenario(orders, MappingProxyType(draws))


def simulate(batch, capacity=12, seed=params.SEED, *, strategy="extra", evidence=None, unrounded=False):
    if strategy not in ("extra","near","reserve","guard"):
        raise ValueError("未知指派策略")
    if type(capacity) is not int or capacity < 0:
        raise ValueError("容量应为非负整数")
    scenario = batch if isinstance(batch, Scenario) else make_scenario(batch, seed)
    tasks.require_batch(o.task for o in scenario.orders)
    return _run(scenario.orders, capacity, scenario.draws.__getitem__, strategy, evidence, unrounded)


def _run(orders, capacity, draw, strategy="extra", evidence=None, unrounded=False):
    fleet = [Courier(f"R{i:03d}", i % 10 + 0.5, i // 10 + 0.5) for i in range(100)]
    trace, assigned = [], {}

    def rank(point):
        nearby = 0
        choices = []
        for rider in fleet:
            home = rider.x, rider.y
            if distance(home, point) > 1.5:
                continue
            nearby += 1
            if len(rider.route) >= capacity:
                continue
            stops = [home] + [x[1] for x in rider.route] + [point]
            extra = distance(stops[-2], point)
            km = sum(distance(a,b) for a,b in zip(stops, stops[1:]))
            eta = km * 3 + (len(stops) - 1) * 4.5
            choices.append((extra, eta, rider.name, rider))
        return nearby, choices

    def dispatch(t, point, stage):
        nearby, options = rank(point)
        due = 45 if t.task_id % 11 == 0 else 240
        special = t.task_id % 17 == 0
        valid = [c for c in options if c[1] <= due]
        # 离驻点最近 / 只看新增路程 / 对当前负载加凸惩罚。候选排序不能使用后续异常。
        def score(c):
            km, eta, name, rider = c
            if strategy == "near":
                return 3 * distance((rider.x,rider.y), point)
            if strategy == "guard":
                # 短时限单即使零新增路程也需要停留 4.5 分钟。耗尽这项能力时加一次停留代价。
                before = eta - 3*km - 4.5
                lost = before + 4.5 <= 45 and (eta + 4.5 > 45 or len(rider.route)+1 == capacity)
                return 3*km + 4.5*(due>45 and lost)
            penalty = 4.5*(len(rider.route)/capacity)**2 if strategy=="reserve" else 0
            return 3*km + penalty

        valid.sort(key=lambda c:(score(c), c[1], c[2]))
        if evidence is not None:
            for j,c in enumerate(valid,1):
                rider = c[3]
                evidence.append(dict(strategy=strategy,task_id=t.task_id,stage=stage,rank=j,
                    rider=c[2],load=len(rider.route),home_km=distance((rider.x,rider.y),point),
                    extra_km=c[0],eta=c[1],slack=due-c[1],score=score(c)))
        if t.high_value:
            boundary = "B1"
        elif not valid or valid[0][1] > due - 5:
            boundary = "B2"
        elif special:
            boundary = "B4"
        elif stage != "match":
            boundary = "B6"
        else:
            boundary = "B0"
        chosen = None
        decision = "held"
        reason, confirmation = "", "not_required"
        if not valid:
            reason = "outside_radius" if not nearby else "at_capacity" if not options else "deadline"
            confirmation = "no_candidate"
        else:
            if boundary == "B0":
                choice, decision = valid[0], "auto"
            elif draw((t.task_id, stage)) < params.get("ai_accept_rate"):
                confirmation = "accepted"
                choice, decision = valid[0], "confirmed"
            elif len(valid) >= 2:
                confirmation = "rejected"
                choice, decision = valid[1], "takeover"
            else:
                confirmation, reason = "rejected", "rejected_no_alternative"
                choice = None
            if choice:
                chosen = choice[3]
                if t.task_id in assigned or len(chosen.route) >= capacity:
                    raise ValueError("重复或超载指派")
                chosen.route.append((t.task_id, point))
                assigned[t.task_id] = chosen
        trace.append(dict(task_id=t.task_id, stage=stage, x=round(point[0], 4), y=round(point[1], 4),
                          due_min=due, special=special, boundary=boundary, decision=decision,
                          radius_count=nearby, capacity_count=len(options), feasible_count=len(valid),
                          confirmation=confirmation, held_reason=reason,
                          candidates=" ".join(c[2] for c in valid[:3]),
                          rider=chosen.name if chosen else "", load=len(chosen.route) if chosen else "",
                          eta_min=(choice[1] if unrounded else round(choice[1], 3)) if chosen else "",
                          extra_km=(choice[0] if unrounded else round(choice[0], 4)) if chosen else ""))
    for order in orders:
        t = order.task
        dispatch(t, order.origin, "match")
        if t.type == "addr_change" and t.task_id in assigned:
            old = assigned.pop(t.task_id)
            previous = old.route.pop()
            if previous[0] != t.task_id:
                raise ValueError("原指派撤销失败")
            dispatch(t, order.destination, "replan")
            trace[-1]["revoked"] = old.name
    if len(assigned) != sum(len(c.route) for c in fleet):
        raise ValueError("负载不守恒")
    reasons = Counter(r["held_reason"] for r in trace if r["decision"] == "held")
    if sum(reasons.values()) != len(orders) - len(assigned):
        raise ValueError("未获派数量与原因汇总不符")
    return trace, dict(n=len(orders), assigned=len(assigned), held=len(orders)-len(assigned),
                       events=len(trace), held_reasons=dict(reasons),
                       capacity=capacity, max_load=max(len(c.route) for c in fleet),
                       replans=sum(r["stage"] == "replan" for r in trace),
                       boundaries={b:sum(r["boundary"] == b for r in trace)
                                   for b in ("B0","B1","B2","B4","B6")})


if __name__ == "__main__":
    scenario = make_scenario(tasks.generate())
    records, summary = simulate(scenario)
    _, one = simulate(scenario, capacity=1)
    summary["capacity_one"] = one
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "output").mkdir(exist_ok=True)
    with (ROOT / "logs/dispatch_inputs.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["task_id","type","high_value","x","y","new_x","new_y","match_draw","replan_draw"])
        for o in scenario.orders:
            tid = o.task.task_id
            writer.writerow([tid, o.task.type, o.task.high_value, *o.origin, *(o.destination or ("", "")),
                             scenario.draws[tid, "match"], scenario.draws[tid, "replan"]])
    with (ROOT / "logs/dispatch.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=[*records[0], "revoked"])
        w.writeheader()
        w.writerows(records)
    (ROOT / "output/dispatch.json").write_text(json.dumps(summary, indent=2), encoding="utf-8", newline="\n")
    print(summary)
