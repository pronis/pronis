#!/usr/bin/env python3
"""Empty caches that refill themselves: the Background panel's `clean-caches` job.

Each step frees room that a program rebuilds when it needs it, and skips itself on a box
without that program:

- Stremio's stream cache (the Flatpak's and a native install's) while no stream plays, and
  its web cache while Stremio is closed; its `data/` folder, which holds the login, stays.
- `uv cache prune`: unpacked packages no environment uses any more.
- Files in the temporary folder that belong to this user and were neither changed nor read
  for `PRONIS_CLEAN_TMP_DAYS` days (7 when unset), then the folders that leaves empty. On a
  box where /tmp is on disk, not in memory, nothing else empties it before a reboot.
- Docker: dangling images and build cache older than the same number of days.

Run by `runner.py`, nightly from the hour the panel sets; by hand:
`engine/.venv/bin/python background/clean_caches.py`. Prints what it freed and writes the
same line to the job's report.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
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
        if cache.is_dir():
            freed += size(cache)
            shutil.rmtree(cache, ignore_errors=True)
    return freed


def clean_tmp(root: Path, days: float, now: float | None = None, uid: int | None = None) -> int:
    """Delete this user's files under `root` untouched for `days`, then the folders left empty."""
    cutoff = (now or time.time()) - days * 86400
    uid = os.getuid() if uid is None else uid
    freed, emptied = 0, set()
    for parent, dirs, files in os.walk(root, topdown=False):
        for name in files:
            path = os.path.join(parent, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            # A socket or fifo belongs to something running; only plain files and links go.
            if st.st_uid != uid or not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                continue
            if max(st.st_mtime, st.st_atime) < cutoff:
                try:
                    os.remove(path)
                    freed += st.st_size
                    emptied.add(parent)
                except OSError:
                    pass
        for name in dirs:
            path = os.path.join(parent, name)
            try:
                st = os.lstat(path)
                # Deleting inside a folder makes it look new, so one this pass emptied goes too.
                if st.st_uid == uid and stat.S_ISDIR(st.st_mode) and (
                        st.st_mtime < cutoff or path in emptied):
                    os.rmdir(path)  # refuses a folder that still holds anything
                    emptied.add(parent)
            except OSError:
                pass
    return freed


def run(cmd: list[str]) -> bool:
    """Run `cmd` if its program is installed; whether it ran and succeeded."""
    if not shutil.which(cmd[0]):
        return False
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=COMMAND_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0  # uv reports on stderr, so the output says nothing


def main() -> int:
    raw = pronis_env("PRONIS_CLEAN_TMP_DAYS") or str(DEFAULT_DAYS)
    try:
        days = float(raw)
    except ValueError:
        days = 0
    if days < 1:
        print(f"clean-caches: {raw!r} is not a number of days from 1", file=sys.stderr)
        return 2
    lines = []
    freed = clean_stremio()
    if freed:
        lines.append(f"Stremio cache {freed / 1e9:.1f} GB")
    freed = clean_tmp(Path(tempfile.gettempdir()), days)
    if freed:
        lines.append(f"temporary files {freed / 1e9:.1f} GB")
    if run(["uv", "cache", "prune"]):
        lines.append("uv cache pruned")
    images = run(["docker", "image", "prune", "-f"])
    if run(["docker", "builder", "prune", "-f", "--filter", f"until={int(days * 24)}h"]) or images:
        lines.append("Docker dangling images and old build cache")
    said = "Cleaned: " + ", ".join(lines) + "." if lines else "Nothing to clean."
    print(said)
    report = pronis_env("PRONIS_JOB_REPORT")
    if report and lines:
        Path(report).write_text(said, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
