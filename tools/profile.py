"""내 프로필 — 해마다 다시 말하지 않아도 되는 사실(업종코드·과세유형·개업일 등)을 이 PC에만 저장한다.

    python tools/profile.py                                   # 저장된 프로필 보기
    python tools/profile.py set 업종코드=940909 과세유형=간이 개업일=2026-03-02
    python tools/profile.py unset 과세유형                     # 한 항목 지우기
    python tools/profile.py clear                              # 전부 지우기

파일은 data/profile.json 이다 (data/ 는 Git 제외 — 저장소에 올라가지 않고 밖으로 보내지 않는다).
정해진 항목만 저장한다. 주민등록번호·사업자등록번호·계좌번호·비밀번호는 저장하지 않으며, 그렇게 보이는 값은 거절한다.
귀속연도·수입·경비처럼 질문마다 달라지는 값도 저장하지 않는다 — 그것은 매번 확인한다.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

# 항목 → (허용 값 또는 None, 설명)
FIELDS: dict[str, tuple[tuple[str, ...] | None, str]] = {
    "사업형태": (("프리랜서", "개인사업자", "창업준비"), "프리랜서(3.3% 원천징수) / 개인사업자(사업자등록) / 창업준비"),
    "업종코드": (None, "국세청 업종코드 6자리 (모르면 python tools/industry.py <키워드>)"),
    "과세유형": (("일반", "간이", "면세", "미등록"), "부가가치세 과세유형"),
    "개업일": (None, "사업 개시일 YYYY-MM-DD (사업자등록증의 개업연월일)"),
    "장부": (("간편장부", "복식부기", "없음"), "쓰는 장부 — 없음이면 경비율(추계) 신고"),
    "근로소득": (("있음", "없음"), "직장 급여가 함께 있는지 (겸업)"),
    "사업장": (None, "사업장 시·군·구·읍면동까지 (창업 감면 지역 판정용 — 상세 주소는 적지 않는다)"),
    "출생연도": (None, "네 자리 연도 (청년 창업 감면 나이 판정용 — 생년월일 전체는 적지 않는다)"),
    "메모": (None, "그 밖에 매번 말하기 번거로운 사실 한 줄"),
}
# 해가 바뀌면 달라질 수 있는 항목 — 저장한 해와 올해가 다르면 다시 확인하라고 표시한다
YEARLY = ("과세유형", "장부", "근로소득", "사업형태")
SENSITIVE = (
    (re.compile(r"\d{6}\s*-?\s*[1-8]\d{6}"), "주민등록번호"),
    (re.compile(r"\d{3}\s*-\s*\d{2}\s*-\s*\d{5}"), "사업자등록번호"),
    (re.compile(r"\d{9,}"), "긴 숫자(사업자등록번호·계좌번호·전화번호 등)"),
    (re.compile(r"\d{2,6}-\d{2,6}-\d{2,8}"), "계좌번호·전화번호"),
    (re.compile(r"비밀번호|패스워드|password", re.I), "비밀번호"),
)


def path() -> Path:
    return Path(os.environ.get("TAX_AGENT_PROFILE") or ROOT / "data" / "profile.json")


def load() -> dict:
    """저장된 프로필 {항목: {"값":…, "저장일":…}}. 없거나 읽을 수 없으면 빈 dict."""
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if k in FIELDS and isinstance(v, dict) and "값" in v}
    except (OSError, ValueError, AttributeError):
        return {}


def _industry_name(code: str) -> str | None:
    files = sorted((ROOT / "reference" / "expense-rates").glob("*/경비율.csv"))
    if not files:
        return None
    for r in csv.DictReader(io.StringIO(files[-1].read_text(encoding="utf-8"))):
        if r["업종코드"] == code:
            return f"{r['고시업종명']} ({files[-1].parent.name}년 귀속 고시)"
    return ""


def check(key: str, val: str) -> tuple[str, str | None]:
    """값을 검사해 (정리한 값, 덧붙일 설명)을 돌려준다. 받을 수 없으면 SystemExit."""
    if key not in FIELDS:
        raise SystemExit(f"'{key}' 항목은 저장하지 않습니다. 저장할 수 있는 항목: {', '.join(FIELDS)}")
    val = val.strip()
    if not val:
        raise SystemExit(f"{key}: 값이 비어 있습니다. 지우려면 `profile.py unset {key}`.")
    allowed, _ = FIELDS[key]
    note = None
    if key == "개업일":
        try:
            val = dt.date.fromisoformat(val).isoformat()
        except ValueError:
            raise SystemExit(f"개업일 {val}: YYYY-MM-DD 형식으로 적어 주세요 (예: 2026-03-02).")
        return val, note
    if key == "업종코드":
        if not re.fullmatch(r"\d{6}", val):
            raise SystemExit(f"업종코드 {val}: 숫자 6자리입니다. 모르면 `python tools/industry.py <키워드>`로 찾습니다.")
        name = _industry_name(val)
        if name == "":
            raise SystemExit(f"업종코드 {val}: 저장된 가장 최근 경비율 고시에 없는 코드입니다. `python tools/industry.py {val}`로 가까운 코드를 확인하세요.")
        return val, name
    if key == "출생연도":
        if not re.fullmatch(r"(19|20)\d{2}", val) or int(val) > dt.date.today().year:
            raise SystemExit(f"출생연도 {val}: 네 자리 연도만 적습니다 (예: 1995). 생년월일 전체는 저장하지 않습니다.")
        return val, note
    for pat, what in SENSITIVE:
        if pat.search(val):
            raise SystemExit(f"{key}: {what}처럼 보이는 값은 저장하지 않습니다. 계산에 필요하지 않습니다.")
    if allowed and val not in allowed:
        raise SystemExit(f"{key} {val}: {' / '.join(allowed)} 중 하나로 적어 주세요.")
    if len(val) > 80:
        raise SystemExit(f"{key}: 80자 이내로 적어 주세요.")
    return val, note


def save(d: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def show(d: dict) -> str:
    if not d:
        return ("저장된 프로필이 없습니다.\n"
                "저장 예: python tools/profile.py set 업종코드=940909 과세유형=간이 개업일=2026-03-02\n"
                "저장할 수 있는 항목:\n" + "\n".join(f"- {k}: {desc}" for k, (_, desc) in FIELDS.items()))
    this_year = dt.date.today().year
    out = ["### 저장된 프로필 (이 PC의 data/profile.json — Git 제외)", "", "| 항목 | 값 | 저장일 | 비고 |", "|---|---|---|---|"]
    for k in FIELDS:
        if k not in d:
            continue
        v = d[k]
        saved = str(v.get("저장일", ""))
        note = v.get("설명") or ""
        if k in YEARLY and saved[:4].isdigit() and int(saved[:4]) != this_year:
            note = (note + " · " if note else "") + f"⚠️ {saved[:4]}년에 저장 — 해마다 바뀔 수 있으니 지금도 맞는지 확인"
        out.append(f"| {k} | {v['값']} | {saved} | {note} |")
    missing = [k for k in FIELDS if k not in d and k != "메모"]
    out += ["",
            "- 저장된 값은 **사용자가 그때 말한 사실**이다. 답에 쓸 때는 \"저장된 프로필 기준\"이라고 밝히고, 질문 내용과 다르면 질문이 우선이며 무엇이 달라졌는지 되묻는다.",
            "- 귀속연도·거래일·수입·경비는 저장하지 않는다 — 매번 확인한다.",
            "- 과세유형·장부 의무는 전년도 수입에 따라 해마다 달라질 수 있다 (간이과세 판정: 부가가치세법 제61조·제62조, 장부 의무: `calc.py duty`)."]
    if missing:
        out.append(f"- 아직 없는 항목: {', '.join(missing)}")
    return "\n".join(out)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    argv = sys.argv[1:]
    import officelog
    officelog.tool("profile", argv)
    cmd = argv[0] if argv else "show"
    if cmd in ("-h", "--help"):
        print(__doc__)
        return
    d = load()
    if cmd == "show":
        print(show(d))
    elif cmd == "set":
        if len(argv) < 2:
            raise SystemExit("저장할 값을 `항목=값` 으로 적어 주세요. 예: profile.py set 업종코드=940909 과세유형=간이")
        new = {}
        for item in argv[1:]:
            if "=" not in item:
                raise SystemExit(f"'{item}': `항목=값` 형식이 아닙니다.")
            k, v = item.split("=", 1)
            k = k.strip()
            val, note = check(k, v)
            new[k] = {"값": val, "저장일": dt.date.today().isoformat(), **({"설명": note} if note else {})}
        d.update(new)   # 하나라도 틀리면 위에서 멈추므로 일부만 저장되는 일은 없다
        save(d)
        print(f"저장했습니다: {', '.join(new)}\n")
        print(show(d))
    elif cmd == "unset":
        gone = [k for k in argv[1:] if d.pop(k, None) is not None]
        if not gone:
            raise SystemExit("지울 항목이 저장되어 있지 않습니다: " + ", ".join(argv[1:] or ["(항목 없음)"]))
        save(d)
        print(f"지웠습니다: {', '.join(gone)}\n")
        print(show(d))
    elif cmd == "clear":
        try:
            path().unlink()
            print("프로필을 모두 지웠습니다.")
        except FileNotFoundError:
            print("저장된 프로필이 없습니다.")
    else:
        raise SystemExit(f"알 수 없는 명령 '{cmd}'. show / set / unset / clear 중 하나입니다.")


if __name__ == "__main__":
    main()
