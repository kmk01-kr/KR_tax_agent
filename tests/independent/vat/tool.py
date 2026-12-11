# -*- coding: utf-8 -*-
"""저장소 계산기 호출 래퍼 (검증 대상). 구현은 읽지 않고 run()만 부른다."""
import sys, io, contextlib
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import calc
_parser = calc.build_parser()
class R:
    def __init__(s, values=None, steps=None, warnings=None, notes=None, error=None):
        s.values=values or {}; s.steps=steps or []; s.warnings=warnings or []; s.notes=notes or []; s.error=error
    def step(s, key):
        return [x for x in s.steps if key in x.항목]
def run(args):
    args=[str(a) for a in args]
    buf=io.StringIO()
    try:
        with contextlib.redirect_stderr(buf), contextlib.redirect_stdout(buf):
            r = calc.run(_parser.parse_args(args))
        return R(dict(r.values), list(r.steps), list(r.warnings), list(r.notes))
    except SystemExit as e:
        return R(error="SystemExit: %s %s" % (e, buf.getvalue()[:300]))
    except Exception as e:
        return R(error="%s: %s" % (type(e).__name__, e))
def show(args):
    r=run(args)
    print("ARGS", " ".join(str(a) for a in args))
    if r.error: print("  ERROR", r.error); return r
    print("  values", r.values)
    for s in r.steps: print("   ", s.항목, "|", s.금액, "|", s.산식, "|", s.근거)
    for w in r.warnings: print("  W:", w[:200])
    return r
if __name__=="__main__":
    show(sys.argv[1:])
