"""홈택스 「업종코드-11차 표준산업분류 연계표」(xlsx) → reference/ksic/업종코드_KSIC11.csv

국세청 업종코드(경비율 고시의 6자리 코드)와 한국표준산업분류(KSIC) 제11차 코드(5자리)를 잇는 표.
한 업종코드가 여러 KSIC에 걸치면 행이 여러 개다(모두 보존). 원문의 '연계'·'메인' 열은 뜻을 해석하지 않고 그대로 둔다.
원문은 인적용역 업종코드(940***)의 KSIC 코드 끝에 '+'를 붙여 둔다(예: 62010+). 원문에 설명이 없어 뜻은 해석하지 않고
KSIC11(5자리)과 KSIC11_플러스('+' 여부)로 나눠 보존한다.

    python tools/convert_ksic.py
"""

from __future__ import annotations

import csv
import io
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from convert_expense_rates import read_xlsx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KSIC = ROOT / "reference" / "ksic"
SOURCE_URL = ("https://teht.hometax.go.kr/doc/rn/a/a/"
              "%EC%97%85%EC%A2%85%EC%BD%94%EB%93%9C-%ED%91%9C%EC%A4%80%EC%82%B0%EC%97%85%EB%B6%84%EB%A5%98%20"
              "%EC%97%B0%EA%B3%84%ED%91%9C_%ED%99%88%ED%83%9D%EC%8A%A4%20%EA%B2%8C%EC%8B%9C.xlsx")
COLS = ["업종코드", "업종명", "KSIC11", "KSIC11_플러스", "대분류", "대분류명", "중분류", "중분류명", "소분류", "소분류명",
        "세분류", "세분류명", "세세분류명", "연계_원문", "메인_원문", "세부설명"]


def fail(msg: str) -> None:
    print("✗ " + msg)
    raise SystemExit(1)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    src = next((KSIC / "raw").glob("*.xlsx"))
    rows = read_xlsx(src)
    head = [re.sub(r"\s+", "", x) for x in (rows[4] + [""] * 28)[:28]]
    # 머리글 확인: 왼쪽은 업종코드(10차 분류), 오른쪽은 표준산업분류 11차
    if "귀속업종코드" not in head[2] or head[13] != "표준산업분류" or head[24] != "메인":
        fail(f"연계표 머리글이 예상과 다릅니다: {head[:26]}")
    data = [(r + [""] * 28)[:28] for r in rows[5:] if any(x.strip() for x in r)]

    out = []
    for r in data:
        code, raw = r[2].strip(), r[13].strip()
        m = re.fullmatch(r"(\d{5})(\+?)", raw)
        if raw and not m:
            fail(f"KSIC 코드 형식 오류: {raw} (업종코드 {code})")
        if m and m.group(2) and not code.startswith("940"):
            fail(f"'+' 표시가 인적용역(940***)이 아닌 업종코드에 있습니다: {code} {raw}")
        if code and not re.fullmatch(r"\d{6}", code):
            fail(f"업종코드 형식 오류: {code}")
        ksic, plus = (m.group(1), m.group(2)) if m else ("", "")
        out.append([code, r[11].strip(), ksic, plus, r[14], r[15], r[16], r[17], r[18], r[19], r[20], r[21], r[22],
                    r[23], r[24], re.sub(r"\s*\n\s*", " / ", r[25].replace("\r", "")).strip()])

    by_code = defaultdict(list)
    for o in out:
        if o[0]:
            by_code[o[0]].append(o)
    sections = sorted({(o[4], o[5]) for o in out if o[4]})
    if [s for s, _ in sections] != list("ABCDEFGHIJKLMNOPQRSTU"):
        fail(f"KSIC 대분류가 A~U 21개가 아닙니다: {sections}")

    dst = KSIC / "업종코드_KSIC11.csv"
    with dst.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLS)
        w.writerows(out)
    with (KSIC / "KSIC11_대분류.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["대분류", "대분류명"])
        w.writerows(sections)

    # 최신 경비율 업종코드가 연계표에 있는지
    rates = sorted((ROOT / "reference" / "expense-rates").glob("*/경비율.csv"))
    cover = {}
    if rates:
        codes = {r["업종코드"]: r["고시업종명"] for r in csv.DictReader(io.StringIO((rates[-1]).read_text(encoding="utf-8")))}
        missing = sorted(set(codes) - set(by_code))
        cover = {"경비율": str(rates[-1].relative_to(ROOT)), "경비율_업종코드": len(codes),
                 "연계표에_없음": {c: codes[c] for c in missing}}
    cross = {c: sorted({o[4] for o in v if o[4]}) for c, v in by_code.items() if len({o[4] for o in v if o[4]}) > 1}
    meta = {"source": SOURCE_URL, "raw": src.name, "sha256": hashlib.sha256(src.read_bytes()).hexdigest()[:16],
            "rows": len(out), "플러스표시_행": sum(1 for o in out if o[3]), "업종코드": len(by_code), "다중연계_업종코드": sum(len(v) > 1 for v in by_code.values()),
            "여러_대분류_업종코드": cross, "KSIC없는_업종코드": sorted(c for c, v in by_code.items() if not any(o[2] for o in v)),
            "coverage": cover}
    (KSIC / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"✓ 연계표 {len(out)}행, 업종코드 {len(by_code)}개 (다중연계 {meta['다중연계_업종코드']}개), KSIC 대분류 {len(sections)}개 → {dst.relative_to(ROOT)}")
    if cover:
        print(f"  {cover['경비율']} 업종코드 {cover['경비율_업종코드']}개 중 연계표에 없음: {cover['연계표에_없음'] or '없음'}")


if __name__ == "__main__":
    main()
