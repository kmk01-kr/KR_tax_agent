# -*- coding: utf-8 -*-
"""vat-general / vat-simple 의 --late-filing --filed, --amend-original 가산세 결합 대조."""
import random, sys, datetime as dt
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 500
ok=0;n=0;mm={}
for i in range(N):
    y=random.choice([2024,2025,2026]); per=random.choice([1,2])
    dl=mycalc.extend(dt.date(y,7,25) if per==1 else dt.date(y+1,1,25))
    sales=random.randrange(0,3*10**8); pur=random.randrange(0,2*10**8); pre=random.choice([0,0,random.randrange(0,5*10**6)])
    mode=random.choice(["late","amend"])
    ns=[1,3,6] if mode=="late" else [1,3,6,12,18,24]
    e=mycalc.add_months_end(dl,random.choice(ns)); filed=e+dt.timedelta(days=random.choice([-2,-1,0,1,2]))
    paid=filed+dt.timedelta(days=random.choice([0,0,3,40]))
    if random.random()<0.3: paid=random.choice([dt.date(2026,6,30),dt.date(2026,7,1),dt.date(2026,7,2)]); paid=max(paid,filed)
    a=["vat-general","--year",y,"--period",per,"--sales",sales,"--purchase",pur,"--prepaid",pre,"--deadline",dl.isoformat(),"--filed",filed.isoformat(),"--paid",paid.isoformat()]
    g=mycalc.vat_general(y,sales=sales,purchase=pur,prepaid=pre,late=(mode=="late"))
    if mode=="late":
        a.append("--late-filing"); unpaid=g["차가감"]; typ="무신고"
    else:
        orig=random.randrange(0,max(1,g["차가감"])) if g["차가감"]>0 else 0
        a+=["--amend-original",orig]; unpaid=g["차가감"]-orig; typ="과소신고"
    t=tool.run(a); n+=1
    if t.error: mm.setdefault("ERR "+t.error[:90],[]).append(" ".join(map(str,a))); continue
    key="기한후_가산세" if mode=="late" else "수정_가산세"
    tv=[v for k,v in t.values.items() if "가산세" in k]
    if unpaid<=0:
        exp=0
    else:
        exp=mycalc.penalty(dl,unpaid,typ=typ,filed=filed,paid=paid,extend_period=False)["가산세합계"]
    got=tv[0] if tv else 0
    if got!=exp or t.values.get("차가감")!=g["차가감"]: mm.setdefault(mode,[]).append((" ".join(map(str,a)),got,exp,{k:v for k,v in t.values.items() if k not in("과세공급가액","매입세액")}))
    else: ok+=1
print("late/amend N",n,"OK",ok)
for kk,v in mm.items():
    print("==",kk,len(v))
    for x in v[:5]: print("   ",x)
