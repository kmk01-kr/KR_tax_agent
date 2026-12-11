"""tools/relief_industry.py — 조문 업종 목록 파싱과 KSIC 이름 대조 후보."""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import relief_industry as RI  # noqa: E402


class ReliefIndustry(unittest.TestCase):
    def test_lists_parsed(self):
        R = RI.rules(2025)
        ver = R["법령버전"]["조세특례제한법"]
        items7 = RI.parse_list(RI.law_article("조세특례제한법", ver, "7조"), "1. 감면 업종", "2. 감면 비율")
        self.assertEqual(len(items7), 48)                         # 가~허(14+14+14) + 고~부…
        self.assertEqual(items7[0]["내용"], "작물재배업")
        self.assertTrue(any(it["내용"].startswith("컴퓨터프로그래밍") for it in items7))
        items6 = RI.parse_list(RI.law_article("조세특례제한법", ver, "6조"),
                               "③ 창업중소기업과 창업벤처중소기업의 범위는 다음 각 호의 업종을 경영하는 중소기업으로 한다.", "④")
        self.assertEqual(len(items6), 18)
        it8 = next(it for it in items6 if it["번호"] == "8")
        self.assertEqual(it8["하위성격"], "제외")
        self.assertIn("가상자산 매매 및 중개업", it8["하위"])
        it11 = next(it for it in items6 if it["번호"] == "11")
        self.assertEqual(it11["하위성격"], "포함")

    def test_candidates(self):
        d = RI.report("722000", 2025)
        self.assertIn("58222 (J)", d)
        self.assertIn("컴퓨터프로그래밍, 시스템 통합 및 관리업", d)
        self.assertIn("**차. 출판업**", d)
        self.assertIn("**8. 정보통신업", d)
        self.assertIn("정보통신업 (J): 매출액 50억원 이하", d)
        d = RI.report("552101", 2025)
        self.assertIn("**7. 음식점업**", d)
        self.assertIn("숙박 및 음식점업 (I): 매출액 15억원 이하", d)
        self.assertNotIn("**마. 제조업**", d)

    def test_tokens_drop_generic(self):
        self.assertNotIn("서비스업", RI.tokens("기타 과학기술 서비스업"))
        self.assertIn("과학기술", RI.tokens("기타 과학기술 서비스업"))


if __name__ == "__main__":
    unittest.main()
