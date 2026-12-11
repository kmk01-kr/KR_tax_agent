"""국세청 책자의 계산 예시로 계산 엔진을 검증한다.

출처: 국세청 「2026 세금절약 가이드 I」 (2026-05-14 게시, 2025년 귀속 기준)
      https://www.nts.go.kr/nts/na/ntt/selectNttInfo.do?mi=40298&bbsId=50696&nttSn=1351106
      (같은 게시판의 정오표 2026-05-26은 2권 대상이라 이 예시와 무관)

각 테스트의 기대값은 책자에 인쇄된 숫자 그대로다. 책자와 다르게 입력을 가정한 부분은 주석으로 밝힌다.
"""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

from taxcalc import income_tax as it  # noqa: E402
from taxcalc import vat  # noqa: E402

Y = 2025


def run(**kw):
    kw.setdefault("귀속연도", Y)
    return it.calculate(it.IncomeTaxInput(**kw))


class ConvenienceStore(unittest.TestCase):
    """p.153 「간편장부 및 기준경비율 추계 비교(사례)」 — 편의점(521992), 수입 1억, 전년도 수입 7천만(간편장부대상자)"""

    def test_bookkeeping_kim(self):
        # 김성실 씨: 장부 필요경비 86,500,000, 인적공제 1,500,000, 표준세액공제 70,000(엔진이 자동 적용)
        v = run(총수입금액=100_000_000, 방식="장부", 필요경비=86_500_000,
                직전연도수입금액=70_000_000).values
        self.assertEqual(v["세액공제"], 70_000)
        self.assertEqual(v["소득금액"], 13_500_000)
        self.assertEqual(v["과세표준"], 12_000_000)
        self.assertEqual(v["산출세액"], 720_000)          # 6%
        self.assertEqual(v["가산세"], 0)                  # 장부 기장 → 무기장가산세 없음
        self.assertEqual(v["납부세액"], 650_000)          # 납부할세액

    def test_standard_rate_lee(self):
        # 이납부 씨: 기준경비율 추계, 주요경비 60,000,000(상품 35 + 급료 15 + 임차료 10 백만)
        r = run(총수입금액=100_000_000, 방식="기준경비율", 업종코드="521992", 주요경비=60_000_000,
                직전연도수입금액=70_000_000, 단순경비율_업종그룹="가", 장부_업종그룹="가")  # 표준세액공제 7만 자동
        v = r.values
        steps = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(steps["기준소득금액"], 34_000_000)   # ① 1억 − 6천만 − 1억×6%
        self.assertEqual(steps["배율 한도"], 17_640_000)      # ② [1억 × (1 − 93.7%)] × 2.8
        self.assertEqual(v["소득금액"], 17_640_000)           # min(①, ②)
        self.assertEqual(v["과세표준"], 16_140_000)
        self.assertEqual(v["산출세액"], 1_161_000)            # 15%
        self.assertEqual(v["가산세"], 232_200)                # 1,161,000 × 20%
        self.assertEqual(v["납부세액"], 1_323_200)            # 1,161,000 − 70,000 + 232,200
        # 책자: 신고안내유형 = 기준경비율 (전년도 7천만 ≥ 소매업 단순경비율 기준 6천만)
        self.assertTrue(any("단순경비율 적용 대상: ❌" in n for n in r.notes))

    def test_rates_match_notice(self):
        # 책자가 쓴 경비율(단순 93.7%, 기준 6%)이 2025년 귀속 고시 CSV와 같아야 한다
        row = it.expense_rates(Y)["521992"]
        self.assertEqual((row["단순경비율_기본"], row["기준경비율"]), ("93.7", "6.0"))


class RealEstateRental(unittest.TestCase):
    """p.165~166 「부동산임대업을 영위하는 사업자도 기장에 의한 소득금액 계산방법이 유리하다」
    임대료 월 500만 + 관리비 월 100만, 보증금 5억, 필요경비 3천만(주요경비 1,500만), 처·자녀 2명(소득공제 600만), 기준경비율 19.9%

    간주임대료는 엔진 범위 밖이라 책자가 계산한 총수입금액을 입력으로 쓴다.
    책자는 이 사례에서 세액공제 없이 '소득세액'을 비교하므로 표준세액공제를 끄고 검증한다.
    책자 ② 산식의 누진공제 '5,760,000원'은 오기다 (15% 구간 누진공제는 1,260,000원).
    결과 7,323,750원은 1,260,000원으로 계산해야 나오며, 엔진도 같은 값을 내야 한다.
    """

    def test_bookkeeping(self):
        # ① 총수입 72,000,000(간주임대료 0), 필요경비 30,000,000
        v = run(총수입금액=72_000_000, 방식="장부", 필요경비=30_000_000,
                공제=it.Deductions(기본공제인원=4, 표준세액공제=False)).values
        self.assertEqual(v["소득금액"], 42_000_000)
        self.assertEqual(v["과세표준"], 36_000_000)
        self.assertEqual(v["산출세액"], 4_140_000)            # 36,000,000 × 15% − 1,260,000

    def test_estimate_with_penalty(self):
        # ② 총수입 87,500,000(간주임대료 15,500,000 포함), 주요경비 15,000,000, 기준경비율 19.9% → 점포(자기땅) 701201
        # 가정: 무기장가산세 대상(소규모사업자 아님)이면서 간편장부대상자 → 직전연도 수입 7,200만으로 둔다
        #       (부동산임대업 복식부기 기준 7,500만 미만, 소규모 기준 4,800만 이상)
        r = run(총수입금액=87_500_000, 방식="기준경비율", 업종코드="701201", 주요경비=15_000_000,
                공제=it.Deductions(기본공제인원=4, 표준세액공제=False),
                직전연도수입금액=72_000_000, 장부_업종그룹="다", 단순경비율_업종그룹="다")
        v = r.values
        self.assertEqual(v["소득금액"], 55_087_500)            # 87,500,000 − 15,000,000 − 87,500,000 × 19.9%
        self.assertEqual(v["과세표준"], 49_087_500)
        self.assertEqual(v["산출세액"], 6_103_125)             # 49,087,500 × 15% − 1,260,000
        self.assertEqual(v["납부세액"], 7_323_750)             # × 120% (무기장가산세 20%)
        self.assertEqual(v["가산세"], 7_323_750 - 6_103_125)

    def test_rate_matches_notice(self):
        row = it.expense_rates(Y)["701201"]
        self.assertEqual(row["기준경비율"], "19.9")


class VatGeneral(unittest.TestCase):
    """부가가치세 일반과세자 예시 (책자는 2023~2024년 사례지만 세율 10%·10/110·0.5%는 2025년 귀속과 같다)"""

    def test_p75_new_business_input_tax(self):
        # p.75~76 김공제(카페): 개업 전 실내장식 3,000만 + 비품 2,000만 = 5,000만(공급대가), 3개월 부가세 400만
        # 세금계산서를 받았다면 매입세액 4,545,455원 공제 → "50만 원 정도 환급"
        # 엔진은 원 미만 절사(4,545,454)라 책자의 반올림 값과 1원 차이
        v = vat.general(vat.GeneralVatInput(Y, 과세공급가액=40_000_000, 매입공급대가=50_000_000)).values
        self.assertAlmostEqual(v["매입세액"], 4_545_455, delta=1)
        self.assertAlmostEqual(v["차가감"], 4_000_000 - 4_545_455, delta=1)
        self.assertLess(v["차가감"], 0)  # 환급

    def test_p75_new_business_simplified(self):
        # 같은 사례: 간이과세자였다면 매입세금계산서 공제 5,000만 × 0.5% = 250,000원
        r = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 66_000_000}, 매입공급대가=50_000_000))
        steps = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(steps["매입세금계산서 등 공제"], 250_000)

    def test_p105_invoice_ratio(self):
        # p.105 이사돌(음식점, 일반과세자): 2024년 2기 총매입액 3,300만 원, 세금계산서 수취비율별 매입세액 공제액
        for ratio, want in ((100, 3_000_000), (50, 1_500_000), (0, 0)):
            v = vat.general(vat.GeneralVatInput(Y, 과세공급가액=100_000_000, 매입공급대가=33_000_000 * ratio // 100)).values
            self.assertEqual(v["매입세액"], want, f"수취비율 {ratio}%")

    def test_p116_bad_debt(self):
        # p.116 장보고: 외상 5,500만 원(부가세 포함) 대손 확정 → 대손세액 500만 원을 매출세액에서 공제
        v = vat.general(vat.GeneralVatInput(Y, 과세공급가액=100_000_000, 대손금액=55_000_000)).values
        self.assertEqual(v["대손세액"], 5_000_000)
        self.assertEqual(v["납부세액"], 10_000_000 - 5_000_000)

    def test_p115_deemed_input_tax(self):
        # p.115 유신용(음식점 개인): 6개월간 면세 농산물 3천만 원 구입 → 의제매입세액 2,222,222원 (= 3,000만 × 8/108)
        # 책자 예시는 과세표준 2억 이하 특례(9/109)를 적용하지 않았다 → 과세표준을 2억 초과로 두어 기본율로 검증
        r = vat.general(vat.GeneralVatInput(Y, 과세공급가액=250_000_000, 면세농산물매입액=30_000_000, 의제매입_업종="음식점_개인"))
        steps = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(steps["의제매입세액 (한도 전)"], 2_222_222)
        self.assertEqual(steps["의제매입세액 한도"], 11_111_111)  # 한도 2.5억 × 60% × 8/108 = 11,111,111 > 2,222,222 → 한도 이내 (표에는 항상 보여 준다)
        self.assertEqual(r.values["매입세액"], 2_222_222)

    def test_p115_deemed_input_tax_special_rate(self):
        # 같은 매입액이라도 과세표준 2억 이하 개인 음식점은 2026-12-31까지 9/109 (제42조① 표) → 2,477,064원
        r = vat.general(vat.GeneralVatInput(Y, 과세공급가액=150_000_000, 면세농산물매입액=30_000_000, 의제매입_업종="음식점_개인"))
        steps = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(steps["의제매입세액 (한도 전)"], 30_000_000 * 9 // 109)


class SimplifiedExemption(unittest.TestCase):
    """p.132 「간이과세자 납부의무 면제」 예시 — 해당 과세기간 공급대가 2,000만 원, 12개월 환산"""

    def check(self, months: int, annual: int, exempt: bool):
        r = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 20_000_000}, 과세기간_개월수=months))
        self.assertEqual(r.values["환산공급대가"], annual, f"{months}개월")
        self.assertEqual(any("납부의무 면제" in n for n in r.notes), exempt, f"{months}개월")
        # 면제가 아니면 2,000만 × 15% × 10% = 30만 원
        self.assertEqual(r.values["차가감"], 0 if exempt else 300_000)

    def test_start_sep_1(self):      # 9월 1일 사업개시: 6,000만 원 → 면제 ×
        self.check(4, 60_000_000, False)

    def test_suspended_6_months(self):  # 4.1.~9.30. 휴업: 4,000만 원 → 면제 ○
        self.check(6, 40_000_000, True)

    def test_closed_may_31(self):    # 5월 31일 폐업: 4,800만 원 → 면제 × (4,800만 원 '미만'이 아님)
        self.check(5, 48_000_000, False)

    def test_type_change_jul_1(self):  # 7월 1일 간이→일반 전환: 4,000만 원 → 면제 ○
        self.check(6, 40_000_000, True)


if __name__ == "__main__":
    unittest.main()
