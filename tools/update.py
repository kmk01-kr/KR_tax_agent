"""법령 갱신 점검: 새 시행판이 나왔는지 확인하고, 받고, 규칙이 인용한 조문의 변경을 보고한다.

1. laws.txt 의 법령마다 API에서 오늘 시행 중인 판을 조회해 저장된 판(manifest.json)과 비교한다.
   앞으로 시행될 판(시행 예정)도 함께 알려 준다.
2. admrules.txt 의 행정규칙(훈령·고시)은 현행판의 발령번호·시행일을 비교한다.
3. `--fetch` 면 새 판을 받아 저장한다 (fetch_law.py 와 같은 방식).
4. 규칙 연도마다 tools/audit_rules.py 의 점검을 돌려, 판단이 기록되지 않은 조문 변경을 보고한다.
5. tools/watch_pages.py 로 국세청 안내 페이지(시행판이 없는 근거)가 바뀌었는지 본다 (--no-pages 로 건너뜀).
6. reference/law/update-log.md 에 한 줄 남긴다.

종료 코드: 새 판이 있거나 점검 기록이 없는 변경이 있으면 1 (예약 실행에서 알림용).

사용 예:
    python tools/update.py                # 확인만
    python tools/update.py --fetch        # 새 판 받기까지
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import lawapi  # noqa: E402
from audit_rules import unreviewed  # noqa: E402
from fetch_law import ADMRUL_FILE, LAWS_FILE, MANIFEST, admrul_current, admrul_entry, admrul_get, api_get, api_pick, save, save_admrul, ymd  # noqa: E402

LOG = ROOT / "reference" / "law" / "update-log.md"


def listfile(p: Path) -> list[str]:
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


def upcoming(name: str, today: str) -> list[dict]:
    """오늘 이후 시행 예정인 판 (공포됐지만 아직 시행 전)"""
    end = (dt.date.fromisoformat(ymd(today)) + dt.timedelta(days=400)).strftime("%Y%m%d")
    xml = lawapi.call("lawSearch", target="eflaw", query=name, display=50, page=1, efYd=f"{today}~{end}", sort="efasc")
    out = []
    for r in lawapi.items(xml, "law"):
        if lawapi.field(r, "법령명한글") == name and lawapi.field(r, "시행일자") > today:
            out.append({"efYd": lawapi.field(r, "시행일자"), "ancNo": lawapi.field(r, "공포번호"), "ancYd": lawapi.field(r, "공포일자")})
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fetch", action="store_true", help="새 판을 받아 저장한다")
    ap.add_argument("--no-admrul", action="store_true", help="행정규칙은 건너뛴다")
    ap.add_argument("--no-pages", action="store_true", help="국세청 안내 페이지 변경 점검(watch_pages.py)을 건너뛴다")
    a = ap.parse_args()
    if not lawapi.oc():
        raise SystemExit("LAW_OC 인증키가 필요합니다 (.env)")
    today = dt.date.today().strftime("%Y%m%d")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    new, soon, fetched = [], [], []

    print(f"# 법령 갱신 점검 {ymd(today)}\n")
    for name in listfile(LAWS_FILE):
        try:
            v = api_pick(name, today)
        except Exception as e:  # noqa: BLE001
            print(f"✗ {name}: 조회 실패 ({lawapi.scrub(str(e))})")
            continue
        stem = f"{ymd(v['efYd'])}_제{v['ancNo']}호"
        have = manifest.get(name, {})
        if stem in have:
            status = "= 최신"
        else:
            status = f"★ 새 판 {stem}"
            new.append((name, stem))
            if a.fetch:
                doc = api_get(name, today)
                save(doc, today, manifest)
                fetched.append((name, stem))
        up = upcoming(name, today)
        soon += [(name, u) for u in up]
        up_s = "  · 시행 예정: " + ", ".join(f"{ymd(u['efYd'])}(제{u['ancNo']}호)" for u in up) if up else ""
        print(f"{status:<40} {name}{up_s}")
        time.sleep(0.5)

    if not a.no_admrul:
        print()
        for line in listfile(ADMRUL_FILE):
            name, _ = admrul_entry(line)
            try:
                rows = admrul_current(line)
            except Exception as e:  # noqa: BLE001
                print(f"✗ {name}: 조회 실패 ({lawapi.scrub(str(e))})")
                continue
            if not rows:
                print(f"? {name}: 현행판을 찾지 못함")
                continue
            ef, no = ymd(lawapi.field(rows[0], "시행일자")), lawapi.field(rows[0], "발령번호")
            have = manifest.get(name, {})
            cur = [k for k, m in have.items() if m.get("efYd") == ef and str(m.get("ancNo")) == str(no)]
            if cur:
                print(f"{'= 최신':<40} {name}")
            else:
                print(f"{'★ 새 판 ' + ef + ' 제' + no + '호':<40} {name}")
                new.append((name, f"{ef}_제{no}호"))
                if a.fetch:
                    doc = admrul_get(line, today)
                    if doc:
                        save_admrul(doc, today, manifest)
                        fetched.append((name, f"{ef}_제{no}호"))
            time.sleep(0.5)
    if a.fetch and fetched:
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

    # 규칙 점검
    print("\n# 규칙이 인용한 조문의 변경 (판단 기록이 없는 것)")
    todo = []
    rules_dir = ROOT / "reference" / "rules"
    years = sorted(int(p.stem) for p in rules_dir.glob("*.json"))
    for y in years:
        R = json.loads((rules_dir / f"{y}.json").read_text(encoding="utf-8"))
        prev = json.loads((rules_dir / f"{y - 1}.json").read_text(encoding="utf-8")) if (rules_dir / f"{y - 1}.json").exists() else None
        miss = unreviewed(R, prev)
        todo += [(y, k) for k in miss]
        print(f"- {y}년 귀속 ({R.get('상태', '확정')}): " + (f"{len(miss)}개 → python tools/audit_rules.py {y} --diff" if miss else "없음"))
        for k in miss:
            print(f"    ✗ {k}")

    pages_changed = 0
    if not a.no_pages:
        import subprocess
        print()
        res = subprocess.run([sys.executable, str(ROOT / "tools" / "watch_pages.py")], capture_output=True, text=True, encoding="utf-8")
        print(res.stdout.rstrip())
        pages_changed = res.stdout.count("★ 바뀜")
    line = (f"| {ymd(today)} | 새 판 {len(new)}개" + (f" (받음 {len(fetched)})" if a.fetch else "") +
            f" | 시행 예정 {len(soon)}개 | 미점검 변경 {len(todo)}개 |" + (f" 안내 페이지 변경 {pages_changed}개 |" if pages_changed else ""))
    if not LOG.exists():
        LOG.write_text("# 법령 갱신 기록 (tools/update.py)\n\n| 날짜 | 새 시행판 | 시행 예정 | 규칙 미점검 변경 |\n|---|---|---|---|\n",
                       encoding="utf-8", newline="\n")
    LOG.write_text(LOG.read_text(encoding="utf-8") + line + "\n", encoding="utf-8", newline="\n")
    print(f"\n{line}")
    if new and not a.fetch:
        print("→ 새 판을 받으려면: python tools/update.py --fetch")
    if new or todo or pages_changed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
