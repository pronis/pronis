"""Break many things at once, then run every test the selection leaves out: none of them may fail.

`judge.py` asks whether the tests past commits broke are chosen, so it only sees breaks somebody made.
This breaks code at random: `modules` makes files raise when they are imported, `functions` makes functions raise
when they are called, `data` empties files that are not Python. A left-out test that fails, and passes once the tree
is put back, used something its record does not hold.

    cd <clean worktree the map was recorded in>; python seeded.py <map> modules|functions|data <how many> <seed> [workers [seconds]]

Tests recorded at more than `seconds` are not run (none are left aside by default): the installer's take most of a round.
"""
import ast, random, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "background"))
import affected

map_file, mode, count, seed = Path(sys.argv[1]).resolve(), sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
workers = sys.argv[5] if len(sys.argv) > 5 else "6"
longest = float(sys.argv[6]) if len(sys.argv) > 6 else float("inf")
root = Path.cwd()


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


assert not git("status", "--porcelain", "--untracked-files=no"), "the worktree has changes"
python = affected.python_for(root)
tests = affected.test_files(root)
map_ = affected.Map(map_file)
used = {p for p, in map_.db.execute("select distinct path from input where kind = 'file'")}
files = [f for f in git("ls-files").splitlines() if f in used and f not in tests and not f.endswith("conftest.py")
         and Path(f).is_file() and not Path(f).is_symlink() and f.endswith(".py") == (mode != "data")]
pick = random.Random(seed)
if mode == "functions":
    places = []
    for f in files:
        for node in ast.walk(ast.parse(Path(f).read_text())):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.body[0].lineno > node.lineno:
                places.append((f, node.name, node.body[0].lineno, node.body[0].col_offset))
    chosen = pick.sample(places, count)
    for f, _, line, indent in sorted(chosen, key=lambda p: -p[2]):
        text = Path(f).read_text().split("\n")
        text.insert(line - 1, " " * indent + "raise RuntimeError('seeded')")
        Path(f).write_text("\n".join(text))
else:
    chosen = pick.sample(files, count)
    for f in chosen:
        Path(f).write_text("" if mode == "data" else Path(f).read_text() + "\nraise RuntimeError('seeded')\n")


def run(names):
    listed = map_file.with_suffix(f".{mode}{seed}.txt")
    listed.write_text("\n".join(names))
    out = subprocess.run([python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-n", workers, "-rfE", "--tb=line", f"@{listed}"],
                         capture_output=True, text=True, check=False).stdout
    return [line.split(" - ")[0].split(" ", 1)[1] for line in out.splitlines() if line.startswith(("FAILED ", "ERROR "))], out.strip().splitlines()[-1]


try:
    out = affected.select(map_, affected.Tree(root, python), tests)
    known = {t for t, in map_.db.execute("select distinct test from run where seconds <= ?", (longest,)) if "::" in t}
    left_out = sorted(t for t in known if t not in out.why and t.split("::")[0] in tests)
    assert left_out, "everything was chosen: break less"
    failed, last = run(left_out)
finally:
    subprocess.run(["git", "checkout", "-q", "--", "."], check=True)
print(f"{mode} seed {seed}: broke {count}, {len(out.why)} chosen, {len(left_out)} left out and run: {last}")
if failed:
    still, _ = run(failed)
    for test in failed:
        print("  fails without the break too:" if test in still else "  MISSED", test)
