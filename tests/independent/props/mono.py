"""성질 2 단조성. python mono.py <seed> <bases per sub> [sub,sub]
위반은 mono_<seed>.json 에 저장하고, 정수 옵션 위반은 이분법으로 1원 문턱을 찾아 그 지점의 점프 크기와 바뀐 단계를 적는다."""
import sys, re, json, collections, datetime as dt
from fuzz1 import *
import realgen

I, D = +1, -1   # metric 이 늘어야(줄지 않아야) / 줄어야(늘지 않아야)
T_INC = ("결정세액", "납부세액", "합계")
T_PAY = ("납부세액", "합계")
SPEC = {
    "income": {
        "int": {
            "--revenue": (I, T_INC), "--salary": (I, T_INC), "--pension-income": (I, T_INC), "--other-income": (I, T_INC),
            "--other-business-income": (I, T_INC), "--business-income": (I, T_INC),
            "--expenses": (D, T_INC), "--main-expenses": (D, T_INC), "--pension-insurance": (D, T_INC), "--yellow-umbrella": (D, T_INC),
            "--deductions": (D, T_INC), "--persons": (D, T_INC), "--children": (D, T_INC),
            "--pension-savings": (D, T_INC), "--irp": (D, T_INC), "--credits": (D, T_INC), "--sincere-cost": (D, T_INC),
            "--loss-carryforward": (D, T_INC), "--hometown-donation": (D, T_INC), "--foreign-tax": (D, T_INC),
            "--withheld": (D, T_PAY), "--withheld-tax": (D, T_PAY), "--prepaid": (D, T_PAY), "--salary-tax-paid": (D, T_PAY),
            "--pension-withheld": (D, T_PAY), "--other-withheld": (D, T_PAY),
        },
        "flag": {"--woman": (D, T_INC), "--single-parent": (D, T_INC), "--marriage": (D, T_INC), "--e-filing": (D, T_PAY), "--diligent": (D, T_INC),
                 "--double-entry-credit": (D, T_INC), "--outside-metro": (D, T_INC), "--youth": (D, T_INC), "--no-standard-credit": (I, T_INC),
                 "--relief=sme --relief-industry --ksic=J62": (D, T_INC),
                 "--relief=startup --relief-industry --startup-year=YEAR --first-income-year=YEAR --startup-area=수도권외": (D, T_INC),
                 "--relief=both --relief-industry --ksic=J62 --startup-year=YEAR --first-income-year=YEAR --startup-area=수도권외": (D, T_INC)},
        "drop": ["--late-filing", "--filed", "--paid", "--deadline", "--amend-original", "--sincere-filer"],
    },
    "vat-general": {
        "int": {"--sales": (I, ("납부세액", "차가감")), "--sales-incl": (I, ("납부세액", "차가감")), "--zero-rated": (I, ("차가감",)),
                "--purchase-tax": (D, ("납부세액", "차가감")), "--purchase": (D, ("납부세액", "차가감")), "--purchase-supply": (D, ("납부세액", "차가감")),
                "--credits": (D, ("차가감",)), "--prepaid": (D, ("차가감",)), "--card-sales": (D, ("차가감",)), "--bad-debt": (D, ("차가감",)),
                "--farm-purchase": (D, ("차가감",)), "--stock-credit": (D, ("차가감",)), "--returns": (D, ("차가감",)), "--common-purchase": (D, ("차가감",)),
                "--card-credit-used": (I, ("차가감",)), "--exempt-sales": (I, ("차가감",)), "--nondeductible-purchase": (I, ("차가감",))},
        "flag": {"--e-filing": (D, ("차가감",))},
        "drop": ["--late-filing", "--filed", "--paid", "--deadline", "--amend-original", "--period", "--closed-on"],
    },
    "vat-simple": {
        "int": {"--purchase": (D, ("차가감",)), "--credits": (D, ("차가감",)), "--prepaid": (D, ("차가감",)), "--card-sales": (D, ("차가감",)),
                "--card-credit-used": (I, ("차가감",)), "SALES": (I, ("납부세액", "차가감"))},
        "flag": {"--e-filing": (D, ("차가감",))},
        "drop": ["--late-filing", "--filed", "--paid", "--deadline", "--amend-original", "--sales-code"],
    },
    "vat-prepay": {"int": {"--prev-tax": (I, ("예정고지",))}},
    "penalty": {"int": {"--unpaid": (I, ("가산세합계",)), "--revenue": (I, ("가산세합계",)), "--zero-rated": (I, ("가산세합계",)), "--sales-summary": (I, ("가산세합계",)),
                        "--dunning-fee": (I, ("가산세합계",)), "--calculated-tax": (I, ("가산세합계",))},
                "flag": {"--fraud": (I, ("가산세합계",)), "--double-entry": (I, ("가산세합계",))},
                "date": {"--paid": (I, ("가산세합계",)), "--filed": (I, ("가산세합계",))},
                "drop": ["--partial"]},
    "statement-penalty": {"int": {"--amount": (I, ("가산세",))}, "date": {"--filed": (I, ("가산세",))}},
    "invoice-penalty": {"int": {"--amount": (I, ("가산세",))}},
    "account-penalty": {"int": {"--revenue": (I, ("가산세",)), "--unused": (I, ("가산세",)), "--trade-total": (I, ("가산세",))}, "date": {"--registered": (I, ("가산세",))}},
    "cash-receipt-penalty": {"int": {"--amount": (I, ("가산세",))}, "flag": {"--self-reported": (D, ("가산세",))}},
    "cash-receipt-enroll-penalty": {"int": {"--revenue": (I, ("가산세",)), "--days": (I, ("가산세",))}},
    "interim": {"int": {"--half-income": (I, ("추계액",)), "--deductions": (D, ("추계액",)), "--credits": (D, ("추계액",)), "--withheld": (D, ("추계액",)), "--loss": (D, ("추계액",))}},
    "rent-deposit": {"int": {"--deposit": (I, ("소득세_간주임대료", "부가세_공급가액", "부가세")), "--construction-cost": (D, ("소득세_간주임대료",)), "--interest-income": (D, ("소득세_간주임대료",))},
                     "date": {"--to": (I, ("소득세_간주임대료", "부가세_공급가액"))}},
    "installment": {"int": {"--due": (I, ("분납한도", "지방분납한도"))}},
    "other-income": {"int": {"PAID": (I, ("기타소득금액", "원천징수")), "--base": (I, ("종합과세_추가세액",))}},
    "health-insurance": {"int": {k: (I, ("연보험료", "월합계_재산포함")) for k in ("--business-income", "--financial", "--salary", "--pension", "--other-income", "--property-base", "--lease-eval")}},
    "entertainment": {"int": {"--revenue": (I, ("한도", "인정액")), "--spent": (I, ("인정액", "한도초과")), "--no-proof": (D, ("인정액",)), "--related-revenue": (D, ("한도",)), "--months": (I, ("한도",))},
                      "flag": {"--non-sme": (D, ("한도",))}},
    "depreciation": {"int": {"--cost": (I, ("상각범위액", "즉시상각")), "--cost-incl": (I, ("상각범위액", "즉시상각"))}},
    "vehicle": {"int": {"--cost": (I, ("필요경비",)), "--rent": (I, ("필요경비",)), "--other-costs": (I, ("필요경비",)), "--carryover": (I, ("필요경비",))},
                "flag": {"--excluded-business": (D, ("필요경비",))}},
    "vat-closure": {"int": {"STOCK": (I, ("공급가액", "매출세액"))}},
    "vat-conversion-stock": {"int": {"STOCK": (I, ("재고매입세액",))}},
    "ria": {"int": {"--other-gain": (I, ("세액_공제후", "세액_공제전")), "--hedge-investment": (I, ("환헤지공제",)), "--held-value": (I, ("환헤지공제",))}},
    "account-compare": {"int": {"--contribution": (I, ("일반_세후", "ISA_세후", "연금_세후", "노란우산_세후")), "--base": (D, ("일반_세후",))}},
    "dependent-check": {"int": {}},
}


def split(argv):
    return [a.split("=", 1) if "=" in a and a.startswith("--") else [a] for a in argv]


def get(argv, opt):
    for a in argv:
        if a.startswith(opt + "="): return a.split("=", 1)[1]
    return None


def setv(argv, opt, val):
    out = [a for a in argv if not a.startswith(opt + "=")]
    return out + [f"{opt}={val}"]


def base_value(argv, opt):
    """(현재값, setter)"""
    if opt in ("SALES", "PAID", "STOCK"):
        name = {"SALES": "--sales", "PAID": "--paid", "STOCK": "--stock"}[opt]
        idx = [i for i, a in enumerate(argv) if a.startswith(name + "=")]
        if not idx: return None, None
        i = idx[0]; body = argv[i].split("=", 1)[1]
        if opt == "SALES":
            k, v = body.split("=")
            return int(v), lambda nv: argv[:i] + [f"{name}={k}={nv}"] + argv[i + 1:]
        return int(body), lambda nv: argv[:i] + [f"{name}={nv}"] + argv[i + 1:]
    v = get(argv, opt)
    v0 = int(v) if v is not None else 0
    return v0, lambda nv: setv(argv, opt, nv)


def metric(r, k):
    v = r.values.get(k)
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def changed_steps(r0, r1):
    a = {s.항목: s.금액 for s in r0.steps}; b = {s.항목: s.금액 for s in r1.steps}
    out = []
    for k in list(dict.fromkeys(list(a) + list(b))):
        x, y = a.get(k), b.get(k)
        if x != y and (x is None or y is None or abs((x or 0) - (y or 0)) > 5): out.append(f"{k}: {x}→{y}")
    return out[:6]


def bisect(setter, v0, v1, key, dirn):
    """v0(정상)~v1(위반) 사이에서 1원 차이로 위반이 생기는 지점을 찾는다."""
    def val(v):
        st, r = call(setter(v)); return (metric(r, key) if st == "ok" else None), (r if st == "ok" else None)
    m0, _ = val(v0)
    lo, hi = v0, v1
    for _ in range(64):
        if hi - lo <= 1: break
        mid = (lo + hi) // 2
        mm, _ = val(mid)
        if mm is None: return None
        if (mm - m0) * dirn < -1: hi = mid
        else: lo = mid
    ml, rl = val(lo); mh, rh = val(hi)
    if ml is None or mh is None: return None
    return {"at": hi, "before": ml, "after": mh, "jump": mh - ml, "changed": changed_steps(rl, rh)}


if __name__ == "__main__":
    seed = int(sys.argv[1]); N = int(sys.argv[2]); ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else None
    random.seed(seed)
    checks = collections.Counter(); viol = []
    for sub, spec in SPEC.items():
        if sub not in SUBS or (ONLY and sub not in ONLY): continue
        nb = 0; tries = 0
        while nb < N and tries < N * 30:
            tries += 1
            argv = realgen.gen(sub)
            argv = [a for a in argv if a.split("=")[0] not in spec.get("drop", [])]
            st, r0 = call(argv)
            if st != "ok": continue
            nb += 1
            year = get(argv, "--year") or "2025"
            for opt, (dirn, keys) in spec.get("int", {}).items():
                v0, setter = base_value(argv, opt)
                if setter is None: continue
                if opt == "--business-income" and get(argv, "--business-income") is None: continue
                if opt in ("--persons", "--children", "--months", "--days"): deltas = [1]
                else: deltas = [1, random.randint(2, 10 ** random.randint(2, 9)), random.choice([10000, 100000, 1000000, 10000000])]
                st0, ra = call(setter(v0))
                if st0 != "ok": continue
                for dl in deltas:
                    st1, rb = call(setter(v0 + dl))
                    if st1 != "ok": continue
                    for k in keys:
                        a, b = metric(ra, k), metric(rb, k)
                        if a is None or b is None: continue
                        checks[(sub, opt)] += 1
                        if (b - a) * dirn < 0:
                            e = {"sub": sub, "opt": opt, "dir": dirn, "key": k, "v0": v0, "v1": v0 + dl, "m0": a, "m1": b, "argv": setter(v0)}
                            if abs(b - a) > 1:
                                e["bisect"] = bisect(setter, v0, v0 + dl, k, dirn)
                            viol.append(e)
            for flag, (dirn, keys) in spec.get("flag", {}).items():
                parts = flag.replace("YEAR", str(int(year) - 1)).split(" ")
                if any(a == parts[0] or a.split("=")[0] == parts[0].split("=")[0] for a in argv): continue
                st1, rb = call(argv + parts)
                if st1 != "ok": continue
                for k in keys:
                    a, b = metric(r0, k), metric(rb, k)
                    if a is None or b is None: continue
                    checks[(sub, flag.split(" ")[0])] += 1
                    if (b - a) * dirn < 0:
                        viol.append({"sub": sub, "opt": flag, "dir": dirn, "key": k, "m0": a, "m1": b, "argv": argv, "changed": changed_steps(r0, rb)})
            for opt, (dirn, keys) in spec.get("date", {}).items():
                v = get(argv, opt)
                if v is None: continue
                try: d0 = dt.date.fromisoformat(v)
                except ValueError: continue
                for dl in (1, random.randint(2, 40), random.randint(41, 1200)):
                    st1, rb = call(setv(argv, opt, (d0 + dt.timedelta(days=dl)).isoformat()))
                    if st1 != "ok": continue
                    for k in keys:
                        a, b = metric(r0, k), metric(rb, k)
                        if a is None or b is None: continue
                        checks[(sub, opt)] += 1
                        if (b - a) * dirn < 0:
                            viol.append({"sub": sub, "opt": opt, "dir": dirn, "key": k, "v0": v, "v1": (d0 + dt.timedelta(days=dl)).isoformat(), "m0": a, "m1": b, "argv": argv, "changed": changed_steps(r0, rb)})
    json.dump({"checks": {f"{a}|{b}": n for (a, b), n in checks.items()}, "viol": viol}, open(OUT / f"mono_{seed}.json", "w", encoding="utf-8"), ensure_ascii=False, default=str)
    vc = collections.Counter((v["sub"], v["opt"].split(" ")[0]) for v in viol)
    print("checks", sum(checks.values()), "violations", len(viol))
    for (sub, opt), n in sorted(checks.items()):
        print(f"  {sub:28s} {opt:28s} checks={n:6d} viol={vc.get((sub, opt), 0)}")
