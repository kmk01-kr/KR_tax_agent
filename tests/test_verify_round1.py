"""독립 재구현 대조·조문별 코드 대조(2026-12)에서 찾은 오류의 회귀 테스트.

각 기대값은 조문으로 손계산한 값이다 (주석의 조문 참조).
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


STARTUP = ("income --method 장부 --relief startup --relief-industry --startup-staff-group 그외 ")


class StartupExtraRelief(unittest.TestCase):
    """조세특례제한법 제6조⑦ 고용증가 추가감면."""

    def test_extra_relief_outside_minimum_tax(self):
        # 제132조②4호나목: ⑦ 추가감면분은 최저한세 대상이 아니다. 산출 55,490,000 × 50% + 50% → 결정세액 0
        r = run(STARTUP + "--year 2026 --revenue 300000000 --expenses 100000000 --startup-year 2025 --first-income-year 2025 "
                          "--startup-area 수도권외 --startup-employees 10:5")
        self.assertEqual(r.values["세액감면"], 55_490_000)
        self.assertFalse(any(s.항목.startswith("최저한세 조정") for s in r.steps))

    def test_old_formula_half(self):
        # 2024.12.31. 이전 창업: (6 − 5)/5 × 50/100 = 10% (법률 제20617호 부칙 제2조 — 개정 산식은 2025.1.1. 이후 창업분부터)
        for year in (2024, 2026):
            r = run(STARTUP + f"--year {year} --revenue 300000000 --expenses 100000000 --startup-year 2023 --first-income-year 2023 "
                              "--startup-area 수도권외 --startup-employees 6:5")
            self.assertEqual(step(r, "세액감면: 창업중소기업 고용증가 추가감면"), 5_549_000, year)

    def test_new_formula_full(self):
        r = run(STARTUP + "--year 2026 --revenue 300000000 --expenses 100000000 --startup-year 2025 --first-income-year 2025 "
                          "--startup-area 수도권외 --startup-employees 6:5")
        self.assertEqual(step(r, "세액감면: 창업중소기업 고용증가 추가감면"), 11_098_000)

    def test_old_rule_excludes_overconcentration_area(self):
        # 종전 ⑦: 창업중소기업은 수도권과밀억제권역 외 창업만 → ⑥ 50%만
        r = run(STARTUP + "--year 2024 --revenue 80000000 --expenses 10000000 --startup-year 2023 --first-income-year 2023 "
                          "--startup-area 수도권과밀억제권역 --startup-employees 8:5")
        self.assertEqual(r.values["세액감면"], 5_340_000)


class ReliefLimits(unittest.TestCase):
    SME = "income --year 2025 --method 장부 --revenue 3000000000 --expenses 1800000000 --relief sme --relief-industry --small-enterprise --outside-metro "

    def test_cap_applies_after_proration(self):
        # 제7조①: 한도 1억은 '해당 사업장 소득에 대한 소득세 × 감면 비율'에 건다
        r = run(self.SME + "--salary 600000000 --salary-tax-paid 0")   # 734,385,000 × 12/17.8 × 30% = 148,527,303 → 1억
        self.assertEqual(r.values["세액감면"], 100_000_000)
        r = run(self.SME + "--relief-share 0.5")                       # 473,385,000 × 0.5 × 30%
        self.assertEqual(r.values["세액감면"], 71_007_750)
        r = run(self.SME)                                              # 142,015,500 → 1억
        self.assertEqual(r.values["세액감면"], 100_000_000)

    def test_veterinary_excluded_from_startup_relief(self):
        # 제6조③10호 단서 바목 수의업
        r = run("income --year 2025 --revenue 300000000 --method 장부 --book-type 복식부기 --expenses 150000000 --code 852000 "
                "--relief startup --relief-industry --startup-year 2024 --first-income-year 2024 --youth --startup-area 수도권외")
        self.assertEqual(r.values["세액감면"], 0)

    def test_relief_period_deemed_start(self):
        # 제6조① 괄호: 창업 후 5년이 되는 날이 속하는 과세연도까지 소득이 없으면 그 과세연도부터 5개 과세연도
        base = "income --method 장부 --revenue 100000000 --expenses 30000000 --relief startup --relief-industry --startup-area 수도권외 --startup-year 2016 --first-income-year 2023 "
        self.assertEqual(run(base + "--year 2026").values["세액감면"], 0)          # 2021~2025
        self.assertGreater(run(base + "--year 2025").values["세액감면"], 0)

    def test_first_income_before_startup_rejected(self):
        r = run("income --year 2026 --method 장부 --revenue 100000000 --expenses 30000000 --relief startup --relief-industry "
                "--startup-area 수도권외 --startup-year 2026 --first-income-year 2023")
        self.assertEqual(r.values["세액감면"], 0)
        self.assertTrue(any("앞섭니다" in w for w in r.warnings))


class LossOffset(unittest.TestCase):
    """소득세법 제45조①·③1호: 결손금·이월결손금은 근로 → 연금 → 기타소득금액 순서로 공제."""
    B = "income --year 2025 --method 장부 "

    def test_loss_against_other_income(self):
        r = run(self.B + "--revenue 30000000 --expenses 54000000 --other-income 8080000")
        self.assertEqual(r.values["과세표준"], 0)
        self.assertTrue(any("결손금 15,920,000이 남았습니다" in w for w in r.warnings))

    def test_loss_against_pension_income(self):
        r = run(self.B + "--revenue 30000000 --expenses 54000000 --pension-income 30000000")
        self.assertEqual(r.values["과세표준"], 0)

    def test_carryforward_against_other_income(self):
        r = run(self.B + "--revenue 60000000 --expenses 0 --loss-carryforward 70000000 --other-income 20000000")
        self.assertEqual(r.values["과세표준"], 8_500_000)
        self.assertEqual(r.values["결정세액"], 440_000)

    def test_loss_order_salary_then_other(self):
        # 결손 2,400만: 근로소득금액(총급여 1,000만 − 공제 550만 = 450만) 먼저, 나머지는 기타소득 808만에서
        r = run(self.B + "--revenue 30000000 --expenses 54000000 --salary 10000000 --salary-tax-paid 0 --other-income 8080000")
        self.assertEqual(r.values["과세표준"], 0)
        self.assertTrue(any("결손금 11,420,000이 남았습니다" in w for w in r.warnings))


class YellowUmbrellaCap(unittest.TestCase):
    """조세특례제한법 제86조의3① 단서: 공제액은 사업소득금액(부동산임대업 제외)을 한도로 한다."""

    def test_capped_by_business_income(self):
        r = run("income --year 2025 --method 장부 --revenue 10000000 --expenses 9000000 --yellow-umbrella 5000000 --salary 30000000 --salary-tax-paid 0")
        self.assertEqual(step(r, "노란우산공제"), 1_000_000)
        self.assertEqual(r.values["과세표준"], 18_750_000)

    def test_zero_when_business_loss(self):
        r = run("income --year 2025 --method 장부 --revenue 30000000 --expenses 40000000 --yellow-umbrella 3000000 --salary 40000000 --salary-tax-paid 0")
        self.assertEqual(step(r, "노란우산공제"), 0)
        self.assertEqual(r.values["과세표준"], 17_250_000)


class StandardRateDoubleEntry(unittest.TestCase):
    def test_double_entry_auto_applied(self):
        # 시행령 제143조③1호다목 단서(기준경비율 1/2), 시행규칙 제67조(배율 3.4): 복식부기의무자로 판정되면 자동 적용
        cmd = "income --year 2025 --method 기준경비율 --revenue 90000000 --code 525101 --main-expenses 5000000 --prev-revenue 400000000"
        r = run(cmd)
        self.assertEqual(r.values["과세표준"], 41_340_000)
        self.assertEqual(r.values["과세표준"], run(cmd + " --book-type 복식부기").values["과세표준"])
        self.assertEqual(r.values["가산세"], 988_200)


class DeductionReview(unittest.TestCase):
    def test_pension_credit_rate_salary_only(self):
        # 제59조의3① 괄호: 근로소득만 있으면 총급여 5,500만원 이하일 때 15%
        self.assertEqual(step(run("income --year 2025 --revenue 0 --method 장부 --salary 56000000 --salary-tax-paid 0 --irp 9000000"), "연금계좌세액공제"), 1_080_000)
        self.assertEqual(step(run("income --year 2025 --revenue 0 --method 장부 --salary 55000000 --salary-tax-paid 0 --irp 9000000"), "연금계좌세액공제"), 1_350_000)

    def test_loss_netted_with_other_workplace(self):
        # 제19조②·제45조①: 사업소득금액은 사업장 합계 — 결손 1,000만 + 다른 사업장 3,000만 = 2,000만
        r = run("income --year 2025 --revenue 10000000 --method 장부 --expenses 20000000 --other-business-income 30000000")
        self.assertEqual(r.values["과세표준"], 18_500_000)
        self.assertFalse(any("남았습니다" in w for w in r.warnings))

    def test_own_additional_deduction_kept_with_dependents(self):
        # 제51조①: 본인도 추가공제 대상 — 본인 경로우대 100만 + 장애인 200만 + 부양가족 경로우대 100만
        r = run("income --year 2025 --revenue 50000000 --method 장부 --dependent 직계존속:75 --elderly 1 --disabled 1")
        self.assertEqual(step(r, "추가공제: 경로우대"), 2_000_000)
        self.assertEqual(step(r, "추가공제: 장애인"), 2_000_000)

    def test_article_61_salary_credit_not_in_group(self):
        # 제61조②에 근로소득세액공제(제59조)는 없다: 자녀 55만 + 연금 45만 + 표준 13만 = 113만 ≤ 산출 117만 → ② 미적용,
        # ③으로 초과분 167,228만큼 연금계좌세액공제를 받지 않은 것으로 본다
        r = run("income --year 2025 --revenue 12000000 --method 장부 --salary 12000000 --salary-tax-paid 0 --children 2 --irp 3000000")
        self.assertEqual(r.values["결정세액"], 0)
        self.assertFalse(any("제61조②" in n for n in r.notes))
        self.assertTrue(any("제61조③" in n and "167,228" in n for n in r.notes))

    def test_regional_cap_covers_income_plus_property(self):
        # 시행령 제32조1호나목: 상한은 '지역가입자의 월별 보험료액'(소득분 + 재산분)
        r = run("health-insurance --year 2024 --business-income 900000000 --property-base 3000000000")
        self.assertEqual(r.values["월건강보험료_1"] + r.values["월재산보험료"], 4_504_170)


class VatPenaltyReview(unittest.TestCase):
    def test_reduction_period_rolls_over_holiday(self):
        # 국세기본법 제4조 → 민법 제161조: 1개월 말일 2024-08-25(일) → 8.26.(월)까지 50% 감면
        r = run("penalty --year 2024 --deadline 2024-07-25 --unpaid 10000000 --type 무신고 --filed 2024-08-26 --paid 2024-08-26")
        self.assertEqual(r.values["가산세합계"], 1_070_400)
        r = run("penalty --year 2024 --deadline 2024-07-25 --unpaid 10000000 --type 무신고 --filed 2024-08-27 --paid 2024-08-26")
        self.assertEqual(r.values["가산세합계"], 1_470_400)

    def test_conversion_stock_after_waiver(self):
        # 부가가치세법 제5조⑤1호: 간이과세 포기로 6.1. 전환 → 1.1.~5.31.이 하나의 과세기간 (경과 1)
        self.assertEqual(run("vat-conversion-stock --changed 2025-06-01 --asset 기타:110000000:2025-01-18").values["재고매입세액"], 4_725_000)
        self.assertEqual(run("vat-conversion-stock --changed 2025-01-01 --asset 기타:110000000:2024-08-18").values["재고매입세액"],
                         run("vat-conversion-stock --changed 2025-07-01 --asset 기타:110000000:2025-02-18").values["재고매입세액"])

    def test_estimated_deemed_rent_ignores_construction_cost(self):
        # 소득세법 시행령 제53조④2호: 추계는 보증금 적수 × 1/365 × 이자율
        base = "rent-deposit --year 2025 --from 2025-01-01 --to 2025-12-31 --construction-cost 200000000 --estimate --deposit "
        self.assertEqual(run(base + "500000000").values["소득세_간주임대료"], 15_500_000)
        self.assertEqual(run(base + "100000000").values["소득세_간주임대료"], 3_100_000)

    def test_deemed_input_base_net_of_returns(self):
        # 시행령 제84조②의 과세표준은 환입을 뺀 금액(법 제29조⑤): 1.9억 → 9/109, 한도 70%
        r = run("vat-general --year 2025 --sales 210000000 --returns 22000000 --farm-purchase 150000000 --farm-type 음식점_개인")
        self.assertEqual(step(r, "의제매입세액 한도"), 10_981_651)

    def test_efiling_credit_when_purchases_exist(self):
        # 조세특례제한법 제104조의8② 단서: '매출가액과 매입가액이 없는' 경우만 제외
        r = run("vat-general --year 2025 --sales 0 --exempt-sales 1000000 --common-purchase 1100000 --e-filing")
        self.assertEqual(r.values["전자신고공제"], 10_000)
        r = run("vat-general --year 2025 --sales 0 --e-filing")
        self.assertFalse(r.values.get("전자신고공제"))


class InputGuards(unittest.TestCase):
    """잘못된 입력은 음수 결과나 오류 추적 화면이 아니라 안내문으로 끝나야 한다."""

    def _rejects(self, cmd, word):
        a = calc.build_parser().parse_args(cmd.split())
        with self.assertRaises(SystemExit) as e:
            calc.checked(a, calc.run)
        self.assertIn(word, str(e.exception))

    def test_ratio_range(self):
        self._rejects("income --year 2025 --revenue 100000000 --method 장부 --expenses 20000000 --relief sme --relief-industry --ksic J62 --relief-share 1.5", "0~1")
        self._rejects("vat-general --year 2025 --sales 1000000 --exempt-sales 100 --common-purchase 1100000 --common-ratio 1.5", "0~1")
        self._rejects("vat-general --year 2025 --sales 1000000 --exempt-sales 100 --common-purchase 1100000 --common-ratio inf", "0~1")

    def test_related_amounts(self):
        self._rejects("entertainment --year 2025 --revenue 850273 --spent 3500000 --related-revenue 2000001", "총수입금액")
        self._rejects("vehicle --year 2024 --lease-maintenance 71535633 --start 2024-08-28 --rent 10925961 --rent-type 리스", "리스료")
        self._rejects("vat-closure --closed 2025-06-30 --asset 기타:-1000000:2024-11-28", "0 이상")

    def test_no_traceback_for_missing_year_or_far_date(self):
        self._rejects("statement-penalty --year 2022 --amount 1000000", "규칙")
        self._rejects("penalty --year 2025 --deadline 9999-12-31 --unpaid 1000", "범위")

    def test_common_input_share_clamped_when_returns_exceed_sales(self):
        r = run("vat-general --year 2024 --exempt-sales 93072 --common-purchase 151699999 --returns 839999 --sales 0")
        cut = step(r, "공통매입세액 중 면세사업분")
        self.assertTrue(0 <= cut <= 13_790_909)

    def test_interim_below_500k_not_collected(self):
        # 소득세법 제86조4호: 중간예납세액 50만원 미만은 징수하지 않는다
        r = run("interim --year 2025 --base-tax 999999 --half-income 0")
        self.assertEqual(r.values["징수세액"], 0)
        self.assertNotIn("징수세액", run("interim --year 2025 --base-tax 1000000 --half-income 0").values)


if __name__ == "__main__":
    unittest.main()
