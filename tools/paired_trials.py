"""同一任务表、同一决策流，成对比较异常标签早/晚可见。另做跨任务集独立分流试验。"""
import csv
import json
import random
from dataclasses import replace
from statistics import mean

from run_all import ROOT, T, PP, baseline, agent_flow, M


def delayed(tasks):
    hidden = {t.task_id for t in tasks if t.is_anomaly and not t.high_value}
    changed = [replace(t, type="normal") if t.task_id in hidden else t for t in tasks]
    return changed, sorted(changed, key=lambda t: t.task_id in hidden)


def match_cost(rows):
    return sum(r["t_done"] - r["t_trigger"] + r["fallback_handling_sec"]
               for r in rows if r["stage"] == "match")


def evaluate(tasks, cost, seed, accuracy, stream):
    tasks = T.require_batch(tasks)
    rows = agent_flow.simulate(tasks, seed=seed, stream=stream, overrides={"ai_accuracy": accuracy})
    den = sum(M.eligible_match(r) for r in rows)
    fallback = sum(r["is_fallback"] for r in rows)
    value = match_cost(rows)
    return dict(den=den, fallback=fallback, over=fallback > PP.get("metric_fallback_cap") * den if den else None,
                baseline=cost / len(tasks), cumulative=value / len(tasks), slower=value > cost + 1e-7)


def compare(tasks, seed, engine_seed=PP.SEED, stream="legacy"):
    tasks = T.require_batch(tasks)
    late, current_late = delayed(tasks)
    for rule, new, cur in (("early", tasks, tasks), ("late", late, current_late)):
        cost = match_cost(baseline.simulate(cur, seed=engine_seed))
        yield dict(rule=rule, **evaluate(new, cost, seed, PP.get("ai_accuracy"), stream))


def multiseed(n=1000):
    fixed = T.generate()
    for seed in range(n):
        for r in compare(fixed, seed):
            yield dict(stream="legacy", task_seed=PP.SEED, decision_seed=seed, engine_seed=PP.SEED, **r)
        # 新增重复试验分别更换任务、引擎、决策流。三种子处于互不相交的区间。
        ts = T.generate(seed=100000 + seed)
        for r in compare(ts, seed, 200000 + seed, "split"):
            yield dict(stream="split", task_seed=100000 + seed, decision_seed=seed, engine_seed=200000 + seed, **r)


def authorize(tasks):
    """只把原来合资格的常规单改为人工确认，计时与 B1 路径相同，保持抽签位置。"""
    tasks = T.require_batch(tasks)
    rows = agent_flow.simulate(tasks)
    first = {r["task_id"]: r for r in rows if r["stage"] == "match"}
    draws = random.Random(PP.SEED + 4)
    detailed = []
    for t in tasks:
        accepted = draws.random() < PP.get("ai_accept_rate")
        row = first[t.task_id]
        eligible = M.eligible_match(row)
        sec = (PP.get("ai_match_sec") + PP.get("ai_confirm_sec")
               + (0 if accepted else PP.get("ai_takeover_sec"))) if eligible else (
                   row["dur_sec"] + row["fallback_handling_sec"])
        detailed.append(dict(task_id=t.task_id, changed=eligible, confirm=accepted if eligible else None,
                             match_sec=sec))
    return detailed


def write(name, data):
    with (ROOT / "logs" / name).open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)


def transitions(trials):
    """按完整种子组合配对。返回两方向变化和两个对角单元格，拒绝缺对及重复行。"""
    grouped = {}
    for r in trials:
        key = tuple(r[k] for k in ("stream", "task_seed", "engine_seed", "decision_seed"))
        pair = grouped.setdefault(key, {})
        if r["rule"] not in ("early", "late") or r["rule"] in pair:
            raise ValueError(f"标签组错误或重复: {key}")
        if type(r["slower"]) is not bool or r["slower"] != (r["cumulative"] > r["baseline"] + 1e-10):
            raise ValueError(f"较慢标记与累计用时不符: {key}")
        pair[r["rule"]] = r["slower"]
    summary = {}
    for key, pair in grouped.items():
        if len(pair) != 2:
            raise ValueError(f"缺少配对行: {key}")
        cells = summary.setdefault(key[0], dict(neither=0, became_slower=0, ceased_slower=0, both=0))
        cell = (("neither", "became_slower"), ("ceased_slower", "both"))[pair["early"]][pair["late"]]
        cells[cell] += 1
    return summary


def main():
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "output").mkdir(exist_ok=True)
    trials = list(multiseed())
    write("paired_trials.csv", trials)
    summary = {"transitions": transitions(trials)}
    for st in ("legacy", "split"):
        for rule in ("early", "late"):
            items = [r for r in trials if r["stream"] == st and r["rule"] == rule]
            summary[st + "_" + rule] = dict(n=len(items), baseline=mean(r["baseline"] for r in items),
                mean=mean(r["cumulative"] for r in items), slower=sum(r["slower"] for r in items),
                exceed=sum(r["over"] is True for r in items),
                slower_passing=sum(r["slower"] and r["over"] is False for r in items))
    ts = T.generate()
    cost = match_cost(baseline.simulate(ts))
    summary["grid"] = [dict(accuracy=a, **evaluate(ts, cost, PP.SEED, a, "legacy"))
                       for a in (.90, .91, .93, .97)]
    confirmation = authorize(ts)
    write("confirmation_policy.csv", confirmation)
    summary["confirm_all"] = dict(changed=sum(r["changed"] for r in confirmation),
        rejected=sum(r["confirm"] is False for r in confirmation),
        cumulative=mean(r["match_sec"] for r in confirmation), intervention=1.0, fallback_rate=None)
    path = ROOT / "output/paired_trials.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    print(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
