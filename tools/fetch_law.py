"""국가법령정보센터(law.go.kr)에서 법령 원문을 받아 조문 단위 마크다운으로 저장한다.

- 기본: 국가법령정보 공동활용 OpenAPI (인증키 LAW_OC, .env). 키가 없거나 API가 실패하면 웹 본문으로 받는다.
  API는 표를 텍스트로 온전히 주고 별표 본문도 준다.
- `--as-of` 날짜에 시행 중이던 버전(시행일 기준)을 골라 받는다.
  (예: 2025년 귀속 소득세 → 과세기간 종료일 2025-12-31 기준)
- 결과: reference/law/<법령명>/<시행일>_제<공포번호>호.md (+ _부칙.md, _별표.md)
        reference/law/manifest.json (버전·출처·해시 기록)

사용 예:
    python tools/fetch_law.py                         # laws.txt 전체, 오늘 기준
    python tools/fetch_law.py --as-of 2025-12-31      # 2025년 귀속 기준
    python tools/fetch_law.py 소득세법 "부가가치세법 시행령"
    python tools/fetch_law.py --source web            # 웹 본문 강제
    python tools/fetch_law.py --verify                # API와 웹의 조문 목록 대조
    python tools/fetch_law.py --admrul                # 행정규칙(국세청 훈령·고시) 현행판 — admrules.txt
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
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lawapi  # noqa: E402

BASE = "https://www.law.go.kr"
NL = chr(10)
ROOT = Path(__file__).resolve().parent.parent
LAW_DIR = ROOT / "reference" / "law"
LAWS_FILE = LAW_DIR / "laws.txt"
MANIFEST = LAW_DIR / "manifest.json"
UA = "Mozilla/5.0 (tax_agent law fetcher)"

# 따옴표 안의 '<', '>'까지 고려한 태그 패턴 (onclick 속성에 '<법률 ...>'이 들어 있음)
TAG = r"<(?:[^>\"']|\"[^\"]*\"|'[^']*')*>"


def http(url: str, post: bool = False) -> str:
    req = urllib.request.Request(url, method="POST" if post else "GET", headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8")
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("unreachable")


def resolve(name: str) -> tuple[str, str]:
    """법령명 → (lsId, 현재 lsiSeq)"""
    page = http(f"{BASE}/{urllib.parse.quote('법령')}/{urllib.parse.quote(name.replace(' ', ''))}")
    m = re.search(r"lsiSeq=(\d+)&amp;.*?efYd=(\d+)", page)
    if not m:
        raise SystemExit(f"[{name}] 법령을 찾지 못했습니다. 정확한 법령명인지 확인하세요.")
    body = http(f"{BASE}/LSW/lsInfoR.do?lsiSeq={m.group(1)}&chrClsCd=010202&efYd={m.group(2)}&ancYnChk=0", post=True)
    return hidden(body)["lsId"], m.group(1)


def history(ls_id: str, lsi_seq: str) -> list[dict]:
    """연혁 목록: 시행일 단위 버전 리스트"""
    t = http(f"{BASE}/LSW/lsHstListR.do?lsId={ls_id}&lsiSeq={lsi_seq}", post=True)
    t = t.split('id="lsHstDivENG"')[0]  # 영문 연혁 제외
    rows = re.findall(r"lsViewLsHst2\('(\d+)', '(\d{8})', '(\d+)', '(\d{8})'", t)
    return [dict(lsiSeq=a, ancYd=b, ancNo=c, efYd=d) for a, b, c, d in rows]


def pick(versions: list[dict], as_of: str) -> dict:
    cands = [v for v in versions if v["efYd"] <= as_of]
    if not cands:
        raise SystemExit(f"{as_of} 이전에 시행된 버전이 없습니다.")
    return max(cands, key=lambda v: (v["efYd"], v["ancYd"], int(v["ancNo"])))


def hidden(body: str) -> dict:
    return dict(re.findall(r'<input type="hidden" id="(\w+)" name="\w+" value="([^"]*)"', body))


def text_of(fragment: str, keep_img_alt: bool) -> str:
    if keep_img_alt:  # 세율표·산식 등은 이미지 alt 텍스트에 들어 있음
        def alt(m: re.Match) -> str:
            a = m.group(0)
            if "flDownload" not in a:
                return ""
            am = re.search(r'alt="([^"]*)"', a, re.S)
            if not am or re.fullmatch(r"\s*img\d*\s*", am.group(1)):  # 텍스트 없는 표·산식 그림
                return "\n" + img_marker(a) + "\n"
            return "\n" + latex(am.group(1)) + "\n"
        fragment = re.sub(r"<img\b" + TAG[1:], alt, fragment)
    fragment = re.sub(r"<br\s*/?>", "\n", fragment)
    fragment = re.sub(TAG, "", fragment)
    s = html.unescape(fragment).replace("\xa0", " ")
    s = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n"))
    return re.sub(r"\n{2,}", "\n", s).strip()


IMG_MARK = "[표·산식 이미지"


def img_marker(tag: str) -> str:
    """법령 원문이 표·산식을 텍스트 없이 그림으로만 준 자리. 지우면 조문이 개정된 것처럼 보이므로 표시를 남긴다
    (tools/audit_rules.py 는 이 표시가 있는 판을 다른 판과 대조하지 않는다)."""
    m = re.search(r"flSeq=(\d+)", tag)
    return f"{IMG_MARK} flSeq={m.group(1) if m else '?'}: 법령 원문에 텍스트 없음]"


def latex(s: str) -> str:
    s = re.sub(r"@@/?LATEX@@", "", s)
    s = s.replace(r"\left(", "(").replace(r"\right)", ")").replace(r"\times", "×")
    return s


def to_markdown(body: str) -> tuple[str, str]:
    """본문 HTML → (조문 마크다운, 부칙 마크다운)"""
    main, _, addenda = body.partition('id="arDivArea"')
    out: list[str] = []
    for cls, inner in re.findall(r'<p class="(\w+)"[^>]*>(.*?)</p>', main, re.S):
        if cls == "gtit":
            out.append(f"## {text_of(inner, False)}")
        elif cls == "pty1_p4":
            lab = re.search(r"<label[^>]*>(.*?)</label>", inner, re.S)
            head = text_of(lab.group(1), False) if lab else ""
            rest = re.sub(r"<span class=\"bl\">.*?</span>", "", inner, count=1, flags=re.S) if lab else inner
            out.append(f"### {head}" if head else "")
            t = text_of(rest, True)
            if t:
                out.append(t)
        elif cls.startswith("pty1"):
            t = text_of(inner, True)
            if t:
                out.append(t)
    ar: list[str] = []
    for cls, inner in re.findall(r'<p class="(\w+)"[^>]*>(.*?)</p>', addenda, re.S):
        if cls == "pty3":
            sf = re.search(r'<span class="sfon">(.*?)</span>', inner, re.S)
            ar.append(f"## 부칙 {text_of(sf.group(1), False) if sf else ''}".strip())
        elif cls.startswith("pty3"):
            lab = re.match(r'\s*<span class="bl">(.*?)</span>', inner, re.S)
            if lab:
                inner = inner[lab.end():]
                ar.append(f"**{text_of(lab.group(1), False)}** {text_of(inner, True)}".strip())
            else:
                t = text_of(inner, True)
                if t:
                    ar.append(t)
    return "\n\n".join(x for x in out if x) + "\n", "\n\n".join(ar) + "\n"


def ymd(s: str) -> str:
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"




@dataclass
class Doc:
    law_name: str
    v: dict                 # lsiSeq, ancYd, ancNo, efYd (YYYYMMDD)
    ls_id: str
    main_md: str
    ar_md: str
    byl_md: str             # 별표 (API만)
    via: str                # api | web
    n_articles: int


# ── 웹 본문 ─────────────────────────────────────────────────
def web_get(name: str, as_of: str) -> Doc:
    ls_id, cur = resolve(name)
    v = pick(history(ls_id, cur), as_of)
    url = f"{BASE}/LSW/lsInfoR.do?lsiSeq={v['lsiSeq']}&chrClsCd=010202&efYd={v['efYd']}&ancYnChk=0"
    body = http(url, post=True)
    law_name = html.unescape(hidden(body).get("lsNm", name))
    main_md, ar_md = to_markdown(body)
    n_src = body.split('id="arDivArea"')[0].count('name="joNoList"')
    n_md = len(re.findall(r"^### ", main_md, re.M))
    if n_src == 0 or n_src != n_md:
        raise SystemExit(f"[{law_name}] 조문 수 불일치(원본 {n_src} / 파싱 {n_md}). 페이지 구조가 바뀌었는지 확인하세요.")
    return Doc(law_name, v, ls_id, main_md, ar_md, "", "web", n_md)


# ── OpenAPI ────────────────────────────────────────────────
def api_pick(name: str, as_of: str) -> dict:
    """as_of 이전 시행 버전 중 가장 최근 것 (시행일 내림차순 검색)"""
    best: list[dict] = []
    for page in range(1, 30):
        xml = lawapi.call("lawSearch", target="eflaw", query=name, display=100, page=page,
                          efYd=f"19000101~{as_of}", sort="efdes")
        rows = lawapi.items(xml, "law")
        for r in rows:
            if lawapi.field(r, "법령명한글") != name:
                continue
            v = dict(lsiSeq=lawapi.field(r, "법령일련번호"), ancYd=lawapi.field(r, "공포일자"),
                     ancNo=lawapi.field(r, "공포번호"), efYd=lawapi.field(r, "시행일자"), lsId=lawapi.field(r, "법령ID"))
            if best and v["efYd"] < best[0]["efYd"]:
                return max(best, key=lambda x: (x["ancYd"], int(x["ancNo"])))
            best.append(v)
        if len(rows) < 100:
            break
    if not best:
        raise RuntimeError(f"[{name}] API 검색 결과에 {as_of} 이전 시행 버전이 없습니다.")
    return max(best, key=lambda x: (x["ancYd"], int(x["ancNo"])))


def _api_text(s: str) -> str:
    """조문 텍스트: 상자 표는 코드 블록으로, <img>(텍스트 없는 표·산식 그림)는 표시로 바꾼다"""
    s = re.sub(r"</img>", "", s)
    s = re.sub(r"<img\b[^>]*>", lambda m: "\n" + img_marker(m.group(0)) + "\n", s)
    out: list[str] = []
    box: list[str] = []
    for ln in s.split("\n"):
        if re.match(r"\s*[┌│├└┼┬┴┐┘┤─]", ln):
            box.append(ln.rstrip())
            continue
        if box:
            out += ["```text", *box, "```"]
            box = []
        if ln.strip():
            out.append(ln.strip())
    if box:
        out += ["```text", *box, "```"]
    # 그림 바로 뒤에 같은 표의 텍스트가 오면 그림 표시는 필요 없다
    out = [ln for i, ln in enumerate(out) if not (ln.startswith(IMG_MARK) and out[i + 1:i + 2] == ["```text"])]
    return "\n".join(out)


def _cdata(s: str) -> str:
    return re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", s, flags=re.S)


def _api_article(u: str) -> tuple[str, list[str]]:
    no, br = lawapi.field(u, "조문번호"), lawapi.field(u, "조문가지번호")
    head = f"제{no}조" + (f"의{br}" if br and br != "0" else "")
    title = lawapi.field(u, "조문제목")
    blocks = []
    for tag, val in re.findall(r"<(조문내용|항내용|호내용|목내용|조문참고자료)>(.*?)</\1>", u, re.S):
        t = _api_text(_cdata(val))
        if tag == "조문내용":  # "제1조(목적) 본문..." → 본문만
            t = re.sub(r"^" + re.escape(head) + r"(\([^)]*\))?\s*", "", t).strip()
        if t:
            blocks.append(html.unescape(t))
    return f"### {head}" + (f"({title})" if title else ""), blocks


def api_get(name: str, as_of: str) -> Doc:
    v = api_pick(name, as_of)
    xml = lawapi.call("lawService", target="eflaw", MST=v["lsiSeq"], efYd=v["efYd"])
    law_name = lawapi.field(lawapi.field(xml, "기본정보"), "법령명_한글") or name
    units = lawapi.items(xml, "조문단위")
    out: list[str] = []
    n = 0
    for u in units:
        if lawapi.field(u, "조문여부") == "전문":
            out.append("## " + re.sub(r"\s+", " ", lawapi.field(u, "조문내용")).strip())
        else:
            head, blocks = _api_article(u)
            out += [head, *blocks]
            n += 1
    n_src = sum(1 for u in units if lawapi.field(u, "조문여부") == "조문")
    if n == 0 or n != n_src:
        raise RuntimeError(f"[{law_name}] API 조문 수 불일치 (원본 {n_src} / 변환 {n})")
    ar: list[str] = []
    for u in lawapi.items(xml, "부칙단위"):
        lines = [html.unescape(x).strip() for x in re.findall(r"<!\[CDATA\[(.*?)\]\]>", u, re.S)]
        lines = [x for x in lines if x]
        if lines:
            ar.append("## " + lines[0])
            ar += lines[1:]
    byl: list[str] = []
    for u in lawapi.items(xml, "별표단위"):
        no, br = int(lawapi.field(u, "별표번호") or 0), int(lawapi.field(u, "별표가지번호") or 0)
        kind = lawapi.field(u, "별표구분") or "별표"
        byl.append(f"## [{kind} {no}{f'의{br}' if br else ''}] {lawapi.field(u, '별표제목')}")
        body = _api_text(lawapi.field(u, "별표내용"))
        byl.append(body if body else "(본문 텍스트 없음 — 원문 파일 확인)")
        link = lawapi.field(u, "별표서식PDF파일링크")
        if link:
            byl.append(f"원문 PDF: {BASE}{link}")
    return Doc(law_name, v, v["lsId"], "\n\n".join(out) + "\n", "\n\n".join(ar) + "\n",
               "\n\n".join(byl) + "\n" if byl else "", "api", n)


# ── 저장 · 대조 ────────────────────────────────────────────
def save(doc: Doc, as_of: str, manifest: dict) -> None:
    v = doc.v
    web = f"{BASE}/LSW/lsInfoP.do?lsiSeq={v['lsiSeq']}&efYd={v['efYd']}"
    via = "국가법령정보 공동활용 OpenAPI(eflaw)" if doc.via == "api" else "국가법령정보센터 웹 본문"
    header = (
        f"# {doc.law_name}\n\n"
        f"> - 시행일: {ymd(v['efYd'])} · 공포: {ymd(v['ancYd'])} (제{v['ancNo']}호)\n"
        f"> - 기준일(as-of): {ymd(as_of)} 에 시행 중인 버전\n"
        f"> - 출처: {via} · {web}\n"
        f"> - 수집일: {dt.date.today().isoformat()} · 자동 수집본(tools/fetch_law.py) — 직접 수정 금지\n"
    )
    d = LAW_DIR / doc.law_name.replace(" ", "")
    d.mkdir(parents=True, exist_ok=True)
    stem = f"{ymd(v['efYd'])}_제{v['ancNo']}호"

    def w(p: Path, t: str) -> None:
        p.write_text(lawapi.scrub(t), encoding="utf-8", newline="\n")

    w(d / f"{stem}.md", header + "\n" + doc.main_md)
    w(d / f"{stem}_부칙.md", header.replace(f"# {doc.law_name}", f"# {doc.law_name} 부칙", 1) + "\n" + doc.ar_md)
    if doc.byl_md:
        w(d / f"{stem}_별표.md", header.replace(f"# {doc.law_name}", f"# {doc.law_name} 별표", 1) + "\n" + doc.byl_md)
    manifest.setdefault(doc.law_name, {})[stem] = {
        "lsId": doc.ls_id, "lsiSeq": v["lsiSeq"], "efYd": ymd(v["efYd"]), "ancYd": ymd(v["ancYd"]),
        "ancNo": v["ancNo"], "source": web, "via": doc.via, "fetched": dt.date.today().isoformat(),
        "articles": doc.n_articles, "sha256": hashlib.sha256(doc.main_md.encode()).hexdigest()[:16],
    }
    extra = f", 별표 {doc.byl_md.count('## [')}개" if doc.byl_md else ""
    print(f"✓ {doc.law_name}  시행 {ymd(v['efYd'])} (제{v['ancNo']}호)  [{doc.via}] 조문 {doc.n_articles}개{extra}"
          f"  → {d.relative_to(ROOT) / stem}.md")


def compare(a: Doc, b: Doc) -> list[str]:
    """두 경로의 버전과 조문 번호·제목 목록 대조"""
    errs = []
    if (a.v["lsiSeq"], a.v["efYd"]) != (b.v["lsiSeq"], b.v["efYd"]):
        errs.append(f"버전 다름: {a.via} {a.v['lsiSeq']}/{a.v['efYd']} vs {b.via} {b.v['lsiSeq']}/{b.v['efYd']}")

    def heads(md: str) -> list[str]:
        # 가운뎃점 표기 차이(API '·' U+00B7 / 웹 'ㆍ' U+318D)는 같은 것으로 본다
        return [re.sub(r"[·ㆍ・]", "·", re.sub(r"\s+", "", h)) for h in re.findall(r"^### (.+)$", md, re.M)]

    ha, hb = heads(a.main_md), heads(b.main_md)
    if ha != hb:
        sa, sb = set(ha), set(hb)
        errs.append(f"조문 목록 다름({len(ha)} vs {len(hb)}): {a.via}만 {sorted(sa - sb)[:5]} / {b.via}만 {sorted(sb - sa)[:5]}")
    return errs


# ── 행정규칙 (국세청 훈령·고시, OpenAPI) ──────────────────────────
ADMRUL_FILE = LAW_DIR / "admrules.txt"


def admrul_entry(line: str) -> tuple[str, str]:
    """admrules.txt 한 줄 '이름 | 키워드' → (이름, 키워드). 키워드는 같은 이름의 현행 행정규칙이 여럿일 때
    제1조에 그 말이 든 것만 고르는 데 쓴다 (예: 업무용승용차 운행기록 고시는 소득세법용·법인세법용이 따로 있다)."""
    name, _, key = line.partition("|")
    return name.strip(), key.strip()


def admrul_current(line: str) -> list[str]:
    """이름(과 키워드)에 맞는 현행 행정규칙의 검색 결과 행. 키워드가 있으면 본문 제1조로 거른다."""
    name, key = admrul_entry(line)
    rows = [r for r in lawapi.items(lawapi.call("lawSearch", target="admrul", query=name, display=20), "admrul")
            if lawapi.field(r, "행정규칙명") == name and lawapi.field(r, "현행연혁구분") == "현행"]
    if key:
        def first_article(r: str) -> str:
            x = lawapi.call("lawService", target="admrul", ID=lawapi.field(r, "행정규칙일련번호"))
            return next(iter(lawapi.items(x, "조문내용")), "")
        rows = [r for r in rows if key in first_article(r)]
    if len(rows) > 1:
        raise RuntimeError(f"[{name}] 같은 이름의 현행 행정규칙이 {len(rows)}개입니다 — admrules.txt 에 '이름 | 키워드'로 구분하세요.")
    return rows


def admrul_get(line: str, as_of: str) -> Doc | None:
    """현행 행정규칙만 받는다. API 연혁 목록에 빠진 판이 있어(예: 원천징수사무처리규정 훈령 제2544호)
    과거 기준일로 판을 고르면 엉뚱한 판을 '당시 규정'으로 저장할 수 있기 때문이다. line = admrules.txt 한 줄."""
    name, _ = admrul_entry(line)
    rows = admrul_current(line)
    if not rows:
        raise RuntimeError(f"[{name}] 현행 행정규칙을 찾지 못했습니다.")
    r = rows[0]
    ef = lawapi.field(r, "시행일자")
    if as_of < ef:
        print(f"⚠ {name}: 기준일 {ymd(as_of)}이 현행판 시행일 {ymd(ef)}보다 이릅니다. "
              "행정규칙은 연혁이 불완전해 현행판만 받으므로 건너뜁니다.")
        return None
    rid = lawapi.field(r, "행정규칙일련번호")
    xml = lawapi.call("lawService", target="admrul", ID=rid)
    info = lawapi.field(xml, "행정규칙기본정보")
    kind, no, ad = lawapi.field(info, "행정규칙종류"), lawapi.field(info, "발령번호"), lawapi.field(info, "발령일자")

    out, n_src, n = [], 0, 0
    for b in lawapi.items(xml, "조문내용"):
        t = html.unescape(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", b, flags=re.S)).strip()
        if not t:
            continue
        head, _, rest = t.partition("\n")
        if re.match(r"제\d+(장|절|관)\s", head):
            out.append("## " + re.sub(r"\s+", " ", head))
            continue
        m = re.match(r"(제\d+조(?:의\d+)?)\s*(\([^)]*\))?\s*(.*)", head)
        if not m:
            if n_src == 0:   # 조문 없이 번호 목록으로 된 고시(예: 인구감소지역 지정 고시)는 본문을 그대로 둔다
                plain = "\n".join(x.strip() for x in t.split("\n") if x.strip())
                out.append(("### 본문\n\n" if not any(o.startswith("### 본문") for o in out) else "") + _api_text(plain))
                continue
            raise RuntimeError(f"[{name}] 조문 형식을 알 수 없습니다: {head[:40]}")
        n_src += 1
        out.append(f"### {m.group(1)}{m.group(2) or ''}")
        body = "\n".join(x.strip() for x in ([m.group(3)] + rest.split("\n")) if x.strip())
        if body:
            out.append(_api_text(body))
        n += 1
    plain_only = n == 0 and bool(out) and out[0].startswith("### 본문")   # 조문 없는 고시: 조문 수 0으로 기록
    if (n == 0 and not plain_only) or n != n_src:
        raise RuntimeError(f"[{name}] 조문 변환 개수 이상 (원본 {n_src} / 변환 {n})")
    ar = []
    for u in lawapi.items(xml, "부칙"):
        lines = [html.unescape(x).strip() for x in re.findall(r"<!\[CDATA\[(.*?)\]\]>", u, re.S)]
        lines = [x for ln in lines for x in ln.split("\n") if x.strip()]
        if lines:
            ar += ["## " + lines[0]] + lines[1:]
    byl = []
    for u in lawapi.items(xml, "별표단위"):
        no_, br = int(lawapi.field(u, "별표번호") or 0), int(lawapi.field(u, "별표가지번호") or 0)
        byl.append(f"## [{lawapi.field(u, '별표구분') or '별표'} {no_}{f'의{br}' if br else ''}] {lawapi.field(u, '별표제목')}")
        body = _api_text(lawapi.field(u, "별표내용"))
        byl.append(body if body else "(본문 텍스트 없음 — 원문 파일 확인)")
    v = dict(lsiSeq=rid, ancYd=ad, ancNo=no, efYd=ef, kind=kind)
    return Doc(name, v, lawapi.field(info, "행정규칙ID"), "\n\n".join(out) + "\n", "\n\n".join(ar) + "\n",
               "\n\n".join(byl) + "\n" if byl else "", "api-admrul", n)


def save_admrul(doc: Doc, as_of: str, manifest: dict) -> None:
    v = doc.v
    web = f"{BASE}/LSW/admRulLsInfoP.do?admRulSeq={v['lsiSeq']}"
    header = (
        f"# {doc.law_name}\n\n"
        f"> - {v['kind']} 제{v['ancNo']}호 · 발령: {ymd(v['ancYd'])} · 시행: {ymd(v['efYd'])} (현행판)\n"
        f"> - 출처: 국가법령정보 공동활용 OpenAPI(admrul) · {web}\n"
        "> - 행정규칙은 연혁이 불완전해 현행판만 받습니다. 과거 기간에 적용된 판은 부칙과 연혁을 따로 확인하세요.\n"
        f"> - 수집일: {dt.date.today().isoformat()} · 자동 수집본(tools/fetch_law.py) — 직접 수정 금지\n"
    )
    d = LAW_DIR / doc.law_name.replace(" ", "")
    d.mkdir(parents=True, exist_ok=True)
    stem = f"{ymd(v['efYd'])}_{v['kind']}제{v['ancNo']}호"

    def w(p: Path, t: str) -> None:
        p.write_text(lawapi.scrub(t), encoding="utf-8", newline="\n")

    w(d / f"{stem}.md", header + "\n" + doc.main_md)
    w(d / f"{stem}_부칙.md", header.replace(f"# {doc.law_name}", f"# {doc.law_name} 부칙", 1) + "\n" + doc.ar_md)
    if doc.byl_md:
        w(d / f"{stem}_별표.md", header.replace(f"# {doc.law_name}", f"# {doc.law_name} 별표·서식", 1) + "\n" + doc.byl_md)
    manifest.setdefault(doc.law_name, {})[stem] = {
        "admRulSeq": v["lsiSeq"], "admRulId": doc.ls_id, "kind": v["kind"], "efYd": ymd(v["efYd"]),
        "ancYd": ymd(v["ancYd"]), "ancNo": v["ancNo"], "source": web, "via": doc.via,
        "fetched": dt.date.today().isoformat(), "articles": doc.n_articles,
        "sha256": hashlib.sha256(doc.main_md.encode()).hexdigest()[:16],
    }
    extra = f", 별표·서식 {doc.byl_md.count('## [')}개" if doc.byl_md else ""
    print(f"✓ {doc.law_name}  {v['kind']} 제{v['ancNo']}호 시행 {ymd(v['efYd'])} [admrul] 조문 {doc.n_articles}개{extra}"
          f"  → {d.relative_to(ROOT) / stem}.md")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("laws", nargs="*", help="법령명 (생략 시 reference/law/laws.txt)")
    ap.add_argument("--as-of", default=dt.date.today().isoformat(), help="기준일 YYYY-MM-DD (기본: 오늘)")
    ap.add_argument("--source", choices=("auto", "api", "web"), default="auto",
                    help="auto: 인증키가 있으면 API, 실패 시 웹 (기본)")
    ap.add_argument("--verify", action="store_true", help="API와 웹 양쪽으로 받아 버전·조문 목록 대조")
    ap.add_argument("--admrul", nargs="*", default=None, metavar="이름",
                    help="행정규칙(훈령·고시) 현행판 받기. 이름 생략 시 reference/law/admrules.txt (API 키 필요)")
    a = ap.parse_args()
    as_of = a.as_of.replace("-", "")
    def listfile(p: Path) -> list[str]:
        return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]

    if a.admrul is not None:  # 행정규칙만
        if not lawapi.oc():
            raise SystemExit("행정규칙 수집에는 LAW_OC 인증키가 필요합니다.")
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
        for n in a.admrul or listfile(ADMRUL_FILE):
            doc = admrul_get(n, as_of)
            if doc:
                save_admrul(doc, as_of, manifest)
            time.sleep(1)
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + NL,
                            encoding="utf-8", newline=NL)
        return
    names = a.laws or listfile(LAWS_FILE)
    if a.source == "api" and not lawapi.oc():
        raise SystemExit("LAW_OC 인증키가 없습니다. .env 에 LAW_OC=... 를 넣으세요.")
    use_api = a.source == "api" or (a.source == "auto" and bool(lawapi.oc()))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    failed = []
    for n in names:
        doc = None
        if use_api:
            try:
                doc = api_get(n, as_of)
            except Exception as e:  # noqa: BLE001
                if a.source == "api":
                    raise
                print(f"… {n}: API 실패 → 웹으로 받습니다 ({lawapi.scrub(str(e))})")
        if doc is None:
            doc = web_get(n, as_of)
        if a.verify:
            other = web_get(n, as_of) if doc.via == "api" else api_get(n, as_of)
            errs = compare(doc, other)
            print(f"{'✗' if errs else '='} {n}: API↔웹 대조 {'불일치' if errs else '일치'}"
                  + "".join(f"\n    {e}" for e in errs))
            if errs:
                failed.append(n)
        save(doc, as_of, manifest)
        time.sleep(1)  # 서버 부담 완화
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")
    if failed:
        print(f"✗ 대조 불일치: {', '.join(failed)}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
