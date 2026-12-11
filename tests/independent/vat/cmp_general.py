# -*- coding: utf-8 -*-
import random, sys, json
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 800
FT=list(mycalc.FARM_RATE)
def amt(big=10**9):
    c=random.random()
    if c<0.12: return 0
    if c<0.2: return random.choice([1,9,10,11,109,110,111,999,1001])
    if c<0.3: return random.randrange(1, big*100)
    if c<0.6: return random.randrange(1, big//10)
    return random.randrange(1, 300)*random.choice([1000,10000,100000,1000000])
def edge(v): return v+random.choice([-1,0,1])
OPT=json.loads(sys.argv[3]) if len(sys.argv)>3 else {}
mism={}; n_ok=0; n=0; errs=0
for i in range(N):
    year=random.choice([2024,2025,2026])
    k=dict(year=year)
    a=["vat-general","--year",year]
    def add(flag,key,val):
        k[key]=val; a.extend([flag,val])
    r=random.random
    if r()<0.95: add("--sales","sales", random.choice([amt(), edge(200_000_000), edge(100_000_000), edge(400_000_000)]))
    if r()<0.4: add("--sales-incl","sales_incl", random.choice([amt(), edge(220_000_000), edge(110_000_000)]))
    tot=k.get("sales",0)+k.get("sales_incl",0)
    if r()<0.25 and tot>0: add("--returns","returns", random.randrange(0, max(1,min(tot, 10**8))))
    if r()<0.2: add("--zero-rated","zero_rated", amt())
    if r()<0.45:
        s=k.get("sales",0)
        ch=r()
        if ch<0.4 and s>0:
            ex=random.choice([s*5//95, s*5//95+1, s*5//95-1, s//19, s//19+1, s//20])
        else: ex=amt()
        add("--exempt-sales","exempt", max(0,ex))
        add("--common-purchase","common_purchase", random.choice([amt(10**8), edge(55_000_000), edge(550_000), 54_999_999+random.randrange(-12,12), 549_999+random.randrange(-12,12)]))
    elif r()<0.1:
        cr=random.choice([0.01,0.049,0.05,0.3,0.5,1.0,0.0])
        add("--common-ratio","common_ratio",cr); add("--common-purchase","common_purchase",amt(10**8))
    if r()<0.3: add("--purchase-tax","purchase_tax",amt(10**8))
    if r()<0.3: add("--purchase-supply","purchase_supply",amt())
    if r()<0.5: add("--purchase","purchase",amt())
    if r()<0.2: add("--bad-debt","bad_debt",amt(10**8))
    if r()<0.4:
        add("--farm-purchase","farm_purchase",amt()); add("--farm-type","farm_type",random.choice(FT))
        if r()<0.4: add("--farm-base","farm_base", random.choice([amt(), edge(200_000_000), edge(100_000_000)]))
    if r()<0.2: add("--credits","credits",amt(10**6))
    if r()<0.15: add("--stock-credit","stock_credit",amt(10**7))
    if r()<0.3: add("--prepaid","prepaid",amt(10**7))
    if r()<0.5:
        add("--card-sales","card_sales",random.choice([amt(), edge(769_230_769), edge(769_230_770)]))
        if r()<0.3: add("--card-credit-used","card_used",random.choice([amt(10**7), edge(10_000_000), 9_999_000]))
        if r()<0.4: add("--prev-supply","prev_supply",random.choice([edge(1_000_000_000), amt(10**10)]))
    if r()<0.5: k["e_filing"]=True; a.append("--e-filing")
    if r()<0.1: k["late"]=True; a.append("--late-filing")
    t=tool.run(a); n+=1
    if t.error:
        errs+=1; mism.setdefault("ERROR:"+t.error[:60],[]).append(a); continue
    m=mycalc.vat_general(**k, **OPT)
    bad=[]
    for key in ["과세공급가액","대손세액","매입세액","납부세액","전자신고공제","카드발행공제","차가감"]:
        tv=t.values.get(key,0)
        if tv!=m[key]: bad.append((key,tv,m[key]))
    if bad:
        mism.setdefault(bad[0][0],[]).append((" ".join(map(str,a)),bad))
    else: n_ok+=1
print("N",n,"OK",n_ok,"ERR",errs)
for kk,v in mism.items():
    print("==",kk,len(v))
    for x in v[:4]: print("   ",x)
