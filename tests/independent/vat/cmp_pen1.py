# -*- coding: utf-8 -*-
"""가산세 1단계: 고지 없음 (무신고·과소신고, 감면 구간 경계, 납부지연 일수)."""
import random, sys, json, datetime as dt
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 800
OPT=json.loads(sys.argv[3]) if len(sys.argv)>3 else {}
DL=[dt.date(2025,1,27),dt.date(2025,6,2),dt.date(2025,7,25),dt.date(2026,1,26),dt.date(2026,6,1),dt.date(2026,6,30),dt.date(2026,7,27),dt.date(2027,1,25),dt.date(2024,7,25),dt.date(2024,5,31),dt.date(2025,4,25),dt.date(2025,10,27),dt.date(2024,1,25),dt.date(2026,8,31),dt.date(2025,3,31),dt.date(2025,11,28)]
def amt():
    c=random.random()
    if c<0.05: return 0
    if c<0.2: return random.choice([1,4,5,9,10,11,99,454,455,4545,4546,1499999,1500000,1500001])
    if c<0.3: return random.randrange(1,10**13)
    return random.randrange(1,10**8)
ok=0;n=0;mm={}
for i in range(N):
    dl=random.choice(DL); typ=random.choice(["무신고","과소신고"])
    k=dict(deadline=dl,unpaid=amt(),typ=typ)
    a=["penalty","--year",dl.year-1 if dl.month<=6 and dl.month!=4 else dl.year,"--deadline",dl.isoformat(),"--unpaid",k["unpaid"],"--type",typ]
    ns=[1,3,6] if typ=="무신고" else [1,3,6,12,18,24]
    c=random.random()
    if c<0.75:
        e=mycalc.add_months_end(dl,random.choice(ns))
        filed=e+dt.timedelta(days=random.choice([-1,0,0,1,1,2,3]))
    elif c<0.9: filed=dl+dt.timedelta(days=random.randrange(1,900))
    else: filed=None
    if filed:
        k["filed"]=filed; a+=["--filed",filed.isoformat()]
        paid=filed+dt.timedelta(days=random.choice([0,0,0,1,5,30,400]))
    else: paid=dl+dt.timedelta(days=random.randrange(0,1200))
    if random.random()<0.25: paid=random.choice([dt.date(2026,6,30),dt.date(2026,7,1),dt.date(2026,7,2)])
    if paid<dl: paid=dl
    k["paid"]=paid; a+=["--paid",paid.isoformat()]
    if random.random()<0.25: k["fraud"]=True; a.append("--fraud")
    if random.random()<0.15: k["zero_rated"]=amt(); a+=["--zero-rated",k["zero_rated"]]
    if typ=="무신고" and random.random()<0.2:
        k["double_entry"]=True; k["revenue"]=random.choice([amt(), k["unpaid"]*2000//7, k["unpaid"]*2000//7+1, k["unpaid"]*4000//14]); a+=["--double-entry","--revenue",k["revenue"]]
    if random.random()<0.1:
        pdl=dl+dt.timedelta(days=random.choice([-30,10,62])); k["pay_deadline"]=pdl; a+=["--pay-deadline",pdl.isoformat()]
        if paid<pdl: k["paid"]=pdl; a[a.index("--paid")+1]=pdl.isoformat()
    t=tool.run(a); n+=1
    if t.error: mm.setdefault("ERR "+t.error[:90],[]).append(" ".join(map(str,a))); continue
    m=mycalc.penalty(**k, **OPT)
    bad=[(kk,t.values.get(kk),m[kk]) for kk in ["신고가산세","감면","납부지연","가산세합계"] if t.values.get(kk,0)!=m[kk]]
    if bad: mm.setdefault(bad[0][0],[]).append((" ".join(map(str,a)),bad))
    else: ok+=1
print("N",n,"OK",ok)
for kk,v in mm.items():
    print("==",kk,len(v))
    for x in v[:6]: print("   ",x)
