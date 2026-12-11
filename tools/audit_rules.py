"""규칙 파일이 인용한 조문이 뒤 버전(신고 시점 등)에서 바뀌었는지 점검한다.

rules/<연도>.json 의 값은 과세기간 종료일에 시행 중이던 법령(법령버전)과 대조된다. 그런데 신고·절차 규정
(예: 전자신고세액공제)은 부칙에 따라 **신고할 때의 법**이 적용될 수 있다. 이 도구는 규칙마다 '근거'에 적힌
조문을 찾아, 규칙의 법령버전과 그 뒤 버전(reference/law/ 에 있는 것)에서 조문 본문이 달라졌는지 보여준다.
개정일 표시·부처 명칭(기획재정부 → 재정경제부)만 바뀐 조문은 따로 모은다.
내용이 달라진 조문은 그 개정의 부칙 적용례를 사람이 확인해 규칙 항목에 기록한다 (reference/rules/README.md).

사용 예:
    python tools/audit_rules.py            # 가장 최근 규칙 연도
    python tools/audit_rules.py 2025 --diff
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW = ROOT / "reference" / "law"
TAG = r"<(?:개정|신설|삭제|전문개정)\s[^>]*>"
DATE = r"20\d\d\.\s*\d{1,2}\.\s*\d{1,2}"


def versions(name: str) -> list[str]:
    d = LAW / name.replace(" ", "")
    return sorted(p.stem for p in d.glob("*.md") if not p.stem.endswith(("_부칙", "_별표")))


def article_text(name: str, ver: str, no: str) -> str | None:
    text = (LAW / name.replace(" ", "") / f"{ver}.md").read_text(encoding="utf-8")
    m = re.search(rf"^### 제{re.escape(no)}(?:\(.*?\))?\s*$(.*?)(?=^##+ |\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else None


def citations(basis: str) -> list[tuple[str, str]]:
    """'소득세법 시행령 제143조④2호, 시행규칙 제67조' → [('소득세법 시행령','143조'), ('소득세법 시행규칙','67조')]"""
    out, law, kind = [], None, ""
    for m in re.finditer(r"(지방세특례제한법|소득세법|부가가치세법|조세특례제한법|조특법|국세기본법|지방세법|국민건강보험법|노인장기요양보험법)|(시행령|시행규칙)|(부칙\s*)?제(\d+조(?:의\d+)?)", basis):
        if m.group(1):
            law, kind = ("조세특례제한법" if m.group(1) == "조특법" else m.group(1)), ""
        elif m.group(2):
            kind = " " + m.group(2)
        elif law and not m.group(3):  # '부칙 제2조' 같은 부칙 인용은 건너뛴다
            out.append((law + kind, m.group(4)))
    return list(dict.fromkeys(out))


def walk(node, path=""):
    if isinstance(node, dict):
        if isinstance(node.get("근거"), str):
            yield path, node
        for k, v in node.items():
            yield from walk(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]")


def norm(text: str) -> str:
    """개정일 표시·부처 명칭 변경(기획재정부 → 재정경제부)·공백 차이를 지운다."""
    text = re.sub(TAG, "", text).replace("기획재정부", "재정경제부")
    text = re.sub(r"[┌┐└┘├┤┬┴┼─│━┿═╞╡╪]", "", text)   # 상자 표의 테두리 폭 차이는 내용이 아니다
    return re.sub(r"\s+", "", text)


IMG = "[표·산식 이미지"   # tools/fetch_law.py 가 텍스트 없는 표·산식 그림 자리에 남기는 표시
BLOCK = re.compile(r"^```text\n.*?^```$|^" + re.escape(IMG) + r"[^\n]*$", re.S | re.M)


def differs(a: str | None, b: str | None) -> bool:
    """두 판의 조문 내용이 다른가. 표(텍스트 표·그림 표시)는 자리별로 맞춰 보고, 한쪽이 그림 표시인 자리는
    대조할 수 없으므로 건너뛴다. 표 개수가 다르면 달라진 것으로 본다."""
    if a is None or b is None:
        return a is not b
    ta, tb = BLOCK.findall(a), BLOCK.findall(b)
    if norm(BLOCK.sub("", a)) != norm(BLOCK.sub("", b)) or len(ta) != len(tb):
        return True
    return any(norm(x) != norm(y) for x, y in zip(ta, tb) if IMG not in x and IMG not in y)


def carry(last: str, t: str) -> str:
    """다음 판과 비교할 기준: t 에서 그림 표시인 표 자리는 직전 기준(last)의 텍스트 표로 채운다.
    그림만 준 판을 건너뛰고 비교하되, 그 판의 표 밖 개정은 기준에 반영하기 위해서다."""
    tl, tt = BLOCK.findall(last), BLOCK.findall(t)
    if IMG not in t or len(tl) != len(tt):
        return t
    it = iter(tl)
    return BLOCK.sub(lambda mm: (lambda old: old if IMG in mm.group(0) else mm.group(0))(next(it)), t)


def dates(text: str) -> set[str]:
    return {re.sub(r"\s", "", d) for t in re.findall(TAG, text) for d in re.findall(DATE, t)}


def line_diff(base: str, new: str) -> list[str]:
    b = [ln for ln in base.splitlines() if ln.strip()]
    n = [ln for ln in new.splitlines() if ln.strip()]
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [norm(x) for x in b], [norm(x) for x in n]).get_opcodes():
        if tag != "equal":
            out += ["- " + x for x in b[i1:i2]] + ["+ " + x for x in n[j1:j2]]
    return out


def substantive_changes(R: dict, prev: dict | None = None) -> list[str]:
    """내용이 달라진 인용 조문의 '<법령> 제<조>@<버전>' 목록 (규칙 '개정점검'의 키 형식).
    prev(직전 연도 규칙)를 주면 직전 연도 법령버전 → 이번 연도 법령버전 사이의 변경, 아니면 법령버전 뒤 버전에서의 변경."""
    out, seen = [], set()
    for path, node in walk(R):
        pinned = {**R["법령버전"], **node.get("법령버전", {})}
        for name, no in citations(node["근거"]):
            if name not in pinned or (name, no, pinned[name]) in seen:
                continue
            seen.add((name, no, pinned[name]))
            base = article_text(name, pinned[name], no)
            if base is None:
                continue
            if prev is not None:
                top = prev.get(path.split(".")[0])
                pv = {**prev["법령버전"], **(top.get("법령버전", {}) if isinstance(top, dict) else {})}.get(name)
                bp = article_text(name, pv, no) if pv else None
                if bp is not None and differs(bp, base):
                    out.append(f"{name} 제{no}@{pinned[name]}")
                continue
            # 뒤 버전은 그 귀속연도의 신고가 끝나는 때(다음 해 6.30., 성실신고확인 기한)까지 시행된 판만 본다.
            # 그 뒤 판은 과세기간 종료일·신고일 어느 기준으로도 이 연도에 적용될 수 없다.
            cutoff = f"{R['귀속연도'] + 1}-06-30"
            for v in versions(name):
                if pinned[name] < v and v[:10] <= cutoff:
                    t = article_text(name, v, no)
                    if t is None or differs(t, base):
                        out.append(f"{name} 제{no}@{v}")
    return out


def prev_steps(R: dict, prev: dict) -> list[str]:
    """직전 연도 법령버전 → 이번 연도 법령버전 사이에 저장된 판을 차례로 보며, 인용 조문 내용이 바뀐 판마다
    '<법령> 제<조>@<그 판>' 을 낸다. 두 연도 판을 한 번에 비교하면 중간에 여러 번 개정된 것이 한 건으로 뭉개져,
    예전 개정의 기록이 뒤 개정을 가릴 수 있다 — 판 단위로 끊어야 개정마다 판단 기록을 요구할 수 있다."""
    out, seen = [], set()
    for path, node in walk(R):
        pinned = {**R["법령버전"], **node.get("법령버전", {})}
        top = prev.get(path.split(".")[0])
        pvs = {**prev["법령버전"], **(top.get("법령버전", {}) if isinstance(top, dict) else {})}
        for name, no in citations(node["근거"]):
            pv, cur = pvs.get(name), pinned.get(name)
            if not pv or not cur or pv >= cur or (name, no, pv, cur) in seen:
                continue
            seen.add((name, no, pv, cur))
            last = article_text(name, pv, no)
            if last is None:
                continue
            for v in versions(name):
                if pv < v <= cur:
                    t = article_text(name, v, no)
                    if t is None or differs(t, last):
                        out.append(f"{name} 제{no}@{v}")
                    if t is not None:
                        last = carry(last, t)
    return out


def review_notes(R: dict, key: str, prev: dict | None = None) -> list[str]:
    """'<법령> 제<조>@<버전>' 변경에 대한 개정점검 기록 — 이 연도 규칙, prev(직전 연도 규칙)를 주면 그 기록도 본다.
    직전 연도 판 → 이번 연도 판 사이의 개정은 대개 직전 연도 규칙의 뒤 버전 점검(신고기한까지)에서 같은 판 키로 판단했다."""
    return [f"[{D['귀속연도']}] {D['개정점검'][key]}" if D is not R else D["개정점검"][key]
            for D in (R, prev) if D is not None and key in D.get("개정점검", {})]


def unreviewed(R: dict, prev: dict | None = None) -> list[str]:
    """판단 기록이 없는 변경 (뒤 버전 변경, prev를 주면 직전 연도 판 → 이번 연도 판 사이의 판별 변경)."""
    todo = [k for k in substantive_changes(R) if not review_notes(R, k)]
    if prev is not None:
        todo += [k for k in prev_steps(R, prev) if not review_notes(R, k, prev)]
    return sorted(set(todo))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("year", nargs="?", type=int)
    ap.add_argument("--diff", action="store_true", help="내용이 달라진 줄을 보여준다")
    ap.add_argument("--prev", action="store_true", help="뒤 버전 대신 직전 연도 규칙의 법령버전과 비교한다 (새 연도 규칙 만들 때)")
    a = ap.parse_args()
    files = sorted((ROOT / "reference" / "rules").glob("*.json"))
    year = a.year or int(files[-1].stem)
    R = json.loads((ROOT / "reference" / "rules" / f"{year}.json").read_text(encoding="utf-8"))

    prev = None
    if a.prev:
        pp = ROOT / "reference" / "rules" / f"{year - 1}.json"
        if not pp.exists():
            raise SystemExit(f"직전 연도 규칙 {pp.name} 이 없습니다")
        prev = json.loads(pp.read_text(encoding="utf-8"))
    changed, cosmetic, missing, seen, same = [], [], [], set(), 0
    for path, node in walk(R):
        pinned = {**R["법령버전"], **node.get("법령버전", {})}
        for name, no in citations(node["근거"]):
            if name not in pinned:
                missing.append((path, name, no, "법령버전에 없음"))
                continue
            key = (name, no, pinned[name])
            if key in seen:
                continue
            seen.add(key)
            base = article_text(name, pinned[name], no)
            if base is None:
                missing.append((path, name, no, f"{pinned[name]}에 조문 없음"))
                continue
            if prev:  # 직전 연도 판 → 이번 연도 판
                top = prev.get(path.split(".")[0])
                pv = {**prev["법령버전"], **(top.get("법령버전", {}) if isinstance(top, dict) else {})}.get(name)
                last = article_text(name, pv, no) if pv and pv < pinned[name] else None
                diffs = []
                if last is not None:
                    base = last
                    for v in versions(name):  # 판마다 끊어서 본다 (prev_steps 와 같은 기준)
                        if pv < v <= pinned[name] and (t := article_text(name, v, no)) != last:
                            diffs.append((v, t, last))
                            if t is not None:
                                last = carry(last, t)
            else:
                cutoff = f"{year + 1}-06-30"
                diffs = [(v, t, base) for v in versions(name) if pinned[name] < v and v[:10] <= cutoff and (t := article_text(name, v, no)) != base]
            if not diffs:
                same += 1
            elif not any(differs(t, b) for _, t, b in diffs):
                cosmetic.append((path, name, no))
            else:
                changed.append((path, name, no, pinned[name], base, diffs))

    total = same + len(cosmetic) + len(changed)
    what = f"직전 연도({year - 1}) 규칙의 법령버전 대비" if prev else "뒤 버전에서"
    print(f"# {year}년 귀속 규칙 조문 점검 ({what}): 인용 조문 {total}개 — 내용이 달라진 것 {len(changed)}개, "
          f"개정일 표시·부처 명칭만 바뀐 것 {len(cosmetic)}개, 그대로 {same}개\n")
    for path, name, no, ver, base, diffs in changed:
        print(f"## {name} 제{no}  (규칙 {path}, 기준 {ver})")
        for v, t, base in diffs:
            if t is None:
                print(f"- {v}: 조문 없음")
                continue
            if not differs(t, base):
                print(f"- {v}: " + ("표를 그림으로만 준 판 — 표는 대조 불가, 나머지 같음" if IMG in t + base else "표시·명칭만 변경"))
                continue
            done = review_notes(R, f"{name} 제{no}@{v}", prev)
            print(f"- {v}: 새 개정일 {sorted(dates(t) - dates(base)) or '표시 없음'}")
            for note in done:
                print(f"  ✓ 점검: {note}")
            if not done:
                print("  ✗ 점검 기록 없음 — 부칙 적용례를 확인해 규칙의 '개정점검'에 적을 것")
            if a.diff:
                for ln in line_diff(base, t):
                    print("    " + ln[:500])
        print()
    if cosmetic:
        print("## 개정일 표시·부처 명칭만 바뀐 조문, 표를 그림으로만 준 판 (값 영향 없음 / 표는 대조 불가)")
        for path, name, no in cosmetic:
            print(f"- {name} 제{no} ({path})")
        print()
    if missing:
        print("## 대조하지 못한 인용")
        for path, name, no, why in missing:
            print(f"- {path}: {name} 제{no} ({why})")


if __name__ == "__main__":
    main()
