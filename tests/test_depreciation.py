"""감가상각(taxcalc.depreciation)·수도권 권역(region.py) 테스트. 규칙 값은 법령 원문(소득세법 시행령, 법인세법 시행규칙 별표 4·5, 수도권정비계획법 시행령 별표 1)과 대조한다."""

import datetime as dt
import re
import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import law  # noqa: E402
import region  # noqa: E402
from taxcalc.common import RULES_DIR, rules  # noqa: E402

YEARS = [int(p.stem) for p in sorted(RULES_DIR.glob("*.json")) if "감가상각" in rules(int(p.stem))]


def run(*argv):
    return calc.checked(calc.build_parser().parse_args(["depreciation", *argv]), calc.run)


def art(R, name, no):
    return law.article(name, R["법령버전"][name], no)


class AgainstLaw(unittest.TestCase):
    def test_every_year_has_the_rule(self):
        self.assertTrue({2023, 2024, 2025, 2026}.issubset(set(YEARS)))

    def test_rates_match_annex_4(self):
        for y in YEARS:
            with self.subTest(귀속연도=y):
                R = rules(y)
                t = (ROOT / "reference" / "law" / "법인세법시행규칙" / f"{R['법령버전']['법인세법 시행규칙']}_별표.md").read_text(encoding="utf-8")
                t = t[t.index("[별표 4]"):t.index("[별표 5]")]
                for n, v in R["감가상각"]["상각률"].items():
                    a, b = round(v["정액법"] * 1000), round(v["정률법"] * 1000)
                    self.assertRegex(t, rf"┃\s*{n}\s*│\s*{a:03d}\s*│\s*{b:03d}\s*┃", f"내용연수 {n}년")

    def test_useful_life_matches_annex_5(self):
        for y in YEARS:
            with self.subTest(귀속연도=y):
                R = rules(y)
                t = (ROOT / "reference" / "law" / "법인세법시행규칙" / f"{R['법령버전']['법인세법 시행규칙']}_별표.md").read_text(encoding="utf-8")
                body = t[t.index("[별표 5]"):t.index("[별표 6]")].replace("┃", "│").replace("~", "∼")   # 판마다 표 테두리·물결표가 다르다
                rows = [ln.strip("│").split("│") for ln in body.splitlines() if ln.startswith("│") and ln.count("│") == 4]
                life_col = "".join(c[1].strip() for c in rows)           # 둘째 칸: 기준내용연수 및 내용연수범위
                asset_col = "".join(c[2].strip() for c in rows).replace(" ", "")
                for g in R["감가상각"]["기준내용연수"].values():
                    self.assertIn(f"{g['연수']}년({g['하한']}년∼{g['상한']}년)", life_col)
                self.assertIn("기구", asset_col)
                self.assertIn("비품", asset_col)
                self.assertEqual("금형" in asset_col, "금형" in R["감가상각"]["기준내용연수"]["구분1"]["자산"])

    def test_decree_wording(self):
        for y in YEARS:
            with self.subTest(귀속연도=y):
                R, D = rules(y), rules(y)["감가상각"]
                self.assertIn(f"거래단위별로 {D['즉시상각_거래단위_이하'] // 10000}만원 이하", art(R, "소득세법 시행령", "67조"))
                self.assertIn("개인용 컴퓨터(그 주변기기를 포함한다)", art(R, "소득세법 시행령", "67조"))
                self.assertIn("전화기(휴대용 전화기를 포함한다)", art(R, "소득세법 시행령", "67조"))
                self.assertIn(f"100분의 {round(D['정률법_잔존가액_비율'] * 100)}", art(R, "소득세법 시행령", "71조"))
                self.assertIn(f"100분의 {round(D['내용연수범위_가감비율'] * 100)}를 가감", art(R, "소득세법 시행령", "63조"))
                self.assertIn("1월 미만의 일수는 1월로", art(R, "소득세법 시행령", "62조"))
                d64 = art(R, "소득세법 시행령", "64조")
                self.assertIn("제1항제1호의 자산에 대하여는 정액법", d64)
                self.assertIn("제1항제2호의 자산에 대하여는 정률법", d64)
                self.assertIn("「법인세법 시행규칙」 제15조를 준용", art(R, "소득세법 시행규칙", "32조"))


class Calculation(unittest.TestCase):
    def test_laptop_can_be_expensed_at_once(self):
        # 250만원 노트북: 개인용 컴퓨터는 금액과 관계없이 사용한 해 즉시상각 가능 (시행령 제67조⑦4호)
        r = run("--year", "2026", "--cost", "2500000", "--start", "2026-03-10", "--asset", "노트북")
        self.assertEqual(r.values["즉시상각"], 2_500_000)
        self.assertEqual(r.values["상각범위액"], int(2_500_000 * 0.451 * 10 / 12))   # 나눠 상각하면 3~12월 10개월, 정률법 5년
        self.assertNotIn("즉시상각", run("--year", "2026", "--cost", "2500000", "--start", "2026-03-10", "--asset", "비품").values)

    def test_one_million_rule_and_its_exceptions(self):
        self.assertEqual(run("--year", "2026", "--cost", "1000000", "--start", "2026-05-01").values["즉시상각"], 1_000_000)
        self.assertNotIn("즉시상각", run("--year", "2026", "--cost", "1000001", "--start", "2026-05-01").values)
        self.assertNotIn("즉시상각", run("--year", "2026", "--cost", "900000", "--start", "2026-05-01", "--startup-purchase").values)

    def test_straight_line_and_declining_balance_schedules(self):
        # 정액법 5년: 1,200,000 × 0.2 = 240,000 / 년, 7월 취득이면 첫해 6/12
        self.assertEqual(run("--year", "2026", "--cost", "1200000", "--start", "2026-07-15", "--method", "정액법").values["상각범위액"], 120_000)
        self.assertEqual(run("--year", "2027", "--cost", "1200000", "--start", "2026-07-15", "--method", "정액법").values["상각범위액"], 240_000)
        # 정률법 4년(0.528), 1,000만원, 2023.1.1.: 528만 → 222.9만 → 105.2만 → 미상각잔액이 5% 이하가 되는 2026년에 잔액 전부 (시행령 제71조)
        v = [run("--year", str(y), "--cost", "10000000", "--start", "2023-01-01", "--life", "4").values for y in (2023, 2024, 2025, 2026, 2027)]
        self.assertEqual(v[0]["상각범위액"], 5_280_000)
        self.assertEqual(v[1]["상각범위액"], int(4_720_000 * 0.528))
        self.assertEqual(v[3]["미상각잔액"], 0)
        self.assertEqual(v[4]["상각범위액"], 0)
        self.assertEqual(sum(x["상각범위액"] for x in v), 10_000_000)

    def test_invalid_inputs(self):
        for argv in (["--life", "8"], ["--asset", "건물_일반", "--method", "정률법"], ["--asset", "기타"], ["--start", "2027-01-01"], ["--cost", "0"]):
            base = {"--year": "2026", "--cost": "5000000", "--start": "2026-01-01"}
            for i in range(0, len(argv), 2):
                base[argv[i]] = argv[i + 1]
            with self.assertRaises(SystemExit, msg=argv):
                run(*[x for kv in base.items() for x in kv])
        self.assertEqual(run("--year", "2026", "--cost", "5000000", "--start", "2026-01-01", "--asset", "기타", "--life", "8").values["상각범위액"], int(5_000_000 * 0.313))


class Region(unittest.TestCase):
    def test_zones_from_annex_1(self):
        cases = {"수원시": "과밀억제권역", "경기 수원시 영통구": "과밀억제권역", "서울 강남구": "과밀억제권역", "인천 남동구": "과밀억제권역",
                 "인천 강화군": "성장관리권역", "인천 서구 당하동": "성장관리권역", "용인시 풍덕천동": "성장관리권역", "용인시 포곡읍": "자연보전권역",
                 "남양주시 호평동": "과밀억제권역", "남양주시 화도읍": "자연보전권역", "양주시": "성장관리권역", "가평군": "자연보전권역",
                 "경기 광주시": "자연보전권역", "부산 해운대구": "수도권 아님", "광주광역시": "수도권 아님"}
        for q, z in cases.items():
            self.assertEqual(region.judge(q)["권역"], z, q)
        for q in ("용인시", "남양주시", "시흥시 정왕동", "광주시"):
            self.assertEqual(region.judge(q)["권역"], "확인 필요", q)
        self.assertEqual(region.judge("수원시")["startup_area"], "수도권과밀억제권역")
        self.assertEqual(region.judge("양주시")["startup_area"], "수도권_그외")
        self.assertEqual(region.judge("부산")["startup_area"], "수도권외")

    def test_population_decline_notice(self):
        # 행정안전부 고시 제2024-15호(89개, 2023.7.1. 적용)·제2026-61호(92개, 2026.10.20. 시행) 첨부 표 전사본
        ns = region.decline_notices()
        self.assertEqual([(s.isoformat(), n, sum(len(v) for v in t.values())) for s, n, t in ns],
                         [("2023-07-01", "제2024-15호", 89), ("2026-10-20", "제2026-61호", 92)])
        on = dt.date(2026, 11, 1)
        for q in ("인천 강화군", "인천 옹진군", "가평군", "연천군", "동두천시"):
            self.assertEqual(region.judge(q, on)["startup_area"], "수도권_인구감소지역", q)
        for q in ("양주시", "인천 서구 당하동", "용인시 포곡읍", "이천시"):
            self.assertEqual(region.judge(q, on)["startup_area"], "수도권_그외", q)
        self.assertEqual(region.judge("동두천시", dt.date(2026, 3, 1))["startup_area"], "수도권_그외")   # 제2026-61호 시행 전
        self.assertEqual(region.judge("가평군", dt.date(2026, 3, 1))["startup_area"], "수도권_인구감소지역")
        self.assertEqual(region.judge("수원시", on)["startup_area"], "수도권과밀억제권역")
        self.assertIn("구분하지 않습니다", region.judge("가평군", dt.date(2025, 6, 1))["설명"])
        # API 수집본에는 표가 그림뿐이라(아래) 첨부 PDF 전사본을 쓴다 — 개수는 위에서 고시의 '(89개)'·'(92개)'와 대조했다
        raw = (ROOT / "reference" / "law" / "인구감소지역및인구감소관심지역지정고시" / "2026-10-20_고시제2026-61호.md").read_text(encoding="utf-8")
        self.assertIn("[표·산식 이미지", raw)

    def test_table_parsed_completely(self):
        _, rows = region.table()
        self.assertEqual(sum(1 for z, _, _ in rows if z == "과밀억제권역"), 16)
        self.assertEqual(sum(1 for z, _, _ in rows if z == "성장관리권역"), 15)
        self.assertEqual(sum(1 for z, _, _ in rows if z == "자연보전권역"), 8)
        choices = next(a for a in calc.build_parser()._subparsers._group_actions[0].choices["income"]._actions if a.dest == "startup_area").choices
        self.assertTrue({"수도권과밀억제권역", "수도권_그외", "수도권외"}.issubset(set(choices)))


if __name__ == "__main__":
    unittest.main()
