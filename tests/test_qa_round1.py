"""공개 전 QA 1회차(2026-12-04)에서 고친 것의 회귀 테스트 — 부가세·가산세·기한·종합소득세·기타 계산기."""

from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import deadlines  # noqa: E402


def run(*argv):
    return calc.checked(calc.build_parser().parse_args(list(argv)), calc.run)


def rows(r):
    return {s.항목: s.금액 for s in r.steps}


class Vat(unittest.TestCase):
    def test_2023_simplified_threshold_for_next_year(self):
        # 2023년 공급대가로 2024.7.1.~ 판단: 1억4백만원 (시행령 부칙 <제34270호> 제10조)
        r = run("vat-simple", "--year", "2023", "--sales", "소매음식=90000000")
        self.assertFalse(any("일반과세자가 됩니다" in w for w in r.warnings))
        self.assertTrue(any("104,000,000" in n for n in r.notes))

    def test_deemed_input_special_expired_2027(self):
        r = run("vat-general", "--year", "2027", "--sales", "50000000", "--farm-purchase", "10000000", "--farm-type", "음식점_개인")
        self.assertEqual(rows(r)["의제매입세액 (한도 전)"], 740_740)      # 8/108 (9/109 특례는 2026-12-31까지)

    def test_simplified_prepay_full_after_switch(self):
        r = run("vat-prepay", "--year", "2025", "--prev-tax", "3000000", "--simplified", "--prev-half")
        self.assertEqual(r.values["예정고지"], 3_000_000)                  # 제66조① 괄호: 전액
        self.assertIn("제66조①", rows_basis(r, "예정부과세액"))

    def test_bad_dates_and_kinds(self):
        for argv in (["vat-closure", "--closed", "2026-08-20", "--asset", "기타:20000000:2027-03-01"],
                     ["vat-closure", "--closed", "2026-08-20", "--asset", "비품:1000:2025-01-01"],
                     ["vat-conversion-stock", "--changed", "2026-07-01", "--asset", "기타:11000000:2026-09-01"],
                     ["vat-simple", "--year", "2025", "--sales", "소매음식=10000000", "--until-june", "--months", "3"]):
            with self.assertRaises(SystemExit, msg=argv):
                run(*argv)

    def test_ignored_inputs_warn(self):
        r = run("vat-general", "--year", "2025", "--sales", "10000000", "--filed", "2025-09-01", "--period", "1", "--common-ratio", "0.3")
        self.assertTrue(any("--common-ratio" in w for w in r.warnings))
        self.assertTrue(any("--filed·--paid" in w for w in r.warnings))


def rows_basis(r, item):
    return next(s.근거 for s in r.steps if s.항목 == item)


class PenaltiesAndDeadlines(unittest.TestCase):
    def test_statement_before_deadline_is_zero(self):
        r = run("statement-penalty", "--year", str(dt.date.today().year), "--amount", "20000000")
        self.assertEqual(r.values["가산세"], 0)

    def test_account_unregistered_counts_to_year_end(self):
        r = run("account-penalty", "--year", "2025", "--revenue", "365000000")
        self.assertIn("184일", next(s.산식 for s in r.steps if s.항목 == "미신고 가산세"))
        r = run("account-penalty", "--year", "2024", "--revenue", "366000000")   # 2024-06-30(일) → 07-01
        self.assertIn("2024-07-01", r.제목)

    def test_notice_dates_and_weekend_deadline(self):
        with self.assertRaises(SystemExit):
            run("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "3000000", "--notice-date", "2026-09-01", "--paid", "2027-03-01")
        r = run("penalty", "--year", "2025", "--deadline", "2026-05-31", "--unpaid", "3000000", "--filed", "2026-07-10", "--paid", "2026-07-10")
        self.assertTrue(any("2026-06-01" in w for w in r.warnings))

    def test_lunar_and_election_holidays(self):
        R23 = calc.rules(2023)
        d = {x["이름"]: x["기한"] for x in deadlines.deadlines(2023)}
        self.assertEqual(d["사업장현황신고 (면세사업자)"], dt.date(2024, 2, 13))   # 2.12. 설 대체공휴일
        H = calc.rules(2026)["공휴일"]
        self.assertEqual(deadlines.extend(dt.date(2026, 6, 3), H, {})[0], dt.date(2026, 6, 4))     # 지방선거일
        self.assertEqual(deadlines.extend(dt.date(2026, 9, 25), H, {})[0], dt.date(2026, 9, 28))   # 추석 → 주말 → 월요일 (토요일 겹침은 대체 없음)
        self.assertIsNotNone(R23)


class Income(unittest.TestCase):
    def test_sincere_cost_only_for_targets(self):
        r = run("income", "--year", "2025", "--revenue", "80000000", "--method", "장부", "--expenses", "30000000", "--code", "940909", "--sincere-cost", "2000000")
        self.assertNotIn("성실신고 확인비용 세액공제", rows(r))

    def test_person_counts(self):
        base = ["income", "--year", "2025", "--revenue", "50000000", "--method", "장부", "--expenses", "10000000"]
        for extra in (["--persons", "0"], ["--elderly", "2"], ["--children", "2"], ["--withheld", "60000000"], ["--small-enterprise", "--not-small"]):
            with self.assertRaises(SystemExit, msg=extra):
                run(*base, *extra)

    def test_pension_tip_when_credits_exceed_tax(self):
        r = run("income", "--year", "2025", "--revenue", "50000000", "--method", "장부", "--expenses", "35000000", "--pension-savings", "6000000")
        self.assertFalse(any("늘어납니다" in n for n in r.notes))

    def test_local_special_expiry_warning_2027(self):
        r = run("income", "--year", "2027", "--revenue", "50000000", "--method", "장부", "--expenses", "20000000")
        self.assertTrue(any("제167조의2①" in w for w in r.warnings))


class Misc(unittest.TestCase):
    def test_rent_deposit_clipped_to_year(self):
        r = run("rent-deposit", "--year", "2025", "--deposit", "500000000", "--from", "2024-07-01", "--to", "2025-06-30")
        self.assertIn("181일", next(s.산식 for s in r.steps if s.항목.startswith("소득세 총수입금액")))

    def test_input_checks(self):
        for argv in (["vehicle", "--year", "2025", "--cost", "50000000", "--start", "2025-03-01", "--end", "2025-02-01"],
                     ["vehicle", "--year", "2025", "--cost", "50000000", "--start", "2025-01-01", "--insured-days", "100"],
                     ["employment-credit", "--year", "2025", "--youth", "-1:0", "--others", "0:0"],
                     ["other-income", "--year", "2025", "--paid", "500000", "--actual-expense", "1", "--actual-expense", "2"]):
            with self.assertRaises(SystemExit, msg=argv):
                run(*argv)


if __name__ == "__main__":
    unittest.main()
