"""귀속연도의 신고·납부 기한을 실제 날짜로 계산한다 (국세기본법 제5조①: 토·일요일·공휴일·대체공휴일·노동절이면 다음날).

규칙: reference/rules/<귀속연도>.json 의 '신고납부기한'(법정 월일, 근거 조문)과 '공휴일'(시행일별 양력 공휴일·대체공휴일 대상).
음력 공휴일(설날·추석·부처님 오신 날), 선거일, 임시공휴일은 반영하지 않는다 — 계산된 날짜가 그런 날인지 확인이 필요하면 표시한다.

사용 예:
    python tools/deadlines.py 2025
    python tools/deadlines.py 2026 --start 2026-03-02     # 사업 개시일 → 사업자등록 신청 기한 (부가가치세법 제8조①)
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEEK = "월화수목금토일"
# 음력 공휴일이 올 수 있는 양력 범위 (설날 연휴 1월 하순~2월 하순, 부처님 오신 날 4월 하순~5월 하순, 추석 연휴 9월 상순~10월 상순)
LUNAR_WINDOWS = [((1, 20), (2, 22), "설날 연휴"), ((4, 20), (5, 28), "부처님 오신 날"), ((9, 6), (10, 10), "추석 연휴")]


def rules(year: int) -> dict:
    return json.loads((ROOT / "reference" / "rules" / f"{year}.json").read_text(encoding="utf-8"))


def holiday_version(H: dict, day: dt.date) -> dict:
    vs = [v for v in H["버전"] if dt.date.fromisoformat(v["시행"]) <= day]
    if not vs:
        raise ValueError(f"{day}에 시행 중인 공휴일 규정이 규칙에 없습니다")
    return vs[-1]


def solar_holidays(H: dict, year: int) -> dict[dt.date, str]:
    """해당 연도의 양력 공휴일 + 토·일요일과 겹칠 때의 대체공휴일 (관공서의 공휴일에 관한 규정 제3조①1호·③)"""
    out: dict[dt.date, str] = {}
    for mmdd in sorted({k for v in H["버전"] for k in v["양력"]}):
        d = dt.date.fromisoformat(f"{year}-{mmdd}")
        v = holiday_version(H, d) if dt.date.fromisoformat(H["버전"][0]["시행"]) <= d else None
        if v and mmdd in v["양력"]:
            out[d] = v["양력"][mmdd]
    subs = {}
    for d, name in sorted(out.items()):
        v = holiday_version(H, d)
        if d.strftime("%m-%d") in v["대체_토일"] and d.weekday() >= 5:
            s = d + dt.timedelta(days=1)
            while s.weekday() >= 5 or s in out or s in subs:
                s += dt.timedelta(days=1)
            subs[s] = f"{name} 대체공휴일"
    out.update(subs)
    return out


def is_off(day: dt.date, H: dict, cache: dict) -> str | None:
    if day.weekday() >= 5:
        return WEEK[day.weekday()] + "요일"
    if day.strftime("%m-%d") == "05-01":
        return "노동절"
    hol = cache.setdefault(day.year, solar_holidays(H, day.year))
    # 음력·임시공휴일은 계산하지 않는다 — 국세청 세무일정 등으로 확인된 날만 규칙의 '확인된_휴일'에 적어 둔다
    return hol.get(day) or H.get("확인된_휴일", {}).get("날짜", {}).get(day.isoformat()) or confirmed_all().get(day.isoformat())


@functools.lru_cache
def confirmed_all() -> dict[str, str]:
    """모든 연도 규칙의 '확인된_휴일'을 합친 표 — 2025년 귀속 기한이 2026년 설 연휴에 걸리는 경우처럼 다른 해 규칙에 적힌 날도 찾는다."""
    out: dict[str, str] = {}
    for p in sorted((Path(__file__).resolve().parent.parent / "reference" / "rules").glob("[0-9][0-9][0-9][0-9].json")):
        out.update(json.loads(p.read_text(encoding="utf-8")).get("공휴일", {}).get("확인된_휴일", {}).get("날짜", {}))
    return out


def unreflected(H: dict) -> str:
    """반영하지 않은 휴일 목록 + 규칙에 날짜를 확인해 적어 둔 해(그 해의 음력 공휴일·선거일은 반영됨)."""
    years = sorted({k[:4] for k in confirmed_all()})
    return ", ".join(H["반영하지_않음"]) + (f" (단, {years[0]}~{years[-1]}년 중 규칙에 날짜를 확인해 적은 설날·추석·부처님오신날·선거일·임시공휴일은 반영)" if years else "")


def lunar_risk(day: dt.date) -> str | None:
    """음력 공휴일이 걸릴 수 있는 기간이면 그 이름 — 그 해의 날짜를 규칙 '확인된_휴일'에 이미 적어 두었으면 경고하지 않는다(이미 연장에 반영)."""
    known = confirmed_all()
    for (m1, d1), (m2, d2), name in LUNAR_WINDOWS:
        if dt.date(day.year, m1, d1) <= day <= dt.date(day.year, m2, d2):
            key = name.split()[0].replace(" ", "")[:2]          # 설날·부처·추석
            if any(k.startswith(str(day.year)) and key in v.replace(" ", "") for k, v in known.items()):
                return None
            return name
    return None


def deadlines(year: int) -> list[dict]:
    R = rules(year)
    H, cache, out = R["공휴일"], {}, []
    for item in R["신고납부기한"]["항목"]:
        y = year + (1 if item["연도"] == "다음" else 0)
        if "월말" in item:
            mo = int(item["월말"])
            legal = (dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1))
        else:
            legal = dt.date.fromisoformat(f"{y}-{item['월일']}")
        day, why = extend(legal, H, cache)
        risk = lunar_risk(day)
        out.append({"이름": item["이름"], "법정": legal, "기한": day, "연장사유": why, "근거": item["근거"],
                    "확인": f"{risk} 기간 — 음력 공휴일이면 다음날로 연장" if risk else None, "주의": item.get("주의")})
    return out


def extend(day: dt.date, H: dict, cache: dict) -> tuple[dt.date, list[str]]:
    """기한이 토·일·공휴일이면 다음날 (국세기본법 제5조①)"""
    why = []
    while (reason := is_off(day, H, cache)):
        why.append(f"{day:%m.%d.} {reason}")
        day += dt.timedelta(days=1)
    return day, why


def registration(start: dt.date, purchases: tuple = ()) -> list[dict]:
    """사업 개시일 → 사업자등록 신청 기한, 등록 전 매입세액을 공제받으려면 신청해야 하는 날."""
    R = rules(start.year)
    S, H, cache = R["사업자등록"], R["공휴일"], {}
    out = []
    legal = start + dt.timedelta(days=S["신청기한_일수"])  # 초일불산입: 개시일 다음 날부터 20일째 (국세기본법 제4조 → 민법)
    day, why = extend(legal, H, cache)
    out.append({"이름": "사업자등록 신청 기한", "법정": legal, "기한": day, "연장사유": why, "근거": "부가가치세법 제8조①",
                "산식": f"사업 개시일 {start} 다음 날부터 {S['신청기한_일수']}일"})
    n = S["등록전매입세액_신청기한_일수"]
    for who, end in (("일반과세자", dt.date(start.year, 6, 30) if start.month <= 6 else dt.date(start.year, 12, 31)),
                     ("간이과세자", dt.date(start.year, 12, 31))):
        legal = end + dt.timedelta(days=n)
        day, why = extend(legal, H, cache)
        out.append({"이름": ("등록 전 매입세액을 공제받는 신청 기한" if who == "일반과세자" else "등록 전 매입 세액공제(0.5%)를 받는 신청 기한") + f" ({who})", "법정": legal, "기한": day, "연장사유": why,
                    "근거": "부가가치세법 제39조①8호 단서, 제5조", "산식": f"개시일이 속한 과세기간 종료일 {end} 다음 날부터 {n}일"})
    for p in purchases:   # 개시 전에 산 것(인테리어 계약금 등): 그 공급시기가 속한 과세기간 기준
        for who, end in (("일반과세자", dt.date(p.year, 6, 30) if p.month <= 6 else dt.date(p.year, 12, 31)), ("간이과세자", dt.date(p.year, 12, 31))):
            legal = end + dt.timedelta(days=n)
            HH = rules(legal.year)["공휴일"] if (ROOT / "reference" / "rules" / f"{legal.year}.json").exists() else H
            day, why = extend(legal, HH, cache)
            out.append({"이름": f"{p} 매입분 " + ("매입세액을 공제받으려면" if who == "일반과세자" else "매입 세액공제(0.5%)를 받으려면") + f" 이날까지 등록 신청 ({who})", "법정": legal, "기한": day, "연장사유": why,
                        "근거": "부가가치세법 제39조①8호 단서, 제17조(세금계산서 먼저 발급 시 공급시기)", "산식": f"그 매입의 공급시기가 속한 과세기간 종료일 {end} 다음 날부터 {n}일"})
    for r in out:
        risk = lunar_risk(r["기한"])
        r["확인"] = f"{risk} 기간 — 음력 공휴일이면 다음날로 연장" if risk else None
    return out


def withholding_items(paid: dt.date) -> list[tuple[str, dt.date, str]]:
    """지급일 → [(항목, 법정 기한, 근거)] (원천세·간이지급명세서·지급명세서)"""
    nm = dt.date(paid.year + (paid.month == 12), paid.month % 12 + 1, 1)
    last = dt.date(nm.year + (nm.month == 12), nm.month % 12 + 1, 1) - dt.timedelta(days=1)
    half_end = 6 if paid.month <= 6 else 12
    hm = dt.date(paid.year + (half_end == 12), (half_end % 12) + 1, 1)
    hlast = dt.date(hm.year + (hm.month == 12), hm.month % 12 + 1, 1) - dt.timedelta(days=1)
    return [("원천세 신고·납부 (원천징수이행상황신고서)", nm.replace(day=10), "소득세법 제128조① (원천징수한 달의 다음 달 10일)"),
            ("원천세 반기납부 승인·지정받은 경우", hm.replace(day=10), "소득세법 제128조②, 시행령 제186조 (반기 마지막 달의 다음 달 10일)"),
            ("간이지급명세서 — 사업소득·인적용역 기타소득 (매월)", last, "소득세법 제164조의3①2호·3호 (지급일이 속하는 달의 다음 달 말일)"),
            ("간이지급명세서 — 상용 근로소득", hlast if paid.year <= 2026 else last,
             "소득세법 제164조의3①1호 — 2026년 지급분까지 반기(반기 마지막 달의 다음 달 말일), 월별 제출은 2027.1.1. 시행(2027년은 반기 제출해도 가산세 없음, 제81조의11③1호)"),
            ("지급명세서 (사업·근로소득)", dt.date(paid.year + 1, 3, 10), "소득세법 제164조① (다음 연도 3월 10일, 기타소득 등은 2월 말일)")]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    import officelog
    officelog.tool("deadlines", sys.argv[1:])   # 사무실 화면이 켜져 있을 때만 기록
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("year", type=int, nargs="?", help="귀속연도 (--start 를 주면 생략 가능)")
    ap.add_argument("--refund-claim", type=int, metavar="귀속연도", help="그 귀속연도 종합소득세의 경정청구 기한 (법정신고기한 후 5년, 국세기본법 제45조의2①) — 규칙 파일이 없는 옛 연도도 계산")
    ap.add_argument("--sincere", action="store_true", help="--refund-claim 과 함께: 성실신고확인대상사업자로 신고한 해 — 법정신고기한 6월 30일(소득세법 제70조의2②) 기준으로 계산")
    ap.add_argument("--vat-period", type=int, choices=(1, 2), help="--refund-claim 과 함께: 그 연도 부가가치세 제1기·제2기 확정신고의 경정청구 기한 (확정신고기한 7.25.·다음 해 1.25., 부가가치세법 제49조①)")
    ap.add_argument("--closed", help="폐업일 YYYY-MM-DD → 폐업 확정신고, 종합소득세, 원천세·지급명세서(직원·프리랜서가 있었으면) 기한")
    ap.add_argument("--paid-on", help="원천징수 대상 소득을 지급한 날 YYYY-MM-DD → 원천세 신고·납부, 간이지급명세서, 지급명세서 기한")
    ap.add_argument("--purchase-on", action="append", default=[], help="--start 와 함께: 개시 전에 산 날(세금계산서 공급시기) — 그 매입세액을 공제받으려면 언제까지 등록해야 하는지 (여러 번 가능)")
    ap.add_argument("--calendar", type=int, metavar="연도", help="그 달력연도 1~12월에 오는 기한을 귀속연도와 무관하게 모아 보기 (전년 귀속 확정신고 + 그해 예정·중간예납 등)")
    ap.add_argument("--payroll", action="store_true", help="--calendar 와 함께: 직원 급여 매월 지급 — 매월 원천세·근로소득 간이지급명세서 행 추가")
    ap.add_argument("--freelancer-pay", action="store_true", help="--calendar --payroll 과 함께: 3.3%% 사업소득 지급도 매월 있음 — 사업소득 간이지급명세서 행 추가")
    ap.add_argument("--notice", help="고지서(처분 통지)를 받은 날 YYYY-MM-DD → 이의신청·심사청구·심판청구 기한 (받은 날부터 90일, 국세기본법 제61조①·제66조⑥·제68조①)")
    ap.add_argument("--extend-request", help="연장받으려는 신고·납부 기한 YYYY-MM-DD → 기한연장 신청 마감 (기한 만료일 3일 전, 국세기본법 시행령 제3조)")
    ap.add_argument("--start", help="사업 개시일 YYYY-MM-DD → 사업자등록 신청 기한만 계산 (귀속연도는 개시일의 연도)")
    a = ap.parse_args([x for x in sys.argv[1:] if x != "--no-log"])   # report.py 와 같이 --no-log 를 붙여도 되게
    if a.vat_period and not a.refund_claim:
        raise SystemExit('--vat-period 는 --refund-claim <연도> 와 함께 씁니다.')
    if a.notice or a.extend_request:
        d0 = dt.date.fromisoformat(a.notice or a.extend_request)
        rf = ROOT / 'reference' / 'rules' / f'{d0.year}.json'
        if not rf.exists():
            rf = sorted((ROOT / 'reference' / 'rules').glob('*.json'))[-1]
        H, cache = json.loads(rf.read_text(encoding='utf-8'))['공휴일'], {}
        today = dt.date.today()
        if a.notice:
            legal = d0 + dt.timedelta(days=90)   # 초일 불산입(국세기본법 제4조 → 민법 제157조): 받은 다음 날부터 90일째
            day, why = extend(legal, H, cache)
            print(f"# 불복 청구 기한 — 처분 통지를 받은 날 {d0}" + chr(10))
            print(f"- 이의신청(세무서·지방국세청) / 심사청구(국세청) / 심판청구(조세심판원) 중 하나: **{day}({WEEK[day.weekday()]})**까지{' (지남)' if day < today else ''}"
                  + (f" — 90일째 {legal}이 {', '.join(why)}" if why else "") + " — 국세기본법 제61조①, 제66조⑥, 제68조①, 제5조①")
            print("- 이의신청을 먼저 했으면 그 결정 통지를 받은 날부터 90일 안에 심사·심판청구를 합니다(제61조②·제68조②). 감사원 심사청구는 따로 있습니다.")
            print("- 청구해도 고지된 세금의 납부기한은 그대로입니다(집행이 정지되지 않음, 제57조). 가산세가 더 붙지 않게 먼저 내고 다투는 방법도 있습니다.")
            print("- 고지서를 받은 날이 불확실하면 등기우편 수령일·홈택스 전자송달 열람일을 확인하세요(전자송달은 국세정보통신망에 저장된 때 도달, 제12조①단서). 처분을 '안 날'과 '받은 날'이 다르면 세무사 확인을 권장합니다.")
        if a.extend_request:
            legal = d0 - dt.timedelta(days=3)
            print(f"# 기한연장 신청 마감 — 연장받으려는 기한 {d0}" + chr(10))
            print(f"- 신청 마감: **{legal}({WEEK[legal.weekday()]})** (기한 만료일 3일 전 — 국세기본법 시행령 제3조). 3일 전까지 신청할 수 없다고 인정되면 만료일까지 가능(같은 조 단서).")
            print("- 신고기한 연장은 국세기본법 제6조·시행령 제2조(화재·재해·도난 등), 납부기한 연장은 국세징수법 제13조 — 만료일 10일 전까지 신청했는데 10일 안에 통지가 없으면 승인된 것으로 봅니다(제13조⑤). 연장 기간은 9개월 이내, 특별재난지역 등은 2년 이내(국세징수법 시행령 제12조).")
            print("- '3일 전'이 휴일이면 앞당겨지는지는 조문에 없습니다 — 그보다 일찍 내세요.")
        return
    if a.refund_claim:
        y = a.refund_claim
        vp = a.vat_period
        if vp and a.sincere:
            raise SystemExit('--sincere 는 종합소득세용입니다 (--vat-period 와 함께 쓰지 않음).')
        legal = (dt.date(y, 7, 25) if vp == 1 else dt.date(y + 1, 1, 25)) if vp else (dt.date(y + 1, 6, 30) if a.sincere else dt.date(y + 1, 5, 31))
        has = lambda yy: (ROOT / 'reference' / 'rules' / f'{yy}.json').exists()
        dl, why = (extend(legal, rules(y)["공휴일"], {}) if has(y) else (None, None))
        if dl is None:
            def wk0(d):
                w = []
                while d.weekday() >= 5:
                    w.append(f"{d:%m.%d.} 주말")
                    d += dt.timedelta(days=1)
                return d, w + ["토·일요일만 반영, 그 해 공휴일 표가 없어 공휴일과 겹치면 다음날 — 확인 필요"]
            dl, why = wk0(legal)
        end_legal = dl.replace(year=dl.year + 5)
        def wk(d):
            w = []
            while d.weekday() >= 5:
                w.append(f"{d:%m.%d.} {'토' if d.weekday() == 5 else '일'}요일")
                d += dt.timedelta(days=1)
            return d, w + ["토·일요일만 반영, 그 해 공휴일 표가 없어 공휴일과 겹치면 다음날 — 확인 필요"]
        end, why2 = (extend(end_legal, rules(end_legal.year)["공휴일"], {}) if has(end_legal.year) else wk(end_legal))
        today = dt.date.today()
        print(f"# {y}년 " + (f"제{vp}기 부가가치세" if vp else "귀속 종합소득세") + " 경정청구 기한" + chr(10))
        print(f"- 법정신고기한: **{dl}({WEEK[dl.weekday()]})** ({', '.join(why) or '연장 없음'}) — " + ("부가가치세법 제49조① (확정신고)" if vp else "소득세법 " + ("제70조의2② (성실신고확인대상)" if a.sincere else "제70조①")) + ", 국세기본법 제5조①")
        print(f"- 경정청구 기한: **{end}({WEEK[end.weekday()]})**{' (지남)' if end < today else ''} ({', '.join(why2) or '연장 없음'}) — 법정신고기한이 지난 후 5년 이내 (국세기본법 제45조의2①)")
        print("- 기한 안에 신고(또는 기한 후 신고)한 경우에 청구할 수 있습니다. 세무서는 청구를 받은 날부터 2개월 안에 결과를 알립니다(같은 조 ③). 환급되면 국세환급가산금이 붙습니다(국세기본법 제52조 — 이율은 시행령, 확인 필요).")
        if not has(y):
            print(f"- {y}년 귀속 계산 규칙이 없어 **환급 금액은 계산하지 않습니다**(CLAUDE.md 원칙). 기억이나 다른 연도 세율로 어림하지 말고, 홈택스 신고서와 그 해 법령으로 계산하도록 안내하세요.")
        if vp:
            print("- 이 기한은 확정신고 기준입니다(예정신고분만 따로 청구하는 경우의 기준일은 확인 필요). 폐업했으면 폐업 확정신고기한(폐업일이 속한 달의 다음 달 25일, 제49조①)이 기준이라 다릅니다 — 확인 필요.")
        elif not a.sincere:
            print("- 성실신고확인대상사업자로 신고한 해라면 법정신고기한이 6월 30일(소득세법 제70조의2②)이라 경정청구 기한도 그만큼 뒤입니다 — `--sincere`를 붙여 다시 계산하세요.")
        if not vp:
            print("- 지방소득세는 위택스(지방자치단체)에 따로 청구합니다.")
        return
    if a.closed:
        c = dt.date.fromisoformat(a.closed)
        cache = {}
        nm = dt.date(c.year + (c.month == 12), c.month % 12 + 1, 1)
        H = rules(c.year)["공휴일"]
        Hn = rules(nm.year)["공휴일"] if (ROOT / 'reference' / 'rules' / f'{nm.year}.json').exists() else H
        Hy = rules(c.year + 1)["공휴일"] if (ROOT / 'reference' / 'rules' / f'{c.year + 1}.json').exists() else H
        items = [("부가가치세 폐업 확정신고·납부 (일반·간이 모두)", nm.replace(day=25), Hn, "부가가치세법 제49조①·제67조① (폐업일이 속한 달의 다음 달 25일, 과세기간은 그 기 개시일~폐업일 — 제5조③)"),
                 ("사업장현황신고 (면세사업자)", dt.date(c.year + 1, 2, 10), Hy, "소득세법 제78조① (폐업해도 다음 해 2월 10일 — 휴·폐업 시 그 날까지의 수입금액)"),
                 ("폐업한 달까지 지급한 급여·사업소득 원천세", nm.replace(day=10), Hn, "소득세법 제128조① (지급한 달의 다음 달 10일 — 반기납부자도 폐업하면 그 달의 다음 달 10일, 시행령 제186조)"),
                 ("근로·사업소득 지급명세서", dt.date(c.year + (c.month == 12), c.month % 12 + 1, 1).replace(day=1) + dt.timedelta(days=0), Hn, "소득세법 제164조① 단서 — 폐업하면 폐업일이 속한 달의 다음다음 달 말일 (아래 계산 참고)"),
                 ("종합소득세 확정신고·납부 (1.1.~폐업일 소득)", dt.date(c.year + 1, 5, 31), Hy, "소득세법 제70조① (폐업해도 다음 해 5월)")]
        # 지급명세서: 다음다음 달 말일
        m2 = dt.date(nm.year + (nm.month == 12), nm.month % 12 + 1, 1)
        last2 = dt.date(m2.year + (m2.month == 12), m2.month % 12 + 1, 1) - dt.timedelta(days=1)
        items[3] = (items[3][0], last2, rules(last2.year)["공휴일"] if (ROOT / 'reference' / 'rules' / f'{last2.year}.json').exists() else H, items[3][3])
        print(f"# 폐업 관련 기한 — 폐업일 {c}({WEEK[c.weekday()]})\n")
        print("| 기한 | 항목 | 법정 | 연장 사유 | 근거 |")
        print("|---|---|---|---|---|")
        for name, legal, hh, why in sorted(items, key=lambda x: x[1]):
            day, ext = extend(legal, hh, cache)
            print(f"| **{day:%Y-%m-%d}({WEEK[day.weekday()]})**{' (지남)' if day < dt.date.today() else ''} | {name} | {legal:%m.%d.} | {', '.join(ext) or '-'} | {why} |")
        print("\n- **직원이 있었으면**: 퇴사하는 달 급여를 줄 때 중도퇴사 연말정산(소득세법 제137조①: 퇴직하는 달의 근로소득 지급 시), 퇴직금을 주면 퇴직소득 원천징수(제146조)와 "
              "그 지급명세서, 근로소득 간이지급명세서는 2027년 이후 지급분이면 폐업일이 속한 달의 다음 달 말일까지(제164조의3①), 2026년까지 지급분은 종전 규정(반기 제출, 부칙 <제19196호, 2022.12.31.> 제6조⑤)에 따릅니다 — 폐업 때 종전 기한은 확인 필요. 그때까지 지급명세서를 내면 따로 내지 않습니다. 4대보험 상실신고는 각 공단 절차입니다(이 도구 밖). 면세사업자가 아니면 '사업장현황신고' 행은 해당 없습니다.")
        print("- 폐업신고는 지체 없이 (부가가치세법 제8조⑧). 폐업일은 실제로 사업을 그만둔 날, 분명하지 않으면 폐업신고서 접수일 (시행령 제7조①3호).")
        print("- 남은 재고·감가상각자산은 폐업 확정신고 때 자기에게 공급한 것으로 보아 과세 (제10조⑥) — `calc.py vat-closure`. 사업을 통째로 넘기면(사업양도, 제10조⑨2호) 과세하지 않음 — reference/cases/topics/사업양도.md.")
        print("- 일반과세자는 그 기에 낸 예정고지 세액을 폐업 확정신고에서 뺍니다 (`vat-general --prepaid`). 폐업 확정신고의 기한표는 `report.py vat-general … --closed-on <폐업일>`.")
        print("- 지급명세서 폐업 특례는 제164조① 단서 원문으로 확인하세요(일용근로 등 소득별 기한이 다름). 반영하지 않은 것: " + unreflected(H))
        return
    if a.calendar:
        Y = a.calendar
        today = dt.date.today()
        out, cal_notes = {}, {}
        if a.freelancer_pay and not a.payroll:
            a.payroll = True     # 3.3% 지급만 있어도 매월 원천세·사업소득 간이지급명세서가 있다 — 근로소득 행은 아래에서 뺀다
            only_freelancer = True
        else:
            only_freelancer = False
        for yy in (Y - 1, Y):
            if (ROOT / 'reference' / 'rules' / f'{yy}.json').exists():
                for r in deadlines(yy):
                    if r['기한'].year == Y and not (a.payroll and '반기납부' in r['이름']):
                        out[(r['기한'], r['이름'])] = (f"{r['이름']} ({yy}년 귀속)", r['근거'], r['연장사유'])
                        if r.get('주의'):
                            cal_notes[r['이름']] = r['주의']
        if a.payroll:
            for k in range(12):
                paid = dt.date(Y - 1, 12, 25) if k == 0 else dt.date(Y, k, 25)
                for name, legal, why in withholding_items(paid):
                    if '반기납부' in name or '지급명세서 (사업' in name or ('사업소득' in name and not a.freelancer_pay):
                        continue
                    if only_freelancer and '근로소득' in name:
                        continue
                    H = rules(legal.year)['공휴일'] if (ROOT / 'reference' / 'rules' / f'{legal.year}.json').exists() else rules(Y)['공휴일']
                    day, ext = extend(legal, H, {})
                    if day.year == Y:
                        lab = (f"{'상' if paid.month <= 6 else '하'}반기({paid.year}-{'01~06' if paid.month <= 6 else '07~12'}) 지급분" if '근로소득' in name and '간이지급명세서' in name and paid.month in (6, 12)
                               else f"{paid:%Y-%m} 지급분")
                        out[(day, name)] = (f"{name} — {lab}", why.split(' (')[0].split(' — ')[0], ext)
        print(f"# {Y}년 달력 — 신고·납부 일정 (귀속연도와 무관하게 {Y}년 1~12월에 오는 기한, 국세기본법 제5조① 적용)" + chr(10))
        print('| 기한 | 항목 | 연장 사유 | 근거 |')
        print('|---|---|---|---|')
        for (day, _), (name, why, ext) in sorted(out.items()):
            print(f"| **{day:%Y-%m-%d}({WEEK[day.weekday()]})**{' (지남)' if day < today else ''} | {name} | {', '.join(ext) or '-'} | {why} |")
        for k, v in cal_notes.items():
            print(f"- {k}: {v}")
        print(chr(10) + '- ' + ('원천세는 매월 납부(반기납부 승인 없음) 기준입니다.' if a.payroll else '직원 급여가 있으면 --payroll(매월 원천세·간이지급명세서), 3.3% 지급이 있으면 --freelancer-pay 도 붙이세요.'))
        print('- 반영하지 않은 것: ' + unreflected(rules(Y if (ROOT / 'reference' / 'rules' / f'{Y}.json').exists() else Y - 1)['공휴일']) + ' — 음력 공휴일(설날·추석·부처님오신날)·임시공휴일·선거일에 걸리면 다음날입니다. 그 해 날짜는 우주항공청(한국천문연구원) 월력요항·관보로 확인하세요.')
        return
    if a.paid_on:
        paid = dt.date.fromisoformat(a.paid_on)
        H = rules(paid.year)["공휴일"]
        cache = {}
        nm = dt.date(paid.year + (paid.month == 12), paid.month % 12 + 1, 1)
        last = dt.date(nm.year + (nm.month == 12), nm.month % 12 + 1, 1) - dt.timedelta(days=1)
        half_end = 6 if paid.month <= 6 else 12
        hm = dt.date(paid.year + (half_end == 12), (half_end % 12) + 1, 1)
        hlast = dt.date(hm.year + (hm.month == 12), hm.month % 12 + 1, 1) - dt.timedelta(days=1)
        items = withholding_items(paid)
        _unused = [("원천세 신고·납부 (원천징수이행상황신고서)", nm.replace(day=10), "소득세법 제128조① (원천징수한 달의 다음 달 10일)"),
                 ("원천세 반기납부 승인·지정받은 경우", hm.replace(day=10), "소득세법 제128조②, 시행령 제186조 (반기 마지막 달의 다음 달 10일)"),
                 ("간이지급명세서 — 사업소득·인적용역 기타소득 (매월)", last, "소득세법 제164조의3①2호·3호 (지급일이 속하는 달의 다음 달 말일)"),
                 ("간이지급명세서 — 상용 근로소득", hlast if paid.year <= 2026 else last,
                  "소득세법 제164조의3①1호 — 2026년 지급분까지 반기(반기 마지막 달의 다음 달 말일), 월별 제출은 2027.1.1. 시행(2027년은 반기 제출해도 가산세 없음, 제81조의11③1호)"),
                 ("지급명세서 (사업·근로소득)", dt.date(paid.year + 1, 3, 10), "소득세법 제164조① (다음 연도 3월 10일, 기타소득 등은 2월 말일)")]
        print(f"# 원천징수 관련 기한 — 지급일 {paid}({WEEK[paid.weekday()]})\n")
        print("| 기한 | 항목 | 법정 | 연장 사유 | 근거 |")
        print("|---|---|---|---|---|")
        for name, legal, why in items:
            day, ext = extend(legal, rules(legal.year)["공휴일"] if (ROOT / 'reference' / 'rules' / f'{legal.year}.json').exists() else H, cache)
            print(f"| **{day:%Y-%m-%d}({WEEK[day.weekday()]})**{' (지남)' if day < dt.date.today() else ''} | {name} | {legal:%m.%d.} | {', '.join(ext) or '-'} | {why} |")
        print("\n- 원천징수는 '지급한 때' 기준입니다 — 12월분 급여를 1월에 주면 1월 지급분입니다(1월 귀속 급여를 2월 말까지 안 주면 2월 말에 지급한 것으로 보는 특례: 소득세법 제135조).")
        print("- 사업소득 3.3% = 소득세 3% + 지방소득세 0.3% (소득세법 제129조①3호, 지방세법 제103조의13). 근로소득은 간이세액표(소득세법 시행령 별표 2)로 뗍니다.")
        print("- 반기납부는 직전 연도 상시고용 20명 이하(금융·보험업 제외)가 반기 직전 달(6월·12월)에 신청합니다 (시행령 제186조①③). 승인돼도 간이지급명세서(사업소득 매월)는 따로 냅니다.")
        print("- 사업소득(보험모집인 등 연말정산 사업소득 제외)·인적용역 기타소득은 간이지급명세서를 매월 냈으면 그 부분은 지급명세서를 낸 것으로 봅니다(소득세법 제164조⑦) — 다음 해 지급명세서(사업소득 3월 10일, 기타소득 2월 말일, 제164조①)를 따로 내지 않아도 됩니다. 근로소득은 따로 냅니다.")
        print("- 미제출 가산세: python tools/calc.py statement-penalty. 반영하지 않은 것: " + unreflected(H))
        return
    if a.start:
        try:
            a.year = dt.date.fromisoformat(a.start).year
        except ValueError:
            raise SystemExit(f"--start {a.start}: 사업 개시일은 YYYY-MM-DD 형식의 실제 날짜로 넣습니다 (예: 2026-03-02).")
    if a.year is None:
        ap.error("귀속연도 또는 --start 가 필요합니다")
    if not (ROOT / "reference" / "rules" / f"{a.year}.json").exists():
        have = ", ".join(sorted(p.stem for p in (ROOT / "reference" / "rules").glob("*.json")))
        raise SystemExit(f"{a.year}년 귀속 규칙이 없어 기한을 계산하지 못합니다 (있는 연도: {have}). "
                         f"법정 기한의 월·일만 안내하고 '휴일 연장 미반영, 확인 필요'로 표시하세요. "
                         f"규칙은 python tools/new_year_rules.py {a.year} 로 만듭니다 (저장소 관리자).")
    if a.start:
        start = dt.date.fromisoformat(a.start)
        today = dt.date.today()
        print(f"# 사업자등록 신청 기한 — 사업 개시일 {start}({WEEK[start.weekday()]})\n")
        print("| 기한 | 항목 | 계산 | 연장 사유 | 근거 |")
        print("|---|---|---|---|---|")
        rows = registration(start, tuple(dt.date.fromisoformat(x) for x in a.purchase_on))
        for r in rows:
            d = r["기한"]
            print(f"| **{d:%Y-%m-%d}({WEEK[d.weekday()]})**{' (지남)' if d < today else ''} | {r['이름']} | {r['산식']} | {', '.join(r['연장사유']) or '-'} | {r['근거']} |")
        print("\n- 사업 개시일 전에도 신청할 수 있습니다 (부가가치세법 제8조① 단서). 개시일 전에 신청하면 최초 과세기간이 **신청한 날부터** 시작합니다(제5조② 단서) — "
              "개시 전 매입이 있는 일반과세자는 그 매입이 속한 과세기간 안에 미리 등록하면 그 기간 확정신고로 환급받을 수 있습니다.")
        print("- 간이과세자 행: 간이과세자는 매입세액을 환급받지 못하고, 세금계산서 등 매입 공급대가의 0.5%를 납부세액에서 빼는 세액공제만 있으며(제63조③) 공제액이 납부세액을 넘는 부분은 없는 것으로 봅니다(제63조⑥).")
        print("- 기한을 넘기면 미등록가산세가 있습니다 (부가가치세법 제60조①1호, 간이과세자 납부면제는 제69조②). 금액은 공급가액이 있어야 계산됩니다. "
              "면세사업자(학원·교습소 등)는 부가가치세법상 사업자가 아니라 이 가산세가 없고 소득세법 제168조에 따라 등록합니다(주택임대는 소득세법 제81조의12 가산세 별도) — 등록 전 매입세액 행도 해당 없음.")
        print("- 첫해 일정: 그 해 개업한 사업자는 종합소득세 중간예납(소득세법 제65조① 괄호: 과세기간 중 신규 개업자 제외)과 부가세 1기 예정고지(직전 과세기간 납부세액이 없음)가 없습니다 — `deadlines.py <귀속연도>` 표에서 그 행은 빼고 보세요.")
        print("- 사업 개시일은 업종마다 기준이 다릅니다 (부가가치세법 시행령 제6조: 제조업은 제조 시작일, 그 밖은 재화·용역 공급 시작일 등).")
        print("- 반영하지 않은 것: " + unreflected(rules(a.year)["공휴일"]) + " — 기한이 그런 날이면 다음날입니다.")
        for r in rows:
            if r["확인"]:
                print(f"- {r['이름']}: {r['확인']}")
        return
    rows = deadlines(a.year)
    print(f"# {a.year}년 귀속 신고·납부 기한 (국세기본법 제5조① 적용)\n")
    print("| 기한 | 항목 | 법정 기한 | 연장 사유 | 근거 |")
    print("|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: r["기한"]):
        d = r["기한"]
        print(f"| **{d:%Y-%m-%d}({WEEK[d.weekday()]})**{' (지남)' if d < dt.date.today() else ''} | {r['이름']} | {r['법정']:%m.%d.} | {', '.join(r['연장사유']) or '-'} | {r['근거']} |")
    notes = [f"- {r['이름']}: {r['확인']}" for r in rows if r["확인"]] + [f"- {r['이름']}: {r['주의']}" for r in rows if r["주의"]]
    R = rules(a.year)
    print("\n반영하지 않은 것: " + unreflected(R["공휴일"]) + " — 홈택스 공지로 확인하세요.")
    if notes:
        print("\n" + "\n".join(notes))


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError as e:
        have = ", ".join(sorted(x.stem for x in (Path(__file__).resolve().parent.parent / "reference" / "rules").glob("[0-9][0-9][0-9][0-9].json")))
        raise SystemExit(f"그 연도의 규칙 파일({Path(str(e.filename)).name})이 없어 휴일·기한을 계산할 수 없습니다 (있는 연도: {have}).")
    except ValueError as e:
        raise SystemExit(f"입력을 확인하세요 ({e}) — 날짜는 YYYY-MM-DD 형식의 실제 날짜입니다 (예: 2026-06-01).")
