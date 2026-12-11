"""조세특례제한법 세액감면 (개인사업자): 중소기업 특별세액감면(제7조), 창업중소기업 감면(제6조), 최저한세(제132조②).

가정: 사업소득이 종합소득의 전부이고 사업장이 하나다 (감면 대상 소득 비율 = 1). 감면 업종 해당 여부와 소기업·수도권 여부는
입력으로 받는다 — 법령 업종 목록(제7조①1호, 제6조③)과 KSIC 대응은 자동 판정하지 않는다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .common import Result, m, pct, progressive, won


@dataclass
class Relief:
    종류: str = ""                     # "" | "중소기업특별" | "창업" | "둘다" (둘 다 계산해 유리한 것 선택, 제127조⑤)
    감면업종: bool = False              # 제7조①1호(또는 제6조③) 업종 해당 — 사용자가 원문으로 확인
    소기업: bool | None = None          # None 이면 매출액·KSIC 로 판정 (small_enterprise)
    ksic: str = ""                     # 주된 업종 KSIC 코드 (소기업 판정용, 예: J62)
    감면대상비율: float | None = None   # 사업소득 중 감면 대상 사업에서 생긴 소득의 비율 (겸업 시, 0~1)
    수도권: bool = True                 # 사업장이 수도권(서울·인천·경기)
    도매업등: bool = False              # 도매 및 소매업, 의료업 (제7조①2호가목)
    통관대리업: bool = False
    상시근로자감소: float = 0           # 직전 과세연도 대비 감소 인원 (한도 차감, 상시근로자 수는 소수로 계산된다)
    십년이상_성실사업자: bool = False    # 제7조② 요건 3가지 모두 충족 (110%)
    # 창업중소기업 (제6조)
    창업연도: int = 0
    최초소득연도: int = 0              # 창업 후 최초로 소득이 발생한 과세연도 (감면기간 기산)
    청년: bool = False                  # 시행령 제5조① (창업 당시 15~34세, 병역기간 최대 6년 차감)
    창업지역: str = ""                  # 수도권과밀억제권역 | 수도권_그외 | 수도권_인구감소지역 | 수도권외
    신성장서비스업: bool = False        # 제6조⑤ 신성장 서비스업을 주된 사업으로 (시행령 제5조⑫)
    # 창업벤처중소기업 (제6조②)
    벤처확인연도: int = 0               # 벤처기업 확인일이 속하는 연도
    벤처_최초소득연도: int = 0          # 확인일 이후 최초로 소득이 발생한 과세연도 (기본: max(확인연도, 최초소득연도))
    # 고용증가 추가감면 (제6조⑦) — 상시근로자 수는 시행령 제23조⑩~⑬ 방식으로 계산한 값 (0.01 단위)
    상시근로자_해당: float | None = None
    상시근로자_직전: float | None = None
    최소고용_업종: str = ""             # 광업_제조업_건설업_물류산업 | 그외 (시행령 제5조⑭)
    감면배제: tuple = ()                # 제128조④: account | cash-receipt | card-refusal


def small_enterprise(R: dict, ksic: str, revenue: int) -> tuple[bool | None, str]:
    """중소기업기본법 시행령 별표 3 (조특령 제6조④ 준용): (소기업 여부, 근거). 판정 불가면 None."""
    T = R["소기업_기준"]
    code = ksic.upper().replace(" ", "")
    best = None
    for row in T["표"]:
        keys = [k.strip() for k in row["분류기호"].split("(")[0].split(",")]
        excl = [x.strip() for x in (row["분류기호"].split("(")[1].rstrip(")").replace("제외", "").split(",") if "(" in row["분류기호"] else [])]
        for k in keys:
            if code.startswith(k) and not any(code.startswith(e) for e in excl if e):
                if best is None or len(k) > len(best[0]):
                    best = (k, row)
    if not best:
        return None, f"KSIC {ksic}에 맞는 별표 3 업종을 찾지 못했습니다 (대분류 문자를 붙여 G47, J62처럼 넣으세요)"
    row = best[1]
    ok = revenue <= row["매출액_이하"]
    return ok, f"{row['업종']}({row['분류기호']}) 기준 {m(row['매출액_이하'])} {'이하' if ok else '초과'} — {T['근거']}"


def _sme(R: dict, rel: Relief, calc: int, r: Result, share: float = 1.0, income: int | None = None) -> int:
    S = R["중소기업특별세액감면"]
    if not rel.감면업종:
        r.warnings.append("중소기업특별세액감면: 감면 업종(조특법 제7조①1호) 해당 여부를 확인하지 않아 적용하지 않았습니다. 해당하면 --relief-industry.")
        return 0
    if rel.소기업 is None:
        r.warnings.append("소기업 여부를 알 수 없어 중소기업특별세액감면을 적용하지 않았습니다 (--small-enterprise 또는 --ksic).")
        return 0
    B = S["감면비율"]
    # KSIC가 도매 및 소매업(G, 45~47)·보건업(Q86)이면 '도매업등' 비율 (제7조①2호가목) — 낮은 쪽 비율이라 빠뜨리면 감면이 과다해진다
    code = rel.ksic.upper().replace(" ", "")
    sec, num = (code[:1], code[1:]) if code[:1].isalpha() else ("", code)
    trade = sec == "G" or num[:2] in ("45", "46", "47")
    medical = num[:2] == "86" or (sec == "Q" and not num)
    wholesale = rel.도매업등 or trade or medical
    if wholesale and not rel.도매업등:
        r.notes.append(f"KSIC {rel.ksic}은 {'도매 및 소매업' if trade else '보건업(의료업)'}이라 '도매업등' 감면비율을 적용했습니다 (조세특례제한법 제7조①2호가목)."
                       + ("" if trade else " 의료업은 의료기관 운영 사업만 감면 업종이고 의원·치과의원·한의원은 수입·소득 요건이 따로 있습니다 (제7조①1호러목) — 확인 필요."))
    if rel.소기업:
        key = "소기업_도매업등" if wholesale else ("소기업_수도권_그외업종" if rel.수도권 else "소기업_수도권외_그외업종")
    else:
        key = ("중기업_수도권외_도매업등" if wholesale else "중기업_수도권외_그외업종") if not rel.수도권 else ""
    if not key:
        r.notes.append("중기업이 수도권에서 도매업등 외 업종을 경영하면 감면 비율이 없습니다 (일반 서적 출판업만 10%, 제7조①2호마목 — 미반영).")
        return 0
    rate = B[key]
    why = [f"{key} {pct(rate)}"]
    if rel.통관대리업 and key in ("소기업_수도권_그외업종", "소기업_수도권외_그외업종", "중기업_수도권외_그외업종"):
        rate *= S["통관대리업_비율"]; why.append(f"통관대리업 × {S['통관대리업_비율']}")
    if rel.십년이상_성실사업자:
        lim = S.get("가산_종합소득금액_이하")
        if lim is not None and income is not None and income > lim:
            r.warnings.append(f"10년 이상·성실사업자 110% 가산은 해당 과세연도 종합소득금액이 {m(lim)} 이하여야 합니다 (조세특례제한법 제7조②2호) — "
                              f"종합소득금액 {m(income)}이라 가산하지 않았습니다.")
        else:
            rate *= S["가산_비율"]; why.append(f"10년 이상·성실사업자 × {S['가산_비율']}")
    amt = won(calc * rate)
    cap = max(int(S["한도"] - rel.상시근로자감소 * S["한도_상시근로자감소_1명당차감"]), 0)
    capped = amt * share > cap
    if capped:
        r.notes.append(f"중소기업특별세액감면 한도 {m(cap)} 적용 (1억원 − 감소 인원 {rel.상시근로자감소:g}명 × 500만원)."
                       + (" 한도는 감면 대상 사업소득분 세액에 감면 비율을 곱한 금액에 겁니다(제7조①) — 아래 안분 뒤 금액이 한도와 같아지도록 맞췄습니다." if share < 1 else ""))
        amt = cap if share >= 1 else math.ceil(cap / share)
    r.add("세액감면: 중소기업 특별세액감면", amt, f"산출세액 {m(calc)} × {' × '.join(why)}" + (f", 한도 {m(cap)}" + (" (안분 후 기준)" if share < 1 else "") if capped else ""), S["근거"])
    return amt


def _startup(R: dict, rel: Relief, calc: int, revenue: int, year: int, r: Result, share: float = 1.0) -> tuple[int, bool, int]:
    """제6조 감면: ①(⑤·⑥ 포함) 창업중소기업과 ② 창업벤처중소기업을 각각 계산해 큰 쪽.
    (감면세액 합계, 100% 감면 연도 여부, 그중 ⑦ 추가감면분 — 최저한세 제외, 제132조②4호나목)"""
    C = R["창업중소기업감면"]
    if not rel.창업연도:
        r.warnings.append("창업중소기업감면: 창업연도가 없어 적용하지 않았습니다.")
        return 0, False, 0
    if not rel.감면업종:
        r.warnings.append("창업중소기업감면: 감면 업종(조특법 제6조③) 해당 여부를 확인하지 않아 적용하지 않았습니다.")
        return 0, False, 0
    opts = []
    for label, fn in (("창업중소기업(제6조①)", _first), ("창업벤처중소기업(제6조②)", _venture)):
        tmp = Result("")
        amt, full, ex = fn(C, rel, calc, revenue, year, tmp, share)
        opts.append((amt, full, label, tmp, ex))
    amt, full, label, tmp, ex = max(opts, key=lambda o: o[0])
    other = [o for o in opts if o[3] is not tmp]
    r.steps += tmp.steps
    r.notes += tmp.notes
    r.warnings += tmp.warnings
    if amt and other[0][0]:
        r.notes.append(f"창업중소기업(①)과 창업벤처중소기업(②) 감면 요건을 모두 갖춰 큰 쪽({label}, {m(amt)}; 다른 쪽 {m(other[0][0])})을 골랐습니다 — "
                       "요건을 모두 갖추면 선택 가능(서면-2024-법인-1124), 제1항 감면기간 중 벤처 확인을 받으면 제1항의 남은 기간 동안 제2항 감면"
                       "(법인세과-1301, 서면-2015-소득-1065). 이전 연도에 어느 감면을 받았는지에 따라 기간이 달라지니 확인하세요.")
    elif not amt:
        r.notes += other[0][3].notes
        r.warnings += [w for w in other[0][3].warnings if w not in r.warnings]
    return amt, full, ex


def _cap(C: dict, amt: int, extra: tuple[int, str], since: int, r: Result, share: float = 1.0) -> tuple[int, tuple[int, str], bool]:
    """제6조⑬: 2025.1.1 이후 창업(벤처 확인)분부터 ①②④~⑦ 감면세액 합계 5억원 한도. 한도는 안분(share) 뒤 금액에 건다."""
    L = C.get("감면한도")
    capped = bool(L) and since >= int(L["적용_창업일_이후"][:4]) and (amt + extra[0]) * share > L["금액"]
    if capped:
        lim = L["금액"] if share >= 1 else math.ceil(L["금액"] / share)
        r.notes.append(f"창업중소기업 감면 한도 {m(L['금액'])} 적용 — {L['근거']}. 한도는 제6조①②④~⑦ 감면 합계에 대한 것이며, "
                       "이 계산은 ①②⑤⑥⑦ 감면만 넣었습니다 (에너지신기술 감면이 있으면 합쳐서 확인)."
                       + (" 아래 안분 뒤 금액이 한도와 같아지도록 맞췄습니다." if share < 1 else ""))
        if amt >= lim:
            amt, extra = lim, (0, extra[1] + f" → 한도 {m(L['금액'])} 초과로 0")
        else:
            extra = (lim - amt, extra[1] + f" → 한도 잔액 {m(lim - amt)}")
    return amt, extra, capped


def _growth_service(C: dict, year: int, start: int) -> tuple[float, str]:
    """제6조⑤ 신성장 서비스업: 최초로 세액을 감면받는 과세연도와 다음 2년 75%, 그 다음 2년 50%."""
    G = C["신성장서비스업_감면"]
    k = year - start
    rate = G["앞_3년_비율"] if k <= 2 else G["뒤_2년_비율"]
    return rate, f"신성장 서비스업 {start}년부터 {k + 1}년차 {pct(rate)} (제6조⑤)"


def _first(C: dict, rel: Relief, calc: int, revenue: int, year: int, r: Result, share: float = 1.0) -> tuple[int, bool, int]:
    """제6조① 창업중소기업 (⑤ 신성장 서비스업, ⑥ 소규모 포함)."""
    if not rel.최초소득연도:
        r.warnings.append("창업중소기업감면: 최초 소득 발생연도가 없어 제6조①을 적용하지 않았습니다.")
        return 0, False, 0
    if rel.최초소득연도 < rel.창업연도:
        r.warnings.append(f"창업중소기업감면: 최초 소득 발생연도({rel.최초소득연도}년)가 창업연도({rel.창업연도}년)보다 앞섭니다 — 입력을 확인하세요. 적용하지 않았습니다.")
        return 0, False, 0
    start = rel.최초소득연도
    if start > rel.창업연도 + 5:
        start = rel.창업연도 + 5
        r.notes.append(f"창업({rel.창업연도}년) 후 5년이 되는 날이 속하는 과세연도({start}년)까지 소득이 없었으므로 감면기간은 {start}년부터 셉니다 (조세특례제한법 제6조① 괄호). "
                       "5년이 되는 날은 사업 개시일로 정해지니 날짜로 확인하세요.")
    elif start == rel.창업연도 + 5:
        r.notes.append("창업 후 5년이 되는 날이 속하는 과세연도까지 소득이 없으면 그 과세연도부터 감면기간을 셉니다 (제6조① 괄호) — 사업 개시일로 확인하세요.")
    if rel.창업연도 > year or rel.최초소득연도 > year:
        r.warnings.append(f"창업중소기업감면: 창업연도({rel.창업연도}년)나 최초 소득 발생연도({rel.최초소득연도}년)가 계산하는 귀속연도({year}년)보다 뒤입니다 — 입력을 확인하세요. 적용하지 않았습니다.")
        return 0, False, 0
    if not (start <= year <= start + 4):
        r.notes.append(f"창업중소기업감면 기간({start}년부터 5개 과세연도) 밖입니다.")
        return 0, False, 0
    old = rel.창업연도 <= 2025
    area = rel.창업지역
    if not area:
        r.warnings.append("창업 지역(--startup-area)이 없어 " + ("수도권과밀억제권역 밖" if old else "수도권(과밀억제권역 밖·인구감소지역 아님)")
                          + " 창업으로 보고 계산했습니다 — 감면율이 지역에 따라 달라집니다. `python tools/region.py <주소>`로 확인해 넣으세요.")
    if old:
        key = "청년_수도권과밀억제권역" if (rel.청년 and area == "수도권과밀억제권역") else \
              "청년_수도권과밀억제권역외" if rel.청년 else \
              "일반_수도권과밀억제권역외" if area != "수도권과밀억제권역" else ""
        table = C["비율_2025년이전창업"]
    else:
        far = area in ("수도권외", "수도권_인구감소지역")
        key = ("청년_" if rel.청년 else "일반_") + ("수도권외_또는_수도권인구감소지역" if far else "수도권과밀억제권역" if area == "수도권과밀억제권역" else "수도권_그외")
        table = C["비율_2026년이후창업"]
    rate = table.get(key, 0.0)
    why = f"{'2025년 이전' if old else '2026년 이후'} 창업, {key or '해당 없음'} {pct(rate)}"
    para = "①"
    # 신성장 서비스업 (제6조⑤): 2024.12.31 이전 수도권과밀억제권역 외 창업, 청년창업 제외
    if rel.신성장서비스업 and not rel.청년 and area and area != "수도권과밀억제권역" \
            and rel.창업연도 <= int(C["신성장서비스업_감면"]["기한"][:4]):
        grate, gwhy = _growth_service(C, year, rel.최초소득연도)
        if grate > rate:
            rate, why, para = grate, gwhy, "⑤"
    # 소규모 창업 특례 (제6조⑥): 청년이 아니고 수입금액 기준 이하이면 그 비율 (① 및 ⑤에도 불구하고)
    if not rel.청년 and revenue <= C["소규모_수입금액_이하"]:
        st = C["소규모_비율_2025년이전창업"] if old else C["소규모_비율_2026년이후창업"]
        skey = ("수도권과밀억제권역" if area == "수도권과밀억제권역" else "수도권과밀억제권역외") if old else \
               ("수도권외_또는_수도권인구감소지역" if area in ("수도권외", "수도권_인구감소지역") else area if area == "수도권과밀억제권역" else "수도권_그외")
        srate = st.get(skey, 0.0)
        if srate > rate:
            rate, why, para = srate, f"소규모 창업(수입 {m(revenue)} ≤ {m(C['소규모_수입금액_이하'])}) {skey} {pct(srate)} (제6조⑥)", "⑥"
    if rate == 0:
        r.notes.append(f"창업중소기업감면: {why} — 감면 비율이 없습니다.")
        return 0, False, 0
    amt = won(calc * rate)
    extra = _employment_extra(C, rel, calc, rate, para, r, since=rel.창업연도, youth=rel.청년)
    amt, extra, capped = _cap(C, amt, extra, rel.창업연도, r, share)
    r.add("세액감면: 창업중소기업 감면", amt, f"산출세액 {m(calc)} × {why}" + (", 한도 적용" if capped and not extra[0] else ""), C["근거"])
    if extra[1]:
        r.add("세액감면: 창업중소기업 고용증가 추가감면", extra[0], extra[1], C["고용증가_추가감면"]["근거"])
    return amt + extra[0], rate >= 1.0, extra[0]


def _venture(C: dict, rel: Relief, calc: int, revenue: int, year: int, r: Result, share: float = 1.0) -> tuple[int, bool, int]:
    """제6조② 창업벤처중소기업 (⑤ 신성장 서비스업 포함)."""
    if not rel.벤처확인연도:
        return 0, False, 0
    V = C["창업벤처"]
    if rel.벤처확인연도 > int(V["확인기한"][:4]):
        r.notes.append(f"창업벤처중소기업감면: 벤처 확인 {rel.벤처확인연도}년은 확인기한({V['확인기한']}) 뒤입니다 (제6조②).")
        return 0, False, 0
    gap = rel.벤처확인연도 - rel.창업연도
    if gap < 0 or gap > V["창업후_확인_년"]:
        r.notes.append(f"창업벤처중소기업감면: 창업({rel.창업연도}년) 후 {V['창업후_확인_년']}년 이내 벤처 확인 요건에 맞지 않습니다 (제6조②).")
        return 0, False, 0
    if gap == V["창업후_확인_년"]:
        r.warnings.append(f"창업벤처중소기업감면: 창업 후 {V['창업후_확인_년']}년 이내 확인인지 창업일·확인일 날짜로 확인하세요 (연도만으로는 판정 불가).")
    start = rel.벤처_최초소득연도 or max(rel.벤처확인연도, rel.최초소득연도 or rel.벤처확인연도)
    if not (start <= year <= start + 4):
        r.notes.append(f"창업벤처중소기업감면 기간({start}년부터 5개 과세연도) 밖입니다.")
        return 0, False, 0
    rate, why, para = V["비율"], f"창업벤처중소기업(벤처 확인 {rel.벤처확인연도}년, 감면 {start}년부터) {pct(V['비율'])}", "②"
    if rel.신성장서비스업 and rel.벤처확인연도 <= int(C["신성장서비스업_감면"]["기한"][:4]):
        grate, gwhy = _growth_service(C, year, start)
        if grate > rate:
            rate, why, para = grate, gwhy + f", 창업벤처(확인 {rel.벤처확인연도}년)", "⑤"
    amt = won(calc * rate)
    extra = _employment_extra(C, rel, calc, rate, para, r, since=rel.벤처확인연도, youth=False, what="벤처 확인")
    amt, extra, capped = _cap(C, amt, extra, rel.벤처확인연도, r, share)
    r.add("세액감면: 창업벤처중소기업 감면", amt, f"산출세액 {m(calc)} × {why}" + (", 한도 적용" if capped and not extra[0] else ""), V["근거"])
    if extra[1]:
        r.add("세액감면: 창업벤처중소기업 고용증가 추가감면", extra[0], extra[1], C["고용증가_추가감면"]["근거"])
    r.warnings.append("창업벤처중소기업감면: 감면기간 중 벤처 확인이 취소되거나 유효기간이 끝나면(과세연도 종료일 현재 재확인 제외) "
                      "그 과세연도부터 적용하지 않습니다 (제6조②1·2호) — 확인서 유효기간을 확인하세요.")
    return amt + extra[0], False, extra[0]


def _employment_extra(C: dict, rel: Relief, calc: int, rate: float, para: str, r: Result, since: int, youth: bool, what: str = "창업") -> tuple[int, str]:
    """제6조⑦ 고용증가 추가감면: (금액, 산식 설명). 적용하지 않으면 (0, ""). since = 창업연도(①) 또는 벤처 확인연도(②)."""
    if rel.상시근로자_해당 is None:
        return 0, ""
    E = dict(C["고용증가_추가감면"])
    if "적용_창업일_이후" in E and since < int(E["적용_창업일_이후"][:4]):
        E.update(E["종전_창업분"])
        r.notes.append(f"고용증가 추가감면: {since}년 {what}이라 종전 제6조⑦을 적용합니다 — {E['종전_창업분']['근거']}.")
    if E["청년창업_제외"] and youth:
        r.notes.append("고용증가 추가감면: 종전 제6조⑦은 청년창업중소기업을 제외합니다 — 적용하지 않았습니다.")
        return 0, ""
    if E.get("수도권과밀억제권역외_창업만") and what == "창업" and rel.창업지역 == "수도권과밀억제권역":
        r.notes.append("고용증가 추가감면: 2024년 이전 창업분에 적용되는 종전 제6조⑦은 창업중소기업의 경우 수도권과밀억제권역 밖에서 창업한 기업만 대상입니다 — 적용하지 않았습니다.")
        return 0, ""
    if rate >= 1.0 and para in E["100퍼센트_배제항"]:
        r.notes.append(f"고용증가 추가감면: 제6조{para}에 따라 100% 감면받는 과세연도에는 적용하지 않습니다 (제6조⑦ 단서).")
        return 0, ""
    if not rel.최소고용_업종:
        r.warnings.append("고용증가 추가감면: 업종별최소고용인원 구분(--startup-staff-group)이 없어 적용하지 않았습니다 (시행령 제5조⑭).")
        return 0, ""
    mn = E["업종별최소고용인원"][rel.최소고용_업종]
    now, prev = rel.상시근로자_해당, rel.상시근로자_직전 or 0
    if now < mn:
        r.notes.append(f"고용증가 추가감면: 상시근로자 {now:g}명 < 업종별최소고용인원 {mn}명 — 적용하지 않습니다.")
        return 0, ""
    base = max(prev, mn)
    if now <= base:
        r.notes.append(f"고용증가 추가감면: 상시근로자 {now:g}명이 직전 기준 {base:g}명보다 크지 않습니다.")
        return 0, ""
    cap = E["75퍼센트감면연도_한도"] if (rate == 0.75 and para in E["75퍼센트한도_적용항"]) else E["추가감면율_한도"]
    unit = E["율_절사단위"]
    mult = E.get("산식_배수", 1)
    raw = (now - base) / base * mult
    x = min(math.floor(raw / unit + 1e-9) * unit, cap)
    if x <= 0:
        return 0, ""
    base_why = f"직전 {prev:g}명" + (f"(최소고용인원 {mn}명 미달 → {mn}명)" if prev < mn else "")
    r.notes.append("고용증가 추가감면 산식의 분모에도 업종별최소고용인원을 썼습니다 (제6조⑦ 본문 괄호의 정의를 산식에 적용한 해석 — 확인 필요). "
                   "추가감면을 받으면 같은 연도에 고용증대세액공제 등을 함께 받을 수 없습니다 (제127조④ 단서, 서면-2024-법인-0070).")
    return won(calc * x), (f"산출세액 {m(calc)} × ({now:g}명 − {base_why}) ÷ {base:g}명" + (f" × {mult:g} (종전 산식의 50/100)" if mult != 1 else "")
                           + f" = {raw:.4f} → {pct(x)} (한도 {pct(cap)}, 1% 미만 절사)")


LATE_RELIEF = ("기한 후 신고(국세기본법 제45조의3)를 하거나 무신고로 세무서가 결정하는 경우에는 조세특례제한법 제6조·제7조 감면을 적용하지 않습니다 "
               "(조세특례제한법 제128조②).")


def apply(R: dict, rel: Relief | None, calc: int, base: int, yellow: int, revenue: int, year: int, r: Result, late: bool = False,
          share: float = 1.0, income: int | None = None, bshare: float = 1.0) -> int:
    """산출세액에서 뺄 감면세액 (안분 전). base = 과세표준, yellow = 노란우산공제액(최저한세 기준 산출세액 복원용).
    share = 호출한 쪽이 뒤에 곱할 안분 비율(감면 대상 소득 비율) — 감면한도를 안분 뒤 금액에 걸기 위해 받는다. income = 종합소득금액."""
    if not rel or not rel.종류 or calc <= 0:
        return 0
    if late:
        r.warnings.append(LATE_RELIEF + " 기한 후 신고라 세액감면을 넣지 않았습니다 — 법정신고기한 안에 신고하면 받을 수 있었던 감면입니다.")
        r.add("세액감면 (기한 후 신고 — 적용 배제)", 0, "제6조·제7조 감면 배제", "조세특례제한법 제128조②")
        return 0
    if rel.감면배제:
        why = {"account": "사업용계좌를 신고하여야 할 사업자가 신고하지 않음 (제128조④1호)",
               "cash-receipt": "현금영수증가맹점으로 가입하여야 할 사업자가 가입하지 않음 (제128조④2호)",
               "card-refusal": "신용카드·현금영수증 거부 또는 사실과 다른 발급으로 신고금액 통보 — 3회 이상·합계 100만원 이상 또는 5회 이상 (제128조④3호, 시행령 제122조②)"}
        r.warnings.append("이 과세기간에는 제6조·제7조 감면을 적용하지 않았습니다: " + "; ".join(why[b] for b in rel.감면배제)
                          + ". 1·2호 의무 불이행에 정당한 사유가 있으면 배제하지 않습니다(같은 항 단서). 배제는 해당 과세기간·해당 사업장 단위입니다.")
        r.add("세액감면 (의무 불이행 — 적용 배제)", 0, ", ".join(rel.감면배제), "조세특례제한법 제128조④")
        return 0
    r.notes.append(LATE_RELIEF + " 그 경우 --late-filing 을 붙여 계산하세요. 사업용계좌 신고·현금영수증가맹점 가입 의무가 있는데 이행하지 않은 "
                   "과세기간도 감면이 배제됩니다 (같은 조 ④, 정당한 사유가 있으면 제외 — --relief-bar).")
    r.notes.append("수정신고를 해도 감면은 원칙적으로 유지됩니다. 다만 세무서가 경정하거나 경정할 것을 미리 알고 수정신고한 경우에는 "
                   "'부정과소신고과세표준'(국세기본법 제47조의3②1호 준용)에 해당하는 금액에 감면을 적용하지 않습니다 (조세특례제한법 제128조③, 시행령 제122조①). "
                   "그 금액에 대한 감면을 어떻게 나누어 빼는지 산식은 법령에 없어 이 도구는 계산하지 않습니다 — 해당하면 세무사 확인이 필요합니다.")
    if rel.소기업 is None and rel.ksic and rel.종류 in ("중소기업특별", "둘다"):
        ok, why = small_enterprise(R, rel.ksic, revenue)
        rel.소기업 = ok
        r.notes.append(f"소기업 판정: {'소기업' if ok else '중기업' if ok is False else '판정 불가'} — {why}")
    share = share if 0 < share <= 1 else 1.0
    sme = _sme(R, rel, calc, r, share, income) if rel.종류 in ("중소기업특별", "둘다") else 0
    stp, full, extra7 = _startup(R, rel, calc, revenue, year, r, share) if rel.종류 in ("창업", "둘다") else (0, False, 0)
    if sme and stp:
        keep = "창업" if stp >= sme else "중소기업특별"
        r.notes.append(f"제6조와 제7조는 같은 과세연도에 하나만 적용됩니다 (조특법 제127조⑤) → 큰 쪽({keep}) 선택.")
        if keep == "창업":
            sme = 0
        else:
            stp, full, extra7 = 0, False, 0
        drop = "세액감면: 중소기업 특별세액감면" if keep == "창업" else "세액감면: 창업"
        r.steps = [s for s in r.steps if not s.항목.startswith(drop)]
    relief = sme + stp
    if not relief:
        return 0
    # 최저한세 (제132조②): 100% 감면 연도는 제외
    if full:
        r.notes.append("창업중소기업 100% 감면 과세연도는 최저한세를 적용하지 않습니다 (조특법 제132조②4호가목).")
        return relief
    M = R["최저한세_사업소득"]
    ref, _ = progressive(base + yellow, R["종합소득세율"]["구간"])   # 노란우산공제(제86조의3) 전 산출세액
    b = bshare if 0 < bshare < 1 else 1.0           # 사업소득금액 ÷ 종합소득금액 — 최저한세는 '사업소득에 대한' 세액끼리 비교한다
    ref, calc_b = won(ref * b), won(calc * b)
    cut = M["구간"][0]["산출세액_이하"]
    mintax = won(min(ref, cut) * M["구간"][0]["비율"] + max(ref - cut, 0) * M["구간"][1]["비율"])
    extra7 = extra7 if stp else 0
    subject = relief - extra7                       # 제6조⑦ 추가감면분은 최저한세 대상이 아니다 (제132조②4호나목)
    after = calc_b - won(subject * share)           # 안분 뒤 실제로 빠지는 감면세액 기준
    if b < 1:
        r.notes.append(f"다른 종합소득이 있어 최저한세는 사업소득분으로 비교했습니다: 사업소득에 대한 산출세액 = 종합소득 산출세액 × 사업소득금액 ÷ 종합소득금액 "
                       f"(비율 {b:.4f}) — 조세특례제한법 제132조② '사업소득에 대한 산출세액', 조특법 집행기준 132-126-4(현행 기준).")
    if after < mintax:
        allowed = min(subject, math.ceil(max(calc_b - mintax, 0) / share))
        r.add("최저한세 조정 (감면 축소)", -(subject - allowed),
              f"감면 후 사업소득분 세액 {m(after)} < 최저한세액 {m(mintax)} (= 기준 산출세액 {m(ref)} 의 {pct(M['구간'][0]['비율'])}/{pct(M['구간'][1]['비율'])})"
              + (f" — 고용증가 추가감면 {m(extra7)}은 최저한세 대상이 아니라 빼고 비교" if extra7 else ""), M["근거"])
        subject = allowed
        r.notes.append("최저한세에 걸린 과세연도에는 조세특례제한법상 세액공제(전자신고세액공제 제104조의8, 통합고용세액공제 제29조의8 등)도 최저한세 대상이라 더 공제되지 않습니다"
                       "(제132조②3호) — 이 계산은 감면만 줄였으니, 그런 공제를 함께 넣었다면 그만큼 세액이 적게 나옵니다(확인 필요). 통합고용세액공제는 이월됩니다(제144조).")
    else:
        r.notes.append(f"최저한세액 {m(mintax)} (기준 산출세액 {m(ref)}) 이상이라 감면 전액 적용 ({M['근거']})."
                       + (f" 고용증가 추가감면 {m(extra7)}은 최저한세 대상이 아닙니다(제132조②4호나목)." if extra7 else ""))
    return min(subject + extra7, calc)
