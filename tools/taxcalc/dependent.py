"""건강보험 피부양자 자격 판정 (소득·재산요건). 부양요건은 원문 조건을 보여 주기만 한다.

- 규칙은 reference/rules/<연도>.json 의 "건강보험_피부양자" — 건강보험 규칙과 같이 연도는 판정(부과)연도다.
- 어느 해(N) 소득 자료는 N+1년 11월부터 판정에 쓰인다 (국민건강보험법 시행령 제41조③, 시행규칙 별표 1의2 제1호가목).
- 판정은 입력값에 따른 추정이다. 자격 취득·상실은 국민건강보험공단이 확인한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .common import Result, m
from .health_insurance import rule_for

OK, NO, CHECK, SKIP = "충족", "불충족", "확인 필요", "미판정"


@dataclass
class DependentInput:
    소득귀속연도: int
    관계: str = "배우자"             # 규칙 부양요건의 키
    동거: bool = True
    사업자등록: bool = False
    사업소득금액: int = 0            # 총수입금액 − 필요경비 (소득세법 제19조②)
    주택임대소득: bool = False       # 사업자등록이 없어도 주택임대소득이 있으면 500만원 예외 없음
    장애인_유공자: bool = False      # 등록 장애인, 상이등급 국가유공자 등·보훈보상대상자
    금융소득: int = 0
    근로소득: int = 0
    연금소득: int = 0
    기타소득금액: int = 0
    재산세과세표준: int | None = None
    기혼: bool = False
    동거_미확인: bool = False        # 동거 여부를 모름 → 동거·비동거 조건을 모두 본다
    배우자_소득합계: int | None = None   # 기혼이면 배우자도 소득요건 가·나목을 충족해야 한다 (별표 1의2 제1호라목)
    배우자_사업소득금액: int = 0
    배우자_사업자등록: bool = False


def relations(year: int) -> list[str]:
    return [x["키"] for x in rule_for(year, "건강보험_피부양자")[0]["부양요건"]]


def _ga_na(text: str) -> str:
    """별표 1 칸에 ○ 이 둘 이상이면 관계 칸의 가·나 순서로 붙여 어느 줄이 어느 경우인지 보이게 한다."""
    parts = [x.strip() for x in text.split("○") if x.strip()]
    return " / ".join(f"{'가나다라'[i]}. {x}" for i, x in enumerate(parts)) if len(parts) > 1 else text


def calculate(inp: DependentInput) -> Result:
    N = inp.소득귀속연도
    D, est = rule_for(N + 1, "건강보험_피부양자")
    row = next((x for x in D["부양요건"] if x["키"] == inp.관계), None)
    if row is None:
        raise SystemExit(f"관계는 {', '.join(x['키'] for x in D['부양요건'])} 중 하나입니다.")
    r = Result(f"{N}년 귀속 소득 기준 건강보험 피부양자 요건 판정 — {inp.관계} ({N + 1}년 11월부터 적용되는 자료)")
    verdicts: list[str] = []

    # ── 부양요건 (별표 1) — 조건만 보여 준다
    def support(key: str) -> str:
        plain = row[key].replace("○", "").strip()
        return OK if re.fullmatch(r"(부양 인정\s*)+", plain) else NO if plain == "부양 불인정" else CHECK

    if inp.동거_미확인:
        vs = {k: support(k) for k in ("동거", "비동거")}
        v = OK if set(vs.values()) == {OK} else CHECK
        verdicts.append(v)
        r.add(f"부양요건: 동거 여부 모름 — {v}", None, f"{row['관계']}: 동거 시 {_ga_na(row['동거'])} / 비동거 시 {_ga_na(row['비동거'])}",
              "국민건강보험법 시행규칙 별표 1 제" + str(row["번호"]) + "호", key="부양요건")
        if v != OK:
            r.warnings.append(f"동거 여부에 따라 부양요건이 갈립니다 (동거 {vs['동거']}, 비동거 {vs['비동거']}). 함께 사는지 확인하세요 — 따로 살면 --apart.")
    else:
        cond = row["동거" if inp.동거 else "비동거"]
        v = support("동거" if inp.동거 else "비동거")
        verdicts.append(v)
        r.add(f"부양요건: {'동거' if inp.동거 else '비동거'} — {v}", None, f"{row['관계']}: {_ga_na(cond)}", "국민건강보험법 시행규칙 별표 1 제" + str(row["번호"]) + "호", key="부양요건")
        if inp.동거 and row["동거"] != row["비동거"]:
            r.notes.append(f"--apart 를 주지 않아 직장가입자와 함께 사는 것으로 봤습니다. 따로 살면 조건이 '{row['비동거']}'로 바뀌니 --apart 로 다시 판정하세요 (모르면 --cohabit-unknown).")
    if v == CHECK:
        r.notes.append("부양요건은 다른 가족의 동거 여부와 보수·소득 유무에 달려 있어 판정하지 않았습니다. 위 조건에 해당하는지 확인하세요.")
    if inp.관계 == "형제자매":
        A = D["형제자매_나이"]
        r.notes.append(f"형제·자매는 {A['미만']}세 미만, {A['이상']}세 이상, 등록 장애인, 상이등급 판정을 받은 국가유공자 등·보훈보상대상자만 피부양자가 될 수 있습니다 (별표 1 제10호).")

    # ── 소득요건 가목: 소득 합계
    fin = inp.금융소득 if inp.금융소득 > D["금융소득_미합산_이하"] else 0
    biz = max(inp.사업소득금액, 0)
    total = biz + fin + inp.근로소득 + inp.연금소득 + inp.기타소득금액
    v1 = OK if total <= D["소득합계_이하"] else NO
    verdicts.append(v1)
    r.add(f"소득요건 가: 소득 합계 {m(D['소득합계_이하'])} 이하 — {v1}", total,
          f"사업 {m(biz)} + 금융 {m(fin)} + 근로 {m(inp.근로소득)} + 연금 {m(inp.연금소득)} + 기타 {m(inp.기타소득금액)}",
          "국민건강보험법 시행규칙 별표 1의2 제1호가목, 시행령 제41조①", key="소득합계")
    if v1 == OK and total * 10 >= D["소득합계_이하"] * 9:
        r.warnings.append(f"소득 합계 {m(total)}이 기준 {m(D['소득합계_이하'])}까지 {m(D['소득합계_이하'] - total)} 남았습니다. "
                          f"다음 해 소득이 조금만 늘어도 {N + 2}년 11월 판정부터 불충족이 될 수 있습니다(시행령 제41조③).")
    if inp.금융소득 and not fin:
        r.notes.append(f"금융소득 {m(inp.금융소득)}은 연 {m(D['금융소득_미합산_이하'])} 이하라 합산하지 않았습니다 (시행규칙 제44조① 단서의 방식).")

    # ── 소득요건 나목: 사업소득
    exc = (not inp.사업자등록 and not inp.주택임대소득) or inp.장애인_유공자
    L = D["사업소득_예외_이하"]
    if inp.사업소득금액 > 0:
        if exc:
            v2 = OK if inp.사업소득금액 <= L else NO
            f2 = (f"{'사업자등록 없음' if not inp.사업자등록 else '장애인·국가유공자 등'} → 사업소득 {m(inp.사업소득금액)} "
                  f"{'≤' if v2 == OK else '>'} {m(L)}" + (" → 없는 것으로 봄" if v2 == OK else ""))
        else:
            v2 = NO
            why = "사업자등록이 있음" if inp.사업자등록 else "사업자등록이 없어도 주택임대소득이 있음"
            f2 = f"{why} → 사업소득 {m(inp.사업소득금액)}이 있으면 금액과 무관하게 불충족"
    elif inp.사업자등록 or inp.주택임대소득:
        v2 = CHECK
        f2 = f"사업자등록(또는 주택임대)이 있고 사업소득금액이 {m(inp.사업소득금액)} — '사업소득이 없을 것'에 해당하는지 조문에 없음"
        r.warnings.append("사업자등록이 있는데 사업소득금액이 0원 이하(결손 포함)인 경우를 '사업소득 없음'으로 보는지는 법령에 없습니다 → 국민건강보험공단 확인 필요.")
    else:
        v2, f2 = OK, "사업소득 없음"
    if exc and v2 == OK and inp.사업소득금액 * 10 >= L * 9:
        r.warnings.append(f"사업소득금액 {m(inp.사업소득금액)}이 기준 {m(L)}과 같거나 가깝습니다. 1원이라도 넘으면 불충족이므로 "
                          "종합소득세 신고서(또는 소득금액증명)의 사업소득금액으로 확인하세요.")
    if exc and v2 == OK and inp.사업소득금액 > 0:
        r.warnings.append("사업소득은 '소득세법 제19조에 따른 소득'(시행령 제41조①3호), 곧 총수입금액에서 필요경비를 뺀 사업소득금액(소득세법 제19조②)으로 넣었습니다. "
                          "총수입금액으로 넣으면 500만원 예외·소득 합계 판정이 달라지니, 공단이 쓰는 금액(국세청 연계 소득금액)을 확인하세요.")
    if inp.사업소득금액 > 0:
        r.notes.append("사업소득금액은 총수입금액에서 필요경비를 뺀 금액입니다. 이미 신고한 연도는 신고서의 사업소득금액을 넣고, "
                       "경비율(추계)로 신고했다면 실제 경비가 아니라 경비율을 적용한 금액입니다 (`calc.py income`으로 계산).")
    verdicts.append(v2)
    r.add(f"소득요건 나: 사업소득이 없을 것 — {v2}", inp.사업소득금액, f2, "국민건강보험법 시행규칙 별표 1의2 제1호나목", key="사업소득")

    # ── 재산요건
    P = inp.재산세과세표준
    if P is None:
        v3, f3 = SKIP, "재산세 과세표준 합을 입력하지 않음 (--property-base)"
    elif inp.관계 == "형제자매":
        lim = D["재산_과표_형제자매_이하"]
        v3 = OK if P <= lim else NO
        f3 = f"형제·자매: {m(P)} {'≤' if v3 == OK else '>'} {m(lim)}"
    elif P <= D["재산_과표_이하"]:
        v3, f3 = OK, f"{m(P)} ≤ {m(D['재산_과표_이하'])}"
    elif P <= D["재산_과표_상한"]:
        lim = D["재산_과표_초과구간_소득_이하"]
        v3 = OK if total <= lim else NO
        f3 = f"{m(D['재산_과표_이하'])} < {m(P)} ≤ {m(D['재산_과표_상한'])} → 소득 합계 {m(total)} {'≤' if v3 == OK else '>'} {m(lim)}"
    else:
        v3, f3 = NO, f"{m(P)} > {m(D['재산_과표_상한'])}"
    verdicts.append(v3)
    r.add(f"재산요건: 재산세 과세표준 합 — {v3}", P, f3, "국민건강보험법 시행규칙 별표 1의2 제2호", key="재산과표")

    # ── 기혼: 배우자도 소득요건(가·나목)을 충족해야 한다 (별표 1의2 제1호라목)
    if inp.배우자_소득합계 is not None and inp.관계 != "배우자":
        st = inp.배우자_소득합계
        sv1 = OK if st <= D["소득합계_이하"] else NO
        sb = inp.배우자_사업소득금액
        if sb <= 0:
            sv2 = CHECK if inp.배우자_사업자등록 else OK
        else:
            sv2 = NO if inp.배우자_사업자등록 else (OK if sb <= L else NO)
        verdicts += [sv1, sv2]
        r.add(f"배우자 소득요건 가: 소득 합계 {m(D['소득합계_이하'])} 이하 — {sv1}", st, "배우자의 소득 합계 (입력값)", "국민건강보험법 시행규칙 별표 1의2 제1호가목·라목", key="배우자_소득합계")
        r.add(f"배우자 소득요건 나: 사업소득이 없을 것 — {sv2}", sb,
              ("사업자등록 있음" if inp.배우자_사업자등록 else "사업자등록 없음") + f" → 사업소득금액 {m(sb)}", "국민건강보험법 시행규칙 별표 1의2 제1호나목·라목", key="배우자_사업소득")
        r.values["배우자_소득요건"] = NO if NO in (sv1, sv2) else CHECK if CHECK in (sv1, sv2) else OK
        r.notes.append("배우자가 같은 직장가입자의 피부양자라면 배우자 자신의 재산요건·부양요건은 배우자를 대상으로 따로 판정하세요 (--relation 은 직장가입자와의 관계).")

    final = NO if NO in verdicts else CHECK if (CHECK in verdicts or SKIP in verdicts) else OK
    label = {OK: "요건 충족 (추정)", NO: "요건 불충족 (추정) — 지역가입자 또는 직장가입자로 전환", CHECK: "확인 필요 — 판정하지 못한 요건이 있음"}[final]
    r.add("종합", None, label, "국민건강보험법 제5조②, 시행규칙 제2조①", key="종합")
    r.values.update(판정=final, 부양요건=verdicts[0], 소득요건_합계=v1, 소득요건_사업소득=v2, 재산요건=v3)

    if est:
        r.warnings.append(f"{N + 1}년 판정 기준은 아직 규칙에 없어 {D['부과연도']}년 값으로 추정했습니다.")
    if inp.기혼 and inp.관계 != "배우자" and inp.배우자_소득합계 is None:
        r.warnings.append("기혼자는 부부 모두 소득요건을 충족해야 합니다 (별표 1의2 제1호라목). --spouse-income <배우자 소득 합계> (사업소득이 있으면 --spouse-business, 등록이 있으면 --spouse-registered)로 함께 판정하세요.")
    r.warnings.append("입력값에 따른 추정입니다. 피부양자 자격의 취득·상실은 국민건강보험공단(☎ 1577-1000)이 확인합니다.")
    r.notes.append("소득 합계는 보험료와 같은 방식(사업소득은 필요경비를 뺀 사업소득금액, 금융소득 1천만원 이하 미합산, 근로·연금소득은 전액)으로 계산했습니다. "
                   "별표 1의2는 소득 종류(시행령 제41조①)만 인용하므로 산정 방법은 공단에서 확인하세요.")
    r.notes.append(f"{N}년 소득 자료는 {N + 1}년 11월부터 판정에 쓰입니다 (시행령 제41조③). 요건을 충족하지 않으면 공단이 확인한 날의 다음 날 자격을 잃습니다 (시행규칙 제2조③9호).")
    if final == NO:
        r.notes.append(f"피부양자에서 빠지면 지역가입자가 되어 소득분 + 재산분 보험료가 붙습니다: `python tools/calc.py health-insurance --year {N} --type 지역 --business-income {max(inp.사업소득금액, 0)}" + (f" --property-base {inp.재산세과세표준}" if getattr(inp, "재산세과세표준", 0) else " --property-base <세대 재산세 과세표준>") + "` 로 추정하세요. "
                       "상실 시점: 원칙은 공단이 요건 불충족을 확인한 날의 다음 날(시행규칙 제2조③9호)이지만, 사업소득 발생을 신고(시행령 제41조의2③)했거나 공단이 확인한 경우의 특례(같은 항 10·11호 — 사업소득이 발생한 달 기준)가 있어 정기 반영(다음 해 11월)보다 빨라질 수 있습니다. 공단(1577-1000) 확인.")
    if inp.주택임대소득 and not inp.사업자등록:
        r.notes.append("주택임대소득이 있으면 사업자등록이 없어도 500만원 예외를 받지 못합니다 (별표 1의2 제1호나목1)).")
    return r
