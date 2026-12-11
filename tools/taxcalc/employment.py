"""통합고용세액공제 (조세특례제한법 제29조의8①, 중소기업) — 상시근로자 증가 인원 × 1인당 금액.

상시근로자 수는 시행령 제26조의8⑥ 방식(해당 과세연도 매월 말 상시근로자 수의 합 ÷ 12 등)으로 센 값을 넣는다. 이 도구는 세지 않는다.
"""

from __future__ import annotations

from .common import Result, m


def _inc(cur: float, prevs: list[float], k: int) -> float:
    """k=0: 직전 대비, k=1: 전전 대비(해당·직전 중 적은 수 − 전전), k=2: 전전전 대비(해당·직전·전전 중 가장 적은 수 − 전전전)"""
    if len(prevs) <= k:
        return 0.0
    base = min([cur] + prevs[:k])
    return max(base - prevs[k], 0.0)


def calculate(year: int, youth: list[float], others: list[float], outside_metro: bool, R: dict) -> Result:
    E = R.get("통합고용세액공제")
    if not E:
        raise SystemExit(f"{year}년 귀속 규칙에 통합고용세액공제(2025.12.23. 개정 후 제29조의8 — 2026년 귀속부터)가 없습니다. 2023~2025년 귀속은 개정 전 제29조의8(3년간 공제·사후관리 방식)이라 이 계산기가 다루지 않습니다 — 그 해 조문으로 확인하세요.")
    r = Result(f"{year}년 귀속 통합고용세액공제 (중소기업, {'수도권 밖' if outside_metro else '수도권 안'})")
    r.mark_provisional(R)
    cutoff = E["B_C_기산_제외_개시연도_이전"]
    idx = 1 if outside_metro else 0
    total = [y + o for y, o in zip(youth, others)]
    sum_ = 0
    for kind, counts in (("청년등", youth), ("청년등외", others)):
        for k, key, label in ((0, "A", "직전"), (1, "B", "전전"), (2, "C", "전전전")):
            cmp_year = year - 1 - k
            if cmp_year <= cutoff:
                continue
            inc = _inc(counts[0], counts[1:], k)
            cap = _inc(total[0], total[1:], k)
            n = min(inc, cap)
            if n <= 0:
                continue
            amt = round(n * E["중소기업"][kind][key][idx])
            sum_ += amt
            r.add(f"{kind} — {label} 과세연도({cmp_year}) 대비 증가 {n:g}명", amt,
                  f"{n:g}명 × {m(E['중소기업'][kind][key][idx])}" + (f" (전체 증가 {cap:g}명 한도)" if inc > cap else ""), f"조세특례제한법 제29조의8①{'1' if kind == '청년등' else '2'}호가목 {key}")
    r.add("통합고용세액공제 합계", sum_, "", E["근거"], key="공제액")
    if year in (2026, 2027):
        r.warnings.append("2024년 또는 2025년 과세연도에 상시근로자가 늘어 개정 전 제29조의8 공제를 받은 경우, 그 증가분의 2·3차 연도 공제는 종전 규정에 따릅니다"
                          "(법률 제21223호 부칙 제34조) — 이 계산에는 들어 있지 않습니다. 종전 공제를 받고 있다면 따로 더해야 하고, 같은 해 새 증가분과의 관계는 확인 필요.")
    r.notes.append("추계로 신고(소득세법 제80조③ 단서)하는 과세연도에는 이 공제를 받을 수 없습니다(조세특례제한법 제128조①).")
    r.notes.append("상시근로자 수는 시행령 제26조의8⑥ 방식으로 센 연평균(매월 말 인원 합 ÷ 12)입니다. 대표자·배우자·직계존비속·친족, 임원, 근로기간 1년 미만, 월 60시간 미만 단시간, 원천징수·국민연금·건강보험 납부 사실이 없는 사람은 제외(시행령 제26조의8②). "
                   "'근로기간 1년 미만' 제외가 올해 입사자에게 어떻게 적용되는지는 직접 다룬 해석을 찾지 못했습니다(확인 필요).")
    r.notes.append("청년등상시근로자: 15~34세(병역 기간 6년 한도 차감) 정규직, 장애인, 60세 이상, 경력단절 근로자 등(시행령 제26조의8④). 기간제·단시간·파견 청년은 제외.")
    r.notes.append(f"2024.12.31. 이전에 개시한 과세연도는 B·C 비교 대상에서 빠집니다 — {year}년 귀속은 {', '.join(k for k, c in (('B', year - 2), ('C', year - 3)) if c > cutoff) or 'A(직전 대비)만'} 계산.")
    r.warnings.append("최저한세 대상 공제입니다(조세특례제한법 제132조②3호) — 감면·다른 조특법 공제와 합쳐 산출세액의 최저한세 이하로는 깎이지 않고, 못 쓴 금액은 10년간 이월(제144조①). "
                      "income 계산에 --credits 로 이번 해 공제액을 넣으면 최저한세 합산은 반영되지 않으니 직접 확인하세요.")
    r.notes.append("중복: 제6조(창업감면)·제7조(중소기업특별세액감면) 등과의 관계는 제127조④ — 2025.1.1. 이후 창업분은 제6조를 적용받는 과세연도에 제29조의8① 공제를 함께 받지 않고, 2024.12.31. 이전 창업분은 제6조⑦ 추가감면을 받는 과세연도에만 그렇습니다(법률 제20617호 부칙 제2조)(같은 항 단서). 제7조와는 함께 받을 수 있는 구조이나 업종 요건(제7조①1호)을 먼저 확인. "
                   "소비성서비스업(시행령 제29조③)은 대상 아님. 신청: 확정신고 때 세액공제신청서·상시근로자 명세(시행령 제26조의8⑪).")
    return r
