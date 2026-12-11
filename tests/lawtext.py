"""테스트 도우미: reference/law/ 원문에서 조문을 꺼내고 한글 금액을 숫자로 바꾼다."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW = ROOT / "reference" / "law"


@lru_cache
def law_text(name: str, version: str) -> str:
    return (LAW / name.replace(" ", "") / f"{version}.md").read_text(encoding="utf-8")


def article(name: str, version: str, no: str) -> str:
    """no: '55', '70조의2' 형식"""
    t = law_text(name, version)
    head = f"제{no}" if "조" in no else f"제{no}조"
    tail = r"(?!\d)" if "의" in no else r"(?!의|\d)"
    m = re.search(r"^### " + re.escape(head) + tail + r".*?(?=^### |\Z)", t, re.M | re.S)
    if not m:
        raise AssertionError(f"{name} {head} 조문을 찾지 못했습니다 ({version})")
    return m.group(0)


def paragraph(text: str, mark: str) -> str:
    """조문에서 ①② 같은 항 하나를 꺼낸다."""
    marks = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
    i = text.index(mark)
    nxt = [text.find(c, i + 1) for c in marks[marks.index(mark) + 1:]]
    nxt = [x for x in nxt if x > 0]
    return text[i:min(nxt)] if nxt else text[i:]


def box_rows(text: str) -> list[list[str]]:
    """```text 상자 표(┌│├└) → 행 목록. 여러 줄에 걸친 칸은 공백으로 이어 붙인다."""
    rows: list[list[str]] = []
    for block in re.findall(r"```text\n(.*?)\n```", text, re.S):
        cur: list[list[str]] = []
        for ln in block.split("\n"):
            if ln.lstrip().startswith(("├", "└", "┌")):
                if cur:
                    rows.append([re.sub(r"\s+", " ", " ".join(c)).strip() for c in zip(*cur)])
                    cur = []
                continue
            cells = [c.strip() for c in ln.strip().strip("│").split("│")]
            cur.append(cells)
        if cur:
            rows.append([re.sub(r"\s+", " ", " ".join(c)).strip() for c in zip(*cur)])
    return rows


def kr(s: str) -> int:
    """'1억7,406만원' → 174060000, '8만4천원' → 84000, '1억4백만원' → 104000000"""
    s = s.replace(",", "").replace("원", "").strip()
    total = section = num = 0
    for tok in re.findall(r"\d+|[억만천백십]", s):
        if tok.isdigit():
            num = int(tok)
        elif tok in "천백십":
            section += (num or 1) * {"천": 1000, "백": 100, "십": 10}[tok]
            num = 0
        else:
            section += num
            total += (section or 1) * {"만": 10**4, "억": 10**8}[tok]
            section = num = 0
    return total + section + num
