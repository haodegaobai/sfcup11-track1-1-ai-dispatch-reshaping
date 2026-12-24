"""按实际就绪时刻调度共享人工服务台。只观察已承诺的工作，禁止使用未来异常。"""
import heapq
import json
from statistics import mean

from authorization import cases, percentile, ENGINE, MANUAL, AI, TAKE, CONFIRM, CAP, PP, ROOT, write

GATES = {"free":0, "gate5":5, "gate15":15, "gate30":30}
POLICIES = ("current","assist","direct","first",*GATES)
ANOMALY = PP.get("ai_anomaly_sec")
OLD_ANOMALY = PP.get("cur_anomaly_manual_sec")


def replay(batch, policy, gap=4, staff=2, lag=60, record=False):
    if (not batch or policy not in POLICIES or type(staff) is not int or staff < 1
            or gap <= 0 or lag < 0 or MANUAL < ENGINE):
        raise ValueError("批次、分流、到达间隔、员工数或延迟错误")
    if len({x.task.task_id for x in batch}) != len(batch):
        raise ValueError("重复订单")
    # 事件只在需要服务或决定是否申请服务的时刻出堆。
    # 同一时刻按任务号排序。每一条承诺的人工服务都不可抢占。
    people = [(0.,j+1) for j in range(staff)]
    pending, report, response, extra, waits = [], [], [], [], []
    estimates = {}
    work = auto = fallback = 0
    old = policy == "current"
    def schedule(i, kind, born, offset):
        heapq.heappush(pending,(born+offset,batch[i].task.task_id,i,kind,born))
    for i,x in enumerate(batch):
        at = i*gap
        if x.task.high_value:
            schedule(i,"high",at,0 if old else AI)
        elif policy == "direct":
            schedule(i,"agent",at,AI)
        else:
            schedule(i,"check",at,ENGINE)
    while pending:
        ready, tid, i, kind, born = heapq.heappop(pending)
        x = batch[i]
        eta = max(0.,people[0][0]-ready)
        human = 0
        projected = ""
        if kind == "check":
            if x.hit:
                action = "engine"
            else:
                projected = eta
                if policy == "first" or (policy in GATES and eta > GATES[policy]):
                    estimates[tid] = eta
                    schedule(i,"agent",born,ENGINE+AI)
                    continue
                action, human = "manual", MANUAL-ENGINE
        elif kind == "agent":
            if policy != "direct":
                # 在检查时记录的预测等待只影响分流，不计入智能体处理时间。
                projected = estimates.pop(tid)
            auto += 1
            fallback += x.failed
            action = "fallback" if x.failed else "autonomous"
            human = TAKE if x.failed else 0
        elif kind == "high":
            action = "approval" if not old else "manual_high"
            human = MANUAL if old else CONFIRM+TAKE*x.veto
        else:
            action = "exception"
            human = OLD_ANOMALY if old else (TAKE if x.task.high_value else CONFIRM+TAKE*x.veto)
        start, worker = ready, ""
        if human:
            free, worker = heapq.heappop(people)
            start = max(ready,free)
            heapq.heappush(people,(start+human,worker))
            work += human
            waits.append(start-ready)
        end = start+human
        if kind == "exception":
            extra.append(end-born)
        else:
            response.append(end-born)
            # 只在初派完成后揭示异常，客户反馈延迟不计入异常处理时长。
            if x.task.is_anomaly:
                schedule(i,"exception",end+lag,0 if old or x.task.high_value else ANOMALY)
        if record:
            report.append(dict(policy=policy,task_id=tid,stage="exception" if kind=="exception" else "match",
                action=action,trigger=born,forecast=projected,ready=ready,worker=worker,start=start,
                wait=start-ready,service=human,end=end,latency=end-born))
    if len(response)!=len(batch) or len(extra)!=sum(x.task.is_anomaly for x in batch):
        raise ValueError("遗漏决策")
    return dict(policy=policy,gap=gap,staff=staff,match=mean(response),p95=percentile(response,.95),
                p99=percentile(response,.99),exception=mean(extra) if extra else None,
                wait=mean(waits) if waits else None,work=work/len(batch),load=work/(len(batch)*gap*staff),
                autonomous=auto,fallback=fallback,over=fallback>CAP*auto if auto else None), report


def aggregate(rows):
    out = []
    for name in POLICIES:
        items = [r for r in rows if r["policy"]==name]
        vals = {k:mean(r[k] for r in items) for k in ("match","p95","p99","work","load","autonomous")}
        valid = sum(r["over"] is not None for r in items)
        breaches = sum(r["over"] is True for r in items)
        ok = (valid==len(items) and breaches<=.05*valid and vals["load"]<=.85 and vals["p95"]<=90)
        out.append(dict(policy=name,**vals,defined=valid,breaches=breaches,eligible=ok))
    return out


def choose(rows):
    allowed = [r for r in rows if r["eligible"]]
    return min(allowed,key=lambda r:(r["match"],r["work"],r["policy"]))["policy"] if allowed else None


def main():
    fixed = cases(chronological=True)
    scenarios, events, trials = [], [], []
    for gap in (4,8,16):
        for staff in (1,2,4):
            for name in POLICIES:
                row,log = replay(fixed,name,gap,staff,record=(gap,staff)==(4,2))
                scenarios.append(row)
                events.extend(log)
    write("queue_events.csv",events)
    write("queue_grid.csv",scenarios)
    for seed in [*range(100),*range(900,1000)]:
        batch = cases(seed,chronological=True)
        for name in POLICIES:
            row,_ = replay(batch,name)
            trials.append(dict(seed=seed,group="design" if seed<100 else "holdout",**row))
    write("queue_trials.csv",trials)
    design = aggregate([r for r in trials if r["group"]=="design"])
    chosen = choose(design)
    holdout = aggregate([r for r in trials if r["group"]=="holdout"])
    result = dict(design=design,selected=chosen,holdout=holdout,grid=scenarios)
    (ROOT/"output/queue.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    print("设计组选择",chosen,"留出组",[(r["policy"],round(r["match"],3),r["breaches"]) for r in holdout])


if __name__ == "__main__":
    main()
