"""내 프로필(tools/profile.py)과 계산 표 위의 한 줄 결론(Result.headline)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402


class Profile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "profile.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, *argv):
        env = {**os.environ, "TAX_AGENT_PROFILE": str(self.file), "PYTHONIOENCODING": "utf-8"}
        return subprocess.run([sys.executable, str(ROOT / "tools" / "profile.py"), *argv], capture_output=True, text=True, encoding="utf-8", env=env)

    def test_set_show_unset_clear(self):
        self.assertIn("저장된 프로필이 없습니다", self.run_tool().stdout)
        out = self.run_tool("set", "업종코드=940909", "과세유형=간이", "개업일=2026-03-02").stdout
        self.assertIn("| 업종코드 | 940909 |", out)
        self.assertIn("컴퓨터프로그래머", out)          # 고시 업종명을 함께 보여 확인하게 한다
        self.assertIn("귀속연도·거래일·수입·경비는 저장하지 않는다", out)
        self.assertNotIn("과세유형", self.run_tool("unset", "과세유형").stdout.split("|---|")[1])
        self.assertIn("모두 지웠습니다", self.run_tool("clear").stdout)
        self.assertFalse(self.file.exists())

    def test_rejects_sensitive_and_unknown(self):
        for argv, msg in [(["set", "메모=123-45-67890"], "사업자등록번호"),
                          (["set", "메모=900101-1234567"], "주민등록번호"),
                          (["set", "메모=계좌 110123456789"], "긴 숫자"),
                          (["set", "주민번호=1"], "저장하지 않습니다"),
                          (["set", "업종코드=999999"], "고시에 없는 코드"),
                          (["set", "과세유형=일반과세"], "중 하나"),
                          (["set", "개업일=2026-3"], "YYYY-MM-DD"),
                          (["set", "출생연도=1995-03-01"], "네 자리 연도")]:
            r = self.run_tool(*argv)
            self.assertNotEqual(r.returncode, 0, argv)
            self.assertIn(msg, r.stderr, argv)
        self.assertFalse(self.file.exists())

    def test_bad_item_saves_nothing(self):
        r = self.run_tool("set", "과세유형=간이", "업종코드=12")
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.file.exists())

    def test_old_yearly_value_is_flagged(self):
        self.file.write_text('{"과세유형": {"값": "간이", "저장일": "2020-05-01"}, "개업일": {"값": "2020-03-02", "저장일": "2020-05-01"}}', encoding="utf-8")
        out = self.run_tool().stdout
        self.assertIn("2020년에 저장", [x for x in out.splitlines() if x.startswith("| 과세유형")][0])
        self.assertNotIn("⚠️", [x for x in out.splitlines() if x.startswith("| 개업일")][0])

    def test_profile_is_git_ignored(self):
        r = subprocess.run(["git", "check-ignore", "data/profile.json"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)


class Headline(unittest.TestCase):
    def result(self, *argv):
        return calc.run(calc.build_parser().parse_args(list(argv)))

    def test_income_due_and_refund(self):
        r = self.result("income", "--year", "2025", "--revenue", "50000000", "--method", "장부", "--expenses", "20000000")
        self.assertIn(f"**납부세액: {r.values['납부세액']:,}원**", r.headline())
        self.assertIn(f"지방소득세 포함 납부 추정: {r.values['합계']:,}원", r.headline())
        self.assertEqual(r.markdown().splitlines()[2], f"> 한 줄 결론 — {r.headline()}")
        r = self.result("income", "--year", "2025", "--revenue", "30000000", "--method", "장부", "--expenses", "20000000", "--withheld", "30000000")
        self.assertLess(r.values["납부세액"], 0)
        self.assertIn(f"**환급세액: {-r.values['납부세액']:,}원**", r.headline())

    def test_vat_uses_final_due_not_gross(self):
        r = self.result("vat-general", "--year", "2025", "--sales", "100000000", "--purchase-tax", "4000000", "--prepaid", "1000000")
        self.assertNotEqual(r.values["차가감"], r.values["납부세액"])
        self.assertIn(f"{r.values['차가감']:,}원", r.headline())

    def test_judgement_only_has_no_headline(self):
        r = self.result("duty", "--year", "2025", "--code", "940909", "--prev-revenue", "30000000")
        self.assertIsNone(r.headline())
        self.assertTrue(r.markdown().splitlines()[2].startswith("| 단계"))

    def test_provisional_and_warning_count(self):
        r = self.result("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "3000000", "--filed", "2026-07-10", "--paid", "2026-07-10")
        self.assertIn(f"확인할 사항 {len(set(r.warnings))}건", r.headline())

    def test_other_calculators_have_headline(self):
        cases = [
            (("rent-deposit", "--year", "2025", "--deposit", "100000000", "--from", "2025-01-01", "--to", "2025-12-31"), ["소득세_간주임대료", "부가세"]),
            (("other-income", "--year", "2025", "--paid", "500000", "--paid", "1200000", "--base", "40000000"), ["원천징수", "종합과세_추가세액"]),
            (("social-insurance", "--month", "2026-12", "--wage", "2500000", "--employees", "3", "--accident-rate", "0.0096"), ["사업주부담", "근로자부담"]),
            (("health-insurance", "--year", "2025", "--business-income", "30000000"), ["연보험료"]),
            (("installment", "--year", "2025", "--due", "15000000"), ["분납액", "최소납부"]),
            (("entertainment", "--year", "2025", "--revenue", "100000000", "--spent", "20000000"), ["인정액", "한도초과"]),
            (("depreciation", "--year", "2025", "--cost", "2500000", "--start", "2025-03-10", "--asset", "노트북"), ["상각범위액"]),
        ]
        for argv, keys in cases:
            r = self.result(*argv)
            head = r.headline()
            self.assertIsNotNone(head, argv)
            for k in keys:
                self.assertIn(f"{abs(r.values[k]):,}원", head, (argv, k))   # 표의 값 그대로
            self.assertEqual(r.main_key(), keys[0], argv)

    def test_other_income_headline_does_not_pick_a_side(self):
        r = self.result("other-income", "--year", "2025", "--paid", "500000", "--paid", "1200000", "--base", "40000000")
        self.assertNotIn("유리", r.headline())
        self.assertNotIn(f"{abs(r.values['유불리']):,}원", r.headline())
        self.assertIn("추정", self.result("health-insurance", "--year", "2025", "--business-income", "30000000").headline())


if __name__ == "__main__":
    unittest.main()
