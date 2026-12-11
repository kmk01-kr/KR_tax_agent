"""건강보험료 (소득분 추정): 지역가입자의 소득 보험료, 직장가입자의 보수 외 소득월액보험료.

- 규칙은 reference/rules/<부과연도>.json 의 "건강보험" — 귀속연도가 아니라 **보험료가 부과되는 해**의 값이다.
- 어느 해(N) 소득은 N+1년 11월 ~ N+2년 10월 보험료에 반영된다 (국민건강보험법 시행령 제41조③).
- 지역가입자 재산 보험료는 --property-base(세대의 재산세 과세표준 합계)를 주면 시행령 별표 4 점수표와 제44조② 점수당 금액을 법령 원문에서 읽어 계산한다.
  전월세 평가·주택대출 공제·세대 합산 소득·소득 조정과 정산은 계산하지 않는다. 정확한 금액은 국민건강보험공단 확인.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .common import RULES_DIR, Result, m, pct, won

KINDS = ("지역", "직장")


@dataclass
class HealthInsuranceInput:
    소득귀속연도: int
    가입자: str = "지역"            # 지역 / 직장
    사업소득금액: int = 0           # 총수입금액 − 필요경비 (소득세법 제19조②). 이월결손금·소득공제 전
    금융소득: int = 0               # 이자·배당 합계 (연 1천만원 이하면 합산하지 않음)
    근로소득: int = 0               # 지역: 총급여(비과세 제외). 직장: 보수월액에 들어가지 않은 근로소득만
    연금소득: int = 0               # 공적연금은 받은 금액 전부, 사적연금은 연금소득 (50% 평가)
    기타소득금액: int = 0
    재산입력: bool = False          # --property-base 를 넣었는지 (0 도 입력으로 본다)
    재산과세표준: int = 0           # 지역가입자: 세대가 가진 토지·건축물·주택 등 재산세 과세표준 합계 (원)
    임차평가액: int = 0             # 지역가입자: 임차주택 보증금·월세를 시행규칙 기준으로 평가한 금액 (원, 공단 고지서 참고)


LAWDIR = RULES_DIR.parent / "law" / "국민건강보험법시행령"


def property_table(on: str):
    """(등급표 [(상한 만원 또는 None, 등급, 점수)], 점수당 금액, 판 이름) — on(YYYY-MM-DD)에 시행 중인 시행령 판의 별표 4와 제44조②."""
    import re
    mains = sorted(p for p in LAWDIR.glob("*.md") if not p.stem.endswith(("_부칙", "_별표")) and p.stem[:10] <= on)
    if not mains:
        raise SystemExit(f"{on}에 시행 중인 국민건강보험법 시행령 판이 저장돼 있지 않습니다.")
    main = mains[-1]
    m_ = re.search(r"재산보험료부과점수당 금액은 ([\d.]+)원", main.read_text(encoding="utf-8"))
    tabs = sorted(p for p in LAWDIR.glob("*_별표.md") if p.stem[:10] <= on)
    text = tabs[-1].read_text(encoding="utf-8")
    seg = text[text.index("[별표 4]"):]
    seg = seg[:seg.index("[별표 5]")] if "[별표 5]" in seg else seg
    rows = []
    for line in seg.splitlines():
        for g, rng, pt in re.findall(r"[│┃]\s*(\d+)\s*│([^│┃]+?)│\s*([\d,]+)\s*(?=[┃│])", line):
            up = re.search(r"([\d,]+)\s*이하", rng)
            rows.append((int(up.group(1).replace(",", "")) if up else None, int(g), int(pt.replace(",", ""))))
    rows.sort(key=lambda x: x[1])
    if not m_ or len(rows) < 50:
        raise SystemExit("별표 4 점수표나 제44조② 점수당 금액을 법령 원문에서 읽지 못했습니다 — 공단 확인.")
    return rows, float(m_.group(1)), f"{main.stem} / {tabs[-1].stem}"


def property_points(amount_won: int, on: str) -> tuple[int, int, float, str, int]:
    """(점수, 등급, 점수당 금액, 판, 공제 후 금액 만원). 공제 후 금액이 0 이하면 점수 0."""
    rows, per, ver = property_table(on)
    net = (amount_won - 100_000_000) // 10_000
    if net <= 0:
        return 0, 0, per, ver, max(net, 0)
    for up, g, pt in rows:
        if up is None or net <= up:
            return pt, g, per, ver, net
    return rows[-1][2], rows[-1][1], per, ver, net


def _rule(year: int, key: str = "건강보험") -> dict | None:
    p = RULES_DIR / f"{year}.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8")).get(key)


def rule_for(year: int, key: str = "건강보험") -> tuple[dict, bool]:
    """(부과연도 year 의 규칙, 추정 여부). 그 해 규칙이 없으면 가장 가까운 이전 연도 값을 쓰고 추정으로 표시한다."""
    H = _rule(year, key)
    if H:
        return H, False
    have = sorted(int(p.stem) for p in RULES_DIR.glob("*.json") if _rule(int(p.stem), key))
    prior = [y for y in have if y < year]
    if not prior:
        raise SystemExit(f"{year}년에 적용되는 {key} 규칙이 없습니다 (있는 연도: {', '.join(map(str, have))}).")
    return _rule(prior[-1], key), True


def source_year(year: int) -> int:
    """부과연도 year 계산에 실제로 쓰는 규칙 파일의 연도 (없으면 가장 가까운 이전 연도)."""
    return rule_for(year)[0]["부과연도"]


def _assess(inp: HealthInsuranceInput, H: dict) -> tuple[int, float, str, int]:
    """(합산 소득, 평가 후 연 소득, 산식, 합산하지 않은 금융소득)"""
    E = H["평가비율"]
    fin = inp.금융소득 if inp.금융소득 > H["금융소득_미합산_이하"] else 0
    full = inp.사업소득금액 + fin + inp.기타소득금액
    half = inp.근로소득 + inp.연금소득
    total = full + half
    if inp.가입자 == "직장":
        base = max(total - H["직장가입자_보수외소득_공제"], 0)
        # 시행규칙 제44조②: 공제 후 금액을 소득 종류별 비율로 나눈 뒤 평가
        assessed = base * ((full * E["이자_배당_사업_기타"] + half * E["근로_연금"]) / total) if total else 0.0
        f = (f"(보수 외 소득 {m(total)} − {m(H['직장가입자_보수외소득_공제'])}) = {m(base)}"
             + (f" → 근로·연금 비중 {pct(round(half / total, 4))}은 {pct(E['근로_연금'])} 평가" if half and total else ""))
    else:
        assessed = full * E["이자_배당_사업_기타"] + half * E["근로_연금"]
        f = f"사업·금융·기타 {m(full)} × {pct(E['이자_배당_사업_기타'])}" + (f" + 근로·연금 {m(half)} × {pct(E['근로_연금'])}" if half else "")
    return total, assessed, f, inp.금융소득 - fin


def ltc_ratio(H: dict, month: str) -> tuple[float, str]:
    """(건강보험료율 대비 장기요양보험료율의 비율, 산식). month = 그 기간의 첫 달 'YYYY-MM'.
    2026년 11월분부터 비율을 소수점 다섯째 자리에서 반올림한다 (노인장기요양보험법 제9조①, 부칙 제21690호 제3조)."""
    ratio = H["장기요양보험료율"] / H["보험료율"]
    f = f"({pct(H['장기요양보험료율'])} ÷ {pct(H['보험료율'])})"
    rd = H.get("장기요양_비율_반올림")
    if rd and month >= rd["적용시작월"]:
        ratio = round(ratio, rd["소수자리"])
        f = f"{ratio:.{rd['소수자리']}f} {f} 소수점 다섯째 자리에서 반올림"
    return ratio, f


def _monthly(inp: HealthInsuranceInput, H: dict, month: str) -> tuple[int, int, str, str]:
    """(월 건강보험료, 월 장기요양보험료, 산식, 장기요양 산식)"""
    _, assessed, _, _ = _assess(inp, H)
    monthly_income = assessed / 12
    rate = H["보험료율"]
    if inp.가입자 == "지역" and monthly_income <= H["지역가입자_하한적용_소득월액_이하"]:
        prem = H["월보험료_하한_지역가입자"]
        f = f"소득월액 {m(won(monthly_income))} ≤ {m(H['지역가입자_하한적용_소득월액_이하'])} → 하한액 {m(prem)}"
    else:
        prem = won(monthly_income * rate)
        f = f"소득월액 {m(won(monthly_income))} × {pct(rate)}"
        if prem > H["월보험료_상한_소득월액_지역"]:
            prem = H["월보험료_상한_소득월액_지역"]
            f += f" → 상한액 {m(prem)}"
        elif inp.가입자 == "지역" and prem < H["월보험료_하한_지역가입자"]:
            # 월별 보험료액 자체의 하한 (법 제69조⑥, 시행령 제32조2호나목) — 소득월액이 기준을 조금 넘어도 하한액보다 적게 내지 않는다
            f += f" = {m(prem)} → 하한액 {m(H['월보험료_하한_지역가입자'])} (월별 보험료액 하한, 시행령 제32조2호나목)"
            prem = H["월보험료_하한_지역가입자"]
    ratio, f_ltc = ltc_ratio(H, month)
    ltc = won(prem * ratio)
    return prem, ltc, f, f_ltc


def calculate(inp: HealthInsuranceInput) -> Result:
    if inp.가입자 not in KINDS:
        raise SystemExit(f"가입자는 {'/'.join(KINDS)} 중 하나입니다.")
    N = inp.소득귀속연도
    y1, y2 = N + 1, N + 2
    (H1, est1), (H2, est2) = rule_for(y1), rule_for(y2)
    who = "지역가입자 소득 보험료" if inp.가입자 == "지역" else "직장가입자 보수 외 소득월액보험료"
    r = Result(f"{N}년 귀속 소득에 대한 건강보험료 추정 — {who} ({y1}년 11월 ~ {y2}년 10월 부과분)")

    total, assessed, f, fin_excluded = _assess(inp, H1)
    r.add("합산 소득 (연)", total,
          f"사업소득금액 {m(inp.사업소득금액)} + 금융 {m(inp.금융소득 - fin_excluded)} + 기타 {m(inp.기타소득금액)} + 근로 {m(inp.근로소득)} + 연금 {m(inp.연금소득)}",
          "국민건강보험법 시행령 제41조①, 시행규칙 제44조①", key="합산소득")
    if fin_excluded:
        r.notes.append(f"금융소득 {m(fin_excluded)}은 연 {m(H1['금융소득_미합산_이하'])} 이하라 합산하지 않았습니다 (시행규칙 제44조① 단서).")
    if inp.가입자 == "직장" and total <= H1["직장가입자_보수외소득_공제"]:
        r.add("보수 외 소득월액보험료", 0, f"보수 외 소득 {m(total)} ≤ {m(H1['직장가입자_보수외소득_공제'])} → 부과하지 않음",
              "국민건강보험법 제71조①, 시행령 제41조④", key="연보험료")
        r.values.update(월건강보험료_1=0, 월건강보험료_2=0, 월장기요양_1=0, 월장기요양_2=0)
        r.notes.append("보수(월급)에 대한 보수월액보험료는 회사와 절반씩 따로 냅니다 (국민건강보험법 제76조①). 여기서는 계산하지 않습니다.")
        _common_notes(r, inp, est1 or est2)
        return r
    r.add("평가 후 소득 (연)", won(assessed), f, "국민건강보험법 제71조, 시행규칙 제44조②·③", key="평가소득")

    grand = 0
    for i, (label, months, H, est, yy, first) in enumerate(((f"{y1}년 11~12월", 2, H1, est1, y1, f"{y1}-11"),
                                                            (f"{y2}년 1~10월", 10, H2, est2, y2, f"{y2}-01")), 1):
        prem, ltc, f2, f_ltc = _monthly(inp, H, first)
        tag = " (요율 미정 → 추정)" if est else ""
        r.add(f"{label} 월 건강보험료{tag}", prem, f2, f"국민건강보험법 시행령 제44조① ({H['부과연도']}년 부과분 요율), 시행규칙 제44조③", key=f"월건강보험료_{i}")
        r.add(f"{label} 월 장기요양보험료{tag}", ltc, f"{m(prem)} × {f_ltc}",
              "노인장기요양보험법 제9조①, 시행령 제4조", key=f"월장기요양_{i}")
        sub = (prem + ltc) * months
        r.add(f"{label} 소계", sub, f"({m(prem)} + {m(ltc)}) × {months}개월", "", key=f"소계_{i}")
        grand += sub
        if est:
            r.warnings.append(f"{yy}년 부과분 보험료율·상한·하한은 아직 규칙에 없어 {H['부과연도']}년 값으로 추정했습니다. 보험료율은 보통 전년도 말에 시행령 개정으로 정해집니다.")
        elif not H.get("상하한_고시_원문보유", True) and (prem in (H["월보험료_하한_지역가입자"], H["월보험료_상한_소득월액_지역"])):
            r.notes.append(f"{yy}년 상한·하한 금액은 {H['상하한_고시']} 기준이며, 그 판의 고시 원문은 저장소에 없습니다 (법제처 행정규칙 연혁에서 확인한 값).")
    r.add("12개월 합계 (소득분, 건강 + 장기요양)" if inp.가입자 == "지역" and (inp.재산과세표준 or inp.임차평가액) else "12개월 합계 (건강 + 장기요양)", grand, "두 기간 소계의 합", "국민건강보험법 시행령 제41조③ (소득 자료 반영시기)", key="연보험료")
    if inp.가입자 == "지역" and (inp.재산과세표준 or inp.임차평가액):
        base = inp.재산과세표준 + inp.임차평가액
        y1 = inp.소득귀속연도 + 1
        pts, grade, per, ver, net = property_points(base, f"{y1}-11-01")
        pprem = won(pts * per)
        cap_m = H1["월보험료_상한_소득월액_지역"]
        inc_m = r.values.get("월건강보험료_1") or 0
        if inc_m + pprem > cap_m:
            r.notes.append(f"지역가입자 월별 보험료액(소득분 + 재산분) 상한 {m(cap_m)} 적용 — 재산 보험료를 {m(pprem)} → {m(max(cap_m - inc_m, 0))}로 줄였습니다 "
                           "(국민건강보험법 제69조⑥, 시행령 제32조1호나목).")
            pprem = max(cap_m - inc_m, 0)
        ratio, f_ltc = ltc_ratio(H1, f"{y1}-11")
        pltc = won(pprem * ratio)
        r.add("재산 보험료 부과점수", pts, f"(재산세 과세표준 {m(inp.재산과세표준)}" + (f" + 임차 평가액 {m(inp.임차평가액)}" if inp.임차평가액 else "")
              + f" − 1억원) = {net:,}만원 → {grade}등급" if pts else "공제 후 금액 0 이하 → 점수 없음", "국민건강보험법 시행령 제42조①, 별표 4", key="재산점수")
        r.add("월 재산 보험료 (건강)", pprem, f"{pts}점 × {per:g}원", "국민건강보험법 시행령 제44조②", key="월재산보험료")
        r.add("월 재산 보험료 (장기요양)", pltc, f"{m(pprem)} × {f_ltc}", "노인장기요양보험법 제9조①", key="월재산장기요양")
        total_m = (r.values.get("월건강보험료_1") or 0) + (r.values.get("월장기요양_1") or 0) + pprem + pltc
        r.add(f"{y1}년 11월분 월 합계 (소득 + 재산, 건강 + 장기요양)", total_m, "", "", key="월합계_재산포함")
        r.notes.append(f"재산 보험료는 {ver} 판의 별표 4 점수표와 제44조② 점수당 금액({per:g}원)으로 계산했습니다. 재산 보험료는 매년 11월 재산세 과세표준 자료로 다시 정합니다. "
                       "주택담보대출·전세대출 공제(시행령 제42조의2), 전월세 평가(--lease-eval 에 공단 평가액), 세대원 재산 합산은 입력한 대로만 반영합니다. 자동차는 2024년 2월부터 부과하지 않습니다(시행령 제42조①에 없음).")

    if inp.가입자 == "직장":
        r.notes.append("보수 외 소득월액보험료는 직장가입자 본인이 전액 부담합니다 (국민건강보험법 제76조②). 보수(월급)에 대한 보수월액보험료는 별도입니다.")
    _common_notes(r, inp, est1 or est2)
    return r


def _common_notes(r: Result, inp: HealthInsuranceInput, estimated: bool) -> None:
    if inp.가입자 == "지역":
        if not (inp.재산과세표준 or inp.임차평가액) and inp.재산입력:
            r.notes.append("재산세 과세표준을 0으로 넣어 재산 보험료는 없습니다(전월세는 --lease-eval). 세대원 재산이 있으면 세대 합계로 넣으세요.")
        elif not (inp.재산과세표준 or inp.임차평가액):
            r.warnings.append("소득분만 계산한 추정입니다. 지역가입자는 재산 보험료가 따로 더해지고(국민건강보험법 제69조⑤2호, 제72조) 세대 단위로 합산하므로 실제 고지액은 이보다 많을 수 있습니다 — 재산이 있으면 --property-base <세대 재산세 과세표준 합계>.")
        r.notes.append("반영 시기: N년 소득은 N+1년 11월~N+2년 10월 보험료에 씁니다. N+2년 1~10월분은 그 부과연도의 전전년도 소득이라 같은 N년 소득입니다(시행령 제41조③).")
    r.warnings.append("정확한 보험료는 국민건강보험공단(☎ 1577-1000, nhis.or.kr)에서 확인하세요. 원 단위 끝수 처리, 경감·감면은 반영하지 않았습니다.")
    if inp.사업소득금액 < 0:
        r.warnings.append("사업소득금액이 결손입니다. 결손일 때 소득 자료를 어떻게 반영하는지는 법령에 없고 공단 정관에 맡겨져 있습니다 (시행령 제41조⑤) → 확인 필요.")
    if inp.연금소득:
        r.notes.append("연금소득은 반영 시기가 다릅니다: 1~10월 보험료에도 부과연도의 전년도 자료를 씁니다 (시행령 제41조③1호 단서). 여기서는 입력한 연금소득을 두 기간에 그대로 적용했습니다.")
    r.notes.append("소득이 줄었거나 폐업했다면 증빙을 내고 소득월액 조정을 신청할 수 있고, 나중에 확정 소득으로 정산합니다 (시행령 제41조의2).")
    r.notes.append("사업소득금액은 종합소득세 계산의 사업소득금액(총수입금액 − 필요경비)입니다. 이월결손금·소득공제를 빼기 전 금액입니다 (시행규칙 제44조①3호, 소득세법 제19조②).")
