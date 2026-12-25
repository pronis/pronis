"""`panel_new`: Talk adds a panel to the owner's cockpit, built by the coding lane and checked by code.

One call, approved by the owner like every coding run: `machine/addons/new.py` starts a box-local addon
(its folder beside the repos, its own git repo, a row in `catalogue.local.toml`), the lane
(`plugin.run_plan`, one level) writes the panel's Python in a worktree of that repo with the
`cockpit-panel` skill in its prompt, and surface's `cockpit/panelcheck.py` decides: a panel that passes
is merged into the addon's `main`, one that fails stays on the lane's branch and the report says why.
Enabling the addon and restarting Pronis surface stay the owner's (the Addons panel), so nothing new
runs in the cockpit until he chooses it. Docs: `docs/addons.md` ("A box-local panel").
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from openjarvis.agents import turn_stop
from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

from . import coder

NEW_PY = coder.REPO / "machine/addons/new.py"
SURFACE = coder.REPO / "surface"
SKILL = "cockpit-panel"
#: The headings the cockpit's add-panel picker lists (surface `cockpit/edit.js` CATEGORIES).
CATEGORIES = ("Your day", "Ask the box", "Coding agents", "Trust and spend", "Memory and input", "Background", "System")
#: How long panelcheck.py may take on one panel: a headless Chrome, two loads and every button.
CHECK_TIMEOUT_S = 240

LEVEL = """This repository is a Pronis cockpit panel, `{id}`, started by new.py and not written yet.
Edit `{module}.py` so the panel shows what the owner asked for:

{shows}

Follow the cockpit-panel skill for the function, the components and buttons. Change only `{module}.py`
(and `addon.toml`'s description, to one sentence saying what the panel shows). Done when
`{python} {check} .` prints `{id}: ok`; run it, fix what it reports, run it again. Then commit."""


def _new_py():
    spec = importlib.util.spec_from_file_location("pronis_addons_new", NEW_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def panelcheck(folder: Path) -> tuple[bool, str]:
    """surface's panelcheck.py on `folder`: passed, and its lines (the faults, or `<id>: ok`)."""
    python = SURFACE / ".venv/bin/python"
    try:
        done = subprocess.run([str(python), str(SURFACE / "cockpit/panelcheck.py"), str(folder)],
                              capture_output=True, text=True, timeout=CHECK_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"the panel check could not run: {exc}"
    return done.returncode == 0, (done.stdout + done.stderr).strip()[-1500:]


def land(wt: coder.Worktree, check: Callable[[Path], tuple[bool, str]] = panelcheck) -> Callable[[str | None], str]:
    """Check the lane's work in its worktree, before it is removed; the step that runs after removal merges
    a passing branch into the addon's `main`. Returns that step, which reports what it did."""
    passed, lines = check(wt.path)
    if passed and coder.git(wt.path, "status", "--porcelain").strip():
        # The agent left its last edit uncommitted; what passed the check is what lands.
        coder.git(wt.path, "add", "-A")
        coder.git(wt.path, "-c", "user.name=Pronis", "-c", "user.email=pronis@localhost",
                  "commit", "-q", "-m", "panel: the lane's last edit, which passed panelcheck")

    def after(branch: str | None) -> str:
        if not passed:
            kept = f" Its work is on branch {branch}." if branch else ""
            return f"\n\nThe panel check failed, so nothing was merged:{kept}\n{lines}"
        if not branch:
            return "\n\nThe panel check passed on the panel as new.py wrote it: the lane changed nothing."
        coder.git(wt.top, "merge", "-q", "--ff-only", branch)
        coder.git(wt.top, "branch", "-q", "-D", branch)
        return (f"\n\nThe panel check passed ({lines.splitlines()[-1] if lines else 'ok'}), and the panel is"
                f" merged into {wt.top}. Turn it on in the Addons panel, then restart Pronis surface.")
    return after


@ToolRegistry.register("panel_new")
class PanelNewTool(BaseTool):
    """Start a new cockpit panel for the owner: a box-local addon the coding lane writes."""

    tool_id = "panel_new"
    group = "Coding"

    def __init__(self, *, run: Callable[..., None] | None = None, new: Callable[..., dict] | None = None) -> None:
        self._run = run
        self._new = new

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="panel_new",
            description=(
                "Add a new panel to the owner's cockpit page that shows something or offers buttons"
                " (\"a panel with my disk space\", \"a counter I can press\"). It starts a box-local addon,"
                " a coding agent writes the panel, and code checks it in a headless cockpit; a panel that"
                " passes is ready to turn on in the Addons panel. The owner approves the start. Returns at"
                " once; the result is announced in minutes. Not for changing an existing panel: use `code`."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "A short name for the panel: lowercase letters,"
                           " digits and dashes, like disk-space. It must not exist yet."},
                    "title": {"type": "string", "description": "The panel's heading, like Disk space."},
                    "category": {"type": "string", "enum": list(CATEGORIES),
                                 "description": "Where the add-panel picker lists it; System when unsure."},
                    "shows": {"type": "string", "description": "What the panel shows and what each button"
                              " does, in the owner's words, with any number or limit he gave."},
                },
                "required": ["id", "title", "shows"],
            },
            category="system",
            requires_confirmation=True,
        )

    def precheck(self, params: dict[str, Any]) -> str | None:
        """What dooms this call before the owner is asked to approve it (the engine calls it)."""
        new = _new_py().addons
        aid = str(params.get("id") or "")
        if not new.ID.fullmatch(aid):
            return f"{aid!r} is not a panel id: lowercase letters, digits and dashes, like disk-space"
        if aid in new.load_catalogue() or (new.repos_root() / aid).exists():
            return f"{aid} already exists on this box; pick another id, or use `code` to change it"
        if str(params.get("category") or "System") not in CATEGORIES:
            return f"category must be one of {', '.join(CATEGORIES)}"
        if not str(params.get("shows") or "").strip():
            return "say what the panel shows in `shows`"
        return None

    def execute(self, **params: Any) -> ToolResult:
        from . import plugin  # plugin imports this module to register the tool

        if why := self.precheck(params):
            return plugin._fail(self.tool_id, why)
        if not plugin._running.acquire(blocking=False):
            return plugin._fail(self.tool_id, "a coding run is already going; wait for it to announce itself")
        aid, title = str(params["id"]), str(params.get("title") or params["id"]).strip()
        try:
            made = (self._new or _new_py().new)(aid, title, str(params.get("category") or "System"))
        except Exception as exc:  # noqa: BLE001 - new.py refuses with its own errors; the slot goes back
            plugin._running.release()
            return plugin._fail(self.tool_id, f"the panel could not be started: {exc}")
        folder = Path(made["folder"])
        level = LEVEL.format(id=aid, module=aid.replace("-", "_"), shows=str(params["shows"]).strip(),
                             python=SURFACE / ".venv/bin/python", check=SURFACE / "cockpit/panelcheck.py")
        skill = coder.skill_catalogue().get(SKILL)
        runner = plugin.Stoppable()
        turn_stop.on_stop(runner.stop)
        run = uuid.uuid4().hex[:12]
        # The same frames as `code`, so the surface adds the report to the talk that asked.
        plugin.talk_link("code.started", run=run)

        def report(title: str, body: str, urgency: str = "normal") -> None:
            plugin.send(title, body, urgency)
            plugin.talk_link("code.ended", run=run, title=title, body=body)

        def lane() -> None:
            try:
                (self._run or plugin.run_plan)([level], folder, runner=runner, notify=report, skill=skill, land=land)
            finally:
                plugin._running.release()

        threading.Thread(target=lane, name="pronis-panel", daemon=True).start()
        return ToolResult(
            tool_name=self.tool_id,
            content=(f"Started the panel {aid} in {folder}: a coding run writes it now and a check in a headless"
                     " cockpit decides whether it is merged. Its report is added to this talk when it ends,"
                     " in minutes; do not wait for it or guess what it will say. The owner then turns it on"
                     f" in the Addons panel and restarts Pronis surface. {json.dumps(made['files'])}"),
            success=True,
        )
