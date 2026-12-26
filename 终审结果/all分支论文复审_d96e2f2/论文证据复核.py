"""在 all@d96e2f2 仓库根运行，独立复核主指标、风险与改动；另调用并逐格记录开发侧 check_cells 的结果。"""
from pathlib import Path
from decimal import Decimal as D,ROUND_HALF_UP
import csv,json,math,sys,statistics as st,itertools,collections,tempfile,zipfile,hashlib
import pymupdf
from dataclasses import replace
from unittest.mock import patch
if not __debug__: raise RuntimeError('需要启用断言')
out=Path(__file__).resolve().parent
def read(k):
 with open('logs/'+k+'.csv',encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(n,fields,rows):
 with open(out/n,'w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(fields);w.writerows(rows)
def rh(x,k=3):return D(str(x)).quantize(D(1).scaleb(-k),rounding=ROUND_HALF_UP)
tex=Path('paper/main.tex').read_text(encoding='utf8')
# 原版核验逻辑不变，仅附加导出逐格清单
path=Path('reviews/ed5b221/check_cells.py')
script=path.read_text(encoding='utf8')
assert script.count('allcells.append((i,j))')==1
ns={'detail':[]}
exec(compile(script.replace('allcells.append((i,j))','allcells.append((i,j));detail.append((i+1,j+2,parts[j].strip(),str(v),"通过"))'),str(path),'exec'),ns)
write('仓库210格明细.csv',['TeX行','列','原文','核对值','结果'],ns['detail'])
manual={'human','human_takeover','fallback_takeover','agent+human_confirm'}
rows=[]
for name in ['current','reshaped','weather']:
 data=read(name)
 for label,stage,pred in [('普通常规初派','match',lambda r:r['type']=='normal' and r['high_value']=='False'),
  ('已知异常初派','match',lambda r:r['type']!='normal'),('高价值匹配','match',lambda r:r['high_value']=='True'),
  ('改址','anomaly',lambda r:r['type']=='addr_change'),('拒收','anomaly',lambda r:r['type']=='reject'),
  ('无人接','anomaly',lambda r:r['type']=='no_answer'),('天气窗口内匹配','match',lambda r:r['boundary']=='B3'),
  ('天气窗口内异常','anomaly',lambda r:r['boundary']=='B3')]:
  if (name=='weather')!=label.startswith("天气"):continue
  a=[r for r in data if r['stage']==stage and pred(r)]
  if not a:continue
  m=sum(r['owner'] in manual for r in a)
  t=st.mean(D(r['t_done'])-D(r['t_trigger']) for r in a)
  cost=sum(D(r['fallback_handling_sec']) for r in a)
  vals=[name,label,len(a),rh(t),rh(t+cost/len(a)),m,rh(D(m)*100/len(a),2),sum(r['confirm_accepted']=='False' for r in a)]
  rows.append(vals);print(*vals)
write('决策节点补表.csv',['日志','节点','行数','原行均秒','含事后接管均秒','该环节人工行数','人工比例%','否决次数'],rows)
z=read('reshaped')
assert sum(x['owner']=='fallback_takeover' for x in z)==69
assert sum(x['owner']=='agent+human_confirm' and x['confirm_accepted']=='False' for x in z)==12
print('L3 按原owner vs 含否决',sum(x['owner'] in ['fallback_takeover','human_takeover'] for x in z),sum('takeover' in x['terminal_owner_derived'] for x in read('dispositions')))
s=json.loads(Path('output/routing.json').read_text())['theory']
grid=[]
for key,n,b in [('direct',998,72),('first',491,55)]:
 hit=[]
 for v in s[key]['grid']:
  p=v['p']
  mass=[math.exp(math.log(math.comb(n,i))+i*math.log1p(-p)+(n-i)*math.log(p)) for i in range(n+1)]
  odds=[.825**2,2*.825*.175,.175**2]
  events=[(u*w,i+h>b,10*i>n) for i,u in enumerate(mass) for h,w in enumerate(odds)]
  vals=[math.fsum(t for t,a,c in events if cond(a,c)) for cond in [lambda a,c:a,lambda a,c:c,lambda a,c:a or c]]
  assert max(abs(x-v[j]) for x,j in zip(vals,['slower','over','union']))<1e-11
  if vals[2]<=.05:hit.append(p)
  grid.append([key,p,*vals])
 assert min(hit)==s[key]['first_pass']
 print(key,min(hit),s[key]['first_union'])
assert len(grid)==142
write('联合风险142点.csv',['策略','输入概率','变慢','超限','并集'],grid)
sys.path.insert(0,'tools')
import build_paper as bp,queue_study as qs
data=qs.cases(chronological=True)
for veto in [False,True]:
 b=data[:4];b[1]=replace(b[1],veto=veto)
 r=next(r for r in qs.replay(b,'gate5',record=True)[1] if r['task_id']==4 and r['stage']=='match')
 print('任务2否决',veto,'任务4',r['decision_at'],r['forecast'],r['action'],r['start'])
 assert (r['decision_at'],r['forecast'],r['action'],r['start'])==(14,1.5,'manual',20 if veto else 15.5)
# 随机流改变前置于确认完成时不得改变决定
runs=0
for name in qs.GATES:
 initial=qs.replay(data,name,record=True)[1]
 for rev in initial:
  if not rev['review']:continue
  i=rev['task_id']-1
  other=data[:];other[i]=replace(data[i],veto=not data[i].veto)
  altered=qs.replay(other,name,record=True)[1]
  def past(log):
   return sorted((r['task_id'],r['forecast'],r['action']) for r in log if r['decision_at']!='' and r['decision_at']<rev['revealed'])
  assert past(initial)==past(altered)
  runs+=1
print('整批未揭晓审批翻转',runs)
# 论文校验器反例：仅改临时副本，不动源文件
assert not bp.check_tex_numbers()
mutants=[]
with tempfile.TemporaryDirectory(dir=out) as tmp,patch.object(bp,'PAPER',Path(tmp)):
 for line,old,new in [(110,'5.418','9.418'),(111,'95.04','195.04'),(112,'55.87','155.87'),(562,'106.24','106.23'),(565,'49.40','99.40'),(635,'降低 P99','提高 P99'),(646,'750 秒','7500 秒'),(710,'94.100','84.100')]:
  lines=tex.splitlines();assert old in lines[line-1],(line,old)
  lines[line-1]=lines[line-1].replace(old,new)
  (Path(tmp)/'main.tex').write_text('\n'.join(lines)+'\n',encoding='utf8')
  errors=bp.check_tex_numbers();mutants.append([line,old,new,'拦截' if errors else '未拦截'])
write('论文校验器反例.csv',['TeX行','原片段','试改片段','核对器结果'],mutants)
print(mutants)
m=json.loads(Path("delivery/manifest.json").read_text())['sha256']
with zipfile.ZipFile("delivery/sfcup11-all.zip") as f:
 assert f.testzip() is None and len(m)==79
 for k,h in m.items():
  b=f.read("sfcup11-all/"+k)
  assert Path(k).read_bytes()==b and hashlib.sha256(b).hexdigest()==h
print('源目录和包内一致',len(m))
rerun=Path(sys.argv[1]) if len(sys.argv)>1 else out.parent/'rerun/sfcup11-all'
orig=pymupdf.open("paper/main.pdf")
assert len(orig)==18
for p in orig:
 assert abs(p.rect.width-595.28)<1 and abs(p.rect.height-841.89)<1
 assert not any(x in p.get_text() for x in ['�','□','??','[?]'])
if rerun.is_dir():
 checks=[]
 for k in m:
  if k.startswith(('logs/','output/')):
   x,y=[hashlib.sha256(f.read_bytes()).hexdigest() for f in (Path(k),rerun/k)]
   checks.append([k,x,y,x==y]);assert x==y,k
 write('复跑哈希.csv',['文件','原稿SHA256','重建SHA256','相同'],checks)
 rebuilt=pymupdf.open(rerun/'paper/main.pdf')
 assert len(orig)==len(rebuilt)
 for a,b in zip(orig,rebuilt):assert ''.join(a.get_text().split())==''.join(b.get_text().split())
 print('日志与结果逐字节相同',len(checks),'PDF去空白逐页文本相同',len(orig))
else:print('缺重建目录，跳过跨目录核验')
