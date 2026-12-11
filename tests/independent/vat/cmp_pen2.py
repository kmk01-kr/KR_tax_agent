# -*- coding: utf-8 -*-
"""가산세 2단계: 납부고지·지정납부기한·150만원 특례·일부 납부·독촉비용 (2026.7.1. 전후)."""
import random, sys, json, datetime as dt
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 800
OPT=json.loads(sys.argv[3]) if len(sys.argv)>3 else {}
MODE=sys.argv[4] if len(sys.argv)>4 else "notice"
DL=[dt.date(2025,1,27),dt.date(2025,6,2),dt.date(2025,7,25),dt.date(2026,1,26),dt.date(2026,6,1),dt.date(2026,7,27),dt.date(2024,7,25),dt.date(2024,5,31),dt.date(2025,12,1)]
def amt():
    c=random.random()
    if c<0.3: return random.choice([1499999,1500000,1500001,1000000,3000000])
    if c<0.4: return random.randrange(1,10**12)
    return random.randrange(1,10**8)
ok=0;n=0;mm={}
for i in range(N):
    dl=random.choice(DL); typ=random.choice(["무신고","과소신고","고지미납"])
    k=dict(deadline=dl,unpaid=amt(),typ=typ)
    a=["penalty","--year",dl.year-1 if dl.month<=6 else dl.year,"--deadline",dl.isoformat(),"--unpaid",k["unpaid"],"--type",typ]
    nd=dl+dt.timedelta(days=random.randrange(1,700))
    if random.random()<0.3: nd=random.choice([dt.date(2026,5,20),dt.date(2026,6,10),dt.date(2026,6,29),dt.date(2026,7,1),dt.date(2026,7,5)])
    if nd<=dl: nd=dl+dt.timedelta(days=5)
    due=nd+dt.timedelta(days=random.choice([10,15,20,30,31]))
    if random.random()<0.25: due=random.choice([dt.date(2026,6,30),dt.date(2026,7,1)]); nd=min(nd,due-dt.timedelta(days=1)); 
    if nd<=dl: continue
    c=random.random()
    if c<0.15: paid=nd-dt.timedelta(days=random.randrange(0,5))
    elif c<0.35: paid=due+dt.timedelta(days=random.choice([-3,-1,0]))
    elif c<0.5: paid=due+dt.timedelta(days=random.choice([1,2]))
    elif c<0.8:
        e=mycalc.add_months_end(due,random.choice([1,2,3,12,59,60,61]))
        paid=e+dt.timedelta(days=random.choice([-1,0,1,2]))
    else: paid=due+dt.timedelta(days=random.randrange(1,2200))
    if paid<=dl: paid=dl+dt.timedelta(days=1)
    k.update(paid=paid,notice_date=nd,notice_due=due)
    a+=["--paid",paid.isoformat(),"--notice-date",nd.isoformat(),"--notice-due",due.isoformat()]
    if random.random()<0.6:
        na=random.choice([k["unpaid"],1499999,1500000,1500001,amt()]); k["notice_amount"]=na; a+=["--notice-amount",na]
    if MODE=="partial" and k["unpaid"]>10:
        parts=[]
        for j in range(random.choice([1,2])):
            d=dl+dt.timedelta(days=random.randrange(1,max(2,(paid-dl).days)))
            if random.random()<0.3: d=random.choice([nd,due,due+dt.timedelta(days=1),nd-dt.timedelta(days=1)])
            if d>paid or d<=dl: continue
            am=random.randrange(1,k["unpaid"]//3+1); parts.append((d,am)); a+=["--partial",f"{d.isoformat()}:{am}"]
        k["partial"]=parts
    if random.random()<0.2: k["dunning"]=random.choice([2530,4000]); a+=["--dunning-fee",k["dunning"]]
    if typ!="고지미납" and random.random()<0.3:
        f=dl+dt.timedelta(days=random.randrange(1,200))
        k["filed"]=f; a+=["--filed",f.isoformat()]
    t=tool.run(a); n+=1
    if t.error: mm.setdefault("ERR "+t.error[:90],[]).append(" ".join(map(str,a))); continue
    m=mycalc.penalty(**k, **OPT)
    bad=[(kk,t.values.get(kk),m[kk]) for kk in ["신고가산세","감면","납부지연","가산세합계"] if t.values.get(kk,0)!=m[kk]]
    if bad: mm.setdefault(bad[0][0],[]).append((" ".join(map(str,a)),bad))
    else: ok+=1
print("N",n,"OK",ok)
for kk,v in mm.items():
    print("==",kk,len(v))
    for x in v[:7]: print("   ",x)
