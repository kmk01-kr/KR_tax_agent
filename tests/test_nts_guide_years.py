"""국세청 「세금절약 가이드 I」 연도별 판의 계산 사례로 연도별 규칙을 검증한다.

출처: reference/nts/책자/세금절약가이드1_2024.md (2023년 귀속), 세금절약가이드1_2025.md (2024년 귀속),
      세금절약가이드1_2026.md (2025년 귀속) — 국세청 누리집 세금안내 책자 게시판. 쪽 번호는 md의 `## p.N`.
2026년판의 편의점·음식점·임대업 세액 사례 등은 tests/test_nts_examples.py 에 이미 있다.
기대값은 책자에 인쇄된 숫자 그대로다. 책자에 없는 입력(업종코드·직전연도 수입 등)을 가정한 곳은 주석으로 밝힌다.
"""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402


def run(cmd: str):
    return calc.run(calc.build_parser().parse_args(cmd.split()))


def step(r, prefix: str) -> int:
    return next(s.금액 for s in r.steps if s.항목.startswith(prefix))


class Guide2024_Year2023(unittest.TestCase):
    """2024년판 (2023년 귀속)"""

    def test_p87_rental_bookkeeping(self):
        d = run("rent-deposit --year 2023 --deposit 500000000 --from 2023-01-01 --to 2023-12-31 "
                "--construction-cost 200000000 --interest-income 18500000")
        self.assertEqual(d.values["소득세_간주임대료"], 0)
        r = run("income --year 2023 --revenue 72000000 --method 장부 --expenses 30000000 --persons 4 --no-standard-credit")
        self.assertEqual(r.values["과세표준"], 36_000_000)
        self.assertEqual(r.values["산출세액"], 4_140_000)

    def test_p88_rental_estimate_with_penalty(self):
        d = run("rent-deposit --year 2023 --deposit 500000000 --from 2023-01-01 --to 2023-12-31 --estimate")
        self.assertEqual(d.values["소득세_간주임대료"], 14_500_000)          # 5억 × 2.9%
        # 업종코드 701201(기준경비율 19.9%), 직전연도 수입 7,200만은 책자에 없는 가정 (test_nts_examples 와 같음)
        r = run("income --year 2023 --revenue 86500000 --method 기준경비율 --code 701201 --main-expenses 15000000 --persons 4 "
                "--no-standard-credit --prev-revenue 72000000 --group-simple 다 --group-book 다")
        self.assertEqual(r.values["소득금액"], 54_286_500)
        self.assertEqual(r.values["과세표준"], 48_286_500)
        self.assertEqual(r.values["산출세액"] + r.values["가산세"], 7_179_570)   # 5,982,975 × 1.2

    def test_p97_house_rent_simple_rate(self):
        # 주택임대 수입 600만, 단순경비율 42.6% (업종코드 701102·직전연도 수입은 가정)
        r = run("income --year 2023 --revenue 6000000 --method 단순경비율 --code 701102 --prev-revenue 6000000")
        self.assertEqual(r.values["소득금액"], 3_444_000)
        self.assertEqual(r.values["과세표준"], 1_944_000)
        self.assertEqual(r.values["산출세액"], 116_640)
        self.assertEqual(r.values["결정세액"], 46_640)

    def test_p73_simplified_exemption_annualized(self):
        # 공급대가 2,000만: 5개월 → 환산 4,800만(면제 아님), 6개월 → 4,000만(면제), 4개월 → 6,000만(면제 아님)
        self.assertEqual(run("vat-simple --year 2023 --sales 소매음식=20000000 --months 5").values["차가감"], 300_000)
        self.assertEqual(run("vat-simple --year 2023 --sales 소매음식=20000000 --months 6").values["차가감"], 0)
        self.assertEqual(run("vat-simple --year 2023 --sales 소매음식=20000000 --months 4").values["차가감"], 300_000)

    def test_p95_installment(self):
        a = run("installment --year 2023 --due 15000000")
        self.assertEqual((a.values["최소납부"], a.values["분납한도"]), (10_000_000, 5_000_000))
        self.assertTrue(any("2024-07-31" in s.항목 for s in a.steps))          # 책자: 나머지는 2024.7.31.까지
        b = run("installment --year 2023 --due 30000000")
        self.assertEqual((b.values["최소납부"], b.values["분납한도"]), (15_000_000, 15_000_000))

    def test_p137_pension_account_limit(self):
        for a, b, want in ((2_000_000, 8_000_000, 9_000_000), (7_000_000, 2_000_000, 8_000_000),
                           (10_000_000, 0, 6_000_000), (0, 10_000_000, 9_000_000)):
            r = run(f"income --year 2023 --business-income 50000000 --pension-savings {a} --irp {b}")
            f = next(x.산식 for x in r.steps if x.항목 == "연금계좌세액공제")
            self.assertIn(f"공제대상 {want:,} ", f, (a, b))

    def test_p109_penalty_payment_withholding(self):
        r = run("other-income --year 2023 --paid 50000000 --kind 실제경비")
        self.assertEqual(r.values["원천징수"], 11_000_000)                     # 소득세 1,000만 + 지방소득세 100만

    def test_p60_deemed_input_and_bad_debt(self):
        r = run("vat-general --year 2023 --sales 250000000 --farm-purchase 30000000 --farm-type 음식점_개인")
        self.assertEqual(step(r, "의제매입세액 (한도 전)"), 2_222_222)          # 8/108 (과세표준 2억 초과)
        b = run("vat-general --year 2024 --sales 100000000 --bad-debt 55000000")
        self.assertEqual(b.values["대손세액"], 5_000_000)


class Guide2025_Year2024(unittest.TestCase):
    """2025년판 (2024년 귀속)"""

    def test_p85_convenience_store(self):
        a = run("income --year 2024 --revenue 100000000 --method 장부 --expenses 86500000 --prev-revenue 70000000")
        self.assertEqual((a.values["소득금액"], a.values["과세표준"], a.values["산출세액"], a.values["결정세액"]),
                         (13_500_000, 12_000_000, 720_000, 650_000))
        # 기준경비율 521992 (2024년 귀속: 단순 93.7%, 기준 7.0%), 주요경비 6,000만
        b = run("income --year 2024 --revenue 100000000 --method 기준경비율 --code 521992 --main-expenses 60000000 "
                "--prev-revenue 70000000 --group-simple 가 --group-book 가")
        self.assertEqual(b.values["소득금액"], 17_640_000)                     # 배율 한도 (기준소득 33,000,000보다 작음)
        self.assertEqual((b.values["과세표준"], b.values["산출세액"], b.values["가산세"]), (16_140_000, 1_161_000, 232_200))
        self.assertEqual(b.values["납부세액"], 1_323_200)

    def test_p92_rental(self):
        d = run("rent-deposit --year 2024 --deposit 500000000 --from 2024-01-01 --to 2024-12-31 --estimate")
        self.assertEqual(d.values["소득세_간주임대료"], 17_500_000)          # 5억 × 3.5%
        r = run("income --year 2024 --revenue 89500000 --method 기준경비율 --code 701201 --main-expenses 15000000 --persons 4 "
                "--no-standard-credit --prev-revenue 72000000 --group-simple 다 --group-book 다")   # 직전 7,200만은 가정
        self.assertEqual((r.values["소득금액"], r.values["과세표준"]), (56_689_500, 50_689_500))
        self.assertEqual(r.values["산출세액"] + r.values["가산세"], 7_686_576)

    def test_p102_house_deemed_rent_leap_year(self):
        base = "rent-deposit --year 2024 --from 2024-01-01 --to 2024-12-31 --housing --deposit "
        self.assertEqual(run(base + "400000000").values["소득세_간주임대료"], 2_100_000)
        self.assertEqual(run(base + "500000000").values["소득세_간주임대료"], 4_200_000)
        self.assertEqual(run(base + "700000000").values["소득세_간주임대료"], 8_400_000)

    def test_p99_installment_and_p10_calendar(self):
        a = run("installment --year 2024 --due 15000000")
        self.assertTrue(any("2025-08-04" in s.항목 for s in a.steps))          # 책자: 6.2.까지 1,000만, 나머지 8.4.까지
        import deadlines as D
        rows = {r["이름"]: r["기한"].isoformat() for r in D.deadlines(2024)}
        self.assertEqual(rows["부가가치세 2기 확정신고·납부 (일반과세자)"], "2025-01-31")   # 임시공휴일·설 연휴 (세무일정 p.10)
        self.assertEqual(rows["종합소득세 확정신고·납부"], "2025-06-02")

    def test_p74_simplified_exemption(self):
        self.assertEqual(run("vat-simple --year 2024 --sales 소매음식=20000000 --months 4").values["차가감"], 300_000)   # 환산 6,000만
        self.assertEqual(run("vat-simple --year 2024 --sales 소매음식=20000000 --months 6").values["차가감"], 0)         # 4,000만
        self.assertEqual(run("vat-simple --year 2024 --sales 소매음식=20000000 --months 5").values["차가감"], 300_000)   # 4,800만 (미만 아님)

    def test_p140_spouse_income(self):
        r = run("income --year 2024 --business-income 50000000 --dependent 배우자:40:2000000")
        self.assertTrue(any("인적공제 제외" in n for n in r.notes))


class Guide2026_Year2025(unittest.TestCase):
    """2026년판 (2025년 귀속) — test_nts_examples.py 에 없는 사례"""

    def test_p85_commercial_deemed_rent(self):
        d = run("rent-deposit --year 2025 --deposit 500000000 --from 2025-01-01 --to 2025-12-31 "
                "--construction-cost 200000000 --interest-income 18500000")
        self.assertEqual(d.values["소득세_간주임대료"], 0)
        e = run("rent-deposit --year 2025 --deposit 500000000 --from 2025-01-01 --to 2025-12-31 --estimate")
        self.assertEqual(e.values["소득세_간주임대료"], 15_500_000)          # 5억 × 3.1%

    def test_p95_house_deemed_rent(self):
        base = "rent-deposit --year 2025 --from 2025-01-01 --to 2025-12-31 --housing --deposit "
        self.assertEqual(run(base + "400000000").values["소득세_간주임대료"], 1_860_000)
        self.assertEqual(run(base + "500000000").values["소득세_간주임대료"], 3_720_000)
        # B·C·D 주택 합산(공동사업장을 1거주자로): 3억은 한 번만 뺀다 → 3,720,000 + 558,000 + 3,162,000
        self.assertEqual(run(base + "700000000").values["소득세_간주임대료"], 7_440_000)

    def test_p92_installment_deadline_counts_from_extended_due_date(self):
        # 2025년 귀속: 납부기한 2026.6.1.(5.31. 일요일) → "나머지 금액은 2026년 8월 3일까지"
        a = run("installment --year 2025 --due 15000000")
        self.assertEqual((a.values["최소납부"], a.values["분납한도"]), (10_000_000, 5_000_000))
        self.assertTrue(any("2026-08-03" in s.항목 for s in a.steps))
        b = run("installment --year 2025 --due 30000000")
        self.assertEqual((b.values["최소납부"], b.values["분납한도"]), (15_000_000, 15_000_000))

    def test_p107_p117_other_income(self):
        self.assertEqual(run("other-income --year 2025 --paid 50000000 --kind 실제경비").values["원천징수"], 11_000_000)
        r = run("other-income --year 2025 --paid 125000")                       # 소득금액 5만원 → 과세최저한
        self.assertEqual(r.values["기타소득금액"], 0)
        self.assertEqual(r.values["원천징수"], 0)

    def test_p135_pension_account_limit(self):
        for a, b, want in ((2_000_000, 8_000_000, 9_000_000), (7_000_000, 2_000_000, 8_000_000),
                           (10_000_000, 0, 6_000_000), (0, 10_000_000, 9_000_000)):
            r = run(f"income --year 2025 --business-income 80000000 --pension-savings {a} --irp {b}")
            f = next(x.산식 for x in r.steps if x.항목 == "연금계좌세액공제")
            self.assertIn(f"공제대상 {want:,} ", f, (a, b))

    def test_p55_underreported_refund(self):
        r = run("penalty --year 2025 --type 과소신고 --deadline 2025-04-25 --unpaid 100000000 --paid 2025-04-25")
        self.assertEqual(r.values["신고가산세"], 10_000_000)


if __name__ == "__main__":
    unittest.main()
