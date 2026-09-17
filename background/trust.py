"""The trust dial: one owner-facing knob instead of four sliders (R7/R9 UX).

The field survey's R7/R9 finding was that a background operator with separate
sliders for spend, daily tokens, which approvals auto-approve, and
how many unprompted items it may surface, is a control panel — the owner has
to reason about four numbers to answer one question ("how much do I trust
this to act without me"). `Dial` is that one question; `TRUST_TABLE` is the
only place the four numbers are allowed to live. Nothing in `dream_tick.py`
computes a budget number itself — it reads `TrustBudget` for whichever dial
`TickConfig.dial` names.

`approval_bars` is the same one question asked of the gateway lane: the
engine's approval policy already ranks a command none < read < write <
network < destructive per execution context, so the dial names the bar
rather than adding a second escalation rule. `install` carries no field —
it asks whatever the bar says, as a code invariant upstream. `interactive`
is `write` for every dial because that context is `jarvis ask` at a TTY
with the owner present, not a gateway lane; every gateway path defaults to
autonomous.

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
    #: Above Partner, not beside it: the gateway's approval bars are unchanged
    #: (still Partner's), and the one thing this dial position adds is that
    #: `hai-surface/terminal.py` drops `--dangerously-skip-permissions` into
    #: `[terminals.claude]`'s argv — the owner's own Claude Code, on this box
    #: only. It never touches the cloud lane: `hai-context`'s `escalate()` gate
    #: (app.py) still refuses every principal but `gateway`, dial or no dial.
    EXPERIMENTAL = "experimental"


@dataclass(frozen=True)
class ApprovalBars:
    """Highest command class approved without asking, per execution context."""

    interactive: str
    autonomous: str
    headless: str


class TriggerKind(Enum):
    """nanobot's split: cron always runs and always reports; heartbeat runs
    often and stays quiet unless it has something actionable to say."""

    HEARTBEAT = "heartbeat"
    CRON = "cron"


@dataclass(frozen=True)
class TrustBudget:
    """What one dial position collapses into. Read, never hand-assembled."""

    dial: Dial
    #: The day's hard spend cap in dollars, per dial. Every position has one,
    #: Experimental included: "no daily token stop" is about how long the box
    #: may think, and this is about how much money it may spend doing it, and
    #: the owner never wanted the second one unbounded. It counts cloud
    #: spend, which is the only spend there is — local inference is free.
    #: There is no per-tick ceiling and no per-box override: one number per
    #: dial is the whole budget surface (2026-09-17, replacing
    #: `per_tick_ceiling_usd` plus `dream.toml`'s `cost_ceiling_usd`, which
    #: capped a run nobody could see the boundaries of).
    daily_usd: float
    #: The day's hard token stop, or None for no token stop at all. Only
    #: Experimental is None: it is the position the owner turns to when the
    #: box must not stop thinking on its own. `daily_usd` still applies there.
    daily_tokens: int | None
    auto_approve_tiers: frozenset[str]
    max_proactive_items: int
    approval_bars: ApprovalBars
    #: Whether `[terminals.claude]` runs with no permission gate at all. False
    #: for every dial but Experimental — this is the one field that loosens
    #: something `security_toml` does not already cover (Claude Code's own
    #: prompt, not the gateway's approval policy), so it stays a separate flag
    #: rather than a fifth approval bar.
    skip_local_permissions: bool = False

    def auto_approves(self, tier: str) -> bool:
        return tier in self.auto_approve_tiers


#: R7/R9's table. Observer auto-approves nothing and never surfaces anything
#: unprompted; Assistant and Partner differ only in ceiling size and which
#: approval tiers skip the owner — both still cap proactive items at one.
TRUST_TABLE: dict[Dial, TrustBudget] = {
    Dial.OBSERVER: TrustBudget(
        dial=Dial.OBSERVER,
        daily_usd=0.25,
        daily_tokens=20_000,
        auto_approve_tiers=frozenset(),
        max_proactive_items=0,
        approval_bars=ApprovalBars(
            interactive="write", autonomous="none", headless="none"
        ),
    ),
    Dial.ASSISTANT: TrustBudget(
        dial=Dial.ASSISTANT,
        daily_usd=2.00,
        daily_tokens=150_000,
        auto_approve_tiers=frozenset({"info"}),
        max_proactive_items=1,
        approval_bars=ApprovalBars(
            interactive="write", autonomous="read", headless="none"
        ),
    ),
    Dial.PARTNER: TrustBudget(
        dial=Dial.PARTNER,
        daily_usd=10.00,
        daily_tokens=750_000,
        auto_approve_tiers=frozenset({"info", "review"}),
        max_proactive_items=1,
        approval_bars=ApprovalBars(
            interactive="write", autonomous="write", headless="read"
        ),
    ),
    Dial.EXPERIMENTAL: TrustBudget(
        dial=Dial.EXPERIMENTAL,
        daily_usd=25.00,
        daily_tokens=None,
        auto_approve_tiers=frozenset({"info", "review"}),
        max_proactive_items=1,
        approval_bars=ApprovalBars(
            interactive="write", autonomous="write", headless="read"
        ),
        skip_local_permissions=True,
    ),
}


def budget_for(dial: Dial) -> TrustBudget:
    return TRUST_TABLE[dial]


def security_toml(dial: Dial) -> str:
    """The engine's security sections for a dial, as the installer writes them.

    One source for the installer: the dial's bars rendered as the TOML sections
    `~/.openjarvis/config.toml` needs, so the gateway classifies a call instead
    of asking for every one. ACP requests are judged in the autonomous context —
    an ACP agent is never the owner at a TTY.

    Two of these do not vary with the dial, because the dial is about how much
    autonomy the owner grants and these are about telling the owner apart from
    everyone else. Upstream defaults both to false; a HAI OS install turns them
    on, so a fresh box is safe before anyone tunes it (THREAT_MODEL T01, T11).

    `taint_tracking` stamps everything that arrives from outside the owner's
    keystrokes and makes the four sinks in `taint.EXTERNAL_SINKS` ask before
    external content drives them. `channel.identity` resolves a sender's tier
    once, on arrival. Both lists start empty on purpose: with no entry, every
    sender is `unknown`, which is the safe reading of a box whose owner has not
    yet said which addresses are his. Filling `owner` is a decision about
    identity, and `docs/identity.md` is where it is argued.

    `trust_local_mcp` is the one of the three that loosens rather than tightens,
    and it is this composition's choice rather than the engine's, which defaults
    it off. Without it every MCP result is external, so a memory recall from the
    composition's own anneal store — the only MCP server wired here, over stdio
    — widens the turn's taint set and makes the next `file_write` ask. The cost
    is that locality is decided by transport, and a transport says nothing about
    what the process does with it: the day an MCP server that fetches the web is
    added here, stdio alone will exempt it. Adding one is the moment to weigh
    this line again, not a detail of that server's own config.

    `require_auth` and `policy_decide_endpoint` are the 2026-09-11 pair, and
    they are written here rather than defaulted on in the fork because the fork
    defaults preserve upstream and these change what a bare `create_app` does.
    Without the first, an engine with no `[server.auth] api_key` attaches no
    auth middleware at all and every `/v1/*` path answers any process on the
    box — `/v1/approvals/{id}/approve` included, so the party being gated can
    answer its own gate (THREAT_MODEL, D.17). With it, a missing credential is
    a 401 instead, and the gateway unit names the per-principal token store so
    there is a credential to present. The second opens `/v1/policy/decide`,
    which is how a coding agent's pre-tool hook reaches these same bars; it is
    useless without the first, and unsafe without it.

    `policy_write_principals` names who may change what that hook is judged
    against — the bars and the remembered rules — from the cockpit's gate
    panel. Only `cockpit`: the hook's own child authenticates as `surface`,
    and a gate the gated agent can loosen with its own token is not a gate.

    `sink_policy_asks` is the other loosening, and the owner's own call
    (D.14): upstream refuses a sink-policy hit outright, and here it becomes a
    question instead. It refuses exactly as before when the answer is no, when
    there is no one to ask, or when nobody answers in time. The reason it is
    defensible here and not everywhere is that this box has an owner who is
    reachable; on a box without one the upstream refusal is the better answer,
    which is why the engine keeps it as the default and this file overrides it.
    """
    bars = budget_for(dial).approval_bars
    return (
        "[security]\n"
        "taint_tracking = true\n"
        "trust_local_mcp = true\n"
        "sink_policy_asks = true\n"
        "require_auth = true\n"
        "policy_decide_endpoint = true\n"
        'policy_write_principals = ["cockpit"]\n'
        "\n"
        "[security.approval_policy]\n"
        "enabled = true\n"
        f'interactive = "{bars.interactive}"\n'
        f'autonomous = "{bars.autonomous}"\n'
        f'headless = "{bars.headless}"\n'
        "\n"
        "[acp.permissions]\n"
        "enabled = true\n"
        'context = "autonomous"\n'
        "\n"
        "[channel.identity]\n"
        "enabled = true\n"
        "owner = []\n"
        "trusted = []\n"
    )


def daily_budget_mode(
    tokens_spent_today: float, budget: TrustBudget, *, soft_ratio: float = SOFT_BUDGET_RATIO
) -> str:
    """"normal" | "terse" | "blocked" — mercury-agent's soft line before the hard stop.

    The hard stop is the dial's own `daily_tokens`; the soft line is a
    fraction of it, not a fifth number the owner sets. A dial with no
    allowance has neither line: it is never terse and never blocked, and
    that includes the `inf` an unreadable spend answers with, because
    there is no number left for `inf` to be over.
    """
    if budget.daily_tokens is None:
        return "normal"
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
    "ApprovalBars",
    "Dial",
    "TriggerKind",
    "TrustBudget",
    "budget_for",
    "cap_proactive_items",
    "daily_budget_mode",
    "security_toml",
    "should_report",
]
