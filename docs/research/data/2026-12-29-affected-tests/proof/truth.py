"""Which tests really fail when a past commit's code is undone: full suite per batch, then each failure alone per commit.

    REPO=... WORK=... python3 truth.py <number of batches>

Resumable: a run whose log exists is not run again, and each waits for 3 GB of free memory."""
import concurrent.futures as cf, json, os, subprocess, sys, time
from pathlib import Path
H=Path(__file__).resolve().parent; S=Path(os.environ["WORK"]); T=S/"truth"; T.mkdir(exist_ok=True)
SUITE=["machine","background","memory","--ignore=machine/install/test_install.py","--ignore=machine/install/test_install_sh.py","--ignore=machine/bench","-n","4"]
def run(tag,commits,args):
    out=T/f"{tag}.fail"; out.write_text(""); af=T/f"{tag}.args"; af.write_text("\n".join(args))
    ap=" && ".join(f"git apply -R {S}/patch/{c}.diff" for c in commits) or "true"
    sh=f"({ap}) || exit 99; PYTHONPATH={H}/plug FAILOUT={out} engine/.venv/bin/python -m pytest -q -p no:cacheprovider -p failout --tb=line --continue-on-collection-errors @{af}"
    t=time.time(); p=subprocess.run([str(H/"ov.sh"),"sh","-c",sh],capture_output=True,text=True)
    (T/f"{tag}.log").write_text(p.stdout+p.stderr)
    assert p.returncode in (0,1,5),(tag,p.returncode,(p.stdout+p.stderr)[-800:])
    return sorted(set(out.read_text().split("\n"))-{""}),round(time.time()-t),(p.stdout.strip().split("\n") or [""])[-1]

def mem(): return int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvailable")).split()[1])//1024
def cached(tag,commits,args):
    """Resumable: a run whose log exists has finished; waits for free memory before starting one."""
    if not (T/f"{tag}.log").exists():
        for _ in range(120):
            if mem()>3000: break
            time.sleep(5)
        else: raise SystemExit(f"stopped before {tag}: only {mem()} MB free")
        run(tag,commits,args)
    return sorted(set((T/f"{tag}.fail").read_text().split("\n"))-{""})
B=json.loads((S/"batches.json").read_text()); N=int(sys.argv[1]); base=cached("base",[],SUITE); per={}; allf=set(); jobs=[]
for i,b in enumerate(B[:N]):
    f=[t for t in cached(f"batch{i}",b,SUITE+[f"--deselect={t}" for t in base]) if t not in base]; allf|=set(f); jobs+=[(c,f) for c in b]; print("batch",i,"new failures",len(f),flush=True)
def solo(j): return j[0],(cached("solo-"+j[0],[j[0]],j[1]) if j[1] else [])
with cf.ThreadPoolExecutor(3) as ex: per=dict(ex.map(solo,jobs))
flaky=cached(f"recheck{N}",[],sorted(allf)) if allf else []
(S/"truth.json").write_text(json.dumps({"base":base,"flaky":flaky,"per":per})); print("commits with a failing test:",sum(bool(v) for v in per.values()),"of",len(per),"| also failing on clean code:",flaky)
