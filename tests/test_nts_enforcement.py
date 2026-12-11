"""국세청 세법집행기준(2024)의 계산 사례로 계산 엔진을 검증한다.

출처: reference/nts/집행기준/종합소득세_2024.md, 부가가치세_2024.md (국세청 국세법령정보시스템, 2024년판)
각 테스트의 기대값은 집행기준 사례에 인쇄된 숫자 그대로다. 원문이 연도·금액을 밝히지 않은 부분과
원문의 가상 경비율 대신 실제 고시 코드를 쓴 부분은 주석으로 밝힌다.
옛 법 기준으로 현행과 다른 사례(예: 부가세 집행기준 60의 경정 확인 매입세액 1% — 현행 제60조⑤⑦은 0.5%)는 넣지 않는다.
"""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402


def run(cmd: str):
    return calc.run(calc.build_parser().parse_args(cmd.split()))


class IncomeTaxCases(unittest.TestCase):
    def test_25_53_5_deemed_rent(self):
        # 상가 보증금 4억, 2024.8.2.~12.31.(152일, 윤년 366일), 건설비 2.8억, 수입이자 50만, 이자율 3.5%
        r = run("rent-deposit --year 2024 --deposit 400000000 --from 2024-08-02 --to 2024-12-31 "
                "--construction-cost 280000000 --interest-income 500000")
        self.assertEqual(r.values["소득세_간주임대료"], 1_244_262)

    def test_25_53_5_rental_income(self):
        r = run("income --year 2024 --method 장부 --revenue 70244262 --expenses 37400000 --prev-revenue 70000000")
        self.assertEqual(r.values["소득금액"], 32_844_262)

    def test_25_53_5_luxury_house_two_homes(self):
        # 고가주택이라도 3주택 이상이 아니면 보증금 간주임대료 없음
        r = run("rent-deposit --year 2024 --deposit 20000000 --from 2024-01-01 --to 2024-12-31 --housing")
        self.assertEqual(r.values["소득세_간주임대료"], 0)

    def test_33_67_1_vehicle_depreciation(self):
        # 차량 2,500만원, 2024.4.15. 취득, 정률법 5년 (상각률 0.451, 9개월)
        r = run("depreciation --year 2024 --cost 25000000 --start 2024-04-15 --asset 차량 --method 정률법 --life 5")
        self.assertEqual(r.values["상각범위액"], 8_456_250)

    def test_50_0_2_case1_lecture_fee(self):
        r = run("other-income --year 2024 --paid 5000000")
        self.assertEqual(r.values["기타소득금액"], 2_000_000)
        self.assertTrue(any("분리과세" in n for n in r.notes))

    def test_50_0_2_case3_spouse_retirement_plus_wage(self):
        # 퇴직소득금액 90만 + 총급여 500만 → 근로소득금액 150만 + 90만 = 240만 > 100만 → 기본공제 대상 아님
        r = run("income --year 2024 --business-income 30000000 --dependent 배우자:40:900000:급여=5000000")
        self.assertTrue(any("소득금액 합계 2,400,000" in n for n in r.notes))
        self.assertEqual(r.values.get("기본공제인원", r.values.get("인적공제_인원", 1)), 1)

    def test_80_143_8_simple_rate_with_excess(self):
        # 인적용역 940908: 4,000만 × (1 − 75%) + 500만 × (1 − 65%) = 11,750,000
        r = run("income --year 2024 --revenue 45000000 --method 단순경비율 --code 940908 --prev-revenue 20000000")
        self.assertEqual(r.values["소득금액"], 11_750_000)

    def test_80_143_5_standard_rate_and_cap(self):
        # 원문은 가상 경비율(기준 20%·단순 75%) — 같은 산식을 실제 고시 코드 331101(2024: 단순 73.5%·기준 12.8%)로 검증
        a = run("income --year 2024 --revenue 120000000 --method 기준경비율 --code 331101 --main-expenses 68000000 --prev-revenue 100000000")
        self.assertEqual(a.values["소득금액"], 36_640_000)          # 1.2억 − 6,800만 − 1.2억 × 12.8%
        b = run("income --year 2024 --revenue 120000000 --method 기준경비율 --code 331101 --main-expenses 10000000 --prev-revenue 100000000")
        self.assertEqual(b.values["소득금액"], 89_040_000)          # 단순경비율 소득금액 × 2.8 한도


class VatCases(unittest.TestCase):
    def test_29_65_1_deemed_rent(self):
        r = run("rent-deposit --year 2024 --deposit 155133438 --from 2024-01-01 --to 2024-06-30")
        self.assertEqual(r.values["부가세_공급가액"], 2_700_000)

    def test_29_66_1_closure_remaining_goods(self):
        r = run("vat-closure --closed 2024-06-15 --asset 건물:500000000:2022-02-01 --asset 건물:100000000:2023-04-30 "
                "--asset 기타:250000000:2023-07-30 --stock 400000000 --stock 240000000")
        self.assertEqual(r.values["공급가액"], 1_317_500_000)

    def test_29_66_1_elapsed_periods(self):
        # 사용 개시 2024.1.20., 폐업 2025.4.20. → 경과 과세기간 2 (취득가액은 원문에 없어 100만원으로 둠)
        r = run("vat-closure --closed 2025-04-20 --asset 기타:1000000:2024-01-20")
        self.assertEqual(r.values["공급가액"], 500_000)

    def _common_cut(self, cmd):
        r = run(cmd)
        return next(s.금액 for s in r.steps if s.항목.startswith("공통매입세액 중 면세사업분"))

    def test_40_81_6_common_input_tax(self):
        self.assertEqual(self._common_cut("vat-general --year 2024 --sales 700000000 --exempt-sales 300000000 --common-purchase 990000000"), 27_000_000)
        self.assertEqual(self._common_cut("vat-general --year 2024 --sales 750000000 --exempt-sales 450000000 --common-purchase 330000000"), 11_250_000)

    def test_40_82_1_supply_ratio(self):
        self.assertEqual(self._common_cut("vat-general --year 2024 --sales 120000000 --exempt-sales 80000000 --common-purchase 22000000"), 800_000)

    def test_40_82_1_one_side_missing_uses_planned_ratio(self):
        # 2022년 2기: 실제 과세 5,000만·면세 0 → 예정공급가액 비율(면세 25%)로 안분 → 공제 12,000천원 (2023 규칙으로 계산)
        r = run("vat-general --year 2023 --sales 50000000 --exempt-sales 0 --common-purchase 176000000 --common-ratio 0.25")
        self.assertEqual(next(s.금액 for s in r.steps if s.항목 == "공통매입세액 (공제분)"), 12_000_000)
        w = run("vat-general --year 2023 --sales 50000000 --exempt-sales 0 --common-purchase 176000000")
        self.assertTrue(any("시행령 제81조④" in x for x in w.warnings))

    def test_42_84_3_deemed_input_tax(self):
        r = run("vat-general --year 2024 --sales 40000000 --farm-purchase 12000000 --farm-type 음식점_개인")
        self.assertEqual(next(s.금액 for s in r.steps if s.항목.startswith("의제매입세액") and "한도 전" in s.항목), 990_825)

    def test_60_unregistered(self):
        self.assertEqual(run("invoice-penalty --year 2024 --kind 미등록 --amount 100000000").values["가산세"], 1_000_000)
        self.assertEqual(run("invoice-penalty --year 2024 --kind 미등록 --amount 500000000").values["가산세"], 5_000_000)

    def test_47_3_zero_rated_amended(self):
        # 국기법 제47조의3②2호: 영세율과세표준 6억 과소신고, 1개월 내 수정신고 → 6억 × 0.5% × (1 − 90%) = 300,000
        # (원문은 2022년 2기 — 같은 감면 구간을 2023년 기한으로 검증)
        r = run("penalty --year 2023 --deadline 2023-07-25 --unpaid 0 --type 과소신고 --zero-rated 600000000 --filed 2023-08-20 --paid 2023-08-20")
        self.assertEqual(r.values["가산세합계"], 300_000)


if __name__ == "__main__":
    unittest.main()
