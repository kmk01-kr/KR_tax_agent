"""HTML 정리 함수가 법령 표기(<개정 …>, <삭제 …>)를 태그로 오인해 지우지 않는지 검증한다."""

import sys
import unittest

from lawtext import ROOT

sys.path.insert(0, str(ROOT / "tools"))

import lawapi  # noqa: E402
import taxlaw  # noqa: E402

SAMPLE = '<p>① 본문 <b>강조</b>입니다.<br/>② 둘째 <개정 2024.03.15.></p><p><삭제 2019.12.23.><br></p><span class="x">끝</span>'


class KeepLegalMarkers(unittest.TestCase):
    def check(self, out: str):
        self.assertIn("<개정 2024.03.15.>", out)
        self.assertIn("<삭제 2019.12.23.>", out)
        self.assertIn("강조", out)
        self.assertIn("끝", out)
        for tag in ("<p>", "<b>", "<br", "<span", "</p>"):
            self.assertNotIn(tag, out)

    def test_taxlaw(self):
        self.check(taxlaw.html_text(SAMPLE))

    def test_lawapi(self):
        self.check(lawapi.clean_text(SAMPLE))

    def test_basic_rules_have_no_empty_items(self):
        # 수집된 기본통칙에 본문 없는 번호 조항(## 12-12…2 처럼)이 남아 있으면 안 된다
        import re
        for p in (ROOT / "reference" / "nts" / "기본통칙").glob("*.md"):
            with self.subTest(p.name):
                t = p.read_text(encoding="utf-8")
                self.assertEqual(re.findall(r"^## \d+-.*$", t, re.M), [])


class ExecStandardsFiles(unittest.TestCase):
    """저장된 세법집행기준 변환본의 품질 검사 (머리말 잔존, 항목 수, 장 제목 순서)"""

    def test_files(self):
        import json
        import re
        d = ROOT / "reference" / "nts" / "집행기준"
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest)
        for key, meta in manifest.items():
            with self.subTest(key):
                t = (d / f"{key}.md").read_text(encoding="utf-8")
                self.assertEqual(len(re.findall(r"^### 집행기준 ", t, re.M)), meta["items"])
                # 쪽 머리말·꼬리말과 장 표지가 본문에 남지 않아야 한다
                self.assertEqual(re.findall(r"^\s*\d+_ .*집행기준$|^\s*제\d+장 .*_ ?\d+$", t, re.M), [])
                self.assertEqual(re.findall(r"^제\d+장 ", t, re.M), [])
                # 장 제목은 1장부터 빠짐없이 순서대로
                chs = [int(x) for x in re.findall(r"^## 제(\d+)장 ", t, re.M)]
                self.assertEqual(chs, list(range(1, len(chs) + 1)))
                self.assertEqual(len(chs), meta["chapters"])
                # 빈 본문 없음
                self.assertNotIn("```text\n```", t)


class LawFilesMatchManifest(unittest.TestCase):
    """reference/law/ 의 모든 수집본: 조문(### 제N조) 수가 manifest 기록과 같아야 한다"""

    def test_articles(self):
        import json
        import re
        law = ROOT / "reference" / "law"
        manifest = json.loads((law / "manifest.json").read_text(encoding="utf-8"))
        for name, versions in manifest.items():
            for stem, meta in versions.items():
                with self.subTest(f"{name} {stem}"):
                    t = (law / name.replace(" ", "") / f"{stem}.md").read_text(encoding="utf-8")
                    self.assertEqual(len(re.findall(r"^### 제\d+조", t, re.M)), meta["articles"])


if __name__ == "__main__":
    unittest.main()


class ImageOnlyTables(unittest.TestCase):
    """법령 원문이 표를 텍스트 없이 그림으로만 준 판 (예: 부가가치세법 2025-01-01 시행판 제5조)."""
    TABLE = "```text\n┌──┐\n│제1기│\n└──┘\n```"

    def test_marker_kept_only_without_text_table(self):
        import fetch_law
        img = '<img src="http://www.law.go.kr/flDownload.do?flSeq=22218837" alt="img22218837" >'
        self.assertIn("[표·산식 이미지 flSeq=22218837", fetch_law._api_text(f"2. 일반과세자\n{img}"))
        self.assertNotIn("[표·산식 이미지", fetch_law._api_text(f"2. 일반과세자\n{img}\n┌──┐\n│제1기│\n└──┘"))

    def test_differs_and_carry(self):
        from audit_rules import carry, differs
        text = f"① 본문\n{self.TABLE}\n② 둘째"
        image = "① 본문\n[표·산식 이미지 flSeq=1: 법령 원문에 텍스트 없음]\n② 둘째"
        self.assertFalse(differs(text, image))                       # 그림 자리는 대조하지 않는다
        self.assertTrue(differs(text, image.replace("둘째", "개정")))  # 표 밖 개정은 잡는다
        self.assertTrue(differs(text, text.replace("제1기", "제2기")))
        self.assertTrue(differs(text, f"① 본문\n② 둘째"))              # 표가 없어지면 달라진 것
        ref = carry(text, image.replace("둘째", "개정"))               # 그림 판의 표 밖 개정 + 직전 텍스트 표
        self.assertIn("제1기", ref)
        self.assertIn("개정", ref)
        self.assertFalse(differs(ref, text.replace("둘째", "개정")))
        self.assertTrue(differs(ref, text.replace("둘째", "개정").replace("제1기", "제2기")))
