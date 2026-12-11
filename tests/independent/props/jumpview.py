import json, sys, glob, collections, re
from common import cmdline
res = []; calls = 0; pts = 0
for g in sys.argv[1:]:
    for f in glob.glob(g):
        d = json.load(open(f, encoding="utf-8")); res += d["res"]; calls += d["ncalls"]; pts += d["npoints"]
print("호출", calls, "경계점(옵션×기준금액×기본입력)", pts, "점프 키", len(res))
PRI = ["합계", "차가감", "가산세합계", "가산세", "연보험료", "판정", "필요경비", "인정액", "추계액", "예정고지", "분납한도", "원천징수", "소득세_간주임대료", "상각범위액", "즉시상각", "공제액", "세액_공제후", "일반_세후", "연금_세후", "ISA_세후", "노란우산_세후", "장부의무", "성실신고확인대상", "결정세액", "납부세액"]
g = collections.defaultdict(list)
for e in res: g[(e["sub"], e["opt"], e["b"], e["side"])].append(e)
rows = []
for k, es in g.items():
    def pr(e): return PRI.index(e["key"]) if e["key"] in PRI else 99
    es.sort(key=lambda e: (pr(e), -e["max"]))
    e = es[0]
    rows.append((k, e, sorted(set(x["key"] for x in es))))
rows.sort(key=lambda t: (t[0][0], t[0][1], t[0][2], t[0][3]))
MINSHOW = int(1e4)
for (sub, opt, b, side), e, keys in rows:
    if e["max"] < MINSHOW and isinstance(e["ex"]["from"], (int, float)) and not any(isinstance(x, str) for x in (e["ex"]["from"], e["ex"]["to"])): continue
    ex = e["ex"]
    ch = "; ".join(c for c in ex["changed"] if not re.match(r"⑤|⑥|지방소득세|합계|차가감|납부세액", c))[:260]
    warn = "언급:" + ex["mention"][0][:90] if ex["mention"] else ("경고변화:" + ex["wdiff"][0][:90] if ex["wdiff"] else ("참고변화:" + ex["ndiff"][0][:90] if ex["ndiff"] else "경고 없음"))
    print(f"{sub} {opt} {b:,} [{side}] {e['key']}: {ex['from']}→{ex['to']} (n={e['n']}) | {ch} | {warn}\n      {cmdline(ex['argv'])[:330]}")
