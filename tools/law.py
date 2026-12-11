"""시점에 맞는 법령 조문·규칙 버전을 찾는다.

- `versions <법령명>`            : 저장된 버전(시행일) 목록
- `find <법령명> <조문> --as-of D` : D 날짜에 시행 중이던 버전의 조문 원문 (예: find 소득세법 55 --as-of 2026-03-01)
- `rule <규칙> --year Y [--on D]`  : 규칙의 적용시점 유형 → 기준일 → 그날 시행 중인 법령 버전. 규칙에 적힌 법령버전과
                                     다르면 '재검토'로 표시한다. D는 공급일·지급일·신고일처럼 사건 날짜가 필요한 유형에 쓴다.

저장된 버전에 그 날짜를 덮는 판이 없으면 `python tools/fetch_law.py --as-of D <법령명>` 으로 받는다.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW = ROOT / "reference" / "law"
RULES = ROOT / "reference" / "rules"


SHORT = {"소법": "소득세법", "부가세법": "부가가치세법", "부법": "부가가치세법", "조특법": "조세특례제한법", "국기법": "국세기본법",
         "지특법": "지방세특례제한법", "건보법": "국민건강보험법", "건강보험법": "국민건강보험법", "장기요양보험법": "노인장기요양보험법"}


def full_name(name: str) -> str:
    """'부가세법 시행령' → '부가가치세법 시행령' (흔한 약칭만)"""
    head, _, tail = name.strip().partition(" ")
    for suffix in ("시행규칙", "시행령"):  # '조특법시행령'처럼 붙여 쓴 경우
        if not tail and head.endswith(suffix) and head != suffix:
            head, tail = head[:-len(suffix)], suffix
    return (SHORT.get(head, head) + " " + tail).strip()


def versions(name: str) -> list[tuple[str, str]]:
    """[(시행일 YYYY-MM-DD, 파일 stem)] 오름차순"""
    d = LAW / name.replace(" ", "")
    if not d.exists():
        near = sorted(p.name for p in LAW.iterdir() if p.is_dir() and name.replace(" ", "")[:2] in p.name)[:6]
        raise SystemExit(f"{name}: reference/law/ 에 없습니다 (laws.txt 확인 후 fetch_law.py)"
                         + (f". 비슷한 이름: {', '.join(near)}" if near else ""))
    out = sorted((p.stem[:10], p.stem) for p in d.glob("*.md") if not p.stem.endswith(("_부칙", "_별표")))
    return out


def in_force(name: str, day: str) -> tuple[str, str] | None:
    """day(YYYY-MM-DD)에 시행 중이던 저장 버전 (없으면 None)"""
    c = [v for v in versions(name) if v[0] <= day]
    return c[-1] if c else None


def article(name: str, stem: str, no: str) -> str | None:
    text = (LAW / name.replace(" ", "") / f"{stem}.md").read_text(encoding="utf-8")
    head = f"제{no}" if "조" in no else f"제{no}조"
    tail = r"(?!\d)" if "의" in no else r"(?!의|\d)"
    m = re.search(r"^### " + re.escape(head) + tail + r".*?(?=^##+ |\Z)", text, re.M | re.S)
    return m.group(0).strip() if m else None


def cmd_versions(a) -> None:
    a.law = full_name(a.law)
    vs = versions(a.law)
    today = dt.date.today().isoformat()
    cur = in_force(a.law, today)
    for ef, stem in vs:
        print(f"{'▶' if cur and stem == cur[1] else ' '} {stem}  (시행 {ef})")
    latest = vs[-1][0]
    if latest > today:
        print(f"  ※ {latest} 시행 예정판이 있습니다 (아직 시행 전)")


def fetch(name: str, day: str) -> None:
    """fetch_law.py 로 day 기준 시행판을 받는다 (네트워크)."""
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "fetch_law.py"), "--as-of", day, name],
                       capture_output=True, text=True, encoding="utf-8")
    print(r.stdout.strip() or r.stderr.strip())
    if r.returncode:
        import lawapi
        hint = ("" if lawapi.oc() else " 인증키(LAW_OC)가 없으면 새 판을 받지 못할 수 있습니다 — README의 '법이 바뀌면' 참고.")
        raise SystemExit("법령을 받지 못했습니다." + hint + " 저장된 판으로 보려면 --fetch 없이 실행하세요.")


def norm_article(no: str) -> str:
    """'제55조', '55조', '55' → '55' / '제47조의4', '47의4' → '47조의4'"""
    s = no.strip().replace(" ", "")
    s = re.sub(r"^제", "", s)
    m = re.fullmatch(r"(\d+)조?(?:의(\d+))?", s)
    if not m:
        return s
    return f"{m.group(1)}조의{m.group(2)}" if m.group(2) else m.group(1)


def confirmed_by_rules(law: str, as_of: str, stem: str) -> bool:
    """확정된 귀속연도 규칙이 그 해 12월 31일 시행판으로 받아 둔 판인가 (fetch_law.py --as-of <연도>-12-31)."""
    p = RULES / f"{as_of[:4]}.json"
    if not as_of.endswith("-12-31") or not p.exists():
        return False
    R = json.loads(p.read_text(encoding="utf-8"))
    return R.get("상태", "확정") == "확정" and R.get("법령버전", {}).get(law) == stem


def cmd_find(a) -> None:
    a.law = full_name(a.law)
    a.article = norm_article(a.article)
    if a.fetch:
        fetch(a.law, a.as_of)
    v = in_force(a.law, a.as_of)
    if not v:
        raise SystemExit(f"{a.law}: {a.as_of}에 시행 중이던 저장 버전이 없습니다. "
                         f"python tools/fetch_law.py --as-of {a.as_of} \"{a.law}\"  (또는 --fetch)")
    # 저장된 판은 요청했던 기준일의 판뿐이라, 두 저장 판 사이에 다른 개정판이 있었을 수 있다
    nxt = [x for x in versions(a.law) if x[0] > v[0]]
    if not a.fetch and a.as_of != v[0] and confirmed_by_rules(a.law, a.as_of, v[1]):
        print(f"※ {a.as_of[:4]}년 귀속 규칙(확정)이 {a.as_of} 시행판으로 확인해 둔 판입니다.")
    elif not a.fetch and a.as_of != v[0] and (nxt or a.as_of < dt.date.today().isoformat()):
        print(f"※ 저장된 판은 {v[0]} 시행판입니다. {v[0]}~{a.as_of} 사이에 다른 개정판이 시행됐을 수 있으니 "
              f"정확히 확인하려면 --fetch 를 붙이세요 (API로 {a.as_of} 시행판을 받아 저장, 인증키 필요). "
              f"받을 수 없으면 저장된 판 기준이라고 밝히고 답합니다.")
    if a.as_of > dt.date.today().isoformat():
        print(f"※ {a.as_of}는 아직 오지 않은 날짜입니다. 오늘까지 저장된 판 기준이며, 그날 전에 개정될 수 있습니다 (잠정).")
    later = [x for x in versions(a.law) if x[0] > a.as_of]
    t = article(a.law, v[1], a.article)
    if t is None:
        raise SystemExit(f"{a.law} {v[1]}: 제{a.article} 조문이 없습니다")
    print(f"# {a.law} {v[1]}  — {a.as_of} 기준 시행판" + (f" (이 날짜 뒤에 시행되는 판 {len(later)}개 있음)" if later else "") + "\n")
    print(t)
    # 그 뒤 버전에서 같은 조문이 달라졌으면 알려 준다
    for ef, stem in later:
        t2 = article(a.law, stem, a.article)
        if t2 != t:
            print(f"\n⚠ {stem}(시행 {ef})에서 이 조문이 바뀌었습니다 — 개정 시점 이후 사건이면 그 판을 확인하세요.")
            break


def basis_date(kind: str, year: int, on: str | None, R: dict) -> tuple[str, str]:
    """(기준일, 설명)"""
    if kind in ("과세기간종료일", "과세기간종료일_부가세"):
        return f"{year}-12-31", "귀속연도 과세기간 종료일 (부가세 1기는 6.30.)"
    if kind in ("과세기간개시일", "법정신고기한") and on:
        return on, f"{kind} (--on 으로 지정)"
    if kind == "과세기간개시일":
        return f"{year}-01-01", "과세기간 개시일 (2기는 7.1. — 다른 날짜는 --on 으로 지정)"
    if kind == "법정신고기한":
        return f"{year + 1}-05-31", "종합소득세 법정신고기한 (부가세 등 다른 기한은 --on 으로 지정)"
    if kind == "보험료부과월":
        if on:
            return on, "보험료가 부과되는 달 (--on 으로 지정)"
        return f"{year}-12-31", f"{year}년에 부과되는 보험료 — 이 규칙의 연도는 귀속연도가 아니라 부과연도 (연중 개정을 보려면 --on 으로 부과월 지정)"
    if kind in ("공급일", "지급일", "신고일", "기한일", "사업개시일"):
        if on:
            return on, f"{kind} (--on 으로 지정)"
        default = {"신고일": f"{year + 1}-05-31", "기한일": f"{year + 1}-05-31"}.get(kind)
        if default:
            return default, f"{kind} — 지정하지 않아 종합소득세 신고기한으로 가정 (실제 날짜를 --on 으로 주세요)"
        raise SystemExit(f"'{kind}' 유형은 사건 날짜가 필요합니다: --on YYYY-MM-DD")
    raise SystemExit(f"모르는 적용시점 유형: {kind}")


def cmd_rule(a) -> None:
    p = RULES / f"{a.year}.json"
    if not p.exists():
        raise SystemExit(f"{a.year}년 귀속 규칙이 없습니다")
    R = json.loads(p.read_text(encoding="utf-8"))
    T = R["적용시점"]
    if not a.rule:
        print(f"# {a.year}년 귀속 규칙 이름 (python tools/law.py rule <이름> --year {a.year})\n")
        print("\n".join(f"- {k} — {v}" for k, v in T["규칙"].items()))
        return
    ALIAS = {"접대비": "기업업무추진비_한도", "기업업무추진비": "기업업무추진비_한도", "세율": "종합소득세율", "종소세율": "종합소득세율", "장부의무": "간편장부대상_직전연도수입", "복식부기": "간편장부대상_직전연도수입"}
    if a.rule and a.rule not in R and ALIAS.get(a.rule) in R:
        print(f"(규칙 '{a.rule}' → '{ALIAS[a.rule]}')")
        a.rule = ALIAS[a.rule]
    if a.rule and a.rule not in R:
        others = [p.stem for p in sorted(RULES.glob("*.json")) if a.rule in json.loads(p.read_text(encoding="utf-8"))]
        if others:
            raise SystemExit(f"규칙 '{a.rule}'은 {a.year}년 파일에 없고 {', '.join(others)}년 파일에 있습니다. "
                             + ("건강보험 규칙의 연도는 보험료가 부과되는 해입니다 — 아직 정해지지 않은 부과연도면 가장 가까운 연도 값으로 추정합니다." if a.rule.startswith("건강보험") else ""))
    if a.rule not in R:
        near = [k for k in T["규칙"] if a.rule in k or k in a.rule or any(w and w in k for w in re.split(r"[_\s]+", a.rule))]
        raise SystemExit(f"규칙 '{a.rule}' 없음." + (f" 비슷한 이름: {', '.join(near)}." if near else "") + f" 있는 규칙: {', '.join(T['규칙'])}")
    kind = T["규칙"].get(a.rule)
    if not kind:
        raise SystemExit(f"'{a.rule}'에 적용시점 유형이 없습니다 (rules/{a.year}.json 적용시점.규칙)")
    day, why = basis_date(kind, a.year, a.on, R)
    node = R[a.rule]
    print(f"# {a.rule} ({a.year}년 {'부과분' if kind == '보험료부과월' else '귀속'})")
    print(f"- 상태: {R.get('상태', '확정')}")
    print(f"- 적용시점: {kind} → 기준일 {day} ({why})")
    print(f"  근거: {T['유형'][kind]['근거']}")
    print(f"- 규칙 근거: {node.get('근거', '') if isinstance(node, dict) else ''}")
    if isinstance(node, dict):
        vals = {k: v for k, v in node.items() if k not in ('근거', '설명', '개정점검', '주의') and not isinstance(v, (dict, list))}
        if vals:
            print('- 값: ' + ', '.join(f'{k}={v:,}' if isinstance(v, int) and not isinstance(v, bool) else f'{k}={v}' for k, v in list(vals.items())[:12]))
        fmt = lambda v: f'{v:,}' if isinstance(v, int) and not isinstance(v, bool) else (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))
        for k, v in node.items():   # 비율·한도 등 묶음 값도 한 단계까지 보인다 (스킬이 '규칙 파일에서 확인'하라는 값)
            if k in ('법령버전', '개정점검') or not isinstance(v, (dict, list)):
                continue
            if isinstance(v, dict):
                inner = ', '.join(f'{k2}={fmt(v2)}' for k2, v2 in v.items() if k2 not in ('개정점검',))
            else:
                inner = fmt(v)
            print(f'- {k}: {inner[:600]}' + (' …' if len(inner) > 600 else ''))
    pinned = {**R["법령버전"], **(node.get("법령버전", {}) if isinstance(node, dict) else {})}
    laws = sorted({n for n in pinned if n in (node.get("근거", "") if isinstance(node, dict) else "")
                   or n.split(" ")[0] in (node.get("근거", "") if isinstance(node, dict) else "")})
    if not laws:
        laws = [n for n in pinned]
    print("- 법령 버전 대조 (규칙에 적힌 판 vs 기준일 시행판):")
    ok = True
    for n in laws:
        v = in_force(n, day)
        cur = v[1] if v else "없음"
        mark = "=" if cur == pinned[n] else "≠"
        if cur != pinned[n]:
            ok = False
        print(f"  {mark} {n}: 규칙 {pinned[n]} / {day} 시행판 {cur}")
    if not ok:
        # 규칙이 인용한 조문만 두 판에서 비교한다 — 같으면 판이 달라도 값은 그대로 쓸 수 있다
        basis = node.get("근거", "") if isinstance(node, dict) else ""
        changed, same, unknown = [], [], []
        for n in laws:
            v = in_force(n, day)
            if not v or v[1] == pinned[n]:
                continue
            short = n.split(" ")[-1] if " " in n else None   # '소득세법 시행령' → '시행령'
            seg = basis
            nos = set()
            for mm in re.finditer(r"(?:(시행령|시행규칙)\s*)?제(\d+조(?:의\d+)?)", seg):
                if (short and mm.group(1) == short) or (not short and not mm.group(1)):
                    nos.add(mm.group(2))
            for no in sorted(nos):
                t0, t1 = article(n, pinned[n], no), article(n, v[1], no)
                (unknown if t0 is None or t1 is None else same if t0 == t1 else changed).append(f"{n} 제{no}")
        if changed:
            print(f"⚠ 기준일 시행판에서 규칙이 인용한 조문이 바뀌었습니다: {', '.join(changed)} — `law.py find <법령> <조문> --as-of {day}`로 그날 문언을 확인하고 답하세요. "
                  "규칙의 개정점검에 판단이 적혀 있으면 그 판단을 따릅니다 (관리자: audit_rules.py --diff).")
        elif same and not unknown:
            print(f"✓ 판은 다르지만 규칙이 인용한 조문({', '.join(same)})의 문언은 같습니다 — 규칙 값을 그대로 쓸 수 있습니다.")
        else:
            print(f"⚠ 기준일 시행판과 규칙의 판이 다르고, 인용 조문을 자동으로 대조하지 못했습니다{' (' + ', '.join(unknown) + ')' if unknown else ''} — "
                  f"`law.py find <법령> <조문> --as-of {day}`로 직접 확인하세요.")
    else:
        print("✓ 기준일 시행판과 규칙의 법령버전이 같습니다.")
    if R.get("상태") == "잠정":
        print(f"⚠ 잠정 규칙입니다 ({R.get('기준일')} 현행 법령 기준). "
              + ("그 해가 끝날 때까지 요율·고시가 바뀔 수 있습니다." if kind == "보험료부과월" else "과세기간 종료 뒤 확정 법령으로 다시 확인해야 합니다."))


def _iso(v: str) -> str:
    """YYYY-MM-DD 실제 날짜만 받는다 (문자열 비교라 2025-13-01 같은 값이 그대로 통과하지 않게)."""
    try:
        return dt.date.fromisoformat(v).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{v}: YYYY-MM-DD 형식의 실제 날짜로 넣습니다 (예: 2025-12-31)")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    import officelog
    officelog.tool("law", sys.argv[1:])   # 사무실 화면이 켜져 있을 때만 기록
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("versions"); s.add_argument("law"); s.set_defaults(f=cmd_versions)
    s = sub.add_parser("find"); s.add_argument("law"); s.add_argument("article", help="55, 70조의2 형식")
    s.add_argument("--as-of", type=_iso, default=dt.date.today().isoformat())
    s.add_argument("--fetch", action="store_true", help="API로 그 날짜의 시행판을 받은 뒤 찾는다")
    s.set_defaults(f=cmd_find)
    s = sub.add_parser("rule"); s.add_argument("rule", nargs="?", default=""); s.add_argument("--year", type=int, default=dt.date.today().year - 1, help="귀속연도 (기본: 작년)")
    s.add_argument("--on", type=_iso, help="공급일·지급일·신고일 등 사건 날짜 YYYY-MM-DD"); s.set_defaults(f=cmd_rule)
    argv = sys.argv[1:]
    # '부가가치세법 시행령 84' → '부가가치세법시행령 84' (법령명과 시행령·시행규칙을 띄어 써도 되게)
    for i in range(len(argv) - 1):
        if argv[i + 1] in ("시행령", "시행규칙") and argv[i].endswith("법"):
            argv = argv[:i] + [argv[i] + argv[i + 1]] + argv[i + 2:]
            break
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
