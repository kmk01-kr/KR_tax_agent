"""감가상각비(상각범위액) 계산 — 장부로 신고하는 사업자의 사업용 자산 (소득세법 제33조①6호, 시행령 제62조~제71조).

    상각범위액 = 정액법: 취득가액 × 상각률 / 정률법: 미상각잔액 × 상각률  (× 사용 월수 ÷ 12, 취득·개시·폐업 연도)
    상각률은 내용연수별로 법인세법 시행규칙 별표 4 (소득세법 시행규칙 제32조①이 준용)
    내용연수는 기준내용연수 ± 25% 범위에서 신고한 것, 신고하지 않으면 기준내용연수 (시행령 제63조①2호)
    즉시상각: 거래단위별 100만원 이하(시행령 제67조④), 개인용 컴퓨터·전화기·공구·가구 등은 금액과 관계없이(⑦) 사용한 해에 필요경비로 계상할 수 있다.

판단은 하지 않는다 — 즉시상각과 나눠 상각하는 것 중 무엇을 고를지는 사용자가 정한다(그 해 소득과 세율에 따라 유불리가 다르다).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .common import Result, m, pct, rules, won

# 자산 이름 → (별표 5 구분, 즉시상각 금액무관 자산 이름 또는 None, 건축물 여부)
ASSETS = {
    "비품": ("구분1", None, False), "기구": ("구분1", None, False), "금형": ("구분1", None, False),
    "차량": ("구분1", None, False), "공구": ("구분1", "공구", False),
    "개인용컴퓨터": ("구분1", "개인용 컴퓨터", False), "컴퓨터": ("구분1", "개인용 컴퓨터", False), "노트북": ("구분1", "개인용 컴퓨터", False),
    "전화기": ("구분1", "전화기", False), "휴대폰": ("구분1", "전화기", False),
    "모니터": ("구분1", "개인용 컴퓨터", False), "컴퓨터주변기기": ("구분1", "개인용 컴퓨터", False), "프린터": ("구분1", "개인용 컴퓨터", False),
    "가구": ("구분1", "가구", False), "전기기구": ("구분1", "전기기구", False), "가스기기": ("구분1", "가스기기", False),
    "가정용기구비품": ("구분1", "가정용 기구 및 비품", False), "시계": ("구분1", "시계", False), "시험기기": ("구분1", "시험기기", False),
    "측정기기": ("구분1", "측정기기", False), "간판": ("구분1", "간판", False),
    "선박": ("구분2", None, False), "항공기": ("구분2", None, False),
    "건물_일반": ("구분3", None, True), "건물_철근콘크리트": ("구분4", None, True),
    "인테리어": ("업종별", None, False), "업종별자산": ("업종별", None, False), "기계장치": ("업종별", None, False),
    "기타": (None, None, False),
}


@dataclass
class DepreciationInput:
    귀속연도: int
    취득가액: int
    사용개시일: dt.date                # 사업에 쓰기 시작한 날 (보통 취득일)
    자산: str = "비품"
    상각방법: str | None = None        # 정률법 | 정액법 — 신고하지 않았으면 None (무신고 방법)
    내용연수: int | None = None        # 신고한 내용연수 — 없으면 기준내용연수 (기타 자산은 필수)
    사업개시_확장용: bool = False      # 사업 개시·확장을 위해 취득 → 100만원 즉시상각 제외 (제67조④2호)
    대량보유: bool = False             # 고유업무 성질상 대량 보유 → 100만원 즉시상각 제외 (제67조④1호)
    폐업일: dt.date | None = None
    상각누계액: int | None = None      # 귀속연도 전까지 필요경비로 계상한(추계 연도는 의제된) 상각액 합계 — 주면 앞선 해 가정 대신 이 값을 쓴다
    ksic: str = ""                     # 업종별 자산(인테리어·기계장치): 그 자산을 쓰는 업종의 한국표준산업분류 코드
    업종코드: str = ""                  # 또는 국세청 업종코드 (KSIC 연계표로 찾음)


def industry_life(D: dict, ksic: str = "", code: str = "") -> tuple[dict, str, list[str]]:
    """업종별 자산의 기준내용연수 (법인세법 시행규칙 별표 6). (구분 dict, 설명, 확인 필요 문구)"""
    T = D.get("업종별자산")
    if not T:
        raise SystemExit("이 귀속연도 규칙에는 업종별 자산 내용연수표가 없습니다 (2023년 귀속은 KSIC 10차 기준의 2018년판 별표 6) — --life <연수>로 넣으세요.")
    if ksic:
        codes, src = [ksic.strip().upper().lstrip("ABCDEFGHIJKLMNOPQRSTU") or ksic], f"KSIC {ksic}"
    elif code:
        from .industry_groups import ksic_links
        links = ksic_links().get(code, [])
        codes = sorted({x["KSIC11"] for x in links})
        if not codes:
            raise SystemExit(f"업종코드 {code}의 KSIC 연계가 없습니다 — 그 자산을 쓰는 업종의 KSIC 코드를 --ksic 로 넣으세요 (`python tools/industry.py {code}`).")
        src = f"업종코드 {code} → KSIC {', '.join(codes)}"
    else:
        raise SystemExit("업종별 자산(인테리어·기계장치 등)은 --ksic <KSIC 코드> 또는 --code <업종코드>가 필요합니다 (내용연수가 업종마다 다름, 별표 6). 직접 정하려면 --life.")
    found, checks = {}, []
    if ksic and code:   # 둘 다 주면 --ksic 기준. 업종코드 연계와 다르면 알린다
        from .industry_groups import ksic_links
        linked = sorted({x["KSIC11"] for x in ksic_links().get(code, [])})
        if linked and not any(x.startswith(codes[0]) or codes[0].startswith(x) for x in linked):
            checks.append(f"--ksic {ksic}은 업종코드 {code}의 연계 KSIC({', '.join(linked)})와 다릅니다 — --ksic 기준으로 찾았습니다(그 자산을 실제로 쓰는 업종인지 확인).")
    for k in codes:
        if not k[:2].isdigit():
            raise SystemExit(f"--ksic {k}: 숫자 코드(예: 56111, 85501)로 넣습니다.")
        longer = [e for e in T["예외"] if e["KSIC"].startswith(k) and len(e["KSIC"]) > len(k)]
        if longer:
            raise SystemExit(f"KSIC {k} 아래에 구분이 다른 업종이 있습니다 ({', '.join(e['KSIC'] + '=구분 ' + e['구분'] for e in longer)}, 별표 6 단서) — 5자리 세세분류 코드로 넣으세요.")
        hit = max((e for e in T["예외"] if k.startswith(e["KSIC"])), key=lambda e: len(e["KSIC"]), default=None)
        g = hit["구분"] if hit else next((g for g, v in T["구분"].items() if k[:2] in v["중분류"]), None)
        if g is None:
            raise SystemExit(f"KSIC {k}: 중분류 {k[:2]}이(가) 별표 6 표에 없습니다 — --life 로 넣으세요 (확인 필요).")
        found[k] = (g, f"예외 {hit['KSIC']}" if hit else f"중분류 {k[:2]}")
        for e in T["일부예외"]:
            if k.startswith(e["KSIC"]) or e["KSIC"].startswith(k):
                checks.append(f"KSIC {e['KSIC']} 중 일부는 다른 구분입니다: {e['내용']} (별표 6 단서) — 해당하면 --life 로 그 구분의 연수를 넣으세요.")
    gs = sorted({g for g, _ in found.values()})
    if len(gs) > 1:
        raise SystemExit(f"{src}: 연계된 KSIC마다 구분이 다릅니다 ({', '.join(f'{k}=구분 {g}' for k, (g, _) in found.items())}) — 실제 업종의 KSIC를 --ksic 로 넣으세요.")
    g = gs[0]
    G = T["구분"][g]
    why = f"별표 6 구분 {g}: {G['연수']}년({G['하한']}~{G['상한']}년) — {src}, " + ", ".join(sorted({w for _, w in found.values()}))
    return {**G, "구분": g}, why, checks


def months_used(start: dt.date, year: int, end: dt.date | None = None) -> int:
    """그 해 사업에 사용한 월수 (역에 따라, 1월 미만은 1월 — 시행령 제62조①)."""
    a = max(start, dt.date(year, 1, 1))
    b = min(end or dt.date(year, 12, 31), dt.date(year, 12, 31))
    if b < a:
        return 0
    return (b.year - a.year) * 12 + b.month - a.month + 1


def calculate(inp: DepreciationInput) -> Result:
    R = rules(inp.귀속연도)
    D = R.get("감가상각")
    if not D:
        raise SystemExit(f"{inp.귀속연도}년 귀속 규칙에 감가상각이 없습니다.")
    if inp.자산 not in ASSETS:
        raise SystemExit(f"--asset 는 {', '.join(ASSETS)} 중 하나입니다 (인테리어·기계장치는 --ksic 또는 --code 로 업종별 내용연수, 그 밖은 '기타' + --life).")
    if inp.취득가액 < 1:
        raise SystemExit("--cost: 취득가액은 1원 이상으로 넣습니다 (부가세를 매입세액으로 공제받았으면 공급가액, 못 받았으면 부가세 포함 금액).")
    if inp.사용개시일.year > inp.귀속연도:
        raise SystemExit(f"--start {inp.사용개시일}: 사용 시작일이 {inp.귀속연도}년보다 뒤입니다.")
    grp, quick, building = ASSETS[inp.자산]
    r = Result(f"{inp.귀속연도}년 귀속 감가상각비 — {inp.자산}, 취득가액 {m(inp.취득가액)}, {inp.사용개시일} 사용 시작")
    r.mark_provisional(R)
    if inp.자산 == "금형" and grp and grp != "업종별" and "금형" not in D["기준내용연수"][grp]["자산"]:
        r.warnings.append(f"{inp.귀속연도}년 귀속에 적용되는 법인세법 시행규칙 별표 5의 구분 1({D['기준내용연수'][grp]['자산']})에는 금형이 없습니다 — "
                          "금형이 구분 1에 들어간 것은 그 뒤 개정입니다. 이 해에는 업종별 자산(별표 6)의 내용연수를 써야 할 수 있으니 "
                          "--asset 기타 --life <연수>로 계산할지 확인하세요(확인 필요). 아래는 구분 1(5년)로 계산한 값입니다.")

    # 즉시상각 (사용한 해에 한해)
    first_year = inp.사용개시일.year == inp.귀속연도
    Q = D["즉시상각_금액무관"]
    if quick and quick in Q["자산"]:
        if first_year:
            r.add("즉시상각 가능액 (금액 관계없이)", inp.취득가액, f"'{quick}'는 사업에 사용한 해에 필요경비로 계상하면 전액 필요경비", "소득세법 시행령 제67조⑦", key="즉시상각")
            if quick == "전기기구":
                r.warnings.append("'전기기구'(시행령 제67조⑦2호)는 법령에 정의가 없습니다 — 카메라·영상·음향 장비 등이 여기에 드는지는 확인 필요입니다(예규·세무사 확인). 아니라면 --asset 비품으로 다시 계산하세요.")
        else:
            r.notes.append(f"'{quick}'는 금액과 관계없이 사용한 해({inp.사용개시일.year}년)에 필요경비로 계상할 수 있었습니다(시행령 제67조⑦). 그 해에 계상하지 않았다면 아래처럼 나눠 상각합니다.")
    elif inp.취득가액 <= D["즉시상각_거래단위_이하"] and not (inp.사업개시_확장용 or inp.대량보유):
        if first_year:
            r.add("즉시상각 가능액 (100만원 이하)", inp.취득가액, f"거래단위별 취득가액 {m(inp.취득가액)} ≤ {m(D['즉시상각_거래단위_이하'])} → 사업에 제공한 해의 필요경비", "소득세법 시행령 제67조④", key="즉시상각")
    elif inp.취득가액 > D["즉시상각_거래단위_이하"] and first_year:
        r.notes.append(f"취득가액 {m(inp.취득가액)}이 거래단위별 {m(D['즉시상각_거래단위_이하'])}을 넘어 100만원 이하 즉시상각(시행령 제67조④) 대상이 아닙니다. "
                       "여러 물건을 한꺼번에 샀다면 독립적으로 쓸 수 있는 물건 하나하나가 거래단위입니다(⑤). 개인용 컴퓨터·주변기기·전화기·공구·가구 등은 금액과 관계없이 즉시상각할 수 있습니다(⑦) — --asset 으로 고르세요. ⑦은 열거된 자산만이라, 카메라·영상·음향 장비 등이 ⑦2호 '전기기구'에 드는지는 법령에 정의가 없어 확인 필요입니다(`case-research`로 예규 확인).")
    elif inp.취득가액 <= D["즉시상각_거래단위_이하"]:
        r.notes.append(f"100만원 이하지만 {'사업 개시·확장을 위해 취득한' if inp.사업개시_확장용 else '고유업무상 대량 보유하는'} 자산이라 즉시상각 대상이 아닙니다 ({D['즉시상각_제외']}).")

    # 내용연수·상각방법
    if grp == "업종별" and inp.내용연수 and not (inp.ksic or inp.업종코드):
        life = inp.내용연수
        life_why = f"입력한 내용연수 {life}년 (업종별 기준내용연수는 별표 6 — --ksic 또는 --code 를 넣으면 범위를 확인합니다)"
    elif grp == "업종별" and inp.내용연수 and not D.get("업종별자산"):
        life = inp.내용연수
        life_why = f"입력한 내용연수 {life}년"
        r.warnings.append(f"{inp.귀속연도}년 귀속에 적용되는 별표 6(2018년판, KSIC 10차)은 규칙에 없어 업종코드·KSIC로 범위를 확인하지 않았습니다 — 입력한 연수가 그 업종의 내용연수범위 안인지 확인 필요.")
    elif grp == "업종별":
        G, src, checks = industry_life(D, inp.ksic, inp.업종코드)
        r.warnings += checks
        if inp.ksic and inp.업종코드:
            from .industry_groups import ksic_links
            if not ksic_links().get(inp.업종코드):
                r.notes.append(f"업종코드 {inp.업종코드}는 KSIC 연계표에 없어 --ksic {inp.ksic}만으로 찾았습니다 (`python tools/industry.py {inp.업종코드}`로 코드 확인).")
        life = inp.내용연수 or G["연수"]
        if not G["하한"] <= life <= G["상한"]:
            if not any("일부는 다른 구분" in c for c in checks):
                raise SystemExit(f"--life {life}: 이 업종 자산의 내용연수범위는 {G['하한']}~{G['상한']}년입니다 (기준 {G['연수']}년, 법인세법 시행규칙 별표 6).")
            r.warnings.append(f"입력한 내용연수 {life}년은 구분 {G['구분']}의 범위({G['하한']}~{G['상한']}년) 밖입니다 — 위 단서의 다른 구분에 해당한다고 보고 그대로 계산했습니다(확인 필요).")
        life_why = (f"신고 내용연수 {life}년 (범위 {G['하한']}~{G['상한']}년)" if inp.내용연수 else f"기준내용연수 {life}년 (신고하지 않음)") + f" — {src}"
        if inp.자산 == "인테리어":
            r.notes.append("임차한 매장·사무실의 칸막이·실내 인테리어 공사비는 자본적 지출로, 업종별 자산의 기준내용연수로 상각한다는 회신이 있습니다(소득46011-21249, 2000.10.20.). "
                           "다만 자산의 구조·용도·이용 실질에 따라 건축물(별표 5) 내용연수를 적용할 수도 있다고 봅니다(서일46011-10554, 2003.05.01.) — 자기 건물의 부속설비는 원칙적으로 건축물에 포함(별표 5 비고 2). "
                           "임차 종료로 철거·폐기하면 남은 장부가액을 그해 필요경비로 처리한다는 회신이 있습니다(법인세과-2504, 2008.09.18. — 법인세 사례). 유사 사례의 판단이며 세무사 확인을 권장합니다.")
    elif grp:
        if inp.ksic or inp.업종코드:
            r.notes.append(f"{inp.자산}은(는) 별표 5(건축물 등·업종 공통 자산) 자산이라 업종코드·KSIC는 쓰지 않았습니다 — 업종별 내용연수(별표 6)는 인테리어·기계장치 등 업종별 자산에만 씁니다.")
        G = D["기준내용연수"][grp]
        life = inp.내용연수 or G["연수"]
        if not G["하한"] <= life <= G["상한"]:
            raise SystemExit(f"--life {life}: {inp.자산}의 내용연수범위는 {G['하한']}~{G['상한']}년입니다 (기준 {G['연수']}년 ± {pct(D['내용연수범위_가감비율'])}, 법인세법 시행규칙 별표 5).")
        life_why = (f"신고 내용연수 {life}년 (범위 {G['하한']}~{G['상한']}년)" if inp.내용연수 else f"기준내용연수 {life}년 (신고하지 않음)") + f" — 별표 5 {grp}: {G['자산']}"
    else:
        if inp.ksic or inp.업종코드:
            r.notes.append("'기타' 자산은 입력한 내용연수로만 계산하고 업종코드·KSIC는 쓰지 않았습니다 — 업종별 기준내용연수로 범위까지 확인하려면 --asset 업종별자산.")
        if not inp.내용연수:
            raise SystemExit("'기타' 자산은 --life 로 내용연수를 넣습니다 (업종별 기준내용연수는 법인세법 시행규칙 별표 6). "
                             "임차 매장 인테리어도 업종별 자산의 기준내용연수를 씁니다 (소득46011-21249).")
        life = inp.내용연수
        life_why = f"입력한 내용연수 {life}년 (업종별 기준내용연수는 별표 6에서 확인)"
    if str(life) not in D["상각률"]:
        raise SystemExit(f"--life {life}: 상각률표(별표 4)에는 2~60년만 있습니다.")
    method = inp.상각방법 or (D["무신고_상각방법"]["건축물"] if building else D["무신고_상각방법"]["건축물외_유형자산"])
    if building and method != "정액법":
        raise SystemExit("건축물은 정액법만 쓸 수 있습니다 (시행령 제64조①1호).")
    rate = D["상각률"][str(life)][method]
    r.add("내용연수", None, life_why, "소득세법 시행령 제63조①2호, 소득세법 시행규칙 제32조①, 법인세법 시행규칙 제15조③")
    r.add("상각방법·상각률", None, f"{method}{'' if inp.상각방법 else ' (신고하지 않아 시행령 제64조④)'} — 내용연수 {life}년 {method} 상각률 {rate:g}",
          "소득세법 시행령 제64조①④, 법인세법 시행규칙 제15조②")

    # 연도별 상각범위액 (매년 상각범위액만큼 계상했다고 가정)
    cost, bv, residual_done = inp.취득가액, inp.취득가액, False
    res = D["정률법_잔존가액_비율"]
    target = 0
    years = range(inp.사용개시일.year, inp.귀속연도 + 1)
    if inp.상각누계액 is not None and inp.사용개시일.year < inp.귀속연도:
        if not 0 <= inp.상각누계액 <= inp.취득가액:
            raise SystemExit("--accumulated 는 0 이상, 취득가액 이하입니다.")
        bv = inp.취득가액 - inp.상각누계액
        residual_done = bv <= cost * res
        if residual_done and bv > 0 and method != "정액법":
            r.warnings.append(f"입력한 누계로 남은 금액 {m(bv)}이 이미 취득가액의 {pct(res)} 이하입니다. 정률법 잔존가액은 미상각잔액이 처음으로 5% 이하가 되는 해에 그 해 상각범위액에 더하므로(시행령 제71조) 그 해가 언제였는지에 따라 달라집니다 — 아래는 계속 정률로 나눈 금액이며, 남은 금액 처리는 확인 필요입니다.")
        r.add(f"{inp.귀속연도 - 1}년 말 미상각잔액", bv, f"취득가액 {m(cost)} − 입력한 상각누계액 {m(inp.상각누계액)}", "소득세법 시행령 제62조①")
        years = range(inp.귀속연도, inp.귀속연도 + 1)
    for y in years:
        mo = months_used(inp.사용개시일, y, inp.폐업일)
        if mo == 0 or bv <= 0:
            if y == inp.귀속연도:
                target = 0
            continue
        if method == "정액법":
            amt = min(won(cost * rate * mo / 12), bv)
            why = f"{m(cost)} × {rate:g}" + (f" × {mo}/12" if mo < 12 else "")
        else:
            amt = won(bv * rate * mo / 12)
            why = f"미상각잔액 {m(bv)} × {rate:g}" + (f" × {mo}/12" if mo < 12 else "")
            if not residual_done and bv - amt <= cost * res:
                why += f" + 잔존가액 {m(bv - amt)} (미상각잔액이 처음으로 취득가액의 {pct(res)} 이하가 되는 해, 시행령 제71조)"
                amt, residual_done = bv, True
        bv -= amt
        if y == inp.귀속연도:
            target = amt
        r.add(f"{y}년 상각범위액" + (" ← 이번 귀속연도" if y == inp.귀속연도 else ""), amt, why + f" → 남은 금액 {m(bv)}",
              "소득세법 시행령 제62조①" + (", 제71조" if method == "정률법" else ""), key="상각범위액" if y == inp.귀속연도 else None)
    r.values["상각범위액"] = target
    r.values["미상각잔액"] = bv
    if inp.사용개시일.year < inp.귀속연도 and inp.상각누계액 is None:
        r.notes.append("앞선 해에도 매년 상각범위액만큼 필요경비로 계상했다고 보고 계산했습니다. 경비율(추계)로 신고한 해는 건축물 외 자산을 상각한 것으로 보므로(시행령 제68조②) 이 가정이 맞습니다. "
                       "장부로 신고했는데 앞선 해에 감가상각비를 넣지 않았거나 덜 넣었다면 --accumulated <실제 계상한 상각액 합계>(안 넣었으면 0)로 다시 계산하세요 — 못 넣은 금액을 몰아서 넣을 수는 없고, 남은 금액을 이후 해의 한도 안에서 상각합니다.")
    elif inp.상각누계액 is not None and inp.사용개시일.year == inp.귀속연도:
        r.warnings.append("--accumulated 는 사용을 시작한 해보다 뒤 연도를 계산할 때만 씁니다 — 이번 귀속연도에 시작했으므로 무시했습니다.")
    elif inp.상각누계액 is not None:
        r.notes.append("입력한 상각누계액으로 미상각잔액을 정했습니다. 경비율(추계)로 신고한 해가 있으면 그 해 상각범위액은 상각한 것으로 의제되므로(시행령 제68조②) 누계에 포함해야 합니다.")
    r.notes += [
        "상각범위액은 필요경비로 넣을 수 있는 한도입니다. 장부에 감가상각비로 계상해야 필요경비가 되고(시행령 제62조①), 한도를 넘는 금액은 필요경비가 아닙니다(소득세법 제33조①6호). "
        "경비율(단순·기준경비율)로 신고하면 실제 경비를 넣지 않으므로 이 계산은 장부로 신고할 때 씁니다.",
        f"상각방법·내용연수를 따로 쓰려면 사업을 시작한 날(또는 다른 구분의 자산을 처음 취득한 날)이 속하는 해의 확정신고기한까지 감가상각방법신고서·내용연수신고서를 냅니다 (시행령 제63조②, 제64조②).",
        "취득가액은 부가세를 매입세액으로 공제받았으면 공급가액(부가세 제외), 공제받지 못했으면 부가세를 포함한 금액입니다.",
    ]
    if inp.자산 == "차량":
        r.warnings.append("업무용승용차라면 복식부기의무자는 소득세법 제33조의2(업무사용비율, 감가상각 5년 정액·연 800만원 한도 등)를 따릅니다 — 복식부기의무자의 승용차는 `calc.py vehicle` 로 계산하세요(간편장부대상자는 이 계산 그대로).")
    return r
