"""KSIC 연계표 변환본과 업종 조회 도구 검사."""

import csv
import io
import json
import re
import subprocess
import sys
import unittest

from lawtext import ROOT

K = ROOT / "reference" / "ksic"


class KsicTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(io.StringIO((K / "업종코드_KSIC11.csv").read_text(encoding="utf-8"))))
        cls.meta = json.loads((K / "manifest.json").read_text(encoding="utf-8"))

    def test_counts_match_manifest(self):
        self.assertEqual(len(self.rows), self.meta["rows"])
        self.assertEqual(len({r["업종코드"] for r in self.rows if r["업종코드"]}), self.meta["업종코드"])

    def test_code_formats(self):
        for r in self.rows:
            if r["업종코드"]:
                self.assertRegex(r["업종코드"], r"^\d{6}$")
            if r["KSIC11"]:
                self.assertRegex(r["KSIC11"], r"^\d{5}$")
                self.assertTrue(r["KSIC11"].startswith(r["중분류"]), r)  # 5자리 코드 앞 2자리 = 중분류
            if r["KSIC11_플러스"]:
                self.assertTrue(r["업종코드"].startswith("940"), r)

    def test_sections(self):
        secs = list(csv.DictReader(io.StringIO((K / "KSIC11_대분류.csv").read_text(encoding="utf-8"))))
        self.assertEqual([s["대분류"] for s in secs], list("ABCDEFGHIJKLMNOPQRSTU"))

    def test_expense_rate_codes_covered(self):
        # 최신 경비율 업종코드는 연계표에 있어야 한다 (알려진 예외는 manifest에 기록)
        known = set(self.meta["coverage"]["연계표에_없음"])
        rates = sorted((ROOT / "reference" / "expense-rates").glob("*/경비율.csv"))[-1]
        codes = {r["업종코드"] for r in csv.DictReader(io.StringIO((rates).read_text(encoding="utf-8")))}
        have = {r["업종코드"] for r in self.rows}
        self.assertEqual(codes - have, known)
        self.assertLessEqual(len(known), 5)

    def test_lookup_tool(self):
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "industry.py"), "521992"],
                             capture_output=True, text=True, encoding="utf-8").stdout
        self.assertIn("체인화 편의점", out)
        self.assertIn("G 도매 및 소매업", out)
        self.assertIn("단순 93.7%", out)
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "industry.py"), "940909"],
                             capture_output=True, text=True, encoding="utf-8").stdout
        self.assertIn("여러 KSIC 대분류", out)
        self.assertTrue(re.search(r"62010 컴퓨터 프로그래밍", out))


if __name__ == "__main__":
    unittest.main()
