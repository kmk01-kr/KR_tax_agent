import collections, re, sys
from fuzz1 import *
random.seed(5)
for sub in sys.argv[1].split(","):
    c = collections.Counter(); ex = {}
    for i in range(300):
        argv = gen(sub, 1.0); st, r = call(argv)
        if st in ("exit", "argerr"):
            k = re.sub(r"[\d,.\-]+", "#", str(r))[:130].replace("\n", " "); c[k] += 1; ex[k] = argv
    print("==", sub, SIMPLE_KEYS if sub == "vat-simple" else "")
    for k, v in c.most_common(8): print("   ", v, k, "\n        ", cmdline(ex[k])[:300])
