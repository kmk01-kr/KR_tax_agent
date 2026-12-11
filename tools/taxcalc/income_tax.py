"""종합소득세(사업소득) 계산.

흐름: 총수입금액 → 필요경비(장부/단순경비율/기준경비율) → 소득금액 → 소득공제 → 과세표준
      → 산출세액(제55조) → 세액공제 → 결정세액 → 기납부세액 → 납부(환급)세액 → 지방소득세

범위: 사업소득만 있는 거주자. 다른 종합소득(근로·이자 등), 무기장 외 가산세, 조특법 감면 판정은 포함하지 않는다.
소득공제·세액공제는 deductions.py 에서 계산한다 (인적·연금보험료·노란우산 / 자녀·연금계좌·표준·기장·혼인·전자신고).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .common import Result, expense_rates, industry_row, m, pct, progressive, rules, won
from .common import progressive as _progressive  # noqa: F401
from .deductions import Dependent, Deductions, efiling_credit, income_deductions, tax_credits  # noqa: F401
from .industry_groups import classify
from .reliefs import Relief, apply as apply_relief

METHODS = ("장부", "단순경비율", "기준경비율")


@dataclass
class IncomeTaxInput:
    귀속연도: int
    총수입금액: int
    방식: str                       # 장부 | 단순경비율 | 기준경비율
    필요경비: int = 0               # 장부 방식: 장부상 필요경비
    업종코드: str = ""              # 경비율 방식
    국외원천수입: int = 0             # 외국납부세액공제: 총수입금액 중 외국에서 세금을 뗀 수입 (원화 환산, 원천징수 전)
    외국납부세액: int = 0             # 그 수입에 대해 외국에서 낸 소득세 (원화 환산)
    공동사업_지분: float | None = None  # 손익분배비율 (0~1). 총수입금액·필요경비·직전연도수입·원천징수는 공동사업장 전체 금액으로 넣는다
    경비율_연도: int | None = None    # 그 해 고시가 없을 때 참고 추정용으로 빌려 쓸 고시 연도 (결과는 '추정')
    주요경비: int = 0               # 기준경비율: 매입비용·임차료 + 인건비 (증빙분)
    장부유형: str = "간편장부"       # 간편장부 | 복식부기 (기준경비율 감액·배율에 사용)
    직전연도수입금액: int | None = None
    수입금액_미상: bool = False      # --business-income: 총수입금액 자리에 소득금액을 넣음 (수입금액 기준 판정 불가)
    신규사업자: bool = False         # 해당 과세기간에 사업 개시 (단순경비율·간편장부 판정, 무기장가산세 제외)
    단순경비율_업종그룹: str = ""    # 가/나/다 (시행령 제143조④), 940 인적용역은 자동 '나'
    장부_업종그룹: str = ""          # 가/나/다 (시행령 제208조⑤), 940 인적용역은 자동 '다'
    공제: Deductions | None = None  # 소득공제·세액공제 상세 (없으면 아래 간단 입력으로 만든다)
    감면: Relief | None = None       # 조특법 세액감면 (중소기업특별·창업)
    기본공제인원: int = 1           # 간단 입력: 본인 포함
    기타소득공제: int = 0           # 간단 입력: 그 밖의 확인된 소득공제 합계
    세액공제: int = 0               # 간단 입력: 그 밖의 확인된 세액공제·감면 합계 (표준세액공제는 자동)
    원천징수대상수입: int = 0        # 3.3% 떼고 받은 수입(세전). 3%를 기납부세액으로 자동 계산
    기타기납부세액: int = 0          # 중간예납 등
    이월결손금: int = 0              # 전기 이전에서 넘어온 사업소득 이월결손금 (장부 신고 시만 공제, 제45조③④)
    부동산임대업_결손: bool = False   # 이 사업이 부동산임대업(주거용 건물 임대 제외) — 결손금을 다른 소득에서 빼지 못한다 (제45조②)
    창업_아님: bool = False           # 제6조⑩ 창업으로 보지 않는 경우 (승계·자산 인수·법인전환·폐업 후 재개·업종 추가)
    총급여: int = 0                  # 겸업 근로소득 (비과세 제외 총급여). 근로소득공제·근로소득세액공제·표준세액공제 13만 적용
    근로소득_기납부세액: int | None = None   # 연말정산 결정세액(원천징수 후 정산된 세액) — None 이면 넣지 않음(경고), 0 은 0원
    기타소득금액: int = 0            # 종합과세로 합산하는 기타소득금액 (지급액 − 필요경비, calc.py other-income 결과)
    기타소득_원천징수세액: int = 0    # 그 기타소득에서 원천징수된 소득세 (지방소득세 제외)
    원천징수세액_직접: int = 0        # 3%가 아닌 비율로 원천징수된 사업소득 등의 소득세 (입력 세액, 지방소득세 제외)
    다른사업장_소득금액: int = 0      # 같은 사람의 다른 사업장(부동산임대 등) 사업소득금액 — 이 계산의 사업장 소득에 합산
    총연금액: int = 0                 # 종합과세 연금소득 총연금액 (공적연금 과세분 등, 분리과세연금소득 제외)
    연금_기납부세액: int = 0          # 그 연금에서 원천징수·연말정산된 소득세 (지방소득세 제외)


def _rate_row(inp: IncomeTaxInput) -> dict:
    rows = expense_rates(inp.경비율_연도 or inp.귀속연도)
    if not inp.업종코드:
        raise SystemExit("경비율 방식은 업종코드가 필요합니다 (사업자등록/홈택스 등록 코드).")
    if inp.업종코드 not in rows:
        raise SystemExit(f"업종코드 {inp.업종코드} 가 {inp.경비율_연도 or inp.귀속연도}년 귀속 경비율 고시에 없습니다.")
    return rows[inp.업종코드]


def _group(inp: IncomeTaxInput, kind: str, r: Result | None = None) -> tuple[str, bool]:
    """(그룹, 자동판정 여부). 입력이 없으면 업종코드 → KSIC 11차 → 시행령 제143조④·제208조⑤로 판정한다."""
    given = inp.단순경비율_업종그룹 if kind == "단순" else inp.장부_업종그룹
    if given:
        return given, False
    if not inp.업종코드:
        return "", False
    c = classify(inp.업종코드, inp.귀속연도)
    g = c.단순경비율그룹 if kind == "단순" else c.장부그룹
    if r is not None:
        label = "단순경비율 적용대상" if kind == "단순" else "장부 의무"
        for msg in g.확인:
            tail = f" 업종 그룹 확인 필요 (업종코드 {inp.업종코드}): {msg}"
            same = next((i for i, x in enumerate(r.warnings) if x.endswith(tail)), None)
            if same is None:
                r.warnings.append(label + tail)
            elif not r.warnings[same].startswith(label) and "·" not in r.warnings[same].split(" 업종 그룹")[0]:
                r.warnings[same] = r.warnings[same].split(" 업종 그룹")[0] + "·" + label + tail   # 같은 내용이면 한 번만
    return (g.값 or ""), True


def simple_expense(inp: IncomeTaxInput, r: Result, row: dict, record: bool = True) -> int:
    """단순경비율 필요경비 (인적용역 초과율 포함)"""
    R = rules(inp.귀속연도)
    base = float(row["단순경비율_기본"]) / 100
    over = row["단순경비율_초과"]
    rule = R["인적용역_초과율_기준금액"]
    if over and inp.업종코드.startswith(rule["업종코드_접두"]) and inp.총수입금액 > rule["값"]:
        o = float(over) / 100
        cut = rule["값"]
        exp = won(cut * base + (inp.총수입금액 - cut) * o)
        if record:
            r.add("필요경비 (단순경비율)", exp,
                  f"{m(cut)} × {pct(base)} + {m(inp.총수입금액 - cut)} × {pct(o)} (초과율)",
                  f"경비율 고시 제3조·제4조, 업종 {inp.업종코드} {row['고시업종명']}")
        return exp
    exp = won(inp.총수입금액 * base)
    if record:
        r.add("필요경비 (단순경비율)", exp, f"{m(inp.총수입금액)} × {pct(base)}",
              f"경비율 고시 제3조, 업종 {inp.업종코드} {row['고시업종명']}")
    return exp


# 조특법 제6조③10호 단서 가~아목(변호사·변리사·법무사·공인회계사·세무사·수의·행정사·건축사)에 해당하는 업종코드 — 창업중소기업감면 업종에서 제외
STARTUP_EXCLUDED = {"741101": "변호사업", "741104": "변리사업", "741107": "법무사업", "741202": "공인회계사업", "741204": "공인회계사업",
                    "741201": "세무사업", "741203": "세무사업", "741109": "행정사업", "742105": "건축사업", "852000": "수의업"}


def _offset_loss(inp, r: Result, amount: int, loss: int, name: str) -> tuple[int, int]:
    """사업소득 결손금(제45조①)과 사업소득에서 다 못 뺀 이월결손금(제45조③1호)을 근로 → 연금 → 기타소득금액 순서로 공제한다.
    (공제 뒤 소득금액, 남은 결손금). 이월결손금 사용액은 r.values['이월결손금공제'](음수)에 누적된다."""
    if loss and amount and not inp.부동산임대업_결손:
        off = min(loss, amount)
        amount -= off
        loss -= off
        r.add(f"결손금 통산 ({name}에서 공제)", -off, f"장부상 사업소득 결손금을 {name}금액에서 공제", "소득세법 제45조①")
        r.values["결손금통산"] = r.values.get("결손금통산", 0) - off
    if inp.이월결손금 and inp.방식 == "장부" and amount:
        rest = inp.이월결손금 + r.values.get("이월결손금공제", 0) + r.values.get("이월결손금공제_다른소득", 0)
        off = min(rest, amount)
        if off > 0:
            amount -= off
            r.add(f"이월결손금 공제 ({name})", -off, f"사업소득에서 다 못 뺀 이월결손금 {m(rest)} 중 {m(off)}", "소득세법 제45조③1호")
            r.values["이월결손금공제_다른소득"] = r.values.get("이월결손금공제_다른소득", 0) - off
    return amount, loss


def professional(code: str, R: dict) -> str | None:
    """부가가치세법 시행령 제109조②7호 전문직(소득세법 시행령 제208조⑤ 단서 → 항상 복식부기의무자)로 보이는 업종코드면 업종명.
    성실신고확인 사업서비스업 목록(별표 3의3, 행정사 제외)과 의료업(의원·치과·한의원·동물병원·약국) 고시업종명으로 판정한다."""
    svc = R["성실신고확인대상"]["사업서비스업"]["업종코드"]
    if code in svc and code != "741109":
        return svc[code]
    try:
        row, _ = industry_row(inp_year_hint[0], code)
    except Exception:
        row = None
    name = (row or {}).get("고시업종명", "")
    if (name.startswith("보건 /") and any(k in name for k in ("의원", "병원", "치과", "요양병원", "조산"))) or "수의업" in name:
        return name
    return None


inp_year_hint = [2025]


def check_eligibility(inp: IncomeTaxInput, r: Result) -> None:
    R = rules(inp.귀속연도)
    inp_year_hint[0] = inp.귀속연도
    pro = professional(inp.업종코드, R) if inp.업종코드 else None
    if pro:
        r.values["장부의무"] = "복식부기의무자"
        r.notes.append(f"장부 의무: **복식부기의무자** — {inp.업종코드} {pro}(은)는 부가가치세법 시행령 제109조②7호 전문직 또는 의료업(소득세법 시행령 제147조의2)이라 수입과 무관합니다(소득세법 시행령 제208조⑤ 단서). "
                       "간편장부·경비율(추계)로 신고하면 신고하지 않은 것으로 봅니다(소득세법 제70조④). 기장세액공제 대상도 아닙니다.")
        if inp.방식 != "장부" or inp.장부유형 != "복식부기":
            r.warnings.append("복식부기의무자(전문직·의료업)입니다. 복식부기 장부로 --method 장부 --book-type 복식부기 로 계산하세요 — 이 결과는 참고용입니다.")
    if inp.신규사업자:
        prev = 0  # 신규사업자: 간편장부대상자(시행령 제208조⑤1호), 단순경비율 대상(제143조④1호) 판정에서 직전연도 기준 없음
    elif inp.직전연도수입금액 is None:
        if inp.방식 != "장부":
            r.warnings.append("직전연도 수입금액을 입력하지 않아 단순경비율/기준경비율 적용 대상과 장부 의무를 판정하지 않았습니다.")
        else:
            r.notes.append("직전연도 수입금액(--prev-revenue)을 넣지 않아 간편장부대상/복식부기의무자 판정과 무기장가산세 판정을 하지 않았습니다(시행령 제208조⑤). 모르면 경계값 위아래로 두 번 계산해 보이세요.")
        return
    else:
        prev = inp.직전연도수입금액
    g_s, auto_s = _group(inp, "단순", r)
    g_b, auto_b = _group(inp, "장부", r)
    if g_b and not pro:
        lim = R["간편장부대상_직전연도수입"][g_b]
        kind = "간편장부대상자" if prev < lim else "복식부기의무자"
        r.values["장부의무"] = kind
        why_b = ("그 해 신규 개업 → 수입과 관계없이 간편장부대상자 — 소득세법 시행령 제208조⑤1호" if inp.신규사업자 else
                 f"직전연도 수입 {m(prev)} {'<' if prev < lim else '≥'} 기준 {m(lim)}, {g_b}그룹{' — 업종코드로 자동 판정' if auto_b else ''}) — {R['간편장부대상_직전연도수입']['근거']}")
        r.notes.append(f"장부 의무: **{kind}** ({why_b}{')' if inp.신규사업자 else ''}. "
                       "전문직·의료업 등은 수입과 무관하게 복식부기의무자(시행령 제208조⑤ 단서).")
        if kind == "복식부기의무자" and inp.방식 == "장부" and inp.장부유형 != "복식부기":
            r.warnings.append("복식부기의무자로 판정되었습니다. 복식부기 장부·재무제표 없이(간편장부로) 신고하면 신고하지 않은 것으로 봅니다 (소득세법 제70조④) — "
                              "무신고가산세(수입금액 × 7/10,000과 비교, 국세기본법 제47조의2①)와 무기장가산세(소득세법 제81조의5) 대상이 될 수 있습니다. 복식부기로 장부를 갖췄으면 --book-type 복식부기.")
        if kind == "복식부기의무자" and inp.방식 == "기준경비율" and inp.장부유형 != "복식부기":
            r.warnings.append("복식부기의무자로 판정되었습니다. 기준경비율 계산 시 --book-type 복식부기 로 다시 계산하세요 (기준경비율 1/2, 배율 3.4).")
    elif not pro:
        r.warnings.append("업종 그룹(가/나/다)을 입력하지 않아 장부 의무를 판정하지 않았습니다.")
    if inp.방식 in ("단순경비율", "기준경비율"):
        if not g_s or not g_b:
            r.warnings.append("업종 그룹을 입력하지 않아 단순경비율 적용 대상 여부를 판정하지 않았습니다.")
            return
        lim_prev = R["단순경비율_적용대상_직전연도수입"][g_s]
        lim_cur = R["간편장부대상_직전연도수입"][g_b]
        ok = prev < lim_prev and inp.총수입금액 < lim_cur
        msg = (f"단순경비율 적용 대상: {'✅ 해당' if ok else '❌ 해당 안 됨'} "
               f"(조건: {'신규사업자' if inp.신규사업자 else '직전연도 ' + m(prev) + ' → ' + m(lim_prev) + ' 미만'} [{g_s}그룹{', 업종코드로 자동 판정' if auto_s else ''}], "
               f"당해 {m(inp.총수입금액)} → {m(lim_cur)} 미만) — 시행령 제143조④")
        if auto_s and inp.업종코드.startswith("940"):   # 인적용역 코드만 나·다 그룹 '확인 필요' 경고가 붙는다
            alts = {gs: prev < R["단순경비율_적용대상_직전연도수입"][gs] and inp.총수입금액 < lim_cur for gs in ("나", "다")}
            if len(set(alts.values())) == 1:
                msg += f" (업종 그룹이 나든 다든 판정이 같습니다 — 그룹 '확인 필요' 표시는 이 판정에 영향 없음)"
        if inp.방식 == "단순경비율":
            if ok:
                r.notes.append(msg)
            else:
                r.warnings.insert(0, "**이 표는 참고용입니다 — 단순경비율 적용 대상이 아닙니다.** " + msg + ". 기준경비율(`--method 기준경비율 --main-expenses …`) 또는 장부로 다시 계산해 그 값을 답하세요.")
                r.제목 += " — ⚠️ 단순경비율 적용 대상 아님 (참고용)"
        else:
            r.notes.append(msg + (". 기준경비율 적용이 맞습니다." if not ok else ""))
            if ok:
                r.warnings.append("단순경비율 적용 대상입니다. 단순경비율로도 계산해서 비교해 보세요.")


def check_diligent_filing(inp: IncomeTaxInput, r: Result) -> None:
    """성실신고확인대상 여부 (소득세법 제70조의2, 시행령 제133조①) — 해당 과세기간 수입금액 기준"""
    C = rules(inp.귀속연도)["성실신고확인대상"]
    svc = C["사업서비스업"]["업종코드"].get(inp.업종코드)
    group, auto = _group(inp, "장부")
    if svc:
        lim, why = C["다"], f"별표 3의3 사업서비스업({svc}) — {C['사업서비스업']['근거']}"
    elif group:
        lim, why = C[group], f"{group}그룹{' (업종코드로 자동 판정)' if auto else ''}"
    else:
        r.notes.append(f"성실신고확인대상 기준(해당 과세기간 수입금액): 가 {m(C['가'])} / 나 {m(C['나'])} / 다 {m(C['다'])} — 업종 그룹을 몰라 판정하지 않았습니다.")
        return
    if inp.수입금액_미상 and inp.총수입금액 < lim:   # --business-income: 소득금액만 알면 기준 이상일 때만 '대상'이 확실하다
        r.notes.append(f"성실신고확인대상 기준(해당 과세기간 수입금액) {m(lim)} ({why}) — --business-income 은 소득금액이라 수입금액이 기준을 넘는지 판정하지 못했습니다(확인 필요).")
        return
    if inp.총수입금액 >= lim:
        r.warnings.append(f"성실신고확인대상입니다: {'소득금액만으로도' if inp.수입금액_미상 else '수입금액'} {m(inp.총수입금액)} ≥ {m(lim)} ({why}; {C['근거']}). {C['대상이면'].rstrip('. ')}. "
                          "신고·납부기한은 다음 해 6월 30일이고 개인지방소득세도 같은 날까지입니다(지방세법 제95조①: 소득세 신고기한까지). "
                          "확인비용 세액공제는 --sincere-cost <확인비용>.")
        r.values["성실신고확인대상"] = True
    elif inp.총수입금액 >= lim * 0.8:
        r.notes.append(f"성실신고확인대상 기준 {m(lim)}에 가깝습니다 ({why}; {C['근거']}).")
    else:
        r.notes.append(f"성실신고확인대상 아님: 수입금액 {m(inp.총수입금액)} < {m(lim)} ({why}; {C['근거']}) — 신고기한은 다음 해 5월 31일(휴일이면 다음 날, `deadlines.py`).")


def judge_duty(귀속연도: int, 업종코드: str = "", 직전연도수입금액: int | None = None, 신규사업자: bool = False,
               총수입금액: int | None = None, 단순경비율_업종그룹: str = "", 장부_업종그룹: str = "") -> Result:
    """세액 없이 판정만: 장부 의무(간편장부/복식부기), 단순경비율 적용 대상, 성실신고확인대상.
    장부 의무는 직전연도 수입(시행령 제208조⑤), 단순경비율은 직전연도·당해 수입(제143조④), 성실신고확인은 당해 수입(제133조①)으로 본다."""
    R = rules(귀속연도)
    r = Result(f"{귀속연도}년 귀속 장부 의무·단순경비율·성실신고확인 판정 (세액 계산 아님)")
    r.mark_provisional(R)
    if not 업종코드 and not 장부_업종그룹:
        raise SystemExit("--code(업종코드) 또는 --group-book(가/나/다)이 필요합니다 — 업종에 따라 기준 금액이 다릅니다.")
    if not 신규사업자 and 직전연도수입금액 is None and 총수입금액 is None:
        raise SystemExit("--prev-revenue(직전연도 수입금액, 장부 의무·단순경비율) 또는 --revenue(그 해 수입금액, 성실신고확인) 중 하나 이상이 필요합니다. 그 해 개업이면 --new-business.")
    inp = IncomeTaxInput(귀속연도=귀속연도, 총수입금액=총수입금액 or 0, 방식="장부", 업종코드=업종코드, 직전연도수입금액=직전연도수입금액,
                         신규사업자=신규사업자, 단순경비율_업종그룹=단순경비율_업종그룹, 장부_업종그룹=장부_업종그룹)
    if 신규사업자 and 직전연도수입금액 is not None:
        r.warnings.append(f"그 해 개업(--new-business)이면 직전연도 수입금액이 없으므로 넣은 값({m(직전연도수입금액)})은 쓰지 않았습니다. 전년에도 사업을 했으면 --new-business 를 빼세요.")
    if 직전연도수입금액 is not None and not 신규사업자:
        r.add("직전연도 수입금액", 직전연도수입금액, "장부 의무·단순경비율 판정 기준", "시행령 제208조⑤, 제143조④")
    if 총수입금액 is not None:
        r.add(f"{귀속연도}년 수입금액", 총수입금액, "단순경비율(당해 요건)·성실신고확인 판정 기준", "시행령 제143조④, 제133조①")
    # 1) 장부 의무
    if 신규사업자 or 직전연도수입금액 is not None:
        check_eligibility(inp, r)
        # income 계산용 안내(--method·--book-type 다시 계산)는 판정만 하는 이 명령에 맞지 않는다
        if r.values.get("장부의무") == "복식부기의무자":
            r.warnings = [w for w in r.warnings if "--book-type" not in w and "--method" not in w]
            r.warnings.append("복식부기의무자입니다: 복식부기 장부와 재무제표 없이(간편장부·경비율 추계로) 신고하면 신고하지 않은 것으로 봅니다(소득세법 제70조④) — "
                              "무신고가산세(국세기본법 제47조의2①)·무기장가산세(소득세법 제81조의5) 대상이 될 수 있습니다.")
            if str(inp.업종코드).startswith("940") and not inp.장부_업종그룹 and (직전연도수입금액 or 0) < R["간편장부대상_직전연도수입"]["나"]:
                r.warnings[-1] += (" 다만 940 인적용역 코드는 경비율 고시의 업태(다목) 기준으로 판정한 것입니다 — 실제 활동이 정보통신업(62010 프로그래밍 등, 나목)이면 "
                                   "간편장부 기준이 1억5천만원이라 간편장부대상자일 수 있으니 --group-book 나 로 다시 판정하세요(시행령 제208조⑤).")
    else:
        r.notes.append("직전연도 수입금액이 없어 장부 의무·단순경비율 적용 대상은 판정하지 않았습니다(--prev-revenue, 그 해 개업이면 --new-business).")
    # 2) 단순경비율 적용 대상 (당해 수입도 있어야 함)
    has_prev = 신규사업자 or 직전연도수입금액 is not None
    if r.values.get("장부의무") == "복식부기의무자":
        r.values["단순경비율_적용대상"] = False
        r.notes.append("단순경비율 적용 대상: ❌ 해당 안 됨 — 복식부기의무자입니다(직전연도 수입이 단순경비율 기준보다 크거나 전문직·의료업, 시행령 제143조④).")
    elif has_prev and 총수입금액 is not None:
        g_s, auto_s = _group(inp, "단순", r)
        g_b, _ = _group(inp, "장부")
        if not g_s and not 신규사업자:
            r.notes.append("단순경비율 적용 대상은 판정하지 않았습니다 — 직전연도 기준 금액의 업종 그룹이 필요합니다(--group-simple 가/나/다 또는 --code, 시행령 제143조④2호).")
        if (g_s or 신규사업자) and g_b:   # 신규사업자는 직전연도 요건이 없어 장부 그룹(당해 기준)만 있으면 된다
            prev = 0 if 신규사업자 else 직전연도수입금액
            lim_prev = R["단순경비율_적용대상_직전연도수입"][g_s] if g_s else 0
            lim_cur = R["간편장부대상_직전연도수입"][g_b]
            ok = (신규사업자 or prev < lim_prev) and 총수입금액 < lim_cur
            r.values["단순경비율_적용대상"] = ok
            r.notes.append(f"단순경비율 적용 대상: {'✅ 해당' if ok else '❌ 해당 안 됨 — 장부를 쓰지 않으면 기준경비율'} "
                           f"(조건: {'신규사업자' if 신규사업자 else '직전연도 ' + m(prev) + (' < ' if prev < lim_prev else ' ≥ ') + m(lim_prev) + f' [{g_s}그룹]'}, "
                           f"당해 {m(총수입금액)} {'<' if 총수입금액 < lim_cur else '≥'} {m(lim_cur)} [{g_b}그룹]; 둘 다 미만이어야 해당) — 시행령 제143조④")
            if auto_s and str(업종코드).startswith("940") and not 신규사업자:   # 940 인적용역: 나(3,600만)·다(2,400만) 중 어느 그룹인지에 따라 바뀌는지
                alts = {gs: prev < R["단순경비율_적용대상_직전연도수입"][gs] and 총수입금액 < lim_cur for gs in ("나", "다")}
                if len(set(alts.values())) > 1:
                    r.values["단순경비율_적용대상"] = None
                    r.notes[-1] = (r.notes[-1].replace("✅ 해당", "확인 필요(업종 그룹에 따라 다름, 아래 나그룹 기준)")
                                   .replace("❌ 해당 안 됨 — 장부를 쓰지 않으면 기준경비율", "확인 필요(업종 그룹에 따라 다름, 아래 나그룹 기준)"))
                    r.warnings.append(f"단순경비율 적용 대상은 **확인 필요**: 그 용역이 부가가치세법 시행령 제42조제1호의 인적용역이면 나그룹 기준({m(R['단순경비율_적용대상_직전연도수입']['나'])})으로 "
                                      f"{'해당' if alts['나'] else '해당 안 됨'}, 아니면 다그룹 기준({m(R['단순경비율_적용대상_직전연도수입']['다'])})으로 {'해당' if alts['다'] else '해당 안 됨(기준경비율)'}입니다 — 시행령 제143조④. "
                                      "지급명세서의 업종코드와 실제 용역으로 확인하세요(--group-simple 로 다시 판정).")
    elif has_prev:
        r.notes.append("단순경비율 적용 대상은 그 해 수입금액(--revenue)도 있어야 판정합니다(시행령 제143조④: 당해 수입이 간편장부대상 기준 미만).")
    # 3) 성실신고확인대상
    if 총수입금액 is not None:
        check_diligent_filing(inp, r)
        r.values.setdefault("성실신고확인대상", False)
    else:
        r.notes.append("성실신고확인대상은 그 해 수입금액(--revenue)으로 판정합니다(소득세법 제70조의2①, 시행령 제133조①).")
    if r.values.get("장부의무") == "복식부기의무자":
        r.notes.append("복식부기의무자는 사업용계좌를 복식부기의무자가 된 과세기간 개시일부터 6개월 안에 신고해야 합니다(소득세법 제160조의5③, 미신고 가산세는 `calc.py account-penalty`).")
    r.notes.append(f"판정은 {'이 업종코드' if 업종코드 else '지정한 업종 그룹'}의 수입금액 기준입니다. 업종이 둘 이상이면 주업종 기준으로 환산해 합산합니다(시행령 제208조⑦, 제143조⑥) — 확인 필요.")
    return r


def calculate(inp: IncomeTaxInput) -> Result:
    if inp.방식 not in METHODS:
        raise SystemExit(f"방식은 {METHODS} 중 하나여야 합니다.")
    R = rules(inp.귀속연도)
    r = Result(f"{inp.귀속연도}년 귀속 종합소득세 계산 (사업소득, {inp.방식})")
    if inp.경비율_연도 and inp.방식 != "장부":
        if inp.경비율_연도 >= inp.귀속연도:
            raise SystemExit("--rates-year 는 그 해 경비율 고시가 아직 없을 때 직전 고시를 빌려 쓰는 옵션입니다 (귀속연도보다 앞선 연도).")
        if rules(inp.귀속연도)["경비율"]:
            raise SystemExit(f"{inp.귀속연도}년 귀속 경비율 고시가 있으니 --rates-year 없이 계산하세요.")
        r.warnings.append(f"참고 추정: {inp.귀속연도}년 귀속 경비율 고시가 아직 없어(보통 다음 해 3월) {inp.경비율_연도}년 귀속 고시의 경비율을 빌려 썼습니다. "
                          f"세율·공제는 {inp.귀속연도}년 귀속 규칙입니다. 고시가 나오면 경비율이 달라질 수 있으니 확정 세액으로 쓰지 말고, 고시 후 --rates-year 없이 다시 계산하세요.")
        r.values["경비율_추정연도"] = inp.경비율_연도
    r.mark_provisional(R)

    rev = r.add("① 총수입금액", inp.총수입금액, "", "", key="총수입금액")
    if inp.방식 == "장부" and inp.필요경비 == 0 and inp.총수입금액 and not inp.업종코드:
        r.notes.append("경비 0으로 계산했습니다 — 사업소득금액(수입 − 경비)을 수입 칸에 넣은 것이면 소득금액은 맞지만, 장부 의무·성실신고확인·기장세액공제 판정은 실제 수입금액이 필요합니다.")

    # ② 필요경비 → 소득금액
    if inp.방식 == "장부":
        exp = r.add("필요경비 (장부)", inp.필요경비, "장부상 금액", "소득세법 제27조", key="필요경비")
        income = rev - exp
    elif inp.방식 == "단순경비율":
        row = _rate_row(inp)
        exp = simple_expense(inp, r, row)
        r.values["필요경비"] = exp
        income = rev - exp
    else:
        row = _rate_row(inp)
        b = float(row["기준경비율"]) / 100
        double = inp.장부유형 == "복식부기"
        if not double:
            inp_year_hint[0] = inp.귀속연도
            g_b = _group(inp, "장부")[0]
            if (inp.업종코드 and professional(inp.업종코드, R)) or (
                    not inp.신규사업자 and inp.직전연도수입금액 is not None and g_b
                    and inp.직전연도수입금액 >= R["간편장부대상_직전연도수입"][g_b]):
                double = True
                inp = replace(inp, 장부유형="복식부기")
                r.notes.append("복식부기의무자로 판정되어 기준경비율의 1/2과 배율 3.4를 적용했습니다 (소득세법 시행령 제143조③1호다목 단서, 시행규칙 제67조).")
        if double:
            b *= R["기준경비율_복식부기의무자_감액"]["값"]
        main = min(inp.주요경비, rev)
        r.add("주요경비 (매입·임차료·인건비)", main, "증빙서류 금액", "소득세법 시행령 제143조③1호가·나목")
        extra = won(rev * b)
        r.add("기준경비율 경비", extra, f"{m(rev)} × {pct(b)}{' (기준경비율 1/2, 복식부기의무자)' if double else ''}",
              f"시행령 제143조③1호다목, 업종 {inp.업종코드} {row['고시업종명']}")
        std = max(rev - min(main + extra, rev), 0)
        r.add("기준소득금액", std, f"{m(rev)} − {m(main)} − {m(extra)}" + (" → 경비가 수입금액보다 커서 0" if main + extra > rev else ""), "시행령 제143조③1호")
        simple_income = rev - simple_expense(inp, r, row, record=False)
        mult = R["추계_배율"]["복식부기" if double else "간편장부"]
        cap = won(simple_income * mult)
        r.add("배율 한도", cap, f"단순경비율 소득금액 {m(simple_income)} × {mult}", R["추계_배율"]["근거"])
        income = min(std, cap)
        exp = rev - income
        r.values["필요경비"] = exp
        if cap < std:
            r.notes.append("기준소득금액이 배율 한도보다 커서 배율 한도를 소득금액으로 적용했습니다 (적용 가능 규정, 2027년 귀속까지).")
    loss = max(-income, 0)                       # 당해 결손금 (장부 신고에서만 생긴다)
    income = max(income, 0)
    if inp.공동사업_지분:
        s = inp.공동사업_지분
        if not 0 < s < 1:
            raise SystemExit("--joint-share 는 0과 1 사이의 손익분배비율입니다 (예: 0.6).")
        r.add("공동사업장 소득금액", income - loss if loss else income, "공동사업장 총수입금액 − 필요경비 (공동사업장을 1거주자로 보아 계산)", "소득세법 제43조①")
        income, loss = won(income * s), won(loss * s)
        r.add(f"손익분배 (본인 {s:.4g})", income, f"공동사업장 소득금액 × {s:.4g}", "소득세법 제43조②")
        r.values["공동사업_지분"] = s
        r.notes.append("공동사업: 공동사업장 단위로 소득금액을 계산해 약정한 손익분배비율대로 나누고, 각자 자기 몫을 다른 소득과 합쳐 신고합니다 (소득세법 제43조①②). "
                       "장부 의무·단순경비율 대상·성실신고확인은 공동사업장 전체 수입금액으로 판정합니다(제87조③, 집행기준 43-0-2) — 그래서 --revenue·--prev-revenue 는 전체 금액을 넣습니다. "
                       "원천징수세액(--withheld)도 공동사업장 전체 기준으로 넣으면 같은 비율로 나눕니다 (제87조①). 대표공동사업자가 공동사업장 단위 신고 서류(소득금액 계산·분배명세)를 함께 냅니다.")
        r.warnings.append("공동사업자가 배우자·직계존비속 등 특수관계인이고 손익분배비율을 거짓으로 정하는 등 조세 회피 목적이면 그 몫을 주된 공동사업자의 소득으로 합산합니다 (소득세법 제43조③). 가족 동업이면 확인하세요.")
    r.add("② 소득금액", income, ("분배받은 소득금액" if inp.공동사업_지분 else "총수입금액 − 필요경비") + (f" (결손금 {m(loss)})" if loss else ""), "소득세법 제19조②", key="소득금액")
    if inp.다른사업장_소득금액:
        if loss and inp.다른사업장_소득금액 > 0 and inp.부동산임대업_결손:
            r.warnings.append("부동산임대업(주거용 건물 임대 제외) 결손금은 다른 사업장 소득과도 통산하지 않았습니다 — 부동산임대업 소득금액에서만 공제합니다(소득세법 제45조②·③2호). "
                              "다른 사업장도 부동산임대업이면 그 소득과는 통산할 수 있으니 합쳐서 넣으세요.")
        elif loss and inp.다른사업장_소득금액 > 0:
            off = min(loss, inp.다른사업장_소득금액)
            loss -= off
            income -= off
            r.add("결손금 통산 (다른 사업장 사업소득에서)", -off, "사업소득금액은 사업장 합계로 계산 — 이 사업장 결손금을 다른 사업장 소득금액에서 뺌", "소득세법 제19조②, 제45조①")
            r.notes.append("다른 사업장이 부동산임대업(주거용 건물 임대 제외)이면 그 소득과 일반 사업 결손금의 통산·임대업 결손금의 취급이 다릅니다(소득세법 제45조②) — 확인 필요.")
        income += inp.다른사업장_소득금액
        r.add("다른 사업장 사업소득금액 (합산)", inp.다른사업장_소득금액, "입력값 — 그 사업장의 총수입금액 − 필요경비 (따로 계산한 값)", "소득세법 제14조②, 제19조")
        r.add("사업소득금액 합계", income, "", "")
        r.notes.append("여러 사업장: 장부 의무·경비율·성실신고확인 판정은 이 계산의 --revenue 사업장 기준입니다. 판정은 사업장별이 아니라 개인의 업종별 수입금액 합산(시행령 제208조⑦ 등)이라 다른 사업장 수입도 함께 봐야 합니다 — 확인 필요. "
                       "감면이 한 사업장에만 해당하면 --relief-share 로 비율을 넣으세요. 부동산임대 소득금액은 rent-deposit(간주임대료)를 더해 따로 계산합니다.")
    business = income
    business0 = income
    salary_income = 0
    L = R["결손금"]
    if inp.이월결손금:
        if inp.방식 != "장부":
            r.warnings.append(f"이월결손금 {m(inp.이월결손금)}은 추계신고에서는 공제할 수 없습니다 (소득세법 제45조④). 장부로 신고해야 합니다.")
        else:
            use = min(inp.이월결손금, business)
            business -= use
            income = business
            r.add("이월결손금 공제 (사업소득)", -use, f"이월결손금 {m(inp.이월결손금)} 중 {m(use)} (15년 이내분, 먼저 발생한 것부터)", "소득세법 제45조③", key="이월결손금공제")
            r.notes.append(f"이월공제 기간 15년은 2020.1.1. 이후 개시한 과세기간에 생긴 결손금부터입니다. 2019년 이전 과세기간의 결손금은 10년이라 {inp.귀속연도}년 귀속에는 "
                           f"{max(inp.귀속연도 - 10, 2009)}~2019년 발생분만 남아 있습니다(법률 제16834호 부칙 제7조) — 발생연도를 확인하세요. 부동산임대업(주거용 제외) 이월결손금은 부동산임대업 소득금액에서만 공제합니다(제45조③2호).")
            if inp.이월결손금 - use:
                r.notes.append(f"사업소득에서 다 못 뺀 이월결손금 {m(inp.이월결손금 - use)}은 근로·연금·기타소득금액에서 순서대로 공제하고(입력한 소득에 한해 아래에서 계산), 그래도 남으면 다음 해로 넘어갑니다 (소득세법 제45조③). "
                               "이자·배당소득에서의 공제는 이 도구가 계산하지 않습니다.")
    gift = inp.공제.고향사랑기부금 if inp.공제 else 0
    if gift:
        G = R["고향사랑기부금"]
        if gift > G["기부한도"]:
            r.warnings.append(f"고향사랑 기부금 {m(gift)}이 연간 한도 {m(G['기부한도'])}를 넘습니다 — 입력값을 확인하세요 ({G['근거']}).")
        over = max(gift - G["10만이하_기준"], 0)
        if over and not (inp.총수입금액 or inp.다른사업장_소득금액):
            pass                                     # 사업자가 아닌 거주자: 초과분도 세액공제 (tax_credits)
        elif over and inp.방식 == "장부":
            use = min(over, business)
            business -= use
            income = business
            r.add("고향사랑기부금 필요경비 산입 (10만원 초과분)", -use, f"초과분 {m(over)}, 이월결손금을 뺀 소득금액 범위" + (f" → {m(use)}" if use < over else ""),
                  G["근거"] + "①단서·②")
        elif over:
            r.warnings.append(f"고향사랑 기부금 10만원 초과분 {m(over)}은 사업자의 경우 필요경비 산입 대상이지만, 추계신고는 경비율에 모든 필요경비가 포함된 것으로 보아 "
                              f"기부금을 따로 산입할 수 없다는 해석(소득46011-2260)에 따라 넣지 않았습니다 ({G['근거']}①단서). 초과분에 세액공제를 대신 받을 수 있는지는 확인 필요.")
    if inp.총급여:
        W = R["근로소득공제"]
        row = next(x for x in W["구간"] if x["총급여_이하"] is None or inp.총급여 <= x["총급여_이하"])
        wded = min(won(row["기본"] + (inp.총급여 - row["초과"]) * row["비율"]), W["한도"], inp.총급여)
        r.add("근로소득공제", wded, f"총급여 {m(inp.총급여)}: {m(row['기본'])} + ({m(inp.총급여)} − {m(row['초과'])}) × {pct(row['비율'])}, 한도 {m(W['한도'])}", W["근거"])
        salary_income = inp.총급여 - wded
        r.add("근로소득금액", salary_income, "총급여 − 근로소득공제", "소득세법 제20조②", key="근로소득금액")
        salary_income, loss = _offset_loss(inp, r, salary_income, loss, "근로소득")
        income = business + salary_income
        r.add("② 종합소득금액", income, "사업소득금액 + 근로소득금액", "소득세법 제14조②", key="종합소득금액")
    if inp.총연금액:
        PR = R["연금소득공제"]
        row = next(x for x in PR["구간"] if x["총연금액_이하"] is None or inp.총연금액 <= x["총연금액_이하"])
        pded = min(won(row["기본"] + (inp.총연금액 - row["초과"]) * row["비율"]), PR["한도"], inp.총연금액)
        r.add("연금소득공제", pded, f"총연금액 {m(inp.총연금액)}: {m(row['기본'])} + ({m(inp.총연금액)} − {m(row['초과'])}) × {pct(row['비율'])}, 한도 {m(PR['한도'])}", PR["근거"])
        r.add("연금소득금액", inp.총연금액 - pded, "총연금액 − 연금소득공제", "소득세법 제20조의3③", key="연금소득금액")
        pension_income, loss = _offset_loss(inp, r, inp.총연금액 - pded, loss, "연금소득")
        income += pension_income
        r.add("② 종합소득금액 (연금소득 포함)", income, "", "소득세법 제14조②", key="종합소득금액")
        r.notes.append("공적연금(국민연금 등)은 2002.1.1. 이후 납입분에 대응하는 금액만 과세 총연금액입니다(소득세법 제20조의3② — 공단의 연금소득 원천징수영수증 '과세 대상 연금액'). "
                       "사적연금(연금저축 등) 연 1,500만원 이하는 분리과세를 고를 수 있어 여기에 넣지 않습니다(제14조③9호). 공단이 원천징수·연말정산한 소득세는 --pension-withheld.")
    if inp.기타소득금액:
        r.add("기타소득금액 (종합과세 합산)", inp.기타소득금액, "지급액 − 필요경비 (분리과세를 선택하지 않았거나 300만원 초과)", "소득세법 제14조②·③8호, 제21조")
        other_income, loss = _offset_loss(inp, r, inp.기타소득금액, loss, "기타소득")
        income += other_income
        r.add("② 종합소득금액 (기타소득 포함)", income, "사업소득금액" + (" + 근로소득금액" if inp.총급여 else "") + " + 기타소득금액", "소득세법 제14조②", key="종합소득금액")

    if loss and inp.부동산임대업_결손:
        r.warnings.append(f"부동산임대업(주거용 건물 임대 제외) 결손금 {m(loss)}은 근로·연금·기타소득 등 다른 소득에서 빼지 않았습니다(소득세법 제45조②). "
                          "다음 과세기간부터 부동산임대업 소득금액에서만 이월공제합니다(같은 조 ③2호).")
    elif loss and (inp.총급여 or inp.총연금액 or inp.기타소득금액):
        r.notes.append("결손금 통산은 일반 사업(주거용 건물 임대업 포함)의 결손금일 때입니다. 상가 등 부동산임대업(주거용 제외) 결손금이면 다른 소득에서 뺄 수 없으니 --rental-loss 를 붙여 다시 계산하세요(소득세법 제45조②).")
    if loss:
        r.warnings.append(f"결손금 {m(loss)}이 남았습니다. 장부·증빙을 보관하면 15년 이내 과세기간의 소득에서 이월공제할 수 있습니다 (소득세법 제45조③). 추계신고하는 해에는 공제되지 않습니다.")
    # ③ 소득공제 → 과세표준
    d = inp.공제 or Deductions(기본공제인원=inp.기본공제인원, 기타소득공제=inp.기타소득공제, 기타세액공제=inp.세액공제)
    ded = income_deductions(R, d, income, r, business, business0=business0)
    r.values["소득공제"] = ded
    base = max(income - ded, 0)
    r.add("③ 과세표준", base, "소득금액 − 소득공제", "소득세법 제14조②", key="과세표준")

    # ④ 산출세액
    calc, br = progressive(base, R["종합소득세율"]["구간"])
    r.add("④ 산출세액", calc,
          f"{m(br['누적세액'])} + ({m(base)} − {m(br['초과'])}) × {pct(br['세율'])}" if base else "과세표준 0",
          R["종합소득세율"]["근거"], key="산출세액")

    # ⑤ 결정세액 = 산출세액 − 세액감면 − 세액공제 (소득세법 제76조①)
    yellow = next((s.금액 for s in r.steps if s.항목 == "노란우산공제"), 0) or 0
    if inp.감면 and inp.감면.종류 and inp.업종코드.startswith("940"):
        r.warnings.append("인적용역(업종코드 940***) 사업자는 조특법상 중소기업에 해당하지 않아 창업중소기업감면을 받을 수 없다는 국세청 사전답변이 있습니다 "
                          "(기획재정부 소득세제과-19, 2023.1.4.; 제6조 사전-2025-법규소득-1185, 제7조 서면-2025-소득-0252). 인적용역 수입이 더 큰 겸업자도 같음(사전-2025-법규소득-0526). "
                          "적용 전에 확인하세요. 물적시설을 갖추고 과세사업자(예: 921505)로 등록한 경우는 감면된다는 회신이 있습니다 (서면-2024-소득-0435) — reference/cases/topics/인적용역면세.md.")
    if inp.감면 and inp.감면.종류 in ("창업", "둘다") and inp.업종코드 and inp.업종코드 not in STARTUP_EXCLUDED:
        from .industry_groups import ksic_links
        ks = {k["소분류"] for k in ksic_links().get(inp.업종코드, [])}
        divs = {k["대분류"] for k in ksic_links().get(inp.업종코드, [])}
        if divs == {"P"} and not any(k["KSIC11"].startswith("8566") for k in ksic_links().get(inp.업종코드, [])):
            r.warnings.append(f"{inp.업종코드}는 KSIC 교육서비스업(P)입니다. 조특법 제6조③의 교육 분야 감면 업종은 '학원법에 따른 직업기술 분야 학원·직업능력개발훈련시설'(15호)뿐이라, 일반 교과·온라인 교육 학원 등은 창업감면 업종이 아닐 가능성이 큽니다 — "
                              "`relief_industry.py {inp.업종코드}`로 확인 전에는 감면액을 신고에 넣지 마세요(--relief-industry 는 판정을 대신하지 않습니다).")
        if ks and ks <= {"562"}:
            r.warnings.append(f"{inp.업종코드}는 KSIC 562(주점 및 비알코올 음료점업 — 커피전문점·카페 등)입니다. 조특법 제6조③7호 '음식점업'은 KSIC 561이라, "
                              "커피전문점은 제6조③ 업종에 해당하지 않는다는 국세청 회신이 있습니다(서면-2017-상속증여-0204, 제6조③을 따르는 창업자금 증여세 특례 사안 — reference/cases/nts/010000000000215709.md). "
                              "감면 계산은 그대로 두었지만 적용되지 않을 가능성이 큽니다 — 세무서·서면질의로 확인 전에는 감면액을 신고에 넣지 마세요.")
    if inp.감면 and inp.감면.종류 in ("창업", "둘다") and inp.창업_아님:
        r.warnings.append("창업으로 보지 않는 경우라 창업중소기업감면을 적용하지 않았습니다 (조세특례제한법 제6조⑩): 합병·분할·현물출자·사업 양수로 종전 사업을 승계하거나 "
                          "종전 사업용 자산을 인수·매입해 같은 종류의 사업을 하는 경우(인수 자산이 사업용자산 총가액의 30% 이하면 예외), 개인사업의 법인 전환, "
                          "폐업 후 다시 시작해 폐업 전과 같은 종류의 사업을 하는 경우, 사업 확장·다른 업종 추가.")
        inp = replace(inp, 감면=replace(inp.감면, 종류="중소기업특별" if inp.감면.종류 == "둘다" else ""))
        if inp.감면.종류 == "":
            r.add("세액감면 (창업으로 보지 않음)", 0, "제6조⑩", "조세특례제한법 제6조⑩")
    elif inp.감면 and inp.감면.종류 in ("창업", "둘다"):
        r.notes.append("창업감면은 '창업'이어야 합니다. 사업 승계·종전 사업용 자산 인수(총가액의 30% 초과), 법인 전환, 폐업 후 같은 종류 사업 재개, 사업 확장·업종 추가는 창업으로 보지 않습니다"
                       "(조세특례제한법 제6조⑩, 시행령 제5조⑳) — 해당하면 --not-new-startup. 창업 후 감면율이 더 낮은 지역으로 사업장을 옮기거나 그 지역에 사업장을 두면 그 지역 창업으로 봅니다(시행령 제5조㉕).")
        if inp.공동사업_지분 and inp.감면.청년:
            r.warnings.append("공동사업장의 청년창업 판정은 손익분배비율이 가장 큰 사업자 기준입니다(조세특례제한법 시행령 제5조①) — 그 사업자가 청년이 아니면 청년 감면율을 쓸 수 없습니다. 확인 필요.")
        if inp.감면.창업연도 == inp.귀속연도 and not inp.감면.청년:
            r.notes.append("소규모 창업(제6조⑥) 수입금액 기준의 1년 환산은 '과세기간이 1년 미만인 과세연도'에만 합니다. 개인의 과세기간은 사업을 언제 시작했든 1.1.~12.31.이고 "
                           "사망·출국한 해만 1년 미만이라(소득세법 제5조), 연중에 창업한 첫 해 수입금액은 문언상 환산 대상이 아닙니다 — 이 계산도 환산하지 않았습니다. "
                           "다만 이 점을 직접 다룬 예규·심판례는 찾지 못했으니, 환산하면 기준을 넘는 금액이면 신고 전에 확인하세요(확인 필요).")
        if inp.감면.창업연도 >= 2025 and d.기타세액공제:
            r.warnings.append("2025.1.1. 이후 창업분은 제6조 감면을 받는 과세연도에 통합고용세액공제(제29조의8①) 등을 함께 받을 수 없습니다(조세특례제한법 제127조④ 단서) — "
                              "--credits 에 그 공제가 들어 있으면 빼고 다시 계산하세요.")
    if inp.감면 and inp.감면.종류 in ("창업", "둘다") and inp.업종코드 in STARTUP_EXCLUDED:
        r.warnings.append(f"{inp.업종코드} {STARTUP_EXCLUDED[inp.업종코드]}(은)는 창업중소기업감면 업종에서 명문으로 제외됩니다(조세특례제한법 제6조③10호 단서) — 창업감면을 적용하지 않았습니다. "
                          "KSIC 중분류(--ksic M71 등)만으로는 이 제외를 가리지 못하니 업종코드(--code)로 판정합니다. 제7조(중소기업특별세액감면)도 법무·회계·세무 서비스업은 감면업종 목록(제7조①1호)에 없으니 `relief_industry.py <코드>`로 확인하세요.")
        inp = replace(inp, 감면=replace(inp.감면, 종류="중소기업특별" if inp.감면.종류 == "둘다" else ""))
        if inp.감면.종류 == "":
            r.add("세액감면 (창업감면 업종 제외)", 0, f"{STARTUP_EXCLUDED[inp.업종코드]} — 제6조③10호 단서", "조세특례제한법 제6조③")
    rshare = inp.감면.감면대상비율 if inp.감면 and getattr(inp.감면, "감면대상비율", None) is not None else 1.0
    bshare = business / income if income > business else 1.0
    relief = apply_relief(R, inp.감면, calc, base, yellow, inp.총수입금액, inp.귀속연도, r, late=d.기한후신고,
                          share=rshare * bshare, income=income, bshare=bshare)
    relief0 = relief
    if relief and inp.감면 and getattr(inp.감면, "감면대상비율", None) is not None:
        share = inp.감면.감면대상비율
        cut = relief - won(relief * share)
        relief -= cut
        r.add("세액감면 중 감면 대상이 아닌 사업소득분 제외", -cut, f"감면 대상 사업소득 비율 {share:.4g} (입력값 — 감면 대상·비대상 소득을 구분 기장한 금액으로)", "조세특례제한법 제6조①·제7조① '해당 사업에서 발생한 소득'")
    if relief and income > business:
        cut = relief - won(relief0 * rshare * business / income + 1e-6)
        relief -= cut
        r.add("세액감면 안분 (사업소득 비율)", -cut, f"감면은 사업소득에 대한 소득세만 — × {m(business)}/{m(income)}", "조세특례제한법 제7조① '해당 사업장에서 발생한 소득에 대한 소득세'")
    r.values["세액감면"] = relief
    if d.기장세액공제 and inp.방식 == "장부" and not inp.신규사업자 and inp.직전연도수입금액 is not None:
        g = _group(inp, "장부")[0]
        if g and inp.직전연도수입금액 >= R["간편장부대상_직전연도수입"][g]:
            r.warnings.append(f"복식부기의무자(직전연도 수입 {m(inp.직전연도수입금액)} ≥ 기준 {m(R['간편장부대상_직전연도수입'][g])}, {g}그룹)라 기장세액공제를 적용하지 않았습니다 — "
                              "간편장부대상자가 복식부기로 기장해 신고할 때의 공제입니다 (소득세법 제56조의2①).")
            d = replace(d, 기장세액공제=False)
    if d.성실신고확인비용:
        C = R["성실신고확인대상"]
        svc = C["사업서비스업"]["업종코드"].get(inp.업종코드)
        g = _group(inp, "장부")[0]
        lim = C["다"] if svc else (C[g] if g else None)
        if inp.수입금액_미상 and not (lim is not None and inp.총수입금액 >= lim):   # 소득금액이 기준 이상이면 수입금액도 기준 이상 — 대상 확실
            r.warnings.append("--business-income(소득금액)으로 계산해 수입금액 기준의 성실신고확인대상 여부를 판정하지 못한 채 확인비용 세액공제를 넣었습니다 — 대상자만 받습니다(조특법 제126조의6①, 시행령 제133조①).")
        elif lim is not None and inp.총수입금액 < lim:
            r.warnings.append(f"수입금액 {m(inp.총수입금액)} < 성실신고확인대상 기준 {m(lim)}이라 성실신고 확인비용 세액공제(조특법 제126조의6①: 성실신고확인대상사업자)를 적용하지 않았습니다 — "
                              "대상이 아닌데 자발적으로 확인을 받은 비용은 이 공제 대상이 아닙니다(필요경비 여부는 별도).")
            d = replace(d, 성실신고확인비용=0)
        elif lim is None:
            r.warnings.append("업종 그룹을 몰라 성실신고확인대상인지 판정하지 못한 채 확인비용 세액공제를 넣었습니다 — 대상자만 받습니다(조특법 제126조의6①). --code 로 확인하세요.")
    if (inp.세액공제 or d.기타세액공제) and not inp.총급여 and inp.방식 != "장부" and not d.성실신고확인비용:
        r.warnings.append("--credits(세액공제)를 근로소득 없이 추계(경비율)로 넣었습니다 — 보험료·의료비·교육비 특별세액공제는 근로소득자 공제이고(소득세법 제59조의4①~③), "
                          "사업소득만 있으면 성실사업자·성실신고확인대상사업자가 의료비·교육비만 받으며(조세특례제한법 제122조의3①, 보험료는 없음), 성실사업자는 장부 기장이 요건이라(소득세법 시행령 제118조의8①2호) 추계 신고로는 받을 수 없습니다. "
                          "넣은 공제가 이것이면 빼고 계산하세요 (자녀·연금계좌 등 다른 세액공제는 해당 없음).")
    only_salary = bool(inp.총급여) and not (inp.총수입금액 or inp.다른사업장_소득금액 or inp.총연금액 or inp.기타소득금액)   # 근로소득만 있는 경우
    credits = tax_credits(R, d, calc, income, inp.방식, r, business, inp.총급여, salary_income, only_salary)
    r.values["세액공제"] = credits
    if inp.외국납부세액:
        if not inp.국외원천수입 or inp.국외원천수입 > inp.총수입금액:
            raise SystemExit("--foreign-income(국외원천 수입, 총수입금액 이하)을 함께 넣어야 외국납부세액공제 한도를 계산합니다.")
        fexp = won(r.values.get("필요경비", 0) * inp.국외원천수입 / inp.총수입금액) if inp.총수입금액 else 0
        fsrc = max(inp.국외원천수입 - fexp, 0)
        if inp.공동사업_지분:
            fsrc = won(fsrc * inp.공동사업_지분)
        if relief > 0 and business > 0 and income > 0 and fsrc > 0:
            biz_tax = calc * min(business / income, 1)
            p = min(relief / biz_tax, 1) if biz_tax else 0
            out = won(fsrc * p)
            fsrc -= out
            r.warnings.append(f"세액감면을 받아 외국납부세액공제 한도의 국외원천소득에서 {m(out)}을 뺐습니다(감면 대상 국외원천소득 × 감면 비율 {p:.4f} — 소득세법 제57조① 산식 B 괄호). "
                              "국외원천소득 전부가 감면 대상 사업에서 나온 것으로 보고, 감면 비율은 '적용된 감면세액 ÷ 사업소득분 산출세액'으로 잡았습니다 — "
                              "감면한도·최저한세에 걸렸거나 감면 대상이 아닌 사업의 국외 수입이면 비율이 달라지니 확인 필요.")
        cap = won(calc * min(fsrc / income, 1)) if income else 0
        room = max(calc - relief - credits, 0)
        ftc = min(inp.외국납부세액, cap, room)
        r.add("외국납부세액공제", ftc, f"min(외국납부세액 {m(inp.외국납부세액)}, 한도 {m(cap)} = 산출세액 {m(calc)} × 국외원천소득 {m(fsrc)} ÷ 종합소득금액 {m(income)})",
              "소득세법 제57조①, 시행령 제117조", key="외국납부세액공제")
        carry = inp.외국납부세액 - ftc
        r.values["외국납부_이월"] = carry
        r.notes.append(f"국외원천소득 {m(fsrc)} = 국외원천 수입 {m(inp.국외원천수입)} − 대응 경비 {m(fexp)} (필요경비를 수입 비율로 안분 — 국세청 1인 미디어 창작자 세무 안내의 방식, 시행령 제117조②). "
                       + (f"한도를 넘은 {m(carry)}은 다음 과세기간부터 10년 동안 이월해 그 해 한도 안에서 공제합니다(소득세법 제57조②) — 이월기간에 다 못 쓰면 그 다음 해 필요경비로 넣을 수 있습니다. " if carry > 0 else "")
                       + "공제 대상은 조세조약 제한세율 이내의 외국소득세입니다(시행령 제117조①). 신고 때 외국납부세액공제신청서와 외국에서 낸 세액 증빙(애드센스 세금 정보 등)을 냅니다. "
                       "이미 신고하면서 빠뜨렸으면 경정청구(국세기본법 제45조의2)로 받습니다 — `--amend-original`과 반대로, 고친 결정세액과의 차이가 환급액입니다.")
        credits += ftc
    det = max(calc - relief - credits, 0)
    r.values["세액공제_입력합계"] = credits
    r.values["세액공제"] = min(credits, max(calc - relief, 0))        # 실제로 결정세액을 줄인 금액
    r.add("⑤ 결정세액", det, "산출세액 − 세액감면 − 세액공제" if relief else "산출세액 − 세액공제", "소득세법 제76조①", key="결정세액")

    # 무기장가산세 (추계 신고 = 장부 미기장)
    penalty = 0
    if inp.방식 != "장부":
        pr, small = R["무기장가산세율"], R["소규모사업자_직전연도수입"]
        if inp.신규사업자:
            r.notes.append(f"신규사업자는 소규모사업자라 무기장가산세가 없습니다 ({small['근거']}).")
        elif inp.직전연도수입금액 is None:
            r.warnings.append("직전연도 수입금액을 입력하지 않아 무기장가산세(추계 신고 시 산출세액의 20%)를 판정하지 않았습니다.")
        elif inp.직전연도수입금액 < small["값"]:
            r.notes.append(f"직전연도 수입 {m(inp.직전연도수입금액)} < {m(small['값'])} → 소규모사업자라 무기장가산세가 없습니다 ({small['근거']}).")
        else:
            ratio = business / income if income else 1   # 미기장 사업소득 ÷ 종합소득금액
            penalty = r.add("가산세: 장부 기록·보관 불성실(무기장)", won(calc * ratio * pr["값"]),
                            f"산출세액 {m(calc)} × (미기장 소득 ÷ 종합소득 = {ratio:.4g}) × {pct(pr['값'])}", pr["근거"], key="가산세")
        if inp.장부유형 == "복식부기":
            r.warnings.append("복식부기의무자가 재무제표 없이 추계로 신고하면 신고하지 않은 것으로 봅니다 (소득세법 제70조④). "
                              "무신고가산세(국세기본법 제47조의2) 대상이며 이 계산에는 포함하지 않았습니다.")
            P = R["가산세"]
            nofile = max(won(calc * P["무신고_일반"]), won(inp.총수입금액 * P["무신고_복식부기의무자_수입금액비율_일반"]))
            r.notes.append(f"무신고로 보면(참고 추정): 무신고가산세 ≈ max(산출세액 {m(calc)} × {pct(P['무신고_일반'])}, 수입 {m(inp.총수입금액)} × 7/10,000) = {m(nofile)} "
                           f"(제47조의2②1호, 무신고납부세액은 세액공제·기납부 전후로 달라질 수 있어 산출세액으로 근사). 무기장가산세 {m(r.values.get('가산세', 0))}와 겹치면 큰 것 하나만 적용(제47조의2⑥) — "
                           f"여기에 납부지연가산세가 더해집니다. 이 열은 '실제로 고를 수 있는 신고 방식'이 아니라 장부의 효과를 비교하는 참고값입니다.")
    r.values.setdefault("가산세", 0)

    # ⑥ 기납부세액
    wr = R["사업소득_원천징수세율"]["값"]
    withheld = won(inp.원천징수대상수입 * wr * (inp.공동사업_지분 or 1))
    if inp.원천징수대상수입 and inp.총수입금액 and inp.원천징수대상수입 <= inp.총수입금액 * 0.04:
        r.warnings.append(f"--withheld {m(inp.원천징수대상수입)}이 총수입금액의 4% 이하입니다 — 원천징수세액(3.3%)을 넣은 것이라면 잘못입니다. "
                          "--withheld 는 3.3%를 떼기 전 지급총액(원천징수 대상 수입)입니다. 예: 1,500만원을 전부 3.3% 떼고 받았으면 15000000.")
    if withheld:
        r.add("기납부: 원천징수 3%", withheld, f"{m(inp.원천징수대상수입)} × {pct(wr)}" + (f" × 손익분배 {inp.공동사업_지분:.4g}" if inp.공동사업_지분 else ""),
              R["사업소득_원천징수세율"]["근거"] + (", 소득세법 제87조①" if inp.공동사업_지분 else ""))
    if inp.기타기납부세액:
        r.add("기납부: 중간예납 등", inp.기타기납부세액, "입력값", "")
    if inp.근로소득_기납부세액:
        r.add("기납부: 근로소득 연말정산 결정세액", inp.근로소득_기납부세액, "입력값 (원천징수영수증 결정세액)", "소득세법 제76조③")
    if inp.기타소득_원천징수세액:
        r.add("기납부: 기타소득 원천징수", inp.기타소득_원천징수세액, "입력값 (소득세분)", "소득세법 제127조①6호, 제129조①6호")
    if inp.연금_기납부세액:
        r.add("기납부: 연금소득 원천징수·연말정산", inp.연금_기납부세액, "입력값 (연금소득 원천징수영수증 결정세액)", "소득세법 제143조의2·제143조의4")
    if inp.원천징수세액_직접:
        r.add("기납부: 원천징수 (입력 세액)", inp.원천징수세액_직접, "입력값 (소득세분, 지급명세서·원천징수영수증 기준)", "소득세법 제127조①")
    paid = withheld + inp.기타기납부세액 + (inp.근로소득_기납부세액 or 0) + inp.기타소득_원천징수세액 + inp.원천징수세액_직접 + inp.연금_기납부세액
    ef = efiling_credit(R, d, det + penalty - paid, r)
    if d.전자신고 and not d.기한후신고 and det + penalty - paid <= 0 and det > 0:
        E_ = R["전자신고세액공제_종소세"]
        alt = min(E_["금액"], det)
        r.warnings.append(f"전자신고세액공제를 0으로 계산했습니다: 기납부세액을 뺀 '납부할 세액'이 0 이하이기 때문입니다(조세특례제한법 제104조의8① 후단을 그렇게 읽은 것). "
                          f"신고서에서는 이 공제가 세액공제명세서를 거쳐 결정세액 계산에 들어가므로, 결정세액 {m(det)}에서 {m(alt)}을 빼 환급이 {m(alt)} 늘어나는 것으로 볼 여지가 있습니다 — "
                          "어느 쪽인지 직접 다룬 해석을 찾지 못했습니다(확인 필요). 홈택스 신고서의 세액공제 합계로 확인하세요.")
        r.values["전자신고공제_다른해석"] = alt
    due = det + penalty - paid - ef
    r.add("⑥ 납부(환급)세액", due, ("결정세액 + 가산세 − 기납부세액" if penalty else "결정세액 − 기납부세액")
          + (" − 전자신고세액공제" if ef else "") + (" → 환급" if due < 0 else ""), "", key="납부세액")

    # 지방소득세
    lcalc, lbr = progressive(base, R["개인지방소득세율"]["구간"])
    r.add("(참고) 지방소득세 산출세액", lcalc,
          f"{m(lbr['누적세액'])} + ({m(base)} − {m(lbr['초과'])}) × {pct(lbr['세율'])}" if base else "과세표준 0",
          R["개인지방소득세율"]["근거"], key="지방소득세_산출")
    # 지방세율 = 국세율 × 1/10, 공제·감면 = 소득세 공제·감면 × 10% (지방세특례제한법 제167조의2①, 전자신고세액공제 제외)
    # → 지방소득세 결정세액 ≈ 소득세 결정세액(전자신고세액공제 전) × 10%. 지방 전자신고세액공제(제167조의3)는 넣지 않음
    L = R["개인지방소득세_공제감면비율"]
    if L.get("적용기한") and inp.귀속연도 > int(L["적용기한"][:4]):
        r.warnings.append(f"지방소득세 추정은 소득세 공제·감면의 10%를 지방소득세에서 빼는 특례(지방세특례제한법 제167조의2①)를 썼는데, 이 특례의 적용기한은 {L['적용기한']}입니다. "
                          f"{inp.귀속연도}년 귀속분에 연장되는지 확인이 필요합니다 — 연장되지 않으면 지방소득세 추정이 달라집니다.")
    local_est = won(det * L["값"])
    lr = R["지방소득세_특별징수비율"]["값"]
    # 근로소득 연말정산 결정세액의 10%도 회사가 특별징수했다 (지방세법 제103조의15). 중간예납은 지방소득세에 없다
    local_paid = won(withheld * lr) + won(inp.기타소득_원천징수세액 * lr) + won((inp.근로소득_기납부세액 or 0) * lr) + won(inp.원천징수세액_직접 * lr) + won(inp.연금_기납부세액 * lr)
    local_due = local_est - local_paid
    r.add("지방소득세 납부(환급) 추정", local_due,
          f"결정세액 × {pct(L['값'])} ({m(local_est)}) − 특별징수 {m(local_paid)}",
          f"추정: {L['근거']} — 지방 전자신고세액공제·가산세 제외", key="지방소득세_납부추정")
    r.add("합계 납부(환급) 추정", due + local_due, "소득세 + 지방소득세", "", key="합계")

    if inp.총급여:
        if inp.근로소득_기납부세액 is None:
            r.warnings.append("근로소득 연말정산 결정세액(--salary-tax-paid)을 넣지 않아, 회사가 이미 뗀 근로소득세가 기납부세액에서 빠졌습니다. "
                              "⑥ 납부세액이 실제 추가 납부액보다 크게 나옵니다 — 근로소득 원천징수영수증의 결정세액을 넣으세요.")
        if not (inp.기타소득공제 or inp.세액공제):
            r.notes.append("연말정산 때 받은 소득공제·세액공제(신용카드 등 사용액, 보험료·의료비·교육비, 주택자금 등)는 넣지 않았습니다. "
                           "종합소득세 신고에서도 그대로 받으므로, 원천징수영수증의 공제 금액을 --deductions(소득공제)·--credits(세액공제)로 넣어야 정확합니다. "
                           "특별세액공제를 받았다면 근로자 표준세액공제(13만원)는 빠집니다 (소득세법 제59조의4⑨1호).")
    if (str(inp.업종코드).startswith("7011") or str(inp.업종코드) == "701301") and inp.총수입금액 > 0:
        r.warnings.append("주택임대 업종코드입니다: 1주택이면 월세가 비과세일 수 있고(소득세법 제12조2호나목, 고가·국외 주택 제외), 주택임대 총수입금액이 연 2천만원 이하이면 "
                          "분리과세와 종합과세 중 선택할 수 있습니다(제14조③7호, 제64조의2) — 이 계산은 종합과세 쪽만입니다. 분리과세 세액은 `calc.py housing-rent`로 비교하세요. "
                          "주택 수(부부 합산)와 사업자등록(미등록 가산세 제81조의12)을 먼저 확인하세요.")
    if inp.총수입금액 > 0:   # 사업소득이 없으면 장부 의무·성실신고 판정은 의미가 없다
        check_eligibility(inp, r)
        check_diligent_filing(inp, r)
    if r.values.get("성실신고확인대상"):
        G = R["성실신고확인대상"]["미제출_가산세"]
        a1 = won(calc * min(business / income, 1) * G["산출세액비율"]) if income else 0
        a2 = won(inp.총수입금액 * G["수입금액비율"])
        r.values["성실신고확인서_미제출가산세"] = max(a1, a2)
        r.notes.append(f"성실신고확인서를 6월 30일까지 내지 않으면 가산세 {m(max(a1, a2))} = max(산출세액 × 사업소득 비율 × 5% = {m(a1)}, 수입금액 × 2/10,000 = {m(a2)}) — {G['근거']}. "
                       "산출세액이 없어도 붙습니다(같은 조 ③). 이 계산에는 넣지 않았습니다.")
    if inp.총수입금액 > 0 and inp.방식 == "장부" and not d.기장세액공제 and r.values.get("장부의무") not in ("복식부기의무자", None) and inp.장부유형 != "복식부기":
        r.notes.append("간편장부대상자가 복식부기로 기장해 신고하면 기장세액공제(산출세액의 20%, 한도 100만원) 대상일 수 있습니다 (소득세법 제56조의2)." + (" 다만 이 조문은 '제70조 또는 제74조에 따른 과세표준확정신고'를 요건으로 하여 기한 후 신고에도 되는지는 확인 필요입니다." if d.기한후신고 else ""))
    if not d.전자신고 and not d.기한후신고 and det > 0:
        E = R["전자신고세액공제_종소세"]
        r.notes.append(f"직접 홈택스로 전자신고하면 전자신고세액공제 {m(E['금액'])}원을 더 받을 수 있습니다 ({E['근거']}) — 법정신고기한 안에 하는 확정신고만 대상이고, 기한이 지났으면 --late-filing 으로 계산합니다(기한 후 신고는 공제 없음).")
    r.notes += [
        "무기장가산세 외의 가산세(무신고·납부지연 등), 감면 판정, 다른 종합소득 합산은 포함하지 않았습니다. "
        "지방소득세 추정에도 가산세는 넣지 않았습니다.",
        "공제 요건(부양가족 소득·나이, 성실사업자 요건 등)은 입력한 대로 적용했습니다. 요건 충족 여부는 별도로 확인이 필요합니다.",
        "추정 계산이며 실제 결정세액과 다를 수 있습니다. 신고 전 홈택스 모의계산 또는 세무사 확인을 권장합니다.",
    ]
    return r
