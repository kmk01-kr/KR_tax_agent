"""국세법령정보시스템(taxlaw.nts.go.kr) — 국세청 세법해석례(예규)·심사/심판례·판례·기본통칙.

law.go.kr API에 없는 국세청 자료를 여기서 받는다. 공개 API가 없어 누리집이 쓰는 내부 요청(action.do)을 사용한다.
인증은 필요 없다. 서버 부담을 줄이려고 요청 사이에 쉬고, 필요한 문서만 받는다.

검색:
    python tools/taxlaw.py search "업무용승용차"                  # 세법해석례(예규)
    python tools/taxlaw.py search "가사관련비" --type 판례 -n 5    # 판례·심사·심판례
    python tools/taxlaw.py search "간편장부" --tax 종합소득세       # 세목으로 거르기
상세:
    python tools/taxlaw.py show 010000000000445154               # 요지·회신·관련법령
    python tools/taxlaw.py show 010000000000445154 --full --save # 질의내용·사실관계 포함, reference/cases/nts/ 에 저장
기본통칙 (세법별 전체):
    python tools/taxlaw.py basic-rules                           # 소득세법·부가가치세법·국세기본법·조특법 최신판
세법집행기준 (세목별 PDF → 항목별 텍스트, pdftotext 필요):
    python tools/taxlaw.py exec-standards                        # 종합소득세·부가가치세 최신판
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://taxlaw.nts.go.kr"
CASES_DIR = ROOT / "reference" / "cases" / "nts"
RULES_DIR = ROOT / "reference" / "nts" / "기본통칙"

# 국세법령문서구분코드 (누리집 공통코드 19378)
DOC_KIND = {
    "01": "사전답변", "02": "질의회신", "03": "과세기준자문", "04": "고시서면질의", "05": "과세적부", "06": "이의신청",
    "07": "심사청구", "08": "심판청구", "09": "판례", "10": "헌재", "11": "감사", "12": "부실", "13": "쟁점",
    "14": "납세자보호위원회", "20": "주요대법원판결", "21": "주요세법해석사례", "31": "해석정비", "32": "해석유보",
}
COLLECTION = {"해석": "question", "판례": "precedent"}
BASIC_RULE_LAWS = ["소득세법", "부가가치세법", "국세기본법", "조세특례제한법"]


RETRIES = 6  # 누리집이 간헐적으로 502를 낸다 (3·6·9·12·15초 간격으로 재시도)


class Client:
    def __init__(self) -> None:
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.op.addheaders = [("User-Agent", "Mozilla/5.0 (tax_agent)")]
        self.last = 0.0
        self.get(f"{BASE}/index.do")  # 세션 쿠키

    def _retry(self, fn):
        for attempt in range(RETRIES):
            try:
                return fn()
            except (OSError, json.JSONDecodeError):
                if attempt == RETRIES - 1:
                    raise
                time.sleep(3 * (attempt + 1))
        raise RuntimeError("unreachable")

    def get(self, url: str, timeout: int = 60) -> bytes:
        def once() -> bytes:
            with self.op.open(url, timeout=timeout) as r:
                return r.read()
        return self._retry(once)

    def act(self, action_id: str, param: dict) -> dict:
        wait = 0.7 - (time.time() - self.last)
        if wait > 0:
            time.sleep(wait)
        body = urllib.parse.urlencode({"actionId": action_id,
                                       "paramData": json.dumps(param, ensure_ascii=False)}).encode()
        req = urllib.request.Request(f"{BASE}/action.do", data=body, headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest"})

        def once() -> dict:
            with self.op.open(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        d = self._retry(once)
        self.last = time.time()
        if d.get("status") != "SUCCESS":
            raise RuntimeError(f"{action_id}: {d.get('message')}")
        return d["data"][action_id]


def strip_hl(s: str | None) -> str:
    return re.sub(r"<!H[SE]>", "", s or "").strip()


def html_text(s: str | None) -> str:
    s = re.sub(r"<(br|/p|/div|/tr|/li|/h\d)\b[^>]*>", "\n", s or "", flags=re.I)
    # 실제 HTML 태그(영문)만 지운다 — '<삭제 2019.12.23.>', '<개정 …>' 같은 법령 표기는 남긴다
    s = re.sub(r"</?[a-zA-Z][a-zA-Z0-9]*(\s[^<>]*)?/?>", "", s)
    s = html.unescape(s).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def ymd(s: str | None) -> str:
    s = re.sub(r"\D", "", s or "")
    return f"{s[:4]}.{s[4:6]}.{s[6:8]}." if len(s) >= 8 else ""


def detail_url(doc_id: str, kind_cd: str) -> str:
    page = "/qt/USEQTA002P.do" if kind_cd in ("01", "02", "03", "04", "21", "31", "32") else "/pd/USEPDA002P.do"
    return f"{BASE}{page}?ntstDcmId={doc_id}"


# ── 검색 ───────────────────────────────────────────────────
def search(c: Client, q: str, kind: str, n: int, tax: str, sort: str) -> None:
    got: list[dict] = []
    total = 0
    page = 1  # startCount는 1부터 시작하는 페이지 번호 (0이면 정렬이 무시됨)
    while len(got) < n and page <= 30:
        p = {"schVcb": q, "startCount": page, "collection": COLLECTION[kind], "wnKey": str(uuid.uuid4()),
             "searchType": "", "sortField": "DCM_RGT_DTM/DESC" if sort == "최신" else "",
             "ntstTlawClCdList": [], "icldVcbCtl": [], "exclVcbCtl": [], "rltnStttCtl": [],
             "schDtBase": "DCM_RGT_DTM", "viewCount": "10", "prtsSprcChiefJdgmYn": "", "prtsAttrYrCtl": [],
             "prtsPrgrStatCtl": [], "mainIdCtl": [], "useSynonymYn": "N"}
        cols = c.act("ASEISA001MR01", p)["searchResultVO"]["collectionList"]
        col = next(x for x in cols if x.get("nameEn") == COLLECTION[kind])
        total = int(col.get("totalCount") or 0)
        rows = col.get("resultList") or []
        got += [r for r in rows if not tax or tax in (r.get("NTST_TLAW_CL_NM") or "")]
        if len(rows) < 10:
            break
        page += 1
    got = got[:n]
    note = f", 세목 '{tax}'만" if tax else ""
    print(f"## 국세법령정보시스템 {kind} — 전체 {total}건{note}, {len(got)}건 표시 ({'최신순' if sort == '최신' else '정확도순'})\n")
    if not got:
        print("(결과 없음)")
        return
    print("| DOC_ID | 구분 | 문서번호 | 세목 | 생산일자 | 제목 |\n|---|---|---|---|---|---|")
    for r in got:
        kd = DOC_KIND.get(r.get("NTST_DCM_CL_CD", ""), r.get("NTST_DCM_CL_NM", ""))
        no = r.get("NTST_DCM_DSCM_CNTN") or ""
        if r.get("NTST_DCM_RPLY_CNTN"):
            no += f" [{r['NTST_DCM_RPLY_CNTN']}]"
        flag = " ⚠️해석정비" if r.get("NTST_ITRP_MNTC_CL_CD") or r.get("NTST_DCM_CL_CD") == "31" else ""
        print(f"| {r.get('DOC_ID')} | {kd}{flag} | {no} | {r.get('NTST_TLAW_CL_NM', '')} | "
              f"{ymd(r.get('DCM_RGT_DTM'))} | {strip_hl(r.get('TTL')).replace('|', '/')} |")
    print("\n상세: python tools/taxlaw.py show <DOC_ID>")


# ── 상세 ───────────────────────────────────────────────────
def show(c: Client, doc_id: str, full: bool, save: bool) -> None:
    d = c.act("ASIQTB002PR01", {"dcmDVO": {"ntstDcmId": doc_id}})
    v = d.get("dcmDVO")
    if not v:
        raise SystemExit(f"문서 {doc_id} 가 없습니다.")
    kind_cd = v.get("ntstDcmClCd") or ""
    kind = DOC_KIND.get(kind_cd, kind_cd)
    laws = [x.get("ntstTextNm") for x in d.get("dcmRltnStttList") or [] if x.get("ntstTextNm")]
    body = "\n\n".join(html_text(x.get("dcmFleByte")) for x in d.get("dcmHwpEditorDVOList") or [] if x.get("dcmFleByte"))
    no = v.get("ntstDcmDscmCntn") or ""
    if v.get("ntstDcmRplyCntn"):
        no += f" [{v['ntstDcmRplyCntn']}]"
    out = [f"# {v.get('ntstDcmTtl', '').strip()}", "",
           f"> - 국세법령정보시스템 {kind} · {no}",
           f"> - 생산일자: {ymd(v.get('ntstDcmRgtDt'))}",
           f"> - 관련 법령: {', '.join(laws) if laws else '(표시 없음)'}",
           f"> - 원문: {detail_url(doc_id, kind_cd)}",
           f"> - 조회일: {dt.date.today().isoformat()} · 자동 수집본(tools/taxlaw.py)"]
    if kind_cd in ("31", "32") or v.get("ntstItrpMntcClCd"):
        out.append("> - ⚠️ **해석정비/유보 대상 문서**입니다. 현재 유효한 해석인지 반드시 확인하세요.")
    out.append("")
    if v.get("ntstDcmGistCntn"):
        out += ["## 요지", "", html_text(v["ntstDcmGistCntn"]), ""]
    if v.get("ntstDcmCntn"):
        out += ["## 회신" if kind_cd in ("01", "02", "03", "04") else "## 결정·판결 내용", "", html_text(v["ntstDcmCntn"]), ""]
    if body and (full or save):
        out += ["## 상세내용", "", body, ""]
    elif body:
        out.append("_(질의내용·사실관계·이유 전문은 --full 로 보기)_")
    md = "\n".join(out).rstrip() + "\n"
    print(md)
    if save:
        CASES_DIR.mkdir(parents=True, exist_ok=True)
        p = CASES_DIR / f"{doc_id}.md"
        p.write_text(md, encoding="utf-8", newline="\n")
        print(f"→ 저장: {p.relative_to(ROOT)}")


# ── 기본통칙 ────────────────────────────────────────────────
def basic_rules(c: Client, laws: list[str], year: str | None) -> None:
    books = {e["ntstNm"]: e["ntstBscId"] for e in c.act("ASISTD001MR01", {})["bscExrDVOList"]}
    RULES_DIR.mkdir(parents=True, exist_ok=True)
    manifest_p = RULES_DIR / "manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {}
    for law in laws:
        if law not in books:
            raise SystemExit(f"'{law}' 기본통칙이 없습니다. 가능: {', '.join(books)}")
        bsc = books[law]
        years = [e["rgtYr"] for e in c.act("ASISTD001MR03", {"ntstBscId": bsc})["bscExrDVOList"]]
        yr = year or years[0]
        items = c.act("ASISTD001MR02", {"ntstBscId": bsc, "rgtYr": yr})["bscExrDVOList"]
        items = sorted(items, key=lambda e: e.get("srtOrdr") or 0)
        out = [f"# {law} 기본통칙 ({yr}년판)", "",
               f"> - 출처: 국세법령정보시스템 기본통칙 · {BASE}/st/USESTD002P.do?ntstBscId={bsc}&rgtYr={yr}",
               f"> - 수록 연도: {', '.join(years)} (이 파일은 {yr}년판)",
               "> - 기본통칙은 국세청의 세법 해석·집행 기준입니다. 법령이 우선하며, 개정 법령과 어긋나는 항목은 법령을 따릅니다.",
               f"> - 수집일: {dt.date.today().isoformat()} · 자동 수집본(tools/taxlaw.py) — 직접 수정 금지", ""]
        n = 0
        for e in items:
            name = re.sub(r"\s*【\s*(.*?)\s*】", r" (\1)", re.sub(r"\s+", " ", e.get("ntstTextNm") or "")).strip()
            text = html_text(e.get("ntstTextCntn"))
            if not name:
                continue
            level = "###" if text else "##"  # 본문이 없는 항목은 장·절 제목
            out += [f"{level} {name}", ""] + ([text, ""] if text else [])
            n += bool(text)
        md = "\n".join(out).rstrip() + "\n"
        heads = len(re.findall(r"^### ", md, re.M))
        if heads != n:
            raise SystemExit(f"[{law}] 기본통칙 변환 개수 불일치 (본문 항목 {n} / 제목 {heads})")
        p = RULES_DIR / f"{law.replace(' ', '')}_{yr}.md"
        p.write_text(md, encoding="utf-8", newline="\n")
        manifest[f"{law}_{yr}"] = {"ntstBscId": bsc, "rgtYr": yr, "items": len(items), "withText": n,
                                  "fetched": dt.date.today().isoformat(), "years": years}
        print(f"✓ {law} 기본통칙 {yr}년판: 항목 {len(items)}개 (본문 {n}개) → {p.relative_to(ROOT)}")
    manifest_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8", newline="\n")


# ── 세법집행기준 (PDF) ───────────────────────────────────────
EXEC_DIR = ROOT / "reference" / "nts" / "집행기준"
EXEC_DEFAULT = ["종합소득세", "부가가치세"]
EXEC_NUM = r"\d+(?:의\d+)?-\d+(?:의\d+)?-\d+"  # 예: 33-0-1, 133의2-193의2-1


def exec_books(c: Client) -> dict[str, dict]:
    """집행기준 책 목록은 누리집 스크립트(common_st.js)에 고정값으로 들어 있다."""
    js = c.get(f"{BASE}/js/common/common_st.js").decode("utf-8", "replace")
    rows = re.findall(r"ntstBscId\s*:\s*[\"'](\d+)[\"']\s*,\s*ntstPlcnBkId\s*:\s*[\"'](\d+)[\"']\s*,\s*ntstNm\s*:\s*[\"']([^\"']+)[\"']", js)
    if not rows:
        raise SystemExit("common_st.js 에서 집행기준 목록을 찾지 못했습니다. 누리집 구조가 바뀌었는지 확인하세요.")
    return {nm.replace(" 집행기준", ""): {"bsc": b, "bk": k} for b, k, nm in rows}


def pdf_layout_text(pdf: Path) -> str:
    import shutil
    import subprocess
    exe = shutil.which("pdftotext")
    if not exe:
        raise SystemExit("pdftotext(poppler)가 필요합니다. Git for Windows(mingw64)·poppler 설치 후 다시 실행하세요.")
    r = subprocess.run([exe, "-layout", "-enc", "UTF-8", str(pdf), "-"], capture_output=True)
    return r.stdout.decode("utf-8", "replace")


CHAPTER = re.compile(r"제\d+장\s+[가-힣A-Za-z·･ㆍ,\s]{1,30}")


def exec_body(lines: list[str]) -> tuple[str, list[str]]:
    """쪽 머리말·꼬리말과 빈 줄을 지우고 들여쓰기를 맞춘다 (표 정렬 유지).
    장 표지의 장 제목은 본문에서 떼어 따로 돌려준다."""
    keep, chapters = [], []
    for ln in lines:
        ln = ln.replace("\f", "").rstrip()
        s = ln.strip()
        if not s:
            continue
        if re.fullmatch(r"\d+_\s*\S.*집행기준", s) or re.fullmatch(r"제\d+장\s.*_\s*\d+", s):
            continue  # 예: '88_ 소득세 집행기준', '제7장 필요경비의 계산 _89'
        if CHAPTER.fullmatch(s):
            chapters.append(re.sub(r"\s+", " ", s))
            continue
        keep.append(ln)
    if not keep:
        return "", chapters
    ind = min(len(x) - len(x.lstrip()) for x in keep)
    return "\n".join(x[ind:] for x in keep), chapters


def exec_download(c: Client, nm: str, year: str | None) -> dict:
    """버전·목차·PDF를 받아 raw/ 에 둔다. 변환은 exec_convert가 네트워크 없이 한다."""
    books = exec_books(c)
    if nm not in books:
        raise SystemExit(f"'{nm}' 집행기준이 없습니다. 가능: {', '.join(books)}")
    b = books[nm]
    vers = c.act("ASISTE001MR03", {"ntstBscId": b["bsc"], "ntstPlcnBkId": b["bk"]})["exeBaseDVOList"]
    v = next((x for x in vers if x["rgtYr"] == year), None) if year else vers[0]
    if not v:
        raise SystemExit(f"{nm} 집행기준 {year}년판이 없습니다. 가능: {[x['rgtYr'] for x in vers]}")
    yr = v["rgtYr"]
    toc = c.act("ASISTE001MR02", {"ntstBscId": b["bsc"], "rgtYr": yr, "ntstPlcnBkId": b["bk"]})["exeBaseDVOList"]
    url = f"{BASE}/downloadPDFFile.do?fleId={v['fleId']}&fleSn={v['fleSn']}"
    data = c.get(url, timeout=180)
    if not data.startswith(b"%PDF"):
        raise SystemExit(f"{nm} 집행기준 PDF를 받지 못했습니다 ({url}).")
    raw = EXEC_DIR / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / f"{nm}_{yr}.pdf").write_bytes(data)
    meta = {"name": nm, "ntstBscId": b["bsc"], "ntstPlcnBkId": b["bk"], "rgtYr": yr, "fleId": v["fleId"],
            "fleSn": v["fleSn"], "url": url, "years": [x["rgtYr"] for x in vers],
            "fetched": dt.date.today().isoformat(), "toc": [e.get("ntstTextNm") or "" for e in
                                                             sorted(toc, key=lambda x: x.get("srtOrdr") or 0)]}
    (raw / f"{nm}_{yr}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def exec_convert(nm: str, yr: str, manifest: dict) -> None:
    raw = EXEC_DIR / "raw"
    meta = json.loads((raw / f"{nm}_{yr}.json").read_text(encoding="utf-8"))
    pdf = raw / f"{nm}_{yr}.pdf"
    data = pdf.read_bytes()
    full = pdf_layout_text(pdf)
    text = full.split("\n")

    # 기준은 본문 제목 줄('집행기준 33-0-1 제목' — 번호와 제목이 같은 줄)이다.
    # PDF 앞쪽 자체 목차는 쪽 경계에서 번호·제목이 밀리고(예: 조특법 108-110-1), 누리집 목차에는 다른 책 항목이
    # 섞인 사례가 있어(예: 국세기본법 2024에 주류면허법 항목) 둘 다 대조·보완용으로만 쓴다.
    heads, body_title = [], {}
    for i, ln in enumerate(text):
        m = re.match(rf"\s*집행기준\s+({EXEC_NUM})\s+(.+?)\s*$", ln)
        if not m or "·" in m.group(2) or "【" in m.group(2) or re.search(r"집행기준\s*$", m.group(2)):
            continue  # 목차 줄(점선·【】) 또는 쪽 머리말이 붙은 목차 줄 제외
        heads.append((i, m.group(1)))
        body_title[m.group(1)] = re.sub(r"\s+", " ", m.group(2)).strip()
    found = [h for _, h in heads]
    dup = sorted({n for n in found if found.count(n) > 1})
    if not found or dup:
        print(f"✗ [{nm} {yr}] 본문 제목 이상: {len(found)}개, 중복 {dup[:10]}")
        raise SystemExit(1)

    pdf_toc = {n: re.sub(r"\s+", " ", t).strip() for n, t in
               re.findall(rf"집행기준\s+({EXEC_NUM})\s*【\s*([^】]{{1,150}}?)\s*】", full, re.S)}
    site = {}
    for t in meta["toc"]:
        m = re.match(rf"\s*({EXEC_NUM})\s+(.*)", t)
        if m:
            site[m.group(1)] = re.sub(r"\s+", " ", m.group(2)).strip()

    key = lambda x: re.sub(r"[\s･·ㆍ,()]", "", x)  # noqa: E731
    items = []
    for n in found:  # 본문 순서
        bt = body_title[n]
        longer = [c for c in (pdf_toc.get(n), site.get(n)) if c and key(c).startswith(key(bt)) and len(key(c)) > len(key(bt))]
        items.append((n, max(longer, key=len) if longer else bt))  # 줄이 넘어가 잘린 본문 제목만 보완

    # 대조 기록: PDF 목차에만 있는 번호는 오류(본문 누락 의심), 나머지는 기록
    toc_only = sorted(set(pdf_toc) - set(found))
    if toc_only:
        print(f"✗ [{nm} {yr}] PDF 자체 목차에는 있는데 본문에 없는 항목: {toc_only[:10]}")
        raise SystemExit(1)
    title_of = dict(items)
    body_only_pdf_toc = sorted(set(found) - set(pdf_toc))
    site_only = {n: t for n, t in site.items() if n not in title_of}
    title_diff = {n: {"본문": title_of[n], "누리집": t} for n, t in site.items()
                  if n in title_of and not (key(title_of[n]).startswith(key(t)) or key(t).startswith(key(title_of[n])))}
    pdf_toc_diff = {n: {"본문": title_of[n], "PDF목차": t} for n, t in pdf_toc.items()
                    if not (key(title_of[n]).startswith(key(t)) or key(t).startswith(key(title_of[n])))}
    if len(site_only) + len(title_diff) > 0.3 * len(items):
        print(f"✗ [{nm} {yr}] 누리집 목차와 본문이 너무 많이 다릅니다 (목차에만 {len(site_only)}, 제목 다름 {len(title_diff)}) — 다른 책일 수 있음")
        raise SystemExit(1)
    body, chap_after = {}, {}
    for k, (i, n) in enumerate(heads):
        end = heads[k + 1][0] if k + 1 < len(heads) else len(text)
        body[n], chap_after[n] = exec_body(text[i + 1:end])
    first = [re.sub(r"\s+", " ", ln.strip()) for ln in text[:heads[0][0]] if CHAPTER.fullmatch(ln.strip())]

    sha = hashlib.sha256(data).hexdigest()[:16]
    out = [f"# {nm} 세법집행기준 ({yr}년판)", "",
           f"> - 출처: 국세법령정보시스템 세법집행기준 · {BASE}/st/USESTE001P.do?ntstBscId={meta['ntstBscId']}",
           f"> - 원본 PDF: {meta['url']} (sha256 {sha}, {len(data):,} bytes) — Git에는 올리지 않음(`raw/`)",
           f"> - 수록 연도: {', '.join(meta['years'])} (이 파일은 {yr}년판)",
           "> - 집행기준은 국세청이 세법 조문별 해석·집행 기준을 사례와 함께 정리한 것입니다. 법령이 우선하며,",
           ">   발간 이후 개정된 법령과 어긋나는 항목은 법령을 따릅니다.",
           f"> - 항목 {len(items)}개 = PDF 본문 제목 기준 (PDF 자체 목차·누리집 목차와 대조) · 수집일 {meta['fetched']}",
           "> - 자동 수집본(tools/taxlaw.py exec-standards) — 직접 수정 금지. 본문은 PDF 레이아웃을 유지한 텍스트입니다.", ""]
    notes = []
    if site_only or title_diff:
        notes.append(f"누리집 목차에만 있는 항목 {len(site_only)}개, 번호가 같은데 제목이 다른 항목 {len(title_diff)}개")
    if body_only_pdf_toc or pdf_toc_diff:
        notes.append(f"PDF 자체 목차에 없는 본문 항목 {len(body_only_pdf_toc)}개, PDF 목차와 제목이 밀린 항목 {len(pdf_toc_diff)}개")
    if notes:
        out.insert(-1, "> - ⚠️ 목차와 차이: " + "; ".join(notes) + " — 제목·본문은 PDF 본문을 따랐다 (manifest.json 참고)")
    if first:
        out += [f"## {first[-1]}", ""]
    for n, title in items:
        out += [f"### 집행기준 {n} {title}", "", "```text", body[n], "```", ""]
        for ch in chap_after[n]:
            out += [f"## {ch}", ""]
    md = "\n".join(out).rstrip() + "\n"
    p = EXEC_DIR / f"{nm}_{yr}.md"
    p.write_text(md, encoding="utf-8", newline="\n")
    manifest[f"{nm}_{yr}"] = {k: meta[k] for k in ("ntstBscId", "ntstPlcnBkId", "rgtYr", "fleId", "fleSn", "years", "fetched")}
    manifest[f"{nm}_{yr}"].update({"누리집목차에만": site_only, "누리집제목다름": title_diff,
                                   "PDF목차에없는본문항목": body_only_pdf_toc, "PDF목차제목밀림": pdf_toc_diff})
    manifest[f"{nm}_{yr}"].update({"pdfSha256": sha, "pdfBytes": len(data), "items": len(items),
                                   "chapters": len(first[-1:]) + sum(len(v) for v in chap_after.values())})
    diff = sum(map(len, (site_only, title_diff, body_only_pdf_toc, pdf_toc_diff)))
    print(f"✓ {nm} 집행기준 {yr}년판: 항목 {len(items)}개 (본문 제목 기준{f', 목차와 차이 {diff}건 기록' if diff else ''}) → {p.relative_to(ROOT)}")


def exec_standards(names: list[str], year: str | None, reconvert: bool) -> None:
    manifest_p = EXEC_DIR / "manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {}
    c = None if reconvert else Client()
    for nm in names:
        if reconvert:
            metas = sorted((EXEC_DIR / "raw").glob(f"{nm}_{year or '*'}.json"))
            if not metas:
                raise SystemExit(f"raw/ 에 {nm} 원본이 없습니다. --reconvert 없이 먼저 받으세요.")
            yr = json.loads(metas[-1].read_text(encoding="utf-8"))["rgtYr"]
        else:
            yr = exec_download(c, nm, year)["rgtYr"]
        exec_convert(nm, yr, manifest)
    manifest_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8", newline="\n")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    import officelog
    officelog.tool("taxlaw", sys.argv[1:])   # 사무실 화면이 켜져 있을 때만 기록
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--type", choices=tuple(COLLECTION), default="해석", help="해석 = 세법해석례(예규), 판례 = 판례·심사·심판례")
    s.add_argument("-n", type=int, default=10)
    s.add_argument("--tax", default="", help="세목 거르기 (예: 종합소득세, 부가가치세, 국세기본)")
    s.add_argument("--sort", choices=("정확도", "최신"), default="정확도")
    d = sub.add_parser("show")
    d.add_argument("doc_id")
    d.add_argument("--full", action="store_true", help="질의내용·사실관계·이유 전문 포함")
    d.add_argument("--save", action="store_true", help="reference/cases/nts/<DOC_ID>.md 로 저장 (전문 포함)")
    b = sub.add_parser("basic-rules")
    b.add_argument("laws", nargs="*", default=BASIC_RULE_LAWS)
    b.add_argument("--year", default=None, help="판 연도 (기본: 최신)")
    e = sub.add_parser("exec-standards", help="세법집행기준 PDF를 받아 항목별 텍스트로 변환")
    e.add_argument("names", nargs="*", default=EXEC_DEFAULT, help="예: 종합소득세 부가가치세 국세기본법 조세특례제한법")
    e.add_argument("--year", default=None, help="판 연도 (기본: 최신)")
    e.add_argument("--reconvert", action="store_true", help="네트워크 없이 raw/ 의 PDF·목차로 다시 변환")
    a = ap.parse_args()
    if a.cmd == "exec-standards":
        return exec_standards(a.names, a.year, a.reconvert)
    c = Client()
    if a.cmd == "search":
        search(c, a.query, a.type, a.n, a.tax, a.sort)
    elif a.cmd == "show":
        show(c, a.doc_id, a.full, a.save)
    else:
        basic_rules(c, a.laws, a.year)


if __name__ == "__main__":
    main()
