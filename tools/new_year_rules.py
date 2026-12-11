"""새 귀속연도의 잠정 규칙 파일을 만든다.

직전 연도 규칙을 복사해 `상태: 잠정`, `기준일: 오늘`, `법령버전: 오늘 시행 중인 저장 판`으로 바꾼다. 값은 그대로 복사되므로
그 뒤 `python tools/audit_rules.py <연도> --diff --prev` 로 직전 연도 판과 달라진 조문을 보고 값을 고쳐야 한다.
경비율 고시는 귀속연도가 끝난 뒤(보통 다음 해 3월) 나오므로 `경비율: null`로 둔다 → 경비율 방식 계산이 막힌다.

확정 조건 (상태를 '확정'으로 바꾸기 전에 확인):
  1. 과세기간 종료일(12.31.)에 시행 중인 판을 모두 받아 법령버전으로 고정 (fetch_law.py --as-of <연도>-12-31)
  2. 그 판과 대조하는 tests/test_rules_vs_law.py 통과
  3. 경비율 고시 수집 (convert_expense_rates.py) 후 '경비율' 경로 기록

사용 예:
    python tools/new_year_rules.py 2026
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "reference" / "rules"
sys.path.insert(0, str(ROOT / "tools"))
from law import in_force  # noqa: E402


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("year", type=int)
    ap.add_argument("--force", action="store_true", help="이미 있으면 덮어쓴다")
    ap.add_argument("--from", dest="src", type=int, default=None, help="복사할 규칙 연도 (기본: 직전 연도). 과거 연도를 만들 때는 다음 연도")
    ap.add_argument("--as-of", default=None, help="법령버전 기준일 (기본: 오늘 = 잠정). 과거 연도는 <연도>-12-31 → 상태 '검토중'")
    a = ap.parse_args()
    out = RULES / f"{a.year}.json"
    if out.exists() and not a.force:
        raise SystemExit(f"{out.relative_to(ROOT)} 이 이미 있습니다 (--force 로 덮어쓰기)")
    src = a.src or (a.year - 1)
    prev_p = RULES / f"{src}.json"
    if not prev_p.exists():
        raise SystemExit(f"복사할 규칙 {prev_p.name} 이 없습니다")
    prev = json.loads(prev_p.read_text(encoding="utf-8"))
    today = a.as_of or dt.date.today().isoformat()
    past = bool(a.as_of)

    R = {"귀속연도": a.year, "상태": "검토중" if past else "잠정", "기준일": today,
         "설명": (f"{a.year}년 귀속({a.year + 1}년 신고) 계산 규칙 — 검토중. {today} 시행 법령을 기준으로 {src}년 규칙을 옮긴 것이다. "
                 f"값을 법령 원문과 대조(tests)하고 경비율 고시를 넣은 뒤 '확정'으로 바꾼다." if past else
                 f"{a.year}년 귀속({a.year + 1}년 신고) 계산 규칙 — 잠정. {today} 현재 시행 중인 법령을 기준으로 {src}년 규칙을 옮긴 것이다. "
                 f"과세기간 종료일({a.year}-12-31) 시행 법령과 경비율 고시가 확정되면 '확정'으로 바꾼다 (tools/new_year_rules.py 설명 참고).")}
    versions, missing = {}, []
    for name in prev["법령버전"]:
        v = in_force(name, today)
        if v:
            versions[name] = v[1]
        else:
            missing.append(name)
    R["법령버전"] = versions
    R["경비율"] = None
    R["개정점검"] = {"설명": prev["개정점검"]["설명"]}
    for k, v in prev.items():
        if k in R or k in ("귀속연도", "상태", "기준일", "설명"):
            continue
        R[k] = v
    # 규칙 항목별 법령버전 고정(전자신고세액공제 등)은 새 연도에는 뜻이 없으므로 지운다
    for k, v in R.items():
        if isinstance(v, dict) and "법령버전" in v and k != "공휴일":
            del v["법령버전"]
    R["인적용역_초과율_기준금액"] = {**prev["인적용역_초과율_기준금액"],
                                   "근거": f"{a.year}년 귀속 경비율 고시 미발표 — {prev['인적용역_초과율_기준금액']['근거']} 값을 임시로 둠 (확인 필요)"}
    out.write_text(json.dumps(R, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"✓ {out.relative_to(ROOT)} 생성 ({R['상태']}, 기준일 {today}, 원본 {src}년)")
    for n, v in versions.items():
        mark = "" if v == prev["법령버전"].get(n) else "  ← 직전 연도와 다른 판"
        print(f"  {n}: {v}{mark}")
    if missing:
        print(f"⚠ 저장된 판이 없는 법령: {', '.join(missing)}")
    nxt = f"python tools/audit_rules.py {src} --prev --diff   # {a.year}→{src} 사이 바뀐 조문 → {a.year} 값 되돌리기" if past else \
          f"python tools/audit_rules.py {a.year} --prev --diff   # 직전 연도 판 대비 바뀐 조문 → 값 갱신"
    print(f"\n다음: {nxt}\n      python -m unittest discover tests            # 법령 원문 대조")


if __name__ == "__main__":
    main()
