"""What the import must keep true: the other box's rows land by column name,
only the exact dump form is ever executed, and a second pass adds nothing.
"""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

BG = Path(__file__).resolve().parent
HOST = socket.gethostname()


def _run(script: str, home: Path, stores: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(BG / script)],
        env={
            **os.environ,
            "HAI_HOME_OVERRIDE": str(home.parent),
            "OPENJARVIS_HOME": str(home),
            "HAI_STORES_DIR": str(stores),
        },
        capture_output=True, text=True, timeout=30,
    )


def _box(tmp: Path, name: str) -> tuple[Path, Path]:
    home = tmp / name / ".openjarvis"
    home.mkdir(parents=True)
    return home, tmp / "stores"


def _publish(home: Path, stores: Path, as_host: str) -> None:
    """Dump `home` the way a box does, then name the files after `as_host`."""
    proc = _run("stores.py", home, stores)
    assert proc.returncode == 0, proc.stderr
    for p in stores.glob(f"{HOST}-*"):
        p.rename(stores / p.name.replace(HOST, as_host, 1))


def _sql(db: Path, script: str) -> None:
    con = sqlite3.connect(db)
    con.executescript(script)
    con.commit()
    con.close()


def _q(db: Path, sql: str) -> list:
    con = sqlite3.connect(db)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


DOCS_FRESH = (
    "create table documents (id text primary key, content text not null,"
    " source text not null default '', metadata text not null default '{}',"
    " created_at real not null);"
    "create virtual table documents_fts using fts5(content, source);"
)
SESSIONS = (
    "create table sessions (session_id text primary key, user_id text,"
    " display_name text default '', created_at real);"
    "create table session_messages (id integer primary key, session_id text not null,"
    " role text not null, content text not null, channel text default '',"
    " timestamp real, metadata text default '{}');"
)


def test_a_dump_from_a_differently_ordered_table_loads_by_name(tmp_path):
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    # A: migrated by ALTER TABLE, so created_at and metadata sit last.
    _sql(a / "memory.db", "create table documents (id text primary key, content text not null,"
         " source text not null default '');"
         "alter table documents add column metadata text not null default '{}';"
         "alter table documents add column created_at real not null default 0;"
         "insert into documents values ('d1', 'alpha beta', 'src', '{}', 42.5);")
    _sql(b / "memory.db", DOCS_FRESH)
    _publish(a, stores, "boxa")
    assert (stores / "boxa-documents.sql").read_text(), "empty dump"

    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert "documents +1" in proc.stdout
    assert _q(b / "memory.db", "select id, content, source, metadata, created_at from documents") == [
        ("d1", "alpha beta", "src", "{}", 42.5)
    ]
    # documents_fts is standalone: the import must feed it.
    assert _q(b / "memory.db", "select content from documents_fts where documents_fts match 'alpha'") == [
        ("alpha beta",)
    ]


def test_sessions_round_trip_reassigns_ids_and_is_idempotent(tmp_path):
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    _sql(a / "sessions.db", SESSIONS +
         "insert into sessions values ('s1', 'u', 'Chat', 1760000000.123456);"
         "insert into session_messages(id, session_id, role, content, timestamp)"
         " values (1, 's1', 'user', 'hi', 1.25), (2, 's1', 'assistant', 'it''s\nok', 2.5);")
    _sql(b / "sessions.db", SESSIONS +
         "insert into sessions values ('s0', 'u', '', 1.0);"
         "insert into session_messages(id, session_id, role, content, timestamp)"
         " values (1, 's0', 'user', 'local', 0.5);")
    _publish(a, stores, "boxa")

    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert "sessions +1, session_messages +2" in proc.stdout, proc.stdout
    rows = _q(b / "sessions.db", "select id, session_id, content, timestamp from session_messages order by id")
    assert rows == [(1, "s0", "local", 0.5), (2, "s1", "hi", 1.25), (3, "s1", "it's\nok", 2.5)]
    assert _q(b / "sessions.db", "select created_at from sessions where session_id='s1'") == [(1760000000.123456,)]

    again = _run("stores_import.py", b, stores)
    assert again.returncode == 0 and "sessions +0, session_messages +0" in again.stdout, again.stdout
    assert len(_q(b / "sessions.db", "select 1 from session_messages")) == 3


def test_facts_merge_without_duplicates(tmp_path):
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    mine = {"text": "shared", "source": "x", "created_at": 1.0, "trust": "t"}
    theirs = {"text": "only a", "source": "x", "created_at": 2.0, "trust": "t"}
    (a / "memory_facts.jsonl").write_text(json.dumps(mine) + "\n" + json.dumps(theirs) + "\n")
    # No trailing newline on B's last line: the append must still start a new line.
    (b / "memory_facts.jsonl").write_text(json.dumps(mine))
    _publish(a, stores, "boxa")

    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert "facts +1" in proc.stdout
    got = [json.loads(ln) for ln in (b / "memory_facts.jsonl").read_text().splitlines()]
    assert got == [mine, theirs]
    assert "facts +0" in _run("stores_import.py", b, stores).stdout


def test_this_boxes_own_files_are_skipped(tmp_path):
    b, stores = _box(tmp_path, "b")
    _sql(b / "memory.db", DOCS_FRESH)
    stores.mkdir()
    own = stores / f"{HOST}-documents.sql"
    own.write_text('INSERT INTO "documents"("id","content","created_at") VALUES(\'o\',\'mine\',1.0);')
    (stores / f"{HOST}-facts.jsonl").write_text('{"text":"t","created_at":1.0}\n')
    assert own.read_text(), "fixture empty"
    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert "documents +0" in proc.stdout and "facts +0" in proc.stdout
    assert _q(b / "memory.db", "select 1 from documents") == []
    assert not (b / "memory_facts.jsonl").exists()


def test_a_dump_with_a_foreign_statement_is_rejected_and_changes_nothing(tmp_path):
    b, stores = _box(tmp_path, "b")
    _sql(b / "memory.db", DOCS_FRESH + "insert into documents values ('k', 'keep', '', '{}', 1.0);")
    _sql(b / "knowledge.db", "create table knowledge_chunks (id text primary key, content text);")
    stores.mkdir()
    good = 'INSERT INTO "documents"("id","content","created_at") VALUES(\'n\',\'new\',2.0);\n'
    (stores / "evil-documents.sql").write_text(good + "DROP TABLE documents;\n")
    (stores / "evil2-documents.sql").write_text(good.replace("INSERT INTO", "INSERT INTO main.", 1))
    (stores / "evil3-documents.sql").write_text(good.rstrip("\n") + " DROP TABLE documents;\n")
    (stores / "fine-knowledge.sql").write_text('INSERT INTO "knowledge_chunks"("id","content") VALUES(\'k1\',\'c\');\n')

    proc = _run("stores_import.py", b, stores)
    assert proc.returncode != 0
    for name in ("evil-documents.sql", "evil2-documents.sql", "evil3-documents.sql"):
        assert name in proc.stderr, proc.stderr
    assert _q(b / "memory.db", "select id from documents") == [("k",)], "the real table was touched"
    # The other store still imported: one bad file does not stop the rest.
    assert _q(b / "knowledge.db", "select id from knowledge_chunks") == [("k1",)]


def test_a_missing_target_db_is_skipped_not_created(tmp_path):
    b, stores = _box(tmp_path, "b")
    stores.mkdir()
    (stores / "boxa-documents.sql").write_text('INSERT INTO "documents"("id","content") VALUES(\'n\',\'x\');\n')
    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert "skipping documents" in proc.stdout
    assert not (b / "memory.db").exists()
