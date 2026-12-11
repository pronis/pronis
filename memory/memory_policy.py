"""One gate between a memory write and instruction-grade memory.

Eigent's memory-provenance policy (PRD field survey, P0), which is R3's taint
rule carried into memory: every write declares where it came from —
`owner_decision`, `external_untrusted`, `tool_observed`, `model_inferred` — and
only `owner_decision`, with a recorded decision behind it, may land as
instruction-grade memory: a preference, a constraint, or a principle in
SOUL/USER. Anything else aimed at those three is refused and staged as a
proposal for the owner, per Spec 5's loop guards; it never becomes an
instruction by itself.

Callers: context's MemoryRegistry backend (Memory W1/W3) on the write path,
and the dream operator (Background BG1) on everything its reflection pass wants
to promote. Both call `MemoryPolicy.guard()` before the store write, and both
pass their own `stage` sink — BG1's is the review directory (KN2's git-backed
one), so a staged proposal is a commit the owner can read and revert.

stdlib only: this module is copied against by repos with different dependency
sets (RULES.md keeps this repo's python on stdlib + openjarvis + pytest), and it must
stay importable in all of them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum

# Spec 5 guard (a): nothing staged ratchets forever. A proposal the owner never
# answers expires on the same clock as a suppression, so a queue built from his
# worst hours decays instead of hardening.
SUPPRESSION_DAYS = 30


class Provenance(str, Enum):
    """Where a memory write came from. Declared by the writer, never inferred."""

    OWNER_DECISION = "owner_decision"
    EXTERNAL_UNTRUSTED = "external_untrusted"
    TOOL_OBSERVED = "tool_observed"
    MODEL_INFERRED = "model_inferred"


class Target(str, Enum):
    """What a write is trying to become."""

    PREFERENCE = "preference"
    CONSTRAINT = "constraint"
    PRINCIPLE = "principle"
    EPISODE = "episode"
    PAGE = "page"


#: The three that enter a system prompt as an instruction (SOUL/USER).
INSTRUCTION_GRADE = frozenset({Target.PREFERENCE, Target.CONSTRAINT, Target.PRINCIPLE})


@dataclass(frozen=True)
class MemoryWrite:
    """A pending write, with the provenance and the target it claims."""

    text: str
    provenance: Provenance
    target: Target
    #: Identifier of the owner's recorded decision (an approval id, a commit, a
    #: conductor line). Instruction-grade memory requires one: "the owner said
    #: so" is not a provenance label a model may award itself.
    decision_ref: str = ""
    #: Spec 5 guard (b): the artefacts loaded when this write was produced —
    #: named so the owner can say which one caused it. The policy never guesses
    #: a cause, which is why no field here holds one.
    loaded_artefacts: tuple[str, ...] = ()
    source: str = ""


@dataclass(frozen=True)
class StagedProposal:
    """A refused write, parked for the owner. Never an instruction, never auto-approved."""

    write: MemoryWrite
    reason: str
    staged_at: datetime
    expires_at: datetime

    @property
    def loaded_artefacts(self) -> tuple[str, ...]:
        return self.write.loaded_artefacts

    def active(self, now: datetime) -> bool:
        return now < self.expires_at


class InstructionGradeRefused(Exception):
    """Raised by `guard()` after the write has been staged instead."""

    def __init__(self, proposal: StagedProposal) -> None:
        super().__init__(proposal.reason)
        self.proposal = proposal


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class MemoryPolicy:
    """The gate. `guard()` returns for a write that may proceed, raises for one that may not."""

    #: Where refused writes go. Called before the raise, so a caller that only
    #: catches the exception still leaves the proposal somewhere the owner sees.
    stage: Callable[[StagedProposal], None] | None = None
    now: Callable[[], datetime] = _utcnow
    #: Every proposal this policy made, in order — the fallback sink, and what
    #: tests and an approval-rate metric read.
    staged: list[StagedProposal] = field(default_factory=list)

    def refusal_reason(self, write: MemoryWrite) -> str | None:
        """Why this write may not land as written, or None if it may."""
        if write.target not in INSTRUCTION_GRADE:
            return None
        if write.provenance is not Provenance.OWNER_DECISION:
            return (
                f"{write.provenance.value} memory may not become instruction-grade "
                f"({write.target.value}) — staged for the owner instead"
            )
        if not write.decision_ref:
            return (
                f"instruction-grade memory ({write.target.value}) needs a recorded "
                "owner decision — set decision_ref"
            )
        return None

    def allows(self, write: MemoryWrite) -> bool:
        return self.refusal_reason(write) is None

    def guard(self, write: MemoryWrite) -> None:
        """Stage and raise when the write is forbidden; return silently when it is not."""
        reason = self.refusal_reason(write)
        if reason is None:
            return
        raise InstructionGradeRefused(self.stage_proposal(write, reason))

    def stage_proposal(self, write: MemoryWrite, reason: str) -> StagedProposal:
        staged_at = self.now()
        proposal = StagedProposal(
            write=write,
            reason=reason,
            staged_at=staged_at,
            expires_at=staged_at + timedelta(days=SUPPRESSION_DAYS),
        )
        self.staged.append(proposal)
        if self.stage is not None:
            self.stage(proposal)
        return proposal


__all__ = [
    "INSTRUCTION_GRADE",
    "SUPPRESSION_DAYS",
    "InstructionGradeRefused",
    "MemoryPolicy",
    "MemoryWrite",
    "Provenance",
    "StagedProposal",
    "Target",
]
