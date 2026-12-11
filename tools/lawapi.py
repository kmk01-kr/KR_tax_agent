"""국가법령정보 공동활용 OpenAPI(law.go.kr/DRF) 공통 클라이언트.

인증키(OC)는 환경변수 LAW_OC 또는 프로젝트 루트 .env 의 LAW_OC=... 에서 읽는다 (.env 는 Git 제외).
인증키는 절대 파일·출력에 남기지 않는다: 저장·출력하는 URL은 scrub()을 거친다.
"""

from __future__ import annotations

import html
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRF = "https://www.law.go.kr/DRF"
UA = "Mozilla/5.0 (tax_agent)"


def oc() -> str | None:
    if os.environ.get("LAW_OC"):
        return os.environ["LAW_OC"].strip()
    env = ROOT / ".env"
    if env.exists():
        for ln in env.read_text(encoding="utf-8").splitlines():
            if ln.strip().startswith("LAW_OC="):
                return ln.split("=", 1)[1].strip() or None
    return None


def scrub(s: str) -> str:
    key = oc()
    s = re.sub(r"OC=[^&\s\"'<]+&?", "", s)
    return s.replace(key, "***") if key else s


class ApiRefused(RuntimeError):
    """API가 결과 대신 오류 안내(인증키 검증 실패·미신청 서비스·허용되지 않은 IP/도메인 등)를 돌려준 경우"""


def check(body: str, service: str) -> None:
    """정상 응답이면 통과. 오류 안내 페이지·메시지면 ApiRefused (빈 결과로 오인해 '새 판 없음'이 되지 않게)."""
    head = body.lstrip()[:4000]
    signs = ("검증에 실패", "미신청", "인증", "등록되지 않은", "허용되지 않은", "접근이 제한", "IP", "도메인", "OC")
    looks_xml = head.startswith("<?xml") or re.match(r"<(LawSearch|Law|법령|AdmRulSearch|AdmRulService|PrecSearch|Expc|DetcSearch|LicSearch)", head)
    if not looks_xml or (("<html" in head.lower() or "<result>" in head.lower()) and any(k in head for k in signs)):
        text = re.sub(r"<[^>]+>", " ", head)
        text = re.sub(r"\s+", " ", text).strip()[:300]
        raise ApiRefused(f"API가 결과 대신 안내를 돌려줬습니다 ({service}): {scrub(text)} — 인증키·신청한 API 종류·등록한 IP/도메인(open.law.go.kr 마이페이지)을 확인하세요.")


def call(service: str, **params) -> str:
    """service: 'lawSearch' | 'lawService'. XML 문자열 반환."""
    key = oc()
    if not key:
        raise RuntimeError("LAW_OC 인증키가 없습니다 (.env 또는 환경변수).")
    q = urllib.parse.urlencode({"OC": key, "type": "XML", **params})
    req = urllib.request.Request(f"{DRF}/{service}.do?{q}", headers={"User-Agent": UA})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read().decode("utf-8", "replace")
            check(body, service)
            return body
        except ApiRefused:
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"API 호출 실패 ({service}): {scrub(str(last))}")


def field(xml: str, tag: str) -> str:
    """<tag>값</tag> 또는 CDATA. 없으면 ''"""
    m = re.search(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}\s*>", xml, re.S)
    if not m:
        return ""
    v = m.group(1)
    v = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", v, flags=re.S)
    return html.unescape(v).strip()


def items(xml: str, tag: str) -> list[str]:
    return re.findall(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", xml, re.S)


def clean_text(s: str) -> str:
    """판례·해석례 본문: <br/> → 줄바꿈, 태그 제거"""
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    # 실제 HTML 태그(영문)만 지운다 — '<개정 2020.12.29>', '<삭제 …>' 같은 법령 표기는 남긴다
    s = re.sub(r"</?[a-zA-Z][a-zA-Z0-9]*(\s[^<>]*)?/?>", "", s)
    s = html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(ln.rstrip() for ln in s.split("\n"))).strip()
