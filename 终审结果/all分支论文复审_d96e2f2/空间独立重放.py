"""在 d96e2f2 根目录运行。仅复用空间输入生成器与确认抽签，独立重写可行集、排序及改址。"""
import sys,csv,math,statistics as st
from pathlib import Path
from collections import Counter
sys.path.insert(0,"prototype")
import dispatch_replay as d
out=Path(__file__).resolve().parent
homes=[(i%10+.5,i//10+.5) for i in range(100)]
def run(scene,method,retry):
 fleet=[[] for _ in homes]
 missed=[];replans=0;rescued=0;lost=0
 for order in scene.orders:
  i=order.task.task_id;due=45 if i%11==0 else 240
  choice=None
  for stage,pt in [('match',order.origin),('replan',order.destination)]:
   empty=False
   if stage=='replan':
    if pt is None:break
    if choice is None:
     missed.append(i);empty=True
     if not retry:break
    else:
     assert fleet[choice].pop()[0]==i
    replans+=1
   choices=[]
   for r,home in enumerate(homes):
    base=math.dist(home,pt)
    route=fleet[r]
    if base>1.5 or len(route)>=12:continue
    prev=route[-1][2] if route else 0
    inc=math.dist(pt,route[-1][1] if route else home)
    eta=prev+3*inc+4.5
    if eta>due:continue
    penalty=due==240 and prev<=40.5 and (eta>40.5 or len(route)==11)
    score={'near':3*base,'extra':3*inc,'reserve':3*inc+4.5*(len(route)/12)**2,'guard':3*inc+4.5*penalty}[method]
    choices.append((score,eta,r,inc))
   choices.sort();choice=None
   if choices:
    manual=order.task.high_value or choices[0][1]>due-5 or i%17==0 or stage=='replan'
    rank=int(manual and scene.draws[i,stage]>=.825)
    if rank<len(choices):
     _,eta,choice,inc=choices[rank]
     fleet[choice].append((i,pt,eta,inc))
     rescued+=int(empty)
   if stage=='replan' and choice is None and not empty:lost+=1
 final=[v for route in fleet for v in route]
 assert len({v[0] for v in final})==len(final)
 return dict(assigned=len(final),km=math.fsum(r[3] for r in final),eta95=st.quantiles([r[2] for r in final],n=100,method="inclusive")[94],load_sd=st.pstdev(map(len,fleet)),replans=replans,skipped=len(missed),ids=' '.join(map(str,missed)),rescued=rescued,held_after_replan=lost)
ref={(int(r['seed']),r['strategy']):r for r in csv.DictReader(open("logs/spatial_trials.csv",encoding="utf-8-sig"))}
rows=[];orders=d.tasks.generate()
for s in [20261127,*range(300000,300060)]:
 sc=d.make_scenario(orders,s)
 for k in ('near','extra','reserve','guard'):
  a=run(sc,k,False)
  for key in ['assigned','km','eta95','load_sd']:assert abs(float(ref[s,k][key])-a[key])<1e-8,(s,k,key)
  b=run(sc,k,True) if a['skipped'] else a
  rows.append(dict(seed=s,method=k,**a,retry_assigned=b['assigned'],retry_km=b['km'],retry_rescued=b['rescued']))
assert len(ref)==len(rows)==244
with open(out/'空间对照244行.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
for r in rows[:4]:print(r)
for k in ('near','extra','reserve','guard'):
 x=[r for r in rows[4:] if r['method']==k]
 print(k,'未触发数',sum(r['skipped'] for r in x),'涉及场景',sum(r['skipped']>0 for r in x),'均获派、重试均获派、原里程、重试里程',*[round(st.mean(r[j] for r in x),6) for j in ['assigned','retry_assigned','km','retry_km']])
 for t in [0,30]:
  y=[r for r in rows[4:] if r['method']=='extra']
  print(t,'相对extra获派数差',st.mean(a['assigned']-b['assigned'] for a,b in zip(x[t:t+30],y[t:t+30])))

