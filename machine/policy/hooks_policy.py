"""OpenHuman's policy seam (PRD field-survey P1): one hooks.json evaluator for
proposed actions, built to Cursor's own hook contract (stdin JSON in, a
`{"permission": "allow"|"ask"|"deny"}` JSON or exit-code-2 out) so a hook
script already written for Cursor ports here unchanged.

Three `hooks.json` layers concatenate in a fixed order — system, then owner,
then project — so a system-wide deny can never be relaxed by a project file,
only a project file can add hooks of its own. Every hook whose event and
matcher apply is run; the strictest verdict across all of them wins
(deny > ask > allow). A hook that never answers in time is treated as a deny,
not the crash-defaults-to-allow that Cursor itself uses — a wedged hook is
worse than a clean failure, because it may be stuck inside the action's own
side effect. A hook that exits uncleanly without `failClosed` set is treated
as ask, the same "can't tell, so don't decide alone" call R4's escalation
verdict makes elsewhere in this repo.

This module makes zero engine changes. Callers (not yet built): E1's
tool-execution callback in the engine wrapper, and E12's policy layer, would
each call `evaluate()` once per proposed action —

    decision = evaluate(Action(event="beforeShellExecution", payload={"command": cmd}), layers)
    if decision.verdict is Verdict.DENY: ...
    elif decision.verdict is Verdict.ASK: ...  # surface decision.message, decision.layer

— rather than reimplementing hook discovery or the strictest-wins rule
themselves. `evaluate()` is the whole of the call shape; `layers` is the only
state a caller has to hold, and it is just three optional paths.

stdlib only (RULES.md keeps hai-os python on stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import shlex
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

LAYER_ORDER = ("system", "owner", "project")

DEFAULT_TIMEOUT = 5.0


class Verdict(str, Enum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


#: Ordering for "strictest wins" — higher sorts stricter.
_STRICTNESS = {Verdict.ALLOW: 0, Verdict.ASK: 1, Verdict.DENY: 2}


def strictest(verdicts: Iterable[Verdict]) -> Verdict:
    """The strictest of the given verdicts, or ALLOW when there are none —
    no hook matching an action is not a reason to hold it."""
    return max(verdicts, key=lambda v: _STRICTNESS[v], default=Verdict.ALLOW)


@dataclass(frozen=True)
class HookSpec:
    """One `hooks.json` entry. Field names match Cursor's so a layer file
    written for Cursor parses here without edits."""

    command: str
    matcher: str | None = None
    timeout: float = DEFAULT_TIMEOUT
    fail_closed: bool = False


@dataclass(frozen=True)
class Action:
    """A proposed action, in Cursor's own hook-input shape: an event name
    plus whatever fields that event carries (e.g. `command`/`cwd` for
    `beforeShellExecution`)."""

    event: str
    payload: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class LayerPaths:
    """Where each layer's `hooks.json` lives. Any layer may be absent."""

    system: Path | None = None
    owner: Path | None = None
    project: Path | None = None

    def ordered(self) -> tuple[tuple[str, Path | None], ...]:
        return tuple((name, getattr(self, name)) for name in LAYER_ORDER)


@dataclass(frozen=True)
class HookResult:
    layer: str
    hook: str
    verdict: Verdict
    message: str = ""


@dataclass(frozen=True)
class Decision:
    """What `evaluate()` returns: the verdict, and which layer/hook decided
    it — the CLI prints exactly this, an engine caller acts on `verdict` and
    surfaces `message` for `ask`."""

    verdict: Verdict
    layer: str | None
    hook: str | None
    message: str = ""


def _parse_hooks_json(data: dict) -> dict[str, list[HookSpec]]:
    hooks: dict[str, list[HookSpec]] = {}
    for event, entries in data.get("hooks", {}).items():
        hooks[event] = [
            HookSpec(
                command=entry["command"],
                matcher=entry.get("matcher"),
                timeout=float(entry.get("timeout", DEFAULT_TIMEOUT)),
                fail_closed=bool(entry.get("failClosed", False)),
            )
            for entry in entries
        ]
    return hooks


def load_layer(path: Path | None) -> dict[str, list[HookSpec]]:
    """Parse one layer's `hooks.json`. A missing layer is an empty one, not
    an error — owner and project files are optional."""
    if path is None or not path.exists():
        return {}
    return _parse_hooks_json(json.loads(path.read_text()))


def _matches(spec: HookSpec, action: Action) -> bool:
    if spec.matcher is None:
        return True
    subject = action.payload.get("command", action.event)
    return fnmatch.fnmatch(str(subject), spec.matcher)


def layered_specs(action: Action, layers: LayerPaths) -> list[tuple[str, HookSpec]]:
    """Every hook that applies to `action`, concatenated system → owner →
    project — the layer order is precedence order for a tie, not a filter:
    every matching hook from every layer runs."""
    matched: list[tuple[str, HookSpec]] = []
    for layer_name, path in layers.ordered():
        for spec in load_layer(path).get(action.event, ()):
            if _matches(spec, action):
                matched.append((layer_name, spec))
    return matched


def run_hook(
    layer: str,
    spec: HookSpec,
    action: Action,
    *,
    run: object = subprocess.run,
) -> HookResult:
    """Spawn one hook over stdio, Cursor-contract style: JSON action on
    stdin, a JSON verdict or exit code 2 back. A timeout is always a deny,
    regardless of `fail_closed` — a hang gets no benefit of the doubt."""
    stdin_data = json.dumps({"hook_event_name": action.event, **action.payload})
    try:
        proc = run(  # type: ignore[operator]
            shlex.split(spec.command),
            input=stdin_data,
            capture_output=True,
            text=True,
            timeout=spec.timeout,
        )
    except subprocess.TimeoutExpired:
        return HookResult(layer, spec.command, Verdict.DENY, "hook timed out")
    if proc.returncode == 2:
        return HookResult(layer, spec.command, Verdict.DENY, proc.stderr.strip() or "hook exit 2")
    try:
        out = json.loads(proc.stdout)
        verdict = Verdict(out["permission"])
        message = str(out.get("user_message") or out.get("agent_message") or "")
    except (json.JSONDecodeError, KeyError, ValueError):
        verdict = Verdict.DENY if spec.fail_closed else Verdict.ASK
        message = "hook returned no usable verdict"
    return HookResult(layer, spec.command, verdict, message)


def evaluate(action: Action, layers: LayerPaths, *, run: object = subprocess.run) -> Decision:
    """Run every hook that applies to `action` and return the strictest
    verdict, tagged with the layer/hook that produced it. No matching hook
    in any layer is an allow — hooks are opt-in restriction, not a
    default-deny gate."""
    specs = layered_specs(action, layers)
    if not specs:
        return Decision(Verdict.ALLOW, None, None, "no hook matched")
    results = [run_hook(layer, spec, action, run=run) for layer, spec in specs]
    winner = max(results, key=lambda r: _STRICTNESS[r.verdict])
    return Decision(winner.verdict, winner.layer, winner.hook, winner.message)


_EXIT_CODES = {Verdict.ALLOW: 0, Verdict.ASK: 1, Verdict.DENY: 2}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate one proposed action against layered hooks.json policy"
    )
    parser.add_argument("--event", required=True, help="hook event name, e.g. beforeShellExecution")
    parser.add_argument("--payload", default="{}", help="JSON payload for the action")
    parser.add_argument("--system", type=Path, default=None)
    parser.add_argument("--owner", type=Path, default=None)
    parser.add_argument("--project", type=Path, default=None)
    args = parser.parse_args(argv)

    action = Action(event=args.event, payload=json.loads(args.payload))
    layers = LayerPaths(system=args.system, owner=args.owner, project=args.project)
    decision = evaluate(action, layers)

    decided_by = decision.layer or "default"
    hook_note = f": {decision.hook}" if decision.hook else ""
    print(f"{decision.verdict.value} (decided by {decided_by}{hook_note})")
    if decision.message:
        print(decision.message)
    return _EXIT_CODES[decision.verdict]


if __name__ == "__main__":
    import sys

    sys.exit(main())


__all__ = [
    "LAYER_ORDER",
    "Action",
    "Decision",
    "HookResult",
    "HookSpec",
    "LayerPaths",
    "Verdict",
    "evaluate",
    "layered_specs",
    "load_layer",
    "run_hook",
    "strictest",
]
