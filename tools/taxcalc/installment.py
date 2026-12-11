"""종합소득세·개인지방소득세 분할납부(분납) 한도와 기한 (소득세법 제77조, 시행령 제140조, 지방세법 제95조④, 시행령 제92조③)."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from .common import Result, m, pct

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _limit(due: int, over: int, full: int, ratio: float) -> int:
    if due <= over:
        return 0
    return due - over if due <= full else int(due * ratio)


def _add_months_end(d: dt.date, months: int) -> dt.date:
    """d가 지난 후 months개월 (민법 제157조·제160조: 다음 날부터 세어 최후 월의 기산일 해당 전날). 5.31 → 7.31, 6.30 → 8.31"""
    s = d + dt.timedelta(days=1)
    y, mo = s.year + (s.month - 1 + months) // 12, (s.month - 1 + months) % 12 + 1
    import calendar
    if s.day > calendar.monthrange(y, mo)[1]:
        return dt.date(y, mo, calendar.monthrange(y, mo)[1])
    return dt.date(y, mo, s.day) - dt.timedelta(days=1)


def calculate(year: int, due: int, local: int | None, sincere: bool, R: dict) -> Result:
    import deadlines as D
    I = R["분할납부"]
    r = Result(f"{year}년 귀속 종합소득세 분할납부 — 납부할 세액 {m(due)}")
    r.mark_provisional(R)
    legal = dt.date(year + 1, 6 if sincere else 5, 30 if sincere else 31)
    H, cache = R["공휴일"], {}
    pay_by, why = D.extend(legal, H, cache)
    lim = _limit(due, I["소득세_기준_초과"], I["소득세_전액기준_이하"], I["소득세_비율"])
    rule = (f"{m(due)} ≤ {m(I['소득세_기준_초과'])} → 분납 불가" if due <= I["소득세_기준_초과"] else
            f"{m(due)} ≤ {m(I['소득세_전액기준_이하'])} → {m(I['소득세_기준_초과'])} 초과분" if due <= I["소득세_전액기준_이하"] else
            f"{m(due)} > {m(I['소득세_전액기준_이하'])} → 50% 이하")
    r.add("소득세 분납 가능 최대액", lim, rule, "소득세법 제77조, 시행령 제140조", key="분납한도")
    r.add(f"소득세 {pay_by}까지 최소 납부액", due - lim, f"{m(due)} − {m(lim)}", "", key="최소납부")
    # 분납기한: 납부기한이 지난 후 2개월 — 휴일로 연장된 납부기한부터 세고, 그 날이 휴일이면 다시 연장한다.
    # (국세청 「2026 세금절약 가이드 I」: 2025년 귀속 납부기한 2026.6.1.(5.31. 일요일) → 분납기한 2026.8.3.)
    inst_legal = _add_months_end(pay_by, I["기간_개월"])
    inst, why2 = D.extend(inst_legal, H, cache)
    if lim:
        r.add(f"소득세 분납분 납부기한 {inst}", lim, f"납부기한 {pay_by} 후 {I['기간_개월']}개월 = {inst_legal}" + (f" → {', '.join(why2)} → {inst}" if why2 else ""),
              "소득세법 제77조, 국세기본법 제5조①", key="분납액")
        r.values["분납기한"] = inst.isoformat()
    r.values["납부기한"] = pay_by.isoformat()
    if local is None:
        local = round(due * 0.1)
        r.notes.append(f"지방소득세는 입력이 없어 소득세의 10%({m(local)})로 가정했습니다 — 실제 납부할 지방소득세(특별징수분 차감 후)를 --local로 넣으세요.")
    llim = _limit(local, I["지방소득세_기준_초과"], I["지방소득세_전액기준_이하"], I["지방소득세_비율"])
    lrule = (f" ≤ {m(I['지방소득세_기준_초과'])} → 분납 불가" if local <= I["지방소득세_기준_초과"] else
             f" → {m(I['지방소득세_기준_초과'])} 초과분" if local <= I["지방소득세_전액기준_이하"] else f" × {pct(I['지방소득세_비율'])}")
    r.add("지방소득세 분납 가능 최대액", llim, f"납부할 지방소득세 {m(local)}{lrule}", "지방세법 제95조④, 시행령 제92조③", key="지방분납한도")
    if llim:
        r.add(f"지방소득세 분납분 납부기한 {inst}", llim, f"지방소득세 납부기한 후 {I['기간_개월']}개월", "지방세법 제95조④ (휴일 연장은 지방세기본법 — 저장소에 원문 없음, 국세와 같은 방식으로 셈)", key="지방분납")
    r.notes.append("'납부할 세액'은 결정세액에서 원천징수·중간예납 등 기납부세액을 뺀, 실제로 낼 금액입니다(가산세는 분납 대상 세액에 포함하지 않는 것으로 안내되는 경우가 많으니 확인 필요).")
    r.notes.append("신청: 종합소득세 신고서의 분납할 세액 칸에 금액을 적어 신고하면 됩니다(별도 승인 없음). 지방소득세는 위택스·지자체에 따로 신고하며 분납 금액도 따로 적습니다. 분납기한 안에 내면 납부지연가산세가 붙지 않고, 기한을 넘기면 그날부터 붙습니다(국세기본법 제47조의4).")
    if why:
        r.notes.append(f"법정 납부기한 {legal}이 {', '.join(why)}라 실제 1차 납부기한은 {pay_by}입니다. 분납기한은 연장된 납부기한 {pay_by}부터 2개월로 세었습니다(국세청 세금절약 가이드의 분납 예시와 같은 방식).")
    if sincere:
        r.notes.append("성실신고확인대상자는 신고·납부기한이 다음 해 6월 30일이라(소득세법 제70조의2②) 분납기한도 그로부터 2개월입니다.")
    r.notes.append("재난·사업 손실 등으로 납부 자체가 어렵다면 분납과 별개로 납부기한등 연장(국세징수법 제13조, 9개월 이내·특별재난지역 등 2년 이내 — 시행령 제12조)을 신청할 수 있습니다.")
    return r
