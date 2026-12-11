# -*- coding: utf-8 -*-
import random, sys, datetime as dt
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 600
def amt(big=10**9):
    c=random.random()
    if c<0.05: return 0
    if c<0.15: return random.choice([1,3,4,19,20,21,39,99,101,1099,1101])
    if c<0.25: return random.randrange(1,big*1000)
    return random.randrange(1,big)
def rdate(lo,hi):
    d=lo+dt.timedelta(days=random.randrange((hi-lo).days+1))
    if random.random()<0.35:
        d=dt.date(d.year, random.choice([1,6,7,12]), random.choice([1,30]) if d.month in (6,) else 1)
        d=random.choice([dt.date(d.year,1,1),dt.date(d.year,6,30),dt.date(d.year,7,1),dt.date(d.year,12,31)])
    return d
def go(which):
    ok=0;n=0;mm=[]
    for i in range(N):
        if which=="closure":
            closed=rdate(dt.date(2024,1,1),dt.date(2026,12,31))
            a=["vat-closure","--closed",closed.isoformat()]; assets=[]; stocks=[]
            for j in range(random.choice([0,1,1,2,3])):
                kind=random.choice(["건물","기타"]); cost=amt()
                used=rdate(dt.date(2010,1,1) if kind=="건물" else dt.date(2021,1,1), closed)
                if used>closed: used=closed
                assets.append((kind,cost,used)); a+=["--asset",f"{kind}:{cost}:{used.isoformat()}"]
            for j in range(random.choice([0,1,2])):
                s=amt(); stocks.append(s); a+=["--stock",s]
            if not assets and not stocks: stocks=[5]; a+=["--stock",5]
            t=tool.run(a); m=mycalc.vat_closure(closed,assets,stocks); keys=["공급가액","매출세액"]
        else:
            y=random.choice([2024,2025,2026]); changed=random.choice([dt.date(y,7,1)]*6+[dt.date(y,1,1),dt.date(y,random.randrange(2,13),1)])
            a=["vat-conversion-stock","--changed",changed.isoformat()]; assets=[]; stocks=[]
            for j in range(random.choice([0,1,2])):
                s=amt(); stocks.append(s); a+=["--stock",s]
            for j in range(random.choice([0,1,1,2,3])):
                kind=random.choice(["건물","기타"]); cost=amt()
                acq=rdate(dt.date(2013,1,1) if kind=="건물" else dt.date(2022,1,1), changed-dt.timedelta(days=1))
                if acq>=changed: acq=changed-dt.timedelta(days=1)
                assets.append((kind,cost,acq)); a+=["--asset",f"{kind}:{cost}:{acq.isoformat()}"]
            if not assets and not stocks: stocks=[5]; a+=["--stock",5]
            t=tool.run(a); m=mycalc.vat_conversion(changed,stocks,assets); keys=["재고매입세액"]
        n+=1
        if t.error: mm.append((" ".join(map(str,a)),t.error[:200])); continue
        bad=[(k,t.values.get(k),m[k]) for k in keys if t.values.get(k)!=m[k]]
        if bad: mm.append((" ".join(map(str,a)),bad,[(s.항목,s.금액) for s in t.steps], m["items"]))
        else: ok+=1
    print(which,"N",n,"OK",ok)
    for x in mm[:8]: print("  ",x)
go("closure"); go("conv")
