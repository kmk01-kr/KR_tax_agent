# -*- coding: utf-8 -*-
import random, sys, re, datetime as dt
import tool, mycalc
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
N=int(sys.argv[2]) if len(sys.argv)>2 else 800
def inst():
    ok=0;n=0;mm={}
    for i in range(N):
        y=random.choice([2024,2025,2026])
        due=random.choice([random.randrange(0,10**8), 10_000_000+random.randrange(-2,3), 20_000_000+random.randrange(-2,3), random.randrange(0,10**12), 20_000_001+2*random.randrange(0,50)+1])
        a=["installment","--year",y,"--due",due]; k=dict(year=y,due=due)
        if random.random()<0.6:
            k["local"]=random.choice([random.randrange(0,10**7),1_000_000+random.randrange(-2,3),2_000_000+random.randrange(-2,3),due//10, 2_000_001+2*random.randrange(0,50)])
            a+=["--local",k["local"]]
        if random.random()<0.4: k["sincere"]=True; a.append("--sincere")
        t=tool.run(a); n+=1
        if t.error: mm.setdefault("ERR "+t.error[:90],[]).append(" ".join(map(str,a))); continue
        m=mycalc.installment(**k)
        bad=[(kk,t.values.get(kk),m[kk]) for kk in ["분납한도","최소납부","지방분납한도"] if t.values.get(kk,0)!=m[kk]]
        dates=[re.search(r"\d{4}-\d{2}-\d{2}",s.항목).group(0) for s in t.steps if "소득세 분납분 납부기한" in s.항목 and not s.항목.startswith("지방")]
        d1=[re.search(r"\d{4}-\d{2}-\d{2}",s.항목).group(0) for s in t.steps if "최소 납부액" in s.항목]
        if dates and dates[0]!=m["분납기한일"].isoformat(): bad.append(("분납기한일",dates[0],m["분납기한일"].isoformat(),m["분납기한일_법정기준"].isoformat()))
        if d1 and d1[0]!=m["납부기한"].isoformat(): bad.append(("납부기한",d1[0],m["납부기한"].isoformat()))
        if m["분납한도"]>0 and not dates: bad.append(("분납기한 없음",))
        if bad: mm.setdefault(bad[0][0],[]).append((" ".join(map(str,a)),bad))
        else: ok+=1
    print("installment N",n,"OK",ok)
    for kk,v in mm.items():
        print("==",kk,len(v))
        for x in v[:5]: print("   ",x)
def other():
    ok=0;n=0;mm={}
    for i in range(N):
        y=random.choice([2024,2025,2026]); kind=random.choice(["강연","권리금","상금","실제경비"])
        pct={"강연":60,"권리금":60,"상금":80,"실제경비":0}[kind]
        paids=[];acts=[]; a=["other-income","--year",y,"--kind",kind]
        useact=random.random()<0.4
        for j in range(random.choice([1,1,2,3,5])):
            c=random.random()
            if c<0.3 and pct: p=50_000*100//(100-pct)+random.choice([-3,-2,-1,0,1,2,3])
            elif c<0.45 and pct: p=3_000_000*100//(100-pct)+random.choice([-3,-1,0,1,3])
            elif c<0.5: p=random.choice([0,1,2,3,4,5,7,9])
            elif c<0.6: p=random.randrange(1,10**11)
            else: p=random.randrange(1,2*10**7)
            paids.append(p); a+=["--paid",p]
        if useact:
            for p in paids:
                ac=random.choice([0, p*pct//100, p*pct//100+1, max(0,p-50_000), max(0,p-50_001), random.randrange(0,p+2), p+5])
                acts.append(ac); a+=["--actual-expense",ac]
        k=dict(paids=paids,kind=kind,actuals=acts)
        if random.random()<0.6:
            k["base"]=random.choice([0,random.randrange(0,2*10**8),14_000_000+random.randrange(-3,3),50_000_000-random.randrange(0,3_000_001),88_000_000-random.randrange(0,2000000),random.randrange(0,2*10**9)])
            a+=["--base",k["base"]]
        t=tool.run(a); n+=1
        if t.error: mm.setdefault("ERR "+t.error[:90],[]).append(" ".join(map(str,a))); continue
        m=mycalc.other_income(**k)
        bad=[(kk,t.values.get(kk),m[kk]) for kk in ["기타소득금액","원천징수","종합과세_추가세액","유불리"] if kk in m and (kk!="유불리" or kk in t.values) and t.values.get(kk,0)!=m[kk]]
        if ("유불리" in t.values) != (m["기타소득금액"]<=3_000_000 and "base" in k): bad.append(("유불리 유무",t.values.get("유불리"),m["기타소득금액"]))
        if bad: mm.setdefault(bad[0][0],[]).append((" ".join(map(str,a)),bad))
        else: ok+=1
    print("other-income N",n,"OK",ok)
    for kk,v in mm.items():
        print("==",kk,len(v))
        for x in v[:6]: print("   ",x)
inst(); other()
