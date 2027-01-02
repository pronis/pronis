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


def run(tmp: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    """One pass against a box described entirely by `env`, dumping into `tmp`."""
    return subprocess.run(
        [sys.executable, str(STORES), *args],
        env={
            **os.environ,
            "PRONIS_HOME_OVERRIDE": str(tmp / "home"),
            "OPENJARVIS_HOME": str(tmp / "home/.openjarvis"),
            # Never the repository's own: a test that publishes into the real
            # synced directory hands the other box a dump from a box that
            # does not exist.
            "PRONIS_STORES_DIR": str(tmp / "stores"),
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


def _sessions_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(
        "create table sessions (session_id text primary key, user_id text, created_at real);"
        "create table session_messages (id integer primary key, session_id text not null,"
        " role text not null, content text not null, timestamp real);"
        "insert into sessions values ('s1', 'u', 1760000000.123456);"
        "insert into session_messages values (7, 's1', 'user', 'it''s\nmultiline', 1760000000.5);"
    )
    con.commit()
    con.close()


def test_the_dump_names_its_columns(tmp_path):
    """A table migrated by ALTER TABLE keeps new columns last; a fresh one does
    not. Positional VALUES mis-loads across the two, so the dump must say which."""
    db = tmp_path / "home/.openjarvis/memory.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("create table documents (id text primary key, content text)")
    con.execute("alter table documents add column source text")
    con.execute("insert into documents values ('x', 'c', 's')")
    con.commit()
    con.close()
    assert run(tmp_path).returncode == 0
    sql = (tmp_path / "stores" / f"{os.uname().nodename}-documents.sql").read_text()
    assert sql, "empty dump"
    assert sql.startswith('INSERT INTO "documents"("id","content","source") VALUES('), sql


def test_the_sessions_dump_carries_both_tables_without_message_ids(tmp_path):
    _sessions_db(tmp_path / "home/.openjarvis/sessions.db")
    assert run(tmp_path).returncode == 0
    sql = (tmp_path / "stores" / f"{os.uname().nodename}-sessions.sql").read_text()
    assert 'INSERT INTO "sessions"(' in sql and 'INSERT INTO "session_messages"(' in sql
    assert '"id"' not in sql.split('INSERT INTO "session_messages"', 1)[1].split(" VALUES")[0]
    # SQLite's quote() writes this float as 1760000000.123456 or 1.760000000123456e+09
    # depending on its version: compare the number, not its spelling.
    created = sql.split("VALUES('s1','u',", 1)[1].split(")", 1)[0]
    assert float(created) == 1760000000.123456, "a timestamp lost precision"


def test_the_facts_file_is_copied_whole(tmp_path):
    facts = tmp_path / "home/.openjarvis/memory_facts.jsonl"
    facts.parent.mkdir(parents=True)
    line = '{"text": "likes tea", "source": "chat", "created_at": 1.5, "trust": "t"}\n'
    facts.write_text(line)
    assert run(tmp_path).returncode == 0
    assert (tmp_path / "stores" / f"{os.uname().nodename}-facts.jsonl").read_text() == line


def test_a_lesson_still_waiting_for_a_yes_stays_on_its_box(tmp_path):
    facts = tmp_path / "home/.openjarvis/memory_facts.jsonl"
    facts.parent.mkdir(parents=True)
    kept = '{"text": "likes\u2028tea", "created_at": 1.5, "trust": "trusted"}\n'
    waiting = '{"text": "Kim signs invoices", "created_at": 2.5, "trust": "pending", "quote": "Kim signs"}\n'
    facts.write_text(kept + waiting + "not json\n", encoding="utf-8")
    assert run(tmp_path).returncode == 0
    out = tmp_path / "stores" / f"{os.uname().nodename}-facts.jsonl"
    assert out.read_text(encoding="utf-8") == kept + "not json\n"


def test_forget_tombstones_one_document_and_the_dump_carries_it(tmp_path):
    db = tmp_path / "home/.openjarvis/knowledge.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("create table knowledge_chunks (id text primary key, doc_id text, deleted_at real)")
    con.executemany("insert into knowledge_chunks values (?, ?, null)", [("c1", "dup"), ("c2", "dup"), ("c3", "kept")])
    con.commit()
    con.close()

    proc = run(tmp_path, "forget", "dup")
    assert proc.returncode == 0, proc.stderr
    assert "tombstoned 2 chunks" in proc.stdout
    con = sqlite3.connect(db)
    rows = con.execute("select id, deleted_at is not null from knowledge_chunks order by 1").fetchall()
    con.close()
    assert rows == [("c1", 1), ("c2", 1), ("c3", 0)]
    # Already tombstoned, or never there: nothing changed, and the exit says so.
    assert run(tmp_path, "forget", "dup").returncode == 1

    assert run(tmp_path).returncode == 0
    dump = next((tmp_path / "stores").glob("*-knowledge.sql")).read_text()
    assert '"deleted_at"' in dump and "'c1'" in dump


def test_without_an_override_the_dump_goes_to_the_shared_folder_this_box_has(tmp_path):
    """The scheduler sets no PRONIS_STORES_DIR: `stores` and `stores-import`
    died on import (NameError) on 2026-12-13."""
    unset = ("PRONIS_STORES_DIR",)
    env = {k: v for k, v in os.environ.items() if k not in unset}
    env["PRONIS_HOME_OVERRIDE"] = str(tmp_path / "home")
    env["OPENJARVIS_HOME"] = str(tmp_path / "home/.openjarvis")
    got = subprocess.run(
        [sys.executable, "-c", "import stores; print(stores.OUT)"],
        cwd=STORES.parent, env=env, capture_output=True, text=True, timeout=30,
    )
    assert got.returncode == 0, got.stderr
    out = Path(got.stdout.strip())
    assert out.name == "stores" and out.parent.name in (".pronis-shared", ".hai-shared")
