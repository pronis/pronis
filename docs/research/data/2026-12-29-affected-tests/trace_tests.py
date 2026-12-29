"""Which tracked files each root test opens or executes, child processes included.

    python3 docs/research/data/2026-12-29-affected-tests/trace_tests.py <output folder>

Run it unsandboxed from a clean checkout, after one normal run of the suite: a warm .pyc is how
an import is told from a test that reads a source file as text. Writes trace2.json. Each test file
runs under its own strace; tracemark.py opens a marker path before each test, so a read is given
to the test that made it. It took 840 s with six at once (2026-12-29, Galaxy Book under load).
Two files behave differently under strace: policy/test_tab_sandbox.py fails, and
boot/test_box_arrival.py failed once. Why it exists: ../../2026-12-29-affected-tests.md.
"""
import concurrent.futures as cf, json, re, subprocess, sys, time, os
from pathlib import Path
R = Path(subprocess.run(["git","rev-parse","--show-toplevel"],capture_output=True,text=True,check=True).stdout.strip()); S = Path(sys.argv[1])
tracked = set(subprocess.run(["git","ls-files"],cwd=R,capture_output=True,text=True).stdout.split("\n")) - {""}
tests = [t for t in tracked if re.search(r"(^|/)test_[^/]*\.py$", t) and t.split("/")[0] in ("machine","background","memory")
         and not t.startswith("machine/bench/") and "fixtures" not in t and Path(t).name not in ("test_install.py","test_install_sh.py")]
PAT = re.compile(r'(openat|open|execve)\((?:(?:AT_FDCWD|\d+)<([^>]*)>, )?"([^"]*)"')
def one(t):
    out = S/"tr"/(t.replace("/","_")+".tr"); out.parent.mkdir(exist_ok=True)
    t0=time.time()
    p = subprocess.run(["strace","-f","--seccomp-bpf","-qq","-y","-s","600","-e","trace=openat,open,execve","-o",str(out),
        "engine/.venv/bin/python","-m","pytest","-q","-p","no:cacheprovider","-p","tracemark",t],cwd=R,capture_output=True,text=True,timeout=1500,env={**os.environ,"PYTHONPATH":str(Path(__file__).parent)})
    main=None; cur=""; deps={}; imports=set()
    for l in out.open(errors="replace"):
        pid=l.split(" ",1)[0]; main=main or pid
        m=PAT.search(l)
        if not m: continue
        if m[3].startswith("/TESTMARK/"): cur=m[3][10:]; continue
        if " = -1 " in l: continue
        a=m[3]; q=os.path.normpath(a if a.startswith("/") else f"{m[2] or R}/{a}")
        if not q.startswith(str(R)+"/"): continue
        rel=q[len(str(R))+1:]
        src=re.sub(r"__pycache__/([^/]+)\.cpython-\d+(?:\.opt-\d)?(?:-pytest-[\d.]+)?\.pyc.*$",r"\1.py",rel)
        if src not in tracked: continue
        if pid==main and src!=rel: imports.add(src)
        else: deps.setdefault(cur,set()).add(src)
    out.unlink()
    return t,{"rc":p.returncode,"secs":round(time.time()-t0,2),"imports":sorted(imports),"deps":{k:sorted(v) for k,v in deps.items()},"tail":p.stdout.strip().split("\n")[-1]}
res={}
with cf.ThreadPoolExecutor(6) as ex:
    for t,r in ex.map(one,sorted(tests)): res[t]=r
(S/"trace2.json").write_text(json.dumps(res))
print(len(res),"files; failed:",[(t,r["tail"]) for t,r in res.items() if r["rc"]])
