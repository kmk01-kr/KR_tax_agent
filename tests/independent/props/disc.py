"""보고 C: 1원 차이로 결과가 뛰는 문턱을 '위치를 모르고' 찾는다.
각 (기본 입력, 금액 옵션)에 대해 0~30억을 로그 격자로 훑고, 중점이 직선에서 벗어난 구간만 1원 폭까지 쪼개 들어가
인접한 두 값(v, v+1)의 지표 차이가 MINJ 이상인 곳을 기록한다. python disc.py <seed> <bases per sub> [sub,...]"""
import sys, json, math, collections, re
from fuzz1 import *
import realgen, mono
from mono import setv, get, changed_steps, base_value

seed = int(sys.argv[1]); NB = int(sys.argv[2]); ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else None
MINJ = 1000; BUDGET = 2500
random.seed(seed)
Y = 2025
FL = ["--woman", "--yellow-umbrella=6000000", "--pension-savings=6000000", "--irp=3000000", "--double-entry-credit", "--children=2", "--e-filing", "--pension-insurance=3000000"]
SME = ["--relief=sme", "--relief-industry", "--ksic=J62", "--outside-metro"]


def income_bases(Y):
    y = [f"--year={Y}"]; RY = ["--rates-year=2025"] if Y >= 2026 else []
    STY = ["--relief=startup", "--relief-industry", "--ksic=J62", f"--startup-year={Y-1}", f"--first-income-year={Y-1}", "--startup-area=수도권_그외", "--youth"]
    STN = ["--relief=startup", "--relief-industry", "--ksic=C10", f"--startup-year={Y-2}", f"--first-income-year={Y-2}", "--startup-area=수도권외"]
    return {
        "BI+공제": ["income"] + y + ["--business-income=50000000"] + FL,
        "장부+공제+기부": ["income"] + y + ["--method=장부", "--revenue=90000000", "--expenses=30000000", "--hometown-donation=500000"] + FL,
        "장부+sme": ["income"] + y + ["--method=장부", "--revenue=90000000", "--expenses=30000000", "--prev-revenue=90000000"] + FL + SME,
        "장부+창업청년": ["income"] + y + ["--method=장부", "--revenue=90000000", "--expenses=30000000"] + STY,
        "장부+창업일반": ["income"] + y + ["--method=장부", "--revenue=90000000", "--expenses=30000000", "--yellow-umbrella=3000000"] + STN,
        "장부+both": ["income"] + y + ["--method=장부", "--revenue=300000000", "--expenses=100000000", "--yellow-umbrella=3000000"] + SME + STN[3:],
        "장부+근로": ["income"] + y + ["--method=장부", "--revenue=40000000", "--expenses=10000000", "--salary=40000000", "--salary-tax-paid=1000000"] + FL,
        "장부+연금+기타": ["income"] + y + ["--method=장부", "--revenue=40000000", "--expenses=10000000", "--pension-income=12000000", "--other-income=2000000", "--other-withheld=400000"] + FL[:4],
        "장부+결손": ["income"] + y + ["--method=장부", "--revenue=40000000", "--expenses=50000000", "--salary=40000000", "--loss-carryforward=5000000"],
        "단순 940909": ["income"] + y + RY + ["--method=단순경비율", "--code=940909", "--revenue=30000000", "--prev-revenue=30000000", "--withheld=30000000"],
        "단순 940909 신규": ["income"] + y + RY + ["--method=단순경비율", "--code=940909", "--revenue=30000000", "--new-business"],
        "단순 소매": ["income"] + y + RY + ["--method=단순경비율", "--code=523954", "--revenue=50000000", "--prev-revenue=50000000"],
        "단순 음식": ["income"] + y + RY + ["--method=단순경비율", "--code=552101", "--revenue=30000000", "--prev-revenue=30000000"],
        "기준 940909": ["income"] + y + RY + ["--method=기준경비율", "--code=940909", "--revenue=80000000", "--prev-revenue=80000000", "--main-expenses=5000000"],
        "기준 소매": ["income"] + y + RY + ["--method=기준경비율", "--code=523954", "--revenue=400000000", "--prev-revenue=400000000", "--main-expenses=250000000"],
        "기준 음식 신규": ["income"] + y + RY + ["--method=기준경비율", "--code=552101", "--revenue=200000000", "--new-business", "--main-expenses=100000000"],
        "장부 복식": ["income"] + y + ["--method=장부", "--revenue=900000000", "--expenses=700000000", "--prev-revenue=900000000", "--book-type=복식부기", "--sincere-cost=2000000"] + FL,
        "공동": ["income"] + y + ["--method=장부", "--revenue=200000000", "--expenses=80000000", "--joint-share=0.5", "--prev-revenue=200000000"] + FL,
        "외국납부": ["income"] + y + ["--method=장부", "--revenue=100000000", "--expenses=30000000", "--foreign-income=40000000", "--foreign-tax=3000000"],
    }


INCOME_OPTS = ["--business-income", "--revenue", "--prev-revenue", "--salary", "--pension-income", "--other-income", "--other-business-income", "--expenses", "--main-expenses",
               "--yellow-umbrella", "--pension-savings", "--irp", "--hometown-donation", "--withheld", "--deductions", "--loss-carryforward", "--foreign-income", "--foreign-tax", "--credits",
               "--sincere-cost", "--pension-insurance", "--prepaid", "--withheld-tax", "--salary-tax-paid"]


def scan(setter, keys, lo=0, hi=3 * 10**9):
    cache = {}
    def f(v):
        if v not in cache:
            st, r = call(setter(v))
            cache[v] = (tuple(mono.metric(r, k) for k in keys), r) if st == "ok" else (None, None)
        return cache[v][0]
    pts = sorted(set([lo, lo + 1, lo + 2] + [int(10 ** (x / 12)) for x in range(36, int(math.log10(hi) * 12) + 1)] + [hi]))
    found = []
    stack = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    while stack and len(cache) < BUDGET:
        a, b = stack.pop()
        fa, fb = f(a), f(b)
        if fa is None or fb is None: continue
        if b - a == 1:
            for i, k in enumerate(keys):
                if fa[i] is None or fb[i] is None: continue
                if abs(fb[i] - fa[i]) >= MINJ:
                    found.append((b, k, fa[i], fb[i], changed_steps(cache[a][1], cache[b][1]), cache[a][1], cache[b][1]))
                    break
            continue
        m = (a + b) // 2
        fm = f(m)
        if fm is None: continue
        dev = 0
        for i in range(len(keys)):
            if fa[i] is None or fb[i] is None or fm[i] is None: continue
            lin = fa[i] + (fb[i] - fa[i]) * (m - a) / (b - a)
            dev = max(dev, abs(fm[i] - lin))
        if dev > 4:
            stack.append((a, m)); stack.append((m, b))
    return found, len(cache)


out = []; ncalls = 0; nscan = 0
jobs = []
if not ONLY or "income" in ONLY:
    for Yy in (2025, 2026, 2023):
        for bname, base in income_bases(Yy).items():
            for opt in INCOME_OPTS:
                if opt == "--business-income" and get(base, "--business-income") is None: continue
                if opt in ("--revenue", "--expenses", "--main-expenses") and get(base, "--business-income") is not None: continue
                if opt == "--expenses" and "--method=장부" not in base: continue
                if opt == "--main-expenses" and "--method=기준경비율" not in base: continue
                if opt == "--prev-revenue" and "--new-business" in base: continue
                if opt in ("--foreign-income", "--foreign-tax") and get(base, "--foreign-income") is None: continue
                if Yy != 2025 and opt in ("--prepaid", "--withheld-tax", "--salary-tax-paid", "--credits", "--deductions", "--withheld"): continue
                jobs.append(("income", f"{Yy} {bname}", base, opt, ("합계",)))
for sub, spec in mono.SPEC.items():
    if sub == "income" or (ONLY and sub not in ONLY): continue
    for opt, (dirn, keys) in spec.get("int", {}).items():
        if opt in ("--months", "--days"): continue
        for bi in range(NB):
            for _ in range(40):
                argv = realgen.gen(sub)
                argv = [a for a in argv if a.split("=")[0] not in spec.get("drop", [])]
                v0, setter = base_value(argv, opt)
                if setter is None: continue
                st, r = call(setter(50000000))
                if st == "ok": break
            else:
                continue
            jobs.append((sub, f"rand{bi}", argv, opt, keys))
for sub, bname, base, opt, keys in jobs:
    v0, setter = base_value(base, opt)
    if setter is None: continue
    found, n = scan(setter, keys)
    ncalls += n; nscan += 1
    for (at, k, x, y, ch, ra, rb) in found:
        b = at - 1   # 마지막으로 '이전 결과'였던 값
        txt = ra.warnings + rb.warnings + ra.notes + rb.notes
        wd = sorted(set(rb.warnings) ^ set(ra.warnings))
        out.append({"sub": sub, "base": bname, "opt": opt, "last": b, "key": k, "from": x, "to": y, "changed": ch, "argv": setter(b),
                    "warn_changed": [w[:220] for w in wd[:2]], "note_changed": [w[:220] for w in sorted(set(rb.notes) ^ set(ra.notes))[:2]]})
json.dump({"ncalls": ncalls, "nscan": nscan, "res": out}, open(OUT / f"disc_{seed}.json", "w", encoding="utf-8"), ensure_ascii=False)
print("scans", nscan, "calls", ncalls, "jumps", len(out))
