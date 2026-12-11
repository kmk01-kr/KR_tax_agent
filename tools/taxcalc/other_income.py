"""기타소득 (일시적 인적용역·원고료 등, 소득세법 제21조①19호·15호): 필요경비 60% 의제, 원천징수 8.8%, 과세최저한, 분리과세 선택.

사업소득(계속·반복)과의 구분은 reference/cases/topics/사업소득_기타소득_구분.md 참고.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .common import Result, m, pct, progressive, won


@dataclass
class OtherIncomeInput:
    귀속연도: int
    지급액: list[int] = field(default_factory=list)   # 건별 지급액 (과세최저한은 건별 판단)
    종합소득과세표준_기타소득제외: int | None = None   # 주면 종합과세 시 추가 세액을 계산해 분리과세와 비교
    종류: str = "강연"                                # 강연(일시적 인적용역·원고료 등 60%) | 상금(순위 경쟁 대회·공익법인 승인 상금 80%) | 실제경비(의제 없음)
    실제경비: list[int] = field(default_factory=list)  # 건별 실제 필요경비 (의제보다 크면 그 금액, 시행령 제87조 단서)


def calculate(inp: OtherIncomeInput, R: dict) -> Result:
    O = R["기타소득"]
    r = Result(f"{inp.귀속연도}년 귀속 기타소득 ({len(inp.지급액)}건, 지급액 합계 {m(sum(inp.지급액))})")
    r.mark_provisional(R)
    total_inc, total_wh, exempt = 0, 0, 0
    rate = {"강연": O["필요경비율"], "권리금": O["필요경비율"], "상금": O["필요경비율_상금"], "실제경비": 0.0}[inp.종류]
    cite = {"강연": "시행령 제87조1의2호", "권리금": "소득세법 제21조①7호, 시행령 제41조④·제87조1의2호", "상금": "시행령 제87조1호가목", "실제경비": "소득세법 제37조②"}[inp.종류]
    if len(inp.실제경비) > len(inp.지급액):
        raise SystemExit(f"--actual-expense 가 {len(inp.실제경비)}개인데 --paid 는 {len(inp.지급액)}개입니다 — 건마다 같은 순서로 하나씩 넣습니다.")
    for i, paid in enumerate(inp.지급액, 1):
        if paid <= 0:
            raise SystemExit(f"--paid {paid}: 지급액은 0보다 커야 합니다.")
        deemed = won(paid * rate)
        actual = inp.실제경비[i - 1] if i - 1 < len(inp.실제경비) else 0
        exp = max(deemed, actual)
        if exp > paid:
            r.warnings.append(f"건{i}: 실제 필요경비 {m(actual)}가 지급액 {m(paid)}보다 커서 소득금액을 0으로 봤습니다 — 기타소득의 결손은 다른 소득에서 빼지 않습니다(소득세법 제45조는 사업소득 결손금만).")
            exp = paid
        inc = paid - exp
        if inc <= O["과세최저한_기타소득금액_건별_이하"]:
            exempt += 1
            r.add(f"건{i}: 지급 {m(paid)} → 소득금액 {m(inc)}", 0, f"건별 기타소득금액 {m(inc)} ≤ {m(O['과세최저한_기타소득금액_건별_이하'])} → 과세 안 함", "소득세법 제84조3호")
            continue
        wh = won(inc * O["원천징수세율"])
        total_inc += inc; total_wh += wh
        r.add(f"건{i}: 지급 {m(paid)} → 소득금액 {m(inc)}", wh,
              (f"실제 필요경비 {m(exp)}" if exp > deemed or inp.종류 == "실제경비" else f"필요경비 {pct(rate)} 의제") + f" → 소득금액 {m(inc)} × {pct(O['원천징수세율'])} = 원천징수 소득세 {m(wh)} (지방소득세 별도 {m(won(wh * 0.1))})",
              f"소득세법 제129조①6호라목, " + ("소득세법 제37조②" if exp > deemed else cite))
    r.add("기타소득금액 합계", total_inc, f"지급액 − 필요경비({pct(rate)} 의제 또는 실제), 과세최저한 건 제외", "", key="기타소득금액")
    local = won(total_wh * R["지방소득세_특별징수비율"]["값"])
    r.add("원천징수 합계 (소득세 + 지방소득세)", total_wh + local, f"소득세 {m(total_wh)} + 지방소득세 {m(local)} = 지급액의 {pct((total_wh + local) / sum(inp.지급액)) if sum(inp.지급액) else '0%'}",
          R["지방소득세_특별징수비율"]["근거"], key="원천징수")
    sep = total_inc <= O["분리과세_기타소득금액_이하"]
    if sep:
        r.notes.append(f"기타소득금액 {m(total_inc)} ≤ {m(O['분리과세_기타소득금액_이하'])} → 원천징수로 끝내는 **분리과세**를 선택할 수 있고, 합산이 유리하면 종합과세도 가능합니다 (소득세법 제14조③8호가목).")
    else:
        r.notes.append(f"기타소득금액 {m(total_inc)} > {m(O['분리과세_기타소득금액_이하'])} → 종합소득에 **합산 신고**해야 합니다 (제14조③8호가목).")
    if inp.종합소득과세표준_기타소득제외 is not None and total_inc:
        b0 = inp.종합소득과세표준_기타소득제외
        t0, _ = progressive(b0, R["종합소득세율"]["구간"])
        t1, br = progressive(b0 + total_inc, R["종합소득세율"]["구간"])
        extra = t1 - t0
        r.add("종합과세 시 추가 산출세액", extra, f"과세표준 {m(b0)} → {m(b0 + total_inc)} (한계세율 {pct(br['세율'])})", R["종합소득세율"]["근거"], key="종합과세_추가세액")
        if not sep:
            r.add("합산 신고 시 추가 납부(환급) 추정", extra - total_wh, f"추가 산출세액 {m(extra)} − 이미 원천징수된 소득세 {m(total_wh)}" + (" → 음수면 환급" if extra < total_wh else ""), "소득세법 제76조③", key="합산_납부")
            r.notes.append(f"합산 신고 결과는 다른 소득과 공제까지 넣어 `income … --other-income {total_inc} --other-withheld {total_wh}` 로 계산하세요 — 위 추가 산출세액은 원천징수 전 금액입니다.")
        if sep:
            better = "분리과세" if total_wh <= extra else "종합과세(합산)"
            r.add("비교: 분리과세(원천징수 소득세) vs 종합과세(추가 산출세액)", extra - total_wh,
                  f"{m(extra)} − {m(total_wh)} → {'양수면 분리과세 유리' if extra >= total_wh else '음수면 합산 신고로 환급'} → **{better}**", "", key="유불리")
            lr = R["지방소득세_특별징수비율"]["값"]
            r.notes.append(f"지방소득세(소득세의 {pct(lr)})도 같은 방향으로 움직여, 합산하면 지방소득세가 약 {m(won(abs(extra - total_wh) * lr))} "
                           f"{'더 나옵니다' if extra > total_wh else '환급됩니다'} (원천징수 지방소득세 {m(local)} vs 합산 시 약 {m(won(extra * lr))}, 지방세법 제103조의13①·제92조 방식의 추정).")
            nxt = next((t for t in R["종합소득세율"]["구간"] if t["초과"] > b0), None)
            if nxt and b0 + total_inc <= nxt["초과"] and nxt["초과"] - b0 < total_inc * 3:
                r.warnings.append(f"과세표준 {m(b0)}에서 다음 세율 구간({pct(nxt['세율'])}, {m(nxt['초과'])} 초과)까지 {m(nxt['초과'] - b0)} 남았습니다. "
                                  "과세표준이 추정값이면(연말정산 전 등) 실제 값으로 다시 비교하세요 — 구간을 넘으면 유불리가 바뀔 수 있습니다.")
            elif nxt and b0 + total_inc > nxt["초과"]:
                r.notes.append(f"합산하면 일부가 다음 세율 구간({pct(nxt['세율'])})에 걸칩니다.")
            r.notes.append("위 비교는 과세표준만 옮긴 근사치입니다. 합산하면 종합소득금액 기준 공제(부녀자 3천만 이하, 연금계좌 우대 공제율, 감면 안분 등)가 달라질 수 있으니 "
                           f"종합소득세 계산에 `--other-income {total_inc} --other-withheld {total_wh}`를 붙인 결과와 붙이지 않은 결과(+ 분리과세 원천징수 {m(total_wh)})를 비교하세요.")
    import datetime as _dt
    if sep and _dt.date.today() <= _dt.date(inp.귀속연도, 12, 31):
        left = O["분리과세_기타소득금액_이하"] - total_inc
        r.warnings.append(f"{O['분리과세_기타소득금액_이하'] // 10000:,}만원 기준은 건별이 아니라 {inp.귀속연도}년 한 해의 기타소득금액 합계입니다. 과세기간이 아직 끝나지 않았으니, "
                          f"12월 31일까지 기타소득금액이 {m(left)}을 넘게 더 생기면" + (f"(같은 {pct(rate)} 의제 소득이라면 지급액 약 {m(won(left / (1 - rate)))} 초과)" if rate < 1 else "") + f" 분리과세를 고를 수 없고 합산 신고해야 합니다.")
    if inp.종류 == "상금":
        r.notes.append("80% 의제는 소득세법 제21조①1호 상금 중 공익법인이 주무관청 승인을 받아 주는 상금과 '다수가 순위 경쟁하는 대회'의 입상 상금만입니다(시행령 제87조1호가목). 그 밖의 상금·경품은 의제 필요경비가 없습니다(--kind 실제경비). "
                       "지급처가 22%(소득세 20% + 지방 2%)를 지급액 전체에 뗐다면 필요경비를 0으로 본 것입니다 — 80% 대상이면 지급처에 확인·정정을 요청하거나 5월 신고에서 정산합니다.")
    if inp.종류 == "권리금":
        r.notes.append("권리금: 점포 임차권과 함께 넘기는 영업권 대가는 기타소득(소득세법 제21조①7호, 시행령 제41조④) — 받은 금액의 60%를 필요경비로 의제(실제 경비가 더 크면 그 금액). "
                       "사업용 토지·건물과 함께 양도하는 영업권은 양도소득(제94조①4호가목)이라 이 계산이 아닙니다. 양수인이 원천징수의무자(사업자)면 지급할 때 8.8%를 뗍니다. "
                       "사업양도(포괄양수도) 여부와 부가세는 별개 — reference/cases/topics/사업양도.md.")
    if inp.종류 != "권리금":
        r.warnings.append("같은 상대에게 계속·반복적으로 받는 대가는 사업소득(3.3% 원천징수, 경비율 또는 장부)으로 볼 수 있습니다. 구분이 애매하면 세무사 확인을 권장합니다.")
    return r
