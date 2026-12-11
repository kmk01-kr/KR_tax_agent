"""소득공제·세액공제 계산 테스트. 기대값은 법 조문(규칙 파일과 원문 대조 완료)으로 손계산한 값."""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

from taxcalc import income_tax as it  # noqa: E402
from taxcalc.deductions import Deductions  # noqa: E402

Y = 2025


def run(income: int, **ded):
    """장부 방식, 사업소득금액 = income 이 되도록 수입·경비를 둔다."""
    return it.calculate(it.IncomeTaxInput(Y, income + 10_000_000, "장부", 필요경비=10_000_000, 공제=Deductions(**ded)))


def steps(r):
    return {s.항목: s.금액 for s in r.steps}


class YellowUmbrella(unittest.TestCase):
    """조특법 제86조의3①: 사업소득금액 4천만 이하 600만 / 6천만 이하 500만 / 1억 이하 400만 / 초과 200만"""

    def test_tiers(self):
        for income, cap in ((30_000_000, 6_000_000), (40_000_000, 6_000_000), (40_000_001, 5_000_000),
                            (60_000_000, 5_000_000), (80_000_000, 4_000_000), (100_000_000, 4_000_000),
                            (120_000_000, 2_000_000)):
            with self.subTest(income=income):
                self.assertEqual(steps(run(income, 노란우산납부액=8_000_000))["노란우산공제"], cap)

    def test_paid_below_cap(self):
        self.assertEqual(steps(run(30_000_000, 노란우산납부액=3_000_000))["노란우산공제"], 3_000_000)


class PersonalDeductions(unittest.TestCase):
    def test_elderly_and_disabled(self):
        r = run(50_000_000, 기본공제인원=3, 경로우대인원=1, 장애인인원=1)
        self.assertEqual(r.values["소득공제"], 4_500_000 + 1_000_000 + 2_000_000)

    def test_woman_income_limit(self):
        self.assertEqual(steps(run(29_000_000, 부녀자=True))["추가공제: 부녀자"], 500_000)
        r = run(31_000_000, 부녀자=True)
        self.assertNotIn("추가공제: 부녀자", steps(r))
        self.assertTrue(any("부녀자공제를 적용하지" in w for w in r.warnings))

    def test_single_parent_over_woman(self):
        s = steps(run(20_000_000, 기본공제인원=2, 부녀자=True, 한부모=True))
        self.assertEqual(s["추가공제: 한부모"], 1_000_000)
        self.assertNotIn("추가공제: 부녀자", s)

    def test_personal_cap(self):
        # 소득 300만, 기본공제 3명(450만) → 인적공제는 종합소득금액 한도 (제51조④)
        r = run(3_000_000, 기본공제인원=3)
        self.assertEqual((r.values["소득공제"], r.values["과세표준"]), (3_000_000, 0))

    def test_pension_insurance(self):
        self.assertEqual(run(50_000_000, 연금보험료=4_000_000).values["과세표준"], 50_000_000 - 1_500_000 - 4_000_000)


class TaxCredits(unittest.TestCase):
    def test_children(self):
        for n, want in ((1, 250_000), (2, 550_000), (3, 950_000), (4, 1_350_000)):
            with self.subTest(n=n):
                self.assertEqual(steps(run(80_000_000, 자녀수_8세이상=n))["자녀세액공제"], want)

    def test_birth(self):
        s = steps(run(80_000_000, 출산입양=[2]))
        self.assertEqual(s["자녀세액공제: 출산·입양(둘째)"], 500_000)

    def test_pension_account(self):
        # 연금저축 700만 → 600만 한도, + IRP 300만 = 900만. 종합소득 4,500만 이하 15%, 초과 12%
        self.assertEqual(steps(run(40_000_000, 연금저축납입액=7_000_000, 퇴직연금납입액=3_000_000))["연금계좌세액공제"], 1_350_000)
        self.assertEqual(steps(run(45_000_000, 연금저축납입액=6_000_000))["연금계좌세액공제"], 900_000)
        self.assertEqual(steps(run(45_000_001, 연금저축납입액=6_000_000))["연금계좌세액공제"], 720_000)
        # 연금저축 400만 + IRP 800만 = 1,200만 → 합산 한도 900만
        self.assertEqual(steps(run(50_000_000, 연금저축납입액=4_000_000, 퇴직연금납입액=8_000_000))["연금계좌세액공제"], 1_080_000)

    def test_standard_credit(self):
        self.assertEqual(steps(run(30_000_000))["표준세액공제"], 70_000)
        self.assertEqual(steps(run(30_000_000, 성실사업자=True))["표준세액공제"], 120_000)
        self.assertNotIn("표준세액공제", steps(run(30_000_000, 표준세액공제=False)))

    def test_credit_cap_article61(self):
        # 소득 2,000만 → 과표 1,850만 → 산출 840,000 + 450만 × 15% = 1,515,000
        # 자녀 3명 95만 + 연금계좌 135만 + 표준 7만 = 237만 > 산출 → 산출세액까지만 (제61조②)
        r = run(20_000_000, 자녀수_8세이상=3, 연금저축납입액=6_000_000, 퇴직연금납입액=3_000_000)
        self.assertEqual(r.values["산출세액"], 1_515_000)
        self.assertEqual(r.values["세액공제"], 1_515_000)
        self.assertEqual(r.values["결정세액"], 0)
        self.assertTrue(any("제61조②" in n for n in r.notes))

    def test_bookkeeping_credit_cap(self):
        # 소득 1억 → 과표 9,850만 → 산출 15,360,000 + 1,050만 × 35% = 19,035,000. 20% = 3,807,000 → 한도 100만
        r = run(100_000_000, 기장세액공제=True)
        self.assertEqual(r.values["산출세액"], 19_035_000)
        self.assertEqual(steps(r)["기장세액공제"], 1_000_000)
        self.assertEqual(r.values["세액공제"], 1_000_000 + 70_000)

    def test_bookkeeping_credit_small(self):
        # 소득 2,000만 → 산출 1,515,000 × 20% = 303,000 (한도 이하)
        self.assertEqual(steps(run(20_000_000, 기장세액공제=True))["기장세액공제"], 303_000)

    def test_bookkeeping_credit_not_for_estimate(self):
        r = it.calculate(it.IncomeTaxInput(Y, 50_000_000, "단순경비율", 업종코드="940926", 공제=Deductions(기장세액공제=True)))
        self.assertNotIn("기장세액공제", steps(r))
        self.assertTrue(any("기장세액공제" in w for w in r.warnings))

    def test_marriage(self):
        self.assertEqual(steps(run(50_000_000, 혼인신고=True))["혼인세액공제"], 500_000)

    def test_efiling(self):
        r = run(50_000_000, 전자신고=True)
        # 2025년 귀속 확정신고(2026.5.)는 2026.2.27 개정 시행령에 따라 1만원 (종전 2만원)
        self.assertEqual(steps(r)["전자신고세액공제"], 10_000)
        self.assertEqual(r.values["납부세액"], r.values["결정세액"] - 10_000)
        # 납부세액이 없으면(원천징수로 환급) 공제도 0 — 음수가 되지 않는다
        r = it.calculate(it.IncomeTaxInput(Y, 30_000_000, "단순경비율", 업종코드="940926", 원천징수대상수입=30_000_000,
                                           공제=Deductions(전자신고=True)))
        self.assertEqual(steps(r)["전자신고세액공제"], 0)


class DiligentFiling(unittest.TestCase):
    """성실신고확인대상(시행령 제133조①)과 성실사업자 요건(시행령 제118조의8①)"""

    def calc(self, code, rev, method="장부", **ded):
        kw = dict(필요경비=rev // 2) if method == "장부" else {}
        return it.calculate(it.IncomeTaxInput(Y, rev, method, 업종코드=code, 공제=Deductions(**ded), **kw))

    def flagged(self, r):
        return any("성실신고확인대상입니다" in w for w in r.warnings)

    def test_group_thresholds(self):
        self.assertTrue(self.flagged(self.calc("521992", 1_500_000_000)))   # 편의점 가그룹 15억
        self.assertFalse(self.flagged(self.calc("521992", 1_499_999_999)))
        self.assertTrue(self.flagged(self.calc("552101", 750_000_000)))     # 한식 나그룹 7.5억
        self.assertFalse(self.flagged(self.calc("552101", 749_999_999)))
        self.assertTrue(self.flagged(self.calc("701201", 500_000_000)))     # 점포임대 다그룹 5억

    def test_business_service_proviso(self):
        # 손해사정인(749904)·관세사(749906)는 나그룹이지만 별표 3의3 사업서비스업이라 5억 기준
        self.assertTrue(self.flagged(self.calc("749904", 600_000_000)))
        self.assertTrue(self.flagged(self.calc("749906", 500_000_000)))
        self.assertFalse(self.flagged(self.calc("552101", 600_000_000)))    # 같은 금액, 일반 나그룹은 대상 아님

    def test_diligent_requires_bookkeeping(self):
        r = self.calc("940926", 50_000_000, "단순경비율", 성실사업자=True)
        self.assertEqual(steps(r)["표준세액공제"], 70_000)
        self.assertTrue(any("성실사업자 요건" in w for w in r.warnings))
        r = self.calc("940926", 50_000_000, 성실사업자=True)  # 장부 신고
        self.assertEqual(steps(r)["표준세액공제"], 120_000)


if __name__ == "__main__":
    unittest.main()
