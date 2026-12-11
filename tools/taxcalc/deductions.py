"""종합소득세 소득공제·세액공제 (개인사업자·프리랜서가 흔히 쓰는 항목).

소득공제: 인적공제(기본·추가), 연금보험료공제, 노란우산공제
세액공제: 자녀, 연금계좌, 표준, 기장, 혼인, 전자신고 + 그 밖의 확인된 세액공제(입력값)
한도: 소득세법 제51조④(인적공제), 제61조②③(세액공제 합계 ≤ 산출세액, 초과 시 연금계좌부터 제외)

범위 밖(입력값으로만 반영): 기부금·의료비 등 특별세액공제(성실사업자), 중소기업특별세액감면·창업감면 등 조특법 감면.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .common import Result, m, pct, rules, won


@dataclass
class Dependent:
    """부양가족 한 명 (요건 판정용). 소득금액은 연간 소득금액 합계, 근로소득만 있으면 총급여를 근로소득총급여에."""
    관계: str                              # 배우자 | 직계존속 | 직계비속 | 형제자매 | 수급자 | 위탁아동
    나이: int = 0                          # 과세기간 종료일 현재 만 나이 (과세기간 중 해당 나이였으면 그 나이)
    소득금액: int = 0
    근로소득총급여: int | None = None      # 근로소득만 있는 경우의 총급여 (소득금액 대신 판정)
    장애인: bool = False
    동거: bool = True                      # 주민등록상 동거 (직계비속·배우자는 불문, 직계존속은 별거 허용)
    이름: str = ""


def judge_dependents(R: dict, deps: list, r) -> tuple[int, int, int]:
    """부양가족 요건 판정 → (기본공제 인원(본인 제외), 경로우대 인원, 장애인 인원). 탈락 사유는 notes에."""
    Q = R["인적공제_요건"]
    A = Q["나이"]
    basic = elderly = disabled = 0
    for d in deps:
        label = d.이름 or d.관계
        why = []
        if d.관계 not in Q["관계"]:
            why.append(f"관계 '{d.관계}'는 공제 대상 아님 ({'/'.join(Q['관계'])})")
        if d.근로소득총급여 is not None and d.소득금액:
            # 근로소득과 다른 소득(퇴직·사업 등)이 함께 있으면 근로소득금액(총급여 − 근로소득공제)을 더해 소득금액 100만원 기준으로 본다 (집행기준 50-0-2 사례3)
            W = R["근로소득공제"]
            row = next(x for x in W["구간"] if x["총급여_이하"] is None or d.근로소득총급여 <= x["총급여_이하"])
            wded = min(int(row["기본"] + (d.근로소득총급여 - row["초과"]) * row["비율"]), W["한도"], d.근로소득총급여)
            total = d.근로소득총급여 - wded + d.소득금액
            if total > Q["소득금액_이하"]:
                why.append(f"소득금액 합계 {m(total)} (근로소득금액 {m(d.근로소득총급여 - wded)} + 그 밖의 소득금액 {m(d.소득금액)}) > {m(Q['소득금액_이하'])}")
        elif d.근로소득총급여 is not None:
            if d.근로소득총급여 > Q["근로소득만_총급여_이하"]:
                why.append(f"근로소득 총급여 {m(d.근로소득총급여)} > {m(Q['근로소득만_총급여_이하'])}")
        elif d.소득금액 > Q["소득금액_이하"]:
            why.append(f"소득금액 {m(d.소득금액)} > {m(Q['소득금액_이하'])}")
        if not d.장애인 and d.관계 != "배우자":
            if d.관계 == "직계존속" and d.나이 < A["직계존속_이상"]:
                why.append(f"직계존속 {d.나이}세 < {A['직계존속_이상']}세")
            elif d.관계 == "직계비속" and d.나이 > A["직계비속_이하"]:
                why.append(f"직계비속 {d.나이}세 > {A['직계비속_이하']}세")
            elif d.관계 == "형제자매" and A["형제자매_이하"] < d.나이 < A["형제자매_이상"]:
                why.append(f"형제자매 {d.나이}세 (20세 이하 또는 60세 이상만)")
        if d.관계 in ("형제자매", "수급자") and not d.동거:
            why.append("생계를 같이하지 않음 (주민등록 동거 요건)")
        if why:
            r.notes.append(f"인적공제 제외 — {label}: " + "; ".join(why) + f" ({Q['근거']})")
            continue
        basic += 1
        if d.나이 >= A["경로우대_이상"]:
            elderly += 1
        if d.장애인:
            disabled += 1
        r.notes.append(f"인적공제 대상 — {label}: {d.관계}, {d.나이}세" + (", 장애인" if d.장애인 else "") + (", 경로우대" if d.나이 >= A["경로우대_이상"] else ""))
    return basic, elderly, disabled


@dataclass
class Deductions:
    # 인적공제
    부양가족: list = field(default_factory=list)   # [Dependent] — 주면 아래 인원수를 요건 판정으로 대신 채운다
    기본공제인원: int = 1                 # 본인 포함 (소득세법 제50조)
    경로우대인원: int = 0                 # 기본공제대상자 중 70세 이상
    장애인인원: int = 0
    부녀자: bool = False                  # 종합소득금액 3천만원 이하 여성 요건 (제51조①3호)
    한부모: bool = False                  # 배우자 없고 기본공제대상 직계비속 있음 (부녀자와 중복 시 한부모)
    # 그 밖의 소득공제
    연금보험료: int = 0                   # 국민연금 등 본인 부담 납부액 (제51조의3)
    노란우산납부액: int = 0               # 소기업·소상공인 공제부금 (조특법 제86조의3)
    부동산임대소득금액: int = 0           # 사업소득금액 중 부동산임대업 소득금액 (노란우산 비율·한도에서 뺀다, 소득세법 제45조②)
    ISA전환금액: int = 0                  # ISA 만기 후 연금계좌로 옮긴 금액 (소득세법 제59조의3③④)
    ISA전환_직전적용액: int = 0           # 직전 과세기간과 걸쳐 납입한 경우 직전에 적용된 추가 한도
    사업자아님: bool = False              # 사업소득이 없는 거주자 (고향사랑 10만원 초과분: 필요경비가 아니라 세액공제)
    기타소득공제: int = 0                 # 확인된 그 밖의 소득공제 합계
    # 세액공제
    자녀수_8세이상: int = 0
    출산입양: list[int] = field(default_factory=list)  # 올해 출산·입양한 자녀의 순서 (예: [1] = 첫째)
    연금저축납입액: int = 0
    퇴직연금납입액: int = 0               # IRP 등
    표준세액공제: bool = True             # 사업자 표준세액공제 (성실사업자 의료비 등 공제를 신청하면 False)
    성실사업자: bool = False              # 표준세액공제 12만원 (시행령 요건 충족 시)
    기장세액공제: bool = False            # 간편장부대상자가 복식부기로 기장해 신고
    혼인신고: bool = False                # 해당 과세기간에 혼인신고 (2026-12-31까지, 1회)
    전자신고: bool = False                # 납세자가 직접 홈택스 전자신고
    기한후신고: bool = False              # 법정신고기한 뒤 신고 (국세기본법 제45조의3) — 전자신고세액공제·제6조·제7조 감면 배제
    고향사랑기부금: int = 0               # 해당 과세기간 기부액 (조특법 제58조) — 사업자는 10만원까지 세액공제, 초과분 필요경비
    기타세액공제: int = 0                 # 확인된 그 밖의 세액공제·감면 합계
    성실신고확인비용: int = 0             # 성실신고확인에 직접 쓴 비용 (조특법 제126조의6 — 60%, 한도 120만원)


def income_deductions(R: dict, d: Deductions, income: int, r: Result, business: int | None = None, business0: int | None = None) -> int:
    """소득공제 합계 (과세표준 계산용). income = 종합소득금액, business = 사업소득금액 (없으면 income과 같음)"""
    business = income if business is None else business
    if d.부양가족:
        b, e, dis = judge_dependents(R, d.부양가족, r)
        kids_age = R["자녀세액공제"]["대상_나이_이상"]
        kids = [x for x in d.부양가족 if x.관계 in ("직계비속", "위탁아동") and x.나이 >= kids_age
                and any(n.startswith(f"인적공제 대상 — {x.이름 or x.관계}") for n in r.notes)]
        if R["귀속연도"] in range(2026, 2030) and "2017년" in R["자녀세액공제"].get("경과규정", ""):
            k17 = [x for x in d.부양가족 if x.관계 in ("직계비속", "위탁아동") and x.나이 == R["귀속연도"] - 2017]
            if k17:
                r.warnings.append(f"{R['귀속연도'] - 2017}세 자녀(2017년생)가 있습니다. 부칙(법률 제21548호) 제2조③은 2017년 출생 자녀에게 단계 기준(②)을 적용하지 않는다고 정하는데, "
                                  "문언대로면 본문 13세 기준이 적용되어 2029년까지 공제 대상이 아닌 것으로 읽히고, 취지가 분명하지 않습니다 — 결론을 단정하지 말고 "
                                  "공제하는 경우와 하지 않는 경우를 함께 보이고 국세청(126)·서면질의로 확인을 안내하세요. 이 계산은 --children 에 넣은 대로 적용합니다.")
        if kids and not d.자녀수_8세이상:
            r.warnings.append(f"기본공제 대상 자녀 중 {kids_age}세 이상이 {len(kids)}명 있는데 자녀세액공제를 넣지 않았습니다. "
                              f"자녀세액공제는 --dependent 와 따로 --children {len(kids)} 로 넣습니다 (소득세법 제59조의2①).")
        own_e, own_d = min(d.경로우대인원, 1), min(d.장애인인원, 1)
        if own_e or own_d:
            r.notes.append("--dependent 와 함께 넣은 --elderly/--disabled 는 본인분 추가공제로 더했습니다 (부양가족분은 --dependent 의 나이·'장애' 표시로 판정, 소득세법 제51조①).")
        if d.경로우대인원 > 1 or d.장애인인원 > 1:
            r.warnings.append("--dependent 를 쓰면 --elderly/--disabled 는 본인분(각 1명)만 더합니다. 부양가족의 경로우대·장애인은 --dependent 에 나이와 '장애'로 넣으세요.")
        if d.자녀수_8세이상 > len(kids):
            r.warnings.append(f"--children {d.자녀수_8세이상}: --dependent 로 넣은 기본공제 대상 자녀 중 {kids_age}세 이상은 {len(kids)}명입니다. "
                              "자녀세액공제는 기본공제대상자인 자녀·손자녀만 대상입니다(소득세법 제59조의2①) — 입력을 확인하세요.")
        if any(x.관계 == "위탁아동" for x in d.부양가족):
            r.notes.append("위탁아동은 해당 과세기간에 6개월 이상 직접 양육한 「아동복지법」상 가정위탁 아동이어야 하고 나이 요건(보호기간 연장 포함)이 따로 있습니다 "
                           "(소득세법 제50조①3호마목, 시행령 제106조⑨) — 요건은 확인하지 않고 입력대로 적용했습니다(확인 필요).")
        d.기본공제인원, d.경로우대인원, d.장애인인원 = 1 + b, e + own_e, dis + own_d
    per = R["기본공제_1인당"]["값"]
    A = R["추가공제"]
    person = r.add("기본공제", d.기본공제인원 * per, f"{d.기본공제인원}명 × {m(per)}", R["기본공제_1인당"]["근거"])
    extra = []
    if d.경로우대인원:
        extra.append(("경로우대", d.경로우대인원 * A["경로우대_70세이상"], f"{d.경로우대인원}명 × {m(A['경로우대_70세이상'])}"))
    if d.장애인인원:
        extra.append(("장애인", d.장애인인원 * A["장애인"], f"{d.장애인인원}명 × {m(A['장애인'])}"))
    if d.한부모:
        if d.부양가족:
            kids_ok = [x for x in d.부양가족 if x.관계 in ("직계비속", "위탁아동") and any(n.startswith(f"인적공제 대상 — {x.이름 or x.관계}") for n in r.notes)]
            if any(x.관계 == "배우자" for x in d.부양가족):
                r.warnings.append("한부모공제는 배우자가 없는 사람만 받습니다(소득세법 제51조①6호) — --dependent 에 배우자가 있어 적용하지 않았습니다.")
                d.한부모 = False
            elif not kids_ok:
                r.warnings.append("한부모공제는 기본공제대상자인 직계비속·입양자가 있어야 합니다(소득세법 제51조①6호) — --dependent 에 공제 대상 자녀가 없어 적용하지 않았습니다.")
                d.한부모 = False
        else:
            r.notes.append("한부모공제 요건: 배우자가 없고 기본공제대상자인 직계비속·입양자가 있을 것 (소득세법 제51조①6호) — 입력한 대로 적용했습니다.")
    if d.한부모:
        extra.append(("한부모", A["한부모"], "연 " + m(A["한부모"])))
        if d.부녀자:
            r.notes.append("부녀자공제와 한부모공제에 모두 해당하면 한부모공제만 적용합니다 (소득세법 제51조① 단서).")
    elif d.부녀자:
        if income <= A["부녀자_종합소득금액_이하"]:
            extra.append(("부녀자", A["부녀자"], "연 " + m(A["부녀자"])))
            if d.부양가족 and d.기본공제인원 <= 1:
                r.warnings.append("부녀자공제는 배우자가 있는 여성이거나, 배우자가 없으면 기본공제대상 부양가족이 있는 세대주여야 합니다(소득세법 제51조①3호) — "
                                  "--dependent 에 공제 대상 가족이 없습니다. 배우자가 있지만 소득이 있어 기본공제 대상이 아닌 경우에는 그대로 받을 수 있습니다.")
            else:
                r.notes.append("부녀자공제 요건: 배우자가 있는 여성, 또는 배우자가 없고 기본공제대상 부양가족이 있는 세대주 (소득세법 제51조①3호) — 입력한 대로 적용했습니다.")
        else:
            r.warnings.append(f"종합소득금액 {m(income)}이 {m(A['부녀자_종합소득금액_이하'])}를 넘어 부녀자공제를 적용하지 않았습니다.")
    for name, amt, f in extra:
        person += r.add(f"추가공제: {name}", amt, f, A["근거"])
    if person > income:
        r.notes.append(f"인적공제 합계가 종합소득금액을 넘어 초과분 {m(person - income)}은 없는 것으로 봅니다 (소득세법 제51조④).")
        person = income

    total = person
    if d.연금보험료:
        total += r.add("연금보험료공제", d.연금보험료, "납부액 전액", "소득세법 제51조의3①")
    if d.노란우산납부액:
        U = R["노란우산공제_한도"]
        cap = next(x["한도"] for x in U["구간"] if x["사업소득금액_이하"] is None or business <= x["사업소득금액_이하"])
        rent = min(max(d.부동산임대소득금액, 0), max(business, 0))
        nonrent = max(business, 0) - rent
        ratio = nonrent / business if business > 0 else 0
        ded = min(int(min(d.노란우산납부액, cap) * ratio) if rent else min(d.노란우산납부액, cap), nonrent)
        total += r.add("노란우산공제", ded, f"min(납부액 {m(d.노란우산납부액)}, 한도 {m(cap)})"
                       + (f" × (사업소득금액 {m(business)} − 부동산임대업 소득금액 {m(rent)}) ÷ {m(business)}" if rent else "")
                       + f", 사업소득금액{'(부동산임대업 제외)' if rent else ''} {m(nonrent)} 한도", U["근거"])
        bands = U["구간"]
        i = next(k for k, x in enumerate(bands) if x["사업소득금액_이하"] is None or business <= x["사업소득금액_이하"])
        lim_i = bands[i]["사업소득금액_이하"]
        if lim_i is not None and i + 1 < len(bands) and lim_i - business <= 2_000_000 and d.노란우산납부액 > bands[i + 1]["한도"]:
            r.warnings.append(f"노란우산 한도 경계: 사업소득금액 {m(business)}이 구간 상한 {m(lim_i)}에 가깝습니다 — 경비가 줄거나 수입이 늘어 이 금액을 1원이라도 넘으면 한도가 {m(cap)}에서 {m(bands[i + 1]['한도'])}로 줄어듭니다({U['근거'].split(' (')[0]}). 확정된 장부 금액으로 다시 확인하세요.")
        if ded < min(d.노란우산납부액, cap) and not rent:
            r.notes.append(f"노란우산공제는 사업소득금액(부동산임대업 소득 제외)을 한도로 합니다 (조세특례제한법 제86조의3① 단서) — 사업소득금액 {m(max(business, 0))}까지만 공제했습니다."
                           + (f" 이월결손금 공제 전 사업소득금액({m(business0)})을 한도로 볼 여지도 있습니다 — 확인 필요." if business0 is not None and business0 != business else ""))
        if business0 is not None and business0 != business:
            cap0 = next(x["한도"] for x in U["구간"] if x["사업소득금액_이하"] is None or business0 <= x["사업소득금액_이하"])
            if cap0 != cap:
                r.warnings.append(f"노란우산 한도 구간: 이 계산은 이월결손금 등을 뺀 사업소득금액 {m(business)}으로 한도 {m(cap)}를 정했습니다. "
                                  f"이월결손금 공제 전 사업소득금액 {m(business0)}으로 보면 한도는 {m(cap0)}입니다 — 조특법 제86조의3①의 '사업소득금액'이 어느 쪽인지 직접 다룬 해석을 찾지 못했습니다(확인 필요). "
                                  f"보수적으로는 작은 한도({m(min(cap, cap0))})로 --yellow-umbrella 를 넣어 다시 계산해 함께 보이세요.")
        if not d.부동산임대소득금액:
            r.notes.append("노란우산공제는 부동산임대업 소득을 뺀 사업소득금액 비율만큼 공제합니다(조세특례제한법 제86조의3①). 사업소득에 부동산임대업 소득이 들어 있으면 --rental-income 에 그 소득금액을 넣으세요.")
    if d.기타소득공제:
        total += r.add("기타 소득공제", d.기타소득공제, "입력값 (확인된 공제 합계)", "")
    return min(total, max(income, 0))


def salary_credit(R: dict, calc: int, salary_income: int, total_income: int, salary: int, r: Result) -> int:
    """근로소득세액공제 (소득세법 제59조①②). salary = 총급여, salary_income = 근로소득금액"""
    S = R["근로소득세액공제"]
    part = won(calc * salary_income / total_income) if total_income else 0
    raw = won(part * S["기본비율"]) if part <= S["기준"] else won(S["초과기본"] + (part - S["기준"]) * S["초과비율"])
    for row in S["한도"]:
        if row["총급여_이하"] is None or salary <= row["총급여_이하"]:
            cap = row["한도"] if "한도" in row else max(won(row["기본"] - (salary - row["차감기준"]) * row["차감비율"]), row["최소"])
            break
    amt = min(raw, cap)
    r.add("근로소득세액공제", amt, f"근로소득 산출세액 {m(part)} (= {m(calc)} × {m(salary_income)}/{m(total_income)}) → {m(raw)}, 한도 {m(cap)} (총급여 {m(salary)})", S["근거"])
    return amt


def tax_credits(R: dict, d: Deductions, calc: int, income: int, method: str, r: Result,
                business: int | None = None, salary: int = 0, salary_income: int = 0, only_salary: bool = False) -> int:
    """세액공제 합계 (제61조 한도 적용 후). calc = 종합소득산출세액, income = 종합소득금액, business = 사업소득금액"""
    business = income if business is None else business
    C = R["자녀세액공제"]
    child = 0
    n = d.자녀수_8세이상
    if n:
        child = C["1명"] if n == 1 else C["2명"] + max(n - 2, 0) * C["3명이상_추가1명당"]
        r.add("자녀세액공제", child, f"{C['대상_나이_이상']}세 이상 자녀 {n}명", C["근거"] + "①")
        if C.get("경과규정"):
            r.notes.append(f"자녀세액공제 연령: {C['경과규정']}. 근거 조문 원문(제59조의2①)에는 개정 후 연령(13세)이 보이지만 이 과세기간에는 부칙의 단계 기준({C['대상_나이_이상']}세 이상)을 씁니다.")
    for order in d.출산입양:
        key = {1: "첫째", 2: "둘째"}.get(order, "셋째이상")
        amt = C["출산입양"][key]
        child += r.add(f"자녀세액공제: 출산·입양({key})", amt, "", C["근거"] + "③")

    P = R["연금계좌세액공제"]
    pension = 0
    if d.연금저축납입액 or d.퇴직연금납입액 or d.ISA전환금액:
        eligible = min(min(d.연금저축납입액, P["연금저축_한도"]) + d.퇴직연금납입액, P["합산_한도"])
        if d.ISA전환금액 and "ISA전환_추가한도" in P:
            add = max(min(int(d.ISA전환금액 * P["ISA전환_추가한도_비율"]), P["ISA전환_추가한도"] - d.ISA전환_직전적용액), 0)
            eligible += add
            r.notes.append(f"ISA 만기 전환금액 {m(d.ISA전환금액)}의 {pct(P['ISA전환_추가한도_비율'])}(한도 {m(P['ISA전환_추가한도'])}"
                           + (f" − 직전 과세기간 적용 {m(d.ISA전환_직전적용액)}" if d.ISA전환_직전적용액 else "") + f") = {m(add)}을 공제대상에 더했습니다 (소득세법 제59조의3③④). "
                           "전환금액은 --pension-savings/--irp 납입액에 넣지 말고 --isa-transfer 에만 넣습니다. 계약기간 만료일부터 60일 이내에 옮긴 금액만 해당합니다(시행령 제118조의2③) — 확인 필요.")
        if only_salary and "우대_근로소득만_총급여_이하" in P:
            rate = P["우대_공제율"] if salary <= P["우대_근로소득만_총급여_이하"] else P["공제율"]
            r.notes.append(f"근로소득만 있어 연금계좌세액공제 공제율은 총급여 {m(P['우대_근로소득만_총급여_이하'])} 이하인지로 정했습니다 (소득세법 제59조의3① 괄호).")
        else:
            rate = P["우대_공제율"] if income <= P["우대_종합소득금액_이하"] else P["공제율"]
        lim = P["우대_종합소득금액_이하"]
        if not only_salary and abs(income - lim) <= lim * 0.05:
            r.notes.append(f"종합소득금액 {m(income)}이 연금계좌세액공제 우대 기준 {m(lim)} 근처입니다 — 이 기준 이하면 {pct(P['우대_공제율'])}, 넘으면 {pct(P['공제율'])}. "
                           "경비·공제가 조금만 달라져도 공제율이 바뀌니 확정 수치로 다시 계산하세요.")
        pension = won(eligible * rate)
        room_s = max(P["연금저축_한도"] - d.연금저축납입액, 0)
        room_all = max(P["합산_한도"] - eligible, 0)
        if room_all:
            r.notes.append(f"연금계좌세액공제 한도까지 {m(room_all)} 남았습니다 (연금저축은 {m(room_s)}까지, 나머지는 IRP — 합계 {m(P['합산_한도'])}). "
                           f"과세기간 안(12월 31일까지)에 납입한 금액만 그 해 공제 대상이고, 한도를 넘는 납입은 그 해 공제가 늘지 않습니다. 남은 한도를 다 채우면 세액공제가 {m(won(room_all * rate))} 늘어납니다 (공제율 {pct(rate)}) — 납입 여부는 사용자 판단.")
        r.add("연금계좌세액공제", pension,
              f"공제대상 {m(eligible)} (연금저축 ≤ {m(P['연금저축_한도'])}, 합계 ≤ {m(P['합산_한도'])}) × {pct(rate)}", P["근거"])

    std = 0
    if d.표준세액공제 and salary:
        S = R["표준세액공제_사업자"]
        std = S["근로소득자"]
        r.add("표준세액공제", std, "근로소득자 (특별공제 신청 없음) — 사업자 표준세액공제 대신", S["근로소득자_근거"].split(" — ")[0])
        if d.기타소득공제:
            r.warnings.append("--deductions 에 건강보험료·주택자금 같은 특별소득공제(소득세법 제52조)가 들어 있으면 근로자 표준세액공제(13만원)는 받을 수 없습니다(제59조의4⑨1호) — 그런 경우 --no-standard-credit.")
        if d.기타세액공제:
            r.warnings.append("--credits 에 보험료·의료비·교육비·기부금 같은 특별세액공제가 들어 있으면 근로자 표준세액공제(13만원)는 받을 수 없습니다(소득세법 제59조의4⑨1호) — 그런 경우 --no-standard-credit 을 붙여 다시 계산하세요.")
    elif d.표준세액공제:
        S = R["표준세액공제_사업자"]
        diligent = d.성실사업자
        if diligent and method != "장부":
            G = R["성실사업자_요건"]
            r.warnings.append(f"성실사업자 요건 '{G['요건'][1]}'을 충족하지 못해 표준세액공제는 일반 사업자 금액을 적용했습니다 ({G['근거']}).")
            diligent = False
        elif diligent:
            r.notes.append("성실사업자 표준세액공제는 요건을 모두 갖춰야 합니다: " + " / ".join(R["성실사업자_요건"]["요건"])
                           + f" ({R['성실사업자_요건']['근거']})")
        std = S["성실사업자"] if diligent else S["일반"]
        r.add("표준세액공제", std, "성실사업자" if diligent else "사업자 (근로소득 없음)", S["근거"])

    sal = salary_credit(R, calc, salary_income, income, salary, r) if salary else 0   # 제59조 — 제61조② 묶음이 아니다 (③ 전체 한도만)

    home = 0
    if d.고향사랑기부금:
        G = R["고향사랑기부금"]
        base = min(d.고향사랑기부금, G["10만이하_기준"])
        n, dd = (int(x) for x in re.findall(r"\d+", G["10만이하_공제율"]))   # '110분의 100' → 110, 100
        raw, why = won(base * dd / n), f"min(기부액 {m(d.고향사랑기부금)}, {m(G['10만이하_기준'])}) × {G['10만이하_공제율']}"
        if d.사업자아님 and G.get("구간_사업자아닌_거주자"):
            for t in G["구간_사업자아닌_거주자"]:
                part = max(min(d.고향사랑기부금, t["이하"]) - t["초과"], 0)
                if part:
                    raw += won(part * t["율"])
                    why += f" + {m(part)} × {pct(t['율'])}"
            why += " (사업자가 아닌 거주자)"
            r.notes.append("사업소득이 없어 고향사랑 기부금 10만원 초과분에도 세액공제율을 적용했습니다 (조세특례제한법 제58조①). 특별재난지역 기부(30%)는 반영하지 않았습니다.")
        else:
            why += " (사업자: 초과분은 필요경비)"
        amt = min(raw, calc)
        home = r.add("고향사랑기부금 세액공제", amt, why + (f", 산출세액 한도 {m(calc)}" if amt == calc else ""), G["근거"] + "①·②")
    in_group = bool(home) and R["고향사랑기부금"].get("소득세법_제61조②_묶음", False)
    # 제61조②: 자녀 + 연금계좌 + 특별(표준) 세액공제 (+ 2025년부터 고향사랑기부금) 합계 ≤ 산출세액
    group = child + pension + std + (home if in_group else 0)
    if group > calc:
        cut = group - calc
        r.notes.append(f"자녀·연금계좌·표준세액공제{'·고향사랑기부금 세액공제' if in_group else ''} 합계 {m(group)}가 산출세액 {m(calc)}을 넘어 {m(cut)}은 없는 것으로 봅니다 (소득세법 제61조②).")
        r.notes[:] = [x.split(" 남은 한도를 다 채우면")[0] + " 지금도 세액공제가 산출세액을 넘어 남은 한도를 채워도 올해 세액은 줄지 않습니다 — 납입 여부는 사용자 판단." if x.startswith("연금계좌세액공제 한도까지") else x for x in r.notes]
        from_pension = min(cut, pension)
        pension -= from_pension
        group = calc

    other = (0 if in_group else home) + sal
    if d.기장세액공제:
        if method != "장부":
            r.warnings.append("기장세액공제는 장부(복식부기)로 신고할 때만 적용됩니다. 추계 신고라 적용하지 않았습니다.")
        else:
            B = R["기장세액공제"]
            ratio = business / income if income else 1
            amt = min(won(calc * ratio * B["공제율"]), B["한도"])
            r.notes.append("기장세액공제(소득세법 제56조의2)는 조세특례제한법의 공제·감면이 아니라 중복 배제(조특법 제127조)·최저한세(제132조) 대상이 아니므로 창업·중소기업 감면과 함께 받습니다. "
                           "공제액 계산은 감면 전 산출세액 기준입니다. 복식부기 장부와 재무제표를 갖추어 신고해야 하고, 장부·증빙을 5년 보관해야 합니다(같은 조 ②).")
            if d.기한후신고:
                r.warnings.append("기장세액공제는 '제70조 또는 제74조에 따른 과세표준확정신고를 할 때' 적용합니다(소득세법 제56조의2①). 기한 후 신고(국세기본법 제45조의3)에도 적용되는지 다룬 예규를 찾지 못해 확인 필요입니다 — 공제를 넣은 계산이니 세무사·국세청(126)에 확인하세요.")
            other += r.add("기장세액공제", amt, f"산출세액 {m(calc)} × (기장 사업소득 ÷ 종합소득 = {ratio:.4g}) × {pct(B['공제율'])}, 한도 {m(B['한도'])}", B["근거"])
    if d.혼인신고:
        M = R.get("혼인세액공제")
        if not M:
            r.warnings.append(f"{R['귀속연도']}년 귀속에는 혼인세액공제가 없어 공제하지 않았습니다 (조세특례제한법 제92조는 2024.12.31. 신설, 2024년 혼인신고분부터).")
        elif R["귀속연도"] > int(M["혼인신고_기한"][:4]):
            r.warnings.append(f"혼인세액공제는 {M['혼인신고_기한']} 이전에 혼인신고한 경우에만 있어 {R['귀속연도']}년 혼인신고분은 공제하지 않았습니다 "
                              f"({M['근거']}). 기한을 연장하는 개정이 있었는지 확인이 필요합니다.")
        else:
            other += r.add("혼인세액공제", M["금액"], f"{M['혼인신고_기한']}까지 혼인신고, 1회", M["근거"])
            r.notes.append("혼인세액공제는 부부가 각자 1회씩 받고, 혼인신고일이 속한 과세기간에 받습니다(결혼식 날짜가 아님). 산출세액에서 빼므로 산출세액이 작으면 그만큼만 공제됩니다. "
                           "사업자는 종합소득세 신고 때, 근로자는 다음 해 2월분 급여를 받는 날까지 회사에 혼인세액공제 신고서를 냅니다(조특법 시행령 제94조③). "
                           "배우자가 근로자면 `income --revenue 0 --method 장부 --salary <총급여> --marriage` 로 그쪽 공제 한도를 확인할 수 있습니다.")
    if d.성실신고확인비용:
        S = R["성실신고확인대상"]["확인비용_세액공제"]
        biz_tax = won(calc * min(business / income, 1)) if income else 0
        amt = min(won(d.성실신고확인비용 * S["비율"]), S["한도"], biz_tax)
        other += r.add("성실신고 확인비용 세액공제", amt, f"{m(d.성실신고확인비용)} × {pct(S['비율'])}, 한도 {m(S['한도'])} (사업소득분 소득세 {m(biz_tax)} 이내)", S["근거"])
        r.notes.append("성실신고 확인비용 세액공제는 성실신고확인서를 기한(다음 해 6월 30일) 안에 내고 공제신청서를 함께 낼 때 받습니다(조특법 시행령 제121조의6). "
                       "나중에 사업소득금액이 신고보다 10% 이상 늘어나게 경정되면 공제액을 추징하고 그 다음 3년간 공제하지 않습니다(같은 조 ②③). "
                       "성실신고확인서 제출자는 의료비·교육비·월세 세액공제(조특법 제122조의3)를 신청할 수 있고, 그러면 표준세액공제는 받지 않습니다(--no-standard-credit, 그 공제액은 --credits).")
    if d.기타세액공제:
        other += r.add("기타 세액공제·감면", d.기타세액공제, "입력값 (확인된 합계)", "")
        if salary:
            r.notes.append("--credits 에 보험료·의료비·교육비·월세 세액공제가 들어 있으면 그 합계는 근로소득에 대한 산출세액을 넘을 수 없습니다(소득세법 제61조①) — "
                           "근로소득분 산출세액은 위 근로소득세액공제 줄의 산식에 있습니다. 이 한도는 입력값에 적용하지 않았습니다.")

    # 제61조③: 감면·세액공제 합계 ≤ 산출세액, 초과분만큼 연금계좌세액공제를 받지 않은 것으로 본다
    total = group + other
    if total > calc:
        cut = total - calc
        r.notes.append(f"세액공제·감면 합계가 산출세액을 {m(cut)} 넘어 초과분은 없는 것으로 봅니다 (소득세법 제61조③)."
                       + (f" 그 초과분을 한도로 연금계좌세액공제 {m(min(cut, pension))}은 받지 않은 것으로 봅니다(같은 항) — 해당 납입액을 다음 연도 납입액으로 전환 신청할 수 있는지 확인하세요(시행령 제118조의3)." if pension else ""))
        total = calc
    return total


def efiling_credit(R: dict, d: Deductions, remaining: int, r: Result) -> int:
    """전자신고세액공제 (납부세액에서 공제, 음수가 되면 없는 것으로 본다)"""
    if not d.전자신고:
        return 0
    if d.기한후신고:
        r.add("전자신고세액공제 (기한 후 신고 — 대상 아님)", 0, "확정신고(소득세법 제70조)만 대상", "조세특례제한법 시행령 제104조의5①")
        r.notes.append("기한 후 신고라 전자신고세액공제를 넣지 않았습니다 — 대상은 '소득세법 제70조에 따른 종합소득 과세표준 확정신고'뿐입니다 "
                       "(조세특례제한법 시행령 제104조의5①, reference/cases/hometax/전자신고세액공제_기한후신고.md).")
        return 0
    E = R["전자신고세액공제_종소세"]
    amt = min(E["금액"], max(remaining, 0))
    r.add("전자신고세액공제", amt, f"{m(E['금액'])} (납부세액 한도)", E["근거"])
    r.notes.append("전자신고세액공제는 '소득세법 제70조에 따른 종합소득 과세표준 확정신고'를 직접 전자신고할 때 받습니다(조세특례제한법 시행령 제104조의5①). "
                   "기한 후 신고(국세기본법 제45조의3)·수정신고는 대상이 아니므로(국세청 홈택스 상담사례 2015.11.11.도 같은 안내) 그 경우 --late-filing 을 붙이세요 (reference/cases/hometax/전자신고세액공제_기한후신고.md).")
    return amt
