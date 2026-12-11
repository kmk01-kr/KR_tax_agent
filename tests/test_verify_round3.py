"""남은 쟁점 반영분 회귀 테스트: 최저한세 사업소득분 비교, 공통매입 5% 특례, 의제매입 과세표준, 카드공제 한도, 외국납부 한도.

기대값은 조문·집행기준으로 손계산한 값이다 (주석 참조).
"""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402


def run(cmd: str):
    return calc.run(calc.build_parser().parse_args(cmd.split()))


def step(r, name):
    return next(s.금액 for s in r.steps if s.항목.startswith(name))


class MinimumTaxOnBusinessShare(unittest.TestCase):
    def test_minimum_tax_compares_business_portion(self):
        # 조특법 제132조②, 집행기준 132-126-4: 사업소득에 대한 산출세액 = 87,885,000 × 2억/2억8,525만 = 61,619,631
        # 최저한세 = 3,000만 × 35% + 31,619,631 × 45% = 24,728,833 → 감면은 61,619,631 − 24,728,833 = 36,890,798 까지
        r = run("income --year 2026 --method 장부 --revenue 300000000 --expenses 100000000 --salary 100000000 --salary-tax-paid 0 "
                "--relief startup --relief-industry --startup-year 2026 --first-income-year 2026 --startup-area 수도권_그외 --youth")
        self.assertEqual(r.values["산출세액"], 87_885_000)
        self.assertEqual(r.values["세액감면"], 36_890_798)

    def test_no_other_income_unchanged(self):
        # 사업소득만 있으면 종전과 같다: 산출 55,490,000, 75% 감면 41,617,500 → 최저한세 21,970,500 까지만 (감면 33,519,500)
        r = run("income --year 2026 --method 장부 --revenue 300000000 --expenses 100000000 "
                "--relief startup --relief-industry --startup-year 2026 --first-income-year 2026 --startup-area 수도권_그외 --youth")
        self.assertEqual(r.values["세액감면"], 55_490_000 - (10_500_000 + 11_470_500))


class VatIssues(unittest.TestCase):
    def test_small_ratio_omission_only_for_supply_ratio(self):
        # 시행령 제81조②1호는 공급가액 비율 기준 — 입력한 비율(제81조④)에는 생략 규정을 쓰지 않는다 (집행기준 40-81-5⑤1호)
        r = run("vat-general --year 2025 --sales 100000000 --common-purchase 11000000 --common-ratio 0.03")
        self.assertEqual(step(r, "공통매입세액 중 면세사업분"), 30_000)
        r = run("vat-general --year 2025 --sales 100000000 --exempt-sales 3000000 --common-purchase 11000000")
        self.assertEqual(step(r, "공통매입세액 중 면세사업분"), 0)
        # 5만원 미만(2호)은 어느 비율이든 전액 공제
        r = run("vat-general --year 2025 --sales 100000000 --common-purchase 330000 --common-ratio 0.5")
        self.assertEqual(step(r, "공통매입세액 중 면세사업분"), 0)

    def test_deemed_input_base_includes_zero_rated(self):
        # 시행령 제84조②: 과세표준 (1억 + 영세율 1.5억) × 55% × 4/104 = 5,288,461
        r = run("vat-general --year 2025 --sales 100000000 --zero-rated 150000000 --farm-purchase 150000000 --farm-type 제조_중소기업_개인")
        self.assertEqual(step(r, "의제매입세액 한도"), 5_288_461)

    def test_card_credit_alternative_limit_reported(self):
        # 제46조②·제49조②2호: 예정고지세액을 빼고 보면 한도 50만 − 30만 = 20만
        r = run("vat-general --year 2025 --sales 100000000 --purchase-supply 95000000 --card-sales 60000000 --prepaid 300000")
        self.assertEqual(step(r, "신용카드 등 발행세액공제"), 500_000)
        self.assertEqual(r.values["카드공제_다른해석"], 200_000)
        self.assertTrue(any("제49조②2호" in w and "확인 필요" in w for w in r.warnings))


class OtherFixes(unittest.TestCase):
    def test_foreign_tax_credit_limit_excludes_relieved_income(self):
        # 소득세법 제57조① 산식 B: 국외원천소득 3,500만 − 3,500만 × 감면 30% = 2,450만 → 한도 10,680,000 × 2,450/7,000 = 3,738,000
        r = run("income --year 2025 --method 장부 --revenue 100000000 --expenses 30000000 --foreign-income 50000000 --foreign-tax 5000000 "
                "--relief sme --relief-industry --small-enterprise --outside-metro")
        self.assertEqual(step(r, "외국납부세액공제"), 3_738_000)
        # 감면이 없으면 3,500만 그대로: 10,680,000 × 3,500/7,000
        r = run("income --year 2025 --method 장부 --revenue 100000000 --expenses 30000000 --foreign-income 50000000 --foreign-tax 9000000")
        self.assertEqual(step(r, "외국납부세액공제"), 5_340_000)

    def test_mold_not_listed_in_2023(self):
        r = run("depreciation --year 2023 --cost 20000000 --start 2023-03-02 --asset 금형")
        self.assertTrue(any("금형이 없습니다" in w for w in r.warnings))
        r = run("depreciation --year 2024 --cost 20000000 --start 2024-03-02 --asset 금형")
        self.assertFalse(any("금형이 없습니다" in w for w in r.warnings))

    def test_installment_values(self):
        # 2025년 귀속: 납부기한 2026-06-01(5.31. 일요일) → 분납기한 2026-08-03 (국세청 세금절약 가이드 I)
        v = run("installment --year 2025 --due 30000000").values
        self.assertEqual((v["분납액"], v["분납기한"], v["납부기한"]), (15_000_000, "2026-08-03", "2026-06-01"))


if __name__ == "__main__":
    unittest.main()
