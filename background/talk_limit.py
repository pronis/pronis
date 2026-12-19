"""The Talk limit as the `code` tool meets it (D.207): which models Talk may use, one setting
for every conversation, chosen in the cockpit's model picker.

Context is the authority for models Talk asks through it and surface for the subscription pick
(`context/src/context/ceiling.py`, `surface/src/surface/ceiling.py`); this is the third door,
the `code` tool, which starts work that reaches the subscription or a metered model on its own.
The three read the same file, `~/.config/pronis/talk-ceiling.json` (`PRONIS_TALK_CEILING_FILE`),
on every call: the sidecars are separate packages, so the few lines that read it are repeated
here rather than imported, and `test_talk_limit.py` pins the rules the three share.

A runner is refused when any model it may use is outside the limit. A model this module cannot
place counts as outside whenever a limit is set, so a new runner is closed until it is classified.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterable
from pathlib import Path

from openjarvis.core.pronis import env as pronis_env

logger = logging.getLogger(__name__)

NONE, LOCAL, CLOUD, SUBSCRIPTION = "none", "local", "cloud", "subscription"
VALUES = (NONE, LOCAL, CLOUD, SUBSCRIPTION)
#: `own` is the owner's computers; a friend's is left to the privacy setting context keeps.
OWN, METERED, PLAN, UNKNOWN = "own", "metered", "plan", "unknown"

#: What each value lets Talk's work use; `None` is everything.
_ALLOWED = {
    NONE: None,
    LOCAL: {OWN},
    CLOUD: {OWN, METERED},
    SUBSCRIPTION: {OWN, PLAN},
}
#: How a value is said to the owner, as the picker words it.
WORDS = {LOCAL: "No cloud", CLOUD: "Paid cloud", SUBSCRIPTION: "Subscription"}
_KIND_WORDS = {
    METERED: "a model paid per token", PLAN: "the subscription",
    UNKNOWN: "a model it cannot place",
}
#: A tier's own model, on the owner's computers: the loaded one, whichever is loaded, or a box.
_OWN_MODEL = re.compile(r"^(hai/)?((own-|hai-)?local|any-local|box/.+)$")
#: The cockpit launchers a Talk start may open (`terminals.toml`) and where each one's model is.
#: `omp-door` starts on `hai/any-local` with no tool that asks another model; one the owner picks in
#: the tab later is his own choice. `omp` runs as configured, so it may use any model and is
#: unplaced; a launcher not listed is too.
LAUNCHER_KIND = {
    "claude": PLAN, "claude-shared": PLAN, "omp-cloud": PLAN, "omp-door": OWN,
}
#: The `code` runners that are one headless Claude Code run on the `[roles] ask` tier.
HEADLESS = ("ask", "act")
#: Where a `learn` run's models answer: research's critic, the skill draft (`--escalate reason`)
#: and scout's critic each ask a model paid per token (`learn.py`); the rest is local.
LEARN_KINDS = frozenset({OWN, METERED})


def settings_file() -> Path:
    return Path(pronis_env("PRONIS_TALK_CEILING_FILE") or Path.home() / ".config/pronis/talk-ceiling.json")


def current() -> str:
    """The limit now. A file that is absent is no limit; one that cannot be read, or holds a
    value this code does not know, is `local`: a damaged file never opens more than was chosen."""
    path = settings_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return NONE
    except (OSError, ValueError) as exc:
        logger.warning("the Talk limit file %s cannot be read (%s); treating it as local", path, exc)
        return LOCAL
    value = data.get("ceiling") if isinstance(data, dict) else None
    if value in VALUES:
        return value
    logger.warning("the Talk limit file %s holds %r; treating it as local", path, value)
    return LOCAL


def tier_kind(tier) -> str:
    """Where a coding tier's model runs: the subscription, the owner's computers, or a metered route."""
    if tier.runner == "claude":
        return PLAN
    return model_kind(str(tier.model or ""))


def model_kind(model: str) -> str:
    if _OWN_MODEL.match(model):
        return OWN
    return METERED if model else UNKNOWN


def refusal(runner_key: str, load_catalogue: Callable[[], object], lane_models: Iterable[str]) -> str | None:
    """Why this `code` runner may not start under the limit, or `None` when it may. `lane_models`
    are the models a lane run Talk starts uses, its worker's and its judge's: it runs the levels
    it was given (`coder.run_levels`), never the planner and ladder of `tiers.toml`."""
    limit = current()
    allowed = _ALLOWED[limit]
    if allowed is None:
        return None
    kinds: set[str]
    try:
        if runner_key in HEADLESS:
            catalogue = load_catalogue()
            kinds = {tier_kind(catalogue.tier(catalogue.ask))} if catalogue.ask else {UNKNOWN}
        elif runner_key == "lane":
            kinds = {model_kind(m) for m in lane_models} or {UNKNOWN}
        else:
            kinds = {LAUNCHER_KIND.get(runner_key, UNKNOWN)}
    except Exception:  # noqa: BLE001 - an unreadable catalogue cannot be placed, so it is outside
        logger.warning("the Talk limit could not place runner %r", runner_key, exc_info=True)
        kinds = {UNKNOWN}
    return _outside(limit, kinds, f"runner `{runner_key}`", "Use a runner inside the limit, or tell")


def learn_refusal() -> str | None:
    """Why the `learn` tool may not start under the limit, or `None` when it may."""
    return _outside(current(), set(LEARN_KINDS), "a learning run", "Tell")


def _outside(limit: str, kinds: set[str], subject: str, advice: str) -> str | None:
    allowed = _ALLOWED[limit]
    outside = sorted(kinds - allowed) if allowed is not None else []
    if not outside:
        return None
    what = " and ".join(_KIND_WORDS[k] for k in outside)
    return (f"The Talk limit is set to \"{WORDS[limit]}\" (in the model picker), and {subject} "
            f"may use {what}. {advice} the owner to change it.")
