"""계산 엔진 테스트. 기대값은 법 조문 표기(누적세액)나 손으로 검산한 값."""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

from taxcalc import income_tax as it  # noqa: E402
from taxcalc import vat  # noqa: E402
from taxcalc.common import progressive, rules  # noqa: E402

Y = 2025


def income(**kw):
    kw.setdefault("귀속연도", Y)
    return it.calculate(it.IncomeTaxInput(**kw)).values


class Brackets(unittest.TestCase):
    def test_boundaries_match_law_text(self):
        # 소득세법 제55조①: 구간 상한에서의 세액 = 다음 구간의 누적세액
        t = rules(Y)["종합소득세율"]["구간"]
        for base, want in [(14_000_000, 840_000), (50_000_000, 6_240_000), (88_000_000, 15_360_000),
                           (150_000_000, 37_060_000), (300_000_000, 94_060_000), (500_000_000, 174_060_000),
                           (1_000_000_000, 384_060_000)]:
            self.assertEqual(progressive(base, t)[0], want, base)

    def test_progressive_deduction_form(self):
        # 누진공제 방식과 결과가 같아야 한다: 6,000만 × 24% − 576만 = 864만
        self.assertEqual(progressive(60_000_000, rules(Y)["종합소득세율"]["구간"])[0], 8_640_000)

    def test_zero_and_small(self):
        t = rules(Y)["종합소득세율"]["구간"]
        self.assertEqual(progressive(0, t)[0], 0)
        self.assertEqual(progressive(1_000_000, t)[0], 60_000)

    def test_local_is_tenth(self):
        R = rules(Y)
        for base in (5_000_000, 30_000_000, 120_000_000, 700_000_000, 2_000_000_000):
            self.assertEqual(progressive(base, R["개인지방소득세율"]["구간"])[0] * 10,
                             progressive(base, R["종합소득세율"]["구간"])[0], base)


class IncomeTax(unittest.TestCase):
    def test_freelancer_simple_rate_with_excess(self):
        # 소프트웨어프리랜서(940926) 5,000만, 3.3% 원천징수
        v = income(총수입금액=50_000_000, 방식="단순경비율", 업종코드="940926", 원천징수대상수입=50_000_000)
        self.assertEqual(v["필요경비"], 40_000_000 * 644 // 1000 + 10_000_000 * 502 // 1000)  # 30,780,000
        self.assertEqual(v["소득금액"], 19_220_000)
        self.assertEqual(v["과세표준"], 17_720_000)
        self.assertEqual(v["산출세액"], 840_000 + 3_720_000 * 15 // 100)  # 1,398,000
        self.assertEqual(v["세액공제"], 70_000)                           # 표준세액공제 자동
        self.assertEqual(v["납부세액"], 1_398_000 - 70_000 - 1_500_000)
        self.assertEqual(v["지방소득세_납부추정"], 132_800 - 150_000)

    def test_excess_rate_not_applied_under_40m(self):
        v = income(총수입금액=30_000_000, 방식="단순경비율", 업종코드="940926")
        self.assertEqual(v["필요경비"], 30_000_000 * 644 // 1000)

    def test_excess_rate_only_for_940(self):
        # 722000 응용소프트웨어 개발(사업자)은 초과율 없음
        v = income(총수입금액=50_000_000, 방식="단순경비율", 업종코드="722000")
        self.assertEqual(v["필요경비"], 50_000_000 * 752 // 1000)

    def test_bookkeeping(self):
        v = income(총수입금액=80_000_000, 방식="장부", 필요경비=30_000_000, 기본공제인원=3)  # 표준세액공제 7만 자동
        self.assertEqual(v["과세표준"], 50_000_000 - 4_500_000)
        self.assertEqual(v["산출세액"], 840_000 + (45_500_000 - 14_000_000) * 15 // 100)
        self.assertEqual(v["결정세액"], v["산출세액"] - 70_000)

    def test_standard_rate_simplified_book(self):
        # 기준경비율 20.9%, 주요경비 1,000만 → 기준소득금액 6,119만 (배율 한도 1억959만보다 작음)
        v = income(총수입금액=90_000_000, 방식="기준경비율", 업종코드="940926", 주요경비=10_000_000)
        self.assertEqual(v["소득금액"], 90_000_000 - 10_000_000 - 18_810_000)

    def test_standard_rate_multiplier_cap(self):
        # 단순경비율이 높고 기준경비율이 낮은 업종 + 주요경비 없음 → 배율 한도가 적용돼야 한다
        row = it.expense_rates(Y)["011001"]  # 채소작물재배: 단순 93.5%, 기준 9.7%
        self.assertEqual((row["단순경비율_기본"], row["기준경비율"]), ("93.5", "9.7"))
        rev = 100_000_000
        std = rev - rev * 97 // 1000                  # 90,300,000
        cap = int((rev - rev * 935 // 1000) * 2.8)    # 6,500,000 × 2.8 = 18,200,000
        v = income(총수입금액=rev, 방식="기준경비율", 업종코드="011001", 주요경비=0)
        self.assertLess(cap, std)
        self.assertEqual(v["소득금액"], cap)

    def test_multiplier_cap_double_entry(self):
        v = income(총수입금액=100_000_000, 방식="기준경비율", 업종코드="011001", 장부유형="복식부기")
        self.assertEqual(v["소득금액"], int(6_500_000 * 3.4))

    def test_double_entry_halves_standard_rate(self):
        v = income(총수입금액=90_000_000, 방식="기준경비율", 업종코드="940926", 주요경비=10_000_000, 장부유형="복식부기")
        self.assertEqual(v["소득금액"], 90_000_000 - 10_000_000 - int(90_000_000 * 0.1045))

    def test_loss_floors_at_zero(self):
        v = income(총수입금액=10_000_000, 방식="장부", 필요경비=20_000_000)
        self.assertEqual((v["소득금액"], v["산출세액"]), (0, 0))

    def test_unknown_code_rejected(self):
        with self.assertRaises(SystemExit):
            income(총수입금액=10_000_000, 방식="단순경비율", 업종코드="999999")

    def test_bookkeeping_penalty_exclusions(self):
        base = dict(총수입금액=100_000_000, 방식="기준경비율", 업종코드="521992", 주요경비=60_000_000)
        self.assertEqual(income(**base, 직전연도수입금액=70_000_000)["가산세"], 1_161_000 // 5)
        self.assertEqual(income(**base, 직전연도수입금액=48_000_000)["가산세"], 1_161_000 // 5)  # 4,800만 '미달'이 아님
        self.assertEqual(income(**base, 직전연도수입금액=47_999_999)["가산세"], 0)  # 소규모사업자
        self.assertEqual(income(**base, 신규사업자=True)["가산세"], 0)
        r = it.calculate(it.IncomeTaxInput(Y, **base))
        self.assertEqual(r.values["가산세"], 0)
        self.assertTrue(any("무기장가산세" in w for w in r.warnings))  # 판정 불가 경고
        self.assertEqual(income(총수입금액=100_000_000, 방식="장부", 필요경비=50_000_000,
                                직전연도수입금액=70_000_000)["가산세"], 0)

    def test_double_entry_estimate_warns(self):
        r = it.calculate(it.IncomeTaxInput(Y, 90_000_000, "기준경비율", 업종코드="940926", 장부유형="복식부기",
                                           직전연도수입금액=90_000_000))
        self.assertTrue(any("신고하지 않은 것으로 봅니다" in w for w in r.warnings))

    def test_eligibility_warning(self):
        r = it.calculate(it.IncomeTaxInput(Y, 50_000_000, "단순경비율", 업종코드="940926", 직전연도수입금액=40_000_000))
        self.assertTrue(any("해당 안 됨" in w for w in r.warnings))  # 인적용역 3,600만 기준 초과


class Vat(unittest.TestCase):
    def test_general(self):
        v = vat.general(vat.GeneralVatInput(Y, 100_000_000, 공제매입세액=4_000_000, 예정고지세액=2_000_000)).values
        self.assertEqual((v["납부세액"], v["차가감"]), (6_000_000, 4_000_000))

    def test_general_refund(self):
        v = vat.general(vat.GeneralVatInput(Y, 10_000_000, 공제매입세액=3_000_000)).values
        self.assertEqual(v["차가감"], -2_000_000)

    def test_deemed_input_cap(self):
        # 음식점 개인, 과세표준 1억(≤1억 → 75%), 특례 9/109: 한도 = 1억 × 75% × 9/109 = 6,192,660
        v = vat.general(vat.GeneralVatInput(Y, 과세공급가액=100_000_000, 면세농산물매입액=90_000_000, 의제매입_업종="음식점_개인"))
        steps = {s.항목: s.금액 for s in v.steps}
        self.assertEqual(steps["의제매입세액 (한도 전)"], 90_000_000 * 9 // 109)   # 7,431,192
        self.assertEqual(steps["의제매입세액 한도"], 100_000_000 * 75 * 9 // 10900)  # 6,192,660
        self.assertEqual(v.values["매입세액"], 6_192_660)

    def test_deemed_input_other_business(self):
        # 제조 중소기업 개인 4/104, 과세표준 3억(>2억 → 기타 55%)
        v = vat.general(vat.GeneralVatInput(Y, 과세공급가액=300_000_000, 면세농산물매입액=10_400_000, 의제매입_업종="제조_중소기업_개인"))
        self.assertEqual(v.values["매입세액"], 400_000)

    def test_deemed_input_unknown_key(self):
        with self.assertRaises(SystemExit):
            vat.general(vat.GeneralVatInput(Y, 과세공급가액=1, 면세농산물매입액=1, 의제매입_업종="없는키"))

    def test_bad_debt_and_purchase_combined(self):
        v = vat.general(vat.GeneralVatInput(Y, 과세공급가액=100_000_000, 매입공급대가=22_000_000,
                                            공제매입세액=1_000_000, 대손금액=11_000_000)).values
        self.assertEqual(v["대손세액"], 1_000_000)
        self.assertEqual(v["매입세액"], 3_000_000)
        self.assertEqual(v["납부세액"], 10_000_000 - 1_000_000 - 3_000_000)

    def test_simplified(self):
        # 음식점 6,000만: 6,000만 × 15% × 10% = 90만, 매입 2,000만 × 0.5% = 10만
        v = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 60_000_000}, 매입공급대가=20_000_000)).values
        self.assertEqual((v["납부세액"], v["차가감"]), (900_000, 800_000))

    def test_simplified_mixed_business(self):
        v = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 30_000_000, "금융전문부동산": 30_000_000})).values
        self.assertEqual(v["납부세액"], 450_000 + 1_200_000)

    def test_simplified_credit_capped(self):
        v = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 50_000_000}, 매입공급대가=200_000_000)).values
        self.assertEqual(v["차가감"], 0)  # 공제 100만 > 납부세액 75만 → 초과분 없음 (제63조⑥)

    def test_simplified_exemption(self):
        v = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 47_000_000})).values
        self.assertEqual(v["차가감"], 0)  # 4,800만 미만 납부의무 면제

    def test_simplified_exemption_annualized(self):
        # 6개월 영업 3,000만 → 12개월 환산 6,000만 → 면제 아님
        v = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 30_000_000}, 과세기간_개월수=6)).values
        self.assertEqual(v["차가감"], 450_000)


if __name__ == "__main__":
    unittest.main()
