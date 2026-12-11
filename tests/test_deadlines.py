"""신고·납부 기한 규칙과 계산 (tools/deadlines.py).

규칙의 법정 월일·공휴일 목록이 법령 원문과 같은지 보고, 국세기본법 제5조①(토·일·공휴일이면 다음날) 적용 결과를 확인한다.
국세청 부가가치세 신고안내 매뉴얼(2025.2기 확정)이 밝힌 신고마감일(2026.1.26.)과도 대조한다.
"""

import datetime as dt
import re
import sys
import unittest

from lawtext import ROOT, article, paragraph

sys.path.insert(0, str(ROOT / "tools"))

import deadlines as D  # noqa: E402

Y = 2025
R = D.rules(Y)
V = R["법령버전"]


def art(name, no, ver=None):
    return article(name, ver or V[name], no)


class DeadlineRulesVsLaw(unittest.TestCase):
    def item(self, name):
        return next(i for i in R["신고납부기한"]["항목"] if i["이름"] == name)

    def test_income_tax(self):
        self.assertIn("그 과세기간의 다음 연도 5월 1일부터 5월 31일까지", paragraph(art("소득세법", "70"), "①"))
        self.assertEqual(self.item("종합소득세 확정신고·납부")["월일"], "05-31")
        self.assertIn("그 과세기간의 다음 연도 5월 1일부터 6월 30일까지", paragraph(art("소득세법", "70조의2"), "②"))
        self.assertEqual(self.item("종합소득세 확정신고 (성실신고확인대상사업자)")["월일"], "06-30")
        self.assertIn("해당 과세기간의 다음 연도 2월 10일까지", paragraph(art("소득세법", "78"), "①"))
        self.assertEqual(self.item("사업장현황신고 (면세사업자)")["월일"], "02-10")
        self.assertIn("11월 30일까지 그 세액을 징수하여야 한다", paragraph(art("소득세법", "65"), "①"))
        self.assertIn("과세표준확정신고를 하는 경우에는 해당 신고기한까지", paragraph(art("지방세법", "95"), "①"))

    def test_vat(self):
        t = art("부가가치세법", "48")
        self.assertIn("(이하 \"예정신고기간\"이라 한다)이 끝난 후 25일 이내", paragraph(t, "①"))
        self.assertIn("│제1기 │1월 1일부터 3월 31일까지│", t)
        self.assertIn("│제2기 │7월 1일부터 9월 30일까지│", t)
        self.assertIn("그 과세기간이 끝난 후 25일(폐업하는 경우 제5조제3항에 따른 폐업일이 속한 달의 다음 달 25일) 이내",
                      paragraph(art("부가가치세법", "49"), "①"))
        self.assertIn("그 과세기간이 끝난 후 25일(폐업하는 경우", paragraph(art("부가가치세법", "67"), "①"))
        self.assertIn("예정부과기간이 끝난 후 25일 이내", paragraph(art("부가가치세법", "66"), "①"))
        t = art("부가가치세법", "5")
        self.assertIn("1. 간이과세자: 1월 1일부터 12월 31일까지", t)
        self.assertIn("│제1기 │1월 1일부터 6월 30일까지  │", t)
        want = {"부가가치세 1기 예정신고·납부 (일반과세자)": "04-25", "부가가치세 1기 확정신고·납부 (일반과세자)": "07-25",
                "간이과세자 예정부과 납부": "07-25", "부가가치세 2기 예정신고·납부 (일반과세자)": "10-25",
                "부가가치세 2기 확정신고·납부 (일반과세자)": "01-25", "간이과세자 확정신고·납부": "01-25"}
        for name, mmdd in want.items():
            self.assertEqual(self.item(name)["월일"], mmdd, name)

    def test_holiday_rule(self):
        t = paragraph(art("국세기본법", "5"), "①")
        self.assertIn("그 다음날을 기한으로 한다", t)
        for s in ("1. 토요일 및 일요일", "2. 「공휴일에 관한 법률」에 따른 공휴일 및 대체공휴일", "3. 「노동절 제정에 관한 법률」에 따른 노동절"):
            self.assertIn(s, t)

    def test_holiday_lists(self):
        nat = art("국경일에 관한 법률", "2")
        for v in R["공휴일"]["버전"]:
            with self.subTest(시행=v["시행"]):
                reg = article("관공서의 공휴일에 관한 규정", v["법령버전"]["관공서의 공휴일에 관한 규정"], "2")
                law = article("공휴일에 관한 법률", v["법령버전"]["공휴일에 관한 법률"], "2")
                self.assertIn(v["시행"], v["법령버전"]["관공서의 공휴일에 관한 규정"])
                first = re.search(r"^1\. (.*)$", law, re.M).group(1)          # 제2조제1호 (국경일)
                for mmdd, name in v["양력"].items():
                    m, d = (int(x) for x in mmdd.split("-"))
                    date = f"{m}월 {d}일"
                    if re.search(rf"\d\. {name}: {date}", nat):               # 국경일
                        whole = first.strip() == "「국경일에 관한 법률」에 따른 국경일"
                        self.assertTrue(whole or name in first, f"{name}이 공휴일 목록(제2조제1호)에 없음: {first}")
                    elif mmdd == "01-01":
                        self.assertIn("2. 1월 1일", law)
                    else:
                        self.assertIn(f"{name}({date})", law, name)
                # 양력 공휴일을 빠짐없이 넣었는지: 법률 본문의 '(M월 D일)' 공휴일 + 국경일
                listed = {f"{int(m):02d}-{int(d):02d}" for m, d in re.findall(r"\((\d+)월 (\d+)일\)", law)}
                nats = {f"{int(m):02d}-{int(d):02d}": n for n, m, d in re.findall(r"\d\. (\S+): (\d+)월 (\d+)일", nat)}
                included = {k for k, n in nats.items() if first.strip().endswith("국경일") or n in first}
                self.assertEqual(set(v["양력"]), listed | included | {"01-01"})
                # 음력·선거일·수시 지정일은 목록에 없고 '반영하지 않음'에 적혀 있다
                self.assertIn("음력", law)
                self.assertIn("선거일", law)

    def test_substitute_rule_text(self):
        old, new = R["공휴일"]["버전"]
        t = article("관공서의 공휴일에 관한 규정", old["법령버전"]["관공서의 공휴일에 관한 규정"], "3")
        self.assertIn("1. 제2조제2호ㆍ제6호ㆍ제7호 또는 제10호의 공휴일이 토요일이나 일요일과 겹치는 경우", t)
        # 2호 = 국경일 중 3ㆍ1절·광복절·개천절·한글날, 6호 부처님 오신 날(음력), 7호 어린이날, 10호 기독탄신일
        self.assertEqual(set(old["대체_토일"]), {"03-01", "08-15", "10-03", "10-09", "05-05", "12-25"})
        t = article("관공서의 공휴일에 관한 규정", new["법령버전"]["관공서의 공휴일에 관한 규정"], "3")
        self.assertIn("1. 제2조제2호, 제5호부터 제7호까지 또는 제10호의 공휴일이 토요일이나 일요일과 겹치는 경우", t)
        # 2호 = 국경일 전체(제헌절 포함), 5호 부처님 오신 날, 6호 노동절, 7호 어린이날, 10호 기독탄신일
        self.assertEqual(set(new["대체_토일"]), {"03-01", "07-17", "08-15", "10-03", "10-09", "05-01", "05-05", "12-25"})
        self.assertNotIn("06-06", new["대체_토일"])  # 현충일은 대체공휴일 대상 아님
        self.assertIn("6. 노동절(5월 1일)", article("관공서의 공휴일에 관한 규정", new["법령버전"]["관공서의 공휴일에 관한 규정"], "2"))


class DeadlineCalculation(unittest.TestCase):
    rows = {r["이름"]: r for r in D.deadlines(Y)}

    def test_2025_deadlines(self):
        want = {
            "부가가치세 1기 예정신고·납부 (일반과세자)": "2025-04-25",
            "부가가치세 1기 확정신고·납부 (일반과세자)": "2025-07-25",
            "부가가치세 2기 예정신고·납부 (일반과세자)": "2025-10-27",   # 10.25.(토)·26.(일)
            "종합소득세 중간예납 (고지 납부)": "2025-12-01",              # 11.30.(일)
            "부가가치세 2기 확정신고·납부 (일반과세자)": "2026-01-26",   # 1.25.(일)
            "간이과세자 확정신고·납부": "2026-01-26",
            "사업장현황신고 (면세사업자)": "2026-02-10",
            "종합소득세 확정신고·납부": "2026-06-01",                    # 5.31.(일)
            "개인지방소득세 확정신고·납부": "2026-06-01",
            "종합소득세 확정신고 (성실신고확인대상사업자)": "2026-06-30",
            "지급명세서 제출 (사업소득·근로소득)": "2026-03-10",
            "지급명세서 제출 (기타소득 등)": "2026-03-03",             # 2.28.(토) → 3.1.(일, 3ㆍ1절) → 3.2.(월, 대체공휴일) → 3.3.(화)
            "원천세 반기납부 (상반기분)": "2025-07-10",
            "원천세 반기납부 (하반기분)": "2026-01-12",                 # 1.10.(토)
        }
        for name, day in want.items():
            self.assertEqual(self.rows[name]["기한"].isoformat(), day, name)

    def test_nts_manual_deadline(self):
        # 국세청 「2025.2기 확정 부가가치세 신고안내 매뉴얼」: "1.26.(신고마감일)"
        book = (ROOT / "reference" / "nts" / "책자" / "부가가치세_신고안내매뉴얼_2025-2기확정.md").read_text(encoding="utf-8")
        self.assertIn("1.26.(신고마감일)", book)
        self.assertEqual(self.rows["부가가치세 2기 확정신고·납부 (일반과세자)"]["기한"], dt.date(2026, 1, 26))

    def test_substitute_holidays(self):
        H = R["공휴일"]
        h2025 = D.solar_holidays(H, 2025)
        self.assertEqual(h2025[dt.date(2025, 3, 3)], "3ㆍ1절 대체공휴일")        # 3.1.(토)
        self.assertNotIn(dt.date(2025, 7, 17), h2025)                              # 2025년 제헌절은 공휴일 아님
        h2026 = D.solar_holidays(H, 2026)
        self.assertEqual(h2026[dt.date(2026, 7, 17)], "제헌절")                    # 2026.5.11. 개정 후 공휴일
        self.assertEqual(h2026[dt.date(2026, 8, 17)], "광복절 대체공휴일")        # 8.15.(토)
        self.assertNotIn(dt.date(2026, 6, 8), h2026)                               # 현충일 6.6.(토)은 대체 없음
        self.assertEqual(D.is_off(dt.date(2026, 5, 1), H, {}), "노동절")

    def test_rolls_over_holiday(self):
        # 2026-10-09(금) 한글날이 기한이면 다음 비공휴일(10.12. 월)로
        H, cache, day = R["공휴일"], {}, dt.date(2026, 10, 9)
        while D.is_off(day, H, cache):
            day += dt.timedelta(days=1)
        self.assertEqual(day, dt.date(2026, 10, 12))


if __name__ == "__main__":
    unittest.main()
