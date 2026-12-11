# -*- coding: utf-8 -*-
"""독립 검증용 종합소득세 계산기 — 법령 원문(reference/law)만 보고 작성.
금액은 Fraction(정확값)으로 계산하고, 끝수 처리는 rnd 훅으로만 한다."""
from fractions import Fraction as F
import csv
import pathlib

MAN = 10000
EMULATE = {}
EMULATE_YB = lambda biz, biz2: biz2   # 도구에서 찾은 오류를 흉내 내 나머지 차이를 보기 위한 스위치 (기본: 법령대로)

# 소득세법 제55조① (2024-12-31판·2025-12-31판 동일)
BRACKETS = [(1400*MAN, 0, F(6, 100)), (5000*MAN, 84*MAN, F(15, 100)), (8800*MAN, 624*MAN, F(24, 100)),
            (15000*MAN, 1536*MAN, F(35, 100)), (30000*MAN, 3706*MAN, F(38, 100)), (50000*MAN, 9406*MAN, F(40, 100)),
            (100000*MAN, 17406*MAN, F(42, 100)), (None, 38406*MAN, F(45, 100))]


def tax55(base):
    lower = 0
    for upper, acc, rate in BRACKETS:
        if upper is None or base <= upper:
            return acc + (base - lower) * rate
        lower = upper


def local92(base):  # 지방세법 제92조①: 각 금액·세율이 소득세의 1/10
    return tax55(base) / 10


def earned_deduction(s):  # 소득세법 제47조①③
    if s <= 500*MAN:
        d = s * F(70, 100)
    elif s <= 1500*MAN:
        d = 350*MAN + (s-500*MAN)*F(40, 100)
    elif s <= 4500*MAN:
        d = 750*MAN + (s-1500*MAN)*F(15, 100)
    elif s <= 10000*MAN:
        d = 1200*MAN + (s-4500*MAN)*F(5, 100)
    else:
        d = 1475*MAN + (s-10000*MAN)*F(2, 100)
    d = min(d, 2000*MAN)
    return min(d, s)


def pension_deduction(p):  # 제47조의2①
    if p <= 350*MAN:
        d = F(p)
    elif p <= 700*MAN:
        d = 350*MAN + (p-350*MAN)*F(40, 100)
    elif p <= 1400*MAN:
        d = 490*MAN + (p-700*MAN)*F(20, 100)
    else:
        d = 630*MAN + (p-1400*MAN)*F(10, 100)
    return min(d, 900*MAN)


def earned_credit(t, salary):  # 제59조①②
    c = t*F(55, 100) if t <= 130*MAN else 715000 + (t-130*MAN)*F(30, 100)
    if salary <= 3300*MAN:
        cap = F(74*MAN)
    elif salary <= 7000*MAN:
        cap = max(F(66*MAN), 74*MAN - (salary-3300*MAN)*F(8, 1000))
    elif salary <= 12000*MAN:
        cap = max(F(50*MAN), 66*MAN - (salary-7000*MAN)*F(1, 2))
    else:
        cap = max(F(20*MAN), 50*MAN - (salary-12000*MAN)*F(1, 2))
    return min(c, cap), cap


def child_credit(year, n, births):  # 제59조의2 (2024: 15/35/30만, 2025: 25/55/40만)
    if year >= 2025:
        a, b, c = 25*MAN, 55*MAN, 40*MAN
    else:
        a, b, c = 15*MAN, 35*MAN, 30*MAN
    x = 0 if n == 0 else a if n == 1 else b if n == 2 else b + c*(n-2)
    for o in births:
        x += 30*MAN if o == 1 else 50*MAN if o == 2 else 70*MAN
    return x


def yellow_limit(year, biz):  # 조특법 제86조의3①
    if year >= 2025:
        return 600*MAN if biz <= 4000*MAN else 500*MAN if biz <= 6000*MAN else 400*MAN if biz <= 10000*MAN else 200*MAN
    return 500*MAN if biz <= 4000*MAN else 300*MAN if biz <= 10000*MAN else 200*MAN


_rates = {}


def rates(year):
    if year not in _rates:
        d = {}
        with open(pathlib.Path(__file__).resolve().parents[3] / "reference" / "expense-rates" / str(year) / "경비율.csv", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                d[r["업종코드"]] = (F(r["단순경비율_기본"])/100,
                                  F(r["단순경비율_초과"])/100 if r["단순경비율_초과"] else None,
                                  F(r["기준경비율"])/100)
        _rates[year] = d
    return _rates[year]


def simple_income(year, code, rev):
    base, exc, _ = rates(year)[code]
    if exc is not None and code.startswith("940") and rev > 4000*MAN:   # 고시 제4조
        exp = 4000*MAN*base + (rev-4000*MAN)*exc
    else:
        exp = rev*base
    return rev - exp, exp


def ident(x, tag=None):
    return x


def compute(i, rnd=ident):
    """i: dict. rnd: 끝수 처리 함수(기본: 처리 안 함)."""
    y = i["year"]
    rev = i.get("revenue", 0)
    m = i["method"]
    o = {}
    # ---- 사업소득금액
    if m == "장부":
        exp = F(i.get("expenses", 0))
    elif m == "단순경비율":
        exp = simple_income(y, i["code"], rev)[1]
    else:  # 기준경비율: 시행령 제143조③1호, 시행규칙 제67조
        double = i.get("book_type") == "복식부기"
        std = rates(y)[i["code"]][2]
        if double:
            std = std/2
        ded = min(F(rev), i.get("main_expenses", 0) + rnd(rev*std, '기준경비'))
        base_inc = rev - ded
        cmp_inc = rnd((rev - rnd(simple_income(y, i["code"], rev)[1], '경비')) * (F(34, 10) if double else F(28, 10)), '배율한도')
        biz = min(base_inc, cmp_inc)
        exp = rev - biz
        o["기준소득금액"] = base_inc
        o["배율한도"] = cmp_inc
    exp = rnd(exp, '경비')
    biz = rev - exp
    o["필요경비"] = exp
    loss = max(F(0), -biz)
    biz = max(F(0), biz)
    sal = i.get("salary", 0)
    earned = sal - rnd(earned_deduction(sal), '근로소득공제') if sal else F(0)
    pen = i.get("pension_income", 0)
    pension = pen - rnd(pension_deduction(pen), '연금소득공제') if pen else F(0)
    other = F(i.get("other_income", 0))
    # ---- 결손금(제45조①)·이월결손금(제45조③1호, ④: 추계신고 제외)
    parts = [biz, earned, pension, other]
    if loss:
        for k in ((1,) if EMULATE.get("loss_only_earned") else (1, 2, 3)):
            u = min(loss, parts[k])
            parts[k] -= u
            loss -= u
    cf = F(i.get("loss_cf", 0)) if m == "장부" else F(0)
    for k in ((0, 1) if EMULATE.get("loss_only_earned") else (0, 1, 2, 3)):
        u = min(cf, parts[k])
        parts[k] -= u
        cf -= u
    biz2, earned2, pension2, other2 = parts
    total = sum(parts)
    o.update(사업소득금액=biz2, 사업소득금액_공제전=biz, 근로소득금액=earned2, 연금소득금액=pension2, 종합소득금액=total)
    # ---- 소득공제
    personal = F(150*MAN*i.get("persons", 1))                        # 제50조①
    personal += 100*MAN*i.get("elderly", 0) + 200*MAN*i.get("disabled", 0)   # 제51조①1·2호
    if i.get("single_parent"):
        personal += 100*MAN                                          # 제51조①6호 (3호와 겹치면 6호)
    elif i.get("woman") and total <= 3000*MAN:
        personal += 50*MAN                                           # 제51조①3호
    personal = min(personal, total)                                  # 제51조④
    ypay = i.get("yellow", 0)
    # 조특법 제86조의3①: 사업소득금액(부동산임대 없음 가정) 구간별 한도, 사업소득금액 한도
    yb = biz2 if i.get("_yellow_base") is None else i["_yellow_base"]
    yellow = min(F(ypay), F(yellow_limit(y, yb)), biz2) if ypay else F(0)
    if ypay and EMULATE.get("yellow_no_cap"):
        yellow = min(F(ypay), F(yellow_limit(y, EMULATE_YB(biz, biz2))))
    other_ded = F(i.get("deductions", 0))
    pins = F(i.get("pension_insurance", 0))
    # 제51조의3③: 공제 합계가 종합소득금액을 넘으면 넘는 금액만큼 연금보험료공제를 받지 않은 것으로
    over = personal + pins + yellow + other_ded - total
    if over > 0:
        pins = max(F(0), pins - over)
    ded = personal + pins + yellow + other_ded
    base = max(F(0), total - ded)
    o.update(소득공제=ded, 과세표준=base, 노란우산=yellow, 연금보험료공제=pins)
    tax = rnd(tax55(base), '산출세액')
    o["산출세액"] = tax
    o["지방소득세_산출"] = rnd(local92(base), '지방산출')
    # ---- 세액공제
    child = F(child_credit(y, i.get("children", 0), i.get("births", [])))
    ps, irp = i.get("pension_savings", 0), i.get("irp", 0)
    acct_base = min(min(ps, 600*MAN) + irp, 900*MAN)                   # 제59조의3①
    acct_rate = F(15, 100) if total <= 4500*MAN else F(12, 100)
    acct = rnd(acct_base*acct_rate, '연금계좌')
    if i.get("no_standard"):
        std_c = F(0)
    else:
        std_c = F(13*MAN) if sal else F(12*MAN) if (i.get("diligent") and m == "장부") else F(7*MAN)   # 시행령 제118조의8①2호: 장부 신고만   # 제59조의4⑨
    earned_tax = rnd(tax*earned2/total, '근로산출') if (sal and total) else F(0)   # 시행령 제119조의3①
    ecred = rnd(earned_credit(earned_tax, sal)[0], '근로세액공제') if sal else F(0)
    book = F(0)
    if i.get("double_entry_credit") and m == "장부" and total > 0:      # 제56조의2①
        book = min(rnd(tax*biz2/total*F(20, 100), '기장'), F(100*MAN))
    o.update(자녀=child, 연금계좌=acct, 표준=std_c, 근로세액공제=ecred, 기장=book, 근로산출세액=earned_tax)
    # 제61조②: 자녀+연금계좌+특별(표준) ≤ 산출세액 / ③: 전체 ≤ 산출세액
    grp = min(child + acct + std_c, tax)
    credits = min(grp + ecred + book + F(i.get("credits", 0)), tax)
    final = tax - credits
    o.update(세액공제=credits, 결정세액=final)
    # ---- 무기장가산세 제81조의5, 시행령 제132조④
    pen_tax = F(0)
    if m != "장부" and total > 0:
        small = i.get("new_business") or (i.get("prev_revenue") is not None and i["prev_revenue"] < 4800*MAN)
        if i.get("prev_revenue") is None and not i.get("new_business"):
            small = True   # 도구는 직전연도 수입 미입력이면 판정하지 않음(경고) — 비교를 위해 0
            o["가산세_미판정"] = True
        if not small:
            ratio = min(F(1), max(F(0), biz2/total))
            pen_tax = rnd(tax*ratio*F(20, 100), '가산세')
    o["가산세"] = pen_tax
    # ---- 기납부
    prepaid = (rnd(i.get("withheld", 0)*F(3, 100), '원천징수') + i.get("salary_tax_paid", 0) + i.get("prepaid", 0)
               + i.get("pension_withheld", 0) + i.get("other_withheld", 0) + i.get("withheld_tax", 0))
    due = final + pen_tax - prepaid
    ef = F(0)
    if i.get("e_filing"):   # 조특법 제104조의8①, 시행령 제104조의5② (신고일 기준: 2025.5 신고 2만원, 2026.5 신고 1만원)
        amt = 2*MAN if y <= 2024 else 1*MAN
        ef = min(F(amt), max(F(0), due))
    o.update(기납부=prepaid, 전자신고=ef, 납부세액=due - ef)
    # 지방소득세 추정(지방세특례제한법 제167조의2①: 소득세 공제·감면액의 10%를 공제) — 가산세·전자신고 제외
    special = (rnd(i.get("withheld", 0)*F(3, 1000), '원천징수') + sum(rnd(F(i.get(k, 0), 10), '원천징수')
               for k in ("salary_tax_paid", "pension_withheld", "other_withheld", "withheld_tax")))
    o["지방소득세_납부추정"] = rnd(final/10, '지방결정') - special
    return o
