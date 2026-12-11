"""성질 7·보고 C: 규칙 파일의 모든 기준금액 b 에 대해, 모든 정수 옵션에 b-1, b, b+1 을 넣어 1원 차이로 결과가 뛰는 곳을 찾는다.
python jumps.py <seed> <bases> [sub,...]  → jumps_<seed>.json"""
import sys, json, glob, collections, argparse, re
from fuzz1 import *
import realgen
from mono import setv, get, changed_steps

seed = int(sys.argv[1]); NB = int(sys.argv[2]); ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else None
MINJ = 1000
random.seed(seed)
BALL = set()
for f in glob.glob(str(ROOT / "reference/rules/20*.json")):
    collect_nums(json.load(open(f, encoding="utf-8")), BALL)
BALL = sorted(b for b in BALL if 10000 <= b <= 2 * 10**10 and b % 1000 == 0)
EXTRA = [2000000, 2500000, 5000000, 10000000, 15000000, 20000000, 30000000, 33000000, 38000000, 40000000, 45000000, 48000000, 50000000, 70000000, 80000000, 100000000, 104000000, 120000000, 150000000, 540000000, 900000000, 1000000000]
BALL = sorted(set(BALL) | set(EXTRA))
SKIPOPT = {"--year", "--persons", "--elderly", "--disabled", "--children", "--birth", "--months", "--period", "--rates-year", "--startup-year", "--first-income-year", "--venture-year",
           "--venture-first-income-year", "--employee-decrease", "--car-index", "--life", "--years", "--age", "--payout-years", "--days", "--insured-days", "--required-days", "--stock", "--paid"}


def numvals(r):
    out = {}
    for k, v in r.values.items():
        if isinstance(v, bool) or v is None: out[k] = v
        elif isinstance(v, (int, float, str)): out[k] = v
    return out


def base_for(sub, opt):
    """그 옵션이 영향을 주도록 기본 입력을 손본다."""
    for _ in range(60):
        argv = realgen.gen(sub)
        argv = [a for a in argv if a.split("=")[0] not in ("--late-filing", "--filed", "--amend-original", "--deadline", "--closed-on") or sub not in ("income", "vat-general", "vat-simple")]
        if sub == "income":
            if opt == "--business-income":
                argv = [a for a in argv if a.split("=")[0] not in ("--method", "--revenue", "--expenses", "--code", "--main-expenses", "--rates-year", "--book-type", "--business-income")]
            elif get(argv, "--business-income") is not None and opt in ("--revenue", "--expenses", "--main-expenses"):
                continue
            if opt == "--expenses" and get(argv, "--method") != "장부": continue
            if opt == "--main-expenses" and get(argv, "--method") != "기준경비율": continue
            if opt == "--foreign-tax" and get(argv, "--foreign-income") is None: argv.append(f"--foreign-income={get(argv, '--revenue') or 0}")
            if opt == "--prev-revenue": argv = [a for a in argv if a != "--new-business"]
        if sub == "ria": pass
        st, r = call(setv(argv, opt, 50000000))
        if st == "ok": return argv
    return None


results = collections.defaultdict(lambda: {"n": 0, "max": 0, "ex": None})
ncalls = 0; npoints = 0
for sub, sp in SUBS.items():
    if ONLY and sub not in ONLY: continue
    opts = [b.option_strings[-1] for b in sp._actions if b.type is int and not isinstance(b, argparse._AppendAction) and b.option_strings[-1] not in SKIPOPT]
    for opt in opts:
        for bi in range(NB):
            argv = base_for(sub, opt)
            if argv is None: break
            for b in BALL:
                rs = []
                for v in (b - 1, b, b + 1):
                    st, r = call(setv(argv, opt, v)); ncalls += 1
                    rs.append(r if st == "ok" else None)
                npoints += 1
                for side, (ra, rb) in (("b-1→b", (rs[0], rs[1])), ("b→b+1", (rs[1], rs[2]))):
                    if ra is None or rb is None: continue
                    va, vb = numvals(ra), numvals(rb)
                    for k in set(va) | set(vb):
                        x, y = va.get(k), vb.get(k)
                        if x == y: continue
                        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool) and not isinstance(y, bool):
                            j = y - x
                            if abs(j) < MINJ: continue
                        else:
                            j = None
                        key = (sub, opt, b, side, k)
                        e = results[key]; e["n"] += 1
                        mag = abs(j) if j is not None else 0
                        if e["ex"] is None or mag > e["max"]:
                            e["max"] = mag
                            warned = [w for w in (ra.warnings + rb.warnings + ra.notes + rb.notes) if f"{b:,}" in w or (b % 10000 == 0 and (f"{b // 10000:,}만" in w))]
                            wdiff = sorted(set(rb.warnings) ^ set(ra.warnings)); ndiff = sorted(set(rb.notes) ^ set(ra.notes))
                            e["ex"] = {"argv": setv(argv, opt, b - 1 if side == "b-1→b" else b), "from": x, "to": y, "changed": changed_steps(ra, rb),
                                       "mention": [w[:160] for w in warned[:2]], "wdiff": [w[:200] for w in wdiff[:2]], "ndiff": [w[:200] for w in ndiff[:2]]}
out = [{"sub": k[0], "opt": k[1], "b": k[2], "side": k[3], "key": k[4], **v} for k, v in results.items()]
json.dump({"ncalls": ncalls, "npoints": npoints, "nb": len(BALL), "res": out}, open(OUT / f"jumps_{seed}.json", "w", encoding="utf-8"), ensure_ascii=False)
print("calls", ncalls, "points", npoints, "boundaries", len(BALL), "jump keys", len(out))
