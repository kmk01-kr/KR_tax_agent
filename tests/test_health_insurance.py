"""건강보험료 소득분 추정 (tools/taxcalc/health_insurance.py) — 손으로 계산한 값과 대조."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from taxcalc.health_insurance import HealthInsuranceInput, calculate, rule_for  # noqa: E402


def run(**kw):
    r = calculate(HealthInsuranceInput(**kw))
    return r, r.values


class HealthInsurance(unittest.TestCase):
    def test_regional_business_income(self):
        # 2024년 귀속 사업소득금액 3,000만 → 2025.11~12 (7.09%), 2026.1~10 (7.19%)
        r, v = run(소득귀속연도=2024, 사업소득금액=30_000_000)
        self.assertEqual(v["평가소득"], 30_000_000)
        self.assertEqual(v["월건강보험료_1"], 177_250)          # 2,500,000 × 7.09%
        self.assertEqual(v["월장기요양_1"], 22_955)             # 177,250 × 0.9182/7.09 = 22,955
        self.assertEqual(v["월건강보험료_2"], 179_750)          # 2,500,000 × 7.19%
        self.assertEqual(v["월장기요양_2"], 23_620)             # 179,750 × 0.9448/7.19 = 23,620
        self.assertEqual(v["연보험료"], (177_250 + 22_955) * 2 + (179_750 + 23_620) * 10)
        self.assertIn("2025년 11월 ~ 2026년 10월", r.제목)
        self.assertFalse(any("추정했습니다" in w for w in r.warnings))
        self.assertTrue(any("재산 보험료" in w for w in r.warnings))

    def test_future_rate_is_marked_estimate(self):
        # 부과연도 규칙이 아직 없으면 가장 가까운 이전 연도 값으로 계산하고 추정으로 표시한다
        self.assertEqual(rule_for(2026)[1], False)
        H, est = rule_for(2099)
        self.assertTrue(est)
        r, v = run(소득귀속연도=2097, 사업소득금액=30_000_000)
        self.assertEqual(v["월건강보험료_1"], v["월건강보험료_2"])
        self.assertEqual(v["월건강보험료_1"], int(2_500_000 * H["보험료율"] + 1e-9))
        self.assertTrue(any("2099년 부과분" in w and "추정" in w for w in r.warnings))
        self.assertTrue(any("요율 미정" in s.항목 for s in r.steps))

    def test_regional_floor(self):
        # 연 336만(월 28만) 이하 → 하한액. 조금 넘으면 정률
        _, v = run(소득귀속연도=2024, 사업소득금액=3_360_000)
        self.assertEqual((v["월건강보험료_1"], v["월건강보험료_2"]), (19_780, 20_160))
        self.assertEqual(v["월장기요양_1"], 2_561)             # 19,780 × 0.9182/7.09 = 2,561.6…
        _, v = run(소득귀속연도=2024, 사업소득금액=3_360_012)
        self.assertEqual(v["월건강보험료_1"], 19_852)           # 280,001 × 7.09% = 19,852.07

    def test_regional_cap(self):
        _, v = run(소득귀속연도=2024, 사업소득금액=1_200_000_000)   # 월 1억 × 7.09% = 709만 > 상한
        self.assertEqual((v["월건강보험료_1"], v["월건강보험료_2"]), (4_504_170, 4_591_740))

    def test_financial_income_threshold_and_half_assessment(self):
        _, v = run(소득귀속연도=2024, 사업소득금액=10_000_000, 금융소득=10_000_000)
        self.assertEqual(v["평가소득"], 10_000_000)             # 1천만 이하 → 합산 안 함
        _, v = run(소득귀속연도=2024, 사업소득금액=10_000_000, 금융소득=10_000_001)
        self.assertEqual(v["평가소득"], 20_000_001)             # 넘으면 전액
        _, v = run(소득귀속연도=2024, 사업소득금액=10_000_000, 근로소득=6_000_000, 연금소득=4_000_000)
        self.assertEqual(v["평가소득"], 15_000_000)             # 근로·연금 50%

    def test_employee_side_income(self):
        # 직장가입자: 보수 외 소득 2천만 이하면 0
        r, v = run(소득귀속연도=2024, 가입자="직장", 사업소득금액=20_000_000)
        self.assertEqual(v["연보험료"], 0)
        # 3,500만 → (3,500만 − 2,000만) ÷ 12 = 125만 × 7.09% = 88,625
        r, v = run(소득귀속연도=2024, 가입자="직장", 사업소득금액=35_000_000)
        self.assertEqual(v["평가소득"], 15_000_000)
        self.assertEqual(v["월건강보험료_1"], 88_625)
        self.assertEqual(v["월건강보험료_2"], 89_875)           # 125만 × 7.19%
        self.assertTrue(any("본인이 전액 부담" in n for n in r.notes))
        self.assertFalse(any("재산 보험료" in w for w in r.warnings))
        # 사업 3,500만 + 연금 500만: 초과 2,000만을 비율로 나눠 연금분만 50% → 2,000만 × (3,500 + 250)/4,000 = 1,875만
        _, v = run(소득귀속연도=2024, 가입자="직장", 사업소득금액=35_000_000, 연금소득=5_000_000)
        self.assertEqual(v["평가소득"], 18_750_000)

    def test_loss_warns(self):
        r, v = run(소득귀속연도=2024, 사업소득금액=-5_000_000)
        self.assertEqual(v["월건강보험료_1"], 19_780)
        self.assertTrue(any("결손" in w and "확인 필요" in w for w in r.warnings))


if __name__ == "__main__":
    unittest.main()
