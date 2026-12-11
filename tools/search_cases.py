"""세무 판례 · 조세심판원 결정 · 법령해석례 검색 (국가법령정보 공동활용 OpenAPI).

세무 상담에서 "이게 경비가 되나?" 같은 판단의 근거를 찾을 때 쓴다. 인증키: .env 의 LAW_OC.

검색:
    python tools/search_cases.py search "업무용 승용차 경비"               # 판례·심판·해석례 모두
    python tools/search_cases.py search "단순경비율" --type tt -n 5       # 조세심판원만
    python tools/search_cases.py search "기준경비율" --title              # 제목에서만 검색
상세:
    python tools/search_cases.py show prec 618225                        # 요지 중심
    python tools/search_cases.py show tt 906314 --full                   # 이유 전문 포함
    python tools/search_cases.py show expc 314935 --save                 # reference/cases/ 에 저장

유형: prec = 판례(대법원·하급심, 국세법령정보시스템 제공분 포함), tt = 조세심판원 결정, expc = 법제처 법령해석례
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lawapi  # noqa: E402
from lawapi import clean_text, field, items  # noqa: E402

CASES_DIR = lawapi.ROOT / "reference" / "cases"
WEB = "https://www.law.go.kr/LSW"

# 유형별: API target, 목록 항목 태그, 상세 루트 태그, 목록 필드
TYPES = {
    "prec": dict(target="prec", item="prec", root="PrecService", name="판례",
                 id="판례일련번호", title="사건명", no="사건번호", date="선고일자", org="법원명", src="데이터출처명"),
    "tt": dict(target="ttSpecialDecc", item="decc", root="SpecialDeccService", name="조세심판원 결정",
               id="특별행정심판재결례일련번호", title="사건명", no="청구번호", date="의결일자", org="재결청", src=""),
    "expc": dict(target="expc", item="expc", root="ExpcService", name="법령해석례",
                 id="법령해석례일련번호", title="안건명", no="안건번호", date="회신일자", org="회신기관명", src=""),
}


def ymd(s: str) -> str:
    s = s.replace(".", "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else s


def web_link(kind: str, cid: str) -> str:
    if kind == "prec":
        return f"{WEB}/precInfoP.do?precSeq={cid}"
    if kind == "expc":
        return f"{WEB}/expcInfoP.do?expcSeq={cid}"
    return ""


def is_tax_prec(r: str) -> bool:
    return field(r, "사건종류명") == "세무" or field(r, "데이터출처명") == "국세법령정보시스템"


def search(query: str, kinds: list[str], n: int, title_only: bool, all_prec: bool) -> None:
    for k in kinds:
        t = TYPES[k]
        only_tax = k == "prec" and not all_prec
        xml = lawapi.call("lawSearch", target=t["target"], query=query, display=100 if only_tax else n,
                          search=1 if title_only else 2, sort="ddes")
        total = field(xml, "totalCnt") or "0"
        rows = [r for r in items(xml, t["item"]) if field(r, t["id"])]
        if only_tax:
            rows = [r for r in rows if is_tax_prec(r)][:n]
        note = " · 세무 사건만(최근 100건 중)" if only_tax else ""
        print(f"\n## {t['name']} ({k}) — 전체 {total}건{note}, {len(rows)}건 표시\n")
        if not rows:
            print("(결과 없음)")
            continue
        print("| ID | 일자 | 번호 | 제목 | 기관/출처 |\n|---|---|---|---|---|")
        for r in rows:
            org = " · ".join(x for x in (field(r, t["org"]), field(r, t["src"]) if t["src"] else "") if x)
            title = field(r, t["title"]).replace("|", "/")
            print(f"| {field(r, t['id'])} | {ymd(field(r, t['date']))} | {field(r, t['no'])} | {title} | {org} |")
    print("\n상세: python tools/search_cases.py show <유형> <ID>")


def show(kind: str, cid: str, full: bool, save: bool) -> None:
    t = TYPES[kind]
    xml = lawapi.call("lawService", target=t["target"], ID=cid)
    body = field(xml, t["root"]) if f"<{t['root']}" in xml else ""
    if not body:
        print(f"상세 본문을 API로 받을 수 없습니다 ({t['name']} {cid}).")
        if kind == "prec":
            print("국세법령정보시스템 제공 판례는 law.go.kr 상세가 없습니다. 검색 결과의 사건번호로 "
                  "국세법령정보시스템(https://taxlaw.nts.go.kr)에서 찾아보세요.")
        raise SystemExit(1)

    f = lambda tag: clean_text(field(body, tag))  # noqa: E731
    if kind == "prec":
        head = [("사건번호", f("사건번호")), ("선고일자", ymd(f("선고일자"))), ("법원", f("법원명")),
                ("사건종류", f("사건종류명")), ("판결유형", f("판결유형"))]
        secs = [("판시사항", f("판시사항")), ("판결요지", f("판결요지")), ("참조조문", f("참조조문")),
                ("참조판례", f("참조판례"))]
        long = [("판례내용", f("판례내용"))]
        title = f("사건명")
    elif kind == "tt":
        head = [("청구번호", f("청구번호")), ("의결일자", ymd(f("의결일자"))), ("재결청", f("재결청")),
                ("세목", f("세목")), ("관련법령", f("관련법령"))]
        secs = [("재결요지", f("재결요지")), ("주문", f("주문")), ("참조결정", f("참조결정"))]
        long = [("청구취지", f("청구취지")), ("이유", f("이유"))]
        title = f("사건명")
    else:
        head = [("안건번호", f("안건번호")), ("해석일자", ymd(f("해석일자"))), ("해석기관", f("해석기관명")),
                ("질의기관", f("질의기관명"))]
        secs = [("질의요지", f("질의요지")), ("회답", f("회답"))]
        long = [("이유", f("이유"))]
        title = f("안건명")

    link = web_link(kind, cid)
    out = [f"# {title}", "", f"> - {t['name']} · ID {cid}"]
    out += [f"> - {k}: {v}" for k, v in head if v]
    out += [f"> - 원문: {link}" if link else "> - 원문: 국가법령정보 공동활용 OpenAPI",
            f"> - 조회일: {dt.date.today().isoformat()} · 자동 수집본(tools/search_cases.py)", ""]
    for k, v in secs + (long if full or save else []):
        if v:
            out += [f"## {k}", "", v, ""]
    if not (full or save) and any(v for _, v in long):
        out.append(f"_(전문은 --full 로 보기: {', '.join(k for k, v in long if v)})_")
    md = lawapi.scrub("\n".join(out)).rstrip() + "\n"
    print(md)
    if save:
        d = CASES_DIR / kind
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{cid}.md"
        p.write_text(md, encoding="utf-8", newline="\n")
        print(f"→ 저장: {p.relative_to(lawapi.ROOT)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    import officelog
    officelog.tool("search_cases", sys.argv[1:])   # 사무실 화면이 켜져 있을 때만 기록
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="검색")
    s.add_argument("query")
    s.add_argument("--type", choices=("all", *TYPES), default="all")
    s.add_argument("-n", type=int, default=10, help="유형별 최대 건수 (기본 10)")
    s.add_argument("--title", action="store_true", help="제목에서만 검색 (기본: 본문 포함)")
    s.add_argument("--all-prec", action="store_true", help="판례에서 세무 외 사건(형사 등)도 포함")
    d = sub.add_parser("show", help="상세")
    d.add_argument("type", choices=tuple(TYPES))
    d.add_argument("id")
    d.add_argument("--full", action="store_true", help="이유·전문 포함")
    d.add_argument("--save", action="store_true", help="reference/cases/<유형>/<ID>.md 로 저장 (전문 포함)")
    a = ap.parse_args()
    if not lawapi.oc():
        raise SystemExit("LAW_OC 인증키가 없습니다. .env 에 LAW_OC=... 를 넣으세요.")
    if a.cmd == "search":
        search(a.query, list(TYPES) if a.type == "all" else [a.type], a.n, a.title, a.all_prec)
    else:
        show(a.type, a.id, a.full, a.save)


if __name__ == "__main__":
    main()
