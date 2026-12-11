# -*- coding: utf-8 -*-
import random, sys, json
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 800
OPT=json.loads(sys.argv[3]) if len(sys.argv)>3 else {}
KEYS=list(mycalc.SIMPLE_RATE)
def amt(big=10**8):
    c=random.random()
    if c<0.1: return 0
    if c<0.2: return random.choice([1,9,10,11,66,67,199,200,201,999,1001])
    if c<0.25: return random.randrange(1, big*100)
    if c<0.6: return random.randrange(1, big)
    return random.randrange(1, 300)*random.choice([1000,10000,100000,1000000])
mism={}; n_ok=0; n=0; errs=0
for i in range(N):
    year=random.choice([2024,2025,2026]); r=random.random
    a=["vat-simple","--year",year]; k=dict(year=year)
    months=12
    if r()<0.35:
        months=random.randrange(1,13); a+=["--months",months]; k["months"]=months
    nk=random.choice([1,1,1,2,3]); sales=[]
    for key in random.sample(KEYS,nk):
        c=r()
        if c<0.35:
            thr=48_000_000*months//12
            v=thr//nk+random.choice([-2,-1,0,1,2]) if nk==1 else random.randrange(0,thr)
        elif c<0.45: v=random.choice([104_000_000,103_999_999,80_000_000])
        else: v=amt()
        v=max(0,v); sales.append((key,v)); a+=["--sales",f"{key}={v}"]
    if nk>1 and r()<0.5:
        thr=48_000_000*months//12; rest=thr-sum(v for _,v in sales[:-1])+random.choice([-1,0,1])
        if rest>=0:
            sales[-1]=(sales[-1][0],rest); a[-1]=f"{sales[-1][0]}={rest}"
    k["sales"]=sales
    def add(flag,key,val): k[key]=val; a.extend([flag,val])
    if r()<0.5: add("--purchase","purchase",amt(10**9))
    if r()<0.15: add("--credits","credits",amt(10**5))
    if r()<0.5:
        add("--card-sales","card_sales",random.choice([amt(), 769_230_769+random.choice([-1,0,1,2])]))
        if r()<0.3: add("--card-credit-used","card_used",random.choice([amt(10**7), 10_000_000+random.choice([-1,0,1]), 9_999_000]))
    if r()<0.5: k["e_filing"]=True; a.append("--e-filing")
    if r()<0.1: k["late"]=True; a.append("--late-filing")
    if r()<0.3: add("--prepaid","prepaid",amt(10**6))
    t=tool.run(a); n+=1
    if t.error:
        errs+=1; mism.setdefault("ERROR:"+t.error[:60],[]).append(a); continue
    m=mycalc.vat_simple(**k, **OPT)
    bad=[]
    for key in ["공급대가","납부세액","카드발행공제","전자신고공제","환산공급대가","차가감"]:
        tv=t.values.get(key,0)
        if tv!=m[key]: bad.append((key,tv,m[key]))
    if bad: mism.setdefault(bad[0][0],[]).append((" ".join(map(str,a)),bad, t.values))
    else: n_ok+=1
print("N",n,"OK",n_ok,"ERR",errs)
for kk,v in mism.items():
    print("==",kk,len(v))
    for x in v[:5]: print("   ",x)
