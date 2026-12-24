"""对照实际产物生成预期表格和关键数值片段，供排版前校验。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def output(name):
    return json.loads((ROOT/"output"/(name+".json")).read_text("utf-8"))


def fmt(*cells):
    return " & ".join(str(c) for c in cells) + r" \\"


def tables():
    q = output("queue")
    s = output("spatial")
    a = output("routing")
    grid = { (r["policy"],r["staff"]):r for r in q["grid"] if r["gap"]==4}
    staff = []
    for k,name in zip(("current","assist","direct","first"),("现状","仅辅助","直接匹配","引擎优先")):
        row = grid[k,2]
        staff.append(fmt(name,*[f"{grid[k,c]['match']:.2f}" for c in (1,2,4)],
                         f"{row['p99']:.2f}",f"{row['exception']:.2f}",f"{row['load']:.3f}"))
    policies = []
    labels = ("现状","仅辅助","直接匹配","引擎优先","阈值 0","阈值 5","阈值 15","阈值 30")
    for label,dev,r in zip(labels,q["design"],q["holdout"],strict=True):
        count = f"{dev['breaches']} / {r['breaches']}" if dev["defined"] else "---"
        policies.append(fmt(label,f"{dev['match']:.2f}",*[f"{r[k]:.2f}" for k in ("match","p95","p99","work")],count))
    spatial = []
    for name,r in zip(("驻点最近","新增路程","负载惩罚","保留余量"),s["new"],strict=True):
        spatial.append(fmt(name,*[f"{r[k]:.2f}" for k in ("assigned","km","eta95","load_sd")],
                           f"{r['more']} / {r['same']} / {r['less']}"))
    routing, example = [], []
    m = a["main"]
    for k,label in (("direct","直接匹配"),("first","引擎优先")):
        r = a["trials"][k]
        routing.append(fmt(label,f"{m[k+'_fallback']}/{m[k+'_den']}",f"{m[k]:.4f}",
                           m[k+"_p95"],m[k+"_p99"],f"{r['mean']:.3f}",r["slower"],r["over"]))
    for label,r in zip(("两组同率","未命中更难"),a["theory"]["examples"],strict=True):
        example.append(fmt(label,*[pct(r[k]) for k in ("ph","pm")],
                           f"{r['direct']:.3f}",f"{r['first']:.3f}",pct(r["over"])))
    return {k:"\n".join(v) for k,v in (("staff",staff),("policies",policies),("spatial",spatial),
                                        ("routing",routing),("example",example))}


def pct(x):
    return f"{100*x:.3f}"+r"\%"


def verify(tex):
    a = output("routing")
    t, tr, c = a["theory"], a["trials"], a["chronological"]["first"]
    d,r = tr["direct"], tr["first"]
    m = a["main"]
    facts = [
        fmt("累计匹配均值（秒/单）",f"{tr['baseline']:.3f}",f"{d['mean']:.3f}",f"{r['mean']:.3f}"),
        fmt("慢于同批现状（组）","---",d["slower"],r["slower"]),
        fmt(r"回退率超过 10\%（组）","---",d["over"],r["over"]),
        f"主样本降至 {m['first']:.3f} 秒",
        f"次数从直接匹配的 {d['slower']} 次降至 {r['slower']} 次，回退超限却从 {d['over']} 次增至 {r['over']} 次",
        f"命中引擎。这 {m['hits']} 单若直接交智能体，会有 {m['direct_fallback']-m['first_fallback']} 次回退",
        f"超过约 {100*t['hit_break']:.2f}"+r"\%",
        f"低于约 {100*t['miss_break']:.2f}"+r"\%",
        f"节余仅为 {t['wait_break']:.2f} 秒",
        f"概率仍约为 {100*t['miss_at_cap']:.1f}"+r"\%",
        f"按到达顺序重抽后，引擎优先均值为 {c['mean']:.3f} 秒，变慢 {c['slower']} 组，超限 {c['over']} 组",
        "网格值分别为 "+" 和 ".join(pct(t[k]["first_pass"]) for k in ("direct","first")),
    ]
    for metric,label in (("slower","变慢"),("over","超限")):
        facts.append(label+"概率分别为 "+" 和 ".join(pct(t[k]["grid"][30][metric]) for k in ("direct","first")))
    for k in ("direct","first"):
        facts.append(f"[{tr[k]['p05']:.3f},{tr[k]['p95']:.3f}]")
    if output("queue")["selected"] != "first":
        return ["排队试验选择已变化，请修订结论"]
    problems = ["试验表不符 "+k for k,body in tables().items() if tex.count(body)!=1]
    return problems+["授权结论与输出不符 "+part for part in facts if part not in tex]
