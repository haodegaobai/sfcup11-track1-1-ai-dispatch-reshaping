from pathlib import Path
from decimal import Decimal as D
from statistics import mean
import csv
out=Path(__file__).resolve().parent
def read(k):
 with open("logs/"+k+".csv",encoding="utf-8-sig") as f:return list(csv.DictReader(f))
def write(name,rows):
 with open(out/name,'w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def value(x):return D(x['t_done'])-D(x['t_trigger'])+D(x['fallback_handling_sec'])
a,b=[{x['task_id']:x for x in read(k) if x['stage']=='match'} for k in ('current','reshaped')]
assert a.keys()==b.keys() and len(a)==1000
detail=[]
for i,x in a.items():
 y=b[i]
 group='高价值' if y['high_value']=='True' else '已知异常' if y['type']!='normal' else '常规原引擎' if x['owner']=='engine' else '常规原人工'
 detail.append(dict(task_id=i,group=group,baseline=value(x),actual=value(y),saving=value(x)-value(y),fallback=int(y['is_fallback']=='True')))
write("主样本收益逐单.csv",detail)
for k in ['常规原人工','常规原引擎','常规合并','已知异常','高价值','总计']:
 z=[v for v in detail if v['group']==k or k=='总计' or k=='常规合并' and v['group'].startswith('常规')]
 print(k,len(z),{key:sum(r[key] for r in z) for key in ['baseline','actual','saving','fallback']})
# 早标签下非 A 任务现状均为 12 秒。A 组重塑时间仅含每单 1.5 秒与每次 75 秒接管。
rows=[]
for r in read('paired_trials'):
 if r['rule']!='early':continue
 n=int(r['den']);f=int(r['fallback'])
 base=D(r['baseline'])*1000;new=D(r['cumulative'])*1000
 before=base-(1000-n)*12;after=n*D('1.5')+75*f
 assert (before-n*2)%10==0 and n*2<=before<=n*12 and after<=new
 rows.append(dict(stream=r['stream'],seed=r['decision_seed'],eligible=n,fb=f,total_saved=base-new,eligible_saved=before-after,other_saved=(base-new)-(before-after),eligible_per_order=(before-after)/n))
assert len(rows)==2000
write('全批与常规归因2000行.csv',rows)
for key in ('legacy','split'):
 z=[r for r in rows if r['stream']==key]
 print(key,'全批变慢',sum(r['total_saved']<0 for r in z),'常规变慢',sum(r['eligible_saved']<0 for r in z),'全批严格变快但常规变慢',sum(r['total_saved']>0>r['eligible_saved'] for r in z),'常规持平',sum(r['eligible_saved']==0 for r in z),'常规批内单均节时的均值',mean(r['eligible_per_order'] for r in z))
for scene in ('new','p90','cost120','gap8'):
 z=[r for r in csv.DictReader(open(out/'新增情景3200行.csv',encoding='utf-8-sig')) if r['scene']==scene and r['policy']=='first']
 print(scene,'负荷>0.85',sum(float(r['load'])>.85 for r in z),'负荷>1',sum(float(r['load'])>1 for r in z),'p99>90',sum(float(r['p99'])>90 for r in z),'p95>90',sum(float(r['p95'])>90 for r in z))

