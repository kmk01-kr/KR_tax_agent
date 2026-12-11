import json, sys, collections, glob, re
from common import cmdline
viol = []; checks = collections.Counter()
for f in sys.argv[1:]:
    for g in glob.glob(f):
        d = json.load(open(g, encoding="utf-8"))
        viol += d["viol"]
        for k, n in d["checks"].items(): checks[k] += n
print("총 검사", sum(checks.values()), "위반", len(viol))


def size(v):
    b = v.get("bisect"); return max(abs(b["jump"]) if b else 0, abs(v["m1"] - v["m0"]))


def sig(v):
    b = v.get("bisect")
    ch = (b or {}).get("changed") or v.get("changed") or []
    return " / ".join(sorted(set(re.sub(r"[\d,\.\-]+", "#", c.split(":")[0])[:30] for c in ch if "납부" not in c and "합계" not in c and "결정세액" not in c)))[:200]


small = collections.Counter(); groups = collections.defaultdict(list)
for v in viol:
    if size(v) <= 3: small[(v["sub"], v["opt"].split(" ")[0])] += 1
    else: groups[(v["sub"], v["opt"].split(" ")[0], sig(v))].append(v)
print("\n±3원 이하(절사 오차) 위반:", sum(small.values()))
for k, n in sorted(small.items()): print("   ", k, n)
print("\n3원 초과 위반 그룹:", len(groups), "건수", sum(len(v) for v in groups.values()))
for k, vs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], -len(kv[1]))):
    big = max(vs, key=size); short = min(vs, key=lambda v: len(v["argv"]))
    keys = sorted(set(v["key"] for v in vs))
    print(f"\n## {k[0]} {k[1]}  n={len(vs)} 지표={keys} 최대 {size(big):,} | 바뀐 단계: {k[2]}")
    for v in ([short] if short is big else [short, big]):
        b = v.get("bisect")
        print("   ", cmdline(v["argv"])[:700])
        print(f"      {v['opt'].split(' ')[0]} {v.get('v0')}→{v.get('v1')}: {v['key']} {v['m0']:,}→{v['m1']:,}")
        if b: print(f"      문턱 {v['opt']}={b['at']:,}: {b['before']:,}→{b['after']:,} (점프 {b['jump']:,}) 바뀐 단계: {b['changed']}")
        elif "changed" in v: print("      바뀐 단계:", v["changed"])
