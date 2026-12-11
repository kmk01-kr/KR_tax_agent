"""독립 검산: calc.py 의 계산 코드를 쓰지 않고 조문 산식을 분수로 따로 계산해 무작위 입력으로 비교한다.

- 최저한세(조세특례제한법 제132조②, 집행기준 132-126-4): 다른 종합소득이 있으면 사업소득에 대한 산출세액끼리 비교
- 외국납부세액공제 한도(소득세법 제57조① 산식 A × B ÷ C): B에서 감면 대상 국외원천소득 × 감면 비율 제외

세율표·근로소득공제·감면 비율은 일부러 규칙 파일에서 읽지 않고 여기에 다시 적었다(2025·2026년 귀속).
법이 바뀌어 이 테스트가 실패하면 아래 상수를 조문에서 다시 확인해 고친다. 시드는 고정이라 결과는 매번 같다.
"""

import random
import sys
import unittest
from fractions import Fraction as F

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402

# 소득세법 제55조① 세율
BRACKETS = [(14_000_000, F(6, 100)), (50_000_000, F(15, 100)), (88_000_000, F(24, 100)), (150_000_000, F(35, 100)),
            (300_000_000, F(38, 100)), (500_000_000, F(40, 100)), (1_000_000_000, F(42, 100)), (None, F(45, 100))]
BASIC_DEDUCTION = 1_500_000        # 본인 기본공제 (제50조①)


def tax(base: int) -> F:
    t, lo = F(0), 0
    for hi, rate in BRACKETS:
        top = base if hi is None else min(base, hi)
        if top > lo:
            t += (top - lo) * rate
        if hi is None or base <= hi:
            break
        lo = hi
    return t


def earned_income(salary: int) -> int:
    """근로소득금액 = 총급여 − 근로소득공제 (제47조①, 한도 2천만원)"""
    if salary <= 5_000_000:
        d = F(salary) * 70 / 100
    elif salary <= 15_000_000:
        d = 3_500_000 + F(salary - 5_000_000) * 40 / 100
    elif salary <= 45_000_000:
        d = 7_500_000 + F(salary - 15_000_000) * 15 / 100
    elif salary <= 100_000_000:
        d = 12_000_000 + F(salary - 45_000_000) * 5 / 100
    else:
        d = 14_750_000 + F(salary - 100_000_000) * 2 / 100
    return salary - int(min(d, 20_000_000))


def run(cmd: str):
    return calc.run(calc.build_parser().parse_args(cmd.split()))


STARTUP_2026 = " --relief startup --relief-industry --startup-year 2026 --first-income-year 2026 --youth --startup-area "


class MinimumTaxIndependent(unittest.TestCase):
    N = 200

    def test_minimum_tax_on_business_share(self):
        rng, bound = random.Random(11), 0
        for _ in range(self.N):
            rev = rng.randrange(60, 900) * 1_000_000
            exp = rng.randrange(0, rev // 2 // 1_000_000 + 1) * 1_000_000
            sal = rng.choice([0, rng.randrange(10, 300) * 1_000_000])
            area, rate = rng.choice([("수도권_그외", F(75, 100)), ("수도권과밀억제권역", F(50, 100))])   # 제6조①1호 (2026년 이후 창업 청년)
            cmd = (f"income --year 2026 --method 장부 --revenue {rev} --expenses {exp}" + STARTUP_2026 + area
                   + (f" --salary {sal} --salary-tax-paid 0" if sal else ""))
            r = run(cmd)
            biz = rev - exp
            inc = biz + (earned_income(sal) if sal else 0)
            c = r.values["산출세액"]
            self.assertLessEqual(abs(tax(inc - BASIC_DEDUCTION) - c), 1, cmd)
            cb = int(F(c) * biz / inc)                                   # 사업소득에 대한 산출세액
            mintax = int(min(cb, 30_000_000) * F(35, 100) + max(cb - 30_000_000, 0) * F(45, 100))
            full = int(F(c) * rate * biz / inc)
            want = min(full, max(cb - mintax, 0))
            bound += want < full
            self.assertLessEqual(abs(r.values["세액감면"] - want), 1, cmd)
        self.assertGreater(bound, self.N // 5)                           # 최저한세에 실제로 걸린 경우가 충분히 섞였는지


class ForeignTaxCreditIndependent(unittest.TestCase):
    N = 300
    KINDS = [("감면 없음", 2025, "", F(0)),
             ("제7조 30%", 2025, " --relief sme --relief-industry --small-enterprise --outside-metro", F(30, 100)),
             ("제7조 20%", 2025, " --relief sme --relief-industry --small-enterprise", F(20, 100)),
             ("제6조 50%", 2026, STARTUP_2026 + "수도권과밀억제권역", F(50, 100))]

    def test_limit_excludes_relieved_foreign_income(self):
        rng, by_cap, compared = random.Random(21), 0, 0
        for _ in range(self.N):
            kind, year, opt, rate = rng.choice(self.KINDS)
            rev = rng.randrange(40, 600) * 1_000_000 + rng.randrange(0, 1000)
            exp = rng.randrange(0, rev * 6 // 10)
            fi = rng.randrange(1, rev + 1) if rng.random() < 0.9 else rev
            ft = rng.choice([rng.randrange(1, 3_000_000), rng.randrange(1, 80_000_000), 10 ** 9])
            sal = rng.choice([0, 0, rng.randrange(10, 200) * 1_000_000])
            cmd = (f"income --year {year} --method 장부 --revenue {rev} --expenses {exp} --foreign-income {fi} --foreign-tax {ft}" + opt
                   + (f" --salary {sal} --salary-tax-paid 0" if sal else ""))
            r = run(cmd)
            biz = rev - exp
            inc = biz + (earned_income(sal) if sal else 0)
            c = r.values["산출세액"]
            self.assertLessEqual(abs(tax(inc - BASIC_DEDUCTION) - c), 1, cmd)
            relief = r.values.get("세액감면", 0)
            if abs(relief - int(F(c) * rate * biz / inc)) > 1:
                continue                             # 감면한도·최저한세에 걸리면 '감면 비율'이 정해지지 않아 비교하지 않는다
            fsrc = fi - int(F(exp) * fi / rev)       # 국외원천소득 = 국외 수입 − 수입 비율로 안분한 필요경비
            b = fsrc - int(F(fsrc) * rate)           # 감면 대상 국외원천소득 × 감면 비율 제외 (제57조① 산식 B)
            cap = int(F(c) * min(F(b, inc), 1))
            got = next(s.금액 for s in r.steps if s.항목.startswith("외국납부세액공제"))
            others = r.values["세액공제_입력합계"] - got   # 외국납부 외 세액공제 합계는 도구 값을 그대로 쓴다
            want = min(ft, cap, max(c - relief - others, 0))
            compared += 1
            by_cap += want == cap
            self.assertLessEqual(abs(got - want), 2, f"{kind}: {cmd}")
        self.assertGreater(compared, self.N * 9 // 10)
        self.assertGreater(by_cap, self.N // 4)      # 한도가 공제액을 정한 경우가 충분히 섞였는지


if __name__ == "__main__":
    unittest.main()
