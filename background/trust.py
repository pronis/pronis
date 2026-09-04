"""The trust dial: one owner-facing knob instead of four sliders (R7/R9 UX).

The field survey's R7/R9 finding was that a background operator with separate
sliders for per-tick spend, daily tokens, which approvals auto-approve, and
how many unprompted items it may surface, is a control panel — the owner has
to reason about four numbers to answer one question ("how much do I trust
this to act without me"). `Dial` is that one question; `TRUST_TABLE` is the
only place the four numbers are allowed to live. Nothing in `dream_tick.py`
computes a budget number itself — it reads `TrustBudget` for whichever dial
`TickConfig.dial` names.

`max_proactive_items` never exceeds 1 for any dial: R9's "at most one
proactive item per tick" is a hard invariant, not a per-dial choice — the
table can only ever tighten it to zero (Observer), never loosen it past one.

stdlib only (RULES.md keeps hai-os python on stdlib + openjarvis + pytest).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TypeVar

T = TypeVar("T")

#: Crossing this fraction of the daily token budget switches the tick to
#: terse mode before the hard stop — the model gets cheaper/shorter, not off.
SOFT_BUDGET_RATIO = 0.8


class Dial(Enum):
    """The one control surface. No other autonomy knob is exposed to the owner."""

    OBSERVER = "observer"
    ASSISTANT = "assistant"
    PARTNER = "partner"


class TriggerKind(Enum):
    """nanobot's split: cron always runs and always reports; heartbeat runs
    often and stays quiet unless it has something actionable to say."""

    HEARTBEAT = "heartbeat"
    CRON = "cron"


@dataclass(frozen=True)
class TrustBudget:
    """What one dial position collapses into. Read, never hand-assembled."""

    dial: Dial
    per_tick_ceiling_usd: float
    daily_tokens: int
    auto_approve_tiers: frozenset[str]
    max_proactive_items: int

    def auto_approves(self, tier: str) -> bool:
        return tier in self.auto_approve_tiers


#: R7/R9's table. Observer auto-approves nothing and never surfaces anything
#: unprompted; Assistant and Partner differ only in ceiling size and which
#: approval tiers skip the owner — both still cap proactive items at one.
TRUST_TABLE: dict[Dial, TrustBudget] = {
    Dial.OBSERVER: TrustBudget(
        dial=Dial.OBSERVER,
        per_tick_ceiling_usd=0.05,
        daily_tokens=20_000,
        auto_approve_tiers=frozenset(),
        max_proactive_items=0,
    ),
    Dial.ASSISTANT: TrustBudget(
        dial=Dial.ASSISTANT,
        per_tick_ceiling_usd=0.25,
        daily_tokens=150_000,
        auto_approve_tiers=frozenset({"info"}),
        max_proactive_items=1,
    ),
    Dial.PARTNER: TrustBudget(
        dial=Dial.PARTNER,
        per_tick_ceiling_usd=1.00,
        daily_tokens=750_000,
        auto_approve_tiers=frozenset({"info", "review"}),
        max_proactive_items=1,
    ),
}


def budget_for(dial: Dial) -> TrustBudget:
    return TRUST_TABLE[dial]


def daily_budget_mode(
    tokens_spent_today: float, budget: TrustBudget, *, soft_ratio: float = SOFT_BUDGET_RATIO
) -> str:
    """"normal" | "terse" | "blocked" — mercury-agent's soft line before the hard stop.

    The hard stop is the dial's own `daily_tokens`; the soft line is a
    fraction of it, not a fifth number the owner sets.
    """
    if tokens_spent_today >= budget.daily_tokens:
        return "blocked"
    if tokens_spent_today >= budget.daily_tokens * soft_ratio:
        return "terse"
    return "normal"


def cap_proactive_items(items: Sequence[T], budget: TrustBudget) -> tuple[list[T], int]:
    """R9: keep at most `budget.max_proactive_items`, report how many were cut.

    This trims what reaches the owner unprompted, never the audit trail —
    everything dropped here was already committed to the review directory by
    the step that produced it.
    """
    kept = list(items[: budget.max_proactive_items])
    return kept, len(items) - len(kept)


def should_report(trigger: TriggerKind, *, actionable: bool) -> bool:
    """cron always speaks; heartbeat speaks only when it has something to say."""
    return trigger is TriggerKind.CRON or actionable


__all__ = [
    "SOFT_BUDGET_RATIO",
    "TRUST_TABLE",
    "Dial",
    "TriggerKind",
    "TrustBudget",
    "budget_for",
    "cap_proactive_items",
    "daily_budget_mode",
    "should_report",
]
