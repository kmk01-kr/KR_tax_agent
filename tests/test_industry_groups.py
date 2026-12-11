"""업종코드 → 법령상 업종 구분(장부·단순경비율 그룹, 간이과세 업종키·배제) 판정 검증.

1) 규칙의 KSIC 코드 이름이 연계표(reference/ksic)와 같은지
2) 대분류 → 그룹 배정이 법령 조문 문구(시행령 제208조⑤, 제143조④, 부가가치세법 시행령 제111조②·제109조②)와 맞는지
3) 대표 업종코드 판정 (국세청 책자 적용례 포함)
"""

import csv
import io
import json
import re
import sys
import unittest
from collections import Counter

from lawtext import ROOT, article, box_rows, paragraph

sys.path.insert(0, str(ROOT / "tools"))

from taxcalc.industry_groups import classify  # noqa: E402

Y = 2025
R = json.loads((ROOT / "reference" / "rules" / f"{Y}.json").read_text(encoding="utf-8"))
RULE = R["업종판정"]
V = R["법령버전"]


def nows(s: str) -> str:
    return re.sub(r"[\s,ㆍ･·\"'「」]", "", s)


def law(name: str, no: str, mark: str | None = None) -> str:
    a = article(name, V[name], no)
    return paragraph(a, mark) if mark else a


class RuleKsicNames(unittest.TestCase):
    """규칙에 적은 KSIC 코드와 이름이 연계표와 일치해야 한다 (코드를 잘못 기억해 적는 실수 방지)"""

    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(io.StringIO((ROOT / "reference" / "ksic" / "업종코드_KSIC11.csv").read_text(encoding="utf-8"))))

    def names_at(self, prefix: str) -> set[str]:
        if prefix.isalpha():
            return {r["대분류명"] for r in self.rows if r["대분류"] == prefix}
        col = {2: "중분류", 3: "소분류", 4: "세분류", 5: "KSIC11"}[len(prefix)]
        name = {2: "중분류명", 3: "소분류명", 4: "세분류명", 5: "세세분류명"}[len(prefix)]
        return {r[name] for r in self.rows if r[col] == prefix}

    def test_all_rules(self):
        rules = RULE["장부그룹"]["예외"] + RULE["간이과세"]["예외"] + RULE["간이과세"]["배제"]
        for rule in rules:
            with self.subTest(rule["KSIC"]):
                names = self.names_at(rule["KSIC"])
                self.assertTrue(names, f"KSIC {rule['KSIC']} 가 연계표에 없음")
                self.assertIn(nows(rule["KSIC명"]), {nows(n) for n in names})


class GroupsFollowLawText(unittest.TestCase):
    """대분류 배정이 조문 문구와 맞는지. 각 대분류의 법령 문구가 배정한 목(가·나·다)에 있어야 한다."""

    # KSIC 대분류 → 시행령 제208조⑤2호에 쓰인 문구
    PHRASE = {"A": "농업ㆍ임업 및 어업", "B": "광업", "G": "도매 및 소매업", "C": "제조업", "I": "숙박 및 음식점업",
              "D": "전기ㆍ가스ㆍ증기 및 공기조절 공급업", "E": "수도ㆍ하수ㆍ폐기물처리ㆍ원료재생업", "F": "건설업",
              "H": "운수업 및 창고업", "J": "정보통신업", "K": "금융 및 보험업", "L": "부동산업",
              "M": "전문ㆍ과학 및 기술서비스업", "N": "사업시설관리ㆍ사업지원 및 임대서비스업", "P": "교육서비스업",
              "Q": "보건업 및 사회복지서비스업", "R": "예술ㆍ스포츠 및 여가 관련 서비스업", "S": "협회 및 단체",
              "T": "가구내 고용활동"}

    def mok(self, text: str) -> dict[str, str]:
        return {g: re.search(rf"^{g}\. (.*)$", text, re.M).group(1) for g in "가나다"}

    def test_book_groups(self):
        m = self.mok(law("소득세법 시행령", "208", "⑤"))
        for sec, phrase in self.PHRASE.items():
            with self.subTest(sec):
                g = RULE["장부그룹"]["대분류"][sec]
                self.assertIn(nows(phrase), nows(m[g]), f"{sec} '{phrase}'가 {g}목에 없음")
        # 가목: '그 밖에 나목 및 다목에 해당되지 아니하는 사업' → O, U 도 가
        self.assertIn("그밖에나목및다목에해당되지아니하는사업", nows(m["가"]))
        self.assertEqual({RULE["장부그룹"]["대분류"][s] for s in "OU"}, {"가"})

    def test_book_exceptions_in_law(self):
        t = nows(law("소득세법 시행령", "208", "⑤"))
        for phrase in ("도매및소매업(상품중개업을제외한다)", "상품중개업", "건설업(비주거용건물건설업은제외한다)",
                       "부동산개발및공급업(주거용건물개발및공급업에한정한다)", "제122조제1항에따른부동산매매업"):
            self.assertIn(phrase, t)
        t = nows(law("소득세법 시행령", "122", "①"))
        self.assertIn("비주거용건물건설업(건물을자영건설하여판매하는경우만해당한다)과부동산개발및공급업", t)
        self.assertIn("주거용건물개발및공급업(구입한주거용건물을재판매하는경우는제외한다", t)

    def test_personal_service_rule(self):
        t = nows(law("소득세법 시행령", "143", "④"))
        self.assertIn("수리및기타개인서비스업(부가가치세법시행령제42조제1호에따른인적용역만해당한다)", t)
        h = RULE["장부그룹"]["인적용역"]
        self.assertEqual((h["단순경비율그룹"], h["장부그룹"]), ("나", "다"))
        # 940*** 업종코드의 업태는 모두 '협회 및 단체, 수리 및 기타 개인서비스업'이어야 이 규칙이 성립한다
        rates = csv.DictReader(io.StringIO((ROOT / R["경비율"]).read_text(encoding="utf-8")))
        self.assertEqual({r["업태명"] for r in rates if r["업종코드"].startswith("940")},
                         {"협회 및 단체, 수리 및 기타 개인서비스업"})

    def test_vat_keys_follow_111(self):
        # 표 칸 안 줄바꿈이 단어를 끊으므로(예: '정 / 보통신업') 행 단위로 합친 뒤 비교
        t = "".join(nows(c) for row in box_rows(law("부가가치세법 시행령", "111", "②")) for c in row)
        for phrase in ("소매업재생용재료수집및판매업음식점업", "소화물전문운송업", "숙박업",
                       "운수및창고업(소화물전문운송업은제외한다)", "정보통신업",
                       "전문과학및기술서비스업(인물사진및행사용영상촬영업은제외한다)", "부동산관련서비스업", "부동산임대업",
                       "그밖의서비스업"):
            self.assertIn(phrase, t)

    # KSIC 대분류 → 제111조② 표에 쓰인 문구 (대분류 배정이 표의 해당 행과 같은 부가가치율이어야 한다)
    VAT_PHRASE = {"A": "농업ㆍ임업 및 어업", "C": "제조업", "F": "건설업", "H": "운수 및 창고업", "J": "정보통신업",
                  "K": "금융 및 보험 관련 서비스업", "M": "전문ㆍ과학 및 기술서비스업", "N": "사업시설관리ㆍ사업지원 및 임대서비스업",
                  "P": "그 밖의 서비스업", "Q": "그 밖의 서비스업", "R": "그 밖의 서비스업", "S": "그 밖의 서비스업",
                  "T": "그 밖의 서비스업", "E": "그 밖의 서비스업"}

    def test_vat_section_keys_match_111_rows(self):
        rows = [(nows(n), int(re.match(r"(\d+)퍼센트", p).group(1)) / 100)
                for n, p in box_rows(law("부가가치세법 시행령", "111", "②"))[1:]]
        rates = R["간이과세_부가가치율"]
        for sec, key in RULE["간이과세"]["대분류"].items():
            with self.subTest(sec):
                phrase = nows(self.VAT_PHRASE[sec])
                hit = [rate for name, rate in rows if phrase in name]
                self.assertEqual(len(hit), 1, f"{sec} '{phrase}'가 표에서 한 행에만 있어야 함")
                self.assertAlmostEqual(rates[key]["값"], hit[0], msg=f"{sec} → {key}")
        for ex in RULE["간이과세"]["예외"]:
            if ex["업종키"] in rates:
                with self.subTest(ex["KSIC"]):
                    self.assertIn(ex["업종키"], rates)

    def test_vat_exclusions_follow_109(self):
        t = nows(law("부가가치세법 시행령", "109", "②"))
        for phrase in ("1.광업", "2.제조업", "3.도매업(소매업을겸영하는경우를포함하되재생용재료수집및판매업은제외한다)및상품중개업",
                       "4.부동산매매업", "12.전기가스증기및수도사업", "13.건설업", "14.전문과학기술서비스업사업시설관리사업지원및임대서비스업"):
            self.assertIn(phrase, t)

    def test_classification_basis(self):
        self.assertIn("한국표준산업분류에따르", nows(law("소득세법", "19", "③")))
        self.assertIn("해당과세기간개시일현재의한국표준산업분류에따른다", nows(law("부가가치세법 시행령", "4", "①")))


class Samples(unittest.TestCase):
    def check(self, code, book=None, simple=None, vat=None, excluded=False, confirm=False):
        c = classify(code, Y)
        if book is not None:
            self.assertEqual(c.장부그룹.값, book, code)
        if simple is not None:
            self.assertEqual(c.단순경비율그룹.값, simple, code)
        if vat is not None:
            self.assertEqual(c.간이업종키.값, vat, code)
        self.assertEqual(c.간이배제확정, excluded, code)
        if confirm:
            self.assertTrue(c.장부그룹.확인 or c.간이업종키.확인, code)
        return c

    def test_convenience_store(self):
        self.check("521992", "가", "가", "소매음식")

    def test_korean_restaurant_booklet(self):
        # 「2026 세금절약 가이드 I」 p.151 적용례: 한식점은 단순경비율 기준 3,600만원(나목) 대상
        self.check("552101", "나", "나", "소매음식")
        self.assertEqual(R["단순경비율_적용대상_직전연도수입"]["나"], 36_000_000)

    def test_software_business(self):
        self.check("722000", "나", "나", "건설운수정보통신")  # 응용 소프트웨어 개발(J 정보통신업): 장부 나목, 부가가치율 30%

    def test_software_freelancer(self):
        c = self.check("940926", "다", "나", confirm=True)
        self.assertTrue(any("면세" in x for x in c.안내))

    def test_store_rental(self):
        c = self.check("701201", "다", "다", "금융전문부동산")
        self.assertTrue(any("4,800만원" in x for x in c.간이배제))

    def test_wholesale_excluded(self):
        self.check("511119", "나", "나", excluded=True)  # 상품대리 = 상품중개업: 장부 나목, 간이과세 배제

    def test_real_estate_trade(self):
        # 703011: 주거용 건물 개발·분양(시행령 제122조① 부동산매매업에서 제외 → 나목) + 구입 주택 재판매(부동산매매업 → 가목)가
        # 한 업종코드에 섞여 있다 → 나목으로 판정하되 재판매면 가목이라는 확인을 띄워야 한다
        c = self.check("703011", "나", "나", excluded=True, confirm=True)
        self.assertTrue(any("재판매" in x for x in c.장부그룹.확인))
        self.check("703021", "가", "가", excluded=True)  # 비주거용 건물 신축판매 = 부동산매매업

    def test_residential_development(self):
        self.check("451102", "나", "나", excluded=True, confirm=True)

    def test_car_retail_vs_wholesale(self):
        self.check("501201", vat="소매음식", confirm=True)
        self.check("501101", excluded=True, confirm=True)

    def test_mixed_codes_are_not_guessed(self):
        self.assertIsNone(classify("525105", Y).장부그룹.값)       # 해외직구대행: 상품중개(나)·소매(가)
        self.assertIsNone(classify("940909", Y).간이업종키.값)     # 컴퓨터프로그래머 등: 여러 업종

    def test_business_type_mismatch_flagged(self):
        c = classify("381006", Y)  # 소사장제(포장 및 충전): 업태 제조업, KSIC 75994 포장 및 충전업
        self.assertTrue(any("[업태-KSIC 불일치]" in x for x in c.장부그룹.확인))


class EnforcementRuleAndNotice(unittest.TestCase):
    """부가가치세법 시행규칙 제71조(간이과세 가능 예외·과세유흥·부동산임대)와 국세청 「간이과세 배제기준」 고시"""

    NOTICE = next((ROOT / "reference" / "law" / "간이과세배제기준").glob("*호.md"))
    TABLES = next((ROOT / "reference" / "law" / "간이과세배제기준").glob("*_별표.md"))

    def test_rule71_items(self):
        t = law("부가가치세법 시행규칙", "71")
        for mark, items in (("①", ["1. 과자점업", "2. 도정업, 제분업 및 떡류 제조업 중 떡방앗간", "3. 양복점업", "4. 양장점업", "5. 양화점업"]),
                            ("④", ["1. 도배, 실내 장식 및 내장 목공사업", "2. 배관 및 냉ㆍ난방 공사업"]),
                            ("⑤", ["1. 개인 및 가정용품 임대업", "2. 인물사진 및 행사용 영상 촬영업", "3. 복사업"])):
            p = paragraph(t, mark)
            for it in items:
                self.assertIn(it, p, f"제71조{mark} {it}")
        self.assertIn("과세유흥장소를 경영하는 사업", paragraph(t, "②"))
        self.assertIn("부동산임대사업장을 경영하는 사업으로서 국세청장이 정하여 고시하는 규모 이상", paragraph(t, "③"))

    def test_exception_codes_named_correctly(self):
        rates = {r["업종코드"]: r for r in csv.DictReader(io.StringIO((ROOT / R["경비율"]).read_text(encoding="utf-8")))}
        ksic = list(csv.DictReader(io.StringIO((ROOT / "reference" / "ksic" / "업종코드_KSIC11.csv").read_text(encoding="utf-8"))))
        level = {3: "소분류명", 5: "세세분류명"}
        col = {3: "소분류", 5: "KSIC11"}
        for e in RULE["간이과세"]["배제예외"]:
            with self.subTest(e):
                if "업종코드" in e:
                    self.assertEqual(rates[e["업종코드"]]["고시업종명"], e["업종명"])
                elif e.get("연계표없음"):
                    self.assertFalse(any(r["KSIC11"] == e["KSIC"] for r in ksic), "연계표에 있는데 '연계표없음' 표시")
                else:
                    n = len(e["KSIC"])
                    self.assertIn(nows(e["KSIC명"]), {nows(r[level[n]]) for r in ksic if r[col[n]] == e["KSIC"]})

    def test_gosi_exceptions_match_notices(self):
        """국세청 고시(제2024-25호·제2024-26호) 별표의 업종이 규칙 배제예외에 그대로 있는지"""
        biz = (ROOT / "reference/law/간이과세를적용받을수있는사업고시/2024-08-23_고시제2024-26호_별표.md").read_text(encoding="utf-8")
        codes = re.findall(r"^\d{5}\s*│(\d{6})\s*│", biz, re.M)
        self.assertEqual(len(codes), 8)
        mfg = (ROOT / "reference/law/간이과세를적용받을수있는제조업고시/2024-08-23_고시제2024-25호_별표.md").read_text(encoding="utf-8")
        k5 = re.findall(r"│(\d{5})\s*│", mfg)
        self.assertEqual(len(k5), 22)
        ex = RULE["간이과세"]["배제예외"]
        self.assertEqual(sorted(e["업종코드"] for e in ex if "제2024-26호" in e["근거"]), sorted(codes))
        self.assertEqual(sorted(e["KSIC"] for e in ex if "제2024-25호" in e["근거"]), sorted(k5))
        c = classify("452101", Y)
        self.assertEqual(c.간이배제, [])
        self.assertTrue(any("간이과세 가능 업종" in a and "제2024-26호" in a for a in c.안내), c.안내)
        c = classify("452103", Y) if False else None

    def test_notice_region_and_codes(self):
        J = RULE["간이과세"]["종목기준"]
        t = self.NOTICE.read_text(encoding="utf-8")
        self.assertIn("제4조(종목기준)", t)
        for part in ("서울특별시 및 광역시(읍ㆍ면 지역 제외)", "수원시", "평택시"):
            self.assertIn(part, t)
            self.assertIn(part, J["지역"])
        b = self.TABLES.read_text(encoding="utf-8")
        b3 = b[b.index("## [별표 3]"):b.index("## [별표 4]")]
        self.assertEqual(sorted(set(re.findall(r"(?<!\d)(\d{6})(?!\d)", b3))), J["업종코드"])
        # 조건은 해당 코드의 칸 바로 아래 몇 줄 안에 적혀 있어야 한다
        lines = b3.split("\n")
        for code, cond in J["조건"].items():
            with self.subTest(code):
                i = next(k for k, ln in enumerate(lines) if code in ln)
                # 표는 '┃'로 왼쪽·오른쪽 절반이 나뉘고 같은 줄에 번갈아 적혀 있다 → 코드가 있는 절반만 모은다
                cut = lambda ln: re.split(r"[┃┨┠╂]", ln)  # noqa: E731  (구분선 줄은 가운데 경계가 ┨·┠·╂)
                half = next(h for h, part in enumerate(cut(lines[i])) if code in part)
                parts = [cut(ln)[half] for ln in lines[max(0, i - 2):i + 4] if len(cut(ln)) > half]
                near = re.sub(r"[─-╿]", "", nows("".join(parts)))  # 표 테두리 문자 제거
                near = near.replace(code, "")  # 종목명 칸과 같은 줄에 있는 이 코드 번호를 지운다
                self.assertIn(nows(re.sub(r"사업장면적\s*", "사업장면적", cond)).replace("은제외", ""), near)

    def test_samples(self):
        for code in ("452105", "452104", "154802", "749909", "749400", "713001"):
            with self.subTest(code):
                c = classify(code, Y)
                self.assertTrue(any("간이과세 가능 업종" in n for n in c.안내))
                self.assertFalse(any("배제 원칙" in x for x in c.간이배제))
        c = classify("749901", Y)  # 속기사: 같은 KSIC 75911이지만 '복사업'이 아님 → 배제 원칙 유지
        self.assertTrue(any("배제 원칙" in x for x in c.간이배제))
        self.assertTrue(any("50㎡ 미만은 제외" in x for x in classify("552107", Y).간이배제))
        self.assertTrue(any("330㎡ 이상" in x for x in classify("930902", Y).간이배제))
        self.assertTrue(any("종목기준" in x or "별표 3" in x for x in classify("521992", Y).간이배제))
        self.assertFalse(any("별표 3" in x for x in classify("552101", Y).간이배제))  # 한식 음식점은 종목기준에 없음


class PersonalServiceExemption(unittest.TestCase):
    """인적용역 면세 체크리스트 ↔ 부가가치세법 제26조①15호, 시행령 제42조, 시행규칙 제29조, 집행기준 26-42-1"""

    P = R["인적용역면세"]

    def test_law_items(self):
        self.assertIn("15. 저술가ㆍ작곡가나 그 밖의 자가 직업상 제공하는 인적(人的) 용역", law("부가가치세법", "26", "①"))
        t = law("부가가치세법 시행령", "42")
        self.assertIn("개인이 기획재정부령으로 정하는 물적 시설 없이 근로자를 고용", t)
        self.assertIn("독립된 자격으로 용역을 공급하고 대가를 받는", t)
        for mok, text in self.P["1호_목"].items():
            with self.subTest(mok):
                self.assertIn(f"{mok}. {text}", t)
        self.assertEqual(list(self.P["1호_목"]), list("가나다라마바사아자차카타파"))
        self.assertIn("계속적ㆍ반복적으로 사업에만 이용되는 건축물ㆍ기계장치 등의 사업설비(임차한 것을 포함한다)",
                      law("부가가치세법 시행규칙", "29"))

    def test_interpretation_from_exec_standard(self):
        t = nows((ROOT / "reference" / "nts" / "집행기준" / "부가가치세_2024.md").read_text(encoding="utf-8"))
        self.assertIn(nows("인적용역의 실현에 있어 보조적 수단에 불과한 것이라면 물적시설을 갖춘 것으로 보지 아니한다"), t)
        self.assertIn(nows("보조역할만 수행하는 업무보조원을 고용한 경우는 포함한다"), t)
        self.assertIn("보조적 수단", self.P["요건_1호"][1])
        self.assertIn("업무보조원", self.P["요건_1호"][2])

    def test_lookup_prints_checklist(self):
        import subprocess
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "industry.py"), "940926"],
                             capture_output=True, text=True, encoding="utf-8").stdout
        self.assertIn("면세 인적용역 체크리스트", out)
        self.assertIn("사업장현황신고", out)


class Population(unittest.TestCase):
    def test_all_2025_codes(self):
        rates = list(csv.DictReader(io.StringIO((ROOT / R["경비율"]).read_text(encoding="utf-8"))))
        st = Counter()
        for r in rates:
            c = classify(r["업종코드"], Y)
            st["장부_값"] += bool(c.장부그룹.값)
            st["간이_판정"] += bool(c.간이배제확정 or c.간이업종키.값)
            st["업태불일치"] += any("[업태-KSIC 불일치]" in x for x in c.장부그룹.확인)
        n = len(rates)
        self.assertGreaterEqual(st["장부_값"] / n, 0.99)
        self.assertGreaterEqual(st["간이_판정"] / n, 0.99)
        self.assertLessEqual(st["업태불일치"], 5)


if __name__ == "__main__":
    unittest.main()
