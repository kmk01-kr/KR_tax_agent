"""공개 전 QA 2회차(2026-12-04, 스킬대로 답하는 대화 시뮬레이션)에서 고친 것의 회귀 테스트."""

from __future__ import annotations

import datetime as dt
import io
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import deadlines  # noqa: E402


def run(*argv):
    return calc.checked(calc.build_parser().parse_args(list(argv)), calc.run)


def cli(tool, *argv):
    return subprocess.run([sys.executable, str(ROOT / "tools" / tool), *argv], capture_output=True, text=True, encoding="utf-8")


class Round2(unittest.TestCase):
    def test_amend_by_original_due_counts_withholding(self):
        # 처음: 3,000만 전액 3.3%. 고친 신고: 빠뜨린 500만도 3.3% 원천징수 — 과소신고 납부세액은 원천징수 증가분을 뺀 금액
        base = ["income", "--year", "2025", "--method", "장부", "--expenses", "10000000", "--filed", "2026-12-04"]
        orig = run("income", "--year", "2025", "--method", "장부", "--expenses", "10000000", "--revenue", "30000000", "--withheld", "30000000")
        r = run(*base, "--revenue", "35000000", "--withheld", "35000000", "--amend-original-due", str(orig.values["납부세액"]))
        under = lambda res: next(s.금액 for s in res.steps if s.항목 == "과소신고 납부세액")
        self.assertEqual(under(r), 600_000)       # 결정세액 +750,000 − 원천징수 +150,000
        w = run(*base, "--revenue", "35000000", "--withheld", "35000000", "--amend-original", str(orig.values["결정세액"]))
        self.assertEqual(under(w), 750_000)       # 결정세액 차이만 — 원천징수 증가를 못 봄
        self.assertTrue(any("--amend-original-due" in x for x in w.warnings))

    def test_explicit_zero_inputs(self):
        r = run("income", "--year", "2025", "--revenue", "0", "--method", "장부", "--salary", "40000000", "--salary-tax-paid", "0")
        self.assertFalse(any("--salary-tax-paid)을 넣지 않아" in x for x in r.warnings))
        h = run("health-insurance", "--year", "2025", "--business-income", "30000000", "--property-base", "0")
        self.assertFalse(any("재산이 있으면" in x for x in h.warnings))

    def test_installment_local_reason(self):
        r = run("installment", "--year", "2025", "--due", "8000000", "--local", "800000")
        self.assertIn("분납 불가", next(s.산식 for s in r.steps if s.항목 == "지방소득세 분납 가능 최대액"))

    def test_holidays_2027_2028(self):
        H = calc.rules(2027)["공휴일"]
        self.assertEqual(deadlines.extend(dt.date(2027, 2, 8), H, {})[0], dt.date(2027, 2, 10))    # 설 연휴·대체공휴일 2.9.
        self.assertEqual(deadlines.extend(dt.date(2028, 1, 25), H, {})[0], dt.date(2028, 1, 25))   # 2028 설 연휴는 1.26.~28.
        self.assertIsNone(deadlines.lunar_risk(dt.date(2027, 1, 25)))                               # 그 해 설 날짜를 알면 경고 안 함

    def test_calendar_freelancer_only(self):
        out = cli("deadlines.py", "--calendar", "2027", "--freelancer-pay").stdout
        self.assertIn("사업소득", out)
        self.assertNotIn("상용 근로소득", out)
        self.assertIn("예정고지", out)

    def test_industry_notes(self):
        self.assertIn("교육 용역 면세", cli("industry.py", "809007").stdout)
        self.assertIn("KSIC 562", cli("relief_industry.py", "552303", "--year", "2026").stdout)


if __name__ == "__main__":
    unittest.main()
