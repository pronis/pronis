"""Tests and test-seconds a selector would have run for past commits and past function edits.

    engine/.venv/bin/python docs/research/data/2026-12-29-affected-tests/replay.py <folder> 200

The folder holds three recordings of the same commit: trace2.json (trace_tests.py), plain.txt
(pytest --durations=0 --durations-min=0.01) and cov.data (pytest --cov --cov-context=test, with
COVERAGE_FILE set). The maps are HEAD's, so an old commit is judged by today's tests: an
approximation. It counts what would run, never whether a needed test was left out.
"""
import ast, json, os, re, subprocess, sys, statistics as st, collections
from pathlib import Path
from coverage import CoverageData
R=str(Path(subprocess.run(["git","rev-parse","--show-toplevel"],capture_output=True,text=True,check=True).stdout.strip())); S=Path(sys.argv[1]); N=int(sys.argv[2])
git=lambda *a: subprocess.run(["git",*a],cwd=R,capture_output=True,text=True).stdout
dur=collections.Counter()
for l in (S/"plain.txt").read_text().splitlines():
    m=re.match(r"([\d.]+)s (?:call|setup|teardown)\s+(\S.*)$",l)
    if m: dur[m[2]]+=float(m[1])
tr=json.loads((S/"trace2.json").read_text()); reads={t:set(r["imports"])|{t}|{p for v in r["deps"].values() for p in v} for t,r in tr.items()}
content=collections.defaultdict(set); coll=collections.defaultdict(set); imp=collections.defaultdict(set)
for t,r in tr.items():
    for p in r["imports"]: imp[p].add(t)
    for k,v in r["deps"].items():
        for p in v: (content[p].add(k) if k else coll[p].add(t))
assert reads and any(len(v)>1 for v in reads.values())
d=CoverageData(str(S/"cov.data")); d.read()
covroot=os.path.commonpath(d.measured_files())  # the checkout it was recorded in, not always this one
def funcs(src):
    out={}; mod=set(range(1,src.count("\n")+2))
    def walk(n,p):
        for c in ast.iter_child_nodes(n):
            if isinstance(c,(ast.FunctionDef,ast.AsyncFunctionDef)):
                q=p+c.name; out[q]=(c.lineno,c.end_lineno,c.body[0].lineno)
            elif isinstance(c,ast.ClassDef): walk(c,p+c.name+".")
            else: walk(c,p)
    walk(ast.parse(src),""); return out
hit={}; atimport=set(); covered=collections.defaultdict(set); tests=set()
for f in d.measured_files():
    rel=os.path.relpath(f,covroot)
    try: fn=funcs(Path(f).read_text())
    except Exception: continue
    by=d.contexts_by_lineno(f)
    for q,(a,b,body) in fn.items():
        s={c.split("|")[0] for ln,cs in by.items() if body<=ln<=b for c in cs if c}
        hit[rel,q]=s
        if any('' in cs for ln,cs in by.items() if body<=ln<=b): atimport.add((rel,q))
        for t in s: covered[rel].add(t.split("::")[0]); tests.add(t)
assert any(hit.values()), 'the coverage map is empty'
alltests=tests|set(dur); byfile=collections.defaultdict(set)
for t in alltests: byfile[t.split("::")[0]].add(t)
tot=sum(dur.values()); print("tests with map",len(alltests),"cpu-seconds",round(tot), "tracked reads per test file median",st.median(len(v) for v in reads.values()))
hub=collections.Counter(p for v in reads.values() for p in v); print("hubs",hub.most_common(25))
def changed(c,p):
    """changed function qualnames, or None = module level / unparsable"""
    out=set()
    new=git("show",f"{c}:{p}"); old=git("show",f"{c}^:{p}")
    try: fo,fn=funcs(old),funcs(new)
    except SyntaxError: return None
    for m in re.finditer(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@",git("diff","-U0",f"{c}^",c,"--",p),re.M):
        for f,src,a,n in ((fo,old,m[1],m[2]),(fn,new,m[3],m[4])):
            n=1 if n is None else int(n); L=src.split("\n")
            for ln in range(int(a),int(a)+n):
                if ln>len(L) or not L[ln-1].strip() or L[ln-1].lstrip().startswith("#"): continue
                q=[k for k,(x,y,_) in f.items() if x<=ln<=y]
                if not q: return None
                out|=set(q)
    return out
rows=[]
for c in git("log",f"-{N}","--no-merges","--format=%h").split():
    ch=[p for p in git("diff-tree","--no-commit-id","--name-only","-r",c).split("\n") if p]
    F={t for t in reads if reads[t]&set(ch)}; A=set().union(*[byfile[t] for t in F]) if F else set()
    B=set()
    for p in ch:
        B|=content[p]
        for t in coll[p]|({p} if p in reads else set()): B|=byfile[t]
        if not p.endswith(".py") or p in reads: continue
        q=changed(c,p)
        if q is None or any((p,k) not in hit or (p,k) in atimport for k in q):
            for t in imp[p]: B|=byfile[t]
        else:
            for k in q: B|=hit[p,k]
    py=any(p.endswith(".py") for p in ch)
    rows.append((c,len(ch),py,len(A),sum(dur[t] for t in A),len(B),sum(dur[t] for t in B)))
def show(name,r):
    if not r: return
    q=lambda i:[round(x,1) for x in (st.median(v[i] for v in r), sorted(v[i] for v in r)[int(.9*len(r))-1], st.mean(v[i] for v in r))]
    print(f"{name}: {len(r)} commits | file-level tests med/p90/mean {q(3)} cpu-s {q(4)} | function-level tests {q(5)} cpu-s {q(6)} | zero tests: {sum(v[5]==0 for v in r)}")
show("all",rows); show("touch .py",[r for r in rows if r[2]]); show("no .py",[r for r in rows if not r[2]])
fl=[t for t in reads if not reads[t]-{t}]; print("test files reading nothing:",fl[:5])
nonpy=sum(1 for t in reads if any(not p.endswith(".py") for p in reads[t])); print("test files reading a tracked non-.py file:",nonpy,"of",len(reads))
json.dump(rows,open(S/"rows.json","w"))

big=sorted(rows,key=lambda r:-r[6])[:12]
for r in big: print(r)
print("under 5 cpu-s:",sum(r[6]<5 for r in rows),"under 30:",sum(r[6]<30 for r in rows),"over 300:",sum(r[6]>300 for r in rows))

def sel(p,k):
    B=set(content[p])
    for t in coll[p]: B|=byfile[t]
    if (p,k) in atimport:
        for t in imp[p]: B|=byfile[t]
    return B|hit[p,k]
ed=collections.Counter(); modlevel=0
for c in git("log","-400","--no-merges","--format=%h").split():
    for p in git("diff-tree","--no-commit-id","--name-only","-r",c).split("\n"):
        if not p.endswith(".py") or p in reads or "/test_" in p: continue
        q=changed(c,p)
        if q is None: modlevel+=1; continue
        for k in q:
            if (p,k) in hit: ed[p,k]+=1
print("function edits in 400 commits:",sum(ed.values()),"distinct",len(ed),"| file changes touching module level:",modlevel)
def dist(name,L):
    L=sorted(L); g=lambda f:round(L[min(len(L)-1,int(f*len(L)))],1); print(name,"n",len(L),"p25",g(.25),"med",g(.5),"p75",g(.75),"p90",g(.9),"max",g(1))
S1={k:sel(*k) for k in ed}
dist("edited functions: tests",[len(S1[k]) for k in ed.elements()]); dist("edited functions: cpu-s",[sum(dur[t] for t in S1[k]) for k in ed.elements()])
print("under 5 cpu-s:",round(sum(sum(dur[t] for t in S1[k])<5 for k in ed.elements())/sum(ed.values())*100),"%  zero tests:",round(sum(not S1[k] for k in ed.elements())/sum(ed.values())*100),"%")
tc=collections.Counter()
for k in ed.elements():
    for t in content[k[0]]: tc[t.split('::')[0]]+=dur[t]
print("cost from whole-file readers:",[(a,round(b)) for a,b in tc.most_common(8)])
print("top files by edits",collections.Counter(k[0] for k in ed.elements()).most_common(8))
