"""Capture only explicit curated handoffs. Nothing searches for private material."""

import contextlib
import hashlib
import os
import shutil
import sqlite3
import stat
import time
from pathlib import Path

from . import desk
from .policy import require


def _raise(error):
    raise error


def tree(source, target=None, fresh=None, limit=None):
    manifest, size, oldest = {}, 0, time.time()
    device = source.stat().st_dev
    for folder, dirs, files, parent in os.fwalk(source, onerror=_raise):
        relative = Path(folder).relative_to(source)
        for name in dirs + files:
            info = os.stat(name, dir_fd=parent, follow_symlinks=False)
            require(not name.startswith(".") and info.st_dev == device and info.st_uid == os.getuid()
                    and not info.st_mode & 0o022 and (stat.S_ISDIR(info.st_mode) or
                    (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)),
                    "Curate a handoff without hidden entries, links, mounts, shared or special files.")
        if target is not None and relative.parts:
            (target / relative).mkdir(mode=0o700)
        for name in files:
            label = str(relative / name)
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as src, contextlib.ExitStack() as stack:
                before = os.fstat(fd)
                require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_uid == os.getuid())
                require(limit is None or size + before.st_size <= limit, "Set exceeds size estimate. Review capacity.")
                oldest = min(oldest, before.st_mtime)
                if fresh is not None:
                    require(before.st_size > 0, "An export file is empty.")
                    require(0 <= time.time() - before.st_mtime <= fresh, "Refresh the entire export first.")
                out = stack.enter_context((target / label).open("xb")) if target else None
                checksum = hashlib.sha256()
                start = size
                while True:
                    remaining = limit - size if limit is not None else 1024 * 1024
                    block = src.read(min(1024 * 1024, remaining + 1))
                    if not block:
                        break
                    size += len(block)
                    require(limit is None or size <= limit, "Set exceeds size estimate. Review capacity.")
                    checksum.update(block)
                    if out:
                        out.write(block)
                require(size - start == before.st_size and os.fstat(fd).st_ctime_ns == before.st_ctime_ns,
                        "A file changed during capture.")
                manifest[label] = checksum.hexdigest()
            if target:
                os.utime(target / label, ns=(before.st_atime_ns, before.st_mtime_ns))
    require(size, "A required handoff is empty.")
    result = dict(count=len(manifest), bytes=size, hash=desk.digest(manifest))
    if fresh is not None:
        result["exported"] = int(oldest)
    return result


def verify(source):
    return tree(source)


def take(source, stage, method, hours, *, limit=None):
    stage.mkdir(mode=0o700)  # Only clean up a directory this call created.
    try:
        if method != "sqlite":
            return tree(source, stage, hours * 3600 if method == "export" else None, limit)
        return sqlite_copy(source, stage, limit)
    except BaseException:
        shutil.rmtree(stage)
        raise


def sqlite_copy(source, stage, limit):
    require(limit is None or source.stat().st_size <= limit, "Database exceeds size estimate.")
    deadline = time.monotonic() + 300

    def progress(status, remaining, total):
        require(total <= pages and (limit is None or total * page_size <= limit), "Database exceeds size estimate.")
        require(time.monotonic() < deadline, "Database remained busy.")

    with contextlib.closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src, \
            contextlib.closing(sqlite3.connect(stage / "database.sqlite")) as dst:
        src.execute("PRAGMA trusted_schema=OFF")
        dst.execute("PRAGMA trusted_schema=OFF")
        # Pin the source read transaction before sizing, including committed WAL pages.
        # A concurrent writer cannot make the measured snapshot grow between batches.
        src.execute("BEGIN")
        src.execute("SELECT count(*) FROM sqlite_schema").fetchone()
        pages = src.execute("PRAGMA page_count").fetchone()[0]
        page_size = src.execute("PRAGMA page_size").fetchone()[0]
        require(limit is None or pages * page_size <= limit, "Database exceeds size estimate.")
        require(pages > 0, "Database is empty.")
        dst.execute(f"PRAGMA page_size={page_size}")
        dst.execute(f"PRAGMA max_page_count={pages}")
        src.backup(dst, pages=min(pages, 32), progress=progress)
        require((stage / "database.sqlite").stat().st_size == pages * page_size, "Database size changed.")
        require(dst.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity failed.")
    return tree(stage, limit=limit)
