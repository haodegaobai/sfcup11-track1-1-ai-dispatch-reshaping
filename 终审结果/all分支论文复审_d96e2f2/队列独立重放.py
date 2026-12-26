"""在 d96e2f2 根目录运行，不导入仓库的任务、决策、排程或统计代码。"""
from pathlib import Path
from random import Random
from statistics import mean,quantiles
from collections import Counter
import csv,heapq
out=Path(__file__).resolve().parent
def read(path):
 with open(path,encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write(name,rows):
 with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def batch(s):
 fixed=s is None
 task=Random(20261127 if fixed else 100000+s)
 eng=Random(20261128 if fixed else 200001+s)
 acc=Random(20261130 if fixed else 'dispatch:accuracy:'+str(s))
 review=Random(20261131 if fixed else 'dispatch:accept:'+str(s))
 new=True;data=[]
 for i in range(1000):
  abnormal=task.random()<.08;high=task.random()<.003
  if new and not high and not abnormal: high=True; new=False
  data.append((abnormal,high,not high and eng.random()<.5,acc.random(),review.random()>=.825))
 return data
gate={'free':0,'gate5':5,'gate15':15,'gate30':30}
policies=['current','assist','direct','first',*gate]
def simulate(b,name,g=4,c=2,p=.93,take=75):
 # 实际排程依照 FCFS 在服务请求就绪时计算；分流时另行从历史重建可见队列。
 old=name=='current'
 ev=[(i*g+(0 if old else 1.5) if x[1] else i*g+(1.5 if name=='direct' else 2),i,'H' if x[1] else 'A' if name=='direct' else 'M') for i,x in enumerate(b)]
 heapq.heapify(ev)
 finish=[0]*c
 outstanding=[];m=[];e=[];wait=[]
 auto=fail=work=0
 while ev:
  t,i,k=heapq.heappop(ev)
  abnormal,high,hit,draw,veto=b[i]
  if k=='M' and not hit:
   if name in gate:
    pool=[t]*c
    outstanding=[v for v in outstanding if v[1]>t]
    for start,end,j,is_review in outstanding:
     if start<=t:
      pool[j]=start+10 if is_review and t<start+10 else end
     else:
      worker=pool.index(min(pool));pool[worker]+=10 if is_review else end-start
    eta=min(pool)-t
   if name=='first' or name in gate and eta>gate[name]:
    heapq.heappush(ev,(t+1.5,i,'A'));continue
  review=not old and (k=='H' or k=='E' and not high)
  if k=='A':
   auto+=1;fail+=draw>=p
  u=10+take*veto if review else 12 if k=='H' else (60 if old else take) if k=='E' else take*(draw>=p) if k=='A' else 10*(not hit)
  end=t
  if u:
   j=finish.index(min(finish))
   start=max(t,finish[j]);end=start+u;wait.append(start-t);finish[j]=end;work+=u
   if name in gate: outstanding.append((start,end,j,review))
  if k=='E':e.append(end-t+(0 if old or high else 6.5))
  else:
   m.append(end-i*g)
   if abnormal:heapq.heappush(ev,(end+60+(0 if old or high else 6.5),i,'E'))
 assert len(m)==1000 and len(e)==sum(z[0] for z in b)
 a=quantiles(m,n=100,method='inclusive')
 return dict(match=mean(m),p95=a[94],p99=a[98],exception=mean(e),wait=mean(wait),work=work/1000,load=work/(1000*g*c),autonomous=auto,fallback=fail,over=fail*10>auto if auto else '')
def compare(pred,row):
 for k,v in pred.items():
  if k=='over':assert str(v)==row[k]
  else:assert abs(v-float(row[k]))<1e-8,(row,k,v)
grid=read('logs/queue_grid.csv')
for r in grid:compare(simulate(batch(None),r['policy'],int(r['gap']),int(r['staff'])),r)
assert len(grid)==72
tr=read('logs/queue_trials.csv')
prior={(r['policy'],r['seed']):r for r in read(out/'上轮独立对照.csv')}
n=0;checked=[]
for r in tr:
 k=r['policy'];s=r['seed']
 pred=simulate(batch(int(s)),k);compare(pred,r)
 if k in gate:
  z=prior[k,s]
  for key in ['match','p95','p99','work','autonomous','fallback','over']:
   assert abs(float(z[key])-pred[key])<1e-8
  n+=1
 checked.append(dict(seed=s,group=r['group'],policy=k,**pred))
assert n==800 and len(checked)==1600 and len({(r['policy'],r['seed']) for r in checked})==1600
write("队列独立复算1600行.csv",checked)
print('72 个固定场景、1600 行跨批次重放、800 行上一轮独立对照全部一致')
x={(r['policy'],r['seed']):r for r in checked if r['group']=='holdout'}
pairs=[(x['free',str(s)],x['first',str(s)]) for s in range(900,1000)]
print("阈值0减引擎优先",[(k,mean(a[k]-b[k] for a,b in pairs),sum(a[k]>b[k] for a,b in pairs)) for k in ['match','p95','p99','work']])
print(Counter((a['match']>b['match'],a['p99']>b['p99']) for a,b in pairs))
def summary(rows):
 for k in policies:
  a=[r for r in rows if r['policy']==k]
  d={j:mean(r[j] for r in a) for j in ['match','p95','p99','work','load','exception']}
  over=sum(r['over']==True for r in a)
  ok=min(r['autonomous'] for r in a)>0 and over<=.05*len(a) and d['load']<=.85 and d['p95']<=90
  yield dict(scene=rows[0]['scene'],policy=k,**d,over=over if k not in ('current','assist') else '',feasible=ok)
new=[];stats=[]
for label,p,take,g in [('new',.93,75,4),('p90',.90,75,4),('cost120',.93,120,4),('gap8',.93,75,8)]:
 rows=[]
 for s in range(1000,1100):
  b=batch(s)
  for k in policies:rows.append(dict(scene=label,seed=s,policy=k,**simulate(b,k,g=g,p=p,take=take)))
 new.extend(rows);stats.extend(summary(rows))
write("新增情景3200行.csv",new);write("新增情景汇总.csv",stats)
for r in stats:
 if r['policy'] in ('first','free','gate5') or r['feasible']:print(r['scene'],r['policy'],*[round(r[k],4) for k in ['match','p95','p99','load','over']],r['feasible'])

