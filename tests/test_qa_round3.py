"""공개 전 QA 3회차(2026-12-04, 대화 시뮬레이션 + 1·2회차 코드 리뷰)에서 고친 것의 회귀 테스트."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import report  # noqa: E402


def run(*argv):
    return calc.checked(calc.build_parser().parse_args(list(argv)), calc.run)


def cli(tool, *argv):
    return subprocess.run([sys.executable, str(ROOT / "tools" / tool), *argv], capture_output=True, text=True, encoding="utf-8")


def rows(r):
    return {s.항목: s.금액 for s in r.steps}


class ReviewFixes(unittest.TestCase):
    def test_business_income_with_withheld(self):
        r = run("income", "--year", "2025", "--business-income", "20000000", "--withheld", "50000000")
        self.assertEqual(r.values["납부세액"], -55_000)

    def test_sincere_credit_kept_in_business_income_mode(self):
        r = run("income", "--year", "2025", "--business-income", "300000000", "--code", "940909", "--sincere-cost", "2000000")
        self.assertEqual(rows(r)["성실신고 확인비용 세액공제"], 1_200_000)
        self.assertTrue(any("판정하지 못한 채" in w for w in r.warnings))

    def test_given_deadline_on_holiday_is_rolled(self):
        r = run("income", "--year", "2025", "--method", "단순경비율", "--code", "940909", "--revenue", "50000000",
                "--late-filing", "--deadline", "2026-05-31", "--filed", "2026-06-01")
        self.assertTrue(any("--late-filing 을 빼고" in w for w in r.warnings))


class Round3(unittest.TestCase):
    def test_940_group_softening(self):
        r = run("duty", "--year", "2025", "--prev-revenue", "100000000", "--revenue", "100000000", "--code", "940909")
        self.assertTrue(any("다만 940" in w for w in r.warnings))
        r = run("duty", "--year", "2025", "--prev-revenue", "200000000", "--revenue", "100000000", "--code", "940909")
        self.assertFalse(any("다만 940" in w for w in r.warnings))
        self.assertNotIn("62010 프로그래밍 — 로 보면 다목", (ROOT / "reference" / "rules" / "2026.json").read_text(encoding="utf-8"))

    def test_no_business_notes_without_revenue(self):
        r = run("income", "--year", "2025", "--revenue", "0", "--method", "장부", "--salary", "40000000")
        self.assertFalse(any("성실신고확인대상 기준" in n or "기장세액공제" in n for n in r.notes))

    def test_simplified_invoice_duty_note(self):
        r = run("vat-simple", "--year", "2025", "--sales", "소매음식=60000000")
        self.assertTrue(any("세금계산서를 발급" in n for n in r.notes))
        r = run("vat-simple", "--year", "2025", "--sales", "소매음식=40000000")
        self.assertFalse(any("세금계산서를 발급" in n for n in r.notes))

    def test_social_insurance_short_hours_and_count(self):
        r = run("social-insurance", "--month", "2026-09", "--wage", "600000", "--no-health", "--count", "3")
        self.assertEqual(rows(r)["건강보험·장기요양"], 0)
        self.assertEqual(r.values["근로자부담_합계"], r.values["근로자부담"] * 3)

    def test_yellow_umbrella_boundary(self):
        r = run("income", "--year", "2025", "--revenue", "90000000", "--method", "장부", "--expenses", "30000000", "--yellow-umbrella", "5000000")
        self.assertTrue(any("노란우산 한도 경계" in w for w in r.warnings))

    def test_vat_title_period(self):
        r = run("vat-general", "--year", "2025", "--sales", "10000000", "--period", "1")
        self.assertIn("제1기", r.제목)

    def test_citation_multiple_items(self):
        got = list(report.citations("부가가치세법 제29조⑤1호·2호"))
        self.assertEqual([c[3] for c in got], ["1", "2"])

    def test_vat_refund_claim_deadline(self):
        out = cli("deadlines.py", "--refund-claim", "2026", "--vat-period", "1").stdout
        self.assertIn("2026-07-27", out)
        self.assertIn("2031-07-28", out)

    def test_report_notice_rows_not_late(self):
        out = cli("report.py", "income", "--year", "2025", "--revenue", "50000000", "--method", "장부", "--expenses", "20000000").stdout
        self.assertNotIn("2025-12-01", next((x for x in out.splitlines() if "이미 지난 기한" in x), ""))
        self.assertIn("`--prev-revenue`", out)



class Round4Review(unittest.TestCase):
    def test_json_late_filing(self):
        out = cli("calc.py", "--json", "income", "--year", "2024", "--revenue", "30000000", "--method", "장부", "--expenses", "10000000",
                  "--late-filing", "--filed", "2025-07-10", "--paid", "2025-07-10")
        self.assertEqual(out.returncode, 0, out.stderr[-300:])

    def test_business_income_diligent_not_judged(self):
        r = run("income", "--year", "2025", "--business-income", "100000000", "--code", "940909", "--prev-revenue", "200000000")
        self.assertFalse(any("성실신고확인대상 아님" in n for n in r.notes))

    def test_flag_before_particle_ticked(self):
        out = cli("report.py", "--no-log", "installment", "--year", "2025", "--due", "15000000").stdout
        self.assertIn("`--local`", out)

    def test_vat_period_needs_refund_claim(self):
        self.assertNotEqual(cli("deadlines.py", "2025", "--vat-period", "1").returncode, 0)


class Round4Simulation(unittest.TestCase):
    def test_credits_warned_for_estimated_business_only(self):
        r = run("income", "--year", "2025", "--method", "단순경비율", "--code", "940909", "--revenue", "30000000", "--credits", "300000")
        self.assertTrue(any("추계 신고로는" in w for w in r.warnings))

    def test_duty_940_simple_rate_depends_on_group(self):
        r = run("duty", "--year", "2026", "--prev-revenue", "28000000", "--revenue", "42000000", "--code", "940306")
        self.assertIsNone(r.values["단순경비율_적용대상"])

    def test_notice_penalty_without_deadline(self):
        r = run("penalty", "--year", "2026", "--type", "고지미납", "--unpaid", "1500000", "--notice-date", "2026-10-10",
                "--notice-due", "2026-10-26", "--paid", "2026-12-04")
        self.assertEqual(rows(r)["가산세 합계"], 55_050)
        self.assertFalse(any("일 단위" in s.항목 for s in r.steps))
        with self.assertRaises(SystemExit):
            run("penalty", "--year", "2026", "--unpaid", "1500000")

    def test_law_rule_shows_nested_rates(self):
        self.assertIn("비율_2026년이후창업", cli("law.py", "rule", "창업중소기업감면", "--year", "2027").stdout)

    def test_purchase_on_simplified_wording(self):
        out = cli("deadlines.py", "--start", "2027-01-15", "--purchase-on", "2026-12-10").stdout
        self.assertIn("세액공제(0.5%)", out)
        self.assertIn("제5조② 단서", out)


class Round5(unittest.TestCase):
    def test_salary_gap_estimate(self):
        r = run("income", "--year", "2026", "--salary", "50000000", "--salary-tax-paid", "1800000", "--revenue", "24000000",
                "--method", "단순경비율", "--rates-year", "2025", "--code", "525101", "--prev-revenue", "12000000")
        self.assertEqual(rows(r)["참고: 연말정산 공제 반영 추정 납부(환급)세액"], 504_000)

    def test_housing_rent_code_warns(self):
        r = run("income", "--year", "2025", "--revenue", "9600000", "--method", "단순경비율", "--code", "701102", "--prev-revenue", "9600000")
        self.assertTrue(any("주택임대 업종코드" in w for w in r.warnings))

    def test_notice_due_on_weekend_rolled(self):
        r = run("penalty", "--year", "2026", "--type", "고지미납", "--unpaid", "2000000", "--notice-date", "2026-10-10",
                "--notice-due", "2026-10-31", "--paid", "2026-11-02")
        self.assertEqual(rows(r)["가산세 합계"], 0)

    def test_duty_single_verdict(self):
        r = run("duty", "--year", "2026", "--prev-revenue", "28000000", "--revenue", "42000000", "--code", "940306")
        self.assertFalse(any("✅ 해당" in n for n in r.notes))

    def test_conversion_deadline_rolled(self):
        r = run("vat-conversion-stock", "--changed", "2027-07-01", "--stock", "20000000")
        self.assertTrue(any("2027-07-26" in n for n in r.notes))

    def test_translation_and_closure_notes(self):
        self.assertIn("학술·문예", cli("industry.py", "749902").stdout)
        self.assertIn("직원이 있었으면", cli("deadlines.py", "--closed", "2026-11-20").stdout)


class HousingRent(unittest.TestCase):
    def test_separate_tax(self):
        r = run("housing-rent", "--year", "2026", "--revenue", "9600000", "--other-income", "10000000")
        self.assertEqual(r.values["분리과세_세액"], 392_000)        # (960만 − 50% − 200만) × 14% (제64조의2②)
        r = run("housing-rent", "--year", "2026", "--revenue", "9600000", "--other-income", "30000000")
        self.assertEqual(r.values["분리과세_세액"], 672_000)        # 다른 종합소득금액 2천만 초과 → 추가공제 없음
        r = run("housing-rent", "--year", "2025", "--revenue", "12000000", "--registered", "--other-income", "0")
        self.assertEqual(r.values["분리과세_세액"], 112_000)        # (1,200만 − 60% − 400만) × 14%

    def test_over_limit_and_comparison(self):
        r = run("housing-rent", "--year", "2026", "--revenue", "25000000", "--other-income", "0", "--base", "20000000", "--comprehensive-income", "10000000")
        self.assertTrue(any("분리과세를 선택할 수 없고" in w for w in r.warnings))
        self.assertIn("종합과세_추가세액", r.values)


class Round6Review(unittest.TestCase):
    def test_salary_gap_ignores_other_income(self):
        r = run("income", "--year", "2025", "--method", "장부", "--revenue", "30000000", "--expenses", "10000000",
                "--salary", "50000000", "--salary-tax-paid", "3300000", "--other-income", "30000000")
        self.assertNotIn("참고: 연말정산 공제 반영 추정 납부(환급)세액", rows(r))

    def test_housing_mixed_registered_and_unused_deduction(self):
        r = run("housing-rent", "--year", "2026", "--revenue", "10000000", "--registered-revenue", "6000000", "--other-income", "0",
                "--base", "-1500000", "--comprehensive-income", "5000000")
        self.assertEqual(r.values["분리과세_세액"], 168_000)      # (1,000만 − 560만 − 320만) × 14% (시행령 제122조의2⑦2·3호)
        self.assertEqual(r.values["종합과세_추가세액"], 210_000)  # (500만 − 남는 공제 150만) × 6%
        over = run("housing-rent", "--year", "2026", "--revenue", "25000000", "--other-income", "0")
        self.assertIsNone(over.values["분리과세_세액"])

    def test_conversion_not_july(self):
        r = run("vat-conversion-stock", "--changed", "2026-04-01", "--stock", "10000000")
        self.assertTrue(any("제5조⑤" in n for n in r.notes))


class Round6Simulation(unittest.TestCase):
    def test_accumulated_depreciation(self):
        r = run("depreciation", "--year", "2026", "--cost", "2000000", "--start", "2025-03-01", "--asset", "비품", "--accumulated", "0")
        self.assertEqual(rows(r)["2026년 상각범위액 ← 이번 귀속연도"], 902_000)   # 2,000,000 × 0.451 (첫해 미계상)
        with self.assertRaises(SystemExit):
            run("depreciation", "--year", "2026", "--cost", "2000000", "--start", "2025-03-01", "--accumulated", "3000000")

    def test_electric_appliance_warning(self):
        r = run("depreciation", "--year", "2026", "--cost", "2500000", "--start", "2026-03-01", "--asset", "전기기구")
        self.assertTrue(any("정의가 없습니다" in w for w in r.warnings))

    def test_simplified_statement_counts_as_filing(self):
        self.assertIn("제164조⑦", cli("deadlines.py", "--paid-on", "2026-11-25").stdout)

    def test_unknown_code_suggestions(self):
        self.assertIn("앞 4자리가 같은 코드", cli("industry.py", "940999").stdout)

    def test_card_credit_needs_prev_supply(self):
        r = run("vat-general", "--year", "2026", "--sales", "50000000", "--card-sales", "11000000")
        self.assertTrue(any("--prev-supply" in w for w in r.warnings))
        r = run("vat-simple", "--year", "2026", "--sales", "소매음식=30000000", "--card-sales", "11000000")
        self.assertFalse(any("--prev-supply" in w for w in r.warnings))

    def test_report_header_rates_only_for_income(self):
        out = cli("report.py", "--no-log", "vehicle", "--year", "2026", "--cost", "50000000", "--start", "2026-01-01").stdout
        self.assertNotIn("경비율 고시로 다시", out)


class Round7(unittest.TestCase):
    def test_passed_deadlines_marked(self):
        import datetime as dt
        if dt.date.today() > dt.date(2026, 11, 25):
            self.assertIn("(지남)", cli("deadlines.py", "--closed", "2026-10-15").stdout)
            self.assertIn("(지남)", cli("deadlines.py", "--paid-on", "2026-10-05").stdout)

    def test_bookkeeping_credit_on_late_return_flagged(self):
        r = run("income", "--year", "2025", "--revenue", "80000000", "--method", "장부", "--expenses", "30000000", "--code", "940909",
                "--prev-revenue", "70000000", "--late-filing", "--filed", "2026-08-20", "--paid", "2026-09-30", "--double-entry-credit")
        self.assertTrue(any("기한 후 신고(국세기본법 제45조의3)에도" in w for w in r.warnings))
        self.assertFalse(any("납부일을 모르면" in n for n in r.notes))

    def test_salary_gap_ignores_isa_transfer(self):
        base = ["income", "--year", "2025", "--salary", "50000000", "--salary-tax-paid", "1000000", "--revenue", "20000000",
                "--code", "940909", "--method", "단순경비율"]
        a, b = run(*base), run(*base, "--isa-transfer", "30000000")
        why = lambda r: next(x.산식 for x in r.steps if x.항목.startswith("참고: 연말정산"))
        self.assertIn("빠진 공제 추정 2,387,500", why(a))
        self.assertIn("빠진 공제 추정 2,387,500", why(b))      # ISA 전환 연금계좌 공제는 근로소득만 계산에서 뺀다

    def test_housing_over_limit_and_flag_conflict(self):
        r = run("housing-rent", "--year", "2025", "--revenue", "25000000", "--other-income", "10000000")
        self.assertIsNone(rows(r)["지방소득세 (분리과세분)"])
        with self.assertRaises(SystemExit):
            run("housing-rent", "--year", "2025", "--revenue", "15000000", "--registered", "--registered-revenue", "1000000")

    def test_excerpt_fences_balanced(self):
        s = "x" * 1100 + "\n```\n" + "y" * 92 + "\n```tail" + "z" * 500 + "\n```\nB2" + "w" * 2000
        self.assertEqual(report.excerpt(s).count("```") % 2, 0)


if __name__ == "__main__":
    unittest.main()
