"""세액감면·최저한세·가산세·간주임대료·기타소득 계산 테스트. 기대값은 법 조문(규칙 파일과 원문 대조 완료)으로 손계산한 값."""

import datetime as dt
import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

from taxcalc import deemed_rent, income_tax as it, other_income, penalties, vat  # noqa: E402
from taxcalc.common import rules  # noqa: E402
from taxcalc.deductions import Dependent, Deductions  # noqa: E402
from taxcalc.reliefs import Relief, small_enterprise  # noqa: E402

Y = 2025
R = rules(Y)


def steps(r):
    return {s.항목: s.금액 for s in r.steps}


def income(rev, exp, relief, **ded):
    return it.calculate(it.IncomeTaxInput(Y, rev, "장부", 필요경비=exp, 공제=Deductions(**ded), 감면=relief))


class SmallEnterprise(unittest.TestCase):
    def test_table_lookup(self):
        self.assertEqual(small_enterprise(R, "J62", 4_000_000_000)[0], True)      # 정보통신업 50억 이하
        self.assertEqual(small_enterprise(R, "J62", 5_000_000_001)[0], False)
        self.assertEqual(small_enterprise(R, "C19", 14_000_000_000)[0], True)    # 석유정제 140억
        self.assertEqual(small_enterprise(R, "C13", 8_000_000_000)[0], True)     # 섬유 80억
        self.assertEqual(small_enterprise(R, "E36", 10_000_000_000)[0], True)    # 수도업 100억 (E 40억에서 제외)
        self.assertEqual(small_enterprise(R, "E38", 4_000_000_001)[0], False)    # 폐기물 40억
        self.assertEqual(small_enterprise(R, "S94", 100)[0], None)               # 협회 및 단체 제외 → 판정 불가
        self.assertEqual(small_enterprise(R, "I56", 1_500_000_000)[0], True)     # 음식점 15억


class SmeRelief(unittest.TestCase):
    """소득 5,000만(과표 4,850만) → 산출세액 840,000 + 3,450만 × 15% = 6,015,000"""

    def test_small_outside_metro_30pct(self):
        r = income(60_000_000, 10_000_000, Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=False))
        s = steps(r)
        self.assertEqual(r.values["산출세액"], 6_015_000)
        self.assertEqual(s["세액감면: 중소기업 특별세액감면"], 1_804_500)          # 30%
        # 최저한세: 기준 산출세액 6,015,000 × 35% = 2,105,250 ≤ 감면 후 4,210,500 → 전액
        self.assertNotIn("최저한세 조정 (감면 축소)", s)
        self.assertEqual(r.values["결정세액"], 6_015_000 - 1_804_500 - 70_000)   # 표준세액공제 7만

    def test_metro_20pct_and_customs_half(self):
        r = income(60_000_000, 10_000_000, Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=True, 통관대리업=True))
        self.assertEqual(steps(r)["세액감면: 중소기업 특별세액감면"], 601_500)    # 20% × 50%

    def test_wholesale_10pct_with_110(self):
        r = income(60_000_000, 10_000_000, Relief("중소기업특별", 감면업종=True, 소기업=True, 도매업등=True, 십년이상_성실사업자=True))
        self.assertEqual(steps(r)["세액감면: 중소기업 특별세액감면"], 661_650)    # 10% × 1.1

    def test_medium_metro_no_rate(self):
        r = income(60_000_000, 10_000_000, Relief("중소기업특별", 감면업종=True, 소기업=False, 수도권=True))
        self.assertNotIn("세액감면: 중소기업 특별세액감면", steps(r))
        self.assertEqual(r.values["세액감면"], 0)

    def test_cap_with_employee_decrease(self):
        # 소득 4억 → 과표 3.985억 → 산출 94,060,000 + 9,850만 × 40% = 133,460,000. 30% = 40,038,000 > 한도 1억 − 15명 × 500만 = 2,500만
        r = income(500_000_000, 100_000_000, Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=False, 상시근로자감소=15))
        self.assertEqual(r.values["산출세액"], 133_460_000)
        self.assertEqual(steps(r)["세액감면: 중소기업 특별세액감면"], 25_000_000)

    def test_minimum_tax_cuts_relief(self):
        # 노란우산 200만 공제 → 과표 3.965억 산출 132,660,000. 감면 30% = 39,798,000 → 감면 후 92,862,000
        # 최저한세 기준 산출세액(노란우산 전) 133,460,000 → 1,050만 + 103,460,000 × 45% = 57,057,000 → 감면 전액 허용
        r = income(500_000_000, 100_000_000, Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=False), 노란우산납부액=2_000_000)
        self.assertEqual(r.values["산출세액"], 132_660_000)
        self.assertNotIn("최저한세 조정 (감면 축소)", steps(r))
        # 인위적으로 큰 감면: 창업 50% + 최저한세 — 소득 1억(과표 9,850만 → 산출 19,035,000). 50% = 9,517,500 → 감면 후 9,517,500
        # 최저한세 19,035,000 × 35% = 6,662,250 ≤ 9,517,500 → 전액
        r = income(110_000_000, 10_000_000, Relief("창업", 감면업종=True, 창업연도=2024, 최초소득연도=2024, 창업지역="수도권외"))
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], 9_517_500)
        self.assertNotIn("최저한세 조정 (감면 축소)", steps(r))

    def test_minimum_tax_binding(self):
        # 소득 1억(과표 9,850만 → 산출 19,035,000), 110% 가산 30% 감면 = 33% → 6,281,550. 최저한세 6,662,250 ≤ 감면 후 12,753,450
        r = income(110_000_000, 10_000_000, Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=False, 십년이상_성실사업자=True))
        self.assertEqual(steps(r)["세액감면: 중소기업 특별세액감면"], 6_281_550)
        self.assertNotIn("최저한세 조정 (감면 축소)", steps(r))
        # 110% 가산은 종합소득금액 1억원 이하일 때만 (제7조②2호): 소득 2억이면 30% 그대로 = 55,490,000 × 30%
        r = income(210_000_000, 10_000_000, Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=False, 십년이상_성실사업자=True))
        self.assertEqual(steps(r)["세액감면: 중소기업 특별세액감면"], 16_647_000)
        self.assertTrue(any("제7조②2호" in w for w in r.warnings))


class StartupRelief(unittest.TestCase):
    def test_youth_outside_100pct_no_minimum_tax(self):
        r = income(60_000_000, 10_000_000, Relief("창업", 감면업종=True, 창업연도=2023, 최초소득연도=2023, 청년=True, 창업지역="수도권외"))
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], 6_015_000)
        self.assertEqual(r.values["결정세액"], 0)
        self.assertTrue(any("최저한세를 적용하지 않습니다" in n for n in r.notes))

    def test_small_startup_special(self):
        # 청년 아님, 과밀억제권역 외, 수입 6,000만 ≤ 8,000만 → 제6조⑥ 100%
        r = income(60_000_000, 10_000_000, Relief("창업", 감면업종=True, 창업연도=2025, 최초소득연도=2025, 창업지역="수도권외"))
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], 6_015_000)
        # 수입 9,000만 → 일반 50%
        r = income(90_000_000, 40_000_000, Relief("창업", 감면업종=True, 창업연도=2025, 최초소득연도=2025, 창업지역="수도권외"))
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], 6_015_000 // 2)

    def test_startup_cap_500m(self):
        # 제6조⑬: 과세표준 15억 → 산출세액 3억8,406만 + 5억 × 45% = 609,060,000. 청년·수도권외 100% 감면
        big = dict(창업지역="수도권외", 청년=True, 감면업종=True)
        r = income(1_601_500_000, 100_000_000, Relief("창업", 창업연도=2025, 최초소득연도=2025, **big))
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], 500_000_000)      # 2025.1.1 이후 창업 → 5억 한도
        self.assertTrue(any("제6조⑬" in n for n in r.notes))
        r = income(1_601_500_000, 100_000_000, Relief("창업", 창업연도=2024, 최초소득연도=2024, **big))
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], 609_060_000)      # 2024년 창업 → 한도 없음 (부칙 제2조)

    def test_pre2026_general_in_congested_area_none(self):
        # 2025년 이전 창업, 청년 아님, 수도권과밀억제권역 → 감면 없음 (제6조①1호가목에 없음)
        r = income(110_000_000, 10_000_000, Relief("창업", 감면업종=True, 창업연도=2024, 최초소득연도=2024, 창업지역="수도권과밀억제권역"))
        self.assertNotIn("세액감면: 창업중소기업 감면", steps(r))

    def test_period(self):
        r = income(60_000_000, 10_000_000, Relief("창업", 감면업종=True, 창업연도=2019, 최초소득연도=2020, 청년=True, 창업지역="수도권외"))
        self.assertNotIn("세액감면: 창업중소기업 감면", steps(r))   # 2020~2024 까지

    def test_2026_rates(self):
        R26 = rules(2026)
        r = it.calculate(it.IncomeTaxInput(2026, 60_000_000, "장부", 필요경비=10_000_000,
                                           감면=Relief("창업", 감면업종=True, 창업연도=2026, 최초소득연도=2026, 청년=True, 창업지역="수도권_그외")))
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], round(6_015_000 * 0.75))
        self.assertEqual(R26["창업중소기업감면"]["소규모_수입금액_이하"], 104_000_000)
        # 최저한세가 실제로 깎는 경우: 감면 후 1,503,750 < 최저한세 6,015,000 × 35% = 2,105,250 → 감면 3,909,750
        self.assertEqual(steps(r)["최저한세 조정 (감면 축소)"], -(4_511_250 - 3_909_750))
        self.assertEqual(r.values["세액감면"], 3_909_750)
        self.assertEqual(r.values["결정세액"], 6_015_000 - 3_909_750 - 70_000)

    def test_pick_one_of_two(self):
        r = income(60_000_000, 10_000_000, Relief("둘다", 감면업종=True, 소기업=True, 수도권=False, 창업연도=2024, 최초소득연도=2024, 창업지역="수도권과밀억제권역"))
        s = steps(r)
        self.assertEqual(r.values["세액감면"], 3_007_500)   # 창업 50% > 특별 30%
        self.assertTrue(any("제127조⑤" in n for n in r.notes))
        self.assertNotIn("세액감면: 중소기업 특별세액감면", s)   # 고르지 않은 감면은 표에서 뺀다


class StartupVenture(unittest.TestCase):
    """창업벤처중소기업 감면(조특법 제6조②)·신성장 서비스업(⑤). 수입 1억5천만 − 경비 1억 = 5,000만, 산출세액 6,015,000."""
    NAME = "세액감면: 창업벤처중소기업 감면"

    def calc(self, year, **kw):
        base = dict(감면업종=True)
        base.update(kw)
        return it.calculate(it.IncomeTaxInput(year, 150_000_000, "장부", 필요경비=100_000_000, 감면=Relief("창업", **base)))

    def test_venture_when_first_not_available(self):
        # 수도권과밀억제권역 일반 창업(① 0%) → 벤처 확인 2024 → 2024년부터 5년 50%
        r = self.calc(2025, 창업연도=2023, 최초소득연도=2023, 창업지역="수도권과밀억제권역", 벤처확인연도=2024)
        s = steps(r)
        self.assertEqual(s[self.NAME], 3_007_500)
        self.assertNotIn("세액감면: 창업중소기업 감면", s)
        # 감면기간 밖 (2024~2028 → 2029 아님), 창업 후 3년 초과 확인
        self.assertNotIn(self.NAME, steps(self.calc(2025, 창업연도=2020, 최초소득연도=2020, 창업지역="수도권과밀억제권역", 벤처확인연도=2024)))
        self.assertNotIn(self.NAME, steps(self.calc(2025, 창업연도=2019, 최초소득연도=2019, 창업지역="수도권과밀억제권역",
                                                   벤처확인연도=2019, 벤처_최초소득연도=2019)))

    def test_pick_larger_of_first_and_venture(self):
        # 2026 창업 수도권(과밀·인구감소 제외) 일반: ① 25% < ② 50% → ② 선택, 선택 근거 안내
        r = self.calc(2026, 창업연도=2026, 최초소득연도=2026, 창업지역="수도권_그외", 벤처확인연도=2026)
        s = steps(r)
        self.assertEqual(s[self.NAME], 3_007_500)
        self.assertNotIn("세액감면: 창업중소기업 감면", s)
        self.assertTrue(any("서면-2024-법인-1124" in n for n in r.notes))
        # 제7조와 비교해 제7조가 크면 창업벤처 행을 표에서 뺀다
        r = it.calculate(it.IncomeTaxInput(2026, 150_000_000, "장부", 필요경비=100_000_000,
                                           감면=Relief("둘다", 감면업종=True, 소기업=True, 수도권=False, 창업연도=2020, 최초소득연도=2020,
                                                       창업지역="수도권과밀억제권역", 벤처확인연도=2022, 벤처_최초소득연도=2021)))
        self.assertNotIn(self.NAME, steps(r))                     # 2021~2025 기간 끝 → 특별세액감면만
        self.assertIn("세액감면: 중소기업 특별세액감면", steps(r))

    def test_new_growth_service(self):
        # ⑤: 2023 수도권 밖 일반 창업, 신성장 서비스업 → 2023·2024·2025 75%, 2026·2027 50%
        r = self.calc(2025, 창업연도=2023, 최초소득연도=2023, 창업지역="수도권외", 신성장서비스업=True)
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], round(6_015_000 * 0.75))
        r = self.calc(2026, 창업연도=2023, 최초소득연도=2023, 창업지역="수도권외", 신성장서비스업=True)
        self.assertEqual(steps(r)["세액감면: 창업중소기업 감면"], round(6_015_000 * 0.5))
        # 2025 확인 벤처는 ⑤ 대상 아님(2024.12.31까지 확인) → 50%
        r = self.calc(2026, 창업연도=2025, 최초소득연도=2025, 창업지역="수도권과밀억제권역", 벤처확인연도=2025, 신성장서비스업=True)
        self.assertEqual(steps(r)[self.NAME], 3_007_500)
        # 2024 확인 벤처 + 신성장 → 75%, ⑦ 추가감면 한도 25% (종전 ⑦: 제5항 75% 연도)
        r = self.calc(2025, 창업연도=2023, 최초소득연도=2023, 창업지역="수도권과밀억제권역", 벤처확인연도=2024, 신성장서비스업=True,
                      최소고용_업종="그외", 상시근로자_해당=10, 상시근로자_직전=5)
        s = steps(r)
        self.assertEqual(s[self.NAME], round(6_015_000 * 0.75))
        self.assertEqual(s["세액감면: 창업벤처중소기업 고용증가 추가감면"], round(6_015_000 * 0.25))


class StartupEmploymentExtra(unittest.TestCase):
    """창업중소기업 고용증가 추가감면 (조특법 제6조⑦). 수입 1억5천만(소규모 특례 ⑥ 기준 1억400만 초과) − 경비 1억 = 사업소득 5,000만,
    산출세액 6,015,000 (2025·2026 같은 세율)."""

    def calc(self, year, **kw):
        base = dict(감면업종=True, 최소고용_업종="그외")
        base.update(kw)
        return it.calculate(it.IncomeTaxInput(year, 150_000_000, "장부", 필요경비=100_000_000, 감면=Relief("창업", **base)))

    def test_rate_and_min_staff_denominator(self):
        # 2025 창업(개정 ⑦), 수도권외 일반 50%. 직전 2명 < 최소 5명 → 기준 5명, (7 − 5)/5 = 40%
        r = self.calc(2025, 창업연도=2025, 최초소득연도=2025, 창업지역="수도권외", 상시근로자_해당=7, 상시근로자_직전=2)
        s = steps(r)
        self.assertEqual(s["세액감면: 창업중소기업 감면"], 3_007_500)
        self.assertEqual(s["세액감면: 창업중소기업 고용증가 추가감면"], round(6_015_000 * 0.40))

    def test_floor_and_cap(self):
        # (5.33 − 5)/5 = 6.6% → 6% (1% 미만 절사)
        r = self.calc(2025, 창업연도=2025, 최초소득연도=2025, 창업지역="수도권외", 상시근로자_해당=5.33, 상시근로자_직전=5)
        self.assertEqual(steps(r)["세액감면: 창업중소기업 고용증가 추가감면"], round(6_015_000 * 0.06))
        # 2026 창업 청년 수도권(과밀·인구감소 제외) 75% 연도 → 한도 25%
        r = self.calc(2026, 창업연도=2026, 최초소득연도=2026, 청년=True, 창업지역="수도권_그외", 상시근로자_해당=10, 상시근로자_직전=5)
        self.assertEqual(steps(r)["세액감면: 창업중소기업 고용증가 추가감면"], round(6_015_000 * 0.25))

    def test_not_applied(self):
        name = "세액감면: 창업중소기업 고용증가 추가감면"
        # 100% 감면 연도 (제6조⑦ 단서)
        r = self.calc(2025, 창업연도=2025, 최초소득연도=2025, 청년=True, 창업지역="수도권외", 상시근로자_해당=8, 상시근로자_직전=5)
        self.assertNotIn(name, steps(r))
        # 2024 창업 청년: 종전 ⑦은 청년창업중소기업 제외 (법률 제20617호 부칙 제2조)
        r = self.calc(2025, 창업연도=2024, 최초소득연도=2024, 청년=True, 창업지역="수도권과밀억제권역", 상시근로자_해당=8, 상시근로자_직전=5)
        self.assertNotIn(name, steps(r))
        # 업종별최소고용인원 미달 (그 밖의 업종 5명)
        r = self.calc(2025, 창업연도=2025, 최초소득연도=2025, 창업지역="수도권외", 상시근로자_해당=4, 상시근로자_직전=1)
        self.assertNotIn(name, steps(r))
        # 제조업 등 10명 기준: 직전 8명 → 기준 10명, 해당 10명은 증가 아님
        r = self.calc(2025, 창업연도=2025, 최초소득연도=2025, 창업지역="수도권외", 최소고용_업종="광업_제조업_건설업_물류산업",
                      상시근로자_해당=10, 상시근로자_직전=8)
        self.assertNotIn(name, steps(r))

    def test_5억_cap_includes_extra(self):
        # 과세표준이 큰 경우: 감면 50% + 추가 50% 합계가 ⑬ 5억 한도를 넘으면 잘린다 (2025 창업분)
        r = it.calculate(it.IncomeTaxInput(2025, 3_000_000_000, "장부", 필요경비=500_000_000,
                                           감면=Relief("창업", 감면업종=True, 최소고용_업종="그외", 창업연도=2025, 최초소득연도=2025,
                                                       창업지역="수도권외", 상시근로자_해당=20, 상시근로자_직전=10)))
        s = steps(r)
        self.assertEqual(s["세액감면: 창업중소기업 감면"] + s["세액감면: 창업중소기업 고용증가 추가감면"], 500_000_000)


class SalaryCombined(unittest.TestCase):
    """겸업: 사업소득 2,000만(장부) + 총급여 3,000만"""

    def test_salary_deduction_and_credit(self):
        r = it.calculate(it.IncomeTaxInput(Y, 30_000_000, "장부", 필요경비=10_000_000, 총급여=30_000_000, 근로소득_기납부세액=500_000))
        s = steps(r)
        self.assertEqual(s["근로소득공제"], 9_750_000)                      # 750만 + (3,000만 − 1,500만) × 15%
        self.assertEqual(r.values["근로소득금액"], 20_250_000)
        self.assertEqual(r.values["종합소득금액"], 40_250_000)
        self.assertEqual(r.values["과세표준"], 38_750_000)
        self.assertEqual(r.values["산출세액"], 4_552_500)                    # 840,000 + 2,475만 × 15%
        # 근로소득 산출세액 4,552,500 × 2,025/4,025 = 2,290,391 → 715,000 + 990,391 × 30% = 1,012,117 → 한도 74만
        self.assertEqual(s["근로소득세액공제"], 740_000)
        self.assertEqual(s["표준세액공제"], 130_000)                        # 근로소득자 (⑨1호)
        self.assertEqual(r.values["결정세액"], 4_552_500 - 740_000 - 130_000)
        self.assertEqual(r.values["납부세액"], 3_682_500 - 500_000)

    def test_salary_credit_cap_tiers(self):
        # 총급여 5,000만 → 한도 74만 − (5,000만 − 3,300만) × 0.8% = 604,000 → 최소 66만 적용
        r = it.calculate(it.IncomeTaxInput(Y, 30_000_000, "장부", 필요경비=10_000_000, 총급여=50_000_000))
        self.assertEqual(steps(r)["근로소득세액공제"], 660_000)
        # 총급여 400만 → 근로소득공제 70% = 280만, 근로소득금액 120만
        r = it.calculate(it.IncomeTaxInput(Y, 30_000_000, "장부", 필요경비=10_000_000, 총급여=4_000_000))
        self.assertEqual(steps(r)["근로소득공제"], 2_800_000)

    def test_bookkeeping_credit_prorated(self):
        r = it.calculate(it.IncomeTaxInput(Y, 30_000_000, "장부", 필요경비=10_000_000, 총급여=30_000_000, 공제=Deductions(기장세액공제=True)))
        # 산출 4,552,500 × 2,000/4,025 × 20% = 452,422
        self.assertEqual(steps(r)["기장세액공제"], 452_422)

    def test_relief_prorated(self):
        r = it.calculate(it.IncomeTaxInput(Y, 30_000_000, "장부", 필요경비=10_000_000, 총급여=30_000_000,
                                           감면=Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=False)))
        s = steps(r)
        full = s["세액감면: 중소기업 특별세액감면"]                          # 4,552,500 × 30% = 1,365,750
        self.assertEqual(full, 1_365_750)
        self.assertEqual(r.values["세액감면"], 678_633)                       # × 2,000만/4,025만


class VatNonDeductible(unittest.TestCase):
    def test_nondeductible_excluded(self):
        from taxcalc import vat
        r = vat.general(vat.GeneralVatInput(Y, 과세공급가액=50_000_000, 매입공급대가=22_000_000, 불공제매입공급대가=11_000_000))
        s = steps(r)
        self.assertEqual(r.values["매입세액"], 2_000_000)
        self.assertEqual(s["불공제 매입세액 (공제 안 함)"], 1_000_000)
        self.assertTrue(any("제39조①" in n for n in r.notes))


class Dependents(unittest.TestCase):
    def run_deps(self, *deps):
        return it.calculate(it.IncomeTaxInput(Y, 60_000_000, "장부", 필요경비=10_000_000, 공제=Deductions(부양가족=list(deps))))

    def test_eligibility(self):
        r = self.run_deps(Dependent("배우자", 35, 소득금액=0), Dependent("직계존속", 72, 소득금액=800_000),
                          Dependent("직계비속", 15), Dependent("직계비속", 22), Dependent("형제자매", 25, 동거=True),
                          Dependent("직계존속", 58), Dependent("배우자", 40, 근로소득총급여=6_000_000))
        s = steps(r)
        # 배우자(0)·부 72세(80만)·자녀 15세 → 3명 + 본인 = 4명. 22세 자녀·25세 형제·58세 모·급여 600만 배우자 제외
        self.assertEqual(s["기본공제"], 4 * 1_500_000)
        self.assertEqual(s["추가공제: 경로우대"], 1_000_000)
        excluded = [n for n in r.notes if n.startswith("인적공제 제외")]
        self.assertEqual(len(excluded), 4)
        self.assertTrue(any("22세 > 20세" in n for n in excluded))
        self.assertTrue(any("6,000,000" in n and "5,000,000" in n for n in excluded))

    def test_disabled_ignores_age(self):
        r = self.run_deps(Dependent("직계비속", 30, 장애인=True))
        s = steps(r)
        self.assertEqual(s["기본공제"], 2 * 1_500_000)
        self.assertEqual(s["추가공제: 장애인"], 2_000_000)


class Losses(unittest.TestCase):
    def test_carryforward_bookkeeping(self):
        r = it.calculate(it.IncomeTaxInput(Y, 60_000_000, "장부", 필요경비=20_000_000, 이월결손금=15_000_000))
        self.assertEqual(steps(r)["이월결손금 공제 (사업소득)"], -15_000_000)
        self.assertEqual(r.values["과세표준"], 40_000_000 - 15_000_000 - 1_500_000)

    def test_carryforward_not_for_estimate(self):
        r = it.calculate(it.IncomeTaxInput(Y, 60_000_000, "단순경비율", 업종코드="940909", 이월결손금=15_000_000))
        self.assertNotIn("이월결손금 공제 (사업소득)", steps(r))
        self.assertTrue(any("추계신고에서는 공제할 수 없습니다" in w for w in r.warnings))

    def test_current_loss_offsets_salary(self):
        # 사업 결손 1,000만, 총급여 3,000만 → 근로소득금액 2,025만 − 1,000만 = 1,025만
        r = it.calculate(it.IncomeTaxInput(Y, 20_000_000, "장부", 필요경비=30_000_000, 총급여=30_000_000))
        s = steps(r)
        self.assertEqual(s["결손금 통산 (근로소득에서 공제)"], -10_000_000)
        self.assertEqual(r.values["종합소득금액"], 10_250_000)
        r = it.calculate(it.IncomeTaxInput(Y, 20_000_000, "장부", 필요경비=30_000_000))
        self.assertEqual(r.values["소득금액"], 0)
        self.assertTrue(any("결손금 10,000,000이 남았습니다" in w for w in r.warnings))


class VatPrepayment(unittest.TestCase):
    def test_half_and_threshold(self):
        from taxcalc import vat
        self.assertEqual(vat.prepayment(Y, 2_345_678).values["예정고지"], 1_172_000)     # 50%, 1천원 절사
        self.assertEqual(vat.prepayment(Y, 990_000).values["예정고지"], 0)             # 495,000 < 50만
        self.assertEqual(vat.prepayment(Y, 3_000_000, converted=True).values["예정고지"], 0)


class Penalties(unittest.TestCase):
    D = dt.date

    def calc(self, **kw):
        base = dict(귀속연도=Y, 법정신고기한=self.D(2026, 6, 1), 미납세액=3_000_000)
        base.update(kw)
        return penalties.calculate(penalties.PenaltyInput(**base), R)

    def test_months(self):
        self.assertEqual(penalties.add_months(self.D(2026, 1, 31), 1), self.D(2026, 2, 28))
        self.assertEqual(penalties.months_after(self.D(2026, 6, 1), self.D(2026, 7, 1)), 1)
        self.assertEqual(penalties.months_after(self.D(2026, 6, 1), self.D(2026, 7, 2)), 3)
        self.assertEqual(penalties.months_after(self.D(2026, 6, 1), self.D(2028, 6, 2)), None)

    def test_no_filing_with_late_filing_and_payment(self):
        # 무신고 20% = 600,000 → 1개월 내 기한 후 신고 50% 감면 → 300,000.
        # 납부지연: 2026.7.1. 이후 납부 → 6.2.~7.9.(납부일 전날) 38일 × 0.022% × 300만 = 25,080 (개정 제47조①1호)
        r = self.calc(신고일=self.D(2026, 7, 1), 납부일=self.D(2026, 7, 10))
        self.assertEqual(r.values["신고가산세"], 600_000)
        self.assertEqual(r.values["감면"], 300_000)
        self.assertEqual(r.values["경과일수"], 38)
        self.assertEqual(r.values["납부지연"], 25_080)
        self.assertEqual(r.values["가산세합계"], 325_080)
        # 2026.6.30. 이전 납부 → 종전 규정: 6.2.~6.20.(납부일 포함) 19일
        r = self.calc(신고일=self.D(2026, 6, 20), 납부일=self.D(2026, 6, 20))
        self.assertEqual(r.values["경과일수"], 19)
        self.assertEqual(r.values["납부지연"], 12_540)

    def test_double_entry_floor(self):
        # 복식부기의무자: max(300만 × 20% = 60만, 수입 20억 × 7/10,000 = 140만) = 140만
        r = self.calc(복식부기의무자=True, 수입금액=2_000_000_000, 납부일=self.D(2026, 6, 1))
        self.assertEqual(r.values["신고가산세"], 1_400_000)
        self.assertEqual(r.values["납부지연"], 0)

    def test_fraud_and_underreport(self):
        r = self.calc(유형="과소신고", 부정행위=True, 신고일=self.D(2026, 12, 1), 납부일=self.D(2026, 12, 1))
        self.assertEqual(r.values["신고가산세"], 1_200_000)          # 40%
        self.assertEqual(r.values["감면"], 600_000)                  # 6개월 이내 수정신고 50% (6.1.→12.1. 딱 6개월)
        self.assertEqual(r.values["경과일수"], 182)                 # 6.2.~11.30. (2026.7.1. 이후 납부: 납부일 전날까지)

    def test_after_notice(self):
        # 고지일 8.10., 지정납부기한 8.31., 납부 12.15.
        # 일: 6.2.~8.9. 69일 × 22/100,000 × 300만 = 45,540 / 3% = 90,000 / 월: 9.1.~12.14. 3개월 × 67/10,000 × 300만 = 60,300
        r = self.calc(납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2026, 12, 15))
        st = steps(r)
        self.assertEqual(st["납부지연가산세 (일 단위)"], 45_540)
        self.assertEqual(st["납부지연가산세 (지정납부기한 경과 3%)"], 90_000)
        self.assertEqual(st["납부지연가산세 (월 단위)"], 60_300)
        self.assertEqual(r.values["납부지연"], 195_840)
        # 12.1. 납부: 9.1.~11.30. = 3개월 꽉 참 / 11.30. 납부: 9.1.~11.29. = 2개월
        self.assertEqual(steps(self.calc(납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2026, 12, 1)))["납부지연가산세 (월 단위)"], 60_300)
        self.assertEqual(steps(self.calc(납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2026, 11, 30)))["납부지연가산세 (월 단위)"], 40_200)
        # 지정납부기한 안에 납부 → 3%·월 단위 없음
        r = self.calc(납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2026, 8, 20))
        self.assertNotIn("납부지연가산세 (지정납부기한 경과 3%)", steps(r))
        self.assertEqual(r.values["납부지연"], 45_540)

    def test_after_notice_small_and_cap(self):
        # 고지세액 150만 미만 → 월 단위 없음, 3%는 있음 (제47조의4⑧)
        r = self.calc(미납세액=1_000_000, 납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2026, 12, 15))
        self.assertNotIn("납부지연가산세 (월 단위)", steps(r))
        self.assertEqual(steps(r)["납부지연가산세 (지정납부기한 경과 3%)"], 30_000)
        # 5년 한도 (⑦): 9.1.부터 7년 뒤 납부 → 60개월
        r = self.calc(납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2033, 9, 15))
        self.assertEqual(steps(r)["납부지연가산세 (월 단위)"], 3_000_000 * 60 * 67 // 10_000)

    def test_months_elapsed(self):
        self.assertEqual(penalties.months_elapsed(self.D(2026, 9, 1), self.D(2026, 9, 30)), 1)
        self.assertEqual(penalties.months_elapsed(self.D(2026, 9, 1), self.D(2026, 9, 29)), 0)
        self.assertEqual(penalties.months_elapsed(self.D(2026, 1, 31), self.D(2026, 2, 27)), 0)   # 2월에 31일이 없어 2.28.(말일)에 1개월 만료
        self.assertEqual(penalties.months_elapsed(self.D(2026, 1, 31), self.D(2026, 2, 28)), 1)
        self.assertEqual(penalties.months_elapsed(self.D(2026, 1, 30), self.D(2026, 2, 28)), 1)   # 1.30.~ : 3.30. 전날이 아닌 2월 말일에 만료

    def test_old_regime_notice(self):
        # 지정납부기한 2026.6.30. 이전 → 종전 규정 전체 (부칙 제3조)
        # 종전 1호: 납부일까지, "납부고지일부터 납부고지서에 따른 납부기한까지의 기간은 제외" → 6.2.~6.9. 8일 + 7.1.~8.1. 32일
        r = self.calc(납부고지일=self.D(2026, 6, 10), 지정납부기한=self.D(2026, 6, 30), 납부일=self.D(2026, 8, 1))
        st = steps(r)
        self.assertEqual(r.values["경과일수"], 8)
        self.assertEqual(st["납부지연가산세"], 5_280)                                   # 300만 × 8일 × 22/100,000
        self.assertEqual(st["납부지연가산세 (지정납부기한 경과 3%)"], 90_000)
        self.assertEqual(st["납부지연가산세 (지정납부기한 후, 종전 일 단위)"], 21_120)   # 300만 × 32일 × 22/100,000
        self.assertNotIn("납부지연가산세 (월 단위)", st)
        self.assertEqual(r.values["납부지연"], 116_400)
        # 종전 ⑧: 고지세액 150만 미만이면 지정납부기한 후 일 단위 없음 (3%는 있음)
        r = self.calc(미납세액=1_000_000, 신고일=self.D(2026, 6, 5), 납부고지일=self.D(2026, 6, 10), 지정납부기한=self.D(2026, 6, 30), 납부일=self.D(2026, 8, 1))
        self.assertNotIn("납부지연가산세 (지정납부기한 후, 종전 일 단위)", steps(r))
        self.assertEqual(steps(r)["납부지연가산세 (지정납부기한 경과 3%)"], 30_000)

    def test_partial_payments(self):
        # 고지 8.10., 지정납부기한 8.31. / 8.20. 100만(기한 내) + 12.15. 나머지 200만
        r = self.calc(납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2026, 12, 15),
                      분납=((self.D(2026, 8, 20), 1_000_000),))
        st = steps(r)
        self.assertEqual(st["납부지연가산세 (일 단위)"], 15_180 + 30_360)          # 6.2.~8.9. 69일 × 각 금액
        self.assertEqual(st["납부지연가산세 (지정납부기한 경과 3%)"], 60_000)      # 200만만 지정납부기한 경과
        self.assertEqual(st["납부지연가산세 (월 단위)"], 40_200)                   # 200만 × 3개월 × 67/10,000
        self.assertEqual(r.values["납부지연"], 145_740)
        # 고지 전 일부 납부: 7.20. 100만 → 6.2.~7.19. 48일, 나머지 7.31. → 59일
        r = self.calc(납부일=self.D(2026, 7, 31), 분납=((self.D(2026, 7, 20), 1_000_000),))
        self.assertEqual(r.values["납부지연"], won22(1_000_000, 48) + won22(2_000_000, 59))
        with self.assertRaises(SystemExit):
            self.calc(분납=((self.D(2026, 7, 20), 4_000_000),))

    def test_dunning_fee(self):
        r = self.calc(납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31), 납부일=self.D(2026, 12, 15), 독촉비용=4_000)
        self.assertEqual(steps(r)["독촉비용"], 4_000)
        self.assertEqual(r.values["납부지연"], 195_840 + 4_000)
        # 150만 미만 고지 → 독촉비용도 적용하지 않음 (⑧)
        r = self.calc(미납세액=1_000_000, 신고일=self.D(2026, 6, 5), 납부고지일=self.D(2026, 8, 10), 지정납부기한=self.D(2026, 8, 31),
                      납부일=self.D(2026, 12, 15), 독촉비용=4_000)
        self.assertNotIn("독촉비용", steps(r))


def won22(amount, days):
    return int(amount * days * 0.00022)


class DeemedRent(unittest.TestCase):
    def test_non_housing_full_year(self):
        r = deemed_rent.calculate(deemed_rent.DeemedRentInput(Y, 100_000_000, dt.date(2025, 1, 1), dt.date(2025, 12, 31)), R)
        self.assertEqual(r.values["소득세_간주임대료"], 3_100_000)     # 1억 × 365/365 × 3.1%
        self.assertEqual(r.values["부가세_공급가액"], 3_100_000)
        self.assertEqual(r.values["부가세"], 310_000)

    def test_construction_cost_and_interest(self):
        r = deemed_rent.calculate(deemed_rent.DeemedRentInput(Y, 100_000_000, dt.date(2025, 7, 1), dt.date(2025, 12, 31), 건설비상당액=40_000_000, 수입이자등=100_000), R)
        # (1억 − 4천만) × 184/365 × 3.1% = 937,643 − 10만 = 837,643 ; 부가세 1억 × 184/365 × 3.1% = 1,562,739
        self.assertEqual(r.values["소득세_간주임대료"], 837_643)
        self.assertEqual(r.values["부가세_공급가액"], 1_562_739)

    def test_housing_and_leap_year(self):
        r = deemed_rent.calculate(deemed_rent.DeemedRentInput(2024, 500_000_000, dt.date(2024, 1, 1), dt.date(2024, 12, 31), 주택=True), rules(2024))
        self.assertEqual(r.values["소득세_간주임대료"], 4_200_000)     # (5억 − 3억) × 366/366 × 60% × 3.5% (2024년 이자율)
        self.assertEqual(r.values["부가세_공급가액"], 0)
        # 귀속연도 밖 기간은 잘라 내고 그 해 일수(2025: 365)로 나눈다 — 소득세법 시행령 제53조③ (과세기간별)
        c = deemed_rent.calculate(deemed_rent.DeemedRentInput(Y, 500_000_000, dt.date(2024, 7, 1), dt.date(2025, 6, 30)), R)
        self.assertEqual(c.values["소득세_간주임대료"], 500_000_000 * 181 * 31 // 365_000)   # 181일 ÷ 365 × 3.1%
        self.assertTrue(any("2025년에 속하는" in n for n in c.notes))
        with self.assertRaises(SystemExit):
            deemed_rent.calculate(deemed_rent.DeemedRentInput(Y, 500_000_000, dt.date(2023, 1, 1), dt.date(2023, 12, 31)), R)


class HometownDonation(unittest.TestCase):
    """고향사랑 기부금 (조특법 제58조): 사업자는 10만원까지 110분의 100 세액공제, 초과분은 필요경비."""

    def run_(self, method="장부", gift=300_000, rev=60_000_000, exp=20_000_000, year=2026, **kw):
        return it.calculate(it.IncomeTaxInput(year, rev, method, 필요경비=exp, 업종코드=kw.get("code", ""),
                                              공제=Deductions(고향사랑기부금=gift)))

    def test_book(self):
        r = self.run_()
        st = steps(r)
        self.assertEqual(st["고향사랑기부금 필요경비 산입 (10만원 초과분)"], -200_000)
        self.assertEqual(st["고향사랑기부금 세액공제"], 90_909)
        self.assertEqual(r.values["과세표준"], 60_000_000 - 20_000_000 - 200_000 - 1_500_000)

    def test_small_gift_and_tax_cap(self):
        self.assertNotIn("고향사랑기부금 필요경비 산입 (10만원 초과분)", steps(self.run_(gift=50_000)))
        self.assertEqual(steps(self.run_(gift=50_000))["고향사랑기부금 세액공제"], 45_454)
        # 소득금액 ≤ 기본공제 → 산출세액 0 → 공제 0 (종합소득산출세액 한도, ②)
        r = self.run_(gift=100_000, rev=10_000_000, exp=9_000_000)
        self.assertEqual(r.values["산출세액"], 0)
        self.assertEqual(steps(r)["고향사랑기부금 세액공제"], 0)

    def test_article61_group_from_2025(self):
        # 소득 300만 → 과세표준 150만 → 산출세액 90,000. 표준 70,000 + 고향사랑 90,909 > 90,000
        for year, grouped in ((2025, True), (2024, False)):
            r = self.run_(gift=100_000, rev=3_000_000, exp=0, year=year)
            self.assertEqual(r.values["산출세액"], 90_000)
            self.assertEqual(any("고향사랑기부금 세액공제 합계" in n for n in r.notes), grouped, year)   # 제61조② 묶음 (2024.12.31 개정)
            self.assertEqual(r.values["결정세액"], 0)

    def test_estimate_method_excess_not_deducted(self):
        r = self.run_(method="단순경비율", code="940909", exp=0, year=2025)   # 2026년 경비율은 미고시
        self.assertNotIn("고향사랑기부금 필요경비 산입 (10만원 초과분)", steps(r))
        self.assertTrue(any("추계신고" in w for w in r.warnings))


class OtherIncomeCombined(unittest.TestCase):
    """기타소득 종합과세 합산 — 종합소득금액 기준 공제·감면 안분이 달라진다."""

    def run_(self, other=0, wh=0, relief=None, **ded):
        return it.calculate(it.IncomeTaxInput(Y, 30_000_000, "장부", 필요경비=10_000_000, 공제=Deductions(**ded), 감면=relief,
                                              기타소득금액=other, 기타소득_원천징수세액=wh))

    def test_woman_deduction_threshold(self):
        self.assertIn("추가공제: 부녀자", steps(self.run_(부녀자=True)))                         # 종합소득금액 2천만
        r = self.run_(other=12_000_000, wh=960_000, 부녀자=True)                          # 3,200만 > 3천만
        self.assertNotIn("추가공제: 부녀자", steps(r))
        self.assertEqual(r.values["종합소득금액"], 32_000_000)
        self.assertEqual(steps(r)["기납부: 기타소득 원천징수"], 960_000)

    def test_relief_prorated_by_business_share(self):
        rel = Relief("중소기업특별", 감면업종=True, 소기업=True, 수도권=False)
        r = self.run_(other=20_000_000, relief=rel)
        self.assertIn("세액감면 안분 (사업소득 비율)", steps(r))                           # 사업 2천만 / 종합 4천만
        self.assertEqual(r.values["세액감면"], round(r.values["산출세액"] * 0.3 * 0.5))


class ClosureStock(unittest.TestCase):
    """폐업 잔존재화 (부가가치세법 제10조⑥, 시행령 제66조②④⑤)."""
    D = dt.date

    def test_periods_and_caps(self):
        A = vat.ClosureAsset
        r = vat.closure_stock(self.D(2026, 8, 20), [
            A("그밖", 20_000_000, self.D(2025, 3, 10)),          # 2025-1기 → 2026-2기: 3 과세기간 → 1 − 75%
            A("건물_구축물", 300_000_000, self.D(2019, 5, 1)),     # 15 과세기간 → 1 − 75%
            A("그밖", 10_000_000, self.D(2023, 1, 1)),            # 7 과세기간 → 상한 4 → 0
            A("건물_구축물", 100_000_000, self.D(2010, 7, 1)),     # 32 과세기간 → 상한 20 → 0
            A("그밖", 8_000_000, self.D(2026, 7, 1)),             # 같은 과세기간 취득 → 0 경과 → 전액
            A("재고", 5_000_000)])
        self.assertEqual(r.values["공급가액"], 5_000_000 + 75_000_000 + 0 + 0 + 8_000_000 + 5_000_000)
        self.assertEqual(r.values["매출세액"], 9_300_000)
        # 과세기간 경계: 6.30. 취득 → 1기, 7.1. 폐업 → 2기 : 1 과세기간
        r = vat.closure_stock(self.D(2026, 7, 1), [A("그밖", 4_000_000, self.D(2026, 6, 30))])
        self.assertEqual(r.values["공급가액"], 3_000_000)

    def test_nts_exec_standard_example(self):
        """부가가치세 집행기준 29-66-1 '폐업시 잔존재화 공급가액 계산 사례' (2024.6.15. 폐업) — 합계 1,317,500,000원."""
        A = vat.ClosureAsset
        r = vat.closure_stock(self.D(2024, 6, 15), [
            A("건물_구축물", 500_000_000, self.D(2022, 2, 1)),     # 건물1: 5% × 4 → 400,000,000
            A("건물_구축물", 100_000_000, self.D(2023, 4, 30)),    # 구축물: 5% × 2 → 90,000,000
            A("재고", 400_000_000),                                # 건물2 (매매용 재고) 시가
            A("그밖", 250_000_000, self.D(2023, 7, 30)),           # 기계장치: 25% × 1 → 187,500,000
            A("재고", 240_000_000)])                               # 제품 시가
        self.assertEqual([s.금액 for s in r.steps][:5], [400_000_000, 90_000_000, 400_000_000, 187_500_000, 240_000_000])
        self.assertEqual(r.values["공급가액"], 1_317_500_000)
        # 같은 집행기준의 경과 과세기간 사례: 2023.12.26. 취득·2024.1.20. 사용, 2025.4.20. 폐업 → 2 (사용일 기준)
        self.assertIn("경과 과세기간 2", vat.closure_stock(self.D(2025, 4, 20), [A("그밖", 1_000_000, self.D(2024, 1, 20))]).steps[0].산식)


class OtherIncome(unittest.TestCase):
    def test_withholding_and_threshold(self):
        r = other_income.calculate(other_income.OtherIncomeInput(Y, [125_000, 1_000_000]), R)
        # 12.5만 → 소득금액 5만 ≤ 5만 → 과세 안 함. 100만 → 40만 × 20% = 8만 (+ 지방 8천)
        self.assertEqual(r.values["기타소득금액"], 400_000)
        self.assertEqual(r.values["원천징수"], 88_000)

    def test_separate_vs_global(self):
        # 지급 500만 → 소득금액 200만 (≤300만 분리과세 가능). 원천 40만. 과표 4,000만에 200만 더하면 15% 구간 → 30만 → 합산 유리
        r = other_income.calculate(other_income.OtherIncomeInput(Y, [5_000_000], 종합소득과세표준_기타소득제외=40_000_000), R)
        self.assertEqual(r.values["종합과세_추가세액"], 300_000)
        self.assertEqual(r.values["유불리"], -100_000)
        self.assertTrue(any("분리과세**를 선택" in n for n in r.notes))
        r = other_income.calculate(other_income.OtherIncomeInput(Y, [10_000_000]), R)
        self.assertTrue(any("합산 신고" in n for n in r.notes))


if __name__ == "__main__":
    unittest.main()
