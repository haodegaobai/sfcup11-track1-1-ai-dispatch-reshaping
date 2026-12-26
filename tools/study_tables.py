"""对照实际产物生成预期表格和关键数值片段，供排版前校验。"""
import json
import csv
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def output(name):
    return json.loads((ROOT/"output"/(name+".json")).read_text("utf-8"))


def number(value, digits=2):
    """十进制四舍五入仅用于最终展示，不参与判断。"""
    return str(Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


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
        staff.append(fmt(name,*[number(grid[k,c]['match'],2) for c in (1,2,4)],
                         number(row['p99'],2),number(row['exception'],2),number(row['load'],3)))
    policies = []
    labels = ("现状","仅辅助","直接匹配","引擎优先","阈值 0","阈值 5","阈值 15","阈值 30")
    for label,dev,r in zip(labels,q["design"],q["holdout"],strict=True):
        policies.append(fmt(label, number(dev["match"]),number(dev["p95"]),number(dev["load"],3),
                            dev["breaches"] if dev["defined"] else "---",
                            *[number(r[k]) for k in ("match","p95","p99","work")],
                            r["breaches"] if r["defined"] else "---"))
    spatial = []
    for name,r in zip(("驻点最近","新增路程","负载惩罚","保留余量"),s["new"],strict=True):
        spatial.append(fmt(name,*[number(r[k],2) for k in ("assigned","km","eta95","load_sd")],
                           f"{r['more']} / {r['same']} / {r['less']}"))
    routing, example = [], []
    m = a["main"]
    for k,label in (("direct","直接匹配"),("first","引擎优先（补抽）")):
        r = a["trials"][k]
        routing.append(fmt(label,f"{m[k+'_fallback']}/{m[k+'_den']}",number(m[k],4),
                           m[k+"_p95"],m[k+"_p99"],number(r['mean'],3),r["slower"],r["over"]))
    online = a["online_main"]
    chron = a["chronological"]["first"]
    routing.append(fmt("引擎优先（到达）",f"{online['first_fallback']}/{online['first_den']}",
                       number(online["first"],4),online["first_p95"],online["first_p99"],
                       number(chron["mean"],3),chron["slower"],chron["over"]))
    for label,r in zip(("两组同率","未命中更难"),a["theory"]["examples"],strict=True):
        example.append(fmt(label,*[pct(r[k]) for k in ("ph","pm")],
                           number(r['direct'],3),number(r['first'],3),pct(r["over"])))
    return {k:"\n".join(v) for k,v in (("staff",staff),("policies",policies),("spatial",spatial),
                                        ("routing",routing),("example",example))}


def pct(x):
    return number(Decimal(str(x))*100,3)+r"\%"


def paired_queue():
    """从两方案同批行独立恢复取舍，避免把两个均值之差当成逐批结论。"""
    with (ROOT/"logs/queue_trials.csv").open(encoding="utf-8-sig",newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["group"]=="holdout" and r["policy"] in ("free","first")]
    data = {(int(r["seed"]),r["policy"]):r for r in rows}
    if len(rows)!=200 or set(data)!={(i,p) for i in range(900,1000) for p in ("free","first")}:
        raise ValueError("留出批次配对错误")
    diff = {k:[Decimal(data[i,"free"][k])-Decimal(data[i,"first"][k]) for i in range(900,1000)]
            for k in ("match","p99","p95","work")}
    means = {k:number(sum(v)/100) for k,v in diff.items()}
    pairs = list(zip(diff["match"],diff["p99"],strict=True))
    a,b,c = (sum(test(x,y) for x,y in pairs) for test in
              (lambda x,y:x>0>y,lambda x,y:x<0 and y<0,lambda x,y:x>0 and y>0))
    return [f"阈值 0 有 {a} 批均值更高但 P99 更低，{b} 批两者都更低，{c} 批两者都更高",
            f"每单匹配延长 {means['match']} 秒、人工工作增加 {means['work']} 秒，批内 P99 均值减少 {means['p99'].lstrip('-')} 秒",
            f"批内 P95 则在全部 {sum(x>0 for x in diff['p95'])} 批上升"]


def verify(tex):
    a = output("routing")
    t, tr, c = a["theory"], a["trials"], a["chronological"]["first"]
    d,r = tr["direct"], tr["first"]
    m = a["main"]
    online = a["online_main"]
    main_time = next(row["match"] for row in output("queue")["grid"] if
                     (row["staff"],row["gap"],row["policy"])==(2,4,"first"))
    facts = paired_queue()+[
        fmt("累计匹配均值（秒/单）",number(tr["baseline"],3),number(d["mean"],3),
            number(c["mean"],3),number(r["mean"],3)),
        fmt("慢于同批现状（组）","---",d["slower"],c["slower"],r["slower"]),
        fmt(r"回退率超过 10\%（组）","---",d["over"],c["over"],r["over"]),
        f"到达次序下，引擎优先为 {number(online['first'],4)} 秒",
        f"有 {a['changed_batches']} 批的引擎优先回退数发生变化",
        f"{number(main_time,4)}-{number(online['first'],4)}={number(main_time-online['first'],4)}",
        "并集风险分别为 "+" 和 ".join(pct(t[k]["first_union"]) for k in ("direct","first")),
        "直接匹配的超限必然变慢","引擎优先的变慢必然超限",
        "系统撤销旧指派并释放负载","未完成的审批只计 10 秒","从第 2 行起按",
        "69/998=6.91","76/998=7.62",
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
