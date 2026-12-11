"""성질 3 항등식 + 성질 4 범위 (income / vat-general / vat-simple / penalty / 그 밖).
python ident.py <seed> <N>"""
import sys, json, collections, re
from fuzz1 import *
import realgen

seed = int(sys.argv[1]); N = int(sys.argv[2])
random.seed(seed)
RULES = {y: json.load(open(ROOT / f"reference/rules/{y}.json", encoding="utf-8")) for y in YEARS}
bad = collections.defaultdict(list); cnt = collections.Counter()


def chk(name, cond, argv, detail):
    cnt[name] += 1
    if not cond: bad[name].append((argv, detail))


def prog(base, table):
    """누적세액을 쓰지 않고 구간별로 직접 합산"""
    if base <= 0: return 0
    t = 0.0; br = table
    for i, b in enumerate(br):
        hi = br[i + 1]["초과"] if i + 1 < len(br) else None
        if base > b["초과"]:
            t += (min(base, hi) - b["초과"] if hi else base - b["초과"]) * b["세율"]
    return t


def step(r, pat, last=False):
    xs = [s for s in r.steps if re.search(pat, s.항목)]
    return (xs[-1] if last else xs[0]) if xs else None


def idx(r, pat, last=False):
    xs = [i for i, s in enumerate(r.steps) if re.search(pat, s.항목)]
    return (xs[-1] if last else xs[0]) if xs else None


for i in range(N):
    late = random.random() < .25
    argv = realgen.income(late=late)
    st, r = call(argv)
    if st != "ok": continue
    V = r.values; y = int(argv[1].split("=")[1]); R = RULES[y]
    inc = V.get("종합소득금액", V.get("소득금액"))
    # 1 과세표준
    s3 = step(r, r"^③ 과세표준")
    i3 = idx(r, r"^③ 과세표준"); i2 = idx(r, r"^② |^사업소득금액 합계", last=True)
    chk("income: values[과세표준] = ③ 단계", s3 and s3.금액 == V["과세표준"], argv, (V["과세표준"], s3 and s3.금액))
    if i2 is not None and i3 is not None:
        inc_step = r.steps[i2].금액
        between = r.steps[i2 + 1:i3]
        ded = sum(s.금액 for s in between if s.금액 and not re.search(r"이월결손금|결손금 통산|고향사랑기부금 필요경비", s.항목))
        adj = sum(s.금액 for s in between if s.금액 and re.search(r"이월결손금|결손금 통산|고향사랑기부금 필요경비", s.항목))
        chk("income: 소득공제 = ②~③ 사이 공제 단계 합", ded == V["소득공제"] or min(ded, max(inc_step + adj, 0)) == V["소득공제"], argv, (ded, V["소득공제"], [(s.항목, s.금액) for s in between]))
        chk("income: 과세표준 = max(소득금액 − 소득공제, 0) (표의 ②·공제 단계로)", V["과세표준"] == max(inc_step + adj - ded, 0), argv, (inc_step, adj, ded, V["과세표준"]))
        chk("income: 소득공제 단계 ≥ 0", all((s.금액 or 0) >= 0 for s in between if not re.search(r"이월결손금|결손금 통산|고향사랑기부금 필요경비", s.항목)), argv, [(s.항목, s.금액) for s in between])
    # 2 산출세액
    t = prog(V["과세표준"], R["종합소득세율"]["구간"])
    chk("income: 산출세액 = 세율표 재계산(±1)", abs(V["산출세액"] - t) <= 1.0, argv, (V["과세표준"], V["산출세액"], t))
    tl = prog(V["과세표준"], R["개인지방소득세율"]["구간"])
    chk("income: 지방소득세_산출 = 지방세율표 재계산(±1)", abs(V["지방소득세_산출"] - tl) <= 1.0, argv, (V["과세표준"], V["지방소득세_산출"], tl))
    # 3 결정세액
    i4 = idx(r, r"^④ 산출세액"); i5 = idx(r, r"^⑤ 결정세액")
    chk("income: 결정세액 = max(산출 − 감면 − 공제, 0)", V["결정세액"] == max(V["산출세액"] - V["세액감면"] - V["세액공제"], 0), argv, {k: V.get(k) for k in ("산출세액", "세액감면", "세액공제", "외국납부세액공제", "결정세액")})
    if i4 is not None and i5 is not None:
        between = r.steps[i4 + 1:i5]
        tot = sum(s.금액 for s in between if s.금액 and not re.search(r"^\(참고\)|최저한세액|한도$", s.항목))
        vt = V["세액감면"] + V["세액공제"]
        chk("income: 감면+공제 = ④~⑤ 사이 단계 합 (산출세액 한도 안에서)", tot == vt or (tot > V["산출세액"] and vt >= V["산출세액"]), argv, (tot, V["세액감면"], V["세액공제"], [(s.항목, s.금액) for s in between]))
        chk("income: 세액공제·감면 단계 ≥ 0 (조정 단계 제외)", all((s.금액 or 0) >= 0 for s in between if not re.search(r"안분|제외|조정|배제", s.항목)), argv, [(s.항목, s.금액) for s in between if (s.금액 or 0) < 0])
    chk("income: values 의 감면+공제 ≤ 산출세액", V["세액감면"] + V["세액공제"] <= V["산출세액"], argv, {k: V.get(k) for k in ("산출세액", "세액감면", "세액공제")})
    chk("income: 세액감면 ≥ 0, 세액공제 ≥ 0, 산출 ≥ 0, 결정 ≥ 0, 가산세 ≥ 0, 과세표준 ≥ 0", min(V["세액감면"], V["세액공제"], V["산출세액"], V["결정세액"], V["가산세"], V["과세표준"], V["소득공제"]) >= 0, argv, V)
    # 4 납부세액
    i6 = idx(r, r"^⑥ 납부")
    if i5 is not None and i6 is not None:
        between = r.steps[i5 + 1:i6]
        pre = sum(s.금액 for s in between if s.금액 and s.항목.startswith("기납부"))
        ef = sum(s.금액 for s in between if s.금액 and s.항목.startswith("전자신고세액공제"))
        pen = sum(s.금액 for s in between if s.금액 and s.항목.startswith("가산세"))
        other = [(s.항목, s.금액) for s in between if s.금액 and not re.match(r"기납부|전자신고세액공제|가산세", s.항목)]
        chk("income: 납부세액 = 결정 + 가산세 − 기납부 − 전자신고공제 (⑤~⑥ 단계로)", V["납부세액"] == V["결정세액"] + pen - pre - ef, argv, (V["결정세액"], pen, pre, ef, V["납부세액"], other))
        chk("income: values[가산세] = ⑤~⑥ 가산세 단계 합", V["가산세"] == pen, argv, (V["가산세"], pen))
        chk("income: 전자신고세액공제 ≤ 결정세액+가산세−기납부 (0 이상)", ef >= 0 and (ef == 0 or V["결정세액"] + pen - pre - ef >= 0), argv, (ef, V["결정세액"], pen, pre))
    chk("income: 합계 = 납부세액 + 지방소득세_납부추정", V["합계"] == V["납부세액"] + V["지방소득세_납부추정"], argv, {k: V.get(k) for k in ("납부세액", "지방소득세_납부추정", "합계")})
    # 5 소득금액
    if "--method=장부" in argv and not any(a.startswith(("--joint-share", "--hometown")) for a in argv):
        rev = int(get_ := [a for a in argv if a.startswith("--revenue=")][0].split("=")[1]); exp = int([a for a in argv if a.startswith("--expenses=")][0].split("=")[1])
        chk("income(장부): 소득금액 = 수입 − 경비", V["소득금액"] == rev - exp or (rev - exp < 0), argv, (rev, exp, V["소득금액"]))
    if late:
        if "기한후_납부합계" in V:
            chk("income(기한후): 납부합계 = max(납부세액 − 본표 가산세, 0) + 기한후_가산세 (환급은 ⑥에 따로)", V["기한후_납부합계"] == max(V["납부세액"] - V["가산세"], 0) + V["기한후_가산세"], argv, {k: V.get(k) for k in ("납부세액", "기한후_가산세", "기한후_납부합계", "가산세")})
            chk("income(기한후): 가산세 ≥ 0", V["기한후_가산세"] >= 0, argv, V["기한후_가산세"])
        if "수정신고_가산세" in V:
            chk("income(수정): 가산세 ≥ 0", V["수정신고_가산세"] >= 0, argv, V)

for i in range(N):
    argv = realgen.vat_general(); st, r = call(argv)
    if st != "ok": continue
    V = r.values
    sv = lambda pat: (step(r, pat).금액 if step(r, pat) else 0) or 0
    out_tax = sum(s.금액 for s in r.steps if s.금액 and s.항목.startswith("매출세액"))
    chk("vat-general: 차가감 ≤ 납부세액", V["차가감"] <= V["납부세액"], argv, V)
    chk("vat-general: 매입세액·공제 ≥ 0", V["매입세액"] >= 0 and V.get("카드발행공제", 0) >= 0 and V.get("전자신고공제", 0) >= 0, argv, V)
    i_n = idx(r, r"^납부세액"); i_c = idx(r, r"^차가감")
    if i_n is not None and i_c is not None:
        between = r.steps[i_n + 1:i_c]
        tot = sum(s.금액 for s in between if s.금액)
        chk("vat-general: 차가감 = 납부세액 − (납부세액~차가감 사이 공제 단계 합)", V["차가감"] == V["납부세액"] - tot, argv, (V["납부세액"], tot, V["차가감"], [(s.항목, s.금액) for s in between]))
        card = sv(r"^신용카드 등 발행세액공제"); ef = sv(r"^전자신고세액공제")
        chk("vat-general: 카드발행공제 ≤ 연 한도", card <= RULES[int(argv[1].split('=')[1])]["신용카드발행세액공제"]["연간한도"], argv, card)
        chk("vat-general: 카드발행공제로 환급이 생기지 않음(공제 전 납부할 세액 한도)", card <= max(V["납부세액"], 0), argv, (V["납부세액"], card, V["차가감"]))

for i in range(N):
    argv = realgen.vat_simple(); st, r = call(argv)
    if st != "ok": continue
    V = r.values
    chk("vat-simple: 납부세액 ≥ 0", V["납부세액"] >= 0, argv, V)
    chk("vat-simple: 예정부과·기타공제 없으면 차가감 ≥ 0 (간이과세자 환급 없음)", V["차가감"] >= 0 or any(a.startswith("--prepaid") for a in argv), argv, V)
    y = int(argv[1].split("=")[1]); thr = RULES[y]["간이과세_납부면제_기준"]["값"]
    if V.get("환산공급대가", V["공급대가"]) < thr:
        chk("vat-simple: 환산 공급대가 4,800만 미만 → 납부의무 면제(차가감 ≤ 0)", V["차가감"] <= 0, argv, V)

for i in range(N):
    argv = realgen.penalty(); st, r = call(argv)
    if st != "ok": continue
    V = r.values
    chk("penalty: 모든 값 ≥ 0", all(v >= 0 for k, v in V.items() if isinstance(v, (int, float)) and k != "감면") and V.get("감면", 0) <= 0 or all(v >= 0 for v in V.values() if isinstance(v, (int, float))), argv, V)
    tot = V.get("신고가산세", 0) - abs(V.get("감면", 0)) + V.get("납부지연", 0) + V.get("합계표", 0)
    chk("penalty: 가산세합계 = 신고가산세 − 감면 + 납부지연 + 합계표 (+독촉비용 등)", V["가산세합계"] >= tot and (V["가산세합계"] == tot or any(a.startswith(("--dunning", "--notice")) for a in argv)), argv, (V, tot))
    chk("penalty: 감면 ≤ 신고가산세", abs(V.get("감면", 0)) <= V.get("신고가산세", 0), argv, V)
    sl = step(r, r"가산세 합계|합계$", last=True)

print(f"seed {seed}: 검사 {sum(cnt.values())}건, 위반 {sum(len(v) for v in bad.values())}건")
for k in cnt: print(f"  {k}: {cnt[k]} / 위반 {len(bad.get(k, []))}")
for k, v in bad.items():
    v.sort(key=lambda t: len(t[0]))
    print("\n##", k, "n=", len(v))
    for argv, d in v[:2]: print("   ", cmdline(argv)[:600], "\n      →", str(d)[:700])
