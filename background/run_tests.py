"""Run the tests a change can affect and print only what a coding agent needs from them.

With no arguments it runs the tests whose recorded inputs changed, the closest to the change first
(`affected.py`; the `test-map` job records them once somebody switches it on), and says how many it left
out. It runs every test when there is no map, with `--all`, or with `PRONIS_AFFECTED_TESTS=0` in the environment.
`--limit SECONDS` is for right after an edit: it stops at that much recorded test time, says how many
tests it did not reach, prints less and leaves ruff out. `PRONIS_TESTS_SINCE`, a time in seconds, counts
only what was written after it as a change: the coding lane sets it. Any other argument goes to pytest unchanged and nothing is left out: test files, `-k`, `-x`.

Everything passing is one line. A failure prints pytest's failure sections and its
short summary, cut to `MAX_CHARS`, never the progress dots or the passing tests: a
small model's window is spent on what it has to fix, not on what already works.

Runs with whatever python is at hand (inside the lane's sandbox, the system one) and
hands the tests to the repository's own `.venv` when the lane installed one, else to
itself.

Then it runs ruff, as the repository's gate does, over the Python files changed since
HEAD, and fails on any finding those files did not already have at HEAD: the gate fails
on them too, and an agent that never saw one finished believing it was done. Without
git it lints the whole repository and says the findings could not be compared.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

import affected

#: What the agent is shown of a failing run, at most.
MAX_CHARS = 4000
#: More recorded test time than this is worth starting several workers for.
PARALLEL_S = 20
#: The banner pytest opens its tracebacks with.
SECTION = re.compile(r"^=+ (FAILURES|ERRORS) =+$")
SUMMARY = re.compile(r"^=+ short test summary info =+$")
#: One finding in ruff's concise format: `path:line:col: RULE message`.
FINDING = re.compile(r"^(?P<path>[^:\n]+):\d+:\d+: (?P<rule>[A-Z]+[0-9]+)\b")


def summarize(output: str, code: int, *, max_chars: int = MAX_CHARS) -> str:
    """What the agent is shown of one pytest run that exited with `code`."""
    lines = output.rstrip().splitlines()
    if not lines:
        return f"pytest printed nothing and exited {code}."
    if code == 0:
        return lines[-1].strip("= ")
    start = next((i for i, line in enumerate(lines) if SECTION.match(line)), None)
    if start is None:
        # A usage error or nothing collected: no traceback section, so its last lines say why.
        return "\n".join(lines[-20:])[-max_chars:]
    at = next((i for i, line in enumerate(lines) if SUMMARY.match(line)), len(lines) - 1)
    # Failures before import errors, as the cut takes the end: a file may not import here for want of a repository.
    failures = next((i for i in range(start, at) if "FAILURES" in lines[i] and SECTION.match(lines[i])), start)
    tracebacks, summary = "\n".join(lines[failures:at] + lines[start:failures]), "\n".join(lines[at:])
    room = max_chars - len(summary)
    if len(tracebacks) > room:
        cut = len(tracebacks) - max(room, 0)
        tracebacks = (f"{tracebacks[: max(room, 0)]}\n[{cut} characters of tracebacks cut; run one"
                      " failing test on its own (`-k name`) to see all of it]")
    return f"{tracebacks}\n{summary}"


def _ruff() -> str | None:
    """The repository's own ruff, else one beside this python, else one on PATH."""
    for candidate in (Path(".venv/bin/ruff"), Path(sys.executable).parent / "ruff"):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("ruff")


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def _findings(ruff: str, *args: str, stdin: str | None = None) -> list[str]:
    proc = subprocess.run([ruff, "check", "--no-cache", "--output-format", "concise", *args], input=stdin,
                          capture_output=True, text=True, check=False)
    return [line for line in proc.stdout.splitlines() if FINDING.match(line)]


def lint() -> str:
    """Ruff's findings the agent added, or "" when there are none or no ruff to run."""
    ruff = _ruff()
    if ruff is None:
        return ""
    changed = _git("diff", "--name-only", "HEAD", "--", "*.py")
    if changed.returncode != 0:
        found = _findings(ruff, ".")
        note = "(no git here, so these could not be compared with HEAD: some may predate your change)"
        return "\n".join([f"ruff found {len(found)} finding(s) {note}:", *found]) if found else ""
    untracked = _git("ls-files", "--others", "--exclude-standard", "--", "*.py").stdout
    paths = sorted({p for p in (changed.stdout + untracked).splitlines() if p and Path(p).is_file()})
    new: list[str] = []
    for path in paths:
        now = _findings(ruff, path)
        head = _git("show", f"HEAD:{path}")
        before = _findings(ruff, "--stdin-filename", path, "-", stdin=head.stdout) if head.returncode == 0 else []
        # Line numbers shift with any edit, so a finding is new when its rule occurs more often than at HEAD.
        rules = [FINDING.match(line)["rule"] for line in before]
        for line in now:
            rule = FINDING.match(line)["rule"]
            if rule in rules:
                rules.remove(rule)
            else:
                new.append(line)
    if not new:
        return ""
    head_line = f"ruff found {len(new)} new finding(s) in files you changed; the repository's gate fails on them:"
    return "\n".join([head_line, *new])


def _parallel(python: str) -> list[str]:
    """pytest-xdist's flags when the tests' python has it."""
    packages = Path(python).parent.parent.glob("lib/python3*/site-packages/xdist")
    if not any(packages) and not (python == sys.executable and find_spec("xdist")):
        return []
    return ["-n", os.environ.get("PRONIS_TEST_WORKERS") or str(min(4, os.cpu_count() or 1))]


def _everything() -> list[str]:
    """Pytest's arguments for every test: a bare pytest would also collect the repositories checked out inside this one."""
    affected.test_files(Path.cwd(), nested := [])
    return [f"--ignore={path}" for path in nested]


def _choose(python: str, limit: float | None) -> tuple[list[str] | None, dict, str, set[str]]:
    """What to hand pytest: its arguments (None: nothing to run), the plugin's plan, what to say of the
    choice, and the tests known to have failed before."""
    root = Path.cwd()
    files = affected.test_files(root)
    everything = _everything()
    path = affected.map_path(root)
    if path is None or not path.exists():
        if path is None or not (offer := affected.offer_map(path)):
            return everything, {}, "", set()
        return everything + _parallel(python), {}, f"every test: {offer}", set()
    try:
        map_ = affected.Map(path)
        since = float(os.environ.get("PRONIS_TESTS_SINCE") or 0) or None
        chosen = affected.select(map_, affected.Tree(root, python), files, since)
        recorded = map_.db.execute("select 1 from run limit 1").fetchone()
        failed = {t for (t,) in map_.db.execute("select test from tried where why=?", (affected.FAILED,))}
    except sqlite3.Error as e:
        return everything, {}, f"every test: the map cannot be read, {e}", set()
    if not recorded or not (chosen.fresh or failed or limit):
        return everything + _parallel(python), {}, "every test: none has a record that holds", set()
    order = sorted(chosen.why, key=lambda t: chosen.why[t][:2])
    late: set[str] = set()
    spent = 0.0
    for test in order:
        if limit and spent + chosen.why[test][1] > limit:
            late.add(test)
        else:
            spent += chosen.why[test][1]
    skip = {t for tests in chosen.files.values() for t in tests} | late
    args = [f for f in chosen.files if any(t.startswith(f + "::") for t in chosen.why.keys() - late)
            or not any(t.startswith(f + "::") for t in chosen.why)]
    unknown = f"; {chosen.unknown} have no record that still holds, so nothing says whether it affects them" if chosen.unknown else ""
    said = f"{chosen.fresh} others use nothing that changed{'' if since else '; --all runs them too'}{unknown}"
    if limit:
        said = (f"{len(late)} more can be affected and were not reached within {limit:g} s" if late else "") + unknown
        said = said.removeprefix("; ")
    if not args:
        return None, {}, said, failed
    plan = {"skip": sorted(skip), "first": order, "unknown": [f for f in args if not any(t.startswith(f + "::") for t in skip)]}
    if spent > PARALLEL_S:
        args += _parallel(python)
    return args, plan, said, failed


def main(argv: list[str]) -> int:
    limit = None
    if argv[:1] == ["--limit"] and len(argv) == 2:
        limit, argv = float(argv[1]), []
    python = affected.python_for(Path())
    plan, said, failed = {}, "", set()
    if argv == ["--all"] or not argv and os.environ.get("PRONIS_AFFECTED_TESTS") == "0":
        argv = _everything()
    elif not argv:
        argv, plan, said, failed = _choose(python, limit)
    if argv is None:
        code, shown = 0, "No test was run" if "not reached" in said else "No recorded test uses what changed"
    elif limit and not plan:
        why = said.removeprefix("every test: ") or ("choosing them is switched off" if os.environ.get("PRONIS_AFFECTED_TESTS") == "0"
                                                    else "there is no map to choose them from")
        code, shown, said = 0, f"No tests were run: {why}", ""
    else:
        with tempfile.TemporaryDirectory(prefix="affected-") as work:
            # `src/` goes on the path there: a repo with no install of its own still imports its package.
            # shortcut: src layout only (every sidecar's); a flat package imports from cwd anyway.
            env = affected.plugin(Path(), Path(work), plan)
            argv_ = [python, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "-p", "affected_plugin",
                     "--tb=short", "-rfE", *(["--continue-on-collection-errors"] if plan else []), *argv]
            proc = subprocess.run(argv_, capture_output=True, text=True, check=False, env=env)
        code = proc.returncode
        # pytest-xdist also ends with 5 when all its workers died.
        if code == 5 and plan and "node down: " not in proc.stdout:
            # Nothing failed: what the chosen files held is gone or skipped, and that is said.
            code = 0
            if plan["unknown"]:
                said = f"no test was found in {', '.join(plan['unknown'])}" + (f"; {said}" if said else "")
        # stderr first: a plugin warning there must not become the last line, which is the summary.
        shown = summarize(proc.stderr + proc.stdout, code, max_chars=MAX_CHARS // 2 if limit else MAX_CHARS)
        if before := sorted(t for t in failed if f"FAILED {t}" in proc.stdout or f"ERROR {t}" in proc.stdout):
            shown += "\nFailed before too, when last recorded: " + ", ".join(before)
    if said:
        shown = f"{shown} ({said})" if code == 0 else f"{shown}\n({said})"
    found = "" if limit else lint()
    print(f"{shown}\n{found[:MAX_CHARS]}" if found else shown)
    return code or (1 if found else 0)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")  # A file name need not be UTF-8.
    sys.exit(main(sys.argv[1:]))
