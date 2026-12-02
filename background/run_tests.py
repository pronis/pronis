"""Run a repository's pytest and print only what a coding agent needs from it.

Everything passing is one line. A failure prints pytest's failure sections and its
short summary, cut to `MAX_CHARS`, never the progress dots or the passing tests: a
small model's window is spent on what it has to fix, not on what already works.

Runs with whatever python is at hand (inside the lane's sandbox, the system one) and
hands the tests to the repository's own `.venv` when the lane installed one, else to
itself. Arguments go to pytest unchanged: test files, `-k`, `-x`.

Then it runs ruff, as the repository's gate does, over the Python files changed since
HEAD, and fails on any finding those files did not already have at HEAD: the gate fails
on them too, and an agent that never saw one finished believing it was done. Without
git it lints the whole repository and says the findings could not be compared.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

#: What the agent is shown of a failing run, at most.
MAX_CHARS = 4000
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
    tracebacks, summary = "\n".join(lines[start:at]), "\n".join(lines[at:])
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


def main(argv: list[str]) -> int:
    venv = Path(".venv/bin/python")
    python = str(venv) if venv.exists() else sys.executable
    argv_ = [python, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "--tb=short", "-rfE", *argv]
    env = dict(os.environ)
    if Path("src").is_dir():
        # A repo with no install of its own still imports its package, through `src/` directly.
        # shortcut: src layout only (every sidecar's); a flat package imports from cwd anyway.
        env["PYTHONPATH"] = os.pathsep.join(p for p in ("src", env.get("PYTHONPATH", "")) if p)
    proc = subprocess.run(argv_, capture_output=True, text=True, check=False, env=env)
    # stderr first: a plugin warning there must not become the last line, which is the summary.
    shown = summarize(proc.stderr + proc.stdout, proc.returncode)
    found = lint()
    print(f"{shown}\n{found[:MAX_CHARS]}" if found else shown)
    return proc.returncode or (1 if found else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
