"""Local-only, fixed argv Restic worker. Never load a model or the cockpit."""

import contextlib
import fcntl
import sys
import json
import os
import re
import secrets
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from dataclasses import dataclass, field

from . import capture, desk, lifecycle, routes
from .policy import require


def reviewed(state):
    recipe = routes.preview(state)
    require(state.get("offline") == desk.digest([recipe["revision"], recipe["keys"]]),
            "In local setup, confirm independent access to every offline password copy.")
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


@dataclass(frozen=True)
class Repository:
    path: Path
    marker: list
    original: os.stat_result = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "original", self.path.lstat())
        require(routes.destination(self.path) == self.marker, "Repository volume changed.")

    def attach(self, stack, handles):
        # Never pass a removable path to a writer. Keep the checked directory
        # alive through exec, even across a lazy unmount or a rename.
        fd = stack.enter_context(routes.attached(self.path, self.marker))
        require(os.path.samestat(self.original, os.fstat(fd)), "Repository changed before use.")
        handles.append(fd)
        return f"/proc/self/fd/{fd}"


def restic(repo, name, *args, cwd=None):
    read = args[0] in ("cat", "snapshots")
    with contextlib.ExitStack() as stack, tempfile.TemporaryFile(dir=desk.root()) as output:
        handles = []
        receipt = desk.root() / "scratch.json"
        if args[0] in ("backup", "restore") and receipt.exists():
            # The child can outlive a killed worker. Keep the cleanup guard
            # from deleting a live restore target until the last writer exits.
            record = stack.enter_context(receipt.open("rb"))
            fcntl.flock(record, fcntl.LOCK_EX)
            handles.append(record.fileno())
        command = [str(routes.binary()), "--no-cache", "-r", repo.attach(stack, handles), "-p", key(name)]
        command.extend(arg.attach(stack, handles) if isinstance(arg, Repository) else arg for arg in args)
        result = subprocess.run(command, pass_fds=handles, cwd=cwd or desk.root(), timeout=6 * 3600,
                                stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                stdout=output if read else subprocess.DEVNULL,
                                env={"HOME": str(desk.root()), "TMPDIR": str(desk.root()),
                                     "PATH": "/usr/bin:/bin", "GOMAXPROCS": "2"})
        require(result.returncode == 0, f"{name}: restic {args[0]} failed ({result.returncode}).")
        require(output.tell() <= 4 * 1024 * 1024, "Unexpected repository metadata size.")
        output.seek(0)
        return output.read()


def identity(repo, name):
    value = json.loads(restic(repo, name, "cat", "config"))["id"]
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "Invalid repository.")
    return value


def open_repo(state, name):
    pin = state["repos"][name]
    repo = Repository(Path(pin["path"]), pin["marker"])
    require(identity(repo, name) == pin["id"], "Repository identity changed.")
    return repo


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
            marker = recipe["markers"][name]
            with routes.attached(parent, marker) as fd:
                os.mkdir(client, mode=0o700, dir_fd=fd)
                require(routes.destination(path) == marker and os.path.samestat(os.fstat(fd), parent.stat()),
                        "Destination changed before initialisation.")
                repo = Repository(path, marker)
                restic(repo, name, "init")
                repos[name] = dict(path=str(path), marker=marker, id=identity(repo, name))
            desk.store(state)  # durable even if the second disk or the first capture fails


@contextlib.contextmanager
def scratch():
    # The worker owns the desk lock. A separate process sees EOF even on
    # SIGKILL. Unit-wide kills are covered by ExecStopPost and the next lock.
    directory = Path(tempfile.mkdtemp(dir=desk.root(), prefix="run-"))
    info = directory.stat()
    desk.store([directory.name, info.st_dev, info.st_ino], "scratch.json")
    script = Path(__file__).resolve().parents[1] / "backup.py"
    with subprocess.Popen([sys.executable, "-I", "-B", str(script), "watch", directory.name],
                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as guard:
        try:
            yield directory
        finally:
            assert guard.stdin is not None
            guard.stdin.close()
            guard.wait()
            desk.reap(directory.name)


def check_copy(repo, name, tag, expected, *, full):
    snapshots = json.loads(restic(repo, name, "snapshots", "--json", "--tag", tag))
    require(len(snapshots) == 1, "Expected one tagged snapshot.")
    snapshot = snapshots[0]["id"]
    require(re.fullmatch("[0-9a-f]{64}", snapshot), "Invalid snapshot.")
    if full:
        restic(repo, name, "check", "--read-data")
        with scratch() as target:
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


def collect(state, recipe, stage, number):
    row = state["answers"]["sets"][int(number) - 1]
    path = routes.clean(recipe["spec"]["sources"][number])
    require(routes.volume(path) == recipe["markers"][number], "Source volume changed.")
    routes.validate_source(path, row["method"])
    return capture.take(path, stage, row["method"], state["answers"]["rpo"],
                        limit=row["gib"] * routes.GIB, handoff=state.get("handoffs", {}).get(number))


def snapshot(state, recipe, *, initialise=False):
    spec = recipe["spec"]
    pending = state.get("pending")
    retries = 0
    if pending:
        require(pending["recipe"] == desk.digest(recipe), "Review the interrupted deployment.")
        retries = pending["attempts"]
        if retries >= 3 and not initialise:
            return desk.view(state)
        pending["attempts"] += 1
        desk.store(state)
        first = open_repo(state, "primary")
        existing = json.loads(restic(first, "primary", "snapshots", "--json", "--tag", pending["tag"]))
        if existing:
            # The process may have died before observing Restic's exit status.
            # Only an exact byte comparison can accept this generation.
            require(not initialise or pending["summaries"].keys() == spec["sources"].keys(),
                    "Cannot use an incomplete generation to start automation.")
            return finish(state, recipe, first, True, initialise)
        del state["pending"]
    start = int(time.time())
    if state.get("proof") and not state.get("coverage"):
        old = state["proof"]
        state["coverage"] = {n: dict(snapshot=state["snapshots"]["primary"], captured=old["captured"],
                                    effective=old.get("exports", {}).get(n, old["captured"]),
                                    restored="primary" in old["verified"]) for n in old["sets"]}
    state["failure"] = "capture-failed"
    desk.store(state)
    tag = "capture-" + secrets.token_hex(16)
    summaries, exports = {}, {}
    last_full = state.get("proof", {}).get("full", 0)
    full = initialise or start - last_full >= 30 * 86400
    with scratch() as stage:
        for number in spec["sources"]:
            try:
                summaries[number] = collect(state, recipe, stage / number, number)
            except (OSError, ValueError, sqlite3.Error):
                if initialise or (stage / number).exists():
                    raise
                continue
            if "exported" in summaries[number]:
                exports[number] = summaries[number].pop("exported")
        state["unavailable"] = sorted(spec["sources"].keys() - summaries.keys())
        desk.store(state)
        require(summaries, "No usable sets. Reconnect storage or refresh the exports.")
        require(routes.preview(state, staged=True, primary_only=not initialise) == recipe, "Paths changed during capture.")
        state["failure"] = "repository-failed"
        desk.store(state)
        if initialise:
            provision(state, recipe)
        first = open_repo(state, "primary")
        state["pending"] = dict(recipe=desk.digest(recipe), tag=tag, start=start, attempts=1 if initialise else retries + 1,
                                summaries=summaries, exports=exports)
        desk.store(state)  # Write ahead of Restic, including the recovery tag.
        restic(first, "primary", "backup", "--host", state["client"], "--tag", tag, ".", cwd=stage)
    return finish(state, recipe, first, full, initialise)


def finish(state, recipe, first, full, initialise):
    pending = state["pending"]
    tag, summaries, exports = pending["tag"], pending["summaries"], pending["exports"]
    start, spec = pending["start"], recipe["spec"]
    last_full = state.get("proof", {}).get("full", 0)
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
            record_second(state, primary, proof, summaries, full=True, snapshot=snapshots["second"])
        state.update(deployment=recipe, snapshots=snapshots)
    else:
        state["snapshots"]["primary"] = primary
    if full:
        state.setdefault("lastRestored", {})["primary"] = primary
    proof["missing"] = sorted(spec["sources"].keys() - summaries.keys())
    previous = state.get("coverage", {})
    for number in summaries:
        previous[number] = dict(snapshot=primary, captured=start, effective=exports.get(number, start), restored=full)
    state.update(tag=tag, summaries=summaries, proof=proof, coverage=previous)
    del state["pending"]
    state.pop("failure", None)
    desk.store(state)  # Commit primary evidence before attempting any optional remote work.
    return desk.view(state)


def copy_second(state, primary, tag, summaries, *, full):
    first, repo = open_repo(state, "primary"), open_repo(state, "second")
    attempt = state.get("second_pending", {})
    tries = attempt.get("attempts", 0) if attempt.get("tag") == tag else 0
    state["second_pending"] = dict(tag=tag, attempts=tries + 1)
    desk.store(state)
    if not json.loads(restic(repo, "second", "snapshots", "--json", "--tag", tag)):
        restic(repo, "second", "copy", "--from-repo", first, "--from-password-file",
               key("primary"), primary)
    return check_copy(repo, "second", tag, summaries, full=full)


def record_second(state, primary, proof, summaries, *, full, snapshot=None):
    now = int(time.time())
    # Restic can reuse the same snapshot ID; wall-clock seconds are not a generation.
    snapshot = snapshot or state["snapshots"]["second"]
    if full:
        state.setdefault("lastRestored", {})["second"] = snapshot
    coverage = state.get("secondary", {}).get("coverage", {}).copy()
    for number in proof["sets"]:
        coverage[number] = dict(snapshot=snapshot, effective=proof.get("exports", {}).get(number, proof["captured"]),
                                restored=full)
    state.update(second_generation=secrets.token_hex(16), second_origin=primary, second_summaries=summaries,
                 secondary=dict(captured=proof["captured"], checked=now, sets=proof["sets"].copy(),
                                missing=proof.get("missing", []), coverage=coverage,
                                exports=proof.get("exports", {}).copy(),
                                full=now if full else state["secondary"]["full"], restored=full))
    state.pop("away", None)
    state.pop("second_failure", None)
    state.pop("second_pending", None)


def update_second(state, *, manual):
    # A returned drive is no longer away, even if a mount or copy fails. Retain the
    # previous verified snapshot, origin and comparison hashes until success.
    if manual and state["answers"]["second"] == "rotation":
        state.pop("away", None)
    state["second_failure"] = True
    desk.store(state)
    require(routes.preview(state, copy_only=True) == state["deployment"], "Check the paired destinations.")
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


def job(nonce):
    with desk.locked() as state:
        claim = state.get("request", {})
        require(claim.get("nonce") == nonce and 0 <= claim["expires"] - time.time() <= 300,
                "Expired request. Review the current plan again.")
        del state["request"]
        desk.store(state)
        require(lifecycle.installed() and desk.approved(state), "Check addon and approval.")
        if claim["action"] == "refresh":
            require(claim["ticket"] and claim["ticket"] == desk.view(state)["refresh"])
            return update_second(state, manual=True)
        require(claim["action"] == "proof" and not state.get("schedule"), "Pause automation first.")
        return prove_locked(state, claim["ticket"])


def prove(ticket):
    with desk.locked() as state:
        return prove_locked(state, ticket)


def prove_locked(state, ticket):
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
        require(repo.path == Path(recipe["spec"][name]) / state["client"], "Repository changed.")
        rows = json.loads(restic(repo, name, "snapshots", "--json", snapshot_id))
        require(len(rows) == 1 and rows[0]["id"] == snapshot_id, "Snapshot no longer available.")


def authorize(state):
    state.pop("automatic", None)
    state.pop("automaticCheck", None)
    state.pop("paused", None)
    state.pop("interrupted", None)
    state["schedule"] = desk.digest(state["deployment"])
    desk.store(state)


def tick():
    with desk.locked() as state:
        if not state.get("schedule"):
            return desk.view(state)
        require(lifecycle.installed(), "Reapply the addon before running scheduled work.")
        mode, triggered = lifecycle.observe()
        require(mode not in ("changed", "failed"), "Check the timer configuration and failed service.")
        state["heartbeat"] = time.time()
        phase = "drift"
        try:
            recipe = routes.preview(state, primary_only=True)
            require(state["schedule"] == desk.digest(recipe) and recipe == state["deployment"], "Review drift.")
            elapsed = time.time() - state["proof"]["captured"]
            require(elapsed >= 0, "Check clock.")
            if state.get("pending", {}).get("attempts", 0) >= 3:
                return desk.view(state)
            if state.get("pending") or elapsed >= state["answers"]["rpo"] * 1800:
                phase = "capture-or-verification-failed"
                snapshot(state, recipe)
                if triggered:
                    state["automatic"] = state["proof"]["checked"]
            if triggered:
                state["automaticCheck"] = int(time.time())
            desk.store(state)
            if state["answers"]["second"] in ("remote", "provider") and (
                    state.get("second_origin") != state["snapshots"]["primary"] or state.get("second_failure")):
                attempt = state.get("second_pending", {})
                if attempt.get("tag") == state["tag"] and attempt.get("attempts", 0) >= 3:
                    return desk.view(state)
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


# First match wins. Only these fixed instructions can reach a shared screen.
NOTICE_ACTIONS = {
    "automation-interrupted": "Automation interrupted. Review, verify and restart in private setup or pause.",
    "retry-held": "Primary retries stopped. Pause automation, check storage and retry verification in setup.",
    "capacity": "Not enough space. Free space on this computer or the backup disk. Keep existing copies.",
    "drift": "Backup setup changed or storage unavailable. Reconnect the original disk and check private Status.",
    "primary-integrity-or-restore-failed": "Primary integrity or restore check failed. Keep older copies and review private Status.",
    "repository-failed": "Primary backup failed. Check storage access and the repository password in private setup.",
    "capture-failed": "Primary capture failed. Reconnect sources and refresh exports.",
    "second-retry-held": "Second copy retries stopped. Check server access before the next primary backup.",
    "second-refresh-failed": "Second copy refresh failed. Check the connection and available space before retrying.",
    "second-copy-failed": "Second copy failed. Check the destination and retry verification in setup.",
    "verification-pending": "Primary verification pending. Keep storage connected for the next check.",
    "second-overdue": "Second copy overdue. Reconnect storage and refresh the copy.",
    "partial": "Backup incomplete. Reconnect missing sources and refresh exports.",
    "export-stale": "Export overdue. Refresh the complete export for the next backup.",
    "stale": "Primary backup overdue. Reconnect storage and refresh exports.",
    "owner-drill-due": "Test a restore and record your rehearsal privately.",
}


def notice(alerts=None):
    """Best effort even with the cockpit off. No data or ticket in journal/notification."""
    try:
        with desk.locked() as state:
            if alerts is None:
                # Failed tick: use its stored classification, never exception text.
                alerts = [state.get("failure", "worker-failed")]
                if state.get("pending", {}).get("attempts", 0) >= 3:
                    alerts.append("retry-held")
            if not alerts:
                if state.pop("notice", None):
                    desk.store(state)
                return
            last = state.get("notice", {})
            now = time.time()
            code = next((key for key in NOTICE_ACTIONS if key in alerts), "worker-failed")
            if last.get("code") == code and 0 <= now - last["time"] < 86400:
                return
            action = NOTICE_ACTIONS.get(code, "Check connections, space and private Status before retry.")
            subprocess.run(["/usr/bin/notify-send", "Recovery desk", action],
                           timeout=5, capture_output=True, check=True)
            state["notice"] = dict(code=code, time=now)
            desk.store(state)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # The private alert and the service exit status still stand.
