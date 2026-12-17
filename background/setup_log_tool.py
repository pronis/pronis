"""The `setup_log` tool: what the last setup runs and sync passes printed, for a chat that asks why
setup warned or why an update did not land.

Read-only, and limited to their own journal lines (`machine/install/setup_log.py`). Owner only: the
messages addon's `jarvis_live.TRUSTED_TOOLS` never lists it.
"""

from __future__ import annotations

import subprocess
from typing import Any, Callable

from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

from machine.install import setup_log

#: Lines handed to the model: a full run is about 350, its end holds the warnings.
MAX_LINES = 400


@ToolRegistry.register("setup_log")
class SetupLogTool(BaseTool):
    """The output of the last setup (install.sh) runs and sync passes on this computer."""

    tool_id = "setup_log"
    group = "This computer"

    def __init__(self, *, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
        self._run = run

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="setup_log",
            description=(
                "Read back what an earlier setup run or sync printed on this computer. It changes"
                " nothing and starts nothing. `log` is \"setup\" (the default) for setup: Run setup"
                " on the setup card, install.sh, or the run an update starts by itself (\"why did setup"
                " warn\", \"did the install work\"). `log` is \"sync\" for the timer's sync passes: what"
                " they updated, restarted or held back, and why (\"why was the restart deferred\")."
                " To sync now call `git_sync`; for how things are now call `system_status`. Home"
                " paths show as ~ and anything like a secret as [redacted]."
            ),
            parameters={"type": "object", "properties": {
                "log": {"type": "string", "enum": ["setup", "sync"],
                        "description": "Which log. Default setup."},
                "runs": {"type": "integer", "minimum": 1, "maximum": setup_log.MAX_RUNS,
                         "description": "How many of the last runs. Default 1."},
            }},
            category="system",
            timeout_seconds=70,
        )

    def execute(self, **params: Any) -> ToolResult:
        log = params.get("log") or "setup"
        if log not in setup_log.LOGS:
            return ToolResult(tool_name="setup_log", success=False, content='`log` must be "setup" or "sync".')
        try:
            count = int(params.get("runs") or 1)
        except (TypeError, ValueError):
            count = 1
        try:
            found = setup_log.runs(count, log, run=self._run)
        except (OSError, subprocess.TimeoutExpired) as err:
            return ToolResult(tool_name="setup_log", success=False, content=f"the system log could not be read: {err}")
        if not found:
            return ToolResult(tool_name="setup_log", success=True, content=(
                "No setup run is in the system log. Older runs may have been cleared from it." if log == "setup" else
                "None of the sync passes still in the system log changed, restarted or held back anything."))
        # Each run keeps its header and its end, where the warnings and the summary are.
        share = MAX_LINES // len(found)
        out = []
        for r in found:
            out.append(f"== {log} run started {r['started']}")
            if len(r["lines"]) > share:
                out.append(f"(its first {len(r['lines']) - share} lines left out)")
            out += r["lines"][-share:]
        return ToolResult(tool_name="setup_log", success=True, content="\n".join(out))
