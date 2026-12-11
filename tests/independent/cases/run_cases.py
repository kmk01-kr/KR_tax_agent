import subprocess, json, sys, shlex, os, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[3]
def run(cmd, keys=None, steps=None, warn=False):
    env=dict(os.environ, PYTHONIOENCODING="utf-8")
    p=subprocess.run([sys.executable,"tools/calc.py","--json"]+shlex.split(cmd),cwd=str(ROOT),capture_output=True,text=True,encoding="utf-8",env=env)
    if p.returncode!=0 or not p.stdout.strip().startswith("{"):
        print("CMD",cmd,"\n  ERR",(p.stdout+p.stderr).strip()[:400]); return None
    j=json.loads(p.stdout)
    v=j["값"]
    out={k:v.get(k) for k in keys} if keys else v
    print("CMD",cmd); print("  ",json.dumps(out,ensure_ascii=False))
    if steps:
        for s in j["단계"]:
            if any(x in s["항목"] for x in steps): print("   ·",s["항목"],s["금액"],"|",s["산식"][:150])
    if warn:
        for k in [x for x in j if x not in ("값","단계","제목")]:
            for w in j.get(k,[]): print("   !",w[:200])
    return j
if __name__=="__main__":
    for line in open(sys.argv[1],encoding="utf-8"):
        line=line.strip()
        if not line or line.startswith("#"): print(line); continue
        cmd,_,st=line.partition("||")
        run(cmd.strip(),None,[x for x in st.strip().split(",") if x] or None, warn="!w" in line)
