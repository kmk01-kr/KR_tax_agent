"""사무실 화면(`python tools/office.py`)에 보일 진행 기록.

화면이 켜져 있을 때만 output/.office/events.jsonl 에 한 줄씩 남긴다 (output/ 은 Git 제외, 이 PC 밖으로 나가지 않는다).
화면이 꺼져 있으면 아무것도 쓰지 않고, 어떤 경우에도 도구 실행을 막지 않는다.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = Path(os.environ.get("TAX_AGENT_OFFICE_DIR") or ROOT / "output" / ".office")
EVENTS = DIR / "events.jsonl"
MARK = DIR / "on"          # office.py 가 5초마다 갱신 — 30초 넘게 멈춰 있으면 꺼진 것으로 본다



def on() -> bool:
    if os.environ.get("TAX_AGENT_OFFICE") == "0":   # 테스트처럼 화면에 보일 필요가 없는 실행
        return False
    try:
        return time.time() - MARK.stat().st_mtime < 30
    except OSError:
        return False


def emit(who: str, at: str, say: str, post: str | None = None, **extra) -> None:
    if not on():
        return
    try:
        e = {"t": time.time(), "who": who, "at": at, "say": _short(say, 60), **({"post": _short(post, 12)} if post else {}), **extra}
        with EVENTS.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _short(s: str, n: int) -> str:
    s = re.sub(r"[`*_|]", "", str(s)).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def tool(name: str, argv: list[str]) -> None:
    """계산기 밖의 도구(기한·법령·사례·업종)가 실행될 때 한 줄."""
    if not on():
        return
    args = " ".join(x for x in argv if x != "--no-log")
    first = argv[0] if argv else ""
    if name == "deadlines":
        emit("due", "due", f"기한 계산: {args}", post="기한표")
    elif name == "law" and first == "rule":
        emit("time", "cal", f"적용 시점 확인: {' '.join(argv[1:])}", post="시점")
    elif name == "law":
        emit("law", "law", f"조문 찾기: {' '.join(argv[1:]) or args}", post="조문")
    elif name in ("taxlaw", "search_cases"):
        emit("cases", "cases", f"{'사례 열람' if first == 'show' else '사례 검색'}: {' '.join(argv[1:])}", post="사례")
    elif name in ("industry", "relief_industry"):
        emit("intake", "desk", f"업종 확인: {args}")
    elif name == "profile":
        emit("intake", "desk", "저장된 프로필 확인" if first in ("", "show") else "프로필 저장")


def result(r, cmd: str, year: int | None = None) -> None:
    """계산 결과(taxcalc.common.Result)를 담당별 장면으로 나눠 남긴다."""
    if not on():
        return
    try:
        emit("intake", "desk", r.제목, kind="start")
        if year:
            prov = any("잠정" in w for w in r.warnings)
            emit("time", "cal", f"{year}년 기준" + (" · 잠정 규칙 (확정 전)" if prov else ""), post=f"{year}년")
        cites = list(dict.fromkeys(s.근거 for s in r.steps if s.근거 and "법" in s.근거))[:2]
        for i, c in enumerate(cites):
            emit("law", "law", c, post="근거 조문" if i == 0 else None)
        amounts = [s for s in r.steps if s.금액 is not None and not s.항목.startswith("──")]
        main = [x for x in amounts if re.match(r"[①-⑳]", x.항목)] or amounts   # 번호 붙은 큰 단계가 있으면 그것만
        picks = main if len(main) <= 4 else [main[0], *main[-3:]]
        key = r.main_key()   # 답변 표 위의 '한 줄 결론'과 같은 값
        final = r.values[key] if key else (amounts[-1].금액 if amounts else None)
        for s in picks:
            if s is not picks[-1] or s.금액 != final:   # 마지막 줄이 결과와 같으면 결과 장면으로만 보인다
                emit("calc", "calc", f"{s.항목} {s.금액:,}")
        if key:
            big = r.main_amount().replace(": ", " ")
        elif amounts:
            big = f"{_short(amounts[-1].항목, 22)} {amounts[-1].금액:,}원"
        else:
            big = "판정 결과는 답변을 보세요"
        n = len(set(r.warnings))
        emit("calc", "calc", big, post=big.rsplit(" ", 1)[-1], kind="result", big=big,
             sub=_short(r.제목, 90) + (f" · 확인할 사항 {n}건" if n else ""))
        emit("intake", "desk", "답변 준비 완료" + (f" — 확인할 사항 {n}건" if n else ""))
    except Exception:
        pass
