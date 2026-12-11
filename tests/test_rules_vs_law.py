"""reference/rules/<연도>.json 의 모든 값이 법령 원문(reference/law/)과 일치하는지 검증한다.

규칙 파일을 고치거나 새 귀속연도 규칙을 만들면 반드시 이 테스트를 통과해야 한다.
"""

import csv
import io
import json
import re
import sys
import unittest

from lawtext import ROOT, article, box_rows, kr, law_text, paragraph

def won_kr(n: int) -> str:
    """10000 → '1만원', 5000 → '5천원' (법령 문언 표기)"""
    return f"{n // 10000}만원" if n >= 10000 else f"{n // 1000}천원"


def nows_(s: str) -> str:
    return re.sub(r"[\s,ㆍ･·]", "", s)


import os
YEARS = sorted(int(p.stem) for p in (ROOT / "reference" / "rules").glob("*.json"))
if os.environ.get("RULE_YEARS"):  # 디버깅: RULE_YEARS=2024 python -m unittest test_rules_vs_law
    YEARS = [int(y) for y in os.environ["RULE_YEARS"].split(",")]


def load(year: int) -> dict:
    return json.loads((ROOT / "reference" / "rules" / f"{year}.json").read_text(encoding="utf-8"))


class RulesVsLaw(unittest.TestCase):
    def each(self):
        # 제너레이터 안의 subTest는 소비자 쪽 실패를 잡지 못하고 GeneratorExit만 삼키므로 쓰지 않는다.
        # 연도별로 보려면 RULE_YEARS=2024 처럼 환경변수로 제한한다.
        for y in YEARS:
            R = load(y)
            self.current_year = y
            yield R, (lambda name, no, R=R: article(name, R["법령버전"][name], no))

    # ── 종합소득세 ────────────────────────────────────────────
    def _bracket_table(self, text: str, unit: str) -> list[tuple[int, int, float]]:
        """세율 상자 표 → [(초과, 누적세액, 세율)]. unit: '퍼센트' 또는 '1천분의'"""
        rows = box_rows(text)[1:]  # 머리글 제외
        rate = (lambda s: int(s) / 100) if unit == "퍼센트" else (lambda s: int(s) / 1000)
        pat = r"(\d+)퍼센트" if unit == "퍼센트" else r"1천분의 (\d+)"
        out = []
        for band, formula in rows:
            r = rate(re.search(pat, formula).group(1))
            if "초과" not in band:
                self.assertIn("과세표준의", formula)
                out.append((0, 0, r))
                continue
            over = kr(re.match(r"(\S+) 초과", band).group(1))
            m = re.match(r"(\S+) \+ \((\S+)을 초과하는", formula)
            self.assertIsNotNone(m, f"세율표 산식 형식이 바뀌었습니다: {formula}")
            self.assertEqual(kr(m.group(2)), over)
            out.append((over, kr(m.group(1)), r))
        return out

    def test_income_tax_brackets(self):
        for R, art in self.each():
            law = self._bracket_table(paragraph(art("소득세법", "55"), "①"), "퍼센트")
            self.assertEqual(len(law), 8, "제55조 세율표 형식이 바뀌었습니다")
            got = [(g["초과"], g["누적세액"], g["세율"]) for g in R["종합소득세율"]["구간"]]
            self.assertEqual(got, law)

    def test_brackets_are_continuous(self):
        for R, _ in self.each():
            for key in ("종합소득세율", "개인지방소득세율"):
                b = R[key]["구간"]
                for prev, cur in zip(b, b[1:]):
                    self.assertAlmostEqual(prev["누적세액"] + (cur["초과"] - prev["초과"]) * prev["세율"], cur["누적세액"],
                                           msg=f"{key} {cur['초과']} 구간 누적세액 불연속")

    def test_local_income_tax_brackets(self):
        for R, art in self.each():
            law = self._bracket_table(paragraph(art("지방세법", "92"), "①"), "1천분의")
            self.assertEqual(len(law), 8, "지방세법 제92조 세율표 형식이 바뀌었습니다")
            got = R["개인지방소득세율"]["구간"]
            self.assertEqual([(g["초과"], g["누적세액"], g["세율"]) for g in got], law)
            # 국세 누적세액 = 지방세 누적세액 × 10 (두 법령 사이 교차 확인)
            for n, l in zip(R["종합소득세율"]["구간"], got):
                self.assertEqual(n["누적세액"], l["누적세액"] * 10)

    def test_local_income_tax_credits(self):
        for R, art in self.each():
            L = R["개인지방소득세_공제감면비율"]
            t = art("지방세특례제한법", "167조의2")
            self.assertIn(f"그 공제ㆍ감면되는 금액", t)
            self.assertIn(f"의 100분의 {round(L['값'] * 100)}에 해당하는 개인지방소득세를 공제ㆍ감면한다", t)
            self.assertIn("같은 법 제104조의8제1항에 따른 세액공제는 제외한다)", t)
            y, mth, d = L["적용기한"].split("-")
            self.assertIn(f"{y}년 {int(mth)}월 {int(d)}일까지 적용함", t)
            E = R["전자신고세액공제_지방소득세"]
            t = paragraph(art("지방세특례제한법 시행령", "116조의2"), "②")
            self.assertIn(f"\"대통령령으로 정하는 금액\"이란 {E['금액'] // 1000}천원", t)

    def test_deemed_rent_rate(self):
        for R, art in self.each():
            rate = round(R["간주임대료_이자율"]["값"] * 1000)
            self.assertRegex(paragraph(art("소득세법 시행규칙", "23"), "①"), rf"\"(기획재정부령|재정경제부령)으로 정하는 이자율\"이란 연 1천분의 {rate}[을를] 말한다")
            self.assertIn(f"정기예금 이자율은 1,000분의 {rate}로 한다", art("부가가치세법 시행규칙", "47"))

    def test_housing_rent_separate(self):   # 소득세법 제14조③7호, 제64조의2①②
        for R, art in self.each():
            H = R["주택임대_분리과세"]
            self.assertIn(f"총수입금액의 합계액이 {H['분리과세_총수입금액_이하'] // 10000000}천만원 이하인 자의 주택임대소득", art("소득세법", "14"))
            text = art("소득세법", "64조의2")
            self.assertIn(f"100분의 {round(H['세율'] * 100)}를 곱하여", paragraph(text, "①"))
            p2 = paragraph(text, "②")
            self.assertIn(f"필요경비(총수입금액의 100분의 {round(H['필요경비율'] * 100)}으로 한다)", p2)
            self.assertIn(f"필요경비(총수입금액의 100분의 {round(H['필요경비율_등록임대주택'] * 100)}으로 한다)", p2)
            self.assertEqual(p2.count(f"종합소득금액이 {H['추가공제_다른종합소득금액_이하'] // 10000000}천만원 이하인 경우"), 2)
            self.assertIn(f"추가로 {H['추가공제'] // 10000}만원을 차감", p2)
            self.assertIn(f"추가로 {H['추가공제_등록임대주택'] // 10000}만원을 차감", p2)

    def test_basic_deduction(self):
        for R, art in self.each():
            self.assertIn(f"1명당 연 {R['기본공제_1인당']['값'] // 10000}만원", paragraph(art("소득세법", "50"), "①"))

    def test_withholding(self):
        for R, art in self.each():
            self.assertRegex(art("소득세법", "129"), r"3\. 원천징수대상 사업소득에 대해서는 100분의 3\.")
            self.assertEqual(R["사업소득_원천징수세율"]["값"], 0.03)
            t = paragraph(art("소득세법 시행령", "184"), "①")
            self.assertIn("「부가가치세법」 제26조제1항제5호 및 제15호에 따른 용역의 공급에서 발생하는 소득을 말한다", t)
            self.assertIn("2. 「부가가치세법 시행령」 제42조제1호바목에 따른 용역의 공급으로 발생하는 소득", t)
            self.assertIn("3. 대통령령으로 정하는 사업소득(이하 \"원천징수대상 사업소득\"이라 한다)", art("소득세법", "127"))
            self.assertIn("100분의 10에 해당하는 금액", paragraph(art("지방세법", "103조의13"), "①"))
            self.assertEqual(R["지방소득세_특별징수비율"]["값"], 0.10)

    def _groups(self, text: str) -> dict:
        out = {}
        for g in "가나다":
            m = re.search(rf"^{g}\. .*?: (\S+원)$", text, re.M)
            self.assertIsNotNone(m, f"{g}목 금액을 찾지 못했습니다")
            out[g] = kr(m.group(1))
        return out

    def test_simple_rate_eligibility(self):
        for R, art in self.each():
            got = {k: v for k, v in R["단순경비율_적용대상_직전연도수입"].items() if k != "근거"}
            self.assertEqual(got, self._groups(paragraph(art("소득세법 시행령", "143"), "④")))

    def test_bookkeeping_threshold(self):
        for R, art in self.each():
            got = {k: v for k, v in R["간편장부대상_직전연도수입"].items() if k != "근거"}
            self.assertEqual(got, self._groups(paragraph(art("소득세법 시행령", "208"), "⑤")))

    def test_estimate_rules(self):
        for R, art in self.each():
            self.assertIn("기준경비율의 2분의 1", paragraph(art("소득세법 시행령", "143"), "③"))
            self.assertEqual(R["기준경비율_복식부기의무자_감액"]["값"], 0.5)
            t = re.sub(r"(\d)\. (\d)", r"\1.\2", art("소득세법 시행규칙", "67"))  # '2. 8' 표기 보정
            m = re.search(r"배율[”\"]이란 ([\d.]+)\(법 제160조에 따른 간편장부대상자의 경우에는 ([\d.]+)\)", t)
            self.assertIsNotNone(m)
            self.assertEqual((R["추계_배율"]["복식부기"], R["추계_배율"]["간편장부"]), (float(m.group(1)), float(m.group(2))))

    def test_bookkeeping_penalty(self):
        for R, art in self.each():
            t = art("소득세법", "81조의5")
            m = re.search(r"가산세\s*=.*?×\s*100분의\s*(\d+)", t, re.S)
            self.assertIsNotNone(m, "제81조의5 산식 형식이 바뀌었습니다")
            self.assertAlmostEqual(R["무기장가산세율"]["값"], int(m.group(1)) / 100)
            self.assertIn("대통령령으로 정하는 소규모사업자는 제외", t)
            # 제81조의5의 소규모사업자 = 시행령 제147조① → 제132조④
            self.assertIn("제81조의5", paragraph(art("소득세법 시행령", "147"), "①"))
            self.assertIn("제132조제4항", paragraph(art("소득세법 시행령", "147"), "①"))
            m = re.search(r"2\. 직전 과세기간의 사업소득의 수입금액.*?이 (\S+)에 미달하는", paragraph(art("소득세법 시행령", "132"), "④"))
            self.assertEqual(kr(m.group(1)), R["소규모사업자_직전연도수입"]["값"])

    # ── 공제·감면 ─────────────────────────────────────────────
    def test_additional_deduction(self):
        for R, art in self.each():
            t, A = paragraph(art("소득세법", "51"), "①"), R["추가공제"]
            self.assertIn(f"70세 이상인 사람(이하 \"경로우대자\"라 한다)의 경우 1명당 연 {A['경로우대_70세이상'] // 10000}만원", t)
            self.assertIn(f"장애인\"이라 한다)인 경우 1명당 연 {A['장애인'] // 10000}만원", t)
            m = re.search(r"종합소득금액이 (\S+) 이하인 거주자로 한정한다\).*?연 (\d+)만원", t, re.S)
            self.assertEqual((kr(m.group(1)), int(m.group(2)) * 10000), (A["부녀자_종합소득금액_이하"], A["부녀자"]))
            m = re.search(r"6\. 해당 거주자가 배우자가 없는 사람으로서.*?연 (\d+)만원", t)
            self.assertEqual(int(m.group(1)) * 10000, A["한부모"])

    def test_yellow_umbrella(self):
        for R, art in self.each():
            t = paragraph(art("조세특례제한법", "86조의3"), "①")
            law = []
            for cond, amt in re.findall(r"사업소득금액이 (.+?)인 경우: (\S+원)", t):
                m = re.search(r"(\S+) 이하$", cond)
                law.append({"사업소득금액_이하": kr(m.group(1)) if m else None, "한도": kr(amt)})
            self.assertEqual(R["노란우산공제_한도"]["구간"], law)

    def test_child_credit(self):
        for R, art in self.each():
            t, C = art("소득세법", "59조의2"), R["자녀세액공제"]
            if "경과규정" in C:
                sup = law_text("소득세법", R["법령버전"]["소득세법"].replace(".md", "") + "_부칙")
                y = R["귀속연도"]
                self.assertIn(f"{y}년 1월 1일부터 {y}년 12월 31일까지의 과세기간분: {C['대상_나이_이상']}세 이상", sup)
            else:
                self.assertIn(f"{C['대상_나이_이상']}세 이상의 사람", t)
            self.assertIn(f"1. 1명인 경우: 연 {C['1명'] // 10000}만원", t)
            self.assertIn(f"2. 2명인 경우: 연 {C['2명'] // 10000}만원", t)
            self.assertIn(f"2명을 초과하는 1명당 연 {C['3명이상_추가1명당'] // 10000}만원", t)
            b = C["출산입양"]
            for k, label in (("첫째", "첫째인"), ("둘째", "둘째인"), ("셋째이상", "셋째 이상인")):
                self.assertIn(f"{label} 경우: 연 {b[k] // 10000}만원", t)

    def test_interim_small_amount(self):
        for R, art in self.each():
            S = R["중간예납_소액부징수"]
            self.assertIn(f"4. 제65조에 따른 중간예납세액이 {S['값'] // 10000}만원 미만인 경우", art("소득세법", "86"))

    def test_pension_account_credit(self):
        for R, art in self.each():
            t, P = paragraph(art("소득세법", "59조의3"), "①"), R["연금계좌세액공제"]
            m = re.search(r"100분의 (\d+)\[해당 과세기간에 .*?종합소득금액이 ([\d천백만억원 ]+?) 이하.*?100분의 (\d+)\]", t, re.S)
            self.assertEqual((int(m.group(1)) / 100, kr(m.group(2).replace(" ", "")), int(m.group(3)) / 100),
                             (P["공제율"], P["우대_종합소득금액_이하"], P["우대_공제율"]))
            self.assertIn(f"(근로소득만 있는 경우에는 총급여액 {P['우대_근로소득만_총급여_이하'] // 10_000_000}천 {P['우대_근로소득만_총급여_이하'] % 10_000_000 // 10000}만원 이하)", t)
            self.assertIn(f"연금저축계좌에 납입한 금액이 연 {P['연금저축_한도'] // 10000}만원을 초과", t)
            self.assertIn(f"합한 금액이 연 {P['합산_한도'] // 10000}만원을 초과", t)

    # ── 절세계좌 (2025년 귀속부터) ──────────────────────
    def _accounts(self):
        for R, art in self.each():
            if "ISA" in R:
                yield R, art

    def test_pension_isa_conversion_bonus(self):
        for R, art in self._accounts():
            t, P = paragraph(art("소득세법", "59조의3"), "④"), R["연금계좌세액공제"]
            self.assertIn(f"전환금액의 100분의 {round(P['ISA전환_추가한도_비율'] * 100)} 또는 {P['ISA전환_추가한도'] // 10000}만원", t)
            self.assertIn("개인종합자산관리계좌의 계약기간이 만료되고", paragraph(art("소득세법", "59조의3"), "③"))

    def test_pension_contribution_limit(self):
        for R, art in self._accounts():
            t, C = paragraph(art("소득세법 시행령", "40조의2"), "②"), R["연금계좌_납입한도"]
            self.assertIn(f"가. 연간 {won_kr(C['연간'])}".replace("1800만원", "1천800만원"), t)
            self.assertIn(f"총 누적금액의 합계액은 {C['주택차액등_총누적_한도'] // 10**8}억원을 한도로 한다", t)
            self.assertIn("연금수령 개시를 신청한 날", t)

    def test_pension_withdrawal_requirements(self):
        for R, art in self._accounts():
            a, W = art("소득세법 시행령", "40조의2"), R["연금수령_요건"]
            t3 = paragraph(a, "③")
            self.assertIn(f"가입자가 {W['나이_이상']}세 이후 연금계좌취급자에게 연금수령 개시를 신청한 후 인출할 것", t3)
            self.assertIn(f"연금계좌의 가입일부터 {W['가입경과_년_이상']}년이 경과된 후에 인출할 것", t3)
            # 상자 표가 분수를 두 줄 칸으로 그려서 '연금수령' / '연차)'가 갈라진다 — 조각으로 대조
            box = re.sub(r"[│\s]", "", t3)
            self.assertIn(f"×{round(W['연금수령한도']['배수'] * 100)}", box)
            self.assertIn(f"({W['연금수령한도']['분모_기준']}-연금수령", box)
            self.assertIn("100", box.split("×")[1][:40])
            t4 = paragraph(a, "④")
            self.assertIn(f"연금수령연차가 {W['연금수령한도']['미적용_연차_이상']}년 이상인 경우에는 그 계산식을 적용하지 아니한다", t4)
            self.assertIn(f"1. 2013년 3월 1일 전에 가입한 연금계좌", t4)
            self.assertIn(f"의 경우: {W['기산연차_2013년3월1일_전_가입']}년차", t4)
            self.assertIn("연금수령한도를 초과하여 인출하는 금액은 연금외수령하는 것으로 본다", paragraph(a, "⑤"))
            order = paragraph(art("소득세법 시행령", "40조의3"), "①")
            self.assertEqual(len(W["인출순서"]), 3)
            self.assertIn("1. 법 제20조의3제1항제2호 각 목에 해당하지 아니하는 금액", order)
            self.assertIn("2. 이연퇴직소득", order)

    def test_pension_income_tax(self):
        for R, art in self._accounts():
            T, t = R["연금소득_과세"], art("소득세법", "129")
            m = re.search(r"5의2\..*?(?=\n5의3\.)", t, re.S)
            rows = [r for r in box_rows(m.group(0)) if "100분의" in r[-1]]
            law = [int(re.search(r"100분의 (\d+)", r[-1]).group(1)) / 100 for r in rows]
            self.assertEqual(law, [b["세율"] for b in T["연금수령_세율_나이별"]])
            ages = [re.search(r"(\d+)세 미만", r[-2] if len(r) > 2 else r[0]) for r in rows]
            self.assertEqual([int(a.group(1)) if a else None for a in ages], [b["나이_미만"] for b in T["연금수령_세율_나이별"]])
            self.assertIn(f"종신계약에 따라 받는 연금소득에 대해서는 100분의 {round(T['종신계약_세율'] * 100)}", m.group(0))
            m = re.search(r"5의3\..*?(?=\n6\. )", t, re.S)
            tiers = re.findall(r"수령연차가 (\d+)년(?:을 초과하고 (\d+)년)?(?: (이하)|을 (초과하는))[^:]*: 연금외수령 원천징수세율의 100분의 (\d+)", m.group(0))
            law = [(int(b) if b else (int(a) if c == "이하" else None), int(p) / 100) for a, b, c, _, p in tiers]
            self.assertEqual(law, [(x["실제수령연차_이하"], x["비율"]) for x in T["이연퇴직소득_연금수령_비율"]])
            self.assertIn(f"나. 제21조제1항제18호 및 제21호에 따른 기타소득에 대해서는 100분의 {round(T['연금외수령_기타소득세율'] * 100)}", t)
            self.assertIn("21. 제20조의3제1항제2호나목 및 다목의 금액을 그 소득의 성격에도 불구하고 연금외수령한 소득", art("소득세법", "21"))
            self.assertIn(f"연금소득의 합계액이 연 {won_kr(T['사적연금_분리과세_한도']).replace('1500만원', '1천500만원')} 이하인 경우", art("소득세법", "14"))
            self.assertIn(f"연금소득에 100분의 {round(T['사적연금_초과분_선택분리과세율'] * 100)}를 곱하여", art("소득세법", "64조의4"))

    def test_financial_income(self):
        for R, art in self._accounts():
            F, t = R["금융소득_종합과세"], art("소득세법", "129")
            self.assertIn(f"라. 그 밖의 이자소득에 대해서는 100분의 {round(F['원천징수세율_이자'] * 100)}", t)
            self.assertIn(f"나. 그 밖의 배당소득에 대해서는 100분의 {round(F['원천징수세율_배당'] * 100)}", t)
            self.assertIn(f"나. 비영업대금의 이익에 대해서는 100분의 {round(F['원천징수세율_비영업대금'] * 100)}", t)
            self.assertIn(f"그 소득의 합계액이 {F['종합과세기준금액'] // 10000 // 1000}천만원(이하 \"이자소득등의 종합과세기준금액\"이라 한다) 이하이면서", art("소득세법", "14"))

    def test_isa(self):
        for R, art in self._accounts():
            I, a = R["ISA"], art("조세특례제한법", "91조의18")
            self.assertIn(f"「소득세법」 제129조에도 불구하고 100분의 {round(I['초과분_분리과세율'] * 100)}의 세율", paragraph(a, "①"))
            self.assertIn(f"1. 가입일 또는 연장일 기준 {I['가입나이_이상']}세 이상인 자", paragraph(a, "①"))
            self.assertIn(f"2. 가입일 또는 연장일 기준 {I['가입나이_근로소득자_이상']}세 이상인 자", paragraph(a, "①"))
            t2 = paragraph(a, "②")
            self.assertIn(f"1. 다음 각 목의 어느 하나에 해당하는 경우: {I['비과세한도']['서민형_농어민'] // 10000}만원", t2)
            self.assertIn(f"2. 제1호에 해당하지 아니하는 자의 경우: {I['비과세한도']['일반'] // 10000}만원", t2)
            self.assertIn(f"총급여액이 {I['서민형_요건']['총급여_이하'] // 10**7}천만원 이하인 거주자", t2)
            self.assertIn(f"종합소득금액이 {won_kr(I['서민형_요건']['종합소득금액_이하']).replace('3800만원', '3천8백만원')} 이하인 거주자", t2)
            t3 = paragraph(a, "③")
            self.assertIn(f"4. 계약기간이 {I['계약기간_년_이상']}년 이상일 것", t3)
            self.assertIn(f"5. 총납입한도가 {I['납입한도']['총'] // 10**8}억원", t3)
            box = nows_("".join(c for row in box_rows(t3) for c in row))
            self.assertIn(f"{I['납입한도']['연간'] // 10**7}천만원×[1+가입후경과한연수(경과한연수가{I['납입한도']['이월_최대_경과년수']}년이상", box)
            self.assertIn(f"최초로 계약을 체결한 날부터 {I['계약기간_년_이상']}년이 되는 날 전에 계약을 해지하는 경우", paragraph(a, "⑦"))
            d = art("조세특례제한법 시행령", "93조의4")
            self.assertIn("투자원금부터 인출한 것으로 본다", d)
            self.assertIn("2. 제1호를 적용한 후 남은 손실액은 배당소득에서 차감할 것", d)

    def test_foreign_stock_gains(self):
        for R, art in self._accounts():
            G, t = R["국외주식_양도소득"], art("소득세법", "104")
            m = re.search(r"\n12\. 제94조제1항제3호다목에 따른 자산.*?(?=\n13\. )", t, re.S)
            self.assertIn(f"가. 중소기업의 주식등\n양도소득과세표준의 100분의 {round(G['세율_중소기업'] * 100)}", m.group(0))
            self.assertIn(f"나. 그 밖의 주식등\n양도소득과세표준의 100분의 {round(G['세율_일반'] * 100)}", m.group(0))
            self.assertIn("다. 외국법인이 발행하였거나 외국에 있는 시장에 상장된 주식등", art("소득세법", "94"))
            self.assertIn(f"각각 연 {G['기본공제_연'] // 10000}만원을 공제한다", paragraph(art("소득세법", "103"), "①"))
            self.assertIn(f"양도일까지 계속 {G['거주요건_년_이상']}년 이상 국내에 주소 또는 거소를 둔 자만 해당한다", art("소득세법", "118조의2"))
            self.assertIn("「외국환거래법」에 의한 기준환율 또는 재정환율에 의하여 계산한다", paragraph(art("소득세법 시행령", "178조의5"), "①"))

    def test_domestic_return_account(self):
        """국내시장복귀계좌(증권사 명칭 RIA) — 2026년 한시, 조특법 제91조의26·시행령 제93조의12"""
        kd = lambda iso: "{}년 {}월 {}일".format(*(int(x) for x in iso.split("-")))
        for R, art in self._accounts():
            if "국내시장복귀계좌" not in R:
                continue
            D, a = R["국내시장복귀계좌"], art("조세특례제한법", "91조의26")
            p1 = paragraph(a, "①")
            self.assertIn(f"{kd(D['양도기한'])}까지 양도함으로써 발생하는 양도소득금액", p1)
            self.assertIn(f"{kd(D['보유기준일'])} 이전에 보유하고 있던 국외상장주식", p1)
            self.assertIn(f"납입일부터 {D['의무보유_년']}년 이내에 인출", p1)
            p2 = paragraph(a, "②")
            for mark, band in zip("가나다", D["공제비율_양도시기"]):
                self.assertIn(f"{mark}. 거주자가 국외상장주식을 {kd(band['부터'])}부터 {kd(band['까지'])}까지의 기간에 양도", p2)
                self.assertRegex(p2, rf"한 경우: 양도소득금액의 100분의 {round(band['비율'] * 100)}(?!\d)")
            self.assertEqual(D["공제비율_양도시기"][0]["부터"], "2026-01-01")
            self.assertEqual(D["공제비율_양도시기"][-1]["까지"], D["양도기한"])
            p3 = paragraph(a, "③")
            self.assertIn(f"1. 납입한도가 {D['납입한도_총'] // 10**7}천만원(", p3)
            self.assertIn(f"가. 집합투자재산의 100분의 {round(D['운용대상']['국내주식형펀드_주식비율_이상'] * 100)} 이상을 나목에 따른 주식에 투자하는", p3)
            self.assertIn("나. 「소득세법」 제88조제3호에 따른 주권상장법인의 주식", p3)
            self.assertIn(f"납입일부터 {D['의무보유_년']}년이 지나기 전에 납입한 금액을 인출하는 경우", paragraph(a, "④"))
            self.assertIn("이자상당가산액을 양도소득세에 더하여 납부", paragraph(a, "⑤"))
            d = art("조세특례제한법 시행령", "93조의12")
            self.assertIn("「소득세법」 제102조제2항에 따른 공제를 적용하기 전의 국외상장주식의 양도소득금액을 기준으로", paragraph(d, "②"))
            self.assertIn(f"3. 집합투자재산의 100분의 {round(D['대체재산']['펀드_국외주식비율_이상'] * 100)} 이상을 국외상장주식에 투자하는", paragraph(d, "③"))
            box = nows_("".join(c for row in box_rows(paragraph(d, "④")) for c in row))
            for band in D["공제비율_양도시기"]:
                self.assertIn(f"{kd(band['부터']).replace(' ', '')}부터{kd(band['까지']).replace(' ', '')}까지는{round(band['비율'] * 100)}퍼센트", box)
            self.assertIn("1. 계좌의 명칭에 ‘국내시장복귀계좌’가 포함될 것", paragraph(d, "⑤"))
            self.assertIn("내국통화로 환전한 금액으로만 납입이 가능할 것", paragraph(d, "⑤"))
            self.assertIn("수익금부터 인출한 것으로 보되", paragraph(d, "⑥"))
            self.assertIn("「소득세법」 제104조제1항에 따른 세율을 곱하여 계산한 금액", paragraph(d, "⑧"))
            self.assertIn("나. 3개월 이상의 입원치료 또는 요양이 필요한 상해ㆍ질병의 발생", paragraph(d, "⑨"))
            self.assertIn("2. 제11조의2제10항제2호에 따른 율", paragraph(d, "⑪"))
            r = D["추징"]["이자상당가산액_일"]
            self.assertIn(f"2. 1일 10만분의 {round(r * 100000)}", paragraph(art("조세특례제한법 시행령", "11조의2"), "⑩"))
            self.assertIn(f"{kd(D['보유기준일'])}에 보유하고 있던 국외상장주식의 종목별 수량의 범위에서", paragraph(d, "⑫"))
            self.assertIn("소득공제신청서 및 국외상장주식등거래명세서", paragraph(d, "⑬"))
            H, h = D["환율변동위험회피상품_특례"], paragraph(art("조세특례제한법", "91조의27"), "①")
            self.assertIn(f"공제받을 수 있는 금액은 {H['한도'] // 10000}만원을 한도로 한다", h)
            self.assertIn(f"환율변동위험회피상품 투자액의 100분의 {round(H['공제율_투자액'] * 100)}에 상응하는 금액", h)
            self.assertIn(f"{kd(D['양도기한'])}까지 투자하는 경우", h)

    def test_health_insurance(self):
        """건강보험 규칙 — 연도는 귀속연도가 아니라 부과연도 (그 해 말 시행판과 대조)."""
        seen = 0
        for R, art in self.each():
            if "건강보험" not in R:
                continue
            seen += 1
            H = R["건강보험"]
            self.assertEqual(H["부과연도"], R["귀속연도"])
            self.assertEqual(R["적용시점"]["규칙"]["건강보험"], "보험료부과월")
            self.assertIn(f"지역가입자의 보험료율은 각각 1만분의 {round(H['보험료율'] * 10000)}로 한다", paragraph(art("국민건강보험법 시행령", "44"), "①"))
            self.assertIn(f"장기요양보험료율은 100만분의 {round(H['장기요양보험료율'] * 10**6):,}로 한다", art("노인장기요양보험법 시행령", "4"))
            t = art("국민건강보험법 시행규칙", "44")
            self.assertIn(f"제14조제3항제6호에 따른 소득이 {H['금융소득_미합산_이하'] // 10**7}천만원 이하인 경우에는 해당 이자소득과 배당소득은 합산하지 않는다", t)
            self.assertIn("3. 영 제41조제1항제3호의 사업소득: 「소득세법」 제19조제2항에 따라 산정한 사업소득금액", t)
            self.assertIn(f"2. 영 제41조제1항제4호 및 제5호의 소득: 해당 소득의 100분의 {round(H['평가비율']['근로_연금'] * 100)}", t)
            self.assertIn("1. 영 제41조제1항제1호부터 제3호까지 및 제6호의 소득: 해당 소득 전액", t)
            self.assertEqual(H["평가비율"]["이자_배당_사업_기타"], 1.0)
            self.assertIn(f"지역가입자의 소득월액이 {H['지역가입자_하한적용_소득월액_이하'] // 10000}만원 이하인 경우에는 영 제32조제2호나목에 따른 월별 보험료액의 하한액을 "
                          "영 제44조제1항에 따른 보험료율로 나누어 얻은 값을 해당 지역가입자의 소득월액으로 한다", paragraph(t, "③"))
            law69 = art("국민건강보험법", "69")
            self.assertIn("1. 소득: 제71조제2항에 따라 산정한 지역가입자의 소득월액에 제73조제3항에 따른 보험료율을 곱하여 얻은 금액", paragraph(law69, "⑤"))
            self.assertIn("2. 보수 외 소득월액보험료: 제71조제1항에 따라 산정한 보수 외 소득월액에 제73조제1항 또는 제2항에 따른 보험료율을 곱하여 얻은 금액", paragraph(law69, "④"))
            self.assertIn("(연간 보수 외 소득 - 대통령령으로 정하는 금액) × 1/12", art("국민건강보험법", "71"))
            self.assertIn("직장가입자의 보수 외 소득월액보험료는 직장가입자가 부담한다", paragraph(art("국민건강보험법", "76"), "②"))
            d41 = art("국민건강보험법 시행령", "41")
            self.assertIn(f"\"대통령령으로 정하는 금액\"이란 각각 연간 {H['직장가입자_보수외소득_공제'] // 10**7}천만원을 말한다", paragraph(d41, "④"))
            self.assertIn("「소득세법」에 따른 비과세소득은 제외한다", paragraph(d41, "①"))
            p3 = paragraph(d41, "③")
            self.assertEqual(H["소득자료_반영시기"], {"1~10월": "전전년도", "11~12월": "전년도", "연금소득": "전년도"})
            self.assertRegex(p3, r"1\. 매년 1월부터 10월까지의 소득월액 산정 시: .*부과되는 연도의 전전년도 자료\. 다만, 제1항제5호의 연금소득 자료는 소득월액보험료가 부과되는 연도의 전년도 자료로 한다")
            self.assertIn("2. 매년 11월 및 12월의 소득월액 산정 시: 소득월액보험료가 부과되는 연도의 전년도 자료", p3)
            self.assertIn("보건복지부장관이 정하여 고시하는 금액", art("국민건강보험법 시행령", "32"))
            rd = H.get("장기요양_비율_반올림")
            if rd:  # 2026.11.27. 시행: 비율을 소수점 이하 다섯째자리에서 반올림 = 넷째 자리까지
                self.assertEqual(rd["소수자리"], 4)
                self.assertIn("건강보험료율 대비 장기요양보험료율의 비율(소수점 이하 다섯째자리에서 반올림한다)을 곱하여 산정한 금액", art("노인장기요양보험법", "9"))
                sup = law_text("노인장기요양보험법", R["법령버전"]["노인장기요양보험법"] + "_부칙")
                self.assertIn("제9조제1항의 개정규정은 이 법 시행일이 속하는 달의 장기요양보험료부터 적용한다", sup)
                self.assertEqual(rd["적용시작월"], R["법령버전"]["노인장기요양보험법"][:7])
            else:
                self.assertIn("건강보험료율 대비 장기요양보험료율의 비율을 곱하여 산정한 금액", art("노인장기요양보험법", "9"))
            # 상한·하한 고시: 행정규칙은 현행판만 수집하므로 원문이 있는 연도만 대조한다
            files = sorted((ROOT / "reference/law/월별건강보험료액의상한과하한에관한고시").glob(f"{H['부과연도']}-*호.md"))
            self.assertEqual(bool(files), H["상하한_고시_원문보유"], f"{H['부과연도']}년 고시 원문 보유 표시가 실제와 다릅니다")
            if files:
                g = files[-1].read_text(encoding="utf-8")
                self.assertIn(f"2. 직장가입자의 소득월액 보험료 및 지역가입자의 월별 보험료액 : {H['월보험료_상한_소득월액_지역']:,}원", g)
                self.assertIn(f"2. 지역가입자의 월별 보험료액 : {H['월보험료_하한_지역가입자']:,}원", g)
                self.assertIn(files[-1].stem.split("고시제")[1].rstrip("호"), H["상하한_고시"])
        self.assertGreaterEqual(seen, 3)

    def test_employee_social_insurance(self):
        """직원 4대보험(국민연금·건강·고용; 산재는 요율 입력) — 부과연도 말 시행판·부칙·고시와 대조."""
        seen = 0
        for R, art in self.each():
            if "직장4대보험" not in R:
                continue
            seen += 1
            S = R["직장4대보험"]
            self.assertEqual(S["부과연도"], R["귀속연도"])
            self.assertEqual(R["적용시점"]["규칙"]["직장4대보험"], "보험료부과월")
            P, y = S["국민연금"], S["부과연도"]
            self.assertEqual(P["근로자"], P["사용자"])
            p88 = paragraph(art("국민연금법", "88"), "③")
            if y <= 2025:
                self.assertIn(f"각각 기준소득월액의 1천분의 {round(P['근로자'] * 1000)}에 해당하는 금액으로 한다", p88)
            else:
                self.assertIn("각각 기준소득월액의 1천분의 65에 해당하는 금액으로 한다", p88)
                sup = law_text("국민연금법", R["법령버전"]["국민연금법"] + "_부칙")
                self.assertIn("2026년부터 2032년까지는 기준소득월액에 다음 각 호의 해당 연도의 비율을 곱한 금액으로 한다", sup)
                self.assertIn(f"{y}년은 1만분의 {round(P['근로자'] * 10000)}", sup)
                self.assertIn("신고한 소득월액에서 천원 미만을 버린 금액으로 한다", paragraph(art("국민연금법 시행령", "5"), "①"))
            for b in P["상하한"]:
                g = next((ROOT / "reference/law/국민연금기준소득월액하한액과상한액").glob(f"*{b['고시'].split('제')[-1]}.md")).read_text(encoding="utf-8")
                self.assertIn(f"하한액 : {b['하한'] // 1000:,}천원", g)
                self.assertIn(f"상한액 : {b['상한'] // 1000:,}천원", g)
                a, e = b["시작월"].split("-"), b["끝월"].split("-")
                self.assertIn(f"{a[0]}년도 {int(a[1])}월분부터 {e[0]}년도 {int(e[1])}월분까지", g)
            H = S["건강보험_직장"]
            self.assertIn("각각 보험료액의 100분의 50씩 부담한다", paragraph(art("국민건강보험법", "76"), "①"))
            self.assertEqual(H["근로자_부담비율"], 0.5)
            self.assertIn("1. 보수월액보험료: 제70조에 따라 산정한 보수월액에 제73조제1항 또는 제2항에 따른 보험료율을 곱하여 얻은 금액", paragraph(art("국민건강보험법", "69"), "④"))
            if H["보수월액보험료_상한"]:
                g = sorted((ROOT / "reference/law/월별건강보험료액의상한과하한에관한고시").glob(f"{y}-*호.md"))[-1].read_text(encoding="utf-8")
                self.assertIn(f"1. 직장가입자의 보수월액보험료 : {H['보수월액보험료_상한']:,}원", g)
                self.assertIn(f"1. 직장가입자의 보수월액보험료 : {H['보수월액보험료_하한']:,}원", g)
            E = S["고용보험"]
            law = "고용보험 및 산업재해보상보험의 보험료징수 등에 관한 법률"
            d12 = paragraph(art(law + " 시행령", "12"), "①")
            self.assertIn(f"2. 실업급여의 보험료율: 1천분의 {round(E['실업급여'] * 1000)}", d12)
            G = E["고용안정_직업능력개발"]
            for key, label in (("150명미만", "가. 상시근로자수가 150명 미만인 사업주의 사업: "), ("150명이상_우선지원대상기업", "우선지원대상기업의 범위에 해당하는 사업: "),
                               ("150명이상_1천명미만", "나목에 해당하지 않는 사업: "), ("1천명이상", "직접 하는 사업: ")):
                self.assertIn(f"{label}1만분의 {round(G[key] * 10000)}", d12)
            l13 = art(law, "13")
            self.assertIn("자기의 보수총액에 제14조제1항에 따른 실업급여의 보험료율의 2분의 1을 곱한 금액으로 한다", paragraph(l13, "②"))
            self.assertIn("고용보험료 중 실업급여의 보험료를 징수하지 아니한다", paragraph(l13, "③"))
            self.assertIn("2. 실업급여의 보험료율의 2분의 1", paragraph(l13, "④"))
            self.assertIn("사업주가 부담하여야 하는 산재보험료는", paragraph(l13, "⑤"))
            self.assertIsNone(S["산재보험"]["요율"])
        self.assertGreaterEqual(seen, 3)

    def test_industry_asset_lives(self):
        """업종별 자산 기준내용연수(법인세법 시행규칙 별표 6) — 구분·연수·중분류·단서 예외를 원문 표와 대조."""
        seen = 0
        for R, _ in self.each():
            T = R.get("감가상각", {}).get("업종별자산")
            if not T:
                continue
            seen += 1
            t = law_text("법인세법 시행규칙", R["법령버전"]["법인세법 시행규칙"] + "_별표")
            b = t[t.index("## [별표 6]"):t.index("## [별표 6의2]")]
            self.assertIn("<개정 2024. 3. 22.>", b)
            rows, g = {}, None   # 구분 → [연수 칸, 넷째 칸을 이어 붙인 글, 중분류 번호들]
            for ln in b.splitlines():
                if not ln.startswith("│"):
                    continue
                c = [x.strip() for x in ln.strip("│").split("│")]
                if len(c) < 4:
                    continue
                if re.fullmatch(r"\d", c[0]):
                    g = c[0]
                    rows[g] = [c[1], "", []]
                elif g and c[1].startswith("("):
                    rows[g][0] += c[1]
                if g:
                    rows[g][1] += c[-1]
                    hit = re.match(r"(\d\d)\. ", c[-1])
                    if hit:
                        rows[g][2].append(hit.group(1))
            self.assertEqual(sorted(rows), sorted(T["구분"]))
            for k, v in T["구분"].items():
                self.assertEqual(rows[k][0], f"{v['연수']}년({v['하한']}년～{v['상한']}년)")
                self.assertEqual(rows[k][2], v["중분류"], f"구분 {k} 중분류")
            flat = "".join(r[1] for r in rows.values()).replace(" ", "")
            for e in T["예외"]:
                i = flat.index(f"({e['KSIC']})")
                self.assertIn(f"제{e['구분']}호의기준내용연수", flat[i:flat.index("적용", i)], e["KSIC"])
            for e in T["일부예외"]:
                self.assertTrue(f"({e['KSIC']})" in flat or f"{e['KSIC']}." in flat, e["KSIC"])
        self.assertGreaterEqual(seen, 3)

    @staticmethod
    def _heavy_table(text: str) -> list[list[str]]:
        """┃│ 로 그린 3칸 표(시행규칙 별표 1) → [[관계, 동거, 비동거]]. 칸 안의 줄바꿈은 붙인다."""
        out, cur = [], None
        for ln in text.split("\n"):
            if ln.startswith(("┠", "┗")):
                if cur:
                    out.append(["".join(c) for c in cur])
                cur = None
                continue
            cells = re.split(r"[┃│]", ln.strip("┃")) if ln.startswith("┃") else []
            if len(cells) != 3:
                continue
            cur = cur or [[], [], []]
            for i, c in enumerate(cells):
                cur[i].append(c.strip())
        return out

    def test_health_insurance_dependent(self):
        """피부양자 요건 — 시행규칙 별표 1(부양요건)·별표 1의2(소득 및 재산요건)와 대조."""
        seen = 0
        for R, art in self.each():
            if "건강보험_피부양자" not in R:
                continue
            seen += 1
            D = R["건강보험_피부양자"]
            self.assertEqual(D["부과연도"], R["귀속연도"])
            self.assertEqual(R["적용시점"]["규칙"]["건강보험_피부양자"], "보험료부과월")
            self.assertIn("직장가입자에게 주로 생계를 의존하는 사람으로서 소득 및 재산이 보건복지부령으로 정하는 기준 이하에 해당하는 사람", paragraph(art("국민건강보험법", "5"), "②"))
            a2 = art("국민건강보험법 시행규칙", "2")
            self.assertIn("1. 별표 1에 따른 부양요건에 해당할 것", a2)
            self.assertIn("2. 별표 1의2에 따른 소득 및 재산요건에 해당할 것", a2)
            self.assertIn("9. 제1항에 따른 요건을 충족하지 아니하는 경우에는 공단이 그 요건을 충족하지 아니한다고 확인한 날의 다음 날", a2)
            byl = law_text("국민건강보험법 시행규칙", R["법령버전"]["국민건강보험법 시행규칙"] + "_별표")
            b = nows_(byl[byl.index("## [별표 1의2]"):byl.index("## [별표 2]")])

            def amount(pat: str) -> int:
                m = re.search(pat, b)
                self.assertIsNotNone(m, f"별표 1의2 문언이 바뀌었습니다: {pat}")
                return kr(m.group(1))

            self.assertEqual(amount(r"합계액이연간(\S+?원)이하일것나\."), D["소득합계_이하"])
            self.assertEqual(amount(r"사업소득의합계액이연간(\S+?원)이하인경우에는사업소득이없는것으로본다"), D["사업소득_예외_이하"])
            self.assertIn("1)사업자등록이되어있지않은경우", b)
            self.assertIn("주택임대소득이있는경우는제외한다", b)
            self.assertIn("기혼자인경우에는부부모두가목부터다목까지의요건을충족하여야한다", b)
            m = re.search(r"재산세과세표준의합이(\S+?원)을초과하면서(\S+?원)이하이고.{0,40}?소득의합계액이연간(\S+?원)이하일것", b)
            self.assertIsNotNone(m, "별표 1의2 제2호가목1) 문언이 바뀌었습니다")
            self.assertEqual((kr(m.group(1)), kr(m.group(2)), kr(m.group(3))),
                             (D["재산_과표_이하"], D["재산_과표_상한"], D["재산_과표_초과구간_소득_이하"]))
            self.assertEqual(amount(r"2\)영제42조제[13]항제1호에따른재산에대한「지방세법」제110조에따른재산세과세표준의합이(\S+?원)이하일것"), D["재산_과표_이하"])
            self.assertEqual(amount(r"별표1의제10호에해당하는경우:.*?재산세과세표준의합이(\S+?원)이하일것"), D["재산_과표_형제자매_이하"])
            # 별표 1 부양요건 표
            rows = [r for r in self._heavy_table(byl[byl.index("## [별표 1] "):byl.index("## [별표 1의2]")]) if re.match(r"\d+\.", r[0])]
            self.assertEqual(len(rows), len(D["부양요건"]), "별표 1 행 수가 바뀌었습니다")
            for law_row, rule in zip(rows, D["부양요건"]):
                self.assertTrue(law_row[0].startswith(f"{rule['번호']}."))
                self.assertEqual(nows_(law_row[1]), nows_(rule["동거"]), f"별표 1 제{rule['번호']}호 동거 시")
                self.assertEqual(nows_(law_row[2]), nows_(rule["비동거"]), f"별표 1 제{rule['번호']}호 비동거 시")
            sib = nows_(rows[9][0])
            self.assertIn(f"가.{D['형제자매_나이']['미만']}세미만나.{D['형제자매_나이']['이상']}세이상", sib)
            self.assertEqual(D["금융소득_미합산_이하"], R["건강보험"]["금융소득_미합산_이하"])
        self.assertGreaterEqual(seen, 3)

    def test_retirement_income_tax(self):
        for R, art in self._accounts():
            T, t = R["퇴직소득세"], art("소득세법", "48")
            rows = [r for r in box_rows(t) if "×" in r[1] and "근속연수" in r[1]]
            law = []
            for band, formula in rows:
                m = re.match(r"(?:(\S+)\+)?(\S+)×\(?근속연수(?:－(\d+)년)?\)?", formula.replace(" ", ""))
                law.append((kr(m.group(1)) if m.group(1) else 0, kr(m.group(2)), int(m.group(3) or 0)))
            self.assertEqual(law, [(x["기본"], x["연당"], x["초과기준"]) for x in T["근속연수공제"]])
            rows = [r for r in box_rows(t) if "퍼센트" in r[1]]
            law = []
            for band, formula in rows:
                f = formula.replace(" ", "")
                if f.endswith("100퍼센트"):
                    law.append((0, 0, 1.0))
                    continue
                m = re.match(r"(\S+?)\+\((\S+?)초과분의(\d+)퍼센트\)", f)
                law.append((kr(m.group(1)), kr(m.group(2)), int(m.group(3)) / 100))
            self.assertEqual(law, [(x["기본"], x["초과기준"], x["비율"]) for x in T["환산급여공제"]])
            self.assertIn(f"로 나누고 {T['환산_배수']}를 곱한 후의 금액", t)   # "근속연수(…)로 나누고 12를 곱한"
            self.assertIn(f"2. 제1호의 금액을 {T['환산_배수']}로 나눈 금액에 근속연수를 곱한 금액", paragraph(art("소득세법", "55"), "②"))
            self.assertIn("공제부금 납입월수를 12로 나누어 계산한 연수(1년 미만의 기간은 1년으로 본다)", paragraph(art("조세특례제한법 시행령", "80조의3"), "③"))

    def test_yellow_umbrella_contribution_and_exit(self):
        for R, art in self._accounts():
            Y, d = R["노란우산공제_납입_해지"], art("조세특례제한법 시행령", "80조의3")
            lim = Y["납입한도"]
            if "분기" in lim:
                self.assertIn(f"분기별로 {lim['분기'] // 10000}만원 이하의 공제부금을 납입하는 공제", paragraph(d, "①"))
            else:
                self.assertIn(f"연 {lim['연'] // 10000:,}만원 이하의 공제부금을 납입하는 공제", paragraph(d, "①"))
            self.assertIn(f"평균금액에 비해 100분의 {round(Y['경영악화_수입금액_감소율_이상'] * 100)} 이상 감소한 경우", paragraph(d, "⑤"))
            self.assertIn(f"공제부금 납입월수가 {Y['경영악화_납입월수_이상']}개월 이상인", paragraph(art("조세특례제한법", "86조의3"), "④"))
            self.assertIn("퇴직소득 = 공제금 - 실제 소득공제받은 금액을 초과하여 납입한 금액의 누계액", art("조세특례제한법", "86조의3"))

    def test_standard_and_bookkeeping_credit(self):
        for R, art in self.each():
            t, S_ = paragraph(art("소득세법", "59조의4"), "⑨"), R["표준세액공제_사업자"]
            self.assertIn(f"\"성실사업자\"라 한다)의 경우: 연 {S_['성실사업자'] // 10000}만원", t)
            self.assertIn(f"나. 가목 외의 경우: 연 {S_['일반'] // 10000}만원", t)
            t, B = paragraph(art("소득세법", "56조의2"), "①"), R["기장세액공제"]
            self.assertIn(f"금액의 100분의 {round(B['공제율'] * 100)}에 해당하는 금액", t)
            self.assertIn(f"공제세액이 {B['한도'] // 10000}만원을 초과하는 경우에는", t)

    def test_marriage_and_efiling_credit(self):
        for R, art in self.each():
            if "혼인세액공제" in R:   # 2024.12.31 신설 — 2023년 귀속에는 없다
                M = R["혼인세액공제"]
                t = paragraph(article("조세특례제한법", {**R["법령버전"], **M.get("법령버전", {})}["조세특례제한법"], "92"), "①")
                y, mth, d = M["혼인신고_기한"].split("-")
                self.assertIn(f"{y}년 {int(mth)}월 {int(d)}일 이전에 혼인신고를 한 경우", t)
                self.assertIn(f"종합소득산출세액에서 {M['금액'] // 10000}만원을 공제", t)
            # 전자신고세액공제는 신고 시점의 법을 따른다 → 규칙에 적힌 버전(신고기한에 시행 중이던 시행령)으로 대조
            E = R["전자신고세액공제_종소세"]
            ver = {**R["법령버전"], **E.get("법령버전", {})}["조세특례제한법 시행령"]
            t = paragraph(article("조세특례제한법 시행령", ver, "104조의5"), "②")
            if "각 호의 구분에 따른 금액" in t:   # 2026.2.27 개정 후
                self.assertIn(f"1. 「소득세법」 제70조에 따른 종합소득과세표준 확정신고를 한 경우: {E['금액'] // 10000}만원", t)
            else:
                self.assertIn(f"\"대통령령으로 정하는 금액\"이란 {E['금액'] // 10000}만원(", t)

    def test_every_rule_has_timing(self):
        """규칙마다 '적용시점' 유형이 있어야 한다 (tools/law.py rule 이 기준일을 계산한다)."""
        meta = {"귀속연도", "설명", "상태", "기준일", "법령버전", "경비율", "경비율_주의", "개정점검", "적용시점"}
        for y in YEARS:
            R = load(y)
            with self.subTest(귀속연도=y):
                T = R["적용시점"]
                missing = [k for k in R if k not in meta and k not in T["규칙"]]
                self.assertEqual(missing, [], "적용시점.규칙 에 없는 규칙")
                bad = [k for k, v in T["규칙"].items() if v not in T["유형"] or k not in R]
                self.assertEqual(bad, [], "유형이 없거나 규칙이 없는 항목")
                for v in T["유형"].values():
                    self.assertIn("근거", v)

    def test_later_amendments_reviewed(self):
        """법령버전 뒤에 내용이 바뀐 인용 조문은 부칙 적용례를 확인해 '개정점검'에 적어야 한다 (tools/audit_rules.py)."""
        sys.path.insert(0, str(ROOT / "tools"))
        from audit_rules import unreviewed
        for y in YEARS:
            R = load(y)
            with self.subTest(귀속연도=y):
                todo = unreviewed(R)
                self.assertEqual(todo, [], "새로 바뀐 조문 — python tools/audit_rules.py --diff 로 보고 부칙을 확인해 개정점검에 기록")
                if y - 1 in YEARS:  # 직전 연도 규칙에서 옮겨 온 값: 그 사이 바뀐 조문도 판단이 적혀 있어야 한다
                    # 같은 조문에 대한 판단이 이 연도 또는 직전 연도의 개정점검에 (버전과 무관하게) 있으면 인정한다 (tools/update.py 와 같은 기준)
                    todo = unreviewed(R, load(y - 1))
                    self.assertEqual(todo, [], f"직전 연도 대비 바뀐 조문 — python tools/audit_rules.py {y} --prev --diff")

    # ── 감면·가산세 ──────────────────────────────────────────
    @staticmethod
    def _pct(x: float) -> str:
        return f"100분의 {round(x * 100)}"

    def test_sme_special_reduction(self):
        for R, art in self.each():
            S = R["중소기업특별세액감면"]
            t = paragraph(art("조세특례제한법", "7"), "①")
            y, mth, d = S["적용기한_과세연도종료"].split("-")
            self.assertIn(f"{y}년 {int(mth)}월 {int(d)}일 이전에 끝나는 과세연도까지", t)
            B = S["감면비율"]
            for mark, key, phrase in [x for x in (
                ("가", "소기업_도매업등", "소기업\"이라 한다)이 도매 및 소매업, 의료업(이하 이 조에서 \"도매업등\"이라 한다)을 경영하는 사업장"),
                ("나", "소기업_수도권_그외업종", "소기업이 수도권에서 제1호에 따른 감면 업종 중 도매업등을 제외한 업종을 경영하는 사업장"),
                ("다", "소기업_수도권외_그외업종", "소기업이 수도권 외의 지역에서 제1호에 따른 감면 업종 중 도매업등을 제외한 업종을 경영하는 사업장"),
                ("라", "중기업_수도권외_도매업등", "중기업\"이라 한다)이 수도권 외의 지역에서 도매업등을 경영하는 사업장"),
                ("마", "중기업_수도권_일반서적출판업", "중기업이 수도권에서 일반 서적 출판업 등 대통령령으로 정하는 출판업을 경영하는 사업장"),
                ("바", "중기업_수도권외_그외업종", "중기업이 수도권 외의 지역에서 제1호에 따른 감면 업종 중 도매업등을 제외한 업종을 경영하는 사업장"),
            ) if x[1] in B]:
                self.assertIn(f"{mark}. ", t)
                self.assertIn(f"{phrase}: {self._pct(B[key])}", t, key)
            mok = S.get("통관대리업_목", "무")
            self.assertIn(f"제1호{mok}목에 따른 업종을 경영하는 사업장의 경우 나목, 다목 및 바목에도 불구하고 나목, 다목 및 바목의 감면 비율에 100분의 50을 곱한 비율", t)
            self.assertEqual(S["통관대리업_비율"], 0.5)
            self.assertIn(f"{mok}. 통관 대리 및 관련 서비스업", t)
            self.assertIn(f"1억원에서 감소한 상시근로자 1명당 {S['한도_상시근로자감소_1명당차감'] // 1_000_000}백만원씩을 뺀 금액", t)
            self.assertIn("나. 그 밖의 경우: 1억원", t)
            self.assertEqual(S["한도"], 100_000_000)
            t2 = paragraph(art("조세특례제한법", "7"), "②")
            self.assertIn(f"감면 비율에 100분의 {round(S['가산_비율'] * 100)}을 곱한 감면 비율", t2)
            self.assertIn("10년 이상 계속하여 해당 업종을 경영한 기업일 것", t2)
            self.assertIn("종합소득금액이 1억원 이하일 것", t2)
            self.assertRegex(art("조세특례제한법 시행령", "6"), r"「중소기업기본법 시행령」 별표 3을 준용하여 산정한 규모( 기준)? 이내인 기업")
            # 추계는 제7조·제6조 배제 대상이 아니고(제128조①), 무신고 결정·기한 후 신고는 배제(제128조②)
            t4 = art("조세특례제한법", "128")
            first = paragraph(t4, "①")
            self.assertNotRegex(first, r"제6조[,ㆍ ]|제7조[,ㆍ ]")
            self.assertIn("기한 후 신고를 하는 경우에는 제6조, 제7조,", paragraph(t4, "②"))
            self.assertIn("제6조, 제7조,", paragraph(art("조세특례제한법", "127"), "④"))
            self.assertIn("100분의 45(산출세액이 3천만원 이하인 부분은 100분의 35)", paragraph(art("조세특례제한법", "132"), "②"))

    def test_startup_reduction(self):
        for R, art in self.each():
            C = R["창업중소기업감면"]
            t = art("조세특례제한법", "6")
            one = paragraph(t, "①")
            y, mth, d = C["창업기한"].split("-")
            self.assertIn(f"{y}년 {int(mth)}월 {int(d)}일 이전에 제3항 각 호에 따른 업종으로 창업한 중소기업", one)
            self.assertIn("그 다음 과세연도의 개시일부터 4년 이내에 끝나는 과세연도까지", one)
            A = C["비율_2025년이전창업"]
            self.assertEqual(A["청년_수도권과밀억제권역"], A["일반_수도권과밀억제권역외"])
            if "비율_2026년이후창업" in C:   # 2024.12.31 개정 이후 문구 (2025년 귀속~)
                B = C["비율_2026년이후창업"]
                self.assertIn(f"1) 수도권과밀억제권역 외의 지역에서 창업한 대통령령으로 정하는 청년창업중소기업(이하 \"청년창업중소기업\"이라 한다)의 경우: {self._pct(A['청년_수도권과밀억제권역외'])}", one)
                self.assertIn(f"2) 수도권과밀억제권역에서 창업한 청년창업중소기업과 수도권과밀억제권역 외의 지역에서 창업한 창업중소기업의 경우: {self._pct(A['청년_수도권과밀억제권역'])}", one)
                self.assertIn(f"1) 수도권 외의 지역 또는 수도권의 인구감소지역에서 창업한 청년창업중소기업의 경우: {self._pct(B['청년_수도권외_또는_수도권인구감소지역'])}", one)
                self.assertIn(f"2) 수도권(수도권과밀억제권역과 인구감소지역은 제외한다)에서 창업한 청년창업중소기업의 경우: {self._pct(B['청년_수도권_그외'])}", one)
                self.assertEqual(B["청년_수도권과밀억제권역"], B["일반_수도권외_또는_수도권인구감소지역"])
                self.assertIn(f"3) 수도권과밀억제권역에서 창업한 청년창업중소기업과 수도권 외의 지역 또는 수도권의 인구감소지역에서 창업한 창업중소기업의 경우: {self._pct(B['청년_수도권과밀억제권역'])}", one)
                self.assertIn(f"4) 수도권(수도권과밀억제권역과 인구감소지역은 제외한다)에서 창업한 창업중소기업의 경우: {self._pct(B['일반_수도권_그외'])}", one)
            else:                             # 2024년 귀속: 가·나목 구조
                self.assertIn(f"가. 수도권과밀억제권역 외의 지역에서 창업한 대통령령으로 정하는 청년창업중소기업(이하 \"청년창업중소기업\"이라 한다)의 경우: {self._pct(A['청년_수도권과밀억제권역외'])}", one)
                self.assertIn(f"나. 수도권과밀억제권역에서 창업한 청년창업중소기업 및 수도권과밀억제권역 외의 지역에서 창업한 창업중소기업의 경우: {self._pct(A['청년_수도권과밀억제권역'])}", one)
            six = paragraph(t, "⑥")
            m = re.search(r"환산한 총수입금액을 말한다\)이 (\S+원) 이하인 경우", six)
            self.assertIsNotNone(m)
            self.assertEqual(kr(m.group(1)), C["소규모_수입금액_이하"])
            S = C["소규모_비율_2025년이전창업"]
            if "소규모_비율_2026년이후창업" in C:
                self.assertIn(f"가. 수도권과밀억제권역 외의 지역에서 창업한 경우: {self._pct(S['수도권과밀억제권역외'])}", six)
                self.assertIn(f"나. 수도권과밀억제권역에서 창업한 경우: {self._pct(S['수도권과밀억제권역'])}", six)
            else:
                self.assertIn(f"1. 수도권과밀억제권역 외의 지역에서 창업한 창업중소기업의 경우: {self._pct(S['수도권과밀억제권역외'])}", six)
                self.assertIn(f"2. 수도권과밀억제권역에서 창업한 창업중소기업의 경우: {self._pct(S['수도권과밀억제권역'])}", six)
            if "감면한도" in C:               # ⑬ 2024.12.31 신설 (부칙 제2조: 2025.1.1 이후 창업분)
                m = re.search(r"감면받는 세액의 합계액이 (\S+원)을 초과하는 경우에는 그 초과하는 금액은 감면하지 아니한다", paragraph(t, "⑬"))
                self.assertIsNotNone(m)
                self.assertEqual(kr(m.group(1)), C["감면한도"]["금액"])
                self.assertIn("제1항, 제2항 및 제4항부터 제7항까지", paragraph(t, "⑬"))
            else:
                self.assertNotIn("감면받는 세액의 합계액이", t)
            V = C["창업벤처"]               # ② 창업벤처중소기업
            two = paragraph(t, "②")
            y2, m2, d2 = V["확인기한"].split("-")
            self.assertIn(f"창업 후 {V['창업후_확인_년']}년 이내에 같은 법 제25조에 따라 {y2}년 {int(m2)}월 {int(d2)}일까지 벤처기업으로 확인받은 기업", two)
            self.assertIn(f"해당 사업에서 발생한 소득에 대한 소득세 또는 법인세의 {self._pct(V['비율'])}에 상당하는 세액을 감면한다. 다만, 제1항을 적용받는 경우는 제외", two)
            self.assertIn("그 다음 과세연도의 개시일부터 4년 이내에 끝나는 과세연도까지", two)
            G = C["신성장서비스업_감면"]      # ⑤ 신성장 서비스업
            five = paragraph(t, "⑤")
            yg, mg, dg = G["기한"].split("-")
            gd = f"{yg}년 {int(mg)}월 {int(dg)}일"
            self.assertIn(f"{gd} 이전에 수도권과밀억제권역 외의 지역에서 창업한 창업중소기업(청년창업중소기업은 제외한다), {gd}까지 벤처기업으로 확인받은 창업벤처중소기업", five)
            self.assertIn(f"그 다음 과세연도의 개시일부터 2년 이내에 끝나는 과세연도에는 소득세 또는 법인세의 {self._pct(G['앞_3년_비율'])}에 상당하는 세액을 감면하고, "
                          f"그 다음 2년 이내에 끝나는 과세연도에는 소득세 또는 법인세의 {self._pct(G['뒤_2년_비율'])}에 상당하는 세액을 감면한다", five)
            E = C["고용증가_추가감면"]     # ⑦ 고용증가 추가감면
            seven = paragraph(t, "⑦")
            self.assertIn("업종별최소고용인원에 미달하는 경우에는 업종별최소고용인원을 말한다", seven)
            items = {"①": "제1항", "⑤": "제5항", "⑥": "제6항"}
            join = lambda ks: "".join(f"{items[k]}{', ' if i < len(ks) - 2 else ' 및 ' if i == len(ks) - 2 else ''}" for i, k in enumerate(ks))
            self.assertIn(f"다만, {join(E['100퍼센트_배제항'])}에 따라 100분의 100에 상당하는 세액을 감면받는 과세연도에는 이 항에 따른 감면을 적용하지 아니한다", seven)
            self.assertEqual("창업중소기업(청년창업중소기업은 제외한다), 창업보육센터사업자" in seven, E["청년창업_제외"])
            if "적용_창업일_이후" in E:     # 2024.12.31 개정: 부칙 제2조 — 2025.1.1 이후 창업분부터 (종전 문언은 2024년 귀속 규칙이 검증)
                self.assertEqual(E["적용_창업일_이후"], C["감면한도"]["적용_창업일_이후"])
                self.assertEqual({k: v for k, v in E["종전_창업분"].items() if k != "근거"},
                                 {k: load(2024)["창업중소기업감면"]["고용증가_추가감면"][k]
                                  for k in ("청년창업_제외", "75퍼센트한도_적용항", "100퍼센트_배제항", "산식_배수", "수도권과밀억제권역외_창업만")})
                self.assertNotIn("산식_배수", {k for k in E if k != "종전_창업분"})
                self.assertNotIn("100     │", seven)          # 개정 산식에는 × 50/100 이 없다
            else:                           # 종전 제7항: 과밀억제권역 외 창업중소기업만, 산식에 × 50/100
                self.assertEqual(E["수도권과밀억제권역외_창업만"],
                                 "이상을 고용하는 수도권과밀억제권역 외의 지역에서 창업한 창업중소기업(청년창업중소기업은 제외한다)" in seven)
                box = seven[seven.index("┌"):seven.index("┘")]
                self.assertRegex(box, r"×\s+50\s")
                self.assertRegex(box, r"\s100\s")
                self.assertEqual(E["산식_배수"], 0.5)
            which = join(E["75퍼센트한도_적용항"])
            self.assertIn(f"{self._pct(E['추가감면율_한도'])}({which}에 따라 100분의 75에 상당하는 세액을 감면받는 과세연도의 경우에는 "
                          f"{self._pct(E['75퍼센트감면연도_한도'])})을 한도로 하고, {self._pct(E['율_절사단위'])} 미만인 부분은 없는 것으로 본다", seven)
            t14 = paragraph(art("조세특례제한법 시행령", "5"), "⑭")
            self.assertIn(f"1. 광업ㆍ제조업ㆍ건설업 및 물류산업의 경우: {E['업종별최소고용인원']['광업_제조업_건설업_물류산업']}명", t14)
            self.assertIn(f"2. 그 밖의 업종의 경우: {E['업종별최소고용인원']['그외']}명", t14)
            Y = C["청년_개인"]
            t5 = paragraph(art("조세특례제한법 시행령", "5"), "①")
            self.assertIn(f"창업 당시 {Y['창업당시_나이_이상']}세 이상 {Y['창업당시_나이_이하']}세 이하인 사람", t5)
            self.assertIn(f"그 기간({Y['병역기간_차감한도_년']}년을 한도로 한다)", t5)

    def test_hometown_donation(self):
        """고향사랑 기부금 세액공제 (조세특례제한법 제58조)."""
        for R, art in self.each():
            G = R["고향사랑기부금"]
            one = paragraph(art("조세특례제한법", "58"), "①")
            self.assertIn("사업자인 거주자의 경우 10만원 이하의 금액에 대해서는 제1호를 따르되, 10만원을 초과하는 금액에 대해서는 "
                          "이월결손금을 뺀 후의 소득금액의 범위에서 손금에 산입한다", one)
            self.assertEqual(G["10만이하_기준"], 100_000)
            self.assertIn(f"1. 10만원 이하의 금액을 기부한 경우: 고향사랑 기부금 × {G['10만이하_공제율']}", one)
            rows = G["구간_사업자아닌_거주자"]
            self.assertEqual(rows[-1]["이하"], G["기부한도"])
            for i, row in enumerate(rows, 2):
                m = re.search(rf"{i}\. (\S+) 초과 (\S+) 이하의 금액을 기부한 경우: .*?\(고향사랑 기부금 - (\S+)\) × {self._pct(row['율'])}", one)
                self.assertIsNotNone(m, f"{i}호")
                self.assertEqual((kr(m.group(1)), kr(m.group(2)), kr(m.group(3))), (row["초과"], row["이하"], row["초과"]))
            self.assertNotIn(f"{len(rows) + 2}. ", one)   # 구간이 더 없다
            self.assertEqual("특별재난지역_율" in G, "특별재난지역으로 선포된 지방자치단체" in one)
            if "특별재난지역_율" in G:
                self.assertIn(f"기부한 경우에는 {self._pct(G['특별재난지역_율'])})", one)
            self.assertIn("세액공제받는 금액은 해당 과세기간의 종합소득산출세액을 한도로", paragraph(art("조세특례제한법", "58"), "②"))
            self.assertEqual(G["소득세법_제61조②_묶음"], "「조세특례제한법」 제58조" in paragraph(art("소득세법", "61"), "②"))

    def test_closure_depreciable_assets(self):
        """폐업 잔존재화 중 감가상각자산의 공급가액 (부가가치세법 시행령 제66조②, 산식은 상자 표)."""
        for R, art in self.each():
            D = R["폐업"]["감가상각자산_간주공급가액"]
            t = art("부가가치세법 시행령", "66")
            two = paragraph(t, "②")
            cap = D["경과과세기간_상한"]
            self.assertIn(f"건물 또는 구축물의 경과된 과세기간의 수가 {cap['건물_구축물']}을 초과할 때에는 {cap['건물_구축물']}으로", two)
            self.assertIn(f"그 밖의 감가상각자산의 경과된 과세기간의 수가 {cap['그밖']}를 초과할 때에는 {cap['그밖']}로", two)
            boxes = re.findall(r"```text\n(.*?)\n```", two, re.S)
            self.assertEqual(len(boxes), 2)
            for box, key in zip(boxes, ("건물_구축물", "그밖")):
                num = re.search(r"\(1-\s*(\d+)\s*×\s*경과된 과세기간의 수\)", box)
                self.assertIsNotNone(num, box)
                self.assertIn("100", box.splitlines()[3])    # 분모 줄 (1행 ┌, 2행 산식, 3행 ────, 4행 100)
                self.assertEqual(int(num.group(1)) / 100, D["체감률_과세기간당"][key])
            self.assertIn("취득가액은 법 제38조에 따라 매입세액을 공제받은 해당 재화의 가액으로 한다", paragraph(t, "④"))

    def test_personal_service_exemption_item2(self):
        """시행령 제42조2호 (개인·법인 공통 면세 인적용역). 아·자목은 2025.2.28. 신설 — 1호 아·자목과 다르다."""
        for R, art in self.each():
            t = art("부가가치세법 시행령", "42")
            sec = t[t.index("2. 개인, 법인 또는 법인격 없는 사단"):]
            items = R["인적용역면세"]["2호_목"]
            for mok, text in items.items():
                self.assertIn(f"{mok}. {text}", sec)
            self.assertEqual(list(items), list("가나다라마바사아자")[:len(items)])
            self.assertEqual("아" in items, "「직업안정법」에 따른 근로자공급 용역" in sec)

    def test_employment_credit(self):
        for R, art in self.each():
            if "통합고용세액공제" not in R:
                continue
            E = R["통합고용세액공제"]["중소기업"]
            t = re.sub(r"[\s,│┃]", "", art("조세특례제한법", "29조의8"))
            self.assertIn("2026년12월31일이속하는과세연도부터", t)
            for kind, label in (("청년등", "청년등상시근로자"), ("청년등외", "청년등외상시근로자")):
                for k, base in (("A", "직전"), ("B", "전전"), ("C", "전전전")):
                    a, b = E[kind][k]
                    self.assertIn(f"{base}과세연도대비{label}의증가인원수×{a // 10000}만원(수도권밖의지역에서증가한경우{b // 10000}만원)", t, (kind, k))

    def test_cash_receipt_enroll(self):
        for R, art in self.each():
            t = re.sub(r"[\s│┃─┌┐└┘]", "", paragraph(art("소득세법", "81조의9"), "②"))
            self.assertIn(f"가산세=A×B×100분의{round(R['가산세']['현금영수증_미가입'] * 100)}", t)
            self.assertIn("가입기한의다음날부터가입일전날까지의일수", t)

    def test_pension_income_deduction(self):
        for R, art in self.each():
            P = R["연금소득공제"]
            t = re.sub(r"[\s│┃─┌┐└┘├┤┼＋+]", "", art("소득세법", "47조의2"))
            self.assertIn(f"공제액이{P['한도'] // 10000}만원을초과하는경우에는{P['한도'] // 10000}만원을공제", t)
            for row in P["구간"][1:]:
                self.assertIn(f"{row['기본'] // 10000}만원({row['초과'] // 10000}만원을초과하는금액의100분의{round(row['비율'] * 100)}", t)

    def test_installment(self):
        for R, art in self.each():
            I = R["분할납부"]
            self.assertIn(f"납부할 세액이 각각 {I['소득세_기준_초과'] // 10000000}천만원을 초과하는 자는", art("소득세법", "77"))
            self.assertIn(f"납부기한이 지난 후 {I['기간_개월']}개월 이내에 분할납부", art("소득세법", "77"))
            t = art("소득세법 시행령", "140")
            self.assertIn(f"납부할 세액이 {I['소득세_전액기준_이하'] // 10000000}천만원이하인 때에는 {I['소득세_기준_초과'] // 10000000}천만원을 초과하는 금액", t)
            self.assertIn(f"그 세액의 100분의 {round(I['소득세_비율'] * 100)}이하의 금액", t)
            self.assertIn(f"납부할 세액이 {I['지방소득세_기준_초과'] // 10000}만원을 초과하는 거주자는", paragraph(art("지방세법", "95"), "④"))
            t = paragraph(art("지방세법 시행령", "92"), "③")
            self.assertIn(f"{I['지방소득세_기준_초과'] // 10000}만원 초과 {I['지방소득세_전액기준_이하'] // 10000}만원 이하인 경우: {I['지방소득세_기준_초과'] // 10000}만원을 초과하는 금액", t)
            self.assertIn(f"해당 세액의 100분의 {round(I['지방소득세_비율'] * 100)} 이하의 금액", t)

    def test_entertainment_limit(self):
        for R, art in self.each():
            E = R["기업업무추진비_한도"]
            t = paragraph(art("소득세법", "35"), "③")
            self.assertIn(f"{E['기본_일반'] // 10000000}천{E['기본_일반'] % 10000000 // 1000000}00만원(「조세특례제한법」 제6조제1항에 따른 중소기업의 경우에는 {E['기본_중소기업'] // 10000000}천{E['기본_중소기업'] % 10000000 // 1000000}00만원)", t)
            self.assertIn("100억원 이하              │1만분의 30", t)
            self.assertRegex(t, r"3천만원 ＋ \[\(수입금액 \S 100억원\) × 1만분의")   # 빼기 기호가 판마다 다르다(－, -, ?)
            self.assertRegex(t, r"1억1천만원 ＋ \[\(수입금액 \S 500억원\) ×")
            self.assertIn(f"100분의 {round(E['특수관계_비율'] * 100)}에 해당하는 금액으로 한다", t)

    def test_penalties(self):
        for R, art in self.each():
            P = R["가산세"]
            t = paragraph(art("국세기본법", "47조의2"), "①")
            self.assertIn(f"1. 부정행위로 법정신고기한까지 세법에 따른 국세의 과세표준 신고를 하지 아니한 경우: {self._pct(P['무신고_부정'])}", t)
            self.assertIn(f"2. 제1호 외의 경우: {self._pct(P['무신고_일반'])}", t)
            t = paragraph(art("국세기본법", "47조의2"), "②")
            self.assertIn(f"수입금액\"이라 한다)에 1만분의 {round(P['무신고_복식부기의무자_수입금액비율_부정'] * 10000)}를 곱한 금액", t)
            self.assertIn(f"나. 제1항제2호의 경우: 수입금액에 1만분의 {round(P['무신고_복식부기의무자_수입금액비율_일반'] * 10000)}을 곱한 금액", t)
            self.assertIn(f"영세율과세표준의 1천분의 {round(P['무신고_부가세_영세율과세표준_가산'] * 1000)}에 상당하는 금액", t)
            self.assertIn("그 중 가산세액이 큰 가산세만 적용", paragraph(art("국세기본법", "47조의2"), "⑥"))
            t = paragraph(art("국세기본법", "47조의3"), "①")
            self.assertIn(f"부정행위로 인한 과소신고납부세액등의 {self._pct(P['과소신고_부정'])}", t)
            self.assertIn(f"2. 제1호 외의 경우: 과소신고납부세액등의 {self._pct(P['과소신고_일반'])}에 상당하는 금액", t)
            t = paragraph(art("국세기본법", "47조의4"), "①")
            if "납부지연_지정납부기한후_월" in P:   # 2026.7.1. 시행 개정 문언
                self.assertIn(f"지정납부기한까지 납부하지 아니한 세액 또는 과소납부분 세액 × 100분의 {round(P['납부지연_고지후_미납'] * 100)}", t)
                self.assertIn("1의2. 지정납부기한까지 납부하지 아니한 세액", t)
                self.assertIn(f"각각 월 1만분의 {round(P['납부지연_지정납부기한후_월'] * 10000)}을 말한다", paragraph(art("국세기본법 시행령", "27조의4"), "②"))
            else:
                self.assertIn(f"× 100분의 {round(P['납부지연_고지후_미납'] * 100)}(국세를 납부고지서에 따른 납부기한까지 완납하지 아니한 경우에 한정한다)", t)
            self.assertIn(f"1일 10만분의 {round(P['납부지연_1일'] * 100000)}의 율", art("국세기본법 시행령", "27조의4"))
            t = paragraph(art("국세기본법", "48"), "②")
            labels = ["1개월 이내에", "1개월 초과 3개월 이내에", "3개월 초과 6개월 이내에", "6개월 초과 1년 이내에",
                      "1년 초과 1년 6개월 이내에", "1년 6개월 초과 2년 이내에"]
            for lab, row in zip(labels, P["수정신고_감면"]):
                self.assertIn(f"법정신고기한이 지난 후 {lab} 수정신고한 경우: 해당 가산세액의 {self._pct(row['감면'])}에 상당하는 금액", t)
            for lab, row in zip(labels, P["기한후신고_감면"]):
                self.assertIn(f"법정신고기한이 지난 후 {lab} 기한 후 신고를 한 경우: 해당 가산세액의 {self._pct(row['감면'])}에 상당하는 금액", t)
            self.assertEqual(len(P["수정신고_감면"]), 6)
            self.assertEqual(len(P["기한후신고_감면"]), 3)
            self.assertIn(f"제출등의 의무를 이행하는 경우(제출등의 의무위반에 대하여 세법에 따라 부과되는 가산세만 해당한다)", t)
            self.assertIn(f"3. 다음 각 목의 어느 하나에 해당하는 경우에는 해당 가산세액의 {self._pct(P['제출의무_1개월내_이행_감면'])}에 상당하는 금액", t)
            self.assertIn(f"등록을 신청한 날의 직전일까지의 공급가액 합계액의 {P['부가_미등록'] * 100:g}퍼센트", paragraph(art("부가가치세법", "60"), "①"))
            # 세금계산서 발급·전송 가산세 (부가가치세법 제60조②)
            t = paragraph(art("부가가치세법", "60"), "②")
            self.assertIn(f"확정신고 기한까지 세금계산서를 발급하는 경우 그 공급가액의 {P['세금계산서_지연발급'] * 100:g}퍼센트", t)
            self.assertIn(f"확정신고 기한까지 세금계산서를 발급하지 아니한 경우 그 공급가액의 {P['세금계산서_미발급'] * 100:g}퍼센트", t)
            self.assertIn(f"전자세금계산서 발급명세를 전송하는 경우 그 공급가액의 {P['전자세금계산서_지연전송'] * 100:g}퍼센트", t)
            self.assertIn(f"전자세금계산서 발급명세를 전송하지 아니한 경우 그 공급가액의 {P['전자세금계산서_미전송'] * 100:g}퍼센트", t)
            # 사업용계좌 (소득세법 제81조의8①)
            t = paragraph(art("소득세법", "81조의8"), "①")
            self.assertIn(f"사업용계좌를 사용하지 아니한 금액의 1천분의 {round(P['사업용계좌_미사용'] * 1000)}", t)
            self.assertIn(f"거래금액의 합계액의 1천분의 {round(P['사업용계좌_미신고'] * 1000)}", t)
            # 성실신고확인서 미제출 가산세 (제81조의2①), 확인비용 세액공제 (조특법 제126조의6①)
            C = R["성실신고확인대상"]
            t = paragraph(art("소득세법", "81조의2"), "①")
            self.assertIn(f"100분의 {round(C['미제출_가산세']['산출세액비율'] * 100)}", t)
            self.assertIn(f"총수입금액에 1만분의 {round(C['미제출_가산세']['수입금액비율'] * 10000)}를 곱한 금액", t)
            t = paragraph(art("조세특례제한법", "126조의6"), "①")
            self.assertIn(f"100분의 {round(C['확인비용_세액공제']['비율'] * 100)}에 해당하는 금액", t)
            self.assertIn(f"한도는 {C['확인비용_세액공제']['한도'] // 10000}만원", t)
            # 지급명세서·간이지급명세서 제출 불성실 가산세 (소득세법 제81조의11①1호)
            t = paragraph(art("소득세법", "81조의11"), "①")
            self.assertIn(f"제출하지 아니한 분의 지급금액의 100분의 {round(P['지급명세서_미제출'] * 100)}(제출기한이 지난 후 3개월 이내에 제출하는 경우에는 지급금액의 1천분의 {round(P['지급명세서_3개월내'] * 1000)}로 한다)", t)
            self.assertIn(f"나. 간이지급명세서의 경우: 제출하지 아니한 분의 지급금액의 1만분의 {round(P['간이지급명세서_미제출'] * 10000)}(제출기한이 지난 후 1개월 이내에 제출하는 경우에는 지급금액의 10만분의 {round(P['간이지급명세서_1개월내'] * 100000)}로 한다)", t)
            # 부가가치세 매출처별 세금계산서합계표 가산세 (부가가치세법 제60조⑥)
            t = paragraph(art("부가가치세법", "60"), "⑥")
            self.assertIn(f"매출처별 세금계산서합계표를 제출하지 아니한 부분에 대한 공급가액의 {P['부가_매출처별합계표_미제출'] * 100:g}퍼센트", t)
            self.assertIn(f"매출처별 세금계산서합계표를 제출하는 경우로서 제2호에 해당하지 아니하는 경우에는 그 공급가액의 {P['부가_매출처별합계표_예정분_확정제출'] * 100:g}퍼센트", t)
            self.assertIn("기한후과세표준신고서와 함께 제출하여", art("부가가치세법 시행령", "74조"))
            self.assertIn("제74조제1호부터 제4호까지", paragraph(art("부가가치세법 시행령", "108조"), "⑥"))

    def test_salary_deduction_and_credit(self):
        for R, art in self.each():
            W = R["근로소득공제"]
            t = art("소득세법", "47")
            rows = box_rows(paragraph(t, "①"))[1:]
            self.assertEqual(len(rows), 5)
            self.assertIn("공제액이 2천만원을 초과하는 경우에는 2천만원을 공제한다", t)
            self.assertEqual(W["한도"], 20_000_000)
            got = [(x["총급여_이하"], x["기본"], x["초과"], x["비율"]) for x in W["구간"]]
            self.assertEqual(got[0], (5_000_000, 0, 0, 0.70))
            self.assertEqual(kr(rows[0][0].replace(" 이하", "")), got[0][0])
            self.assertIn("총 급여액의 100분의 70", rows[0][1])
            for (lim, base, over, rate), (band, formula) in zip(got[1:], rows[1:]):
                amounts = re.findall(r"[\d천백억만 ,]+원", band)                       # '1천 500만원 초과 4천 500만원 이하'
                self.assertEqual(kr(amounts[0].strip()), over, band)
                self.assertEqual(kr(amounts[1].strip()) if len(amounts) > 1 else None, lim, band)
                m = re.match(r"([\d천백억만 ,]+원)＋\(([\d천백억만 ,]+원)을 초과하는 금액의 100분의 (\d+)\)", formula)
                self.assertIsNotNone(m, formula)
                self.assertEqual((kr(m.group(1)), kr(m.group(2)), int(m.group(3))), (base, over, round(rate * 100)), formula)
            S = R["근로소득세액공제"]
            t = art("소득세법", "59")
            self.assertIn(f"산출세액의 100분의 {round(S['기본비율'] * 100)}", t)
            rows2 = box_rows(paragraph(t, "①"))[1:]
            self.assertEqual(kr(rows2[0][0].replace(" 이하", "")), S["기준"])
            m = re.match(r"([\d천백억만 ,]+원)＋\(130만원을 초과하는 금액의 100분의 (\d+)\)", rows2[1][1])
            self.assertIsNotNone(m, rows2[1][1])
            self.assertEqual((kr(m.group(1)), int(m.group(2))), (S["초과기본"], round(S["초과비율"] * 100)))
            self.assertIn("1. 총급여액이 3천 300만원 이하인 경우: 74만원", t)
            self.assertIn("74만원 - [(총급여액 - 3천 300만원) × 8/1000]. 다만, 위 금액이 66만원보다 적은 경우에는 66만원", t)
            self.assertIn("66만원 - [(총급여액 - 7천만원) × 1/2]. 다만, 위 금액이 50만원보다 적은 경우에는 50만원", t)
            self.assertIn("50만원 - [(총급여액 - 1억2천만원) × 1/2]. 다만, 위 금액이 20만원보다 적은 경우에는 20만원", t)
            self.assertEqual([x.get("한도", x.get("최소")) for x in S["한도"]], [740_000, 660_000, 500_000, 200_000])
            self.assertRegex(paragraph(art("소득세법", "59조의4"), "⑨"),
                             rf"1\. 근로소득이 있는 거주자로서 제6항, 제52조제8항 및 「조세특례제한법」 제95조의2제[23]항에 따른 소득공제나 세액공제 신청을 하지 아니한 경우: 연 {R['표준세액공제_사업자']['근로소득자'] // 10000}만원")

    def test_vat_nondeductible(self):
        for R, art in self.each():
            X = R["매입세액_불공제"]
            t = paragraph(art("부가가치세법", "39"), "①")
            for item in X["항목"]:
                self.assertRegex(t, rf"(?m)^{item['호']}\. ")
            self.assertIn("5. 「개별소비세법」 제1조제2항제3호에 따른 자동차(운수업, 자동차판매업 등 대통령령으로 정하는 업종에 직접 영업으로 사용되는 것은 제외한다)의 구입과 임차 및 유지에 관한 매입세액", t)
            self.assertRegex(t, r"6\. (기업업무추진비|접대비) 및 이와 유사한 비용으로서 대통령령으로 정하는 비용의 지출에 관련된 매입세액")
            self.assertIn("20일 이내에 등록을 신청한 경우", t)
            t = art("부가가치세법 시행령", "19")
            for biz in X["승용차_제외업종"][:4]:
                self.assertIn(biz, t)
            self.assertIn("제19조 각 호에 따른 업종", art("부가가치세법 시행령", "78"))
            t = art("개별소비세법", "1")
            self.assertIn("배기량이 2천시시 이하인 승용자동차(배기량이 1천시시 이하인 것으로서 대통령령으로 정하는 규격의 것은 제외한다)", t)
            self.assertIn("캠핑용자동차", t)

    def test_dependents_and_losses(self):
        for R, art in self.each():
            Q = R["인적공제_요건"]
            t = art("소득세법", "50")
            self.assertIn(f"소득금액 합계액이 {Q['소득금액_이하'] // 10000}만원 이하인 사람(총급여액 {Q['근로소득만_총급여_이하'] // 10000}만원 이하의 근로소득만 있는 배우자를 포함한다)", t)
            self.assertIn(f"가. 거주자의 직계존속(직계존속이 재혼한 경우에는 그 배우자로서 대통령령으로 정하는 사람을 포함한다)으로서 {Q['나이']['직계존속_이상']}세 이상인 사람", t)
            self.assertRegex(t, rf"로서 {Q['나이']['직계비속_이하']}세 이하(\({Q['나이']['직계비속_이하']}세가 되는 날과 그 이전 기간을 말한다[^)]*\))?인 사람")
            self.assertIn(f"다. 거주자의 형제자매로서 {Q['나이']['형제자매_이하']}세 이하 또는 {Q['나이']['형제자매_이상']}세 이상인 사람", t)
            self.assertIn("장애인에 해당되는 경우에는 나이의 제한을 받지 아니한다", t)
            self.assertIn(f"1. {Q['나이']['경로우대_이상']}세 이상인 사람(이하 \"경로우대자\"라 한다)의 경우 1명당 연 100만원", art("소득세법", "51"))
            t = art("소득세법", "53")
            self.assertIn("다만, 직계비속ㆍ입양자의 경우에는 그러하지 아니하다", t)
            self.assertIn("직계존속이 주거 형편에 따라 별거하고 있는 경우에는", t)
            self.assertIn("과세기간 종료일 현재의 상황에 따른다", t)
            Lo = R["결손금"]
            t = art("소득세법", "45")
            self.assertIn(f"해당 이월결손금이 발생한 과세기간의 종료일부터 {Lo['이월공제_기간_년']}년 이내에 끝나는 과세기간의 소득금액을 계산할 때", t)
            self.assertIn("근로소득금액ㆍ연금소득금액ㆍ기타소득금액ㆍ이자소득금액ㆍ배당소득금액에서 순서대로 공제한다", t)
            self.assertIn("추계신고(제160조 및 제161조에 따라 비치ㆍ기록한 장부와 증명서류에 의하지 아니한 신고를 말한다. 이하 같다)를 하거나 제80조제3항 단서에 따라 추계조사결정하는 경우에는 적용하지 아니한다", t)

    def test_vat_prepayment_and_withholding_deadlines(self):
        for R, art in self.each():
            P = R["예정고지"]
            t = paragraph(art("부가가치세법", "48"), "③")
            self.assertIn(f"의 {round(P['비율'] * 100)}퍼센트(1천원 미만인 단수가 있을 때에는 그 단수금액은 버린다)로 결정하여", t)
            self.assertIn(f"1. 징수하여야 할 금액이 {P['최소징수'] // 10000}만원 미만인 경우", t)
            self.assertIn("2. 간이과세자에서 해당 과세기간 개시일 현재 일반과세자로 변경된 경우", t)
            self.assertIn("폐업할 때 자기생산ㆍ취득재화 중 남아 있는 재화는 자기에게 공급하는 것으로 본다", paragraph(art("부가가치세법", "10"), "⑥"))
            t = art("소득세법", "128")
            self.assertIn("그 징수일이 속하는 달의 다음 달 10일까지", t)
            self.assertRegex(t, r"그 징수일이 속하는 반기(\(半期\))?의 마지막 달의 다음 달 10일까지 납부할 수 있다")
            self.assertIn("직전 연도(신규로 사업을 개시한 사업자의 경우 신청일이 속하는 반기를 말한다. 이하 이 조에서 같다)의 상시고용인원이 20명 이하인 원천징수의무자(금융 및 보험업을 경영하는 자는 제외한다)",
                          art("소득세법 시행령", "186"))
            t = art("소득세법", "164")
            self.assertIn("다음 연도 2월 말일(제3호에 따른 사업소득과 제4호에 따른 근로소득 또는 퇴직소득, 제6호에 따른 기타소득 중 종교인소득 및 제7호에 따른 봉사료의 경우에는 다음 연도 3월 10일", t)
            self.assertIn("이 속하는 달의 다음 달 말일(휴업, 폐업 또는 해산한 경우에는", art("소득세법", "164조의3"))
            items = {x["이름"]: x for x in R["신고납부기한"]["항목"]}
            self.assertEqual(items["지급명세서 제출 (사업소득·근로소득)"]["월일"], "03-10")
            self.assertEqual(items["지급명세서 제출 (기타소득 등)"]["월말"], "02")

    def test_other_income(self):
        for R, art in self.each():
            O = R["기타소득"]
            t = art("소득세법 시행령", "87")
            pct60 = round(O["필요경비율"] * 100)
            self.assertIn(f"거주자가 받은 금액의 100분의 {round(O['필요경비율_상금'] * 100)}에 상당하는 금액을 필요경비로 한다", t)
            self.assertIn("다수가 순위 경쟁하는 대회에서 입상자가 받는 상금", t)
            # 2026.2.27 개정으로 경과 문구(70%, 2019년 이후 60%)가 지워지고 60%만 남았다
            self.assertRegex(t, rf"제15호 및 제19호의 기타소득에 대해서는 거주자가 받은 금액의 100분의 (70\(2019년 1월 1일이 속하는 과세기간에 발생한 소득분부터는 100분의 {pct60}\)|{pct60})에 상당하는 금액을 필요경비로 한다")
            self.assertIn(f"3. 그 밖의 기타소득금액(제21조제1항제21호의 기타소득금액은 제외한다)이 건별로 {O['과세최저한_기타소득금액_건별_이하'] // 10000}만원 이하인 경우", art("소득세법", "84"))
            self.assertIn(f"기타소득금액이 {O['분리과세_기타소득금액_이하'] // 10000}만원 이하이면서 제127조에 따라 원천징수", art("소득세법", "14"))
            self.assertIn(f"라. 그 밖의 기타소득에 대해서는 100분의 {round(O['원천징수세율'] * 100)}", art("소득세법", "129"))
            self.assertIn("19. 다음 각 목의 어느 하나에 해당하는 인적용역", art("소득세법", "21"))

    def test_minimum_tax(self):
        for R, art in self.each():
            M = R["최저한세_사업소득"]
            t = paragraph(art("조세특례제한법", "132"), "②")
            lo, hi = M["구간"]
            self.assertIn(f"산출세액에 100분의 {round(hi['비율'] * 100)}(산출세액이 {lo['산출세액_이하'] // 10_000_000}천만원 이하인 부분은 100분의 {round(lo['비율'] * 100)})", t)
            self.assertRegex(t, r"2\. 제8조, 제10조의2, 제16조, 제28조, 제28조의2, 제28조의3, (제28조의5, )?제86조의3 및 제132조의2에 따른 손금산입금액 및 소득공제금액")
            self.assertRegex(t, r"4\. 제6조, 제7조, .*에 따른 소득세의 면제 및 감면")
            self.assertIn("가. 제6조제1항 또는 제6항, ", t)

    def test_small_enterprise_table(self):
        """규칙 '소기업_기준.표'가 중소기업기본법 시행령 별표 3과 같은지 (조특령 제6조④ 준용)"""
        for R, art in self.each():
            self.assertRegex(art("조세특례제한법 시행령", "6"), r"「중소기업기본법 시행령」 별표 3을 준용하여 산정한 규모( 기준)? 이내인 기업")
            byl = law_text("중소기업기본법 시행령", R["법령버전"]["중소기업기본법 시행령"] + "_별표")
            sec = byl[byl.index("## [별표 3]"):byl.index("## [별표 4]")]
            codes = re.findall(r"│\s*\d+\.[^│]*│\s*([A-Z][A-Z0-9()제외,\s]*?)\s*│", sec)
            self.assertGreaterEqual(len(codes), 40)
            amounts = [int(x) for ln in sec.splitlines() if ln[:1] in "│├" for x in re.findall(r"(\d+)억원 이하", ln)]
            self.assertEqual(amounts, sorted(amounts, reverse=True))   # 표는 큰 기준부터 차례로
            T = R["소기업_기준"]["표"]
            strip = lambda c: re.sub(r"\(.*?\)", "", c.replace(" ", ""))  # noqa: E731 — '(E36 제외)'는 표에서 줄이 나뉜다
            self.assertEqual([strip(r_["분류기호"]) for r_ in T], [strip(c) for c in codes])
            self.assertEqual(sorted({r_["매출액_이하"] // 100_000_000 for r_ in T}), sorted(amounts))
            self.assertEqual(T[0]["매출액_이하"], amounts[0] * 100_000_000)
            j = next(r_ for r_ in T if r_["분류기호"] == "J")["매출액_이하"]
            self.assertEqual(j, (5_000_000_000 if R["귀속연도"] >= 2025 else 5_000_000_000))

    def test_vat_credits(self):
        for R, art in self.each():
            E = R["전자신고세액공제_부가세"]
            t = paragraph(art("조세특례제한법 시행령", "104조의5"), "④")
            self.assertIn(f"\"대통령령으로 정하는 금액\"이란 {won_kr(E['금액'])}", t)
            t = paragraph(art("조세특례제한법 시행령", "104조의5"), "③")
            self.assertIn("「부가가치세법」 제49조에 따른 확정신고 및 같은 법 제67조에 따른 신고", t)
            C = R["신용카드발행세액공제"]
            t = paragraph(art("부가가치세법", "46"), "①")
            y, mth, d = C["특례기한"].split("-")
            self.assertIn(f"3. 공제금액(연간 {C['특례후_연간한도'] // 10000}만원을 한도로 하되, {y}년 {int(mth)}월 {int(d)}일까지는 "
                          f"연간 {C['연간한도'] // 10_000_000}천만원을 한도로 한다): 발급금액 또는 결제금액의 "
                          f"{round(C['특례후_공제율'] * 100)}퍼센트({y}년 {int(mth)}월 {int(d)}일까지는 {C['공제율'] * 100:g}퍼센트로 한다)", t)
            t = paragraph(art("부가가치세법 시행령", "88"), "③")
            self.assertIn(f"사업장을 기준으로 {C['제외_직전연도공급가액_초과'] // 100_000_000}억원을 말한다", t)

    def test_diligent_filing_thresholds(self):
        for R, art in self.each():
            C = R["성실신고확인대상"]
            t = paragraph(art("소득세법 시행령", "133"), "①")
            for no, g in (("1", "가"), ("2", "나"), ("3", "다")):
                m = re.search(rf"^{no}\. .*: (\S+(?: \S+)?원)$", t, re.M)
                self.assertEqual(kr(m.group(1).replace(" ", "")), C[g], f"{no}호")
            self.assertIn("별표 3의3에 따른 사업서비스업을 영위하는 사업자의 경우에는 제3호에 따른 금액 이상", t)
            self.assertIn("5월 1일부터 6월 30일까지", paragraph(art("소득세법", "70조의2"), "②"))
            # 별표 3의3 제1호 사업서비스업 목록 = 규칙의 목록
            byl = (ROOT / "reference" / "law" / "소득세법시행령" / f"{R['법령버전']['소득세법 시행령']}_별표.md").read_text(encoding="utf-8")
            sec = byl[byl.index("[별표 3의3]"):byl.index("2. 보건업", byl.index("[별표 3의3]"))]
            names = re.findall(r"[가-힣]\. ([가-힣]+)\s*│", sec)
            self.assertEqual(names, C["사업서비스업"]["별표_업종"])
            # 업종코드 대응: 국세청 업종명에 해당 업종명(또는 명시한 대응)이 들어 있어야 한다
            if not R["경비율"]:
                continue
            rates = {r["업종코드"]: r["고시업종명"] for r in csv.DictReader(io.StringIO((ROOT / R["경비율"]).read_text(encoding="utf-8")))}
            alias = {"통관업": "관세사", "감정평가사업": "감정평가", "측량사업": "측량", "손해사정인업": "손해사정"}
            for code, biz in C["사업서비스업"]["업종코드"].items():
                self.assertIn(biz, C["사업서비스업"]["별표_업종"])
                key = alias.get(biz, re.sub(r"업$", "", biz))
                # 연도별 엑셀의 업종명이 다르다('통관 대리 및 관련서비스업', '기타 법무관련 서비스업(노무사)') — 별칭 또는
                # 별표 업종명의 3글자 이상 조각(공인노무사업 → '노무사')이 들어 있으면 같은 업종으로 본다
                if code in C["사업서비스업"].get("이름대조_예외", {}):
                    continue
                name = nows_(rates[code])
                stem = nows_(re.sub(r"업$", "", biz))
                parts = {stem[i:j] for i in range(len(stem)) for j in range(i + 3, len(stem) + 1)} | {nows_(key), stem}
                self.assertTrue(any(pt in name for pt in parts), f"{code} {rates[code]} ↔ {biz}")

    def test_diligent_business_requirements(self):
        for R, art in self.each():
            t = nows_(paragraph(art("소득세법 시행령", "118조의8"), "①"))
            self.assertIn(nows_("신용카드가맹점 및 현금영수증가맹점으로 모두 가입한 사업자"), t)
            self.assertIn(nows_("장부를 비치ㆍ기록하고, 그에 따라 소득금액을 계산하여 신고할 것"), t)
            self.assertIn(nows_("사업용계좌를 사용하여야 할 금액의 3분의 2 이상을 사용할 것"), t)
            self.assertEqual(len(R["성실사업자_요건"]["요건"]), 3)

    def test_expense_rate_notice(self):
        for R, _ in self.each():
            if not R["경비율"]:
                self.assertIn(R.get("상태"), ("잠정", "검토중"), "경비율 고시 없이 확정 규칙일 수 없다")
                continue
            gosi = (ROOT / R["경비율"]).parent / "고시.md"
            t = gosi.read_text(encoding="utf-8")
            rule = R["인적용역_초과율_기준금액"]
            self.assertIn(f"업종코드 {rule['업종코드_접두']}***", t)
            m = re.search(r"수입금액 (\S+원) 이하는 단순경비율 기본율", t)
            self.assertEqual(kr(m.group(1)), rule["값"])
            self.assertIn(f"{R['귀속연도']}년 귀속", t)

    def test_expense_rate_gosi_overrides(self):
        """엑셀과 고시 원문이 달라 고시 값을 쓴 업종(고시.md 끝 표)은 경비율.csv 에 고시 값으로 들어가 있어야 한다."""
        for R, _ in self.each():
            if not R["경비율"]:
                continue
            csv_path = ROOT / R["경비율"]
            t = (csv_path.parent / "고시.md").read_text(encoding="utf-8")
            rows = {r["업종코드"]: r for r in csv.DictReader(io.StringIO((csv_path).read_text(encoding="utf-8")))}
            for code, gosi in re.findall(r"^\| (\d{6}) \| [^|]+ \| ([^|]+) \|$", t, re.M):
                nums = [x.strip() for x in gosi.split("/")]
                r = rows[code]
                got = [r["단순경비율_기본"]] + ([r["단순경비율_초과"]] if len(nums) == 3 else []) + [r["기준경비율"]]
                self.assertEqual(got, nums, code)

    # ── 부가가치세 ────────────────────────────────────────────
    def test_vat(self):
        for R, art in self.each():
            self.assertIn(f"{round(R['부가가치세율']['값'] * 100)}퍼센트로 한다", art("부가가치세법", "30"))
            m = re.search(r"[“\"]대통령령으로 정하는 금액[”\"]이란 (\S+)을 말한다", paragraph(art("부가가치세법 시행령", "109"), "①"))
            self.assertEqual(kr(m.group(1)), R["간이과세_기준금액"]["값"])
            m = re.search(r"공급대가의 합계액이 (\S+) 미만이면", paragraph(art("부가가치세법", "69"), "①"))
            self.assertEqual(kr(m.group(1)), R["간이과세_납부면제_기준"]["값"])
            self.assertIn(f"공급대가에 {R['간이과세_매입공제율']['값'] * 100:g}퍼센트를 곱한 금액", art("부가가치세법", "63"))

    def test_bad_debt(self):
        for R, art in self.each():
            b = R["대손세액_비율"]
            self.assertIn(f"대손세액 = 대손금액 × {b['분모']}분의 {b['분자']}", paragraph(art("부가가치세법", "45"), "①"))

    def test_deemed_input_tax_rates(self):
        # 제42조① 표: 각 행 첫 줄의 '구분' 문구와 같은 줄의 '율' 칸을 대조 (행 순서대로)
        order = [("음식점_과세유흥", "개별소비세법"), ("음식점_개인", "가목외의음식점을경영하는"),
                 ("음식점_기타", "가목및나목외의사업자"), ("제조_떡방앗간등_개인", "과자점업,도정업"),
                 ("제조_중소기업_개인", "가목외의제조업을경영하는"), ("제조_기타", "가목및나목외의사업자"),
                 ("기타", "제1호및제2호외의사업")]
        nows = lambda s: re.sub(r"\s+", "", s)  # noqa: E731
        for R, art in self.each():
            block = re.search(r"```text\n(.*?)\n```", paragraph(art("부가가치세법", "42"), "①"), re.S).group(1)
            lines = [[nows(c) for c in ln.strip().strip("│").split("│")] for ln in block.split("\n") if "│" in ln]
            rate_col = "".join(c[-1] for c in lines)
            T = R["의제매입세액_공제율"]
            i = 0
            for key, phrase in order:
                while i < len(lines) and not any(phrase in c for c in lines[i][:-1]):
                    i += 1
                self.assertLess(i, len(lines), f"{key}: 표에서 '{phrase}' 행을 찾지 못했습니다")
                self.assertEqual(lines[i][-1], f"{T[key]['분모']}분의{T[key]['분자']}", key)
                i += 1
            sp = T["음식점_개인"]["특례"]
            y, mth, d = sp["종료일"].split("-")
            self.assertIn(f"과세표준{sp['과세표준_이하'] // 10**8}억원이하인경우에는{y}년{int(mth)}월{int(d)}일까지"
                          f"{sp['분모']}분의{sp['분자']}", rate_col)

    def test_deemed_input_tax_limits(self):
        for R, art in self.each():
            t = paragraph(art("부가가치세법 시행령", "84"), "②")
            y_, m_, d_ = R["의제매입세액_한도_개인"]["우대한도_종료일"].split("-")
            self.assertIn(f"{y_}년 {int(m_)}월 {int(d_)}일까지는", t)
            food = t[t.index("2. 음식점업을 경영하는 개인사업자"):t.index("3. 제2호 외의")]
            other = t[t.index("3. 제2호 외의"):]

            def tiers(txt):
                out = []
                for cond, pct_ in re.findall(r"과세표준이 (.+?)인 경우: 과세표준에 100분의 (\d+)", txt):
                    m = re.search(r"(\S+) 이하$", cond)
                    out.append({"과세표준_이하": kr(m.group(1)) if m else None, "비율": int(pct_) / 100})
                return out

            L = R["의제매입세액_한도_개인"]
            self.assertEqual(L["음식점"], tiers(food))
            self.assertEqual(L["기타"], tiers(other))

    def test_simplified_value_added_rates(self):
        for R, art in self.each():
            rows = box_rows(paragraph(art("부가가치세법 시행령", "111"), "②"))[1:]
            law = [(re.sub(r"^\d\.\s*", "", n), int(re.match(r"(\d+)퍼센트", p).group(1)) / 100) for n, p in rows]
            self.assertEqual(len(law), 6, "시행령 제111조② 표 형식이 바뀌었습니다")
            # 표 칸의 줄바꿈이 단어 중간에서 일어나므로 공백을 모두 지우고 비교
            nows = lambda s: re.sub(r"\s+", "", s)  # noqa: E731
            got = [(nows(v["업종"]), v["값"]) for k, v in R["간이과세_부가가치율"].items() if k != "근거"]
            self.assertEqual(sorted(got), sorted((nows(n), r) for n, r in law))


if __name__ == "__main__":
    unittest.main()
