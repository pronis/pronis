"""What the snapshot must keep true: it degrades, and it never carries a secret.

`observe.py` reads six databases and files that may each be absent, stale or
locked. The failure that matters is not a missing source — that is the normal
state of a box mid-build — but a missing source taking the whole page down with
it, or a source handing the page something it must not show.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

OBSERVE = Path(__file__).resolve().parent / "observe.py"
REPO = OBSERVE.parent.parent
# The nine tiles the page draws. Named here rather than imported so a section
# silently dropped from SECTIONS fails this test instead of emptying a tile.
TILES = ("doctor", "knowledge", "security", "agents", "sessions",
         "activity", "work", "vault", "components", "surface")


def run(tmp: Path, **env: str) -> tuple[dict, Path]:
    """One snapshot against a box described entirely by `env`."""
    out = tmp / "snapshot.json"
    proc = subprocess.run(
        [sys.executable, str(OBSERVE)],
        env={
            **os.environ,
            "HAI_HOME_OVERRIDE": str(tmp / "home"),
            "OPENJARVIS_HOME": str(tmp / "home/.openjarvis"),
            "HAI_DOCTOR_JSON": str(tmp / "missing-doctor.json"),
            "HAI_VAULT": str(tmp / "missing-vault"),
            "HAI_SURFACE_SESSION_LOG": str(tmp / "missing-sessions.db"),
            # Port 1 refuses instantly: an unreachable ActivityWatch without a
            # three-second timeout in every test.
            "HAI_AW_BASE": "http://127.0.0.1:1",
            "HAI_SNAPSHOT": str(out),
            **env,
        },
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(out.read_text()), out


def test_a_box_with_none_of_its_sources_still_writes_every_tile(tmp_path):
    data, out = run(tmp_path)
    assert set(TILES) <= set(data), f"missing tiles: {set(TILES) - set(data)}"
    # The six that have to reach outside the repo say why they are empty; the
    # page prints that sentence where the rows would be.
    for tile in ("doctor", "knowledge", "security", "agents", "activity", "vault", "surface"):
        assert "error" in data[tile], f"{tile} did not degrade: {data[tile]}"
    # The three that read this repo work on any checkout, so they stay live.
    assert data["components"]["components"], "SYSTEM.md parsed to nothing"
    assert data["work"]["entries"], "PROGRESS.md parsed to nothing"
    assert data["sessions"]["stores"], "sessions reported no stores at all"
    assert not list(out.parent.glob("*.tmp")), "the half-written file was left behind"


def test_the_audit_preview_never_reaches_the_snapshot(tmp_path):
    """`content_preview` holds the matched secret. Counts may ship; it may not."""
    home = tmp_path / "home/.openjarvis"
    home.mkdir(parents=True)
    con = sqlite3.connect(home / "audit.db")
    con.execute(
        "create table security_events (timestamp real, event_type text, "
        "action_taken text, content_preview text)"
    )
    con.executemany(
        "insert into security_events values (?, ?, ?, ?)",
        [(1757000000.0, "secret_detected", "blocked", "sk-live-CANARY-must-not-ship"),
         (1757000001.0, "secret_detected", "blocked", "another canary")],
    )
    con.commit()
    con.close()

    data, out = run(tmp_path)
    assert data["security"]["events"] == 2, data["security"]
    assert data["security"]["by_type"] == [{"event": "secret_detected", "count": 2}]
    raw = out.read_text()
    assert "CANARY" not in raw, "the matched secret text reached the snapshot"
    assert "content_preview" not in raw


def test_the_doctor_board_is_read_in_the_shape_D5_writes(tmp_path):
    """`last.json` has `parts` as a list of rows and dates them `generated_at`."""
    board = tmp_path / "last.json"
    board.write_text(json.dumps({
        "generated_at": "2026-09-08T09:00:00+00:00",
        "parts": [
            {"name": "engine", "status": "up", "wired": True, "output": "ok"},
            {"name": "senses", "status": "absent", "wired": False, "output": "no unit"},
        ],
    }))
    data, _ = run(tmp_path, HAI_DOCTOR_JSON=str(board))
    doctor = data["doctor"]
    assert doctor["generated"] == "2026-09-08T09:00:00+00:00"
    assert (doctor["up"], doctor["wired"], doctor["total"]) == (1, 1, 2)
    assert [p["name"] for p in doctor["parts"]] == ["engine", "senses"]


def test_a_gateway_run_is_measured_beyond_its_own_budget_poll(tmp_path):
    """The poll writes a delta every 30s, so raw event counts say nothing."""
    log = tmp_path / "sessions.db"
    con = sqlite3.connect(log)
    con.execute("create table events (id integer primary key autoincrement, "
                "session_id text not null, payload text not null)")
    poll = {"type": "STATE_DELTA", "timestamp": 1757000000.0,
            "delta": [{"op": "add", "path": "/budget", "value": {"tokens_spent": 0}}]}
    real = {"type": "STATE_DELTA", "timestamp": 1757000600.0,
            "delta": [{"op": "add", "path": "/activity/0", "value": {"title": "a run"}}]}
    said = {"type": "MESSAGES_SNAPSHOT", "timestamp": 1757000600.0,
            "messages": [{"role": "user", "content": "are you there"},
                         {"role": "assistant", "content": "yes"}]}
    con.executemany(
        "insert into events (session_id, payload) values (?, ?)",
        [("run-old", json.dumps(poll))]
        + [("run-new", json.dumps(e)) for e in (poll, poll, real, said)],
    )
    con.commit()
    con.close()

    data, _ = run(tmp_path, HAI_SURFACE_SESSION_LOG=str(log))
    surface = data["surface"]
    newest = surface["runs"][0]
    assert newest["run"] == "run-new", surface["runs"]
    assert (newest["events"], newest["beyond_poll"]) == (4, 2)
    assert newest["minutes"] == 10.0
    # The owner's call (B.16): this is the one source whose content is shown.
    assert surface["messages"] == [
        {"role": "user", "text": "are you there"},
        {"role": "assistant", "text": "yes"},
    ]
