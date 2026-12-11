# -*- coding: utf-8 -*-
"""도구(tools/calc.py income) ↔ 독립 계산기(mycalc.py) 무작위 대조."""
import sys, io, random, json, contextlib, collections, math
from fractions import Fraction as F
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import calc
import mycalc
MAN = 10000
PARSER = calc.build_parser()

FLAGS = [("revenue", "--revenue"), ("expenses", "--expenses"), ("code", "--code"), ("main_expenses", "--main-expenses"),
         ("book_type", "--book-type"), ("prev_revenue", "--prev-revenue"), ("persons", "--persons"),
         ("pension_insurance", "--pension-insurance"), ("yellow", "--yellow-umbrella"), ("deductions", "--deductions"),
         ("children", "--children"), ("pension_savings", "--pension-savings"), ("irp", "--irp"),
         ("withheld", "--withheld"), ("loss_cf", "--loss-carryforward"), ("salary", "--salary"),
         ("salary_tax_paid", "--salary-tax-paid"), ("prepaid", "--prepaid"), ("pension_income", "--pension-income"),
         ("pension_withheld", "--pension-withheld"), ("other_income", "--other-income"),
         ("other_withheld", "--other-withheld"), ("credits", "--credits"), ("group_simple", "--group-simple"),
         ("group_book", "--group-book"), ("elderly", "--elderly"), ("disabled", "--disabled")]
BOOL = [("new_business", "--new-business"), ("diligent", "--diligent"), ("double_entry_credit", "--double-entry-credit"),
        ("e_filing", "--e-filing"), ("no_standard", "--no-standard-credit"), ("woman", "--woman"), ("single_parent", "--single-parent")]


def to_args(i):
    a = ["income", "--year", str(i["year"]), "--method", i["method"]]
    for k, f in FLAGS:
        if i.get(k) is not None:
            a += [f, str(i[k])]
    for k, f in BOOL:
        if i.get(k):
            a.append(f)
    for b in i.get("births", []):
        a += ["--birth", str(b)]
    return a


def run_tool(i):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            r = calc.run(PARSER.parse_args(to_args(i)))
        return r, None
    except SystemExit as e:
        return None, "EXIT %s %s" % (e, buf.getvalue()[-300:])
    except Exception as e:
        return None, "EXC %s %s" % (type(e).__name__, e)


KEYS = ["필요경비", "과세표준", "산출세액", "세액공제", "결정세액", "가산세", "납부세액", "지방소득세_산출", "지방소득세_납부추정"]


def compare(i, rnd=mycalc.ident):
    r, err = run_tool(i)
    if err:
        return {"err": err}
    mine = mycalc.compute(i, rnd)
    diffs = {}
    for k in KEYS:
        tv = r.values.get(k)
        mv = mine[k]
        if k == "세액공제":
            mv = mine["세액공제"] + mine["전자신고"] if False else mine["세액공제"]
        if tv is None:
            diffs[k] = ("없음", float(mv))
            continue
        d = F(tv) - mv
        if d != 0:
            diffs[k] = (tv, float(mv), float(d))
    return {"diffs": diffs, "tool": r, "mine": mine}


def cmdline(i):
    return "python tools/calc.py " + " ".join(to_args(i))


# ---------------- 무작위 입력
BASE_EDGES = [1400*MAN, 5000*MAN, 8800*MAN, 15000*MAN, 30000*MAN, 50000*MAN, 100000*MAN]


def near(rng, v, spread=2):
    return max(0, v + rng.choice([-spread, -1, 0, 1, spread]))


def rand_amount(rng, hi):
    t = rng.random()
    if t < 0.4:
        return rng.randrange(0, hi)
    if t < 0.7:
        return rng.randrange(0, hi // 10000 + 1) * 10000
    return rng.randrange(0, hi // 1000000 + 1) * 1000000


def gen1(rng):
    """1단계: 장부 — 과세표준을 경계 근처로 맞춘다."""
    i = {"year": rng.choice([2024, 2025]), "method": "장부", "persons": rng.choice([1, 1, 2, 3, 4, 6])}
    ded = 150*MAN*i["persons"]
    if rng.random() < 0.6:
        base = near(rng, rng.choice(BASE_EDGES))
        income = base + ded
        exp = rand_amount(rng, 300000000)
        i["revenue"] = income + exp
        i["expenses"] = exp
    else:
        i["revenue"] = rand_amount(rng, rng.choice([30000000, 200000000, 3000000000]))
        i["expenses"] = rand_amount(rng, max(1, i["revenue"]))
    t = rng.random()
    if t < 0.4:
        i["withheld"] = i["revenue"]
    elif t < 0.6:
        i["withheld"] = rng.randrange(0, i["revenue"] + 1)
    if rng.random() < 0.2:
        i["prepaid"] = rand_amount(rng, 5000000)
    return i


CODES_A = ["525101", "523111"]       # 도소매 (가)
CODES_B = ["552101", "722000"]       # 음식·정보통신 (나)
CODES_C = ["809005", "749901", "921902"]   # 교육·사업지원 (다)
CODES_940 = ["940926", "940909", "940903", "940304", "940902", "940600", "940100"]


def gen2(rng):
    """2단계: 단순·기준경비율."""
    y = rng.choice([2024, 2025])
    code = rng.choice(CODES_A + CODES_B + CODES_C + CODES_940 * 2)
    if code not in mycalc.rates(y):
        code = "940926"
    i = {"year": y, "code": code, "persons": rng.choice([1, 1, 2, 3])}
    i["method"] = rng.choice(["단순경비율", "기준경비율"])
    t = rng.random()
    if t < 0.35:
        i["revenue"] = near(rng, rng.choice([4000*MAN, 3600*MAN, 2400*MAN, 7500*MAN, 4800*MAN, 6000*MAN]), rng.choice([2, 10000]))
    else:
        i["revenue"] = rand_amount(rng, rng.choice([50000000, 150000000, 800000000]))
    t = rng.random()
    if t < 0.15:
        i["new_business"] = True
    elif t < 0.9:
        i["prev_revenue"] = near(rng, rng.choice([4800*MAN, 2400*MAN, 3600*MAN, 6000*MAN, 7500*MAN, 15000*MAN, 30000*MAN]), 1) if rng.random() < 0.5 else rand_amount(rng, 400000000)
    if i["method"] == "기준경비율":
        i["main_expenses"] = rand_amount(rng, max(1, int(i["revenue"] * rng.choice([0.3, 0.8, 1.2]))))
        i["book_type"] = rng.choice(["간편장부", "복식부기"])
    if rng.random() < 0.5:
        i["withheld"] = i["revenue"]
    return i


def add3(rng, i):
    """3단계: 소득공제·세액공제."""
    if rng.random() < 0.6:
        i["pension_insurance"] = rand_amount(rng, 6000000)
    if rng.random() < 0.6:
        i["yellow"] = rng.choice([near(rng, v) for v in (200*MAN, 300*MAN, 400*MAN, 500*MAN, 600*MAN)] + [rand_amount(rng, 8000000)])
    if rng.random() < 0.5:
        i["children"] = rng.choice([1, 2, 3, 4])
    if rng.random() < 0.2:
        i["births"] = [rng.choice([1, 2, 3, 4])]
    if rng.random() < 0.6:
        i["pension_savings"] = rng.choice([near(rng, 600*MAN), near(rng, 900*MAN), rand_amount(rng, 10000000)])
    if rng.random() < 0.5:
        i["irp"] = rng.choice([near(rng, 300*MAN), near(rng, 900*MAN), rand_amount(rng, 10000000)])
    if rng.random() < 0.3:
        i["diligent"] = True
    if i["method"] == "장부" and rng.random() < 0.4:
        i["double_entry_credit"] = True
    if rng.random() < 0.5:
        i["e_filing"] = True
    return i


def gen3(rng):
    i = gen1(rng) if rng.random() < 0.7 else gen2(rng)
    if i["method"] == "장부" and rng.random() < 0.5:
        # 사업소득금액을 4천만·6천만·1억·4,500만 경계에 맞춘다
        inc = near(rng, rng.choice([4000*MAN, 6000*MAN, 10000*MAN, 4500*MAN]))
        i["expenses"] = rand_amount(rng, 100000000)
        i["revenue"] = inc + i["expenses"]
        if "withheld" in i:
            i["withheld"] = i["revenue"]
    return add3(rng, i)


def gen4(rng):
    i = gen3(rng) if rng.random() < 0.6 else gen1(rng)
    if rng.random() < 0.7:
        i["salary"] = rng.choice([near(rng, v) for v in (500*MAN, 1500*MAN, 4500*MAN, 10000*MAN, 3300*MAN, 7000*MAN, 12000*MAN, 36250*MAN)] + [rand_amount(rng, 200000000) + 1])
        if rng.random() < 0.5:
            i["salary_tax_paid"] = rand_amount(rng, 3000000)
    if rng.random() < 0.4:
        i["other_income"] = rand_amount(rng, 30000000)
        if rng.random() < 0.5:
            i["other_withheld"] = rand_amount(rng, 2000000)
    if rng.random() < 0.4:
        i["pension_income"] = rng.choice([near(rng, v) for v in (350*MAN, 700*MAN, 1400*MAN, 4100*MAN)] + [rand_amount(rng, 60000000) + 1])
        if rng.random() < 0.5:
            i["pension_withheld"] = rand_amount(rng, 1000000)
    if i["method"] == "장부" and rng.random() < 0.35:
        i["loss_cf"] = rand_amount(rng, 80000000)
    if i["method"] == "장부" and rng.random() < 0.15:
        i["expenses"] = i["revenue"] + rand_amount(rng, 50000000)   # 당해 결손
    return i


def gen5(rng):
    """4단계 + 추가공제(제51조)."""
    i = gen4(rng)
    if i["method"] == "장부" and rng.random() < 0.3:
        inc = near(rng, 3000*MAN)
        i["revenue"] = inc + i["expenses"] if i["expenses"] < i["revenue"] else i["revenue"]
        if rng.random() < 0.5:
            i["expenses"] = max(0, i["revenue"] - inc)
    if rng.random() < 0.5:
        i["elderly"] = rng.choice([1, 2])
        i["persons"] = max(i["persons"], i["elderly"] + 1)
    if rng.random() < 0.3:
        i["disabled"] = 1
    if rng.random() < 0.5:
        i["woman"] = True
    if rng.random() < 0.3:
        i["single_parent"] = True
        i["persons"] = max(i["persons"], 2)
    return i


GENS = {"1": gen1, "2": gen2, "3": gen3, "4": gen4, "5": gen5}


def floor_(x, tag=None):
    return F(math.floor(x))


def round_half_up(x, tag=None):
    return F(math.floor(x + F(1, 2)))


FLOOR_TAGS = set(json.loads(open(__file__.replace("harness.py", "floor_tags.json"), encoding="utf-8").read()))


def toolconv(x, tag=None):
    return floor_(x) if tag in FLOOR_TAGS else round_half_up(x)


RNDS = {"exact": mycalc.ident, "floor": floor_, "round": round_half_up, "tool": toolconv}

if __name__ == "__main__":
    stage, n, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    rnd = RNDS[sys.argv[4]] if len(sys.argv) > 4 else mycalc.ident
    tol = F(sys.argv[5]) if len(sys.argv) > 5 else F(0)
    rng = random.Random(seed)
    for e in sys.argv[7:]:
        mycalc.EMULATE[e] = True
    stats = collections.Counter()
    shown = collections.Counter()
    for _ in range(n):
        i = GENS[stage](rng)
        res = compare(i, rnd)
        stats["n"] += 1
        if "err" in res:
            stats["err"] += 1
            if shown["err"] < 5:
                shown["err"] += 1
                print("ERR", cmdline(i), res["err"][:300])
            continue
        big = {k: v for k, v in res["diffs"].items() if v[0] == "없음" or abs(v[2]) > tol}
        for k in KEYS:
            if k not in big:
                stats["ok_" + k] += 1
        if not big:
            stats["match"] += 1
            continue
        first = [k for k in KEYS if k in big][0]
        stats["first_" + first] += 1
        if shown[first] < int(sys.argv[6] if len(sys.argv) > 6 else 4):
            shown[first] += 1
            print("DIFF", cmdline(i))
            print("    ", {k: v for k, v in big.items()})
    print(dict(stats))
