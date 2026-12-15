"""Keeps the client laptop's anneal-memory episodes flowing into the server's store.

The server (the Galaxy Book) holds the one real store and is the only box that
wraps. The client records into its own local store and reconciles here, through
the `dot-levain` Syncthing folder both boxes already share; there is no ssh.
Two halves, one per box, picked by hostname when no subcommand is given (the job
runner passes none):

`push` (client): copy `memory.db` and `memory.db-wal` as plain files into a temp
dir, run `anneal-memory export` against the COPY, and write the export to
`~/.levain/sync/<hostname>.json` (temp name, then rename). Only the client writes
that file, which is what makes it safe to carry over Syncthing. An export whose
episode ids match the file already there is not rewritten.

`import` (server): for each other box's file in that directory that changed
since it was last imported, and only while no process holds the live
`memory.db`, run `anneal-memory import`. The file is left in place: it belongs
to the client, and deleting it would sync the deletion back.

The server also publishes its `memory.continuity.md` as
`~/.levain/sync/<hostname>.continuity.md` when its text changed. Only the server
wraps, but anneal 4.x re-projects a continuity file from the store that opens it,
so the server's file synced in place would be overwritten on the client; under
its own name it reaches the client, whose levain session-start hook points there.
Reading the projected file never opens the store, so this runs even while held.

Why a copy: a second process opening a store that an `anneal-memory serve` holds
unlinks its WAL, and every later write by that server then lands in a deleted
inode with no error. The client's own store may have a serve running too, so even
the client never opens its live file. The server cannot copy, so it refuses to
import while any holder exists and the files wait.

Import carries episodes only (ids preserved, a repeat is skipped), not
associations, continuity or wrap history; that is why only the server wraps.

Which box is the server: `[anneal_sync] server_host` in `background/dream.local.toml`
(or ANNEAL_SYNC_SERVER_HOST); unset, the job does nothing. Other env, read when
called: ANNEAL_SYNC_STORE, ANNEAL_SYNC_DIR, ANNEAL_SYNC_STATE,
ANNEAL_SYNC_HOSTNAME, ANNEAL_SYNC_CLI.

stdlib only. Run it: `background/anneal_sync.py [push|import]`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

#: The owner's overlay, gitignored and carried to both boxes by Syncthing.
OVERLAY = Path(__file__).with_name("dream.local.toml")


def server_host() -> str | None:
    """The hostname that wraps: `ANNEAL_SYNC_SERVER_HOST`, else `[anneal_sync]
    server_host` in the overlay. A hostname never goes in a tracked file."""
    explicit = os.environ.get("ANNEAL_SYNC_SERVER_HOST")
    if explicit:
        return explicit
    try:
        overlay = tomllib.loads(OVERLAY.read_text())
    except FileNotFoundError:
        return None
    return overlay.get("anneal_sync", {}).get("server_host")


def _home() -> Path:
    return Path.home()


def _hostname() -> str:
    return os.environ.get("ANNEAL_SYNC_HOSTNAME") or os.uname().nodename


def _store() -> Path:
    return Path(os.environ.get("ANNEAL_SYNC_STORE") or _home() / ".levain/.levain/memory.db")


def _sync_dir() -> Path:
    return Path(os.environ.get("ANNEAL_SYNC_DIR") or _home() / ".levain/sync")


def _state() -> Path:
    return Path(os.environ.get("ANNEAL_SYNC_STATE") or _home() / ".local/state/anneal-sync/state")


def find_cli() -> str:
    """The pinned `~/.local/bin/anneal-memory`; never levain's pipx copy, which is 0.9.9 and cannot open a 4.x store."""
    explicit = os.environ.get("ANNEAL_SYNC_CLI")
    if explicit:
        return explicit
    for cand in (_home() / ".local/bin/anneal-memory", shutil.which("anneal-memory")):
        if cand and Path(cand).is_file():
            return str(cand)
    raise FileNotFoundError("anneal-memory CLI not found")


def holders(db: Path) -> list[int]:
    """PIDs with `db` open, found by the link target of their fds, never by name.

    Reads /proc only; an fd we may not read is skipped, which on the owner's own
    processes (the only ones that open the store) never happens.
    """
    target = os.path.realpath(db)
    found = []
    for fd_dir in Path("/proc").glob("[0-9]*/fd"):
        try:
            for fd in fd_dir.iterdir():
                if os.path.realpath(fd) == target:
                    found.append(int(fd_dir.parent.name))
                    break
        except OSError:
            continue
    return found


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def _export_copy(store: Path) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "memory.db"
        shutil.copyfile(store, copy)
        wal = store.with_name(store.name + "-wal")
        if wal.is_file():
            shutil.copyfile(wal, copy.with_name("memory.db-wal"))
        out = Path(tmp) / "export.json"
        subprocess.run(  # noqa: S603
            [find_cli(), "--db", str(copy), "export", "-o", str(out)],
            check=True, capture_output=True, timeout=120,
        )
        return out.read_bytes()


def _ids_digest(payload: bytes) -> str:
    ids = sorted(e["id"] for e in json.loads(payload)["episodes"])
    return hashlib.sha256(json.dumps(ids).encode()).hexdigest()


def push() -> int:
    store = _store()
    if not store.is_file():
        print(f"anneal-sync: no store at {store}")
        return 0
    payload = _export_copy(store)
    out = _sync_dir() / f"{_hostname()}.json"
    if out.is_file() and _ids_digest(out.read_bytes()) == _ids_digest(payload):
        print("anneal-sync: no new episodes since the last push")
        return 0
    # The temp name starts with a dot, so the importer never reads half a file.
    tmp = out.with_name(f".{out.name}.tmp")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(payload)
    tmp.replace(out)
    print(f"anneal-sync: wrote {out}")
    return 0


def publish_continuity() -> None:
    source = _store().with_name("memory.continuity.md")
    if not source.is_file():
        return
    text = source.read_bytes()
    out = _sync_dir() / f"{_hostname()}.continuity.md"
    if out.is_file() and out.read_bytes() == text:
        return
    # The dot-led temp name keeps Syncthing and readers off a half-written file.
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.tmp")
    tmp.write_bytes(text)
    tmp.replace(out)
    print(f"anneal-sync: published {out.name}")


def import_sync() -> int:
    publish_continuity()
    own = _hostname()
    pending = []
    for path in sorted(_sync_dir().glob("*.json")):
        if path.name.startswith(".") or path.stem == own:
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        mark = _state() / f"imported-{path.stem}"
        if not (mark.is_file() and mark.read_text().strip() == digest):
            pending.append((path, mark, digest))
    if not pending:
        return 0
    store = _store()
    # ponytail: a serve starting between this scan and the import is not caught;
    # a lock the server's serve would have to honour is the upgrade.
    held = holders(store)
    if held:
        print(f"anneal-sync: store held by pid {held}, {len(pending)} file(s) wait")
        return 0
    for path, mark, digest in pending:
        done = subprocess.run(  # noqa: S603
            [find_cli(), "--db", str(store), "import", str(path)],
            capture_output=True, text=True, timeout=120,
        )
        if done.returncode != 0:
            print(f"anneal-sync: import of {path.name} failed, retried next run: {done.stderr.strip()}")
            continue
        _write_atomic(mark, digest.encode())
        print(f"anneal-sync: {path.name}: {done.stdout.strip().splitlines()[-1]}")
    return 0


def main(argv: list[str]) -> int:
    server = server_host()
    if not server:
        print("anneal-sync: no server set ([anneal_sync] server_host in dream.local.toml), nothing to do")
        return 0
    on_server = _hostname() == server
    cmd = argv[0] if argv else ("import" if on_server else "push")
    if cmd == "push" and on_server:
        print("anneal-sync: refusing to push from the server")
        return 0
    if cmd == "import" and not on_server:
        print("anneal-sync: refusing to import on a box that is not the server")
        return 0
    if cmd not in ("push", "import"):
        print("usage: anneal_sync.py [push|import]", file=sys.stderr)
        return 2
    return push() if cmd == "push" else import_sync()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
