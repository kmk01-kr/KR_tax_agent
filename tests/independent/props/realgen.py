"""현실적인 크기의 입력 생성기 (세액이 0이 아닌 구간을 주로 지나가도록)."""
import random, math
import fuzz1
from fuzz1 import codes, YEARS, SIMPLE_KEYS, DEPS, FARM, gen as fuzzgen


def rdate(yr=None):
    old = fuzz1.VALID; fuzz1.VALID = True
    try:
        return fuzz1.rdate(yr)
    finally:
        fuzz1.VALID = old

R = random


def lu(a, b):
    return int(math.exp(R.uniform(math.log(a), math.log(b))))


def snap(x):
    """가끔 깔끔한 금액으로"""
    return x if R.random() < .5 else round(x, -6) if x > 2e6 else round(x, -4)


def income(late=False):
    y = R.choice(YEARS)
    a = ["income", f"--year={y}"]
    rev = snap(lu(3e6, 3e9) if R.random() < .85 else lu(1e3, 3e6))
    k = R.random()
    if k < .6:
        a += ["--method=장부", f"--revenue={rev}", f"--expenses={int(rev * R.choice([0, .2, .5, .8, .95, 1.1, R.random()]))}"]
        if R.random() < .3: a.append(f"--book-type={R.choice(['간편장부', '복식부기'])}")
    elif k < .68:
        a += [f"--business-income={snap(lu(1e6, 1e9))}"]
    else:
        mth = R.choice(["단순경비율", "기준경비율"])
        a += [f"--method={mth}", f"--revenue={rev}", f"--code={R.choice(codes + ['940909', '940926', '921505'] * 30)}"]
        if y >= 2026: a.append("--rates-year=2025")
        if mth == "기준경비율" and R.random() < .7: a.append(f"--main-expenses={int(rev * R.random() * .7)}")
    if R.random() < .5: a.append(f"--prev-revenue={snap(lu(1e6, 3e9))}")
    elif R.random() < .2: a.append("--new-business")
    opt = lambda p: R.random() < p
    if opt(.4): a.append(f"--persons={R.choice([1, 2, 3, 4, 5])}")
    if opt(.2): a += [f"--dependent={R.choice(DEPS)}" for _ in range(R.choice([1, 2, 3]))]
    if opt(.3): a.append(f"--pension-insurance={lu(1e5, 8e6)}")
    if opt(.3): a.append(f"--yellow-umbrella={R.choice([1000000, 2000000, 3000000, 4000000, 5000000, 6000000, lu(1e5, 8e6)])}")
    if opt(.2): a.append(f"--deductions={lu(1e5, 2e7)}")
    if opt(.3): a.append(f"--children={R.choice([1, 2, 3, 4])}")
    if opt(.1): a += [f"--birth={R.choice([1, 2, 3])}"]
    if opt(.3): a.append(f"--pension-savings={R.choice([lu(1e5, 1.2e7), 6000000, 4000000])}")
    if opt(.3): a.append(f"--irp={R.choice([lu(1e5, 1.2e7), 3000000, 9000000])}")
    if opt(.2): a.append(f"--credits={lu(1e4, 5e6)}")
    if opt(.25): a.append(f"--salary={snap(lu(1e6, 3e8))}")
    if opt(.15): a.append(f"--salary-tax-paid={lu(1e4, 2e7)}")
    if opt(.12): a.append(f"--pension-income={snap(lu(1e6, 6e7))}")
    if opt(.12): a.append(f"--other-income={snap(lu(1e5, 3e7))}")
    if opt(.08): a.append(f"--other-withheld={lu(1e4, 5e6)}")
    if opt(.1): a.append(f"--other-business-income={snap(lu(1e6, 2e8))}")
    if opt(.4): a.append(f"--withheld={int(rev * R.choice([1, .5, R.random()]))}")
    if opt(.15): a.append(f"--prepaid={lu(1e4, 3e7)}")
    if opt(.1): a.append(f"--withheld-tax={lu(1e4, 5e6)}")
    if opt(.2): a.append(f"--hometown-donation={R.choice([100000, 50000, 200000, 500000, 5000000, 20000000])}")
    if opt(.1): a.append(f"--loss-carryforward={lu(1e5, 2e8)}")
    if opt(.1): a.append(f"--sincere-cost={lu(1e5, 5e6)}")
    if opt(.07): a += [f"--foreign-income={int(rev * R.random())}", f"--foreign-tax={lu(1e4, 2e7)}"]
    if opt(.07): a.append(f"--joint-share={R.choice([0.5, 0.6, 0.3333, 0.25])}")
    for f, p in (("--woman", .1), ("--single-parent", .08), ("--marriage", .1), ("--e-filing", .4), ("--diligent", .1), ("--double-entry-credit", .15),
                 ("--no-standard-credit", .05), ("--elderly=1", .1), ("--disabled=1", .08)):
        if opt(p): a.append(f)
    if opt(.3):
        rl = R.choice(["sme", "startup", "both"])
        sy = y - R.choice([0, 1, 2, 3, 4, 5, 6])
        a += [f"--relief={rl}", "--relief-industry", f"--ksic={R.choice(['J62', 'C10', 'G47', 'M71', 'I56', 'P85', 'F41', 'H49'])}",
              f"--startup-year={sy}", f"--first-income-year={sy + R.choice([0, 0, 1])}",
              f"--startup-area={R.choice(['수도권과밀억제권역', '수도권_그외', '수도권_인구감소지역', '수도권외'])}"]
        for f, p in (("--outside-metro", .5), ("--youth", .4), ("--wholesale-medical", .15), ("--ten-years-diligent", .1), ("--small-enterprise", .2), ("--customs-broker", .05), ("--new-growth-service", .1)):
            if opt(p): a.append(f)
        if opt(.15): a.append(f"--relief-share={R.choice([0.5, 0.25, 0.9])}")
        if opt(.1): a.append(f"--employee-decrease={R.choice([1, 2])}")
        if opt(.1): a += [f"--startup-employees={R.choice(['8:5', '12:11', '5:8', '10:0'])}", f"--startup-staff-group={R.choice(['광업_제조업_건설업_물류산업', '그외'])}"]
        if opt(.1): a.append(f"--venture-year={sy + R.choice([0, 1, 2])}")
    if late:
        k = R.random()
        if k < .5: a += ["--late-filing", f"--filed={rdate(y + 1 + R.choice([0, 0, 1]))}"]
        else: a += [f"--amend-original={lu(1e4, 5e7)}", f"--filed={rdate(y + 1 + R.choice([0, 1, 2]))}"]
        if opt(.5): a.append(f"--paid={rdate(y + 1 + R.choice([1, 2]))}")
        if opt(.2): a.append("--sincere-filer")
    return a


def vat_general():
    y = R.choice(YEARS); a = ["vat-general", f"--year={y}"]
    s = snap(lu(1e6, 3e9))
    k = R.random()
    if k < .5: a.append(f"--sales={s}")
    elif k < .9: a.append(f"--sales-incl={s}")
    else: a += [f"--sales={s}", f"--sales-incl={snap(lu(1e6, 1e9))}"]
    opt = lambda p: R.random() < p
    if opt(.5): a.append(f"--purchase={int(s * R.random())}")
    if opt(.3): a.append(f"--purchase-tax={int(s * R.random() * .1)}")
    if opt(.2): a.append(f"--purchase-supply={int(s * R.random())}")
    if opt(.3): a.append(f"--card-sales={int(s * R.choice([1.1, .5, R.random()]))}")
    if opt(.1): a.append(f"--card-credit-used={R.choice([lu(1e4, 1e7), 5000000, 10000000])}")
    if opt(.2): a.append(f"--prev-supply={R.choice([lu(1e7, 3e9), 1000000000, 1000000001])}")
    if opt(.4): a.append("--e-filing")
    if opt(.1): a.append(f"--zero-rated={lu(1e5, 1e9)}")
    if opt(.15): a += [f"--exempt-sales={lu(1e5, 1e9)}", f"--common-purchase={lu(1e5, 5e8)}"]
    if opt(.1): a.append(f"--returns={int(s * R.random() * .2)}")
    if opt(.1): a.append(f"--nondeductible-purchase={lu(1e5, 1e8)}")
    if opt(.1): a.append(f"--bad-debt={int(s * R.random() * .2)}")
    if opt(.2): a += [f"--farm-purchase={int(s * R.random() * .8)}", f"--farm-type={R.choice(FARM)}"]
    if opt(.1): a.append(f"--credits={lu(1e3, 1e6)}")
    if opt(.1): a.append(f"--stock-credit={lu(1e3, 1e7)}")
    if opt(.2): a.append(f"--prepaid={lu(1e4, 3e7)}")
    return a


def vat_simple():
    y = R.choice(YEARS); a = ["vat-simple", f"--year={y}"]
    for _ in range(R.choice([1, 1, 1, 2, 3])):
        a.append(f"--sales={R.choice(SIMPLE_KEYS)}={snap(lu(1e6, 1.2e8))}")
    opt = lambda p: R.random() < p
    if opt(.5): a.append(f"--purchase={lu(1e5, 1e8)}")
    if opt(.3): a.append(f"--card-sales={lu(1e5, 1e8)}")
    if opt(.1): a.append(f"--card-credit-used={lu(1e4, 1.1e7)}")
    if opt(.4): a.append("--e-filing")
    if opt(.1): a.append(f"--credits={lu(1e3, 1e6)}")
    if opt(.2): a.append(f"--prepaid={lu(1e4, 3e6)}")
    if opt(.2): a.append(f"--months={R.choice([1, 3, 6, 9, 11])}")
    elif opt(.1): a.append("--until-june")
    return a


def penalty():
    y = R.choice(YEARS); a = ["penalty", f"--year={y}"]
    dl = R.choice([f"{y+1}-06-01", f"{y+1}-05-31", f"{y+1}-01-25", f"{y}-07-25", rdate(y + 1)])
    u = snap(lu(1e4, 5e8))
    a += [f"--deadline={dl}", f"--unpaid={u}", f"--type={R.choice(['무신고', '무신고', '과소신고', '고지미납'])}"]
    opt = lambda p: R.random() < p
    import datetime as dt
    d0 = dt.date.fromisoformat(dl)
    fd = d0 + dt.timedelta(days=R.choice([1, 15, 30, 31, 89, 90, 91, 92, 180, 183, 184, 364, 366, 730, 731, 1200, R.randint(1, 2000)]))
    if opt(.7): a.append(f"--filed={fd}")
    if opt(.7): a.append(f"--paid={fd + dt.timedelta(days=R.choice([0, 0, 1, 30, 400, R.randint(0, 2000)]))}")
    if opt(.1): a.append("--fraud")
    if opt(.2): a += ["--double-entry", f"--revenue={lu(1e7, 5e9)}"]
    if opt(.15): a += [f"--calculated-tax={lu(1e4, 3e8)}"] + ([f"--prev-revenue={R.choice([47999999, 48000000, lu(1e6, 3e8)])}"] if opt(.6) else [])
    if opt(.1): a.append("--new-business")
    if opt(.1): a.append(f"--zero-rated={lu(1e5, 1e9)}")
    if opt(.1): a.append(f"--sales-summary={lu(1e5, 1e9)}")
    if opt(.15):
        nd = fd + dt.timedelta(days=R.randint(10, 300))
        a += [f"--notice-date={nd}", f"--notice-due={nd + dt.timedelta(days=R.choice([15, 30, 21]))}"]
        if opt(.5): a.append(f"--notice-amount={R.choice([1499999, 1500000, 1500001, u])}")
    if opt(.1): a.append(f"--pay-deadline={d0 + dt.timedelta(days=R.choice([0, 30, 61]))}")
    return a


def gen(sub):
    f = {"income": income, "vat-general": vat_general, "vat-simple": vat_simple, "penalty": penalty}.get(sub)
    if f and R.random() < .85: return f()
    return fuzzgen(sub, 1.0)
