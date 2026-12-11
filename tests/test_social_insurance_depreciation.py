"""직원 4대보험(calc.py social-insurance)과 업종별 자산 감가상각(depreciation --asset 인테리어 --ksic/--code) 계산 테스트.

기대값은 규칙 값을 손으로 곱한 것 (원 미만 버림 — common.won). 요율 자체는 tests/test_rules_vs_law.py 가 법령 원문과 대조한다.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402


def run(*argv):
    return calc.run(calc.build_parser().parse_args(list(argv)))


class SocialInsurance(unittest.TestCase):
    def test_2026_december_employee(self):
        r = run("social-insurance", "--month", "2026-12", "--wage", "2500000", "--employees", "3", "--accident-rate", "0.0096")
        rows = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(rows["국민연금 — 근로자"], 118_750)            # 2,500,000 × 4.75% (부칙 제20903호 제4조①1호)
        self.assertEqual(rows["건강보험료 (전체)"], 179_750)           # × 7.19%
        self.assertEqual(rows["건강보험 — 근로자"], 89_875)
        self.assertEqual(rows["장기요양 — 근로자"], 11_809)            # 89,875 × 0.1314 (2026.11.부터 비율 반올림)
        self.assertEqual(rows["고용보험(실업급여) — 근로자"], 22_500)   # × 1.8% ÷ 2
        self.assertEqual(rows["고용보험 — 사업주"], 28_750)            # 22,500 + 2,500,000 × 0.25%
        self.assertEqual(rows["산재보험 — 사업주"], 24_000)
        self.assertEqual(r.values["근로자부담"], 118_750 + 89_875 + 11_809 + 22_500)
        self.assertEqual(r.values["사업주부담"], 118_750 + 89_875 + 11_809 + 28_750 + 24_000)

    def test_2025_rate_and_floor_to_thousand(self):
        r = run("social-insurance", "--month", "2025-06", "--wage", "3000500")
        rows = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(rows["국민연금 기준소득월액"], 3_000_000)      # 천원 미만 버림 (시행령 제5조①)
        self.assertEqual(rows["국민연금 — 근로자"], 135_000)           # 2025년 4.5%
        self.assertEqual(rows["건강보험료 (전체)"], 212_735)           # 3,000,500 × 7.09%
        self.assertIsNone(rows["산재보험 — 사업주"])
        self.assertTrue(any("상·하한 고시 원문이 없어" in w for w in r.warnings))
        self.assertTrue(any("산재보험료는 포함하지" in w for w in r.warnings))

    def test_pension_cap_size_band_and_exemptions(self):
        r = run("social-insurance", "--month", "2027-03", "--wage", "7000000", "--employees", "200", "--hired-after-65", "--no-pension")
        rows = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(rows["국민연금"], 0)
        self.assertEqual(rows["고용보험(실업급여) — 근로자"], 0)
        self.assertEqual(rows["고용보험 — 사업주"], 45_500)            # 7,000,000 × 0.65% (150~1천명)
        self.assertTrue(any("추정" in w for w in r.warnings))         # 2027년 건강보험료율 미정
        c = run("social-insurance", "--month", "2026-08", "--wage", "7000000")
        self.assertEqual({s.항목: s.금액 for s in c.steps}["국민연금 기준소득월액"], 6_590_000)   # 고시 제2026-31호 상한

    def test_retest_notes(self):   # 실사용 질문 재테스트에서 보강한 안내
        low = run("social-insurance", "--month", "2026-09", "--wage", "400000")
        self.assertTrue(any("60시간 미만" in n for n in low.notes))
        zero = run("social-insurance", "--month", "2026-09", "--wage", "0")
        self.assertTrue(any("0원으로 계산" in w for w in zero.warnings))
        small = run("social-insurance", "--month", "2026-12", "--wage", "3000000", "--employees", "5", "--priority-support")
        self.assertTrue(any("우선지원대상기업 여부와 관계없이" in n for n in small.notes))
        self.assertEqual({s.항목: s.금액 for s in small.steps}["고용보험 — 사업주"], 34_500)

    def test_no_rule_year(self):
        with self.assertRaises(SystemExit):
            run("social-insurance", "--month", "2024-05", "--wage", "2000000")


class IndustryDepreciation(unittest.TestCase):
    def test_interior_restaurant_by_business_code(self):
        r = run("depreciation", "--year", "2026", "--cost", "40000000", "--start", "2026-04-01", "--asset", "인테리어", "--code", "552101")
        self.assertEqual(r.values["상각범위액"], 9_390_000)            # 별표 6 구분 4(8년) 정률 0.313 × 9/12
        self.assertTrue(any("소득46011-21249" in n for n in r.notes))

    def test_education_straight_line(self):
        r = run("depreciation", "--year", "2025", "--cost", "30000000", "--start", "2025-03-01", "--asset", "인테리어", "--ksic", "85501", "--method", "정액법")
        self.assertEqual(r.values["상각범위액"], 6_250_000)            # 구분 1(4년) 0.25 × 10/12

    def test_retest_code_handling(self):   # 실사용 질문 재테스트에서 보강한 입력 처리
        with self.assertRaises(SystemExit):   # 49 아래에 구분이 다른 단서 업종(491·49401 등)이 있어 2자리로는 못 정함
            run("depreciation", "--year", "2026", "--cost", "10000000", "--start", "2026-01-01", "--asset", "기계장치", "--ksic", "49")
        r = run("depreciation", "--year", "2026", "--cost", "10000000", "--start", "2026-01-01", "--asset", "인테리어", "--ksic", "85501", "--code", "552101")
        self.assertTrue(any("연계 KSIC" in w for w in r.warnings))
        self.assertTrue(any("구분 1" in s.산식 for s in r.steps))   # --ksic 기준
        with self.assertRaises(SystemExit):   # 연계 불일치 경고는 범위 밖 내용연수를 허용하지 않는다
            run("depreciation", "--year", "2026", "--cost", "10000000", "--start", "2026-01-01", "--asset", "인테리어", "--ksic", "85501", "--code", "552101", "--life", "12")
        b = run("depreciation", "--year", "2026", "--cost", "2000000", "--start", "2026-02-01", "--asset", "비품", "--code", "552101")
        self.assertTrue(any("쓰지 않았습니다" in n for n in b.notes))

    def test_retest2_inputs(self):   # 재테스트 2회차: 2023 + --life, 연계 없는 업종코드, '기타' + 코드
        a = run("depreciation", "--year", "2023", "--cost", "10000000", "--start", "2023-01-01", "--asset", "인테리어", "--code", "552101", "--life", "8")
        self.assertTrue(any("2018년판" in w for w in a.warnings))
        b = run("depreciation", "--year", "2026", "--cost", "10000000", "--start", "2026-01-01", "--asset", "인테리어", "--code", "999999", "--ksic", "56111")
        self.assertTrue(any("연계표에 없어" in n for n in b.notes))
        c = run("depreciation", "--year", "2026", "--cost", "3000000", "--start", "2026-01-01", "--asset", "기타", "--life", "5", "--code", "552101")
        self.assertTrue(any("업종별자산" in n for n in c.notes))

    def test_exceptions_and_ranges(self):
        r = run("depreciation", "--year", "2025", "--cost", "10000000", "--start", "2025-01-01", "--asset", "기계장치", "--ksic", "49401")
        self.assertTrue(any("구분 4" in s.산식 for s in r.steps))      # 택배업은 49(구분 2)의 단서로 구분 4
        w = run("depreciation", "--year", "2025", "--cost", "10000000", "--start", "2025-01-01", "--asset", "기계장치", "--ksic", "26293")
        self.assertTrue(any("일부는 다른 구분" in x for x in w.warnings))
        with self.assertRaises(SystemExit):
            run("depreciation", "--year", "2025", "--cost", "10000000", "--start", "2025-01-01", "--asset", "인테리어", "--ksic", "56111", "--life", "12")
        with self.assertRaises(SystemExit):   # 2023년 귀속은 2018년판 별표 6 — 자동 조회하지 않음
            run("depreciation", "--year", "2023", "--cost", "10000000", "--start", "2023-01-01", "--asset", "인테리어", "--ksic", "56111")
        m = run("depreciation", "--year", "2023", "--cost", "10000000", "--start", "2023-01-01", "--asset", "인테리어", "--life", "8")
        self.assertGreater(m.values["상각범위액"], 0)


if __name__ == "__main__":
    unittest.main()
