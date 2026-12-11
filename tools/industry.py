"""업종 조회: 국세청 업종코드 ↔ 경비율 ↔ 한국표준산업분류(KSIC 11차).

    python tools/industry.py 940926            # 업종코드로: 경비율 + KSIC 연계
    python tools/industry.py 소프트웨어          # 키워드로: 경비율 업종명·적용기준·KSIC 이름에서 찾기
    python tools/industry.py 소프트웨어 --year 2025 -n 20

업종코드는 사업자등록증·홈택스에 등록된 코드를 쓴다. 키워드 검색 결과는 후보일 뿐이라 사용자에게 확인받는다.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from taxcalc.industry_groups import classify  # noqa: E402


def load(year: str | None):
    if year and not re.fullmatch(r"\d{4}", str(year)):
        raise SystemExit(f"--year {year}: 귀속연도는 네 자리 숫자입니다 (예: 2025).")
    rates_p = sorted((ROOT / "reference" / "expense-rates").glob(f"{year or '*'}/경비율.csv"))
    if not rates_p:
        have = ", ".join(sorted(p.parent.name for p in (ROOT / "reference" / "expense-rates").glob("*/경비율.csv")))
        raise SystemExit(f"{year}년 귀속 경비율 고시가 없습니다 (있는 연도: {have}; 고시는 보통 다음 해 3월). "
                         "--year 를 빼면 가장 최근 고시로 찾습니다.")
    rates = {r["업종코드"]: r for r in csv.DictReader(io.StringIO((rates_p[-1]).read_text(encoding="utf-8")))}
    ksic = defaultdict(list)
    for r in csv.DictReader(io.StringIO((ROOT / "reference" / "ksic" / "업종코드_KSIC11.csv").read_text(encoding="utf-8"))):
        if r["업종코드"]:
            ksic[r["업종코드"]].append(r)
    return rates_p[-1].parent.name, rates, ksic


def show(code: str, yr: str, rates: dict, ksic: dict) -> None:
    r = rates.get(code)
    print(f"### {code} {r['고시업종명'] if r else '(경비율 고시에 없음)'}\n")
    if not r:
        for n in (5, 4, 3, 2):
            near = [c for c in rates if c.startswith(code[:n])] if len(code) >= n else []
            if near:
                print(f"- 이 코드는 {yr}년 고시에 없습니다. 앞 {n}자리가 같은 코드: " + ", ".join(f"{c} {rates[c]['고시업종명']}" for c in near[:8])
                      + (" …" if len(near) > 8 else "") + " — 등록 업종코드를 홈택스(사업자등록증)에서 확인하세요.\n")
                break
    if r:
        over = f" / 초과율 {r['단순경비율_초과']}%" if r["단순경비율_초과"] else ""
        print(f"- {yr}년 귀속 경비율: 단순 {r['단순경비율_기본']}%{over} · 기준 {r['기준경비율']}%")
        print(f"- 업태: {r['업태명']} > {r['중분류']} > {r['세분류']} > {r['세세분류']}")
        print(f"- 적용기준: {r['적용기준내용'][:300]}{'…' if len(r['적용기준내용']) > 300 else ''}")
    ks = ksic.get(code, [])
    if not ks:
        print("- KSIC 11차 연계: 없음 (연계표에 이 업종코드가 없음 — 홈택스에서 확인 필요)")
    for k in ks:
        if k["KSIC11"]:
            print(f"- KSIC 11차 {k['KSIC11']} {k['세세분류명']} — {k['대분류']} {k['대분류명']} > {k['중분류']} {k['중분류명']}"
                  + (f" ({k['세부설명']})" if k["세부설명"] else ""))
        else:
            print(f"- KSIC 11차 연계 없음" + (f" ({k['세부설명']})" if k["세부설명"] else ""))
    ksic_opts = sorted({k["대분류"] + k["중분류"] for k in ks if k.get("대분류") and k.get("중분류")})
    if ksic_opts:
        print(f"- 감면 계산(calc.py income --relief …)의 --ksic 값: {', '.join(ksic_opts)} (대분류 문자 + 중분류 2자리)")
    if len({k["대분류"] for k in ks if k["대분류"]}) > 1:
        print("- ⚠️ 여러 KSIC 대분류에 걸친 업종코드입니다. 실제 사업 내용으로 판단하세요.")
    c = classify(code, int(yr))

    def fmt(g, prefix=""):
        v = g.값 or (" / ".join(g.후보) + " 중 하나" if g.후보 else "판정 불가")
        return prefix + v + (" ⚠️확인 필요" if g.확인 else "")
    print("- **법령상 업종 구분 (자동 판정)**")
    print(f"  - 장부 의무 그룹 (소득세법 시행령 제208조⑤): {fmt(c.장부그룹)}")
    print(f"  - 단순경비율 적용대상 그룹 (제143조④): {fmt(c.단순경비율그룹)}")
    vat = "간이과세 배제 업종" if c.간이배제확정 else fmt(c.간이업종키, "업종키 ")
    print(f"  - 간이과세 부가가치율 (부가가치세법 시행령 제111조②): {vat}")
    from taxcalc.income_tax import professional, STARTUP_EXCLUDED, inp_year_hint
    from taxcalc.common import rules as _rules
    inp_year_hint[0] = int(yr)
    pro = professional(code, _rules(int(yr)))
    if pro and code in _rules(int(yr))["성실신고확인대상"]["사업서비스업"]["업종코드"]:
        print(f"  - 간이과세 배제: **확정** — {pro}(은)는 부가가치세법 시행령 제109조②7호 전문직(이 호에는 최종소비자 예외가 없음). 수입과 무관하게 복식부기의무자(소득세법 시행령 제208조⑤ 단서)"
              + (f", 창업중소기업감면 업종에서 제외(조특법 제6조③10호 단서)" if code in STARTUP_EXCLUDED else ""))
    else:
        for x in c.간이배제:
            print(f"  - 간이과세 배제: {x}")
        if pro:
            print(f"  - 의료업({pro}): 수입과 무관하게 복식부기의무자(소득세법 시행령 제208조⑤ 단서, 제147조의2)")
    for x in dict.fromkeys(c.장부그룹.확인 + c.간이업종키.확인 + c.안내):
        print(f"  - 확인: {x}")
    name42 = (r or {}).get("고시업종명", "")
    if not code.startswith("940") and any(k in name42 for k in ("번역", "통역", "저술", "작곡", "속기", "교정", "강연", "연예", "모델", "직업운동")):
        print("- 이 업종의 용역은 부가가치세법 시행령 제42조1호의 인적용역(번역·저술·강연 등)일 수 있습니다 — 개인이 물적 시설 없이 근로자를 고용하지 않고 공급하면 면세(940*** 코드로 등록). "
              "시설·고용이 있거나 면세를 포기(부가가치세법 제28조①2호)하면 이 과세 코드. 체크리스트: python tools/industry.py 940100")
        if "번역" in name42 or "통역" in name42:
            print("- 번역: 940100(작가)의 고시 적용기준은 **학술·문예에 관한 번역**만 포함합니다 — 일반·비즈니스 번역을 940100으로 정하지 말고, 실제 용역에 맞는 코드를 홈택스·세무서에서 확인하세요(코드에 따라 경비율이 크게 다름, 확인 필요).")
    if any(k.get("KSIC11", "").startswith("855") or k.get("KSIC11", "").startswith("856") for k in ks) or any(w in (r or {}).get("고시업종명", "") for w in ("학원", "교습", "강습")):
        print("- **교육 용역 면세 여부**: 주무관청에 등록·신고한 학원·교습소·강습소 등에서 가르치는 용역은 부가가치세 면세입니다(부가가치세법 제26조①6호, 시행령 제36조①1호). "
              "무도학원·자동차운전학원은 제외(제36조②). 등록·신고하지 않은 곳이나 온라인 강의 판매 등은 과세일 수 있으니 확인 필요 — 면세면 간이과세·부가가치율 줄은 해당 없고, 사업장현황신고(소득세법 제78조)를 합니다.")
    if code.startswith("940"):
        from taxcalc.common import rules
        P = rules(int(yr))["인적용역면세"]
        print(f"- **부가가치세 면세 인적용역 체크리스트** ({P['근거']})")
        for i, req in enumerate(P["요건_1호"], 1):
            print(f"  {i}. {req}")
        if "2호_목" in P:
            print(f"  - 1호 요건과 무관한 면세(2호, 개인·법인 공통): " + "; ".join(f"{k}목 {v[:28]}…" if len(v) > 30 else f"{k}목 {v}" for k, v in P["2호_목"].items()))
            print(f"    {P['2호_설명']}")
        print(f"  - {P['면세되면']}")
        print(f"  - ⚠️ {P['주의']}")
    print()


# 일상어 → 경비율 고시·KSIC에 실제로 나오는 말. 업종코드를 정해 주는 표가 아니라 검색어를 바꿔 주는 표다 (결과는 후보일 뿐).
ALIASES = {
    "쇼핑몰": ["전자상거래", "통신판매"], "온라인판매": ["전자상거래", "통신판매"], "인터넷판매": ["전자상거래", "통신판매"],
    "온라인쇼핑": ["전자상거래", "통신판매"], "스마트스토어": ["전자상거래", "통신판매"], "오픈마켓": ["전자상거래"],
    "구매대행": ["해외직구"], "개발자": ["프로그래밍", "소프트웨어"], "프로그래머": ["프로그래밍", "소프트웨어"],
    "코딩": ["프로그래밍", "소프트웨어"], "앱개발": ["소프트웨어"], "웹개발": ["프로그래밍", "소프트웨어"],
    "디자이너": ["디자인"], "PM": ["시스템 통합", "컨설팅"], "프로젝트관리": ["시스템 통합", "컨설팅"], "웹디자인": ["디자인"], "웹디자이너": ["디자인"], "온라인강의": ["온라인 교육", "교육"], "인강": ["온라인 교육"], "유튜버": ["미디어콘텐츠"], "유튜브": ["미디어콘텐츠"], "스트리머": ["미디어콘텐츠"],
    "크리에이터": ["미디어콘텐츠"], "인플루언서": ["미디어콘텐츠", "SNS마켓"], "블로거": ["미디어콘텐츠"],
    "카페": ["커피숍", "카페"], "커피숍": ["커피숍"], "식당": ["음식점", "한식"], "라이더": ["퀵서비스", "늘찬배달"], "배달라이더": ["퀵서비스"], "배민": ["퀵서비스"], "쿠팡이츠": ["퀵서비스"], "배달원": ["퀵서비스", "배달원"],
    "배달대행": ["퀵서비스", "늘찬배달"], "과외": ["교습"], "번역가": ["번역"], "통역사": ["번역"], "웹툰": ["만화", "작가"],
    "에어비앤비": ["숙박공유", "민박"], "헬스트레이너": ["헬스클럽"], "애견미용": ["반려동물"], "반려동물미용": ["반려동물"], "펫미용": ["반려동물"], "애견": ["애완동물", "반려동물"], "펫샵": ["애완동물"], "필라테스": ["요가", "헬스클럽"], "요가": ["요가"], "PT샵": ["헬스클럽"], "트레이너": ["헬스클럽"], "PT": ["헬스클럽"],
    "미용실": ["일반미용"], "헤어샵": ["일반미용"], "피부관리": ["피부미용"], "에스테틱": ["피부미용"], "네일샵": ["네일"], "사진작가": ["사진"], "포토그래퍼": ["사진"],
    "영상편집": ["영상"], "컨설턴트": ["컨설팅"], "대리기사": ["대리운전"],
    "상가": ["비주거용"], "의류쇼핑몰": ["전자상거래"], "상가임대": ["비주거용"], "점포임대": ["비주거용"], "사무실임대": ["비주거용"], "건물임대": ["비주거용"],
    "원룸": ["주거용"], "주택임대": ["주거용"], "오피스텔": ["오피스텔"], "학원강사": ["학원강사"], "강사": ["강사"],
    "옷가게": ["겉옷 소매", "의복 소매"], "옷장사": ["겉옷 소매", "의복 소매"], "의류판매": ["겉옷 소매", "의복 소매"], "옷": ["겉옷", "의복"], "의류": ["의류", "겉옷", "의복"],
}


def _included(basis: str) -> str:
    """적용기준에서 '<제외> …' 대목과 '○○ 제외(→코드)'를 뺀다 — 거기 적힌 업종은 다른 코드의 것이다."""
    basis = re.sub(r"<\s*제\s*외\s*>.*?(?=<|$)", "", basis, flags=re.S)
    return re.sub(r"[^\s(,/·◦]+\s*제외\s*\(→\s*\d{6}\)", "", basis)


def _hits(tokens: list[str], rates: dict, ksic: dict) -> list[tuple]:
    out = []
    for code, r in rates.items():
        name = (r["고시업종명"] + "|" + r["세세분류"]).replace(" ", "")
        text = name + "|" + "|".join([_included(r["적용기준내용"])] + [k["세세분류명"] for k in ksic.get(code, [])]).replace(" ", "")
        if all(t in text for t in tokens):
            out.append((not all(t in name for t in tokens), code))
    return sorted(out)


def search(query: str, rates: dict, ksic: dict) -> tuple[list[tuple], list[str]]:
    """(후보 [(업종명 불일치 여부, 업종코드)], 바꿔 찾은 검색어). 띄어 쓴 말은 모두 들어 있는 업종 → 없으면 하나라도 들어 있는 업종."""
    q = query.replace(" ", "")
    words = query.split()
    hits = _hits(words, rates, ksic)
    if len(words) > 1:
        have = {c for _, c in hits}
        hits += [h for h in _hits([q], rates, ksic) if h[1] not in have]
    used: list[str] = []
    alias = ALIASES.get(q) or ALIASES.get(q.upper())
    if not alias and not hits:  # '과외선생'처럼 일상어가 다른 말에 붙어 있을 때
        alias = [t for k, v in ALIASES.items() if len(k) >= 2 and k in q for t in v]
    if alias:
        seen, first = set(), []
        for term in alias:  # 표에 적은 순서대로 앞에 둔다
            for h in _hits(term.split(), rates, ksic):
                if h[1] not in seen:
                    seen.add(h[1])
                    first.append(h)
        if first:
            used = alias
            hits = first + [h for h in hits if h[1] not in seen]
    if not hits and len(words) > 1:
        seen, merged = set(), []
        for w in words:
            sub, u = search(w, rates, ksic)
            used += [x for x in u if x not in used]
            for h in sub:
                if h[1] not in seen:
                    seen.add(h[1])
                    merged.append(h)
        hits = sorted(merged)
    return hits, used


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    import officelog
    officelog.tool("industry", sys.argv[1:])   # 사무실 화면이 켜져 있을 때만 기록
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query", nargs="*", default=[], help="업종코드(6자리) 또는 키워드 (여러 단어는 띄어 쓴다: 의복 소매)")
    ap.add_argument("--year", default=None, help="경비율 귀속연도 (기본: 최신)")
    ap.add_argument("-n", type=int, default=10)
    ap.add_argument("--personal", action="store_true", help="인적용역(프리랜서) 업종코드 940*** 전체 목록")
    a = ap.parse_args()
    a.query = " ".join(a.query).strip()
    yr, rates, ksic = load(a.year)
    if a.personal:
        print(f"인적용역(3.3% 원천징수) 업종코드 — {yr}년 귀속 경비율 고시 기준. "
              "사업자등록 없이 프리랜서로 일하면 보통 이 중 하나로 소득이 신고된다.\n"
              "주의: 이 코드는 경비율을 정하는 분류일 뿐, 부가세 면세 여부를 정하지 않는다. 면세는 부가가치세법 시행령 제42조1호에 열거된 용역이고 "
              "물적시설·고용 요건을 갖출 때만이다 (예: 소프트웨어 개발은 열거되어 있지 않다 — reference/cases/topics/인적용역면세.md).\n")
        for code, r in sorted(rates.items()):
            if code.startswith("940"):
                print(f"- {code} {r['고시업종명'].split('/ ')[-1]} (단순 {r['단순경비율_기본']}%{' / 초과 ' + r['단순경비율_초과'] + '%' if r['단순경비율_초과'] else ''}, 기준 {r['기준경비율']}%)")
        return
    if not a.query:
        raise SystemExit("업종코드(6자리)나 키워드를 주세요 (또는 --personal).")
    if re.fullmatch(r"\d{6}", a.query):
        return show(a.query, yr, rates, ksic)
    if re.fullmatch(r"\d+", a.query):
        raise SystemExit(f"'{a.query}': 업종코드는 6자리 숫자입니다 (사업자등록증의 '종목' 옆 코드, 홈택스 > 사업자등록사항). "
                         "코드를 모르면 하는 일을 말로 넣으세요.")
    hits, used = search(a.query, rates, ksic)
    if used:
        print(f"'{a.query}' — 고시 업종명에 쓰이는 가까운 말로도 찾았습니다: {', '.join(used)}")
    print(f"'{a.query}' 후보 {len(hits)}개 (업종명 일치 우선, 최대 {a.n}개) — 사업자등록 업종코드와 대조해 확인하세요.")
    if not hits:
        print("찾지 못했습니다. 하는 일을 다른 말로 바꿔 보세요 (예: 파는 물건 이름, '소매'·'도매'·'제조'·'교육' 같은 업태, 한 단어씩). "
              "홈택스 '업종코드 조회'에서도 찾을 수 있습니다.")
    kinds = sorted({rates[c]["고시업종명"].split(" / ")[0] for _, c in hits})
    if len(kinds) > 1 and len(hits) > a.n:
        print(f"후보가 여러 업태에 걸쳐 있습니다 ({', '.join(kinds[:8])}). 업태를 함께 넣으면 좁혀집니다 — 예: python tools/industry.py {a.query.split()[0]} 소매")
    if not any(c.startswith("940") for _, c in hits):
        print("사업자등록 없는 프리랜서(인적용역)면 940*** 코드일 수 있습니다: python tools/industry.py --personal")
    print()
    for _, code in hits[:a.n]:
        show(code, yr, rates, ksic)


if __name__ == "__main__":
    main()
