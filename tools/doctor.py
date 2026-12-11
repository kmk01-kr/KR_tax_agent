"""설치 점검: 몇 초 안에 '쓸 수 있는 상태인지'를 본다. python tools/doctor.py

전체 테스트(python -m unittest discover tests)는 규칙을 법령 원문과 다시 대조하는 것이고,
이 점검은 받은 폴더가 온전한지와 어느 연도까지 계산할 수 있는지만 본다. 실패 항목이 있으면 종료 코드 1.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

# 2025년 귀속(확정 규칙) 표본: 수입 4,000만·장부 경비 1,000만·전액 3.3% 원천징수 → README 예시와 같은 값
SAMPLE = "income --year 2025 --revenue 40000000 --method 장부 --expenses 10000000 --withheld 40000000"
SAMPLE_PAY = 1_745_000


def check() -> list[tuple[str, str, str]]:
    """(상태, 항목, 설명) 목록. 상태는 '정상'·'안내'·'문제'."""
    out: list[tuple[str, str, str]] = []
    try:
        cwd = Path.cwd().resolve()
    except OSError:
        cwd = ROOT
    if cwd != ROOT:
        # ZIP 을 풀면 같은 이름의 폴더가 한 겹 더 생긴다. 바깥 폴더에서 Claude 를 열면 CLAUDE.md·설정(.claude/settings.json)이 적용되지 않는다
        out.append(("문제", "연 폴더", f"Claude를 연 폴더({cwd})가 이 도구의 폴더가 아닙니다. Claude를 끝내고 `{ROOT}` 폴더에서 다시 여세요 — 그래야 지침·사무실 화면·도구 허용 설정이 적용됩니다"))
    v = sys.version_info
    out.append(("정상" if v >= (3, 10) else "문제", "Python", f"{v.major}.{v.minor}.{v.micro}" + ("" if v >= (3, 10) else " — 3.10 이상이 필요합니다")))

    years: dict[int, str] = {}
    for p in sorted((ROOT / "reference" / "rules").glob("[0-9]*.json")):
        try:
            years[int(p.stem)] = json.loads(p.read_text(encoding="utf-8")).get("상태", "확정")
        except (ValueError, OSError) as e:
            out.append(("문제", "계산 규칙", f"{p.name} 을 읽지 못했습니다 ({e})"))
    if years:
        out.append(("정상", "계산 규칙", ", ".join(f"{y}({s})" for y, s in years.items()) + " — 잠정은 과세기간이 끝나기 전이라 달라질 수 있습니다"))
    else:
        out.append(("문제", "계산 규칙", "reference/rules/ 에 규칙 파일이 없습니다 — 폴더를 다시 받으세요"))

    rates = sorted(int(p.parent.name) for p in (ROOT / "reference" / "expense-rates").glob("[0-9]*/경비율.csv"))
    if rates:
        out.append(("정상", "경비율 고시", f"{rates[0]}~{rates[-1]}년 귀속 — 그 뒤 연도의 경비율 방식은 참고 추정만 합니다"))
    else:
        out.append(("문제", "경비율 고시", "reference/expense-rates/ 에 고시 파일이 없습니다"))

    try:
        manifest = json.loads((ROOT / "reference" / "law" / "manifest.json").read_text(encoding="utf-8"))
        fetched = [v.get("fetched", "") for versions in manifest.values() for v in versions.values()]
        missing = [name for name in manifest if not (ROOT / "reference" / "law" / name.replace(" ", "")).is_dir()]
        if missing:
            out.append(("문제", "법령 원문", f"{len(missing)}개 법령 폴더가 없습니다 (예: {missing[0]}) — 압축이 다 풀렸는지 확인하세요"))
        else:
            out.append(("정상", "법령 원문", f"{len(manifest)}개 법령·고시, 마지막으로 받은 날 {max(fetched)}"))
    except (OSError, ValueError) as e:
        out.append(("문제", "법령 원문", f"reference/law/manifest.json 을 읽지 못했습니다 ({e})"))

    try:
        import calc
        r = calc.run(calc.build_parser().parse_args(SAMPLE.split()))
        got = r.values.get("납부세액")
        ok = got == SAMPLE_PAY
        out.append(("정상" if ok else "문제", "표본 계산", f"2025년 귀속 종합소득세 표본 {got:,}원" + ("" if ok else f" — {SAMPLE_PAY:,}원이어야 합니다. 파일이 바뀌었는지 확인하세요")))
    except SystemExit as e:
        out.append(("문제", "표본 계산", f"계산이 중단되었습니다: {e}"))
    except Exception as e:                                   # 점검 도구라 어떤 오류든 항목으로 보인다
        out.append(("문제", "표본 계산", f"{type(e).__name__}: {e}"))

    try:
        import lawapi
        has_key = bool(lawapi.oc())
    except Exception:
        has_key = False
    out.append(("안내", "법령 인증키", "있음 — 새 법령 받기·판례 검색 가능" if has_key
                else "없음 — 계산과 상담에는 필요 없습니다 (새 법령 받기·대법원 판례 검색에만 사용)"))
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = check()
    print("| 상태 | 항목 | 내용 |\n|---|---|---|")
    for s, k, d in rows:
        print(f"| {s} | {k} | {d} |")
    bad = [k for s, k, _ in rows if s == "문제"]
    print()
    print("문제 항목: " + ", ".join(bad) if bad else "쓸 수 있는 상태입니다. 규칙을 법령 원문과 다시 대조하려면 python -m unittest discover tests (1~2분).")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
