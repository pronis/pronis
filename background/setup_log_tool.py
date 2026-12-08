"""The `setup_log` tool: what the last setup runs printed, for a chat that asks why setup warned.

Read-only, and limited to setup's own journal lines (`machine/install/setup_log.py`).
"""

from __future__ import annotations

import subprocess
from typing import Any, Callable

from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

from machine.install import setup_log

#: Lines handed to the model: a full run is about 300, its end holds the warnings.
MAX_LINES = 400


@ToolRegistry.register("setup_log")
class SetupLogTool(BaseTool):
    """The output of the last setup (install.sh) runs on this computer."""

    tool_id = "setup_log"

    def __init__(self, *, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
        self._run = run

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="setup_log",
            description=(
                "What setup (Run setup on the setup card, or install.sh) printed on this computer,"
                " run by run. Call it for \"what did setup say\", \"why did setup warn\", \"did the"
                " install work\". `runs` is how many of the last runs, 1 by default. Home paths"
                " show as ~ and tokens as [redacted]. It reads nothing else from the system log."
            ),
            parameters={"type": "object", "properties": {
                "runs": {"type": "integer", "minimum": 1, "maximum": setup_log.MAX_RUNS,
                         "description": "How many of the last setup runs. Default 1."},
            }},
            category="system",
            timeout_seconds=30,
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            count = int(params.get("runs") or 1)
        except (TypeError, ValueError):
            count = 1
        try:
            found = setup_log.runs(count, run=self._run)
        except (OSError, subprocess.TimeoutExpired) as err:
            return ToolResult(tool_name="setup_log", success=False, content=f"the system log could not be read: {err}")
        if not found:
            return ToolResult(tool_name="setup_log", success=True, content="No setup run is in the system log.")
        # Each run keeps its header and its end, where the warnings and the summary are.
        share = MAX_LINES // len(found)
        out = []
        for r in found:
            out.append(f"== setup run started {r['started']}")
            if len(r["lines"]) > share:
                out.append(f"(its first {len(r['lines']) - share} lines left out)")
            out += r["lines"][-share:]
        return ToolResult(tool_name="setup_log", success=True, content="\n".join(out))
