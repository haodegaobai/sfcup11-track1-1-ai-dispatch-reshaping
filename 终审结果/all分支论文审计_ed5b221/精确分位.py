import sys
from decimal import Decimal as D
sys.path.insert(0,"tools")
from queue_study import replay,cases
p=[]
for s in range(900,1000):
 _,rows=replay(cases(s,True),'direct',record=True)
 a=sorted(D(str(r["latency"])) for r in rows if r["stage"]=="match")
 assert len(a)==1000
 p.append(a[949]*D(".95")+a[950]*D(".05"))
print('100批留出组直接匹配的批内P95均值（十进制线性插值）',sum(p)/100)
