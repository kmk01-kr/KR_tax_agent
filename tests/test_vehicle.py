"""업무용승용차 특례(taxcalc.vehicle) 테스트. 규칙 값은 소득세법 제33조의2, 시행령 제78조의3, 시행규칙 제42조 원문과 대조한다."""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import law  # noqa: E402
from taxcalc.common import RULES_DIR, rules  # noqa: E402

YEARS = [int(p.stem) for p in sorted(RULES_DIR.glob("*.json")) if "업무용승용차" in rules(int(p.stem))]


def run(*argv):
    return calc.checked(calc.build_parser().parse_args(["vehicle", *argv]), calc.run)


def art(R, name, no):
    return law.article(name, R["법령버전"][name], no)


class AgainstLaw(unittest.TestCase):
    def test_every_year_has_the_rule(self):
        self.assertTrue({2023, 2024, 2025, 2026}.issubset(set(YEARS)))

    def test_values_match_law(self):
        for y in YEARS:
            with self.subTest(귀속연도=y):
                R = rules(y)
                V = R["업무용승용차"]
                a = art(R, "소득세법", "33조의2")
                self.assertIn(f"각각 {V['감가상각비_한도'] // 10000}만원", a)
                self.assertIn(f"업무용승용차별로 {V['처분손실_한도'] // 1000000}백만원을 초과하는 금액", a)
                self.assertIn("제160조제3항에 따른 복식부기의무자", a)
                d = art(R, "소득세법 시행령", "78조의3")
                self.assertIn(f"내용연수를 {V['내용연수']}년으로 하여", d)
                self.assertIn(f"관련비용이 1천{V['운행기록_미작성_기준금액'] // 1000000 - 10}백만원", d)
                self.assertIn("1월 미만의 일수는 1월로 한다", d)
                U = V["미가입"]
                if U["방식"] == "특례대상만":   # 2024.1.1. 전: 성실신고확인대상·의료업 등의 1대 초과분만 보험 요건
                    self.assertIn(f"업무전용자동차보험에 가입하지 않은 경우: 업무사용비율금액의 100분의 {round(U['특례대상_1대초과'] * 100)}", d)
                    self.assertIn("사업자별로 1대는 제외하며", d)
                    self.assertIn("성실신고확인대상사업자(직전 과세기간의 성실신고확인대상사업자를 말한다), 의료업, 수의업, 약사업", d)
                else:
                    self.assertIn("가. 1대: 업무사용비율금액", d)
                    self.assertIn(f"나. 1대 초과분: 업무사용비율금액의 100분의 {round(U['1대초과'] * 100)}", d)
                    s, e = U["특례기간"]
                    self.assertIn(f"{int(s[:4])}년 {int(s[5:7])}월 {int(s[8:])}일부터 {int(e[:4])}년 {int(e[5:7])}월 {int(e[8:])}일까지 발생한 업무용승용차 관련비용에 대해서는 "
                                  f"업무사용비율금액의 100분의 {round(U['1대초과_특례'] * 100)}", d)
                    self.assertIn("성실신고확인대상사업자(직전 과세기간의 성실신고확인대상사업자를 말한다)", d)
                rule = art(R, "소득세법 시행규칙", "42조")
                self.assertIn(f"임차료의 100분의 {round(V['렌트_감가상각비상당_비율'] * 100)}에 해당하는 금액", rule)
                self.assertIn(f"100분의 {round(V['리스_수선유지비_간주비율'] * 100)}을 수선유지비로 할 수 있다", rule)

    def test_partial_insurance_amendment(self):
        # 2026.2.27. 개정(대통령령 제36129호) — ④3호 신설, 시행일 이후 신고·결정·경정분부터 (부칙 제7조)
        R = rules(2026)
        d = art(R, "소득세법 시행령", "78조의3")
        self.assertIn("3. 해당 과세기간의 전체 기간", d)
        self.assertIn("A + (A × B)", d)
        add = (ROOT / "reference" / "law" / "소득세법시행령" / f"{R['법령버전']['소득세법 시행령']}_부칙.md").read_text(encoding="utf-8")
        i = add.index("## 부칙 <제36129호,2026.2.27>")
        part = add[i:add.index("## 부칙", i + 10)]
        self.assertIn("제1조(시행일) 이 영은 공포한 날부터 시행한다.", part)
        self.assertIn("제78조의3제4항제3호 및 같은 조 제5항의 개정규정은 이 영 시행 이후 과세표준 및 세액을 신고하거나 결정 또는 경정하는 경우부터 적용한다", part)
        self.assertEqual(R["업무용승용차"]["일부가입_개정_신고일"], "2026-02-27")


class Calculation(unittest.TestCase):
    def test_owned_with_log(self):
        # 5,000만원, 2026.3.2. 취득 → 10개월: 감가상각 8,333,333, 관련비용 14,333,333 × 80%
        r = run("--year", "2026", "--cost", "50000000", "--start", "2026-03-02", "--other-costs", "6000000", "--business-ratio", "0.8")
        self.assertEqual(r.values["필요경비"], int(14_333_333 * 0.8))
        self.assertEqual(r.values["한도초과"], 0)

    def test_no_log_and_depreciation_cap(self):
        # 운행기록 없음: 관련비용 2,500만 > 1,500만 → 60%. 업무사용 감가상각비 960만 − 800만 = 160만 이월
        r = run("--year", "2025", "--cost", "80000000", "--start", "2024-01-10", "--other-costs", "9000000")
        self.assertEqual(r.values["불산입_업무외"], 10_000_000)
        self.assertEqual(r.values["한도초과"], 1_600_000)
        self.assertEqual(r.values["필요경비"], 13_400_000)
        self.assertEqual(r.values["이월잔액"], 1_600_000)

    def test_uninsured_by_year(self):
        base = ["--cost", "40000000", "--other-costs", "5000000", "--business-ratio", "0.9", "--insurance", "없음"]
        A = int(13_000_000 * 0.9)
        self.assertEqual(run("--year", "2023", "--start", "2023-01-01", *base, "--car-index", "2").values["필요경비"], A)   # 일반 복식부기의무자: 보험 요건 없음
        self.assertEqual(run("--year", "2023", "--start", "2023-01-01", *base, "--car-index", "2", "--excluded-business").values["필요경비"], int(A * 0.5))
        self.assertEqual(run("--year", "2023", "--start", "2023-01-01", *base, "--excluded-business").values["필요경비"], A)   # 1대 제외
        self.assertEqual(run("--year", "2025", "--start", "2025-01-01", *base).values["필요경비"], A - max(int(8_000_000 * 0.9) - 8_000_000, 0))
        self.assertEqual(run("--year", "2025", "--start", "2025-01-01", *base, "--car-index", "2").values["필요경비"], int(A * 0.5))
        self.assertEqual(run("--year", "2025", "--start", "2025-01-01", *base, "--car-index", "2", "--excluded-business").values["필요경비"], 0)
        self.assertEqual(run("--year", "2026", "--start", "2025-01-01", *base, "--car-index", "2").values["필요경비"], 0)

    def test_rent_and_carryover(self):
        r = run("--year", "2026", "--rent", "12000000", "--rent-type", "렌트", "--start", "2026-01-01", "--other-costs", "3000000", "--business-ratio", "1")
        self.assertEqual(r.values["한도초과"], 400_000)        # 1,200만 × 70% = 840만 − 800만
        r = run("--year", "2027", "--cost", "30000000", "--start", "2025-01-01", "--business-ratio", "1", "--carryover", "3000000")
        self.assertEqual(r.values["필요경비"], 6_000_000 + 2_000_000)   # 600만 상각, 한도 남은 200만만큼 추인
        self.assertEqual(r.values["이월잔액"], 1_000_000)
        # 5년이 지나면 상각 끝
        self.assertEqual(run("--year", "2027", "--cost", "30000000", "--start", "2022-01-01", "--business-ratio", "1").values["필요경비"], 0)

    def test_partial_insurance_by_filing_date(self):
        base = ["--year", "2025", "--cost", "40000000", "--start", "2025-01-01", "--other-costs", "1000000", "--business-ratio", "1",
                "--insurance", "일부", "--insured-days", "200", "--required-days", "365"]
        A = 9_000_000
        self.assertEqual(run(*base, "--filed", "2026-01-20").values["필요경비"], int(A * 200 / 365) - max(int(8_000_000 * 200 / 365) - 8_000_000, 0))
        self.assertEqual(run(*base, "--filed", "2026-05-20").values["필요경비"], A - 0)                       # 첫 번째 차: 전액
        r = run(*base, "--filed", "2026-05-20", "--car-index", "2")
        self.assertEqual(r.values["필요경비"], int((A + A * 200 / 365) / 2))

    def test_car_count_ambiguity_is_flagged(self):
        base = ["--year", "2025", "--rent", "12000000", "--rent-type", "렌트", "--start", "2025-01-01", "--other-costs", "3000000", "--insurance", "없음"]
        r = run(*base, "--car-index", "2")
        self.assertTrue(any("차량 순번에 따라 결과가 갈립니다" in w and "14,600,000" in w for w in r.warnings))
        self.assertFalse(any("차량 순번" in w for w in run("--year", "2025", "--rent", "12000000", "--rent-type", "렌트", "--start", "2025-01-01").warnings))

    def test_carryover_after_disposal_uses_full_8m(self):
        r = run("--year", "2027", "--cost", "30000000", "--start", "2021-01-01", "--end", "2026-03-31", "--carryover", "10000000")
        self.assertEqual(r.values["필요경비"], 8_000_000)
        self.assertEqual(r.values["이월잔액"], 2_000_000)
        # 일부 기간 보유한 해에도 추인 한도는 월할하지 않는다 (⑧ '800만원에 미달하는 금액')
        r = run("--year", "2026", "--cost", "30000000", "--start", "2021-01-01", "--end", "2026-03-31", "--business-ratio", "1", "--carryover", "10000000")
        self.assertEqual(r.values["필요경비"], 8_000_000)          # 2026년 상각 0(5년 끝) + 추인 800만

    def test_invalid(self):
        for argv in (["--year", "2026", "--start", "2026-01-01"], ["--year", "2026", "--cost", "1", "--rent", "1", "--start", "2026-01-01"],
                     ["--year", "2026", "--rent", "100", "--start", "2026-01-01"], ["--year", "2026", "--cost", "100", "--start", "2027-01-01"],
                     ["--year", "2026", "--cost", "100", "--start", "2026-01-01", "--business-ratio", "80"]):
            with self.assertRaises(SystemExit, msg=argv):
                run(*argv)


if __name__ == "__main__":
    unittest.main()
