# -*- coding: utf-8 -*-
"""단순경비율 적용대상(시행령 제143조④)·장부 의무(제208조⑤)·소규모사업자(제132조④) 판정 대조."""
import sys, random, collections
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import harness as H
MAN = 10000
G = {"525101": ("가", "가"), "523111": ("가", "가"), "552101": ("나", "나"), "722000": ("나", "나"),
     "809005": ("다", "다"), "749901": ("다", "다"), "921902": ("다", "다"),
     "940926": ("나", "다"), "940909": ("나", "다"), "940903": ("나", "다")}
SIMPLE = {"가": 6000*MAN, "나": 3600*MAN, "다": 2400*MAN}
BOOK = {"가": 30000*MAN, "나": 15000*MAN, "다": 7500*MAN}
rng = random.Random(int(sys.argv[1]))
st = collections.Counter()
for n in range(int(sys.argv[2])):
    code = rng.choice(list(G))
    gs, gb = G[code]
    i = {"year": rng.choice([2024, 2025]), "method": "단순경비율", "code": code, "persons": 1}
    i["revenue"] = H.near(rng, rng.choice([BOOK[gb], SIMPLE[gs], 4800*MAN, 2000*MAN]), 1)
    if rng.random() < 0.15:
        i["new_business"] = True
    else:
        i["prev_revenue"] = H.near(rng, rng.choice([BOOK[gb], SIMPLE[gs], 4800*MAN]), 1)
    if rng.random() < 0.5:
        i["group_simple"], i["group_book"] = gs, gb
    r, err = H.run_tool(i)
    st["n"] += 1
    if err:
        st["err"] += 1; print(err); continue
    new = i.get("new_business"); prev = i.get("prev_revenue")
    my_simple = (new or prev < SIMPLE[gs]) and i["revenue"] < BOOK[gb]
    my_book = "간편장부대상자" if (new or prev < BOOK[gb]) else "복식부기의무자"
    my_small = bool(new or prev < 4800*MAN)
    w = " ".join(r.warnings)
    t_simple = "단순경비율 적용 대상이 아닙니다" not in w
    t_book = r.values.get("장부의무")
    t_small = r.values["가산세"] == 0
    bad = []
    if my_simple != t_simple: bad.append(("단순대상", my_simple, t_simple))
    if my_book != t_book: bad.append(("장부의무", my_book, t_book))
    if my_small != t_small and r.values["산출세액"] > 0: bad.append(("소규모", my_small, t_small))
    if bad:
        st["bad"] += 1
        if st["bad"] <= 8: print(H.cmdline(i), bad)
    else:
        st["ok"] += 1
print(dict(st))
