"""Display-only assessment. No lifecycle label grants permission to run anything."""

import os
import re
import subprocess
import time
from pathlib import Path

TIMER = "pronis-recovery.timer"
SERVICE = "pronis-recovery.service"


def manager(*args):
    runtime = f"/run/user/{os.getuid()}"
    if os.environ.get("XDG_RUNTIME_DIR") != runtime or not (Path(runtime) / "systemd/private").is_socket():
        raise OSError("No local user manager")
    return subprocess.run(["/usr/bin/systemctl", "--user", "--no-pager", "--no-ask-password", *args],
                          env={"XDG_RUNTIME_DIR": runtime, "HOME": str(Path.home()), "PATH": "/usr/bin"},
                          check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=3, text=True).stdout


def show_unit(name):
    properties = ("LoadState,FragmentPath,DropInPaths,NeedDaemonReload,ActiveState,UnitFileState,"
                  "LastTriggerUSecMonotonic,Triggers,Result,InvocationID,ExecMainPID")
    return dict(line.split("=", 1) for line in manager("show", "--all", "-p", properties, name).splitlines() if "=" in line)


def installed():
    from . import desk, worker

    folder = Path.home().resolve() / ".config/systemd/user"
    try:
        for name, content in ((TIMER, worker.TIMER), (SERVICE, worker.SERVICE)):
            path = folder / name
            desk.private(path)
            if path.read_bytes() != content.encode():
                return False
        return True
    except (OSError, ValueError):
        return False


def observe(*, require_recent=False):
    folder = Path.home().resolve() / ".config/systemd/user"
    try:
        timer, service = show_unit(TIMER), show_unit(SERVICE)
        for name, values in ((TIMER, timer), (SERVICE, service)):
            if not values or values.get("LoadState") != "loaded":
                return "unknown", False
            if (values.get("FragmentPath") != str(folder / name) or values.get("DropInPaths") != "" or
                    values.get("NeedDaemonReload") != "no"):
                return "changed", False
        if timer.get("Triggers") != SERVICE:
            return "changed", False
        if not service.get("Result") or not timer.get("ActiveState") or not timer.get("UnitFileState"):
            return "unknown", False
        if (timer["ActiveState"] == "failed" or service.get("ActiveState") == "failed" or
                service["Result"] != "success"):
            return "failed", False
        if timer.get("ActiveState") != "active" or timer.get("UnitFileState") != "enabled":
            return "inactive", False
        invocation = os.environ.get("INVOCATION_ID", "")
        stamp = int(timer.get("LastTriggerUSecMonotonic", "0"))
        elapsed = time.monotonic() - stamp / 1_000_000
        if require_recent and (stamp <= 0 or not 0 <= elapsed < 1800):
            return "unconfirmed", False
        triggered = (os.environ.get("TRIGGER_UNIT") == TIMER and stamp > 0 and
                     re.fullmatch(r"[a-f0-9]{32}", invocation) and invocation == service.get("InvocationID") and
                     service.get("ExecMainPID") == str(os.getpid()) and 0 <= elapsed <= 60)
        return "active", bool(triggered)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unknown", False


def describe(state, approved, alerts, now):
    proof = state.get("proof", {})
    armed = bool(state.get("schedule"))
    fresh = bool(proof and 0 <= now - proof["checked"] and
                 0 <= now - proof.get("full", 0) <= 30 * 86400 and
                 not {"stale", "export-stale", "full-check-due"}.intersection(alerts))
    files = installed()
    last = state.get("automatic")
    timer = observe(require_recent=bool(last))[0] if files else "unknown"
    result = dict(armed=armed, installed=files, timer=timer, lastAutomatic=last,
                  fresh=fresh, paused=bool(state.get("paused")))

    def show(stage, action):
        return dict(result, stage=stage, next=action)

    if not state.get("answers"):
        return show("not planned", "Start with Clues or add your devices by hand.")
    if not approved:
        return show("planned", "Resolve blockers and check every outstanding decision in Risks.")
    if state.get("failure"):
        return show("at risk", "Check the reported problem, mounts and handoffs. Repeat verification before relying on them.")
    if not proof:
        if state.get("prepared") == state["revision"]:
            return show("prepared", "Run the first backup and check a private restore in local setup.")
        return show("planned", "Open local setup to choose folders and protect the passwords.")
    if not fresh:
        return show("at risk", "Refresh old exports, check the clock and repeat the backup and restore check.")
    if result["paused"]:
        return show("paused", "No automatic captures. Recheck the plan and proof before restarting.")
    if not armed:
        return show("verified", "A restore succeeded. Save a recovery kit and choose whether to automate.")
    from . import worker
    if not worker.runtime_matches():
        alerts.append("runtime-changed")
        return show("at risk", "Worker files missing or changed. Review the installation privately.")
    if not files or timer in ("changed", "failed"):
        return show("at risk", "Check for changed automation files or a failed service before restarting.")
    if timer in ("unknown", "unconfirmed"):
        return show("degraded", "Cannot verify the local timer. Sign in on the owner desktop and refresh.")
    if timer == "inactive":
        return show("awaiting activation", "Review the timer in local setup. It is not both running and enabled.")
    if not last:
        return show("awaiting first run", "Timer active. Wait for a due automatic backup, then refresh.")
    if (alerts or not 0 <= now - last <= state["answers"]["rpo"] * 3600 or
            not 0 <= now - state.get("automaticCheck", 0) < 1800):
        return show("degraded", "Check the warnings and the last automatic run. Repeat the restore drill if due.")
    return show("operational", "Keep testing recovery and reviewing the remaining risks.")
