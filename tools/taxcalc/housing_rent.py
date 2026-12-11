"""주택임대소득 분리과세(소득세법 제14조③7호, 제64조의2) — 분리과세 세액과 종합과세 시 추가 세액 비교.

1주택 비과세(제12조2호나목)·주택 수 계산(제25조·시행령 제8조의2)·간주임대료(`rent-deposit --housing`)는 먼저 따로 확인하고,
여기에는 과세되는 주택임대 총수입금액(월세 + 간주임대료)을 넣는다. 등록임대주택 요건(시행령 제122조의2)·조특법 제96조 감면·
10년 미만 임대 시 추징(제64조의2③)은 판정하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from .common import Result, m, pct, progressive, won


@dataclass
class HousingRentInput:
    귀속연도: int
    총수입금액: int                          # 과세되는 주택임대 총수입금액 (월세 + 간주임대료, 비과세분 제외)
    등록임대주택: bool = False               # 시행령 제122조의2의 임대주택 (지자체·세무서 등록 등 요건 — 직접 확인)
    등록분_수입금액: int | None = None       # 등록·미등록이 섞이거나 중간에 등록한 경우 등록임대주택(기간)에서 생긴 수입금액 (시행령 제122조의2⑦)
    다른종합소득금액: int | None = None      # 분리과세 주택임대소득을 뺀 그 해 종합소득금액 (추가공제 요건)
    종합소득과세표준_주택임대제외: int | None = None   # 주면 종합과세 시 추가 산출세액을 계산
    종합과세_소득금액: int | None = None     # 종합과세로 신고할 때의 주택임대 사업소득금액 (장부 또는 경비율 — `income --code 7011xx` 결과)


def calculate(inp: HousingRentInput, R: dict) -> Result:
    H = R["주택임대_분리과세"]
    r = Result(f"{inp.귀속연도}년 귀속 주택임대소득 분리과세 비교 (총수입금액 {m(inp.총수입금액)}{', 등록임대주택' if inp.등록임대주택 else ''})")
    r.mark_provisional(R)
    if inp.총수입금액 < 0 or (inp.다른종합소득금액 or 0) < 0:
        raise SystemExit("금액은 0 이상으로 넣습니다.")
    lim = H["분리과세_총수입금액_이하"]
    if inp.총수입금액 > lim:
        r.warnings.append(f"주택임대 총수입금액 {m(inp.총수입금액)} > {m(lim)}이라 분리과세를 선택할 수 없고 종합과세만 됩니다(소득세법 제14조③7호) — `income --code <7011xx>`로 계산하세요.")
    if inp.등록임대주택 and inp.등록분_수입금액 is not None:
        raise SystemExit("--registered(전부 등록임대주택)와 --registered-revenue(일부만 등록)는 함께 쓰지 않습니다 — 섞여 있으면 --registered-revenue 만 넣습니다.")
    reg = inp.총수입금액 if inp.등록임대주택 else (inp.등록분_수입금액 or 0)
    if not 0 <= reg <= inp.총수입금액:
        raise SystemExit("--registered-revenue 는 0 이상, --revenue 이하입니다.")
    unreg = inp.총수입금액 - reg
    ra, ru = H["필요경비율_등록임대주택"], H["필요경비율"]
    exp = won(reg * ra) + won(unreg * ru)
    if reg and unreg:
        r.add("필요경비 (의제)", exp, f"등록분 {m(reg)} × {pct(ra)} + 미등록분 {m(unreg)} × {pct(ru)}", "소득세법 제64조의2②, 시행령 제122조의2⑦2호")
    else:
        r.add("필요경비 (의제)", exp, f"{m(inp.총수입금액)} × {pct(ra if reg else ru)}{' (등록임대주택)' if reg else ''}", "소득세법 제64조의2②" + (" 단서" if reg else ""))
    tot = inp.총수입금액 or 1
    add = won(H["추가공제_등록임대주택"] * reg / tot + H["추가공제"] * unreg / tot) if reg and unreg else (H["추가공제_등록임대주택"] if reg else H["추가공제"])
    if inp.다른종합소득금액 is None:
        r.warnings.append(f"분리과세 주택임대소득을 뺀 종합소득금액(--other-income)을 넣지 않아 추가공제 {m(add)}을 빼지 않았습니다 — 그 금액이 {m(H['추가공제_다른종합소득금액_이하'])} 이하이면 공제됩니다(제64조의2②).")
        add_used = 0
    else:
        add_used = add if inp.다른종합소득금액 <= H["추가공제_다른종합소득금액_이하"] else 0
        r.add("추가공제", add_used, (f"(400만 × 등록분 비율 + 200만 × 미등록분 비율 = {m(add)}, 시행령 제122조의2⑦3호) " if reg and unreg else "") + f"다른 종합소득금액 {m(inp.다른종합소득금액)} {'≤' if add_used else '>'} {m(H['추가공제_다른종합소득금액_이하'])}"
              + ("" if add_used else " → 공제 없음"), "소득세법 제64조의2②")
    inc = max(inp.총수입금액 - exp - add_used, 0)
    r.add("분리과세 사업소득금액", inc, f"{m(inp.총수입금액)} − {m(exp)} − {m(add_used)}", "소득세법 제64조의2②")
    sep = won(inc * H["세율"])
    r.add("분리과세 세액 (소득세)", sep if inp.총수입금액 <= lim else None, f"{m(inc)} × {pct(H['세율'])}" + ("" if inp.총수입금액 <= lim else " — 한도 초과라 선택 불가(참고)"), "소득세법 제64조의2①2호가목", key="분리과세_세액")
    r.add("지방소득세 (분리과세분)", won(sep * 0.1) if inp.총수입금액 <= lim else None, f"{m(sep)} × 10%", "추정: 개인지방소득세 10% (지방세법 — 확인 필요)")
    if inp.종합소득과세표준_주택임대제외 is not None and inp.종합과세_소득금액 is not None:
        b0 = inp.종합소득과세표준_주택임대제외   # 음수 = 다른 소득이 적어 남는 소득공제
        t0, _ = progressive(max(b0, 0), R["종합소득세율"]["구간"])
        b1 = max(b0 + inp.종합과세_소득금액, 0)
        t1, br = progressive(b1, R["종합소득세율"]["구간"])
        r.add("종합과세 시 추가 산출세액", t1 - t0, f"과세표준 {m(max(b0, 0))} → {m(b1)}" + (f" (남는 소득공제 {m(-b0)} 반영)" if b0 < 0 else "") + f" (한계세율 {pct(br['세율'])})", R["종합소득세율"]["근거"], key="종합과세_추가세액")
        r.notes.append("두 세액 중 하나를 선택합니다(제64조의2①). 종합과세 쪽은 세액공제·감면 변화(다른 사업소득이 없던 사람이 받는 사업자 표준세액공제 등)를 넣지 않은 산출세액 차이라 근사치입니다 — 차이가 작으면 `income`으로 두 경우를 모두 계산해 비교하세요.")
    else:
        r.notes.append("종합과세와 비교하려면 --base <주택임대를 뺀 종합소득 과세표준>과 --comprehensive-income <종합과세 때의 주택임대 사업소득금액(`income --code 7011xx`로 계산)>을 함께 넣습니다. 어느 쪽이 유리한지는 단정하지 않습니다.")
    r.notes.append("이 계산 전에 확인할 것: 1주택(기준시가 12억 이하 등) 월세는 비과세(제12조2호나목), 보증금 간주임대료는 3주택 이상(2026.1.1. 이후 개시 과세기간은 요건을 갖춘 2주택 포함 — 제25조①, `rent-deposit --housing`), 주택 수는 부부 합산(시행령 제8조의2). "
                   "주택임대사업자 미등록이면 가산세(제81조의12). 등록임대주택(60%·400만원)은 시행령 제122조의2 요건을 모두 갖춰야 하고, 10년 이상 임대하지 않으면 차액을 추징합니다(제64조의2③). 세무사 확인을 권장합니다.")
    return r
