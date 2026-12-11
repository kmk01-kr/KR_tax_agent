"""국세청 안내 페이지 변경 감시 — 법령처럼 시행판이 없는 근거(누리집 안내·국세상담센터 Q&A·세무서 공지)가 바뀌었는지 본다.

감시 목록은 reference/cases/hometax/watch.json 에 있다. 페이지마다 본문 중 근거로 쓴 부분만 잘라(start~end 표지)
태그·스크립트를 지운 글자로 SHA-256 을 만들어 저장값과 비교한다. FAQ 게시판(kind=faq)은 답변이 따로 불려 오므로
질문 목록의 글번호마다 답변(selectNttCnInfo.do)을 받아 합쳐서 본다.

바뀌었으면 그 페이지를 인용한 문서(cited_in)를 다시 읽고 고친 뒤 --accept 로 새 값을 기록한다.

    python tools/watch_pages.py            # 확인만 (바뀐 것이 있으면 종료 코드 1)
    python tools/watch_pages.py --accept   # 지금 내용을 기준으로 기록
    python tools/watch_pages.py --show <id>  # 비교에 쓰는 글자를 출력
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WATCH = ROOT / "reference" / "cases" / "hometax" / "watch.json"
UA = {"User-Agent": "Mozilla/5.0 (tax-agent page watch)"}


def get(url: str, data: dict | None = None) -> str:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=UA)
    raw = urllib.request.urlopen(req, timeout=30).read()
    for enc in ("utf-8", "euc-kr"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def text_of(fragment: str) -> str:
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", fragment)
    s = re.sub(r"(?is)<input[^>]*>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r";jsessionid=[^\s\"'?]+", "", s)
    s = re.sub(r"조회수\s*:?\s*[\d,]+", "", s)               # 조회수는 볼 때마다 바뀐다
    return re.sub(r"\s+", " ", s).strip()


def cut(page: str, start: str | None, end: str | None) -> str:
    if start:
        i = page.find(start)
        if i < 0:
            raise ValueError(f"시작 표지를 찾지 못함: {start[:40]}")
        page = page[i:]
    if end:
        j = page.find(end, len(start or ""))
        if j < 0:
            raise ValueError(f"끝 표지를 찾지 못함: {end[:40]}")
        page = page[:j]
    return page


def content(item: dict) -> str:
    page = get(item["url"])
    if item.get("kind") == "faq":
        base = urllib.parse.urljoin(item["url"], "/nts/na/ntt/selectNttCnInfo.do")
        parts = []
        for sn, title in re.findall(r'data-sn="(\d+)".*?value="([^"]*)"', page, flags=re.S):
            ans = get(base, {"nttSn": sn, "sysId": "nts"})
            try:
                ans = json.loads(ans).get("nttCn", ans) if ans.lstrip().startswith("{") else ans
            except (ValueError, AttributeError):
                pass
            parts.append(f"Q {html.unescape(title)} A {text_of(str(ans))}")
            time.sleep(0.3)
        if not parts:
            raise ValueError("FAQ 질문을 찾지 못함 (페이지 구조가 바뀌었을 수 있음)")
        return "\n".join(parts)
    frag = cut(page, item.get("start"), item.get("end"))
    frag = re.sub(r'^[^<>]*?">', "", frag) if frag.startswith("class=") else frag   # 표지가 태그 안에서 시작하면 태그 꼬리를 지운다
    return text_of(frag)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--accept", action="store_true", help="지금 내용을 기준값으로 기록")
    ap.add_argument("--show", metavar="ID", help="그 페이지의 비교용 글자를 출력")
    a = ap.parse_args()
    W = json.loads(WATCH.read_text(encoding="utf-8"))
    today = dt.date.today().isoformat()
    changed, failed = [], []
    print(f"# 국세청 안내 페이지 변경 점검 {today}\n")
    for item in W["pages"]:
        if a.show and item["id"] != a.show:
            continue
        try:
            txt = content(item)
        except Exception as e:  # noqa: BLE001
            print(f"✗ {item['id']}: 확인 실패 ({type(e).__name__}: {str(e)[:80]})")
            failed.append(item["id"])
            continue
        if a.show:
            print(txt)
            return
        h = hashlib.sha256(txt.encode("utf-8")).hexdigest()
        if a.accept or not item.get("sha256"):
            item["sha256"], item["checked"], item["chars"] = h, today, len(txt)
            print(f"✓ 기록 {item['id']} ({len(txt)}자)")
        elif h == item["sha256"]:
            item["checked"] = today
            print(f"= 같음 {item['id']}")
        else:
            changed.append(item)
            print(f"★ 바뀜 {item['id']} ({item.get('chars')}자 → {len(txt)}자) — 다시 읽을 문서: {', '.join(item.get('cited_in', []))}\n    {item['url']}")
        time.sleep(0.5)
    if not a.show:
        WATCH.write_text(json.dumps(W, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    if changed:
        print("\n→ 바뀐 페이지를 읽고 인용 문서를 고친 뒤: python tools/watch_pages.py --accept")
    if changed or (failed and not a.accept):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
