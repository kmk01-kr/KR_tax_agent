"""국세청 발간 책자(PDF) → 쪽 단위 마크다운.

원본: reference/nts/책자/raw/<이름>.pdf (Git 제외, 출처는 BOOKS 와 manifest.json)
결과: reference/nts/책자/<이름>.md  (## p.<PDF 쪽번호> 로 나눈 본문 텍스트)
      reference/nts/책자/manifest.json (출처·게시일·해시·쪽수)

이 책자들은 글꼴에 유니코드 대응표가 없는 부분이 있어 pdftotext 로는 한글이 빠진다.
pypdfium2(PDFium) 로 추출한다:  python -m pip install pypdfium2

사용 예:
    python tools/convert_booklet.py            # BOOKS 전체
    python tools/convert_booklet.py 개정세법해설_2025
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "reference" / "nts" / "책자"
DL = "https://www.nts.go.kr/comm/nttFileDownload.do?fileKey="

BOOKS = {
    "부가가치세_신고안내매뉴얼_2025-2기확정": {
        "제목": "2025.2기 확정 부가가치세 신고안내 매뉴얼",
        "발행": "국세청",
        "게시일": "2026-01-26",
        "게시판": "국세청 > 국세신고안내 > 부가가치세 > 참고자료실 (https://www.nts.go.kr/nts/na/ntt/selectNttList.do?mi=2409&bbsId=30008)",
        "원본": DL + "e942df95ea2f51705ab9917866defbf5",
        "적용": "2025년 2기(2025-07-01~12-31) 확정신고 (2026-01-26 기한)",
    },
    "세금절약가이드1_2026": {
        "제목": "2026 세금절약 가이드 I",
        "발행": "국세청",
        "게시일": "2026-05-14",
        "게시판": "국세청 > 통합자료실 > 국세청 발간책자 > 세금안내 책자 (https://www.nts.go.kr/nts/na/ntt/selectNttList.do?mi=40298&bbsId=50696)",
        "원본": DL + "f4cada5a8ee3e39252a6c9a35acc61a0",
        "적용": "2025년 귀속 (2026년 신고) — 계산 사례 → tests/test_nts_examples.py",
    },
    "세금절약가이드1_2025": {
        "제목": "2025 세금절약 가이드 I",
        "발행": "국세청",
        "게시일": "2025-05-01",
        "게시판": "국세청 > 통합자료실 > 국세청 발간책자 > 세금안내 책자 (https://www.nts.go.kr/nts/na/ntt/selectNttList.do?mi=40298&bbsId=50696)",
        "원본": DL + "faf5fa55e1c647f2d3c64bb6705ccf52",
        "적용": "2024년 귀속 (2025년 신고) — 계산 사례 대조",
    },
    "세금절약가이드1_2024": {
        "제목": "2024 세금절약 가이드 I",
        "발행": "국세청",
        "게시일": "2024-05-07",
        "게시판": "국세청 > 통합자료실 > 국세청 발간책자 > 세금안내 책자 (https://www.nts.go.kr/nts/na/ntt/selectNttList.do?mi=40298&bbsId=50696)",
        "원본": DL + "59adcfd9deaf10a2dd55ff65672c53b9",
        "적용": "2023년 귀속 (2024년 신고) — 계산 사례 대조",
    },
    "개정세법해설_2025": {
        "제목": "2025년 개정세법 해설",
        "발행": "국세청",
        "게시일": "2025-04-14",
        "게시판": "국세청 > 통합자료실 > 국세청 발간책자 > 개정세법해설 (https://www.nts.go.kr/nts/na/ntt/selectNttList.do?mi=7133&bbsId=1083)",
        "원본": DL + "f68d3da9c1693e8caf15422d2d202f46",
        "적용": "2024년 12월 개정 세법 (대부분 2025-01-01 시행) — 시행일·적용례는 각 항목과 부칙으로 확인",
    },
    "개정세법해설_2026": {
        "제목": "2026년 개정세법 해설",
        "발행": "국세청",
        "게시일": "2026-04-15",
        "게시판": "국세청 > 통합자료실 > 국세청 발간책자 > 개정세법해설 (https://www.nts.go.kr/nts/na/ntt/selectNttList.do?mi=7133&bbsId=1083)",
        "원본": DL + "617843548eff58cc011fa6db00da4cf8",
        "적용": "2025년 12월 개정 세법 (대부분 2026-01-01 시행) — 시행일·적용례는 각 항목과 부칙으로 확인",
    },
}


def page_text(page) -> str:
    # 일부 책자(부가세 매뉴얼)는 펼침면 2쪽을 한 장에 담고 쪽마다 보이는 영역만 옮겨 놓았다.
    # 전체를 읽으면 옆 쪽 글자가 섞이므로 보이는 영역(cropbox) 안의 글자만 읽는다.
    left, bottom, right, top = page.get_cropbox()
    t = page.get_textpage().get_text_bounded(left, bottom, right, top)
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("￾", "")
    lines = [ln.rstrip() for ln in t.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def convert(name: str, meta: dict, manifest: dict) -> None:
    import pypdfium2 as pdfium

    pdf = DIR / "raw" / f"{name}.pdf"
    if not pdf.exists():
        print(f"✗ {pdf.relative_to(ROOT)} 없음 — 원본을 받으세요: {meta['원본']}")
        raise SystemExit(1)
    doc = pdfium.PdfDocument(str(pdf))
    pages = [page_text(doc[i]) for i in range(len(doc))]
    hangul = sum(len(re.findall(r"[가-힣]", p)) for p in pages)
    if hangul < 200 * len(pages) * 0.2:  # 한 쪽 평균 40자 미만이면 추출 실패로 본다
        print(f"✗ {name}: 한글이 거의 추출되지 않음 ({hangul}자 / {len(pages)}쪽)")
        raise SystemExit(1)
    empty = [i + 1 for i, p in enumerate(pages) if not re.search(r"[가-힣]", p)]
    dup = [i + 1 for i in range(1, len(pages)) if pages[i] and pages[i] == pages[i - 1]]
    if len(dup) > 2:  # 목차가 두 번 인쇄된 정도는 허용
        print(f"✗ {name}: 앞 쪽과 글자가 똑같은 쪽이 {len(dup)}개 ({dup[:10]}) — 펼침면 추출 오류 의심")
        raise SystemExit(1)
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()

    out = [f"# {meta['제목']}", "",
           f"> - 발행: {meta['발행']} · 게시일 {meta['게시일']} · 적용: {meta['적용']}",
           f"> - 게시판: {meta['게시판']}",
           f"> - 원본 PDF: {meta['원본']} (SHA-256 {sha[:16]}…, {len(pages)}쪽)",
           "> - 국세청 안내 책자는 법령이 아니다. 법령 원문(reference/law/)이 우선하며, 인용할 때는 근거 조문을 함께 확인한다.",
           "> - `## p.N` 은 PDF 쪽 순서(1부터)다. 책에 인쇄된 쪽번호와 다를 수 있다.",
           f"> - 자동 변환본(tools/convert_booklet.py, pypdfium2) — 직접 수정 금지. 표는 줄 단위 텍스트로 풀려 있다."
           + (f" 글자가 없는 쪽(그림·표지): {len(empty)}쪽" if empty else ""),
           ""]
    for i, p in enumerate(pages, 1):
        out += [f"## p.{i}", "", "```text", p, "```", ""]
    md = DIR / f"{name}.md"
    md.write_text("\n".join(out), encoding="utf-8", newline="\n")
    manifest[name] = {**meta, "pdfSha256": sha, "pages": len(pages), "textlessPages": empty,
                      "converted": date.today().isoformat(), "file": md.name}
    print(f"✓ {meta['제목']}: {len(pages)}쪽, 한글 {hangul:,}자 → {md.relative_to(ROOT)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="책자 이름 (생략 시 전체)")
    a = ap.parse_args()
    mf = DIR / "manifest.json"
    manifest = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}
    for n in a.names or BOOKS:
        if n not in BOOKS:
            print(f"✗ 모르는 책자: {n} (가능: {', '.join(BOOKS)})")
            raise SystemExit(1)
        convert(n, BOOKS[n], manifest)
    mf.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
