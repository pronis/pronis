"""One turn, one candidate, one row: the whole v1 loop.

reconstruct -> check the repo out at the start SHA into a writable copy -> run the
candidate -> score the *end state* by re-executing the repo's own
`.conductor-check` and, where the golden commit changed tests, those tests (see
`score`) -> append a
row to `results.jsonl`, which is where the router reads.

Scoring never replays the transcript. A candidate that solves the task a different
way scores the same as one that reproduces the golden patch, which is the point.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from candidate import Candidate, StubCandidate
from reconstruct import Reconstructed, reconstruct_turn, safe_tracking_path, turns

RESULTS = Path(__file__).resolve().parent / "results.jsonl"
GATE = ".conductor-check"
# The copy is scratch, so an identity is needed and none of his is used.
GIT_ID = ["-c", "user.name=hai-bench", "-c", "user.email=bench@localhost"]
# v1 wrote {model, task_type, repo, turn_id, resolved, fidelity, cost_usd, turns, ts}.
# v2 adds the observables that rank passing variants instead of just gating them.
SCHEMA = 2


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=check
    )


def checkout(
    repo: Path, start_sha: str, dest: Path, overlay: dict[str, bytes] | None = None
) -> Path:
    """A writable clone of `repo`, detached at `start_sha`, with `overlay` laid on
    top — the uncommitted working state a turn's file-history recovers. Runs in the
    unsandboxed parent, before any bwrap sandbox is built around `dest`."""
    subprocess.run(
        ["git", "clone", "--quiet", "--no-checkout", str(repo), str(dest)],
        capture_output=True,
        text=True,
        check=True,
    )
    _git(dest, "checkout", "--quiet", "--detach", start_sha)
    for tracking_path, content in (overlay or {}).items():
        target = safe_tracking_path(dest, tracking_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return dest


def golden_patch(repo: Path, start_sha: str, golden_commit: str) -> str:
    """The known-good diff — the reference, never the grader."""
    return _git(repo, "diff", f"{start_sha}..{golden_commit}").stdout


def _changed_files(repo: Path, commit: str) -> set[str]:
    """Paths touched by `commit`, relative to its own parent."""
    out = _git(repo, "show", "--name-only", "--pretty=format:", commit).stdout
    return {line for line in out.split() if line}


def _diff_stat(repo_copy: Path) -> tuple[set[str], int]:
    """Files touched and total added+deleted lines in the copy's staged diff
    against HEAD (the start SHA the copy was checked out at) — the candidate's
    own change, before `score()`'s commit folds it into history."""
    _git(repo_copy, "add", "-A")
    out = _git(repo_copy, "diff", "--cached", "--numstat").stdout
    files: set[str] = set()
    lines = 0
    for row in out.splitlines():
        parts = row.split("\t")
        if len(parts) != 3:
            continue
        added, removed, path = parts
        files.add(path)
        for count in (added, removed):
            if count.isdigit():
                lines += int(count)
    return files, lines


def _overlap(candidate_files: set[str], golden_files: set[str]) -> tuple[float | None, float | None]:
    """Precision/recall of `candidate_files` against `golden_files` — `None` where
    the denominator is empty rather than a misleading 0.0 or 1.0."""
    if not candidate_files or not golden_files:
        return None, None
    hit = len(candidate_files & golden_files)
    return hit / len(candidate_files), hit / len(golden_files)


def score(
    repo_copy: Path, golden_commit: str | None = None, source: Path | None = None
) -> tuple[bool, str]:
    """`(passed, grader)`. Where the golden commit changed test files the grade is
    fail-to-pass: the gate (no regressions) AND those tests, checked out onto the
    end state, must pass. A gate alone is not a grade — the start state of a past
    turn usually passes it, so a candidate that changes nothing would "resolve".
    With no golden test file it falls back to the gate alone ("gate-only").
    `source` is the repo the copy came from; its `.venv` runs the golden tests."""
    # A gate may guard against a dirty tree, so the candidate's work is committed
    # first — the same shape as a session ending in a commit.
    _git(repo_copy, "add", "-A")
    _git(repo_copy, *GIT_ID, "commit", "--quiet", "--allow-empty", "-m", "candidate", check=False)
    tests = []
    if golden_commit:
        tests = [p for p in _changed_files(repo_copy, golden_commit) if "test" in Path(p).name and p.endswith(".py")]
    grader = "fail-to-pass" if tests else "gate-only"
    gate = repo_copy / GATE
    if source:
        _link_siblings(Path(source), repo_copy)
    if gate.is_file():
        if subprocess.run([str(gate)], cwd=repo_copy, capture_output=True, text=True).returncode != 0:
            return False, grader
    elif not tests:
        return False, grader
    if not tests:
        return True, grader
    # SWE-bench's shape: the reference *tests* land on the candidate's end state.
    _git(repo_copy, "checkout", golden_commit, "--", *tests, check=False)
    # The gate's `uv sync` builds the copy its own venv; the source's holds the source
    # installed editable, so its `src/` would shadow the candidate's without PYTHONPATH.
    venvs = [repo_copy / ".venv/bin/python"] + ([Path(source) / ".venv/bin/python"] if source else [])
    python = next((str(v) for v in venvs if v.exists()), sys.executable)
    env = dict(os.environ)
    if (repo_copy / "src").is_dir():
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(repo_copy / "src"), env.get("PYTHONPATH")]))
    done = subprocess.run(
        [python, "-m", "pytest", "-q", *tests], cwd=repo_copy, capture_output=True, text=True, env=env
    )
    return done.returncode == 0, grader


def _link_siblings(source: Path, repo_copy: Path) -> None:
    """A gate may reach a path dependency beside its repo (`../EvolveJarvis` in a
    sidecar's uv.lock); the copy's parent gets a link to each of the source's siblings."""
    for sibling in Path(source).resolve().parent.iterdir():
        link = repo_copy.parent / sibling.name
        if sibling.name != Path(source).resolve().name and not link.exists() and not link.is_symlink():
            link.symlink_to(sibling)


def append_row(row: dict, results: Path = RESULTS) -> dict:
    results.parent.mkdir(parents=True, exist_ok=True)
    with results.open("a+") as fh:
        # A run killed mid-write leaves a last line with no newline. Appending
        # straight onto it would fuse the two and lose *both* rows, so the next
        # writer closes it first — the torn half stays unreadable, the new row
        # does not join it.
        if fh.tell():
            fh.seek(fh.tell() - 1)
            if fh.read(1) != "\n":
                fh.write("\n")
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def bench(
    transcript: Path,
    repo: Path,
    candidate: Candidate,
    *,
    task_type: str = "code",
    turn_id: str | None = None,
    results: Path = RESULTS,
    workdir: Path | None = None,
    file_history_root: Path | None = None,
    extra: Mapping[str, object] | None = None,
) -> dict:
    """Run one turn against one candidate and return the row that was stored.

    `extra` is merged into the row — `plan.py` stamps the matrix cell
    (plan, variant, repeat) it ran, which is what a resume reads back."""
    found = turns(transcript)
    if not found:
        raise ValueError(f"{transcript} holds no string-content user turn")
    turn = next((t for t in found if t.turn_id == turn_id), None) if turn_id else found[0]
    if turn is None:
        raise ValueError(f"{transcript} holds no turn {turn_id}")
    plan: Reconstructed = reconstruct_turn(turn, repo, file_history_root=file_history_root)

    base = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="hai-bench-"))
    # Each copy is a whole clone (~400 MB for a sidecar) on a tmpfs /tmp; one left per
    # row filled it within a run and every later grade failed on ENOSPC.
    try:
        copy = checkout(repo, plan.start_sha, base / "repo", plan.overlay)
        started = time.monotonic()
        result = candidate.run(copy, plan.prompt)
        wall_clock_s = time.monotonic() - started
        candidate_files, diff_lines = _diff_stat(copy)
        golden_files = _changed_files(repo, plan.golden_commit) if plan.golden_commit else set()
        precision, recall = _overlap(candidate_files, golden_files)
        resolved, grader = score(copy, plan.golden_commit, repo)
        tree_dirty = bool(_git(copy, "status", "--porcelain").stdout.strip())
        return append_row(
            {
                "schema": SCHEMA,
                "model": candidate.name,
                "task_type": task_type,
                "repo": str(Path(repo).resolve()),
                "turn_id": turn.turn_id,
                "resolved": resolved,
                "grader": grader,
                "fidelity": plan.fidelity,
                "cost_usd": result.cost_usd,
                "turns": result.turns,
                "wall_clock_s": wall_clock_s,
                "diff_files_touched": len(candidate_files),
                "diff_lines_changed": diff_lines,
                "file_overlap_precision": precision,
                "file_overlap_recall": recall,
                "tree_dirty": tree_dirty,
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                **(extra or {}),
            },
            results,
        )
    finally:
        if not workdir:
            shutil.rmtree(base, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("transcript", type=Path)
    ap.add_argument("repo", type=Path)
    ap.add_argument("--turn-id")
    ap.add_argument("--task-type", default="code")
    ap.add_argument("--results", type=Path, default=RESULTS)
    # The default candidate needs a live key, so the CLI's own default is the
    # stub replaying the golden patch: a self-check of the loop, not a model run.
    ap.add_argument("--golden", action="store_true", help="replay the golden patch as the candidate")
    args = ap.parse_args(argv)
    if not args.golden:
        ap.error("v1 CLI runs only --golden; wire a model candidate in code")
    found = turns(args.transcript)
    turn = next((t for t in found if t.turn_id == args.turn_id), found[0]) if found else None
    if turn is None:
        ap.error("no string-content user turn in that transcript")
    plan = reconstruct_turn(turn, args.repo)
    stub = StubCandidate(golden_patch(args.repo, plan.start_sha, plan.golden_commit), name="golden")
    row = bench(
        args.transcript,
        args.repo,
        stub,
        task_type=args.task_type,
        turn_id=turn.turn_id,
        results=args.results,
    )
    print(json.dumps(row, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
