"""업무용승용차 관련비용 필요경비 불산입 특례 — 복식부기의무자 (소득세법 제33조의2, 시행령 제78조의3, 시행규칙 제42조).

    업무사용금액 = 업무용승용차 관련비용(감가상각비·임차료·유류비·보험료·수선비·자동차세·통행료·이자 등) × 업무사용비율
                   (업무전용자동차보험 가입 여부·차량 대수에 따라 조정 — 시행령 제78조의3④⑤)
    업무사용비율: 운행기록이 있으면 업무용 주행거리 ÷ 총 주행거리, 없으면 관련비용 1,500만원(월할) 이하 100%,
                 초과면 1,500만원 ÷ 관련비용 (⑦)
    감가상각비: 정액법·내용연수 5년 강제 (③). 업무사용분 감가상각비(임차는 감가상각비 상당액)가 연 800만원(월할)을 넘으면
                그 초과액은 그 해 필요경비에 넣지 않고 다음 해부터 이월해 넣는다 (법 제33조의2②, 시행령 ⑧).

간편장부대상자에게는 이 특례가 적용되지 않는다 (법 제33조의2①: '복식부기의무자'). 판단은 하지 않는다 — 값을 받아 계산만 한다.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, replace

from .common import Result, m, pct, rules, won
from .depreciation import months_used


@dataclass
class VehicleInput:
    귀속연도: int
    기타비용: int                         # 유류비·보험료·수선비·자동차세·통행료·이자 등 (감가상각비·임차료 제외)
    취득가액: int = 0                     # 소유 차량 (부가세 불공제분 포함)
    사용개시일: dt.date | None = None      # 소유: 취득·사용 시작일 / 임차: 임차 시작일
    종료일: dt.date | None = None          # 처분일·임차 종료일
    임차료: int = 0                       # 그 해 낸 임차료 (리스·렌트)
    임차유형: str = ""                    # 리스 | 렌트
    리스_보험료자동차세: int = 0           # 리스료에 포함된 보험료·자동차세
    리스_수선유지비: int | None = None     # 리스료에 포함된 수선유지비 — 모르면 None (보험료·자동차세 뺀 리스료의 7%)
    업무사용비율: float | None = None      # 운행기록상 업무용 주행거리 ÷ 총 주행거리 — 운행기록이 없으면 None
    보험: str = "전체"                    # 업무전용자동차보험: 전체 | 없음 | 일부
    보험_가입일수: int = 0                 # '일부'일 때 실제 가입 일수
    보험_의무일수: int = 0                 # '일부'일 때 가입해야 할 일수 (그 해 보유·임차 일수)
    차량순번: int = 1                     # 사업자의 몇 번째 업무용승용차인지 (보험 미가입·일부 가입 때 1대/1대 초과 구분)
    특례제외: bool = False                # 직전 과세기간 성실신고확인대상사업자 또는 의료업·수의업·약사업 등 (2024~25 ④2호나목 단서 제외 대상, 2023 이전 ④ 단서 대상)
    전기이월액: int = 0                   # 지난해까지의 감가상각비(상당액) 한도초과 이월액 잔액
    신고일: dt.date | None = None          # 신고(경정)일 — 2026.2.27. 개정 '일부 가입' 산식의 적용 여부 (기본: 오늘)
    _비교: bool = True                     # 차량 순번을 바꾼 결과도 함께 보일지 (내부용)


def calculate(inp: VehicleInput) -> Result:
    R = rules(inp.귀속연도)
    V = R.get("업무용승용차")
    if not V:
        raise SystemExit(f"{inp.귀속연도}년 귀속 규칙에 업무용승용차가 없습니다.")
    own = inp.취득가액 > 0
    if own == bool(inp.임차료):
        raise SystemExit("소유 차량은 --cost(취득가액), 임차 차량은 --rent(임차료) 중 하나만 넣습니다.")
    if not inp.사용개시일:
        raise SystemExit("--start: 취득일(소유) 또는 임차 시작일을 넣습니다 (월할 계산, 시행령 제78조의3⑫).")
    if inp.사용개시일.year > inp.귀속연도:
        raise SystemExit(f"{inp.귀속연도}년에 보유·임차한 기간이 없습니다 (--start).")
    if inp.종료일 and inp.종료일.year < inp.귀속연도:
        # 처분·임차 종료 뒤의 해: 남은 감가상각비 한도초과 이월액만 800만원 한도로 추인 (시행령 제78조의3⑧ — 업무사용 감가상각비 0원)
        if not inp.전기이월액:
            raise SystemExit(f"{inp.종료일}에 처분·임차 종료한 차라 {inp.귀속연도}년에는 관련비용이 없습니다. 남은 이월액이 있으면 --carryover 로 넣습니다.")
        R0 = rules(inp.귀속연도); V0 = R0.get("업무용승용차")
        if not V0:
            raise SystemExit(f"{inp.귀속연도}년 귀속 규칙에 업무용승용차가 없습니다.")
        r = Result(f"{inp.귀속연도}년 귀속 업무용승용차 — {inp.종료일} 처분·종료 뒤 이월액 추인")
        r.mark_provisional(R0)
        back = min(inp.전기이월액, V0["감가상각비_한도"])
        r.add("전기 이월액 추인", back, f"min(이월액 {m(inp.전기이월액)}, 800만원 − 올해 감가상각비 0)", "소득세법 시행령 제78조의3⑧", key="필요경비")
        r.values.update({"이월잔액": inp.전기이월액 - back, "한도초과": 0})
        r.notes.append("처분·임차 종료 뒤에도 이월액은 다음 과세기간부터 800만원에 미달하는 금액을 한도로 넣는 것으로 계산했습니다(시행령 제78조의3⑧ 문언). "
                       "처분 뒤 추인 방법을 직접 다룬 예규는 찾지 못했습니다 — 확인 필요. 폐업하면 남은 이월액을 폐업한 해에 모두 넣습니다(시행규칙 제42조⑦).")
        return r
    if inp.보험 not in ("전체", "없음", "일부"):
        raise SystemExit("--insurance 는 전체 | 없음 | 일부 중 하나입니다.")
    if inp.종료일 and inp.종료일 < inp.사용개시일:
        raise SystemExit(f"종료일 {inp.종료일}이 사용개시일 {inp.사용개시일}보다 앞섭니다.")
    if inp.보험 != "일부" and inp.보험_가입일수:
        raise SystemExit("--insured-days 는 업무전용자동차보험에 일부 기간만 가입한 경우(--insurance 일부)에 씁니다.")
    if inp.보험 == "일부" and not (0 <= inp.보험_가입일수 <= inp.보험_의무일수 and inp.보험_의무일수 > 0):
        raise SystemExit("--insurance 일부: --insured-days(실제 가입 일수) ≤ --required-days(가입해야 할 일수) 로 넣습니다.")
    if inp.업무사용비율 is not None and not 0 <= inp.업무사용비율 <= 1:
        raise SystemExit("--business-ratio 는 0~1 사이 비율입니다 (예: 0.8).")
    if not own and inp.임차유형 not in ("리스", "렌트"):
        raise SystemExit("--rent-type: 시설대여업자(리스)면 '리스', 그 밖의 자동차대여사업자(렌트)면 '렌트'.")

    filed = inp.신고일 or dt.date.today()
    mon = months_used(inp.사용개시일, inp.귀속연도, inp.종료일)
    r = Result(f"{inp.귀속연도}년 귀속 업무용승용차 관련비용 — {'소유, 취득가액 ' + m(inp.취득가액) if own else inp.임차유형 + ', 임차료 ' + m(inp.임차료)}, {mon}개월")
    r.mark_provisional(R)
    lim = won(V["감가상각비_한도"] * mon / 12)
    std = won(V["운행기록_미작성_기준금액"] * mon / 12)

    # 1) 감가상각비 (소유: 정액법 5년) 또는 감가상각비 상당액 (임차)
    if own:
        life = V["내용연수"]
        annual = inp.취득가액 / life
        before = months_used(inp.사용개시일, inp.사용개시일.year) if inp.사용개시일.year < inp.귀속연도 else 0
        before += 12 * max(inp.귀속연도 - inp.사용개시일.year - 1, 0)
        done = min(won(annual * before / 12), inp.취득가액)
        dep = min(won(annual * mon / 12), inp.취득가액 - done)
        r.add("감가상각비", dep, f"취득가액 {m(inp.취득가액)} ÷ {life}년 × {mon}/12 (정액법·내용연수 {life}년 강제" + (f", 지난해까지 {m(done)} 상각" if done else "") + ")", "소득세법 시행령 제78조의3③")
        dep_base, main = dep, dep
    else:
        if inp.임차유형 == "렌트":
            dep_base = won(inp.임차료 * V["렌트_감가상각비상당_비율"])
            why = f"임차료 {m(inp.임차료)} × {pct(V['렌트_감가상각비상당_비율'])}"
        else:
            net = inp.임차료 - inp.리스_보험료자동차세
            fix = inp.리스_수선유지비 if inp.리스_수선유지비 is not None else won(net * V["리스_수선유지비_간주비율"])
            dep_base = net - fix
            why = (f"리스료 {m(inp.임차료)} − 보험료·자동차세 {m(inp.리스_보험료자동차세)} − 수선유지비 {m(fix)}"
                   + ("" if inp.리스_수선유지비 is not None else f" (구분이 어려워 {pct(V['리스_수선유지비_간주비율'])}로 봄)"))
        r.add("임차료 (감가상각비 상당액)", dep_base, why, "소득세법 시행규칙 제42조⑥")
        main = inp.임차료
    total = main + inp.기타비용
    r.add("관련비용 합계", total, f"{'감가상각비' if own else '임차료'} {m(main)} + 기타 {m(inp.기타비용)} (유류비·보험료·수선비·자동차세·통행료 등)", "소득세법 시행령 제78조의3②")

    # 2) 업무사용비율
    if inp.업무사용비율 is not None:
        ratio, why = inp.업무사용비율, f"운행기록상 업무용 주행거리 비율 {pct(inp.업무사용비율)}"
    elif total <= std:
        ratio, why = 1.0, f"운행기록 없음 — 관련비용 {m(total)} ≤ {m(std)} (1,500만원 × {mon}/12) → 100%"
    else:
        ratio, why = std / total, f"운행기록 없음 — {m(std)} ÷ 관련비용 {m(total)}"
    A = won(total * ratio)
    r.add("업무사용비율금액", A, f"{m(total)} × {why}", "소득세법 시행령 제78조의3④1호·⑦")

    # 3) 업무전용자동차보험·차량 대수에 따른 업무사용금액
    U = V["미가입"]
    in_special = U.get("특례기간") and U["특례기간"][0][:4] <= str(inp.귀속연도) <= U["특례기간"][1][:4] and not inp.특례제외
    if inp.보험 == "전체":
        use, why = A, "업무전용자동차보험 전체 기간 가입 (입력값 — 가입 여부를 모르면 --insurance 없음 으로도 확인)"
    elif U["방식"] == "특례대상만" and not (inp.특례제외 and inp.차량순번 > 1):
        use, why = A, ("2023년 이전 발생분: 성실신고확인대상·의료업 등의 두 번째 차부터만 보험 요건이 있어 업무사용비율금액 전액"
                       if not inp.특례제외 else "2023년 이전 발생분: 사업자별 1대는 보험 요건에서 제외 → 업무사용비율금액 전액")
    elif inp.보험 == "없음":
        if U["방식"] == "특례대상만":
            f = U["특례대상_1대초과"]
            use, why = won(A * f), f"2023년 이전 발생분: 성실신고확인대상·의료업 등의 {inp.차량순번}번째 차, 보험 미가입 → × {pct(f)}"
        elif inp.차량순번 <= 1:
            use, why = won(A * U["1대"]), f"미가입이지만 사업자의 첫 번째 차(1대) → 업무사용비율금액 × {pct(U['1대'])}"
        else:
            f = U["1대초과_특례"] if in_special else U["1대초과"]
            use, why = won(A * f), (f"미가입, 1대 초과분({inp.차량순번}번째 차) → × {pct(f)}"
                                     + (" (2024~2025년 발생분 특례)" if in_special else " (직전 성실신고확인대상·의료업 등이라 특례 제외)" if inp.특례제외 else " (2024~2025년 발생분 50% 특례 기간 밖)"))
    else:
        B = inp.보험_가입일수 / inp.보험_의무일수
        new = filed >= dt.date.fromisoformat(V["일부가입_개정_신고일"]) and U["방식"] == "대수"
        if new and inp.차량순번 <= 1:
            use, why = A, f"일부 기간 가입, 첫 번째 차 → 업무사용비율금액 전액 (2026.2.27. 개정, 신고일 {filed})"
        elif new and in_special:
            use, why = won((A + A * B) / 2), f"일부 기간 가입, 1대 초과분, 2024~2025년 발생분 → (A + A × {B:.4f}) ÷ 2 (가입 {inp.보험_가입일수}/{inp.보험_의무일수}일)"
        else:
            use, why = won(A * B), f"일부 기간 가입 → 업무사용비율금액 × 가입일수 {inp.보험_가입일수} ÷ 의무일수 {inp.보험_의무일수}"
        r.notes.append("일부 기간만 업무전용자동차보험에 가입한 경우의 산식은 2026.2.27. 개정(시행령 제78조의3④3호·⑤)으로 바뀌었고, 그날 이후 신고·결정·경정하는 분부터 적용합니다(부칙 제7조). "
                       f"신고일 {filed} 기준으로 {'개정' if new else '종전'} 산식을 썼습니다." if U["방식"] == "대수" else
                       "2023년 이전 발생분은 종전 규정(가입일수 비율 산식)을 적용했습니다(시행령 부칙(2023.2.28.) 제20조).")
    r.add("업무사용금액", use, why, "소득세법 시행령 제78조의3④⑤")
    r.add("업무외 사용금액 (필요경비 불산입)", total - use, f"관련비용 {m(total)} − 업무사용금액 {m(use)}", "소득세법 제33조의2①", key="불산입_업무외")

    # 4) 감가상각비 800만원 한도
    f = use / total if total else 0
    dep_use = won(dep_base * f)
    over = max(dep_use - lim, 0)
    back = min(inp.전기이월액, max(V["감가상각비_한도"] - dep_use, 0))   # ⑧ '800만원에 미달하는 금액' — 월할은 법 ②의 당기 한도에만 있다
    r.add(f"업무사용 {'감가상각비' if own else '감가상각비 상당액'}", dep_use, f"{m(dep_base)} × 업무사용금액 비율 {f:.4f}", "소득세법 제33조의2②")
    r.add("감가상각비 한도초과 (이월)", over, f"max({m(dep_use)} − 한도 {m(lim)} (800만원 × {mon}/12), 0) — 다음 해부터 이월 산입", "소득세법 제33조의2②, 시행령 제78조의3⑧", key="한도초과")
    if inp.전기이월액:
        r.add("전기 이월액 추인", back, f"min(이월액 {m(inp.전기이월액)}, 800만원 − 올해 {m(dep_use)})", "소득세법 시행령 제78조의3⑧")
    deduct = use - over + back
    r.add("필요경비 산입액", deduct, "업무사용금액 − 한도초과 + 이월 추인", "소득세법 제33조의2", key="필요경비")
    r.values.update({"이월잔액": inp.전기이월액 - back + over, "업무사용비율": ratio})

    r.notes.append("이 특례는 복식부기의무자에게만 적용됩니다(소득세법 제33조의2①). 간편장부대상자는 업무와 관련된 비용만 필요경비로 넣습니다(제27조).")
    r.notes.append("필요경비에 넣으면 종합소득세 신고 때 업무용승용차 관련비용 등 명세서(시행규칙 별지 제63호서식)를 내야 하고, 내지 않거나 사실과 다르면 그 금액의 1% 가산세가 있습니다(소득세법 제81조의14).")
    if inp.업무사용비율 is None:
        r.notes.append("운행기록은 국세청 고시(업무용승용차 운행기록 방법에 관한 고시) 방식으로 작성·비치합니다(시행령 제78조의3⑥, 시행규칙 제42조②). 출퇴근도 업무용 사용거리입니다(시행규칙 제42조③).")
    if inp.종료일 and own:
        r.notes.append("처분한 해에는 처분손실이 차량별 800만원을 넘으면 그 초과액을 다음 해부터 800만원씩 나눠 넣습니다(법 제33조의2③, 시행령 ⑩) — 처분손익은 이 계산에 없습니다.")
    if r.values["이월잔액"]:
        r.notes.append(f"남은 이월액 {m(r.values['이월잔액'])}은 다음 해 --carryover 로 넣습니다. 폐업하면 폐업한 해에 모두 필요경비에 넣습니다(시행규칙 제42조⑦).")
    if inp._비교 and inp.보험 != "전체" and (U["방식"] != "특례대상만" or inp.특례제외):
        alt = calculate(replace(inp, 차량순번=2 if inp.차량순번 <= 1 else 1, _비교=False))
        if alt.values["필요경비"] != deduct:
            r.warnings.append(("사업자의 업무용승용차가 이 차 하나뿐이면 지금 결과 그대로입니다. 다른 차가 있다면 — " if inp.차량순번 <= 1 else "") + f"차량 순번에 따라 결과가 갈립니다: 이 차를 {'첫 번째 차(1대)' if inp.차량순번 > 1 else '두 번째 이후 차(1대 초과분)'}로 보면 필요경비 {m(alt.values['필요경비'])} (지금 {m(deduct)}). "
                              "시행령 제78조의3④2호·3호는 '사업자별 업무용승용차 수에 따른' 1대와 1대 초과분을 나누지만, 업무전용자동차보험에 가입한 차를 대수에 넣어 세는지·어느 차를 1대로 하는지는 "
                              "조문에 없고 이를 다룬 예규도 찾지 못했습니다. 보수적으로는 작은 쪽으로 신고를 준비하고, 국세청 서면질의(또는 126)·세무사로 확인하세요.")
    r.warnings.append("업무용승용차 특례는 사실관계(운행기록·보험·차량 대수·성실신고확인대상 여부)에 따라 결과가 크게 달라집니다. 세무사 확인을 권장합니다.")
    return r
