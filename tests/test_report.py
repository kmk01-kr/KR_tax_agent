"""tools/report.py — 계산 + 근거 조문(시행판) + 기한 + 주의가 한 문서에 들어가는지."""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import report  # noqa: E402


def doc(*argv):
    return report.build(calc.build_parser().parse_args(list(argv)))


class Report(unittest.TestCase):
    def test_income_report(self):
        d = doc("income", "--year", "2025", "--revenue", "60000000", "--method", "장부", "--expenses", "20000000",
                "--withheld", "60000000", "--children", "1", "--e-filing")
        self.assertIn("2025년 귀속 규칙 **확정**", d)
        self.assertIn("## 1. 계산", d)
        self.assertIn("| ④ 산출세액 |", d)
        self.assertIn("## 2. 근거 조문", d)
        self.assertIn("### 소득세법 제55조(세율)①  <sub>2025-10-01 시행판", d)
        self.assertIn("### 소득세법 제59조의2(자녀세액공제)", d)
        self.assertIn("2026-05-22 시행판", d)            # 전자신고세액공제 — 신고일 기준 판
        self.assertIn("2026-06-01(월)", d)               # 종합소득세 기한
        self.assertIn("## 4. 확인 필요 · 주의", d)

    def test_provisional_year(self):
        d = doc("income", "--year", "2026", "--revenue", "60000000", "--method", "장부", "--expenses", "20000000")
        self.assertIn("규칙 **잠정**", d)
        self.assertIn("2026-07-01 시행판", d)

    def test_other_and_penalty(self):
        d = doc("other-income", "--year", "2025", "--paid", "3000000", "--base", "40000000")
        self.assertIn("소득세법 시행령 제87조", d)
        self.assertIn("분리과세", d)
        d = doc("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "1000000", "--filed", "2026-06-20", "--paid", "2026-06-20")
        self.assertIn("### 국세기본법 제48조", d)
        self.assertIn("### 국세기본법 제47조의4", d)

    def test_health_insurance_report(self):
        d = doc("health-insurance", "--year", "2024", "--business-income", "30000000")
        self.assertIn("2025년 11월 ~ 2026년 10월 부과분", d)
        self.assertIn("조문은 2025년 부과분 규칙의 시행판", d)
        self.assertIn("### 국민건강보험법 시행령 제44조(보험료율 및 재산보험료부과점수당 금액)①  <sub>2025-12-23 시행판", d)
        self.assertIn("### 국민건강보험법 시행규칙 제44조(소득 산정방법 및 평가기준)①", d)
        self.assertIn("### 노인장기요양보험법 시행령 제4조(장기요양보험료율)", d)
        self.assertIn("국민건강보험공단", d)
        self.assertNotIn("## 3. 신고·납부 기한", d)      # 세금 신고기한이 없는 계산
        self.assertNotIn("세무사 자문을 대체", d)

    def test_dependent_report(self):
        d = doc("dependent-check", "--year", "2025", "--registered", "--business-income", "3000000")
        self.assertIn("요건 불충족 (추정)", d)
        self.assertIn("### 국민건강보험법 제5조(적용 대상 등)②", d)
        self.assertIn("### 국민건강보험법 시행규칙 제2조(피부양자 자격의 인정기준 등)①", d)
        self.assertIn("피부양자 자격의 취득·상실은 국민건강보험공단이 확인한다", d)

    def test_citation_parser(self):
        self.assertEqual(list(report.citations("소득세법 제55조①, 시행령 제143조④2호; 조특법 제7조")),
                         [("소득세법", "55조", "①", ""), ("소득세법 시행령", "143조", "④", "2"), ("조세특례제한법", "7조", "", "")])


if __name__ == "__main__":
    unittest.main()
