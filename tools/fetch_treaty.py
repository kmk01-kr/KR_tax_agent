"""국가법령정보센터(law.go.kr) OpenAPI(target=trty)에서 조세조약 본문을 받아 조문 단위 마크다운으로 저장한다.

해외주식 배당·이자의 제한세율(원천지국 과세 상한)과 거주자 판정은 조세조약이 1차 근거다.
조약은 법령처럼 시행일별 판이 없고(개정은 의정서로 별도 조약), API가 본문을 하나의 텍스트로 준다.
그래서 `제N조` 경계를 찾아 조문으로 나누고, 개수를 세어 manifest.json에 기록한다 (tests/test_text_cleaning.py가 대조).

사용 예:
    python tools/fetch_treaty.py                      # treaties.txt 전체
    python tools/fetch_treaty.py search "소득에 관한 조세"   # 조약일련번호 찾기
    python tools/fetch_treaty.py --id 1711 --name "한·미 조세조약"

treaties.txt 한 줄: `표시명 | 조약일련번호 [| 정정·개정본 일련번호 …]`
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lawapi  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LAW_DIR = ROOT / "reference" / "law"
LIST_FILE = LAW_DIR / "treaties.txt"
MANIFEST = LAW_DIR / "manifest.json"
CR, LF, TAB = chr(13), chr(10), chr(9)


def ymd(s: str) -> str:
    return f"{s[:4]}-{s[4:6]}-{s[6:]}" if re.fullmatch(r"\d{8}", s) else s


def search(query: str) -> None:
    xml = lawapi.call("lawSearch", target="trty", query=query, display=50)
    print(f"| 조약일련번호 | 조약번호 | 발효일 | 조약명 |\n|---|---|---|---|")
    for m in re.finditer(r"<trty>(.*?)</trty>", xml, re.S):
        b = m.group(1)
        print(f"| {lawapi.field(b, '조약일련번호')} | {lawapi.field(b, '조약번호')} | {ymd(lawapi.field(b, '발효일자'))} "
              f"| {lawapi.field(b, '조약명')} |")


def sections(body: str) -> dict[str, str]:
    """[전문]…[/전문][본문]…[/본문] 같은 대괄호 구획을 나눈다."""
    out = {}
    for m in re.finditer(r"\[([^\]/]+)\](.*?)\[/\1\]", body, re.S):
        out[m.group(1)] = m.group(2)
    return out


def tidy(s: str) -> str:
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"<img[^>]*flSeq=(\d+)[^>]*>", r"[이미지 flSeq=\1: 원문에 텍스트 없음]", s)
    s = re.sub(r"<[^>]+>", "", s)
    return s


def articles_md(main: str) -> tuple[str, int]:
    """본문을 '### 제N조(제목)' 단위로. API 본문은 CR로 줄을, 탭으로 항·호를 구분하고
    조문 머리는 '제N조 제목' 한 줄이다 (본문 속 인용은 '제25조 (사회보장세의 면제)'처럼 괄호가 붙는다)."""
    text = tidy(main).replace(CR + LF, LF).replace(CR, LF)
    head = re.compile(r"^(제\d+조(?:의\d+)?)[ \t]+([^\n\t()]{1,40}?)[ \t]*$", re.M)
    out, n = [], 0
    marks = list(head.finditer(text))
    if marks and marks[0].start() > 0:
        lead = text[: marks[0].start()].strip()
        if lead:
            out.append(lead)
    for i, m in enumerate(marks):
        n += 1
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        title = re.sub(r"\s+", " ", m.group(2)).strip()
        out.append(f"### {m.group(1)}({title})")
        body = [x.strip() for x in text[m.end():end].replace(TAB, LF).split(LF) if x.strip()]
        if body:
            out.append(LF.join(body))
    return (LF + LF).join(out) + LF, n


def fetch(name: str, tid: str, extra_ids: list[str], manifest: dict) -> None:
    xml = lawapi.call("lawService", target="trty", ID=tid)
    info = lawapi.field(xml, "조약기본정보")
    body = lawapi.field(xml, "조약내용")
    sec = sections(body)
    main = sec.get("본문")
    if not main:
        raise RuntimeError(f"[{name}] 본문 구획을 찾지 못했습니다 (구획: {list(sec)})")
    md, n = articles_md(main)
    if n == 0:
        raise RuntimeError(f"[{name}] 조문을 나누지 못했습니다")
    no, ef, sign = lawapi.field(info, "조약번호"), lawapi.field(info, "발효일자"), lawapi.field(info, "서명일자")
    full = lawapi.field(info, "조약명_한글")
    web = f"https://www.law.go.kr/LSW/trtyInfoP.do?mode=4&trtySeq={tid}&chrClsCd=010202"

    notes = []
    for eid in extra_ids:
        ex = lawapi.call("lawService", target="trty", ID=eid)
        einfo = lawapi.field(ex, "조약기본정보")
        ebody = tidy(lawapi.field(ex, "조약내용"))
        imgs = re.findall(r"flSeq=(\d+)", ebody)
        head = re.sub(r"\s+", " ", re.sub(r"\[/?[^\]]+\]", " ", ebody)).strip()[:200]
        notes.append(f"- 관련 문서 {eid} ({lawapi.field(einfo, '조약명_한글')}): {head}"
                     + (f" — 본문이 그림 {len(imgs)}장으로만 제공됨(확인 필요)" if imgs else ""))

    header = (
        f"# {name}\n\n"
        f"> - 정식 명칭: {full}\n"
        f"> - 조약 제{no}호 · 서명 {ymd(sign)} · 발효 {ymd(ef)}\n"
        f"> - 출처: 국가법령정보 공동활용 OpenAPI(trty) · {web}\n"
        f"> - 수집일: {dt.date.today().isoformat()} · 자동 수집본(tools/fetch_treaty.py) — 직접 수정 금지\n"
        f"> - 조약은 시행일별 판이 없다. 개정 의정서·정정은 아래 '관련 문서'와 law.go.kr 조약 검색으로 확인한다.\n"
    )
    if notes:
        header += ">\n> 관련 문서\n" + "\n".join("> " + x for x in notes) + "\n"
    pre = tidy(sec.get("전문", "")).replace(CR, LF).replace(TAB, LF).strip()
    pre_md = f"## 전문\n\n{pre}\n\n" if pre else ""
    tail = "".join(f"## {k}\n\n{tidy(v).replace(CR, LF).replace(TAB, LF).strip()}\n\n" for k, v in sec.items()
                   if k not in ("조약번호", "전문", "본문"))

    d = LAW_DIR / name.replace(" ", "")
    d.mkdir(parents=True, exist_ok=True)
    stem = f"{ymd(ef)}_조약제{no}호"
    (d / f"{stem}.md").write_text(lawapi.scrub(header + "\n" + pre_md + md + ("\n" + tail if tail else "")),
                                  encoding="utf-8", newline="\n")
    manifest.setdefault(name, {})[stem] = {
        "trtySeq": tid, "related": extra_ids, "efYd": ymd(ef), "ancYd": ymd(sign), "ancNo": no,
        "source": web, "via": "api-trty", "fetched": dt.date.today().isoformat(),
        "articles": n, "sha256": hashlib.sha256(md.encode()).hexdigest()[:16],
    }
    print(f"✓ {name}  조약 제{no}호 (발효 {ymd(ef)})  [api-trty] 조문 {n}개  → {(d / stem).relative_to(ROOT)}.md")


def entries() -> list[tuple[str, str, list[str]]]:
    rows = []
    for ln in LIST_FILE.read_text(encoding="utf-8").splitlines():
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        parts = [p.strip() for p in ln.split("|")]
        if len(parts) < 2:
            raise SystemExit(f"treaties.txt 형식 오류: {ln}")
        rows.append((parts[0], parts[1], parts[2:]))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", help="search <검색어>")
    ap.add_argument("query", nargs="?")
    ap.add_argument("--id", help="조약일련번호 (treaties.txt 대신 하나만)")
    ap.add_argument("--name", help="--id 와 함께: 표시명")
    a = ap.parse_args()
    if a.cmd == "search":
        search(a.query or "조세")
        return
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    todo = [(a.name or f"조약{a.id}", a.id, [])] if a.id else entries()
    for name, tid, extra in todo:
        fetch(name, tid, extra, manifest)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
