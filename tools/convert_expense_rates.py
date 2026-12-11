"""국세청 경비율 원본(xlsx + 고시 hwpx)을 CSV/마크다운으로 변환하고 서로 교차 검증한다.

원본: 국세청 누리집(nts.go.kr) 공지사항·고시 게시판의 첨부파일
      reference/expense-rates/<귀속연도>/raw/ 에 그대로 보관
결과: reference/expense-rates/<귀속연도>/경비율.csv   (업종코드별 수치 + 적용기준)
      reference/expense-rates/<귀속연도>/고시.md       (고시 본문 조문)

사용 예:
    python tools/convert_expense_rates.py 2025

엑셀 수치와 고시 원문 표의 수치가 하나라도 다르면 중단한다.
"""

from __future__ import annotations

import csv
import hashlib
import html
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "reference" / "expense-rates"


def read_xlsx(path: Path) -> list[list[str]]:
    """표준 라이브러리만으로 첫 시트를 읽는다 (openpyxl 불필요)."""
    z = zipfile.ZipFile(path)
    ss = [html.unescape(re.sub(r"<[^>]+>", "", m))
          for m in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S)]
    sheet = z.read("xl/worksheets/sheet1.xml").decode()
    rows = []
    for r in re.findall(r"<row [^>]*>(.*?)</row>", sheet, re.S):
        row: dict[int, str] = {}
        for col, attrs, inner in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', r, re.S):
            m = re.search(r"<v>(.*?)</v>", inner or "")
            v = m.group(1) if m else ""
            if 't="s"' in attrs and v:
                v = ss[int(v)]
            idx = 0
            for ch in col:
                idx = idx * 26 + ord(ch) - 64
            row[idx - 1] = html.unescape(v)
        rows.append([row.get(i, "") for i in range(max(row) + 1)] if row else [])
    return rows


def rate(v: str) -> str:
    """9.6999999999999993 → '9.7' (고시는 소수 첫째 자리까지)"""
    return f"{float(v):.1f}" if v.strip() else ""


def read_hwpx(path: Path) -> list[str]:
    z = zipfile.ZipFile(path)
    out = []
    for n in sorted(x for x in z.namelist() if re.match(r"Contents/section\d+\.xml", x)):
        for p in re.findall(r"<hp:p\b.*?</hp:p>", z.read(n).decode("utf-8"), re.S):
            t = html.unescape(re.sub(r"<[^>]+>", "", "".join(re.findall(r"<hp:t>(.*?)</hp:t>", p, re.S)))).strip()
            if t:
                out.append(t)
    return out


def gosi_table(lines: list[str]) -> dict[str, tuple[str, list[str]]]:
    """고시 제3조 표: 업종코드 → (업종명, [숫자들])"""
    table: dict[str, tuple[str, list[str]]] = {}
    i = 0
    while i < len(lines):
        if re.fullmatch(r"\d{6}", lines[i]) and i + 1 < len(lines):
            code, name, nums = lines[i], lines[i + 1], []
            j = i + 2
            while j < len(lines) and re.fullmatch(r"\d+\.\d+", lines[j]) and len(nums) < 3:
                nums.append(lines[j])
                j += 1
            table[code] = (name, nums)
            i = j
        else:
            i += 1
    return table


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def read_gosi_pdf(path: Path) -> tuple[list[str], dict[str, tuple[str, list[str]]]]:
    """고시 PDF (law.go.kr 행정규칙 첨부파일): (본문 문단 — 표 앞·뒤 조문과 부칙, 업종코드 → (업종명, [숫자들])).
    표 한 줄은 '코드 업태 / 업종명 단순(기본) [초과] 기준' 이다."""
    from pypdf import PdfReader   # 고시가 .hwp 뿐인 연도(2023년 귀속)에만 필요
    text = "\n".join(pg.extract_text() or "" for pg in PdfReader(path).pages).replace("　", " ")
    num = r"(?<![\d.])\d{1,3}\.\d(?![\d.])"
    table: dict[str, tuple[str, list[str]]] = {}
    body: list[str] = []
    cur, tail = None, False
    for ln in (x.strip() for x in text.splitlines()):
        if not ln:
            continue
        if cur and re.match(r"제\d+조\(|부칙", ln):   # 표가 끝나고 나오는 조문(제4조 등)·부칙
            tail = True
        if tail:
            body.append(ln)
            continue
        m = re.match(r"(\d{6})(?:\s+(.*))?$", ln)
        if m:
            cur, rest = m.group(1), m.group(2) or ""
            table[cur] = (re.sub(num, "", rest).strip(), re.findall(num, rest)[:3])
        elif cur and len(table[cur][1]) < 2:   # 업종명·숫자가 다음 줄로 넘어간 경우 (예: 241115)
            name, nums = table[cur]
            table[cur] = ((name + re.sub(num, "", ln)).strip(), (nums + re.findall(num, ln))[:3])   # 한글은 낱말 중간에서 줄이 바뀐다
        elif cur is None:
            body.append(ln)
    # PDF 줄바꿈을 문단으로: 조문·부칙·머리 줄에서만 새 문단을 연다
    paras: list[str] = []
    for ln in body:
        if not paras or re.match(r"제\d+조\(|부칙|국세청고시|\d{4}\s*년\s*\d+\s*월|국\s*세\s*청\s*장|업종코드", ln):
            paras.append(ln)
        else:
            paras[-1] = re.sub(r"\s+", " ", paras[-1] + " " + ln)
    return paras, table


def with_gosi_pdf(year: str, d: Path, xlsx: Path, pdf: Path, prefer_gosi: bool) -> None:
    """엑셀 ↔ 고시 PDF 교차 검증. 다르면 중단하고, --prefer-gosi 면 고시 값을 쓰고 차이를 고시.md 에 남긴다."""
    data = xlsx_only(year, d, xlsx, None, write=False)
    body, gt = read_gosi_pdf(pdf)
    errs, fixed = [], []
    for r in data:
        code, simple, over, basic = r[1], rate(r[7]), rate(r[8]), rate(r[9])
        if code not in gt:
            errs.append(f"{code}: 고시 표에 없음")
            continue
        nums = [rate(x) for x in gt[code][1]]
        want = [simple, over, basic] if len(nums) == 3 else [simple, basic]
        if nums != want:
            if prefer_gosi and len(nums) in (2, 3):
                fixed.append((code, want, nums))
                r[7], r[8], r[9] = (nums[0], nums[1], nums[2]) if len(nums) == 3 else (nums[0], "", nums[1])
            else:
                errs.append(f"{code}: 고시 {nums} ≠ 엑셀 {want}")
    errs += [f"{c}: 엑셀에 없음" for c in sorted(set(gt) - {r[1] for r in data})]
    if errs:
        print("✗ 교차 검증 실패:\n" + "\n".join(errs[:30]) + ("\n(고시 값을 쓰려면 --prefer-gosi)" if not prefer_gosi else ""))
        raise SystemExit(1)
    out = d / "경비율.csv"
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["업종코드", "고시업종명", "업태명", "중분류", "세분류", "세세분류",
                    "단순경비율_기본", "단순경비율_초과", "기준경비율", "적용기준내용"])
        for r in data:
            over = rate(r[8])
            w.writerow([r[1], gt[r[1]][0], r[2], r[3], r[4], r[5], rate(r[7]), over if over not in ("", "0.0") else "", rate(r[9]),
                        re.sub(r"\s*\n\s*", " / ", r[6].replace("\r", "")).strip()])
    md = [f"# {year}년 귀속 경비율 고시", "",
          f"> - 원본: `raw/{pdf.name}` (sha256 {sha(pdf)}) · 국가법령정보센터 행정규칙 첨부파일 (고시 원문 .hwp 의 PDF판)",
          f"> - 수치표(제3조)는 [`경비율.csv`](경비율.csv) 로 변환 — 엑셀 `raw/{xlsx.name}` (sha256 {sha(xlsx)})과 코드별 교차 검증",
          "> - 자동 생성본(tools/convert_expense_rates.py) — 직접 수정 금지", ""]
    md += [x for p in body if not p.startswith("업종코드") for x in (p, "")]   # 표 머리글 줄은 빼고 문단마다 빈 줄
    if fixed:
        md += ["", "## 엑셀과 고시 원문이 다른 업종 (고시 값 적용)", "", "| 업종코드 | 엑셀 | 고시 원문 (적용) |", "|---|---|---|"]
        md += [f"| {c} | {' / '.join(x for x in a if x)} | {' / '.join(b)} |" for c, a, b in fixed]
    (d / "고시.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(f"✓ {year}년 귀속: 업종 {len(data)}개, 고시 PDF와 교차 검증" + (f" — 엑셀과 다른 {len(fixed)}개는 고시 값 적용: {[c for c, _, _ in fixed]}" if fixed else " 일치")
          + f" → {out.relative_to(ROOT)}")


def xlsx_only(year: str, d: Path, xlsx: Path, hwpx: Path | None, write: bool = True):
    """엑셀만으로 변환 (고시 표와의 교차 검증 없음). 고시업종명은 엑셀의 세세분류를 쓴다. write=False 면 데이터 행만 돌려준다."""
    rows = read_xlsx(xlsx)
    exp = ["귀속연도", "업종코드", "업태명", "중분류", "세분류", "세세분류", "적용기준내용",
           "단순경비율(일반율)", "단순경비율(초과율)", "기준경비율(일반율)"]
    alias = {"귀속": "귀속연도", "대분류": "업태명", "적용범위 및 기준": "적용기준내용"}
    norm_h = lambda r: [alias.get(h.replace("\r\n", "").replace("\n", "").strip(), h.replace("\r\n", "").replace("\n", "").strip()) for h in r]  # noqa: E731
    hi = next((i for i, r in enumerate(rows[:5]) if norm_h(r)[:10] == exp), None)
    if hi is None:
        raise SystemExit(f"엑셀 머리글이 예상과 다릅니다: {rows[:3]}")
    data = [[c.replace("_x000D_", "") if isinstance(c, str) else c for c in r] for r in rows[hi + 1:] if r and len(r) > 9 and r[1]]
    if any(r[0] != year for r in data):
        raise SystemExit("엑셀에 다른 귀속연도 행이 섞여 있습니다.")
    if not write:
        return data
    out = d / "경비율.csv"
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["업종코드", "고시업종명", "업태명", "중분류", "세분류", "세세분류",
                    "단순경비율_기본", "단순경비율_초과", "기준경비율", "적용기준내용"])
        for r in data:
            over = rate(r[8])
            w.writerow([r[1], r[5], r[2], r[3], r[4], r[5], rate(r[7]), over if over not in ("", "0.0") else "", rate(r[9]),
                        re.sub(r"\s*\n\s*", " / ", r[6].replace("\r", "")).strip()])
    md = [f"# {year}년 귀속 경비율 (엑셀 기준 — 고시 원문과 교차 검증하지 않음)", "",
          f"> - 원본: `raw/{xlsx.name}` (sha256 {sha(xlsx)}) · 국세청 누리집 분야별해설 책자 게시판",
          "> - 이 연도 고시 원문은 .hwp(구 형식)라 변환하지 못했다. 수치는 국세청 엑셀 그대로이고 `고시업종명`은 엑셀의 세세분류다.",
          "> - 자동 생성본(tools/convert_expense_rates.py --xlsx-only) — 직접 수정 금지", ""]
    if hwpx:
        lines = read_hwpx(hwpx)
        md += [f"> - 아래 조문 문장은 책자 `raw/{hwpx.name}` (sha256 {sha(hwpx)})에 실린 고시 본문에서 옮겼다", ""]
        for i, ln in enumerate(lines):
            if re.match(r"제\d+조", ln) and ("【" in ln or "(" in ln):
                nxt = lines[i + 1] if i + 1 < len(lines) and not re.match(r"제\d+조", lines[i + 1]) else ""
                md.append(f"**{ln.strip()}** {nxt.strip()}\n")
    (d / "고시.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(f"✓ {year}년 귀속: 업종 {len(data)}개 (엑셀만, 교차 검증 없음) → {out.relative_to(ROOT)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("year", nargs="?", default="2025", help="귀속연도 (기본 2025)")
    ap.add_argument("--xlsx-only", action="store_true",
                    help="고시 hwpx가 없을 때(2023년 귀속: 고시가 .hwp) 엑셀만으로 CSV를 만들고, 책자 hwpx가 있으면 고시 본문 문장만 옮긴다 (교차 검증 없음)")
    ap.add_argument("--prefer-gosi", action="store_true",
                    help="고시 PDF와 엑셀 수치가 다르면 중단하지 않고 고시 원문 값을 쓴다 (차이는 고시.md 에 기록)")
    a = ap.parse_args()
    year = a.year
    d = BASE / year
    xlsx = next((d / "raw").glob("*.xlsx"), None)
    hwpx = next((d / "raw").glob("*고시*.hwpx"), None) or (next((d / "raw").glob("*.hwpx"), None) if a.xlsx_only else None)
    if a.xlsx_only and xlsx:
        return xlsx_only(year, d, xlsx, hwpx)
    pdf = next((d / "raw").glob("*고시*.pdf"), None)
    if xlsx and not hwpx and pdf:   # 고시 원문이 .hwp 뿐인 연도: law.go.kr 행정규칙 첨부 PDF로 대조
        return with_gosi_pdf(year, d, xlsx, pdf, a.prefer_gosi)
    if not xlsx or not hwpx:
        raise SystemExit(f"{d.relative_to(ROOT) / 'raw'} 에 경비율 xlsx 와 고시 hwpx 가 있어야 합니다 "
                         f"(국세청 누리집 고시 게시판 첨부파일). 지금: {[x.name for x in (d / 'raw').glob('*')] if (d / 'raw').exists() else '폴더 없음'}")

    rows = read_xlsx(xlsx)
    exp = ["귀속연도", "업종코드", "업태명", "중분류", "세분류", "세세분류", "적용기준내용",
           "단순경비율(일반율)", "단순경비율(초과율)", "기준경비율(일반율)"]
    alias = {"귀속": "귀속연도", "대분류": "업태명", "적용범위 및 기준": "적용기준내용"}   # 2023년 파일의 머리글
    norm_h = lambda r: [alias.get(h.replace("\r\n", "").replace("\n", "").strip(), h.replace("\r\n", "").replace("\n", "").strip()) for h in r]  # noqa: E731
    hi = next((i for i, r in enumerate(rows[:5]) if norm_h(r)[:10] == exp), None)
    if hi is None:
        raise SystemExit(f"엑셀 머리글이 예상과 다릅니다: {rows[:3]}")
    data = [[c.replace("_x000D_", "") if isinstance(c, str) else c for c in r] for r in rows[hi + 1:] if r and len(r) > 9 and r[1]]
    if any(r[0] != year for r in data):
        raise SystemExit("엑셀에 다른 귀속연도 행이 섞여 있습니다.")

    lines = read_hwpx(hwpx)
    gt = gosi_table(lines)

    # 교차 검증: 고시 표의 숫자 = [단순 기본율, (초과율), 기준경비율]
    errs = []
    for r in data:
        code, simple, over, basic = r[1], rate(r[7]), rate(r[8]), rate(r[9])
        if code not in gt:
            errs.append(f"{code}: 고시 표에 없음")
            continue
        nums = [rate(x) for x in gt[code][1]]
        want = [simple, over, basic] if len(nums) == 3 else [simple, basic]
        if nums != want:
            errs.append(f"{code}: 고시 {nums} ≠ 엑셀 {want}")
    extra = set(gt) - {r[1] for r in data}
    errs += [f"{c}: 엑셀에 없음" for c in sorted(extra)]
    if errs:
        print("✗ 교차 검증 실패:\n" + "\n".join(errs[:30]))
        raise SystemExit(1)

    out = d / "경비율.csv"
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["업종코드", "고시업종명", "업태명", "중분류", "세분류", "세세분류",
                    "단순경비율_기본", "단순경비율_초과", "기준경비율", "적용기준내용"])
        for r in data:
            over = rate(r[8])
            w.writerow([r[1], gt[r[1]][0], r[2], r[3], r[4], r[5], rate(r[7]),
                        over if over not in ("", "0.0") else "", rate(r[9]),
                        re.sub(r"\s*\n\s*", " / ", r[6].replace("\r", "")).strip()])

    # 고시 본문(표 제외) → 마크다운
    body = [ln for ln in lines if not (ln in gt or re.fullmatch(r"\d+\.\d+", ln)
                                       or any(ln == v[0] for v in gt.values()))]
    body = [ln for ln in body if ln not in ("업종코드", "업종명", "단순경비율", "기준경비율", "기본율", "초과율")]
    md = [f"# {body[1]} ({body[0]})", "",
          f"> - 원본: `raw/{hwpx.name}` (sha256 {sha(hwpx)}) · 국세청 누리집 고시 게시판",
          f"> - 수치표(제3조)는 [`경비율.csv`](경비율.csv) 로 변환 — 엑셀 `raw/{xlsx.name}` (sha256 {sha(xlsx)})과 코드별 교차 검증 완료",
          "> - 자동 생성본(tools/convert_expense_rates.py) — 직접 수정 금지", ""]
    md += [ln if not re.match(r"제\d+조|부칙", ln) else f"\n**{ln.split(')')[0]})** {ln.split(')', 1)[1].strip()}"
           if ")" in ln and re.match(r"제\d+조\(", ln) else f"\n## {ln}" if ln.startswith("부칙") else ln
           for ln in body[2:]]
    (d / "고시.md").write_text("\n".join(md).replace("\n\n\n", "\n\n") + "\n", encoding="utf-8", newline="\n")

    print(f"✓ {year}년 귀속: 업종 {len(data)}개, 고시 표와 교차 검증 일치 → {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
