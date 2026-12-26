"""从本版日志独立核对论文选定的 210 格。仅使用标准库，按标题定位表格。

项目根目录执行 python reviews/ed5b221/check_cells.py。
适用于从 ed5b221 修订后的表头和顺序，不覆盖论文全部数字。
"""
import csv
from pathlib import Path
import re
from decimal import Decimal as D, ROUND_HALF_UP
import statistics
import math
from statistics import mean
if not __debug__:
    raise RuntimeError("请使用默认解释器，不要关闭断言")
s=Path("paper/main.tex").read_text(encoding="utf-8").splitlines()
def logs(n):
    with open('logs/'+n+'.csv',encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def pos(start):
    return next(i for i,l in enumerate(s) if l.startswith(start))
def mu(rs,k):return mean(D(r[k]) for r in rs)
def pct(data,p):return statistics.quantiles(data,n=100,method="inclusive")[p-1]
allcells=[]
def verify(i,nums):
    parts=s[i].split('&')[1:]
    for j,v in enumerate(nums):
        if v is None:continue
        vals=v if isinstance(v,tuple) else (v,)
        fields=re.findall(r'-?\d+(?:\.\d+)?',parts[j])
        assert len(vals)==len(fields),(i,j,parts[j],vals)
        for display,num in zip(fields,vals):
            assert D(display)==D(str(num)).quantize(D(display),rounding=ROUND_HALF_UP),(i+1,j+2,display,num)
        allcells.append((i,j))
def primary(n):
    data=logs(n)
    m=[r for r in data if r['stage']=='match']
    e=[r for r in data if r['stage']=='anomaly']
    humans={r['task_id'] for r in data if r['owner'] not in ('engine','agent')}
    v=lambda r:D(r['t_done'])-D(r['t_trigger'])
    m0=[v(r) for r in m]
    m1=[v(r)+D(r['fallback_handling_sec']) for r in m]
    a=[v(r) for r in e]
    f=sum(r['is_fallback']=='True' for r in m)
    den=sum(r['type']=='normal' and r['owner'] in ('agent','fallback_takeover') for r in m)
    return [mean(m0),mean(a),D(len(humans))/10,D(100*f)/den if den else None,mean(m1),pct(m1,95),pct(a,95)],humans,(f,den)
before,x,_=primary("current")
after,y,fb=primary("reshaped")
for j,(b,a) in enumerate(zip(before,after)):
    vals=[b,a,100*(a/b-1) if j in (0,1,2,4) else None]
    start=pos('指标 & 现状 & 重塑')+2
    verify(start+j,vals)
    if j<4:verify(pos("指标（单位）")+2+j,vals)
    if j==3:verify(start+j,[None,None,None,fb])
verify(pos('现状：需人工'),[len(x&y),len(x-y),len(x)])
verify(pos('现状：免人工'),[len(y-x),1000-len(x|y),1000-len(x)])
verify(pos('合计 &'),[len(y),1000-len(y),1000])
p=logs('paired_trials')
for label,st,k in [('固定，提前','legacy','early'),('固定，延迟','legacy','late'),('更换，提前','split','early'),('更换，延迟','split','late')]:
    a=[r for r in p if (r['stream'],r['rule'])==(st,k)]
    slow=[r for r in a if D(r['cumulative'])>D(r['baseline'])]
    over=lambda r:10*int(r['fallback'])>int(r['den'])
    verify(pos(label+' &'),[mu(a,'baseline'),mu(a,'cumulative'),len(slow),sum(not over(u) for u in slow),sum(map(over,a))])
tr=logs("routing_trials")
m=logs("routing_main")
initial=[mu(tr,"baseline")]
delays=[None]
errors=[None]
for k,f,hit,key,idx in [('direct','fallback_direct',None,'direct',0),('online_first','online_fallback','online_hit','chronological_first',2),('first','fallback_first','hit','first',1)]:
    series=[D(v[k]) for v in m]
    den=sum(v['high']=='False' and (not hit or v[hit]=='False') for v in m)
    fallback=sum(v[f]=='True' for v in m)
    delays.append(sum(D(v[key])>D(v["baseline"]) for v in tr))
    errors.append(sum(int(v[key.replace('chronological_first','chronological')+'_fallback'])*10>int(v['direct_den' if not hit else 'first_den']) for v in tr))
    initial.append(mu(tr,key))
    verify(pos('方案 & 回退/自主')+2+idx,[(fallback,den),mean(series),pct(series,95),pct(series,99),initial[-1],delays[-1],errors[-1]])
for i,v in enumerate((initial,delays,errors)):verify(pos('累计匹配均值（秒/单）')+i,v)
g={(r["policy"],int(r["staff"])):r for r in logs("queue_grid") if r["gap"]=='4'}
tr=logs('queue_trials')
for i,n in enumerate(('current','assist','direct','first','free','gate5','gate15','gate30')):
    if i<4:verify(pos('方案 & 1 人')+2+i,[D(g[n,j]['match']) for j in (1,2,4)]+[D(g[n,2][f]) for f in ('p99','exception','load')])
    a,b=([r for r in tr if r['policy']==n and r['group']==kind] for kind in ('design','holdout'))
    over=lambda x:sum(int(v['fallback'])*10>int(v['autonomous']) for v in x) if i>1 else None
    verify(pos('方案 & 均值 & P95 & 负荷')+2+i,[mu(a,k) for k in ('match','p95','load')]+[over(a)]+[mu(b,k) for k in ('match','p95','p99','work')]+[over(b)])
sp=logs('spatial_trials')[4:]
base={r['seed']:int(r['assigned']) for r in sp if r['strategy']=='extra'}
for i,k in enumerate(('near','extra','reserve','guard')):
    a=[r for r in sp if r['strategy']==k]
    ds=[int(r['assigned'])-base[r['seed']] for r in a]
    verify(pos('驻点最近 &')+i,[mu(a,c) for c in ('assigned','km','eta95','load_sd')]+[(sum(x>0 for x in ds),ds.count(0),sum(x<0 for x in ds))])
for i,ph in enumerate((D('.945'),D('.97'))):
    pm=(998*D('.945')-507*ph)/491
    prob=sum(math.comb(491,j)*(1-pm)**j*pm**(491-j) for j in range(50,492))
    verify(pos('两组同率 &')+i,[100*ph,100*pm,(D('1520')+75*(D('.35')+998*D('.055')))/1000,(D('2755.5')+75*(D('.35')+491*(1-pm)))/1000,100*prob])
assert len(allcells)==len(set(allcells))==210
print("通过，210 个不同单元格与独立复算一致。")
