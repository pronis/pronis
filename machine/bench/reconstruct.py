"""A past Claude Code turn, turned back into (start state, prompt, known-good end).

A transcript records no commit SHA, only `gitBranch` and a `timestamp`, so the
start state is derived by time: the last commit on that branch before the turn.
The prompt is the `type:"user"` record whose `message.content` is a string — a
tool result is also `type:"user"`, but carries content *blocks*, and there are an
order of magnitude more of those than real prompts.

Not in v1: the `file-history-snapshot` / `file-history-delta` records, which hold
Claude Code's own per-message file backups and would recover uncommitted working
state exactly, for turns where the time-derived SHA misses.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple


class Reconstructed(NamedTuple):
    start_sha: str
    prompt: str
    golden_commit: str | None


@dataclass(frozen=True)
class Turn:
    turn_id: str
    prompt: str
    timestamp: str
    cwd: str
    branch: str
    session_id: str


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def turns(transcript: Path) -> list[Turn]:
    """Every human prompt in the transcript, in order — tool results dropped."""
    found = []
    for line in Path(transcript).read_text().splitlines():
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
            )
        )
    return found


def reconstruct_turn(turn: Turn, repo: Path) -> Reconstructed:
    """The start SHA before `turn` and the commit the session produced after it."""
    repo = Path(repo)
    # A detached checkout records the branch as "HEAD"; git reads that the same way.
    branch = turn.branch if turn.branch != "HEAD" else "HEAD"
    start = _git(repo, "rev-list", "-1", f"--before={turn.timestamp}", branch)
    if not start:
        raise ValueError(f"no commit on {branch} before {turn.timestamp}")
    # rev-list is newest-first, so the *earliest* commit after the turn is last.
    after = _git(repo, "rev-list", f"--since={turn.timestamp}", branch).splitlines()
    golden = after[-1].strip() if after else None
    return Reconstructed(start_sha=start, prompt=turn.prompt, golden_commit=golden)


def reconstruct(transcript: Path, repo: Path, *, turn_id: str | None = None) -> Reconstructed:
    """Pick a turn (by id, else the first prompt) and reconstruct it."""
    found = turns(transcript)
    if not found:
        raise ValueError(f"{transcript} holds no string-content user turn")
    if turn_id is None:
        return reconstruct_turn(found[0], repo)
    for turn in found:
        if turn.turn_id == turn_id:
            return reconstruct_turn(turn, repo)
    raise ValueError(f"{transcript} holds no turn {turn_id}")
