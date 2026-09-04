"""Habit diary — Spec 5's "repeated overrides of the same kind graduate into
a principle", not built twice. `background/dream_tick.py` (BG1) already
carries `TickState.graduated_principles` and a suppression clock but nothing
that decides *when* a repeated correction earns either one; this module is
that decision, kept where the alignment drafts live since a graduation
candidate's destination is SOUL.md or USER.md, not the tick's own state.

Graduation reuses the gate BG1 already gives every other model-authored
write into instruction-grade memory (`memory/memory_policy.py`,
`MemoryPolicy`): a habit is fed through it as a `MODEL_INFERRED` write
targeting `PRINCIPLE`, exactly like BG1's reflection step feeds it a trace
failure. The gate always refuses a write with no recorded owner decision
behind it and stages a `StagedProposal` instead — so a habit can only ever
reach the owner as a staged proposal on the same 30-day clock
(`memory_policy.SUPPRESSION_DAYS`) as everything else the loop stages, never
as a silent self-edit.
"""

from __future__ import annotations

import json
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_MEMORY_DIR = str(Path(__file__).resolve().parent.parent.parent / "memory")
if _MEMORY_DIR not in sys.path:
    sys.path.append(_MEMORY_DIR)

from memory_policy import (  # noqa: E402
    InstructionGradeRefused,
    MemoryPolicy,
    MemoryWrite,
    Provenance,
    StagedProposal,
    Target,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class HabitEntry:
    """One observed correction or override, recorded as it happened — no
    cause attached, same rule as `dream_tick.Episode`."""

    pattern: str
    kind: str  # "correction" | "override"
    detail: str
    ts: datetime


class HabitDiary:
    """A small append-only log: one JSON line per entry, `record` never
    rewrites or removes a prior line."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def record(self, entry: HabitEntry) -> None:
        row = {
            "pattern": entry.pattern,
            "kind": entry.kind,
            "detail": entry.detail,
            "ts": entry.ts.isoformat(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    def entries(self) -> list[HabitEntry]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            out.append(HabitEntry(row["pattern"], row["kind"], row["detail"], datetime.fromisoformat(row["ts"])))
        return out


@dataclass(frozen=True)
class GraduationConfig:
    """"Numbers from config", per the task: never a literal buried in a
    comparison. `min_days` guards against one chatty session looking like a
    habit — the occurrences must actually be spread out."""

    min_occurrences: int
    min_days: float

    @classmethod
    def from_toml(cls, path: str | Path) -> "GraduationConfig":
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
        table = data.get("habit_diary", {})
        return cls(
            min_occurrences=table["min_occurrences"],
            min_days=table["min_days"],
        )


@dataclass(frozen=True)
class GraduationCandidate:
    pattern: str
    kind: str
    occurrences: int
    first_seen: datetime
    last_seen: datetime


def graduation_candidates(
    entries: Iterable[HabitEntry],
    config: GraduationConfig,
    now: datetime,
    *,
    suppressed_patterns: Iterable[str] = (),
) -> list[GraduationCandidate]:
    """Group by pattern; a pattern clears both the occurrence floor and the
    day span before it is a candidate, and a pattern the owner already
    declined (still inside its 30-day suppression) is dropped rather than
    re-offered — Spec 5 guard (a) applied to habits, not just topics."""
    suppressed = set(suppressed_patterns)
    by_pattern: dict[str, list[HabitEntry]] = {}
    for entry in entries:
        by_pattern.setdefault(entry.pattern, []).append(entry)
    candidates = []
    for pattern, group in by_pattern.items():
        if pattern in suppressed:
            continue
        group.sort(key=lambda e: e.ts)
        first, last = group[0].ts, group[-1].ts
        span_days = (last - first).total_seconds() / 86400
        if len(group) >= config.min_occurrences and span_days >= config.min_days:
            candidates.append(
                GraduationCandidate(pattern, group[-1].kind, len(group), first, last)
            )
    return candidates


def stage_graduation(
    candidate: GraduationCandidate, policy: MemoryPolicy, *, source: str = "habit_diary"
) -> StagedProposal:
    """Feed the candidate through the same gate BG1 uses for everything else
    it wants to promote. `MemoryPolicy.guard` always refuses a write with no
    `decision_ref` — that refusal, and the `StagedProposal` it carries, is
    the graduation: never an instruction, always a proposal the owner
    answers."""
    write = MemoryWrite(
        text=(
            f"{candidate.pattern} — {candidate.kind}, observed {candidate.occurrences}x "
            f"between {candidate.first_seen.date().isoformat()} and "
            f"{candidate.last_seen.date().isoformat()}"
        ),
        provenance=Provenance.MODEL_INFERRED,
        target=Target.PRINCIPLE,
        source=f"{source}:{candidate.pattern}",
    )
    try:
        policy.guard(write)
    except InstructionGradeRefused as refused:
        return refused.proposal
    raise AssertionError("a habit graduation with no recorded owner decision must be refused")


def habit_listing_page(
    candidates: Iterable[GraduationCandidate],
    staged: Iterable[StagedProposal],
    now: datetime,
) -> str:
    """The visible listing page Spec 5 requires, scoped to habits: what is
    approaching graduation and what is already staged, both dated, readable
    in a minute — the sibling of `dream_tick.suppression_page`."""
    lines = ["# Habit diary — candidates and staged proposals", "", "## Approaching graduation"]
    lines += [
        f"- {c.pattern} — {c.occurrences}x, {c.first_seen.date().isoformat()} to "
        f"{c.last_seen.date().isoformat()}"
        for c in candidates
    ] or ["- (none)"]
    lines += ["", "## Staged proposals"]
    staged_lines = [
        f"- {s.write.text} — staged {s.staged_at.date().isoformat()}, "
        f"expires {s.expires_at.date().isoformat()}"
        for s in staged
    ]
    lines += staged_lines or ["- (none)"]
    return "\n".join(lines) + "\n"


__all__ = [
    "GraduationCandidate",
    "GraduationConfig",
    "HabitDiary",
    "HabitEntry",
    "graduation_candidates",
    "habit_listing_page",
    "stage_graduation",
]
