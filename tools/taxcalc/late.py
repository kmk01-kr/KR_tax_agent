"""기한 후 신고: 본세 계산 결과에 가산세를 합쳐 '실제로 낼 세액'을 한 표로 보인다.

본세(income / vat-general / vat-simple)는 --late-filing 으로 전자신고세액공제·제6조·제7조 감면을 뺀 상태로 계산한다
(조세특례제한법 시행령 제104조의5, 제128조②). 여기서는 그 결과의 미납세액으로 penalties.calculate 를 돌려
가산세 단계를 덧붙이고 합계를 낸다. 법정신고기한은 deadlines.py 의 휴일 연장 적용값을 쓴다 (국세기본법 제5조①).
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from . import penalties
from .common import Result, m

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DEADLINE_NAMES = {
    "income": "종합소득세 확정신고·납부",
    "income-sincere": "종합소득세 확정신고 (성실신고확인대상사업자)",
    "vat-simple": "간이과세자 확정신고·납부",
    "vat-general-1": "부가가치세 1기 확정신고·납부 (일반과세자)",
    "vat-general-2": "부가가치세 2기 확정신고·납부 (일반과세자)",
}


def legal_deadline(year: int, key: str) -> dt.date:
    from deadlines import deadlines   # tools/deadlines.py
    name = DEADLINE_NAMES[key]
    for row in deadlines(year):
        if row["이름"] == name:
            return row["기한"]
    raise SystemExit(f"{year}년 귀속 '{name}' 기한을 규칙 파일에서 찾지 못했습니다 — --deadline 으로 넣으세요.")


def combine(r: Result, R: dict, *, year: int, deadline: dt.date, filed: dt.date, paid: dt.date | None, unpaid: int,
            kind: str, revenue: int = 0, double_entry: bool = False, zero_rated: int = 0,
            calculated_tax: int | None = None, prev_revenue: int | None = None, new_business: bool = False,
            already_in: int = 0, amend: bool = False, by_due: bool = False) -> Result:
    """r(본세 결과)에 가산세를 붙인다. unpaid = 가산세 전 납부할 세액, already_in = r 의 납부세액에 이미 들어 있는 가산세(무기장)."""
    r.values["법정신고기한"], r.values["신고일"] = deadline.isoformat(), filed.isoformat()   # report.py: 가산세 조문은 법정신고기한, 감면(제48조②)은 신고일의 시행판
    if amend:
        if filed <= deadline:
            r.notes.append("법정신고기한 안에 다시 내는 신고는 수정신고가 아니라 정정 신고(나중 것이 신고)라 가산세가 없습니다.")
            return r
        if unpaid <= 0:
            r.notes.append(f"처음 신고보다 세액이 {m(-unpaid)} 적습니다 — 수정신고가 아니라 경정청구(국세기본법 제45조의2, 법정신고기한 후 5년 이내)로 돌려받습니다. 가산세는 없습니다.")
            r.values["경정청구_환급"] = -unpaid
            return r
        p = penalties.calculate(penalties.PenaltyInput(
            귀속연도=year, 법정신고기한=deadline, 미납세액=unpaid, 유형="과소신고", 신고일=filed, 납부일=paid or filed, 수입금액=revenue), R)
        pen = p.values.get("가산세합계", 0) or 0
        r.add(f"── 수정신고 (기한 {deadline} · 수정신고 {filed} · 납부 {paid or filed}) ──", None, "", "")
        r.add("과소신고 납부세액", unpaid, "이번 계산의 납부(환급)세액 − 처음 신고한 납부(환급)세액 (원천징수 등 기납부세액 변동 반영)" if by_due else "이번 계산의 결정세액 − 처음 신고한 결정세액" if kind == "income" else "이번 계산의 차가감 납부세액 − 처음 신고한 차가감 납부세액", "국세기본법 제47조의3①")
        for s in p.steps:
            if s.항목 != "법정신고기한":
                r.add("가산세: " + s.항목, s.금액, s.산식, s.근거)
        for w in p.warnings:
            if "잠정" not in w and w not in r.warnings:
                r.warnings.append("[가산세] " + w)
        r.add("수정신고로 더 낼 세액", unpaid + pen, f"과소신고 납부세액 {m(unpaid)} + 가산세 {m(pen)}", "", key="수정신고_추가납부")
        r.values["수정신고_가산세"] = pen
        r.notes = [n for n in r.notes if "전자신고세액공제" not in n or "더 받을 수" not in n]
        if by_due:
            r.notes.append("--amend-original-due 는 처음 신고서의 납부할 세액(환급이면 음수)입니다. 처음 신고가 환급이었고 그 환급이 너무 많았던 부분은 초과환급이라, "
                           "납부지연가산세가 법정납부기한이 아니라 환급받은 날의 다음 날부터 붙습니다(국세기본법 제47조의4①2호) — 이 계산은 법정납부기한부터 셌으니 환급일로 다시 확인하세요(확인 필요). "
                           "개인지방소득세도 위택스에서 따로 수정신고합니다.")
        elif kind == "income":
            r.notes.append("--amend-original 은 처음 신고서의 종합소득세 결정세액(지방소득세 제외, 전자신고세액공제 등 차감 전)입니다. 처음 신고 내용으로 이 도구를 돌린 값과 신고서의 결정세액이 다르면 "
                           "처음 신고 때 넣은(또는 빠뜨린) 공제 항목이 다른 것이니 홈택스 신고서 조회로 소득공제·세액공제부터 맞추세요 — 공제를 덜 받았던 것이면 그 부분은 경정청구 대상입니다. "
                           "개인지방소득세도 위택스에서 따로 수정신고합니다(지방세 가산세 별도).")
        else:
            r.notes.append("--amend-original 은 처음 신고서의 차가감 납부할 세액입니다(이번 계산의 차가감 납부세액과 같은 기준: 세액공제 뒤, 예정고지·예정부과 납부분을 뺀 금액). "
                           "처음 신고 내용으로 이 도구를 돌린 값과 신고서 금액이 다르면 공제·경감 항목부터 맞추세요 — 공제를 덜 받았던 것이면 그 부분은 경정청구 대상입니다.")
        r.notes.append("수정신고는 전자신고세액공제 대상이 아닙니다(조세특례제한법 시행령 제104조의5) — --e-filing 을 빼고 계산하세요. "
                       "세무서의 경정을 미리 알고 한 수정신고는 감면이 없고(국세기본법 제48조②1호 단서), 그 부정과소신고분에는 창업·중소기업 감면도 없습니다(조세특례제한법 제128조③).")
        return r
    if filed <= deadline:
        r.warnings.append(f"신고일 {filed}이 법정신고기한 {deadline} 이전입니다 — 기한 후 신고가 아니니 --late-filing 을 빼고 계산하세요 "
                          "(기한 안 신고면 전자신고세액공제·세액감면을 받을 수 있습니다).")
        return r
    p = penalties.calculate(penalties.PenaltyInput(
        귀속연도=year, 법정신고기한=deadline, 미납세액=max(unpaid, 0), 유형="무신고", 신고일=filed, 납부일=paid or filed,
        복식부기의무자=double_entry, 수입금액=revenue, 영세율과세표준=zero_rated, 무기장_산출세액=calculated_tax,
        직전연도수입=prev_revenue, 신규사업자=new_business), R)
    pen = p.values.get("가산세합계", 0) or 0
    r.add(f"── 기한 후 신고 가산세 (기한 {deadline} · 신고 {filed} · 납부 {paid or filed}) ──", None, "", "")
    for s in p.steps:
        if s.항목 == "법정신고기한":
            continue
        r.add("가산세: " + s.항목, s.금액, s.산식, s.근거)
    other = ("부가가치세" if kind == "income" else "종합소득세")   # penalty 의 세목 공통 안내 중 다른 세목 것은 뺀다
    def keep(s: str) -> bool:
        return not (s.startswith(other) or f"{other}라면" in s[:20] or f"{other} 매입" in s[:20] or f"의 {other}" in s[:30]
                    or "--calculated-tax" in s or "income` 결과의 ⑥" in s)
    for w in p.warnings:
        if w not in r.warnings and "잠정" not in w and keep(w):
            r.warnings.append("[가산세] " + w)
    for n in p.notes:
        if keep(n):
            r.notes.append("[가산세] " + n)
    # 본세 계산의 '가산세 미포함' 안내는 이제 맞지 않는다
    r.notes = [n for n in r.notes if not (n.startswith("가산세는 포함하지 않았습니다") or n.startswith("무기장가산세 외의 가산세"))]
    total = max(unpaid, 0) + pen
    what = "소득세" if kind == "income" else "부가가치세"
    r.add(f"기한 후 신고 시 낼 {what}", total, (f"가산세 전 납부세액 {m(unpaid)}" if unpaid >= 0 else f"가산세 전 납부세액 0 (본세는 환급 {m(-unpaid)} — 환급액은 위 ⑥에 따로 표시)") + f" + 가산세 {m(pen)}", "", key="기한후_납부합계")
    r.values["기한후_가산세"] = pen
    if already_in:
        r.notes.append(f"위 '⑥ 납부(환급)세액'에 들어 있는 무기장가산세 {m(already_in)}는 가산세 표에서 무신고가산세와 비교해 큰 것 하나만 넣었습니다 "
                       "(국세기본법 제47조의2⑥) — 낼 세액은 마지막 줄을 봅니다.")
    if unpaid < 0:
        r.notes.append("가산세 전 세액이 환급이라 무신고·납부지연가산세 기준 세액이 0입니다. 환급은 기한 후 신고로도 받을 수 있습니다.")
    r.notes.append(("" if paid else "납부일을 모르면 신고일에 낸 것으로 계산했습니다 (--paid 로 바꿀 수 있습니다). ") + "납부가 늦어지면 납부지연가산세가 하루마다 늘어납니다.")
    return r
