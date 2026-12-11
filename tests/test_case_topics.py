"""reference/cases/topics/*.md (주제별 사례 색인) 점검.

- 표에 링크한 사례 파일이 reference/cases/nts/ 에 실제로 있고, 문서번호가 그 파일 머리말과 같은지
- '법령 근거'에 적은 조문이 2025년 귀속 법령 원문에 있는지 (조문 번호 존재 여부).
  그 뒤 신설된 조문(예: 조특법 제91조의26, 2026.4.21)은 그 법령의 최신 수집판에 있으면 인정한다
"""

import re
import unittest

from lawtext import ROOT

TOPICS = ROOT / "reference" / "cases" / "topics"
LAW = ROOT / "reference" / "law"
VERSIONS = {  # 주제 파일이 인용하는 2025년 귀속 법령 버전
    "소득세법": "소득세법/2025-10-01_제21065호.md",
    "소득세법 시행령": "소득세법시행령/2025-11-28_제35878호.md",
    "소득세법 시행규칙": "소득세법시행규칙/2025-07-01_제01132호.md",
    "부가가치세법": "부가가치세법/2025-07-01_제20776호.md",
    "부가가치세법 시행령": "부가가치세법시행령/2025-11-28_제35881호.md",
    "부가가치세법 시행규칙": "부가가치세법시행규칙/2025-12-30_제01152호.md",
    "조세특례제한법": "조세특례제한법/2025-11-11_제21138호.md",
}


def latest_version(law: str):
    """그 법령의 가장 늦은 시행일 수집판 (부칙·별표 제외)."""
    files = sorted(f for f in (LAW / law.replace(" ", "")).glob("*.md") if not f.stem.endswith(("_부칙", "_별표")))
    return files[-1]


def topic_files():
    return sorted(p for p in TOPICS.glob("*.md") if p.name != "README.md")


def cited_articles(text: str):
    """'소득세법 시행령 제78조의3③' → ('소득세법 시행령', '78조의3').
    법령명 없이 '시행령 제N조'면 같은 줄의 앞 법령, 줄 첫머리면 이 절에서 처음 나온 법령(주제의 주 법령)을 쓴다."""
    first = re.search(r"지방세특례제한법|지방세법|국세기본법|법인세법|소득세법|부가가치세법|조세특례제한법", text)
    default = first.group(0) if first else None
    for line in text.splitlines():
        yield from _line_articles(line, default)


def _line_articles(text: str, default):
    law, kind = default, ""
    pat = (r"(지방세특례제한법|지방세법|국세기본법|법인세법|소득세법|부가가치세법|조세특례제한법|조특법|부가령|소득령)"
           r"|(시행령|시행규칙|(?<![가-힣])영(?= 제))|제(\d+조(?:의\d+)?)")
    for m in re.finditer(pat, text):
        if m.group(1):
            law, kind = {"조특법": "조세특례제한법", "부가령": "부가가치세법", "소득령": "소득세법"}.get(m.group(1), m.group(1)), ""
            if m.group(1) in ("부가령", "소득령"):
                kind = " 시행령"
        elif m.group(2):
            kind = " 시행령" if m.group(2) == "영" else " " + m.group(2)
        elif law:
            yield law + kind, m.group(3)


class CaseTopics(unittest.TestCase):
    def test_links_resolve(self):
        for p in topic_files():
            text = p.read_text(encoding="utf-8")
            rows = re.findall(r"^\|\s*([^|]+?)\s*\|[^\n]*\[(\d{12,20})\]\(\.\./nts/(\d{12,20})\.md\)", text, re.M)
            with self.subTest(topic=p.name):
                self.assertGreater(len(rows), 0, "사례 표가 비어 있음")
                for docno, label, target in rows:
                    self.assertEqual(label, target)
                    case = ROOT / "reference" / "cases" / "nts" / f"{target}.md"
                    self.assertTrue(case.exists(), f"{target} 파일 없음 (taxlaw.py show {target} --save)")
                    head = case.read_text(encoding="utf-8")[:600]
                    self.assertIn(docno.split(" ")[0], head, f"{target}: 문서번호 불일치")

    def test_cited_articles_exist(self):
        cache = {}
        for p in topic_files():
            text = p.read_text(encoding="utf-8")
            m = re.search(r"^## 법령 근거\n(.*?)(?=^## )", text, re.S | re.M)
            with self.subTest(topic=p.name):
                self.assertIsNotNone(m, "'## 법령 근거' 절이 없음")
                for law, no in cited_articles(m.group(1)):
                    if law not in VERSIONS:
                        continue
                    body = cache.setdefault(law, (LAW / VERSIONS[law]).read_text(encoding="utf-8"))
                    pat = rf"(?m)^### 제{re.escape(no)}(\(|\s*$)"
                    if not re.search(pat, body):  # 2025년 판 뒤에 신설된 조문이면 최신 수집판에서 찾는다
                        body = cache.setdefault(law + "@latest", latest_version(law).read_text(encoding="utf-8"))
                    self.assertRegex(body, pat, f"{law} 제{no} 없음 (2025년 판·최신 판 모두)")


if __name__ == "__main__":
    unittest.main()
