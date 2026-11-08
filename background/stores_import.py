"""Merge the other box's store dumps into this box's engine stores.

`background/stores.py` writes `.hai-shared/stores/<host>-{knowledge,documents,
sessions}.sql` and `<host>-facts.jsonl`; this job reads every file whose host is
not this box and inserts the rows this box lacks. A live SQLite file never
crosses a sync, so these text dumps are the only road between the two boxes.

A dump is data from another box, so it is never run against the real tables.
Every statement must be exactly the form `stores.py` writes
(`INSERT INTO "<table>"("a","b") VALUES(...);`, the column list identical
throughout a table); its prefix is rewritten onto a TEMP staging table, and the
rows move from there by column name with `INSERT OR IGNORE` (text primary keys)
or a not-exists match (`session_messages`, whose integer ids each box numbers
for itself). Anything else, a `DROP TABLE` included, rejects the file whole
before the target is opened.

The write goes beside the running engine: SQLite's own locking makes it safe
and `busy_timeout` waits out the engine's write lock. A target db that does
not exist yet is skipped, since the engine creates its stores on first use.
Facts append under the engine's `memory_facts.jsonl.lock` flock, matched on
`(text, created_at)`. The other box's `<host>-facts-decisions.json` is merged
first (hai-surface's `facts.merge`: its reviewed marks, and each archive or
restore later than this box's own call on that fact), and a fact in this box's
archive is never appended back: only a later restore returns it. A hard
deletion does not cross: the other box's dump brings the row back. A knowledge
chunk is deleted by tombstoning it instead (`stores.py forget <doc_id>`), and
the tombstone crosses.

Run it: `background/stores_import.py`.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

import stores  # sibling script: one table map for both directions

#: Per table, how a staged row is matched against the target: None is `INSERT OR
#: IGNORE` on the primary key, a tuple is the columns a message must differ on.
MATCH = {
    "knowledge_chunks": None,
    "documents": None,
    "sessions": None,
    "session_messages": ("session_id", "role", "timestamp", "content"),
}
#: Rows that change after they first cross: (key, column) whose larger value wins,
#: so a session continued on the other box does not keep its first-seen time
#: (the engine picks and expires sessions by `last_activity`). A knowledge chunk's
#: `deleted_at` is how a deletion crosses: the engine's search skips a tombstoned row,
#: and a hard DELETE would come back with the other box's next dump.
NEWER = {"sessions": ("session_id", "last_activity"), "knowledge_chunks": ("id", "deleted_at")}
#: documents_fts is a standalone FTS5 table (no triggers), so rows are fed to it
#: here; knowledge_fts has triggers and needs nothing. The engine joins it to
#: `documents` on rowid, so each entry takes its document's rowid.
FTS = {"documents": ("documents_fts", ("content", "source"))}

_HEADER = re.compile(r'INSERT INTO "(\w+)"\(("\w+"(?:,"\w+")*)\) VALUES\(')
_FILE = re.compile(r"(.+)-(knowledge|documents|sessions)\.sql$")


class BadDump(Exception):
    pass


def _literals_only(stage: str):
    """Authorizer for the staging inserts: `quote()` output is literals only, so
    a subquery or a function call in a dump's VALUES is refused, not run."""
    def check(action, arg1, _arg2, db, _trigger):
        ok = action == sqlite3.SQLITE_INSERT and arg1 == stage and db == "temp"
        return sqlite3.SQLITE_OK if ok else sqlite3.SQLITE_DENY
    return check


def _parse(text: str, tables: list[str]) -> dict[str, tuple[str, list[str]]]:
    """table -> (column list, statements), every statement checked."""
    out: dict[str, tuple[str, list[str]]] = {}
    buf = ""
    for line in text.splitlines(keepends=True):
        buf += line
        if not sqlite3.complete_statement(buf):
            continue
        stmt, buf = buf.strip(), ""
        m = _HEADER.match(stmt)
        if not m or m[1] not in tables:
            raise BadDump(f"unexpected statement: {stmt[:80]!r}")
        cols, body = out.setdefault(m[1], (m[2], []))
        if m[2] != cols:
            raise BadDump(f"column list changes inside {m[1]}")
        body.append(stmt[m.end() - len("VALUES("):])
    if buf.strip():
        raise BadDump("truncated statement at the end")
    return out


def _import_db(db: Path, parsed: dict[str, tuple[str, list[str]]], tables: list[str]) -> dict[str, int]:
    con = sqlite3.connect(db, timeout=10, isolation_level=None)
    try:
        con.execute("PRAGMA busy_timeout = 10000")
        con.execute("BEGIN IMMEDIATE")
        try:
            added = {}
            for table in tables:
                cols, rows = parsed.get(table, ("", []))
                if not rows:
                    added[table] = 0
                    continue
                stage = f"stg_{table}"
                con.execute(f'CREATE TEMP TABLE "{stage}"({cols})')
                con.set_authorizer(_literals_only(stage))
                try:
                    for values in rows:
                        con.execute(f'INSERT INTO temp."{stage}"({cols}) {values}')
                finally:
                    con.set_authorizer(None)
                if table in stores.LOCAL and '"source"' in cols:
                    con.execute(f'DELETE FROM temp."{stage}" WHERE {stores.LOCAL[table]}')
                have = {r[1] for r in con.execute(f'PRAGMA main.table_info("{table}")')}
                use = [c for c in re.findall(r'"(\w+)"', cols) if c in have]
                names = ",".join(f'"{c}"' for c in use)
                match = MATCH[table]
                if match:
                    if not set(match) <= set(use):
                        raise BadDump(f"{table} dump lacks one of {match}")
                    same = " AND ".join(f'm."{c}" IS s."{c}"' for c in match)
                    sel = (
                        f'SELECT {names} FROM temp."{stage}" s WHERE NOT EXISTS '
                        f'(SELECT 1 FROM main."{table}" m WHERE {same})'
                    )
                    cur = con.execute(f'INSERT INTO main."{table}"({names}) {sel}')
                else:
                    # New rows take rowids above the current max (no AUTOINCREMENT).
                    last = con.execute(f'SELECT coalesce(max(rowid), 0) FROM main."{table}"').fetchone()[0]
                    cur = con.execute(
                        f'INSERT OR IGNORE INTO main."{table}"({names}) '
                        f'SELECT {names} FROM temp."{stage}"'
                    )
                    if table in NEWER and NEWER[table][1] in use:
                        key, col = NEWER[table]
                        con.execute(
                            f'UPDATE main."{table}" AS m SET "{col}" = s."{col}" FROM temp."{stage}" s '
                            f'WHERE m."{key}" = s."{key}" AND s."{col}" > coalesce(m."{col}", 0)'
                        )
                    if table in FTS:
                        fts, fcols = FTS[table][0], ",".join(FTS[table][1])
                        con.execute(
                            f'INSERT INTO "{fts}"(rowid,{fcols}) '
                            f'SELECT rowid,{fcols} FROM main."{table}" WHERE rowid > ?', (last,)
                        )
                added[table] = cur.rowcount
            con.execute("COMMIT")
            return added
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


def _facts_key(line: str) -> tuple:
    rec = json.loads(line)
    if not isinstance(rec, dict):
        raise BadDump(f"fact line is not an object: {line[:80]!r}")
    return rec.get("text"), rec.get("created_at")


def _import_facts(src: Path, dest: Path) -> int:
    lines = [ln for ln in src.read_text(encoding="utf-8").splitlines() if ln.strip()]
    keyed = [(_facts_key(ln), ln) for ln in lines]  # parse all first: a bad line rejects the file
    archived = stores.review.archived_texts()
    with open(dest.with_name(dest.name + ".lock"), "a+b") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        try:
            have_text = dest.read_text(encoding="utf-8") if dest.exists() else ""
            seen = {_facts_key(ln) for ln in have_text.splitlines() if ln.strip()}
            new = []
            for key, ln in keyed:
                if key not in seen and key[0] not in archived:
                    seen.add(key)
                    new.append(ln + "\n")
            if new:
                lead = "\n" if have_text and not have_text.endswith("\n") else ""
                with open(dest, "a", encoding="utf-8") as f:
                    f.write(lead + "".join(new))
            return len(new)
        finally:
            fcntl.flock(held.fileno(), fcntl.LOCK_UN)


def main(argv: list[str]) -> int:
    host = os.uname().nodename  # the name stores.py writes under
    failed = False
    for name, (db, table_specs) in stores.STORES.items():
        tables = [t for t, _ in table_specs]
        added = dict.fromkeys(tables, 0)
        if not db.is_file():
            print(f"stores-import: skipping {name}: {db} does not exist yet")
            continue
        for path in sorted(stores.OUT.glob(f"*-{name}.sql")):
            m = _FILE.match(path.name)
            if not m or m[1] == host:
                continue
            try:
                parsed = _parse(path.read_text(encoding="utf-8"), tables)
                for t, n in _import_db(db, parsed, tables).items():
                    added[t] += n
            except (BadDump, sqlite3.Error, OSError, UnicodeDecodeError) as exc:
                print(f"stores-import: {path.name}: {exc}", file=sys.stderr)
                failed = True
        print(f"stores-import: {name} " + ", ".join(f"{t} +{n}" for t, n in added.items()))
    if stores.STORES["documents"][0].is_file():
        # After the merge: the other box's dump goes on carrying a row until it next dumps.
        try:
            stores.drop_documents(stores.forgotten_documents())
        except (sqlite3.Error, OSError, UnicodeDecodeError) as exc:
            print(f"stores-import: forgotten documents: {exc}", file=sys.stderr)
            failed = True
    decided = {"reviewed": 0, "archived": 0, "restored": 0}
    for path in sorted(stores.OUT.glob("*-facts-decisions.json")):
        if path.name == f"{host}-facts-decisions.json":
            continue
        try:
            for k, v in stores.review.merge(json.loads(path.read_text(encoding="utf-8"))).items():
                decided[k] += v
        except (ValueError, OSError) as exc:
            print(f"stores-import: {path.name}: {exc}", file=sys.stderr)
            failed = True
    print("stores-import: fact decisions " + ", ".join(f"{k} +{v}" for k, v in decided.items()))
    n = 0
    for path in sorted(stores.OUT.glob("*-facts.jsonl")):
        if path.name == f"{host}-facts.jsonl":
            continue
        try:
            n += _import_facts(path, stores.FACTS)
        except (BadDump, ValueError, OSError) as exc:
            print(f"stores-import: {path.name}: {exc}", file=sys.stderr)
            failed = True
    print(f"stores-import: facts +{n}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
