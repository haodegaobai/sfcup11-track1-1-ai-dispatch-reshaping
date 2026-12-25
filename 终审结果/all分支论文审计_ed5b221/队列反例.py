"""在 source 或复现包解压根目录调用。复用订单与随机输入，独立实现双服务台重放。"""
import sys,csv,heapq,statistics,dataclasses
from pathlib import Path
sys.path.insert(0,str(Path("tools").resolve()))
import authorization as auth,queue_study as q
from statistics import mean
out=Path(__file__).resolve().parent
b=auth.cases(chronological=True)
for veto in [False,True]:
 other=b[:]
 other[1]=dataclasses.replace(b[1],veto=veto)
 log=q.replay(other,"gate5",record=True)[1]
 print('任务2否决',veto,[(r['task_id'],r['action'],r['forecast'],r['start'],r['end']) for r in log if r['task_id'] in [2,3,4]])
def simulate(b,tau,observable):
 events=[(4*i+(1.5 if v.task.high_value else 2),i,'H' if v.task.high_value else 'M') for i,v in enumerate(b)]
 staff=[0.,0.]
 pending=[]
 lat=[];auto=set();count=0;work=0
 while events:
  t,i,k=heapq.heappop(events)
  v=b[i]
  if k=='M' and not v.hit:
   if observable:
    # 重建可见队列。正在审核的任务只计至确认结束，尚未开始的确认只预约10秒。
    pending=[job for job in pending if job[1]>t]
    pool=[t,t]
    for start,end,j,review in pending:
     if start<=t:
      pool[j]=start+10 if review and t<start+10 else end
     else:
      m=pool.index(min(pool));pool[m]+=10 if review else end-start
    wait=min(pool)-t
   else:wait=max(0,min(staff)-t)
   if wait>tau:
    heapq.heappush(events,(t+1.5,i,'A'));continue
  review=k=='H' or (k=='E' and not v.task.high_value)
  if k=='A':
   auto.add(i);count+=v.failed
  u=10+75*v.veto if review else 75 if k=='E' else 75*v.failed if k=='A' else 10*(not v.hit)
  end=t
  if u:
   j=staff.index(min(staff))
   start=max(t,staff[j]);end=start+u
   staff[j]=end;work+=u
   pending.append((start,end,j,review))
  if k!='E':
   lat.append(end-i*4)
   if v.task.is_anomaly:heapq.heappush(events,(end+60+(0 if v.task.high_value else 6.5),i,'E'))
 pct=statistics.quantiles(lat,n=100,method="inclusive")
 return dict(match=mean(lat),p95=pct[94],p99=pct[98],work=work/1000,autonomous=len(auto),fallback=count,over=int(count*10>len(auto))),auto
refs={(int(r['seed']),r['policy']):r for r in csv.DictReader(open('logs/queue_trials.csv',encoding='utf-8-sig'))}
rows=[]
for seed in [*range(100),*range(900,1000)]:
 b=auth.cases(seed,True)
 for name,tau in q.GATES.items():
  old,a=simulate(b,tau,False)
  ref=refs[seed,name]
  for k in old:
   assert abs(old[k]-((ref[k]=='True') if k=='over' else float(ref[k])))<1e-8,(seed,name,k)
  new,c=simulate(b,tau,True)
  rows.append(dict(group=ref['group'],seed=seed,policy=name,changes=len(a^c),**{f'old_{k}':v for k,v in old.items()},**new))
with open(out/'队列对照.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
for group in ['design','holdout']:
 for name in q.GATES:
  sub=[r for r in rows if r['group']==group and r['policy']==name]
  print(group,name,'变化批次',sum(r['changes']>0 for r in sub),'变化单数',sum(r['changes'] for r in sub))
  print('    ',[(k,round(mean(r[k] for r in sub),5)) for k in ('old_match','match','old_p95','p95','old_p99','p99','old_over','over','work')])

