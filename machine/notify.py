"""One shared seam for a background job to surface a condition to the user.

HAI OS's one notification path already exists: ``notify-send`` reaches
hai-surface's dbus daemon, which owns ``org.freedesktop.Notifications``
outright and relays every ``Notify`` call to every attached surface — the
avatar's toast and the cockpit's activity row together
(``background/plugin.py``'s ``notify`` tool shells out to the identical
command for the engine's own turns, documented there as the whole feature).
This module is the same call for a caller that is not a conversation turn at
all — a systemd timer with no model in the loop to decide whether to speak.

T12 (2026-09-21): ``machine/sync/git_sync.py`` printed "hai-surface: 25
behind but the worktree has changes, skipped" on every one of its 15-minute
ticks for six days. A skip is the correct behaviour there — an unattended
process must not decide what to do about a dirty worktree — but "correct to
skip" and "safe to never mention" are different claims, and exiting 0 made
systemd, and anyone reading a journal nobody reads, agree with the second one
by accident.

A background job's outcomes split in two: routine (nothing for the owner to
act on — level, pushed, fast-forwarded) and a condition he must see (stuck
behind a dirty worktree, a rejected push, an unreachable remote, an
operation in progress). The second class needs suppression across ticks —
the same stuck condition must not toast every 15 minutes — but must not go
silent for six days either, which is what "notify once and remember
forever" would do. ``notice()`` is that middle ground: the first sighting of
a ``key`` notifies, a persisting one goes quiet, and one still persisting
past ``escalate_s`` notifies again — so a stuck condition is heard from every
few hours until it resolves, never only once and never every tick.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Callable

APP_NAME = "HAI OS"
#: Per-box, not synced — the same shape as every other per-box state file
#: under this prefix (background/plugin.py's SESSION_DIR, hai-senses' queue).
STATE_FILE = Path(os.environ.get("HAI_NOTICE_STATE") or "~/.local/state/hai/notices.json").expanduser()
#: A stuck condition repeats at most this often: often enough that six days of
#: silence (T12) cannot happen again, rare enough that a laptop asleep
#: overnight does not toast on every tick.
ESCALATE_S = 6 * 3600.0


def send(title: str, body: str, urgency: str = "normal") -> None:
    """One ``notify-send`` call — the same command background/plugin.py's
    engine tool shells out to, so both callers land on the one channel
    hai-surface already relays. Never wrapped in try/except here: `notice`
    below is what swallows the failure, so a caller testing `send` directly
    sees a real error."""
    subprocess.run(
        ["notify-send", f"--app-name={APP_NAME}", f"--urgency={urgency}", title, body],
        check=True,
        capture_output=True,
        timeout=10,
    )


def _load(state_file: Path) -> dict:
    try:
        return json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save(state_file: Path, state: dict) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def notice(
    key: str,
    title: str,
    body: str,
    *,
    urgency: str = "normal",
    state_file: Path = STATE_FILE,
    escalate_s: float = ESCALATE_S,
    now: float | None = None,
    send: Callable[..., None] = send,
) -> bool:
    """A condition the user must see, identified by ``key``. Notifies the
    first time ``key`` is reported and again every ``escalate_s`` while it
    keeps being reported; a tick that does not call this for a key it
    reported before is that condition resolving (see `clear_resolved`).
    Returns whether a notification actually went out. Never raises: a
    notification that fails to land must not take the caller's sync loop
    down with it.
    """
    now = time.time() if now is None else now
    state = _load(state_file)
    seen = state.get(key)
    due = seen is None or now - seen["last_notified"] >= escalate_s
    if due:
        try:
            send(title, body, urgency)
        except Exception:
            return False
    state[key] = {
        "first_seen": seen["first_seen"] if seen else now,
        "last_notified": now if due else seen["last_notified"],
        "last_seen": now,
    }
    _save(state_file, state)
    return due


def clear_resolved(active_keys: set[str], *, prefix: str, state_file: Path = STATE_FILE) -> None:
    """Drop this job's own keys that were not reported this run: the
    condition resolved, so its next occurrence is treated as new rather than
    silently still-escalating from whenever it first happened. Scoped by
    ``prefix`` so one job's housekeeping never prunes another job's keys out
    of the shared state file.
    """
    state = _load(state_file)
    pruned = {k: v for k, v in state.items() if not k.startswith(prefix) or k in active_keys}
    if pruned != state:
        _save(state_file, pruned)
