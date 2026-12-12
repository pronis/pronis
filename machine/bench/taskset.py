"""Which of ~/.claude/projects' turns this harness can actually grade.

`run.py`'s `bench()` takes `turns(transcript)[0]` when no `--turn-id` is given — it
has no notion of a corpus, only a transcript handed to it one at a time. Picking
gradeable turns out of hundreds of session files by hand does not scale, so this
scans a directory tree of transcripts and keeps only the turns that clear every
condition the harness actually needs:

- the turn's `cwd` resolves to a git repo that still exists on disk;
- that repo carries an executable `.conductor-check` (else there is no grader);
- `reconstruct_turn` finds both a `start_sha` and a `golden_commit` (a turn that
  changed nothing cannot be scored);
- the golden diff between them is non-empty;
- it is the earliest turn ending at its (repo, golden commit): later turns of a
  session share the commit and carry the earlier turns' partial work, so they
  duplicate the task rather than add one;
- the repo is not under `sandbox.py`'s `DENIED` list (`denied_root` answers this
  directly — never reimplemented here).

`--from-commits` builds the other kind of task set: every commit of pronis and
its sidecars (or the repos named) up to `COMMITS_UNTIL` that changed a test file,
the parent as start and the message as prompt (`reconstruct_commit`). Its tasks
are the same on every box, so it is the shared benchmark; the transcript one is
personal.

Every rejection is counted by reason, because on a first run that count is the
more useful half: it says what fraction of a real history is gradeable at all.

PRIVACY: a prompt is his own writing. Only its length and a sha256 hash are ever
stored — never the text — so a task set is safe to keep around, though a task set
built from real transcripts is still never committed; the fixture under test is
synthetic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from reconstruct import Turn, is_golden_test, reconstruct_commit, reconstruct_turn, turns
from mounts import sidecars
from sandbox import denied_root

GATE = ".conductor-check"

NO_REPO = "no_repo"
DENIED_REPO = "denied_repo"
NO_GATE = "no_gate"
NO_START_COMMIT = "no_start_commit"
NO_GOLDEN_COMMIT = "no_golden_commit"
EMPTY_DIFF = "empty_diff"
SAME_GOLDEN = "same_golden"
NO_TESTS = "no_tests"

#: The shared task set's cut-off: every box scanning the same repos up to this
#: date builds the same tasks, so results from different people compare.
COMMITS_UNTIL = "2026-10-23T00:00:00+00:00"
PRONIS_ROOT = Path(__file__).resolve().parents[2]

DOC_EXT = {".md", ".rst", ".txt"}
CONFIG_EXT = {".toml", ".yaml", ".yml", ".json", ".ini", ".cfg"}
CONFIG_NAMES = {"Dockerfile", "Makefile", ".gitignore", ".editorconfig"}


@dataclass(frozen=True)
class DiffStat:
    paths: list[str]
    lines: int


def _is_test_path(path: str) -> bool:
    p = Path(path)
    return (
        "test" in p.parts
        or "tests" in p.parts
        or p.name.startswith("test_")
        or p.name.endswith("_test.py")
    )


def guess_task_type(paths: list[str]) -> str:
    """A coarse label from the changed paths alone — never from the prompt."""
    if not paths:
        return "code"
    if all(_is_test_path(p) for p in paths):
        return "test"
    if all(Path(p).suffix in DOC_EXT for p in paths):
        return "docs"
    if all(Path(p).suffix in CONFIG_EXT or Path(p).name in CONFIG_NAMES for p in paths):
        return "config"
    return "code"


def _resolve_repo(cwd: str, cache: dict[str, Path | None]) -> Path | None:
    """The git toplevel `cwd` sits in, or None if it no longer resolves to one."""
    if not cwd:
        return None
    if cwd in cache:
        return cache[cwd]
    result = None
    if Path(cwd).is_dir():
        done = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True
        )
        if done.returncode == 0:
            result = Path(done.stdout.strip())
    cache[cwd] = result
    return result


def _has_gate(repo: Path, cache: dict[Path, bool]) -> bool:
    if repo not in cache:
        gate = repo / GATE
        cache[repo] = gate.is_file() and os.access(gate, os.X_OK)
    return cache[repo]


def _diff_stat(repo: Path, start_sha: str, golden_commit: str) -> DiffStat:
    out = subprocess.run(
        ["git", "-C", str(repo), "diff", "--numstat", f"{start_sha}..{golden_commit}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    paths: list[str] = []
    lines = 0
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, removed, path = parts
        paths.append(path)
        lines += sum(int(v) for v in (added, removed) if v.isdigit())
    return DiffStat(paths=paths, lines=lines)


def evaluate_turn(
    turn: Turn,
    *,
    repo_cache: dict[str, Path | None],
    gate_cache: dict[Path, bool],
    file_history_root: Path | None = None,
) -> tuple[dict | None, str | None]:
    """`(record, None)` if `turn` is gradeable, else `(None, rejection_reason)`."""
    repo = _resolve_repo(turn.cwd, repo_cache)
    if repo is None:
        return None, NO_REPO
    if denied_root(repo) is not None:
        return None, DENIED_REPO
    if not _has_gate(repo, gate_cache):
        return None, NO_GATE
    try:
        plan = reconstruct_turn(turn, repo, file_history_root=file_history_root)
    except (ValueError, subprocess.CalledProcessError):
        # No commit before the turn, or `turn.branch` no longer exists (deleted
        # since) — either way, no start state to reconstruct from.
        return None, NO_START_COMMIT
    if plan.golden_commit is None:
        return None, NO_GOLDEN_COMMIT
    diff = _diff_stat(repo, plan.start_sha, plan.golden_commit)
    if not diff.paths:
        return None, EMPTY_DIFF
    record = {
        "turn_id": turn.turn_id,
        "session_id": turn.session_id,
        # plan.py replays a task set turn by turn, and `bench()` needs the file
        # the turn came out of — a session id alone would have to be searched for.
        "transcript": str(turn.transcript),
        "repo": str(repo),
        "start_sha": plan.start_sha,
        "golden_commit": plan.golden_commit,
        "prompt_length": len(turn.prompt),
        "prompt_sha256": hashlib.sha256(turn.prompt.encode()).hexdigest(),
        "diff_files": len(diff.paths),
        "diff_lines": diff.lines,
        "fidelity": plan.fidelity,
        "task_type": guess_task_type(diff.paths),
    }
    return record, None


def build_taskset(transcripts_dir: Path, *, file_history_root: Path | None = None) -> dict:
    """Every gradeable turn under `transcripts_dir`, plus rejection counts by reason."""
    earliest: dict[tuple[str, str], tuple[str, dict]] = {}
    rejected: Counter[str] = Counter()
    repo_cache: dict[str, Path | None] = {}
    gate_cache: dict[Path, bool] = {}
    for transcript in sorted(Path(transcripts_dir).rglob("*.jsonl")):
        for turn in turns(transcript):
            record, reason = evaluate_turn(
                turn,
                repo_cache=repo_cache,
                gate_cache=gate_cache,
                file_history_root=file_history_root,
            )
            if record is None:
                rejected[reason] += 1
                continue
            key = (record["repo"], record["golden_commit"])
            if key in earliest:
                rejected[SAME_GOLDEN] += 1
                if turn.timestamp >= earliest[key][0]:
                    continue
            earliest[key] = (turn.timestamp, record)
    return {"kept": [record for _, record in earliest.values()], "rejected": dict(rejected)}


def default_repos(root: Path = PRONIS_ROOT) -> list[Path]:
    """The composition root and every sidecar checked out inside it."""
    # The engine is an upstream fork: its history is mostly not this project's work.
    return [root, *(p for p in sidecars(root) if p.name != "engine")]


def build_commit_taskset(repos: list[Path], *, until: str = COMMITS_UNTIL) -> dict:
    """Every commit of `repos` up to `until` that changed a test file, as a task:
    its parent the start, its message the prompt. A commit that changed no test
    gets only the gate as grader, which its parent usually passes already, so it
    is rejected as `no_tests`. Newest first, so `max_tasks` takes recent work."""
    kept: list[tuple[str, dict]] = []
    rejected: Counter[str] = Counter()
    for repo in repos:
        repo = Path(repo).resolve()
        if denied_root(repo) is not None or not _has_gate(repo, {}):
            continue
        log = subprocess.run(
            ["git", "-C", str(repo), "log", "--no-merges", f"--until={until}", "--format=%H %ct", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout
        for line in log.splitlines():
            sha, when = line.split(" ", 1)
            try:
                task = reconstruct_commit(repo, sha)
            except subprocess.CalledProcessError:
                rejected[NO_START_COMMIT] += 1  # the root commit has no parent
                continue
            diff = _diff_stat(repo, task.start_sha, sha)
            if not diff.paths:
                rejected[EMPTY_DIFF] += 1
                continue
            if not any(is_golden_test(p) for p in diff.paths):
                rejected[NO_TESTS] += 1
                continue
            kept.append((int(when), {
                "source": "commit",
                "turn_id": sha,
                "repo": str(repo),
                "start_sha": task.start_sha,
                "golden_commit": sha,
                "prompt_length": len(task.prompt),
                "prompt_sha256": hashlib.sha256(task.prompt.encode()).hexdigest(),
                "diff_files": len(diff.paths),
                "diff_lines": diff.lines,
                "fidelity": task.fidelity,
                "task_type": guess_task_type(diff.paths),
            }))
    kept.sort(key=lambda item: (item[0], item[1]["turn_id"]), reverse=True)
    return {"kept": [record for _, record in kept], "rejected": dict(rejected), "until": until}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("transcripts_dir", type=Path, nargs="?", help="your own turns (else --from-commits)")
    ap.add_argument("--out", type=Path, help="write the JSON task set here (else stdout)")
    ap.add_argument("--file-history-root", type=Path)
    ap.add_argument(
        "--from-commits", nargs="*", type=Path, metavar="REPO",
        help="tasks from these repos' commits instead (none named: pronis and its sidecars)",
    )
    ap.add_argument("--until", default=COMMITS_UNTIL, help="--from-commits: the newest commit date taken")
    args = ap.parse_args(argv)
    if args.from_commits is not None:
        result = build_commit_taskset(args.from_commits or default_repos(), until=args.until)
    elif args.transcripts_dir is not None:
        result = build_taskset(args.transcripts_dir, file_history_root=args.file_history_root)
    else:
        ap.error("name a transcripts directory, or --from-commits")
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        args.out.write_text(text + "\n")
    else:
        print(text)
    kept, rejected = len(result["kept"]), result["rejected"]
    print(f"kept={kept} rejected={sum(rejected.values())} reasons={rejected}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
