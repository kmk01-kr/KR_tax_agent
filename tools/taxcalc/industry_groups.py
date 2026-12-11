"""업종코드 → 법령상 업종 구분 (장부·단순경비율 가/나/다 그룹, 간이과세 부가가치율 업종키, 간이과세 배제).

국세청 업종코드를 reference/ksic 연계표로 KSIC 11차 코드에 잇고, reference/rules/<연도>.json 의 '업종판정' 규칙에서
KSIC 코드 앞자리가 가장 길게 일치하는 규칙을 적용한다. 한 업종코드가 여러 KSIC에 걸쳐 결과가 갈리면 '불확정'으로 돌려준다.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

from .common import ROOT, industry_row, rules


@lru_cache
def ksic_links() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    with (ROOT / "reference" / "ksic" / "업종코드_KSIC11.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["업종코드"] and r["KSIC11"]:
                out[r["업종코드"]].append(r)
    return dict(out)


def _match(ksic: str, section: str, prefixes: list[dict]) -> dict | None:
    """KSIC 코드(또는 대분류 문자)에 가장 길게 일치하는 규칙"""
    best = None
    for rule in prefixes:
        p = rule["KSIC"]
        hit = (p == section) if p.isalpha() else ksic.startswith(p)
        if hit and not any(ksic.startswith(x) for x in rule.get("제외", [])):
            key = 0 if p.isalpha() else len(p)
            if best is None or key > best[0]:
                best = (key, rule)
    return best[1] if best else None


@dataclass
class Group:
    값: str | None                 # 판정값 (그룹 '가'/'나'/'다', 업종키 등). 여러 값이면 None
    후보: list[str] = field(default_factory=list)
    근거: list[str] = field(default_factory=list)
    확인: list[str] = field(default_factory=list)

    @property
    def 확정(self) -> bool:
        return self.값 is not None and not self.확인


@dataclass
class Classification:
    업종코드: str
    ksic: list[str]
    장부그룹: Group
    단순경비율그룹: Group
    간이업종키: Group
    간이배제: list[str]
    안내: list[str]
    간이배제확정: bool = False       # 광업·도매업·전기가스·수도처럼 간이과세가 적용되지 않는 업종


def _collect(values: list[tuple[str | None, str, str | None]]) -> Group:
    vals = sorted({v for v, _, _ in values if v})
    g = Group(vals[0] if len(vals) == 1 else None, vals)
    for _, why, chk in values:
        if why and why not in g.근거:
            g.근거.append(why)
        if chk and chk not in g.확인:
            g.확인.append(chk)
    if len(vals) > 1:
        g.확인.insert(0, f"연계된 KSIC에 따라 {', '.join(vals)}로 갈린다 — 실제 사업 내용으로 판단")
    return g


def classify(code: str, year: int) -> Classification:
    R = rules(year)["업종판정"]
    links = ksic_links().get(code, [])
    B, V = R["장부그룹"], R["간이과세"]
    note: list[str] = []
    if not links:
        # 연계표에 없으면 경비율 고시의 업태명이 KSIC 대분류명과 같을 때 그 대분류로 본다 (확인 표시)
        row = industry_row(year, code)[0]
        names = {"".join(ch for ch in r["대분류명"] if ch.isalnum()): r for rs in ksic_links().values() for r in rs}
        hit = names.get("".join(ch for ch in row["업태명"] if ch.isalnum())) if row else None
        if not hit:
            empty = Group(None, [], [], ["업종코드가 KSIC 연계표에 없다 (reference/ksic) — 홈택스에서 확인"])
            return Classification(code, [], empty, empty, empty, [], note)
        links = [{**{k: "" for k in hit}, "대분류": hit["대분류"], "대분류명": hit["대분류명"]}]
        note.append(f"업종코드가 KSIC 연계표에 없어 경비율 고시의 업태({row['업태명']})를 KSIC 대분류 {hit['대분류']}로 보고 판정했다 — 홈택스에서 확인")

    human = B["인적용역"]
    is_human = code.startswith(human["업종코드_접두"])
    book, simple, vat, excl = [], [], [], []
    for r in links:
        k, sec = r["KSIC11"], r["대분류"]
        ex = _match(k, sec, B["예외"])
        grp, why, chk = (ex["그룹"], ex["근거"], ex.get("확인")) if ex else (B["대분류"].get(sec), f"{B['근거']} — KSIC {sec} {r['대분류명']}", None)
        if is_human:
            book.append((human["장부그룹"], human["근거"], human["확인"]))
            simple.append((human["단순경비율그룹"], human["근거"], human["확인"]))
        else:
            book.append((grp, why, chk))
            simple.append((grp, why, chk))

        ex = _match(k, sec, V["예외"])
        if ex and ex["업종키"] == "국세청업종명_도소매":
            name = (industry_row(year, code)[0] or {}).get("고시업종명", "")
            key = "소매음식" if name.startswith("소매") else "배제" if name.startswith("도매") else None
            vat.append((key, ex["근거"], ex.get("확인") if key else "고시 업종명이 '소매'·'도매'로 시작하지 않아 소매(간이과세 가능)인지 도매(배제)인지 정하지 못했다 — 실제 거래 상대(소비자/사업자)로 판단"))
            if key == "배제":
                excl.append("도매업은 간이과세 배제 (제109조②3호)")
        elif ex:
            vat.append((ex["업종키"], ex["근거"], ex.get("확인")))
            if ex.get("배제"):
                excl.append(ex["배제"])
        elif sec in V["대분류"]:
            vat.append((V["대분류"][sec], f"{V['근거']} — KSIC {sec} {r['대분류명']}", V["확인_대분류"].get(sec)))
        else:
            vat.append((None, "", V["확인_대분류"].get(sec) or f"KSIC {sec} {r['대분류명']}: 제111조② 업종에 해당 없음 (간이과세 배제 업종일 수 있음)"))
        bx = _match(k, sec, V["배제"])
        # 시행규칙 제71조의 '간이과세 가능' 예외 (KSIC 또는 업종코드로 정확히 맞는 것만)
        exc = next((e for e in V["배제예외"] if ("KSIC" in e and k.startswith(e["KSIC"])) or e.get("업종코드") == code), None)
        if exc:
            ok = f"간이과세 가능 업종 ({exc['근거']})"
            if ok not in note:
                note.append(ok)
        elif bx and bx["배제"] not in excl:
            excl.append(bx["배제"])
            if not bx.get("절대") and sec in V["배제예외_자동판정안함"]:
                excl.append(V["배제예외_자동판정안함"][sec])
        if bx and bx.get("절대") and not exc:
            vat[-1] = ("배제", bx["배제"], None)
    # 종목기준 (지역 조건부 배제) — 간이과세 배제기준 고시 별표 3
    J = V["종목기준"]
    if code in J["업종코드"]:
        cond = J["조건"].get(code)
        excl.append(f"{J['지역']}에 사업장이 있으면 간이과세 배제" + (f" ({cond})" if cond else "")
                    + f" — {J['근거']}. {J['주의']}")
    if any(r["KSIC11"].startswith("562") for r in links):
        excl.append(V["과세유흥장소"])
    if any(r["KSIC11"].startswith("6811") for r in links):
        excl.append(V["부동산임대"])
    if excl or (vat and not any(v == "배제" for v, _, _ in vat)):
        note.append(V["지역기준"])
    if is_human:
        note.append(V["인적용역"]["안내"])
    g_book, g_simple, g_vat = _collect(book), _collect(simple), _collect(vat)
    # 국세청 업종코드의 업태(경비율 고시)와 KSIC 대분류가 다르면 확인 (예: 381006 소사장제 — 업태 제조업, KSIC 75994 포장 및 충전업)
    row, row_year = industry_row(year, code)
    if row_year and row_year != year:
        note.append(f"{year}년 귀속 경비율 고시가 아직 없어 업종명·업태는 {row_year}년 귀속 고시로 봤다 (업종 구분 판정용, 경비율 계산에는 쓰지 않음)")
    if row and not is_human:
        norm = lambda s: "".join(ch for ch in s if ch.isalnum())  # noqa: E731
        secs = {r["대분류명"] for r in links}
        if not any(norm(s) == norm(row["업태명"]) for s in secs):
            msg = f"[업태-KSIC 불일치] 국세청 업태 '{row['업태명']}'와 KSIC 대분류 '{', '.join(sorted(secs))}'가 다르다 — 어느 쪽으로 판정할지 확인"
            for g in (g_book, g_simple):
                g.확인.append(msg)
    excluded = g_vat.값 == "배제"
    if excluded:
        g_vat = Group(None, [], g_vat.근거, ["간이과세 배제 업종 — 일반과세자로 계산"] + [x for x in g_vat.확인 if x])
    return Classification(code, sorted({r["KSIC11"] for r in links}), g_book, g_simple, g_vat, excl, note, excluded)
