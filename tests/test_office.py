"""사무실 화면(tools/office.py) 진행 기록 — 꺼져 있으면 아무것도 쓰지 않고, 켜져 있으면 담당별 장면을 남긴다."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import officelog  # noqa: E402

os.environ["TAX_AGENT_OFFICE"] = "0"   # 테스트가 띄우는 도구 실행이 켜져 있는 사무실 화면에 쏟아지지 않게 한다


class OfficeLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (officelog.DIR, officelog.EVENTS, officelog.MARK)
        d = Path(self.tmp.name)
        officelog.DIR, officelog.EVENTS, officelog.MARK = d, d / "events.jsonl", d / "on"
        os.environ.pop("TAX_AGENT_OFFICE", None)

    def tearDown(self):
        os.environ["TAX_AGENT_OFFICE"] = "0"
        officelog.DIR, officelog.EVENTS, officelog.MARK = self.saved
        self.tmp.cleanup()

    def result(self):
        a = calc.build_parser().parse_args(["income", "--year", "2025", "--revenue", "40000000", "--method", "장부",
                                            "--expenses", "10000000", "--withheld", "40000000"])
        return calc.checked(a, calc.run)

    def test_off_writes_nothing(self):
        officelog.result(self.result(), "income", 2025)
        officelog.tool("deadlines", ["2025"])
        self.assertFalse(officelog.EVENTS.exists())

    def test_on_records_scenes(self):
        officelog.MARK.write_text("8765", encoding="utf-8")
        officelog.result(self.result(), "income", 2025)
        officelog.tool("law", ["find", "소득세법", "55"])
        ev = [json.loads(x) for x in officelog.EVENTS.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(ev[0]["kind"], "start")
        res = next(e for e in ev if e.get("kind") == "result")
        self.assertIn("1,745,000원", res["big"])
        self.assertEqual({e["who"] for e in ev}, {"intake", "time", "law", "calc"})

    def test_env_switch_silences(self):
        officelog.MARK.write_text("8765", encoding="utf-8")
        os.environ["TAX_AGENT_OFFICE"] = "0"
        officelog.tool("deadlines", ["2025"])
        self.assertFalse(officelog.EVENTS.exists())


class OfficeAuto(unittest.TestCase):
    """세션을 시작할 때 자동으로 켜지고(--ensure), 말로 끌 수 있다(off / on / stop)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.run_tool("stop")
        self.tmp.cleanup()

    def run_tool(self, *argv):
        env = {k: v for k, v in os.environ.items() if k != "TAX_AGENT_OFFICE"}
        env.update(TAX_AGENT_OFFICE_DIR=str(self.dir), PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, str(ROOT / "tools" / "office.py"), "--port", "8871", "--no-open", *argv],
                              capture_output=True, text=True, encoding="utf-8", env=env, timeout=30)

    def test_ensure_off_on(self):
        out = self.run_tool("--ensure").stdout
        self.assertIn("사무실 화면이 켜져 있습니다: http://127.0.0.1:88", out)
        self.assertIn("office.py off", out)                       # Claude 가 끄는 방법을 알 수 있게
        self.assertTrue((self.dir / "on").exists())
        self.assertEqual(self.run_tool("--ensure").stdout, out)   # 이미 켜져 있으면 하나 더 띄우지 않는다
        self.assertIn("자동으로 켜지지 않습니다", self.run_tool("off").stdout)
        self.assertFalse((self.dir / "on").exists())
        self.assertEqual(self.run_tool("--ensure").stdout, "")    # 꺼 둔 뒤에는 조용히 아무것도 하지 않는다
        self.assertFalse((self.dir / "on").exists())
        self.assertIn("켜져 있습니다", self.run_tool("on").stdout)
        self.assertIn("다음 세션을 시작하면 다시 켜집니다", self.run_tool("stop").stdout)
        self.assertFalse((self.dir / "on").exists())
        self.assertIn("켜져 있습니다", self.run_tool("--ensure").stdout)   # stop 은 이번만 — 다음에는 다시 켜진다

    def test_window_is_default_app_panel_is_opt_in(self):
        out = self.run_tool("--ensure").stdout
        self.assertIn("별도 창으로 띄웠습니다", out)                    # 기본: 주소창 없는 별도 창
        out = self.run_tool("app").stdout
        self.assertIn("아직 아무 데도 띄우지 않았으니", out)           # 고른 사람만: Claude 가 앱 안 패널로 연다
        self.assertIn("브라우저 패널", out)
        self.assertIn("아직 아무 데도 띄우지 않았으니", self.run_tool("--ensure").stdout)   # 다음 세션에도 앱 안
        self.assertIn("별도 창으로 띄웠습니다", self.run_tool("window").stdout)
