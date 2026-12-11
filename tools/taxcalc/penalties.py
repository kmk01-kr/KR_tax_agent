"""가산세 (국세기본법 제47조의2~4, 제48조②): 무신고·과소신고·납부지연과 기한 후 신고·수정신고 감면.

날짜 계산: 기한은 국세기본법 제5조①(휴일 연장)을 적용한 실제 기한(tools/deadlines.py). '1개월 이내'는 기한 다음 날부터
역(曆)에 따라 계산한다 (국세기본법 제4조 → 민법). 납부지연 일수는 법정납부기한 다음 날부터 납부일까지다.

납부지연가산세는 2026.7.1. 개정(법률 제21212호)으로 둘로 나뉜다 (국세기본법 제47조의4①, 시행령 제27조의4):
  1호   법정납부기한 다음 날 ~ 납부고지일(고지 전 납부면 납부일)의 전날: 1일 10만분의 22
  1호의2 지정납부기한 다음 날 ~ 납부일 전날까지 경과한 개월 수: 월 1만분의 67 (5년 한도 ⑦, 고지세액 150만 미만 제외 ⑧)
  3호   지정납부기한까지 미납한 세액의 3%
  4호   독촉비용(등기우편 요금) — 금액 고시라 계산하지 않고 안내만
종전 규정(1호: 납부일까지 1일 10만분의 22, 납부고지일~지정납부기한 제외 / 3호 3% / ⑦ 지정납부기한 후 5년 한도 /
⑧ 150만 미만 체납은 지정납부기한 후 부분 제외)은 2026.6.30. 이전에 납부했거나, 그 전에 지정납부기한이 지난 건에 적용한다 (부칙 제3조).
일부만 납부한 경우 나눠 낸 금액마다 그 금액의 납부일까지로 계산해 더한다 (분납).
"""

from __future__ import annotations

import calendar
import dataclasses
import datetime as dt
from dataclasses import dataclass

from .common import RULES_DIR, Result, m, pct, rules, won

REFORM = dt.date(2026, 7, 1)      # 납부지연가산세 개편 시행일 (법률 제21212호 부칙 제1조 단서)


@dataclass
class PenaltyInput:
    귀속연도: int
    법정신고기한: dt.date              # 휴일 연장 적용 후 (deadlines.py)
    미납세액: int                      # 무신고: 신고로 납부해야 할 세액 / 과소신고: 과소신고 납부세액
    유형: str = "무신고"               # 무신고 | 과소신고
    부정행위: bool = False
    신고일: dt.date | None = None      # 기한 후 신고일 또는 수정신고일 (없으면 감면 없음)
    납부일: dt.date | None = None      # 실제 납부일 (없으면 오늘)
    복식부기의무자: bool = False       # 종합소득세 무신고: 수입금액 × 7/10,000(부정 14/10,000)과 비교
    수입금액: int = 0
    영세율과세표준: int = 0            # 부가세 무신고: 0.5% 가산
    무기장_산출세액: int | None = None  # 종합소득 산출세액 — 무기장가산세(소득세법 제81조의5)와 비교 (제47조의2⑥)
    직전연도수입: int | None = None     # 소규모사업자(직전연도 수입 4,800만원 미만)면 무기장가산세 없음
    신규사업자: bool = False
    법정납부기한: dt.date | None = None  # 기본: 법정신고기한과 같음
    납부고지일: dt.date | None = None    # 납부고지서 발급일 (고지 전에 납부했으면 비워 둔다)
    지정납부기한: dt.date | None = None  # 납부고지서의 납부기한
    고지세액: int | None = None          # ⑧ 150만원 기준 (납부고지서별·세목별 세액). 기본: 미납세액 + 가산세(고지 전 부분)
    분납: tuple = ()                     # 나눠 낸 금액 ((납부일, 금액), ...) — 나머지는 납부일에 낸 것으로 본다
    독촉비용: int = 0                    # 독촉장 등기우편 요금 (제47조의4①4호) — 고시 금액이라 입력받는다
    매출합계표_공급가액: int = 0          # 부가세: 기한까지 매출처별 세금계산서합계표를 내지 않은 부분의 공급가액 (전자세금계산서 전송분 제외)
    합계표_제출일: dt.date | None = None  # 그 합계표를 낸 날 (기본: 신고일)
    합계표_예정분: bool = False           # 예정신고 때 못 내고 확정신고 때 낸 경우 (0.3%)


def add_months(d: dt.date, n: int) -> dt.date:
    y, mo = d.year, d.month + n
    y, mo = y + (mo - 1) // 12, (mo - 1) % 12 + 1
    last = (dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(y, mo, min(d.day, last))


_HOLIDAYS: dict = {}


def roll_off_day(d: dt.date) -> dt.date:
    """기간의 말일이 토요일·공휴일이면 그 다음 날에 끝난다 (국세기본법 제4조 → 민법 제161조, 국세기본법 집행기준 4-0-3).
    음력·임시공휴일은 규칙의 '확인된_휴일'에 있는 날만 안다 (deadlines.py 와 같은 달력)."""
    import deadlines as D
    while True:
        if d.year not in _HOLIDAYS:
            years = sorted(int(p.stem) for p in RULES_DIR.glob("[0-9]*.json"))
            y = d.year if d.year in years else (years[-1] if d.year > years[-1] else years[0])
            _HOLIDAYS[d.year] = rules(y)["공휴일"]
        if not D.is_off(d, _HOLIDAYS[d.year], _HOLIDAYS.setdefault(("cache", d.year), {})):
            return d
        d += dt.timedelta(days=1)


def period_end(deadline: dt.date, n: int) -> dt.date:
    """'기한이 지난 후 n개월'의 마지막 날 — 기한 다음 날부터 기산해 n개월 뒤 기산일에 해당하는 날의 전날,
    기산일이 그 달 1일이면 n개월째 달의 말일 (국세기본법 제4조, 민법 제157조·제160조). 그 날이 토요일·공휴일이면 다음 날 (민법 제161조)."""
    start = deadline + dt.timedelta(days=1)
    d = add_months(start, n)
    return roll_off_day(d - dt.timedelta(days=1) if d.day == start.day else d)


def months_after(deadline: dt.date, day: dt.date) -> int | None:
    """기한이 지난 후 몇 개월 이내인지 (1, 3, 6, 12, 18, 24 중 첫 해당값). 기한 전이거나 2년 초과면 None."""
    if day <= deadline:
        return 0
    for n in (1, 3, 6, 12, 18, 24):
        if day <= period_end(deadline, n):
            return n
    return None


def months_elapsed(start: dt.date, end: dt.date) -> int:
    """start 부터 end 까지(양끝 포함) 경과한 개월 수. n개월은 n개월 뒤 기산일에 해당하는 날의 전날에 끝나고,
    그 달에 해당하는 날이 없으면 그 달 말일에 끝난다 (민법 제160조②③)."""
    def last_day(k: int) -> dt.date:
        d = add_months(start, k)
        return d - dt.timedelta(days=1) if d.day == start.day else d
    n = 0
    while last_day(n + 1) <= end:
        n += 1
    return n


def _reform_rules(R: dict) -> dict:
    """개편 후 이자율(월 1만분의 67)이 든 규칙. 가산세는 귀속연도가 아니라 기간이 속한 때의 법을 따르므로
    귀속연도 규칙에 없으면 그 뒤 연도 규칙에서 가져온다."""
    if "납부지연_지정납부기한후_월" in R["가산세"]:
        return R
    for y in sorted(int(x.stem) for x in RULES_DIR.glob("*.json")):
        if y > R["귀속연도"] and "납부지연_지정납부기한후_월" in (Q := rules(y))["가산세"]:
            return Q
    raise SystemExit("개편 후 납부지연가산세 이자율(납부지연_지정납부기한후_월)이 든 규칙 파일이 없습니다.")


def calculate(inp: PenaltyInput, R: dict) -> Result:
    P = R["가산세"]
    r = Result(f"{inp.귀속연도}년 귀속 가산세 계산 ({inp.유형}{', 부정행위' if inp.부정행위 else ''})")
    if inp.유형 != "고지미납":   # 고지 세액의 납부지연은 그 해 세율 확정과 무관
        r.mark_provisional(R)
    if (inp.납부고지일 is None) != (inp.지정납부기한 is None):
        raise SystemExit("--notice-date(납부고지일)와 --notice-due(고지서의 납부기한)는 함께 넣습니다 — 하나만 있으면 고지 후 3%·월 단위 가산세를 나눠 계산할 수 없습니다 (국세기본법 제47조의4①3호·④).")
    if inp.납부고지일 and inp.지정납부기한 and inp.지정납부기한 < inp.납부고지일:
        raise SystemExit(f"고지서의 납부기한 {inp.지정납부기한}이 고지일 {inp.납부고지일}보다 앞섭니다.")
    notice_label = inp.유형 == "고지미납" and inp.지정납부기한 == inp.법정신고기한   # --deadline 없이 고지서의 납부기한을 쓴 경우
    if inp.지정납부기한 and roll_off_day(inp.지정납부기한) != inp.지정납부기한:
        due_r = roll_off_day(inp.지정납부기한)
        r.warnings.append(f"--notice-due {inp.지정납부기한}은 토·일요일·공휴일이라 실제 납부기한은 {due_r}입니다(국세기본법 제5조①) — {due_r}로 계산했습니다.")
        inp = dataclasses.replace(inp, 지정납부기한=due_r, **({"법정신고기한": due_r} if notice_label else {}))
    rolled = roll_off_day(inp.법정신고기한)
    if rolled != inp.법정신고기한:
        r.warnings.append(f"--deadline {inp.법정신고기한}은 토·일요일·공휴일이라 실제 기한은 {rolled}입니다(국세기본법 제5조①) — {rolled}로 계산했습니다.")
        inp = dataclasses.replace(inp, 법정신고기한=rolled, 법정납부기한=(roll_off_day(inp.법정납부기한) if inp.법정납부기한 else None))
    if inp.납부일 is None and inp.미납세액:
        r.notes.append(f"납부일(--paid)을 넣지 않아 오늘({dt.date.today()}) 낸다고 보고 납부지연가산세를 계산했습니다.")
    paid_on = inp.납부일 or dt.date.today()
    pay_deadline = inp.법정납부기한 or inp.법정신고기한
    r.add("고지 납부기한" if notice_label else "법정신고기한", None, inp.법정신고기한.isoformat() + (f" / 법정납부기한 {pay_deadline.isoformat()}" if pay_deadline != inp.법정신고기한 else ""), "국세기본법 제5조① (휴일 연장 적용)")

    # 1) 신고 관련 가산세
    on_time = inp.신고일 is not None and inp.신고일 <= inp.법정신고기한
    if on_time and inp.유형 == "무신고":
        r.제목 = r.제목.replace("(무신고", "(기한 내 신고 — 납부지연")
    if inp.유형 == "고지미납":   # 중간예납·예정고지처럼 신고 없이 고지된 세액을 늦게 낸 경우 — 신고 가산세 없음
        on_time = True
    nb = None                                     # 무기장가산세 (소득세법 제81조의5) — 무신고·과소신고가산세와 겹치면 큰 것 하나 (제47조의2⑥, 제47조의3⑥)
    NB, SM = R["무기장가산세율"], R["소규모사업자_직전연도수입"]
    if inp.무기장_산출세액 is not None:
        if inp.신규사업자 or (inp.직전연도수입 is not None and inp.직전연도수입 < SM["값"]):
            who = "신규사업자" if inp.신규사업자 else f"직전연도 수입 {m(inp.직전연도수입)} < {m(SM['값'])}"
            r.notes.append(f"{who}라 소규모사업자로 무기장가산세가 없습니다 ({SM['근거']}). --calculated-tax 는 비교에 쓰지 않았습니다.")
        else:
            nb = won(inp.무기장_산출세액 * NB["값"])
            if inp.직전연도수입 is None:
                r.warnings.append(f"직전연도 수입(--prev-revenue)을 넣지 않아 소규모사업자 여부를 확인하지 않고 무기장가산세와 비교했습니다. "
                                  f"직전연도 수입이 {m(SM['값'])} 미만(소규모사업자)이거나 그 해 신규사업자면 무기장가산세가 없으니 --prev-revenue 로 다시 계산하세요.")
    nb_why = f"산출세액 {m(inp.무기장_산출세액 or 0)} × {pct(NB['값'])}"
    dup_note = ("`income` 결과의 ⑥ 납부세액에는 무기장가산세가 이미 들어 있으니, 낼 돈은 `income`의 ⑤ 결정세액(− 기납부세액) + 이 가산세 합계로 더합니다(무기장가산세를 두 번 더하지 않게). "
                "산출세액 전부가 장부를 쓰지 않은 사업소득에서 나온다고 보고 계산했습니다(다른 소득이 있으면 그 비율만큼 줄어듭니다, 소득세법 제81조의5).")
    if on_time and inp.유형 == "고지미납":
        table, label, art = P["기한후신고_감면"], "기한 후 신고", "제48조②2호"
        pen = 0
        r.add("신고 관련 가산세", 0, "고지된 세액(중간예납·예정고지 등)을 늦게 낸 경우 — 무신고·과소신고가산세 없음, 납부지연가산세만", "국세기본법 제47조의4①")
        if not inp.지정납부기한:
            r.warnings.append("고지 세액이면 --notice-date(고지일)와 --notice-due(고지서 납부기한)를 넣어야 3%·월 단위 가산세가 계산됩니다.")
    elif on_time:
        kind = "무신고가산세" if inp.유형 == "무신고" else "과소신고가산세"
        if inp.유형 == "무신고":
            r.add("무신고가산세", 0, f"신고일 {inp.신고일} ≤ 법정신고기한 {inp.법정신고기한} → 대상 아님", "국세기본법 제47조의2①")
            table, label, art = P["기한후신고_감면"], "기한 후 신고", "제48조②2호"
            r.notes.append("법정신고기한 안에 신고했으므로 무신고가산세는 없습니다 (제47조의2①: '법정신고기한까지 신고를 하지 아니한 경우'). "
                           "세액을 기한까지 내지 않았다면 납부지연가산세만 붙습니다. 신고는 했지만 세액을 적게 신고했다면 --type 과소신고 로 계산하세요.")
        else:
            r.add("과소신고가산세", 0, f"고쳐 신고한 날 {inp.신고일} ≤ 법정신고기한 {inp.법정신고기한} → 대상 아님", "국세기본법 제47조의3①")
            table, label, art = P["수정신고_감면"], "수정신고", "제48조②1호"
            r.notes.append("법정신고기한 안에 고쳐 신고했다면 기한까지의 마지막 신고 내용이 신고한 세액이라 과소신고가산세 대상이 아닌 것으로 봤습니다 "
                           "(제47조의3①: '법정신고기한까지 신고를 한 경우로서 … 적게 신고'). 기한이 지난 뒤에 고친 것이면 --filed 를 그 날짜로 넣으세요.")
        pen = 0
        if nb:
            pen = r.add("무기장가산세", nb, nb_why + " — 기한 안에 신고해도 장부 없이 추계로 신고하면 붙고, 보통 신고서의 가산세란에 함께 적는다", NB["근거"])
            r.notes.append(dup_note)
    else:
        if inp.유형 == "무신고":
            rate = P["무신고_부정"] if inp.부정행위 else P["무신고_일반"]
            base_pen = won(inp.미납세액 * rate)
            why = f"무신고납부세액 {m(inp.미납세액)} × {pct(rate)}"
            if inp.복식부기의무자:
                rr = P["무신고_복식부기의무자_수입금액비율_부정"] if inp.부정행위 else P["무신고_복식부기의무자_수입금액비율_일반"]
                alt = won(inp.수입금액 * rr)
                if alt > base_pen:
                    base_pen, why = alt, f"max(무신고납부세액 × {pct(rate)}, 수입금액 {m(inp.수입금액)} × {rr * 10000:g}/10,000) — 복식부기의무자"
            if inp.영세율과세표준:
                z = won(inp.영세율과세표준 * P["무신고_부가세_영세율과세표준_가산"])
                base_pen += z; why += f" + 영세율과세표준 {m(inp.영세율과세표준)} × {pct(P['무신고_부가세_영세율과세표준_가산'])}"
            kind, basis, table, label, art = "무신고가산세", "국세기본법 제47조의2①②", P["기한후신고_감면"], "기한 후 신고", "제48조②2호"
        else:
            rate = P["과소신고_부정"] if inp.부정행위 else P["과소신고_일반"]
            base_pen = won(inp.미납세액 * rate)
            why = f"과소신고납부세액 {m(inp.미납세액)} × {pct(rate)}"
            if inp.영세율과세표준:
                z = won(inp.영세율과세표준 * P["무신고_부가세_영세율과세표준_가산"])
                base_pen += z; why += f" + 과소신고한 영세율과세표준 {m(inp.영세율과세표준)} × {pct(P['무신고_부가세_영세율과세표준_가산'])} (제47조의3②2호)"
            kind, basis, table, label, art = "과소신고가산세", ("국세기본법 제47조의3②1호" if inp.부정행위 else "국세기본법 제47조의3①"), P["수정신고_감면"], "수정신고", "제48조②1호"
        # 감면(제48조②)을 비교 전에 반영할지(감면 후 무신고·과소신고가산세 vs 무기장가산세) 법령·서식 작성방법이 정하지 않는다.
        # 두 순서로 모두 비교해 결론이 같으면 그대로, 다르면 큰 쪽(보수적)을 적용하고 다른 해석의 금액을 알린다.
        late_rate = 0.0
        if nb is not None and inp.신고일:
            n0 = months_after(inp.법정신고기한, inp.신고일)
            row0 = next((x for x in table if n0 and n0 <= x["경과_개월_이하"]), None)
            late_rate = row0["감면"] if row0 else 0.0
        after_pen = base_pen - won(base_pen * late_rate)
        if nb is not None and after_pen < nb <= base_pen:
            r.warnings.append(f"비교 순서에 따라 결과가 갈립니다: 감면 전 {kind} {m(base_pen)}와 비교하면 {kind}가 적용되어 감면 후 {m(after_pen)}, "
                              f"{label} 감면 후 {kind} {m(after_pen)}와 비교하면 무기장가산세 {m(nb)}가 적용됩니다. "
                              f"국세기본법 제47조의2⑥·제48조②와 종합소득세 신고서의 가산세명세서 작성방법(소득세법 시행규칙 별지 제40호서식, 작성방법 5·14 — 저장된 2024-09-10 시행판)은 순서를 정하지 않고 이를 다룬 예규·심판례도 찾지 못해, "
                              f"큰 쪽({m(nb)})으로 계산했습니다. 조문 문언(제47조의2⑥이 '제1항 또는 제2항에 따른 가산세액'을 비교하고 제48조②가 '해당 가산세액'에서 감면)으로는 감면 전 비교 쪽({m(after_pen)})이 더 가깝게 읽힙니다. "
                              f"차이 {m(nb - after_pen)} — 국세청 서면질의(또는 126 상담)로 확인하세요.")
        if nb is not None and nb > after_pen:
            r.add(f"{kind} (적용 안 함)", None, f"{why} = {m(base_pen)}" + (f" ({label} 감면 후 {m(after_pen)})" if after_pen != base_pen else "") + f" < 무기장가산세 {m(nb)}", "국세기본법 제47조의2⑥" + (", 제47조의3⑥" if kind == "과소신고가산세" else ""))
            pen = r.add("무기장가산세", nb, nb_why + f" — {kind}와 겹치면 큰 것 하나만", f"{NB['근거']}, 국세기본법 제47조의2⑥")
            r.notes.append(f"무기장가산세가 더 커서 그것만 적용했습니다(국세기본법 제47조의2⑥{', 제47조의3⑥' if kind == '과소신고가산세' else ''}, 집행기준 47의2-0-3). "
                           + (f"감면 전·후 어느 {kind}와 비교해도 무기장가산세가 큽니다. " if nb > base_pen else "")
                           + f"{label} 감면({art})은 '{'제47조의2' if kind == '무신고가산세' else '제47조의3'}에 따른 가산세'에 대한 것이라 무기장가산세(소득세법 제81조의5)에는 적용하지 않았습니다. " + dup_note
                           + (" 수정신고라면 --calculated-tax 에는 처음 신고 때 이미 무기장가산세를 낸 산출세액을 뺀, 늘어난 산출세액만 넣습니다." if kind == "과소신고가산세" else ""))
            table = []
        else:
            pen = r.add(kind, base_pen, why, basis)
            if nb is not None:
                r.notes.append(f"무기장가산세({nb_why} = {m(nb)})가 {kind}보다 크지 않아 {kind}만 적용했습니다 (국세기본법 제47조의2⑥)"
                               + (f" — {label} 감면 후 금액과 비교해도 같습니다." if late_rate else "."))
    cut = 0
    if on_time:
        pass
    elif inp.신고일:
        n = months_after(inp.법정신고기한, inp.신고일)
        row = next((x for x in table if n is not None and n <= x["경과_개월_이하"]), None) if n else None
        if n == 0:
            r.notes.append("신고일이 법정신고기한 이내입니다 — 가산세 대상이 아닐 수 있습니다.")
        elif row:
            cut = won(pen * row["감면"])
            r.add(f"{label} 감면", -cut, f"기한 후 {row['경과_개월_이하']}개월 이내 {label} ({inp.신고일}) → {pct(row['감면'])} 감면", f"국세기본법 {art}")
            if inp.유형 == "과소신고":
                r.notes.append("경정할 것을 미리 알고 수정신고한 경우에는 감면하지 않습니다 (제48조②1호).")
        else:
            r.notes.append(f"{label}일이 기한 후 {table[-1]['경과_개월_이하']}개월을 넘어 감면이 없습니다." if table else f"{label} 감면은 적용하지 않았습니다.")
        # 감면 구간이 한 단계 내려간 직후라면 그 전날까지 하는 경우와 비교해 준다 (아직 오지 않은 날만)
        if table and n and pen:
            rate_now = row["감면"] if row else 0
            prev = [x for x in table if x["경과_개월_이하"] < n]
            if prev:
                edge = period_end(inp.법정신고기한, prev[-1]["경과_개월_이하"])
                gap = (inp.신고일 - edge).days
                if 0 < gap <= 14 and edge >= dt.date.today():
                    more = won(pen * (prev[-1]["감면"] - rate_now))
                    late_save = won(inp.미납세액 * gap * P["납부지연_1일"]) if not inp.분납 and inp.납부일 == inp.신고일 else 0
                    r.warnings.append(f"{edge}까지 {label}하면 감면이 {pct(rate_now)} → {pct(prev[-1]['감면'])}로 올라 {m(more)} 줄어듭니다"
                                      + (f" (같은 날 납부하면 납부지연가산세도 약 {m(late_save)} 줄어 합계 약 {m(more + late_save)})" if late_save else "")
                                      + f". 가능하면 {edge}까지 하세요 (국세기본법 {art}).")
        # 지금 구간의 마지막 날이 곧이면(3일 이내) 알려 준다
        if table and n and row:
            end = period_end(inp.법정신고기한, row["경과_개월_이하"])
            nxt = next((x for x in table if x["경과_개월_이하"] > row["경과_개월_이하"]), None)
            left = (end - inp.신고일).days
            if 0 <= left <= 3:
                r.warnings.append(f"지금 감면 구간({pct(row['감면'])})은 {end}까지입니다 — 그 다음 날부터는 {pct(nxt['감면']) if nxt else '감면 없음'}입니다. {label}일이 늦어지지 않게 하세요 (국세기본법 {art}).")
    else:
        r.notes.append(f"{label}일이 없어 감면을 적용하지 않았습니다 (--filed).")

    if table and not on_time:
        r.notes.append(f"{label} 감면 구간 (법정신고기한 {inp.법정신고기한} 기준): "
                       + ", ".join(f"{period_end(inp.법정신고기한, x['경과_개월_이하'])}까지 {pct(x['감면'])}" for x in table)
                       + f" — 그 뒤에는 감면이 없습니다 (국세기본법 {art}).")
    if inp.유형 == "무신고" and inp.무기장_산출세액 is None and not on_time:
        r.notes.append("종합소득세라면: 장부를 쓰지 않고 경비율(추계)로 신고하는 사업자(소규모사업자 제외)는 무기장가산세(산출세액 × 20%)와 무신고가산세 중 큰 것 하나만 냅니다. "
                       "`income` 계산의 ④ 산출세액을 --calculated-tax 로 넣으면 비교합니다.")

    summ = 0
    if inp.매출합계표_공급가액 and not inp.합계표_예정분 and (inp.합계표_제출일 or inp.신고일) and (inp.합계표_제출일 or inp.신고일) <= inp.법정신고기한:
        r.warnings.append(f"--sales-summary 를 넣었지만 합계표 제출일({inp.합계표_제출일 or inp.신고일})이 법정신고기한 이내라 매출처별 합계표 미제출 가산세는 없습니다(부가가치세법 제60조⑥1호: '제출하지 아니한 경우'). "
                          "기한까지 내지 않았다면 --summary-filed 에 실제로 낸 날을 넣으세요.")
    elif inp.매출합계표_공급가액:
        filed = inp.합계표_제출일 or inp.신고일
        if inp.합계표_예정분:
            rate, why_s = P["부가_매출처별합계표_예정분_확정제출"], "예정신고 때 내지 못해 확정신고 때 제출"
        else:
            rate, why_s = P["부가_매출처별합계표_미제출"], "기한까지 미제출"
        summ = r.add("매출처별 세금계산서합계표 가산세", won(inp.매출합계표_공급가액 * rate),
                     f"공급가액 {m(inp.매출합계표_공급가액)} × {rate * 100:g}% ({why_s})", "부가가치세법 제60조⑥" + ("3호" if inp.합계표_예정분 else "1호"))
        if not inp.합계표_예정분 and filed and filed > inp.법정신고기한 and filed <= period_end(inp.법정신고기한, 1):
            c2 = won(summ * P["제출의무_1개월내_이행_감면"])
            r.add("합계표 1개월 이내 제출 감면", -c2, f"기한 후 1개월 이내({filed}) 제출 → {pct(P['제출의무_1개월내_이행_감면'])} 감면", "국세기본법 제48조②3호나")
            summ -= c2
        elif not inp.합계표_예정분 and not filed:
            r.notes.append("합계표를 낸 날(--summary-filed 또는 --filed)이 없어 1개월 이내 제출 감면(국세기본법 제48조②3호나)을 적용하지 않았습니다.")
        r.notes.append("매출처별 합계표 가산세: 전자세금계산서를 발급하고 발급일 다음 날까지 국세청에 전송한 분은 합계표 제출 의무가 없어(부가가치세법 제54조②) 공급가액에서 뺍니다. "
                       "전송이 늦었거나 하지 않은 분은 전송 가산세(제60조②3호·4호)가 따로 있고, 그 분에는 합계표 가산세를 겹쳐 매기지 않습니다(제60조⑨2호).")
    elif inp.유형 != "고지미납":
        r.notes.append("부가가치세라면: 매출처별 세금계산서합계표를 기한까지 내지 않은 공급가액이 있으면 --sales-summary <공급가액> 로 0.5% 가산세(부가가치세법 제60조⑥1호)를 더합니다. "
                       "전자세금계산서를 발급하고 기한 안에 국세청에 전송했다면 합계표를 따로 내지 않아도 되어 가산세가 없습니다(제54조②).")
    if inp.유형 == "무신고" and not on_time:
        r.notes.append("부가가치세 매입처별 세금계산서합계표는 기한 후 신고서와 함께 내면 매입세액을 공제받고 합계표 가산세도 없습니다 (부가가치세법 제60조⑦2호 단서, 시행령 제108조⑥·제74조3호).")
    if inp.유형 == "무신고" and not inp.복식부기의무자 and inp.수입금액 == 0:
        r.notes.append("복식부기의무자의 종합소득세 무신고라면 --double-entry --revenue <수입금액> 을 넣어 수입금액 × 7/10,000 과 비교합니다 (국세기본법 제47조의2①). "
                       "복식부기의무자가 재무제표 없이 추계(경비율)로 신고하면 신고하지 않은 것으로 봅니다 (소득세법 제70조④).")

    # 2) 납부지연가산세 — 나눠 낸 금액마다 그 금액의 기간으로 계산한다 (조문의 "납부하지 아니한 세액 × 기간")
    notice, due = inp.납부고지일, inp.지정납부기한
    chunks = sorted((d, amt) for d, amt in inp.분납)
    rest = inp.미납세액 - sum(amt for _, amt in chunks)
    if rest < 0:
        raise SystemExit(f"나눠 낸 금액 합계 {m(inp.미납세액 - rest)} 가 미납세액 {m(inp.미납세액)} 보다 큽니다.")
    if rest:
        chunks.append((paid_on, rest))
    if len(chunks) > 1:
        r.notes.append("나눠 낸 금액마다 그 금액의 납부일까지로 납부지연가산세를 계산해 더했습니다: "
                       + ", ".join(f"{d} {m(amt)}" for d, amt in chunks) + (f" (나머지 {m(rest)}은 {paid_on} 납부로 봄)" if rest and inp.분납 else "") + ".")
    notice_amt = inp.고지세액 if inp.고지세액 is not None else None
    parts: dict[str, list] = {}          # 단계명 → [(금액, 산식), ...]

    def put(name: str, amt: int, why: str, basis: str) -> None:
        parts.setdefault(name, [0, [], basis])
        parts[name][0] += amt
        parts[name][1].append(why)

    P2 = P
    days_total = 0
    for d, amt in chunks:
        old = d < REFORM or (due is not None and due < REFORM)   # 부칙 제3조: 2026.6.30. 이전 지정납부기한 경과분은 종전
        if old:
            # 종전 제47조의4①1호: 법정납부기한 다음 날 ~ 납부일 (납부고지일 ~ 지정납부기한 제외), 1일 22/100,000
            pre_end = notice - dt.timedelta(days=1) if notice and d >= notice else d
            days = max((pre_end - pay_deadline).days, 0)
            days_total = max(days_total, days)
            if not (notice and notice <= pay_deadline):   # 기한 전에 고지된 세액은 고지 전 일 단위 부분이 없다
              put("납부지연가산세", won(amt * days * P["납부지연_1일"]),
                f"{m(amt)} × {days}일 × {P['납부지연_1일'] * 100000:g}/100,000 ({pay_deadline} 다음 날 ~ {pre_end}{', 종전 규정: 납부일 포함' if not notice or d < notice else ', 종전 규정: 고지일 전날까지'})",
                "국세기본법 제47조의4①1호(2026.6.30. 이전 시행분), 시행령 제27조의4①")
            if notice and due and d > due:
                put("납부지연가산세 (지정납부기한 경과 3%)", won(amt * P["납부지연_고지후_미납"]),
                    f"지정납부기한 {due}까지 미납한 {m(amt)} × {pct(P['납부지연_고지후_미납'])}", "국세기본법 제47조의4①3호")
                cap_end = add_months(due, 60)                  # ⑦ 지정납부기한 다음 날부터 5년
                end = min(d, cap_end)
                days2 = (end - due).days
                if d > cap_end:
                    r.notes.append("지정납부기한 다음 날부터 납부일까지가 5년을 넘어 5년으로 계산합니다 (종전 제47조의4⑦).")
                put("납부지연가산세 (지정납부기한 후, 종전 일 단위)", won(amt * days2 * P["납부지연_1일"]),
                    f"{m(amt)} × {days2}일 × {P['납부지연_1일'] * 100000:g}/100,000 ({due} 다음 날 ~ {end}, 납부일 포함)",
                    "국세기본법 제47조의4①1호·⑦·⑧(2026.6.30. 이전 시행분), 부칙(법률 제21212호) 제3조")
        else:
            P2 = _reform_rules(R)["가산세"]
            end = min(d, notice) if notice else d
            days = max((end - pay_deadline).days - 1, 0)
            days_total = max(days_total, days)
            if not (notice and notice <= pay_deadline):   # 예정고지·중간예납처럼 기한 전에 고지된 세액은 고지 전 일 단위 부분이 없다
              put("납부지연가산세 (일 단위)", won(amt * days * P2["납부지연_1일"]),
                f"{m(amt)} × {days}일 × {P2['납부지연_1일'] * 100000:g}/100,000 ({pay_deadline} 다음 날 ~ {'납부고지일' if notice and notice <= d else '납부일'} {end} 전날)",
                "국세기본법 제47조의4①1호(2026.7.1. 시행 개정 문언 — 부칙(법률 제21212호) 제3조: 2026.6.30. 이전에 지정납부기한이 지난 경우만 종전 규정), 시행령 제27조의4①")
            if notice and due and d > due:
                put("납부지연가산세 (지정납부기한 경과 3%)", won(amt * P2["납부지연_고지후_미납"]),
                    f"지정납부기한 {due}까지 미납한 {m(amt)} × {pct(P2['납부지연_고지후_미납'])}", "국세기본법 제47조의4①3호")
                start = due + dt.timedelta(days=1)
                n = months_elapsed(start, d - dt.timedelta(days=1))
                if n > 60:
                    r.notes.append("지정납부기한 다음 날부터 납부일까지가 5년을 넘어 5년(60개월)으로 계산합니다 (제47조의4⑦).")
                    n = 60
                put("납부지연가산세 (월 단위)", won(amt * n * P2["납부지연_지정납부기한후_월"]),
                    f"{m(amt)} × {n}개월 × {P2['납부지연_지정납부기한후_월'] * 10000:g}/10,000 ({start} ~ {d} 전날 경과 개월)",
                    "국세기본법 제47조의4①1호의2·⑦, 시행령 제27조의4②")
        if not old and paid_on >= REFORM and not notice and d > pay_deadline and len(chunks) == 1:
            r.notes.append("2026.7.1.부터 1호 기간은 납부일의 전날까지입니다 (종전: 납부일까지) — 법 제47조의4①1호 개정 문언, 국세청 안내 '납부(고지)일 전날까지'.")

    # ⑧ 체납된 국세의 고지서별·세목별 세액 150만원 미만: 지정납부기한 후 부분(종전 1호 / 개정 1호의2·4호) 제외
    after = [k for k in parts if k in ("납부지연가산세 (월 단위)", "납부지연가산세 (지정납부기한 후, 종전 일 단위)")]
    if after:
        if notice_amt is None:
            before = sum(v[0] for k, v in parts.items() if k in ("납부지연가산세", "납부지연가산세 (일 단위)"))
            notice_amt = inp.미납세액 + pen - cut + before
        if notice_amt < 1_500_000:
            r.notes.append(f"납부고지서별·세목별 세액 {m(notice_amt)} < 150만원 → 지정납부기한 후 가산세·독촉비용은 적용하지 않습니다 (제47조의4⑧)"
                           + ("" if inp.고지세액 is not None else " — 고지세액을 미납세액+가산세로 추정, 고지서 금액이 다르면 --notice-amount") + ".")
            for k in after:
                del parts[k]
        elif any(d > due and not (d < REFORM or due < REFORM) for d, _ in chunks):
            if inp.독촉비용:
                put("독촉비용", inp.독촉비용, "독촉장 등기우편 요금 (입력값)", "국세기본법 제47조의4①4호, 시행령 제27조의4③")
            else:
                r.notes.append("독촉장을 등기우편으로 받았으면 그 요금이 더해집니다 (제47조의4①4호, 시행령 제27조의4③: 우편법 시행령 제12조 고시 요금; 전자송달은 없음) "
                               "— 독촉장의 금액을 --dunning-fee 로 넣으세요.")
    elif inp.독촉비용:
        r.notes.append("지정납부기한 후 미납분이 없어 독촉비용을 넣지 않았습니다.")
    if notice and due and not any(d > due for d, _ in chunks):
        r.notes.append(f"지정납부기한 {due}까지 납부해 3%·지정납부기한 후 가산세는 없습니다.")

    late = 0
    for name, (amt, whys, basis) in parts.items():
        r.add(name, amt, " + ".join(whys) if len(whys) <= 3 else f"{len(whys)}건 합계 — " + "; ".join(whys), basis)
        late += amt
    days = days_total
    total = pen - cut + late + summ
    r.add("가산세 합계", total, "신고 가산세 − 감면 + 납부지연" + (" + 합계표 가산세" if summ else ""), "", key="가산세합계")
    r.values.update({"신고가산세": pen, "감면": cut, "납부지연": late, "합계표": summ, "경과일수": max(days, 0)})
    if inp.유형 == "무신고" and inp.무기장_산출세액 is None and not on_time:
        r.warnings.append("종합소득세라면 무기장가산세(소득세법 제81조의5)와 무신고가산세가 겹칠 때 큰 것 하나만 적용합니다 (제47조의2⑥) — --calculated-tax 로 비교하세요.")
    r.warnings.append("정당한 사유·기한연장 사유가 있으면 가산세를 부과하지 않을 수 있습니다 (국세기본법 제48조①). 세무사 확인을 권장합니다.")
    if not on_time and (inp.신고일 or late):
        r.notes.append("종합소득세라면 개인지방소득세(소득세의 10%)도 지방자치단체에 따로 신고·납부하며, 지방세기본법에 따른 가산세가 따로 붙습니다 — 이 계산에는 들어 있지 않습니다(위택스·시군구청 확인 필요).")
    return r


def statement(year: int, kind: str, amount: int, deadline: dt.date, filed: dt.date | None, R: dict) -> Result:
    """지급명세서·간이지급명세서 제출 불성실 가산세 (소득세법 제81조의11①1호). kind = 지급명세서 | 간이지급명세서 | 일용근로"""
    P = R["가산세"]
    r = Result(f"{kind} 미제출 가산세 (지급연도 {year}, 제출기한 {deadline})")
    r.mark_provisional(R)
    when = filed or dt.date.today()
    if not filed and when <= deadline:
        r.add("가산세", 0, f"오늘({when})은 제출기한 {deadline} 전 — 기한까지 내면 가산세 없음", P["지급명세서_근거"], key="가산세")
        r.notes.append("제출일(--filed)을 넣지 않았고 아직 기한 전입니다. 늦게 낼 경우의 금액은 --filed 에 낼 날을 넣어 계산하세요.")
        return r
    if filed and filed <= deadline:
        r.add("가산세", 0, f"{filed} 제출 ≤ 기한 {deadline}", P["지급명세서_근거"], key="가산세")
        return r
    if kind == "지급명세서":
        grace, full, lite, label = 3, P["지급명세서_미제출"], P["지급명세서_3개월내"], "3개월"
    else:
        grace, full, lite, label = 1, P["간이지급명세서_미제출"], P["간이지급명세서_1개월내"], "1개월"
    end = period_end(deadline, grace)
    rate = lite if when <= end else full
    amt = won(amount * rate)
    r.add("제출하지 않은 분의 지급금액", amount, "", "")
    r.add("가산세", amt, f"{m(amount)} × {rate * 100:g}%" + (f" (기한 후 {label} 이내 {when} 제출)" if rate == lite else f" (기한 후 {label}({end})가 지나 {'아직 미제출 — 오늘' if not filed else str(when) + ' 제출'} 기준)"),
          "소득세법 제81조의11①1호" + ("가목" if kind == "지급명세서" else "가목 단서" if kind == "일용근로" else "나목"), key="가산세")
    if not filed:
        r.notes.append("제출일(--filed)을 넣지 않아 오늘 제출하는 것으로 계산했습니다.")
    if rate == full and when > end:
        r.notes.append(f"기한 후 {label} 안({end}까지)에 냈다면 {lite * 100:g}%였습니다. 이미 지났으므로 언제 내도 {full * 100:g}%입니다 — 그래도 내야 합니다.")
    else:
        r.notes.append(f"{end}까지 내면 {lite * 100:g}%, 그 뒤에는 {full * 100:g}%입니다.")
    if kind == "지급명세서":
        r.notes.append("3.3% 사업소득·인적용역 기타소득은 간이지급명세서도 따로 내야 하지만, 지급명세서 가산세가 붙는 부분에는 간이지급명세서 가산세를 또 붙이지 않습니다 (소득세법 제81조의11⑤). "
                       "근로소득 간이지급명세서는 ⑤가 적용되지 않으니 따로 확인하세요.")
    r.notes.append("이 가산세는 종합소득 산출세액이 없어도 붙고(제81조의11⑥), 종합소득 결정세액에 더해 냅니다. 의무위반 종류별 연 5천만원 한도(국세기본법 제49조①, 중소기업 외 1억원)가 있습니다. "
                   "국세기본법 제48조②3호의 1개월 이내 이행 감면과 겹쳐 적용되는지는 확인 필요입니다. 지방소득세 가산세는 따로입니다.")
    r.warnings.append("정당한 사유가 있으면 부과하지 않을 수 있습니다 (국세기본법 제48조①). 세무서 안내 금액과 대조하고 세무사 확인을 권장합니다.")
    return r


def interim(year: int, base_tax: int, half_income: int, deductions: int, credits: int, prepaid_half: int, R: dict, loss: int = 0) -> Result:
    """종합소득세 중간예납 추계액 (소득세법 제65조③⑧). base_tax = 중간예납기준액(고지서 기준액), half_income = 1.1.~6.30. 종합소득금액."""
    from .common import progressive
    r = Result(f"{year}년 귀속 종합소득세 중간예납 추계액 (소득세법 제65조③⑧)")
    r.mark_provisional(R)
    r.add("중간예납기준액", base_tax, "직전 과세기간 종합소득세 납부 기준 (고지서의 기준액)", "소득세법 제65조⑦")
    r.add("고지 세액", won(base_tax / 2), "기준액 × 1/2", "소득세법 제65조①", key="고지세액")
    S = R.get("중간예납_소액부징수")
    if S and won(base_tax / 2) < S["값"]:
        r.warnings.append(f"중간예납세액 {m(won(base_tax / 2))}이 {m(S['값'])} 미만이라 징수하지 않습니다 ({S['근거']}) — 고지서가 나오지 않고 낼 세액도 없습니다. "
                          "그 세액은 다음 해 5월 확정신고 때 한꺼번에 정산됩니다.")
        r.values["징수세액"] = 0
    if not deductions:
        r.warnings.append("종합소득공제(--deductions)를 넣지 않아 0으로 계산했습니다 — 본인 기본공제 150만원 등 연간 소득공제를 넣으세요(제65조⑧1호). 빼면 추계액이 크게 나옵니다.")
    due = roll_off_day(dt.date(year, 11, 30))
    if dt.date.today() > due:
        r.warnings.append(f"{year}년 중간예납 납부·추계액 신고 기한({due})이 지났습니다 (소득세법 제65조①③). 아직 안 냈으면 고지서의 납부기한 경과에 따른 납부지연가산세가 붙습니다 — `calc.py penalty --type 고지미납`.")
    tb = max(half_income * 2 - loss - deductions, 0)
    r.add("① 과세표준", tb, f"(중간예납기간 종합소득금액 {m(half_income)} × 2) − 이월결손금 {m(loss)} − 종합소득공제 {m(deductions)}" + (" → 0 미만이라 0" if half_income * 2 - loss - deductions < 0 else ""), "소득세법 제65조⑧1호")
    calc, br = progressive(tb, R["종합소득세율"]["구간"])
    r.add("② 산출세액", calc, f"{m(br['누적세액'])} + ({m(tb)} − {m(br['초과'])}) × {pct(br['세율'])}" if tb else "과세표준 0", "소득세법 제65조⑧2호, 제55조①")
    est = max(won(calc / 2) - credits - prepaid_half, 0)
    r.add("③ 중간예납추계액", est, f"산출세액 {m(calc)} ÷ 2 − 중간예납기간 감면·세액공제 {m(credits)} − 원천징수세액 등 {m(prepaid_half)}" + (" → 0 미만이라 0" if won(calc / 2) - credits - prepaid_half < 0 else ""), "소득세법 제65조⑧3호", key="추계액")
    th = won(base_tax * 0.3)
    ok = est < th
    r.add("추계액 신고 가능 여부", None, f"추계액 {m(est)} {'<' if ok else '≥'} 기준액의 30% {m(th)} → {'신고 가능' if ok else '신고 대상 아님 (고지대로 납부)'}", "소득세법 제65조③")
    r.values["추계신고_가능"] = ok
    if ok:
        r.notes.append(f"11월 1일~30일에 '중간예납추계액신고서'로 신고하고 그 세액({m(est)})을 11월 30일까지 내면 고지된 {m(won(base_tax / 2))}은 없었던 것으로 봅니다 (제65조③④⑥, 시행령 제125조).")
    else:
        r.notes.append("추계액이 기준액의 30% 이상이라 추계액 신고 대상이 아닙니다 — 고지서대로 냅니다. 복식부기의무자 등 신고 의무가 있는 경우는 제65조⑤ 확인.")
    r.notes.append("종합소득공제(--deductions)는 연간 금액 그대로 넣습니다(제65조⑧1호 문언). 세액공제를 중간예납기간분만 넣을지(표준세액공제 등)는 문언상 분명하지 않아 입력한 대로 뺐습니다 — 홈택스 신고 화면 계산과 대조하세요. "
                   "추계액 신고는 상반기 장부·증빙이 있어야 하고, 내용이 틀리면 세무서가 경정합니다(제65조⑨).")
    r.notes.append("고지 세액을 지정납부기한까지 내지 않으면 납부지연가산세(3%, 고지세액 150만원 미만이면 월 0.67% 분은 없음 — 국세기본법 제47조의4⑧)가 붙습니다 — `penalty --type 고지미납 --notice-date … --notice-due … --paid …`. "
                   "납부할 세액이 1천만원을 넘으면 분납할 수 있습니다(소득세법 제77조).")
    return r


def cash_receipt(year: int, amount: int, self_reported: bool, R: dict) -> Result:
    """현금영수증 의무발행업종의 미발급 가산세 (소득세법 제81조의9②3호): 미발급금액의 20%, 10일 이내 자진 신고·발급이면 10%."""
    r = Result(f"현금영수증 미발급 가산세 ({year}년)")
    r.mark_provisional(R)
    rate = 0.10 if self_reported else 0.20
    r.add("미발급금액", amount, "건당 10만원 이상 현금 거래 중 발급하지 않은 금액 (부가세 포함)", "소득세법 제162조의3④")
    r.add("가산세", won(amount * rate), f"{m(amount)} × {rate * 100:g}%" + (" (착오·누락으로 받은 날부터 10일 이내 자진 신고·발급)" if self_reported else ""), "소득세법 제81조의9②3호", key="가산세")
    r.notes.append("대상: 의무발행업종(소득세법 시행령 별표 3의3 — 학원, 병의원, 음식점 일부 등)이 건당 10만원 이상(부가세 포함)을 현금으로 받고 상대가 요청하지 않아도 발급하지 않은 경우(제162조의3④). "
                   "10만원 미만 거래, 사업자에게 계산서·세금계산서를 발급한 분, 국민건강보험 급여 대상 등(시행령 제147조의4②)은 빠집니다. 의무발행업종 목록은 소득세법 시행령 별표 3의3(학원·병의원·실내건축 및 건축마무리 공사업·부동산중개·전문직 등 — 원문으로 확인). 계좌이체(통장 입금)로 받은 대금도 현금으로 보아 입금을 확인하고 발급한다는 회신이 있으나(서면인터넷방문상담1팀-1080, 2005 — 의무발행 제도 전, 요청 시), 의무발행업종의 계좌이체에 대해 직접 다룬 최신 해석은 저장소에서 찾지 못했습니다(확인 필요). 이미 받은 현금에 대해 기한이 지나 소급 발급할 수 없다는 회신도 있습니다(서면인터넷방문상담1팀-1059, 2007). 거래금액은 약정한 총금액 또는 받은 금액 기준(전자세원과-271, 2010 학원).")
    r.notes.append("이 가산세는 종합소득 산출세액이 없어도 붙습니다(제81조의9③). 소비자가 신고하면 세무서가 통보합니다. 의무발행업종의 미발급은 부가세 쪽 다른 불이익(신용카드 발행세액공제 등)과 별개입니다.")
    r.warnings.append("건별 금액·발급 여부로 대상 금액을 먼저 확정해야 합니다. 정당한 사유가 있으면 부과하지 않을 수 있습니다(국세기본법 제48조①) — 세무사 확인을 권장합니다.")
    return r


def cash_receipt_enroll(year: int, revenue: int, days: int, R: dict) -> Result:
    """현금영수증가맹점 미가입·지연가입 가산세 (소득세법 제81조의9②1호): 가입대상 업종 수입금액 × 미가입일수/365(윤년 366) × 1%."""
    import calendar
    r = Result(f"현금영수증가맹점 미가입 가산세 ({year}년 귀속)")
    r.mark_provisional(R)
    rate = R["가산세"]["현금영수증_미가입"]
    c = 366 if calendar.isleap(year) else 365
    if not 0 <= days <= c:
        raise SystemExit(f"--days 는 그 과세기간 안의 미가입 일수(0~{c})입니다 — 여러 해에 걸치면 해마다 따로 계산합니다.")
    r.add("A: 가입대상 업종 수입금액", revenue, "입력값 — 계산서·세금계산서 발급분 등은 제외 (시행령으로 정하는 금액)", "소득세법 제81조의9②1호")
    r.add("B: 미가입 일수", days, "가입기한 다음 날 ~ 가입일 전날 (이 과세기간 안)", "")
    r.add("가산세", round(revenue * days / c * rate), f"{m(revenue)} × {days}/{c} × {rate * 100:g}%", "소득세법 제81조의9②1호", key="가산세")
    r.notes.append("가입기한: 소비자상대업종(시행령 별표 3의2)은 요건 충족 과세기간 끝난 뒤 3개월 안, 의무발행업종(별표 3의3)은 사업개시일 등부터 60일 안(시행령 제210조의3①⑪ — 원문 확인). "
                   "미가입이면 그 과세기간 조특법 제6조·제7조 감면도 배제됩니다(조특법 제128조④2호, 정당한 사유 제외) — `income --relief-bar cash-receipt`. 산출세액이 없어도 붙습니다(제81조의9③).")
    r.warnings.append("미가입이 여러 과세기간에 걸쳐 있으면 과세기간마다 따로 붙고, 이미 받은 과거 연도 감면도 배제(경정) 대상이 될 수 있습니다 — 세무사 확인을 권장합니다.")
    return r


def business_account(year: int, revenue: int, deadline: dt.date, registered: dt.date | None, trade_total: int, unused: int, R: dict) -> Result:
    """사업용계좌 신고·사용 불성실 가산세 (소득세법 제81조의8①). deadline = 신고기한 (복식부기의무자가 된 과세기간 개시일부터 6개월)."""
    P = R["가산세"]
    r = Result(f"사업용계좌 가산세 ({year}년 귀속, 신고기한 {deadline})")
    r.mark_provisional(R)
    total = 0
    if unused:
        u = r.add("미사용 가산세", won(unused * P["사업용계좌_미사용"]), f"사업용계좌를 쓰지 않은 금액 {m(unused)} × 2/1,000", "소득세법 제81조의8①1호")
        total += u
    end = registered or dt.date(year + 1, 1, 1)      # 신고일 전날까지 — 미신고면 12.31.까지 포함 (제81조의8①2호)
    year_end = dt.date(year, 12, 31)
    days = max((min(end, year_end + dt.timedelta(days=1)) - deadline).days - 1, 0)
    ydays = 366 if calendar.isleap(year) else 365
    a = won(revenue * days / ydays * P["사업용계좌_미신고"])
    b = won(trade_total * P["사업용계좌_미신고"])
    if registered is None or registered > deadline:
        n = r.add("미신고 가산세", max(a, b), f"max(수입금액 {m(revenue)} × 미신고 {days}일/{ydays} × 2/1,000 = {m(a)}, 사용 대상 거래금액 {m(trade_total)} × 2/1,000 = {m(b)})",
                  "소득세법 제81조의8①2호")
        total += n
        r.notes.append(f"미신고기간은 신고기한 다음 날부터 신고일 전날까지이고, 이 과세기간({year}년) 안의 일수만 셉니다 — {'신고일 ' + str(registered) if registered else '아직 미신고: 과세기간 끝까지'} 기준. "
                       "다음 과세기간까지 미신고면 그 과세기간도 따로 계산합니다. 신고하는 날 가산세가 멈추니 바로 홈택스에서 신고하세요.")
        if not trade_total:
            r.notes.append("사용 대상 거래금액(--trade-total: 사업 관련 대금 결제·인건비·임차료 등 제160조의5① 거래의 합계)을 넣지 않아 나목은 0으로 비교했습니다 — 그 금액이 수입금액 비율 금액보다 크면 그쪽이 가산세입니다.")
    else:
        r.add("미신고 가산세", 0, f"신고일 {registered} ≤ 기한 {deadline}", "소득세법 제160조의5③")
    r.add("가산세 합계", total, "", "", key="가산세")
    r.notes.append("사업용계좌는 복식부기의무자가 사업 관련 대금(카드·계좌 거래), 인건비, 임차료를 주고받을 때 써야 합니다(제160조의5①). 신고기한은 복식부기의무자가 된 과세기간 개시일부터 6개월 이내(③). "
                   "미신고·미사용이면 그 과세기간 창업·중소기업 감면도 배제됩니다(조세특례제한법 제128조④1호, 정당한 사유 제외 — `income --relief-bar account`). 산출세액이 없어도 가산세는 붙습니다(제81조의8②).")
    return r


INVOICE_KINDS = {
    "미등록": ("부가_미등록", "사업 개시일부터 등록 신청 전날까지의 공급가액 (등록 기한을 넘긴 경우)", "제60조①1호"),
    "지연발급": ("세금계산서_지연발급", "발급시기가 지난 뒤 그 과세기간 확정신고기한까지 발급", "제60조②1호"),
    "미발급": ("세금계산서_미발급", "확정신고기한까지도 발급하지 않음", "제60조②2호"),
    "종이발급": ("세금계산서_종이발급_전자의무", "전자세금계산서 의무자가 발급시기에 종이(전자 외) 세금계산서를 발급", "제60조②2호가목"),
    "지연전송": ("전자세금계산서_지연전송", "발급일 다음 날 전송기한이 지난 뒤 확정신고기한까지 전송", "제60조②3호"),
    "미전송": ("전자세금계산서_미전송", "확정신고기한까지도 전송하지 않음", "제60조②4호"),
}


def invoice(year: int, kind: str, amount: int, R: dict) -> Result:
    """세금계산서 발급·전송 불성실 가산세 (부가가치세법 제60조②)."""
    P = R["가산세"]
    key, what, art = INVOICE_KINDS[kind]
    r = Result(f"{'사업자 미등록' if kind == '미등록' else '세금계산서'} 가산세 — {kind} ({year}년)")
    r.mark_provisional(R)
    amt = won(amount * P[key])
    r.add("가산세", amt, f"공급가액 {m(amount)} × {P[key] * 100:g}% — {what}", f"부가가치세법 {art}", key="가산세")
    r.notes.append("세금계산서 가산세는 그 과세기간 부가세 확정신고 때 납부세액에 더합니다. 발급(1·2호) 가산세가 붙는 부분에는 전송(3·4호)·기재(5호) 가산세를 또 붙이지 않고(제60조② 후단), "
                   "매출처별 세금계산서합계표 가산세와도 겹치지 않습니다(제60조⑨). 공급받는 쪽도 매입세액 공제가 문제될 수 있습니다.")
    if kind == "미등록":
        r.notes.append("부가세 과세사업자의 가산세입니다. 면세사업자의 미등록에는 이 가산세가 없고(서면-2015-소득-22431), 납부의무가 면제되는 간이과세자는 공급대가의 0.5%와 5만원 중 큰 금액입니다(제69조②) — 이 계산은 일반 1%입니다. "
                       "면세사업자가 과세사업을 추가하면 새 등록이 아니라 등록 정정(시행령 제14조①, 지체 없이 — 집행기준 8-14-1⑤)이라 이 가산세가 붙는지는 직접 다룬 해석을 찾지 못했습니다(확인 필요).")
    if kind in ("종이발급", "지연전송", "미전송"):
        r.notes.append("전자세금계산서 의무: 직전 연도 사업장별 공급가액(과세+면세) 8천만원 이상인 개인사업자는 다음 해 7월 1일부터(부가가치세법 제32조②, 시행령 제68조①②). "
                       "세무서가 시작 1개월 전까지 통지하지 않았으면 통지받은 달의 다다음 달 1일부터(같은 조 ③④). 한 번 대상이 되면 공급가액이 줄어도 계속 의무. "
                       "발급하면 발급일 다음 날까지 국세청에 전송합니다(제32조③, 시행령 제68조⑦) — 기한 안에 전송하면 합계표 제출이 면제됩니다(제54조②).")
    r.warnings.append("정당한 사유가 있으면 가산세를 부과하지 않을 수 있습니다(국세기본법 제48조①). 금액이 크면 세무사 확인을 권장합니다.")
    return r


def entertainment(year: int, revenue: int, spent: int, months: int, sme: bool, related_revenue: int, no_proof: int, R: dict) -> Result:
    """기업업무추진비(접대비) 필요경비 한도 (소득세법 제35조②③)."""
    E = R["기업업무추진비_한도"]
    r = Result(f"{year}년 귀속 기업업무추진비 한도 ({'중소기업' if sme else '일반'}, {months}개월)")
    r.mark_provisional(R)
    base_amt = E["기본_중소기업"] if sme else E["기본_일반"]
    basic = won(base_amt * months / 12)
    r.add("① 기본한도", basic, f"{m(base_amt)} × {months}/12", "소득세법 제35조③1호")
    def tier(x):
        prev = 0
        for row in E["구간"]:
            if row["이하"] is None or x <= row["이하"]:
                return won(row["누적"] + (x - prev) * row["율"])
            prev = row["이하"]
    general = revenue - related_revenue
    lim2 = tier(revenue) - won((tier(revenue) - tier(general)) * (1 - E["특수관계_비율"])) if related_revenue else tier(revenue)
    r.add("② 수입금액별 한도", lim2, f"수입금액 {m(revenue)}에 적용률 (" + ("100억 이하 30/10,000" if revenue <= 10_000_000_000 else "100억까지 30/10,000, 초과분은 구간별 적용률 — 시행령 표") + ")" + (f", 특수관계인 수입 {m(related_revenue)}분은 10%" if related_revenue else ""), "소득세법 제35조③2호")
    total = basic + lim2
    r.add("한도 합계", total, "① + ②", "", key="한도")
    if no_proof > spent:
        raise SystemExit(f"--no-proof {no_proof:,}는 지출 합계 --spent {spent:,} 안의 금액입니다.")
    if no_proof:
        r.add("적격증빙 없는 지출 (먼저 불산입)", no_proof, "1회 3만원(경조금 20만원) 초과인데 카드·현금영수증·세금계산서 등이 없는 금액", "소득세법 제35조②")
    usable = max(spent - no_proof, 0)
    over = max(usable - total, 0)
    r.add("한도 대상 지출", usable, f"지출 {m(spent)} − 증빙 없는 {m(no_proof)}" + (" → 0 미만이라 0" if spent < no_proof else ""), "")
    r.add("한도 초과 (필요경비 불산입)", over, f"max(지출 − 한도, 0)", "소득세법 제35조③", key="한도초과")
    r.add("필요경비 인정", usable - over, "", "", key="인정액")
    r.values["한도여유"] = max(total - usable, 0)
    r.notes.append("지출액은 부가세 포함 금액으로 넣습니다 — 접대 관련 매입세액은 공제되지 않으므로(부가가치세법 제39조①6호) 그 부가세까지 기업업무추진비입니다. "
                   "상품권은 부가세 과세 대상이 아니라 매입세액이 없습니다. 경조사비는 20만원 이하면 증빙(청첩장 등)만으로 됩니다.")
    r.notes.append("중소기업 기본한도(3,600만원)는 조세특례제한법 제6조①의 중소기업(업종별 매출·독립성 기준)일 때입니다 — `relief_industry.py <업종코드>`의 소기업·중기업 매출 기준을 참고하세요. "
                   "문화비·전통시장 지출 추가한도(조세특례제한법 제136조)는 계산하지 않았습니다. 수입금액은 그 과세기간 매출액(시행령 제84조)이라 연말 확정 후 다시 계산합니다.")
    r.warnings.append("업무와 관련 있는 접대인지(상대방·일시·목적)를 입증해야 합니다 — 입증이 없으면 기업업무추진비로도 인정되지 않습니다(reference/cases/topics/기업업무추진비.md).")
    return r

