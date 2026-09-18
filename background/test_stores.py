"""What the store dumps must keep true: only a table's own rows cross, never
its FTS shadow tables, and one dead store must not take the other down with it.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

STORES = Path(__file__).resolve().parent / "stores.py"


def run(tmp: Path, **env: str) -> subprocess.CompletedProcess:
    """One pass against a box described entirely by `env`, dumping into `tmp`."""
    return subprocess.run(
        [sys.executable, str(STORES)],
        env={
            **os.environ,
            "HAI_HOME_OVERRIDE": str(tmp / "home"),
            "OPENJARVIS_HOME": str(tmp / "home/.openjarvis"),
            # Never the repository's own: a test that publishes into the real
            # synced directory hands the other box a dump from a box that
            # does not exist.
            "HAI_STORES_DIR": str(tmp / "stores"),
            **env,
        },
        capture_output=True, text=True, timeout=30,
    )


def _knowledge_db(path: Path, rows: list[tuple[str, str]]) -> None:
    """`knowledge_chunks` plus its real FTS5 shadow table, not a stand-in."""
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("create table knowledge_chunks (id text primary key, content text)")
    con.execute("create virtual table knowledge_fts using fts5(content)")
    con.executemany("insert into knowledge_chunks values (?, ?)", rows)
    con.executemany(
        "insert into knowledge_fts (rowid, content) values (?, ?)",
        [(i + 1, c) for i, (_, c) in enumerate(rows)],
    )
    con.commit()
    con.close()


def _documents_db(path: Path, rows: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("create table documents (id text primary key, content text)")
    con.executemany("insert into documents values (?, ?)", rows)
    con.commit()
    con.close()


def test_neither_store_present_exits_clean_and_writes_nothing(tmp_path):
    proc = run(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "skipping knowledge" in proc.stdout
    assert "skipping documents" in proc.stdout
    out = tmp_path / "stores"
    assert not out.is_dir() or not list(out.glob("*.sql")), "nothing to dump wrote a file"


def test_the_dump_carries_rows_and_never_the_fts_shadow_table(tmp_path):
    db = tmp_path / "home/.openjarvis/knowledge.db"
    _knowledge_db(db, [("a", "hello"), ("b", "world")])
    proc = run(tmp_path)
    assert proc.returncode == 0, proc.stderr

    host = os.uname().nodename
    sql = (tmp_path / "stores" / f"{host}-knowledge.sql").read_text()
    assert sql.count('INSERT INTO "knowledge_chunks"') == 2
    assert "knowledge_fts" not in sql, "the FTS5 shadow table leaked into the dump"
    assert "CREATE TABLE" not in sql, "a schema statement was re-issued"
    assert not list((tmp_path / "stores").glob("*.tmp")), "half-written file left behind"


def test_one_dead_store_does_not_stop_the_other(tmp_path):
    """knowledge.db absent, memory.db present: the job writes what it can."""
    _documents_db(tmp_path / "home/.openjarvis/memory.db", [("x", "a note")])
    proc = run(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "skipping knowledge" in proc.stdout, proc.stdout

    host = os.uname().nodename
    assert not (tmp_path / "stores" / f"{host}-knowledge.sql").exists()
    docs_sql = (tmp_path / "stores" / f"{host}-documents.sql").read_text()
    assert docs_sql.count('INSERT INTO "documents"') == 1


def test_each_box_writes_only_its_own_hostname_file(tmp_path):
    """The single-writer invariant that keeps Syncthing conflict-free."""
    _documents_db(tmp_path / "home/.openjarvis/memory.db", [("x", "a note")])
    run(tmp_path)
    files = sorted(p.name for p in (tmp_path / "stores").glob("*.sql"))
    assert files == [f"{os.uname().nodename}-documents.sql"]
