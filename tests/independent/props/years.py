"""성질 6 연도 연속성: 같은 입력을 2023~2027 로 돌려 값이 바뀌는 해와 바뀐 단계를 모은다.
python years.py <seed> <N>  → 변화 유형별 (sub, 연도쌍, 바뀐 단계 이름) 집계"""
import sys, re, collections, json
from fuzz1 import *
import realgen
from mono import setv, get

seed = int(sys.argv[1]); N = int(sys.argv[2]); random.seed(seed)
agg = collections.defaultdict(lambda: {"n": 0, "ex": None, "max": 0}); nruns = 0; nsame = 0; npairs = 0
status = collections.Counter()


def norm(k):
    return re.sub(r"\d{4}-\d{2}-\d{2}|\d{4}년|[\d,\.]+", "#", k)[:50]


def shift_dates(argv, y0, y1):
    """연도에 묶인 날짜·연도 옵션은 같은 간격으로 옮긴다 (연도 차이만큼)."""
    out = []
    for a in argv:
        if "=" in a:
            k, v = a.split("=", 1)
            if k in ("--startup-year", "--first-income-year", "--venture-year", "--venture-first-income-year") and v.isdigit() and int(v) > 0:
                a = f"{k}={int(v) + (y1 - y0)}"
            else:
                m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", v)
                if m:
                    mm, dd = m.group(2), m.group(3)
                    if mm == "02" and dd == "29": dd = "28"
                    a = f"{k}={int(m.group(1)) + (y1 - y0)}-{mm}-{dd}"
                elif k in ("--asset", "--partial", "--sale", "--other-buy", "--other-sell", "--hedge"):
                    a = k + "=" + re.sub(r"(\d{4})-(\d{2})-(\d{2})", lambda m: f"{int(m.group(1)) + (y1 - y0)}-{m.group(2)}-{'28' if m.group(2) == '02' and m.group(3) == '29' else m.group(3)}", v)
        out.append(a)
    return out


for sub in SUBS:
    if sub in ("ria", "employment-credit"): continue
    for i in range(N):
        argv = realgen.gen(sub)
        argv = [a for a in argv if not a.startswith("--rates-year")]
        y0 = get(argv, "--year")
        if y0 is None:
            continue
        y0 = int(y0)
        res = {}
        for y in YEARS:
            av = setv(shift_dates(argv, y0, y), "--year", y)
            if sub == "income" and y >= 2026 and get(av, "--method") in ("단순경비율", "기준경비율"): av.append("--rates-year=2025")
            st, r = call(av); nruns += 1; status[(sub, y, st)] += 1
            res[y] = (st, r, av)
        for ya, yb in zip(YEARS, YEARS[1:]):
            (sa, ra, ava), (sb, rb, avb) = res[ya], res[yb]
            npairs += 1
            if sa != "ok" or sb != "ok":
                if sa != sb:
                    key = (sub, f"{ya}→{yb}", f"[상태] {sa}→{sb}: {str(ra if sa != 'ok' else rb)[:70]}")
                    e = agg[key]; e["n"] += 1
                    if e["ex"] is None: e["ex"] = (avb if sb != "ok" else ava, "", "")
                continue
            A = collections.OrderedDict((norm(s.항목), s) for s in ra.steps); B = collections.OrderedDict((norm(s.항목), s) for s in rb.steps)
            diff = False
            for k in list(dict.fromkeys(list(A) + list(B))):
                x, yv = A.get(k), B.get(k)
                xa, ya_ = (x.금액 if x else None), (yv.금액 if yv else None)
                if xa == ya_: continue
                # 앞 단계가 바뀌어 따라 바뀐 것까지 모두 잡힌다 — 첫 번째로 바뀐 단계만 원인으로 본다
                diff = True
                key = (sub, f"{ya}→{yb}", k)
                e = agg[key]; e["n"] += 1
                mag = abs((ya_ or 0) - (xa or 0))
                if e["ex"] is None or mag > e["max"]:
                    e["max"] = mag; e["ex"] = (avb, f"{xa} [{(x.산식 if x else '')[:90]}]", f"{ya_} [{(yv.산식 if yv else '')[:90]}]")
                break
            if not diff: nsame += 1
print(f"seed {seed}: 실행 {nruns}, 연도쌍 {npairs}, 변화 없음 {nsame}, 변화 유형 {len(agg)}")
json.dump([{"sub": k[0], "pair": k[1], "step": k[2], "n": v["n"], "ex": v["ex"]} for k, v in agg.items()], open(OUT / f"years_{seed}.json", "w", encoding="utf-8"), ensure_ascii=False)
for k, v in sorted(agg.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][1])):
    print(f"{k[0]} | {k[2]} | {k[1]} | n={v['n']} | {v['ex'][1]} → {v['ex'][2]}\n      {cmdline(v['ex'][0])[:300]}")
