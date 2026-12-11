"""성질 5 일관성: 같은 계산의 다른 입력 경로. python consist.py <seed> <N>"""
import sys, io, contextlib, collections, traceback, datetime as dt
from fuzz1 import *
import realgen
from realgen import lu, snap
from mono import setv, get
import report

seed = int(sys.argv[1]); N = int(sys.argv[2]); random.seed(seed)
cnt = collections.Counter(); bad = collections.defaultdict(list)


def chk(name, cond, argv, detail):
    cnt[name] += 1
    if not cond: bad[name].append((argv, detail))


def vals(argv):
    st, r = call(argv)
    return (r.values if st == "ok" else None), (r if st == "ok" else str(r))


def same(a, b, keys=None, tol=0):
    ks = keys or [k for k in set(a) | set(b)]
    return [(k, a.get(k), b.get(k)) for k in ks if not (a.get(k) == b.get(k) or (isinstance(a.get(k), (int, float)) and isinstance(b.get(k), (int, float)) and abs(a[k] - b[k]) <= tol))]


def drop(argv, *opts):
    return [a for a in argv if a.split("=")[0] not in opts]


R = random
for i in range(N):
    # ---------- vat-general ----------
    y = R.choice(YEARS); k = lu(1e3, 3e8)
    extra = []
    if R.random() < .5: extra.append(f"--card-sales={lu(1e5, 1e8)}")
    if R.random() < .5: extra.append("--e-filing")
    if R.random() < .3: extra.append(f"--prepaid={lu(1e4, 1e7)}")
    if R.random() < .3: extra += [f"--farm-purchase={lu(1e5, 1e8)}", f"--farm-type={R.choice(FARM)}"]
    if R.random() < .2: extra += [f"--exempt-sales={lu(1e5, 1e8)}", f"--common-purchase={lu(1e5, 1e8)}"]
    b0 = ["vat-general", f"--year={y}"] + extra
    a, ra = vals(b0 + [f"--sales={10 * k}"]); b, rb = vals(b0 + [f"--sales-incl={11 * k}"])
    if a and b: chk("vat-general: --sales 10k = --sales-incl 11k", not same(a, b), b0 + [f"--sales-incl={11 * k}"], same(a, b))
    k2 = lu(1e3, 1e8)
    c, _ = vals(b0 + [f"--sales={10 * k}", f"--sales-incl={11 * k2}"]); d, _ = vals(b0 + [f"--sales={10 * (k + k2)}"])
    if c and d: chk("vat-general: --sales S + --sales-incl T = --sales (S+T/1.1)", not same(c, d), b0 + [f"--sales={10 * k}", f"--sales-incl={11 * k2}"], same(c, d))
    p = lu(1e2, 1e8)
    v1, _ = vals(b0 + [f"--sales={10 * k}", f"--purchase={11 * p}"]); v2, _ = vals(b0 + [f"--sales={10 * k}", f"--purchase-supply={10 * p}"]); v3, _ = vals(b0 + [f"--sales={10 * k}", f"--purchase-tax={p}"])
    if v1 and v2 and v3:
        chk("vat-general: --purchase 11p = --purchase-supply 10p", not same(v1, v2), b0 + [f"--sales={10 * k}", f"--purchase={11 * p}"], same(v1, v2))
        chk("vat-general: --purchase 11p = --purchase-tax p", not same(v1, v3), b0 + [f"--sales={10 * k}", f"--purchase={11 * p}"], same(v1, v3))
    # 임의 금액(11의 배수가 아님): 포함→제외 환산은 반올림/절사 중 무엇이든 ±1원 안
    x = lu(1e4, 3e9)
    w1, r1 = vals(["vat-general", f"--year={y}", f"--sales-incl={x}"]); w2, _ = vals(["vat-general", f"--year={y}", f"--sales={round(x / 1.1)}"])
    if w1 and w2: chk("vat-general: --sales-incl X ≈ --sales round(X/1.1) (±1원)", not same(w1, w2, tol=1), ["vat-general", f"--year={y}", f"--sales-incl={x}"], same(w1, w2, tol=1))
    rr = lu(1e2, 10 * k)
    e1, _ = vals(b0 + [f"--sales-incl={11 * k}", f"--returns={11 * (rr // 11 + 1)}"]); e2, _ = vals(b0 + [f"--sales-incl={11 * k - 11 * (rr // 11 + 1)}"])
    if e1 and e2 and 11 * k - 11 * (rr // 11 + 1) > 0: chk("vat-general: --returns R = 매출에서 R 을 뺀 것", not same(e1, e2, keys=["납부세액", "차가감", "과세공급가액"]), b0 + [f"--sales-incl={11 * k}", f"--returns={11 * (rr // 11 + 1)}"], same(e1, e2, keys=["납부세액", "차가감", "과세공급가액"]))
    # ---------- vat-simple ----------
    key = R.choice(SIMPLE_KEYS); s1, s2 = snap(lu(1e6, 6e7)), snap(lu(1e6, 6e7))
    sb = ["vat-simple", f"--year={y}"] + ([f"--purchase={lu(1e5, 5e7)}"] if R.random() < .5 else []) + ([f"--card-sales={lu(1e5, 5e7)}"] if R.random() < .5 else [])
    g1, _ = vals(sb + [f"--sales={key}={s1}", f"--sales={key}={s2}"]); g2, _ = vals(sb + [f"--sales={key}={s1 + s2}"])
    if g1 and g2: chk("vat-simple: 같은 업종 매출을 둘로 나눠 넣어도 같다", not same(g1, g2), sb + [f"--sales={key}={s1}", f"--sales={key}={s2}"], same(g1, g2))
    g3, _ = vals(sb + [f"--sales={key}={s1}"]); g4, _ = vals(sb + [f"--sales={key}={s1}", "--months=12"])
    if g3 and g4: chk("vat-simple: 기본 = --months 12", not same(g3, g4), sb + [f"--sales={key}={s1}", "--months=12"], same(g3, g4))
    g5, _ = vals(sb + [f"--sales={key}={s1}", "--months=6"]); g6, _ = vals(sb + [f"--sales={key}={s1}", "--until-june"])
    if g5 and g6: chk("vat-simple: --until-june = --months 6 (세액)", not same(g5, g6, keys=["납부세액", "차가감", "공급대가", "환산공급대가"]), sb + [f"--sales={key}={s1}", "--until-june"], same(g5, g6, keys=["납부세액", "차가감", "공급대가", "환산공급대가"]))
    k1, k2_ = R.sample(SIMPLE_KEYS, 2)
    g7, _ = vals(sb + [f"--sales={k1}={s1}", f"--sales={k2_}={s2}"]); g8, _ = vals(sb + [f"--sales={k2_}={s2}", f"--sales={k1}={s1}"])
    if g7 and g8: chk("vat-simple: 업종 순서를 바꿔도 같다", not same(g7, g8), sb + [f"--sales={k1}={s1}", f"--sales={k2_}={s2}"], same(g7, g8))
    # ---------- income ----------
    base = realgen.income()
    if get(base, "--business-income") is None and "--method=장부" in base and get(base, "--joint-share") is None:
        rev, exp = int(get(base, "--revenue")), int(get(base, "--expenses"))
        core = drop(base, "--method", "--revenue", "--expenses", "--prev-revenue", "--new-business", "--book-type", "--withheld", "--foreign-income", "--foreign-tax")
        if rev - exp > 0:
            KEYS = ["소득금액", "소득공제", "과세표준", "산출세액", "세액감면", "세액공제", "결정세액", "납부세액", "합계"]
            h1, _ = vals(core + ["--method=장부", f"--revenue={rev}", f"--expenses={exp}"]); h2, _ = vals(core + [f"--business-income={rev - exp}"]); h3, _ = vals(core + ["--method=장부", f"--revenue={rev - exp}", "--expenses=0"])
            if h1 and h2 and h3:
                chk("income: --business-income B = 장부 수입 B·경비 0 (전 항목)", not same(h2, h3, keys=[k for k in set(h2) | set(h3)]), core + [f"--business-income={rev - exp}"], same(h2, h3))
                sm = any(a.startswith("--relief=") for a in core)   # 감면은 수입금액(소기업·소규모 창업) 기준이 있어 제외
                if not sm: chk("income: --business-income (수입−경비) = 장부 수입·경비 (세액 항목)", not same(h1, h2, keys=KEYS), core + ["--method=장부", f"--revenue={rev}", f"--expenses={exp}"], same(h1, h2, keys=KEYS))
            x = lu(1e5, 5e7)
            if not any(a.startswith(("--relief=", "--other-business-income", "--hometown", "--loss")) for a in core):
                j1, _ = vals(core + [f"--business-income={rev - exp}", f"--other-business-income={x}"]); j2, _ = vals(core + [f"--business-income={rev - exp + x}"])
                if j1 and j2: chk("income: --other-business-income X = 사업소득금액에 X 를 더한 것 (세액)", not same(j1, j2, keys=["과세표준", "산출세액", "결정세액", "납부세액", "합계"]), core + [f"--business-income={rev - exp}", f"--other-business-income={x}"], same(j1, j2, keys=["과세표준", "산출세액", "결정세액", "납부세액", "합계"]))
            # 공동사업: 전체 2R·2E 의 50% = 단독 R·E
            if not any(a.startswith(("--relief=", "--hometown")) for a in core):
                q1, _ = vals(core + ["--method=장부", f"--revenue={2 * rev}", f"--expenses={2 * exp}", "--joint-share=0.5"]); q2, _ = vals(core + ["--method=장부", f"--revenue={rev}", f"--expenses={exp}"])
                if q1 and q2: chk("income: 공동사업 지분 50% × (2R, 2E) = 단독 (R, E) (세액)", not same(q1, q2, keys=["과세표준", "산출세액", "결정세액"]), core + ["--method=장부", f"--revenue={2 * rev}", f"--expenses={2 * exp}", "--joint-share=0.5"], same(q1, q2, keys=["과세표준", "산출세액", "결정세액"]))
        w = int(get(base, "--withheld") or 0)
        if w and w % 100 == 0 and get(base, "--withheld-tax") is None:
            t1, _ = vals(base); t2, _ = vals(drop(base, "--withheld") + [f"--withheld-tax={w * 3 // 100}"])
            if t1 and t2: chk("income: --withheld W = --withheld-tax 3%·W (소득세 납부세액)", not same(t1, t2, keys=["결정세액", "납부세액"]), base, same(t1, t2, keys=["결정세액", "납부세액"]))
    # persons vs dependent
    n = R.choice([1, 2, 3]); b2 = drop(realgen.income(), "--persons", "--dependent", "--elderly=1", "--disabled=1", "--woman", "--single-parent")
    b2 = [a for a in b2 if a not in ("--elderly=1", "--disabled=1")]
    deps = [R.choice(["배우자:35:0", "직계비속:15", "직계존속:65:0", "직계비속:20:급여=5000000", "배우자:40:1000000"]) for _ in range(n)]
    p1, _ = vals(b2 + [f"--persons={n + 1}"]); p2, _ = vals(b2 + [f"--dependent={d}" for d in deps])
    if p1 and p2: chk("income: --persons N+1 = 요건을 채운 --dependent N명", not same(p1, p2, keys=["소득공제", "과세표준", "결정세액"]), b2 + [f"--dependent={d}" for d in deps], same(p1, p2, keys=["소득공제", "과세표준", "결정세액"]))
    # income late ↔ penalty
    lb = realgen.income(late=False)
    if get(lb, "--year") in ("2023", "2024", "2025"):
        yy = int(get(lb, "--year")); dl = {2023: "2024-05-31", 2024: "2025-06-02", 2025: "2026-06-01"}[yy]
        fd = dt.date.fromisoformat(dl) + dt.timedelta(days=R.choice([1, 20, 31, 60, 92, 150, 184, 300, 700]))
        pdt = fd + dt.timedelta(days=R.choice([0, 0, 10, 200]))
        L, rl = vals(lb + ["--late-filing", f"--filed={fd}", f"--paid={pdt}", f"--deadline={dl}"])
        if L and "기한후_가산세" in L and L["가산세"] == 0 and L["납부세액"] > 0 and L.get("장부의무") != "복식부기의무자" and "--book-type=복식부기" not in lb:
            Pn, rp = vals(["penalty", f"--year={yy}", f"--deadline={dl}", f"--unpaid={L['납부세액']}", f"--filed={fd}", f"--paid={pdt}"])
            if Pn: chk("income --late-filing 의 가산세 = penalty 명령(같은 미납세액·날짜)", Pn["가산세합계"] == L["기한후_가산세"], lb + ["--late-filing", f"--filed={fd}", f"--paid={pdt}", f"--deadline={dl}"], (L["납부세액"], L["기한후_가산세"], Pn["가산세합계"]))
    # ---------- depreciation ----------
    c = lu(1e5, 1e8); asset = R.choice(["비품", "차량", "노트북", "기구", "가구"]); yy = R.choice(YEARS); stt = realgen.rdate(R.choice([yy, yy - 1, yy - 2]))
    d1, _ = vals(["depreciation", f"--year={yy}", f"--cost={10 * c}", f"--start={stt}", f"--asset={asset}"]); d2, _ = vals(["depreciation", f"--year={yy}", f"--cost-incl={11 * c}", f"--start={stt}", f"--asset={asset}"])
    if d1 and d2: chk("depreciation: --cost 10c = --cost-incl 11c", not same(d1, d2), ["depreciation", f"--year={yy}", f"--cost-incl={11 * c}", f"--start={stt}", f"--asset={asset}"], same(d1, d2))
    # ---------- installment ----------
    due = lu(1e5, 1e9)
    i1, _ = vals(["installment", f"--year={y}", f"--due={10 * due}"]); i2, _ = vals(["installment", f"--year={y}", f"--due={10 * due}", f"--local={due}"])
    if i1 and i2: chk("installment: --local 생략 = 소득세의 10%", not same(i1, i2), ["installment", f"--year={y}", f"--due={10 * due}"], same(i1, i2))
    # ---------- other-income 순서 ----------
    ps = [lu(1e4, 5e6) for _ in range(R.choice([2, 3, 4]))]
    o1, _ = vals(["other-income", f"--year={y}"] + [f"--paid={p}" for p in ps]); o2, _ = vals(["other-income", f"--year={y}"] + [f"--paid={p}" for p in reversed(ps)])
    if o1 and o2: chk("other-income: 지급 건 순서를 바꿔도 같다", not same(o1, o2), ["other-income", f"--year={y}"] + [f"--paid={p}" for p in ps], same(o1, o2))
    # other-income → income 합산: 종합과세_추가세액 = income(base+기타) − income(base)
    # ---------- rent-deposit 기간 분할 ----------
    dep = lu(1e6, 3e9); m = R.randint(2, 11)
    import calendar
    mid = dt.date(y, m, R.randint(1, 28))
    hs = ["--housing"] if R.random() < .3 else []
    f1, _ = vals(["rent-deposit", f"--year={y}", f"--deposit={dep}", f"--from={y}-01-01", f"--to={y}-12-31"] + hs)
    f2, _ = vals(["rent-deposit", f"--year={y}", f"--deposit={dep}", f"--from={y}-01-01", f"--to={mid}"] + hs); f3, _ = vals(["rent-deposit", f"--year={y}", f"--deposit={dep}", f"--from={mid + dt.timedelta(days=1)}", f"--to={y}-12-31"] + hs)
    if f1 and f2 and f3: chk("rent-deposit: 기간을 둘로 나눈 합 = 전체 (±1원)", all(abs(f1[k] - f2[k] - f3[k]) <= 1 for k in ("소득세_간주임대료", "부가세_공급가액")), ["rent-deposit", f"--year={y}", f"--deposit={dep}", f"--from={y}-01-01", f"--to={mid}"] + hs, [(k, f1[k], f2[k], f3[k]) for k in f1])
    # ---------- vat-closure 순서 ----------
    cl = realgen.rdate(y); assets = [f"{R.choice(['건물', '기타'])}:{lu(1e5, 1e9)}:{realgen.rdate(R.choice([y, y - 1, y - 3, y - 8]))}" for _ in range(3)]
    c1, _ = vals(["vat-closure", f"--closed={cl}"] + [f"--asset={a}" for a in assets]); c2, _ = vals(["vat-closure", f"--closed={cl}"] + [f"--asset={a}" for a in reversed(assets)])
    if c1 and c2: chk("vat-closure: 자산 순서를 바꿔도 같다", not same(c1, c2), ["vat-closure", f"--closed={cl}"] + [f"--asset={a}" for a in assets], same(c1, c2))
    # ---------- penalty: 분납 0원 ----------
    pb = realgen.penalty()
    if get(pb, "--paid"):
        q1, _ = vals(pb); q2, _ = vals(pb + [f"--partial={get(pb, '--paid')}:0"])
        if q1 and q2: chk("penalty: 0원 분납을 넣어도 같다", not same(q1, q2), pb + [f"--partial={get(pb, '--paid')}:0"], same(q1, q2))
        u = int(get(pb, "--unpaid")); h = u // 2
        if "--notice-date" not in " ".join(pb) and h > 0:
            q3, _ = vals(pb + [f"--partial={get(pb, '--paid')}:{h}"])
            if q1 and q3: chk("penalty: 같은 날 나눠 낸 것 = 한 번에 낸 것 (±2원)", not same(q1, q3, tol=2), pb + [f"--partial={get(pb, '--paid')}:{h}"], same(q1, q3, tol=2))
    # ---------- report.py ↔ calc.py ----------
    sub = R.choice(list(SUBS)); argv = realgen.gen(sub)
    st, r = call(argv)
    if st == "ok":
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                a = P.parse_args([str(x) for x in argv]); doc = calc.checked(a, report.build)
            table = r.markdown().split("\n", 1)[1].strip()
            import re as _re
            norm = lambda s: _re.sub(r"오늘|\d{4}-\d{2}-\d{2}", "", s)
            chk("report.py: calc.py 와 같은 표를 싣는다", table in doc, argv, "표 불일치")
        except SystemExit as e:
            chk("report.py: calc.py 가 되는 입력에 안내문으로 멈추지 않는다", "정하지 못했습니다" in str(e) or False, argv, "SystemExit: " + str(e)[:200])
        except Exception as e:
            w = traceback.extract_tb(e.__traceback__)[-1]
            chk("report.py: Traceback 없음", False, argv, f"{type(e).__name__}: {str(e)[:150]} @ {os.path.basename(w.filename)}:{w.lineno}")
        else:
            cnt["report.py: Traceback 없음"] += 1

print(f"seed {seed}: 검사 {sum(cnt.values())}, 위반 {sum(len(v) for v in bad.values())}")
for k in cnt: print(f"  {k}: {cnt[k]} / 위반 {len(bad.get(k, []))}")
for k, v in bad.items():
    v.sort(key=lambda t: len(t[0]))
    sigs = collections.Counter(str(d)[:60] for _, d in v)
    print("\n##", k, "n=", len(v), "| 유형:", sigs.most_common(4))
    for argv, d in v[:3]: print("   ", cmdline(argv)[:700], "\n      →", str(d)[:500])
