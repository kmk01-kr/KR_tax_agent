"""간이과세 배제 지역·건물 조회 — 국세청 고시 「간이과세 배제기준」 [별표 4] 지역기준.

부가가치세법 시행령 제109조②9호는 국세청장이 정한 지역·건물에서 하는 사업을 간이과세에서 뺀다. 그 목록이 고시 별표 4다
(세무서별로 백화점·할인점·대형건물·지역(동) 단위, 각 칸의 '적용 범위'에 전사업자 또는 업종, 그리고 '다만, 다음 사업자는 제외').

    python tools/simple_exclusion.py 역삼동
    python tools/simple_exclusion.py 테헤란로 152
    python tools/simple_exclusion.py 역삼동 --code 552303     # 그 칸의 제외(예외) 목록에 업종코드가 있는지

이름·주소 글자로 찾는 것이라, 나오지 않는다고 배제 대상이 아니라고 단정하지 않는다 — 관할 세무서에서 주소로 확인한다.
고시는 현행판만 받아 둔다(과거 판 없음) — '현행 기준'으로 답한다.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "reference" / "law" / "간이과세배제기준"


def blocks(text: str):
    """[(세무서 제목, [행 묶음 텍스트, ...])] — 별표 4 구간만."""
    seg = text[text.index("[별표 4]"):]
    nxt = re.search(r"\n## \[별표 5\]", seg)
    seg = seg[:nxt.start()] if nxt else seg
    out, title, rows, cur = [], None, [], []
    for line in seg.splitlines():
        m = re.match(r"\s*(\S+지방국세청)\s+(\S+세무서)\s*$", line)
        if m:
            if title:
                rows.append("\n".join(cur)); out.append((title, [r for r in rows if r.strip()]))
            title, rows, cur = f"{m.group(1)} {m.group(2)}", [], []
            continue
        if title is None:
            continue
        if line.startswith(("┠", "┗", "┣")):
            rows.append("\n".join(cur)); cur = []
        elif line.startswith("┃"):
            cur.append(line)
    if title:
        rows.append("\n".join(cur)); out.append((title, [r for r in rows if r.strip()]))
    return out


def flat(row: str) -> str:
    return re.sub(r"[\s┃│├┤┼]+", "", row)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("keywords", nargs="+", help="동·도로명·건물명 (여러 단어면 모두 들어간 칸)")
    ap.add_argument("--code", help="업종코드 6자리 (예: 552303) — 찾은 칸의 제외(예외) 목록에 있는지")
    a = ap.parse_args()
    files = sorted(DIR.glob("*_별표.md"))
    if not files:
        raise SystemExit("간이과세 배제기준 별표가 저장돼 있지 않습니다 (reference/law/간이과세배제기준).")
    f = files[-1]
    keys = [k.replace(" ", "") for k in a.keywords]
    hits = []
    for title, rows in blocks(f.read_text(encoding="utf-8")):
        for row in rows:
            if all(k in flat(row) for k in keys):
                hits.append((title, row))
    print(f"# 간이과세 배제 지역·건물 조회 — '{' '.join(a.keywords)}' ({f.stem}, 현행 기준)\n")
    if not hits:
        print("- 별표 4에서 이 글자를 찾지 못했습니다. 동 이름(예: 역삼동)이나 건물명으로 다시 찾아보고, 그래도 없으면 관할 세무서에 주소로 확인하세요 — 검색에 없다고 배제 대상이 아니라고 단정하지 않습니다.")
    for title, row in hits[:12]:
        print(f"## {title}\n")
        print("```text\n" + row.replace("?", "○") + "\n```\n")
        if a.code:
            ok = a.code in flat(row)
            print(f"- 업종코드 {a.code}: {'이 칸의 제외(예외) 목록에 있습니다 — 면적 등 조건을 원문으로 확인' if ok else '이 칸의 제외 목록에 없습니다 — 사업장이 이 칸의 지역·건물 안에 있으면 간이과세가 배제됩니다(그 밖의 주소면 해당 없음)'}\n")
    if len(hits) > 12:
        print(f"- 그 밖에 {len(hits) - 12}칸이 더 있습니다 — 단어를 더 넣어 좁히세요.")
    print("- 근거: 부가가치세법 시행령 제109조②9호, 국세청 고시 「간이과세 배제기준」 제5조·[별표 4]. '전사업자'는 업종과 관계없이 배제, 괄호의 '다만, 다음 사업자는 제외'에 든 업종·면적 조건이면 간이과세 가능.")
    print("- 배제가 사업 규모·업황에 비춰 현저히 부적합하면 관할 세무서장 확인을 거쳐 간이과세를 적용받을 수 있는 규정이 있습니다(고시 제7조). 고시는 해마다 바뀔 수 있으니 개업 직전 다시 확인하세요.")


if __name__ == "__main__":
    main()
