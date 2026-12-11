import sys, random, csv, collections, json, argparse, time, calendar
from common import *
YEARS = [2023, 2024, 2025, 2026, 2027]
codes = [r["업종코드"] for r in csv.DictReader(open(ROOT / "reference/expense-rates/2025/경비율.csv", encoding="utf-8"))]
R25 = json.load(open(ROOT / "reference/rules/2025.json", encoding="utf-8"))


def collect_nums(o, acc):
    if isinstance(o, dict):
        for v in o.values(): collect_nums(v, acc)
    elif isinstance(o, list):
        for v in o: collect_nums(v, acc)
    elif isinstance(o, (int, float)) and not isinstance(o, bool) and o >= 1000: acc.add(int(o))


BND = set(); collect_nums(R25, BND); BND = sorted(BND)
VALID = False


def rint():
    k = random.random()
    if VALID and (k < .06 or .2 <= k < .30): k = .7
    if k < .12: return 0
    if k < .2: return 1
    if k < .23: return -random.choice([1, 1000000])
    if k < .30: return 10**12
    if k < .5: return random.choice(BND) + random.choice([-1, 0, 1])
    if k < .6: return random.randint(0, 100)
    return random.randint(0, 10**random.randint(3, 10))


def rfloat():
    if VALID: return random.choice([0, 1, 0.5, 0.3333, 0.06, 0.999, 0.02, random.random()])
    return random.choice([0, 0.0, 1, 0.5, 0.3333, -0.1, 1.5, 1e-9, 0.06, 0.999, 100, float("nan"), float("inf"), random.random()])


def rdate(yr=None):
    k = random.random()
    if VALID: k = 1
    if k < .05: return random.choice(["2025-02-30", "abc", "2025/01/01", "20250101", "", "2025-13-01", "9999-12-31", "0001-01-01"])
    y = yr or random.choice([2019, 2022, 2023, 2024, 2025, 2026, 2027, 2028, 2030]); m = random.randint(1, 12)
    d = random.choice([1, 15, 25, 28, 30, 31, random.randint(1, 28)])
    d = min(d, calendar.monthrange(y, m)[1])
    return f"{y:04d}-{m:02d}-{d:02d}"


def find_simple_keys():
    out = []

    def walk(o, name=""):
        if isinstance(o, dict):
            for k, v in o.items():
                if "간이과세" in k and "부가가치율" in k and isinstance(v, dict):
                    out.extend(x for x, y in v.items() if isinstance(y, (int, float)))
                    for y in v.values():
                        if isinstance(y, dict): out.extend(x for x, z in y.items() if isinstance(z, (int, float)))
                walk(v, k)
    walk(R25)
    return out


SIMPLE_KEYS = ["소매음식", "제조농업", "숙박", "건설운수정보통신", "금융전문부동산", "기타서비스"]
DATEOPTS = {"start", "closed", "deadline", "filed", "paid", "from", "to", "changed", "withdraw", "filing-date", "pay-date", "notice-date", "notice-due", "end", "pay-deadline", "summary-filed", "registered", "closed-on"}
DEPS = ["배우자:35:0", "직계존속:72:0", "직계비속:15", "형제자매:25:0:별거", "배우자:40:급여=4000000", "직계비속:0", "직계존속:59:1000001", "직계존속:60:1000000", "직계비속:21:0:장애", "위탁아동:5", "수급자:50", "직계비속:20:급여=5000001", "직계비속:20:급여=5000000"]
RELS = ["배우자", "부모", "자녀", "조부모", "손자녀", "자녀의배우자", "배우자의부모", "배우자의조부모", "배우자의자녀", "형제자매"]
FARM = ["음식점_과세유흥", "음식점_개인", "음식점_기타", "제조_떡방앗간등_개인", "제조_중소기업_개인", "제조_기타", "기타"]


def special(sub, opt):
    o = opt.lstrip("-")
    if o == "year": return random.choice(YEARS) if random.random() > .03 else random.choice([2022, 2028, 0, 1999])
    if sub == "dependent-check" and o == "registered": return None
    if sub == "other-income" and o == "paid": return None
    if o in DATEOPTS: return rdate()
    if o == "code": return random.choice(codes + ["", "999999", "abc", "940909", "940926"])
    if o == "ksic": return random.choice(["J62", "C10", "G47", "", "Z99", "62", "J", "M71", "I56", "P85", "abc", "F41", "H49"])
    if o == "farm-type": return random.choice(FARM + ["", "없는키"])
    if o == "relation": return random.choice(RELS + ["친구", ""])
    if o == "etf": return random.choice(["TIGER미국S&P500", "KODEX", "없는ETF이름zzz", "", "TIGER"])
    if o == "dependent": return random.choice(DEPS + ["배우자", "::", "남:10", "배우자:40:급여=abc"])
    if sub == "vat-simple" and o == "sales":
        return random.choice(SIMPLE_KEYS + ["소매음식", "없는키", ""]) + random.choice(["=", "=", "=", "=", ":", ""]) + str(random.choice([rint(), rint(), rint(), "abc", ""]))
    if o == "sales-code": return random.choice(codes[:400] + ["552101", "940909", "abc"]) + "=" + str(rint())
    if o == "asset" and sub in ("vat-closure", "vat-conversion-stock"):
        return random.choice(["건물", "기타", "기타", "구축물", "차량", ""]) + ":" + str(random.choice([rint(), rint(), "1,000,000", "x"])) + random.choice([":", ":", ":", ":", ""]) + rdate()
    if o == "partial": return rdate() + ":" + str(rint())
    if o == "sale":
        s = f"{rdate()}:{rint()}:{random.choice([rint(), -rint()])}"
        if random.random() < .4: s += ":" + random.choice([rdate(), ""])
        if random.random() < .2: s += ":" + str(rint())
        return s
    if o in ("other-buy", "other-sell"): return f"{rdate()}:{rint()}" + random.choice(["", "", "", "", ":1"])
    if o == "hedge": return f"{random.choice([30000, 0, 1e9, -5, 'x', 30000])}:{random.choice([1450, 0, 1e6])}:{rdate()}:{rdate()}"
    if o in ("youth", "others") and sub == "employment-credit":
        n = random.choice([1, 2, 2, 2, 2, 3, 4, 5])
        return ":".join(str(random.choice([0, 1, 2, 3, 0.5, 10, 1000, -1, "x", 2, 3])) for _ in range(n))
    if o == "startup-employees": return random.choice(["8:5", "5:8", "0:0", "8", "a:b", "10:0", "1000000:1", "5.5:2.25", ":", "8:5:3"])
    if o == "months": return random.choice([1, 6, 12, 0, 13, 7])
    if o in ("persons", "elderly", "disabled", "children", "employee-decrease", "car-index", "life", "years", "age", "payout-years", "days", "insured-days", "required-days"):
        return random.choice([0, 1, 2, 3, 5, 10, 40, 55, 70, 100, 366, 1000, -1, 10**6])
    if o == "birth": return random.choice([1, 2, 3, 4, 0, 10, -1])
    if o in ("startup-year", "first-income-year", "venture-year", "venture-first-income-year", "rates-year"):
        return random.choice([0, 2015, 2018, 2020, 2021, 2022, 2023, 2024, 2025, 2026, 2027, 2030])
    return None


def gen(sub, pvalid=0.75):
    global VALID
    VALID = random.random() < pvalid
    sp = SUBS[sub]; d = {}
    nact = len(sp._actions)
    p = random.choice([0.1, 0.25, 0.5]) if nact > 25 else random.choice([0.3, 0.6, 0.9])
    for b in sp._actions:
        if b.dest == "help": continue
        opt = b.option_strings[-1]
        if not b.required and random.random() > p: continue
        reps = random.choice([1, 1, 2, 3]) if isinstance(b, argparse._AppendAction) else 1
        d[opt] = []
        for _ in range(reps):
            if b.nargs == 0: d[opt].append(None); continue
            v = special(sub, opt)
            if v is None:
                if b.choices: v = random.choice(list(b.choices))
                elif b.type is int: v = rint()
                elif b.type is float: v = rfloat()
                else: v = random.choice(["", "x", "1"])
            d[opt].append(v)
    if VALID: fix(sub, d)
    argv = [sub]
    for opt, vs in d.items():
        for v in vs:
            argv.append(opt if v is None else f"{opt}={v}")
    return argv


def fix(sub, d):
    y = random.choice(YEARS)
    if "--year" in d: d["--year"] = [y]
    S = lambda k, v: d.__setitem__(k, [v])
    if sub == "income":
        if random.random() < .9: d.pop("--year-end-settled", None)
        if "--business-income" in d and random.random() < .7: d.pop("--business-income")
        if "--business-income" in d or "--year-end-settled" in d:
            d.pop("--method", None); d.pop("--expenses", None)
            if "--year-end-settled" in d: S("--code", random.choice(codes))
        else:
            mth = random.choice(["장부", "장부", "단순경비율", "기준경비율"]); S("--method", mth)
            if mth != "장부":
                S("--code", random.choice(codes + ["940909", "940926", "921505"]))
                if y >= 2026 and random.random() < .8: S("--rates-year", 2025)
        if "--birth" in d: d["--birth"] = [random.choice([1, 2, 3, 4]) for _ in d["--birth"]]
        for k in ("--persons", "--elderly", "--disabled", "--children", "--employee-decrease"):
            if k in d: S(k, random.choice([0, 1, 2, 3, 5]))
        if "--joint-share" in d: S("--joint-share", random.choice([0.5, 0.6, 0.3333, 0.99, 0.01]))
        if "--foreign-tax" in d: S("--foreign-income", random.randint(0, max(1, d.get("--revenue", [0])[0])))
        if "--relief-share" in d: S("--relief-share", random.choice([0.5, 0, 1, 0.25]))
        if "--late-filing" in d: d.pop("--amend-original", None)
        if "--filed" in d: S("--filed", rdate(y + 1 + random.choice([0, 0, 1, 3])))
        if "--paid" in d: S("--paid", rdate(y + 1 + random.choice([0, 0, 1, 3])))
        if "--deadline" in d: S("--deadline", f"{y+1}-06-01")
        if "--startup-employees" in d: S("--startup-employees", random.choice(["8:5", "5:8", "0:0", "10:0", "5.5:2.25", "12:11"]))
        if "--dependent" in d: d["--dependent"] = [random.choice(DEPS) for _ in d["--dependent"]]
        if "--relief" in d and random.random() < .7:
            S("--relief", random.choice(["sme", "startup", "both"])); d["--relief-industry"] = [None]
            S("--startup-year", random.choice([y, y - 1, y - 3, y - 5, y - 6])); S("--first-income-year", d["--startup-year"][0] + random.choice([0, 0, 1]))
            S("--startup-area", random.choice(['수도권과밀억제권역', '수도권_그외', '수도권_인구감소지역', '수도권외']))
            S("--ksic", random.choice(["J62", "C10", "G47", "M71", "I56", "P85", "F41", "H49"]))
    elif sub == "vat-general":
        if "--sales" not in d and "--sales-incl" not in d: S("--sales", rint())
        if "--farm-type" in d: S("--farm-type", random.choice(FARM))
        if "--late-filing" in d: d.pop("--amend-original", None)
        if "--filed" in d: S("--filed", rdate(y + random.choice([0, 1, 1, 2])))
        if "--common-ratio" in d: S("--common-ratio", random.choice([0, 0.5, 1, 0.04, 0.05, 0.051]))
    elif sub == "vat-simple":
        if random.random() < .7: d.pop("--sales-code", None)
        n = len(d.get("--sales", [1]))
        d["--sales"] = [random.choice(SIMPLE_KEYS) + "=" + str(rint()) for _ in range(n)]
        if "--months" in d: S("--months", random.choice([1, 3, 6, 11, 12]))
        if "--late-filing" in d: d.pop("--amend-original", None)
        if "--filed" in d: S("--filed", rdate(y + random.choice([1, 1, 2])))
    elif sub == "depreciation":
        d.pop("--cost", None); d.pop("--cost-incl", None)
        S(random.choice(["--cost", "--cost-incl"]), random.choice([rint(), 1000000, 1000001, 999999, 2500000]))
        S("--start", rdate(random.choice([y, y, y - 1, y - 3, y - 10])))
        if "--closed" in d: S("--closed", rdate(y))
        if "--life" in d: S("--life", random.choice([4, 5, 6, 3, 8, 20, 40, 30]))
        if "--business-ratio" in d: S("--business-ratio", random.choice([0.5, 1, 0.01, 0.3333]))
    elif sub == "vehicle":
        d.pop("--cost", None); d.pop("--rent", None)
        if random.random() < .5:
            S("--cost", rint()); d.pop("--rent-type", None)
        else:
            S("--rent", rint()); S("--rent-type", random.choice(["리스", "렌트"]))
        S("--start", rdate(random.choice([y, y, y - 1, y - 4, y - 6])))
        if "--end" in d: S("--end", rdate(random.choice([y, y + 1])))
        if "--business-ratio" in d: S("--business-ratio", random.choice([0, 0.5, 1, 0.8, 0.3333]))
        if "--car-index" in d: S("--car-index", random.choice([1, 2, 3]))
        if "--insured-days" in d: S("--insured-days", random.choice([0, 1, 100, 365, 366]))
        if "--required-days" in d: S("--required-days", random.choice([0, 1, 100, 365, 366]))
    elif sub in ("vat-conversion-stock", "vat-closure"):
        k = "--changed" if sub == "vat-conversion-stock" else "--closed"
        yy = random.choice(YEARS); S(k, rdate(yy))
        kinds = ["건물", "기타"] + (["구축물"] if sub == "vat-closure" else [])
        if "--asset" in d: d["--asset"] = [f"{random.choice(kinds)}:{rint()}:{rdate(random.choice([yy, yy, yy-1, yy-2, yy-5, yy-12]))}" for _ in d["--asset"]]
    elif sub == "penalty":
        S("--deadline", rdate(y + 1))
        for k in ("--filed", "--paid", "--notice-date", "--notice-due", "--pay-deadline", "--summary-filed"):
            if k in d: S(k, rdate(y + 1 + random.choice([0, 0, 1, 2, 6])))
        if "--partial" in d:
            u = d["--unpaid"][0]
            d["--partial"] = [f"{rdate(y + 1 + random.choice([0, 1]))}:{random.randint(0, max(0, u // 4))}" for _ in d["--partial"]]
    elif sub == "cash-receipt-enroll-penalty":
        S("--days", random.choice([0, 1, 100, 365, 366, 364]))
    elif sub == "rent-deposit":
        a, b = sorted([rdate(y), rdate(y)]); S("--from", a); S("--to", b)
    elif sub == "employment-credit":
        d["--year"] = [random.choice([2026, 2027])]
        n = random.choice([2, 2, 3, 4])
        for k in ("--youth", "--others"): S(k, ":".join(str(random.choice([0, 1, 2, 3, 0.5, 10, 2.5, 7])) for _ in range(n)))
    elif sub == "statement-penalty":
        if "--deadline" not in d and d.get("--kind", ["지급명세서"])[0] != "지급명세서": S("--deadline", rdate(y + 1))
    elif sub == "dependent-check":
        if "--relation" in d: S("--relation", random.choice(RELS))
    elif sub == "ria":
        d["--year"] = [2026]
        n = len(d.get("--sale", [1]))

        def sale():
            s = f"{rdate(2026)}:{rint()}:{random.choice([rint(), rint(), -rint()])}"
            if random.random() < .4: s += ":" + random.choice([rdate(random.choice([2025, 2026])), ""])
            if s.count(":") == 3 and random.random() < .5: s += ":" + str(rint())
            return s
        d["--sale"] = [sale() for _ in range(n)]
        for k in ("--other-buy", "--other-sell"):
            if k in d: d[k] = [f"{rdate(random.choice([2026, 2026, 2025, 2027]))}:{rint()}" for _ in d[k]]
        if "--hedge" in d: d["--hedge"] = [f"{random.choice([30000, 0, 1e6, 100])}:{random.choice([1450, 1300])}:{rdate(2026)}:{rdate(2026)}" for _ in d["--hedge"]]
        for k in ("--other-buy", "--other-sell"):
            if k in d and random.random() < .8: d[k] = [f"{rdate(2026)}:{rint()}" for _ in d[k]]
        for k in ("--withdraw", "--filing-date", "--pay-date", "--withdraw-amount", "--balance"):
            d.pop(k, None)
        if random.random() < .4:
            S("--withdraw", random.choice(["2026-12-31", "2027-03-01", "2027-06-15", "2027-12-31"]))
            if random.random() < .5:
                b = rint() + 1; S("--balance", b); S("--withdraw-amount", random.randint(0, b))
            if random.random() < .6: S("--filing-date", random.choice(["2027-05-31", "2027-06-01", "2027-01-05"]))
            if random.random() < .5: S("--pay-date", random.choice(["2027-12-31", "2028-03-01", "2029-01-01"]))
    elif sub == "account-compare":
        S("--years", random.choice([1, 2, 5, 10, 20, 30]))
        S("--contribution", random.choice([rint(), 12000000, 20000000, 6000000, 9000000, 100000000]) or 1)
        S("--return", random.choice([0, 0.06, -0.05, 0.2, 0.0001]))
        if "--age" in d: S("--age", random.choice([20, 40, 54, 55, 60, 69, 70, 79, 80]))
        if "--payout-years" in d: S("--payout-years", random.choice([1, 5, 10, 11, 20]))
        if "--etf" in d: S("--etf", random.choice(["TIGER미국S&P500", "KODEX", "TIGER"]))
        for k in ("--fee", "--account-fee", "--fx-spread", "--yu-rate", "--dividend"):
            if k in d: S(k, random.choice([0, 0.001, 0.02, 0.033, 0.1]))


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    N = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else None
    random.seed(seed)
    stat = collections.Counter(); crashes = collections.defaultdict(list)
    t0 = time.time()
    for sub in SUBS:
        if ONLY and sub not in ONLY: continue
        for i in range(N):
            argv = gen(sub)
            st, r = call(argv)
            stat[(sub, st)] += 1
            if st == "crash":
                sig = r.split(":")[0] + " @ " + r.rsplit(" @ ", 1)[1]
                crashes[(sub, sig)].append((len(argv), argv, r))
    print("seed", seed, "elapsed", round(time.time() - t0, 1))
    for sub in SUBS:
        if ONLY and sub not in ONLY: continue
        print(f"{sub:30s} ok={stat[(sub,'ok')]:5d} exit={stat[(sub,'exit')]:5d} argerr={stat[(sub,'argerr')]:5d} crash={stat[(sub,'crash')]:5d}")
    print("TOTAL", sum(stat.values()), "ok", sum(v for (s, st), v in stat.items() if st == "ok"), "crash", sum(v for (s, st), v in stat.items() if st == "crash"))
    out = []
    for k, v in sorted(crashes.items()):
        v.sort(key=lambda t: t[0])
        out.append({"sub": k[0], "sig": k[1], "n": len(v), "min": v[0][1], "msg": v[0][2]})
        print("\n##", k[0], "|", k[1], "| n=", len(v)); print("  ", v[0][2]); print("  ", cmdline(v[0][1]))
    json.dump(out, open(OUT / f"crash_{seed}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
