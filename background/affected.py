"""Which tests a change can affect: the map of what each test uses, its recorder, and the selection.

`run_tests.py` asks `select()` before it runs anything; the `test-map` job calls `record()` when
the box is idle. By hand, in a repository:

    python affected.py record [test file ...]   record the tests that have no valid record
    python affected.py select                   name the tests that would run, and why
    python affected.py misses <file>            of the failed tests named in a file, those the selection would have left out
    python affected.py job                      what the job does: record this clone, then each repository inside it that
                                                already has a map (off until switched on)

A test is recorded by running it once under `strace` with `affected_plugin.py` loaded. Its record is
a list of inputs, each with the value it had: a file's hash, whether a path existed, the names in a
folder, the files git tracks, the files of the last commit. A Python module counts as its whole file, for
every test of the file that imports it: following single functions ran a little less and missed the code that
reads other code. The test runs again as soon as one input has another value, or
when it has no record. Nothing here asks git what changed, so uncommitted edits, branches and a
sandbox without git all work.

What a record cannot see: anything outside the repository (the home folder, a system program, a
service) except the installed Python packages; an environment variable; git's settings, tags, commit messages and
the name of the branch; a file's size and dates, where a test asks for those and never opens it; a new module that
shadows an installed one; where a link to a folder points; a file opened or
looked for relative to an open folder's number (`dir_fd`, `fchdir`) in pytest's own process; what a plugin named in
pytest's own settings looked for and did not find; a file that comes or goes behind a link to a folder outside while
the test is recorded; a file of the repository reached through a link made
outside it, when it is only looked for or linked again; what a sandbox started by a shell script reads under
another name; and a value an earlier test of the same file left in memory. Test files are
`test_*.py` and `*_test.py`, whatever pytest's settings say. The repository's full gate still runs everything. Design and measurements: `docs/plans/2026-12-29-affected-tests.md`.

Standard library only, and any Python from 3.11: the coding lane's sandbox runs the selection with
the system's Python. Recording needs 3.12 in the repository's own environment.
"""

from __future__ import annotations

import argparse
import array
import concurrent.futures
import contextlib
import fcntl
import fnmatch
import functools
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

#: Raised when a record's meaning changes; a map of another version is not read.
VERSION = "4"
MARK = "/TESTMARK/"
#: Never an input: caches, git's own files, and installed packages, which `environment()` stands for.
IGNORED = {"__pycache__", ".git", ".venv", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".codegraph"}
TEST_FILE = re.compile(r"^(test_.*|.*_test)\.py$")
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
create table if not exists input(id integer primary key, kind text, path text, value text,
    unique(kind, path, value));
create table if not exists run(id integer primary key, test text, seconds real, at real, inputs blob, names text);
create index if not exists run_test on run(test);
create table if not exists tried(test text primary key, at real, why text);
"""


def _sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass") if isinstance(text, str) else text).hexdigest()[:20]


def _own_env() -> dict[str, str]:
    """This environment without git's variables: a git hook's name its own repository, not the one asked about."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


# --- the tree in front of us -------------------------------------------------------------------

def environment(python: str) -> str:
    """The Python and the packages the tests run with. The same folder of packages gives the same value."""
    home = Path(python).parent.parent
    packages = sorted(p.name for p in home.glob("lib/python3*/site-packages/*.dist-info"))
    versions = sorted(p.name for p in home.glob("lib/python3*"))
    return _sha("\n".join([*versions, *packages]))


class Tree:
    """The current value of every input, read once each."""

    def __init__(self, root: Path, python: str) -> None:
        self.root = os.path.realpath(root)
        self.python = python
        self._values: dict[tuple[str, str], str] = {}
        ignore = Path(self.root, ".gitignore")
        self.ignored = set(ignore.read_text(errors="replace").splitlines()) if ignore.is_file() else set()
        # A worktree links the repositories it does not hold (`engine`) to the main checkout's.
        self.links = {os.path.realpath(e.path): e.name for e in os.scandir(self.root) if e.is_symlink() and os.path.isdir(e.path)}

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
        return "dir" if os.path.isdir(path) else "file" + self._kind(path) if os.path.exists(path) else "link" + _sha(os.fsencode(os.readlink(path))) if os.path.islink(path) else "-"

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
        try:
            proc = subprocess.run(["git", "-C", path, *args], env=_own_env(), capture_output=True, check=False)
        except OSError:
            return ""
        return _sha(proc.stdout) if proc.returncode == 0 else ""

    def _env(self, _: str) -> str:
        return environment(self.python)

    def holds(self, kind: str, path: str, value: str) -> bool:
        """Whether an input still has the value a record saw."""
        now = self.value(kind, path)
        # Without git (the coding lane's sandbox) nothing can be added or committed either.
        return now == value or kind in ("tracked", "head") and now == ""


#: Said to whoever runs the tests of the installed clone, or of a worktree of it, before they were recorded.
OFFER = ("they are not recorded on this computer. Once the test-map job in the cockpit's Background panel is switched on and"
         " has run, an edit runs only the tests it can affect")


def offer_map(path: Path) -> str:
    """What to say where the `test-map` job could record these tests and has not, else "". The first time it is a notice on the screen too.

    The job is off until somebody switches it on: it runs the real tests unattended, and most boxes never run them.
    """
    installed = Path.home() / ".local/share/pronis/root"
    if os.environ.get("PRONIS_TEST_MAP") or not installed.is_dir() or map_path(installed.resolve()) != path:
        return ""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from machine import notify;"
            " notify.notice('test-map:offer', 'Faster tests after an edit', sys.argv[2], escalate_s=float('inf'))")
    offer = OFFER + ("" if shutil.which("strace") else ". It needs strace, which is not installed")
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        path.parent.mkdir(exist_ok=True)
        open(path.with_name("tests-offered"), "x").close()  # Once, also where no notice can be shown.
        subprocess.run([python_for(installed), "-c", code, str(installed), f"You ran the tests of this repository: {offer}."],
                       capture_output=True, check=False, timeout=5)
    return offer


def python_for(root: Path) -> str:
    """The Python a repository's tests run with: its own environment, else this one. The engine's where the engine is
    inside it, or inside the checkout this is a worktree of."""
    found = [root / ".venv/bin/python", root / "engine/.venv/bin/python"]
    with contextlib.suppress(OSError):
        where = (root / ".git").read_text()  # A worktree's is a file: "gitdir: <checkout>/.git/worktrees/<name>".
        found.append(Path(where.removeprefix("gitdir: ").split("/.git/")[0], "engine/.venv/bin/python"))
    return next((str(p) for p in found if p.exists()), sys.executable)


def test_files(root: Path, nested: list[str] | None = None) -> list[str]:
    """Every test file of this repository, never those of another one inside it that it ignores: `nested` gets those.

    One it does not ignore (a submodule) is part of it.
    """
    ignore = root / ".gitignore"
    ignored = {line.strip().rstrip("/") for line in ignore.read_text(errors="replace").splitlines()} if ignore.is_file() else set()

    def foreign(folder: str, name: str) -> bool:
        path = "/" + os.path.relpath(os.path.join(folder, name), root)
        return os.path.exists(os.path.join(folder, name, ".git")) and any(
            fnmatch.fnmatchcase(path if "/" in line else name, line if line.startswith("/") or "/" not in line else f"/{line}") for line in ignored)

    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED)
        inside = [d for d in dirs if foreign(folder, d)]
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
                          env=_own_env(), capture_output=True, text=True, check=False)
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

    def add(self, test: str, seconds: float, inputs: Iterable[tuple[str, str, str]], names: list[str] | None) -> None:
        ids = array.array("I")
        for row in sorted(inputs):
            self.db.execute("insert or ignore into input(kind, path, value) values(?, ?, ?)", row)
            ids.append(self.db.execute("select id from input where kind=? and path=? and value=?", row).fetchone()[0])
        blob = ids.tobytes()
        self.db.execute("delete from run where test=? and inputs=?", (test, blob))
        self.db.execute("insert into run(test, seconds, at, inputs, names) values(?, ?, ?, ?, ?)",
                        (test, seconds, time.time(), blob, json.dumps(names) if names is not None else None))
        self.db.execute("delete from run where test=? and id not in (select id from run where test=? order by id desc limit ?)",
                        (test, test, VARIANTS))
        self.db.execute("delete from tried where test=?", (test,))

    def prune(self) -> None:
        self.db.execute("delete from run where at < ?", (time.time() - RECORD_DAYS * 86400,))
        used: set[int] = set()
        for (blob,) in self.db.execute("select inputs from run"):
            used.update(array.array("I", blob))
        rows = self.db.execute("select id from input").fetchall()
        self.db.executemany("delete from input where id=?", [row for row in rows if row[0] not in used])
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


_NEAR = {"file": 1, "exists": 3, "list": 3, "tracked": 3, "head": 3, "env": 4}
_WORDS = {"file": "uses {path}", "exists": "looks for {path}",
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
    inputs = {row[0]: row[1:] for row in map_.db.execute("select id, kind, path, value from input")}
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

    def distance(test: str, i: int) -> int:
        """How far a change is from a test: nearest when it is the test's own file, or the file it is named after."""
        kind, path, _ = broken[i]
        own = Path(test.split("::")[0]).stem
        return 0 if kind == "file" and Path(path).stem in (own, own.removeprefix("test_"), own.removesuffix("_test")) else _NEAR[kind]

    def verdict(test: str) -> tuple[int, float, str] | None:
        """None when a record holds, else how near the change is, the seconds it took, and why."""
        best = None
        for seconds, ids, _ in runs[test]:
            hits = [i for i in ids if i in broken]
            if not hits:
                return None
            first = min(hits, key=lambda i: (i not in recent, distance(test, i)))
            near = broken[first]
            # With a time given, what is known to use the newest edit comes first.
            far = since is not None and not any(i in recent for i in hits)
            best = best or (distance(test, first) + 10 * far, seconds, _WORDS[near[0]].format(path=near[1]))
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
_CALLS = ("openat,?openat2,?open,execve,newfstatat,statx,?stat,?lstat,?access,?faccessat,faccessat2,?readlink,readlinkat,"
          "chdir,clone,clone3,?fork,?vfork")
_FORK = re.compile(r"^(\d+)\s+(?:<\.\.\. )?v?(?:fork|clone3?)\b")


def _unescape(text: str) -> str:
    """strace writes C escapes: `\\"`, `\\\\`, and an octal number for a byte outside ASCII."""
    if "\\" not in text:
        return text
    raw = _ESCAPE.sub(lambda m: chr(int(m[1], 8)) if m[1][0] in "01234567" else {"n": "\n", "t": "\t"}.get(m[1], m[1]), text)
    return raw.encode("latin-1", "replace").decode("utf-8", "surrogateescape")


#: `git remote -v` and `git remote get-url` answer from git's settings; they open the branch's ref only to learn the branch's name.
_ASKS_REMOTE = re.compile(r'execve\("[^"]*/git", \["[^"]*"(?:, "-[cC]", "(?:[^"\\]|\\.)*")*, "remote"(?:\]|, "(?:-v|--verbose)"\]|, "get-url", )')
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
    remotes: set[str] = set()  # The processes that are such a `git remote`.
    # Most of a trace is the same call again (an import's search, a git command's): read once per test, a third of a
    # gigabyte takes seconds instead of minutes. The value is the folder the line says its process is in, if any.
    again: dict[tuple[bool, bool, str], str | None] = {}
    for line in lines:
        number, _, said = line.partition(" ")
        if said.lstrip().startswith("execve(") and ") = -1 " not in said:
            (remotes.add if _ASKS_REMOTE.search(said) else remotes.discard)(number)
        # The same line counts from another git command, so what a `git remote` read is kept apart.
        if (known := again.get((number == main, number in remotes, said), "")) != "":
            cwd[number] = known or cwd.get(number) or cwd.get(parent, tree.root)
            continue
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
            again.clear()
            remotes.clear()
            continue
        at = _unescape(m["at"] or "")
        here = at if at and "(AT_FDCWD<" in line else None
        if here:
            cwd[pid] = here
        if call != "chdir" and (at or path.startswith("/")):
            again[pid == main, pid in remotes, said] = here
        # A sandbox (bwrap) reads what it mounts under /oldroot, then shows it under another name.
        path = path.removeprefix("/oldroot")
        path = os.path.normpath(os.path.join(at or cwd[pid], path))
        if call == "chdir":
            if line.rstrip().endswith("= 0"):
                cwd[pid] = path
            continue
        result = _RESULT.search(line)
        both = {path, _unescape(result["real"])} if result and result["real"] else {path}
        for source, target in binds.get(test, ()):
            both |= {source + p[len(target):] for p in list(both) if p == target or p.startswith(target.rstrip("/") + "/")}
        opened = call in ("open", "openat", "openat2", "execve")
        for p in both:
            if opened and pid not in remotes and (data := _GIT_DATA.search(p)):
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


def _recording_env(root: Path, work: Path, plan: dict) -> dict[str, str]:
    """`plugin` without what this box or the job set for itself (a root to act on, a repository, a display): it must not steer a test."""
    return {k: v for k, v in plugin(root, work, plan).items()
            if not k.startswith(("PRONIS_", "GIT_")) and k not in ("DISPLAY", "WAYLAND_DISPLAY")}


def _record_group(root: Path, python: str, file: str, only: list[str], timeout: float, work: Path, git_dirs: tuple[str, ...],
                  *, fast: bool = True) -> tuple[dict[str, dict], list[str], dict[str, set[tuple[str, str, str]] | str], Tree]:
    """Run `only` from one test file under the trace and return each test's inputs, or why it has none.

    `fast` traces through seccomp, under which a test that starts a sandbox of its own cannot.
    """
    before = Tree(root, python)
    folders, there = {}, {"."}
    for top in (before.root, *before.links):
        for folder, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d not in IGNORED]
            if rel := before.relative(folder):
                there.update(os.path.normpath(f"{rel}/{name}") for name in (*dirs, *files))
                folders["list", rel] = before.value("list", rel)
                if os.path.exists(os.path.join(folder, ".git")):
                    folders |= {(kind, rel): before.value(kind, rel) for kind in ("tracked", "head")}
    started = time.time()
    out, trace = work / "out.json", work / "trace"
    env = _recording_env(root, work, {"only": only}) | {"AFFECTED_OUT": str(out)}
    # Killed with this process, and strace takes the tests along: a stopped recording leaves nothing running.
    argv = ["setpriv", "--pdeathsig", "KILL", "strace", "-f", *(["--seccomp-bpf"] if fast else []), "-qq", "-y", "-s", "4096", "-e", "signal=none", "-e", f"trace={_CALLS}",
            "-o", str(trace), python, "-m", "pytest", "-q", "--maxfail=0", "-p", "no:cacheprovider", "-p", "affected_plugin", file]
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

    @functools.cache
    def altered(path: str) -> bool:
        """Whether the file at `path`, or a link or folder on the way to it, was written, replaced, moved or given another mode since the start."""
        for _ in range(40):  # As many links in a row as Linux follows.
            for part in (path, *map(str, Path(path).parents)):
                with contextlib.suppress(OSError):
                    info = os.lstat(part)
                    # What comes and goes in a folder dates its content too; a move dates only the folder itself.
                    own = info.st_mtime < started if stat.S_ISDIR(info.st_mode) else part == path or stat.S_ISLNK(info.st_mode)
                    if info.st_ctime >= started and own:
                        return True
            if not os.path.islink(path):
                return False
            path = os.path.join(os.path.dirname(path), os.readlink(path))
        return False

    def inputs(test: str) -> set[tuple[str, str, str]] | str:
        """The inputs `test` alone used, or which of them moved under it."""
        pairs = set(touched.get(test, ()))
        pairs |= {(kind, rel) for kind, path in report["paths"].get(test, ()) if (rel := after.relative(path))}
        found = {("env", "", after.value("env", ""))} | {(kind, rel, after.value(kind, rel)) for kind, rel in pairs}
        for kind, rel, value in found:
            try:
                rel.encode()
            except UnicodeEncodeError:
                return "it uses a file whose name is not UTF-8"
            real = after.relative(os.path.realpath(os.path.join(after.root, rel)))  # The walk enters no link.
            if kind in ("list", "tracked", "head") and folders.get((kind, rel), folders.get((kind, real), "-")) != value:
                return f"{rel} changed while it ran"
            folder, name = os.path.split(os.path.join(after.root, rel))
            itself = after.relative(os.path.join(os.path.realpath(folder), name))  # A link, where `real` is what it leads to.
            if kind in ("file", "exists") and any(p and os.path.lexists(os.path.join(after.root, p)) != (p in there) for p in (itself, real)):
                return f"{rel} came or went while it ran"
            if altered(path := os.path.join(after.root, rel)) or altered(os.path.realpath(path)):
                return f"{rel} changed while it ran"
        return found

    # Pytest looks at every file beside a test; only one it missed (a conftest.py) could change a result,
    # unless a hook of the repository ran then: it may have looked too.
    if not report["hooked"]:
        touched["*"] = {(kind, rel) for kind, rel in touched["*"] if kind != "exists" or after.value(kind, rel) == "-"}
    shared, started_with = inputs(""), inputs("*")
    common = next((x for x in (shared, started_with) if isinstance(x, str)), "")

    results = {} if common else {"": shared | started_with}
    for test, result in report["tests"].items():
        own = inputs(test)
        if not result["passed"] and not result["failed"] and (named := report["uses"].get(test)) and not common and not isinstance(own, str) \
                and result["traced"] and all(isinstance(rel, str) and (root / rel).is_file() for rel in named):
            # It cannot run under a trace and says so, and its file names what it uses. A name that is no file is a mistake.
            results[test] = own | results[""] | {("file", rel, after.value("file", rel)) for rel in named}
        elif not result["passed"]:
            results[test] = FAILED if result["failed"] else SKIPPED
        else:
            results[test] = common or (own if isinstance(own, str) else own | results[""])
    return report["tests"], report["names"], results


def _collect(root: Path, python: str, files: list[str], work: Path) -> dict[str, list[str]]:
    """The tests in each of `files`, as pytest names them."""
    names: dict[str, list[str]] = defaultdict(list)
    out = work / "names.json"
    env = _recording_env(root, work, {}) | {"AFFECTED_NAMES": str(out)}
    subprocess.run([python, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-p", "affected_plugin",
                    "--continue-on-collection-errors", "--maxfail=0", *files], cwd=root, env=env, capture_output=True, check=False)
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
        files = test_files(root) if files is None else list(dict.fromkeys(f.split("::")[0] for f in files))
        chosen = select(map_, Tree(root, python), files)
        recent = {t for t, at in map_.db.execute("select test, at from tried") if at > time.time() - RETRY_S and not retry}
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--git-dir"], cwd=root, env=_own_env(),
                                capture_output=True, text=True, check=False).stdout.split("\n")
        git_dirs = tuple(f"{d}/" for d in common if d)
        end = time.time() + budget if budget else None
        # Always the same folder, so that what a killed recording left is gone by the next one.
        shutil.rmtree(tmp := f"{map_file}.work", ignore_errors=True)
        os.mkdir(tmp)
        try:
            # The map cannot hold a name that is not UTF-8, so such a file always runs.
            asked = [f for f in chosen.files if f.isascii() or f.encode("utf-8", "replace").decode() == f]
            names = _collect(root, python, asked, Path(tmp)) if asked else {}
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
                    ran, listed, found = _record_group(root, python, file, only, timeout, work, git_dirs)
                    if again := [t for t in only if found.get(t) in (FAILED, SKIPPED)]:
                        slow = work / "slow"
                        slow.mkdir()
                        more = _record_group(root, python, file, again, timeout, slow, git_dirs, fast=False)
                        ran |= more[0]
                        found |= {t: more[2][t] for t in again if t in more[2]}
                    return file, only, (ran, listed, found)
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
                        ran, listed, found = result
                        if "" in found:
                            map_.add(file, 0, found[""], listed)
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
        end = time.time() + args.budget if args.budget else None
        code = 0
        for root in job_roots(Path.cwd()):
            if end:
                args.budget = end - time.time()
                if args.budget <= 0:
                    break
            os.chdir(root)
            print(f"{root.name}: ", end="", flush=True)
            try:
                code = _act(args) or code
            except (OSError, ValueError, sqlite3.Error) as e:  # The next one is still recorded, and the job still fails.
                print(f"not recorded: {e!r}")
                code = 1
        return code
    return _act(args)


def job_roots(root: Path) -> list[Path]:
    """This repository, then each one inside it somebody has recorded once: a first map is a person's choice, keeping it is the job's."""
    nested: list[str] = []
    if "PRONIS_TEST_MAP" not in os.environ:  # It names one map, this repository's.
        test_files(root, nested)
    return [root, *(root / d for d in sorted(nested) if not (root / d).is_symlink() and (path := map_path(root / d)) and path.exists())]


def _act(args: argparse.Namespace) -> int:
    root = Path.cwd()
    python = python_for(root)
    path = map_path(root)
    if path is None:
        print("not a git repository, and PRONIS_TEST_MAP names no map")
        return 1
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
    try:
        map_ = Map(path)
    except sqlite3.Error as e:
        print(f"the map cannot be read: {e}")
        return 0
    if args.action == "misses":
        return _misses(map_, Tree(root, python), Path(args.files[0]).read_text().splitlines(), path)
    chosen = select(map_, Tree(root, python), args.files or test_files(root))
    for test, (_, seconds, why) in sorted(chosen.why.items(), key=lambda item: item[1]):
        print(f"{seconds:7.2f}s  {test}  {why}")
    print(f"{len(chosen.why)} tests to run, {chosen.fresh} left out")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
