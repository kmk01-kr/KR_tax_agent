# -*- coding: utf-8 -*-
"""법령 원문만 보고 만든 독립 계산기 (검증용). 금액은 Fraction으로 계산하고 항목별로 원 미만을 버린다."""
from fractions import Fraction as F
from math import floor
import datetime as dt

def fl(x):  # 원 미만 버림 (음수는 0쪽이 아니라 아래로 — 비교 시 끝수 차이는 따로 본다)
    return floor(x)

# ───────── 부가가치세 일반과세자 ─────────
# 부가가치세법 제42조① 표 (2024-01-01판 ~ 2026-01-02판 동일)
FARM_RATE = {
    "음식점_과세유흥": F(2, 102),
    "음식점_개인": F(8, 108),        # 과세표준 2억 이하: 2026-12-31까지 9/109
    "음식점_기타": F(6, 106),
    "제조_떡방앗간등_개인": F(6, 106),
    "제조_중소기업_개인": F(4, 104),
    "제조_기타": F(2, 102),
    "기타": F(2, 102),
}
def farm_limit_pct(ftype, base, corp=True):
    # 시행령 제84조② 단서 (2027-12-31까지): 법인 50%, 음식점 개인 75/70/60, 그 밖의 개인 65/55
    if corp and ftype in ("음식점_기타", "제조_기타"):   # 법 제42조① 표의 '가목 및 나목 외의 사업자' = 법인
        return F(50, 100)
    if ftype.startswith("음식점"):
        if base <= 100_000_000: return F(75, 100)
        if base <= 200_000_000: return F(70, 100)
        return F(60, 100)
    return F(65, 100) if base <= 200_000_000 else F(55, 100)

def efiling_amount(year):
    # 조특령 제104조의5④: 1만원 → 2026.2.27. 이후 전자신고분부터 5천원 (부칙 제25조)
    return 10_000 if year <= 2025 else 5_000

def vat_general(year, sales=0, sales_incl=0, returns=0, zero_rated=0, exempt=0, common_ratio=None,
                common_purchase=0, purchase_tax=0, purchase_supply=0, purchase=0, bad_debt=0,
                farm_purchase=0, farm_type=None, farm_base=None, credits=0, stock_credit=0, prepaid=0,
                card_sales=0, card_used=0, prev_supply=None, e_filing=False, late=False, card_cap_mode="noprepaid", corp_keys_as_corp=True, base_net_returns=True, ratio_5pct_on_input=False, base_incl_zero=True, ef_tool_like=False):
    o = {}
    supply = F(sales) + F(sales_incl) * 100 / 110 - F(returns) * 100 / 110
    supply_i = sales + fl(F(sales_incl) * 100 / 110) - fl(F(returns) * 100 / 110)
    o["과세공급가액"] = supply_i
    out_tax = fl(F(supply_i) * 10 / 100)
    bad = fl(F(bad_debt) * 10 / 110)
    o["대손세액"] = bad
    in_tax = purchase_tax + fl(F(purchase_supply) / 10) + fl(F(purchase) * 10 / 110) + stock_credit
    # 공통매입세액 (시행령 제81조①②)
    if common_purchase:
        ctax = F(common_purchase) * 10 / 110
        ctax_i = fl(ctax)
        if common_ratio is not None:
            ratio = F(str(common_ratio)); small = ratio_5pct_on_input and ratio < F(5,100) and ctax_i < 5_000_000
        else:
            total = supply_i + zero_rated + exempt
            ratio = F(exempt, total) if total > 0 else F(0)
            small = ratio < F(5, 100) and ctax_i < 5_000_000
        if ctax_i < 50_000: small = True
        nonded = 0 if small else fl(ctax_i * ratio)
        o["공통불공제"] = nonded
        in_tax += ctax_i - nonded
    # 의제매입세액 (법 제42조①, 시행령 제84조②)
    if farm_purchase:
        base = farm_base if farm_base is not None else (supply_i if base_net_returns else sales + fl(F(sales_incl) * 100 / 110)) + (zero_rated if base_incl_zero else 0)
        rate = FARM_RATE[farm_type]
        if farm_type == "음식점_개인" and base <= 200_000_000:
            rate = F(9, 109)
        amt = F(farm_purchase) * rate
        lim = F(base) * farm_limit_pct(farm_type, base, corp_keys_as_corp) * rate
        o["의제"] = fl(min(amt, lim))
        in_tax += o["의제"]
    o["매입세액"] = in_tax
    pay = out_tax - bad - in_tax
    o["납부세액"] = pay
    ef = 0
    has_amounts = (sales or sales_incl or zero_rated or purchase or purchase_supply or purchase_tax
                   or common_purchase or farm_purchase)
    if ef_tool_like:
        has_amounts = (sales or sales_incl or zero_rated or purchase or purchase_supply or purchase_tax or farm_purchase or stock_credit)
    if e_filing and not late and has_amounts:
        ef = efiling_amount(year)
    o["전자신고공제"] = ef
    card = 0
    if card_sales:
        if prev_supply is not None and prev_supply > 1_000_000_000:
            card = 0
        else:
            card = fl(F(card_sales) * 13 / 1000)
            card = min(card, max(0, 10_000_000 - card_used))
            if card_cap_mode == "all":
                before = pay - ef - credits - prepaid
            else:
                before = pay - ef - credits
            card = min(card, max(0, before))
    o["카드발행공제"] = card
    o["차가감"] = pay - ef - card - credits - prepaid
    return o

# ───────── 간이과세자 ─────────
# 시행령 제111조② 표
SIMPLE_RATE = {"소매음식": 15, "제조농업": 20, "숙박": 25, "건설운수정보통신": 30, "금융전문부동산": 40, "기타서비스": 30}
def vat_simple(year, sales, purchase=0, credits=0, card_sales=0, card_used=0, e_filing=False, late=False,
               prepaid=0, months=12, ef_after_card=True):
    o = {}
    total = sum(v for _, v in sales)
    o["공급대가"] = total
    tax = sum(fl(F(v) * SIMPLE_RATE[k] / 100 * 10 / 100) for k, v in sales)
    o["납부세액"] = tax
    conv = F(total) * 12 / months            # 법 제69조③ 12개월 환산
    o["환산공급대가"] = fl(conv)
    exempt = conv < 48_000_000               # 법 제69조①
    o["면제"] = exempt
    pcred = fl(F(purchase) * 5 / 1000)       # 법 제63조③1호
    card = fl(F(card_sales) * 13 / 1000) if card_sales else 0
    card = min(card, max(0, 10_000_000 - card_used))
    # 법 제63조⑥: 제3항·제4항·제46조① 공제 합계가 납부세액을 넘으면 넘는 부분은 없는 것
    pcred_eff = min(pcred, tax)
    cred_eff = min(credits, tax - pcred_eff)      # 기타 공제(입력값)도 납부세액 한도 안에서 (간이과세자는 환급 없음)
    card_eff = min(card, tax - pcred_eff - cred_eff)
    ef = 0
    if e_filing and not late:
        ef = efiling_amount(year)
        room = tax - pcred_eff - cred_eff - (card_eff if ef_after_card else 0)   # 조특법 제104조의8② 단서
        ef = max(0, min(ef, room))
    o["매입공제"] = pcred_eff; o["카드발행공제"] = card_eff; o["전자신고공제"] = ef
    if exempt:
        o["차가감"] = -prepaid
    else:
        o["차가감"] = tax - pcred_eff - card_eff - ef - cred_eff - prepaid
    return o

# ───────── 폐업 잔존재화 (법 제10조⑥, 시행령 제66조②⑤) ─────────
def half_index(d):   # 일반과세자 과세기간(법 제5조①) 번호
    return d.year * 2 + (0 if d.month <= 6 else 1)
def vat_closure(closed, assets=(), stocks=()):
    tot = 0; items = []
    for kind, cost, used in assets:
        n = half_index(closed) - half_index(used)      # 취득·공급 모두 그 과세기간 개시일로 본다 (제66조⑤)
        if kind == "건물":
            n = min(n, 20); v = F(cost) * (1 - F(5, 100) * n)
        else:
            n = min(n, 4); v = F(cost) * (1 - F(25, 100) * n)
        v = fl(v); items.append(v); tot += v
    tot += sum(stocks)
    return {"공급가액": tot, "매출세액": fl(F(tot) / 10), "items": items}

# ───────── 간이→일반 전환 재고매입세액 (시행령 제86조③) ─────────
def vat_conversion(changed, stocks=(), assets=()):
    k = 1 - F(5, 1000) * 110 / 10
    tot = 0; items = []
    for s in stocks:
        v = fl(F(s) * 10 / 110 * k); items.append(v); tot += v
    for kind, cost, acq in assets:
        # 간이과세자 과세기간: 1.1.~12.31. (변경되는 해는 1.1.~변경 전날, 법 제5조④)
        n = changed.year - acq.year + (1 if (changed.month, changed.day) != (1, 1) else 0)
        if kind == "건물":
            n = min(n, 20); f = 1 - F(10, 100) * n
        else:
            n = min(n, 4); f = 1 - F(50, 100) * n
        f = max(f, 0)
        v = fl(F(cost) * f * 10 / 110 * k); items.append(v); tot += v
    return {"재고매입세액": tot, "items": items}

# ───────── 간주임대료 (소득세법 시행령 제53조③④, 부가가치세법 시행령 제65조①) ─────────
# 정기예금이자율: 소득세법 시행규칙 제23조①·부가가치세법 시행규칙 제47조 — 2024.3.22. 개정 3.5%, 2025.3.21. 개정 3.1% (2026년 중 개정 없음)
DEPOSIT_RATE = {2024: F(35, 1000), 2025: F(31, 1000), 2026: F(31, 1000)}
def rent_deposit(year, deposit, start, end, housing=False, construction=0, interest=0, estimate=False):
    rate = DEPOSIT_RATE[year]
    days = (end - start).days + 1
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    yd = 366 if leap else 365
    if housing:
        base = max(0, deposit - 300_000_000)
        inc = F(base) * days * F(60, 100) / yd * rate
        if not estimate: inc -= interest
        vat_supply = 0
    else:
        if estimate:
            inc = F(deposit) * days / yd * rate
        else:
            inc = F(max(0, deposit - construction)) * days / yd * rate - interest
        vat_supply = fl(F(deposit) * days * rate / yd)
    inc = max(0, fl(inc))
    o = {"소득세_간주임대료": inc, "부가세_공급가액": vat_supply}
    if not housing: o["부가세"] = fl(F(vat_supply) / 10)
    return o

# ───────── 가산세 (국세기본법 제47조의2·제47조의3·제47조의4·제48조) ─────────
import calendar
def add_months_end(deadline, n):
    """'법정신고기한이 지난 후 n개월 이내'의 마지막 날. 기산일 = 기한 다음 날(초일불산입),
    민법 제160조: 최후 월에서 기산일에 해당한 날의 전일, 해당일이 없으면 그 월의 말일."""
    start = deadline + dt.timedelta(days=1)
    y = start.year + (start.month - 1 + n) // 12
    m = (start.month - 1 + n) % 12 + 1
    last = calendar.monthrange(y, m)[1]
    if start.day > last:
        return dt.date(y, m, last)
    return dt.date(y, m, start.day) - dt.timedelta(days=1)
# 공휴일 (토·일 외) — 검증용 최소 목록. 음력·대체공휴일은 관공서의 공휴일에 관한 규정 기준으로 직접 적음.
HOLIDAYS = set()
for _y in range(2024, 2031):
    for _m, _d in [(1,1),(3,1),(5,5),(6,6),(8,15),(10,3),(10,9),(12,25)]:
        HOLIDAYS.add(dt.date(_y,_m,_d))
def is_off(d, use_holidays=True):
    return d.weekday() >= 5 or (use_holidays and d in HOLIDAYS)
def extend(d, use_holidays=True):
    while is_off(d, use_holidays): d += dt.timedelta(days=1)
    return d
NEW_LAW = dt.date(2026, 7, 1)   # 법률 제21212호 부칙 제1조 단서: 제47조의4 개정규정 2026.7.1. 시행
DAILY = F(22, 100000)           # 시행령 제27조의4①
MONTHLY = F(67, 10000)          # 시행령 제27조의4② (2026.7.1. 시행)
def months_elapsed(due, last_day):
    """지정납부기한 다음 날부터 last_day(포함)까지 경과한 개월 수 (만 1개월 단위)."""
    k = 0
    while add_months_end(due, k + 1) <= last_day: k += 1
    return k
def penalty(deadline, unpaid, typ="무신고", fraud=False, filed=None, paid=None, pay_deadline=None,
            notice_date=None, notice_due=None, notice_amount=None, partial=(), dunning=0,
            double_entry=False, revenue=0, zero_rated=0, extend_period=True, small_scope="post",
            nonotice_new_excl=True, chunk_floor=False):
    o = {}
    # 신고 관련 가산세
    rep = 0
    if typ == "무신고":
        rep = F(unpaid) * (F(40, 100) if fraud else F(20, 100))
        if double_entry:
            rep = max(rep, F(revenue) * (F(14, 10000) if fraud else F(7, 10000)))
        rep = fl(rep) + fl(F(zero_rated) * 5 / 1000)
    elif typ == "과소신고":
        rep = fl(F(unpaid) * (F(40, 100) if fraud else F(10, 100))) + fl(F(zero_rated) * 5 / 1000)
    o["신고가산세"] = rep
    red = F(0)
    if filed and rep:
        steps = [(1, 50), (3, 30), (6, 20)] if typ == "무신고" else [(1, 90), (3, 75), (6, 50), (12, 30), (18, 20), (24, 10)]
        for n, pct in steps:
            end = add_months_end(deadline, n)
            if extend_period: end = extend(end)      # 국세기본법 제4조 → 민법 제161조
            if filed <= end:
                red = F(rep) * pct / 100; break
    o["감면"] = fl(red)
    # 납부지연가산세
    pd0 = pay_deadline or deadline
    chunks = [(d, a) for d, a in partial]
    rest = unpaid - sum(a for _, a in chunks)
    chunks.append((paid, rest))
    new = (notice_due is not None and notice_due >= NEW_LAW)
    Q = (lambda x: F(fl(x))) if chunk_floor else (lambda x: x)
    pre = F(0); post = F(0); unpaid_at_due = 0; three_chunks = 0      # 고지 전 일할분 / 지정납부기한 후분
    if notice_amount is None and notice_date is not None:
        # 고지세액 입력이 없으면: 본세 + 신고 관련 가산세(감면 후) + 고지 전 납부지연가산세 (가산세는 그 세목으로 고지 — 제47조②)
        pre0 = sum(F(a) * max(0, ((notice_date if d >= notice_date else d) - dt.timedelta(days=1 if (d >= notice_date or d >= NEW_LAW) else 0) - pd0).days) * DAILY for d, a in chunks if a > 0 and d is not None)
        notice_amount = unpaid + o["신고가산세"] - o["감면"] + fl(pre0)
    small = notice_amount is not None and notice_amount < 1_500_000     # 제47조의4⑧
    for d, a in chunks:
        if a <= 0 or d is None: continue
        if notice_date is None or d < notice_date:
            # 고지 전에 낸 분: 종전 문언은 납부일까지, 2026.7.1. 이후는 납부일 전날까지
            last = d
            if d >= NEW_LAW and nonotice_new_excl: last = d - dt.timedelta(days=1)
            pre += Q(F(a) * max(0, (last - pd0).days) * DAILY)
            continue
        days = max(0, (notice_date - dt.timedelta(days=1) - pd0).days)
        if not new and small and small_scope == "all": days = 0
        pre += Q(F(a) * days * DAILY)
        if d > notice_due:
            unpaid_at_due += a; three_chunks += fl(F(a) * 3 / 100)
            if not small:
                if not new:
                    post += Q(F(a) * min((d - notice_due).days, (add_months_end(notice_due, 60) - notice_due).days) * DAILY)   # ⑦ 5년 한도(역에 의한 계산)
                else:
                    post += Q(F(a) * min(months_elapsed(notice_due, d - dt.timedelta(days=1)), 60) * MONTHLY)
    three = 0; fee = 0
    if unpaid_at_due:
        three = three_chunks if chunk_floor else fl(F(unpaid_at_due) * 3 / 100)
        if new and dunning and not small: fee = dunning
    o["납부지연_고지전"] = fl(pre); o["납부지연_기한후"] = fl(post); o["납부지연_3%"] = three; o["독촉비용"] = fee
    o["납부지연"] = fl(pre) + fl(post) + three + fee
    o["가산세합계"] = o["신고가산세"] - o["감면"] + o["납부지연"]
    return o

# ───────── 분납 (소득세법 제77조·시행령 제140조, 지방세법 제95조④·시행령 제92조③) ─────────
def rnd(x):
    return floor(x + F(1, 2))
def installment(year, due, local=None, sincere=False):
    if local is None: local = rnd(F(due) / 10)     # 입력이 없을 때의 가정값(도구와 같이 반올림)
    if due > 20_000_000: lim = fl(F(due) / 2)
    elif due > 10_000_000: lim = due - 10_000_000
    else: lim = 0
    if local > 2_000_000: llim = fl(F(local) / 2)
    elif local > 1_000_000: llim = local - 1_000_000
    else: llim = 0
    base = dt.date(year + 1, 6, 30) if sincere else dt.date(year + 1, 5, 31)
    d1 = extend(base)                                   # 국세기본법 제5조①
    d2 = extend(add_months_end(d1, 2))                  # 연장된 납부기한 기준 2개월
    d2b = extend(add_months_end(base, 2))               # 법정 납부기한(5.31.) 기준 2개월
    return {"분납한도": lim, "최소납부": due - lim, "지방분납한도": llim, "납부기한": d1, "분납기한일": d2, "분납기한일_법정기준": d2b}

# ───────── 기타소득 (소득세법 제21조·제84조·제129조①6호·제14조③8호, 시행령 제87조) ─────────
BRACKETS = [(14_000_000, 6, 0), (50_000_000, 15, 840_000), (88_000_000, 24, 6_240_000), (150_000_000, 35, 15_360_000),
            (300_000_000, 38, 37_060_000), (500_000_000, 40, 94_060_000), (1_000_000_000, 42, 174_060_000), (None, 45, 384_060_000)]
TAX_ROUND = True   # 도구는 산출세액을 원 미만 반올림 (끝수 처리 — 보고 D)
def income_tax(base):
    lo = 0
    for hi, r, acc in BRACKETS:
        if hi is None or base <= hi:
            return (rnd if TAX_ROUND else fl)(acc + F(base - lo) * r / 100)
        lo = hi
def other_income(paids, kind="강연", actuals=(), base=None):
    pct = {"강연": 60, "권리금": 60, "상금": 80, "실제경비": 0}[kind]
    tot = 0; wh = 0; whl = 0
    for i, p in enumerate(paids):
        act = actuals[i] if i < len(actuals) else 0
        exp = max(fl(F(p) * pct / 100), act)          # 의제 필요경비는 원 미만 버림 (소득금액 쪽으로 올림 — 보고 D)
        inc = max(0, p - exp)
        if inc <= 50_000: continue                     # 제84조3호 과세최저한
        tot += inc
        t = fl(F(inc) * 20 / 100); wh += t
    whl = fl(F(wh) / 10)
    o = {"기타소득금액": tot, "원천징수": wh + whl, "원천소득세": wh}
    if base is not None:
        add = income_tax(base + tot) - income_tax(base)
        o["종합과세_추가세액"] = add; o["유불리"] = add - wh
    return o
