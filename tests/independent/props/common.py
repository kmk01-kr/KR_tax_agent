import sys, io, json, random, argparse, contextlib, traceback, os
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / "output" / "independent"     # 결과 JSON (Git 제외)
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "tools"))
os.chdir(ROOT)
import calc
P = calc.build_parser()
SUBS = next(a for a in P._actions if isinstance(a, argparse._SubParsersAction)).choices


def call(argv, use_checked=True):
    """returns (status, result|msg). status: ok / exit / crash / argerr"""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            a = P.parse_args([str(x) for x in argv])
    except SystemExit as e:
        return "argerr", buf.getvalue()[-300:]
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            r = calc.checked(a, calc.run) if use_checked else calc.run(a)
            r.markdown()
            json.dumps({"v": r.values, "s": [s.__dict__ for s in r.steps]}, ensure_ascii=False)
        return "ok", r
    except SystemExit as e:
        return "exit", str(e)
    except RecursionError as e:
        return "crash", "RecursionError:  @ ?:0 ?"
    except Exception as e:
        tb = traceback.extract_tb(e.__traceback__)
        w = tb[-1]
        return "crash", f"{type(e).__name__}: {str(e)[:120]} @ {os.path.basename(w.filename)}:{w.lineno} {w.name}"


def V(argv):
    st, r = call(argv)
    return r if st == "ok" else None


def cmdline(argv):
    out = []
    for x in argv:
        x = str(x)
        out.append('"%s"' % x if (x == "" or any(c in x for c in " &|<>")) else x)
    return "python tools/calc.py " + " ".join(out)
