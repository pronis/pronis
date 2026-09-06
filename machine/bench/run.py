"""One turn, one candidate, one row: the whole v1 loop.

reconstruct -> check the repo out at the start SHA into a writable copy -> run the
candidate -> score the *end state* by re-executing the repo's own
`.conductor-check` (the grader already exists; it is a pass/fail gate) -> append a
row to `results.jsonl`, which is where the router reads.

Scoring never replays the transcript. A candidate that solves the task a different
way scores the same as one that reproduces the golden patch, which is the point.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from candidate import Candidate, StubCandidate
from reconstruct import Reconstructed, reconstruct_turn, safe_tracking_path, turns

RESULTS = Path(__file__).resolve().parent / "results.jsonl"
GATE = ".conductor-check"
# The copy is scratch, so an identity is needed and none of his is used.
GIT_ID = ["-c", "user.name=hai-bench", "-c", "user.email=bench@localhost"]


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


def score(repo_copy: Path, golden_commit: str | None = None) -> bool:
    """Did the end state pass? The repo's gate, else the golden commit's tests."""
    # A gate may guard against a dirty tree, so the candidate's work is committed
    # first — the same shape as a session ending in a commit.
    _git(repo_copy, "add", "-A")
    _git(repo_copy, *GIT_ID, "commit", "--quiet", "--allow-empty", "-m", "candidate", check=False)
    gate = repo_copy / GATE
    if gate.is_file():
        done = subprocess.run([str(gate)], cwd=repo_copy, capture_output=True, text=True)
        return done.returncode == 0
    if not golden_commit:
        return False
    changed = _git(repo_copy, "show", "--name-only", "--pretty=format:", golden_commit).stdout
    tests = [p for p in changed.split() if "test" in Path(p).name and p.endswith(".py")]
    if not tests:
        return False
    # SWE-bench's shape: the reference *tests* land on the candidate's end state.
    _git(repo_copy, "checkout", golden_commit, "--", *tests, check=False)
    done = subprocess.run(
        ["python", "-m", "pytest", "-q", *tests], cwd=repo_copy, capture_output=True, text=True
    )
    return done.returncode == 0


def append_row(row: dict, results: Path = RESULTS) -> dict:
    results.parent.mkdir(parents=True, exist_ok=True)
    with results.open("a") as fh:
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
) -> dict:
    """Run one turn against one candidate and return the row that was stored."""
    found = turns(transcript)
    if not found:
        raise ValueError(f"{transcript} holds no string-content user turn")
    turn = next((t for t in found if t.turn_id == turn_id), None) if turn_id else found[0]
    if turn is None:
        raise ValueError(f"{transcript} holds no turn {turn_id}")
    plan: Reconstructed = reconstruct_turn(turn, repo, file_history_root=file_history_root)

    base = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="hai-bench-"))
    copy = checkout(repo, plan.start_sha, base / "repo", plan.overlay)
    result = candidate.run(copy, plan.prompt)
    resolved = score(copy, plan.golden_commit)
    return append_row(
        {
            "model": candidate.name,
            "task_type": task_type,
            "repo": str(Path(repo).resolve()),
            "turn_id": turn.turn_id,
            "resolved": resolved,
            "fidelity": plan.fidelity,
            "cost_usd": result.cost_usd,
            "turns": result.turns,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        results,
    )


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
