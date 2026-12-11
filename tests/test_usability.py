"""처음 쓰는 사람이 걸리던 지점 (실사용 점검 2026-11-27).

- 조문 번호를 "제55조"처럼 넣어도 찾는다
- 규칙이 없는 연도의 기한 조회는 안내문으로 끝난다 (트레이스백 없음)
- 지난 신고기한은 보고서에 표시된다
- 피부양자 사업소득 기준선(500만원) 근처면 경고한다
- 지침·스킬·규칙이 저장소에 없는 도구나 폴더를 가리키지 않는다
"""

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import law  # noqa: E402
import report  # noqa: E402
from taxcalc.dependent import DependentInput, calculate  # noqa: E402


class Usability(unittest.TestCase):
    def test_article_number_forms(self):
        for given, want in [("55", "55"), ("제55조", "55"), ("55조", "55"), ("47조의4", "47조의4"), ("제47조의4", "47조의4"),
                            ("47의4", "47조의4"), ("제91조의18", "91조의18")]:
            self.assertEqual(law.norm_article(given), want, given)
        stem = law.in_force("소득세법", "2025-12-31")[1]
        self.assertIn("제55조(세율)", law.article("소득세법", stem, law.norm_article("제55조")))

    def test_deadlines_without_rules_is_a_message(self):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}  # 한글 Windows 콘솔(cp949)에서도 안내문을 UTF-8로 받는다
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "2099"], capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("2099년 귀속 규칙이 없어", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_past_deadline_is_flagged(self):
        a = report.calc.build_parser().parse_args(["income", "--year", "2023", "--revenue", "30000000", "--method", "장부", "--expenses", "10000000"])
        doc = report.build(a)
        self.assertIn("(지남)", doc)
        self.assertIn("이미 지난 기한이 있다", doc)
        self.assertIn("국세기본법 제45조의3", doc)

    def test_penalty_report_has_no_income_tax_deadline_table(self):
        a = report.calc.build_parser().parse_args(["penalty", "--year", "2025", "--deadline", "2025-07-25", "--unpaid", "1000000",
                                                   "--type", "무신고", "--filed", "2025-08-20", "--paid", "2025-08-20"])
        self.assertNotIn("## 3. 신고·납부 기한", report.build(a))

    def test_dependent_threshold_warning(self):
        near = calculate(DependentInput(소득귀속연도=2025, 사업소득금액=5_000_000, 재산세과세표준=0))
        self.assertTrue(any("같거나 가깝습니다" in w for w in near.warnings))
        far = calculate(DependentInput(소득귀속연도=2025, 사업소득금액=1_000_000, 재산세과세표준=0))
        self.assertFalse(any("같거나 가깝습니다" in w for w in far.warnings))

    def test_doctor_reports_usable_state(self):
        import doctor
        rows = doctor.check()
        self.assertEqual([k for s, k, _ in rows if s == "문제"], [])
        self.assertEqual({k for _, k, _ in rows}, {"Python", "계산 규칙", "경비율 고시", "법령 원문", "표본 계산", "법령 인증키"})

    def test_doctor_flags_wrong_folder(self):
        # ZIP 을 풀며 생긴 바깥 폴더에서 Claude 를 열면 설정이 적용되지 않는다 — doctor 가 알려 준다
        import doctor, os
        here = os.getcwd()
        try:
            os.chdir(ROOT.parent)
            rows = doctor.check()
        finally:
            os.chdir(here)
        self.assertIn(("문제", "연 폴더"), [(s, k) for s, k, _ in rows])
        self.assertIn(str(ROOT), next(d for _, k, d in rows if k == "연 폴더"))

    def test_docs_point_only_to_existing_tools_and_folders(self):
        docs = [ROOT / "CLAUDE.md", ROOT / "README.md", ROOT / "MAINTAINING.md", *(ROOT / "docs").glob("*.md"), *(ROOT / ".claude" / "skills").glob("*/SKILL.md"),
                *(ROOT / "reference" / "rules").glob("*.json"), *(ROOT / "reference" / "cases" / "topics").glob("*.md")]
        for p in docs:
            text = p.read_text(encoding="utf-8")
            for name in set(re.findall(r"tools/([A-Za-z_]+\.py)", text)):
                self.assertTrue((ROOT / "tools" / name).exists(), f"{p.name}: tools/{name} 없음")
            for d in set(re.findall(r"reference/([a-z\-]+)/", text)):
                self.assertTrue((ROOT / "reference" / d).is_dir(), f"{p.name}: reference/{d}/ 없음")
            for s in set(re.findall(r"`([a-z]+-[a-z\-]+)` 스킬", text)):
                self.assertTrue((ROOT / ".claude" / "skills" / s / "SKILL.md").exists(), f"{p.name}: {s} 스킬 없음")

    # ── 2026-11-28 추가: 부가세 입력 옵션, 사업자등록 기한, 업종 검색, 가산세 보고서 시행판, 2027년 잠정 규칙 ──
    def _calc(self, *argv):
        return report.calc.run(report.calc.build_parser().parse_args(list(argv)))

    def test_vat_tax_included_sales_and_credits(self):
        r = self._calc("vat-general", "--year", "2025", "--sales-incl", "55000000", "--purchase", "22000000", "--card-sales", "33000000", "--e-filing")
        self.assertEqual(r.values["과세공급가액"], 50_000_000)
        self.assertEqual(r.values["납부세액"], 3_000_000)
        self.assertEqual(r.values["전자신고공제"], 10_000)
        self.assertEqual(r.values["카드발행공제"], 429_000)          # 3,300만 × 1.3%
        self.assertEqual(r.values["차가감"], 3_000_000 - 10_000 - 429_000)

    def test_vat_card_credit_limits(self):
        # 공제 전 납부할 세액 한도 (부가가치세법 제46조②)
        r = self._calc("vat-general", "--year", "2025", "--sales", "10000000", "--purchase", "9900000", "--card-sales", "11000000")
        self.assertEqual(r.values["카드발행공제"], 100_000)
        # 연간 한도에서 이미 받은 금액을 뺀다
        r = self._calc("vat-general", "--year", "2025", "--sales", "900000000", "--card-sales", "990000000", "--card-credit-used", "9000000")
        self.assertEqual(r.values["카드발행공제"], 1_000_000)
        # 직전 연도 공급가액 10억 초과는 대상 아님
        r = self._calc("vat-general", "--year", "2025", "--sales", "900000000", "--card-sales", "990000000", "--prev-supply", "1100000000")
        self.assertEqual(r.values["카드발행공제"], 0)
        # 특례기한(2026-12-31) 뒤 공급분은 1%
        r = self._calc("vat-general", "--year", "2027", "--sales", "100000000", "--card-sales", "10000000")
        self.assertEqual(r.values["카드발행공제"], 100_000)

    def test_vat_simple_credits_never_refund(self):
        r = self._calc("vat-simple", "--year", "2025", "--sales", "소매음식=60000000", "--card-sales", "66000000", "--e-filing")
        self.assertEqual(r.values["납부세액"], 900_000)
        self.assertEqual(r.values["카드발행공제"], 858_000)
        self.assertEqual(r.values["전자신고공제"], 10_000)
        self.assertEqual(r.values["차가감"], 32_000)
        r = self._calc("vat-simple", "--year", "2025", "--sales", "소매음식=60000000", "--card-sales", "100000000", "--e-filing")
        self.assertEqual(r.values["차가감"], 0)

    def test_registration_deadline(self):
        import datetime as dt
        import deadlines
        rows = deadlines.registration(dt.date(2026, 3, 2))
        self.assertEqual(rows[0]["법정"], dt.date(2026, 3, 22))       # 개시일 다음 날부터 20일
        self.assertEqual(rows[0]["기한"], dt.date(2026, 3, 23))       # 일요일 → 다음날 (국세기본법 제5조①)
        self.assertEqual(rows[1]["기한"], dt.date(2026, 7, 20))       # 1기 종료 후 20일 (제39조①8호 단서)
        for y in (2023, 2024, 2025, 2026, 2027):
            stem = law.in_force("부가가치세법", f"{y}-12-31")[1]
            R = deadlines.rules(y)["사업자등록"]
            self.assertIn(f"사업 개시일부터 {R['신청기한_일수']}일 이내에", law.article("부가가치세법", stem, "8"))
            self.assertIn(f"과세기간이 끝난 후 {R['등록전매입세액_신청기한_일수']}일 이내에 등록을 신청한 경우", law.article("부가가치세법", stem, "39"))
        self.assertIn("「민법」에 따른다", law.article("국세기본법", law.in_force("국세기본법", "2026-12-31")[1], "4"))

    def test_industry_search_everyday_words(self):
        import industry
        _, rates, ksic = industry.load("2025")
        top = lambda q: [c for _, c in industry.search(q, rates, ksic)[0][:6]]  # noqa: E731
        self.assertIn("525101", top("쇼핑몰"))          # 전자상거래업
        self.assertIn("525101", top("온라인 판매"))
        self.assertIn("940909", top("개발자"))          # 컴퓨터프로그래머
        self.assertIn("552303", top("카페"))            # 커피숍
        self.assertEqual(top("커피 도매")[0], "512273")  # 띄어 쓴 말이 모두 든 업종명 우선
        self.assertEqual(industry.search("없는말없는말", rates, ksic)[0], [])
        for words in industry.ALIASES.values():        # 바꿔 찾는 말은 고시에 실제로 나오는 말이어야 한다
            for w in words:
                self.assertTrue(industry.search(w, rates, ksic)[0], w)

    def test_penalty_report_cites_version_at_deadline(self):
        a = report.calc.build_parser().parse_args(["penalty", "--year", "2025", "--deadline", "2026-07-27", "--unpaid", "1000000",
                                                   "--type", "무신고", "--filed", "2026-08-20", "--paid", "2026-08-20"])
        doc = report.build(a)
        self.assertIn("국세기본법 제47조의4(납부지연가산세)①1호  <sub>2026-07-01 시행판", doc)
        self.assertIn("납부일)의 전날까지의 기간", doc)                # 2026.7.1. 개편 문언
        self.assertIn("### 국세기본법 제48조(가산세 감면 등)②2호", doc)
        self.assertIn("가. 법정신고기한이 지난 후 1개월 이내에 기한 후 신고를 한 경우", doc)
        self.assertIn("## 3. 확인 필요", doc)                          # 기한표가 없으면 번호를 건너뛰지 않는다

    def test_long_term_care_ratio_rounding_from_2026_11(self):
        # 노인장기요양보험법 제9조① (2026.11.27. 시행), 부칙 제3조: 2026년 11월분부터 비율을 소수점 다섯째 자리에서 반올림
        v = self._calc("health-insurance", "--year", "2025", "--business-income", "30000000").values
        self.assertEqual(v["월장기요양_1"], 23_619)     # 179,750 × 0.1314
        v = self._calc("health-insurance", "--year", "2024", "--business-income", "30000000").values
        self.assertEqual(v["월장기요양_2"], 23_620)     # 2026년 1~10월분: 179,750 × 0.9448/7.19 (반올림 전 규정)

    def test_book_method_with_code_before_rates_notice(self):
        r = self._calc("income", "--year", "2027", "--revenue", "50000000", "--method", "장부", "--expenses", "10000000",
                       "--code", "940909", "--prev-revenue", "30000000", "--children", "1")
        self.assertTrue(any("간편장부대상자" in n for n in r.notes))
        self.assertTrue(any("잠정" in w for w in r.warnings))

    def _cli(self, tool, *argv):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        return subprocess.run([sys.executable, str(ROOT / "tools" / tool), *argv], capture_output=True, text=True, encoding="utf-8", env=env)

    def test_expense_rate_product_is_exact(self):
        # 36,000,000 × 64.1% = 23,076,000 (부동소수 오차로 23,075,999가 되면 안 된다)
        v = self._calc("income", "--year", "2025", "--revenue", "36000000", "--method", "단순경비율", "--code", "940909").values
        self.assertEqual(v["소득금액"], 12_924_000)

    def test_salary_local_tax_already_collected(self):
        # 근로소득 연말정산 결정세액의 10%는 회사가 지방소득세로 특별징수했다 (지방세법 제103조의15①)
        v = self._calc("income", "--year", "2025", "--revenue", "30000000", "--method", "장부", "--expenses", "45000000",
                       "--salary", "40000000", "--salary-tax-paid", "1500000").values
        self.assertEqual(v["지방소득세_납부추정"], 20_075 - 150_000)
        self.assertIn("특별징수에 대한 연말정산", law.article("지방세법", law.in_force("지방세법", "2025-12-31")[1], "103조의15"))

    def test_bad_input_is_a_message(self):
        for tool, argv, msg in [
            ("calc.py", ["income", "--year", "2025", "--revenue", "-5", "--method", "장부"], "0 이상"),
            ("calc.py", ["penalty", "--year", "2025", "--deadline", "2026-6-1", "--unpaid", "100"], "YYYY-MM-DD"),
            ("deadlines.py", ["--start", "2026-13-01"], "YYYY-MM-DD"),
            ("industry.py", ["12345"], "6자리"),
            ("industry.py", ["쇼핑몰", "--year", "2099"], "있는 연도"),
        ]:
            r = self._cli(tool, *argv)
            self.assertEqual(r.returncode, 1, argv)
            self.assertIn(msg, r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_law_short_names_and_confirmed_version(self):
        self.assertEqual(law.full_name("부가세법"), "부가가치세법")
        self.assertEqual(law.full_name("조특법시행령"), "조세특례제한법 시행령")
        self.assertEqual(law.full_name("소득세법 시행령"), "소득세법 시행령")
        r = self._cli("law.py", "find", "소득세법", "55", "--as-of", "2025-12-31")
        self.assertIn("확인해 둔 판", r.stdout)
        self.assertNotIn("사이에 다른 개정판", r.stdout)

    def test_card_sales_over_total_sales_warns(self):
        r = self._calc("vat-general", "--year", "2025", "--sales", "50000000", "--card-sales", "90000000")
        self.assertTrue(any("보다 큽니다" in w for w in r.warnings))

    def test_industry_alias_inside_longer_word(self):
        import industry
        _, rates, ksic = industry.load(None)
        hits, used = industry.search("과외선생", rates, ksic)
        self.assertTrue(hits)
        self.assertEqual(used, ["교습"])

    def test_filing_within_deadline_has_no_filing_penalty(self):
        # 국세기본법 제47조의2①: '법정신고기한까지 신고를 하지 아니한 경우' — 기한 안에 신고했으면 납부지연가산세만
        r = self._calc("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "3000000", "--filed", "2026-05-20", "--paid", "2026-06-10")
        rows = {s.항목: s.금액 for s in r.steps}
        self.assertEqual(rows["무신고가산세"], 0)
        self.assertEqual(rows["가산세 합계"], 5_940)                 # 3,000,000 × 9일 × 22/100,000
        self.assertIn("신고를 하지 아니한 경우", law.article("국세기본법", law.in_force("국세기본법", "2026-06-01")[1], "47조의2"))
        r = self._calc("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "3000000", "--type", "과소신고", "--filed", "2026-06-01", "--paid", "2026-06-01")
        self.assertEqual({s.항목: s.금액 for s in r.steps}["가산세 합계"], 0)
        r = self._calc("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "3000000", "--filed", "2026-06-02", "--paid", "2026-06-02")
        self.assertEqual({s.항목: s.금액 for s in r.steps}["무신고가산세"], 600_000)   # 하루라도 늦으면 그대로

    def test_industry_search_ignores_excluded_lines(self):
        import industry
        _, rates, ksic = industry.load("2025")
        codes = [c for _, c in industry.search("유튜버", rates, ksic)[0]]
        self.assertIn("940306", codes)             # 1인미디어콘텐츠창작자
        self.assertNotIn("940909", codes)          # 적용기준의 <제외> 목록에만 나온다
        self.assertNotIn("소프트웨어프리랜서", industry._included("◦컴퓨터 프로그래머(소프트웨어프리랜서 제외(→940926), 조율사 / <제외> / ·방과후강사(940925)"))

    def test_simplified_e_filing_note(self):
        r = self._calc("vat-simple", "--year", "2025", "--sales", "소매음식=60000000", "--e-filing")
        note = next(n for n in r.notes if "전자신고세액공제" in n)
        self.assertIn("간이과세자 신고", note)
        self.assertNotIn("1기·2기", note)

    # ── 반복 점검(2026-11-28)에서 나온 문제 ──────────────────────────────────────────
    def test_marriage_credit_only_in_its_years(self):
        base = ["--revenue", "60000000", "--method", "장부", "--expenses", "10000000", "--marriage"]
        r = self._calc("income", "--year", "2023", *base)                       # 규칙이 없는 연도: 중단하지 않고 알린다
        self.assertTrue(any("혼인세액공제가 없어" in w for w in r.warnings))
        self.assertTrue(any(s.항목 == "혼인세액공제" for s in self._calc("income", "--year", "2026", *base).steps))
        r = self._calc("income", "--year", "2027", *base)                       # 2026.12.31. 이전 혼인신고분까지
        self.assertFalse(any(s.항목 == "혼인세액공제" for s in r.steps))
        self.assertIn("2026년 12월 31일 이전에 혼인신고", law.article("조세특례제한법", law.in_force("조세특례제한법", "2026-11-28")[1], "92"))

    def test_vat_return_with_no_sales(self):
        self.assertEqual(self._calc("vat-general", "--year", "2025", "--sales", "0").values["차가감"], 0)

    def test_citations_keep_the_right_law(self):
        from taxcalc.common import rules
        cites = list(report.citations(rules(2025)["기타소득"]["근거"]))
        self.assertIn(("소득세법", "84조", "", "3"), cites)                      # '시행령 제87조' 뒤에 와도 법률 조문
        self.assertIn(("소득세법 시행령", "87조", "", ""), cites)
        self.assertNotIn("소득세법 시행령", {l for l, no, _, _ in cites if no in ("84조", "14조", "129조")})
        c = list(report.citations("부가가치세법 제39조①, 시행령 제77조(→소득세법 시행령 제78조)·제78조(→제19조 업종), 개별소비세법 제1조②3호"))
        self.assertEqual([x[:2] for x in c], [("부가가치세법", "39조"), ("부가가치세법 시행령", "77조"), ("소득세법 시행령", "78조"),
                                              ("부가가치세법 시행령", "78조"), ("부가가치세법 시행령", "19조"), ("개별소비세법", "1조")])

    def test_closure_report_and_bad_formats(self):
        a = report.calc.build_parser().parse_args(["vat-closure", "--closed", "2025-08-20", "--asset", "기타:20000000:2025-03-10", "--stock", "5000000"])
        self.assertIn("## 2. 근거 조문", report.build(a))
        for tool, argv in [("calc.py", ["vat-closure", "--closed", "2026-01-01", "--asset", "건물"]),
                           ("calc.py", ["vat-simple", "--year", "2025", "--sales", ""]),
                           ("calc.py", ["income", "--year", "2025", "--revenue", "50000000", "--method", "장부", "--relief", "startup", "--startup-employees", "x"]),
                           ("report.py", ["penalty", "--year", "2025", "--deadline", "내일", "--unpaid", "5"])]:
            r = self._cli(tool, *argv)
            self.assertEqual(r.returncode, 1, argv)
            self.assertTrue("입력 형식" in r.stderr or "형식으로 넣습니다" in r.stderr, r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_child_credit_age_label_follows_the_year(self):
        for year, age in ((2025, 8), (2026, 9), (2027, 10)):
            r = self._calc("income", "--year", str(year), "--revenue", "60000000", "--method", "장부", "--expenses", "10000000", "--children", "1")
            self.assertIn(f"{age}세 이상", next(s.산식 for s in r.steps if s.항목 == "자녀세액공제"))

    def test_bookkeeping_credit_not_for_double_entry_obligors(self):
        base = ["income", "--year", "2025", "--revenue", "80000000", "--method", "장부", "--expenses", "20000000", "--double-entry-credit", "--code", "722000"]
        ok = self._calc(*base, "--prev-revenue", "100000000")                   # 나그룹 1억5천만 미만: 간편장부대상자
        self.assertTrue(any(s.항목 == "기장세액공제" for s in ok.steps))
        no = self._calc(*base, "--prev-revenue", "200000000")
        self.assertFalse(any(s.항목 == "기장세액공제" for s in no.steps))
        self.assertIn("간편장부대상자", law.article("소득세법", law.in_force("소득세법", "2025-12-31")[1], "56조의2"))

    def test_sme_relief_rate_for_wholesale_retail_ksic(self):
        base = ["income", "--year", "2025", "--revenue", "300000000", "--method", "장부", "--expenses", "100000000", "--relief", "sme", "--relief-industry"]
        g = self._calc(*base, "--ksic", "G47").values
        j = self._calc(*base, "--ksic", "J62").values
        self.assertEqual(g["세액감면"] * 2, j["세액감면"])                       # 도매업등 10% vs 수도권 그 외 업종 20% (제7조①2호가·나목)
        self.assertEqual(self._calc(*base, "--ksic", "G47", "--outside-metro").values["세액감면"], g["세액감면"])

    def test_regional_premium_never_below_the_floor(self):
        from taxcalc.common import rules
        H = rules(2026)["건강보험"]
        low = H["지역가입자_하한적용_소득월액_이하"] * 12
        for income in (low, low + 12, low + 100):                           # 소득월액 28만원 바로 위: 요율로 계산하면 하한액보다 적다
            v = self._calc("health-insurance", "--year", "2025", "--business-income", str(income)).values
            self.assertEqual(v["월건강보험료_1"], H["월보험료_하한_지역가입자"], income)
        self.assertIn("지역가입자의 월별 보험료액", law.article("국민건강보험법 시행령", law.in_force("국민건강보험법 시행령", "2026-11-28")[1], "32"))

    def test_industry_code_without_ksic_link(self):
        from taxcalc.industry_groups import classify
        c = classify("381007", 2025)                                            # 제조 / 기타 소사장제 — KSIC 연계표에 없음
        self.assertEqual(c.장부그룹.값, "나")
        self.assertTrue(any("KSIC 연계표에 없어" in x for x in c.안내))

    # ── 에이전트 실사용 테스트 웨이브 1 (2026-11-28) ─────────────────────────────────
    def test_global_options_after_subcommand(self):
        for tool, argv in (("report.py", ["penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "1000", "--no-log"]),
                           ("calc.py", ["vat-prepay", "--year", "2025", "--prev-tax", "1200000", "--json"])):
            r = self._cli(tool, *argv)
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertIn('"예정고지"', self._cli("calc.py", "vat-prepay", "--year", "2025", "--prev-tax", "1200000", "--json").stdout)

    def test_late_filing_penalty_compares_no_bookkeeping_and_shows_grace_dates(self):
        base = ["penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "3000000", "--filed", "2026-11-28", "--paid", "2026-11-28"]
        r = self._calc(*base)
        self.assertTrue(any("2026-12-01까지 20%" in n for n in r.notes))            # 기한 후 6개월 = 2026.12.1.
        self.assertTrue(any("--calculated-tax" in n for n in r.notes))
        big = {s.항목: s.금액 for s in self._calc(*base, "--calculated-tax", "5000000").steps}
        self.assertEqual(big["무기장가산세"], 1_000_000)                             # 산출세액 500만 × 20% > 무신고 60만
        self.assertNotIn("기한 후 신고 감면", big)
        small = {s.항목: s.금액 for s in self._calc(*base, "--calculated-tax", "2000000").steps}
        self.assertEqual(small["무신고가산세"], 600_000)
        self.assertIn("가산세액이 큰 가산세만 적용", law.article("국세기본법", law.in_force("국세기본법", "2026-06-01")[1], "47조의2"))

    def test_refund_after_deadline_note(self):
        a = report.calc.build_parser().parse_args(["income", "--year", "2025", "--revenue", "36000000", "--method", "단순경비율", "--code", "940926",
                                                   "--withheld", "36000000", "--prev-revenue", "20000000"])
        self.assertIn("낼 세액이 없으면 붙지 않고", report.build(a))
        self.assertIn("무신고납부세액", law.article("국세기본법", law.in_force("국세기본법", "2026-06-01")[1], "47조의2"))

    def test_industry_words_without_quotes_and_clothing_retail(self):
        r = self._cli("industry.py", "옷", "소매", "-n", "3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("소매 / 여자겉옷", r.stdout)
        self.assertIn("523234", self._cli("industry.py", "옷가게", "-n", "5").stdout)

    def test_rule_name_suggestions(self):
        r = self._cli("law.py", "rule", "간이과세", "--year", "2026")
        self.assertIn("비슷한 이름: 간이과세_기준금액", r.stderr)

    def test_deemed_input_limit_row_always_shown(self):
        r = self._calc("vat-general", "--year", "2026", "--sales", "50000000", "--farm-purchase", "5000000", "--farm-type", "음식점_개인")
        row = next(s for s in r.steps if s.항목 == "의제매입세액 한도")
        self.assertIn("한도 이내", row.산식)

    # ── 에이전트 실사용 테스트 웨이브 2 (2026-11-28) ─────────────────────────────────
    def test_small_business_has_no_bookkeeping_penalty(self):
        base = ["penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "2764900", "--filed", "2026-11-28", "--paid", "2026-11-28", "--calculated-tax", "5754900"]
        small = {s.항목: s.금액 for s in self._calc(*base, "--prev-revenue", "9000000").steps}
        self.assertNotIn("무기장가산세", small)                                    # 직전연도 900만 < 4,800만 → 소규모사업자
        self.assertEqual(small["무신고가산세"], 552_980)
        self.assertNotIn("무기장가산세", {s.항목 for s in self._calc(*base, "--new-business").steps})
        self.assertIn("무기장가산세", {s.항목 for s in self._calc(*base, "--prev-revenue", "60000000").steps})
        self.assertTrue(any("--prev-revenue" in w for w in self._calc(*base).warnings))

    def test_salary_without_year_end_settlement_warns(self):
        r = self._calc("income", "--year", "2026", "--revenue", "6000000", "--method", "장부", "--salary", "60000000")
        self.assertTrue(any("--salary-tax-paid" in w for w in r.warnings))
        self.assertTrue(any("--deductions" in n for n in r.notes))

    def test_simplified_taxpayer_has_no_deemed_input_credit(self):
        r = self._calc("vat-simple", "--year", "2026", "--sales", "소매음식=45000000")
        self.assertTrue(any("의제매입세액공제가 없습니다" in n for n in r.notes))
        self.assertIn("삭제", law.article("부가가치세법", law.in_force("부가가치세법", "2026-11-28")[1], "65"))

    def test_closure_interior_guidance_and_ruling_saved(self):
        a = report.calc.build_parser().parse_args(["vat-closure", "--closed", "2026-12-20", "--asset", "기타:30000000:2023-01-10", "--stock", "3000000"])
        doc = report.build(a)
        self.assertIn("서삼46015-10418", doc)
        self.assertIn("기타의 감가상각자산", (ROOT / "reference" / "cases" / "nts" / "010000000000052377.md").read_text(encoding="utf-8"))

    def test_other_income_cites_the_statute_not_the_decree(self):
        a = report.calc.build_parser().parse_args(["other-income", "--year", "2026", "--paid", "500000"])
        doc = report.build(a)
        self.assertIn("### 소득세법 제129조(원천징수세율)", doc)
        self.assertNotIn("소득세법 시행령 제129조", doc)

    def test_calc_accepts_no_log_and_industry_prints_ksic(self):
        self.assertEqual(self._cli("calc.py", "other-income", "--year", "2026", "--paid", "500000", "--no-log").returncode, 0)
        self.assertIn("--ksic 값: J58", self._cli("industry.py", "722000").stdout)

    def test_monitor_is_a_computer_peripheral(self):
        r = self._calc("depreciation", "--year", "2026", "--cost", "1500000", "--start", "2026-06-01", "--asset", "모니터")
        self.assertEqual(r.values["즉시상각"], 1_500_000)
        self.assertIn("그 주변기기를 포함한다", law.article("소득세법 시행령", law.in_force("소득세법 시행령", "2026-11-28")[1], "67조"))

    # ── 에이전트 실사용 테스트 웨이브 3 (2026-11-28) ─────────────────────────────────
    def test_children_credit_reminder_when_dependents_given(self):
        r = self._calc("income", "--year", "2025", "--revenue", "60000000", "--method", "장부", "--expenses", "20000000",
                       "--dependent", "배우자:40:0", "--dependent", "직계비속:10:0")
        self.assertTrue(any("--children 1" in w for w in r.warnings))
        r = self._calc("income", "--year", "2025", "--revenue", "60000000", "--method", "장부", "--expenses", "20000000",
                       "--dependent", "직계비속:5:0")                                # 8세 미만은 자녀세액공제 대상 아님
        self.assertFalse(any("--children" in w for w in r.warnings))

    def test_penalty_notes_for_vat_invoice_summary_and_double_entry(self):
        r = self._calc("penalty", "--year", "2026", "--deadline", "2026-07-27", "--unpaid", "2000000", "--filed", "2026-11-28", "--paid", "2026-11-28")
        self.assertTrue(any("세금계산서합계표" in n for n in r.notes))
        self.assertTrue(any("제70조④" in n for n in r.notes))
        self.assertIn("신고를 하지 아니한 것으로 본다", law.article("소득세법", law.in_force("소득세법", "2026-06-01")[1], "70"))

    def test_personal_service_codes_do_not_decide_exemption(self):
        self.assertIn("면세 여부를 정하지 않는다", self._cli("industry.py", "--personal").stdout)

    def test_skill_guides_amended_returns_and_double_entry(self):
        s = (ROOT / ".claude" / "skills" / "tax-consult" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("제45조의2", s)
        self.assertIn("제70조④", s)
        self.assertIn("법정신고기한이 지난 후 5년 이내", law.article("국세기본법", law.in_force("국세기본법", "2026-11-28")[1], "45조의2"))


    # --- 웨이브 4: 남은 한계 정리 ---
    def test_penalty_comparison_order_only_flagged_when_it_matters(self):
        base = ("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "1000000", "--filed", "2026-06-25",
                "--paid", "2026-06-25", "--prev-revenue", "60000000")
        r = self._calc(*base, "--calculated-tax", "800000")      # 무기장 16만: 감면 전 무신고 20만보다 작고 감면 후 10만보다 큼
        self.assertEqual(r.values["신고가산세"], 160_000)
        self.assertTrue(any("비교 순서에 따라 결과가 갈립니다" in w for w in r.warnings))
        for tax, pen in (("1100000", 220_000), ("400000", 200_000)):   # 어느 순서로 비교해도 결론이 같다
            r = self._calc(*base, "--calculated-tax", tax)
            self.assertEqual(r.values["신고가산세"], pen)
            self.assertFalse(any("비교 순서" in w for w in r.warnings))

    def test_vat_sales_summary_penalty(self):
        r = self._calc("penalty", "--year", "2026", "--deadline", "2026-07-27", "--unpaid", "3000000", "--filed", "2026-08-10",
                       "--paid", "2026-08-10", "--sales-summary", "30000000")
        self.assertEqual(r.values["합계표"], 75_000)               # 0.5% = 15만, 1개월 이내 제출 50% 감면
        r = self._calc("penalty", "--year", "2026", "--deadline", "2026-07-27", "--unpaid", "3000000", "--filed", "2026-10-10",
                       "--paid", "2026-10-10", "--sales-summary", "30000000")
        self.assertEqual(r.values["합계표"], 150_000)
        self.assertTrue(any("시행령 제108조⑥" in n for n in r.notes))

    def test_grace_period_ends_on_month_end_by_civil_law(self):
        # 기한 6/30 → 다음 날(7/1)부터 1개월 = 7/31 (민법 제160조②)
        r = self._calc("penalty", "--year", "2025", "--deadline", "2026-06-30", "--unpaid", "1000000", "--filed", "2026-07-31", "--paid", "2026-07-31")
        self.assertEqual(r.values["감면"], 100_000)
        self.assertTrue(any("2026-07-31까지 50%" in n for n in r.notes))

    def test_bookless_penalty_with_underreporting_and_on_time_filing(self):
        r = self._calc("penalty", "--year", "2025", "--type", "과소신고", "--deadline", "2026-06-01", "--unpaid", "1000000", "--filed", "2026-08-01",
                       "--paid", "2026-08-01", "--calculated-tax", "5000000", "--prev-revenue", "100000000")
        self.assertEqual(r.values["신고가산세"], 1_000_000)        # 제47조의3⑥ → 제47조의2⑥: 큰 것
        r = self._calc("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "0", "--filed", "2026-05-20", "--paid", "2026-05-20",
                       "--calculated-tax", "4000000", "--prev-revenue", "100000000")
        self.assertEqual(r.values["가산세합계"], 800_000)

    def test_sales_summary_filed_on_time_has_no_penalty(self):
        r = self._calc("penalty", "--year", "2026", "--deadline", "2026-01-26", "--unpaid", "100000", "--filed", "2026-01-20", "--paid", "2026-01-20", "--sales-summary", "10000000")
        self.assertEqual(r.values["합계표"], 0)

    def test_foreign_currency_income_rulings_saved(self):
        for doc in ("200000000000014121", "200000000000009151"):
            self.assertTrue((ROOT / "reference" / "cases" / "nts" / f"{doc}.md").exists(), doc)
        s = (ROOT / ".claude" / "skills" / "tax-consult" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("서면-2025-소득-0189", s)
        self.assertIn("시행령 제59조", s)

    # ── 에이전트 실사용 테스트 웨이브 5 (2026-11-29)
    def test_region_bare_gu_names(self):
        import region
        self.assertEqual(region.judge("마포구", None)["startup_area"], "수도권과밀억제권역")   # 서울 구 이름만
        self.assertEqual(region.judge("부평구", None)["startup_area"], "수도권과밀억제권역")   # 인천 구 이름만
        for gu in ("중구", "강서구", "동구"):                                                   # 다른 광역시에도 있는 이름
            self.assertEqual(region.judge(gu, None)["권역"], "확인 필요", gu)
        self.assertEqual(region.judge("부산 중구", None)["권역"], "수도권 아님")
        self.assertEqual(region.judge("서울 강서구", None)["권역"], "과밀억제권역")

    def test_report_citations_scoped_by_paragraph_and_addenda(self):
        cites = list(report.citations("조세특례제한법 제104조의8②, 시행령 제104조의5③④ (간이과세자는 납부세액 한도 — 조세특례제한법 제104조의8② 단서)"))
        self.assertNotIn(("조세특례제한법 시행령", "104조의8", "②", ""), cites)
        cites = list(report.citations("국세기본법 제47조의4①1호(개정 문언 — 부칙(법률 제21212호) 제3조: 종전 규정), 시행령 제27조의4①"))
        self.assertNotIn(("국세기본법", "3조", "", ""), cites)
        a = report.calc.build_parser().parse_args(["vat-simple", "--year", "2025", "--sales", "소매음식=72000000", "--purchase", "22000000",
                                                   "--card-sales", "60000000", "--e-filing"])
        doc = report.build(a)
        self.assertNotIn("시행령 제104조의8", doc)
        self.assertNotIn("제104조의5(전자신고 등에 대한 세액공제)③  <sub>2026-05-22", doc)   # 소득세 항목의 판이 부가세 ③에 번지지 않게

    def test_simple_vat_late_filing_efile_note(self):
        r = self._calc("vat-simple", "--year", "2025", "--sales", "소매음식=72000000", "--purchase", "22000000", "--card-sales", "60000000", "--e-filing")
        self.assertTrue(any("기한 후 신고" in n and "제104조의5③" in n for n in r.notes))

    def test_penalty_amendment_tier_hint_and_warnings(self):
        r = self._calc("penalty", "--year", "2025", "--type", "과소신고", "--deadline", "2029-06-01", "--unpaid", "2000000",
                       "--filed", "2029-07-05", "--paid", "2029-07-05")
        hint = [w for w in r.warnings if "2029-07-02까지 수정신고하면" in w]   # 1개월 말일 7.1.(일) → 7.2. (민법 제161조)
        self.assertTrue(hint, r.warnings)
        self.assertIn("90%", hint[0])
        self.assertFalse(any("무기장가산세" in w for w in r.warnings))        # 과소신고에는 무관
        self.assertTrue(any("지방소득세" in n for n in r.notes))
        r = self._calc("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "1000000", "--filed", "2027-07-01", "--paid", "2027-07-01")
        self.assertFalse(any("신고이" in n for n in r.notes))

    def test_dependent_cohabit_spouse_margin(self):
        base = ["dependent-check", "--year", "2025", "--relation", "부모", "--business-income", "4200000", "--pension", "15000000", "--property-base", "400000000"]
        r = self._calc(*base)
        self.assertTrue(any("--apart 를 주지 않아" in n for n in r.notes))
        self.assertTrue(any("800,000 남았습니다" in w for w in r.warnings))
        self.assertTrue(any("제19조②" in w for w in r.warnings))
        r = self._calc(*base, "--cohabit-unknown")
        self.assertEqual(r.values["부양요건"], "확인 필요")
        r = self._calc(*base, "--spouse-income", "0")
        self.assertEqual(r.values["배우자_소득요건"], "충족")
        self.assertEqual(r.values["판정"], "충족")
        self.assertFalse(any("배우자의 소득으로 한 번 더" in w or "--spouse-income <" in w for w in r.warnings))
        r = self._calc(*base, "--spouse-income", "25000000")
        self.assertEqual(r.values["판정"], "불충족")

    def test_other_income_local_tax_year_and_bracket(self):
        r = self._calc("other-income", "--year", "2027", "--paid", "3000000", "--paid", "4000000", "--base", "45000000")
        self.assertTrue(any("지방소득세" in n and "14,000 환급" in n for n in r.notes))
        self.assertTrue(any("한 해의 기타소득금액 합계" in w for w in r.warnings))
        self.assertTrue(any("다음 세율 구간" in w and "5,000,000 남았습니다" in w for w in r.warnings))
        a = report.calc.build_parser().parse_args(["other-income", "--year", "2026", "--paid", "3000000", "--base", "45000000"])
        doc = report.build(a)
        self.assertNotIn("중간예납", doc)
        self.assertNotIn("성실신고확인", doc)

    def test_startup_docs_wave5(self):
        s = (ROOT / ".claude" / "skills" / "startup-setup" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("서면-2015-소득-22431", s)
        self.assertIn("가장 이른 날을 기준으로 기한", s)
        self.assertTrue((ROOT / "reference" / "cases" / "nts" / "010000000000184704.md").exists())
        t = (ROOT / "reference" / "cases" / "topics" / "인적용역면세.md").read_text(encoding="utf-8")
        self.assertIn("브랜드 협찬", t)

    def test_wave5_open_issues_resolved_or_narrowed(self):
        t = (ROOT / "reference" / "cases" / "hometax" / "전자신고세액공제_기한후신고.md").read_text(encoding="utf-8")
        self.assertIn("기한후·수정신고", t)
        self.assertIn("제104조의5", t)
        r = self._calc("vat-general", "--year", "2025", "--sales", "10000000", "--e-filing")
        self.assertTrue(any("홈택스 상담사례" in n for n in r.notes))
        f = (ROOT / "reference" / "cases" / "topics" / "인적용역면세.md").read_text(encoding="utf-8")
        for doc in ("010000000000034268", "200000000000019670", "200000000000019811"):
            self.assertIn(doc, f)
            self.assertTrue((ROOT / "reference" / "cases" / "nts" / f"{doc}.md").exists(), doc)


    def test_wave6_late_filing_and_creator_guidance(self):
        # 조특법 제128조②: 기한 후 신고에는 제6조·제7조 감면 배제 (법령 원문과 대조)
        laws = sorted((ROOT / "reference" / "law" / "조세특례제한법").glob("*.md"))
        text = next(x for x in (p.read_text(encoding="utf-8") for p in reversed(laws)) if "### 제128조(" in x)
        art = text.split("### 제128조(")[1].split("\n### ")[0]
        p2 = art.split("\n② ")[1].split("\n③ ")[0]
        self.assertIn("「국세기본법」 제45조의3에 따라 기한 후 신고를 하는 경우", p2)
        self.assertIn("제6조, 제7조", p2)
        base = ("income", "--year", "2025", "--revenue", "80000000", "--method", "장부", "--expenses", "30000000",
                "--relief", "startup", "--relief-industry", "--startup-year", "2024", "--first-income-year", "2024",
                "--youth", "--startup-area", "수도권외", "--e-filing")
        ok = self._calc(*base)
        self.assertGreater(ok.values["세액감면"], 0)
        self.assertTrue(any("제128조②" in n and "--late-filing" in n for n in ok.notes))
        late = self._calc(*base, "--late-filing")
        self.assertEqual(late.values["세액감면"], 0)
        self.assertTrue(any("제128조②" in w for w in late.warnings))
        self.assertFalse(any(s.항목 == "전자신고세액공제" for s in late.steps))
        self.assertGreater(late.values["납부세액"], ok.values["납부세액"])
        for cmd in (("vat-general", "--year", "2025", "--sales", "10000000"), ("vat-simple", "--year", "2025", "--sales", "소매음식=60000000")):
            on = self._calc(*cmd, "--e-filing")
            off = self._calc(*cmd, "--e-filing", "--late-filing")
            self.assertTrue(any(s.항목 == "전자신고세액공제" for s in on.steps), cmd)
            self.assertFalse(any(s.항목 == "전자신고세액공제" for s in off.steps), cmd)
            self.assertTrue(any("기한 후 신고라" in n for n in off.notes), cmd)
        h = (ROOT / "reference" / "cases" / "hometax" / "전자신고세액공제_기한후신고.md").read_text(encoding="utf-8")
        for word in ("call.nts.go.kr", "제128조②", "--late-filing"):
            self.assertIn(word, h)
        g = (ROOT / "reference" / "cases" / "hometax" / "1인미디어창작자_국세청안내.md").read_text(encoding="utf-8")
        for word in ("940306", "921505", "광고주와 직접 광고계약", "200000000000009675"):
            self.assertIn(word, g)
        self.assertTrue((ROOT / "reference" / "cases" / "nts" / "200000000000009675.md").exists())
        self.assertIn("1인미디어창작자_국세청안내.md", (ROOT / "reference" / "cases" / "topics" / "인적용역면세.md").read_text(encoding="utf-8"))
        self.assertIn("제128조②", (ROOT / ".claude" / "skills" / "startup-setup" / "SKILL.md").read_text(encoding="utf-8"))


    def test_wave7_late_filing_combined_and_relief_bars(self):
        base = ("income", "--year", "2025", "--revenue", "80000000", "--method", "장부", "--expenses", "30000000",
                "--relief", "startup", "--relief-industry", "--startup-year", "2024", "--first-income-year", "2024",
                "--youth", "--startup-area", "수도권외", "--e-filing", "--late-filing")
        r = self._calc(*base, "--filed", "2026-12-10")
        # 감면·전자신고공제 없는 결정세액 5,945,000 + 무신고 20% 1,189,000 + 납부지연 191일 × 22/100,000
        self.assertEqual(r.values["결정세액"], 5_945_000)
        self.assertEqual(r.values["기한후_가산세"], 1_189_000 + 249_808)
        self.assertEqual(r.values["기한후_납부합계"], 5_945_000 + 1_438_808)
        names = [s.항목 for s in r.steps]
        self.assertIn("세액감면 (기한 후 신고 — 적용 배제)", names)
        self.assertIn("전자신고세액공제 (기한 후 신고 — 대상 아님)", names)
        self.assertFalse(any("전자신고세액공제" in n and "더 받을 수" in n for n in r.notes))
        self.assertFalse(any(n.startswith("[가산세] 부가가치세") for n in r.notes))
        # 추계 + 무기장: 무기장가산세를 두 번 넣지 않는다
        e = self._calc("income", "--year", "2025", "--revenue", "30000000", "--method", "단순경비율", "--code", "940306",
                       "--prev-revenue", "60000000", "--late-filing", "--filed", "2026-06-20")
        inpen = e.values["가산세"]
        self.assertGreater(inpen, 0)
        self.assertEqual(e.values["기한후_납부합계"], e.values["납부세액"] - inpen + e.values["기한후_가산세"])
        # 부가세
        v = self._calc("vat-general", "--year", "2025", "--sales", "20000000", "--late-filing", "--filed", "2026-02-10", "--period", "2")
        self.assertEqual(v.values["기한후_가산세"], 400_000 - 200_000 + 6_600)
        self.assertFalse(any("종합소득세라면" in n for n in v.notes))
        with self.assertRaises(SystemExit):
            self._calc("vat-general", "--year", "2025", "--sales", "20000000", "--late-filing", "--filed", "2026-02-10")
        s = self._calc("vat-simple", "--year", "2025", "--sales", "소매음식=60000000", "--late-filing", "--filed", "2026-03-10")
        self.assertEqual(s.values["기한후_납부합계"], s.values["차가감"] + s.values["기한후_가산세"])
        # 기한 안 신고일이면 경고만
        w = self._calc("vat-simple", "--year", "2025", "--sales", "소매음식=60000000", "--late-filing", "--filed", "2026-01-20")
        self.assertNotIn("기한후_가산세", w.values)
        self.assertTrue(any("기한 후 신고가 아니니" in x for x in w.warnings))
        # 제128조④ 감면 배제, ③ 안내
        on = self._calc(*base[:-2])
        self.assertTrue(any("제128조③" in n for n in on.notes))
        bar = self._calc(*base[:-2], "--relief-bar", "account")
        self.assertEqual(bar.values["세액감면"], 0)
        self.assertIn("세액감면 (의무 불이행 — 적용 배제)", [s.항목 for s in bar.steps])
        # 보고서 근거 조문에 제128조②가 들어간다
        md = report.build(report.calc.build_parser().parse_args(list(base) + ["--filed", "2026-12-10"]))
        self.assertIn("조세특례제한법 제128조②", md.split("## 2. 근거 조문")[1])

    def test_wave7_page_watch_list(self):
        import json
        W = json.loads((ROOT / "reference" / "cases" / "hometax" / "watch.json").read_text(encoding="utf-8"))
        ids = {p["id"] for p in W["pages"]}
        self.assertEqual(len(ids), len(W["pages"]))
        for p in W["pages"]:
            self.assertTrue(p["url"].startswith("https://"), p["id"])
            self.assertRegex(p.get("sha256", ""), r"^[0-9a-f]{64}$", p["id"])
            for doc in p["cited_in"]:
                path = ROOT / doc
                self.assertTrue(path.exists(), doc)
                if doc.startswith("reference/cases/hometax/"):
                    self.assertIn(p["url"].split("?")[1].split("&")[-1] if "nts.go.kr/nts" in p["url"] else p["url"].split("//")[1][:12],
                                  path.read_text(encoding="utf-8"), p["id"])
        sys.path.insert(0, str(ROOT / "tools"))
        import watch_pages
        frag = 'class="dep03_btn">제목</button><div>본문&nbsp;내용 <script>x()</script>조회수 1,234</div>'
        self.assertEqual(watch_pages.text_of(watch_pages.cut(frag, None, None).split('">', 1)[1]), "제목 본문 내용")


    def test_wave6_conversion_rates_year_and_notes(self):
        c = self._calc("vat-conversion-stock", "--changed", "2026-07-01", "--stock", "3000000",
                       "--asset", "기타:22000000:2022-05-01", "--asset", "기타:5500000:2026-02-01")
        # 재고: 3,000,000 × 10/110 × (1 − 0.055) / 2026 상반기 취득 기타자산: 경과 1 → 50%
        self.assertEqual(c.values["재고매입세액"], 257_727 + int(5_500_000 * 0.5 * 10 / 110 * 0.945))
        self.assertTrue(any("2년이 지나" in s.산식 for s in c.steps))
        est = self._calc("income", "--year", "2026", "--revenue", "48000000", "--method", "기준경비율", "--code", "749910",
                         "--main-expenses", "4000000", "--prev-revenue", "30000000", "--rates-year", "2025")
        self.assertEqual(est.values["경비율_추정연도"], 2025)
        self.assertTrue(any("참고 추정" in w for w in est.warnings))
        with self.assertRaises(SystemExit):
            self._calc("income", "--year", "2025", "--revenue", "48000000", "--method", "기준경비율", "--code", "749910", "--rates-year", "2024")
        s = self._calc("vat-simple", "--year", "2026", "--sales-code", "930207=60000000", "--until-june")
        self.assertTrue(any("1월 1일~6월 30일" in n for n in s.notes))
        self.assertFalse(any("간이과세 기준" in w for w in s.warnings))
        f = self._calc("vat-general", "--year", "2026", "--sales-incl", "132000000", "--farm-purchase", "40000000",
                       "--farm-type", "음식점_개인", "--farm-base", "120000000")
        self.assertTrue(any("과세기간(6개월)" in n for n in f.notes))
        self.assertTrue(any("시장에서 현금" in n for n in f.notes))
        rows = report.deadline_rows(2026, "vat-general", 2)
        self.assertTrue(rows and all("2기" in r["이름"] for r in rows))
        rows = report.deadline_rows(2026, "vat-simple", "until-june")
        self.assertEqual(rows[0]["기한"].isoformat(), "2026-07-27")
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "law.py"), "find", "부가가치세법", "시행령", "86", "--as-of", "2026-11-30"],
                             capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertIn("제86조", out.stdout)


    def test_wave7_joint_business_rent_alias_and_prepay_rows(self):
        j = self._calc("income", "--year", "2025", "--revenue", "180000000", "--method", "장부", "--expenses", "120000000",
                       "--code", "552303", "--prev-revenue", "150000000", "--joint-share", "0.6", "--withheld", "10000000")
        self.assertEqual(j.values["소득금액"], 36_000_000)
        self.assertEqual(j.values["장부의무"], "복식부기의무자")          # 공동사업장 전체 직전연도 수입으로 판정
        self.assertTrue(any("제70조④" in w for w in j.warnings))
        self.assertTrue(any("10,000,000 × 3% × 손익분배 0.6" in s.산식 for s in j.steps))
        with self.assertRaises(SystemExit):
            self._calc("income", "--year", "2025", "--revenue", "1000", "--method", "장부", "--joint-share", "1.5")
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "industry.py"), "상가", "임대"], capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        self.assertIn("비주거용", out)
        md = report.build(report.calc.build_parser().parse_args(["vat-general", "--year", "2026", "--sales", "20000000", "--period", "2"]))
        self.assertIn("예정고지", md)
        self.assertNotIn("이미 지난 기한이 있다", md)   # 2기 예정신고(10-26) 행은 개인에게 놓친 기한이 아니다


    def test_wave8_cost_incl_ratio_amend_and_rule_list(self):
        d = self._calc("depreciation", "--year", "2026", "--cost-incl", "4200000", "--start", "2026-09-15", "--asset", "노트북", "--business-ratio", "0.8")
        self.assertEqual(d.values["즉시상각"], 3_818_182)
        self.assertEqual(d.values["즉시상각_사업분"], round(3_818_182 * 0.8))
        with self.assertRaises(SystemExit):
            self._calc("depreciation", "--year", "2026", "--start", "2026-09-15")
        base = ["income", "--year", "2025", "--revenue", "420000000", "--method", "장부", "--code", "452106",
                "--prev-revenue", "380000000", "--book-type", "복식부기"]
        orig = self._calc(*base, "--expenses", "300000000").values["결정세액"]
        a = self._calc(*base, "--expenses", "292615384", "--amend-original", str(orig), "--filed", "2026-12-01")
        self.assertEqual(a.values["수정신고_가산세"], 232_719)   # 산출세액 원 미만 반올림 (홈택스 신고서와 맞춤, 2026-11-30)
        self.assertEqual(a.values["수정신고_추가납부"], 2_584_616 + 232_719)
        back = self._calc(*base, "--expenses", "310000000", "--amend-original", str(orig), "--filed", "2026-12-01")
        self.assertGreater(back.values["경정청구_환급"], 0)
        with self.assertRaises(SystemExit):
            self._calc(*base, "--expenses", "1", "--amend-original", "1", "--late-filing", "--filed", "2026-12-01")
        b = self._calc("income", "--year", "2026", "--revenue", "140000000", "--method", "장부", "--expenses", "105000000", "--double-entry-credit")
        self.assertTrue(any("제127조" in n for n in b.notes))
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "law.py"), "rule", "--year", "2025"], capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(out.returncode, 0)
        self.assertIn("종합소득세율", out.stdout)


    def test_wave9_child_2017_pension_room_business_income(self):
        r = self._calc("income", "--year", "2026", "--business-income", "37120000", "--method", "장부",
                       "--dependent", "직계비속:9", "--dependent", "직계비속:5", "--birth", "2", "--children", "1", "--pension-savings", "2000000")
        self.assertEqual(r.values["소득금액"], 37_120_000)
        self.assertTrue(any("2017년생" in w for w in r.warnings))
        self.assertTrue(any("13세" in n and "부칙" in n for n in r.notes))
        self.assertTrue(any("7,000,000 남았습니다" in n for n in r.notes))
        with self.assertRaises(SystemExit):
            self._calc("income", "--year", "2026", "--business-income", "1000", "--method", "단순경비율")


    def test_wave10_interim_statement_withholding(self):
        s = self._calc("statement-penalty", "--year", "2025", "--amount", "60000000", "--filed", "2026-12-03")
        self.assertEqual(s.values["가산세"], 600_000)
        s2 = self._calc("statement-penalty", "--year", "2025", "--amount", "60000000", "--filed", "2026-04-01")
        self.assertEqual(s2.values["가산세"], 300_000)
        g = self._calc("statement-penalty", "--year", "2025", "--kind", "간이지급명세서", "--amount", "10000000",
                       "--deadline", "2026-01-31", "--filed", "2026-02-20")
        self.assertEqual(g.values["가산세"], 12_500)
        i = self._calc("interim", "--year", "2026", "--base-tax", "3600000", "--half-income", "5000000", "--deductions", "4800000", "--credits", "70000")
        self.assertEqual(i.values["추계액"], 86_000)
        self.assertTrue(i.values["추계신고_가능"])
        p = self._calc("penalty", "--year", "2026", "--deadline", "2026-11-30", "--unpaid", "1800000", "--type", "고지미납",
                       "--notice-date", "2026-11-10", "--notice-due", "2026-11-30", "--paid", "2027-02-15")
        self.assertEqual(p.values["신고가산세"], 0)
        self.assertEqual(p.values["가산세합계"], 54_000 + 24_120)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--paid-on", "2026-12-20"], capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        self.assertIn("2027-01-11", out)
        self.assertIn("2027-02-01", out)


    def test_wave11_foreign_tax_credit_and_zero_rate_note(self):
        f = self._calc("income", "--year", "2025", "--revenue", "24000000", "--method", "단순경비율", "--code", "940306",
                       "--prev-revenue", "15000000", "--pension-insurance", "1000000", "--foreign-income", "6000000", "--foreign-tax", "600000")
        self.assertEqual(f.values["외국납부세액공제"], 91_740)
        self.assertEqual(f.values["외국납부_이월"], 508_260)
        self.assertEqual(f.values["결정세액"], 296_960 - 91_740)
        with self.assertRaises(SystemExit):
            self._calc("income", "--year", "2025", "--revenue", "1000", "--method", "장부", "--foreign-tax", "100")
        v = self._calc("vat-general", "--year", "2026", "--sales", "24150000", "--zero-rated", "10350000")
        self.assertTrue(any("제22조" in n and "해외거래.md" in n for n in v.notes))
        self.assertTrue((ROOT / "reference" / "cases" / "topics" / "해외거래.md").exists())


    def test_wave12_exempt_mixed_cash_receipt(self):
        sk = (ROOT / ".claude" / "skills" / "startup-setup" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("의료업·수의업·약국만", sk)
        self.assertNotIn("소비자상대업종은 수입금액의 0.5%", sk)
        self.assertIn("제28조①2호", (ROOT / "reference" / "cases" / "topics" / "인적용역면세.md").read_text(encoding="utf-8"))
        c = self._calc("cash-receipt-penalty", "--year", "2025", "--amount", "30000000")
        self.assertEqual(c.values["가산세"], 6_000_000)
        self.assertEqual(self._calc("cash-receipt-penalty", "--year", "2025", "--amount", "1000000", "--self-reported").values["가산세"], 100_000)
        v = self._calc("vat-general", "--year", "2027", "--sales-incl", "31750000", "--card-sales", "31750000",
                       "--exempt-sales", "60000000", "--common-purchase", "3300000")
        self.assertEqual(v.values["매입세액"], 300_000 - int(300_000 * 60_000_000 / (28_863_636 + 60_000_000)))
        self.assertFalse(any("과세 매출(부가세 포함" in w for w in v.warnings))
        small = self._calc("vat-general", "--year", "2027", "--sales", "100000000", "--exempt-sales", "1000000", "--common-purchase", "1100000")
        self.assertEqual(small.values["매입세액"], 100_000)     # 면세 비율 5% 미만 → 전액 공제
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "industry.py"), "749902"], capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        self.assertIn("제42조1호", out)


    def test_wave13_closure_transfer_suspension(self):
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--closed", "2026-12-15"], capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        self.assertIn("2027-01-25", out)          # 폐업 확정신고
        self.assertIn("2027-03-02", out)          # 지급명세서 다음다음 달 말일(2.28.) → 휴일 연장
        rows = report.deadline_rows(2026, "vat-general", __import__("datetime").date(2026, 8, 20))
        self.assertEqual(rows[0]["기한"].isoformat(), "2026-09-28")   # 9.25. 추석·9.26.~27. 주말 (추석 연휴가 토요일과 겹쳐도 대체공휴일 없음)
        t = (ROOT / "reference" / "cases" / "topics" / "사업양도.md").read_text(encoding="utf-8")
        self.assertIn("제52조④", t)
        sk = (ROOT / ".claude" / "skills" / "tax-consult" / "SKILL.md").read_text(encoding="utf-8")
        for w in ("--closed", "사업양도.md", "휴업"):
            self.assertIn(w, sk)


    def test_wave14_sincere_account_carryforward(self):
        base = ["income", "--year", "2026", "--revenue", "800000000", "--method", "장부", "--expenses", "680000000", "--code", "552101",
                "--prev-revenue", "650000000", "--book-type", "복식부기", "--persons", "4", "--children", "2", "--pension-insurance", "3000000"]
        s = self._calc(*base, "--sincere-cost", "2500000")
        self.assertTrue(s.values["성실신고확인대상"])
        self.assertEqual(s.values["결정세액"], 23_410_000 - 550_000 - 70_000 - 1_200_000)
        self.assertEqual(s.values["성실신고확인서_미제출가산세"], 1_170_500)
        a = self._calc("account-penalty", "--year", "2026", "--revenue", "320000000", "--registered", "2026-12-01")
        self.assertEqual(a.values["가산세"], int(320_000_000 * 153 / 365 * 0.002))
        b = self._calc("account-penalty", "--year", "2026", "--revenue", "320000000", "--registered", "2026-12-01", "--trade-total", "500000000")
        self.assertEqual(b.values["가산세"], 1_000_000)
        sk = (ROOT / ".claude" / "skills" / "tax-consult" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("80-143-10④", sk)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "industry.py"), "필라테스"], capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        self.assertNotIn("후보 0개", out)


    def test_wave15_health_property_and_hints(self):
        sys.path.insert(0, str(ROOT / "tools"))
        from taxcalc.health_insurance import property_table
        rows, per, _ = property_table("2026-11-01")
        self.assertEqual(len(rows), 60)
        self.assertEqual(per, 211.5)
        self.assertEqual([r for r in rows if r[1] == 22][0][2], 535)
        h = self._calc("health-insurance", "--year", "2025", "--type", "지역", "--salary", "54000000", "--property-base", "250000000")
        self.assertEqual(h.values["재산점수"], 535)
        self.assertEqual(h.values["월재산보험료"], 113_152)
        self.assertEqual(h.values["월합계_재산포함"], 161_775 + 21_257 + 113_152 + 14_868)
        z = self._calc("health-insurance", "--year", "2025", "--type", "지역", "--business-income", "10000000", "--property-base", "80000000")
        self.assertEqual(z.values["재산점수"], 0)
        w = self._calc("income", "--year", "2026", "--revenue", "15000000", "--method", "장부", "--withheld", "495000")
        self.assertTrue(any("4% 이하" in x for x in w.warnings))


    def test_duty_judgment_only(self):
        # 세액 없이 장부 의무·단순경비율·성실신고확인만 판정한다
        v = self._calc("duty", "--year", "2025", "--code", "940909", "--prev-revenue", "80000000", "--revenue", "120000000")
        self.assertEqual(v.values["장부의무"], "복식부기의무자")      # 80,000,000 ≥ 75,000,000 (다그룹)
        self.assertFalse(v.values["단순경비율_적용대상"])
        self.assertFalse(v.values["성실신고확인대상"])
        self.assertFalse(any("--book-type" in w for w in v.warnings))
        n = self._calc("duty", "--year", "2025", "--code", "940926", "--new-business", "--revenue", "30000000")
        self.assertEqual(n.values["장부의무"], "간편장부대상자")
        self.assertTrue(n.values["단순경비율_적용대상"])
        p = self._calc("duty", "--year", "2025", "--code", "741201", "--prev-revenue", "10000000", "--revenue", "600000000")
        self.assertEqual(p.values["장부의무"], "복식부기의무자")      # 전문직: 수입 무관
        self.assertTrue(p.values["성실신고확인대상"])                # 사업서비스업 5억원
        o = self._calc("duty", "--year", "2025", "--code", "940909", "--prev-revenue", "20000000")
        self.assertNotIn("성실신고확인대상", o.values)
        self.assertTrue(any("--revenue" in x for x in o.notes))
        c = self._calc("duty", "--year", "2025", "--code", "552101", "--new-business", "--prev-revenue", "50000000")
        self.assertTrue(any("쓰지 않았습니다" in w for w in c.warnings))      # 신규인데 직전연도 수입을 넣음
        self.assertTrue(any("제208조⑤1호" in x for x in c.notes))
        g = self._calc("duty", "--year", "2025", "--group-book", "가", "--new-business", "--revenue", "50000000")
        self.assertTrue(g.values["단순경비율_적용대상"])                  # 신규: 장부 그룹(당해 3억)만으로 판정
        h = self._calc("duty", "--year", "2025", "--group-book", "가", "--prev-revenue", "10000000", "--revenue", "50000000")
        self.assertTrue(any("--group-simple" in x for x in h.notes))

    def test_wave16_refund_claim_and_amend_notes(self):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--refund-claim", "2021"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2027-05-31", out)
        self.assertIn("계산하지 않습니다", out)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--refund-claim", "2024"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2030-06-03", out)          # 2030-06-02 일요일 → 다음 날
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--refund-claim", "2023", "--sincere"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2024-07-01", out)          # 2024-06-30 일요일 → 법정신고기한 7-01
        self.assertIn("2029-07-02", out)          # 2029-07-01 일요일 → 다음 날
        self.assertIn("제70조의2②", out)
        a = self._calc("income", "--year", "2025", "--revenue", "72000000", "--method", "장부", "--expenses", "25000000", "--code", "749910",
                       "--prev-revenue", "50000000", "--persons", "2", "--pension-insurance", "1800000", "--amend-original", "3890000", "--filed", "2026-12-03")
        self.assertFalse(any("더 받을 수" in n for n in a.notes))
        self.assertTrue(any("신고서 조회" in n for n in a.notes))
        self.assertIn("2023년 납부분", (ROOT / "reference" / "rules" / "2023.json").read_text(encoding="utf-8"))


    def test_wave17_relief_guidance(self):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "relief_industry.py"), "701101", "--year", "2025"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("KSIC 대분류 L(부동산업", out)
        sk = (ROOT / ".claude" / "skills" / "startup-setup" / "SKILL.md").read_text(encoding="utf-8")
        for w in ("최저한세", "청년창업중소기업에는 적용하지 않는다", "부동산 임대업"):
            self.assertIn(w, sk)
        self.assertIn("010000000000048150", (ROOT / ".claude" / "skills" / "tax-consult" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "reference" / "cases" / "nts" / "010000000000048150.md").exists())


    def test_wave18_marriage_salary_credits(self):
        m = self._calc("income", "--year", "2026", "--revenue", "0", "--method", "장부", "--salary", "45000000", "--marriage")
        self.assertTrue(any("부부가 각자 1회" in n for n in m.notes))
        c = self._calc("income", "--year", "2026", "--revenue", "0", "--method", "장부", "--salary", "52000000", "--credits", "120000")
        self.assertTrue(any("--no-standard-credit" in w for w in c.warnings))
        sk = (ROOT / ".claude" / "skills" / "tax-consult" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("혼인세액공제", sk)
        self.assertIn("부업이 적자", sk)


    def test_wave19_exclusion_lookup_and_pre_opening(self):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "simple_exclusion.py"), "역삼동", "--code", "552303"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("역삼세무서", out)
        self.assertIn("제외 목록에 없습니다", out)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "simple_exclusion.py"), "역삼동", "--code", "525911"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("제외(예외) 목록에 있습니다", out)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--start", "2027-03-02", "--purchase-on", "2026-12-10"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2027-01-20", out)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "industry.py"), "애견", "미용"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("930919", out)


    def test_wave20_invoice_penalty_and_utf8_errors(self):
        self.assertEqual(self._calc("invoice-penalty", "--year", "2026", "--kind", "종이발급", "--amount", "40000000").values["가산세"], 400_000)
        self.assertEqual(self._calc("invoice-penalty", "--year", "2026", "--kind", "미발급", "--amount", "40000000").values["가산세"], 800_000)
        self.assertEqual(self._calc("invoice-penalty", "--year", "2026", "--kind", "미전송", "--amount", "40000000").values["가산세"], 200_000)
        c = self._calc("cash-receipt-penalty", "--year", "2026", "--amount", "1000000")
        self.assertTrue(any("제147조의4②" in n for n in c.notes))
        res = subprocess.run([sys.executable, str(ROOT / "tools" / "law.py"), "rule", "없는규칙이름", "--year", "2026"], capture_output=True)
        res.stderr.decode("utf-8")      # 오류 문구도 UTF-8 (깨지지 않음)


    def test_wave21_entertainment_baddebt_mixed(self):
        e = self._calc("entertainment", "--year", "2026", "--revenue", "600000000", "--spent", "32200000")
        self.assertEqual(e.values["한도"], 37_800_000)
        self.assertEqual(e.values["한도초과"], 0)
        n = self._calc("entertainment", "--year", "2026", "--revenue", "600000000", "--spent", "32200000", "--non-sme")
        self.assertEqual(n.values["한도초과"], 32_200_000 - 13_800_000)
        big = self._calc("entertainment", "--year", "2026", "--revenue", "20000000000", "--spent", "0")
        self.assertEqual(big.values["한도"], 36_000_000 + 30_000_000 + 20_000_000)
        u = self._calc("invoice-penalty", "--year", "2026", "--kind", "미등록", "--amount", "10000000")
        self.assertEqual(u.values["가산세"], 100_000)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "law.py"), "find", "법인세법시행령", "19조의2", "--as-of", "2026-11-30"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("대손금", out)


    def test_wave22_other_income_kinds(self):
        a = self._calc("other-income", "--year", "2026", "--kind", "상금", "--paid", "10000000", "--base", "40260000")
        self.assertEqual(a.values["기타소득금액"], 2_000_000)
        self.assertEqual(a.values["원천징수"], 440_000)
        z = self._calc("other-income", "--year", "2026", "--kind", "실제경비", "--paid", "10000000")
        self.assertEqual(z.values["기타소득금액"], 10_000_000)
        x = self._calc("other-income", "--year", "2026", "--paid", "1000000", "--actual-expense", "700000")
        self.assertEqual(x.values["기타소득금액"], 300_000)
        w = self._calc("income", "--year", "2025", "--method", "단순경비율", "--code", "940100", "--revenue", "30000000",
                       "--withheld", "24000000", "--withheld-tax", "480000")
        self.assertEqual(w.values["지방소득세_납부추정"], -61_660)


    def test_wave23_aliases_and_social_insurance(self):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        run = lambda *a: subprocess.run([sys.executable, str(ROOT / "tools" / "law.py"), *a], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("기업업무추진비_한도", run("rule", "접대비", "--year", "2026"))
        self.assertIn("간편장부대상_직전연도수입", run("rule", "장부의무", "--year", "2026"))
        self.assertIn("사업장가입자", run("find", "국민연금법", "8", "--as-of", "2026-11-30"))
        self.assertIn("적용 제외", run("find", "고용보험법", "10", "--as-of", "2026-11-30"))
        r = self._calc("income", "--year", "2026", "--method", "장부", "--revenue", "70000000", "--expenses", "0")
        self.assertTrue(any("--prev-revenue" in n for n in r.notes))


    def test_wave24_installment_appeal(self):
        a = self._calc("installment", "--year", "2026", "--due", "18000000")
        self.assertEqual(a.values["분납한도"], 8_000_000)
        self.assertEqual(a.values["지방분납한도"], 800_000)
        b = self._calc("installment", "--year", "2026", "--due", "30000000", "--local", "1500000")
        self.assertEqual(b.values["분납한도"], 15_000_000)
        self.assertEqual(b.values["지방분납한도"], 500_000)
        c = self._calc("installment", "--year", "2026", "--due", "9000000", "--local", "900000")
        self.assertEqual(c.values["분납한도"], 0)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--notice", "2026-10-05"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2027-01-04", out)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--extend-request", "2027-01-25"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2027-01-22", out)


    def test_wave25_calendar_and_future(self):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "deadlines.py"), "--calendar", "2027", "--payroll"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2027-01-11", out)          # 2026-12 지급분 원천세
        self.assertIn("2027-10-12", out)          # 한글날 대체공휴일 연장
        self.assertIn("종합소득세 확정신고·납부 (2026년 귀속)", out)
        self.assertNotIn("2028-", out)
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "calc.py"), "income", "--year", "2027", "--revenue", "120000000", "--method", "기준경비율",
                            "--code", "809016", "--prev-revenue", "90000000", "--main-expenses", "0"], capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertIn("--rates-year 2025", r.stdout + r.stderr)


    def test_wave26_returns_and_simple_keep(self):
        g = self._calc("vat-general", "--year", "2026", "--sales-incl", "110000000", "--returns", "5500000",
                       "--purchase", "16500000", "--purchase-supply", "60000000")
        self.assertEqual(g.values["과세공급가액"], 95_000_000)
        self.assertEqual(g.values["차가감"], 2_000_000)
        s = self._calc("vat-simple", "--year", "2026", "--sales-code", "525101=45000000")
        self.assertTrue(any("간이과세가 유지" in n for n in s.notes))
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "law.py"), "rule", "간이과세_기준금액", "--year", "2026"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("값=104,000,000", out)


    def test_wave27_year_end_settled(self):
        r = self._calc("income", "--year", "2025", "--year-end-settled", "--code", "940906", "--revenue", "65000000", "--withheld", "65000000")
        self.assertEqual(r.values["사업소득금액"] if "사업소득금액" in r.values else 65_000_000 - r.values.get("필요경비", 0), 14_560_000)
        self.assertTrue(any("시행규칙 제94조의2" in n for n in r.notes))


    def test_wave28_professional_and_relief(self):
        r = self._calc("income", "--year", "2027", "--revenue", "150000000", "--method", "장부", "--expenses", "60000000", "--code", "741101",
                       "--new-business", "--relief", "startup", "--relief-industry", "--ksic", "M71", "--youth", "--startup-year", "2026",
                       "--first-income-year", "2027", "--startup-area", "수도권과밀억제권역")
        self.assertEqual(r.values["장부의무"], "복식부기의무자")
        self.assertEqual(r.values["결정세액"], 15_465_000)
        self.assertTrue(any("제6조③10호" in w for w in r.warnings))
        h = self._calc("income", "--year", "2025", "--revenue", "300000000", "--method", "장부", "--expenses", "100000000", "--code", "851212", "--prev-revenue", "100000000")
        self.assertEqual(h.values["장부의무"], "복식부기의무자")
        s = self._calc("income", "--year", "2025", "--revenue", "100000000", "--method", "장부", "--expenses", "50000000", "--code", "741101", "--prev-revenue", "100000000")
        self.assertTrue(any("성실신고확인대상 아님" in n for n in s.notes))


    def test_wave29_employment_cafe(self):
        e = self._calc("employment-credit", "--year", "2026", "--youth", "1:0", "--others", "4:3")
        self.assertEqual(e.values["공제액"], 11_000_000)
        e2 = self._calc("employment-credit", "--year", "2027", "--youth", "2:1:0", "--others", "4:4:3", "--outside-metro")
        self.assertEqual(e2.values["공제액"], 41_000_000)
        c = self._calc("income", "--year", "2025", "--revenue", "100000000", "--method", "장부", "--expenses", "70000000", "--code", "552303",
                       "--new-business", "--relief", "startup", "--relief-industry", "--ksic", "I56", "--startup-year", "2025",
                       "--first-income-year", "2025", "--startup-area", "수도권외")
        self.assertTrue(any("KSIC 562" in w for w in c.warnings))


    def test_wave30_relief_share_and_corp_law(self):
        base = ["income", "--year", "2026", "--revenue", "86000000", "--method", "장부", "--code", "722000", "--prev-revenue", "40000000",
                "--relief", "startup", "--relief-industry", "--ksic", "J58", "--youth", "--startup-year", "2025", "--first-income-year", "2025",
                "--startup-area", "수도권과밀억제권역"]
        full = self._calc(*base)
        part = self._calc(*base, "--relief-share", "0.5")
        self.assertEqual(part.values["결정세액"] - full.values["결정세액"], 7_260_000 // 2)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "law.py"), "find", "법인세법", "55", "--as-of", "2026-11-30"], capture_output=True, text=True, encoding="utf-8", env=env).stdout
        self.assertIn("2억원 이하", out)


    def test_wave31_closure_late_and_stock(self):
        g = self._calc("vat-general", "--year", "2026", "--sales-incl", "22000000", "--purchase-supply", "9000000", "--closed-on", "2026-09-20",
                       "--period", "2", "--prepaid", "300000", "--late-filing", "--filed", "2026-11-30")
        self.assertTrue(any("2026-10-26" in n for n in g.notes))
        s = self._calc("vat-general", "--year", "2026", "--sales-incl", "77000000", "--purchase-supply", "40000000", "--stock-credit", "1417500")
        self.assertEqual(s.values["차가감"], 7_000_000 - 4_000_000 - 1_417_500)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "report.py"), "vat-conversion-stock", "--changed", "2026-07-01", "--stock", "16500000", "--no-log"],
                             capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertIn("1,417,500", out.stdout)


    def test_wave32_multi_business_and_premium(self):
        r = self._calc("income", "--year", "2026", "--revenue", "600000000", "--expenses", "500000000", "--method", "장부", "--code", "552101",
                       "--joint-share", "0.5", "--persons", "2", "--other-business-income", "30000000")
        self.assertEqual(r.values["결정세액"], 12_650_000)
        k = self._calc("other-income", "--year", "2026", "--kind", "권리금", "--paid", "30000000")
        self.assertEqual(k.values["기타소득금액"], 12_000_000)
        self.assertFalse(any("계속·반복" in w for w in k.warnings))


    def test_wave33_yellow_umbrella_and_tier_end(self):
        r = self._calc("income", "--year", "2026", "--revenue", "150000000", "--method", "장부", "--expenses", "90000000", "--code", "552303",
                       "--book-type", "간편장부", "--loss-carryforward", "30000000", "--yellow-umbrella", "6000000")
        self.assertTrue(any("노란우산 한도 구간" in w for w in r.warnings))
        p = self._calc("penalty", "--year", "2025", "--deadline", "2026-06-01", "--unpaid", "5960454", "--type", "과소신고",
                       "--filed", "2026-11-30", "--paid", "2026-11-30")
        self.assertTrue(any("2026-12-01까지" in w for w in p.warnings))


    def test_wave34_cash_enroll_and_dependent_hint(self):
        c = self._calc("cash-receipt-enroll-penalty", "--year", "2026", "--revenue", "300000000", "--days", "365")
        self.assertEqual(c.values["가산세"], 3_000_000)
        d = self._calc("dependent-check", "--year", "2026", "--relation", "배우자", "--registered", "--business-income", "3000000",
                       "--property-base", "180000000", "--cohabit-unknown")
        self.assertTrue(any("--property-base 180000000" in n for n in d.notes))
        b = self._calc("income", "--year", "2026", "--revenue", "300000000", "--method", "장부", "--expenses", "200000000", "--code", "452106",
                       "--prev-revenue", "200000000", "--book-type", "복식부기")
        self.assertFalse(any("기장세액공제(산출세액의 20%" in n for n in b.notes))


    def test_wave35_pension_and_edu_relief(self):
        r = self._calc("income", "--year", "2025", "--revenue", "19550000", "--method", "단순경비율", "--code", "701201", "--prev-revenue", "19550000",
                       "--persons", "2", "--pension-income", "12000000")
        self.assertEqual(r.values["연금소득금액"], 12_000_000 - 5_900_000)
        e = self._calc("income", "--year", "2027", "--revenue", "60000000", "--method", "장부", "--expenses", "20000000", "--code", "809016",
                       "--new-business", "--relief", "startup", "--relief-industry", "--ksic", "P85", "--youth", "--startup-year", "2027",
                       "--first-income-year", "2027", "--startup-area", "수도권과밀억제권역")
        self.assertTrue(any("교육서비스업(P)" in w for w in e.warnings))


    def test_hometax_rounding_of_calculated_tax(self):
        # 홈택스 전자신고서는 산출세액의 원 미만을 반올림한다 (실제 신고서 대조, 2026-11-30 — 금액은 같은 성질의 가상 값)
        r = self._calc("income", "--year", "2025", "--method", "장부", "--business-income", "3136842")
        self.assertEqual(r.values["산출세액"], 98_211)       # 1,636,842 × 6% = 98,210.52 → 98,211
        self.assertEqual(r.values["결정세액"], 98_211 - 70_000)


if __name__ == "__main__":
    unittest.main()
