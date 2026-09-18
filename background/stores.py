"""SQL dumps of the two live stores that cannot cross a sync as themselves.

The engine's KnowledgeStore (`~/.openjarvis/knowledge.db`) and document store
(`~/.openjarvis/memory.db`) are live SQLite, so whichever box writes to them
holds content the other box never sees: Syncthing copying the `.db` file
copies it without whatever sits in `-wal`, or pairs a `.db` from one instant
with a `-wal` from another. A SQL dump of just the rows is an ordinary text
file, so it travels under the same rule as everything else in `.hai-shared/`.

Writes `.hai-shared/stores/<hostname>-knowledge.sql` and
`.hai-shared/stores/<hostname>-documents.sql` (`HAI_STORES_DIR` overrides the
directory, `HAI_BOXES`'s own role for `observe.py`). One file per box, named
by that box's own hostname — the same single-writer invariant `observe.py`
documents for `.hai-shared/boxes/`: two boxes never touch the same file, so
there is nothing for Syncthing to resolve a conflict over. Never write a file
named after the other box, and never combine the two boxes into one file.

Each dump is INSERT-only, not a full restore-from-scratch `.dump`: it is
merged into a store that already has this schema (see the import command in
`docs/how-to/back-up-and-restore.md`), and re-issuing `CREATE TABLE` there
would just fail. Scoped to the one table that holds the content
(`knowledge_chunks`, `documents`) rather than `iterdump()`'s full output,
which also carries the FTS5 shadow tables (`knowledge_fts_data` and
friends) — rebuildable by the engine's own trigger, and the bulk of the file.

stdlib only (RULES.md keeps hai-os python on stdlib + openjarvis + pytest).

Run it: `background/stores.py`.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("HAI_HOME_OVERRIDE") or Path.home())
OPENJARVIS_HOME = Path(os.environ.get("OPENJARVIS_HOME") or HOME / ".openjarvis")
OUT = Path(os.environ.get("HAI_STORES_DIR") or REPO / ".hai-shared" / "stores")

#: (db path, table) for each store this job crosses. Adding a third store is
#: adding a row here, not a second copy of the dump/write plumbing below.
STORES = {
    "knowledge": (OPENJARVIS_HOME / "knowledge.db", "knowledge_chunks"),
    "documents": (OPENJARVIS_HOME / "memory.db", "documents"),
}


def _dump_table(path: Path, table: str) -> str:
    """This table's rows as `INSERT` statements, filtered out of a full dump.

    Same open strategy as `observe.py`'s `_rows`: `mode=ro` sees rows still
    only in the WAL but must open the sidecar files, which fails where the
    directory is not writable; `immutable=1` needs neither and cannot. Try the
    truthful one, fall back to the readable one — and only at the read, since
    sqlite3 opens lazily and `iterdump()` is itself a generator, so a connect
    to an unopenable file succeeds and only consuming it raises.
    """
    if not path.is_file():
        raise FileNotFoundError(str(path))
    prefix = f'INSERT INTO "{table}"'
    last: sqlite3.Error | None = None
    for uri in (f"file:{path}?mode=ro", f"file:{path}?mode=ro&immutable=1"):
        con = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            return "\n".join(s for s in con.iterdump() if s.startswith(prefix))
        except sqlite3.Error as exc:
            last = exc
        finally:
            con.close()
    raise last if last else sqlite3.Error("no readable open mode")


def _write(path: Path, text: str) -> None:
    """Whole, then moved: Syncthing or a reader must never see a half-written
    dump — the other box's next read is a plain `sqlite3 db < file`, which has
    no way to resume a truncated statement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def main(argv: list[str]) -> int:
    host = os.uname().nodename
    wrote = []
    for name, (db, table) in STORES.items():
        try:
            sql = _dump_table(db, table)
        except (FileNotFoundError, sqlite3.Error) as exc:
            print(f"stores: skipping {name}: {exc}")
            continue
        out = OUT / f"{host}-{name}.sql"
        _write(out, sql)
        wrote.append(f"{name} ({sql.count('INSERT INTO')} rows) -> {out}")
    if not wrote:
        print(f"stores: nothing to dump on {host}")
        return 0
    print(f"stores: {host} — " + "; ".join(wrote))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
