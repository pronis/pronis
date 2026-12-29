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

stdlib only (RULES.md keeps this repo's python on stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TypeVar

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from background import job_files  # noqa: E402
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402

T = TypeVar("T")

DREAM_TOML = Path(__file__).with_name("dream.toml")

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
    #: `surface/terminal.py` drops `--allow-dangerously-skip-permissions` into
    #: `[terminals.claude]`'s argv, so bypass mode can be switched on but is never
    #: where a tab starts — the owner's own Claude Code, on this box
    #: only. It never touches the cloud lane: `context`'s `escalate()` gate
    #: (app.py) still refuses every principal but `gateway`, dial or no dial.
    EXPERIMENTAL = "experimental"


@dataclass(frozen=True)
class ApprovalBars:
    """Highest command class approved without asking, per execution context."""

    interactive: str
    autonomous: str
    headless: str
    #: A call its caller has already confined (the coder lane's bwrap run, D.45),
    #: whose bar also covers `install`. The owner's rule (2026-09-27): a sandboxed
    #: run just runs, so every dial but Observer approves it outright.
    sandboxed: str = "destructive"


class TriggerKind(Enum):
    """nanobot's split: cron always runs and always reports; heartbeat runs
    often and stays quiet unless it has something actionable to say."""

    HEARTBEAT = "heartbeat"
    CRON = "cron"


@dataclass(frozen=True)
class CloudCaps:
    """The three dollar bounds a dial position sets, in the three periods money is spent in.

    The same three `context`'s ledger enforces (`Caps` in its `ledger.py`),
    named the same way on purpose: the dial is where they are decided, the
    proxy is where they are applied, and `caps.json` is how the first reaches
    the second.
    """

    per_task_usd: float
    per_day_usd: float
    per_month_usd: float

    #: The field order above, which is also the order the panel shows them in.
    FIELDS = ("per_task_usd", "per_day_usd", "per_month_usd")

    def as_dict(self) -> dict[str, float]:
        return {name: getattr(self, name) for name in CloudCaps.FIELDS}


@dataclass(frozen=True)
class TrustBudget:
    """What one dial position collapses into. Read, never hand-assembled."""

    dial: Dial
    #: What this level may spend, as the three periods money is actually
    #: bounded by — one call, a day, a month. They are hard caps on cloud
    #: spend, which is the only spend there is (local inference is free; the
    #: tokens it burns are what `daily_tokens` stops). The dial presets them
    #: per level and the owner edits them per level from the cockpit; a level
    #: he has edited is in `dream.toml`'s `[operator.budget.<dial>]`.
    #: They replaced a single per-tick ceiling on 2026-09-17: a tick is not a
    #: boundary anyone can see the edges of, and per-task/day/month is how the
    #: question is actually asked.
    caps: CloudCaps
    #: The day's hard token stop, or None for no token stop at all. Only
    #: Experimental is None: it is the position the owner turns to when the
    #: box must not stop thinking on its own. `daily_usd` still applies there.
    daily_tokens: int | None
    auto_approve_tiers: frozenset[str]
    max_proactive_items: int
    approval_bars: ApprovalBars
    #: Whether `[terminals.claude]` may be switched to run with no permission gate
    #: at all (bypass mode, offered but never where a tab starts). False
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
        caps=CloudCaps(per_task_usd=0.05, per_day_usd=0.25, per_month_usd=2.00),
        daily_tokens=20_000,
        auto_approve_tiers=frozenset(),
        max_proactive_items=0,
        approval_bars=ApprovalBars(
            interactive="write", autonomous="none", headless="none", sandboxed="none"
        ),
    ),
    Dial.ASSISTANT: TrustBudget(
        dial=Dial.ASSISTANT,
        caps=CloudCaps(per_task_usd=0.25, per_day_usd=2.00, per_month_usd=20.00),
        daily_tokens=150_000,
        auto_approve_tiers=frozenset({"info"}),
        max_proactive_items=1,
        approval_bars=ApprovalBars(
            interactive="write", autonomous="read", headless="none"
        ),
    ),
    Dial.PARTNER: TrustBudget(
        dial=Dial.PARTNER,
        caps=CloudCaps(per_task_usd=1.00, per_day_usd=10.00, per_month_usd=100.00),
        daily_tokens=750_000,
        auto_approve_tiers=frozenset({"info", "review"}),
        max_proactive_items=1,
        approval_bars=ApprovalBars(
            interactive="write", autonomous="write", headless="read"
        ),
    ),
    Dial.EXPERIMENTAL: TrustBudget(
        dial=Dial.EXPERIMENTAL,
        caps=CloudCaps(per_task_usd=2.50, per_day_usd=25.00, per_month_usd=250.00),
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


def unsafe_flag() -> Path:
    """The flag file a terminal command writes to unlock the unsafe dial.

    Off on every box until its owner runs `pronis trust unlock-unsafe` there;
    `surface/sources.py` restates this path (its venv has no pronis package).
    """
    return Path(pronis_env("PRONIS_UNSAFE_UNLOCK_FILE", str(pronis_home("config") / "unsafe-unlocked"))).expanduser()


def unsafe_unlocked() -> bool:
    return unsafe_flag().exists()


def unlock_unsafe() -> None:
    """Write the flag atomically (temp file, then rename)."""
    flag = unsafe_flag()
    flag.parent.mkdir(parents=True, exist_ok=True)
    tmp = flag.with_name(flag.name + ".tmp")
    tmp.write_text("unlocked from a terminal\n", encoding="utf-8")
    os.replace(tmp, flag)


def lock_unsafe() -> None:
    unsafe_flag().unlink(missing_ok=True)


def claude_acts_flag() -> Path:
    """The flag file that lets headless Claude Code change things (`pronis trust claude-acts`).

    Written from a terminal, like the unsafe unlock, so no page or chat can turn it on. The
    messages addon's `jarvis_live.py` restates this path (its venv has no pronis package).
    """
    return Path(pronis_env("PRONIS_CLAUDE_ACTS_FILE", str(pronis_home("config") / "claude-acts"))).expanduser()


def set_claude_acts(on: bool) -> None:
    flag = claude_acts_flag()
    if on:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text("turned on from a terminal\n", encoding="utf-8")
    else:
        flag.unlink(missing_ok=True)


def claude_acts(dream_toml: str | Path | None = None) -> bool:
    """Whether the `code` tool's `act` runner may run now: turned on here, and the dial on an
    unlocked position that skips permissions. A dial that cannot be read is no."""
    if not claude_acts_flag().exists():
        return False
    try:
        dial = Dial(load_dream(dream_toml or DREAM_TOML)["operator"]["gates"]["dial"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return budget_for(effective_dial(dial)).skip_local_permissions


def effective_dial(dial: Dial) -> Dial:
    """`dial`, except that Experimental without the unlock flag is Partner."""
    if dial is Dial.EXPERIMENTAL and not unsafe_unlocked():
        return Dial.PARTNER
    return dial


#: The owner's own caps, per dial, in `dream.toml`: `[operator.budget.<dial>]`
#: with any of `CloudCaps.FIELDS`. The table above is what a box starts on;
#: this section is what he sets from the cockpit, and a level he has not
#: touched is simply absent from it.
CAPS_SECTION = ("operator", "budget")
#: A fat-finger guard, not a spending policy — it is his box. A month's cap is
#: the largest of the three and four figures is a decimal point in the wrong
#: place on a box that spends while he is asleep.
MAX_CAP_USD = 1_000.0


def valid_cap(value: object) -> float:
    """One cap rounded to cents, or `ValueError` if it is not a usable one.

    NaN and inf fail the range comparison too, which is why the bound is
    written as a range rather than as two separate checks.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"a cap must be a number, got {value!r}")
    value = float(value)
    if not 0 < value <= MAX_CAP_USD:
        raise ValueError(f"a cap must be over 0 and at most {MAX_CAP_USD}")
    return round(value, 2)


class JobManifestError(Exception):
    """`jobs.toml` named something `runner.py` does not know how to run."""


def load_overlaid(path: str | Path, base: dict | None = None, local_path: Path | None = None) -> dict:
    """`X.toml` with the owner's `X.local.toml` merged over it: `local_path`, or the one beside it.

    `base` stands in for the parsed tracked file when something (the addons' jobs)
    has already been merged into it.

    The overlay wins key by key. The tracked file's OSError / TOMLDecodeError
    propagate; an absent overlay is the normal state of a box nobody has turned
    a knob on. `surface`'s `dreamfile.py` is the same merge, restated
    because its venv does not carry this package.
    """
    tracked = Path(path).expanduser()
    base = tomllib.loads(tracked.read_text(encoding="utf-8")) if base is None else base
    try:
        local = tomllib.loads(
            (local_path or tracked.with_name(tracked.stem + ".local.toml")).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return base
    return _merge(base, local)


def load_dream(path: str | Path) -> dict:
    """`dream.toml` with the owner's `dream.local.toml` merged over it (D.59).

    The tracked file ships the gates, the agent prompt and the dial a fresh box
    starts on; the overlay is gitignored, carried between the owner's boxes by
    Syncthing, and holds what he set from the cockpit (the dial, his caps, the
    dream knobs).
    """
    return load_overlaid(path)


def load_jobs_table(path: str | Path) -> dict:
    """Effective owner of each job, shared by the runner, failure notices and snapshot."""
    from background import observe_timer

    jobs = configured_jobs_table(path)
    if "observe" in jobs:
        jobs["observe"] = observe_timer.effective(jobs["observe"])
    return jobs


def configured_jobs_table(path: str | Path) -> dict:
    """`[jobs]` of `jobs.toml` with this machine's `jobs.local.toml` merged over it (D.95).

    The overlay holds the cockpit panel's edits (enabled, gates, cadence, order,
    model) and stays on its own machine. A job only the overlay names is kept
    when it carries what it runs (`command`, `prompt` or `timer`: a job added on
    this box); one left over after the tracked manifest dropped it is ignored,
    since it would have no repo or entrypoint to run. Between the two sit the
    enabled addons' jobs files: an addon job whose id is already taken is an error
    unless that addon declares an override for it (then it replaces the other job).
    """
    tracked = tomllib.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    tracked["jobs"] = known = _with_addon_jobs(tracked.get("jobs") or {})
    merged = load_overlaid(path, tracked, job_files.settings(Path(path).expanduser())).get("jobs") or {}
    return {job_id: spec for job_id, spec in merged.items()
            if job_id in known or (isinstance(spec, dict) and set(spec) & OWN_JOB_KEYS)}


def _with_addon_jobs(jobs: dict) -> dict:
    """`jobs` plus each enabled addon's jobs file, read through addons.py's one `current()`."""
    spec = importlib.util.spec_from_file_location(
        "pronis_addons", Path(__file__).resolve().parents[1] / "machine/addons/addons.py")
    addons = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(addons)
    found = addons.current()
    out = dict(jobs)
    for file in found["jobs_files"]:
        owner = found["jobs_owner"][file]
        for job_id, entry in (tomllib.loads(Path(file).read_text(encoding="utf-8")).get("jobs") or {}).items():
            if job_id in out and {"kind": "job", "id": job_id, "addon": owner} not in found["overrides"]:
                raise JobManifestError(f"{file}: job '{job_id}' is already defined; addon '{owner}' "
                                       f"must declare an override to replace it")
            out[job_id] = entry
    return out


#: What a job added on one box (`jobs.local.toml` only) runs: a shell command, a
#: prompt for a model, or a systemd timer the panel shows but systemd drives.
OWN_JOB_KEYS = frozenset({"command", "prompt", "timer"})


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def read_overrides(path: str | Path) -> dict[str, dict[str, float]]:
    """`[operator.budget]` from `dream.toml` and its overlay, as {dial name: {field: cap}}.

    Absent file, absent section, an unknown field and an entry that is not a
    usable cap all read the same way — nothing for that field, so `caps_for`
    falls back to the table; a file that cannot be read at all is the exception
    and gives every level the lowest preset's caps. A bad line must never take the readable ones down
    with it: this is read on every tick and every budget poll, and an
    unreadable cap is a level running on its preset, not a tick that cannot
    start.
    """
    try:
        document = load_dream(path)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as err:
        # Unreadable is not absent: reading it as {} would run every level on its
        # preset, which can sit above caps the owner lowered in the file that broke.
        print(f"trust: {path} unreadable ({err}); every level runs on the lowest caps", file=sys.stderr)
        return {dial.value: TRUST_TABLE[Dial.OBSERVER].caps.as_dict() for dial in Dial}
    node: object = document
    for key in CAPS_SECTION:
        node = node.get(key) if isinstance(node, dict) else None
    if not isinstance(node, dict):
        return {}
    found: dict[str, dict[str, float]] = {}
    for name, entry in node.items():
        if not isinstance(entry, dict):
            continue
        for field_name, value in entry.items():
            if field_name not in CloudCaps.FIELDS:
                continue
            try:
                found.setdefault(name, {})[field_name] = valid_cap(value)
            except ValueError:
                continue
    return found


def caps_for(
    dial: Dial, overrides: Mapping[str, Mapping[str, float]] | None = None
) -> CloudCaps:
    """This level's three caps: the owner's numbers where he set them, the preset elsewhere.

    Per field, not per level: editing one number must not silently pin the
    other two to whatever the preset said on the day it was edited.
    """
    preset = TRUST_TABLE[dial].caps
    own = (overrides or {}).get(dial.value) or {}
    if not own:
        return preset
    return CloudCaps(**{name: own.get(name, getattr(preset, name)) for name in CloudCaps.FIELDS})


def security_toml(dial: Dial) -> str:
    """The engine's security sections for a dial, as the installer writes them.

    One source for the installer: the dial's bars rendered as the TOML sections
    `~/.openjarvis/config.toml` needs, so the gateway classifies a call instead
    of asking for every one. ACP requests are judged in the autonomous context —
    an ACP agent is never the owner at a TTY.

    Two of these do not vary with the dial, because the dial is about how much
    autonomy the owner grants and these are about telling the owner apart from
    everyone else. Upstream defaults both to false; a pronis install turns them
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
    `memory_wrap_principals` is its sibling for the anneal wrap: only the dream
    tick (`scheduler`) may land one through the engine (D.10).
    `memory_write_principals` names whose chats may write long-term facts:
    the cockpit's (`surface`) and the owner's OpenJarvis page (`cockpit`), so a
    smoke test or an eval run under its own token never becomes a standing
    prompt line (D.72, D.124).
    `mail_read_principals` names who may read the mail accounts connected to
    the engine (`/v1/mail/recent`): only the cockpit, for the Morning page (D.77).
    `connectors_write_principals` names who may connect, disconnect or sync an
    account: only the cockpit, so an agent cannot add or drop the owner's (D.77).
    `always_ask_approvers` names who may approve an always-ask tool (a search of
    the owner's private notes): only the cockpit, since `surface` is also held by
    the metered terminal's child; with no entry, nobody can, and anyone may deny.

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
        'memory_wrap_principals = ["scheduler"]\n'
        'memory_write_principals = ["surface", "cockpit"]\n'
        'mail_read_principals = ["cockpit"]\n'
        'connectors_write_principals = ["cockpit"]\n'
        'always_ask_approvers = ["cockpit"]\n'
        "\n"
        "[security.approval_policy]\n"
        "enabled = true\n"
        f'interactive = "{bars.interactive}"\n'
        f'autonomous = "{bars.autonomous}"\n'
        f'headless = "{bars.headless}"\n'
        f'sandboxed = "{bars.sandboxed}"\n'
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
    "CAPS_SECTION",
    "MAX_CAP_USD",
    "SOFT_BUDGET_RATIO",
    "TRUST_TABLE",
    "ApprovalBars",
    "CloudCaps",
    "Dial",
    "TriggerKind",
    "TrustBudget",
    "budget_for",
    "cap_proactive_items",
    "caps_for",
    "claude_acts",
    "claude_acts_flag",
    "daily_budget_mode",
    "effective_dial",
    "lock_unsafe",
    "read_overrides",
    "security_toml",
    "set_claude_acts",
    "should_report",
    "unlock_unsafe",
    "unsafe_flag",
    "unsafe_unlocked",
    "valid_cap",
]
