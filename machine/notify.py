"""One shared seam for a background job to surface a condition to the user.

The composition's notices go to surface's own socket (a ``notify`` message), which
relays each one to every attached surface — the avatar's toast and the
cockpit's activity row together. ``notify-send`` is only the fallback for a box
whose surface is down. Going through the desktop's notification bus first was
the original path, and on Omarchy it showed every notice twice: the Omarchy
shell owns ``org.freedesktop.Notifications`` and popped it, and surface,
watching the bus, copied it onto the avatar (2026-09-25). Every sender
uses `send` below — ``background/plugin.py``'s ``notify`` tool, the Claude
Code permission hook, and this module's `notice` for a systemd timer with no
model in the loop to decide whether to speak; ``machine/policy/omp_hook.js``
restates it in JavaScript.

T12 (2026-09-21): ``machine/sync/git_sync.py`` printed "surface: 25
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

import contextlib
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402 — stdlib: git_sync imports this before the engine is pulled
from machine.name import NAME  # noqa: E402

APP_NAME = NAME
SURFACE_URL = pronis_env("PRONIS_SURFACE_URL") or "ws://127.0.0.1:18700"
#: This composition's own principal, with the pre-migration shared file behind it.
TOKEN_FILES = (
    pronis_home("config") / "tokens" / "gateway",
    pronis_home("config") / "token",
)
#: freedesktop's urgency names, as the surface's `notification` frame numbers them.
URGENCY = {"low": 0, "normal": 1, "critical": 2}
#: Per-box, not synced — the same shape as every other per-box state file
#: under this prefix (background/plugin.py's SESSION_DIR, senses' queue).
STATE_FILE = Path(pronis_env("PRONIS_NOTICE_STATE") or "~/.local/state/pronis/notices.json").expanduser()
#: A stuck condition repeats at most this often: often enough that six days of
#: silence (T12) cannot happen again, rare enough that a laptop asleep
#: overnight does not toast on every tick.
ESCALATE_S = 6 * 3600.0


@contextlib.contextmanager
def surface_socket(*, token_files: tuple[Path, ...] = TOKEN_FILES, url: str = SURFACE_URL):
    """An open socket to surface, authenticated as this composition's own
    principal, with the snapshot every accepted caller is sent first already
    read. Raises when there is no token or no surface to take it: a refused
    token gets a close instead of a snapshot, which raises here."""
    from websockets.sync.client import connect

    token = next((f.read_text().strip() for f in token_files if f.is_file()), None)
    if token is None:
        raise OSError("no gateway token on this box")
    # max_queue=None: the snapshot is followed by the whole Activity feed (80-odd frames).
    # Past the default 16 unread, the client stops reading the socket, never sees the
    # surface's close reply, and every sender waited out the 10 s close timeout.
    with connect(url, additional_headers={"x-pronis-token": token}, open_timeout=3,
                 max_queue=None) as ws:
        ws.recv(timeout=3)
        yield ws


def to_surface(
    title: str, body: str, urgency: str = "normal", *, app_name: str = APP_NAME,
    token_files: tuple[Path, ...] = TOKEN_FILES, url: str = SURFACE_URL, quiet: bool = False,
    key: str = "", ref: str = "",
) -> None:
    """One ``notify`` message on surface's socket. Raises when there is no
    token or no surface to take it, which `send` answers with the fallback.
    ``key`` is `notice`'s: it names the job to the Claude the cockpit opens on
    a double-click of a notice that leads nowhere else. ``ref`` is the sender's
    own name for it, which `done` later marks read."""
    with surface_socket(token_files=token_files, url=url) as ws:
        ws.send(json.dumps({
            "type": "notify", "summary": title, "body": body,
            "urgency": URGENCY.get(urgency, 1), "app_name": app_name, "quiet": quiet,
            **({"key": key} if key else {}), **({"ref": ref} if ref else {}),
        }))


def done(ref: str, *, token_files: tuple[Path, ...] = TOKEN_FILES, url: str = SURFACE_URL) -> None:
    """The notice this principal sent with ``ref`` is handled: its Activity row
    dims as if clicked. Raises like `to_surface`; there is no desktop fallback,
    since a ``notify-send`` popup cannot be taken back."""
    with surface_socket(token_files=token_files, url=url) as ws:
        ws.send(json.dumps({"type": "notify.done", "ref": ref}))


def send(
    title: str, body: str, urgency: str = "normal", *, app_name: str = APP_NAME,
    token_files: tuple[Path, ...] = TOKEN_FILES, quiet: bool = False, key: str = "", ref: str = "",
) -> None:
    """One notice on the avatar, through the surface's socket; the desktop's
    ``notify-send`` only when the surface cannot be reached, so a notice is
    never shown twice and never lost to a stopped surface. The fallback is
    never wrapped in try/except here: `notice` below is what swallows the
    failure, so a caller testing `send` directly sees a real error.

    `quiet` leaves the notice at its Activity row, with no toast; with the
    surface down it is dropped rather than popped on the desktop."""
    try:
        to_surface(title, body, urgency, app_name=app_name, token_files=token_files, quiet=quiet,
                   key=key, ref=ref)
        return
    except Exception:  # noqa: BLE001 - no token, no surface, no websockets: fall back
        if quiet:
            return
    subprocess.run(
        ["notify-send", f"--app-name={app_name}", f"--urgency={urgency}", title, body],
        check=True,
        capture_output=True,
        timeout=10,
    )


def report(line: str) -> None:
    """One line a background job writes about the work it finished, which
    ``background/runner.py`` sends as a quiet Activity row once the job exits
    cleanly (``PRONIS_JOB_REPORT``). Nothing when the job runs by hand. Only jobs
    whose work the owner reads (a model wrote something) call this; routine
    housekeeping stays silent."""
    path = pronis_env("PRONIS_JOB_REPORT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def _load(state_file: Path) -> dict:
    """A missing file is no history. An unparseable one is set aside as
    `<name>.corrupt` and logged, then read as empty: the state is only alert
    bookkeeping, but the bytes are kept so a torn write is never silent."""
    try:
        raw = state_file.read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        state = json.loads(raw)
        if isinstance(state, dict):
            return state
    except json.JSONDecodeError:
        pass
    aside = state_file.with_name(state_file.name + ".corrupt")
    aside.write_text(raw, encoding="utf-8")
    print(f"{state_file} is not a JSON object; kept as {aside}, starting fresh", file=sys.stderr)
    return {}


def _save(state_file: Path, state: dict) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=state_file.parent, prefix=state_file.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(state, indent=2, sort_keys=True))
        os.replace(tmp, state_file)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def _locked(state_file: Path):
    """Exclusive lock across the read-modify-write: git_sync and bridges_update
    both call `notice`, and a lost update drops a key's `last_notified`.
    Locks a sidecar, since `os.replace` swaps the state file's inode."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    with open(state_file.with_name(state_file.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def notice(
    key: str,
    title: str,
    body: str,
    *,
    urgency: str = "normal",
    state_file: Path = STATE_FILE,
    escalate_s: float = ESCALATE_S,
    grace_s: float = 0.0,
    now: float | None = None,
    send: Callable[..., None] = send,
) -> bool:
    """A condition the user must see, identified by ``key``. Notifies the
    first time ``key`` is reported and again every ``escalate_s`` while it
    keeps being reported; a tick that does not call this for a key it
    reported before is that condition resolving (see `clear_resolved`).
    ``grace_s`` holds the first notice back until ``key`` has been reported
    for that long, for a condition that usually clears by itself (a sleeping
    server, a push racing another box): heard only if it outlasts the grace.
    Returns whether a notification actually went out. Never raises: a
    notification that fails to land must not take the caller's sync loop
    down with it.
    """
    now = time.time() if now is None else now
    with _locked(state_file):
        state = _load(state_file)
        seen = state.get(key)
        first_seen = seen["first_seen"] if seen else now
        last_notified = seen.get("last_notified") if seen else None
        if now - first_seen < grace_s:
            due = False
        else:
            due = last_notified is None or now - last_notified >= escalate_s
        if due:
            try:
                send(title, body, urgency, key=key)
            except Exception:
                return False
        state[key] = {
            "first_seen": first_seen,
            "last_notified": now if due else last_notified,
            "last_seen": now,
        }
        _save(state_file, state)
    return due


def first_seen(key: str) -> float | None:
    """When the condition `key` names was first reported, None while it is not standing."""
    return _load(STATE_FILE).get(key, {}).get("first_seen")


def clear_resolved(active_keys: set[str], *, prefix: str, state_file: Path = STATE_FILE) -> None:
    """Drop this job's own keys that were not reported this run: the
    condition resolved, so its next occurrence is treated as new rather than
    silently still-escalating from whenever it first happened. Scoped by
    ``prefix`` so one job's housekeeping never prunes another job's keys out
    of the shared state file.
    """
    with _locked(state_file):
        state = _load(state_file)
        pruned = {k: v for k, v in state.items() if not k.startswith(prefix) or k in active_keys}
        if pruned != state:
            _save(state_file, pruned)


def main(argv: list[str] | None = None) -> int:
    """One notice from a program that cannot import this module (senses, with its own
    interpreter and its own count of when to remind). Exit 1 when it went nowhere."""
    import argparse

    parser = argparse.ArgumentParser(description="Send one notice to the screen.")
    parser.add_argument("--title", required=True)
    parser.add_argument("--body", default="")
    parser.add_argument("--urgency", choices=list(URGENCY), default="normal")
    parser.add_argument("--key", default="", help="names the job to the Claude a double-click opens")
    parser.add_argument("--ref", default="", help="a later notice with the same ref takes its row")
    parser.add_argument("--quiet", action="store_true", help="an Activity row only, no popup")
    args = parser.parse_args(argv)
    try:
        send(args.title, args.body, args.urgency, key=args.key, ref=args.ref, quiet=args.quiet)
    except Exception as exc:  # noqa: BLE001 - whatever stopped it, the caller tries again later
        print(f"notice not sent: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
