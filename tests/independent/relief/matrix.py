import sys, io, contextlib
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from taxcalc import income_tax
from taxcalc.reliefs import Relief
from taxcalc.common import rules, progressive

AREAS = ["수도권과밀억제권역", "수도권_그외", "수도권_인구감소지역", "수도권외"]
def expected_rate(Y, S, area, youth, rev):
    if not (S <= Y <= S + 4): return 0.0, False
    thr = 80_000_000 if Y <= 2025 else 104_000_000
    small = (not youth) and rev <= thr
    if S <= 2025:
        if youth: r = 0.5 if area == AREAS[0] else 1.0
        else:
            r = 0.0 if area == AREAS[0] else 0.5
            if small: r = 0.5 if area == AREAS[0] else 1.0
    else:
        far = area in (AREAS[2], AREAS[3])
        if youth: r = 1.0 if far else 0.5 if area == AREAS[0] else 0.75
        else:
            r = 0.5 if far else 0.0 if area == AREAS[0] else 0.25
            if small: r = 1.0 if far else 0.5 if area == AREAS[0] else 0.75
    return r, r >= 1.0

bad = 0; n = 0
rows = []
for Y in range(2023, 2028):
    R = rules(Y)
    for S in range(2018, 2028):
        if S > Y: continue
        for area in AREAS:
            for youth in (False, True):
                for rev, exp in ((70_000_000, 20_000_000), (80_000_000, 20_000_000), (80_000_001, 20_000_000), (104_000_000, 30_000_000), (104_000_001, 30_000_000), (300_000_000, 100_000_000)):
                    inp = income_tax.IncomeTaxInput(귀속연도=Y, 총수입금액=rev, 방식="장부", 필요경비=exp,
                        감면=Relief(종류="창업", 감면업종=True, 창업연도=S, 최초소득연도=S, 청년=youth, 창업지역=area))
                    try:
                        with contextlib.redirect_stdout(io.StringIO()):
                            r = income_tax.calculate(inp)
                    except BaseException as e:
                        print("ERR", Y, S, area, youth, rev, repr(e)[:200]); bad += 1; continue
                    calc = r.values["산출세액"]; got = r.values["세액감면"]
                    er, full = expected_rate(Y, S, area, youth, rev)
                    want = round(calc * er)
                    if er and not full:
                        base = r.values["과세표준"]
                        mt = round(min(calc, 30e6) * .35 + max(calc - 30e6, 0) * .45)
                        want = min(want, max(calc - mt, 0))
                    n += 1
                    if abs(want - got) > 1:
                        bad += 1
                        print("DIFF", Y, "창업", S, area, "청년" if youth else "일반", rev, "산출", calc, "도구", got, "기대", want, f"(기대율 {er})")
print("cases", n, "diff", bad)
