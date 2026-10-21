"""merge_engine_home: two homes become one, and a second run changes nothing."""

import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "merge_engine_home", Path(__file__).with_name("merge_engine_home.py"))
assert _spec and _spec.loader
meh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(meh)

SESSIONS = """
CREATE TABLE sessions (session_id TEXT PRIMARY KEY, created_at REAL);
CREATE TABLE session_messages (id INTEGER PRIMARY KEY, session_id TEXT NOT NULL,
    role TEXT NOT NULL, content TEXT NOT NULL, timestamp REAL);
"""
DOCS = """
CREATE TABLE documents (id TEXT PRIMARY KEY, content TEXT NOT NULL, source TEXT DEFAULT '');
CREATE VIRTUAL TABLE documents_fts USING fts5(content, source);
"""


def _db(path, schema, rows):
    con = sqlite3.connect(path)
    con.executescript(schema)
    for sql, args in rows:
        con.execute(sql, args)
    con.commit()
    con.close()


def _homes(tmp_path):
    src, dst = tmp_path / "xdg", tmp_path / "home"
    src.mkdir()
    dst.mkdir()
    msg = "INSERT INTO session_messages(session_id, role, content, timestamp) VALUES(?,?,?,?)"
    _db(src / "sessions.db", SESSIONS, [
        ("INSERT INTO sessions VALUES(?,?)", ("a", 1.0)),
        (msg, ("a", "user", "hello from xdg", 1.0)),
        (msg, ("a", "assistant", "hi", 2.0)),
    ])
    _db(dst / "sessions.db", SESSIONS, [
        ("INSERT INTO sessions VALUES(?,?)", ("b", 3.0)),
        (msg, ("b", "user", "hello from home", 3.0)),
    ])
    _db(src / "memory.db", DOCS, [
        ("INSERT INTO documents VALUES(?,?,?)", ("d1", "zebra crossing notes", "x")),
    ])
    _db(dst / "memory.db", DOCS, [])
    _db(src / "traces.db", "CREATE TABLE traces (id INTEGER PRIMARY KEY, trace_id TEXT UNIQUE);",
        [("INSERT INTO traces(trace_id) VALUES(?)", ("t1",))])
    fact = lambda text, at: json.dumps({"text": text, "created_at": at})  # noqa: E731
    (src / meh.FACTS).write_text(fact("shared", 1.0) + "\n" + fact("only xdg", 2.0) + "\n")
    (dst / meh.FACTS).write_text(fact("shared", 1.0) + "\n")
    (src / "config.toml").write_text("x = 1\n")
    return src, dst


def _q(path, sql):
    con = sqlite3.connect(path)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_merges_and_is_idempotent(tmp_path):
    src, dst = _homes(tmp_path)

    dry = meh.merge(src, dst, apply=False)
    assert "sessions.db: session_messages +2" in dry
    assert _q(dst / "sessions.db", "SELECT count(*) FROM session_messages") == [(1,)]
    assert not (dst / "traces.db").exists()

    report = meh.merge(src, dst, apply=True)
    assert report == [
        "memory.db: documents +1",
        "sessions.db: sessions +1",
        "sessions.db: session_messages +2",
        "traces.db: copied whole (destination had none)",
        f"{meh.FACTS}: +1",
        "not merged (by hand if needed): config.toml",
    ]
    rows = _q(dst / "sessions.db", "SELECT id, session_id, content FROM session_messages ORDER BY id")
    assert rows == [(1, "b", "hello from home"), (2, "a", "hello from xdg"), (3, "a", "hi")]
    assert _q(dst / "memory.db", "SELECT count(*) FROM documents_fts WHERE documents_fts MATCH 'zebra'") == [(1,)]
    assert _q(dst / "traces.db", "SELECT trace_id FROM traces") == [("t1",)]
    facts = [json.loads(line)["text"] for line in (dst / meh.FACTS).read_text().splitlines()]
    assert facts == ["shared", "only xdg"]

    assert meh.merge(src, dst, apply=True) == ["not merged (by hand if needed): config.toml"]


def test_reorders_columns_by_name(tmp_path):
    """A migrated store appends columns; a fresh one has them in schema order."""
    src, dst = tmp_path / "s", tmp_path / "d"
    src.mkdir()
    dst.mkdir()
    _db(src / "knowledge.db", "CREATE TABLE k (id TEXT PRIMARY KEY, body TEXT, extra TEXT);",
        [("INSERT INTO k VALUES(?,?,?)", ("1", "text", "more"))])
    _db(dst / "knowledge.db", "CREATE TABLE k (id TEXT PRIMARY KEY, extra TEXT, body TEXT);", [])
    meh.merge(src, dst, apply=True)
    assert _q(dst / "knowledge.db", "SELECT id, extra, body FROM k") == [("1", "more", "text")]


def test_apply_refuses_while_a_home_is_held(tmp_path, capsys):
    src, dst = _homes(tmp_path)
    # holders() skips its own pid, so the holder is another process
    hold = subprocess.Popen([sys.executable, "-c", "import sys; f = open(sys.argv[1]); sys.stdin.read()",
                             str(dst / "sessions.db")], stdin=subprocess.PIPE)
    try:
        for _ in range(100):
            if meh.holders(dst):
                break
            subprocess.run(["sleep", "0.05"])
        assert meh.main(["--apply", str(src), str(dst)]) == 1
    finally:
        hold.communicate(b"")
    assert "refusing" in capsys.readouterr().out
    assert _q(dst / "sessions.db", "SELECT count(*) FROM session_messages") == [(1,)]


def test_fts_keeps_each_documents_rowid(tmp_path):
    """A deleted document leaves a gap in the rowids; the engine joins the index
    on rowid, so a renumbered index answers with the wrong document."""
    src, dst = tmp_path / "s", tmp_path / "d"
    src.mkdir()
    dst.mkdir()
    _db(src / "memory.db", DOCS, [("INSERT INTO documents VALUES(?,?,?)", ("d3", "zebra", ""))])
    _db(dst / "memory.db", DOCS, [
        ("INSERT INTO documents(rowid, id, content) VALUES(?,?,?)", (1, "d1", "apple")),
        ("INSERT INTO documents(rowid, id, content) VALUES(?,?,?)", (3, "d2", "pear")),
    ])
    meh.merge(src, dst, apply=True)
    hit = ("SELECT d.id FROM documents_fts f JOIN documents d ON d.rowid = f.rowid "
           "WHERE documents_fts MATCH ?")
    con = sqlite3.connect(dst / "memory.db")
    try:
        assert [con.execute(hit, (w,)).fetchall() for w in ("apple", "pear", "zebra")] == [
            [("d1",)], [("d2",)], [("d3",)]]
    finally:
        con.close()
