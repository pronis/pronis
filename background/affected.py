"""Which tests a change can affect: the map of what each test uses, its recorder, and the selection.

`run_tests.py` asks `select()` before it runs anything; the `test-map` job calls `record()` when
the box is idle. By hand, in a repository:

    python affected.py record [test file ...]   record the tests that have no valid record
    python affected.py select                   name the tests that would run, and why
    python affected.py misses <file>            of the failed tests named in a file, those the selection would have left out
    python affected.py job                      what the job does: record this clone, if its tests are ever run here

A test is recorded by running it once under `strace` with `affected_plugin.py` loaded. Its record is
a list of inputs, each with the value it had: a file's hash, whether a path existed, the names in a
folder, the hash of a function it executed, the code of a module outside its plain functions, the
files git tracks, the files of the last commit. The test runs again as soon as one input has another value, or
when it has no record. Nothing here asks git what changed, so uncommitted edits, branches and a
sandbox without git all work.

What a record cannot see: anything outside the repository (the home folder, a system program, a
service) except the installed Python packages; git's settings, tags, commit messages and the name of the
branch; a file's size and dates, where a test asks for those and never opens it; a new module that shadows
an installed one; whether another module has a function it lacked before (`hasattr`); where a link to a folder points; what a sandbox started by a shell script reads under another name; a docstring only a library
reads; the line a piece of code stands on; and a value an earlier test of the same file left in memory. Test files are
`test_*.py` and `*_test.py`, whatever pytest's settings say. The repository's full gate still runs everything. Design and measurements: `docs/plans/2026-12-29-affected-tests.md`.

Standard library only, and any Python from 3.11: the coding lane's sandbox runs the selection with
the system's Python. Recording needs 3.12 in the repository's own environment.
"""

from __future__ import annotations

import argparse
import array
import ast
import builtins
import concurrent.futures
import contextlib
import fcntl
import functools
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

#: Raised when a record's meaning changes; a map of another version is not read.
VERSION = "2"
MARK = "/TESTMARK/"
#: Never an input: caches, git's own files, and installed packages, which `environment()` stands for.
IGNORED = {"__pycache__", ".git", ".venv", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".codegraph"}
TEST_FILE = re.compile(r"^(test_.*|.*_test)\.py$")
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
#: Code that reads other code without running it: a test that runs such code depends on whole files.
READS_CODE = {"__doc__", "__dict__", "__annotations__", "__code__", "__defaults__", "__kwdefaults__", "getdoc", "getsource", "getsourcelines", "getmembers",
              "getfullargspec", "signature", "get_type_hints", "create_autospec", "iscoroutinefunction",
              "isgeneratorfunction", "isasyncgenfunction"}
READS_NAMES = {"globals", "vars", "dir"}
#: Records kept for one test, so that switching branches does not lose them.
VARIANTS = 3
#: A test recorded this long ago is recorded again: what lies outside the repository moved since.
RECORD_DAYS = 60
#: A test that could not be recorded (it fails, or does not survive the trace) is tried again after this.
RETRY_S = 24 * 3600

#: Why a test that failed while it was recorded has no record.
FAILED = "it failed when it was last recorded"
SKIPPED = "it was skipped when it was last recorded"

SCHEMA = """
create table if not exists meta(key text primary key, value text);
create table if not exists parts(sha text primary key, data text);
create table if not exists input(id integer primary key, kind text, path text, name text, value text,
    unique(kind, path, name, value));
create table if not exists run(id integer primary key, test text, seconds real, at real, inputs blob, names text);
create index if not exists run_test on run(test);
create table if not exists tried(test text primary key, at real, why text);
"""


# --- what a Python file is made of -------------------------------------------------------------

def _dump(node: object) -> str:
    """A syntax tree as text, the same under every Python version: `ast.dump` is not."""
    if isinstance(node, ast.AST):
        fields = ((name, getattr(node, name, None)) for name in node._fields if name not in ("kind", "type_comment"))
        return f"{type(node).__name__}({','.join(f'{n}={_dump(v)}' for n, v in fields if v is not None and v != [])})"
    if isinstance(node, list):
        return f"[{','.join(map(_dump, node))}]"
    return repr(node)


def _sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass") if isinstance(text, str) else text).hexdigest()[:20]


def _undocumented(body: list[ast.stmt]) -> list[ast.stmt]:
    first = body[0] if body else None
    doc = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)
    return body[1:] if doc else body


def _is_mark(decorator: ast.expr) -> bool:
    """`@pytest.mark.x`, which only labels the test it stands on."""
    node = decorator.func if isinstance(decorator, ast.Call) else decorator
    return _dump(node).count("Name(id='pytest'") == 1 and isinstance(node, ast.Attribute) and "attr='mark'" in _dump(node)


def _written(node: ast.AST) -> set[int]:
    """What stands before the brackets of each `x[...] = y`: `globals()` there writes a name and reads nothing."""
    return {id(n.value) for n in ast.walk(node) if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store)}


def _reads_code(node: ast.AST) -> bool:
    written = _written(node)
    return any(isinstance(n, ast.Attribute) and n.attr in READS_CODE
               or isinstance(n, ast.Call) and id(n) not in written and isinstance(n.func, ast.Name) and n.func.id in READS_NAMES | READS_CODE
               or isinstance(n, ast.keyword) and n.arg == "autospec"
               or isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("__") and n.value in READS_CODE
               or isinstance(n, ast.ImportFrom) and n.names[0].name == "*" for n in ast.walk(node))


def parts(source: bytes) -> dict:
    """A Python file split into what a test can depend on separately.

    `fn` holds a hash per function (a nested one belongs to its outer one), `plain` the top-level
    functions nothing runs at import, `top` everything else: constants, imports, classes,
    decorators, signatures of methods. A docstring counts only where the file reads its own. `reads`
    names the functions that look at other code without running it, "" for the module itself. `order` is
    the plain functions in place, "=" for each other statement and "=name" for one with a default an import evaluates.
    """
    try:
        tree = ast.parse(source)
        return _parts(tree, keep_docs=b"__doc__" in source)
    except (SyntaxError, ValueError, RecursionError):
        return {"top": f"unparsed {_sha(source)}", "fn": {}, "plain": [], "bound": [], "classes": [], "reads": [], "order": []}


def _parts(tree: ast.Module, *, keep_docs: bool) -> dict:
    functions: dict[str, str] = {}
    plain: set[str] = set()
    classes: set[str] = set()
    at_import: list[str] = []
    early_ones: set[str] = set()
    reads: set[str] = set()
    decorated = {n.name for n in tree.body if isinstance(n, FUNCTION) and not all(map(_is_mark, n.decorator_list))}
    written = _written(tree)
    # A module that makes names as it runs can hold any name, so no function added to it is new for sure.
    makes_names = any(isinstance(n, ast.Call) and id(n) in written and isinstance(n.func, ast.Name) and n.func.id in READS_NAMES
                      or isinstance(n, FUNCTION) and n.name == "__getattr__" for n in ast.walk(tree))
    lazy_annotations = any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
                           and any(a.name == "annotations" for a in n.names) for n in tree.body)

    def bare(body: list[ast.stmt]) -> list[ast.stmt]:
        return body if keep_docs else _undocumented(body)

    def walk(node: ast.AST, prefix: str) -> None:
        for child in list(ast.iter_child_nodes(node)):
            if isinstance(child, FUNCTION):
                name = prefix + child.name
                if _reads_code(child):
                    reads.add(name)
                simple = node is tree and child.name not in decorated
                if simple:
                    plain.add(name)
                    child.body = bare(child.body)
                    functions[name] = functions.get(name, "") + _dump(child)
                    # Evaluated when the module is imported, so it can break every importer.
                    args = child.args
                    early = [d for d in (*args.defaults, *args.kw_defaults) if d and not isinstance(d, ast.Constant)]
                    if not lazy_annotations:
                        every = (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg)
                        early += [a.annotation for a in every if a and a.annotation]
                        early += [child.returns] if child.returns else []
                    if early:
                        early_ones.add(name)
                        at_import.append(name + "".join(map(_dump, early)))
                else:
                    # A decorator or a class can read the docstring and the signature: both stay in `top`.
                    functions[name] = functions.get(name, "") + _dump(_undocumented(child.body))
                    documented = child.body[:1] if len(_undocumented(child.body)) < len(child.body) else []
                    child.body = documented if keep_docs or child.decorator_list else []
            elif isinstance(child, ast.ClassDef):
                classes.add(prefix + child.name)
                child.body = bare(child.body)
                walk(child, f"{prefix}{child.name}.")
            else:
                walk(child, prefix)

    walk(tree, "")
    # Where the plain functions stand between the statements an import runs: moving one below its use breaks the module.
    order: list[str] = []
    between: list[str] = []
    for statement in [*bare(tree.body), None]:
        name = statement.name if isinstance(statement, FUNCTION) and statement.name in plain else None
        if name is None or name in early_ones:
            order += [*sorted(between), f"={name}" if name else "="]
            between = []
        else:
            between.append(name)
    tree.body = [n for n in bare(tree.body) if not (isinstance(n, FUNCTION) and n.name in plain)]
    bound = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    bound |= {(a.asname or a.name).split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
              for a in n.names}
    bound |= {n.name for n in ast.walk(tree) if isinstance(n, (*FUNCTION, ast.ClassDef))} | ({"*"} if makes_names else set())
    if _reads_code(tree):
        reads.add("")
    return {"reads": sorted(reads), "order": order, "top": _sha(_dump(tree) + "\n".join(at_import)), "fn": {k: _sha(v) for k, v in functions.items()},
            "plain": sorted(plain), "bound": sorted(bound), "classes": sorted(classes)}


def _same_top(then: dict, now: dict, path: str) -> bool:
    """Whether importing the file gives the same module, new plain functions aside."""
    added = set(now["plain"]) - set(then["plain"])
    file = os.path.basename(path)
    if any(name.startswith(("pytest_", "__")) for name in added):
        return False
    if added and (file == "__init__.py" or "*" in then["bound"]):
        return False  # It can hide a module of the package that has the same name, or a name made while running.
    if (file == "conftest.py" or TEST_FILE.match(file)) and not all(name.startswith("test") for name in added):
        return False  # Pytest calls some functions by their name alone, as `setup_function`.
    return (then["top"] == now["top"] and then["order"] == [name for name in now["order"] if name not in added]
            and not any(name in then["bound"] or hasattr(builtins, name) for name in added))


# --- the tree in front of us -------------------------------------------------------------------

def environment(python: str) -> str:
    """The Python and the packages the tests run with. The same folder of packages gives the same value."""
    home = Path(python).parent.parent
    packages = sorted(p.name for p in home.glob("lib/python3*/site-packages/*.dist-info"))
    versions = sorted(p.name for p in home.glob("lib/python3*"))
    return _sha("\n".join([*versions, *packages]))


class Tree:
    """The current value of every input, read once each."""

    def __init__(self, root: Path, python: str, known: dict[str, dict] | None = None) -> None:
        self.root = os.path.realpath(root)
        self.python = python
        self.known = known if known is not None else {}
        self._values: dict[tuple[str, str], str] = {}
        ignore = Path(self.root, ".gitignore")
        self.ignored = set(ignore.read_text(errors="replace").splitlines()) if ignore.is_file() else set()
        # A worktree links the repositories it does not hold (`engine`) to the main checkout's.
        self.links = {os.path.realpath(e.path): e.name for e in os.scandir(self.root) if e.is_symlink() and e.is_dir()}

    def relative(self, path: str) -> str | None:
        """`path` as this repository names it, or None when it is no input."""
        path = os.path.normpath(path)
        for base, name in ((self.root, ""), *self.links.items()):
            if path == base:
                return name or "."
            if path.startswith(base + "/"):
                rel = os.path.join(name, path[len(base) + 1:])
                return None if IGNORED & set(rel.split("/")) else rel
        return None

    def value(self, kind: str, path: str) -> str:
        key = (kind, path)
        if key not in self._values:
            self._values[key] = getattr(self, f"_{kind}")(os.path.join(self.root, path))
        return self._values[key]

    def _file(self, path: str) -> str:
        try:
            with open(path, "rb") as f:
                return _sha(f.read()) + self._kind(path)
        except IsADirectoryError:
            return "dir"
        except OSError:
            return "-"

    def _exists(self, path: str) -> str:
        return "dir" if os.path.isdir(path) else "file" + self._kind(path) if os.path.exists(path) else "-"

    @staticmethod
    def _kind(path: str) -> str:
        """What git keeps of a file beside its content."""
        return (f"l{_sha(os.fsencode(os.readlink(path)))}" if os.path.islink(path) else "") + ("x" if os.stat(path).st_mode & 0o100 else "")

    def _list(self, path: str) -> str:
        def shown(entry: os.DirEntry) -> str:
            with contextlib.suppress(OSError):  # A link in a circle, or to a place we may not see.
                return entry.name + "/" * entry.is_dir()
            return entry.name

        try:
            with os.scandir(path) as entries:
                return _sha("\n".join(sorted(shown(e) for e in entries if e.name not in IGNORED)))
        except OSError:
            return "-"

    def _tracked(self, path: str) -> str:
        return self._git(path, "ls-files")

    def _head(self, path: str) -> str:
        return self._git(path, "rev-parse", "HEAD^{tree}")

    @staticmethod
    def _git(path: str, *args: str) -> str:
        """What git answers in the repository at `path`, "" when it cannot."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        try:
            proc = subprocess.run(["git", "-C", path, *args], env=env, capture_output=True, check=False)
        except OSError:
            return ""
        return _sha(proc.stdout) if proc.returncode == 0 else ""

    def _env(self, _: str) -> str:
        return environment(self.python)

    def parts(self, path: str) -> dict:
        sha = self.value("file", path)
        if sha not in self.known:
            try:
                self.known[sha] = parts(Path(self.root, path).read_bytes())
            except OSError:
                self.known[sha] = parts(b"(")
        return self.known[sha]

    def holds(self, kind: str, path: str, name: str, value: str) -> bool:
        """Whether an input still has the value a record saw."""
        if kind == "fn":
            return self.parts(path)["fn"].get(name) == value
        if kind == "top":
            return self.value("file", path) == value or (value in self.known and _same_top(self.known[value], self.parts(path), path))
        if kind in ("tracked", "head"):
            # Without git (the coding lane's sandbox) nothing can be added or committed either.
            return self.value(kind, path) in (value, "")
        return self.value(kind, path) == value


def ask_for_map(path: Path) -> bool:
    """Start an empty map, which tells the `test-map` job that this clone's tests are run here.

    Only for the clone the job records. A box where nobody runs them never pays for it.
    """
    installed = Path.home() / ".local/share/pronis/root"
    if os.environ.get("PRONIS_TEST_MAP") or not installed.is_dir() or map_path(installed.resolve()) != path:
        return False
    try:
        Map(path, write=True).db.close()
    except (OSError, sqlite3.Error):
        return False
    return True


def python_for(root: Path) -> str:
    """The Python a repository's tests run with: its own environment, else this one. The engine's where the engine is inside it."""
    return next((str(p) for p in (root / ".venv/bin/python", root / "engine/.venv/bin/python") if p.exists()), sys.executable)


def test_files(root: Path, nested: list[str] | None = None) -> list[str]:
    """Every test file of this repository, never those of a repository inside it: `nested` gets those repositories."""
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED)
        inside = [d for d in dirs if os.path.exists(os.path.join(folder, d, ".git"))]
        if nested is not None:
            nested += [os.path.relpath(os.path.join(folder, d), root) for d in inside]
        dirs[:] = [d for d in dirs if d not in inside]
        found += [os.path.relpath(os.path.join(folder, f), root) for f in sorted(files) if TEST_FILE.match(f)]
    return found


# --- the map -----------------------------------------------------------------------------------

def map_path(root: Path) -> Path | None:
    """Where this repository's map is: beside the gate's own stamps, shared by all its worktrees."""
    if given := os.environ.get("PRONIS_TEST_MAP"):
        return Path(given)
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root,
                          capture_output=True, text=True, check=False)
    return Path(proc.stdout.strip()) / "pronis-gate" / "tests.sqlite" if proc.returncode == 0 else None


class Map:
    """The records, in one SQLite file. `write=False` opens it even on a read-only mount."""

    def __init__(self, path: Path, *, write: bool = False) -> None:
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path, timeout=30)
            if not self._sound():
                # Nothing in it is worth a repair: it is all recorded again.
                self.db.close()
                path.unlink()
                self.db = sqlite3.connect(path, timeout=30)
            if self._version() not in (None, VERSION):
                for table in ("meta", "parts", "input", "run", "tried"):
                    self.db.execute(f"drop table if exists {table}")
            self.db.executescript(SCHEMA)
            self.db.execute("insert or replace into meta values('version', ?)", (VERSION,))
            self.db.commit()
        else:
            how = "mode=ro" if os.access(path.parent, os.W_OK) else "immutable=1"
            self.db = sqlite3.connect(f"{path.absolute().as_uri()}?{how}", uri=True, timeout=30)
            if self._version() != VERSION:
                raise sqlite3.DatabaseError("the map was written by another version")
        self.known = {sha: json.loads(data) for sha, data in self.db.execute("select sha, data from parts")}

    def _sound(self) -> bool:
        try:
            return self.db.execute("pragma quick_check").fetchone() == ("ok",)
        except sqlite3.OperationalError:
            raise  # Locked, or a full disk: no reason to throw the map away.
        except sqlite3.DatabaseError:
            return False

    def _version(self) -> str | None:
        if not self.db.execute("select 1 from sqlite_master where name='meta'").fetchone():
            return None
        row = self.db.execute("select value from meta where key='version'").fetchone()
        return row[0] if row else None

    def add(self, test: str, seconds: float, inputs: Iterable[tuple[str, str, str, str]], names: list[str] | None) -> None:
        ids = array.array("I")
        for row in sorted(inputs):
            self.db.execute("insert or ignore into input(kind, path, name, value) values(?, ?, ?, ?)", row)
            ids.append(self.db.execute("select id from input where kind=? and path=? and name=? and value=?", row).fetchone()[0])
        blob = ids.tobytes()
        self.db.execute("delete from run where test=? and inputs=?", (test, blob))
        self.db.execute("insert into run(test, seconds, at, inputs, names) values(?, ?, ?, ?, ?)",
                        (test, seconds, time.time(), blob, json.dumps(names) if names is not None else None))
        self.db.execute("delete from run where test=? and id not in (select id from run where test=? order by id desc limit ?)",
                        (test, test, VARIANTS))
        self.db.execute("delete from tried where test=?", (test,))

    def save_parts(self, shas: Iterable[str]) -> None:
        self.db.executemany("insert or ignore into parts values(?, ?)",
                            [(s, json.dumps(self.known[s])) for s in shas if s in self.known])

    def prune(self) -> None:
        self.db.execute("delete from run where at < ?", (time.time() - RECORD_DAYS * 86400,))
        used: set[int] = set()
        for (blob,) in self.db.execute("select inputs from run"):
            used.update(array.array("I", blob))
        rows = self.db.execute("select id, kind, value from input").fetchall()
        self.db.executemany("delete from input where id=?", [(i,) for i, _, _ in rows if i not in used])
        shas = {value for i, kind, value in rows if kind == "top" and i in used}
        self.db.executemany("delete from parts where sha=?", [(s,) for s in self.known if s not in shas])
        self.db.commit()


def recorded_map(root: Path) -> Path | None:
    """The map of this repository when it holds a record, else None."""
    path = map_path(root)
    if path is None or not path.exists():
        return None
    try:
        return path if Map(path).db.execute("select 1 from run limit 1").fetchone() else None
    except sqlite3.Error:
        return None


def copy_map(path: Path, to: Path) -> None:
    """A copy that is whole even while the job writes the original."""
    with contextlib.closing(sqlite3.connect(path, timeout=30)) as source, contextlib.closing(sqlite3.connect(to)) as copy:
        source.backup(copy)


class Selection:
    """What must run: for each test file, the tests to leave out, and why the others are in."""

    def __init__(self) -> None:
        #: Test file to the names of its tests that need no run. A file that needs none at all is absent.
        self.files: dict[str, set[str]] = {}
        #: Test to (how far the change is from it, its seconds, why it runs).
        self.why: dict[str, tuple[int, float, str]] = {}
        self.fresh = 0
        #: With a time given: the tests left out although no record says whether the change affects them.
        self.unknown = 0


_NEAR = {"fn": 0, "file": 1, "top": 2, "exists": 3, "list": 3, "tracked": 3, "head": 3, "env": 4}
_WORDS = {"fn": "runs {path}:{name}", "file": "reads {path}", "top": "imports {path}", "exists": "looks for {path}",
          "list": "lists {path}", "tracked": "asks git which files it tracks", "head": "reads the last commit", "env": "runs with other Python packages"}


def _never_here(tree: Tree, path: str) -> bool:
    """Whether a path is in a repository checked out inside this one elsewhere, and not here."""
    top = path.split("/")[0]
    return f"/{top}/" in tree.ignored and not os.path.exists(os.path.join(tree.root, top))


def _touched_since(tree: Tree, path: str, since: float) -> bool:
    """Whether the file, or for a missing one the folder it would be in, was written after `since`."""
    full = os.path.join(tree.root, path)
    while not os.path.exists(full):
        full = os.path.dirname(full)
    # The kernel stamps a file with a clock that is a few milliseconds late.
    return os.stat(full).st_ctime >= since - 0.02


def _written_since(tree: Tree, since: float) -> set[str]:
    """The files of the repository written after `since`."""
    found = set()
    for folder, dirs, names in os.walk(tree.root):
        dirs[:] = [d for d in dirs if d not in IGNORED]
        for name in names:
            full = os.path.join(folder, name)
            with contextlib.suppress(OSError):
                if os.lstat(full).st_ctime >= since - 0.02:
                    found.add(os.path.relpath(full, tree.root))
    return found


def select(map_: Map, tree: Tree, files: list[str], since: float | None = None) -> Selection:
    """The tests of `files` with no record that still holds. Everything unknown runs.

    With `since`, a time, only what was written after it counts as a change: a worktree without the
    sidecars, or the edits of an hour ago, make no test run. A test without a record that holds then runs
    when something its file is known to use, or names, was written since; else it is counted in `unknown`.
    """
    inputs = {row[0]: row[1:] for row in map_.db.execute("select id, kind, path, name, value from input")}
    broken = {i: row for i, row in inputs.items() if not tree.holds(*row) and (since is None or not _never_here(tree, row[1]))}
    recent = {i for i, row in broken.items() if since is None
              or row[0] not in ("env", "tracked", "head") and _touched_since(tree, row[1], since)}
    runs: dict[str, list[tuple[float, array.array, str | None]]] = defaultdict(list)
    for test, seconds, blob, names in map_.db.execute("select test, seconds, inputs, names from run order by id desc"):
        runs[test].append((seconds, array.array("I", blob), names))

    tried = dict(map_.db.execute("select test, why from tried"))
    of_file: dict[str, list[str]] = defaultdict(list)
    for name in dict.fromkeys((*runs, *tried)):
        of_file[name.split("::")[0]].append(name)
    written = _written_since(tree, since) if since is not None else set()

    @functools.cache
    def moved(file: str) -> bool:
        """Whether anything the tests of a file use, or its text names, was written after `since`."""
        if since is None or file in written:
            return True
        used = {i for name in of_file[file] for _, ids, _ in runs.get(name, ()) for i in ids}
        if used & recent or any(inputs[i][1] in written for i in used):
            return True
        if any(Path(w).name == "conftest.py" and Path(w).parent in Path(file).parents for w in written):
            return True
        # A package is named by its folder.
        words = {name for w in map(Path, written) for name in (w.stem, w.name, w.parent.name if w.stem == "__init__" else w.name)}
        return bool(words) and bool(words & set(re.findall(r"[\w.-]+|\w+", Path(tree.root, file).read_text(errors="replace"))))

    def verdict(test: str) -> tuple[int, float, str] | None:
        """None when a record holds, else how near the change is, the seconds it took, and why."""
        best = None
        for seconds, ids, _ in runs[test]:
            hits = [i for i in ids if i in broken]
            if not hits:
                return None
            near = broken[min(hits, key=lambda i: (i not in recent, _NEAR[broken[i][0]]))]
            # With a time given, what is known to use the newest edit comes first.
            far = since is not None and not any(i in recent for i in hits)
            best = best or (_NEAR[near[0]] + 10 * far, seconds, _WORDS[near[0]].format(path=near[1], name=near[2]))
        return best or (0 if since is None else 5, 1.0, f"has no record{f' ({tried[test]})' if test in tried else ''}")

    out = Selection()
    for file in files:
        listed = next((json.loads(names) for _, ids, names in runs[file] if names and not any(i in broken for i in ids)), None)
        # Without a valid list, pytest finds the names itself; every name ever recorded can still be left out.
        names = listed if listed is not None else [t for t in of_file[file] if "::" in t]
        if not names and listed is None and not moved(file):
            out.unknown += 1
            continue
        fresh = set()
        for name in names:
            found = verdict(name)
            if found is None:
                fresh.add(name)
                out.fresh += 1
            elif not moved(file):
                fresh.add(name)
                out.unknown += 1
            else:
                out.why[name] = found
        if listed is None and names and not moved(file):
            listed = names
            out.unknown += len(fresh) == len(names) and not any(verdict(name) for name in names)  # A test added to it since.
        if listed is None or len(fresh) < len(listed):
            out.files[file] = fresh
    return out


# --- recording ---------------------------------------------------------------------------------

_CALL = re.compile(r'^(\d+)\s+(\w+)\((?:(?:AT_FDCWD|\d+)<(?P<at>[^>]*)>, )?"(?P<path>(?:[^"\\]|\\.)*)"')
_RESULT = re.compile(r"\) = (?:(?P<bad>-1) |\d+<(?P<real>[^>]*)>)")
_ESCAPE = re.compile(r"\\([0-7]{1,3}|.)")
_PYC = re.compile(r"__pycache__/([^/]+?)\.cpython-[^/]*\.pyc[^/]*$")
#: Names a system lacks are left out by the `?`. The last row says where a relative path starts.
_CALLS = ("openat,?open,execve,newfstatat,statx,?stat,?lstat,?access,?faccessat,faccessat2,?readlink,readlinkat,"
          "chdir,clone,clone3,?fork,?vfork")
_FORK = re.compile(r"^(\d+)\s+(?:<\.\.\. )?v?(?:fork|clone3?)\b")


def _unescape(text: str) -> str:
    """strace writes C escapes: `\\"`, `\\\\`, and an octal number for a byte outside ASCII."""
    if "\\" not in text:
        return text
    raw = _ESCAPE.sub(lambda m: chr(int(m[1], 8)) if m[1][0] in "01234567" else {"n": "\n", "t": "\t"}.get(m[1], m[1]), text)
    return raw.encode("latin-1", "replace").decode("utf-8", "surrogateescape")


#: What git reads for an answer. Its other files (`config`, `HEAD`, and since 2.56 `objects/info/alternates`) are opened by every git command to find the repository.
_GIT_DATA = re.compile(r"/(?:(index)$|objects/(?!info/)|refs/|packed-refs$)")


def read_trace(lines: Iterable[str], tree: Tree, git_dirs: tuple[str, ...], binds: dict[str, list[list[str]]],
               ) -> dict[str, set[tuple[str, str]]]:
    """Per test, the (kind, path) it touched. `git_dirs` is where this repository's own git data is.

    `""` is what ran outside any one test, `*` what pytest did to find the tests. In pytest's own process the plugin sees Python files and
    folder listings better than a trace does, so here they count only for other processes.
    """
    seen: dict[str, set[tuple[str, str]]] = defaultdict(set)
    main, test, cwd, parent = None, "*", {}, None
    for line in lines:
        if fork := _FORK.match(line):
            parent = fork[1]
        m = _CALL.match(line)
        if not m:
            continue
        pid, call, path = m[1], m[2], _unescape(m["path"])
        main = main or pid
        # A new process starts where the one that forked last is.
        cwd.setdefault(pid, cwd.get(parent, tree.root))
        if path.startswith(MARK):
            test = path[len(MARK):]
            continue
        if m["at"] and "(AT_FDCWD<" in line:
            cwd[pid] = m["at"]
        # A sandbox (bwrap) reads what it mounts under /oldroot, then shows it under another name.
        path = path.removeprefix("/oldroot")
        path = os.path.normpath(os.path.join(m["at"] or cwd[pid], path))
        if call == "chdir":
            if line.rstrip().endswith("= 0"):
                cwd[pid] = path
            continue
        result = _RESULT.search(line)
        both = {path, result["real"]} if result and result["real"] else {path}
        for source, target in binds.get(test, ()):
            both |= {source + p[len(target):] for p in list(both) if p == target or p.startswith(target.rstrip("/") + "/")}
        opened = call in ("open", "openat", "execve")
        for p in both:
            if opened and (data := _GIT_DATA.search(p)):
                repo = "." if p.startswith(git_dirs) else tree.relative(p.split("/.git/")[0]) if "/.git/" in p else None
                if repo:
                    seen[test].add(("tracked" if data[1] else "head", repo))
            compiled = _PYC.search(p)
            p = _PYC.sub(r"\1.py", p)
            rel = tree.relative(p)
            if rel is None or (opened and ("O_WRONLY" in line or "O_TRUNC" in line)):
                continue
            if opened and "O_DIRECTORY" in line:
                if pid != main:
                    seen[test].add(("list", rel))
            elif opened and rel.endswith(".py"):
                if pid != main:
                    seen[test].add(("file", rel))
            elif opened or line.find('"/oldroot') > 0:
                # A folder can be opened like a file, and then listed.
                seen[test].add(("list" if opened and pid != main and os.path.isdir(os.path.join(tree.root, rel)) else "file", rel))
            elif not compiled:
                seen[test].add(("exists", rel))
    for touched in seen.values():
        if any(kind == "tracked" for kind, _ in touched):
            # `git status` only looks at a file's date to know it is unchanged: its content is what counts.
            touched |= {("file", rel) for kind, rel in touched if kind == "exists"}
    return seen


def plugin(root: Path, work: Path, plan: dict) -> dict[str, str]:
    """The environment that makes `-p affected_plugin` load and follow `plan`.

    The plugin is copied: its own folder on PYTHONPATH would let a test import what it could not otherwise.
    """
    shutil.copy(Path(__file__).resolve().parent / "affected_plugin.py", work)
    (work / "plan.json").write_text(json.dumps(plan))
    paths = ("src" if (root / "src").is_dir() else "", os.environ.get("PYTHONPATH", ""), str(work))
    return {**os.environ, "AFFECTED_PLAN": str(work / "plan.json"), "PYTHONPATH": os.pathsep.join(p for p in paths if p)}


def _record_group(root: Path, python: str, file: str, only: list[str], timeout: float, work: Path, git_dirs: tuple[str, ...],
                  *, fast: bool = True) -> tuple[dict[str, dict], list[str], dict[str, set[tuple[str, str, str, str]] | str], Tree]:
    """Run `only` from one test file under the trace and return each test's inputs, or why it has none.

    `fast` traces through seccomp, under which a test that starts a sandbox of its own cannot.
    """
    before = Tree(root, python)
    folders = {}
    for top in (before.root, *before.links):
        for folder, dirs, _ in os.walk(top):
            dirs[:] = [d for d in dirs if d not in IGNORED]
            if rel := before.relative(folder):
                folders["list", rel] = before.value("list", rel)
                if os.path.exists(os.path.join(folder, ".git")):
                    folders |= {(kind, rel): before.value(kind, rel) for kind in ("tracked", "head")}
    started = time.time()
    out, trace = work / "out.json", work / "trace"
    # What this box or the job set for itself (a root to act on, a display) must not steer a test.
    env = {k: v for k, v in plugin(root, work, {"only": only}).items()
           if not k.startswith("PRONIS_") and k not in ("DISPLAY", "WAYLAND_DISPLAY")} | {"AFFECTED_OUT": str(out)}
    # Killed with this process, and strace takes the tests along: a stopped recording leaves nothing running.
    argv = ["setpriv", "--pdeathsig", "KILL", "strace", "-f", *(["--seccomp-bpf"] if fast else []), "-qq", "-y", "-s", "4096", "-e", "signal=none", "-e", f"trace={_CALLS}",
            "-o", str(trace), python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "affected_plugin", file]
    with (work / "log").open("w") as log:
        proc = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        try:
            proc.wait(timeout)
        except BaseException:
            os.killpg(proc.pid, 9)
            proc.wait()
            raise
    if not out.exists():
        raise RuntimeError((work / "log").read_text(errors="replace")[-2000:] or "pytest wrote nothing")
    report = json.loads(out.read_text())
    after = Tree(root, python)
    with trace.open(errors="surrogateescape") as lines:
        touched = read_trace(lines, after, git_dirs, report["binds"])

    readers: set[str] = set()

    def inputs(test: str) -> set[tuple[str, str, str, str]] | str:
        """The inputs `test` alone used, or which of them moved under it."""
        pairs = set(touched.get(test, ()))
        pairs |= {(kind, rel) for kind, path in report["paths"].get(test, ()) if (rel := after.relative(path))}
        found = {("env", "", "", after.value("env", ""))}
        for filename, name in report["ran"].get(test, ()):
            rel = after.relative(os.path.realpath(os.path.join(after.root, filename)))
            if rel is None:
                continue
            content = after.parts(rel)
            found.add(("top", rel, "", after.value("file", rel)))
            outer = name.split(".<locals>")[0]
            if ("" if outer == "<module>" else outer) in content["reads"]:
                readers.add(test)
            if outer in content["fn"]:
                found.add(("fn", rel, outer, content["fn"][outer]))
            elif "<" not in outer and outer not in content["classes"]:
                pairs.add(("file", rel))
        for kind, rel in pairs:
            found.add((kind, rel, "", after.value(kind, rel)))
        for kind, rel, _, value in found:
            real = after.relative(os.path.realpath(os.path.join(after.root, rel)))  # The walk enters no link.
            if kind in ("list", "tracked", "head") and folders.get((kind, rel), folders.get((kind, real), "-")) != value:
                return f"{rel} changed while it ran"
            if kind in ("file", "top") and value not in ("-", "dir") and os.stat(os.path.join(after.root, rel)).st_ctime >= started:
                return f"{rel} changed while it ran"
        return found

    # Pytest looks at every file beside a test; only one it missed (a conftest.py) could change a result,
    # unless a hook of the repository ran then: it may have looked too.
    if not any(name.startswith("pytest_") or filename.endswith("/conftest.py") and name != "<module>" for filename, name in report["ran"].get("*", ())):
        touched["*"] = {(kind, rel) for kind, rel in touched["*"] if kind != "exists" or after.value(kind, rel) == "-"}
    shared, started_with = inputs(""), inputs("*")
    common = next((x for x in (shared, started_with) if isinstance(x, str)), "")

    def whole(names: set[str], found: set) -> set:
        """The same inputs, with every module as a whole file for code that reads code."""
        return found | {("file", rel, "", value) for kind, rel, _, value in found if kind == "top"} if names & readers else found

    results = {} if common else {"": whole({"", "*"}, shared | started_with)}
    for test, result in report["tests"].items():
        own = inputs(test)
        if not result["passed"]:
            results[test] = FAILED if result["failed"] else SKIPPED
        else:
            results[test] = common or (own if isinstance(own, str) else whole({test, "", "*"}, own | results[""]))
    return report["tests"], report["names"], results, after


def _collect(root: Path, python: str, files: list[str], work: Path) -> dict[str, list[str]]:
    """The tests in each of `files`, as pytest names them."""
    names: dict[str, list[str]] = defaultdict(list)
    out = work / "names.json"
    env = {**plugin(root, work, {}), "AFFECTED_NAMES": str(out)}
    subprocess.run([python, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-p", "affected_plugin",
                    "--continue-on-collection-errors", *files], cwd=root, env=env, capture_output=True, check=False)
    for name in json.loads(out.read_text()) if out.exists() else []:
        names[name.split("::")[0]].append(name)
    return names


def record(root: Path, python: str, map_file: Path, files: list[str] | None = None, *, workers: int = 2,
           group: int = 25, timeout: float = 900, budget: float | None = None, retry: bool = False,
           say=print) -> dict[str, int]:
    """Record every test of `files` without a valid record. Safe to stop: each group is saved as it ends."""
    root = Path(os.path.realpath(root))
    map_file.parent.mkdir(parents=True, exist_ok=True)
    count = {"recorded": 0, "unrecorded": 0, "left": 0}
    with open(f"{map_file}.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            say("another recording is running")
            return count
        map_ = Map(map_file, write=True)
        map_.prune()
        chosen = select(map_, Tree(root, python, map_.known), files if files is not None else test_files(root))
        recent = {t for t, at in map_.db.execute("select test, at from tried") if at > time.time() - RETRY_S and not retry}
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--git-dir"], cwd=root,
                                capture_output=True, text=True, check=False).stdout.split("\n")
        git_dirs = tuple(f"{d}/" for d in common if d)
        end = time.time() + budget if budget else None
        # Always the same folder, so that what a killed recording left is gone by the next one.
        shutil.rmtree(tmp := f"{map_file}.work", ignore_errors=True)
        os.mkdir(tmp)
        try:
            names = _collect(root, python, list(chosen.files), Path(tmp)) if chosen.files else {}
            groups = []
            for file, fresh in chosen.files.items():
                todo = [n for n in names.get(file, []) if n not in fresh and n not in recent]
                groups += [(file, todo[i:i + group]) for i in range(0, len(todo), group)]
            groups.sort(key=lambda g: -len(g[1]))

            def one(job: tuple[int, tuple[str, list[str]]]):
                number, (file, only) = job
                if end and time.time() > end:
                    return file, only, None
                work = Path(tmp, str(number))
                work.mkdir()
                try:
                    ran, listed, found, tree = _record_group(root, python, file, only, timeout, work, git_dirs)
                    if again := [t for t in only if found.get(t) in (FAILED, SKIPPED)]:
                        slow = work / "slow"
                        slow.mkdir()
                        more = _record_group(root, python, file, again, timeout, slow, git_dirs, fast=False)
                        ran |= more[0]
                        found |= {t: more[2][t] for t in again if t in more[2]}
                        tree.known.update(more[3].known)
                    return file, only, (ran, listed, found, tree)
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
                    return file, only, e
                finally:
                    shutil.rmtree(work, ignore_errors=True)

            with concurrent.futures.ThreadPoolExecutor(workers) as pool:
                for done in concurrent.futures.as_completed([pool.submit(one, job) for job in enumerate(groups)]):
                    file, only, result = done.result()
                    if result is None:
                        count["left"] += len(only)
                        continue
                    if isinstance(result, Exception):
                        say(f"{file}: {len(only)} tests could not be recorded: {str(result)[-400:]}")
                        ran, found = {}, dict.fromkeys(only, str(result)[-400:])
                    else:
                        ran, listed, found, tree = result
                        map_.known.update(tree.known)
                        map_.save_parts(value for rows in found.values() if isinstance(rows, set)
                                        for kind, _, _, value in rows if kind == "top")
                        if "" in found:
                            # Any edit to the file can add a test, even one that leaves its module the same.
                            map_.add(file, 0, found[""] | {("file", file, "", tree.value("file", file))}, listed)
                    for test in only:
                        if isinstance(found.get(test), set):
                            map_.add(test, ran[test]["seconds"], found[test], None)
                            count["recorded"] += 1
                        else:
                            map_.db.execute("insert or replace into tried values(?, ?, ?)",
                                            (test, time.time(), found.get(test, "did not run")))
                            count["unrecorded"] += 1
                    map_.db.commit()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        map_.db.close()
    return count


def _misses(map_: Map, tree: Tree, failed: list[str], path: Path) -> int:
    """Print and log each failed test whose record says nothing it uses changed. The gate calls this."""
    chosen = select(map_, tree, sorted({name.split("::")[0] for name in failed}))
    recorded = {test for (test,) in map_.db.execute("select distinct test from run")}
    for test in failed:
        if test in recorded and test not in chosen.why:
            print(f"NOTE: {test} failed although nothing it was recorded using changed: it is flaky, depends on something"
                  " outside the repository, or the map has a hole (background/affected.py)")
            with path.with_name("tests-missed.jsonl").open("a") as log:
                log.write(json.dumps({"at": int(time.time()), "test": test}) + "\n")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("record", "select", "job", "misses"))
    parser.add_argument("files", nargs="*")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--budget", type=float, help="start no new group after this many seconds")
    parser.add_argument("--retry", action="store_true", help="also try the tests that could not be recorded today")
    args = parser.parse_args(argv)
    if args.action == "job":
        os.chdir(Path(__file__).resolve().parent.parent)
        os.nice(19)
        if shutil.which("ionice"):
            subprocess.run(["ionice", "-c", "3", "-p", str(os.getpid())], check=False)
    root = Path.cwd()
    python = python_for(root)
    path = map_path(root)
    if path is None:
        print("not a git repository, and PRONIS_TEST_MAP names no map")
        return 1
    if args.action == "job" and not path.exists():
        print("nothing to record: background/run_tests.py was never run in this clone")
        return 0
    if args.action in ("record", "job"):
        if not shutil.which("strace"):
            print("strace is not installed, so every test runs every time: sudo pacman -S strace, or sudo apt install strace")
            return 0 if args.action == "job" else 1
        count = record(root, python, path, args.files or None, workers=args.workers, budget=args.budget, retry=args.retry)
        print(", ".join(f"{n} {word}" for word, n in count.items()))
        return 0
    if not path.exists():
        print("no map here")
        return 0
    map_ = Map(path)
    if args.action == "misses":
        return _misses(map_, Tree(root, python, map_.known), Path(args.files[0]).read_text().splitlines(), path)
    chosen = select(map_, Tree(root, python, map_.known), args.files or test_files(root))
    for test, (_, seconds, why) in sorted(chosen.why.items(), key=lambda item: item[1]):
        print(f"{seconds:7.2f}s  {test}  {why}")
    print(f"{len(chosen.why)} tests to run, {chosen.fresh} left out")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
