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
never read; the pass after that replaces the originals with links to the new files, so a box put back on an
earlier release still finds its switches there.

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
def in_use(manifest: Path, required: bool = True) -> Iterator[None]:
    """Held by whoever resolves a path here and writes to it later, so the move cannot land in between.
    Raises OSError when it cannot be held; `required=False` goes on without it, for the runner, whose
    jobs must still run and which is the only one that moves."""
    if not _installed(manifest):
        yield
        return
    with contextlib.ExitStack() as held:
        try:
            _jobs_dir().mkdir(parents=True, exist_ok=True)
            # flock is in here too: a home on a network drive may have no locks at all
            fcntl.flock(held.enter_context(open(_jobs_dir() / "in-use.lock", "w")), fcntl.LOCK_SH)
        except OSError:
            if required:
                raise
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
    said: list[str] = []  # filled as it goes: what was already done is said even when the rest fails
    try:
        if not _moved(manifest):
            if not (_jobs_dir() / "move-asked").exists():
                return []
            if waits := OLD_CODE(manifest.resolve().parents[1]):
                return [_stuck(f"job files not moved yet: {waits}")]
        elif not _marker().stat().st_size:
            _link_old_places(manifest)  # moved and tidied: every pass from then on
            said = _left_behind(manifest)
            _stuck_since().unlink(missing_ok=True)
            return said
        with open(_jobs_dir() / "in-use.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return [_stuck("job files not moved yet: in use by a job started by hand or a save in the panel")]
            # Asked again under the lock: another pass may have just moved them.
            (_tidy if _moved(manifest) else _move)(manifest, said)
        _stuck_since().unlink(missing_ok=True)
        return said
    except (OSError, ValueError) as err:  # never a reason to run no job at all
        return [*said, _stuck(f"job files: {err}; still read from {state(manifest)}")]


def _stuck_since() -> Path:
    return _jobs_dir() / "move-stuck"


def _stuck(line: str) -> str:
    """The line for the log; once a day while it goes on, one for the owner."""
    since = _stuck_since()
    try:
        if not since.exists():
            since.touch()
        elif time.time() - since.stat().st_mtime > 86400:
            since.touch()
            return CHECK + line
    except OSError:
        return line  # no way to know how long, and every pass would be too often
    return line


def _left_behind(manifest: Path) -> list[str]:
    """Settings beside the manifest after the move come from an older release that ran here since: said
    once for each content, for they hold switches nothing reads."""
    original, told = manifest.with_name(SETTINGS), _jobs_dir() / "left-behind"
    if _links_to(original, settings(manifest)) or not original.is_file():
        told.unlink(missing_ok=True)  # the same content left again later is news again
        return []
    digest = _digest(original)
    if settings(manifest).is_file() and digest == _digest(settings(manifest)):
        return []
    if told.is_file() and told.read_text(encoding="utf-8") == digest:
        return []
    _write(told, digest)
    return [f"{CHECK}{original} was written after the move and is no longer read; if it holds the settings you "
            f"want, keep a copy of {settings(manifest)} and move it over that file, which it replaces whole; "
            "else delete it"]


def _move(manifest: Path, said: list[str]) -> None:
    copied = {}
    # The settings go last: a move that fails before them has put nothing in their new place.
    for source in sorted(_originals(manifest), key=lambda p: p.name == SETTINGS):
        target = Path.home() / ".config/pronis" / SETTINGS if source.name == SETTINGS else _jobs_dir() / source.name
        if source.name == SETTINGS and target.exists() and _digest(target) != _digest(source):
            aside = target.with_name(f"{SETTINGS}.before-{time.strftime('%Y%m%dT%H%M%S')}")
            os.replace(target, aside)
            said.append(f"{CHECK}the job settings already in {target.parent} were replaced by the ones this box "
                        f"was using, and kept as {aside.name}")
        copied[source.name] = _digest(source)
        _copy(source, target)
        said.append(f"copied {source} to {target}")
    _write(_marker(), json.dumps(copied))
    (_jobs_dir() / "move-asked").unlink(missing_ok=True)


def _tidy(manifest: Path, said: list[str]) -> None:
    """Replace the originals the move copied with links, one pass later so no reader is left holding an
    old path. One that changed since was written by something still on the old code: kept, and said once."""
    text = _marker().read_text(encoding="utf-8")
    if not text:
        return
    copied = json.loads(text)
    if not isinstance(copied, dict):
        raise ValueError(f"{_marker()} does not hold the list of moved files")
    changed = []  # said only once the marker is cleared, or a failing tidy repeats it on every pass
    for name, digest in copied.items():
        original = manifest.with_name(name)
        target = settings(manifest) if name == SETTINGS else state(manifest) / name
        if _links_to(original, target) or not original.is_file():  # a tidy cut off before its end
            continue
        if _digest(original) == digest:
            if original.suffix not in (".toml", ".json") or not _link(original, target):
                original.unlink()
        elif name != SETTINGS:  # _left_behind says the settings
            changed.append(f"{CHECK}{original} changed after it was moved and is no longer read; copy what you need "
                           f"into {state(manifest) / name}")
    for lock in (manifest.with_name(SETTINGS + ".lock"), *manifest.parent.glob("jobs_*.json.lock")):
        lock.unlink(missing_ok=True)
    _link_old_places(manifest)
    _write(_marker(), "")
    said += changed
    said += _left_behind(manifest)


def _link_old_places(manifest: Path) -> None:
    """An earlier release reads only beside the manifest, and would run the jobs switched off if it found
    nothing there. On every pass, for a cleaned checkout loses the links, and must have them again before
    an update could put it back. The settings get theirs before there are any: the first switch may come later."""
    for target in (settings(manifest), *_jobs_dir().glob("jobs_*.json")):
        with contextlib.suppress(OSError):  # there already, or refused: the next pass tries again
            manifest.with_name(target.name).symlink_to(target)


def _links_to(old: Path, new: Path) -> bool:
    return old.is_symlink() and os.readlink(old) == str(new)


def _link(old: Path, new: Path) -> bool:
    """Swap a file for a link in one step, so `old` is never missing; False when it cannot be done."""
    tmp = old.with_name(old.name + ".tmp")
    try:
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(new)
        os.replace(tmp, old)
    except OSError:
        return False
    return True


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
