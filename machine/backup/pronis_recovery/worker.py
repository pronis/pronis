"""Local-only, fixed argv Restic worker. Never load a model or the cockpit."""

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import capture, desk, lifecycle, routes
from .policy import require


def reviewed(state):
    recipe = routes.preview(state)
    require(state.get("offline") == desk.digest([recipe["revision"], recipe["keys"]]),
            "Use ready to confirm offline copies of all passwords for this plan.")
    return recipe


def review():
    with desk.locked() as state:
        recipe = reviewed(state)
        return dict(ticket=desk.digest(recipe), paths=recipe["spec"],
                    create=[n for n in recipe["keys"] if n not in state.get("repos", {})],
                    action="Initialise new repositories only, append a snapshot, read all data and restore to scratch.")


def key(name):
    path = desk.root() / (name + ".key")
    desk.private(path)
    return str(path)


def restic(repo, name, *args, cwd=None):
    desk.private(repo, True)
    command = [str(routes.binary()), "--no-cache", "-r", str(repo), "-p", key(name), *args]
    result = subprocess.run(command, cwd=cwd or desk.root(), timeout=6 * 3600,
                            stdin=subprocess.DEVNULL, capture_output=True,
                            env={"HOME": str(desk.root()), "TMPDIR": str(desk.root()),
                                 "PATH": "/usr/bin:/bin", "GOMAXPROCS": "2"})
    require(result.returncode == 0, f"{name}: restic {args[0]} failed ({result.returncode}).")
    return result.stdout


def identity(repo, name):
    value = json.loads(restic(repo, name, "cat", "config"))["id"]
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "Invalid repository.")
    return value


def open_repo(state, name):
    pin = state["repos"][name]
    path = Path(pin["path"])
    desk.private(path, True)
    require(routes.volume(path) == pin["marker"] and identity(path, name) == pin["id"],
            "Repository identity changed.")
    return path


def provision(state, recipe):
    client = state.setdefault("client", "client-" + secrets.token_hex(12))
    repos = state.setdefault("repos", {})
    for name in recipe["keys"]:
        parent = Path(recipe["spec"][name])
        path = parent / client
        if name in repos:
            require(Path(repos[name]["path"]) == path, "Destination changed. Do not mix repositories.")
            open_repo(state, name)
        else:
            require(routes.volume(parent) == recipe["markers"][name], "Destination changed.")
            path.mkdir(mode=0o700)  # exclusive: never initialise over an existing directory
            restic(path, name, "init")
            repos[name] = dict(path=str(path), marker=routes.volume(path), id=identity(path, name))
            desk.store(state)  # durable even if the second disk or the first capture fails


def check_copy(repo, name, tag, expected, *, full):
    snapshots = json.loads(restic(repo, name, "snapshots", "--json", "--tag", tag))
    require(len(snapshots) == 1, "Expected one tagged snapshot.")
    snapshot = snapshots[0]["id"]
    require(re.fullmatch("[0-9a-f]{64}", snapshot), "Invalid snapshot.")
    if full:
        restic(repo, name, "check", "--read-data")
        with tempfile.TemporaryDirectory(dir=desk.root(), prefix="run-") as target:
            restore_copy(repo, name, snapshot, Path(target), expected)
    else:
        restic(repo, name, "check")  # Metadata, not a byte-verified restore.
    return snapshot


def restore_copy(repo, name, snapshot, target, expected):
    require(not any(target.iterdir()), "Restore only to an empty scratch directory.")
    restic(repo, name, "restore", snapshot, "--verify", "--target", str(target))
    require({p.name for p in target.iterdir()} == expected.keys(), "Restored sets differ.")
    for number, summary in expected.items():
        require(capture.verify(target / number) == summary, "Restored bytes differ.")


def snapshot(state, recipe, *, initialise=False):
    x, spec = state["answers"], recipe["spec"]
    start = int(time.time())
    state["failure"] = "capture-failed"
    desk.store(state)
    tag = "capture-" + secrets.token_hex(16)
    summaries, exports = {}, {}
    last_full = state.get("proof", {}).get("full", 0)
    full = initialise or start - last_full >= 30 * 86400
    with tempfile.TemporaryDirectory(dir=desk.root(), prefix="run-") as temp:
        stage = Path(temp)
        for number, path in spec["sources"].items():
            data = x["sets"][int(number) - 1]
            method = data["method"]
            summaries[number] = capture.take(Path(path), stage / number, method, x["rpo"],
                                             limit=data["gib"] * routes.GIB)
            if method == "export":
                exports[number] = summaries[number].pop("exported")
        require(routes.preview(state, staged=True, primary_only=not initialise) == recipe, "Paths changed during capture.")
        state["failure"] = "repository-failed"
        desk.store(state)
        if initialise:
            provision(state, recipe)
        first = open_repo(state, "primary")
        restic(first, "primary", "backup", "--host", state["client"], "--tag", tag, ".", cwd=stage)
        state["failure"] = "primary-integrity-or-restore-failed"
        desk.store(state)
        primary = check_copy(first, "primary", tag, summaries, full=full)
    checked = int(time.time())
    proof: dict = dict(captured=start, checked=checked, full=checked if full else last_full,
                 verified=["primary"] if full else [], exports=exports,
                 sets={k: v["count"] for k, v in summaries.items()})
    if initialise:
        state["failure"] = "second-copy-failed"
        desk.store(state)
        snapshots = {"primary": primary}
        if "second" in recipe["keys"]:
            snapshots["second"] = copy_second(state, primary, tag, summaries, full=True)
            proof["verified"].append("second")
            record_second(state, primary, proof, summaries, full=True)
        state.update(deployment=recipe, snapshots=snapshots)
    else:
        state["snapshots"]["primary"] = primary
    state.update(tag=tag, summaries=summaries, proof=proof)
    state.pop("failure", None)
    desk.store(state)  # Commit primary evidence before attempting any optional remote work.
    return desk.view(state)


def copy_second(state, primary, tag, summaries, *, full):
    first, repo = open_repo(state, "primary"), open_repo(state, "second")
    restic(repo, "second", "copy", "--from-repo", str(first), "--from-password-file",
           key("primary"), primary)
    return check_copy(repo, "second", tag, summaries, full=full)


def record_second(state, primary, proof, summaries, *, full):
    now = int(time.time())
    # Restic can reuse the same snapshot ID; wall-clock seconds are not a generation.
    state.update(second_generation=secrets.token_hex(16), second_origin=primary, second_summaries=summaries,
                 secondary=dict(captured=proof["captured"], checked=now, sets=proof["sets"].copy(),
                                exports=proof.get("exports", {}).copy(),
                                full=now if full else state["secondary"]["full"], restored=full))
    state.pop("away", None)
    state.pop("second_failure", None)


def update_second(state, *, manual):
    # A returned drive is no longer away, even if a mount or copy fails. Retain the
    # previous verified snapshot, origin and comparison hashes until success.
    if manual and state["answers"]["second"] == "rotation":
        state.pop("away", None)
    state["second_failure"] = True
    desk.store(state)
    require(routes.preview(state) == state["deployment"], "Check the paired destinations.")
    primary = state["snapshots"]["primary"]
    full = manual or time.time() - state["secondary"]["full"] >= 30 * 86400
    snapshot_id = copy_second(state, primary, state["tag"], state["summaries"], full=full)
    state["snapshots"]["second"] = snapshot_id
    record_second(state, primary, state["proof"], state["summaries"], full=full)
    desk.store(state)
    return desk.view(state)


def refresh(ticket):
    with desk.locked() as state:
        require(ticket and ticket == desk.view(state)["refresh"], "Review the current copy ticket first.")
        return update_second(state, manual=True)


def prove(ticket):
    with desk.locked() as state:
        recipe = reviewed(state)
        require(ticket == desk.digest(recipe), "Review the current paths first.")
        state.pop("schedule", None)
        if state["answers"]["second"] == "rotation":
            state.pop("away", None)
        desk.store(state)
        return snapshot(state, recipe, initialise=True)


def restore(name):
    with desk.locked() as state:
        require(name in state.get("snapshots", {}), "No recorded restore point.")
        repo = open_repo(state, name)
        target = Path(tempfile.mkdtemp(dir=desk.root(), prefix="recovered-"))
        summaries = state["second_summaries"] if name == "second" else state["summaries"]
        restore_copy(repo, name, state["snapshots"][name], target, summaries)
        return target


SERVICE = """[Unit]
Description=Check recovery policy and run due snapshots
[Service]
Type=oneshot
UMask=0077
NoNewPrivileges=true
Nice=15
ExecStart=/usr/bin/python3 -I -B %h/.local/state/pronis/backup/runtime/backup.py tick
"""
TIMER = """[Unit]
Description=Check recovery independently of the cockpit
[Timer]
OnCalendar=*:0/15
Persistent=true
[Install]
WantedBy=timers.target
"""


def _install(path, content):
    if os.path.lexists(path):
        desk.private(path)
        require(path.read_bytes() == content, "Installed runtime differs. Stop and review before replacing it.")
    else:
        with path.open("xb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(content)


def validate_arm(state, ticket):
    view = desk.view(state)
    require(view["approved"] and ticket and ticket == view["arm"] and not state.get("failure")
            and not {"stale", "export-stale"}.intersection(view["alerts"]), "A fresh successful proof is required.")
    require(routes.preview(state) == state["deployment"], "Deployment changed.")
    recipe = state["deployment"]
    require(state.get("snapshots", {}).keys() == recipe["keys"].keys() and
            state["proof"]["sets"].keys() == recipe["spec"]["sources"].keys(), "Incomplete proof.")
    require(set(state["proof"]["verified"]) == recipe["keys"].keys() and not state.get("second_failure"),
            "Repeat full proof before arming.")
    for name, snapshot_id in state["snapshots"].items():
        require(name in state.get("repos", {}) and re.fullmatch("[0-9a-f]{64}", snapshot_id),
                "Missing repository or snapshot.")
        repo = open_repo(state, name)
        require(repo == Path(recipe["spec"][name]) / state["client"], "Repository changed.")
        rows = json.loads(restic(repo, name, "snapshots", "--json", snapshot_id))
        require(len(rows) == 1 and rows[0]["id"] == snapshot_id, "Snapshot no longer available.")


def runtime_files():
    runtime = desk.root() / "runtime"
    here = Path(__file__).resolve().parent
    for name in ("__init__", "desk", "routes", "clues", "policy", "worker", "capture", "owner", "lifecycle"):
        path = here / (name + ".py")
        yield runtime / here.name / path.name, path.read_bytes()
    yield runtime / "backup.py", (here.parent / "backup.py").read_bytes()


def verified_manifest():
    """Bind names and bytes independently of where this module was imported from."""
    runtime = desk.root() / "runtime"
    desk.private(runtime, True)
    desk.private(runtime / "pronis_recovery", True)
    hashes = {}
    for path, content in runtime_files():
        desk.private(path)
        installed = path.read_bytes()
        require(installed == content, "Installed runtime differs from this checkout.")
        hashes[str(path.relative_to(runtime))] = hashlib.sha256(installed).hexdigest()
    return json.dumps(hashes, sort_keys=True).encode()


def runtime_matches():
    try:
        manifest = desk.root() / "runtime.sha256.json"
        desk.private(manifest)
        return manifest.read_bytes() == verified_manifest()
    except (OSError, ValueError):
        return False


def install_files():
    runtime = desk.root() / "runtime"
    here = Path(__file__).resolve().parent
    for folder in (runtime, runtime / here.name):
        folder.mkdir(mode=0o700, exist_ok=True)
        desk.private(folder, True)
    for path, content in runtime_files():
        _install(path, content)
    units = Path.home().resolve() / ".config/systemd/user"
    require(units.resolve() == units)
    units.mkdir(parents=True, exist_ok=True)
    _install(units / "pronis-recovery.service", SERVICE.encode())
    _install(units / "pronis-recovery.timer", TIMER.encode())
    # Never bless changed bytes or rebuild a missing pin from the installed copy.
    if here.is_relative_to(runtime):
        require(runtime_matches(), "Review runtime from the checkout before reinstalling.")
    else:
        _install(desk.root() / "runtime.sha256.json", verified_manifest())


def authorize(state):
    state.pop("automatic", None)
    state.pop("automaticCheck", None)
    state.pop("paused", None)
    state["schedule"] = desk.digest(state["deployment"])
    desk.store(state)


def arm(ticket):
    with desk.locked() as state:
        validate_arm(state, ticket)
        install_files()
        authorize(state)


def tick():
    with desk.locked() as state:
        if not state.get("schedule"):
            return desk.view(state)
        require(runtime_matches(), "Installed runtime integrity check failed; review from the checkout.")
        triggered = lifecycle.installed() and lifecycle.observe()[1]
        state["heartbeat"] = time.time()
        phase = "drift"
        try:
            recipe = routes.preview(state, primary_only=True)
            require(state["schedule"] == desk.digest(recipe) and recipe == state["deployment"], "Review drift.")
            elapsed = time.time() - state["proof"]["captured"]
            require(elapsed >= 0, "Check clock.")
            if elapsed >= state["answers"]["rpo"] * 1800:
                phase = "capture-or-verification-failed"
                snapshot(state, recipe)
                if triggered:
                    state["automatic"] = state["proof"]["checked"]
            if triggered:
                state["automaticCheck"] = int(time.time())
            desk.store(state)
            if state["answers"]["second"] in ("remote", "provider") and (
                    state.get("second_origin") != state["snapshots"]["primary"] or state.get("second_failure")):
                phase = "secondary"
                try:
                    return update_second(state, manual=False)
                except (ValueError, OSError, subprocess.SubprocessError):
                    return desk.view(state)
            return desk.view(state)
        except Exception as exc:
            if isinstance(exc, routes.CapacityError):
                state["failure"] = "capacity"
            elif phase == "drift":
                state["failure"] = phase
            desk.store(state)
            raise


def notice(alerts):
    """Best effort even with the cockpit off. No data or ticket in journal/notification."""
    try:
        with desk.locked() as state:
            if not alerts:
                if state.pop("notice", None):
                    desk.store(state)
                return
            last = state.get("notice", {})
            now = time.time()
            if last.get("alerts") == alerts and 0 <= now - last["time"] < 86400:
                return
            subprocess.run(["/usr/bin/notify-send", "Recovery desk", "Open privately to review status."],
                           timeout=5, capture_output=True, check=True)
            state["notice"] = dict(alerts=alerts, time=now)
            desk.store(state)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # The private alert and the service exit status still stand.
