"""One pass, strace and coverage together: what each root test touched. Run inside ov.sh.

    ov.sh python3 record.py $WORK [test file ...]

Writes map.json and rec/*.cov. 1186 s for the root suite, nearly all of it background/test_coder.py,
which starts git thousands of times: a real recorder splits that file."""
import concurrent.futures as cf, json, os, re, subprocess, sys, time
from pathlib import Path
R=Path.cwd(); S=Path(sys.argv[1]); PY="engine/.venv/bin/python"
tracked=set(subprocess.run(["git","ls-files"],capture_output=True,text=True,check=True).stdout.split("\n"))-{""}
tests=[t for t in tracked if re.search(r"(^|/)test_[^/]*\.py$",t) and t.split("/")[0] in ("machine","background","memory")
       and not t.startswith("machine/bench/") and "fixtures" not in t and Path(t).name not in ("test_install.py","test_install_sh.py")]
OPEN={"open","openat","execve"}
PAT=re.compile(r'^(\d+)\s+(?:\[[^]]*\]\s*)?(\w+)\((?:(?:AT_FDCWD|\d+)<([^>]*)>, )?"([^"]*)"')
PYC=re.compile(r"__pycache__/([^/]+)\.cpython-\d+(?:\.opt-\d)?(?:-pytest-[\d.]+)?\.pyc.*$")
SKIP=("engine/","EvolveJarvis/",".git/")
def one(t):
    n=t.replace("/","_"); out=S/"rec"/(n+".tr"); t0=time.time()
    p=subprocess.run(["strace","-f","--seccomp-bpf","-qq","-y","-s","600","-e","signal=none","-e","trace=openat,open,execve,newfstatat,statx,access,faccessat2,readlink,readlinkat","-o",str(out),
        PY,"-m","pytest","-q","-p","no:cacheprovider","-p","tracemark","-rfE","--cov=machine","--cov=background","--cov=memory","--cov-context=test","--cov-report=",t],
        capture_output=True,text=True,timeout=1500,env={**os.environ,"PYTHONPATH":str(Path(__file__).resolve().parent/"plug"),"COVERAGE_FILE":str(S/"rec"/(n+".cov"))})
    main=None; cur=""; imports=set(); deps={}
    add=lambda kind,v: deps.setdefault(cur,{}).setdefault(kind,set()).add(v)
    for l in out.open(errors="replace"):
        m=PAT.match(l)
        if not m: continue
        pid,call,base,a=m.groups(); main=main or pid
        if a.startswith("/TESTMARK/"): cur=a[10:].replace("\\\\","\\"); continue  # strace doubles a backslash
        q=os.path.normpath(a if a.startswith("/") else f"{base or R}/{a}")
        if not q.startswith(str(R)+"/"): 
            if q==str(R) and "O_DIRECTORY" in l: add("list",".")
            continue
        rel=q[len(str(R))+1:]
        if rel.startswith(SKIP): continue
        src=PYC.sub(r"\1.py",rel)
        if " = -1 " in l:
            if src==rel: add("exists",rel)
        elif "O_DIRECTORY" in l: add("list",rel)
        elif src in tracked:
            if call not in OPEN: add("exists",src) if src==rel else None
            elif pid==main and src!=rel: imports.add(src)
            else: add("content",src)
    out.unlink()
    bad=re.findall(r"^(?:FAILED|ERROR) (\S+)",p.stdout,re.M)
    return t,{"rc":p.returncode,"secs":round(time.time()-t0,1),"failed":bad,"imports":sorted(imports),"deps":{k:{a:sorted(b) for a,b in v.items()} for k,v in deps.items()}}
first=["machine/boot/test_box_arrival.py","background/test_coder.py","machine/backup/test_recovery.py","background/test_coder_look.py","machine/install/test_web_sh.py"]
tests=sys.argv[2:] or tests
tests=[t for t in first if t in tests]+sorted(set(tests)-set(first)); res={}
with cf.ThreadPoolExecutor(10) as ex:
    for t,r in ex.map(one,tests): res[t]=r
(S/"map.json").write_text(json.dumps(res)); print(len(res),"test files; failing:",[f for r in res.values() for f in r["failed"]])
