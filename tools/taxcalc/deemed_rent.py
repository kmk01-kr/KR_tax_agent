"""보증금 간주임대료: 소득세(소득세법 제25조①, 시행령 제53조③)와 부가가치세(부가가치세법 제29조⑩1호, 시행령 제65조①).

정기예금이자율은 규칙 '간주임대료_이자율' (소득세법 시행규칙 제23조①, 부가가치세법 시행규칙 제47조). 적수는 보증금 × 일수로
계산한다 (기간 중 보증금이 바뀌면 구간별로 나눠 여러 번 계산). 윤년은 366으로 나눈다.
"""

from __future__ import annotations

import calendar
import datetime as dt
import dataclasses
from dataclasses import dataclass

from .common import Result, m, pct, won


@dataclass
class DeemedRentInput:
    귀속연도: int
    보증금: int
    시작일: dt.date
    종료일: dt.date                   # 포함
    주택: bool = False                 # 주택 임대 (3주택 이상 등 요건은 사용자 확인) — 부가세는 면세
    건설비상당액: int = 0              # 비주택: 임대용 부동산 건설비 상당액 (토지 제외, 시행령 제53조⑤2호)
    수입이자등: int = 0                # 임대사업부분에서 발생한 수입이자·할인료·배당금 (장부 확인분)
    추계: bool = False                 # 추계신고면 수입이자 차감 없음 (시행령 제53조④)


def calculate(inp: DeemedRentInput, R: dict) -> Result:
    rate = R["간주임대료_이자율"]["값"]
    if inp.종료일 < inp.시작일:
        raise SystemExit("종료일이 시작일보다 앞섭니다.")
    y0, y1 = dt.date(inp.귀속연도, 1, 1), dt.date(inp.귀속연도, 12, 31)
    if inp.종료일 < y0 or inp.시작일 > y1:
        raise SystemExit(f"임대 기간 {inp.시작일}~{inp.종료일}이 {inp.귀속연도}년과 겹치지 않습니다 — 간주임대료는 과세기간(1.1.~12.31.)마다 그 해의 이자율로 계산합니다 (소득세법 시행령 제53조③). --year 를 그 해로 넣으세요.")
    clipped = (max(inp.시작일, y0), min(inp.종료일, y1))
    orig = (inp.시작일, inp.종료일)
    if clipped != orig:
        inp = dataclasses.replace(inp, 시작일=clipped[0], 종료일=clipped[1])
    days = (inp.종료일 - inp.시작일).days + 1
    ydays = 366 if calendar.isleap(inp.귀속연도) else 365
    r = Result(f"{inp.귀속연도}년 보증금 간주임대료 ({'주택' if inp.주택 else '비주택'}, {inp.시작일}~{inp.종료일} {days}일)")
    r.mark_provisional(R)
    if clipped != orig:
        r.notes.append(f"입력한 기간 {orig[0]}~{orig[1]} 중 {inp.귀속연도}년에 속하는 {inp.시작일}~{inp.종료일}만 계산했습니다 — 다른 해 부분은 그 해의 이자율로 --year 를 바꿔 따로 계산하세요 (소득세법 시행령 제53조③).")
    r.add("정기예금이자율", None, pct(rate), R["간주임대료_이자율"]["근거"])

    # 소득세
    if inp.주택:
        excess = max(inp.보증금 - 300_000_000, 0)
        gross = won(excess * days * 0.6 / ydays * rate)
        why = f"(보증금 {m(inp.보증금)} − 3억원) × {days}일 × 60% ÷ {ydays} × {pct(rate)}"
        if inp.건설비상당액:
            r.notes.append("주택 간주임대료는 (보증금 − 3억원)의 60%에 이자율을 곱하고 건설비 상당액은 빼지 않아(소득세법 시행령 제53조③1호) --construction-cost 는 쓰지 않았습니다.")
        r.warnings.append("주택 간주임대료는 3주택 이상(또는 요건을 갖춘 2주택)이고 보증금 합계가 3억원을 넘을 때만 총수입금액에 넣습니다 (소득세법 제25조①). 소형주택 제외 규정도 확인하세요.")
    elif inp.추계:
        # 시행령 제53조④2호: 추계는 보증금 적수 × 이자율 — 건설비·수입이자를 빼지 않는다
        gross = won(inp.보증금 * days / ydays * rate)
        why = f"보증금 {m(inp.보증금)} × {days}일 ÷ {ydays} × {pct(rate)} (추계 — 건설비·수입이자 차감 없음)"
        if inp.건설비상당액 or inp.수입이자등:
            r.notes.append("추계신고·결정의 간주임대료는 보증금 적수에 이자율만 곱합니다 — 건설비 상당액과 수입이자는 빼지 않습니다 (소득세법 시행령 제53조④2호).")
    else:
        gross = won((inp.보증금 * days - inp.건설비상당액 * days) / ydays * rate)
        why = f"(보증금 {m(inp.보증금)} − 건설비 {m(inp.건설비상당액)}) × {days}일 ÷ {ydays} × {pct(rate)}"
    net = max(gross, 0) if inp.추계 else max(gross - inp.수입이자등, 0)
    r.add("소득세 총수입금액 산입액 (간주임대료)", net, why + ("" if inp.추계 or not inp.수입이자등 else f" − 수입이자 등 {m(inp.수입이자등)}"),
          "소득세법 제25조①, 시행령 제53조③" + ("④ (추계)" if inp.추계 else ""), key="소득세_간주임대료")

    # 부가가치세
    if inp.주택:
        r.add("부가가치세 공급가액", 0, "주택 임대는 면세", "부가가치세법 제26조①12호", key="부가세_공급가액")
    else:
        supply = won(inp.보증금 * days / ydays * rate)
        r.add("부가가치세 공급가액 (간주임대료)", supply, f"보증금 {m(inp.보증금)} × {days}일 ÷ {ydays} × {pct(rate)}",
              "부가가치세법 제29조⑩1호, 시행령 제65조①", key="부가세_공급가액")
        r.add("부가가치세 매출세액", won(supply * R["부가가치세율"]["값"]), f"공급가액 × {pct(R['부가가치세율']['값'])}", R["부가가치세율"]["근거"], key="부가세")
        r.notes.append("부가세는 예정신고기간·과세기간마다 그 기간의 일수로 따로 계산합니다. 기간이 여러 과세기간에 걸치면 나눠서 입력하세요.")
    return r
