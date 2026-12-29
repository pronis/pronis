"""Where this box keeps the Background jobs' settings and state, and the one move that put them there (D.218).

`jobs.toml` ships with the code. What belongs to the box does not: the panel's switches are in
`~/.config/pronis/jobs.local.toml`, what ran and when in `~/.local/state/pronis/jobs/jobs_*.json`.
Earlier releases kept both beside `jobs.toml`, inside the checkout, where a fresh clone or
`git clean -fdX` loses them. Every reader asks `settings` and `state` here: they answer the old
place until `~/.config/pronis/job-files-moved` exists, so an update alone changes nothing. That marker
is beside the settings it makes readable: losing the state folder must not hide them.

The move has two halves. `install.sh` runs `python3 background/job_files.py ask`, which records the
request and prints what will move. The runner does it at the start of its next pass, the one moment
no pass is halfway through these files. It copies, then writes the marker, so a move cut off is
never read; the pass after that removes the originals.

A manifest other than the installed one (a worktree, a test) keeps its files beside it.
Stdlib only: surface runs this source by path (`dreamfile.py`).
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

SETTINGS = "jobs.local.toml"


def _jobs_dir() -> Path:
    return Path.home() / ".local/state/pronis/jobs"


def _marker() -> Path:
    return Path.home() / ".config/pronis/job-files-moved"


def _installed(manifest: Path) -> bool:
    return manifest.expanduser().resolve() == (
        Path.home() / ".local/share/pronis/root/background/jobs.toml").resolve()


def _moved(manifest: Path) -> bool:
    return _marker().exists() and _installed(manifest)


def settings(manifest: Path) -> Path:
    """The file holding this box's own job settings."""
    return Path.home() / ".config/pronis" / SETTINGS if _moved(manifest) else manifest.with_name(SETTINGS)


def state(manifest: Path) -> Path:
    """The folder holding the runner's `jobs_*.json`."""
    return _jobs_dir() if _moved(manifest) else manifest.parent


@contextlib.contextmanager
def in_use(manifest: Path) -> Iterator[None]:
    """Held by whoever resolves a path here and writes to it later, so the move cannot land in between."""
    if not _installed(manifest):
        yield
        return
    try:
        _jobs_dir().mkdir(parents=True, exist_ok=True)
        lock = open(_jobs_dir() / "in-use.lock", "w")
    except OSError:  # nothing can be moved into such a folder either, and the jobs must still run
        yield
        return
    with lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        yield


def _originals(manifest: Path) -> list[Path]:
    found = [manifest.with_name(SETTINGS), *sorted(manifest.parent.glob("jobs_*.json*"))]
    return [p for p in found if p.is_file() and p.suffix not in (".lock", ".tmp")]


def ask(manifest: Path) -> None:
    """Setup's half: record that this box's files may move, and say so."""
    if not _installed(manifest) or _moved(manifest):
        return
    _jobs_dir().mkdir(parents=True, exist_ok=True)
    asked = _jobs_dir() / "move-asked"
    first = not asked.exists()
    asked.touch()
    if first and _originals(manifest):
        print(f"the Background jobs' settings move from {manifest.with_name(SETTINGS)} to "
              f"~/.config/pronis/{SETTINGS}, and their history to ~/.local/state/pronis/jobs, "
              "when the background jobs next run")


def _old_code(root: Path) -> str:
    """What may still write to the old place because it predates this module; "" when nothing does.
    An answer systemd does not give counts as still running."""
    from machine.sync import git_sync

    # A Run now is its own unit: one started before the update outlives the cockpit's restart.
    runs = git_sync.systemctl("list-units", "pronis-job-*.service", "--no-legend", "--plain")
    if runs.returncode or runs.stdout.strip():
        return "a job started by hand is running"

    code = root / "surface/src/surface/dreamfile.py"
    try:
        known = "job_files" in code.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    started = git_sync.unit_started("pronis-surface.service")
    if started is None:
        stopped = git_sync.systemctl("is-active", "pronis-surface.service").stdout.strip() in ("inactive", "failed")
    else:
        stopped = started > code.stat().st_mtime
    return "" if known and stopped else "the cockpit has not restarted on the new code"


OLD_CODE = _old_code
#: Starts a line the owner must act on; the runner sends those to the Activity panel.
CHECK = "check the Background panel: "


def move(manifest: Path) -> list[str]:
    """The runner's half, at the start of a pass; returns what to say. A move that cannot happen
    now leaves everything where it was, for the next pass."""
    if not _installed(manifest):
        return []
    try:
        if not _moved(manifest):
            if not (_jobs_dir() / "move-asked").exists():
                return []
            if waits := OLD_CODE(manifest.resolve().parents[1]):
                return [f"job files not moved yet: {waits}"]
        elif not _marker().stat().st_size:
            return []  # moved and tidied: every pass from then on
        with open(_jobs_dir() / "in-use.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return ["job files not moved yet: in use by a job started by hand or a save in the panel"]
            # Asked again under the lock: another pass may have just moved them.
            return _tidy(manifest) if _moved(manifest) else _move(manifest)
    except (OSError, ValueError) as err:  # never a reason to run no job at all
        return [f"job files: {err}; still read from {state(manifest)}"]


def _move(manifest: Path) -> list[str]:
    copied, said = {}, []
    for source in _originals(manifest):
        target = Path.home() / ".config/pronis" / SETTINGS if source.name == SETTINGS else _jobs_dir() / source.name
        if source.name == SETTINGS and target.exists() and _digest(target) != _digest(source):
            aside = target.with_name(f"{SETTINGS}.before-{time.strftime('%Y%m%dT%H%M%S')}")
            os.replace(target, aside)
            said.append(f"{CHECK}the job settings already in {target.parent} were replaced by the ones this box "
                        f"was using, and kept as {aside.name}")
        copied[source.name] = _digest(source)
        _copy(source, target)
        said.append(f"moved {source} to {target}")
    _write(_marker(), json.dumps(copied))
    (_jobs_dir() / "move-asked").unlink(missing_ok=True)
    return said


def _tidy(manifest: Path) -> list[str]:
    """Remove the originals the move copied, one pass later so no reader is left holding an old path.
    One that changed since was written by something still on the old code: kept, and said once."""
    text = _marker().read_text(encoding="utf-8")
    if not text:
        return []
    copied, said = json.loads(text), []
    if not isinstance(copied, dict):
        raise ValueError(f"{_marker()} does not hold the list of moved files")
    for name, digest in copied.items():
        original = manifest.with_name(name)
        if not original.is_file():
            continue
        if _digest(original) == digest:
            original.unlink()
        else:
            said.append(f"{CHECK}{original} changed after it was moved and is no longer read; copy what you need "
                        f"into {settings(manifest) if name == SETTINGS else state(manifest) / name}")
    for lock in (manifest.with_name(SETTINGS + ".lock"), *manifest.parent.glob("jobs_*.json.lock")):
        lock.unlink(missing_ok=True)
    _write(_marker(), "")
    return said


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    os.close(fd)
    _publish(Path(tmp), target, lambda: shutil.copy2(source, tmp))


def _write(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    os.close(fd)
    _publish(Path(tmp), target, lambda: Path(tmp).write_text(text, encoding="utf-8"))


def _publish(tmp: Path, target: Path, fill) -> None:
    try:
        fill()
        with open(tmp, "rb") as written:
            os.fsync(written.fileno())
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    if sys.argv[1:] != ["ask"]:
        raise SystemExit("usage: job_files.py ask")
    ask(Path.home() / ".local/share/pronis/root/background/jobs.toml")
