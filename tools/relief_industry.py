"""감면 업종 판정 자료: 업종코드의 KSIC 분류와 조세특례제한법 감면 업종 목록(제7조①1호, 제6조③)을 나란히 보여 준다.

판정은 하지 않는다. 사람이(또는 에이전트가) 조문 문언과 KSIC 이름을 대조해 판단하도록 후보와 근거를 모아 준다.

    python tools/relief_industry.py 722000 --year 2025

출력: KSIC 분류 이름 → 제7조 업종 목록 중 이름이 겹치는 항목(겹친 말 표시) → 제6조③ 목록(제외 목 포함) → 소기업 매출 기준.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from law import article as law_article  # noqa: E402

KSIC_CSV = ROOT / "reference" / "ksic" / "업종코드_KSIC11.csv"


def rules(year: int) -> dict:
    p = ROOT / "reference" / "rules" / f"{year}.json"
    if not p.exists():
        raise SystemExit(f"{year}년 귀속 규칙이 없습니다")
    return json.loads(p.read_text(encoding="utf-8"))


def ksic_rows(code: str) -> list[dict]:
    with KSIC_CSV.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["업종코드"] == code]


def parse_list(text: str, start: str, end: str) -> list[dict]:
    """조문 텍스트에서 start~end 사이의 '가. …' / '1. …' 항목을 [{번호, 내용, 하위, 하위성격}]로."""
    seg = text[text.index(start) + len(start):]
    seg = seg[:seg.index(end)] if end in seg else seg
    numbered = bool(re.search(r"^\d+\. ", seg, re.M))   # 숫자 호 아래 가나다 목 (6조③) / 가나다만 (7조)
    items, cur = [], None
    for ln in seg.splitlines():
        m = re.match(r"^(\d+|[가-힣])\. (.*)", ln.strip())
        if not m:
            continue
        no, body = m.group(1), m.group(2)
        if numbered and not no.isdigit():
            if cur is not None:
                cur["하위"].append(body)
            continue
        cur = {"번호": no, "내용": body, "하위": [], "하위성격": "제외" if ("제외한다" in body and "다음 각 목" in body) else "포함"}
        items.append(cur)
    return items


def tokens(s: str) -> set[str]:
    """2글자 이상 한글 덩어리 + 그 안의 2글자 조각 (접미 '업·사업·서비스업' 제거)"""
    s = re.sub(r"[「」()\[\]『』]", " ", s)
    out = set()
    for w in re.findall(r"[가-힣]{2,}", s):
        w = re.sub(r"(서비스업|사업|업)$", "", w)   # '서비스업'만 남는 말은 버린다 (아무 업종이나 겹침)
        if len(w) >= 2:
            out.add(w)
            out.update(w[i:i + 2] for i in range(len(w) - 1))
    return out


def overlap(ksic_names: list[str], entry: str) -> tuple[int, list[str]]:
    kt = set().union(*(tokens(n) for n in ksic_names)) if ksic_names else set()
    common = sorted(kt & tokens(entry), key=lambda w: (-len(w), w))
    long = [w for w in common if len(w) >= 3]
    return len(long) * 3 + len(common), (long or common)[:4]


def report(code: str, year: int) -> str:
    R = rules(year)
    rows = ksic_rows(code)
    if not rows:
        return f"업종코드 {code}: KSIC 연계표에 없습니다 (reference/ksic/)."
    ver = R["법령버전"]["조세특례제한법"]
    out = [f"# 업종코드 {code} 감면 업종 판정 자료 ({year}년 귀속, 조세특례제한법 {ver} 시행판)", "", "## KSIC 11차 분류"]
    names = []
    for r in rows:
        chain = [r["대분류명"], r["중분류명"], r["소분류명"], r["세분류명"], r["세세분류명"]]
        names += chain
        out.append(f"- {r['업종명']} → {r['KSIC11']} ({r['대분류']}) {' > '.join(c for c in chain if c)}")
    names = list(dict.fromkeys(n for n in names if n))

    t7 = law_article("조세특례제한법", ver, "7조")
    items7 = parse_list(t7, "1. 감면 업종", "2. 감면 비율")
    scored = sorted(((overlap(names, it["내용"]), it) for it in items7), key=lambda x: -x[0][0])
    out += ["", "## 제7조①1호 중소기업 특별세액감면 업종 (이름이 겹치는 순)", ""]
    hits = [(s, it) for s, it in scored if s[0] > 0][:6]
    for (_, words), it in hits:
        out.append(f"- **{it['번호']}. {it['내용']}**  ← 겹침: {', '.join(words)}")
    if not hits:
        out.append("- 이름이 겹치는 항목 없음 — 제7조 감면 업종이 아닐 가능성이 큼 (원문 목록 직접 확인)")
    out.append(f"- (목록 전체 {len(items7)}개: " + " / ".join(f"{it['번호']}.{it['내용'][:12]}" for it in items7) + ")")

    t6 = law_article("조세특례제한법", ver, "6조")
    items6 = parse_list(t6, "③ 창업중소기업과 창업벤처중소기업의 범위는 다음 각 호의 업종을 경영하는 중소기업으로 한다.", "④")
    def text6(it):
        return it["내용"] + (" " + " ".join(it["하위"]) if it["하위"] and it["하위성격"] == "포함" else "")
    scored6 = sorted(((overlap(names, text6(it)), it) for it in items6), key=lambda x: -x[0][0])
    out += ["", "## 제6조③ 창업중소기업 감면 업종", ""]
    hits6 = [(s, it) for s, it in scored6 if s[0] > 0][:5]
    for (_, words), it in hits6:
        sub = (f" — {it['하위성격']} 목: " + "; ".join(it["하위"])) if it["하위"] else ""
        out.append(f"- **{it['번호']}. {it['내용']}**{sub}  ← 겹침: {', '.join(words)}")
    if not hits6:
        out.append("- 이름이 겹치는 항목 없음")
    out.append(f"- (목록 전체 {len(items6)}개 호)")

    T = R.get("소기업_기준", {}).get("표", [])
    out += ["", "## 소기업 매출 기준 (중소기업기본법 시행령 별표 3, 조특령 제6조④ 준용)", ""]
    keys = list(dict.fromkeys((rw["대분류"], rw["KSIC11"][:2]) for rw in rows))
    if len(keys) > 1:
        out.append(f"- 이 업종코드는 KSIC {len(keys)}개 분류에 걸쳐 있습니다 — 실제 하는 일에 맞는 분류의 기준을 쓰세요.")
    seen = set()
    for big, mid in keys:
        cand = [x for x in T if x["분류기호"].split("(")[0] in (big, f"{big}{mid}") and x["분류기호"] not in seen]
        for x in sorted(cand, key=lambda x: -len(x["분류기호"])):
            seen.add(x["분류기호"])
            out.append(f"- {x['업종']} ({x['분류기호']}): 매출액 {x['매출액_이하'] // 100_000_000}억원 이하 → 소기업")
    out += ["", "## 판정 시 확인할 것",
            "- '겹침'은 이름 비교일 뿐이다. 조문의 괄호(제외·한정)와 시행령 위임 범위를 읽고 판단한다.",
            "- 주된 업종이 둘 이상이면 수입금액이 큰 업종을 주된 업종으로 본다 (확인 필요).",
            "- 판단 결과와 근거를 사용자에게 보여 주고 확인받은 뒤 `calc.py income --relief … --relief-industry` 로 계산한다."]
    if big == "L":
        out.insert(out.index("## 판정 시 확인할 것") + 1,
                   "- ⚠️ KSIC 대분류 L(부동산업 — 주거용·비주거용 건물 임대, 부동산 공급)은 제6조③ 창업중소기업 감면 업종과 제7조①1호 중소기업 특별세액감면 업종 어디에도 없다. "
                   "이름에 '임대'가 겹치는 항목(사업시설 관리·사업지원 및 임대 서비스업, 무형재산권 임대업, 주택임대관리업, 자동차 임대업)은 부동산 임대와 다른 업종이다 — 감면 대상이 아니라고 안내한다. "
                   "1주택 주택임대소득 비과세(소득세법 제12조2호나목, 기준시가 12억원 이하)·연 2천만원 이하 분리과세 선택(제64조의2)은 별개로 확인한다.")
    if rows and all(rw["KSIC11"].startswith("562") for rw in rows):
        out.insert(out.index("## 판정 시 확인할 것") + 1,
                   "- ⚠️ KSIC 562(주점 및 비알코올 음료점업 — 커피전문점·카페 등)는 제6조③7호 '음식점업'(KSIC 561)이 아니라는 국세청 회신이 있다 "
                   "(서면-2017-상속증여-0204 — 제6조③을 따르는 창업자금 증여세 특례 사안, reference/cases/nts/010000000000215709.md). '음식점업' 겹침만 보고 감면 대상이라고 하지 않는다.")
    if code.startswith("940"):
        out.insert(out.index("## 판정 시 확인할 것") + 1,
                   "- ⚠️ 인적용역(940***) 사업자는 조특법상 중소기업이 아니어서 창업중소기업감면을 받을 수 없다는 국세청 사전답변이 있다 "
                   "(사전-2025-법규소득-1185, 2026.1.21., reference/cases/nts/200000000000019685.md). 업종 겹침과 별개로 먼저 확인한다.")
    return "\n".join(out)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    import officelog
    officelog.tool("relief_industry", sys.argv[1:])   # 사무실 화면이 켜져 있을 때만 기록
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("code", help="업종코드 6자리")
    ap.add_argument("--year", type=int, default=2025)
    a = ap.parse_args()
    print(report(a.code, a.year))


if __name__ == "__main__":
    main()
