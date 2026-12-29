"""Compare what the map selects for each undone commit with what really failed."""
import json,os,re,subprocess,collections,statistics as st
from pathlib import Path
import affected
S=Path(os.environ["WORK"]); R=Path(os.environ["REPO"]); snap=S/"snap"
g=lambda *a:subprocess.run(["git",*a],cwd=R,capture_output=True)
dur=collections.Counter()
for l in (S/"base.txt").read_text().splitlines():
    m=re.match(r"([\d.]+)s (?:call|setup|teardown)\s+(\S.*)$",l)
    if m: dur[m[2]]+=float(m[1])
M=affected.Map(S,snap); T=json.loads((S/"truth.json").read_text()); skip=set(T["base"])|set(T["flaky"])
def undone(c):
    """{path: text|None} before and after undoing c on the snapshot"""
    import tempfile,shutil
    d=(S/"patch"/f"{c}.diff"); ps=set()
    for l in d.read_text(errors="replace").splitlines():
        if l.startswith("diff --git a/"): ps.add(l.split(" b/")[-1])
        if l.startswith("rename from "): ps.add(l[12:])
    with tempfile.TemporaryDirectory(dir=S) as t:
        t=Path(t); rd=lambda b,p:(b/p).read_text(errors="replace") if (b/p).is_file() else None
        for p in ps:
            if (snap/p).is_file(): (t/p).parent.mkdir(parents=True,exist_ok=True); shutil.copy(snap/p,t/p)
        r=subprocess.run(["git","apply","-R",str(d)],cwd=t,capture_output=True,text=True,env={"PATH":"/usr/bin:/bin","GIT_CEILING_DIRECTORIES":str(S)}); assert r.returncode==0,r.stderr
        return {p:rd(snap,p) for p in ps},{p:rd(t,p) for p in ps}
ctl=affected.Map(S,snap); ctl.content.clear(); ctl.exists.clear(); ctl.list.clear(); cm=[]; why=collections.Counter()
rows=[]; print("tests in map",sum(map(len,M.byfile.values())),"always run",len(M.always))
for c,f in T["per"].items():
    o,n=undone(c); sel=M.select(o,n); lean=M.select(o,n,listing=False)
    # a failing test file that no longer imports counts as each of its tests
    f=[t for t in f if t not in skip]; hit=lambda s,t: t in s or (t in M.byfile and M.byfile[t]&set(s))
    cs=ctl.select(o,n); cm+=[(c,t) for t in f if not hit(cs,t)]
    for t in f: why[re.sub(r'[\w./-]+\.\w+(:\S+)?|/\S+','X',sel.get(t,'whole file'))]+=1
    sel={t:w for t,w in sel.items() if t not in M.always}; lean={t:w for t,w in lean.items() if t not in M.always}
    miss=[t for t in f if not hit(sel,t)]
    rows.append((c,len(f),len(sel),sum(dur[t] for t in sel),miss,[t for t in f if not hit(lean,t)],sum(dur[t] for t in lean),len(lean)))
    print(c,"failing",len(f),"selected",len(sel),f"{rows[-1][3]:.0f}s","MISSED "+str(miss[:4]) if miss else "")
k=[r for r in rows if r[1]]; tot=sum(r[1] for r in k); ms=sum(len(r[4]) for r in k)
print(f"\ncommits with failures {len(k)} of {len(rows)}; failing tests {tot}, selected {tot-ms}, missed {ms} in {sum(bool(r[4]) for r in k)} commits; without folder listings missed {sum(len(r[5]) for r in k)}")
print("selected tests median",st.median(r[2] for r in rows),"test-seconds median",round(st.median(r[3] for r in rows),1),"p90",round(sorted(r[3] for r in rows)[int(.9*len(rows))],1),"of",round(sum(dur.values())),"| without listings median",round(st.median(r[6] for r in rows),1))
print("control, functions and imports only: missed",len(cm),"in",len({c for c,_ in cm}),"commits, e.g.",cm[:3]); print("why the failing ones were selected",why.most_common())
json.dump(rows,open(S/"judged.json","w"))
