"""独立的空间与容量可行性演示。与千单计时表按 task_id 关联，不改变主指标。"""
import csv
import json
import math
import random
import sys
from dataclasses import dataclass, field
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


def simulate(batch, capacity=12, seed=params.SEED):
    """合成半日一轮，按最小新增路程排序。存量路线只做尾插，撤销后重算距离。"""
    if type(capacity) is not int or capacity < 0:
        raise ValueError("容量应为非负整数")
    pos = random.Random(f"geo:{seed}")
    human = random.Random(f"dispatch-confirm:{seed}")
    fleet = [Courier(f"R{i:03d}", i % 10 + 0.5, i // 10 + 0.5) for i in range(100)]
    trace, assigned = [], {}

    def rank(point):
        choices = []
        for rider in fleet:
            home = rider.x, rider.y
            if len(rider.route) >= capacity or distance(home, point) > 1.5:
                continue
            stops = [home] + [x[1] for x in rider.route] + [point]
            extra = distance(stops[-2], point)
            km = sum(distance(a,b) for a,b in zip(stops, stops[1:]))
            eta = km * 3 + (len(stops) - 1) * 4.5
            choices.append((extra, eta, rider.name, rider))
        return sorted(choices, key=lambda c: (c[0], c[1], c[2]))

    def dispatch(t, point, stage):
        options = rank(point)
        due = 45 if t.task_id % 11 == 0 else 240
        special = t.task_id % 17 == 0
        valid = [c for c in options if c[1] <= due]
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
        if valid:
            if boundary == "B0":
                choice, decision = valid[0], "auto"
            elif human.random() < params.get("ai_accept_rate"):
                choice, decision = valid[0], "confirmed"
            elif len(valid) >= 2:
                choice, decision = valid[1], "takeover"
            else:
                choice = None
            if choice:
                chosen = choice[3]
                if t.task_id in assigned or len(chosen.route) >= capacity:
                    raise ValueError("重复或超载指派")
                chosen.route.append((t.task_id, point))
                assigned[t.task_id] = chosen
        trace.append(dict(task_id=t.task_id, stage=stage, x=round(point[0], 4), y=round(point[1], 4),
                          due_min=due, special=special, boundary=boundary, decision=decision,
                          candidates=" ".join(c[2] for c in valid[:3]),
                          rider=chosen.name if chosen else "", load=len(chosen.route) if chosen else "",
                          eta_min=round(choice[1], 3) if chosen else "",
                          extra_km=round(choice[0], 4) if chosen else ""))
    for t in batch:
        dispatch(t, (pos.random()*10, pos.random()*10), "match")
        if t.type == "addr_change" and t.task_id in assigned:
            old = assigned.pop(t.task_id)
            previous = old.route.pop()
            if previous[0] != t.task_id:
                raise ValueError("原指派撤销失败")
            dispatch(t, (pos.random()*10, pos.random()*10), "replan")
            trace[-1]["revoked"] = old.name
    if len(assigned) != sum(len(c.route) for c in fleet):
        raise ValueError("负载不守恒")
    return trace, dict(n=len(batch), assigned=len(assigned), held=len(batch)-len(assigned),
                       capacity=capacity, max_load=max(len(c.route) for c in fleet),
                       replans=sum(r["stage"] == "replan" for r in trace),
                       boundaries={b:sum(r["boundary"] == b for r in trace)
                                   for b in ("B0","B1","B2","B4","B6")})


if __name__ == "__main__":
    records, summary = simulate(tasks.generate())
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "output").mkdir(exist_ok=True)
    with (ROOT / "logs/dispatch.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=[*records[0], "revoked"])
        w.writeheader()
        w.writerows(records)
    (ROOT / "output/dispatch.json").write_text(json.dumps(summary, indent=2), encoding="utf-8", newline="\n")
    print(summary)
