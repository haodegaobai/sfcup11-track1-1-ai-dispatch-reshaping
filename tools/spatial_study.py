"""在相同的订单、坐标与确认抽签下，比较四种可解释指派规则。"""
import json
from statistics import mean, pstdev
from math import fsum
from authorization import ROOT, T, PP, write, percentile
import dispatch_replay as dispatch

METHODS = ("near","extra","reserve","guard")


def run(scene, seed, name, record=False):
    candidates = [] if record else None
    rows, stats = dispatch.simulate(scene,strategy=name,evidence=candidates,unrounded=True)
    final = {r["task_id"]:r for r in rows}
    live = [r for r in final.values() if r["rider"]]
    counts = [0]*100
    for r in live:
        counts[int(r["rider"][1:])] += 1
    if len(live)!=stats["assigned"] or max(counts)>12 or any(r["eta_min"]>r["due_min"] for r in live):
        raise ValueError("不可行终态")
    summary = dict(seed=seed,strategy=name,assigned=len(live),held=stats["held"],
                   km=fsum(r["extra_km"] for r in live),eta95=percentile([r["eta_min"] for r in live],.95),
                   load_sd=pstdev(counts),full=counts.count(12),
                   confirm=sum(r["confirmation"] in ("accepted","rejected") for r in rows))
    return summary,[dict(strategy=name,**r,revoked_by_event=r.get("revoked","")) for r in rows] if record else [],candidates


def main():
    tasks = T.generate()
    data, decisions, evidence = [], [], []
    for seed in [PP.SEED,*range(300000,300060)]:
        scene = dispatch.make_scenario(tasks,seed)
        for name in METHODS:
            out, events, scores = run(scene,seed,name,seed==PP.SEED)
            data.append(out)
            for r in events:
                r.pop("revoked",None)
            decisions.extend(events)
            evidence.extend(scores or [])
    write("spatial_decisions.csv",decisions)
    write("spatial_scores.csv",evidence)
    write("spatial_trials.csv",data)
    result = {"fixed":data[:4],"new":[]}
    extra = [r for r in data[4:] if r["strategy"]=="extra"]
    for name in METHODS:
        items = [r for r in data[4:] if r["strategy"]==name]
        values = {k:mean(r[k] for r in items) for k in ("assigned","held","km","eta95","load_sd","full","confirm")}
        values["km_per_assigned"] = values["km"]/values["assigned"]
        diffs = [r["assigned"]-e["assigned"] for r,e in zip(items,extra,strict=True)]
        result["new"].append(dict(strategy=name,**values,
                                  second_diff=mean(diffs[30:]), first_diff=mean(diffs[:30]),more=sum(d>0 for d in diffs),
                                  same=diffs.count(0),less=sum(d<0 for d in diffs)))
    (ROOT/"output/spatial.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(result)


if __name__ == "__main__":
    main()
