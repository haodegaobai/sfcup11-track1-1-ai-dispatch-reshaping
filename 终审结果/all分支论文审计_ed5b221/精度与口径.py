from pathlib import Path
import csv,sys,re,json
from decimal import Decimal as D, ROUND_HALF_UP
out=Path(__file__).resolve().parent
def read(k):return list(csv.DictReader(open('logs/'+k+'.csv',encoding='utf-8-sig')))
ev=read('queue_events')
for k in ['current','assist','direct','first']:
 a=sorted(D(r['latency']) for r in ev if r['policy']==k and r['stage']=='match')
 v=a[989]*D('.99')+a[990]*D('.01')
 load=sum(D(r['service']) for r in ev if r['policy']==k)/8000
 print(k,a[989],a[990],v,v.quantize(D('.01'),rounding=ROUND_HALF_UP),load,load.quantize(D('.001'),rounding=ROUND_HALF_UP))
failed=[]
for r in csv.DictReader(open(out/'表格逐格复核.csv',encoding='utf-8-sig')):
 exp=re.findall(r'-?\d+(?:\.\d+)?',r['论文值'])
 vals=re.findall(r'-?\d+(?:\.\d+)?',r['复算值'])
 assert len(exp)==len(vals)
 for a,b in zip(exp,vals):
  if D(a)!=D(b).quantize(D('0.0000000001'),rounding=ROUND_HALF_UP).quantize(D(a),rounding=ROUND_HALF_UP):
   failed.append((r['TeX行'],r['表格列'],a,b))
print('十进制半入不符',failed)
print("撤销主体",[(r['action'],r['owner']) for r in json.load(open('output/dispatch_demo.json',encoding='utf8'))['accepted']])
sys.path.insert(0,"tools")
from authorization import cases,trial
print('按到达主样本',trial(cases(chronological=True)))
print('按到达组',sum(1 for r in read("routing_trials") if r['first_fallback']!=r["chronological_fallback"]))
print('回退超限率10%下的整数预算',918*10//100,998*10//100,491*10//100)
print('主样本任务分型')
from collections import Counter
print(Counter(r['type'] for r in read('dispatch_inputs')))
for k in ['legacy','split']:
 rows=[r for r in read('paired_trials') if r['stream']==k]
 print(k,Counter((a['slower'],b['slower']) for a,b in zip(rows[::2],rows[1::2])))

