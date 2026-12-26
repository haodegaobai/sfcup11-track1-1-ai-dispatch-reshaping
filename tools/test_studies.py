"""独立复核二项风险、分流成本、资源占用、空间约束和论文反例。"""
from collections import defaultdict
import csv
from decimal import Decimal, localcontext
from math import dist
from statistics import mean
import unittest

import authorization as auth
from authorization import ROOT, T
import queue_study as qs
import study_tables as tables


def rows(name):
    with (ROOT/"logs"/(name+".csv")).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


class Study(unittest.TestCase):
    def test_time_decomposition(self):
        main = rows("routing_main")
        self.assertEqual(len({r["task_id"] for r in main}),1000)
        self.assertEqual([sum(float(r[k]) for r in main) for k in ("baseline","direct","first")],
                         [6930,7220,5305.5])
        for r in main:
            high,hit = r["high"]=="True",r["hit"]=="True"
            d = (11.5+75*(r["veto"]=="True") if high else 1.5+75*(r["fallback_direct"]=="True"))
            self.assertEqual(float(r["direct"]),d)
            self.assertEqual(float(r["first"]), d if high else 2+(0 if hit else d))
            self.assertEqual(r["fallback_first"]=="True",not hit and r["fallback_direct"]=="True")

    def test_paired(self):
        data = rows("routing_trials")
        self.assertEqual([int(r["decision_seed"]) for r in data],list(range(1000)))
        for k,slow,over in (("direct",374,0),("first",1,9),("chronological_first",0,1)):
            self.assertEqual(sum(float(r[k])>float(r["baseline"]) for r in data),slow)
            prefix = "chronological" if k=="chronological_first" else k
            den = "direct_den" if k=="direct" else "first_den"
            self.assertEqual(sum(10*int(r[prefix+"_fallback"])>int(r[den]) for r in data),over)
        self.assertEqual(round(mean(float(r["first"]) for r in data),6),round(5.4607105,6))

    def test_risk_independent(self):
        # Decimal 从零次回退累加至各阈值。实现与生产端的众数递推、上尾求和不同。
        count = 0
        with localcontext() as ctx:
            ctx.prec = 55
            for k,n,b in (("direct",998,72),("first",491,55)):
                data = tables.output("routing")["theory"][k]["grid"]
                self.assertEqual(len(data),71)
                for tick,row in enumerate(data,900):
                    p = Decimal(tick)/1000
                    self.assertEqual(float(p),row["p"])
                    pmf = p**n
                    cdf = [pmf]
                    for j in range(1,max(b,n//10)+1):
                        pmf *= (n-j+1)*(1-p)/(j*p)
                        cdf.append(cdf[-1]+pmf)
                    a = Decimal("0.825")
                    slow = 1-(a*a*cdf[b]+2*a*(1-a)*cdf[b-1]+(1-a)**2*cdf[b-2])
                    self.assertAlmostEqual(float(slow),row["slower"],places=12)
                    self.assertAlmostEqual(float(1-cdf[n//10]),row["over"],places=12)
                    count += 1
        self.assertEqual(count,142)

    def test_counterexample(self):
        t = tables.output("routing")["theory"]
        a,b = t["examples"]
        for x in (a,b):
            self.assertAlmostEqual(507*x["ph"]+491*x["pm"],998*.945)
        self.assertEqual(a["direct"],b["direct"])
        self.assertLess(a["first"],a["direct"])
        self.assertGreater(b["first"],b["direct"])
        self.assertAlmostEqual(507*(1.5+75*t["hit_break"]),1996)
        self.assertAlmostEqual(2755.5+75*(491*t["miss_break"]+.35),6930)
        self.assertAlmostEqual(t["wait_break"],3.25)

    def test_queue_fcfs(self):
        clocks = defaultdict(lambda:[0.,0.])
        matches = {}
        seen = set()
        data = rows("queue_events")
        for r in data:
            name = r["policy"]
            key = name,int(r["task_id"])
            self.assertNotIn((*key,r["stage"]),seen)
            seen.add((*key,r["stage"]))
            at,ready,start,service,end = (float(r[k]) for k in ("trigger","ready","start","service","end"))
            self.assertGreaterEqual(ready,at)
            self.assertEqual(start-ready,float(r["wait"]))
            self.assertEqual(start+service,end)
            self.assertEqual(end-at,float(r["latency"]))
            if r["stage"]=="match":
                self.assertEqual(at,4*(key[1]-1))
                matches[key] = end
            else:
                self.assertEqual(at,matches[key]+60)
            if service:
                a = clocks[name]
                j = a.index(min(a))
                self.assertEqual(j+1,int(r["worker"]))
                self.assertEqual(start,max(a[j],ready))
                a[j] = end
            else:
                self.assertEqual(ready,start)
                self.assertFalse(r["worker"])
        self.assertEqual(len(seen),len(qs.POLICIES)*1080)

    def test_tiny_queue(self):
        # 两个人工件同时竞争一个调度员，第一单后续异常也使用这台服务台。
        b = [auth.Case(t,False,False,False) for t in T.generate()[:2]]
        a,log = qs.replay(b,"current",gap=4,staff=1,lag=0,record=True)
        self.assertEqual([r["start"] for r in log],[2,12,24])
        self.assertEqual(a["match"],16)
        self.assertEqual(a["exception"],72)
        self.assertEqual(qs.replay(b,"current",gap=4,staff=3)[0]["match"],12)
        with self.assertRaises(ValueError):
            qs.replay(b,"current",staff=0)
        with self.assertRaises(ValueError):
            qs.replay(b+b,"direct")

    def test_no_future_initial_access(self):
        from dataclasses import replace
        data = auth.cases(chronological=True)
        masked = [replace(x,task=replace(x.task,type="normal")) for x in data]
        for k in qs.POLICIES:
            def sample(batch):
                return [r for r in qs.replay(batch,k,lag=100000,record=True)[1] if r["stage"]=="match"]
            self.assertEqual(sample(data),sample(masked))

    def test_policy_selection(self):
        data = rows("queue_trials")
        self.assertEqual(len(data),1600)
        for group,seeds in (("design",range(100)),("holdout",range(900,1000))):
            for policy in qs.POLICIES:
                subset = [r for r in data if r["group"]==group and r["policy"]==policy]
                self.assertEqual([int(r["seed"]) for r in subset],list(seeds))
                ref = next(r for r in tables.output("queue")[group] if r["policy"]==policy)
                for key in ("match","p95","p99","work"):
                    self.assertAlmostEqual(mean(float(r[key]) for r in subset),ref[key])
                self.assertEqual(sum(10*int(r["fallback"])>int(r["autonomous"]) for r in subset),ref["breaches"])
        result = tables.output("queue")
        self.assertEqual(qs.choose(result["design"]),"first")
        self.assertIsNone(qs.choose([dict(eligible=False)]))
        self.assertEqual([r["policy"] for r in result["holdout"] if r["eligible"]],["first","free"])

    def test_scores(self):
        # 从未舍入的输入和已经选择的路线重建每个可行集，含改址时的撤销。
        inputs = {r["task_id"]:r for r in rows("dispatch_inputs")}
        scores = defaultdict(list)
        for r in rows("spatial_scores"):
            scores[r["strategy"],r["task_id"],r["stage"]].append(r)
        routes = defaultdict(list)
        homes = {f"R{i:03d}":(i%10+.5,i//10+.5) for i in range(100)}
        for r in rows("spatial_decisions"):
            k,tid,stage = r["strategy"],r["task_id"],r["stage"]
            batch = scores.pop((k,tid,stage),[])
            if stage=="replan":
                old = routes[k,r["revoked_by_event"]].pop()
                self.assertEqual(old[0],tid)
            pt = tuple(float(inputs[tid][("new_" if stage=="replan" else "")+c]) for c in "xy")
            choices = []
            for rider,home in homes.items():
                if dist(home,pt)>1.5:
                    continue
                route = routes[k,rider]
                before = route[-1][2] if route else 0
                km = dist(route[-1][1] if route else home,pt)
                eta = before+3*km+4.5
                if len(route)>=12 or eta>float(r["due_min"]):
                    continue
                lost = before<=40.5 and (eta>40.5 or len(route)==11)
                val = {"extra":3*km,"near":3*dist(home,pt),"reserve":3*km+4.5*(len(route)/12)**2,
                       "guard":3*km+4.5*(lost and r["due_min"]=="240")}[k]
                choices.append((val,eta,rider))
            choices.sort()
            self.assertEqual([c[2] for c in choices],[c["rider"] for c in batch])
            for c,e in zip(choices,batch,strict=True):
                self.assertAlmostEqual(c[0],float(e["score"]))
                self.assertAlmostEqual(c[1],float(e["eta"]))
            if r["rider"]:
                _,eta,who = choices[int(r["confirmation"]=="rejected")]
                self.assertEqual(who,r["rider"])
                routes[k,who].append((tid,pt,eta))
            else:
                self.assertTrue(not choices or (len(choices)==1 and r["confirmation"]=="rejected"))
        self.assertFalse(scores)
        sample = [r for r in rows("spatial_scores") if r["task_id"]=="27" and r["strategy"]=="extra"]
        self.assertEqual([(r["rider"],round(float(r["extra_km"]),4)) for r in sample[:2]],
                         [("R039",.6059),("R028",.7044)])

    def test_spatial_pairs(self):
        data = rows("spatial_trials")
        self.assertEqual(len(data),244)
        for r in tables.output("spatial")["new"]:
            subset = [x for x in data if x["strategy"]==r["strategy"]][1:]
            self.assertEqual([int(x["seed"]) for x in subset],list(range(300000,300060)))
            for key in ("assigned","km","eta95","load_sd"):
                self.assertAlmostEqual(mean(float(x[key]) for x in subset),r[key])

    def test_old_trace_preserved(self):
        old = rows("dispatch")
        new = [r for r in rows("spatial_decisions") if r["strategy"]=="extra"]
        for a,b in zip(old,new,strict=True):
            self.assertEqual(b.pop("revoked_by_event"),a.pop("revoked"))
            b.pop("strategy")
            for k,places in (("eta_min",3),("extra_km",4)):
                if b[k]:
                    b[k] = str(round(float(b[k]),places))
            self.assertEqual(a,b)


    def test_hidden_approval_does_not_change_task_four(self):
        from dataclasses import replace
        batch = auth.cases(chronological=True)[:4]
        for veto in (False,True):
            batch[1] = replace(batch[1],veto=veto)
            log = qs.replay(batch,"gate5",record=True)[1]
            approval,decision = [next(r for r in log if r["task_id"]==k) for k in (2,4)]
            self.assertEqual((approval["start"],approval["revealed"]),(5.5,15.5))
            self.assertEqual((decision["decision_at"],decision["forecast"],decision["action"]),
                             (14,1.5,"manual"))
            self.assertEqual(decision["start"],20 if veto else 15.5)

    def test_unstarted_review_does_not_leak(self):
        # 唯一服务台在审任务 1，任务 2 排队，任务 3 在时刻 10 分流。
        for veto in (False,True):
            batch = [auth.Case(T.Task(i,"normal",i<3,False),False,False,veto and i==2)
                     for i in (1,2,3)]
            log = qs.replay(batch,"gate15",staff=1,record=True)[1]
            self.assertEqual((log[1]["start"],log[1]["revealed"]),(11.5,21.5))
            self.assertEqual((log[2]["decision_at"],log[2]["forecast"],log[2]["action"]),
                             (10,11.5,"manual"))
            self.assertEqual(log[2]["start"],96.5 if veto else 21.5)

    def test_reveal_at_decision_time(self):
        for veto in (False,True):
            batch = [auth.Case(T.Task(i,"normal",i==1,False),False,False,veto) for i in (1,2)]
            a,b = qs.replay(batch,"gate5",gap=9.5,staff=1,record=True)[1]
            self.assertEqual(a["revealed"],b["decision_at"])
            self.assertEqual(b["forecast"],75 if veto else 0)
            self.assertEqual(b["action"],"autonomous" if veto else "manual")

    def test_visible_prefix(self):
        from dataclasses import replace
        batch = auth.cases(chronological=True)[:140]
        for policy in qs.GATES:
            baseline = qs.replay(batch,policy,record=True)[1]
            for job in baseline:
                if not job["review"]:
                    continue
                i = job["task_id"]-1
                other = list(batch)
                other[i] = replace(batch[i],veto=not batch[i].veto)
                new = qs.replay(other,policy,record=True)[1]
                def prefix(log):
                    return sorted((r["task_id"],r["forecast"],r["action"]) for r in log
                                  if r["decision_at"]!="" and r["decision_at"]<job["revealed"])
                self.assertEqual(prefix(new),prefix(baseline))

    def test_nested_and_general_union(self):
        t = tables.output("routing")["theory"]
        for name,n,b,c in (("direct",998,72,99),("first",491,55,49)):
            for f in range(n+1):
                for h in range(3):
                    slow,over = f+h>b,f>c
                    self.assertEqual(slow or over,slow if name=="direct" else over)
            for row in t[name]["grid"]:
                self.assertAlmostEqual(row["union"],max(row["slower"],row["over"]),places=12)
        # 非嵌套例，n=10 时超限为 F>=2，变慢为 F+H>=3。
        r = auth.risk(10,2,.9)
        self.assertGreater(r["union"],max(r["slower"],r["over"]))
        self.assertAlmostEqual(r["union"],1-.9**10-10*.1*.9**9*(1-.175**2))

    def test_chronological_order(self):
        data = rows("routing_main")
        self.assertEqual(sum(float(r["online_first"]) for r in data),5680.5)
        self.assertEqual(sum(r["online_fallback"]=="True" for r in data),39)
        paired = rows("routing_trials")
        self.assertEqual(sum(r["first_fallback"]!=r["chronological_fallback"] for r in paired),937)
        log = [r for r in rows("queue_events") if r["policy"]=="first" and r["stage"]=="match"]
        self.assertEqual(sum(float(r["wait"]) for r in log),487)
        for r in log:
            self.assertEqual(float(r["latency"])-float(r["wait"]),
                             float(data[int(r["task_id"])-1]["online_first"]))

    def test_half_up_and_holdout_results(self):
        data = tables.output("queue")
        fixed = {r["policy"]:r for r in data["grid"] if r["gap"]==4 and r["staff"]==2}
        self.assertEqual([tables.number(fixed[k]["p99"]) for k in ("assist","direct","first")],
                         ["107.52","270.12","87.05"])
        self.assertEqual(tables.number(fixed["direct"]["load"],3),"0.928")
        self.assertEqual(tables.number(data["holdout"][2]["p95"]),"106.24")
        for group,counts in (("design",[2,5,8,7]),("holdout",[2,9,11,14])):
            self.assertEqual([r["breaches"] for r in data[group][-4:]],counts)
        self.assertEqual([tables.number(r["p99"]) for r in data["holdout"][-4:]],
                         ["71.84","49.40","47.01","55.83"])

    def test_full_precision_spatial(self):
        decisions = rows("spatial_decisions")
        for item in tables.output("spatial")["fixed"]:
            current = {r["task_id"]:r for r in decisions if r["strategy"]==item["strategy"]}
            live = [r for r in current.values() if r["rider"]]
            self.assertAlmostEqual(sum(float(r["extra_km"]) for r in live),item["km"])
            self.assertNotAlmostEqual(sum(round(float(r["extra_km"]),4) for r in live),item["km"])
            self.assertEqual(auth.percentile([float(r["eta_min"]) for r in live],.95),item["eta95"])

    def test_paper_changes(self):
        src = (ROOT/"paper/main.tex").read_text("utf-8")
        self.assertEqual(tables.verify(src),[])
        for cell in ("5.3055", "38.220", "3.25", "11.26", "91.919", "95.04", "988.45", "5.418", "5.6805", "107.52", "49.40", "4.094", "4.830", "0.4870"):
            self.assertIn(cell,src)
            self.assertTrue(tables.verify(src.replace(cell,"99.9")))


if __name__=="__main__":
    unittest.main(verbosity=2)
