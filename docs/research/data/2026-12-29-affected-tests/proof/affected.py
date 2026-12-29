"""Select the tests a change can affect, from the recorded map. select(old, new) with {path: text or None}."""
import ast, collections, json, os, re, sys
from pathlib import Path
from coverage import CoverageData
F=(ast.FunctionDef,ast.AsyncFunctionDef)
def strip(b): return b[1:] if b and isinstance(b[0],ast.Expr) and isinstance(getattr(b[0],"value",None),ast.Constant) and isinstance(b[0].value.value,str) else b
def parts(src):
    """({qualname: body dump}, {qualname: (first body line, last line)}, top-level dump with bodies removed, plain top-level names)"""
    tree=ast.parse(src); body={}; span={}; plain=set()
    def walk(n,pre):
        for c in list(ast.iter_child_nodes(n)):
            if isinstance(c,F):
                q=pre+c.name; b=strip(c.body)
                body[q]=body.get(q,"")+"\n".join(ast.dump(x) for x in b); s=span.get(q)
                lo=(b or c.body)[0].lineno; span[q]=(min(lo,s[0]) if s else lo,max(c.end_lineno,s[1]) if s else c.end_lineno)
                if not pre and n is tree and not c.decorator_list: plain.add(q)
                c.body=[]
            elif isinstance(c,ast.ClassDef): c.body=strip(c.body); walk(c,pre+c.name+".")
            else: walk(c,pre)
    walk(tree,""); tree.body=strip(tree.body)
    return body,span,tree,plain
class Map:
    def __init__(s,S,snap):
        s.tr=json.loads((S/"map.json").read_text()); D=collections.defaultdict
        s.content,s.coll,s.exists,s.list,s.imp,s.hit,s.byfile=D(set),D(set),D(set),D(set),D(set),D(set),D(set)
        s.atimport=set(); s.measured=set(); s.always=set(); root=None
        for t,r in s.tr.items():
            s.always|=set(r["failed"])
            for p in r["imports"]: s.imp[p].add(t)
            for k,v in r["deps"].items():
                who=k or t
                for kind,ps in v.items():
                    for p in ps: getattr(s,kind)[p].add(who)
                if k: s.byfile[t].add(k)
            d=CoverageData(str(S/"rec"/(t.replace("/","_")+".cov"))); d.read()
            for f in d.measured_files():
                rel=os.path.relpath(f,os.environ["REPO"])
                if not (snap/rel).exists(): continue
                if rel not in s.measured: s.measured.add(rel)
                sp=s.spans(snap,rel); by=d.contexts_by_lineno(f)
                for q,(a,b) in sp.items():
                    for ln,cs in by.items():
                        if a<=ln<=b:
                            for c in cs:
                                if c: s.hit[rel,q].add(c.split("|")[0]); s.byfile[t].add(c.split("|")[0])
                                else: s.atimport.add((rel,q))
        assert s.hit and s.content
    _sp={}
    def spans(s,snap,rel):
        if rel not in s._sp:
            try: s._sp[rel]=parts((snap/rel).read_text())[1]
            except SyntaxError: s._sp[rel]={}
        return s._sp[rel]
    def expand(s,who): return set().union(*[s.byfile[w] if w in s.tr else {w} for w in who]) if who else set()
    def select(s,old,new,listing=True):
        """old/new: {path: text|None}. Returns {test: why}."""
        out={}
        def add(ts,why):
            for t in s.expand(ts): out.setdefault(t,why)
        add(s.always,"no recording")
        for p in new:
            o,n=old[p],new[p]
            if o==n: continue
            add(s.content[p],f"reads {p}")
            if p in s.tr: add({p},"changed test")
            if o is None or n is None:
                add(s.exists[p],f"looks for {p}")
                if listing: add(s.list[os.path.dirname(p) or "."],f"lists folder of {p}")
            if not p.endswith(".py") or o is None: continue
            if n is None or p not in s.measured: add(s.imp[p],f"imports {p}"); continue
            try: bo,_,to,_=parts(o); bn,_,tn,pl=parts(n)
            except SyntaxError: add(s.imp[p],f"imports {p}"); continue
            fresh={q for q in bn if q not in bo and q in pl}
            tn.body=[x for x in tn.body if not (isinstance(x,F) and x.name in fresh)]
            if ast.dump(to)!=ast.dump(tn): add(s.imp[p],f"imports {p}, top level changed"); continue
            for q in bo:
                if bo[q]!=bn.get(q):
                    add(s.imp[p] if (p,q) in s.atimport else s.hit[p,q],f"runs {p}:{q}")
        return out
