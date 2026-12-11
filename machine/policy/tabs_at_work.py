"""Which cockpit tabs are at work, read from the state `pane_state.sh` records on each pane.

The coding lane's gate (`background/runner.py`'s `coding_sessions`) counts the agents at work, and
setup's terminal switch (`machine/install/rename_runtime.py`, plan F5) waits until none is. Stdlib
only: the switch runs on the system python3. hai-surface's `terminal.effective_state` and
`has_subagents` read the same, restated here because neither caller carries that package.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from machine.pronis_env import home as pronis_home

#: surface's tmux server for the cockpit's tabs (`terminal.TMUX_SOCKET`), and `hai`, the socket an
#: older surface used until setup's switch (`OLD_SOCKETS`, plan F5, D.196; read until R7).
SOCKETS = ("cockpit", "hai")
#: `terminal.STALE_WORKING_S`: a pane the hooks call `working` that drew nothing
#: for this long is a hook that never ran, not an agent at work.
FRESH_S = 20.0
#: `terminal.SUBAGENT_DIR` / `SUBAGENT_MAX_S`, written by `pane_state.sh`.
SUBAGENT_MAX_S = 4 * 3600.0


def at_work(
    *,
    now: float | None = None,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    subagents: Path | None = None,
    every_tab: bool = False,
) -> list[str] | None:
    """The panes at work: an agent mid-turn, or one whose subagents still run after its turn ended.

    `every_tab` also counts an agent waiting on a question (its turn is not over) and any tab without
    an agent that drew in the last `FRESH_S` (a build, a server starting). No tmux, or no server
    running, is no pane; a tmux that does not answer is None, which callers read as "cannot tell".
    """
    lines: list[str] = []
    for socket in SOCKETS:
        try:
            result = run(
                ["tmux", "-L", socket, "list-panes", "-a", "-F",
                 "#{pane_id}\t#{pane_dead}\t#{window_activity}\t#{@hai_state}"],
                capture_output=True, text=True, timeout=5,
            )
        except FileNotFoundError:
            return []
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode == 0:  # else "no server running": nothing is open there
            lines += result.stdout.splitlines()
    clock = time.time() if now is None else now
    root = subagents or pronis_home("state") / "subagents"
    out = []
    for line in lines:
        pane, dead, activity, state = (line.split("\t") + [""] * 4)[:4]
        if dead == "1":
            continue
        try:
            fresh = clock - float(activity) <= FRESH_S
        except ValueError:
            fresh = False
        if not state:
            if every_tab and fresh:
                out.append(pane)
            continue
        try:
            helpers = any(clock - f.stat().st_mtime <= SUBAGENT_MAX_S for f in (root / pane).iterdir())
        except OSError:
            helpers = False
        if (state == "working" and fresh) or helpers or (every_tab and state == "waiting"):
            out.append(pane)
    return out
