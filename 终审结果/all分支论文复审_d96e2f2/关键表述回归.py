"""针对 d96e2f2 的补充检查，依赖同目录三种独立核算结果。改稿后须更新文本锚点。"""
import csv
from pathlib import Path
from decimal import Decimal as D, ROUND_HALF_UP
from statistics import mean
if not __debug__: raise RuntimeError("请启用断言")
out=Path(__file__).resolve().parent
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
def fmt(v,k=2):
    return str(v.quantize(D(1).scaleb(-k),rounding=ROUND_HALF_UP))
q=read(out/'队列独立复算1600行.csv')
s=read(out/'空间对照244行.csv')
r=read(out/'联合风险142点.csv')
t=read(Path('logs/routing_trials.csv'))
assert (len(q),len(s),len(r),len(t))==(1600,244,142,1000)
def avg(policy,col):
    a=[D(x[col]) for x in q if x['group']=='holdout' and x['policy']==policy]
    assert len(a)==100
    return mean(a)
def km(method):
    a=[D(x['km']) for x in s if x['method']==method and x['seed']!='20261127']
    assert len(a)==60
    return mean(a)
def threshold(key):
    return fmt(min(D(x['输入概率']) for x in r if x['策略']==key and D(x['并集'])<=D('.05'))*100,3)
def check(src):
    errors=[]
    def expect(i,txt):
        if txt not in src[i-1]: errors.append(i)
    expect(110,'分别平均用时 '+fmt(mean(D(x['chronological_first']) for x in t),3)+' 和 '+fmt(mean(D(x['direct']) for x in t),3)+' 秒')
    p0,p1=[avg(k,'p99') for k in ('first','free')]
    expect(111,'从 '+fmt(p0)+' 秒降至 '+fmt(p1)+' 秒')
    expect(112,'平均低 '+fmt(km('near')-km('extra'))+' 公里')
    for line,policy,col in [(562,'direct','p95'),(565,'gate5','p99')]:
        cells=src[line-1].split('&')
        if len(cells)!=10 or cells[6 if col=='p95' else 7].strip()!=fmt(avg(policy,col)):
            errors.append(line)
    expect(635,'空闲时转人工可'+('降低' if p1<p0 else '提高')+' P99')
    # 以附录 A 的假设为基准，不在正文中搜索其他同名数字。
    expect(646,'每 100 单自主匹配最多容忍 10 次接管，按中值折合 '+str(10*75)+' 秒')
    expect(710,'分别为 '+threshold('direct')+r'\% 和 '+threshold('first')+r'\%')
    return errors
src=Path('paper/main.tex').read_text(encoding='utf8').splitlines()
original=check(src)
assert not original,original
print('原文通过，以下为内存中的模拟改错。')
cases=read(out/'论文校验器反例.csv')
assert len(cases)==8
for x in cases:
    i=int(x['TeX行'])
    alt=src.copy()
    assert x['原片段'] in src[i-1]
    alt[i-1]=alt[i-1].replace(x['原片段'],x['试改片段'])
    assert check(alt)==[i],i
    print(i,x['原片段'],'→',x['试改片段'],'拦截')
print('补充检查拦截 8/8，限本次选定样本。')
