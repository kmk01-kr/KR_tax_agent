# -*- coding: utf-8 -*-
import random, sys, datetime as dt
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 800
def amt(big=10**10):
    c=random.random()
    if c<0.05: return 0
    if c<0.25: return 300_000_000+random.choice([-1,0,1,2,100])
    if c<0.3: return random.randrange(1,big*100)
    if c<0.6: return random.randrange(1,big)
    return random.randrange(1,3000)*1_000_000
ok=0;n=0;mm={}
for i in range(N):
    y=random.choice([2024,2025,2026])
    s=dt.date(y,1,1)+dt.timedelta(days=random.randrange(0,365)); e=s+dt.timedelta(days=random.randrange(0,366))
    if e.year!=y: e=dt.date(y,12,31)
    c=random.random()
    if c<0.25: s=dt.date(y,1,1); e=dt.date(y,12,31)
    elif c<0.35: s=dt.date(y,1,1); e=dt.date(y,6,30)
    elif c<0.45: s=dt.date(y,2,28); e=dt.date(y,3,1)
    elif c<0.5: e=s
    dep=amt(); k=dict(year=y,deposit=dep,start=s,end=e)
    a=["rent-deposit","--year",y,"--deposit",dep,"--from",s.isoformat(),"--to",e.isoformat()]
    if random.random()<0.45: k["housing"]=True; a.append("--housing")
    elif random.random()<0.6:
        k["construction"]=random.choice([amt(), dep, dep+1, max(0,dep-1)]); a+=["--construction-cost",k["construction"]]
    if random.random()<0.4: k["interest"]=random.choice([amt(10**6), 1, 10**12]); a+=["--interest-income",k["interest"]]
    if random.random()<0.25: k["estimate"]=True; a.append("--estimate")
    t=tool.run(a); n+=1
    if t.error: mm.setdefault("ERR "+t.error[:80],[]).append(" ".join(map(str,a))); continue
    m=mycalc.rent_deposit(**k)
    bad=[(kk,t.values.get(kk),m[kk]) for kk in m if t.values.get(kk)!=m[kk]]
    if bad: mm.setdefault(bad[0][0],[]).append((" ".join(map(str,a)),bad))
    else: ok+=1
print("N",n,"OK",ok)
for kk,v in mm.items():
    print("==",kk,len(v))
    for x in v[:5]: print("   ",x)
