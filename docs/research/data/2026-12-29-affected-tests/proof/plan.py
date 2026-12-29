"""Past commits whose code change (not its tests or docs) undoes cleanly on HEAD, in batches that touch
different files: patch/*.diff and batches.json in WORK.   REPO=... WORK=... python3 plan.py [500]"""
import json,os,re,subprocess,sys
from pathlib import Path
S=Path(os.environ["WORK"]); R=Path(os.environ["REPO"]); (S/"patch").mkdir(exist_ok=True); env={**os.environ,"GIT_INDEX_FILE":str(S/"idx")}
g=lambda *a:subprocess.run(["git",*a],cwd=R,env=env,capture_output=True)
g("read-tree","HEAD"); files={}; B=[]
for c in g("log",f"-{sys.argv[1] if len(sys.argv)>1 else 500}","--no-merges","--format=%h").stdout.decode().split():
    ch=[p for p in g("diff-tree","--no-commit-id","--name-only","-r",c).stdout.decode().split("\n") if p]
    src=[p for p in ch if not re.search(r"(^|/)(test_[^/]*\.py|conftest\.py)$|\.md$",p)]
    if not src or not any(re.match(r"(machine|background|memory)/(.*/)?test_[^/]*\.py$",p) and not re.match(r"machine/bench/|.*install/test_install",p) for p in ch): continue
    d=S/"patch"/f"{c}.diff"; d.write_bytes(g("diff","--binary",f"{c}^",c,"--",*src).stdout)
    if g("apply","-R","--check","--cached",str(d)).returncode: d.unlink(); continue
    files[c]=set(src)
for c in files:
    for b in B:
        if len(b)<8 and not any(files[c]&files[x] for x in b): b.append(c); break
    else: B.append([c])
(S/"idx").unlink(); (S/"batches.json").write_text(json.dumps(B)); print(len(files),"commits in batches of",[len(b) for b in B])
