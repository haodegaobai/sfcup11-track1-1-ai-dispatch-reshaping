"""Reconcile the saved CSVs directly, then exercise additional scenario boundaries."""
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
REPO = ROOT / "upstream"
sys.path[:0] = [str(REPO / name) for name in ("sim", "prototype", "tools")]
import agent_flow
import baseline
import logspec
import params
import sensitivity
import tasks

def read_log(flow):
    with (REPO / "logs" / f"{flow}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def duration(row):
    return float(row["t_done"]) - float(row["t_trigger"])

def profile(values):
    ordered = sorted(values)
    return {**{f"p{q}": ordered[math.ceil(len(values)*q/100)-1] for q in (50, 90, 95, 99)}, "mean": mean(values)}

result = {"csv": {}, "sha256": {}}
manual_ids = {}
for flow in ("current", "reshaped"):
    rows = read_log(flow)
    m = [r for r in rows if r["stage"] == "match"]
    a = [r for r in rows if r["stage"] == "anomaly"]
    assert len(m) == 1000 and {int(r["task_id"]) for r in m} == set(range(1,1001))
    assert len(a) == len({r["task_id"] for r in a})
    assert {r["task_id"] for r in a} == {r["task_id"] for r in m if r["type"] != "normal"}
    assert all(math.isfinite(duration(r)) and abs(duration(r)-float(r["dur_sec"])) < 1e-8 for r in rows)
    manual_ids[flow] = {r["task_id"] for r in rows if r["owner"] in {"human","human_takeover","agent+human_confirm","fallback_takeover"}}
    eligible = [r for r in m if r["owner"] in {"agent","fallback_takeover"} and r["type"]=="normal"]
    failures = sum(r["is_fallback"]=="True" for r in eligible)
    result["csv"][flow] = {
        "first_match":profile([duration(r) for r in m]),
        "recovered_match":profile([duration(r)+float(r["fallback_handling_sec"]) for r in m]),
        "anomaly":profile([duration(r) for r in a]),
        "manual":len(manual_ids[flow]), "eligible":len(eligible), "failures":failures,
        "anomaly_by_type":dict(Counter(r["type"] for r in a)),
    }
    result["sha256"][flow]=hashlib.sha256((REPO/"logs"/f"{flow}.csv").read_bytes()).hexdigest()
old,new = manual_ids["current"],manual_ids["reshaped"]
result["paired_manual"] = {"both":len(old & new), "only_before":len(old-new), "only_after":len(new-old),"neither":1000-len(old|new)}

# Under independent attempts, the integer count exceeds 10% from 92 failures onward.
def over_cap(acc,n=918):
    return sum(math.comb(n,k)*((1-acc)**k)*(acc**(n-k)) for k in range(math.floor(n*.10)+1,n+1))
result["binomial_exceedance"] = {str(a):over_cap(a) for a in (.90,.91,.93,.97)}
low,high=.90,.97
for _ in range(40):
    mid=(low+high)/2
    if over_cap(mid)>.05:
        low=mid
    else:
        high=mid
result["accuracy_for_at_most_5pct_exceedance"]=high
result["max_fallback_for_match_gain"]=(7.31-1.52)*1000/(918*75)

# Allow different task mixes, while pairing the two policies within every replicate.
mixes={}
for label,rates in {"5%":[.02,.01,.02],"8%":[.03,.02,.03],"12%":[.05,.03,.04]}.items():
    def both_policies(seed):
        cohort=tasks.generate(seed=seed)
        summary=[]
        for simulate in (baseline.simulate,agent_flow.simulate):
            rows=simulate(cohort,seed=seed)
            summary.append(len({r["task_id"] for r in rows if r["owner"] in logspec.MANUAL_OWNERS})/len(cohort))
        return summary
    with patch.dict(params.P,dict(zip(("anom_addr","anom_reject","anom_no_answer"),rates)) | {"scene_anomaly_total":sum(rates)}):
        samples=[both_policies(seed) for seed in range(50100,50200)]
    mixes[label]=[mean(col) for col in zip(*samples)]
result["paired_mix_100_repeats"]=mixes

# Structural invariants not enforced by the upstream validator.
rows=agent_flow.simulate(tasks.generate())
cases={
    "high_value_autonomous_failure": dict(next(r for r in rows if r["is_fallback"]),high_value=True),
    "negative_recovery":dict(next(r for r in rows if r["is_fallback"]),fallback_handling_sec=-75),
    "unknown_confirmation_value":dict(next(r for r in rows if r["confirm_accepted"] is True),confirm_accepted="pending"),
    "negative_clock":dict(rows[0],t_trigger=-2,t_done=-.5),
    "wrong_flow_owner":dict(rows[0],flow="current"),
}
result["invalid_single_rows_accepted"]={}
for name,row in cases.items():
    try:
        logspec.validate([row])
        result["invalid_single_rows_accepted"][name]=True
    except ValueError:
        result["invalid_single_rows_accepted"][name]=False

with TemporaryDirectory() as tmp:
    root=Path(tmp)
    for name in ("docs","output"):
        (root/name).mkdir()
    # 97% is within the official interval. Seed 110 happens to have no trips.
    original_simulate=agent_flow.simulate
    def scenario_with_seed(*args, **kwargs):
        return original_simulate(*args,seed=110,**kwargs)
    with patch.object(sensitivity,"ROOT",root), patch.dict(params.P,{"ai_accuracy":.97}), patch.object(agent_flow,"simulate",scenario_with_seed):
        try:
            sensitivity.main()
            result["no_trip_report"]="success"
        except Exception as exc:
            result["no_trip_report"]=f"{type(exc).__name__}: {exc}"
(ROOT/"evidence"/"independent.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
print(json.dumps(result,ensure_ascii=False,indent=2))
