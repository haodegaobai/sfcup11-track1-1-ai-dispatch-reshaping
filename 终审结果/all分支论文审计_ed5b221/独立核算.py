"""以本次冻结的 source/ 为工作目录，不调用仓库的实验函数。"""
from pathlib import Path
import re,csv,math,json,hashlib,zipfile,statistics,collections,sys
import pymupdf as pdf
from statistics import mean
out=Path(__file__).resolve().parent
src=Path("paper/main.tex").read_text(encoding="utf8").splitlines()
def log(n):
 with open('logs/'+n+'.csv',encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def avg(rs,k):return mean(float(r[k]) for r in rs)
def q(x,p):return statistics.quantiles(x,n=100,method='inclusive')[p-1]
def yes(r,k):return int(r[k]=='True')
checks=[]
def cells(line,actual):
 fields=src[line-1].split('&')[1:]
 for j,num in enumerate(actual):
  if num is None: continue
  raw=fields[j].strip().removesuffix('\\\\').strip()
  nums=[float(x) for x in re.findall(r'-?\d+(?:\.\d+)?',raw)]
  tol=[.500001*10**(-len(x.partition('.')[2])) for x in re.findall(r'-?\d+(?:\.\d+)?',raw)]
  expect=list(num) if isinstance(num,tuple) else [num]
  assert len(expect)==len(nums),(line,raw,num)
  good=all(abs(a-b)<=t for a,b,t in zip(nums,expect,tol))
  checks.append((line,j+2,raw,str(num),'一致' if good else '不符'))
def summarise(n):
 r=log(n);m=[x for x in r if x['stage']=='match'];a=[x for x in r if x['stage']=='anomaly']
 assert len(m)==len(set(x['task_id'] for x in m))==1000 and len(a)==80
 ids={x['task_id'] for x in r if x['owner'] not in ('agent','engine')}
 d=lambda x:float(x['t_done'])-float(x['t_trigger'])
 t=[d(x) for x in m];u=[d(x)+float(x['fallback_handling_sec']) for x in m];e=[d(x) for x in a]
 fb=sum(yes(x,'is_fallback') for x in m)
 den=sum(x['type']=='normal' and x['owner'] in ('agent','fallback_takeover') for x in m)
 return [mean(t),mean(e),len(ids)/10,100*fb/den if den else None,mean(u),q(u,95),q(e,95)],ids,(fb,den)
x,h0,_=summarise('current');y,h1,fb=summarise('reshaped')
for j,(a,b) in enumerate(zip(x,y)):
 vals=[a,b,100*(b/a-1) if j in [0,1,2,4] else None]
 cells(256+j,vals)
 if j<4:cells(68+j,vals)
cells(259,[None,None,None,fb])
cells(293,[len(h0&h1),len(h0-h1),len(h0)])
cells(294,[len(h1-h0),1000-len(h0|h1),1000-len(h0)])
cells(296,[len(h1),1000-len(h1),1000])
for name in ['weather','circuit_2','circuit_3']:print(name,summarise(name)[0])
pairs=log('paired_trials')
for j,(stream,rule) in enumerate([('legacy','early'),('legacy','late'),('split','early'),('split','late')]):
 a=[r for r in pairs if (r['stream'],r['rule'])==(stream,rule)]
 assert len(a)==1000
 slow=[r for r in a if float(r['cumulative'])>float(r['baseline'])]
 over=lambda r:int(r['fallback'])*10>int(r['den'])
 cells(400+j,[avg(a,'baseline'),avg(a,'cumulative'),len(slow),sum(not over(r) for r in slow),sum(map(over,a))])
a=log('routing_main');r=log('routing_trials')
for j,k in enumerate(['direct','first']):
 v=[float(x[k]) for x in a]
 f=sum(yes(x,'fallback_'+k) for x in a);n=sum(x['high']=='False' and (j==0 or x['hit']=='False') for x in a)
 cells(442+j,[(f,n),mean(v),q(v,95),q(v,99),avg(r,k),sum(float(x[k])>float(x['baseline']) for x in r),sum(10*int(x[k+'_fallback'])>int(x[k+'_den']) for x in r)])
cells(92,[avg(r,k) for k in ['baseline','direct','first']])
for j,c in enumerate(['slower','over']):cells(93+j,[None]+[sum(yes(x,k+'_'+c) for x in r) for k in ('direct','first')])
print('按到达抽签',avg(r,'chronological_first'),sum(yes(x,'chronological_slower') for x in r),sum(yes(x,'chronological_over') for x in r))
grid={(r['policy'],int(r['staff'])):r for r in log('queue_grid') if r['gap']=='4'}
tr=log('queue_trials')
for j,k in enumerate(['current','assist','direct','first','free','gate5','gate15','gate30']):
 if j<4:cells(522+j,[float(grid[k,i]['match']) for i in (1,2,4)]+[float(grid[k,2][f]) for f in ('p99','exception','load')])
 a,b=[[r for r in tr if r['group']==g and r['policy']==k] for g in ['design','holdout']]
 assert len(a)==len(b)==100
 cells(546+j,[avg(a,'match')]+[avg(b,f) for f in ('match','p95','p99','work')]+[tuple(sum(int(x['fallback'])*10>int(x['autonomous']) for x in z) for z in (a,b)) if j>=2 else None])
tr=log('spatial_trials');ref={r['seed']:int(r['assigned']) for r in tr if r['strategy']=='extra'}
for j,k in enumerate(['near','extra','reserve','guard']):
 rows=[r for r in tr if r['strategy']==k and 300000<=int(r['seed'])<=300059]
 assert len(rows)==60
 diff=[int(r['assigned'])-ref[r['seed']] for r in rows]
 cells(595+j,[avg(rows,f) for f in ('assigned','km','eta95','load_sd')]+[(sum(d>0 for d in diff),diff.count(0),sum(d<0 for d in diff))])
 print('空间',k,'单均公里比值',avg(rows,'km')/avg(rows,'assigned'))
def tail(n,p,b):
 # 对数概率直接从右侧累加
 return math.fsum(math.exp(math.log(math.comb(n,j))+j*math.log(p)+(n-j)*math.log1p(-p)) for j in range(b+1,n+1))
theory=json.loads(Path('output/routing.json').read_text())['theory']
for k,n,b in [('direct',998,72),('first',491,55)]:
 curve=theory[k]['grid'];assert len(curve)==71
 for row in curve:
  p=1-row['p']
  slow=sum(w*tail(n,p,b-h) for h,w in enumerate([.825**2,2*.825*.175,.175**2]))
  over=tail(n,p,n//10)
  assert max(abs(slow-row['slower']),abs(over-row['over']))<1e-11
  for h in range(3):
   for f in range(n+1):
    if k=='direct':assert not f>n//10 or f+h>b
    else:assert not f+h>b or f>n//10
 print(k,'边际值与联合值核对',next((z['p'],max(z['slower'],z['over'])) for z in curve if max(z['slower'],z['over'])<=.05))
for j,p in enumerate((.945,.97)):
 m=(.945*998-507*p)/491
 cells(685+j,[100*p,100*m,(1520+75*(.35+998*.055))/1000,(2755.5+75*(.35+491*(1-m)))/1000,100*tail(491,1-m,49)])
with open(out/'表格逐格复核.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['TeX行','表格列','论文值','复算值','结果']);w.writerows(checks)
print('数值单元格',len(checks),'不一致',[x for x in checks if x[-1]!='一致'])
print('分组',collections.Counter(next(j for j in (99,299,410,450,530,560,610,699) if x[0]<j) for x in checks))
z=zipfile.ZipFile('delivery/sfcup11-all.zip')
m=json.loads(Path('delivery/manifest.json').read_text())['sha256']
rebuild=out/'rerun/sfcup11-all'
for k,h in m.items():
 b=z.read('sfcup11-all/'+k)
 assert hashlib.sha256(b).hexdigest()==h
 x=Path(k).read_bytes()
 if x!=b:
  print('换行差异',k);assert x.replace(b'\r\n',b'\n')==b.replace(b'\r\n',b'\n')
 if k.startswith(('logs/','output/')):assert b==(rebuild/k).read_bytes()
print('归档哈希',len(m),'CSV 和 JSON 字节一致',len([k for k in m if k.startswith(('logs/','output/'))]))
a,b=pdf.open('paper/main.pdf'),pdf.open(rebuild/'paper/main.pdf')
assert len(a)==len(b)==17
for i,p in enumerate(a):
 t=''.join(p.get_text().split())
 assert t==''.join(b[i].get_text().split()) and not any(x in t for x in ['�','□','??','[?]'])
 assert abs(p.rect.width-595.28)<1 and abs(p.rect.height-841.89)<1
print('两份PDF 17页去空白文本一致、A4、无常见缺字标记')

