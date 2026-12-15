"""Per-box ownership of the cockpit snapshot. Never infer ownership from a running unit."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID


UNITS = Path(__file__).resolve().parents[1] / "machine/boot/units"
BOOT = Path("/proc/sys/kernel/random/boot_id")
TIMER = "pronis-observe.timer"
SERVICE = "pronis-observe.service"
DISABLED = "off: disabled job"


def state() -> Path:
    return Path.home() / ".local/state/pronis/observe-timer"


def phase() -> str:
    # Old runners may have loaded a whole pass before the upgrade. Only a different boot
    # proves those processes are gone. Never turn a failed probe into a second writer.
    try:
        try:
            choice = state().read_text().strip()
        except FileNotFoundError:
            return "blocked" if state().is_symlink() else "legacy"
        if choice in ("trial", "verified"):
            return choice
        return "waiting" if UUID(choice) == UUID(BOOT.read_text().strip()) else "trial"
    except (OSError, ValueError):
        return "blocked"


def owns() -> bool:
    return phase() not in ("legacy", "waiting")


def _sync(directory: Path) -> None:
    fd = os.open(directory, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _record(value: str) -> None:
    path = state()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        tmp = Path(f.name)
        f.write(value + "\n")
        f.flush()
        os.fsync(f.fileno())
    try:
        if value == "verified":
            tmp.replace(path)
        else:
            os.link(tmp, path)  # initial choice: never overwrite a concurrent decision
        _sync(path.parent)
    finally:
        tmp.unlink(missing_ok=True)


def _inode(path: Path) -> int | None:
    try:
        return path.stat().st_ino
    except FileNotFoundError:
        return None


def effective(spec: dict) -> dict:
    """Project a merged observer job for readers, without writing the owner's overlay."""
    if not owns():
        return spec
    reason = off_reason(spec)
    return {**spec, "trigger": "timer", "timer": TIMER, "gates": [], "enabled": not reason,
            "observer_status": reason or TIMER}


def off_reason(spec: dict) -> str:
    if spec.get("enabled") is False:
        return DISABLED
    # The panel may rewrite every priority when the owner drags another row. Once
    # independent the observer has no position in that queue.
    settings = {k: v for k, v in spec.items() if k != "description"}
    if owns():
        settings.pop("priority", None)
    if settings != {"repo": "~/.local/share/pronis/root", "entrypoint": "background/observe.py",
                    "trigger": "idle", "gates": [], "enabled": True, "independent_timer": TIMER}:
        return "off: incompatible observer job"
    return ""


def stock(manifest: Path) -> bool:
    # Check what the owner configured, not the timer projection consumers see.
    from trust import configured_jobs_table

    return not off_reason(configured_jobs_table(manifest).get("observe", {}))


def _unit_entries(units: Path):
    # Keep dangling enablement links: setup may be repairing a moved checkout.
    for entry in units.iterdir():
        yield entry
        if entry.name.endswith((".wants", ".requires")) and entry.is_dir():
            yield from entry.iterdir()


def new_box(manifest: Path) -> bool:
    """Called by the full installer BEFORE it creates any folders. Absence of config alone says nothing."""
    from machine.install.migrate_pronis import FOLDERS, LEGACY_NAME, SERVICE_FOLDERS

    home = Path.home()
    bases = {home / folder for folder in FOLDERS}
    for key in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR"):
        if os.environ.get(key):
            bases.add(Path(os.environ[key]))
    names = {LEGACY_NAME, "pronis", *(old for _, old, _ in SERVICE_FOLDERS)}
    evidence = [base / name for base in bases for name in names]
    if os.environ.get("OPENJARVIS_HOME"):
        evidence.append(Path(os.environ["OPENJARVIS_HOME"]).expanduser())
    evidence += [home / ".openjarvis", home / ".local/share/openjarvis",
                 Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share") / "openjarvis",
                 home / ".local/bin/pronis",
                 home / ".local/bin/haictl", manifest.with_name("jobs_status.json"),
                 manifest.with_name("jobs_last_run.json"), manifest.with_name("jobs.local.toml")]
    if any(os.path.lexists(p) for p in evidence):
        return False
    for base in bases:
        try:
            if any(p.name.startswith(("pronis-", f"{LEGACY_NAME}-", "pronis.", f"{LEGACY_NAME}."))
                   for p in _unit_entries(base / "systemd/user")):
                return False
        except FileNotFoundError:
            pass
    return True


def _show(unit: str) -> dict[str, str]:
    fields = "LoadState,ActiveState,UnitFileState,FragmentPath,DropInPaths,Wants,WantedBy,RequiredBy,Result"
    result = subprocess.run(["systemctl", "--user", "show", "--all", f"--property={fields}", unit],
                            capture_output=True, text=True, timeout=10)
    if result.returncode:
        return {}
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def status(manifest: Path) -> str:
    """The marker proves a past publication, never that a timer is armed today."""
    from trust import configured_jobs_table

    current = phase()
    if current == "blocked":
        return f"off: cannot determine schedule; check {state()}"
    spec = configured_jobs_table(manifest).get("observe", {})
    if current in ("legacy", "waiting"):
        if spec.get("enabled") is False:
            return DISABLED
        if current == "waiting":
            return "shared runner until the next normal reboot"
        if off_reason(spec):
            return "custom job; unchanged"
        return "shared runner; opt in to independent snapshots with `pronis observe-timer`"

    timer, service = _show(TIMER), _show(SERVICE)
    enabled = timer.get("UnitFileState", "unknown")
    active = timer.get("ActiveState", "unknown")
    unit = service.get("UnitFileState", "unknown")
    detail = f"{TIMER} {enabled}/{active}; service {unit}/{service.get('ActiveState', 'unknown')}"
    reason = off_reason(spec)
    if reason:
        return f"{reason}; {detail}"
    result = service.get("Result") or "unknown"
    if (enabled != "enabled" or active != "active" or timer.get("LoadState") != "loaded"
            or service.get("LoadState") != "loaded" or unit.startswith("masked")):
        return f"off or unavailable: {detail}; last result {result}"
    proof = "first publication verified" if current == "verified" else "awaiting first verified publication"
    return f"{detail}; last result {result}; {proof}"


def _login_target(units: Path) -> bool:
    # A scheduler started on its own says nothing about the next login. Verify both
    # the loaded dependency and its persistent link, not a transient enablement.
    target = _show("pronis.target")
    return (target.get("LoadState") == "loaded" and target.get("ActiveState") == "active"
            and target.get("UnitFileState") == "enabled"
            and Path(target.get("FragmentPath", "")).resolve() == UNITS / "pronis.target"
            and (units / "default.target.wants/pronis.target").resolve() == UNITS / "pronis.target"
            and "pronis-scheduler.timer" in target.get("Wants", "").split()
            and not any(p.name == "pronis-scheduler.timer" and p.parent not in (units, units / "pronis.target.wants")
                        for p in _unit_entries(units)))


def _ordinary(unit: str) -> bool:
    props = _show(unit)
    # Fedora's package-wide stop timeout policy does not change what runs or when.
    # Match the entire property: any additional drop-in still blocks adoption.
    allowed = ("",)
    if unit in ("pronis-scheduler.service", SERVICE):
        allowed = ("", "/usr/lib/systemd/user/service.d/10-timeout-abort.conf")
    # The shipped scheduler is linked and wanted by pronis.target, not separately enabled.
    if (props.get("LoadState") != "loaded" or props.get("DropInPaths") not in allowed
            or props.get("UnitFileState") not in ("linked", "enabled", "static")
            or Path(props.get("FragmentPath", "")).resolve() != UNITS / unit):
        return False
    if unit == "pronis-scheduler.timer":
        return (props.get("ActiveState") == "active" and not props.get("RequiredBy")
                and not (set(props.get("WantedBy", "").split()) - {"pronis.target"}))
    return unit == "pronis-scheduler.service" or props.get("ActiveState") == "inactive"


def adopt(manifest: Path, *, fresh: bool = False) -> int:
    current = phase()
    if current != "legacy":
        print(f"observe: {current}; leaving units unchanged")
        return int(current == "blocked")
    if not stock(manifest):
        print("observe: leaving disabled or customized job unchanged", file=sys.stderr)
        return 1
    units = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user"
    if not fresh and not _login_target(units):
        print("observe: unchanged; need pronis.target enabled at login, not a standalone scheduler", file=sys.stderr)
        return 1
    for unit in ("pronis-scheduler.timer", "pronis-scheduler.service", TIMER, SERVICE):
        if ((units / unit).resolve() != UNITS / unit or (units / f"{unit}.d").exists()
                or (not fresh and not _ordinary(unit))):
            print(f"observe: leaving schedule unchanged; check {unit} and its overrides", file=sys.stderr)
            return 1
    choice = "trial" if fresh else str(UUID(BOOT.read_text().strip()))
    wanted = units / "pronis.target.wants" / TIMER
    # The link is inert until the atomic choice below. An interrupted preparation keeps
    # the old runner, even after reboot; repeating the command finishes the preparation.
    wanted.parent.mkdir(parents=True, exist_ok=True)
    if not wanted.is_symlink():
        wanted.symlink_to(f"../{TIMER}")
    if wanted.resolve(strict=True) != UNITS / TIMER:
        raise ValueError(f"not the shipped timer: {wanted}")
    _sync(wanted.parent)
    _sync(units)
    _record(choice)
    print("observe: independent timer on the next start" if fresh else
          "observe: using the runner until the next normal reboot; no restart needed")
    return 0


def publish(manifest: Path) -> int:
    """Only the oneshot calls this. Use observe's actual destinations, including overrides."""
    from trust import configured_jobs_table

    current = phase()
    if current not in ("trial", "verified"):
        return int(current == "blocked")
    spec = configured_jobs_table(manifest).get("observe", {})
    if spec.get("enabled") is False:
        return 0  # An explicit opt-out is neither a failure nor a verified publication.
    if reason := off_reason(spec):
        print(f"observe: {reason}; not publishing", file=sys.stderr)
        return 1

    import observe

    snapshot = Path(os.environ.get("PRONIS_SNAPSHOT") or observe.DEFAULT_SNAPSHOT)
    shared = observe.BOXES / f"{os.uname().nodename}.json"
    verify = os.environ.get("TRIGGER_UNIT") == TIMER and current == "trial"
    if verify:
        before = _inode(snapshot), _inode(shared)
    result = observe.main([])
    if result or not verify:
        return result
    # Both files are replaced, not edited. A successful exit or an old snapshot alone isn't proof.
    local = json.loads(snapshot.read_text())
    box = json.loads(shared.read_text())
    if (_inode(snapshot) == before[0] or _inode(shared) == before[1]
            or not local.pop("boxes", None) or local != box
            or box.get("host") != os.uname().nodename or not box.get("generated")):
        print("observe: timer publication not verified", file=sys.stderr)
        return 1
    _record("verified")
    return 0


if __name__ == "__main__":
    jobs = Path(__file__).with_name("jobs.toml")
    if sys.argv[1:] == ["--publish"]:
        raise SystemExit(publish(jobs))
    if sys.argv[1:] == ["--is-new"]:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        raise SystemExit(0 if new_box(jobs) else 1)
    if sys.argv[1:] == ["--new-box"]:
        raise SystemExit(adopt(jobs, fresh=True))
    raise SystemExit(2)
