#!/usr/bin/env python3
"""Is this box installed, or only running? — one JSON object on stdout.

The cockpit's impaired strip answers "what is up right now". This answers the
other question, the one a box mid-build fails at silently: has `install.sh`
actually finished here. It lives beside that script rather than in a sidecar
because it restates the script's own six steps, and `test_setup_state.py` is
what holds the two lists together.

Every check is a file on disk — no process is probed, nothing is started — so
the answer is the same with the whole composition down, which is exactly the
box that needs telling. Stdlib only, so any python3 can run it:

    machine/install/setup_state.py        # {"done": false, "steps": [...]}

What is checked is what the installer leaves behind, in its own order: the
checkouts, their venvs, the per-principal tokens, the twelve units, the engine
config's sections, and the model backend the installer deliberately does not
install (`model-backend.sh`, its seventh step).

A re-run fixes a missing token, a missing unit and a missing venv. It does
**not** edit an engine config that already exists: install.sh prints the lines
to add and changes nothing. So the config row names each absent key as an
option (`engine_config.py` holds the table), and the setup card adds the keys
the owner ticks.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import companions  # noqa: E402
import engine_config  # noqa: E402
import migrate_pronis  # noqa: E402
import rename_box  # noqa: E402
import rename_runtime  # noqa: E402
import rename_folders  # noqa: E402
from machine.addons.addons import switched_off  # noqa: E402
from machine.name import NAME  # noqa: E402
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402 — stdlib: install.sh runs this on python3
from machine.sync import git_sync  # noqa: E402

_ADDONS = Path(__file__).resolve().parents[1] / "addons/addons.py"

#: The composition root: this file's own checkout, the way `install.sh` takes
#: `$ROOT` from its own location rather than from a path written down anywhere.
DEFAULT_ROOT = str(Path(__file__).resolve().parents[2])

#: install.sh's REPO_LIST, engine first. Restated rather than parsed out of the
#: shell; `test_setup_state.py` is what holds the two together.
REPOS = (
    "EvolveJarvis", "context", "surface", "senses",
    "voice", "texting",
)

#: install.sh's PRINCIPALS: one token file per caller under ~/.config/pronis/tokens.
PRINCIPALS = (
    "gateway", "surface", "senses", "scheduler", "doctor",
    "evals", "cockpit", "research", "claude-code", "omp", "jarvis", "phone", "redteam",
)

#: What the button starts: the key of `terminals.toml`'s installer entry.
LAUNCHER = "install"


def read(root: str | None = None) -> dict:
    """Every step's verdict, and whether the box is done.

    `done` is false when any step but the model backend is incomplete. The
    model is a decision and 2.9 GB, and `install.sh` never spends it — so it is
    reported with the command that would, and never holds the banner open.
    """
    here = Path(root or DEFAULT_ROOT).expanduser()
    steps = [
        _names(here),
        _repositories(here),
        _dependencies(here),
        _tokens(),
        _units(here),
        _engine_config(),
        _model(here),
        _shared_memoryfield(here),
        *_addon_steps(here),
        _companions(here),
        _new_addons(here),
        _setup(here),
        _updates(here),
        _restarts(here),
    ]
    return {
        "checked": datetime.now(UTC).isoformat(timespec="seconds"),
        "root": str(here),
        "launcher": LAUNCHER,
        # The card's "Update automatically" tick, as this box has it (git_sync.auto_update).
        "auto_update": git_sync.auto_update(),
        "done": all(s["ok"] for s in steps if s["blocking"]),
        "steps": steps,
    }


def _step(step_id: str, label: str, missing: list[str], detail: str,
          *, blocking: bool = True, fix: str | None = None) -> dict:
    """One row. `missing` empty is the whole definition of ok."""
    return {
        "id": step_id,
        "label": label,
        "ok": not missing,
        "missing": missing,
        "detail": detail,
        "blocking": blocking,
        "fix": fix,
    }


def _setup(root: Path) -> dict:
    """Root commits that changed what install.sh runs since it last finished (git_sync.setup_changed):
    a box that takes updates runs install.sh for them by itself (D.193), any other asks for Run setup."""
    pending = git_sync.setup_changed(root)
    if pending and git_sync.auto_update() and not git_sync.setup_started_for(root):
        # Else a change already on disk (a commit made here, the tick turned on while one waited) sat behind
        # Run setup until the next daily sync; setup_by_itself starts one run per root commit, never a second.
        git_sync.setup_by_itself(root, pending)
    head = f"this update changed setup ({'; '.join(pending[:3])}): "
    if not pending:
        detail = "set up for the code on disk"
    elif not git_sync.setup_started_for(root):
        detail = head + "Run setup to finish it"
    elif git_sync.setup_running():
        detail = head + "setup is running by itself"
    else:
        detail = head + "the setup run it started by itself did not finish; Run setup to finish it"
    step = _step("setup", "setup", pending, detail)
    # A run the sync started by itself on a box that updates itself opens no card; one that failed does (owner, 2026-12-09).
    step["quiet"] = bool(pending) and git_sync.auto_update() and git_sync.setup_running()
    return step


def _updates(root: Path) -> dict:
    """Code updates git_sync fetched and did not take: each checkout behind what it last fetched and
    with nothing of its own. The card's Update takes them (D.192); the hover lists the newest titles."""
    def git(repo: Path, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                              timeout=10, check=False)
        return done.stdout.strip() if done.returncode == 0 else ""

    waiting, titles, count, seen, blocked, overdue = [], [], 0, set(), [], False
    for repo in (root, *(root / name for name in REPOS)):
        if not (repo / ".git").exists() or repo.resolve() in seen:
            continue
        seen.add(repo.resolve())
        counts = git(repo, "rev-list", "--left-right", "--count", "HEAD...@{u}").split()
        if len(counts) != 2 or counts[0] != "0" or counts[1] == "0":
            continue
        name = NAME if repo == root else companions.public_name(repo.name)
        waiting.append(name)
        count += int(counts[1])
        titles += [f"{name}: {t}" for t in git(repo, "log", "--format=%s", "-n", "5", "HEAD..@{u}").splitlines()]
        try:
            clash = git_sync.clashing_edits(repo, "HEAD", "@{u}")
        except (git_sync.GitError, subprocess.TimeoutExpired):
            clash = []
        if clash:
            edited = git_sync.last_edited(repo, clash)
            # The time first: the card cuts a long list of files short.
            blocked.append(f"{name} until its uncommitted edits{edited} to {', '.join(clash)} are committed or put away")
            overdue = overdue or git_sync.edits_overdue(repo.name)
    # A box that takes updates pulls on its next tick: asking for the button there read as broken.
    taker = "the next sync takes them by itself" if git_sync.auto_update() else "Update takes them"
    # Unless the tick itself fails: the card promised it for two hours while every run died (2026-12-09).
    failed = git_sync.systemctl("is-failed", "--quiet", "pronis-git-sync.service").returncode == 0
    if git_sync.auto_update() and failed:
        taker = "the sync failed on its last run (journalctl --user -u pronis-git-sync); Update takes them"
    # Nor while an uncommitted edit clashes with them: every pass skips that checkout (2026-12-13).
    elif git_sync.auto_update() and blocked:
        taker = "the sync skips " + "; ".join(blocked)
    detail = (f"{count} update(s) waiting in {', '.join(waiting)}; {taker}"
              if waiting else "every checkout has what was last fetched")
    step = _step("updates", "updates", waiting, detail, blocking=False)
    step["titles"] = titles
    # Quiet: listed, never a reason to open the card. Update automatically means no card for updates (owner, 2026-12-09),
    # except an edit left in their way: one an agent is still making clears by itself (owner, 2026-12-15).
    step["quiet"] = git_sync.auto_update() and not failed and not overdue
    return step


def _restarts(root: Path) -> dict:
    """Services still running older code than the disk's (git_sync's restart dry run), and why each
    waits: a sync tick restarts one once nothing runs in it, after setup when an update changed setup;
    the cockpit's restart button does it now and cuts what it names."""
    waiting, why = [], []
    for line in git_sync._restart_units(root, dry_run=True):
        unit, _, rest = line.partition(": would restart — ")
        if not rest:
            continue
        waiting.append(unit)
        _, _, cut = rest.partition("; would cut off: ")
        why.append(f"{unit} waits: {cut}" if cut else f"{unit} restarts on the next sync")
    if not waiting:
        return _step("restarts", "restarts", [], "every service runs the code on disk", blocking=False)
    after = "once setup finishes, " if git_sync.setup_changed(root) else ""
    held = any(" waits: " in w for w in why)
    detail = f"{after}{'; '.join(why)}; the restart button restarts them now{' and cuts that work off' if held else ''}"
    step = _step("restarts", "restarts", waiting, detail, blocking=False)
    step["quiet"] = git_sync.auto_update()  # the sync restarts them by itself: no card on a box that updates itself
    return step


def _repositories(root: Path) -> dict:
    missing = [name for name in REPOS if not (root / name).is_dir()]
    return _step("repositories", "checkouts", missing,
                 f"{len(REPOS) - len(missing)}/{len(REPOS)} in {root}")


def _names(root: Path) -> dict:
    """Folder names (D.180) and the box's own folders' pronis name (migrate_pronis): named here first, since nothing
    renames a folder unseen; Run setup renames them."""
    old_names = rename_folders.pending(root)
    folders = migrate_pronis.pending(Path.home(), root)
    runtime = rename_runtime.pending(engine_config_path()) + rename_runtime.marketplace_pending() + rename_runtime.profile_pending() + rename_runtime.toggle_pending() + rename_runtime.containers_pending() + rename_runtime.terminals_pending(root) + rename_box.pending()
    missing = sorted({*old_names, *folders, *runtime})
    if old_names:
        detail = (f"{len(old_names)} folders still have their old names; Run setup gives each its GitHub name "
                  f"({', '.join(f'{n} becomes {companions.public_name(n)}' for n in old_names[:3])}), "
                  "the old name kept as a link")
    elif folders:
        detail = (f"{len(folders)} of this box's own folders ({', '.join(folders)}) still have their old names; "
                  "Run setup renames each to pronis, stopping and starting the services that use them, the old name kept as a link"
                  + ("; the other box shares nothing new under the shared folder until it has run setup too"
                     if any(f.startswith(".hai-shared") for f in folders) else ""))
    elif runtime:
        detail = (f"{len(runtime)} runtime names in this box's files are still the old ones ({'; '.join(runtime)}); "
                  "Run setup renames them in place, every other line kept")
    else:
        detail = "every checkout has its GitHub name"
    return _step("names", "folder names", missing, detail, fix="machine/install/install.sh")


def _shared_memoryfield(root: Path) -> dict:
    """The `memoryfield` checkout (D.52). Not blocking: without it, learned
    pages stay on this box, which is how a box without the private repositories runs."""
    missing = [] if (root / "memoryfield" / ".git").is_dir() else ["memoryfield"]
    off = switched_off("memory")
    # context pushes a page itself as it is written, so an older one goes on doing it whatever the switch says.
    switch = root / "context/src/context/pronis.py"
    if off and not missing and not (switch.is_file() and "def addon_off" in switch.read_text(encoding="utf-8")):
        return _step("memoryfield", "shared memoryfield", ["context"],
                     "Shared memory is off, but context is older than its switch and still sends learned pages",
                     blocking=False, fix="update context (`pronis update`), then restart the engine")
    detail = ("learned pages stay on this box" if missing
              else "Shared memory is off: learned pages stay on your own boxes" if off
              else "learned pages shared between boxes")
    return _step("memoryfield", "shared memoryfield", missing, detail, blocking=False,
                 fix="gh auth login, then gh auth setup-git (the memoryfield is private), then re-run machine/install/install.sh")


def _dependencies(root: Path) -> dict:
    """`uv sync` leaves a venv interpreter; nothing else here proves the sync ran."""
    present = [name for name in REPOS if (root / name / ".venv/bin/python").exists()]
    missing = [name for name in REPOS if name not in present]
    return _step("dependencies", "dependencies", missing,
                 f"{len(present)}/{len(REPOS)} repos have a .venv")


def _tokens() -> dict:
    directory = Path(pronis_env("PRONIS_TOKEN_DIR") or pronis_home("config") / "tokens").expanduser()
    missing = [p for p in PRINCIPALS
               if not (directory / p).is_file() or (directory / p).stat().st_size == 0]
    return _step("tokens", "tokens", missing,
                 f"{len(PRINCIPALS) - len(missing)}/{len(PRINCIPALS)} principals in {directory}")


def _user_units() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser() / "systemd/user"


def _units(root: Path) -> dict:
    """The units are symlinked, never copied, so a broken link is as missing as none."""
    # The files, not the links beside them.
    units = root / "machine/boot/units"
    shipped = sorted(p.name for p in units.glob("pronis*") if not p.is_symlink())
    installed = _user_units()
    missing = [name for name in shipped if not (installed / name).exists()]
    return _step("units", "systemd units", missing,
                 f"{len(shipped) - len(missing)}/{len(shipped)} installed in {installed}"
                 if shipped else "no units found in the checkout")


def engine_config_path() -> Path:
    """Where OpenJarvis reads its config, resolved the way it resolves it (`rename_runtime.config_path`)."""
    return rename_runtime.config_path()


def _engine_config() -> dict:
    """Graded by `engine_config`'s table; each absent key is also an option the
    setup card can tick, with what its absence costs."""
    path = engine_config_path()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return _step("engine", "engine config", ["the file itself"],
                     f"{path} does not exist — a run writes it whole")
    dial = engine_config.lit_dial()
    total = len(engine_config.keys(dial))
    try:
        absent = engine_config.missing(text, dial)
    except engine_config.ConfigError as exc:
        return _step("engine", "engine config", ["valid TOML"], f"{path}: {exc}")
    detail = f"{total - len(absent)}/{total} keys in {path}"
    if absent:
        detail += f" — {absent[0].why}"
    step = _step("engine", "engine config", [key.id for key in absent], detail)
    # A re-run never edits a config that exists; the setup card adds a ticked key.
    step["options"] = [{"id": key.id, "table": key.table, "why": key.why,
                        "lines": key.lines} for key in absent]
    return step


def _addon_steps(root: Path) -> list[dict]:
    """The setup-card steps the enabled addons contribute (`[setup] steps` in addon.toml): each is a
    Python file with `steps(root) -> list[dict]`, rows shaped like `_step`'s. A box with no addon that
    has one asks nothing. A catalogue or state file that cannot be read adds none here, `_new_addons`
    says why; a provider that raises leaves its own short, non-blocking row naming the error."""
    addons = _addons_module()
    try:
        files = addons.contributions(addons.load_catalogue(), root, addons.state_path())["setup_steps"]
    except (addons.ManifestError, addons.StateError):
        return []
    rows = []
    for file in files:
        try:
            spec = importlib.util.spec_from_file_location(f"pronis_setup_{Path(file).parent.name}", file)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            rows += mod.steps(root)
        except Exception as exc:  # noqa: BLE001 (any provider fault must leave the card readable)
            rows.append(_step(f"addon-{Path(file).parent.name}", Path(file).parent.name, ["its setup step"],
                              f"{file}: {exc}", blocking=False))
    return rows


def _companions(root: Path) -> dict:
    """The side apps pronis works with (`companions.py`). Not blocking: none is
    needed. Short until answered once, as Messages is, so the card offers them,
    but only while one is absent: a box that has them all has nothing to ask.
    After that only an app ticked and not yet on the box is short."""
    apps = companions.read()
    missing = [a["label"] for a in apps if a["chosen"] and not a["installed"]]
    if not companions.path().exists() and not all(a["installed"] for a in apps):
        missing, detail = ["a choice"], f"optional apps that work with {NAME} — tick any to install"
    else:
        detail = ("ticked and not installed yet" if missing
                  else ", ".join(a["label"] for a in apps if a["chosen"]) or "none ticked")
    step = _step("companions", "companion apps", missing, detail,
                 blocking=False,
                 fix=str(root / "machine/install/companions.sh") if missing and missing != ["a choice"]
                 else None)
    step["chosen"] = [a["id"] for a in apps if a["chosen"]]
    step["options"] = apps
    return step


def _addons_module():
    # By path, as addons.py loads companions.py: it is a sibling tree, not on this script's sys.path.
    spec = importlib.util.spec_from_file_location("addons", _ADDONS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _new_addons(root: Path) -> dict:
    """Catalogue addons this box has not addressed yet (`addons.py`, `addons-addressed`): the card
    lists each with its switch, as it lists companions on a new install. Not blocking. Short while
    any is unaddressed; the owner's switch or a dismiss answers it. A catalogue or state file that
    cannot be read leaves the step short with the reason, never silently empty."""
    addons = _addons_module()
    try:
        rows = addons.rows(addons.load_catalogue(), root, addons.state_path())
    except (addons.ManifestError, addons.StateError) as exc:
        return _step("addons", "new addons", ["the addons check"], str(exc), blocking=False)
    new = [r for r in rows if r["new"]]
    detail = (f"{len(new)} not looked at yet: switch any on or off, or keep them as they are"
              if new else "every addon has been looked at")
    step = _step("addons", "new addons", [r["name"] for r in new], detail, blocking=False)
    step["options"] = [{k: r[k] for k in ("id", "name", "description", "enabled", "installed")} for r in new]
    return step


#: docs/models.md's switch for a box with no local model by choice; doctor.py's model endpoint
#: reads the same file (doctor imports openjarvis, so the path is restated; the test holds them).
MODEL_OFF_SWITCH = "~/.config/systemd/user/pronis-llama-server.service.d/off.conf"


def _model(root: Path) -> dict:
    """The seventh step, read out of the unit that serves it (`observe.model`)."""
    switch = Path(MODEL_OFF_SWITCH).expanduser()
    if switch.exists():
        return _step("model", "model backend", [], f"turned off on this box: {switch} exists", blocking=False)
    unit = root / "machine/boot/units/pronis-llama-server.service"
    try:
        text = unit.read_text(encoding="utf-8")
    except OSError:
        return _step("model", "model backend", ["the unit"],
                     f"{unit} is not in this checkout", blocking=False)
    field = _unit_field(text)
    gguf, server = Path(field("Environment=LLAMA_MODEL")), Path(field("ConditionPathExists"))
    missing = ([] if server.is_file() else ["llama-server"]) + \
              ([] if gguf.is_file() else [gguf.name or "model"])
    step = _step(
        "model", "model backend", missing,
        f"{gguf.name} behind {server}" if not missing
        else "no model behind the proxy — pronis-llama-server skips silently",
        blocking=False,
        fix=str(root / "machine/install/model-backend.sh") if missing else None,
    )
    step["quiet"] = True  # a local model is optional: listed on the card, never a reason to open it
    return step


def _unit_field(text: str):
    """`Environment=LLAMA_MODEL=/path` has two `=`; strip the prefix, never split."""
    home = str(Path.home())

    def field(prefix: str) -> str:
        for line in text.splitlines():
            if line.startswith(prefix):
                return line[len(prefix):].lstrip("=").strip().replace("%h", home)
        return ""

    return field


def web_setup(root: Path, key: str) -> dict:
    """Start install.sh for the browser site's new settings unless a run is going or one already ran for
    them: `setup` is `running`, or `failed` (that run ended and the site is still not applied), with
    `note`, git_sync's line on why nothing started, when neither."""
    key = f"web {key}"
    if not git_sync.setup_running() and not git_sync.setup_started_for(root, key):
        note = git_sync.setup_by_itself(root, ["the browser site's saved settings"], key=key)
        if not git_sync.setup_started_for(root, key):
            return {"setup": "", "note": note}
    return {"setup": "running" if git_sync.setup_running() else "failed"}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    # `auto-update on|off`: the card's "Update automatically" tick (surface's setup.auto_update).
    # `web-setup KEY`: the browser site's saved settings, KEY a hash of them, differ from what setup applied
    # (surface's web_door decides that): saving them is the ask, so install.sh starts once per KEY.
    if args[:1] == ["web-setup"]:
        if len(args) != 2 or not re.fullmatch(r"[0-9a-f]{8,64}", args[1]):
            print("usage: setup_state.py web-setup HEXKEY", file=sys.stderr)
            return 2
        print(json.dumps(web_setup(Path(pronis_env("PRONIS_REPOS") or DEFAULT_ROOT).expanduser(), args[1])))
        return 0
    if args[:1] == ["auto-update"]:
        if args[1:] not in (["on"], ["off"]):
            print("usage: setup_state.py auto-update on|off", file=sys.stderr)
            return 2
        git_sync.set_auto_update(args[1] == "on")
    print(json.dumps(read(pronis_env("PRONIS_REPOS")), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
