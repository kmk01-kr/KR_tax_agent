"""건강보험 피부양자 요건 판정 (tools/taxcalc/dependent.py)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from taxcalc.dependent import CHECK, NO, OK, SKIP, DependentInput, calculate, relations  # noqa: E402


def run(**kw):
    r = calculate(DependentInput(소득귀속연도=2025, **kw))
    return r, r.values


class Dependent(unittest.TestCase):
    def test_registered_business_any_income_fails(self):
        r, v = run(사업자등록=True, 사업소득금액=1, 재산세과세표준=0)
        self.assertEqual((v["소득요건_사업소득"], v["판정"]), (NO, NO))
        self.assertTrue(any("health-insurance" in n for n in r.notes))

    def test_unregistered_freelancer_5m_exception(self):
        _, v = run(사업소득금액=5_000_000, 재산세과세표준=0)
        self.assertEqual((v["소득요건_사업소득"], v["판정"]), (OK, OK))
        _, v = run(사업소득금액=5_000_001, 재산세과세표준=0)
        self.assertEqual((v["소득요건_사업소득"], v["판정"]), (NO, NO))
        # 주택임대소득이 있으면 등록이 없어도 예외 없음
        _, v = run(사업소득금액=1_000_000, 주택임대소득=True, 재산세과세표준=0)
        self.assertEqual(v["소득요건_사업소득"], NO)
        # 장애인·국가유공자 등은 사업자등록이 있어도 500만원까지
        _, v = run(사업자등록=True, 사업소득금액=5_000_000, 장애인_유공자=True, 재산세과세표준=0)
        self.assertEqual(v["소득요건_사업소득"], OK)

    def test_registered_with_zero_income_is_not_decided(self):
        r, v = run(사업자등록=True, 사업소득금액=0, 재산세과세표준=0)
        self.assertEqual((v["소득요건_사업소득"], v["판정"]), (CHECK, CHECK))
        self.assertTrue(any("법령에 없습니다" in w for w in r.warnings))
        _, v = run(사업자등록=True, 사업소득금액=-3_000_000, 재산세과세표준=0)
        self.assertEqual(v["소득요건_사업소득"], CHECK)

    def test_total_income_threshold(self):
        _, v = run(연금소득=20_000_000, 재산세과세표준=0)
        self.assertEqual((v["소득합계"], v["소득요건_합계"]), (20_000_000, OK))
        _, v = run(연금소득=20_000_001, 재산세과세표준=0)        # 연금은 평가 없이 전액
        self.assertEqual(v["소득요건_합계"], NO)
        _, v = run(연금소득=15_000_000, 금융소득=10_000_000, 재산세과세표준=0)   # 금융 1천만 이하 미합산
        self.assertEqual((v["소득합계"], v["소득요건_합계"]), (15_000_000, OK))
        _, v = run(연금소득=15_000_000, 금융소득=10_000_001, 재산세과세표준=0)
        self.assertEqual(v["소득요건_합계"], NO)

    def test_property_requirement(self):
        _, v = run(재산세과세표준=540_000_000, 연금소득=15_000_000)
        self.assertEqual(v["재산요건"], OK)
        _, v = run(재산세과세표준=540_000_001, 연금소득=10_000_000)   # 5.4억 초과 9억 이하 + 소득 1천만 이하
        self.assertEqual(v["재산요건"], OK)
        _, v = run(재산세과세표준=540_000_001, 연금소득=10_000_001)
        self.assertEqual((v["재산요건"], v["판정"]), (NO, NO))
        _, v = run(재산세과세표준=900_000_001)
        self.assertEqual(v["재산요건"], NO)
        _, v = run(관계="형제자매", 재산세과세표준=180_000_000)
        self.assertEqual(v["재산요건"], OK)
        _, v = run(관계="형제자매", 재산세과세표준=180_000_001)
        self.assertEqual(v["재산요건"], NO)
        _, v = run()                                                # 재산 미입력 → 미판정 → 종합은 확인 필요
        self.assertEqual((v["재산요건"], v["판정"]), (SKIP, CHECK))

    def test_support_requirement_is_shown_not_decided(self):
        _, v = run(관계="배우자", 동거=False, 재산세과세표준=0)
        self.assertEqual(v["부양요건"], OK)
        _, v = run(관계="부모", 동거=True, 재산세과세표준=0)
        self.assertEqual(v["부양요건"], OK)
        r, v = run(관계="부모", 동거=False, 재산세과세표준=0)
        self.assertEqual((v["부양요건"], v["판정"]), (CHECK, CHECK))
        self.assertTrue(any("형제자매가 없거나" in s.산식 for s in r.steps))
        _, v = run(관계="자녀의배우자", 동거=False, 재산세과세표준=0)
        self.assertEqual((v["부양요건"], v["판정"]), (NO, NO))
        r, _ = run(관계="형제자매", 재산세과세표준=0)
        self.assertTrue(any("30세 미만" in n for n in r.notes))
        self.assertEqual(len(relations(2026)), 10)
        with self.assertRaises(SystemExit):
            run(관계="사촌")

    def test_married_warning(self):
        r, _ = run(관계="부모", 기혼=True, 재산세과세표준=0)
        self.assertTrue(any("부부 모두" in w for w in r.warnings))
        r, _ = run(관계="배우자", 기혼=True, 재산세과세표준=0)
        self.assertFalse(any("부부 모두" in w for w in r.warnings))


if __name__ == "__main__":
    unittest.main()
