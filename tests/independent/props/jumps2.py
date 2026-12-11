"""성질 7·보고 C (income 전용, 설계된 기본 입력): 공제·감면·판정 옵션을 켠 여러 기본 입력에서
모든 금액 옵션에 규칙 파일의 기준금액 b-1, b, b+1 을 넣어 1원 점프를 찾는다. python jumps2.py <year>"""
import sys, json, glob, collections
from fuzz1 import *
from mono import setv, get, changed_steps

Y = int(sys.argv[1]); MINJ = 1000
BALL = set()
for f in glob.glob(str(ROOT / "reference/rules/20*.json")):
    collect_nums(json.load(open(f, encoding="utf-8")), BALL)
BALL = sorted(set(b for b in BALL if 10000 <= b <= 2 * 10**10 and b % 1000 == 0) |
              {2000000, 2500000, 5000000, 10000000, 15000000, 20000000, 30000000, 33000000, 38000000, 40000000, 45000000, 48000000, 50000000, 70000000, 80000000, 100000000, 104000000, 120000000, 150000000})
FL = ["--woman", "--yellow-umbrella=6000000", "--pension-savings=6000000", "--irp=3000000", "--double-entry-credit", "--children=2", "--e-filing", "--hometown-donation=500000", "--pension-insurance=3000000"]
SME = ["--relief=sme", "--relief-industry", "--ksic=J62", "--outside-metro"]
STY = ["--relief=startup", "--relief-industry", "--ksic=J62", f"--startup-year={Y-1}", f"--first-income-year={Y-1}", "--startup-area=수도권_그외", "--youth"]
STN = ["--relief=startup", "--relief-industry", "--ksic=C10", f"--startup-year={Y-2}", f"--first-income-year={Y-2}", "--startup-area=수도권외"]
RY = ["--rates-year=2025"] if Y >= 2026 else []
y = [f"--year={Y}"]
BASES = {
    "BI+공제": ["income"] + y + ["--business-income=50000000"] + FL,
    "BI 최소": ["income"] + y + ["--business-income=50000000"],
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
    "단순 임대": ["income"] + y + RY + ["--method=단순경비율", "--code=701201", "--revenue=20000000", "--prev-revenue=20000000"],
    "기준 940909": ["income"] + y + RY + ["--method=기준경비율", "--code=940909", "--revenue=80000000", "--prev-revenue=80000000", "--main-expenses=5000000"],
    "기준 소매": ["income"] + y + RY + ["--method=기준경비율", "--code=523954", "--revenue=400000000", "--prev-revenue=400000000", "--main-expenses=250000000"],
    "기준 음식 신규": ["income"] + y + RY + ["--method=기준경비율", "--code=552101", "--revenue=200000000", "--new-business", "--main-expenses=100000000"],
    "장부 복식": ["income"] + y + ["--method=장부", "--revenue=900000000", "--expenses=700000000", "--prev-revenue=900000000", "--book-type=복식부기", "--sincere-cost=2000000"] + FL,
    "공동": ["income"] + y + ["--method=장부", "--revenue=200000000", "--expenses=80000000", "--joint-share=0.5", "--prev-revenue=200000000"] + FL,
    "외국납부": ["income"] + y + ["--method=장부", "--revenue=100000000", "--expenses=30000000", "--foreign-income=40000000", "--foreign-tax=3000000"],
}
sp = SUBS["income"]
OPTS = [b.option_strings[-1] for b in sp._actions if b.type is int and not isinstance(b, argparse._AppendAction) and b.option_strings[-1] not in
        ("--year", "--persons", "--elderly", "--disabled", "--children", "--rates-year", "--startup-year", "--first-income-year", "--venture-year", "--venture-first-income-year", "--employee-decrease", "--amend-original")]


def numvals(r):
    return {k: v for k, v in r.values.items() if v is None or isinstance(v, (int, float, str, bool))}


results = collections.defaultdict(lambda: {"n": 0, "max": 0, "ex": None, "bases": set()}); ncalls = 0; npoints = 0
for bname, base in BASES.items():
    for opt in OPTS:
        if opt == "--business-income" and get(base, "--business-income") is None: continue
        if opt in ("--revenue", "--expenses", "--main-expenses") and get(base, "--business-income") is not None: continue
        if opt == "--expenses" and "--method=장부" not in base: continue
        if opt == "--main-expenses" and "--method=기준경비율" not in base: continue
        if opt == "--prev-revenue" and "--new-business" in base: continue
        argv0 = list(base)
        if opt == "--foreign-tax" and get(base, "--foreign-income") is None: argv0.append("--foreign-income=10000000")
        for b in BALL:
            rs = []
            for v in (b - 1, b, b + 1):
                st, r = call(setv(argv0, opt, v)); ncalls += 1
                rs.append(r if st == "ok" else None)
            npoints += 1
            for side, (ra, rb) in (("b-1→b", (rs[0], rs[1])), ("b→b+1", (rs[1], rs[2]))):
                if ra is None or rb is None: continue
                va, vb = numvals(ra), numvals(rb)
                for k in set(va) | set(vb):
                    x, yv = va.get(k), vb.get(k)
                    if x == yv: continue
                    num = isinstance(x, (int, float)) and isinstance(yv, (int, float)) and not isinstance(x, bool) and not isinstance(yv, bool)
                    if num and abs(yv - x) < MINJ: continue
                    key = ("income", opt, b, side, k)
                    e = results[key]; e["n"] += 1; e["bases"].add(bname)
                    mag = abs(yv - x) if num else 0
                    if e["ex"] is None or mag > e["max"]:
                        e["max"] = mag
                        allw = ra.warnings + rb.warnings; alln = ra.notes + rb.notes
                        ment = lambda ws: [w for w in ws if f"{b:,}" in w or (b % 10000 == 0 and f"{b // 10000:,}만" in w)]
                        e["ex"] = {"argv": setv(argv0, opt, b - 1 if side == "b-1→b" else b), "from": x, "to": yv, "changed": changed_steps(ra, rb),
                                   "mention": [("⚠" + w)[:160] for w in ment(allw)[:1]] + [w[:160] for w in ment(alln)[:1]],
                                   "wdiff": [w[:200] for w in sorted(set(rb.warnings) ^ set(ra.warnings))[:2]], "ndiff": [w[:200] for w in sorted(set(rb.notes) ^ set(ra.notes))[:2]], "base": bname}
out = [{"sub": k[0], "opt": k[1], "b": k[2], "side": k[3], "key": k[4], "n": v["n"], "max": v["max"], "ex": v["ex"], "bases": sorted(v["bases"])} for k, v in results.items()]
json.dump({"ncalls": ncalls, "npoints": npoints, "nb": len(BALL), "res": out}, open(OUT / f"jumps2_{Y}.json", "w", encoding="utf-8"), ensure_ascii=False)
print("calls", ncalls, "points", npoints, "boundaries", len(BALL), "jump keys", len(out))
