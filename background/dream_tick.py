"""One dream tick: the glue steps around `dream.toml`, with every gate in front.

Blueprint slot 13's default is deliberately not a new component — OpenJarvis's
`TaskScheduler` drives an operator, anneal wraps, conductor does the repo work.
What the slot has no home for is the ordering and the refusals: which gate runs
before which, what happens when the wrap times out half-open, and what a
reflection pass is allowed to conclude about itself. That is this module.

Everything the tick touches is a port passed in — the AFK gate, the vault
note writer, the TraceStore, SpecSearchLoop, the
ApprovalStore, the review directory. The tick owns no I/O of its own except the
conductor file and git, so the tests drive a real tick against fakes.

Spec 5's four loop guards are enforced here rather than described:
(a) every suppression and every staged proposal expires, and one page lists them
    with dates;
(b) a proposal names the artefacts that were loaded and asks — it never carries
    a cause, because attribution over its own generation is introspection;
(c) approval-rate is tracked and alarms when it climbs, because a loop approved
    almost always has learned to write approvable proposals;
(d) the review pass is a different model or the mechanical checklist — a
    same-family model grading itself is not a review, so `ReviewPass` has no
    branch that lets it happen.

stdlib only (RULES.md keeps this repo's python on stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import fcntl
import json
import math
import os
from openjarvis.core.pronis import env as pronis_env
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# Memory W2 lives one directory over and is stdlib-only for exactly this reason:
# the reflection pass must not be able to promote its own finding into an
# instruction. Import it by path so the module works from a bare checkout as
# well as under the repo-wide pytest run.
_MEMORY_DIR = str(Path(__file__).resolve().parent.parent / "memory")
if _MEMORY_DIR not in sys.path:
    sys.path.append(_MEMORY_DIR)

# P1's policy seam, imported by path for the same reason: the tick may not take
# an action the trust dial nods through without asking hooks_policy first.
_POLICY_DIR = str(Path(__file__).resolve().parent.parent / "machine" / "policy")
if _POLICY_DIR not in sys.path:
    sys.path.append(_POLICY_DIR)
_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.append(_ROOT)

from hooks_policy import Action as PolicyAction  # noqa: E402

from machine import box_paths, notify  # noqa: E402
from hooks_policy import Decision, LayerPaths, Verdict, evaluate  # noqa: E402
from memory_policy import (  # noqa: E402
    SUPPRESSION_DAYS,
    InstructionGradeRefused,
    MemoryPolicy,
    MemoryWrite,
    Provenance,
    StagedProposal,
    Target,
)
from trust import (  # noqa: E402
    SOFT_BUDGET_RATIO,
    Dial,
    TriggerKind,
    budget_for,
    cap_proactive_items,
    caps_for,
    daily_budget_mode,
    effective_dial,
    load_dream,
    read_overrides,
    should_report,
)

#: Spec 5 guard (c). A loop the owner approves this often is writing approvable
#: proposals, not correct ones — the number is a smoke alarm, not a target.
APPROVAL_RATE_ALARM = 0.95
APPROVAL_RATE_MIN_SAMPLES = 10

#: The hook event the tick evaluates before acting on the dial's own say-so.
#: P1's `evaluate()` matches a hook's `matcher` against `payload["command"]`,
#: so the action's permission key goes there — a layer file can then scope a
#: rule to `spec_search:*` the way a Cursor layer scopes one to a shell command.
AUTO_APPROVE_EVENT = "beforeAutoApprovedAction"

#: Spec 5 / R10: a generated artefact that will re-enter a context window
#: carries a budget. Words, not tokens — the checklist must stay mechanical.
DEFAULT_ARTEFACT_WORD_BUDGET = 800


def _utcnow() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Config and state
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TickConfig:
    """Everything the tick reads from `dream.toml` plus the paths it writes to."""

    conductor_path: Path
    review_dir: Path
    #: The day's dollar cap this tick is held to. None means "no number was
    #: passed", which resolves to this dial's preset; the CLI passes the
    #: owner's own number for the level when `dream.toml` names one. A plain
    #: float default could not tell those two apart.
    daily_usd: float | None = None
    afk_minutes: float = 10.0
    spec_search_every_k: int = 6
    wrap_timeout_s: float = 120.0
    briefing_note: str = "Briefings/dream-briefing.md"
    #: How many finished coding sessions one tick reads for page candidates.
    harvest_max_sessions: int = 3
    artefact_word_budget: int = DEFAULT_ARTEFACT_WORD_BUDGET
    approval_rate_alarm: float = APPROVAL_RATE_ALARM
    approval_rate_min_samples: int = APPROVAL_RATE_MIN_SAMPLES
    #: R7/R9's single owner-facing knob. Every number this tick obeys — the
    #: daily dollar cap, the daily token stop, the approval tiers, the
    #: proactive-item cap — belongs to this dial. The owner sets the dollar
    #: one per dial from the cockpit; the rest come from `TRUST_TABLE`.
    dial: Dial = Dial.ASSISTANT
    daily_token_soft_ratio: float = SOFT_BUDGET_RATIO

    def __post_init__(self) -> None:
        if self.daily_usd is None:
            object.__setattr__(self, "daily_usd", budget_for(self.dial).caps.per_day_usd)

    @classmethod
    def from_dial(cls, dial: Dial, *, conductor_path: Path, review_dir: Path, **overrides: Any) -> "TickConfig":
        """The one config path R7/R9 asks for: set the dial, get every ceiling."""
        return cls(conductor_path=conductor_path, review_dir=review_dir, dial=dial, **overrides)


@dataclass
class Suppression:
    """A topic the owner declined. Decays on its own — Spec 5 guard (a)."""

    topic: str
    suppressed_at: datetime
    expires_at: datetime

    def active(self, now: datetime) -> bool:
        return now < self.expires_at


@dataclass
class TickState:
    """What carries across ticks. Serialised beside the review directory."""

    tick_index: int = 0
    last_tick_at: datetime | None = None
    suppressions: list[Suppression] = field(default_factory=list)
    #: Spec 5 guard (a)'s other half: refused writes staged for the owner,
    #: kept across ticks the same append-only way suppressions are, so a
    #: proposal from three ticks ago still expires on its own clock.
    staged_proposals: list[StagedProposal] = field(default_factory=list)
    graduated_principles: list[tuple[str, datetime]] = field(default_factory=list)
    approvals_seen: int = 0
    approvals_approved: int = 0
    #: The last-written time of the newest session harvest has read, so a
    #: session is read once and a backlog drains across ticks.
    harvested_through: float | None = None
    #: How many characters of each session's conversation harvest has read, so
    #: a session resumed after it was read is read from there on.
    # shortcut: never pruned (one short entry per session); prune by file age if it grows past use.
    harvested_chars: dict[str, int] = field(default_factory=dict)

    @property
    def approval_rate(self) -> float | None:
        if self.approvals_seen == 0:
            return None
        return self.approvals_approved / self.approvals_seen

    def record_decisions(self, decisions: Iterable[bool]) -> None:
        for approved in decisions:
            self.approvals_seen += 1
            self.approvals_approved += int(approved)

    def suppress(self, topic: str, now: datetime, days: int = SUPPRESSION_DAYS) -> Suppression:
        entry = Suppression(topic, now, now + timedelta(days=days))
        self.suppressions.append(entry)
        return entry

    def active_suppressions(self, now: datetime) -> list[Suppression]:
        return [s for s in self.suppressions if s.active(now)]

    def active_staged_proposals(self, now: datetime) -> list[StagedProposal]:
        return [p for p in self.staged_proposals if p.active(now)]


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------


class TickBlocked(Exception):
    """A gate said no. Carries the gate's name so the caller can log one line."""

    def __init__(self, gate: str, detail: str) -> None:
        super().__init__(f"{gate}: {detail}")
        self.gate = gate
        self.detail = detail


class CostCeilingReached(Exception):
    """The per-tick ceiling (PRD R7) was hit. The tick stops where it is."""


@dataclass
class CostLedger:
    """The dial's daily spend cap. Reads spend from the runtime, never estimates it.

    Checked before the gates and again between every phase, so a tick that
    crosses the cap mid-run stops there rather than at its end. The number is
    `TrustBudget.daily_usd` and nothing else: there is no per-tick ceiling and
    no per-box override any more (2026-09-17).
    """

    cap_usd: float
    spent: Callable[[], float]

    def check(self, step: str) -> None:
        so_far = self.spent()
        if so_far >= self.cap_usd:
            raise CostCeilingReached(
                f"{step}: ${so_far:.4f} of ${self.cap_usd:.2f} spent today"
            )


def _default_true() -> bool:
    return True


def check_gates(
    *,
    change_gate: Callable[[], bool],
    afk_gate: Callable[[], bool | None],
    ledger: CostLedger,
    battery_gate: Callable[[], bool | None] = _default_true,
    signed_in_gate: Callable[[], bool | None] = _default_true,
) -> None:
    """Run the gates in cost order; raise `TickBlocked` on the first no.

    The slot lists AFK first, but senses C6 ships the change gate as a
    shell `stat()` that answers before any network call — so a tick with
    nothing new to chew on never pays for the AFK round trip. `battery_gate`
    (upower) and `signed_in_gate` (loginctl) are the same shape of cheap local
    read, so they run beside the change gate, before AFK's round trip.
    `away is None` means ActivityWatch could not answer, and the same
    "unknown blocks, never a guessed yes" contract applies to all three
    bool | None ports here — a gate that cannot answer is not a gate that
    said yes.
    """
    if not change_gate():
        raise TickBlocked("change", "nothing changed since the last tick")
    on_ac_power = battery_gate()
    if on_ac_power is None:
        raise TickBlocked("battery", "power state unknown — not assuming AC")
    if not on_ac_power:
        raise TickBlocked("battery", "running on battery")
    signed_in = signed_in_gate()
    if signed_in is None:
        raise TickBlocked("signed_in", "session state unknown — not assuming signed in")
    if not signed_in:
        raise TickBlocked("signed_in", "no session is logged in")
    away = afk_gate()
    if away is None:
        raise TickBlocked("afk", "ActivityWatch cannot answer — not assuming away")
    if not away:
        raise TickBlocked("afk", "owner is at the machine")
    ledger.check("gates")


# ---------------------------------------------------------------------------
# Gate adapters: turning `dream.toml`'s `[operator.gates]` specs into the real
# callables `check_gates` and BG3's `runner.py` both take as ports. This is
# the single place either one resolves a gate spec, so a job cannot end up
# gated on a name with no real port behind it in one caller and a real one in
# the other.
# ---------------------------------------------------------------------------


class GateConfigError(Exception):
    """`dream.toml` names a gate spec this module does not know how to turn
    into a real port. Refusing to start is the point -- the alternative is
    silently falling back to an always-pass stand-in, which is the defect
    this module exists to close."""


def _run_gate_json(argv: Sequence[str], *, cwd: Path, timeout: float, key: str) -> Any:
    """Subprocess a gate script and read one key from its JSON stdout.

    Anything short of a clean exit-0 JSON answer is treated as "no" rather
    than raised -- a script that crashed, hung, or printed garbage cannot
    answer, and a gate that cannot answer is not a gate that said yes.
    """
    try:
        result = subprocess.run(  # noqa: S603 - argv built from dream.toml's own config, not user input
            list(argv), cwd=cwd, capture_output=True, text=True, timeout=timeout
        )
        if result.returncode != 0:
            return None
        return json.loads(result.stdout)[key]
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, KeyError, ValueError):
        return None


def _resolve_repo_path(spec: str, repos_base: Path) -> tuple[Path, str]:
    """"senses:adapters/dream_gate.sh" -> (repo dir, "adapters/dream_gate.sh")."""
    repo_name, sep, rest = spec.partition(":")
    if not sep or not repo_name or not rest:
        raise GateConfigError(f"gate spec {spec!r} is not \"repo:path\"")
    return repos_base / repo_name, rest


def change_gate_from_spec(spec: str, repos_base: Path) -> Callable[[], bool]:
    """`change_gate = "senses:adapters/dream_gate.sh"` -> its `wakeAgent`
    field. A script that can't run answers `False`, never a guessed `True`."""
    repo, relpath = _resolve_repo_path(spec, repos_base)
    script = repo / relpath

    def gate() -> bool:
        return bool(_run_gate_json([str(script)], cwd=repo, timeout=10.0, key="wakeAgent"))

    return gate


def sessions_waiting_gate(
    state_path: Path, *, max_sessions: int, roots: Sequence[Path] | None = None
) -> Callable[[], bool]:
    """Yes while a finished coding session waits past the harvest's watermark in
    `state_path`. A state file that cannot be read answers no, as any gate that
    cannot answer does; the tick reading it fails loudly on its own."""

    def gate() -> bool:
        if max_sessions < 1:
            return False
        import dream_ports  # imported where called: it is a sibling this module's callers load

        try:
            since = state_from_json(state_path.read_text()).harvested_through if state_path.exists() else None
        except (OSError, ValueError):
            return False
        now = datetime.now(UTC)
        since = since or (now - timedelta(days=1)).timestamp()
        found = dream_ports.finished_sessions(roots or dream_ports.SESSION_ROOTS, since, now.timestamp())
        return bool(found)

    return gate


def afk_gate_from_spec(spec: str, repos_base: Path, minutes: float) -> Callable[[], bool | None]:
    """`afk_gate = "senses:adapters.dream_gate.away_for_at_least"`.

    The function lives in senses's own venv (it reads ActivityWatch over
    HTTP itself), so this never imports it --
    it subprocesses that repo's own `adapters/dream_gate.py --minutes N` CLI,
    the same way `run_job` subprocesses a job entrypoint rather than
    importing its code.
    """
    repo, dotted = _resolve_repo_path(spec, repos_base)
    if not dotted.startswith("adapters.dream_gate"):
        raise GateConfigError(f"unrecognised afk gate spec {spec!r}")
    python = repo / ".venv" / "bin" / "python"
    if not python.exists():
        python = Path(sys.executable)

    def gate() -> bool | None:
        return _run_gate_json(
            [str(python), "-m", "adapters.dream_gate", "--minutes", str(minutes)],
            cwd=repo,
            timeout=10.0,
            key="away",
        )

    return gate


def upower_battery_gate() -> Callable[[], bool | None]:
    """The daemon's `on-battery` flag, which a desktop with no battery reads
    as `no`. Not a battery's `state:`: one held at its charge limit reads
    pending-charge on mains, and a mouse or headphones are batteries too.
    No flag, or `upower` itself failing (unreachable dbus, no binary), reads
    as unknown -- never a guessed True."""

    def gate() -> bool | None:
        try:
            dump = subprocess.run(
                ["upower", "-d"], capture_output=True, text=True, timeout=5.0  # noqa: S607
            )
            if dump.returncode != 0:
                return None
            for line in dump.stdout.splitlines():
                if line.strip().startswith("on-battery:"):
                    return line.split(":", 1)[1].strip() == "no"
            return None
        except (OSError, subprocess.TimeoutExpired):
            return None

    return gate


def loginctl_signed_in_gate() -> Callable[[], bool | None]:
    """Any listed session reads as signed in. `loginctl` failing (no bus,
    no binary) reads as unknown, not "no session" -- the same unknown-blocks
    contract as every other gate here."""

    def gate() -> bool | None:
        try:
            result = subprocess.run(
                ["loginctl", "list-sessions", "--no-legend"],  # noqa: S607
                capture_output=True,
                text=True,
                timeout=5.0,
            )
            if result.returncode != 0:
                return None
            return any(line.strip() for line in result.stdout.splitlines())
        except (OSError, subprocess.TimeoutExpired):
            return None

    return gate


#: Days a briefing that waited for a model keeps skipping its `change` gate, and the most a setting may
#: ask: `timedelta` overflows far above a year and would kill the pass.
OWED_RETRY_DAYS = 1.0
MAX_OWED_RETRY_DAYS = 365.0


@dataclass(frozen=True)
class GateAdapters:
    """The four `check_gates` callables, built for real from `dream.toml`."""

    change: Callable[[], bool]
    afk: Callable[[], bool | None]
    battery: Callable[[], bool | None]
    signed_in: Callable[[], bool | None]
    afk_minutes: float
    #: The dial the file names — the one every budget in the tick comes from,
    #: so a caller that builds gates from `dream.toml` never has to parse it
    #: a second time to find out which level it is running at.
    dial: Dial
    #: How many coding sessions at work a gated job runs beside; None, no limit.
    max_coding_sessions: int | None = None
    #: Free memory (GB) and 5-minute load per core a gated job starts within; None, no limit.
    min_free_gb: float | None = None
    max_load_per_core: float | None = None
    #: Days a due gated job may be held for room before one notice; None, never.
    busy_notice_days: float | None = None
    #: Days a briefing that waited for a model keeps skipping its `change` gate on retries.
    owed_retry_days: float = OWED_RETRY_DAYS


def load_gate_adapters(
    dream_toml_path: Path, *, repos_base: Path, state_path: Path | None = None
) -> GateAdapters:
    """Read `[operator.gates]` and build the real callables it names.

    A missing key or a spec this module doesn't recognise raises
    `GateConfigError` rather than falling back to an always-pass stand-in --
    a job cannot be "gated" on a name nothing backs.
    """
    try:
        raw = load_dream(dream_toml_path)
    except OSError as unreadable:
        raise GateConfigError(f"can't read {dream_toml_path}: {unreadable}") from unreadable
    gates = raw.get("operator", {}).get("gates", {})
    try:
        change_spec = gates["change_gate"]
        afk_spec = gates["afk_gate"]
        battery_spec = gates["battery_gate"]
        signed_in_spec = gates["signed_in_gate"]
    except KeyError as missing:
        raise GateConfigError(
            f"{dream_toml_path} [operator.gates] missing {missing.args[0]!r}"
        ) from missing
    afk_minutes = float(gates.get("afk_minutes", 10.0))
    try:
        dial = effective_dial(Dial(gates.get("dial", Dial.ASSISTANT.value)))
    except ValueError as unknown:
        raise GateConfigError(f"{dream_toml_path} names an unknown dial: {unknown}") from unknown
    max_sessions = gates.get("max_coding_sessions")
    if max_sessions is not None and (
        isinstance(max_sessions, bool) or not isinstance(max_sessions, int) or max_sessions < 1
    ):
        raise GateConfigError(f"max_coding_sessions must be a whole number from 1, not {max_sessions!r}")
    limits: dict[str, float | None] = {}
    for key in ("min_free_gb", "max_load_per_core", "busy_notice_days", "owed_retry_days"):
        value = gates.get(key)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value <= 0
        ):
            raise GateConfigError(f"{key} must be a finite number above 0, not {value!r}")
        if key == "owed_retry_days" and value is not None and value > MAX_OWED_RETRY_DAYS:
            raise GateConfigError(f"{key} must be at most {MAX_OWED_RETRY_DAYS:g} days, not {value!r}")
        limits[key] = None if value is None else float(value)
    if limits["owed_retry_days"] is None:
        del limits["owed_retry_days"]  # absent: the safe default on the adapters
    if battery_spec != "upower":
        raise GateConfigError(f"unrecognised battery gate spec {battery_spec!r}")
    if signed_in_spec != "loginctl":
        raise GateConfigError(f"unrecognised signed-in gate spec {signed_in_spec!r}")
    queue = change_gate_from_spec(change_spec, repos_base)
    change = queue
    if gates.get("change_on_sessions") is True:
        waiting = sessions_waiting_gate(
            state_path or DEFAULT_REVIEW_DIR.with_name("dream-state.json"),
            max_sessions=int(raw["operator"].get("harvest", {}).get("max_sessions", TickConfig.harvest_max_sessions)),
        )

        # The queue first: its yes stamps its marker, so a change it saw is spent here
        # rather than waking one more tick after the backlog is drained.
        def queue_or_waiting() -> bool:
            return queue() or waiting()

        change = queue_or_waiting

    return GateAdapters(
        change=change,
        afk=afk_gate_from_spec(afk_spec, repos_base, afk_minutes),
        battery=upower_battery_gate(),
        signed_in=loginctl_signed_in_gate(),
        afk_minutes=afk_minutes,
        dial=dial,
        max_coding_sessions=max_sessions,
        **limits,
    )


# ---------------------------------------------------------------------------
# The review directory: one git commit per file written
# ---------------------------------------------------------------------------


class ReviewRepoError(Exception):
    pass


class GitReviewDir:
    """Every file a pass writes here is one commit, so any pass undoes with one.

    nanobot's dream-as-commits, the same mechanism research KN2 gives the
    wiki drafts. It is re-implemented rather than imported because the sidecars
    run in their own venvs and this repo's python is stdlib-only; the commit
    shape (`<kind>: <note>`) is kept identical so one `pronis-changes since` reads
    both directories.
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        if not (self.root / ".git").exists():
            self._git("init", "-q")
            self._git("config", "user.name", "pronis-dream-bot")
            self._git("config", "user.email", "dream@localhost")

    def _git(self, *args: str) -> str:
        result = subprocess.run(  # noqa: S603 - fixed argv, git only, our own repo
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise ReviewRepoError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result.stdout

    def write(self, kind: str, relpath: str, content: str, *, note: str | None = None) -> str:
        """Write `kind/relpath` and commit it alone. Returns the short hash."""
        path = self.root / kind / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        self._git("add", "--", f"{kind}/{relpath}")
        if not self._git("diff", "--cached", "--name-only").strip():
            return self.head()
        self._git("commit", "-q", "-m", f"{kind}: {note or relpath}")
        return self.head()

    def head(self) -> str:
        return self._git("rev-parse", "--short", "HEAD").strip()

    def restore(self, commit: str, relpath: str) -> str:
        """Put one file back as it stood at `commit`, and commit that too."""
        content = self._git("show", f"{commit}:{relpath}")
        kind, _, rest = relpath.partition("/")
        return self.write(kind, rest, content, note=f"restore {rest} to {commit}")


# ---------------------------------------------------------------------------
# The review pass — Spec 5 guard (d)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReviewVerdict:
    ok: bool
    reviewer: str
    findings: tuple[str, ...] = ()


def mechanical_checklist(text: str, *, word_budget: int) -> tuple[bool, tuple[str, ...]]:
    """The affordable review: three observable properties, no judgement.

    Every claim carries a URL, the artefact fits its budget, and it asks the
    owner something rather than asserting a cause.
    """
    findings: list[str] = []
    claims = [line for line in text.splitlines() if line.strip().startswith("- ")]
    unsourced = [line for line in claims if "http://" not in line and "https://" not in line]
    if claims and unsourced:
        findings.append(f"{len(unsourced)} of {len(claims)} claims carry no source URL")
    words = len(text.split())
    if words > word_budget:
        findings.append(f"{words} words over a budget of {word_budget}")
    if re.search(r"\bbecause\b", text, re.IGNORECASE):
        findings.append('asserts a cause with "because" instead of asking')
    return (not findings, tuple(findings))


@dataclass(frozen=True)
class ReviewPass:
    """A review is a different model, or it is the checklist. There is no third branch."""

    generator_family: str
    reviewer_family: str | None = None
    judge: Callable[[str], tuple[bool, tuple[str, ...]]] | None = None
    word_budget: int = DEFAULT_ARTEFACT_WORD_BUDGET

    def review(self, text: str) -> ReviewVerdict:
        same_family = self.reviewer_family == self.generator_family
        if self.judge is not None and self.reviewer_family and not same_family:
            ok, findings = self.judge(text)
            return ReviewVerdict(ok, self.reviewer_family, findings)
        ok, findings = mechanical_checklist(text, word_budget=self.word_budget)
        return ReviewVerdict(ok, "mechanical", findings)


# ---------------------------------------------------------------------------
# Reflection — failures in, proposals out, no blame
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Episode:
    """One failure, recorded as it was observed. No cause, no interpretation."""

    trace_id: str
    summary: str
    occurred_at: datetime
    loaded_artefacts: tuple[str, ...] = ()


def proposal_text(episode: Episode, *, expires_at: datetime) -> str:
    """Spec 5 guard (b): name what was loaded, ask which one, conclude nothing.

    The absent sentence is the point — there is no line here that says why the
    failure happened, because the pass cannot observe its own generation.
    """
    artefacts = "\n".join(f"- `{a}`" for a in episode.loaded_artefacts) or "- (none recorded)"
    return (
        f"# Proposal — trace `{episode.trace_id}`\n\n"
        f"Observed {episode.occurred_at.isoformat()}: {episode.summary}\n\n"
        f"These artefacts were loaded at the time:\n\n{artefacts}\n\n"
        "Which of them should change? I have not attributed a cause.\n\n"
        f"Expires {expires_at.date().isoformat()} if unanswered.\n"
    )


def episodes_from_failures(traces: Sequence[Any]) -> list[Episode]:
    """Read TraceStore rows into episodes. Duck-typed: a fake row is a real row."""
    episodes = []
    for trace in traces:
        metadata = getattr(trace, "metadata", None) or {}
        started = getattr(trace, "started_at", 0.0) or 0.0
        episodes.append(
            Episode(
                trace_id=getattr(trace, "trace_id", ""),
                summary=getattr(trace, "result", "") or getattr(trace, "query", ""),
                occurred_at=datetime.fromtimestamp(started, UTC),
                loaded_artefacts=tuple(metadata.get("loaded_artefacts", ())),
            )
        )
    return episodes


def suppression_page(state: TickState, now: datetime) -> str:
    """The one page Spec 5 guard (a) requires: readable in a minute, with dates."""
    suppressed = [
        f"- {s.topic} — since {s.suppressed_at.date().isoformat()}, "
        f"expires {s.expires_at.date().isoformat()}"
        for s in state.active_suppressions(now)
    ]
    proposals = [
        f"- {p.write.source or p.write.target.value} — staged "
        f"{p.staged_at.date().isoformat()}, expires {p.expires_at.date().isoformat()}: {p.reason}"
        for p in state.active_staged_proposals(now)
    ]
    graduated = [
        f"- {text} — {when.date().isoformat()}" for text, when in state.graduated_principles
    ]
    lines = ["# Suppressed topics and graduated principles", "", "## Suppressed"]
    lines += suppressed or ["- (none)"]
    lines += ["", "## Staged proposals"]
    lines += proposals or ["- (none)"]
    lines += ["", "## Graduated to a principle"]
    lines += graduated or ["- (none)"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# The anneal wrap — a timeout that lands it rather than leaving it open
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WrapResult:
    landed: bool
    degraded: bool
    detail: str


def land_wrap(anneal: Any, timeout_s: float) -> WrapResult:
    """One step: `prepare_wrap → compress → save_continuity`, always closing what it opened.

    A wrap left open is global state: every later session errors on it and its
    episodes pile up invisibly behind it. So *any* failure past `prepare_wrap`
    — not just a timeout — is degraded rather than left open: the `finally`
    always calls `save_continuity`, without the token, which closes the wrap.
    Only a `prepare_wrap` that never returned leaves nothing to land, and a
    `save_continuity` that itself fails must not escape either, or the caller
    (`run_tick`) aborts before reflection, spec-search and conductor ever run.
    """
    try:
        token = anneal.prepare_wrap(timeout=timeout_s)
    except Exception as exc:
        return WrapResult(False, False, f"prepare_wrap failed: {exc}")

    summary = ""
    degraded = True
    detail = "wrap landed"
    try:
        summary = anneal.compress(wrap_token=token, timeout=timeout_s)
        degraded = not summary.strip()
        if degraded:
            detail = "compress returned nothing — wrap closed uncompressed"
    except TimeoutError as exc:
        detail = f"compress timed out — wrap closed uncompressed: {exc}"
    except Exception as exc:
        detail = f"compress failed — wrap closed uncompressed: {exc}"
    finally:
        try:
            anneal.save_continuity(
                summary=summary, wrap_token=(None if degraded else token), timeout=timeout_s
            )
        except Exception as exc:
            landed = False
            detail = f"save_continuity failed: {exc}"
        else:
            landed = True
    return WrapResult(landed, degraded, detail)


# ---------------------------------------------------------------------------
# Conductor: repo work is a parked line, never an edit
# ---------------------------------------------------------------------------


def append_parked_line(conductor_path: Path, repo: str, title: str, instruction: str) -> str:
    """Append `- [/] …` under the file's top `###` heading. Parked, so it never runs itself.

    The conductor runner rewrites this same file, whole, after every task it
    finishes -- a second read-then-write racing it would silently lose
    whichever edit landed second. An exclusive `flock` held across both the
    read and the write closes that: the runner's own rewrite and this append
    can never interleave, only queue.
    """
    if "\n" in instruction or "\n" in title:
        raise ValueError("a conductor line is one line — no newlines in the title or instruction")
    line = f"- [/] {repo} | {title} | {instruction}"
    conductor_path.parent.mkdir(parents=True, exist_ok=True)
    with open(conductor_path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            handle.seek(0)
            lines = handle.read().splitlines()
            for index, existing in enumerate(lines):
                if existing.startswith("### "):
                    lines.insert(index + 1, line)
                    break
            else:
                lines += ["### Dream proposals", line]
            handle.seek(0)
            handle.truncate()
            handle.write("\n".join(lines) + "\n")
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    return line


# ---------------------------------------------------------------------------
# The tick
# ---------------------------------------------------------------------------


@dataclass
class DreamPorts:
    """Every seam the tick reaches through. Tests pass fakes for all of them."""

    change_gate: Callable[[], bool]
    afk_gate: Callable[[], bool | None]
    #: Dollars the cloud ledger has recorded today — the figure `CostLedger`
    #: checks against the dial's `daily_usd`.
    cost_so_far: Callable[[], float]
    briefing: Callable[[], str]
    obsidian: Any
    traces: Any
    review: GitReviewDir
    reviewer: ReviewPass
    approvals: Any
    spec_search: Any | None = None
    #: Approval decisions made since the last tick, one bool each — guard (c).
    decisions_since_last_tick: Callable[[], Sequence[bool]] = tuple
    #: Repo-touching work this tick wants queued: (repo, title, instruction).
    repo_work: Callable[[], Sequence[tuple[str, str, str]]] = tuple
    #: Sessions read since a timestamp, past what `read_to` says was read (updated
    #: in place): (source, last written, candidate pages or "").
    harvest: Callable[[float, dict[str, int]], Sequence[tuple[str, float, str]]] = lambda since, read_to: ()
    #: Staged candidates the harvest found again, each with every session it was found in.
    seen_again: Callable[[], dict[str, set[str]]] = dict
    now: Callable[[], datetime] = _utcnow
    #: upower, faked in tests. True = on AC (or no battery); see check_gates.
    battery_gate: Callable[[], bool | None] = _default_true
    #: loginctl, faked in tests. True = a session is logged in.
    signed_in_gate: Callable[[], bool | None] = _default_true
    #: Tokens spent today, read from the runtime — never estimated.
    daily_tokens_spent: Callable[[], float] = float
    #: nanobot's split (R9): cron always reports, heartbeat only when actionable.
    trigger: TriggerKind = TriggerKind.CRON
    #: P1's three `hooks.json` layers. All absent is the pre-P1 tick: no hook
    #: matches, `evaluate()` allows, the dial decides alone.
    hook_layers: LayerPaths = field(default_factory=LayerPaths)


@dataclass
class TickResult:
    ran: bool
    blocked_by: str | None = None
    detail: str = ""
    briefing_commit: str | None = None
    episodes: list[Episode] = field(default_factory=list)
    proposals: list[str] = field(default_factory=list)
    #: Review-dir commits of page candidates harvested from sessions — staged, never written.
    page_candidates: list[str] = field(default_factory=list)
    approvals_queued: list[str] = field(default_factory=list)
    conductor_lines: list[str] = field(default_factory=list)
    spec_search_ran: bool = False
    approval_rate_alarm: bool = False
    #: Subset of `approvals_queued` this tick approved itself, per the trust
    #: dial, with no human in the loop — the only place that fact survives
    #: past `queue_action`'s return value, so a nodded-through edit is not
    #: mistaken for one the owner actually reviewed.
    auto_approved: list[str] = field(default_factory=list)
    #: Permission keys a hook denied. These actions were never queued at all —
    #: a policy deny is not an approval the owner can still grant.
    policy_blocked: list[str] = field(default_factory=list)
    #: Permission keys a hook answered `ask` on: queued for the owner, with the
    #: dial's auto-approval taken off them.
    policy_asked: list[str] = field(default_factory=list)
    review_findings: list[str] = field(default_factory=list)
    stopped_on_budget: bool = False
    #: R7/R9 soft daily line crossed — the caller should run the cheaper/terser model.
    terse_mode: bool = False
    #: R9's one-proactive-item cap trimmed this many unprompted items this tick.
    proactive_items_dropped: int = 0
    #: nanobot's split: whether this tick actually speaks to the owner.
    reported: bool = True


def run_tick(config: TickConfig, ports: DreamPorts, state: TickState) -> TickResult:
    """One pass of Blueprint slot 13's default, gates first, nothing silent."""
    now = ports.now()
    budget = budget_for(config.dial)
    ledger = CostLedger(config.daily_usd, ports.cost_so_far)
    try:
        check_gates(
            change_gate=ports.change_gate,
            afk_gate=ports.afk_gate,
            ledger=ledger,
            battery_gate=ports.battery_gate,
            signed_in_gate=ports.signed_in_gate,
        )
    except TickBlocked as blocked:
        return TickResult(ran=False, blocked_by=blocked.gate, detail=blocked.detail)
    except CostCeilingReached as over:
        return TickResult(ran=False, blocked_by="budget", detail=str(over))

    daily_mode = daily_budget_mode(
        ports.daily_tokens_spent(), budget, soft_ratio=config.daily_token_soft_ratio
    )
    if daily_mode == "blocked":
        return TickResult(
            ran=False,
            blocked_by="daily_budget",
            detail=f"{ports.daily_tokens_spent():.0f} of {budget.daily_tokens} daily tokens spent",
        )

    state.tick_index += 1
    result = TickResult(ran=True, terse_mode=(daily_mode == "terse"))
    policy = MemoryPolicy(now=ports.now)

    # Guard (c) before anything is staged: an alarming approval rate is
    # information about this tick's proposals, not about the last one's.
    state.record_decisions(ports.decisions_since_last_tick())
    rate = state.approval_rate
    result.approval_rate_alarm = (
        rate is not None
        and state.approvals_seen >= config.approval_rate_min_samples
        and rate >= config.approval_rate_alarm
    )

    reflected = False
    try:
        result.briefing_commit = _briefing_step(config, ports, ledger, result)
        _reflection_step(config, ports, ledger, state, policy, result, now)
        reflected = True
        _harvest_step(ports, ledger, state, result, now)
        result.spec_search_ran = _spec_search_step(config, ports, ledger, state, result)

        # R9: cap before anything reaches disk, not after — proposals are
        # already committed in full to the review dir as an audit trail, so
        # only the kept subset comes back on `result`; `_conductor_step` then
        # spends whatever capacity is left, so a dropped repo line is never
        # parked to the real Conductor.md in the first place.
        result.proposals, proposals_dropped = cap_proactive_items(result.proposals, budget)
        remaining = budget.max_proactive_items - len(result.proposals)
        conductor_dropped = _conductor_step(config, ports, ledger, result, remaining)
        result.proactive_items_dropped = proposals_dropped + conductor_dropped
    except CostCeilingReached as over:
        result.stopped_on_budget = True
        result.detail = str(over)

    result.reported = should_report(
        ports.trigger,
        actionable=bool(
            result.proposals or result.page_candidates or result.conductor_lines or result.review_findings
        ),
    )

    # Only reflection reads this: a tick the budget stopped before it leaves its window of
    # failure traces for the next tick instead of skipping it for good.
    if reflected:
        state.last_tick_at = now
    return result


def _briefing_step(
    config: TickConfig, ports: DreamPorts, ledger: CostLedger, result: TickResult
) -> str:
    ledger.check("briefing")
    text = ports.briefing()
    verdict = ports.reviewer.review(text)
    result.review_findings.extend(verdict.findings)
    ports.obsidian.put_note(config.briefing_note, text)
    return ports.review.write(
        "briefings",
        Path(config.briefing_note).name,
        text,
        note=f"briefing reviewed by {verdict.reviewer}",
    )


def _reflection_step(
    config: TickConfig,
    ports: DreamPorts,
    ledger: CostLedger,
    state: TickState,
    policy: MemoryPolicy,
    result: TickResult,
    now: datetime,
) -> None:
    ledger.check("reflection")
    since = (state.last_tick_at or now - timedelta(days=1)).timestamp()
    failures = ports.traces.list_traces(outcome="failure", since=since)
    result.episodes = episodes_from_failures(failures)
    for episode in result.episodes:
        # A finding about its own behaviour is model_inferred by construction,
        # so W2 refuses it as an instruction and hands back the staged proposal.
        # The refusal is the intended path, not an error to log.
        try:
            policy.guard(
                MemoryWrite(
                    text=episode.summary,
                    provenance=Provenance.MODEL_INFERRED,
                    target=Target.PRINCIPLE,
                    loaded_artefacts=episode.loaded_artefacts,
                    source=f"trace:{episode.trace_id}",
                )
            )
        except InstructionGradeRefused as refused:
            state.staged_proposals.append(refused.proposal)
            text = proposal_text(episode, expires_at=refused.proposal.expires_at)
            result.proposals.append(
                ports.review.write(
                    "proposals",
                    f"{episode.trace_id}.md",
                    text,
                    note=f"trace {episode.trace_id} — asks, does not attribute",
                )
            )
    ports.review.write(
        "listing",
        "SUPPRESSED.md",
        suppression_page(state, now),
        note="suppressions and graduated principles",
    )


def _harvest_step(
    ports: DreamPorts, ledger: CostLedger, state: TickState, result: TickResult, now: datetime
) -> None:
    """Stage page candidates from the owner's sessions; never write a page.

    A memoryfield page is pushed to every instance the moment it is written
    (D.52), and these come from the local model reading a transcript, so they
    wait in the review directory for the owner or a session he is in to check
    each claim against its source and `memory_write` the ones that hold.
    """
    ledger.check("harvest")
    since = state.harvested_through or (now - timedelta(days=1)).timestamp()
    read_before = dict(state.harvested_chars)
    for source, written_at, pages in ports.harvest(since, state.harvested_chars):
        state.harvested_through = max(written_at, state.harvested_through or 0.0)
        if not pages:
            continue
        verdict = ports.reviewer.review(pages)
        result.review_findings.extend(verdict.findings)
        header = (
            f"<!-- source: {source} -->\n"
            "<!-- Candidates only. Check each claim against the source, then memory_write"
            " the ones that hold and delete this file. -->\n\n"
        )
        result.page_candidates.append(
            ports.review.write(
                "pages",
                # A resumed session's new part gets its own file: the first one may still await review.
                f"{Path(source).stem}+{read_before[source]}.md" if read_before.get(source) else f"{Path(source).stem}.md",
                header + pages + "\n",
                note=f"page candidates from {Path(source).name} — staged, not written",
            )
        )
    # A fact found again in another session is marked, not staged twice: the
    # reviewer starts with what recurs, since trivia turns up once.
    import dream_ports  # imported where called, as in sessions_waiting_gate

    for heading, sessions in ports.seen_again().items():
        for path in sorted((ports.review.root / "pages").glob("*.md")):
            text = path.read_text()
            marked = dream_ports.mark_seen(text, heading, sessions)
            if marked != text:
                ports.review.write("pages", path.name, marked, note=f"seen in {len(sessions)} sessions")


def _spec_search_step(
    config: TickConfig,
    ports: DreamPorts,
    ledger: CostLedger,
    state: TickState,
    result: TickResult,
) -> bool:
    if ports.spec_search is None or config.spec_search_every_k < 1:
        return False
    if state.tick_index % config.spec_search_every_k != 0:
        return False
    ledger.check("spec_search")
    tier = "review"
    dial_auto_approves = budget_for(config.dial).auto_approves(tier)
    loop_result = ports.spec_search.run()
    for edit in getattr(loop_result, "review_edits", ()):
        description = getattr(edit, "rationale", "") or getattr(edit, "target", "")
        permission_key = f"spec_search:{getattr(edit, 'target', '')}"
        auto_approve = dial_auto_approves
        if dial_auto_approves:
            decision = _hook_decision(
                ports,
                dial=config.dial,
                permission_key=permission_key,
                description=description,
                tier=tier,
            )
            if decision.verdict is Verdict.DENY:
                result.policy_blocked.append(permission_key)
                continue
            if decision.verdict is Verdict.ASK:
                result.policy_asked.append(permission_key)
                auto_approve = False
        action = ports.approvals.queue_action(
            action_type="config_edit",
            description=description,
            payload={
                "edit_id": getattr(edit, "id", ""),
                "target": getattr(edit, "target", ""),
                "references": list(getattr(edit, "references", ()) or ()),
            },
            permission_key=permission_key,
            tier=tier,
            auto_approve=auto_approve,
        )
        action_id = getattr(action, "id", "")
        result.approvals_queued.append(action_id)
        if auto_approve:
            result.auto_approved.append(action_id)
    return True


def _hook_decision(
    ports: DreamPorts, *, dial: Dial, permission_key: str, description: str, tier: str
) -> Decision:
    """P1's `evaluate()` in front of an action the dial would nod through.

    The hook layers are the only thing that may still stop it: the dial answers
    "how much does the owner trust this loop", the layers answer "is this
    particular action allowed at all", and the second question outranks the
    first — a deny here drops the action whatever tier the dial auto-approves.
    Only the auto-approved path consults them, because an action the owner will
    see anyway already has the stricter gate in front of it.
    """
    return evaluate(
        PolicyAction(
            event=AUTO_APPROVE_EVENT,
            payload={
                "command": permission_key,
                "tier": tier,
                "description": description,
                "dial": dial.value,
            },
        ),
        ports.hook_layers,
    )


def _conductor_step(
    config: TickConfig, ports: DreamPorts, ledger: CostLedger, result: TickResult, max_items: int
) -> int:
    """Write at most `max_items` parked lines; the rest are dropped, unwritten.

    The cap has to land here, before `append_parked_line` runs, not on a copy
    of its return value afterwards — a line already written to the real
    Conductor.md is a side effect a dropped count cannot undo.
    """
    ledger.check("conductor")
    repo_work = list(ports.repo_work())
    for repo, title, instruction in repo_work[:max_items]:
        result.conductor_lines.append(
            append_parked_line(config.conductor_path, repo, title, instruction)
        )
    return len(repo_work) - len(repo_work[:max_items])


def state_to_json(state: TickState) -> str:
    """Serialise state between ticks. Datetimes as ISO, so the file is readable."""
    return json.dumps(
        {
            "tick_index": state.tick_index,
            "last_tick_at": state.last_tick_at.isoformat() if state.last_tick_at else None,
            "approvals_seen": state.approvals_seen,
            "approvals_approved": state.approvals_approved,
            "suppressions": [
                {
                    "topic": s.topic,
                    "suppressed_at": s.suppressed_at.isoformat(),
                    "expires_at": s.expires_at.isoformat(),
                }
                for s in state.suppressions
            ],
            "staged_proposals": [
                {
                    "text": p.write.text,
                    "provenance": p.write.provenance.value,
                    "target": p.write.target.value,
                    "decision_ref": p.write.decision_ref,
                    "loaded_artefacts": list(p.write.loaded_artefacts),
                    "source": p.write.source,
                    "reason": p.reason,
                    "staged_at": p.staged_at.isoformat(),
                    "expires_at": p.expires_at.isoformat(),
                }
                for p in state.staged_proposals
            ],
            "graduated_principles": [
                [text, when.isoformat()] for text, when in state.graduated_principles
            ],
            "harvested_through": state.harvested_through,
            "harvested_chars": state.harvested_chars,
        },
        indent=2,
    )


def state_from_json(text: str) -> TickState:
    raw = json.loads(text)
    return TickState(
        tick_index=raw.get("tick_index", 0),
        last_tick_at=_parse(raw.get("last_tick_at")),
        suppressions=[
            Suppression(s["topic"], _parse(s["suppressed_at"]), _parse(s["expires_at"]))
            for s in raw.get("suppressions", ())
        ],
        staged_proposals=[
            StagedProposal(
                write=MemoryWrite(
                    text=p["text"],
                    provenance=Provenance(p["provenance"]),
                    target=Target(p["target"]),
                    decision_ref=p["decision_ref"],
                    loaded_artefacts=tuple(p["loaded_artefacts"]),
                    source=p["source"],
                ),
                reason=p["reason"],
                staged_at=_parse(p["staged_at"]),
                expires_at=_parse(p["expires_at"]),
            )
            for p in raw.get("staged_proposals", ())
        ],
        graduated_principles=[
            (text, _parse(when)) for text, when in raw.get("graduated_principles", ())
        ],
        approvals_seen=raw.get("approvals_seen", 0),
        approvals_approved=raw.get("approvals_approved", 0),
        harvested_through=raw.get("harvested_through"),
        harvested_chars=dict(raw.get("harvested_chars", {})),
    )


def _parse(value: str | None) -> Any:
    return datetime.fromisoformat(value) if value else None


# ---------------------------------------------------------------------------
# The entrypoint: `jobs.toml` names this file, and `run_job` subprocesses it
# with no args, no env -- so this is the only place a real tick gets run.
# ---------------------------------------------------------------------------

# The sidecars are peers of background/ inside the composition root since the
# 2026-09-08 relocation, and dream.toml's gates name them by directory
# ("senses:adapters/dream_gate.sh"). Derived from this file rather than
# written as a home path, so it cannot point at the pre-relocation copies still
# on disk as a rollback (DECISIONS.md B.15).
DEFAULT_REPOS_BASE = Path(__file__).resolve().parent.parent
# Beside it live dream-state.json and dream-known.sqlite3, so one pick (when this is imported) moves all three.
DEFAULT_REVIEW_DIR = box_paths.service("state", "dream", "hai-os", "dream-review")


class _LazyReviewDir:
    """Defers `GitReviewDir`'s `mkdir` + `git init` until the tick actually
    writes something. A blocked tick never reaches `_briefing_step` and so
    never needs a review directory -- creating one anyway on every gated-off
    run would be a disk write with nothing to show for it, every 300 seconds.
    """

    def __init__(self, root: Path) -> None:
        self._root = root
        self._real: GitReviewDir | None = None

    def __getattr__(self, attr: str) -> Any:
        if self._real is None:
            self._real = GitReviewDir(self._root)
        return getattr(self._real, attr)


def main(argv: list[str] | None = None) -> int:
    """Run one dream tick the way `runner.run_job` invokes this file: python
    plus this script's path, no other args, no env. Exit 0 means "a gate
    correctly declined to run it"; exit non-zero means the entrypoint itself
    could not do its job, so `run_job`'s `check=True` surfaces that as a job
    failure rather than recording a phantom `ran: True`.
    """
    import argparse

    import dream_ports
    import vault_paths
    from runner import GATED_ENV, read_daily_tokens_spent

    parser = argparse.ArgumentParser(description="Run one dream tick, gated for real")
    parser.add_argument("--dream-toml", type=Path, default=Path(__file__).with_name("dream.toml"))
    parser.add_argument("--repos-base", type=Path, default=DEFAULT_REPOS_BASE)
    parser.add_argument("--conductor-path", type=Path, default=vault_paths.private() / "Conductor.md")
    parser.add_argument("--review-dir", type=Path, default=DEFAULT_REVIEW_DIR)
    parser.add_argument("--vault", type=Path, default=vault_paths.private())
    parser.add_argument(
        "--state", type=Path, default=None,
        help="what carries across ticks (default: dream-state.json beside the review dir)",
    )
    args = parser.parse_args(argv)
    state_path = args.state or args.review_dir.with_name("dream-state.json")

    try:
        raw = load_dream(args.dream_toml)
        gate_cfg = raw["operator"]["gates"]
        adapters = load_gate_adapters(args.dream_toml, repos_base=args.repos_base, state_path=state_path)
        dial = effective_dial(Dial(gate_cfg["dial"]))
        config = TickConfig.from_dial(
            dial,
            conductor_path=args.conductor_path,
            review_dir=args.review_dir,
            # The owner's own cap for this level, if he has set one from the
            # cockpit; `daily_cap` falls back to the table for a level he has
            # not touched.
            daily_usd=caps_for(dial, read_overrides(args.dream_toml)).per_day_usd,
            afk_minutes=adapters.afk_minutes,
            spec_search_every_k=int(gate_cfg.get("spec_search_every_k", 6)),
            wrap_timeout_s=float(gate_cfg.get("wrap_timeout_s", 120.0)),
            harvest_max_sessions=int(
                raw["operator"].get("harvest", {}).get("max_sessions", TickConfig.harvest_max_sessions)
            ),
        )
        state = state_from_json(state_path.read_text()) if state_path.exists() else TickState()
        # Run by runner.py, the gates jobs.toml names were asked already, and the
        # change gate's yes was spent on that asking: asking it again here read
        # "nothing changed" on every run the runner let through. By hand, with
        # no runner in front of it, the tick gates itself.
        if pronis_env(GATED_ENV):
            gates = dict.fromkeys(
                ("change_gate", "afk_gate", "battery_gate", "signed_in_gate"), _default_true
            )
        else:
            gates = {
                "change_gate": adapters.change,
                "afk_gate": adapters.afk,
                "battery_gate": adapters.battery,
                "signed_in_gate": adapters.signed_in,
            }
        traces = dream_ports.TraceReader()
        model = dream_ports.job_model()

        def ask(prompt: str) -> str:
            return dream_ports.ask_model(prompt, model=model)

        known = dream_ports.Known(
            lambda: dream_ports.known_files(args.review_dir / "pages"),
            args.review_dir.with_name("dream-known.sqlite3"),
            staged=args.review_dir / "pages",
            score=float(raw["operator"].get("harvest", {}).get("covered_score", dream_ports.COVERED_SCORE)),
        )
        ports = DreamPorts(
            **gates,
            # context's own meter, through the one reader that already
            # fails closed on every way it can fail (runner.py). Imported here
            # and not at module scope on purpose: runner.py imports this
            # module, so the dependency only runs in one direction — and until
            # 2026-09-08 this port was a lambda returning infinity, which the
            # soft-budget gate reads as "spent everything", so the dream tick
            # refused itself on every single run.
            daily_tokens_spent=read_daily_tokens_spent,
            cost_so_far=dream_ports.CloudSpend(),
            briefing=dream_ports.briefing(traces, word_budget=DEFAULT_ARTEFACT_WORD_BUDGET, ask=ask),
            obsidian=dream_ports.VaultNotes(args.vault),
            traces=traces,
            review=_LazyReviewDir(args.review_dir),
            reviewer=ReviewPass(generator_family="dream-tick-cli"),
            approvals=dream_ports.ApprovalQueue(),
            harvest=dream_ports.harvest(
                max_sessions=config.harvest_max_sessions,
                ask=ask,
                covered=known.covers,
            ),
            seen_again=known.seen_again,
        )
    except (OSError, KeyError, ValueError, GateConfigError) as bad_config:
        print(f"dream-tick could not build its ports: {bad_config}", file=sys.stderr)
        return 1

    print(f"dream-tick: dial={config.dial.value} cap=${config.daily_usd:.2f}/day")

    try:
        result = run_tick(config, ports, state)
    except RuntimeError as failed:
        print(f"dream-tick failed: {failed}", file=sys.stderr)
        return 1

    if not result.ran:
        print(f"dream-tick: blocked by {result.blocked_by} — {result.detail}")
        return 0
    # Only a tick that ran changes the state, and a blocked one must not create
    # the file: gated-off runs come every 300 seconds.
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_name(f".{state_path.name}.tmp")
    tmp.write_text(state_to_json(state))
    os.replace(tmp, state_path)
    print(
        f"dream-tick: ran (tick {state.tick_index}), "
        f"{len(result.page_candidates)} page candidate file(s) staged in {args.review_dir}/pages"
    )
    notify.report(
        f"Dream tick {state.tick_index}: {len(result.page_candidates)} page candidate(s) to review"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "APPROVAL_RATE_ALARM",
    "AUTO_APPROVE_EVENT",
    "CostCeilingReached",
    "CostLedger",
    "DreamPorts",
    "Episode",
    "GateAdapters",
    "GateConfigError",
    "GitReviewDir",
    "ReviewPass",
    "ReviewVerdict",
    "Suppression",
    "TickBlocked",
    "TickConfig",
    "TickResult",
    "TickState",
    "WrapResult",
    "afk_gate_from_spec",
    "append_parked_line",
    "change_gate_from_spec",
    "check_gates",
    "episodes_from_failures",
    "land_wrap",
    "load_gate_adapters",
    "loginctl_signed_in_gate",
    "main",
    "mechanical_checklist",
    "proposal_text",
    "run_tick",
    "state_from_json",
    "state_to_json",
    "suppression_page",
    "upower_battery_gate",
]
