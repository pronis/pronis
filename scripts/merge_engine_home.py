#!/usr/bin/env python3
"""Merge a stray OpenJarvis home into the pinned one, row by row.

A box whose engine started sometimes under `XDG_DATA_HOME` and sometimes without
it has two homes, `~/.local/share/openjarvis` and `~/.openjarvis`, each holding
part of the chat history, traces and facts
(docs/plans/2026-10-21-engine-home-and-shared-stores.md). This copies what the
source holds and the destination lacks:

- a database the destination does not have is copied whole (SQLite backup API);
- otherwise every content table is merged by column name, `INSERT OR IGNORE`
  on its key; a table keyed by an integer id gets a new id from the destination
  (both homes counted from 1) and skips a row already present in every column;
- FTS indexes are refreshed from their tables afterwards, so merged rows are
  findable;
- `memory_facts.jsonl` gains the source's facts it lacks, matched on
  `(text, created_at)`, under the engine's own `.lock` flock.

Other files (`config.toml`, personas, pid files) are listed, never touched.
Dry run by default; `--apply` writes. Refuses to write while any process holds
a file in either home: a merge beside a running engine races its writes.

Usage: merge_engine_home.py [--apply] [SRC [DST]]
  SRC defaults to $XDG_DATA_HOME/openjarvis (~/.local/share/openjarvis),
  DST to $OPENJARVIS_HOME (~/.openjarvis).
"""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import sys
from pathlib import Path

FACTS = "memory_facts.jsonl"

#: FTS5 tables holding their own copy of the text (not `content=`), which the
#: engine fills itself and joins back to its table on rowid.
STANDALONE_FTS = {"documents_fts": ("documents", "content, source")}


def holders(*dirs: Path) -> list[str]:
    """`pid comm` of every process with a file open under one of `dirs`."""
    roots = [str(d.resolve()) + "/" for d in dirs]
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            fds = os.listdir(f"/proc/{pid}/fd")
            targets = [os.readlink(f"/proc/{pid}/fd/{fd}") for fd in fds]
            comm = Path(f"/proc/{pid}/comm").read_text().strip()
        except OSError:
            continue
        if any(t.startswith(r) for t in targets for r in roots):
            found.append(f"{pid} {comm}")
    return found


def _tables(con: sqlite3.Connection, schema: str) -> tuple[list[str], set[str]]:
    """Content tables of `schema`, and its virtual tables."""
    rows = con.execute(
        f"SELECT name, sql FROM {schema}.sqlite_master WHERE type = 'table' "
        "AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    virtual = {n for n, sql in rows if sql and sql.upper().startswith("CREATE VIRTUAL")}
    content = [n for n, _ in rows
               if n not in virtual and not any(n.startswith(v + "_") for v in virtual)]
    return content, virtual


def _info(con: sqlite3.Connection, schema: str, table: str) -> list[tuple]:
    return con.execute(f'PRAGMA {schema}.table_info("{table}")').fetchall()


def merge_db(src: Path, dst: Path, apply: bool) -> list[str]:
    """Merge one database; returns a report line per table that gains rows."""
    if not dst.exists():
        if apply:
            with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as s, sqlite3.connect(dst) as d:
                s.backup(d)
        return [f"{dst.name}: copied whole (destination had none)"]
    con = sqlite3.connect(f"file:{dst}", uri=True, isolation_level=None)
    con.execute("PRAGMA busy_timeout = 10000")
    con.execute("ATTACH DATABASE ? AS s", (f"file:{src}?mode=ro",))
    report = []
    try:
        con.execute("BEGIN")
        src_tables, _ = _tables(con, "s")
        dst_tables, dst_virtual = _tables(con, "main")
        for t in src_tables:
            if t not in dst_tables:
                sql = con.execute(
                    "SELECT sql FROM s.sqlite_master WHERE type='table' AND name=?", (t,)
                ).fetchone()[0]
                con.execute(sql)
            info = _info(con, "main", t)
            src_cols = {r[1] for r in _info(con, "s", t)}
            cols = [r[1] for r in info if r[1] in src_cols]
            pk = [r for r in info if r[5]]
            int_pk = len(pk) == 1 and pk[0][2].upper() == "INTEGER"
            if int_pk:
                cols = [c for c in cols if c != pk[0][1]]
            names = ", ".join(f'"{c}"' for c in cols)
            sel = ", ".join(f'x."{c}"' for c in cols)
            where = ""
            if int_pk:
                match = " AND ".join(f'm."{c}" IS x."{c}"' for c in cols)
                where = f' WHERE NOT EXISTS (SELECT 1 FROM main."{t}" m WHERE {match})'
            # counted, not total_changes: that also counts an FTS trigger's writes
            count = f'SELECT count(*) FROM main."{t}"'
            before = con.execute(count).fetchone()[0]
            con.execute(f'INSERT OR IGNORE INTO main."{t}" ({names}) '
                        f'SELECT {sel} FROM s."{t}" x{where}')
            added = con.execute(count).fetchone()[0] - before
            if added:
                report.append(f"{dst.name}: {t} +{added}")
        for v in dst_virtual:
            if v in STANDALONE_FTS:
                table, fts_cols = STANDALONE_FTS[v]
                # the engine joins on rowid, so each entry keeps its document's
                con.execute(f"DELETE FROM {v}")
                con.execute(f"INSERT INTO {v}(rowid, {fts_cols}) SELECT rowid, {fts_cols} FROM {table}")
            else:
                con.execute(f"INSERT INTO {v}({v}) VALUES('rebuild')")
        con.execute("COMMIT" if apply else "ROLLBACK")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return report


def merge_facts(src: Path, dst: Path, apply: bool) -> list[str]:
    if not src.exists():
        return []
    key = lambda f: (f.get("text"), f.get("created_at"))  # noqa: E731
    with open(dst.with_name(dst.name + ".lock"), "a+b") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        have = set()
        if dst.exists():
            have = {key(json.loads(line)) for line in dst.read_text().splitlines() if line.strip()}
        new = [line for line in src.read_text().splitlines()
               if line.strip() and key(json.loads(line)) not in have]
        if new and apply:
            with open(dst, "a") as out:
                out.write("".join(line + "\n" for line in new))
    return [f"{FACTS}: +{len(new)}"] if new else []


def merge(src: Path, dst: Path, apply: bool) -> list[str]:
    report = []
    for db in sorted(src.glob("*.db")):
        report += merge_db(db, dst / db.name, apply)
    report += merge_facts(src / FACTS, dst / FACTS, apply)
    left = sorted(p.name for p in src.iterdir()
                  if p.is_file() and p.suffix != ".db" and p.name != FACTS
                  and not p.name.endswith(("-wal", "-shm", ".lock")))
    if left:
        report.append("not merged (by hand if needed): " + ", ".join(left))
    return report


def main(argv: list[str]) -> int:
    apply = "--apply" in argv
    args = [a for a in argv if a != "--apply"]
    xdg = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    src = Path(args[0]).expanduser() if args else xdg / "openjarvis"
    dst = Path(args[1] if len(args) > 1 else os.environ.get("OPENJARVIS_HOME")
               or Path.home() / ".openjarvis").expanduser()
    if src.resolve() == dst.resolve():
        print(f"source and destination are both {dst}; nothing to merge")
        return 0
    if not src.is_dir():
        print(f"no second home at {src}; nothing to merge")
        return 0
    busy = holders(src, dst)
    if apply and busy:
        print("refusing: these processes hold files in a home: " + "; ".join(busy)
              + " (stop pronis-gateway and anything else running the engine)")
        return 1
    dst.mkdir(parents=True, exist_ok=True)
    for line in merge(src, dst, apply) or ["nothing to merge"]:
        print(("" if apply else "would: ") + line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
