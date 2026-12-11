"""남아 있던 요건(부동산임대업 차감·결손금 제한·ISA 전환·사업자 아닌 거주자의 고향사랑·창업 아님 등) 회귀 테스트.

기대값은 조문으로 손계산한 값이다 (주석의 조문 참조).
"""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import region  # noqa: E402


def run(cmd: str):
    return calc.run(calc.build_parser().parse_args(cmd.split()))


def step(r, name):
    return next(s.금액 for s in r.steps if s.항목.startswith(name))


B = "income --year 2025 --method 장부 "


class DeductionRequirements(unittest.TestCase):
    def test_yellow_umbrella_excludes_rental_income(self):
        # 조특법 제86조의3①: min(500만, 한도 500만) × (6,000만 − 2,000만)/6,000만 = 3,333,333
        r = run(B + "--revenue 100000000 --expenses 40000000 --yellow-umbrella 5000000 --rental-income 20000000")
        self.assertEqual(step(r, "노란우산공제"), 3_333_333)
        self.assertEqual(r.values["과세표준"], 55_166_667)
        # 전부 부동산임대업 소득이면 공제 없음
        r = run(B + "--revenue 100000000 --expenses 40000000 --yellow-umbrella 5000000 --rental-income 60000000")
        self.assertEqual(step(r, "노란우산공제"), 0)

    def test_hometown_donation_without_business(self):
        # 조특법 제58조①: 사업자가 아닌 거주자 — 10만 × 100/110 + 초과분 15% (2026년: 10만~20만 40%)
        base = "--revenue 0 --method 장부 --salary 50000000 --salary-tax-paid 0 --hometown-donation 500000"
        self.assertEqual(step(run("income --year 2025 " + base), "고향사랑기부금 세액공제"), 90_909 + 60_000)
        self.assertEqual(step(run("income --year 2026 " + base), "고향사랑기부금 세액공제"), 90_909 + 40_000 + 45_000)
        # 사업자는 초과분이 필요경비 (세액공제는 10만원분만)
        self.assertEqual(step(run(B + "--revenue 50000000 --expenses 10000000 --hometown-donation 500000"), "고향사랑기부금 세액공제"), 90_909)

    def test_isa_transfer_extra_limit(self):
        # 소득세법 제59조의3③④: 한도 900만 + min(4,000만 × 10%, 300만) = 1,200만 × 15%
        cmd = B + "--revenue 60000000 --expenses 20000000 --pension-savings 6000000 --irp 3000000 --isa-transfer 40000000"
        self.assertEqual(step(run(cmd), "연금계좌세액공제"), 1_800_000)
        self.assertEqual(step(run(cmd + " --isa-transfer-used 2000000"), "연금계좌세액공제"), 1_500_000)
        self.assertEqual(step(run(B + "--revenue 60000000 --expenses 20000000 --isa-transfer 10000000"), "연금계좌세액공제"), 150_000)

    def test_single_parent_needs_no_spouse_and_child(self):
        # 소득세법 제51조①6호
        r = run(B + "--revenue 50000000 --expenses 10000000 --single-parent --dependent 배우자:40")
        self.assertEqual(r.values["과세표준"], 37_000_000)
        self.assertTrue(any("제51조①6호" in w for w in r.warnings))
        r = run(B + "--revenue 50000000 --expenses 10000000 --single-parent --dependent 직계비속:10")
        self.assertEqual(r.values["과세표준"], 36_000_000)        # 본인·자녀 300만 + 한부모 100만

    def test_children_count_checked_against_dependents(self):
        r = run(B + "--revenue 60000000 --expenses 20000000 --children 2 --dependent 직계비속:10")
        self.assertTrue(any("--children 2" in w for w in r.warnings))


class LossAndReliefRequirements(unittest.TestCase):
    def test_rental_loss_not_offset(self):
        # 소득세법 제45조②: 부동산임대업(주거용 제외) 결손금은 다른 소득에서 빼지 않는다
        cmd = B + "--revenue 30000000 --expenses 54000000 --salary 40000000 --salary-tax-paid 0"
        self.assertEqual(run(cmd + " --rental-loss").values["과세표준"], 27_250_000)
        self.assertEqual(run(cmd).values["과세표준"], 3_250_000)

    def test_not_new_startup(self):
        # 조특법 제6조⑩
        r = run(B + "--revenue 100000000 --expenses 30000000 --relief startup --relief-industry --startup-year 2024 "
                    "--first-income-year 2024 --startup-area 수도권외 --not-new-startup")
        self.assertEqual(r.values["세액감면"], 0)
        self.assertTrue(any("제6조⑩" in w for w in r.warnings))

    def test_fractional_employee_decrease(self):
        # 제7조①: 한도 1억 − 2.5명 × 500만
        r = run(B + "--revenue 3000000000 --expenses 1800000000 --relief sme --relief-industry --small-enterprise --outside-metro --employee-decrease 2.5")
        self.assertEqual(r.values["세액감면"], 87_500_000)

    def test_efiling_refund_alternative_reported(self):
        r = run(B + "--revenue 50000000 --expenses 10000000 --prepaid 9000000 --e-filing")
        self.assertEqual(r.values["전자신고공제_다른해석"], 10_000)
        self.assertTrue(any("확인 필요" in w and "제104조의8" in w for w in r.warnings))

    def test_applied_credit_never_exceeds_tax(self):
        r = run(B + "--revenue 20000000 --expenses 5000000 --children 3 --pension-savings 6000000")
        self.assertLessEqual(r.values["세액공제"], r.values["산출세액"])
        self.assertGreaterEqual(r.values["세액공제_입력합계"], r.values["세액공제"])

    def test_employment_credit_transition_note(self):
        r = run("employment-credit --year 2026 --youth 2:1 --others 3:2")
        self.assertTrue(any("부칙 제34조" in w for w in r.warnings))
        self.assertTrue(any("제128조①" in n for n in r.notes))


class RegionReview(unittest.TestCase):
    def test_incheon_free_economic_zone_undecided(self):
        # 수도권정비계획법 시행령 별표 1: 인천경제자유구역은 성장관리권역 — 동 이름만으로는 판정하지 않는다
        r = region.judge("인천 연수구 송도동")
        self.assertEqual(r["권역"], "확인 필요")
        self.assertIsNone(r["startup_area"])
        self.assertEqual(region.judge("인천 미추홀구 주안동")["권역"], "과밀억제권역")


if __name__ == "__main__":
    unittest.main()
