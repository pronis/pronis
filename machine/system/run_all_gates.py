#!/usr/bin/env python3
"""Run every component repo's own `.conductor-check`, one after another, and report.

Each repo already owns its gate; nothing here re-implements what they check. This
answers only the question no single gate can: is the whole composition green right
now. Conductor runs one gate per task, so between passes nobody asks that, and the
one failure this catches is the cross-repo kind — a change landed in one repo that
reds a gate in another, which stays invisible until that repo's next task.

The repo list is derived from `SYSTEM.md` through `system_map.components()` rather
than written out here, so a component added to the map is picked up with no edit to
this file. A hardcoded list would rot silently into coverage that is not there.

Gates run sequentially on purpose. Several share one interpreter
(`EvolveJarvis/.venv`), so running them together would have two suites importing
into the same environment at once.

Exit code is the number of failing gates.

Usage:
    python3 machine/system/run_all_gates.py [--timeout SECONDS] [--only NAME ...]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from system_map import components, repo_path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addons"))
from addons import load_catalogue  # noqa: E402

# A gate inherits the caller's environment. Strip the display the same way every
# `.conductor-check` does at its top, so a suite behaves here as it does under
# conductor, which has no display at all.
STRIP_ENV = ("DISPLAY", "WAYLAND_DISPLAY")

OK, FAILED, ABSENT, TIMEOUT = "ok", "FAILED", "absent", "TIMED OUT"


def gate_repos() -> list[str]:
    """Every distinct repo the map names, in page order, then each catalogue addon's repo the map
    does not name (machine/addons/catalogue.toml): an addon is no component of the map, yet its
    code runs on every box that enables it, so its gate counts toward "the composition is green"."""
    seen: list[str] = []
    for component in components():
        if component.root not in seen:
            seen.append(component.root)
    for row in load_catalogue().values():
        # SYSTEM.md may still name the checkout by its old `hai-` name: one repo, one gate.
        if row["dir"] not in seen and f"hai-{row['dir']}" not in seen:
            seen.append(row["dir"])
    return seen


def last_line(text: str) -> str:
    """A gate's verdict is its last non-empty line — that is where each one prints it."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def run_gate(repo: str, timeout: int, github: Path | None = None) -> tuple[str, float, str]:
    """Run one repo's gate. Returns (status, seconds, the line worth reading)."""
    # `repo_path` is what knows hai-os is the tree the others sit inside, not a
    # sibling of them. `github` stays overridable so the tests can point the whole
    # runner at a tmp dir of fake repos.
    path = (github / repo) if github is not None else repo_path(repo)
    gate = path / ".conductor-check"
    if not path.is_dir():
        return ABSENT, 0.0, "repo not checked out on this box"
    if not gate.is_file():
        return ABSENT, 0.0, "no .conductor-check"
    # Present but not executable is a real fault, not an absence: conductor would
    # fail the task on it rather than skip the repo.
    if not gate.stat().st_mode & 0o111:
        return FAILED, 0.0, ".conductor-check is not executable"

    env = {k: v for k, v in os.environ.items() if k not in STRIP_ENV}
    started = time.monotonic()
    try:
        done = subprocess.run(
            [str(gate)], cwd=path, env=env, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return TIMEOUT, time.monotonic() - started, f"no verdict within {timeout}s"
    elapsed = time.monotonic() - started
    # Gates print their verdict on stdout; one that crashed leaves it on stderr.
    verdict = last_line(done.stdout) or last_line(done.stderr)
    return (OK if done.returncode == 0 else FAILED), elapsed, verdict


def main() -> int:
    parser = argparse.ArgumentParser(description="Run every component repo's gate.")
    parser.add_argument("--timeout", type=int, default=1800, help="per-gate seconds")
    parser.add_argument("--only", nargs="*", default=None, help="run just these repos")
    args = parser.parse_args()

    repos = gate_repos()
    if args.only:
        unknown = [name for name in args.only if name not in repos]
        if unknown:
            print(f"not components of this system: {', '.join(unknown)}", file=sys.stderr)
            return 2
        repos = [name for name in repos if name in args.only]

    results = []
    for repo in repos:
        print(f"[*] {repo}", flush=True)
        status, elapsed, verdict = run_gate(repo, args.timeout)
        print(f"    {status} in {elapsed:.0f}s — {verdict}", flush=True)
        results.append((repo, status, elapsed, verdict))

    failed = [r for r in results if r[1] in (FAILED, TIMEOUT)]
    absent = [r for r in results if r[1] == ABSENT]
    print()
    print(
        f"{len(results)} gate(s): {len(results) - len(failed) - len(absent)} ok, "
        f"{len(failed)} failing, {len(absent)} absent"
    )
    for repo, status, _, verdict in failed:
        print(f"  {status}: {repo} — {verdict}")
    return len(failed)


if __name__ == "__main__":
    raise SystemExit(main())
