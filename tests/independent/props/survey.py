"""성질 3(산식 재계산)·4(범위) 전수 조사: 무작위 유효 입력의 모든 결과에서
 - values 의 음수/NaN/비정수 키
 - steps 의 음수 금액 항목
 - 산식 문자열이 순수 산술식이면 다시 계산해 금액과 비교 (설명이 섞인 산식은 숫자·연산자만 남겨 '느슨하게' 비교)
"""
import sys, re, math, collections, json
from fuzz1 import *

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
ENV = {"min": min, "max": max, "__builtins__": {}}


def pre(s):
    t = s.replace("×", "*").replace("−", "-").replace("÷", "/").replace("–", "-")
    t = NUM.sub(lambda m: m.group(0).replace(",", ""), t)
    t = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", t)
    t = re.sub(r"(\d+)분의\s*(\d+)", r"(\2/\1)", t)
    return t


def to_expr(s):
    """산식 → 파이썬 식 (순수 산술일 때만), 아니면 None"""
    if not s.strip() or not re.search(r"\d", s): return None
    t = pre(s.strip())
    if not re.fullmatch(r"(?:[\d\.\+\-\*/\(\)\s,]|min|max)+", t): return None
    if not re.search(r"[\+\-\*/]|min|max", t): return None
    return t


def loose_exprs(s):
    """한글 설명을 지우고 남은 것이 산술식이면 후보로. '=' '→' ';' '—' 로 나눈 조각마다."""
    out = []
    for piece in re.split(r"=|→|;|—|:", pre(s)):
        p = re.sub(r"\([^()\d]*\)", " ", piece)          # 숫자 없는 괄호 설명 제거
        p = p.replace("min(", "\x01(").replace("max(", "\x02(")
        p = re.sub(r"[^\d\.\+\-\*/\(\)\s,\x01\x02]", " ", p)
        p = p.replace("\x01", "min").replace("\x02", "max").strip(" ,")
        if not re.search(r"\d\s*[\+\-\*/]\s*[\d\(]|min|max", p): continue
        if re.search(r"\d\s+\d|\)\s*\(|\d\s*\(|\)\s*\d|\d\s+\.|,\s*,", p): continue   # 숫자가 나란히 = 설명이 끼어 있던 자리
        if ("," in p) and not re.search(r"min|max", p): continue
        try:
            v = eval(p, ENV)
        except Exception:
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool): out.append((p, v))
    return out


def norm_item(x):
    return re.sub(r"[\d,\.]+", "#", x)[:60]


if __name__ == "__main__":
    seed = int(sys.argv[1]); N = int(sys.argv[2]); ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else None
    random.seed(seed)
    neg_vals = collections.defaultdict(lambda: [0, None, None]); nan_vals = collections.defaultdict(list)
    neg_steps = collections.defaultdict(lambda: [0, None, None])
    form_bad = collections.defaultdict(lambda: [0, None]); form_ok = collections.Counter(); form_seen = collections.Counter()
    nres = 0; nsteps = 0; nform = 0; nloose = 0; loose_ok = collections.Counter(); loose_bad = collections.defaultdict(lambda: [0, None])
    for sub in SUBS:
        if ONLY and sub not in ONLY: continue
        for i in range(N):
            argv = gen(sub, 0.97)
            st, r = call(argv)
            if st != "ok": continue
            nres += 1
            for k, v in r.values.items():
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)): nan_vals[(sub, k)].append(argv)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0:
                    e = neg_vals[(sub, k)]; e[0] += 1
                    if e[1] is None or len(argv) < len(e[1]): e[1] = argv; e[2] = v
            for s in r.steps:
                nsteps += 1
                if s.금액 is not None and isinstance(s.금액, (int, float)) and s.금액 < 0:
                    e = neg_steps[(sub, norm_item(s.항목))]; e[0] += 1
                    if e[1] is None or len(argv) < len(e[1]): e[1] = argv; e[2] = s.금액
                if s.금액 is None or not s.산식 or isinstance(s.금액, float) and math.isnan(s.금액): continue
                key = (sub, norm_item(s.항목))
                form_seen[key] += 1
                ex = to_expr(s.산식)
                if ex is None:
                    ls = loose_exprs(s.산식)
                    if ls:
                        nloose += 1
                        if any(abs(v - abs(s.금액)) <= max(1.0, abs(v) * 1e-9) + 0.5 for p, v in ls): loose_ok[key] += 1
                        else:
                            e = loose_bad[key]; e[0] += 1
                            if e[1] is None or len(argv) < len(e[1][0]): e[1] = (argv, s.항목, s.금액, s.산식, ls)
                    continue
                try:
                    val = eval(ex, ENV)
                except Exception:
                    continue
                nform += 1
                tol = max(1.0, abs(val) * 1e-9)
                if abs(val - abs(s.금액)) <= tol + 0.5 or abs(val - s.금액) <= tol + 0.5: form_ok[key] += 1
                else:
                    e = form_bad[key]; e[0] += 1
                    cand = (argv, s.항목, s.금액, s.산식, val)
                    if e[1] is None or len(argv) < len(e[1][0]): e[1] = cand
    print(f"seed {seed}: 결과 {nres}, 단계 {nsteps}, 산식 재계산(순수) {nform}, (느슨) {nloose}, 산식 있는 항목 종류 {len(form_seen)}, 재계산된 항목 종류 {len(set(form_ok) | set(form_bad) | set(loose_ok) | set(loose_bad))}")
    print("\n=== NaN/inf 값 ===")
    for k, v in nan_vals.items(): print(k, len(v), cmdline(min(v, key=len)))
    print("\n=== 음수 values ===")
    for k, e in sorted(neg_vals.items()): print(k, "n=", e[0], "v=", e[2], "|", cmdline(e[1])[:400])
    print("\n=== 음수 steps ===")
    for k, e in sorted(neg_steps.items()): print(k, "n=", e[0], "v=", e[2], "|", cmdline(e[1])[:400])
    print("\n=== 산식 재계산 불일치 ===")
    for k, e in sorted(form_bad.items()):
        a = e[1]
        print(k, f"bad={e[0]} ok={form_ok[k]}", "\n    항목:", a[1], "| 금액:", a[2], "| 산식:", a[3], "| 재계산:", round(a[4], 3), "\n    ", cmdline(a[0])[:500])
    print("\n=== 느슨한 산식 재계산 불일치 (설명 섞인 산식) ===")
    for k, e in sorted(loose_bad.items()):
        a = e[1]
        print(k, f"bad={e[0]} ok={loose_ok[k]}", "\n    항목:", a[1], "| 금액:", a[2], "| 산식:", a[3][:260], "| 후보:", [(p[:80], round(v, 2)) for p, v in a[4]][:3], "\n    ", cmdline(a[0])[:420])
