"""按实际就绪时刻调度共享人工服务台。只观察已承诺的工作，禁止使用未来异常。"""
import heapq
from collections import deque
from decimal import Decimal
import json
from statistics import mean

from authorization import cases, percentile, ENGINE, MANUAL, AI, TAKE, CONFIRM, CAP, PP, ROOT, write

GATES = {"free":0, "gate5":5, "gate15":15, "gate30":30}
POLICIES = ("current","assist","direct","first",*GATES)
ANOMALY = PP.get("ai_anomaly_sec")
OLD_ANOMALY = PP.get("cur_anomaly_manual_sec")


def visible_wait(now, releases, waiting):
    """仅使用进行中工作的当前阶段终点和已排队的已知工时。"""
    pool = [max(now, t) for t in releases]
    heapq.heapify(pool)
    for job in waiting:
        heapq.heapreplace(pool, pool[0]+job["service"])
    return pool[0]-now


def replay(batch, policy, gap=4, staff=2, lag=60, record=False):
    if (not batch or policy not in POLICIES or type(staff) is not int or staff < 1
            or gap <= 0 or lag < 0 or MANUAL < ENGINE):
        raise ValueError("批次、分流、到达间隔、员工数或延迟错误")
    if len({x.task.task_id for x in batch}) != len(batch):
        raise ValueError("重复订单")
    # 真实排程。审批结束前不读取 veto，不为等待者提前绑定员工。
    # 同时刻先揭晓/释放（按工号），再处理就绪事件（按任务号）。
    events, report, response, extra, waits = [], [], [], [], []
    waiting, active = deque(), {}
    releases = [0.] * staff
    idle = [(0., j) for j in range(staff)]
    work = auto = fallback = 0
    old = policy == "current"

    def schedule(i, kind, born, offset, forecast=""):
        heapq.heappush(events, (born+offset,1,batch[i].task.task_id,kind,i,born,forecast))

    def finish(job, end):
        i = job.pop("_index")
        if job["stage"] == "match":
            response.append(end-job["trigger"])
            task = batch[i].task
            if task.is_anomaly:
                schedule(i,"exception",end+lag,0 if old or task.high_value else ANOMALY)
        else:
            extra.append(end-job["trigger"])
        if record:
            job.update(end=end,latency=end-job["trigger"])
            report.append(job)

    def start_job(job, worker, now):
        active[worker] = job
        job.update(worker=worker+1,start=now,wait=now-job["ready"])
        waits.append(job["wait"])
        releases[worker] = now+job["service"]
        heapq.heappush(events,(releases[worker],0,worker))

    for i,x in enumerate(batch):
        at = i*gap
        if x.task.high_value:
            schedule(i,"high",at,0 if old else AI)
        elif policy=="direct":
            schedule(i,"agent",at,AI)
        else:
            schedule(i,"check",at,ENGINE)
    while events:
        event = heapq.heappop(events)
        if event[1]==0:
            now,_,worker = event
            job = active[worker]
            if job["review"] and job["revealed"]=="":
                job["revealed"] = now
                job["veto"] = batch[job["_index"]].veto
                if job["veto"]:
                    # 只有此刻才追加接管，由原调度员连续处理。
                    job["service"] += TAKE
                    work += TAKE
                    releases[worker] = now+TAKE
                    heapq.heappush(events,(now+TAKE,0,worker))
                    continue
            finish(active.pop(worker),now)
            if waiting:
                start_job(waiting.popleft(),worker,now)
            else:
                heapq.heappush(idle,(now,worker))
            continue
        ready,_,tid,kind,i,born,forecast = event
        x = batch[i]
        human,review = 0,False
        if kind=="check":
            if x.hit:
                action = "engine"
            else:
                if policy in GATES:
                    forecast = visible_wait(ready,releases,waiting)
                if policy=="first" or (policy in GATES and forecast>GATES[policy]):
                    schedule(i,"agent",born,ENGINE+AI,forecast)
                    continue
                action,human = "manual",MANUAL-ENGINE
        elif kind=="agent":
            auto += 1
            fallback += x.failed
            action = "fallback" if x.failed else "autonomous"
            human = TAKE if x.failed else 0
        elif kind=="high":
            action = "manual_high" if old else "approval"
            review = not old
            human = MANUAL if old else CONFIRM
        else:
            action = "exception"
            review = not old and not x.task.high_value
            human = OLD_ANOMALY if old else (CONFIRM if review else TAKE)
        job = dict(_index=i,policy=policy,task_id=tid,stage="exception" if kind=="exception" else "match",
                   action=action,trigger=born,decision_at=born+ENGINE if forecast!="" else "",
                   forecast=forecast,ready=ready,worker="",start=ready,wait=0,service=human,
                   review=review,revealed="",veto="")
        work += human
        if not human:
            finish(job,ready)
        elif idle:
            start_job(job,heapq.heappop(idle)[1],ready)
        else:
            waiting.append(job)
    if waiting or active or len(response)!=len(batch) or len(extra)!=sum(x.task.is_anomaly for x in batch):
        raise ValueError("遗漏决策")
    if record:
        report.sort(key=lambda r:(r["ready"],r["task_id"]))
    return dict(policy=policy,gap=gap,staff=staff,match=mean(response),p95=percentile(response,.95),
                p99=percentile(response,.99),exception=mean(extra) if extra else None,
                wait=mean(waits) if waits else None,work=work/len(batch),load=work/(len(batch)*gap*staff),
                autonomous=auto,fallback=fallback,over=fallback>CAP*auto if auto else None), report


def aggregate(rows):
    out = []
    for name in POLICIES:
        items = [r for r in rows if r["policy"]==name]
        vals = {k:float(mean(Decimal(str(r[k])) for r in items)) for k in ("match","p95","p99","work","load","autonomous")}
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
