"""The label x target matrix: which memory writes may become an instruction.

The forbidden cells are the point — each one must both raise and leave a
proposal behind, because a caller that swallows the exception must still not be
able to make an instruction disappear quietly.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from memory_policy import (
    INSTRUCTION_GRADE,
    SUPPRESSION_DAYS,
    InstructionGradeRefused,
    MemoryPolicy,
    MemoryWrite,
    Provenance,
    StagedProposal,
    Target,
)

_NOT_OWNER = tuple(p for p in Provenance if p is not Provenance.OWNER_DECISION)


def _write(provenance: Provenance, target: Target, **kw: object) -> MemoryWrite:
    return MemoryWrite(
        text="reply in short sentences",
        provenance=provenance,
        target=target,
        loaded_artefacts=("SOUL.md", "skill:hai-research"),
        **kw,  # type: ignore[arg-type]
    )


@pytest.fixture
def policy() -> MemoryPolicy:
    sink: list[StagedProposal] = []
    p = MemoryPolicy(stage=sink.append, now=lambda: datetime(2026, 9, 4, 12, tzinfo=UTC))
    p.sink = sink  # type: ignore[attr-defined]  # what a real caller (BG1's review dir) receives
    return p


@pytest.mark.parametrize("provenance", list(Provenance))
@pytest.mark.parametrize("target", list(Target))
def test_every_cell(policy: MemoryPolicy, provenance: Provenance, target: Target) -> None:
    """Each label x each target: the forbidden cells raise and stage, the rest pass."""
    write = _write(provenance, target, decision_ref="approval:81")
    forbidden = target in INSTRUCTION_GRADE and provenance is not Provenance.OWNER_DECISION

    if not forbidden:
        assert policy.allows(write)
        assert policy.guard(write) is None
        assert policy.staged == []
        return

    assert not policy.allows(write)
    with pytest.raises(InstructionGradeRefused) as excinfo:
        policy.guard(write)
    proposal = excinfo.value.proposal
    assert proposal.write is write
    assert provenance.value in proposal.reason
    assert target.value in proposal.reason
    assert policy.staged == [proposal]
    assert policy.sink == [proposal]  # type: ignore[attr-defined]


@pytest.mark.parametrize("target", sorted(INSTRUCTION_GRADE, key=lambda t: t.value))
def test_owner_decision_needs_a_recorded_decision(policy: MemoryPolicy, target: Target) -> None:
    """`owner_decision` is a claim about the owner; without a decision_ref it is unrecorded."""
    with pytest.raises(InstructionGradeRefused) as excinfo:
        policy.guard(_write(Provenance.OWNER_DECISION, target))
    assert "decision_ref" in excinfo.value.proposal.reason
    assert len(policy.staged) == 1


def test_staged_proposal_expires_and_names_what_was_loaded(policy: MemoryPolicy) -> None:
    """Spec 5 guards: the queue decays (a), and the proposal asks rather than blames (b)."""
    with pytest.raises(InstructionGradeRefused):
        policy.guard(_write(Provenance.MODEL_INFERRED, Target.PRINCIPLE))
    proposal = policy.staged[0]
    assert proposal.expires_at - proposal.staged_at == timedelta(days=SUPPRESSION_DAYS)
    assert proposal.loaded_artefacts == ("SOUL.md", "skill:hai-research")
    assert not hasattr(proposal, "cause")
    assert proposal.active(proposal.staged_at) is True
    assert proposal.active(proposal.expires_at) is False
    assert proposal.active(proposal.expires_at - timedelta(seconds=1)) is True
    assert proposal.active(proposal.expires_at + timedelta(days=1)) is False


def test_staging_survives_a_caller_that_swallows_the_refusal(policy: MemoryPolicy) -> None:
    write = _write(Provenance.EXTERNAL_UNTRUSTED, Target.CONSTRAINT)
    try:
        policy.guard(write)
    except InstructionGradeRefused:
        pass
    assert [p.write for p in policy.sink] == [write]  # type: ignore[attr-defined]


def test_a_policy_with_no_sink_still_keeps_the_proposal() -> None:
    policy = MemoryPolicy()
    with pytest.raises(InstructionGradeRefused):
        policy.guard(_write(Provenance.TOOL_OBSERVED, Target.PREFERENCE))
    assert len(policy.staged) == 1


def test_episodes_and_pages_are_never_instruction_grade() -> None:
    """The free targets stay free: taint gates instructions, it does not gate remembering."""
    assert INSTRUCTION_GRADE == {Target.PREFERENCE, Target.CONSTRAINT, Target.PRINCIPLE}
    policy = MemoryPolicy()
    for provenance in _NOT_OWNER:
        for target in (Target.EPISODE, Target.PAGE):
            assert policy.guard(_write(provenance, target)) is None
    assert policy.staged == []
