"""세무 사무소 화면 — 질문에 답하는 동안 담당별 캐릭터가 일하는 모습을 보여 준다. 기본은 주소창 없는 별도 창이고, 원하면 Claude 앱 안의 브라우저 패널에 띄운다.

    python tools/office.py --ensure   # 꺼져 있으면 뒤에서 켜고 바로 돌아온다 (세션을 시작할 때 자동으로 실행됨)
    python tools/office.py off        # 끄고, 다음부터 자동으로 켜지지 않게 한다
    python tools/office.py on         # 다시 자동으로 켜지게 하고 지금 켠다
    python tools/office.py stop       # 이번만 끈다 (다음 세션에는 다시 켜진다)
    python tools/office.py app        # 별도 창 대신 Claude 앱 안 패널에 띄우게 한다 (다음부터도)
    python tools/office.py window     # 다시 별도 창으로 띄운다 (기본값)
    python tools/office.py            # 이 터미널에서 직접 켠다 (끌 때는 Ctrl+C)

뒤에서 켜진 화면은 창을 닫고 30분 동안 아무 일도 없으면 스스로 꺼진다.

켜져 있는 동안 calc.py·report.py·deadlines.py·law.py·taxlaw.py·search_cases.py·industry.py 가 실행될 때마다
output/.office/events.jsonl 에 진행 기록이 쌓이고 화면이 그것을 재생한다. 이 PC 안(127.0.0.1)에서만 열리고 밖으로 보내지 않는다.
화면은 진행 과정을 보여 줄 뿐이다 — 숫자와 근거는 답변 본문을 본다.
"""

from __future__ import annotations

import argparse
import atexit
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import officelog  # noqa: E402

PAGE = Path(__file__).resolve().parent / "office.html"
DISABLED = officelog.DIR / "disabled"   # 있으면 자동으로 켜지 않는다 (office.py off)
INAPP = officelog.DIR / "app"           # 있으면 별도 창 대신 Claude 앱 안 패널에 띄운다 (office.py app)
STOP = officelog.DIR / "stop"           # 생기면 켜져 있는 화면이 꺼진다
IDLE = 30 * 60                          # 화면을 보는 창도, 새 기록도 없이 이만큼 지나면 뒤에서 켜진 화면은 꺼진다
seen = {"poll": 0.0}                    # 화면(브라우저)이 마지막으로 기록을 가져간 때


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
        elif u.path == "/status":   # 화면을 보는 창이 있는지 (--ensure 가 창을 다시 열지 정한다)
            self._send(json.dumps({"viewer_idle": round(time.time() - seen["poll"], 1) if seen["poll"] else None}).encode(), "application/json")
        elif u.path == "/events":
            seen["poll"] = time.time()
            try:
                since = int(parse_qs(u.query).get("since", ["0"])[0])
            except ValueError:
                since = 0
            try:
                lines = officelog.EVENTS.read_text(encoding="utf-8").splitlines()
            except OSError:
                lines = []
            out = []
            for x in (lines[since:] if since >= 0 else []):   # since=-1: 화면을 처음 열 때 — 지난 기록은 건너뛴다
                try:
                    out.append(json.loads(x))
                except ValueError:
                    pass
            self._send(json.dumps({"events": out, "next": len(lines)}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        else:
            self._send(b"not found", "text/plain", 404)

    def log_message(self, *a) -> None:
        pass


def show(url: str) -> None:
    """화면을 주소창·탭이 없는 별도 창으로 띄운다 (Edge·Chrome 의 앱 창). 둘 다 없으면 기본 브라우저 탭으로 연다."""
    env = os.environ
    cands = [Path(env.get(k, "")) / sub for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
             for sub in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe") if env.get(k)]
    cands += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"), Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    cands += [Path(x) for x in (shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")) if x]
    for exe in cands:
        if exe.is_file():
            try:
                kw: dict = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
                if os.name == "nt":
                    kw["creationflags"] = 0x00000008 | 0x00000200
                else:
                    kw["start_new_session"] = True
                subprocess.Popen([str(exe), f"--app={url}", "--window-size=1240,800"], **kw)
                return
            except OSError:
                continue
    webbrowser.open(url)


def running() -> int | None:
    """켜져 있으면 포트 번호."""
    if not officelog.on():
        return None
    try:
        return int(officelog.MARK.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def stop() -> bool:
    """켜져 있는 화면을 끈다. 꺼졌으면(또는 원래 꺼져 있었으면) True."""
    if running() is None:
        return True
    officelog.DIR.mkdir(parents=True, exist_ok=True)
    STOP.write_text("", encoding="utf-8")
    for _ in range(40):
        time.sleep(0.1)
        if not officelog.MARK.exists():
            return True
    return False


def ensure(port: int, open_browser: bool = True) -> str | None:
    """꺼져 있으면 뒤에서 켠다. 켜져 있는 주소를 돌려주고, 꺼 둔 상태(off)이거나 켜지 못했으면 None."""
    if DISABLED.exists():
        return None
    now = running()
    if now is not None:
        url = f"http://127.0.0.1:{now}"
        if open_browser:
            try:   # 서버는 살아 있는데 창을 닫았으면 다시 연다
                import urllib.request
                with urllib.request.urlopen(url + "/status", timeout=2) as f:
                    idle = json.loads(f.read().decode("utf-8")).get("viewer_idle")
                if idle is None or idle > 90:   # 뒤에 있는 탭은 브라우저가 느리게 돌리므로 넉넉히
                    show(url)
            except Exception:
                pass
        return url
    cmd = [sys.executable, str(Path(__file__).resolve()), "--port", str(port), "--background", *([] if open_browser else ["--no-open"])]
    kw: dict = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, cwd=str(officelog.ROOT))
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen(cmd, **kw)
    for _ in range(50):
        time.sleep(0.1)
        now = running()
        if now is not None:
            return f"http://127.0.0.1:{now}"
    return None


def main() -> None:
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("cmd", nargs="?", choices=("on", "off", "stop", "window", "app"),
                    help="on: 자동 켜기 다시 사용 + 지금 켜기 / off: 끄고 자동 켜기 중지 / stop: 이번만 끄기 / app: Claude 앱 안 패널에 띄우기(다음부터도) / window: 별도 창으로 되돌리기(기본값)")
    ap.add_argument("--no-open", action="store_true", help="창을 띄우지 않고 서버만 켠다 (주소를 직접 열 때)")
    ap.add_argument("--ensure", action="store_true", help="꺼져 있으면 뒤에서 켜고 바로 돌아온다 (off 해 둔 상태면 아무것도 하지 않음)")
    ap.add_argument("--background", action="store_true", help=argparse.SUPPRESS)   # --ensure 가 띄우는 뒤쪽 프로세스
    a = ap.parse_args()
    if a.cmd in ("off", "stop"):
        ok = stop()
        if a.cmd == "off":
            officelog.DIR.mkdir(parents=True, exist_ok=True)
            DISABLED.write_text("사무실 화면 자동 켜기를 껐다. 다시 켜려면: python tools/office.py on\n", encoding="utf-8")
        print(("사무실 화면을 껐습니다." if ok else "사무실 화면이 아직 꺼지지 않았습니다 — 잠시 뒤 다시 해 보세요.")
              + (" 다음부터 자동으로 켜지지 않습니다 (다시 켜기: python tools/office.py on)." if a.cmd == "off" else " 다음 세션을 시작하면 다시 켜집니다."))
        return
    if a.cmd in ("on", "window", "app"):
        DISABLED.unlink(missing_ok=True)
        officelog.DIR.mkdir(parents=True, exist_ok=True)
    if a.cmd == "app":
        INAPP.write_text("", encoding="utf-8")
    if a.cmd == "window":
        INAPP.unlink(missing_ok=True)
    if a.cmd or a.ensure:
        window = not INAPP.exists()
        url = ensure(a.port, window and not a.no_open)
        if url and a.cmd == "window" and not a.no_open:
            show(url)   # 방금 시킨 것이므로 창이 이미 있어도 앞으로 가져온다
        if url:   # 세션을 시작할 때 이 한 줄이 Claude 에게 전달된다
            print(f"사무실 화면이 켜져 있습니다: {url} — " + (
                "별도 창으로 띄웠습니다. " if window else
                "사용자가 앱 안 패널로 보기를 골랐다 — 아직 아무 데도 띄우지 않았으니, 이번 세션의 첫 답변을 시작할 때 이 주소를 Claude 앱의 브라우저 패널로 연다. "
                "브라우저 패널 도구가 없는 환경이면 `python tools/office.py window`로 별도 창을 띄운다. ")
                + "사용자가 끄고 싶어 하면 `python tools/office.py off`, 다시 켜려면 `on`, Claude 앱 안 패널로 보고 싶어 하면 `app`, 별도 창으로 되돌리려면 `window`.")
        elif a.cmd == "on":
            print("사무실 화면을 켜지 못했습니다. `python tools/office.py` 로 직접 켜서 오류를 확인하세요.")
        return
    if running() is not None:
        raise SystemExit(f"사무실 화면이 이미 켜져 있습니다: http://127.0.0.1:{running()}  (끄려면 python tools/office.py stop)")
    srv = None
    for port in range(a.port, a.port + 10):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit(f"{a.port}~{a.port + 9} 포트를 열 수 없습니다. --port 로 다른 번호를 주세요.")
    officelog.DIR.mkdir(parents=True, exist_ok=True)
    officelog.EVENTS.write_text("", encoding="utf-8")
    STOP.unlink(missing_ok=True)
    officelog.MARK.write_text(str(port), encoding="utf-8")
    started = time.time()
    atexit.register(lambda: officelog.MARK.unlink(missing_ok=True))

    def beat() -> None:
        n = 0
        while True:
            time.sleep(1)
            n += 1
            try:
                last = max(started, seen["poll"], officelog.EVENTS.stat().st_mtime)
            except OSError:
                last = max(started, seen["poll"])
            if STOP.exists() or (a.background and time.time() - last > IDLE):
                STOP.unlink(missing_ok=True)
                officelog.MARK.unlink(missing_ok=True)
                threading.Thread(target=srv.shutdown, daemon=True).start()
                return
            if n % 5 == 0:
                try:
                    officelog.MARK.write_text(str(port), encoding="utf-8")
                except OSError:
                    pass
    threading.Thread(target=beat, daemon=True).start()
    url = f"http://127.0.0.1:{port}"
    if not a.background:
        print(f"사무실 화면: {url}  (끄려면 Ctrl+C) — 이제 Claude에게 세무 질문을 하면 화면이 움직입니다.", flush=True)
    if not a.no_open:
        show(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n사무실 화면을 껐습니다.")
    officelog.MARK.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
