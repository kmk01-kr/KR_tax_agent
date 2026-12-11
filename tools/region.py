"""수도권 권역 판정: 주소 → 과밀억제권역 / 성장관리권역 / 자연보전권역 / 수도권 아님 (수도권정비계획법 시행령 별표 1).

    python tools/region.py 수원시
    python tools/region.py 용인시 풍덕천동
    python tools/region.py 인천 강화군
    python tools/region.py 부산 해운대구
    python tools/region.py 경기 동두천시 --date 2026-11-01     # 창업일 기준 인구감소지역 고시 적용

창업중소기업 감면(조세특례제한법 제6조①)의 감면율은 창업 지역에 따라 다르다. 결과의 '--startup-area' 값을 calc.py income 에 그대로 넣는다.
수도권의 '인구감소지역'(행정안전부 고시, 지방자치분권 및 균형성장에 관한 특별법 제2조제12호)은 창업일(--date, 생략하면 오늘)에
시행 중이던 고시로 판정한다 — reference/regions/인구감소지역.md (고시 첨부 PDF 전사본).
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW = ROOT / "reference" / "law" / "수도권정비계획법시행령"
ZONES = ("과밀억제권역", "성장관리권역", "자연보전권역")
DECLINE = ROOT / "reference" / "regions" / "인구감소지역.md"


def decline_notices() -> list[tuple[dt.date, str, dict[str, list[str]]]]:
    """[(적용 시작일, 고시 번호, {시·도: [시·군·구]})] — 적용 시작일 오름차순. 인구활력+지역도 인구감소지역이다(고시 부칙 제3조)."""
    out, cur = [], None
    for line in DECLINE.read_text(encoding="utf-8").splitlines():
        m = re.match(r"## 고시 (제\d{4}-\d+호) \((.*)\)", line)
        if m:
            d = re.search(r"(\d{4})\. (\d{1,2})\. (\d{1,2})\.(?:부터 적용| 시행)", m.group(2))
            cur = (dt.date(int(d.group(1)), int(d.group(2)), int(d.group(3))), m.group(1), {})
            out.append(cur)
            continue
        m = re.match(r"\|\s*([가-힣]+)\((\d+)\)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|$", line)
        if m and cur:
            names = [x.strip() for x in (m.group(3) + "," + m.group(4)).split(",") if x.strip()]
            assert len(names) == int(m.group(2)), line
            cur[2][m.group(1)] = names
    return sorted(out)


def decline_on(on: dt.date) -> tuple[str, dict[str, list[str]]] | None:
    ok = [(no, t) for start, no, t in decline_notices() if start <= on]
    return ok[-1] if ok else None


def table() -> tuple[str, list[tuple[str, str, str]]]:
    """(별표 파일 이름, [(권역, 시·군 이름, 괄호 조건)]) — 별표 1의 세 칸을 이어 붙여 항목으로 나눈다."""
    f = sorted(p for p in LAW.glob("*_별표.md"))[-1]
    t = f.read_text(encoding="utf-8")
    s = t[t.index("[별표 1]"):]
    cols = ["", "", ""]
    for line in s.splitlines():
        if line.startswith("[별표 2]") or line.startswith("## [별표 2]"):
            break
        if line.startswith("│") and line.count("│") == 4:
            c = line.strip("│").split("│")
            for i in range(3):
                cols[i] += c[i].strip()
    out = []
    for zone, col in zip(ZONES, cols):
        body = col.replace(zone, "", 1)
        for item in re.split(r"\d{1,2}\.\s*(?=[가-힣])", body):
            item = item.strip()
            if not item:
                continue
            m = re.match(r"([가-힣]+?(?:특별시|광역시|시|군))\s*(?:중\s*)?(.*)$", item)
            if m:
                out.append((zone, m.group(1), m.group(2).strip("[]() ")))
    return f.name, out


SEOUL_GU = {"종로구", "용산구", "성동구", "광진구", "동대문구", "중랑구", "성북구", "강북구", "도봉구", "노원구", "은평구", "서대문구", "마포구",
            "양천구", "구로구", "금천구", "영등포구", "동작구", "관악구", "서초구", "강남구", "송파구", "강동구"}
INCHEON_GU = {"미추홀구", "연수구", "남동구", "부평구", "계양구"}
SHARED_GU = {"중구", "동구", "서구", "남구", "북구", "강서구"}  # 서울·인천과 다른 광역시에 같은 이름이 있는 구


def short(name: str) -> str:
    return re.sub(r"(특별시|광역시|시|군)$", "", name)


def judge(query: str, on: dt.date | None = None) -> dict:
    r = _judge(query)
    if r["권역"] not in ("성장관리권역", "자연보전권역"):
        return r
    on = on or dt.date.today()
    if on < dt.date(2026, 1, 1):
        r["설명"] += " 2025년 이전 창업분의 창업중소기업 감면율은 수도권 인구감소지역을 따로 구분하지 않습니다(과밀억제권역 밖 비율)."
        return r
    hit = decline_on(on)
    q = query.replace(" ", "")
    name = r.get("시군", "")
    if hit is None:
        r["설명"] += f" 창업일 {on} 이전의 인구감소지역 고시는 저장소에 없어 판정하지 않았습니다(확인 필요)."
        return r
    no, t = hit
    sido = "인천" if name.startswith("인천") or "인천" in q else "경기"
    names = t.get(sido, [])
    # 인천은 별표 1이 '인천광역시 중 …'으로 묶여 있어 질의의 군 이름으로, 경기는 판정된 시·군 이름으로 대조한다
    found = next((x for x in names if (short(x) in q if sido == "인천" else short(x) == short(name))), None)
    if found:
        r["startup_area"] = "수도권_인구감소지역"
        r["설명"] += (f" {sido} {found}은 수도권 인구감소지역입니다 (행정안전부 고시 {no}, 창업일 {on} 기준) — 2026년 이후 창업분 창업중소기업 감면은 "
                      "수도권 밖과 같은 비율입니다(조세특례제한법 제6조①). 2025년 이전 창업분은 이 구분 없이 과밀억제권역 밖 비율이 적용됩니다(계산기가 같은 값으로 처리).")
    else:
        r["설명"] += f" 수도권 인구감소지역(행정안전부 고시 {no}, 창업일 {on} 기준)이 아닙니다."
    return r


def _judge(query: str) -> dict:
    src, rows = table()
    q = query.replace(" ", "")
    words = query.split()
    if re.search(r"(부산|대구|광주광역|대전|울산|세종|강원|충북|충남|충청|전북|전남|전라|경북|경남|경상|제주)", q) and not re.search(r"(서울|인천|경기)", q):
        return {"권역": "수도권 아님", "startup_area": "수도권외", "근거": src, "설명": "서울·인천·경기가 아닙니다 (수도권정비계획법 제2조제1호). 창업감면(조특법 제6조①1호나목, 2026년 이후 창업)은 '수도권 외의 지역 또는 수도권의 인구감소지역'을 같은 비율로 묶으므로, 수도권 밖이면 인구감소지역 여부는 창업감면율에 영향이 없습니다."}
    if "서울" in q:
        return {"권역": "과밀억제권역", "startup_area": "수도권과밀억제권역", "근거": src, "설명": "서울특별시 전체가 과밀억제권역입니다 (별표 1 과밀억제권역 1호)."}
    hits = [(z, n, c) for z, n, c in rows if short(n) and short(n) in q]
    hits = [h for h in hits if not any(short(h[1]) != short(o[1]) and short(h[1]) in short(o[1]) for o in hits)]  # '남양주시' 안의 '양주'
    if "인천" in q:
        src_ex = next(c for z, n, c in rows if z == "성장관리권역" and n.startswith("인천"))
        if re.search(r"(강화|옹진)", q):
            return {"권역": "성장관리권역", "startup_area": "수도권_그외", "근거": src, "시군": "인천광역시", "설명": "인천 강화군·옹진군은 성장관리권역입니다 (별표 1 성장관리권역 1호)."}
        dongs = re.search(r"서구\s*([^,]+?동(?:ㆍ[가-힣]+동)*)", src_ex)
        if "서구" in q and dongs and any(d and d in q for d in dongs.group(1).split("ㆍ")):
            return {"권역": "성장관리권역", "startup_area": "수도권_그외", "근거": src, "시군": "인천광역시", "설명": f"인천 서구 {dongs.group(1)}은 성장관리권역입니다 (별표 1 성장관리권역 1호)."}
        if re.search(r"송도|청라|영종|운서|경제자유구역|산업단지|남동공단", q):
            return {"권역": "확인 필요", "startup_area": None, "근거": src, "시군": "인천광역시",
                    "설명": "인천경제자유구역(송도·청라·영종 지구의 지정 구역)과 남동 국가산업단지는 성장관리권역이고, 그 밖의 인천(강화군·옹진군·서구 일부 동 제외)은 과밀억제권역입니다 "
                            "(별표 1 과밀억제권역 2호·성장관리권역 1호). 동 이름만으로는 사업장이 지정 구역 안인지 알 수 없습니다 — 인천경제자유구역청 또는 토지이음(토지이용계획)에서 "
                            "해당 지번이 경제자유구역·국가산업단지인지 확인한 뒤, 안이면 --startup-area 수도권_그외, 밖이면 수도권과밀억제권역으로 넣으세요."}
        return {"권역": "과밀억제권역", "startup_area": "수도권과밀억제권역", "근거": src,
                "설명": "인천광역시는 강화군·옹진군·서구 일부 동·인천경제자유구역·남동 국가산업단지를 빼고 과밀억제권역입니다 (별표 1 과밀억제권역 2호). "
                        "사업장이 인천경제자유구역(송도·청라·영종 등 지정 구역)이나 남동 국가산업단지 안이면 성장관리권역이니 확인하세요 — 주소만으로는 판정하지 못합니다."}
    if q.startswith("광주") and "경기" not in q:
        return {"권역": "확인 필요", "startup_area": None, "근거": src, "설명": "'광주'는 경기도 광주시(자연보전권역)와 광주광역시(수도권 아님)가 있습니다. '경기 광주시' 또는 '광주광역시'로 넣으세요."}
    if not hits and not re.search(r"(인천|경기)", q):
        gus = [w for w in re.findall(r"[가-힣]+구", q)]
        seoul = [g for g in gus if g in SEOUL_GU]
        incheon = [g for g in gus if g in INCHEON_GU]
        shared = [g for g in gus if g in SHARED_GU]
        if shared:
            return {"권역": "확인 필요", "startup_area": None, "근거": src,
                    "설명": f"'{shared[0]}'는 서울·인천과 다른 광역시에 모두 있는 구 이름입니다. 시·도를 함께 넣으세요 (예: python tools/region.py 서울 {shared[0]})."}
        if seoul:
            return {"권역": "과밀억제권역", "startup_area": "수도권과밀억제권역", "근거": src,
                    "설명": f"'{seoul[0]}'는 서울특별시의 구로 보고 판정했습니다 — 서울특별시 전체가 과밀억제권역입니다 (별표 1 과밀억제권역 1호). 다른 시·도라면 시·도를 함께 넣으세요."}
        if incheon:
            return _judge("인천 " + query)
        if gus:
            return {"권역": "확인 필요", "startup_area": None, "근거": src,
                    "설명": "구 이름만으로는 시·도를 알 수 없습니다. 시·도를 함께 넣으세요 (예: python tools/region.py 서울 마포구)."}
    if not hits:
        if re.search(r"(인천|경기)", q):
            return {"권역": "확인 필요", "startup_area": None, "근거": src, "설명": "인천·경기인데 별표 1에서 시·군 이름을 찾지 못했습니다. 시·군 이름을 넣어 다시 확인하세요."}
        return {"권역": "수도권 아님(추정)", "startup_area": "수도권외", "근거": src,
                "설명": "별표 1에 없는 지역이라 수도권이 아닌 것으로 봤습니다. 서울·인천·경기의 주소라면 시·군 이름을 넣어 다시 확인하세요."}
    cands = []
    rest = [w for w in words if not any(short(n) and short(n) in w for _, n, _ in hits)]
    for z, n, cond in hits:
        if not cond:
            cands.append((z, n, cond, True))
            continue
        listed = [x for x in re.split(r"[,ㆍ·\s]|및", re.sub(r"(만\s*해당한다|은?\s*제외한다|에서\s*해제된\s*지역을\s*포함한다)", " ", cond)) if x]
        named = [w for w in rest if any(w in x or x in w for x in listed if len(x) >= 2)]
        only = "만" in cond and "해당" in cond
        if named:
            cands.append((z, n, cond, only))
        elif not rest:
            cands.append((z, n, cond, None))
        elif not only:
            cands.append((z, n, cond, True))
    decided = [c for c in cands if c[3] is True]
    if len(decided) == 1 or (decided and len({c[0] for c in decided}) == 1):
        z, n, cond, _ = decided[0]
        area = "수도권과밀억제권역" if z == "과밀억제권역" else "수도권_그외"
        note = f"{n}{' (' + cond + ')' if cond else ''} — 별표 1 {z}."
        if n.startswith("인천") and z == "과밀억제권역":
            note += " 단 인천경제자유구역·남동 국가산업단지 안이면 성장관리권역입니다(주소만으로 판정 불가)."
        return {"권역": z, "startup_area": area, "근거": src, "시군": n, "설명": note}
    shown = cands or [(z, n, c, None) for z, n, c in hits]
    lines = [f"- {z}: {n}{' (' + cond + ')' if cond else ''}" for z, n, cond, _ in shown]
    if any("특수지역" in (c or "") for _, _, c, _ in shown):
        why = "특정 구역(반월특수지역 등) 안인지에 따라 권역이 갈려 주소만으로는 판정하지 못합니다. 사업장이 그 구역 안인지 시청에 확인하세요."
    else:
        ex = next((re.split(r"[,ㆍ\s]", c)[0] for _, _, c, _ in shown if c), "OO동")
        why = f"읍·면·동에 따라 권역이 갈립니다. 읍·면·동 이름을 함께 넣으세요 (예: python tools/region.py {words[0]} {ex})."
    return {"권역": "확인 필요", "startup_area": None, "근거": src, "설명": why + "\n" + "\n".join(lines)}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("address", nargs="+", help="시·도, 시·군·구, 읍·면·동 (띄어 쓴다)")
    ap.add_argument("--date", type=dt.date.fromisoformat, default=None, help="창업일 YYYY-MM-DD — 그날 시행 중인 인구감소지역 고시로 판정 (생략하면 오늘)")
    a = ap.parse_args()
    r = judge(" ".join(a.address), a.date)
    print(f"# {' '.join(a.address)} → {r['권역']}\n")
    print(r["설명"])
    if r["startup_area"]:
        print(f"\ncalc.py income 의 창업 지역: --startup-area {r['startup_area']}")
    print(f"\n근거: 수도권정비계획법 시행령 별표 1 ({r['근거'][:10]} 시행판). 창업 감면은 창업 당시 사업장 소재지로 본다.")


if __name__ == "__main__":
    main()
