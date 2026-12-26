"""延迟标签下的配对策略试验。逐单共享随机数，独立检验配对日志。"""
import csv
from decimal import Decimal
from dataclasses import dataclass
import json
from math import fsum, floor
from random import Random
from statistics import mean

from run_all import ROOT, PP, T
from paired_trials import write

ENGINE, MANUAL, AI, CONFIRM, TAKE = (PP.get(k) for k in
    ("cur_engine_sec", "cur_match_manual_sec", "ai_match_sec", "ai_confirm_sec", "ai_takeover_sec"))
CAP = PP.get("metric_fallback_cap")


@dataclass(frozen=True, slots=True)
class Case:
    task: T.Task
    hit: bool
    failed: bool
    veto: bool


def cases(seed=None, chronological=False):
    """保留原延迟组的引擎抽签次序供对账。chronological 按订单到达顺序产生引擎结果。"""
    fixed = seed is None
    tasks = T.generate(seed=PP.SEED if fixed else 100000 + seed)
    hit = Random((PP.SEED if fixed else 200000 + seed) + 1)
    acc = Random(PP.SEED + 3 if fixed else f"dispatch:accuracy:{seed}")
    accept = Random(PP.SEED + 4 if fixed else f"dispatch:accept:{seed}")
    order = tasks if chronological else sorted(tasks, key=lambda t: t.is_anomaly)
    ratio, p, a = (PP.get(k) for k in ("cur_engine_ratio", "ai_accuracy", "ai_accept_rate"))
    hits = {t.task_id for t in order if not t.high_value and hit.random() < ratio}
    return [Case(t, t.task_id in hits, acc.random() >= p, accept.random() >= a) for t in tasks]


def costs(x):
    if x.task.high_value:
        t = AI + CONFIRM + TAKE * x.veto
        return MANUAL, t, t
    direct = AI + TAKE * x.failed
    return (ENGINE if x.hit else MANUAL), direct, ENGINE + (0 if x.hit else direct)


def percentile(data, q):
    values = sorted(data)
    if not values or not 0 <= q <= 1:
        raise ValueError("分位数要求非空样本和 0 至 1 的位置")
    i = Decimal(str(q))*(len(values)-1)
    lo,hi = (Decimal(str(values[k])) for k in (int(i),min(int(i)+1,len(values)-1)))
    return float(lo+(i-int(i))*(hi-lo))


def trial(batch):
    n = len(batch)
    if not n:
        raise ValueError("空批次")
    b, d, r = zip(*(costs(x) for x in batch))
    auto = [x for x in batch if not x.task.high_value]
    miss = [x for x in auto if not x.hit]
    out = dict(n=n, hits=len(auto)-len(miss), baseline=sum(b)/n)
    for k, times, pool in (("direct",d,auto), ("first",r,miss)):
        f = sum(x.failed for x in pool)
        out.update({k:sum(times)/n, k+"_den":len(pool), k+"_fallback":f,
                    k+"_over":f > CAP*len(pool) if pool else None,
                    k+"_slower":sum(times)>sum(b)})
    return out


def tail(n, q, k):
    """P[Bin(n,q)>k]。从众数向两侧递推并归一化，避免 1-CDF 的相消。"""
    if not 0 <= q <= 1 or n < 0:
        raise ValueError("非法二项分布参数")
    if k < 0 or k >= n or q in (0,1):
        return float(n*q > k)
    m = floor((n+1)*q)
    w = [0.] * (n+1)
    w[m] = 1.
    for i in range(m,0,-1):
        w[i-1] = w[i]*i*(1-q)/((n-i+1)*q)
    for i in range(m,n):
        w[i+1] = w[i]*(n-i)*q/((i+1)*(1-q))
    return fsum(w[k+1:])/fsum(w)


def risk(n, budget, p):
    a = PP.get("ai_accept_rate")
    if not n:
        raise ValueError("无自主分母")
    slower = fsum(prob * tail(n,1-p,budget-h)
                  for h,prob in enumerate((a*a, 2*a*(1-a), (1-a)**2)))
    cap = floor(CAP*n)
    # 给定 H=h，并集等价于 F > min(b-h,cap)，即便两事件不嵌套也成立。
    union = fsum(prob*tail(n,1-p,min(budget-h,cap))
                 for h,prob in enumerate((a*a, 2*a*(1-a), (1-a)**2)))
    return dict(p=p, slower=slower, over=tail(n,1-p,cap), union=union)


def theory(rec):
    h, m, n = rec["hits"], rec["first_den"], rec["direct_den"]
    if min(h,m) <= 0 or rec["n"]-n != 2:
        raise ValueError("附录固定主样本要求两单高价值且两类均非空")
    high = 2*(AI+CONFIRM)
    rejected = 2*(1-PP.get("ai_accept_rate"))
    base = rec["baseline"] * rec["n"]
    cd, cr = high+n*AI, high+n*ENGINE+m*AI
    out = dict(hit_break=(n*ENGINE/h-AI)/TAKE, miss_break=((base-cr)/TAKE-rejected)/m,
               wait_break=MANUAL-ENGINE-AI-TAKE*(1-PP.get("ai_accuracy")),
               miss_at_cap=tail(m,CAP,floor(m*CAP)), examples=[])
    for key,den,cost in (("direct",n,cd), ("first",m,cr)):
        budget = floor((base-cost)/TAKE)
        grid = [risk(den,budget,k/1000) for k in range(900,971)]
        ok = [r["p"] for r in grid if r["union"] <= .05]
        out[key] = dict(n=den, fixed=cost, budget=budget, grid=grid,
                        first_pass=min(ok) if ok else None,
                        first_union=next((r["union"] for r in grid if r["p"] in ok),None))
    for ph in (.945,.97):
        pm = (.945*n-ph*h)/m
        out["examples"].append(dict(ph=ph, pm=pm,
            direct=(cd+TAKE*(rejected+n*.055))/rec["n"],
            first=(cr+TAKE*(rejected+m*(1-pm)))/rec["n"],
            over=tail(m,1-pm,floor(m*CAP))))
    return out


def aggregate(rows):
    out = {"baseline":mean(r["baseline"] for r in rows)}
    for k in ("direct","first"):
        diffs = [r[k]-r["baseline"] for r in rows]
        out[k] = dict(mean=mean(r[k] for r in rows), slower=sum(r[k+"_slower"] for r in rows),
                      over=sum(r[k+"_over"] for r in rows), delta=mean(diffs),
                      p05=percentile(diffs,.05), p95=percentile(diffs,.95))
    return out


def main():
    sample = cases()
    main_row = trial(sample)
    online = cases(chronological=True)
    online_row = trial(online)
    detail = []
    for x,y in zip(sample,online,strict=True):
        b,d,r = costs(x)
        high = x.task.high_value
        detail.append(dict(task_id=x.task.task_id, high=high, hit=x.hit if not high else "",
                           fallback_direct=x.failed and not high, fallback_first=x.failed and not (high or x.hit),
                           veto=x.veto and high, baseline=b, direct=d, first=r,
                           online_hit=y.hit if not high else "", online_first=costs(y)[2],
                           online_fallback=y.failed and not (high or y.hit)))
    write("routing_main.csv",detail)
    for k in ("direct","first"):
        for q in (95,99):
            main_row[f"{k}_p{q}"] = percentile([r[k] for r in detail],q/100)
    for q in (95,99):
        online_row[f"first_p{q}"] = percentile([r["online_first"] for r in detail],q/100)
    with (ROOT/"logs/paired_trials.csv").open(encoding="utf-8-sig",newline="") as f:
        paired = [r for r in csv.DictReader(f) if r["stream"]=="split" and r["rule"]=="late"]
    if len(paired) != 1000:
        raise ValueError("延迟标签更换组数量不符")
    rows, chronological = [], []
    for s, ref in enumerate(paired):
        r = trial(cases(s))
        if ((int(ref["task_seed"]),int(ref["decision_seed"]),int(ref["engine_seed"])) !=
            (100000+s,s,200000+s) or any(r[k] != float(ref[col]) for k,col in
            (("baseline","baseline"),("direct","cumulative"),("direct_den","den"),("direct_fallback","fallback")))):
            raise ValueError(f"与原延迟组不一致 {s}")
        other = trial(cases(s, chronological=True))
        chronological.append(other)
        rows.append(dict(task_seed=100000+s,decision_seed=s,engine_seed=200000+s,**r,
                         chronological_first=other["first"], chronological_slower=other["first_slower"],
                         chronological_fallback=other["first_fallback"], chronological_over=other["first_over"]))
    write("routing_trials.csv",rows)
    result = dict(main=main_row, online_main=online_row,
                  changed_batches=sum(x["first_fallback"]!=x["chronological_fallback"] for x in rows),
                  trials=aggregate(rows), chronological=aggregate(chronological),
                  theory=theory(main_row))
    (ROOT/"output/routing.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(main_row, result["trials"],result["chronological"])


if __name__ == "__main__":
    main()
