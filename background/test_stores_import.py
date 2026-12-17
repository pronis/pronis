"""What the import must keep true: the other box's rows land by column name,
only the exact dump form is ever executed, and a second pass adds nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

BG = Path(__file__).resolve().parent
HOST = socket.gethostname()


def _run(script: str, home: Path, stores: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(BG / script), *args],
        env={
            **os.environ,
            "PRONIS_HOME_OVERRIDE": str(home.parent),
            "OPENJARVIS_HOME": str(home),
            "PRONIS_STORES_DIR": str(stores),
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
    # documents_fts is standalone: the import must feed it, on the document's
    # rowid, which is how the engine joins a hit back to its document.
    assert _q(b / "memory.db", "select d.id from documents_fts f join documents d on d.rowid = f.rowid"
              " where documents_fts match 'alpha'") == [("d1",)]


def test_a_forgotten_document_stays_gone_while_the_other_box_still_dumps_it(tmp_path):
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    row = "insert into documents values ('smoke', 'plain lane', '', '{}', 2.0);"
    fts = "insert into documents_fts(rowid, content, source) values (1, 'plain lane', '');"
    _sql(a / "memory.db", DOCS_FRESH + row + fts)
    _sql(b / "memory.db", DOCS_FRESH + row + fts)
    _publish(a, stores, "boxa")
    assert (stores / "boxa-documents.sql").read_text(), "empty dump"

    # Box b forgets it; box a has not dumped since, which is what brought it back.
    assert _run("stores.py", b, stores, "forget-document", "smoke").returncode == 0
    assert _q(b / "memory.db", "select count(*) from documents") == [(0,)]
    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert _q(b / "memory.db", "select count(*) from documents") == [(0,)]
    assert _q(b / "memory.db", "select count(*) from documents_fts") == [(0,)]

    # The id crosses: box a loses its copy at its own next import.
    for p in stores.glob(f"{HOST}-*"):
        p.rename(stores / p.name.replace(HOST, "boxb", 1))
    proc = _run("stores_import.py", a, stores)
    assert proc.returncode == 0, proc.stderr
    assert _q(a / "memory.db", "select count(*) from documents") == [(0,)]
    assert _q(a / "memory.db", "select count(*) from documents_fts") == [(0,)]


def test_fts_entries_take_their_documents_rowid(tmp_path):
    """B's index runs behind its table (documents 1 and 3, the index renumbered
    1 and 2 by the old merge), so an entry inserted without a rowid takes 3 and
    answers with B's own row 3 instead of the new document."""
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    _sql(a / "memory.db", DOCS_FRESH + "insert into documents values ('new', 'zebra', '', '{}', 2.0);")
    _sql(b / "memory.db", DOCS_FRESH +
         "insert into documents(rowid, id, content, created_at) values (1, 'old', 'keep', 1.0),"
         " (3, 'pear', 'pear', 1.0);"
         "insert into documents_fts(rowid, content, source) values (1, 'keep', ''), (2, 'pear', '');")
    _publish(a, stores, "boxa")
    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert _q(b / "memory.db", "select d.id from documents_fts f join documents d on d.rowid = f.rowid"
              " where documents_fts match 'zebra'") == [("new",)]


def test_a_continued_session_carries_its_newer_last_activity(tmp_path):
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    schema = "create table sessions (session_id text primary key, user_id text, last_activity real);"
    _sql(a / "sessions.db", schema + "insert into sessions values ('s1', 'u', 50.0), ('s2', 'u', 5.0);")
    _sql(b / "sessions.db", schema + "insert into sessions values ('s1', 'u', 10.0), ('s2', 'u', 9.0);")
    _publish(a, stores, "boxa")
    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    # Newer wins, older never rolls a local session back.
    assert _q(b / "sessions.db", "select session_id, last_activity from sessions order by 1") == [
        ("s1", 50.0), ("s2", 9.0)]


def test_a_tombstoned_chunk_crosses_and_a_live_one_never_revives_it(tmp_path):
    """A deletion crosses as `deleted_at`, which the engine's search already skips;
    a hard DELETE could not, since the other box's dump would bring the row back."""
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    schema = "create table knowledge_chunks (id text primary key, content text, deleted_at real);"
    _sql(a / "knowledge.db", schema + "insert into knowledge_chunks values ('dup', 'x', 70.0), ('kept', 'y', null);")
    _sql(b / "knowledge.db", schema + "insert into knowledge_chunks values ('dup', 'x', null), ('kept', 'y', 80.0);")
    _publish(a, stores, "boxa")
    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert _q(b / "knowledge.db", "select id, deleted_at from knowledge_chunks order by 1") == [
        ("dup", 70.0), ("kept", 80.0)]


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
    # A fact may hold U+2028, which JSON leaves as it is: still one line of the file.
    theirs = {"text": "only\u2028a", "source": "x", "created_at": 2.0, "trust": "t"}
    (a / "memory_facts.jsonl").write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in (mine, theirs)))
    # No trailing newline on B's last line: the append must still start a new line.
    (b / "memory_facts.jsonl").write_text(json.dumps(mine))
    _publish(a, stores, "boxa")

    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert "facts +1" in proc.stdout
    got = [json.loads(ln) for ln in (b / "memory_facts.jsonl").read_text().split("\n") if ln]
    assert got == [mine, theirs]
    assert "facts +0" in _run("stores_import.py", b, stores).stdout


def test_an_archive_on_the_other_box_crosses_and_this_boxs_copy_never_revives_it(tmp_path):
    server, stores = _box(tmp_path, "server")
    laptop, _ = _box(tmp_path, "laptop")
    noise = {"text": "caveman mode noise", "source": "auto", "created_at": 1.0, "trust": "auto"}
    keep = {"text": "Lives in Brussels", "source": "auto", "created_at": 2.0, "trust": "auto"}
    for home in (server, laptop):
        (home / "memory_facts.jsonl").write_text(json.dumps(noise) + "\n" + json.dumps(keep) + "\n")
    # The server's review as surface's facts.archive leaves it on disk.
    (server / "memory_facts.jsonl").write_text(json.dumps(keep) + "\n")
    (server / "memory_facts.archive.jsonl").write_text(json.dumps({**noise, "archived_at": 50.0}) + "\n")
    key = lambda t: hashlib.sha256(t.encode()).hexdigest()[:16]  # noqa: E731
    (server / "memory_facts.reviewed.json").write_text(json.dumps([key(noise["text"]), key(keep["text"])]))
    _publish(server, stores, "server")
    assert (stores / "server-facts-decisions.json").read_text(), "fixture empty"
    _publish(laptop, stores, "laptop")  # still holds the noise: the dump the server must not take back

    proc = _run("stores_import.py", laptop, stores)
    assert proc.returncode == 0, proc.stderr
    assert "fact decisions reviewed +2, archived +1, restored +0" in proc.stdout
    assert [json.loads(ln)["text"] for ln in (laptop / "memory_facts.jsonl").read_text().splitlines()] == [
        "Lives in Brussels"]
    assert json.loads((laptop / "memory_facts.archive.jsonl").read_text())["archived_at"] == 50.0

    # The server reads the laptop's dump, made before the laptop had heard of the archive.
    for p in stores.glob("server-*"):
        p.rename(stores / p.name.replace("server", HOST, 1))
    proc = _run("stores_import.py", server, stores)
    assert proc.returncode == 0, proc.stderr
    assert "facts +0" in proc.stdout
    assert "caveman" not in (server / "memory_facts.jsonl").read_text()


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
    # Right form, but not literals: a subquery reading the target, a function call.
    (stores / "evil4-documents.sql").write_text(
        'INSERT INTO "documents"("id","content","created_at") VALUES(\'n\',(SELECT content FROM main.documents),2.0);\n')
    (stores / "evil5-documents.sql").write_text(
        'INSERT INTO "documents"("id","content","created_at") VALUES(\'n\',hex(randomblob(9)),2.0);\n')
    (stores / "fine-knowledge.sql").write_text('INSERT INTO "knowledge_chunks"("id","content") VALUES(\'k1\',\'c\');\n')

    proc = _run("stores_import.py", b, stores)
    assert proc.returncode != 0
    for name in ("evil-documents.sql", "evil2-documents.sql", "evil3-documents.sql",
                 "evil4-documents.sql", "evil5-documents.sql"):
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


def test_rows_each_box_derives_itself_never_cross(tmp_path):
    """Docs git already carries are indexed per box with fresh chunk ids; a crossed
    copy lands beside the local one as a duplicate."""
    a, stores = _box(tmp_path, "a")
    b, _ = _box(tmp_path, "b")
    schema = "create table knowledge_chunks (id text primary key, source text, deleted_at real);"
    rows = "insert into knowledge_chunks values ('d', 'hai-os-docs', null), ('s', 'system:hai-os', null), ('u', 'upload', null);"
    _sql(a / "knowledge.db", schema + rows)
    _sql(b / "knowledge.db", schema)
    _publish(a, stores, "boxa")
    assert "'u'" in (stores / "boxa-knowledge.sql").read_text()
    assert "'d'" not in (stores / "boxa-knowledge.sql").read_text(), "a derived row was dumped"
    # A dump written before the filter still carries them: the import drops them too.
    (stores / "boxa-knowledge.sql").write_text(
        "\n".join(f'INSERT INTO "knowledge_chunks"("id","source","deleted_at") VALUES(\'{i}\',\'{s}\',NULL);'
                  for i, s in (("d", "hai-os-docs"), ("s", "system:hai-os"), ("u", "upload"))))
    proc = _run("stores_import.py", b, stores)
    assert proc.returncode == 0, proc.stderr
    assert _q(b / "knowledge.db", "select id from knowledge_chunks") == [("u",)]
