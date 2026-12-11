import collections
from fuzz1 import *
random.seed(3)
for sub in SUBS:
    keys = collections.OrderedDict(); items = collections.OrderedDict()
    for i in range(300):
        argv = gen(sub, 1.0); st, r = call(argv)
        if st != "ok": continue
        for k, v in r.values.items(): keys.setdefault(k, v)
        for s in r.steps: items.setdefault(re.sub(r"[\d,\.]+", "#", s.항목)[:40] if False else s.항목[:40], 1)
    print("==", sub); print("   values:", dict(list(keys.items())[:60]))
    print("   steps:", list(items)[:70])
