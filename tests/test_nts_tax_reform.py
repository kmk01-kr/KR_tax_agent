"""국세청 「2025년 개정세법 해설」(2025-04-14 게시)의 개정 후 값과 2025년 귀속 규칙 대조.

책자 원문: reference/nts/책자/개정세법해설_2025.md (tools/convert_booklet.py)
p.N 은 변환본의 PDF 쪽 순서다 (책에 인쇄된 쪽번호 = p.N - 8 전후).
규칙 값은 test_rules_vs_law.py 가 법령 원문과 대조한다. 이 테스트는 국세청 해설과도 어긋나지 않는지 본다.
"""

import json
import re
import unittest

from lawtext import ROOT

BOOK = ROOT / "reference" / "nts" / "책자" / "개정세법해설_2025.md"
R = json.loads((ROOT / "reference" / "rules" / "2025.json").read_text(encoding="utf-8"))


def page(n: int) -> str:
    text = BOOK.read_text(encoding="utf-8")
    m = re.search(rf"^## p\.{n}\n(.*?)(?=^## p\.|\Z)", text, re.S | re.M)
    assert m, f"p.{n} 없음"
    return re.sub(r"\s+", " ", m.group(1))


class Reform2025VsRules(unittest.TestCase):
    def test_p51_child_credit(self):
        t = page(51)
        self.assertIn("09 자녀세액공제 금액 확대 소득세법 제59조의2", t)
        self.assertIn("▢ 공제금액 확대 ○ (좌 동) ○ (좌 동) - 25만원 - 30만원 - 40만원/인", t)
        self.assertIn("2025.1.1. 이후 발생하는 소득분부터 적용", t)
        C = R["자녀세액공제"]
        self.assertEqual(C["1명"], 250_000)                     # 첫째 25만
        self.assertEqual(C["2명"] - C["1명"], 300_000)           # 둘째 30만
        self.assertEqual(C["3명이상_추가1명당"], 400_000)        # 셋째 이후 40만/인

    def test_p52_credit_cap_group(self):
        # 제61조② 한도 묶음에 고향사랑기부금 세액공제가 추가됐다. 계산 엔진은 고향사랑기부금을 따로 계산하지 않으므로
        # (기타세액공제 입력값) 묶음 밖으로 처리된다 — 이 차이를 잊지 않도록 해설 문장을 고정한다.
        t = page(52)
        self.assertIn("소득세법 제61조", t)
        self.assertIn("- 고향사랑기부금 세액공제", t)

    def test_p283_yellow_umbrella(self):
        t = page(283)
        self.assertIn("조세특례제한법 제86조의3", t)
        self.assertIn("소득공제 한도 상향 사업(근로)소득금액 공제한도 4천만원 이하 600만원 4천만원~6천만원 500만원 "
                      "6천만원~1억원 400만원 1억원 초과 200만원", t)
        self.assertIn("2025.1.1. 이후 납부하는 공제부금부터 적용", t)
        got = [(x["사업소득금액_이하"], x["한도"]) for x in R["노란우산공제_한도"]["구간"]]
        self.assertEqual(got, [(40_000_000, 6_000_000), (60_000_000, 5_000_000), (100_000_000, 4_000_000), (None, 2_000_000)])

    def test_p295_marriage_credit(self):
        t = page(295)
        self.assertIn("(공제금액) 50만원", t)
        self.assertIn("(적용기간) 2024~2026년 혼인신고 분", t)
        self.assertIn("(적용연도) 혼인신고를 한 해(일생 1회)", t)
        M = R["혼인세액공제"]
        self.assertEqual((M["금액"], M["혼인신고_기한"]), (500_000, "2026-12-31"))

    def test_p76_estimate_cap(self):
        t = page(76)
        self.assertIn("소득세법 시행령 제143조 제3항 제1호", t)
        self.assertIn("(복식부기) 3.4배 (간편장부) 2.8배", t)
        self.assertIn("(적용기한) 2024.12.31. ○ 2027.12.31.", t)
        self.assertEqual((R["추계_배율"]["복식부기"], R["추계_배율"]["간편장부"]), (3.4, 2.8))
        self.assertIn("2027년 귀속까지", R["추계_배율"]["근거"])

    def test_p86_deemed_rent_rate(self):
        # 간주임대료 이자율 3.5% → 3.1% (2025.3.21.이 속하는 과세기간분부터). 부가세 매뉴얼 p.113 도 3.1%.
        t = page(86)
        self.assertIn("연 3.5% → 3.1%", t)
        self.assertIn("2025.3.21.이 속하는 과세기간분부터 적용(소득･부가칙)", t)


if __name__ == "__main__":
    unittest.main()
