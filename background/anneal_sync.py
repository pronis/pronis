"""Keeps the client laptop's anneal-memory episodes flowing into the server's store.

The server (the Galaxy Book) holds the one real store and is the only box that
wraps. The client records into its own local store while offline and reconciles
here. Two halves, one per box, picked by hostname when no subcommand is given
(the job runner passes none):

`push` (client): copy `memory.db` and `memory.db-wal` as plain files into a temp
dir, run `anneal-memory export` against the COPY, and drop the export in the
server's inbox over ssh. Then pull the server's `memory.continuity.md` (and
`.meta.json`) down, temp file plus rename. Continuity never goes up.

`import` (server): for each inbox file, only while no process holds the live
`memory.db`, run `anneal-memory import` and move the file to `inbox/done/`.

Why a copy: a second process opening a store that an `anneal-memory serve` holds
unlinks its WAL, and every later write by that server then lands in a deleted
inode with no error. The client's own store may have a serve running too, so even
the client never opens its live file. The server cannot copy, so it refuses to
import while any holder exists and the files wait.

Import carries episodes only (ids preserved, a repeat is skipped), not
associations, continuity or wrap history; that is why only the server wraps.

Env (all read when called): ANNEAL_SYNC_SERVER_HOST (hostname that is the
server), ANNEAL_SYNC_SSH_TARGET (tailnet name), ANNEAL_SYNC_SSH (ssh command,
overridable for tests), ANNEAL_SYNC_STORE, ANNEAL_SYNC_INBOX, ANNEAL_SYNC_STATE,
ANNEAL_SYNC_HOSTNAME, ANNEAL_SYNC_CLI.

stdlib only. Run it: `background/anneal_sync.py [push|import]`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SERVER_HOST = os.environ.get("ANNEAL_SYNC_SERVER_HOST", "my-laptop")
SERVER_TARGET = os.environ.get("ANNEAL_SYNC_SSH_TARGET", "hai")
#: Remote paths are strings for the server's shell, which expands `~`.
REMOTE_INBOX = "~/.local/state/anneal-sync/inbox"
REMOTE_LEVAIN = "~/.levain/.levain"
CONTINUITY = ("memory.continuity.md", "memory.continuity.meta.json")
SSH_TIMEOUT = 60  # whole call; ConnectTimeout bounds the dial separately


def _home() -> Path:
    return Path.home()


def _hostname() -> str:
    return os.environ.get("ANNEAL_SYNC_HOSTNAME") or os.uname().nodename


def _store() -> Path:
    return Path(os.environ.get("ANNEAL_SYNC_STORE") or _home() / ".levain/.levain/memory.db")


def _inbox() -> Path:
    return Path(os.environ.get("ANNEAL_SYNC_INBOX") or _home() / ".local/state/anneal-sync/inbox")


def _state() -> Path:
    return Path(os.environ.get("ANNEAL_SYNC_STATE") or _home() / ".local/state/anneal-sync/state")


def find_cli() -> str:
    explicit = os.environ.get("ANNEAL_SYNC_CLI")
    if explicit:
        return explicit
    for cand in (
        shutil.which("anneal-memory"),
        _home() / ".local/bin/anneal-memory",
        _home() / ".local/share/pipx/venvs/levain/bin/anneal-memory",
    ):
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


def _ssh(remote_cmd: str, *, stdin: bytes | None = None) -> subprocess.CompletedProcess | None:
    """One remote command; None when the server cannot be reached."""
    argv = [
        *shlex.split(os.environ.get("ANNEAL_SYNC_SSH", "ssh")),
        "-o", "ConnectTimeout=5", "-o", "BatchMode=yes",
        SERVER_TARGET, remote_cmd,
    ]
    try:
        done = subprocess.run(argv, input=stdin, capture_output=True, timeout=SSH_TIMEOUT)  # noqa: S603
    except (subprocess.TimeoutExpired, OSError):
        return None
    return None if done.returncode == 255 else done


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


def push() -> int:
    store = _store()
    if not store.is_file():
        print(f"anneal-sync: no store at {store}")
        return 0
    payload = _export_copy(store)
    digest = hashlib.sha256(
        json.dumps(sorted(e["id"] for e in json.loads(payload)["episodes"])).encode()
    ).hexdigest()
    state = _state()
    if state.is_file() and state.read_text().strip() == digest:
        print("anneal-sync: no new episodes since the last push")
    else:
        name = f"{_hostname()}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.json"
        # Written under a dot name and renamed, so the importer never reads half a file.
        cmd = (
            f"mkdir -p {REMOTE_INBOX} && cat > {REMOTE_INBOX}/.{name}.part"
            f" && mv {REMOTE_INBOX}/.{name}.part {REMOTE_INBOX}/{name}"
        )
        done = _ssh(cmd, stdin=payload)
        if done is None or done.returncode != 0:
            print("anneal-sync: server unreachable, nothing sent")
            return 0
        _write_atomic(state, digest.encode())
        print(f"anneal-sync: sent {name}")
    for fname in CONTINUITY:
        got = _ssh(f"cat {REMOTE_LEVAIN}/{fname}")
        if got is None:
            return 0
        if got.returncode == 0:
            _write_atomic(store.parent / fname, got.stdout)
    return 0


def import_inbox() -> int:
    inbox = _inbox()
    waiting = sorted(p for p in inbox.glob("*.json") if not p.name.startswith("."))
    if not waiting:
        return 0
    store = _store()
    # ponytail: a serve starting between this scan and the import is not caught;
    # a lock the server's serve would have to honour is the upgrade.
    held = holders(store)
    if held:
        print(f"anneal-sync: store held by pid {held}, {len(waiting)} file(s) wait")
        return 0
    (inbox / "done").mkdir(exist_ok=True)
    for path in waiting:
        done = subprocess.run(  # noqa: S603
            [find_cli(), "--db", str(store), "import", str(path)],
            capture_output=True, text=True, timeout=120,
        )
        if done.returncode != 0:
            print(f"anneal-sync: import of {path.name} failed, kept: {done.stderr.strip()}")
            continue
        path.replace(inbox / "done" / path.name)
        print(f"anneal-sync: {path.name}: {done.stdout.strip().splitlines()[-1]}")
    return 0


def main(argv: list[str]) -> int:
    on_server = _hostname() == SERVER_HOST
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
    return push() if cmd == "push" else import_inbox()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
