"""한 번의 명령으로 답변 문서를 만든다: 시점·규칙 상태 → 계산 → 근거 조문 원문(시행판 표시) → 기한 → 확인 필요.

calc.py 와 같은 하위 명령·옵션을 받는다. 예:
    python tools/report.py income --year 2025 --revenue 60000000 --method 장부 --expenses 20000000 --withheld 60000000
    python tools/report.py other-income --year 2025 --paid 3000000 --base 40000000
    python tools/report.py health-insurance --year 2025 --business-income 30000000   # 건강보험료 소득분 추정
    python tools/report.py income ... --out output/답변.md     # 파일로 저장 (output/ 은 Git 제외)

조문 인용은 규칙 파일의 법령버전(그 귀속연도 기준일에 시행 중이던 판)에서 가져온다. 잠정 규칙이면 그 사실을 맨 위에 적는다.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import calc  # noqa: E402
import deadlines as DL  # noqa: E402
from law import article as law_article, in_force  # noqa: E402
from taxcalc.common import rules  # noqa: E402
from taxcalc import penalties  # noqa: E402


def _rolled(d):
    """직접 넣은 법정신고기한이 토요일·공휴일이면 다음 날 (국세기본법 제5조①)."""
    if not d:
        return d
    return penalties.roll_off_day(d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d)))

LAWS = ("지방세특례제한법", "지방세법", "국세기본법", "소득세법", "부가가치세법", "조세특례제한법", "중소기업기본법", "국민건강보험법", "노인장기요양보험법")
MARKS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮"


def citations(basis: str):
    """'소득세법 제55조①, 시행령 제143조④2호' → [('소득세법','55조','①',''), ('소득세법 시행령','143조','④','2')]"""
    law, kind = None, ""
    stack: list[tuple] = []
    basis = re.sub(r"부칙\s*(?:\([^)]*\))?[^():;,]*", "", basis)  # '부칙 제36127호 제25조', '부칙(법률 제21212호) 제3조'는 본문 조문이 아니다
    for m in re.finditer(r"([()])|([가-힣]+법)(?=\s*(?:시행령|시행규칙)?\s*제\d)|(고용보험 및 산업재해보상보험의 보험료징수 등에 관한 법률|지방세특례제한법|지방세법|국세기본법|소득세법|부가가치세법|조세특례제한법|조특법|중소기업기본법|국민건강보험법|노인장기요양보험법)"
                         r"|(시행령|시행규칙)|(부칙\s*)?제(\d+조(?:의\d+)?)([①-⑮](?:[·ㆍ]?[①-⑮])*)?(?:(\d+)호)?((?:[·ㆍ](?:\d+호|[①-⑮](?:\d+호)?))*)", basis):
        if m.group(1) == "(":       # 괄호 안에서 다른 법령을 가리켜도 괄호가 닫히면 원래 법령으로 돌아온다
            stack.append((law, kind))
        elif m.group(1) == ")":
            if stack:
                law, kind = stack.pop()
        elif m.group(2) or m.group(3):  # 법령명 (목록에 없는 법령도 이름을 바꿔 준다 — 앞 법령의 조문으로 읽지 않게)
            name = m.group(2) or m.group(3)
            law, kind = ("조세특례제한법" if name == "조특법" else name), ""
        elif m.group(4):
            kind = " " + m.group(4)
        elif law and not m.group(5):  # '부칙 제25조'는 본문 조문이 아니다
            marks = re.findall(r"[①-⑮]", m.group(7) or "") or [""]
            for k, mk in enumerate(marks):   # '④⑤'·'①·③' — 항마다 (호는 마지막 항에 붙는다)
                yield law + kind, m.group(6), mk, (m.group(8) or "") if k == len(marks) - 1 else ""
            cur = marks[-1]
            for mk, ho in re.findall(r"([①-⑮])?(?:(\d+)호)?", m.group(9) or ""):   # '⑤1호·2호', '④1호·⑦'
                if mk or ho:
                    cur = mk or cur
                    yield law + kind, m.group(6), cur, ho


def paragraph(text: str, mark: str) -> str:
    i = text.find(mark)
    if i < 0:
        return text
    nxt = [text.find(c, i + 1) for c in MARKS[MARKS.index(mark) + 1:]]
    nxt = [x for x in nxt if x > 0]
    return text[i:min(nxt)] if nxt else text[i:]


def pick_item(text: str, no: str) -> str:
    """항 본문에서 '2. …' 호만 뽑는다 (머리말 한 줄 + 그 호). 못 찾으면 그대로."""
    lines = [x for x in text.splitlines() if x.strip()]
    start = next((i for i, x in enumerate(lines) if x.startswith(f"{no}. ")), None)
    if start is None:
        return text
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"\d+(의\d+)?\. ", lines[i])), len(lines))
    head = lines[0] if start > 0 else ""
    return "\n".join(([head, "(…)"] if start > 1 else [head] if head else []) + lines[start:end])


def excerpt(text: str, limit: int = 1200) -> str:
    text = re.sub(r"\n{2,}", "\n", text.strip())
    if len(text) <= limit:
        return text
    cut = limit
    fences = [mm.start() for mm in re.finditer("```", text)]
    cut = next((f for f in fences if f < cut < f + 3), cut)   # 상자 기호 중간에서 자르지 않는다
    opened = [f for f in fences if f < cut]
    if len(opened) % 2:   # 표·산식 상자 중간이면 그 상자 끝까지
        end = next((f for f in fences if f >= cut), None)
        cut = end + 3 if end is not None else len(text)
    return text[:cut].rstrip() + ("" if cut >= len(text) else " …(이하 생략)")


def deadline_rows(year: int, cmd: str, period=None) -> list[dict]:
    keys = {"income": ("종합소득세", "개인지방소득세"), "other-income": ("종합소득세",),
            "vat-general": ("부가가치세",), "vat-simple": ("간이과세자",), "rent-deposit": ("종합소득세", "부가가치세"),
            "vat-prepay": ("부가가치세", "간이과세자")}.get(cmd)
    if not keys:   # 건강보험료, 가산세(기한은 입력값) 등 기한표를 붙이지 않는 계산
        return []
    try:
        rows = DL.deadlines(year)
    except Exception:  # noqa: BLE001
        return []
    rows = [r for r in rows if any(k in r["이름"] for k in keys)]
    if cmd == "vat-general" and isinstance(period, dt.date):   # 폐업 확정신고
        nm = dt.date(period.year + (period.month == 12), period.month % 12 + 1, 25)
        day, why = DL.extend(nm, DL.rules(nm.year if (DL.ROOT / 'reference' / 'rules' / f'{nm.year}.json').exists() else year)["공휴일"], {})
        return [{"이름": f"부가가치세 폐업 확정신고·납부 (폐업일 {period})", "법정": nm, "기한": day, "연장사유": why,
                 "근거": "부가가치세법 제49조①, 제5조③ (폐업일이 속한 달의 다음 달 25일)", "확인": None, "주의": None}]
    if cmd == "vat-general" and period in (1, 2):   # 묻는 과세기간의 예정·확정만
        rows = [r for r in rows if f"{period}기" in r["이름"]]
    if cmd == "vat-simple" and period == "until-june":   # 7.1. 일반 전환되는 해: 간이 과세기간 1.1.~6.30. → 7.25. 신고
        legal = dt.date(year, 7, 25)
        H, cache = DL.rules(year)["공휴일"], {}
        day, why = DL.extend(legal, H, cache)
        rows = [{"이름": "간이과세자 신고 (7.1. 일반과세자 전환 — 과세기간 1.1.~6.30.)", "법정": legal, "기한": day, "연장사유": why,
                 "근거": "부가가치세법 제67조①, 제5조④2호", "확인": None, "주의": None}]
    if cmd == "other-income":   # 기타소득만 있는 사람: 확정신고만 해당 (중간예납은 사업소득자, 성실신고확인은 사업자)
        rows = [r for r in rows if "확정신고" in r["이름"] and "성실" not in r["이름"]]
    return rows


def build(a) -> str:
    r = calc.run(a)
    import officelog
    officelog.result(r, a.cmd, getattr(a, "year", None))   # 사무실 화면이 켜져 있을 때만 기록
    today = dt.date.today().isoformat()
    out = [f"# {r.제목}", ""]
    health = a.cmd in ("health-insurance", "dependent-check")
    if health:
        # 건강보험 규칙의 연도는 부과연도다: 소득 귀속연도 다음 해(11~12월분)의 규칙에서 조문 판을 가져온다
        from taxcalc.health_insurance import source_year
        rule_year = source_year(a.year + 1)
        R = rules(rule_year)
        out.append(f"> 작성일 {today} · {a.year}년 귀속 소득 → {a.year + 1}년 11월 ~ {a.year + 2}년 10월 부과분 · 조문은 {rule_year}년 부과분 규칙의 시행판"
                   + (" (그 뒤 부과분의 보험료율은 아직 정해지지 않았으면 추정으로 표시)" if rule_year != a.year + 2 else ""))
        out.append(("> 이 문서는 소득분과 입력한 재산분으로 계산한 추정이다. 세대 합산·대출 공제·경감은 들어 있지 않으며, 정확한 금액은 국민건강보험공단에서 확인한다."
                    if getattr(a, "type", "") == "지역" and (getattr(a, "property_base", None) or getattr(a, "lease_eval", 0)) else
                    "> 이 문서는 소득분만 계산한 추정이다. 재산 보험료·세대 합산은 들어 있지 않으며, 정확한 금액은 국민건강보험공단에서 확인한다.") if a.cmd == "health-insurance"
                   else "> 이 문서는 입력값에 따른 추정이다. 피부양자 자격의 취득·상실은 국민건강보험공단이 확인한다.")
        if R.get("상태") == "잠정":
            out.append(f"> {rule_year}년 부과분 규칙은 **잠정**이다 (기준일 {R.get('기준일')} 현재 시행 법령·고시).")
    else:
        if not hasattr(a, "year"):  # 폐업 잔존재화: 폐업일이 속한 연도의 규칙 / 전환 재고: 전환일이 속한 연도
            when = getattr(a, "closed", None) or getattr(a, "changed", None)
            if not when and getattr(a, "month", None):   # 직원 4대보험: 부과월이 속한 연도의 규칙
                when = f"{a.month}-01"
            if not when:
                raise SystemExit(f"report.py 는 '{a.cmd}' 문서를 만들 연도를 정하지 못했습니다 — calc.py {a.cmd} 로 계산하세요.")
            a.year = (when if isinstance(when, dt.date) else dt.date.fromisoformat(str(when))).year
        rule_year = a.year
        R = rules(a.year)
        if a.cmd == "social-insurance":
            out.append(f"> 작성일 {today} · {a.month} 부과분 · 조문은 {a.year}년 규칙의 시행판" + (f" (기준일 {R.get('기준일')} 현재)" if R.get("상태") == "잠정" else ""))
            out.append("> 이 문서는 추정 계산이다. 가입 대상 판정·끝수 처리·정산·지원금은 들어 있지 않으며, 정확한 금액은 국민건강보험공단·국민연금공단·근로복지공단 고지서로 확인한다.")
        else:
            notice_only = a.cmd == "penalty" and getattr(a, "type", "") == "고지미납"
            out.append(f"> 작성일 {today} · {a.year}년 귀속 규칙" + (" (고지 세액의 납부지연가산세 — 납부기한에 시행 중인 법 기준)" if notice_only else f" **{R.get('상태', '확정')}**")
                       + (f" (기준일 {R.get('기준일')} 현재 시행 법령 — 과세기간이 끝난 뒤 확정 법령{'·경비율 고시' if a.cmd in ('income', 'duty') else '으'}로 다시 확인)" if R.get("상태") == "잠정" and not notice_only else "" if notice_only else " (과세기간 종료일 시행 법령 기준)"))
        if a.cmd == "penalty":
            out.append(f"> 가산세는 {'고지 납부기한' if getattr(a, 'type', '') == '고지미납' and a.deadline == getattr(a, 'notice_due', None) else '법정신고기한'}({_rolled(a.deadline)})에 시행 중이던 법을 따른다 (국세기본법 제21조②11호) — 아래 조문은 그날의 시행판이다. 다만 기한 후·수정신고 감면(제48조②)은 신고일, 경과규정(부칙)이 있는 조문은 그 규정에 따른 판을 인용한다.")
        if a.cmd != "social-insurance":
            out.append("> 이 문서는 추정 계산이며 세무사 자문을 대체하지 않는다. 신고 전 홈택스 모의계산 또는 세무사 확인을 권장한다.")
    out += ["", "## 1. 계산", "", r.markdown().split("\n", 1)[1].strip()]

    # 근거 조문 원문
    seen, cites = set(), []
    for s in r.steps:
        for law, no, mark, ho in citations(s.근거):
            if (law, no, mark, ho) not in seen:
                seen.add((law, no, mark, ho))
                cites.append((law, no, mark, ho))
    # 항목별 법령버전(신고일 기준 규정 등)은 그 항목이 인용한 조문에만 적용
    overrides = {}
    for item in R.values():
        if isinstance(item, dict) and "법령버전" in item and isinstance(item.get("근거"), str):
            for law, no, mark, _ in citations(item["근거"]):
                if law in item["법령버전"]:   # 항까지 맞춘다 — 같은 조의 다른 항(예: 조특령 제104조의5① 소득세 / ③ 부가세)은 기준일이 다르다
                    overrides[(law, no, mark)] = item["법령버전"][law]
    out += ["", "## 2. 근거 조문 (계산에 쓴 판)", ""]
    for law, no, mark, ho in cites:
        same = {v for (l2, n2, _), v in overrides.items() if (l2, n2) == (law, no)}
        ver = (overrides.get((law, no, mark)) or overrides.get((law, no, ""))
               or (same.pop() if not mark and len(same) == 1 else None) or R["법령버전"].get(law))
        if a.cmd == "penalty" and law.startswith("국세기본법"):  # 가산세: 법정신고기한 시행판
            on = _rolled(a.deadline)
            paid = getattr(a, "paid", None) or today
            if no == "47조의4" and law == "국세기본법" and str(a.deadline) < "2026-07-01" <= str(paid) and not getattr(a, "notice_due", None):
                on = "2026-07-01"   # 기한은 개정 전이지만 계산은 개정 문언(2026.7.1. 시행, 부칙 제3조)을 썼다 — 그 판을 보인다
            if no == "48조" and law == "국세기본법" and getattr(a, "filed", None):
                on = a.filed   # 감면(제48조②)은 신고일의 시행판 (rules 적용시점: 수정신고 감면 = 신고일)
            hit = in_force(law, str(on))
            ver = hit[1] if hit else ver
        elif (getattr(a, "late_filing", False) or getattr(a, "amend_original", None) is not None or getattr(a, "amend_original_due", None) is not None)                 and law == "국세기본법" and no == "47조의4" and str(getattr(a, "paid", None) or getattr(a, "filed", None) or today) >= "2026-07-01":
            hit = in_force(law, "2026-07-01")   # 기한 후·수정신고의 납부지연가산세는 2026.7.1. 시행 개정 문언으로 계산했다 (부칙 제3조)
            ver = hit[1] if hit else ver
        elif law == "국세기본법" and r.values.get("법정신고기한") and (no.startswith("47조") or no == "48조"):
            # 기한 후·수정신고 가산세는 법정신고기한(제21조②11호), 감면(제48조②)은 신고일의 시행판
            hit = in_force(law, str(r.values["신고일"] if no == "48조" else r.values["법정신고기한"]))
            ver = hit[1] if hit else ver
        if not ver:
            out.append(f"- **{law} 제{no}{mark}** — 저장된 법령 버전 없음 (확인 필요)")
            continue
        t = law_article(law, ver, no)
        if not t:
            out.append(f"- **{law} 제{no}{mark}** ({ver} 시행판) — 조문을 찾지 못함 (확인 필요)")
            continue
        body = t.split("\n", 1)[1] if "\n" in t else t
        head = t.split("\n", 1)[0].replace("### ", "")
        if mark:
            body = paragraph(body, mark)
        if ho:
            body = pick_item(body, ho)
        out += [f"### {law} {head}{mark}{ho + '호' if ho else ''}  <sub>{ver[:10]} 시행판 (공포 {ver[11:]})</sub>", "", "```text", "\n".join(x for x in excerpt(body).splitlines() if x.strip() not in ("```", "```text")), "```", ""]   # 조문 안의 표 울타리는 겹치지 않게 뺀다

    # 기한
    rows = deadline_rows(a.year, a.cmd, getattr(a, "closed_on", None) or getattr(a, "period", None) or ("until-june" if getattr(a, "until_june", False) else None))
    sec = 3
    now, passed_note = dt.date.today(), ""
    if rows:
        out += [f"## {sec}. 신고·납부 기한 (휴일 연장 적용)", "", "| 항목 | 기한 | 법정 | 근거 |", "|---|---|---|---|"]
        for d in sorted(rows, key=lambda x: x["기한"]):
            out.append(f"| {d['이름']} | **{d['기한']:%Y-%m-%d}({DL.WEEK[d['기한'].weekday()]})**{' (지남)' if d['기한'] < now else ''} | {d['법정']:%m.%d.} | {d['근거']} |")
        chk = [f"- {d['이름']}: {d['확인']}" for d in rows if d.get("확인")]
        out += chk + [""]
        sec += 1
        if a.cmd == "vat-general" and any("예정신고" in d["이름"] for d in rows):
            out += ["- 예정신고 행: 개인 일반과세자는 예정신고 대신 세무서가 직전 과세기간 납부세액의 50%를 고지해 걷는 것이 원칙이다(부가가치세법 제48조③). "
                    "예정신고는 휴업·사업부진·조기환급 등으로 선택한 경우만 — 고지서를 받아 냈으면 그 금액을 `--prepaid`로 넣는다. 예정신고 기한이 지났다고 무신고가 되는 것은 아니다.", ""]
        notice = ("중간예납", "고지", "예정부과")   # 세무서가 고지해 걷는 것 — 기한이 지나도 기한 후 신고 대상이 아니다
        past = [d for d in rows if d["기한"] < now and not (a.cmd == "vat-general" and "예정신고" in d["이름"]) and not any(k in d["이름"] for k in notice)]
        if past and not (getattr(a, "late_filing", False) or getattr(a, "amend_original", None) is not None or getattr(a, "amend_original_due", None) is not None):
            passed_note = (f"작성일({now:%Y-%m-%d}) 기준으로 이미 지난 기한이 있다 ({', '.join(sorted({f'{d['기한']:%Y-%m-%d}' for d in past}))}). "
                           "기한 안에 신고·납부했는지 확인하고, 하지 않았다면 기한 후 신고(국세기본법 제45조의3)와 가산세(`penalty`)를 따로 계산한다.")
            if isinstance(r.values.get("납부세액"), int) and r.values["납부세액"] <= 0:
                passed_note += (" 이 계산은 추가로 낼 세액이 없는 경우(환급 또는 0)다 — 무신고가산세는 '무신고납부세액'에 곱하므로(국세기본법 제47조의2①) 낼 세액이 없으면 붙지 않고, "
                                "납부지연가산세도 없다. 환급은 기한 후 신고를 해야 받는다. 단 복식부기의무자는 수입금액 기준 가산세(같은 항)가 따로 있다.")

    # 확인 필요·주의
    warn = ([passed_note] if passed_note else []) + [w for w in r.warnings] + ([f"{a.year}년 귀속 규칙은 잠정이다."] if R.get("상태") == "잠정" and not health and not (a.cmd == "penalty" and getattr(a, "type", "") == "고지미납") and not any("잠정" in w for w in r.warnings) else [])
    if warn or r.notes:
        out += [f"## {sec}. 확인 필요 · 주의", ""]
        lines = [f"- ⚠️ {w}" for w in warn] + [f"- {n}" for n in r.notes]
        flag = re.compile(r"(?<![`A-Za-z0-9_-])(--[a-z][a-z0-9-]*)(?![A-Za-z0-9_`-])")   # 뒤의 한글 조사(로·를·에)는 허용
        has_flag = any(flag.search(x) for x in lines)
        tick = lambda x: "`".join(flag.sub(r"`\1`", s) if k % 2 == 0 else s for k, s in enumerate(x.split("`")))   # 이미 코드 표기 안은 그대로
        out += [tick(x) for x in lines]
        if has_flag:
            out.append("- `--…` 표기는 이 문서를 만든 계산 도구(`tools/calc.py`)의 입력 옵션이다 — 세무사·검토자는 '그 값을 넣어 다시 계산하면'으로 읽으면 된다.")
    out += ["", "---", f"자동 생성: `python tools/report.py {' '.join(sys.argv[1:]) if sys.argv[0].endswith('report.py') else '…'}` · 규칙 reference/rules/{rule_year}.json · 법령 reference/law/"]
    return "\n".join(out) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = calc.build_parser()
    ap.add_argument("--out", help="저장할 파일 경로 (예: output/답변.md)")
    ap.add_argument("--no-log", action="store_true", help="output/logs/ 에 자동 저장하지 않음")
    a = ap.parse_args(calc.hoist(sys.argv[1:], ("--json", "--no-log"), ("--out",)))
    doc = calc.checked(a, build)
    if not a.no_log:  # 답변 근거 추적용 — output/ 은 Git 제외
        logdir = ROOT / "output" / "logs"
        logdir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        (logdir / f"{stamp}_{a.cmd}.md").write_text(doc, encoding="utf-8", newline="\n")
    if a.out:
        p = Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(doc, encoding="utf-8", newline="\n")
        print(f"✓ {p}")
    else:
        print(doc)


if __name__ == "__main__":
    main()
