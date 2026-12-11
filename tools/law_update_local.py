"""법령 갱신 점검 — 이 PC에서 돌린다 (GitHub Actions 대신).

국가법령정보 OPEN API는 등록한 IP에서 온 요청만 받는다. GitHub 서버는 IP가 바뀌어 등록할 수 없으므로
IP를 등록한 이 PC에서 매주 돌리고, 결과를 GitHub에 올린다 (예전 .github/workflows/law-update.yml 과 같은 일).

    python tools/law_update_local.py            # 점검 → 새 판이 있으면 law-update 브랜치·PR
    python tools/law_update_local.py --dry-run  # 점검만 하고 GitHub에는 올리지 않음

- 작업은 별도 사본(%LOCALAPPDATA%\\tax-agent-lawjob\\repo)에서 한다 — 작업 중인 폴더를 건드리지 않는다.
  사본은 매번 origin/main 으로 맞춘다.
- 인증키는 이 저장소의 .env (LAW_OC=…) 에서 읽는다. 파일에 다시 쓰지 않는다.
- 조회가 실패하면(인증키·IP 등록 문제) 저장소에 '법령 갱신 점검 실패' 이슈를 열어 알린다.
- 기록: %LOCALAPPDATA%\\tax-agent-lawjob\\last.log
- 작업 스케줄러 등록은 tools/law_update_local_register.ps1.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOB = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "tax-agent-lawjob"
REPO = JOB / "repo"
LOG = JOB / "last.log"
BRANCH = "law-update"
ISSUE_TITLE = "법령 갱신 점검 실패 (PC 자동 실행)"


def log(msg: str) -> None:
    line = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    if sys.stdout:  # pythonw(작업 스케줄러)에는 콘솔이 없다
        print(line)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(cmd: list[str], cwd: Path = REPO, check: bool = True, env: dict | None = None) -> subprocess.CompletedProcess:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # 작업 스케줄러에서 콘솔 창이 뜨지 않게
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, creationflags=flags)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} 실패 (코드 {p.returncode}): {(p.stderr or p.stdout)[-800:]}")
    return p


def law_key() -> str:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("LAW_OC="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get("LAW_OC", "")


def origin_url() -> str:
    return run(["git", "remote", "get-url", "origin"], cwd=ROOT).stdout.strip()


def prepare() -> None:
    JOB.mkdir(parents=True, exist_ok=True)
    if not (REPO / ".git").exists():
        log(f"작업 사본을 만듭니다: {REPO}")
        run(["git", "clone", "-q", origin_url(), str(REPO)], cwd=JOB)
    run(["git", "fetch", "-q", "origin"])
    run(["git", "checkout", "-q", "-B", "main", "origin/main"])
    run(["git", "reset", "-q", "--hard", "origin/main"])
    run(["git", "clean", "-qfd"])


def notify_failure(reason: str, dry: bool) -> None:
    log(f"실패: {reason}")
    if dry:
        return
    body = (f"PC에서 돌린 법령 갱신 점검이 끝까지 돌지 못했습니다 ({dt.date.today()}).\n\n```\n{reason[-3000:]}\n```\n\n"
            f"자세한 기록: `{LOG}`. 인증키(.env의 LAW_OC)·open.law.go.kr에 등록한 IP(이 PC의 공인 IP가 바뀌었는지)를 확인하세요. "
            "해결되면 이 이슈를 닫습니다.")
    found = run(["gh", "issue", "list", "--state", "open", "--search", f"in:title {ISSUE_TITLE}", "--json", "number", "-q", ".[0].number"], check=False)
    num = found.stdout.strip()
    if num:
        run(["gh", "issue", "comment", num, "--body", body], check=False)
    else:
        run(["gh", "issue", "create", "--title", ISSUE_TITLE, "--body", body], check=False)


def main() -> int:
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="점검만 하고 GitHub에는 올리지 않음")
    a = ap.parse_args()
    JOB.mkdir(parents=True, exist_ok=True)
    LOG.write_text("", encoding="utf-8")
    log("법령 갱신 점검 시작")
    key = law_key()
    if not key:
        notify_failure(f"LAW_OC 인증키가 없습니다 ({ROOT / '.env'}).", a.dry_run)
        return 1
    try:
        prepare()
        env = {**os.environ, "LAW_OC": key, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        rep = run([sys.executable, "tools/update.py", "--fetch"], check=False, env=env)
        report = rep.stdout + rep.stderr
        (JOB / "update-report.txt").write_text(report, encoding="utf-8")
        fails = report.count("조회 실패")
        if "| 20" not in report or fails:
            notify_failure(f"조회 실패 {fails}건 — 점검 결과를 믿을 수 없습니다.\n\n" + report[-2500:], a.dry_run)
            return 1
        run(["git", "add", "-A", "reference/law"])
        changed = run(["git", "diff", "--cached", "--quiet", "--", "reference/law", ":(exclude)reference/law/update-log.md"], check=False).returncode != 0
        summary = next((l for l in report.splitlines() if l.startswith("| 20")), "")
        if not changed:
            log(f"새로 받은 법령이 없습니다. {summary}")
            return 0
        log(f"새 법령을 받았습니다. {summary}")
        t = run([sys.executable, "-m", "unittest", "discover", "tests"], check=False, env=env)
        result = "통과" if t.returncode == 0 else "실패"
        log(f"테스트 {result}")
        if a.dry_run:
            log("--dry-run: GitHub에 올리지 않고 끝냅니다.")
            return 0
        today = dt.date.today().isoformat()
        body = ["새로 시행된 법령·고시의 원문을 받았습니다 (PC 자동 실행). **규칙 값은 바뀌지 않았습니다.**", "", f"## 테스트: {result}", ""]
        if result == "실패":
            body += ["규칙이 인용한 조문이 바뀌었는데 판단이 기록되지 않았거나, 값이 법령과 달라졌습니다.", "", "```", (t.stdout + t.stderr)[-3000:], "```", ""]
        body += ["## 병합 전에 할 일", "",
                 "1. 아래 점검 결과에서 ✗ 로 표시된 조문을 `python tools/audit_rules.py <연도> --diff`로 확인합니다.",
                 "2. 같은 법령의 `_부칙.md`에서 적용 시기를 확인합니다.",
                 "3. 규칙 값을 고치거나, 값이 그대로면 `개정점검`에 판단을 적습니다.",
                 "4. `python -m unittest discover tests`가 통과하면 병합합니다.", "", "## 점검 결과", "", "```", report[-20000:], "```"]
        (JOB / "pr-body.md").write_text("\n".join(body), encoding="utf-8")
        run(["git", "checkout", "-q", "-B", BRANCH])
        run(["git", "commit", "-q", "-m", f"법령 갱신: {today} 새 시행판 수집 (PC 자동 실행)"])
        run(["git", "push", "-q", "--force", "origin", BRANCH])
        title = f"법령 갱신 {today} (테스트 {result})"
        state = run(["gh", "pr", "view", BRANCH, "--json", "state", "-q", ".state"], check=False).stdout.strip()
        if state == "OPEN":
            run(["gh", "pr", "edit", BRANCH, "--title", title, "--body-file", str(JOB / "pr-body.md")])
        else:
            run(["gh", "pr", "create", "--base", "main", "--head", BRANCH, "--title", title, "--body-file", str(JOB / "pr-body.md")])
        log(f"PR을 올렸습니다: {title}")
        return 0
    except Exception as e:  # noqa: BLE001
        notify_failure(str(e), a.dry_run)
        return 1


if __name__ == "__main__":
    sys.exit(main())
