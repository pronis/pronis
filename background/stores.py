"""SQL dumps of the live stores that cannot cross a sync as themselves.

The engine's KnowledgeStore (`~/.openjarvis/knowledge.db`), document store
(`~/.openjarvis/memory.db`) and chat sessions (`~/.openjarvis/sessions.db`)
are live SQLite, so whichever box writes to them holds content the other box
never sees: Syncthing copying the `.db` file copies it without whatever sits
in `-wal`, or pairs a `.db` from one instant with a `-wal` from another. A SQL
dump of just the rows is an ordinary text file, so it travels under the same
rule as everything else in `.hai-shared/`.

Writes `.hai-shared/stores/<hostname>-{knowledge,documents,sessions}.sql`,
`<hostname>-facts.jsonl` (a copy of `memory_facts.jsonl`, read under the
engine's own flock so a half-written line never crosses) and
`<hostname>-facts-decisions.json` (the owner's review calls on those facts:
which were reviewed, archived or restored and when, from surface's
`facts.decisions`, which owns that state). `PRONIS_STORES_DIR`
overrides the directory. One file per box, named by that box's own hostname
-- the same single-writer invariant `observe.py` documents for
`.hai-shared/boxes/`: two boxes never touch the same file, so there is nothing
for Syncthing to resolve a conflict over. Never write a file named after the
other box, and never combine the two boxes into one file.

Each dump is INSERT-only, not a full restore-from-scratch `.dump`, and names
its columns: a store migrated by `ALTER TABLE` keeps the new columns last
while a fresh one has them in schema order, so a positional `VALUES(...)`
mis-loads across boxes. `session_messages` leaves out its integer `id`, since
each box numbers from 1. `background/stores_import.py` (job `stores-import`)
merges the other box's files into this box's stores. Scoped to the tables that
hold the content rather than `iterdump()`'s full output, which also carries
the FTS5 shadow tables -- rebuildable by the engine's own trigger, and the
bulk of the file.

stdlib only (RULES.md keeps this repo's python on stdlib + openjarvis + pytest).

Run it: `background/stores.py`. Delete a knowledge document on both boxes:
`background/stores.py forget <doc_id>` (a tombstone, which the import carries).
`background/stores.py forget-document <id>` does it for a row of the document
store, whose table has no tombstone column: the id goes in
`<hostname>-documents-forgotten.txt`, which every box's import honours.
"""

from __future__ import annotations

import fcntl
import json
import os
from openjarvis.core.pronis import env as pronis_env
import sqlite3
import time
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO))
from machine import box_paths  # noqa: E402  (OUT below names the shared folder through it)
HOME = Path(pronis_env("PRONIS_HOME_OVERRIDE") or Path.home())
OPENJARVIS_HOME = Path(os.environ.get("OPENJARVIS_HOME") or HOME / ".openjarvis")
OUT = Path(pronis_env("PRONIS_STORES_DIR") or box_paths.shared(REPO, "stores"))

#: (db path, [(table, columns left out)]) for each store this job crosses.
#: Adding a store is adding a row here, not a second copy of the plumbing below.
STORES = {
    "knowledge": (OPENJARVIS_HOME / "knowledge.db", [("knowledge_chunks", ())]),
    "documents": (OPENJARVIS_HOME / "memory.db", [("documents", ())]),
    "sessions": (
        OPENJARVIS_HOME / "sessions.db",
        [("sessions", ()), ("session_messages", ("id",))],
    ),
}
FACTS = Path(pronis_env("PRONIS_FACTS_PATH") or OPENJARVIS_HOME / "memory_facts.jsonl")
# surface's facts module keeps the review state beside the store: point it at the
# same file, and import it from the composition rather than restate its rules here.
os.environ["PRONIS_FACTS_PATH"] = str(FACTS)
sys.path.append(str(REPO / "surface" / "src"))  # an explicit PYTHONPATH wins
from surface import facts as review  # noqa: E402
#: Rows every box derives for itself from files git already carries
#: (`machine/system/system_map.py index`): they never cross, since each ingest
#: mints fresh chunk ids and the other box's copy would land as a duplicate.
#: `stores_import.py` drops them from an older dump too.
LOCAL = {"knowledge_chunks": "source = 'hai-os-docs' OR source LIKE 'system:%'"}


def _dump_table(con: sqlite3.Connection, table: str, omit: tuple[str, ...]) -> list[str]:
    """One `INSERT INTO "t"("a","b") VALUES(...);` per row, values rendered by
    SQLite's own `quote()` so a string, blob or float round-trips exactly. A
    table that is absent dumps nothing, as the old iterdump filter did."""
    cols = [r[1] for r in con.execute(f'PRAGMA table_info("{table}")') if r[1] not in omit]
    if not cols:
        return []
    names = ",".join(f'"{c}"' for c in cols)
    values = "||','||".join(f'quote("{c}")' for c in cols)
    where = f"WHERE NOT ({LOCAL[table]})" if table in LOCAL and "source" in cols else ""
    return [
        f'INSERT INTO "{table}"({names}) VALUES({v});'
        for (v,) in con.execute(f'SELECT {values} FROM "{table}" {where} ORDER BY rowid')
    ]


def _dump_store(path: Path, tables: list[tuple[str, tuple[str, ...]]]) -> list[str]:
    """Same open strategy as `observe.py`'s `_rows`: `mode=ro` sees rows still
    only in the WAL but must open the sidecar files, which fails where the
    directory is not writable; `immutable=1` needs neither and cannot. Try the
    truthful one, fall back to the readable one -- and only at the read, since
    sqlite3 opens lazily, so a connect to an unopenable file succeeds and only
    querying it raises.
    """
    if not path.is_file():
        raise FileNotFoundError(str(path))
    last: sqlite3.Error | None = None
    for uri in (f"file:{path}?mode=ro", f"file:{path}?mode=ro&immutable=1"):
        con = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            return [s for t, omit in tables for s in _dump_table(con, t, omit)]
        except sqlite3.Error as exc:
            last = exc
        finally:
            con.close()
    raise last if last else sqlite3.Error("no readable open mode")


def settled(facts: str) -> str:
    """The facts file without the lessons still waiting for a yes: each is asked about, and kept or
    dropped, on the box that heard it, and crosses once kept (the import matches text and time)."""
    def waits(line: str) -> bool:
        try:
            return json.loads(line).get("trust") == "pending"
        except (ValueError, AttributeError):
            return False
    # Not splitlines(): a fact may hold U+2028, which JSON leaves as it is.
    return "\n".join(line for line in facts.split("\n") if not waits(line))


def _read_facts(path: Path) -> str:
    """Under the engine's `<file>.lock` (`facts.py` restates the convention), so
    a line the engine is mid-way through appending is never copied."""
    if not path.is_file():
        raise FileNotFoundError(str(path))
    with open(path.with_name(path.name + ".lock"), "a+b") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        try:
            return path.read_text(encoding="utf-8")
        finally:
            fcntl.flock(held.fileno(), fcntl.LOCK_UN)


def _write(path: Path, text: str) -> None:
    """Whole, then moved: Syncthing or a reader must never see a half-written
    dump — the other box's import has no way to resume a truncated statement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def forget(doc_id: str) -> int:
    """Tombstone one knowledge document: the engine's search skips a row whose
    `deleted_at` is set, and the dump carries it, so the other box's import
    tombstones it too. A hard DELETE would come back with that box's next dump."""
    con = sqlite3.connect(STORES["knowledge"][0], timeout=10)
    try:
        cur = con.execute(
            "UPDATE knowledge_chunks SET deleted_at = ? WHERE doc_id = ? AND deleted_at IS NULL",
            (time.time(), doc_id),
        )
        con.commit()
        return cur.rowcount
    finally:
        con.close()


def forgotten_documents() -> set[str]:
    """Every id any box has forgotten: the other box's dump goes on carrying them."""
    ids: set[str] = set()
    for path in OUT.glob("*-documents-forgotten.txt"):
        ids.update(path.read_text(encoding="utf-8").split())
    return ids


def drop_documents(ids: set[str]) -> int:
    """documents_fts is standalone and joined on rowid, so its entry goes first."""
    con = sqlite3.connect(STORES["documents"][0], timeout=10)
    try:
        n = 0
        with con:
            for doc_id in ids:
                con.execute("DELETE FROM documents_fts WHERE rowid IN"
                            " (SELECT rowid FROM documents WHERE id = ?)", (doc_id,))
                n += con.execute("DELETE FROM documents WHERE id = ?", (doc_id,)).rowcount
        return n
    finally:
        con.close()


def forget_document(doc_id: str) -> int:
    """A hard DELETE of a document came back with the other box's dump 45 s later
    (2026-11-05), so the id is published first. Only this path crosses: the engine's
    own delete still comes back while the other box's dump holds the row."""
    path = OUT / f"{os.uname().nodename}-documents-forgotten.txt"
    ids = set(path.read_text(encoding="utf-8").split()) if path.exists() else set()
    OUT.mkdir(parents=True, exist_ok=True)
    _write(path, "\n".join(sorted(ids | {doc_id})))
    return drop_documents({doc_id})


def main(argv: list[str]) -> int:
    if argv[:1] == ["forget-document"]:
        if len(argv) != 2:
            print("usage: stores.py forget-document <id>", file=sys.stderr)
            return 2
        print(f"stores: forgot {forget_document(argv[1])} document(s), id published for the other box")
        return 0
    if argv[:1] == ["forget"]:
        if len(argv) != 2:
            print("usage: stores.py forget <doc_id>", file=sys.stderr)
            return 2
        n = forget(argv[1])
        print(f"stores: tombstoned {n} chunks of {argv[1]}")
        return 0 if n else 1
    host = os.uname().nodename
    wrote = []
    for name, (db, tables) in STORES.items():
        try:
            lines = _dump_store(db, tables)
        except (FileNotFoundError, sqlite3.Error) as exc:
            print(f"stores: skipping {name}: {exc}")
            continue
        out = OUT / f"{host}-{name}.sql"
        _write(out, "\n".join(lines))
        wrote.append(f"{name} ({len(lines)} rows) -> {out}")
    try:
        facts = settled(_read_facts(FACTS))
    except (FileNotFoundError, OSError) as exc:
        print(f"stores: skipping facts: {exc}")
    else:
        out = OUT / f"{host}-facts.jsonl"
        _write(out, facts)
        wrote.append(f"facts ({len(facts.splitlines())} lines) -> {out}")
        out = OUT / f"{host}-facts-decisions.json"
        _write(out, json.dumps(review.decisions()))
        wrote.append(f"fact decisions -> {out}")
    if not wrote:
        print(f"stores: nothing to dump on {host}")
        return 0
    print(f"stores: {host} — " + "; ".join(wrote))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
