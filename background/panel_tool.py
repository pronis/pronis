"""`panel_new`: Talk adds a panel to the owner's cockpit, built by the coding lane and checked by code.

One call, approved by the owner like every coding run: `machine/addons/new.py` starts a box-local addon
(its folder beside the repos, its own git repo, a row in `catalogue.local.toml`), the lane
(`plugin.run_plan`, one level) writes the panel's Python in a worktree of that repo with the
`cockpit-panel` skill in its prompt, and surface's `cockpit/panelcheck.py` decides: a panel that passes
is merged into the addon's `main`, one that fails stays on the lane's branch and the report says why.
Enabling the addon and restarting the surface service stay the owner's (the Addons panel), so nothing new
runs in the cockpit until he chooses it. Docs: `docs/addons.md` ("A box-local panel").
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import threading
import tomllib
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from openjarvis.agents import turn_stop
from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

from machine.name import NAME

from . import coder

NEW_PY = coder.REPO / "machine/addons/new.py"
SURFACE = coder.REPO / "surface"
SKILL = "cockpit-panel"
#: The headings the cockpit's add-panel picker lists (surface `cockpit/edit.js` CATEGORIES).
CATEGORIES = ("Your day", "Ask the box", "Coding agents", "Trust and spend", "Memory and input", "Background", "System")
#: What every panel level tells the agent about where it runs and what happens after it stops.
SANDBOX = """`surface` is not in your sandbox, so `{module}.py` cannot be imported or run here, and the panel
check is not here either: do not look for them. Write the file, read it over once against the skill, and
stop. After you stop, the lane opens the panel in a headless browser, reloads it and presses each button;
if that finds a fault, you are run again and shown it. The lane commits your work."""
LEVEL = """This repository is a """ + NAME + """ cockpit panel, `{id}`, started by new.py and not written yet.
Edit `{module}.py` so the panel shows what the owner asked for:

{shows}

Follow the cockpit-panel skill for the function, the components and buttons. Change only `{module}.py`
(and `addon.toml`'s description, to one sentence saying what the panel shows). """ + SANDBOX
CHANGE = """This repository is a """ + NAME + """ cockpit panel, `{id}`, already written and possibly turned on in
the owner's cockpit. Change `{module}.py` as this level asks, keeping what it does not mention working,
and following the cockpit-panel skill for the function, the components and buttons. """ + SANDBOX + """

The change asked for:
{task}"""


def level(aid: str, shows: str) -> str:
    """The one level the lane runs for a new panel: `panel_new`'s, and the eval's."""
    return LEVEL.format(id=aid, module=aid.replace("-", "_"), shows=shows.strip())


def panel_folder(cwd: Path) -> str | None:
    """The id of the box-local panel addon whose repository holds `cwd`, or None. Only the box's own
    catalogue counts (a shared addon's repo is never merged into by the lane), and only an addon whose
    `addon.toml` has a grid panel, which is what panelcheck can judge."""
    addons = _new_py().addons
    if addons.pronis_env("PRONIS_ADDONS_CATALOGUE"):
        return None  # a full replacement catalogue: this box reads no local rows, so has no local panel
    local = addons.local_catalogue_path()
    try:
        top = Path(coder.git(cwd, "rev-parse", "--show-toplevel").strip()).resolve()
        rows = addons._read_catalogue(local) if local.is_file() else {}
        manifest = tomllib.loads((top / "addon.toml").read_text(encoding="utf-8"))
    except (coder.CoderError, OSError, tomllib.TOMLDecodeError, addons.ManifestError):
        return None
    for aid, row in rows.items():
        if top == (addons.repos_root() / row["dir"]).resolve():
            panels = manifest.get("panels", [])
            grid = isinstance(panels, list) and any(isinstance(p, dict) and p.get("place", "grid") == "grid"
                                                    for p in panels)
            return aid if grid else None
    return None


def changing(cwd: Path, levels: list[str]) -> tuple[list[str], dict[str, Any]]:
    """A `code` run in a box-local panel's folder lands as `panel_new`'s first version does: each level
    framed with the panel's sandbox facts, the skill, the confined check with its reruns, and a merge only
    when the check passes. Anywhere else, the levels and no extra arguments."""
    aid = panel_folder(cwd)
    if aid is None:
        return levels, {}
    module = aid.replace("-", "_")
    skill = coder.skill_catalogue().get(SKILL)
    return ([CHANGE.format(id=aid, module=module, task=lv.strip()) for lv in levels],
            {**({"skill": skill} if skill else {}), "land": land, "check": confined_check,
             "tries": coder.load_catalogue().check_tries})


def _new_py():
    spec = importlib.util.spec_from_file_location("pronis_addons_new", NEW_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_mounts() -> list[Path]:
    """What panelcheck reads, bound read-only in its sandbox: surface and the composition root it reads
    files from (a worktree's root links into the live one), surface's Python, and Playwright's Chrome."""
    surface = SURFACE.resolve()
    root = SURFACE.parent
    # In a worktree the check execs by this root's path, not the live root surface resolves into: bind both.
    found = {surface, root, surface.parent, Path.home() / ".cache/ms-playwright"}
    found |= {p.resolve() for p in root.iterdir() if p.is_symlink() and not p.resolve().is_relative_to(root)}
    if base := coder._venv_base(surface):
        found.add(Path(base))
    return sorted(p for p in found if p.exists())


def _start_of(folder: Path) -> str:
    """The commit the run's branch was cut from: its reflog's first entry (`git worktree add -b`), which
    stays right when the addon checkout is on another branch or its `main` moves; else the merge base."""
    branch = coder.git(folder, "symbolic-ref", "-q", "--short", "HEAD").strip()
    created = coder.git(folder, "reflog", "show", "--format=%H", f"refs/heads/{branch}").split() if branch else []
    return created[-1] if created else coder.git(folder, "merge-base", "HEAD", "main").strip()


def _names(found: list[str]) -> str:
    return ", ".join(found[:20]) + (f" and {len(found) - 20} more" if len(found) > 20 else "")


def _unlock(folder: Path) -> None:
    """Make `folder` and every folder under it enterable and writable, so it can be removed."""
    folder.chmod(0o700)
    for entry in os.scandir(folder):
        if entry.is_dir(follow_symlinks=False):
            _unlock(Path(entry.path))


def _reopen(folder: Path) -> None:
    """Give back owner access to `folder` and every folder under it that the check locked (a mode with no
    read, write or enter for the owner), `.git` aside, so git can list them and what they hold is put back."""
    full = os.R_OK | os.W_OK | os.X_OK
    try:
        if not os.access(folder, full):
            folder.chmod(0o700)
        entries = list(os.scandir(folder))
    except OSError:
        return  # reported by what then cannot be read
    for entry in entries:
        if entry.name != ".git" and entry.is_dir(follow_symlinks=False):
            _reopen(Path(entry.path))


def _remove(folder: Path, name: str) -> None:
    """Remove `name` (a file or, for a nested repository, a folder) that the check wrote in `folder`, even
    inside folders it made read-only or unreadable, then the folders it leaves empty up to `folder`."""
    target = folder / name
    for parent in reversed(target.relative_to(folder).parents[:-1]):
        if not os.access(folder / parent, os.W_OK | os.X_OK):
            (folder / parent).chmod(0o700)  # one the check locked; a folder of the agent's keeps its mode
    if target.is_dir() and not target.is_symlink():
        _unlock(target)
        shutil.rmtree(target)
    else:
        target.unlink(missing_ok=True)
    for parent in target.relative_to(folder).parents[:-1]:
        try:
            (folder / parent).rmdir()
        except OSError:
            break  # not empty: something tracked or kept is in it


def _untracked(folder: Path) -> set[str]:
    try:
        out = coder.git(folder, "status", "--porcelain", "-z", "-uall").split("\0")
    except coder.CoderError:
        return set()  # not a repository: nothing to tell apart
    return {entry[3:] for entry in out if entry.startswith("?? ")}


def _edited(folder: Path) -> set[str]:
    """Tracked files whose content in `folder` differs from its last commit."""
    try:
        return set(filter(None, coder.git(folder, "diff", "--name-only", "-z", "HEAD").split("\0")))
    except coder.CoderError:
        return set()


def confined_check(folder: Path) -> coder.CheckResult:
    """surface's panelcheck.py on `folder`, in the sandbox every check of agent-written code gets: it
    imports the panel, so it runs with no network, no token and only `folder` writable. First, the files
    the run may change (`land` refuses the rest), so an agent that strayed is told and run again; after,
    the files opening the panel wrote beside its code, which are removed and make the check fail."""
    aid = ""
    try:
        base = _start_of(folder)
        aid = tomllib.loads(coder.git(folder, "show", f"{base}:addon.toml")).get("id", "")
        outside = _outside_the_panel(folder, base, f"{aid.replace('-', '_')}.py") if aid else []
    except (coder.CoderError, tomllib.TOMLDecodeError):
        outside = []  # not a panel repo new.py started; `land` still guards the merge
    if outside:
        return coder.CheckResult(False, 1, f"You changed files other than the panel's module: {_names(outside)}."
                                 " Undo those changes (delete files you added); only the module, and the"
                                 " description line in addon.toml, may change.")
    before, edited, present = _untracked(folder), _edited(folder), set(os.listdir(folder))
    done = coder.run_check([str(SURFACE / ".venv/bin/python"), str(SURFACE / "cockpit/panelcheck.py"), "."], folder,
                           mounts=check_mounts(),
                           # Chrome is found under HOME's Playwright cache; bytecode would land in the panel's repo.
                           env={"HOME": str(Path.home()), "PYTHONDONTWRITEBYTECODE": "1"})
    # A tracked file the check rewrote goes back to what the agent left first (a rewritten .gitignore would
    # hide what it wrote beside it); the panel's own files the check itself judged are not second-guessed.
    _reopen(folder)
    stuck = []
    if rewrote := sorted(_edited(folder) - edited - {"addon.toml", f"{aid.replace('-', '_')}.py"}):
        try:
            coder.git(folder, "checkout", "-q", "HEAD", "--", *rewrote)
        except coder.CoderError:
            stuck += rewrote
    wrote = sorted(_untracked(folder) - before)
    # Git lists nothing inside a folder it cannot read: a new entry at the top is caught here as well.
    listed = {Path(name).parts[0] for name in wrote}
    try:
        wrote += sorted(set(os.listdir(folder)) - present - listed)
    except OSError as exc:
        stuck.append(f"{folder.name} ({exc.strerror})")
    for name in wrote:
        try:
            _remove(folder, name)
        except OSError:
            stuck.append(name)
    wrote = rewrote + wrote
    if wrote:
        left = f" Could not put back: {_names(stuck)}; remove them yourself." if stuck else ""
        return coder.CheckResult(False, done.exit_code or 1, f"{done.tail}\nOpening the panel wrote {_names(wrote)}"
                                 f" beside its code (put back now).{left} Once turned on, the panel runs inside surface,"
                                 " where those paths are not its folder: keep what it must remember under"
                                 " state_dir(\"<id>\"), never a path relative to the current folder.")
    return done


def panelcheck(folder: Path) -> tuple[bool, str]:
    """`confined_check`: passed, and its lines (the faults, or `<id>: ok`)."""
    done = confined_check(folder)
    return done.ok, done.tail.strip()[-1500:]


def _outside_the_panel(path: Path, base: str, module: str) -> list[str]:
    """What the work at `path` changed since `base` besides the panel's module and `addon.toml`'s description:
    the code that would run in the cockpit once enabled is the module the check judged, nothing beside it."""
    status, changed = iter(coder.git(path, "status", "--porcelain", "-z", "-uall").split("\0")), set()
    for entry in status:  # -z: names as they are, unquoted; a rename or copy is followed by its old name
        if entry:
            changed.add(entry[3:])
            if entry[0] in "RC":
                changed.add(next(status, ""))
    changed |= set(filter(None, coder.git(path, "diff", "--name-only", "-z", base, "HEAD").split("\0")))
    found = sorted(changed - {module, "addon.toml"})
    if "addon.toml" in changed:
        try:
            before = tomllib.loads(coder.git(path, "show", f"{base}:addon.toml"))
            after = tomllib.loads((path / "addon.toml").read_text(encoding="utf-8"))
        except (coder.CoderError, OSError, tomllib.TOMLDecodeError) as exc:
            return [*found, f"addon.toml (unreadable: {exc})"]
        before.pop("description", None)
        after.pop("description", None)
        if before != after:
            found.append("addon.toml (beyond its description)")
    return found


def land(wt: coder.Worktree, check: Callable[[Path], tuple[bool, str]] = panelcheck,
         result: coder.LaneResult | None = None) -> Callable[[str | None], str]:
    """Check the lane's work in its worktree, before it is removed; the step that runs after removal merges
    a passing branch into the addon's `main`. Returns that step, which reports what it did. Merged only when
    the run ended on its own, it changed nothing but the panel's module (and its description), the check
    passes, and the addon's own checkout is on a clean `main` the branch fast-forwards."""
    module = f"{wt.top.name.replace('-', '_')}.py"
    root = coder.git(wt.path, "rev-list", "--max-parents=0", "HEAD").split()[0]
    if result is not None and result.reason:
        passed, lines = False, f"The run did not finish ({result.reason}), so its work is not merged."
    elif outside := _outside_the_panel(wt.path, wt.base, module):
        passed, lines = False, f"The run changed files other than the panel, so it is not merged: {_names(outside)}."
    else:
        passed, lines = check(wt.path)
        if passed and (outside := _outside_the_panel(wt.path, wt.base, module)):
            # Whatever the check itself left behind is not merged unseen.
            passed, lines = False, f"Opening the panel wrote files beside it, so it is not merged: {_names(outside)}."
    if passed and not coder.git(wt.path, "diff", root, "--", module).strip():
        # new.py's scaffold passes the check on its own; a panel nobody wrote is not the one asked for.
        passed, lines = False, f"{module} is still the panel new.py started: the lane never wrote it."
    if passed and coder.git(wt.path, "status", "--porcelain").strip():
        # The agent left its last edit uncommitted; what passed the check is what lands.
        coder.git(wt.path, "add", "-A")
        coder.git(wt.path, "-c", f"user.name={NAME}", "-c", "user.email=pronis@localhost",
                  "commit", "-q", "-m", "panel: the lane's last edit, which passed panelcheck")

    def after(branch: str | None) -> str:
        if not passed:
            kept = f" Its work is on branch {branch}." if branch else ""
            return f"\n\nThe panel check failed, so nothing was merged:{kept}\n{lines}"
        if not branch:
            return "\n\nThe panel check passed, but the lane changed nothing, so there was nothing to merge."
        on = coder.git(wt.top, "branch", "--show-current").strip()
        why = (f"its checkout is on {on or 'a detached HEAD'}, not main" if on != "main"
               else "its checkout has changes not committed" if coder.git(wt.top, "status", "--porcelain").strip()
               else "")
        if not why:
            try:
                coder.git(wt.top, "merge", "-q", "--ff-only", branch)
            except coder.CoderError:
                why = "main moved while the run went (a commit there since it started)"
        if why:
            return (f"\n\nThe panel check passed, but the panel was not merged into {wt.top}: {why}. Its work is on"
                    f" branch {branch}; merge it there yourself, or ask for the change again.")
        coder.git(wt.top, "branch", "-q", "-D", branch)
        return (f"\n\nThe panel check passed ({lines.splitlines()[-1] if lines else 'ok'}), and the panel is"
                f" merged into {wt.top}. Turn it on in the Addons panel if it is off, then restart {NAME} surface"
                " to load it.")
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
        if not (SURFACE / "cockpit/panelcheck.py").is_file() or not (SURFACE / ".venv/bin/python").exists():
            # The check decides what is merged; a surface without it would fail every attempt.
            return "this box's surface has no panel check yet (cockpit/panelcheck.py and its .venv): update first"
        if coder.skill_catalogue().get(SKILL) is None:
            # The skill is what a local model writes the panel from; without it the run is wasted.
            return f"the {SKILL} skill is not installed on this box (memoryfield)"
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
        task = level(aid, str(params["shows"]))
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
                (self._run or plugin.run_plan)([task], folder, runner=runner, notify=report, skill=skill, land=land,
                                               check=confined_check, tries=coder.load_catalogue().check_tries)
            finally:
                plugin._running.release()

        threading.Thread(target=lane, name="pronis-panel", daemon=True).start()
        return ToolResult(
            tool_name=self.tool_id,
            content=(f"Started the panel {aid} in {folder}: a coding run writes it now and a check in a headless"
                     " cockpit decides whether it is merged. Its report is added to this talk when it ends,"
                     " in minutes; do not wait for it or guess what it will say. The owner then turns it on"
                     f" in the Addons panel and restarts {NAME} surface. {json.dumps(made['files'])}"),
            success=True,
        )
