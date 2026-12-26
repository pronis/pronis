#!/usr/bin/env python3
"""Empty caches that refill themselves: the Background panel's `clean-caches` job.

Each step frees room that a program rebuilds when it needs it, and skips itself on a box
without that program:

- Stremio's stream cache (the Flatpak's and a native install's) while no stream plays, and
  its web cache while Stremio is closed; its `data/` folder, which holds the login, stays.
- `uv cache prune`: unpacked packages no environment uses any more.
- Files in /tmp (`PRONIS_CLEAN_TMP_ROOT`) that belong to this user and were neither changed
  nor read (where the disk records reads) for `PRONIS_CLEAN_TMP_DAYS` whole days (7 when
  unset), then the folders that leaves empty. It stays on that disk, never enters a folder
  another user owns, a link or a mount, and keeps lock and pid files and folders. On a box where /tmp is on disk,
  not in memory, nothing else empties it before a reboot.
- Docker: dangling images and build cache older than the same number of days.

Run by `runner.py`, nightly from `start` for `window` in `jobs.toml`; by hand:
`engine/.venv/bin/python background/clean_caches.py`. Prints what it freed, and sends
a notice "Freed 7.2 GB" with that line when the runner runs it and it freed 100 MB or more;
a run that freed less but had a step fail leaves the line as the runner's quiet Activity row.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openjarvis.core.pronis import env as pronis_env

DEFAULT_DAYS = 7
HOME = Path.home()
#: The streaming server's cache, safe to empty while no stream plays.
STREMIO_STREAMS = (
    ".var/app/com.stremio.Stremio/.stremio-server/stremio-cache",
    ".stremio-server/stremio-cache",
)
#: The app's web cache, emptied only while no Stremio process is open at all.
STREMIO_WEB = (
    ".var/app/com.stremio.Stremio/cache/stremio",
    ".var/app/com.stremio.Stremio/cache/Smart Code ltd",
    ".cache/Smart Code ltd/stremio",
)
#: Files and folders a running program holds as a marker: deleting one lets a second copy start.
KEEP_SUFFIXES = (".lock", "-lock", ".pid")
KEEP_PREFIXES = ("Singleton",)  # Chromium and Electron profiles' SingletonLock, -Socket, -Cookie
#: Freed room below this is not worth a line in Activity.
REPORT_MIN_BYTES = 100_000_000
#: A command run here gets this long before it is given up on.
COMMAND_S = 600


def size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def stremio_processes(proc: Path = Path("/proc")) -> list[bytes]:
    found = []
    for pid in proc.iterdir():
        if pid.name.isdigit():
            try:
                cmdline = (pid / "cmdline").read_bytes()
            except OSError:
                continue
            if b"stremio" in cmdline.lower():
                found.append(cmdline)
    return found


def clean_stremio(home: Path = HOME, proc: Path = Path("/proc")) -> int:
    # The Flatpak keeps a `--gapplication-service` process alive all day, so a running app
    # cannot hold the stream cache back; only its streaming server (server.js) uses it.
    running = stremio_processes(proc)
    targets = [] if any(b"server.js" in c for c in running) else list(STREMIO_STREAMS)
    if not running:
        targets += STREMIO_WEB
    freed = 0
    for rel in targets:
        cache = home / rel
        if cache.is_dir() and not cache.is_symlink():
            before = size(cache)
            shutil.rmtree(cache, ignore_errors=True)
            freed += before - (size(cache) if cache.exists() else 0)
    return freed


def size_words(nbytes: int) -> str:
    return f"{nbytes / 1e9:.1f} GB" if nbytes >= 1e9 else f"{nbytes // 1_000_000} MB"


def unsafe_root(root: Path, home: Path) -> bool:
    """A wrong setting must not turn the sweep onto the person's own files."""
    home = home.resolve()
    return root == Path("/") or root == home or root in home.parents or home in root.parents


def kept(name: str) -> bool:
    return name.endswith(KEEP_SUFFIXES) or name.startswith(KEEP_PREFIXES)


def mounts(mountinfo: Path = Path("/proc/self/mountinfo")) -> set[str]:
    """Every mount point: a bind mount from the same disk keeps the disk's device number."""
    try:
        lines = mountinfo.read_text().splitlines()
    except OSError:
        return set()
    # Field 5 is the mount point; space, tab, newline and backslash are octal escapes (proc(5)).
    def unescape(path: str) -> str:
        return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), path)
    return {unescape(line.split()[4]) for line in lines if len(line.split()) > 4}


def clean_tmp(root: Path, days: int, now: float | None = None, uid: int | None = None,
              mounted: set[str] | None = None) -> int:
    """Delete this user's files under `root` untouched for `days`, then the folders left empty."""
    cutoff = (now or time.time()) - days * 86400
    uid = os.getuid() if uid is None else uid
    device = os.lstat(root).st_dev
    mounted = mounts() if mounted is None else mounted
    freed, emptied, folders = 0, set(), []
    for parent, dirs, files in os.walk(root):
        keep = []
        for name in dirs:
            path = os.path.join(parent, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                files.append(name)  # a link to a folder goes like any link, never followed
            # Another user's folder, or a mount (sshfs, a bind, an AppImage), is not entered.
            elif (st.st_uid == uid and st.st_dev == device and path not in mounted
                  and not kept(name)):
                keep.append(name)
                folders.append(path)
        dirs[:] = keep
        for name in files:
            path = os.path.join(parent, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            # A socket or fifo belongs to something running; only plain files and links go.
            if st.st_uid != uid or not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                continue
            # A link's own atime moves whenever a path through it is followed, so only mtime.
            used = st.st_mtime if stat.S_ISLNK(st.st_mode) else max(st.st_mtime, st.st_atime)
            if kept(name) or used >= cutoff:
                continue
            try:
                os.remove(path)
            except OSError:
                continue
            freed += st.st_size
            emptied.add(parent)
    for path in reversed(folders):  # deepest first
        try:
            # Deleting inside a folder makes it look new, so one this pass emptied goes too.
            if path in emptied or os.lstat(path).st_mtime < cutoff:
                os.rmdir(path)  # refuses a folder that still holds anything
                emptied.add(os.path.dirname(path))
        except OSError:
            pass
    return freed


def run(cmd: list[str]) -> bool | None:
    """Run `cmd`: None when its program is not installed, else whether it succeeded."""
    if not shutil.which(cmd[0]):
        return None
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=COMMAND_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0  # uv reports on stderr, so the output says nothing


def main() -> int:
    raw = pronis_env("PRONIS_CLEAN_TMP_DAYS") or str(DEFAULT_DAYS)
    try:
        days = int(raw)
    except ValueError:
        days = 0
    if days < 1:
        print(f"clean-caches: {raw!r} is not a whole number of days from 1", file=sys.stderr)
        return 2
    root = Path(pronis_env("PRONIS_CLEAN_TMP_ROOT") or "/tmp").resolve()
    if unsafe_root(root, HOME):
        print(f"clean-caches: will not sweep {root}: it is /, or the home folder, inside it or above it", file=sys.stderr)
        return 2
    lines, failed, total = [], [], 0
    for label, freed in (("Stremio cache", clean_stremio()),
                         ("temporary files", clean_tmp(root, days) if root.is_dir() else 0)):
        total += freed
        if freed:
            lines.append(f"{label} {size_words(freed)}")
    steps = (("uv cache", ["uv", "cache", "prune"]),
             ("Docker images", ["docker", "image", "prune", "-f"]),
             ("Docker build cache", ["docker", "builder", "prune", "-f", "--filter", f"until={days * 24}h"]))
    for label, cmd in steps:
        ok = run(cmd)
        if ok:
            lines.append(f"{label} pruned")
        elif ok is False:
            failed.append(label)
    said = ("Cleaned: " + ", ".join(lines) + "." if lines else "Nothing to clean.") + (
        f" Failed: {', '.join(failed)}." if failed else "")
    print(said)
    report = pronis_env("PRONIS_JOB_REPORT")  # set only when the runner runs it
    # A pruning tool says nothing of its size, so only measured room or a failure is news.
    if report and total >= REPORT_MIN_BYTES:
        try:  # a notice the person sees, not the runner's quiet row, so they learn what it freed
            from machine import (
                notify,  # here, so a broken notifier never stops the cleanup
            )

            notify.send(f"Freed {size_words(total)}", said, "low")
            return 0
        except Exception as err:  # noqa: BLE001 - surface and desktop both down: keep the row
            print(f"clean-caches: could not send the notice: {err}", file=sys.stderr)
    if report and (total >= REPORT_MIN_BYTES or failed):
        Path(report).write_text(said, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
