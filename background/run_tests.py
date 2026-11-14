"""Run a repository's pytest and print only what a coding agent needs from it.

Everything passing is one line. A failure prints pytest's failure sections and its
short summary, cut to `MAX_CHARS`, never the progress dots or the passing tests: a
small model's window is spent on what it has to fix, not on what already works.

Runs with whatever python is at hand (inside the lane's sandbox, the system one) and
hands the tests to the repository's own `.venv` when the lane installed one, else to
itself. Arguments go to pytest unchanged: test files, `-k`, `-x`.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

#: What the agent is shown of a failing run, at most.
MAX_CHARS = 4000
#: The banner pytest opens its tracebacks with.
SECTION = re.compile(r"^=+ (FAILURES|ERRORS) =+$")
SUMMARY = re.compile(r"^=+ short test summary info =+$")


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


def main(argv: list[str]) -> int:
    venv = Path(".venv/bin/python")
    python = str(venv) if venv.exists() else sys.executable
    argv_ = [python, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "--tb=short", "-rfE", *argv]
    env = dict(os.environ)
    if Path("src").is_dir():
        # The lane's editable install points at the repo's host path, and the sandbox mounts
        # the repo at /repo, so the package resolves only through its `src/` directly.
        # shortcut: src layout only (every sidecar's); a flat package imports from cwd anyway.
        env["PYTHONPATH"] = os.pathsep.join(p for p in ("src", env.get("PYTHONPATH", "")) if p)
    proc = subprocess.run(argv_, capture_output=True, text=True, check=False, env=env)
    print(summarize(proc.stdout + proc.stderr, proc.returncode))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
