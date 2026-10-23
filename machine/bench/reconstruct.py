"""A past Claude Code turn, turned back into (start state, prompt, known-good end).

A transcript records no commit SHA, only `gitBranch` and a `timestamp`, so the
start state is derived by time: the last commit on that branch before the turn.
The prompt is the `type:"user"` record whose `message.content` is a string — a
tool result is also `type:"user"`, but carries content *blocks*, and there are an
order of magnitude more of those than real prompts.

On top of the time-derived SHA, `file-history-delta` records recover the
uncommitted working state exactly: each one points at a per-message backup
Claude Code kept under `~/.claude/file-history/<session-id>/<backupFileName>`,
where `<session-id>` is the transcript's own filename stem. Collecting every
delta before a turn's timestamp gives an overlay of `trackingPath -> content`
to lay onto the time-derived start SHA. Backups are garbage-collected, so the
overlay is not always complete — `fidelity` on `Reconstructed` says whether it
was: `exact` (every tracked path resolved), `partial` (some backups gone), or
`sha-only` (the transcript carried no file-history records at all).
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

FILE_HISTORY_ROOT = Path.home() / ".claude" / "file-history"


class Reconstructed(NamedTuple):
    start_sha: str
    prompt: str
    golden_commit: str | None
    overlay: dict[str, bytes]
    fidelity: str  # "exact" | "partial" | "sha-only"


@dataclass(frozen=True)
class Turn:
    turn_id: str
    prompt: str
    timestamp: str
    cwd: str
    branch: str
    session_id: str
    transcript: Path


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def turns(transcript: Path) -> list[Turn]:
    """Every human prompt in the transcript, in order — tool results dropped."""
    transcript = Path(transcript)
    found = []
    for line in transcript.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("type") != "user":
            continue
        content = (record.get("message") or {}).get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        found.append(
            Turn(
                turn_id=record.get("uuid", ""),
                prompt=content,
                timestamp=record.get("timestamp", ""),
                cwd=record.get("cwd", ""),
                branch=record.get("gitBranch") or "HEAD",
                session_id=record.get("sessionId", ""),
                transcript=transcript,
            )
        )
    return found


def _file_history_records(transcript: Path) -> list[dict]:
    """Every `file-history-snapshot` / `file-history-delta` record, in file order."""
    found = []
    for line in Path(transcript).read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("type") in ("file-history-snapshot", "file-history-delta"):
            found.append(record)
    return found


def safe_tracking_path(base: Path, tracking_path: str) -> Path:
    """`tracking_path` resolved under `base`, refusing anything that would escape it."""
    base = Path(base).resolve()
    if Path(tracking_path).is_absolute():
        raise ValueError(f"tracking path is absolute: {tracking_path}")
    resolved = (base / tracking_path).resolve()
    if resolved != base and base not in resolved.parents:
        raise ValueError(f"tracking path escapes the repo copy: {tracking_path}")
    return resolved


def collect_overlay(
    turn: Turn, *, file_history_root: Path | None = None, since: str | None = None
) -> tuple[dict[str, bytes], str]:
    """`trackingPath -> content` for every backup made before `turn`, plus fidelity.

    A backup older than `since` (the start commit's time) is skipped: it is the file
    before an edit that commit already holds, and laying it on would revert it.

    Backups are read from the UNSANDBOXED caller's `~/.claude/file-history` (or
    `file_history_root` in tests) — never mounted into any sandbox built later.
    """
    root = Path(file_history_root) if file_history_root is not None else FILE_HISTORY_ROOT
    records = _file_history_records(turn.transcript)
    if not records:
        return {}, "sha-only"
    session_dir = root / turn.session_id
    latest: dict[str, dict] = {}
    for record in records:
        if record.get("type") != "file-history-delta":
            continue
        when = record.get("timestamp")
        if not when or _instant(when) >= _instant(turn.timestamp) or (since and _instant(when) < _instant(since)):
            continue
        tracking_path = record.get("trackingPath")
        if tracking_path:
            latest[tracking_path] = record  # later records in file order win
    overlay: dict[str, bytes] = {}
    missing = False
    for tracking_path, record in latest.items():
        backup_name = (record.get("backup") or {}).get("backupFileName")
        backup_path = session_dir / backup_name if backup_name else None
        if not backup_path or not backup_path.is_file():
            missing = True
            continue
        overlay[tracking_path] = backup_path.read_bytes()
    return overlay, ("partial" if missing else "exact")


def reconstruct_turn(
    turn: Turn, repo: Path, *, file_history_root: Path | None = None
) -> Reconstructed:
    """The start SHA before `turn`, the commit the session produced after it, and
    an overlay of any uncommitted working state `turn`'s own file-history recovers."""
    repo = Path(repo)
    # A detached checkout records the branch as "HEAD"; git reads that the same way.
    branch = turn.branch if turn.branch != "HEAD" else "HEAD"
    start = _git(repo, "rev-list", "-1", f"--before={turn.timestamp}", branch)
    if not start:
        raise ValueError(f"no commit on {branch} before {turn.timestamp}")
    # rev-list is newest-first, so the *earliest* commit after the turn is last.
    after = _git(repo, "rev-list", f"--since={turn.timestamp}", branch).splitlines()
    golden = after[-1].strip() if after else None
    since = _git(repo, "show", "-s", "--format=%cI", start)
    overlay, fidelity = collect_overlay(turn, file_history_root=file_history_root, since=since)
    return Reconstructed(
        start_sha=start, prompt=turn.prompt, golden_commit=golden,
        overlay=_under_repo(overlay, _launch_cwd(turn.transcript) or turn.cwd, repo), fidelity=fidelity,
    )


def _instant(stamp: str) -> datetime:
    """Transcripts write `…Z`, git writes `…+02:00`: compared as strings they disagree."""
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _launch_cwd(transcript: Path) -> str:
    """The cwd the session started in: the first record carrying one."""
    with Path(transcript).open() as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and record.get("cwd"):
                return record["cwd"]
    return ""


def _under_repo(overlay: dict[str, bytes], cwd: str, repo: Path) -> dict[str, bytes]:
    """A tracking path is relative to the session's launch cwd, not the turn's, and can
    sit above `repo` (a hai-os session that later cds into a sidecar): keep the files
    inside `repo`, keyed relative to it."""
    if not cwd:
        return overlay
    root = Path(repo).resolve()
    kept: dict[str, bytes] = {}
    for tracking_path, content in overlay.items():
        try:
            kept[str((Path(cwd) / tracking_path).resolve().relative_to(root))] = content
        except ValueError:
            continue
    return kept


def is_golden_test(path: str) -> bool:
    """A file the fail-to-pass grade checks out of the golden commit and runs: one
    pytest collects by default. A `selftest.py` is a script pytest never collects,
    so naming it would leave the grade nothing to run, and that fails."""
    name = Path(path).name
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def commit_prompt(message: str) -> str:
    """The task a commit message states: its subject and its first paragraph.

    Later paragraphs here record how the change was made (`Rejected:`, `Verified:`,
    trailers), which would hand a candidate the solution. The first paragraph can
    still name the fix, so a commit task reads easier than the request behind it."""
    paragraphs = [p.strip() for p in message.strip().split("\n\n") if p.strip()]
    kept = paragraphs[:1]
    if len(paragraphs) > 1 and not re.match(r"[\w-]+( [\w-]+)?:", paragraphs[1]):
        kept.append(paragraphs[1])
    return "\n\n".join(kept)


def reconstruct_commit(repo: Path, commit: str) -> Reconstructed:
    """A commit as a task: its parent is the start, the commit the golden patch, and
    its message the prompt. Every clone of the repo rebuilds the same task."""
    start = _git(Path(repo), "rev-parse", f"{commit}^")
    message = _git(Path(repo), "show", "-s", "--format=%B", commit)
    return Reconstructed(
        start_sha=start, prompt=commit_prompt(message), golden_commit=commit, overlay={}, fidelity="exact"
    )


def reconstruct_task(
    transcript: Path | None, repo: Path, *, turn_id: str | None = None, file_history_root: Path | None = None
) -> Reconstructed:
    """A task-set record's task: a past turn of `transcript`, or with no transcript,
    the commit `turn_id` names."""
    if transcript is None:
        if not turn_id:
            raise ValueError("a commit task needs its commit as turn_id")
        return reconstruct_commit(repo, turn_id)
    return reconstruct(transcript, repo, turn_id=turn_id, file_history_root=file_history_root)


def reconstruct(
    transcript: Path, repo: Path, *, turn_id: str | None = None, file_history_root: Path | None = None
) -> Reconstructed:
    """Pick a turn (by id, else the first prompt) and reconstruct it."""
    found = turns(transcript)
    if not found:
        raise ValueError(f"{transcript} holds no string-content user turn")
    if turn_id is None:
        return reconstruct_turn(found[0], repo, file_history_root=file_history_root)
    for turn in found:
        if turn.turn_id == turn_id:
            return reconstruct_turn(turn, repo, file_history_root=file_history_root)
    raise ValueError(f"{transcript} holds no turn {turn_id}")
