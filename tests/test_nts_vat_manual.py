"""국세청 「2025.2기 확정 부가가치세 신고안내 매뉴얼」(2026-01-26 게시)과 규칙·계산 엔진 대조.

책자 원문: reference/nts/책자/부가가치세_신고안내매뉴얼_2025-2기확정.md (tools/convert_booklet.py)
쪽 표시(p.N)는 변환본의 PDF 쪽 순서다. 책자 문장이 변환본에 그대로 있는지 먼저 확인하고,
그 숫자가 규칙 파일(법령 원문과 대조 완료)·계산 결과와 같은지 본다.
"""

import json
import re
import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

from taxcalc import vat  # noqa: E402

Y = 2025
BOOK = ROOT / "reference" / "nts" / "책자" / "부가가치세_신고안내매뉴얼_2025-2기확정.md"
R = json.loads((ROOT / "reference" / "rules" / f"{Y}.json").read_text(encoding="utf-8"))


def page(n: int) -> str:
    text = BOOK.read_text(encoding="utf-8")
    m = re.search(rf"^## p\.{n}\n(.*?)(?=^## p\.|\Z)", text, re.S | re.M)
    assert m, f"p.{n} 없음"
    return re.sub(r"\s+", " ", m.group(1))


class ManualVsRules(unittest.TestCase):
    def test_p116_credits(self):
        t = page(116)
        self.assertIn("전자신고세액공제(13번 참고)：1만원", t)
        self.assertEqual(R["전자신고세액공제_부가세"]["금액"], 10_000)
        self.assertIn("신용카드매출전표등 발행세액공제(연간 1,000만원 한도)：발행금액의 13/1,000", t)
        self.assertIn("’26.12.31.까지는 1.3%", t)
        self.assertIn("직전 연도 재화 또는 용역의 공급가액 합계액이 10억원을 초과하는 개인 사업자는 세액공제 제외", t)
        C = R["신용카드발행세액공제"]
        self.assertEqual((C["공제율"], C["연간한도"], C["특례기한"], C["제외_직전연도공급가액_초과"]),
                         (0.013, 10_000_000, "2026-12-31", 1_000_000_000))

    def test_p116_deemed_input_rates(self):
        t = page(116)
        self.assertIn("과세유흥장소는 2/102", t)
        self.assertIn("음식점업 중 개인은 8/108 (과세표준 2억원(일반사업자) 이하는 9/109)", t)
        D = R["의제매입세액_공제율"]
        self.assertEqual((D["음식점_과세유흥"]["분자"], D["음식점_과세유흥"]["분모"]), (2, 102))
        self.assertEqual((D["음식점_개인"]["분자"], D["음식점_개인"]["분모"]), (8, 108))

    def test_p119_bad_debt(self):
        self.assertIn("(대손세액 계산) 대손금액(부가세포함) × 10 110", page(119).replace("/", " "))
        self.assertEqual((R["대손세액_비율"]["분자"], R["대손세액_비율"]["분모"]), (10, 110))

    def test_p142_simplified_threshold(self):
        t = page(142)
        self.assertIn("직전연도 공급대가의 합계액이 1억 400만원 미만인 개인사업자", t)
        self.assertEqual(R["간이과세_기준금액"]["값"], 104_000_000)

    def test_p142_new_business_annualized(self):
        # ’24.6월 개업, 매출 6,300만 원 → 6,300만/7개월×12개월 = 1억 800만 원 ≥ 1억 400만 → ’25.7.1. 일반과세 전환
        self.assertIn("1억800만원(6천300만원/7개월×12개월)이므로 ’25.7.1. 일반과세자로 전환됩니다", page(142))
        annual = 63_000_000 * 12 // 7
        self.assertEqual(annual, 108_000_000)
        self.assertGreaterEqual(annual, R["간이과세_기준금액"]["값"])

    def test_p143_exemption_examples(self):
        # 해당 간이과세기간 공급대가 2,000만 원. 신규·휴업·폐업·유형전환은 12개월 환산 (부가가치세법 제69조)
        t = page(143)
        self.assertIn("4천800만원 미만이면 납부 의무를 면제합니다", t)
        self.assertEqual(R["간이과세_납부면제_기준"]["값"], 48_000_000)
        for label, months, annual, exempt in (("9.1. 사업개시", 4, 60_000_000, False), ("3.1.~8.31. 휴업", 6, 40_000_000, True),
                                              ("5.31. 폐업", 5, 48_000_000, False), ("유형전환", 6, 40_000_000, True)):
            with self.subTest(label):
                self.assertIn(f"{annual:,}원 (= 2천만원/{months}개월×12개월)", t)
                r = vat.simplified(vat.SimplifiedVatInput(Y, {"소매음식": 20_000_000}, 과세기간_개월수=months))
                self.assertEqual(r.values["환산공급대가"], annual)
                self.assertEqual(any("납부의무 면제" in n for n in r.notes), exempt)

    def test_p10_simplified_formula(self):
        t = page(10)
        self.assertIn("과세분 매출금액 × 업종별 부가가치율 × 세율(10/100)", t)
        self.assertIn("매입세금계산서등 수취세액공제 매입액(공급대가) × 0.5%", t)
        self.assertEqual(R["간이과세_매입공제율"]["값"], 0.005)


if __name__ == "__main__":
    unittest.main()
