"""List the tests a map leaves out in the checkout this runs in; each must pass there, however old the code.

    cd <worktree at an older commit>; python left_out.py <checkout holding background/affected.py> <map> <list to write>
    python -m pytest @<list>
"""
import sys,json;sys.path.insert(0,sys.argv[1]+"/background");import affected;from pathlib import Path
r=Path.cwd();m=affected.Map(Path(sys.argv[2]));t=affected.Tree(r,affected.python_for(r),m.known)
fs=affected.test_files(r);o=affected.select(m,t,fs)
fresh=[]
names={x for x,in m.db.execute("select distinct test from run") if "::" in x}
for f in fs: fresh+=[x for x in names if x.startswith(f+"::") and (f not in o.files or x in o.files[f])]
print(len(fs),"files; run",len(o.why),"left out",o.fresh,len(fresh)); Path(sys.argv[3]).write_text("\n".join(sorted(fresh)))
