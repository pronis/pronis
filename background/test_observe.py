"""What the snapshot must keep true: it degrades, and it never carries a secret.

`observe.py` reads a dozen databases and files that may each be absent, stale or
locked. The failure that matters is not a missing source — that is the normal
state of a box mid-build — but a missing source taking the whole page down with
it, or a source handing the page something it must not show.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import select
import sqlite3
import stat
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

OBSERVE = Path(__file__).resolve().parent / "observe.py"
REPO = OBSERVE.parent.parent
# Every tile the page draws. Named here rather than imported so a section
# silently dropped from SECTIONS fails this test instead of emptying a tile.
TILES = ("doctor", "knowledge", "memory", "security", "agents", "sessions",
         "activity", "work", "vault", "components", "surface",
         "traces", "conversation", "senses", "context", "operator", "model")


def observer_env(tmp: Path, **env: str) -> dict[str, str]:
    return {
        **os.environ,
        "PRONIS_HOME_OVERRIDE": str(tmp / "home"),
        # The jobs table merges the addons ~/.config/pronis/addons turns on: the defaults here.
        "HOME": str(tmp / "home"),
        "OPENJARVIS_HOME": str(tmp / "home/.openjarvis"),
        "PRONIS_DOCTOR_JSON": str(tmp / "missing-doctor.json"),
        "PRONIS_VAULT": str(tmp / "missing-vault"),
        "PRONIS_SURFACE_SESSION_LOG": str(tmp / "missing-sessions.db"),
        # Port 1 refuses instantly: an unreachable ActivityWatch without a
        # three-second timeout in every test.
        "PRONIS_AW_BASE": "http://127.0.0.1:1",
        "PRONIS_CONTEXT_DB": str(tmp / "missing-context.sqlite3"),
        "PRONIS_SENSES_QUEUE": str(tmp / "missing-queue.db"),
        # Not the repo's real jobs.toml: a test that reads the running box
        # measures the box, not the code.
        "PRONIS_JOBS_TOML": str(tmp / "missing-jobs.toml"),
        "PRONIS_LLAMA_UNIT": str(tmp / "missing-llama.service"),
        # Unset, not pointed at a file: "this box has not said where its
        # anneal store is" is the state the memory tile has to report.
        "PRONIS_ANNEAL_DB": "",
        "PRONIS_ANNEAL_MCP_COMMAND": "",
        "PRONIS_MEMORYFIELD_ROOT": "",
        "PRONIS_MEMORYFIELD_SHARED_ROOT": str(tmp / "missing-shared-memoryfield"),
        "PRONIS_SNAPSHOT": str(tmp / "snapshot.json"),
        # Never publish a test snapshot into the synced directory.
        "PRONIS_BOXES": str(tmp / "boxes"),
        **env,
    }


def run(tmp: Path, **env: str) -> tuple[dict, Path]:
    """One snapshot against a box described entirely by `env`."""
    out = tmp / "snapshot.json"
    proc = subprocess.run(
        [sys.executable, str(OBSERVE)], env=observer_env(tmp, **env),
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
    data, _ = run(tmp_path, PRONIS_DOCTOR_JSON=str(board))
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

    data, _ = run(tmp_path, PRONIS_SURFACE_SESSION_LOG=str(log))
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


def test_a_queue_payload_never_reaches_the_snapshot(tmp_path):
    """senses payloads are paths into the private vault. Counts only."""
    queue = tmp_path / "queue.db"
    con = sqlite3.connect(queue)
    con.execute(
        "create table events (id integer primary key, source text, kind text, "
        "taint text, acked integer, received_at real, payload text)"
    )
    con.executemany(
        "insert into events values (?, ?, ?, ?, ?, ?, ?)",
        [(1, "watchdog", "modified", "EXTERNAL", 1, 1757000000.0,
          '{"path": "/home/someone/private/CANARY-vault-note.md"}'),
         (2, "watchdog", "created", "EXTERNAL", 0, 1757000001.0,
          '{"path": "/home/someone/private/CANARY-second.md"}'),
         (3, "dbus-notify", "notification", "TRUSTED", 1, 1757000002.0, '{}')],
    )
    con.commit()
    con.close()

    data, out = run(tmp_path, PRONIS_SENSES_QUEUE=str(queue))
    senses = data["senses"]
    assert (senses["events"], senses["acked"], senses["pending"]) == (3, 2, 1)
    assert senses["by_source"] == [{"name": "watchdog", "events": 2},
                                   {"name": "dbus-notify", "events": 1}]
    assert {t["name"] for t in senses["by_taint"]} == {"EXTERNAL", "TRUSTED"}
    raw = out.read_text()
    assert "CANARY" not in raw, "a queue payload reached the snapshot"
    assert "/home/someone" not in raw, "a vault path reached the snapshot"


def test_only_a_channel_a_person_types_on_is_quoted(tmp_path):
    """Ingest channels carry the payload itself. Count them, never open them."""
    home = tmp_path / "home/.openjarvis"
    home.mkdir(parents=True)
    con = sqlite3.connect(home / "sessions.db")
    con.execute("create table sessions (id integer primary key)")
    con.execute("create table session_messages (id integer primary key, role text, "
                "content text, channel text, timestamp real)")
    con.execute("insert into sessions values (1)")
    con.executemany(
        "insert into session_messages values (?, ?, ?, ?, ?)",
        [(1, "user", "CANARY /home/someone/private/note.md", "senses", 1757000000.0),
         (2, "assistant", "CANARY summary of that note", "senses", 1757000001.0),
         (3, "user", "what is the weather", "cli", 1757000002.0)],
    )
    con.commit()
    con.close()

    data, out = run(tmp_path)
    talk = data["conversation"]
    assert talk["messages"] == 3, "every channel is counted"
    assert [m["text"] for m in talk["recent"]] == ["what is the weather"]
    assert {c["channel"]: c["quotable"] for c in talk["by_channel"]} == {
        "senses": False, "cli": True}
    assert "CANARY" not in out.read_text(), "an ingest turn was quoted"


def test_a_trace_is_priced_by_its_own_columns(tmp_path):
    """The model is a .gguf path; only its name identifies it on a tile."""
    home = tmp_path / "home/.openjarvis"
    home.mkdir(parents=True)
    con = sqlite3.connect(home / "traces.db")
    con.execute("create table traces (query text, agent text, model text, engine text, "
                "outcome text, total_tokens integer, total_latency_seconds real, "
                "started_at real)")
    con.execute("create table trace_steps (id integer primary key)")
    con.executemany(
        "insert into traces values (?, ?, ?, ?, ?, ?, ?, ?)",
        [("say pong", "orchestrator", "/home/x/models/Qwen3-0.6B-Q8_0.gguf", "multi",
          None, 100, 4.0, 1757000000.0),
         ("say ping", "orchestrator", "/home/x/models/Qwen3-0.6B-Q8_0.gguf", "multi",
          "ok", 200, 10.0, 1757000010.0)],
    )
    con.execute("insert into trace_steps values (1)")
    con.commit()
    con.close()

    data, _ = run(tmp_path)
    traces = data["traces"]
    assert (traces["traces"], traces["tokens"], traces["steps"]) == (2, 300, 1)
    assert traces["median_seconds"] == 10.0
    newest = traces["recent"][0]
    assert newest["model"] == "Qwen3-0.6B-Q8_0.gguf", "the whole path reached the tile"
    assert traces["recent"][1]["outcome"] == "-", "a null outcome must not blank a row"


def no_addons(tmp: Path) -> None:
    """An empty state file: the addons' own jobs (the morning brief's, on by default) stay out of an exact job list."""
    state = tmp / "home/.config/pronis/addons"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text("")


def test_the_operator_says_never_run_rather_than_going_quiet(tmp_path):
    """No `jobs_status.json` is the answer on this box, not a broken tile."""
    no_addons(tmp_path)
    manifest = tmp_path / "jobs.toml"
    manifest.write_text(
        '[jobs.observe]\ntrigger = "idle"\ngates = []\n'
        '[jobs.dream-tick]\ntrigger = "idle"\ngates = ["afk", "change"]\nenabled = false\n'
    )
    data, _ = run(tmp_path, PRONIS_JOBS_TOML=str(manifest))
    never = data["operator"]
    assert never["ever_run"] is False
    assert [j["job"] for j in never["jobs"]] == ["dream-tick", "observe"]
    assert never["jobs"][0]["gates"] == "afk, change"
    assert never["jobs"][1]["gates"] == "none"
    assert all(j["last"] is None for j in never["jobs"])
    assert [j["enabled"] for j in never["jobs"]] == [False, True]

    (tmp_path / "jobs_status.json").write_text(json.dumps({
        "observe": {"status": "ran", "at": "2025-09-04T10:00:00+00:00", "ran_at": "2025-09-04T10:00:00+00:00"},
        "dream-tick": {"status": "skipped (disabled)", "at": "2025-09-04T10:00:00+00:00", "ran_at": None},
    }))
    data, _ = run(tmp_path, PRONIS_JOBS_TOML=str(manifest))
    ran = data["operator"]
    assert ran["ever_run"] is True
    assert ran["jobs"][1]["last"].startswith("2025-09-04")
    assert ran["jobs"][0]["status"] == "skipped (disabled)"
    assert ran["jobs"][0]["last"] is None, "one job running does not date the others"


def test_the_operator_reads_this_machines_job_overlay_and_skips_orphans(tmp_path):
    no_addons(tmp_path)
    manifest = tmp_path / "jobs.toml"
    manifest.write_text('[jobs.observe]\ntrigger = "idle"\ngates = []\n')
    (tmp_path / "jobs.local.toml").write_text(
        '[jobs.observe]\nenabled = false\n[jobs.gone]\nenabled = true\n')
    data, _ = run(tmp_path, PRONIS_JOBS_TOML=str(manifest))
    assert [(j["job"], j["enabled"]) for j in data["operator"]["jobs"]] == [("observe", False)]


def test_the_dial_is_read_from_what_the_gateway_published(tmp_path, monkeypatch):
    """The live surface's own `/budget` delta, not a second copy of the config."""
    sys.path.insert(0, str(OBSERVE.parent))
    import observe

    log = tmp_path / "sessions.db"
    con = sqlite3.connect(log)
    con.execute("create table events (id integer primary key autoincrement, "
                "session_id text not null, payload text not null)")
    con.executemany(
        "insert into events (session_id, payload) values ('r', ?)",
        [(json.dumps({"delta": [{"op": "add", "path": "/budget",
                                 "value": {"dial": "researcher"}}]}),),
         (json.dumps({"delta": [{"op": "add", "path": "/activity/0",
                                 "value": {"title": "unrelated"}}]}),)],
    )
    con.commit()
    con.close()

    monkeypatch.setenv("PRONIS_SURFACE_SESSION_LOG", str(log))
    assert observe.dial_the_gateway_last_set() == "researcher"

    monkeypatch.setenv("PRONIS_SURFACE_SESSION_LOG", str(tmp_path / "gone.db"))
    assert observe.dial_the_gateway_last_set() is None, "a box that never ran has no dial"


def test_the_model_tile_reads_the_unit_rather_than_a_second_copy(tmp_path):
    """The unit is the only place the served GGUF and the window are written.

    A tile that repeated either would be a second copy to keep in step, and the
    one it would drift from is the one systemd actually starts.
    """
    models = tmp_path / "models"
    models.mkdir()
    (models / "Served-4B.gguf").write_bytes(b"GGUF" + b"\0" * 4096)
    (models / "Older-0.6B.gguf").write_bytes(b"GGUF")
    unit = tmp_path / "pronis-llama-server.service"
    unit.write_text(
        "[Unit]\n"
        f"ConditionPathExists={tmp_path}/bin/llama-server\n"
        "[Service]\n"
        f"Environment=LLAMA_MODEL={models}/Served-4B.gguf\n"
        "Environment=LLAMA_CTX_SIZE=32768\n"
    )
    data, _ = run(tmp_path, PRONIS_LLAMA_UNIT=str(unit))
    m = data["model"]
    assert m["model"] == "Served-4B.gguf", m
    # `Environment=LLAMA_MODEL=` has two `=`; splitting on the first kept the
    # variable name inside the path and every file read then missed.
    assert m["path"] == f"{models}/Served-4B.gguf", "the unit line was parsed, not split"
    assert m["present"] is True and m["context_tokens"] == 32768
    assert m["beside"] == ["Older-0.6B.gguf"], "the other GGUF on the box is an option, so it is named"
    assert m["server_present"] is False, "nothing was installed at the unit's binary path"


def test_a_box_with_no_model_says_so_rather_than_reporting_a_window(tmp_path):
    """The empty state the page turns into an instruction — it has to be true."""
    unit = tmp_path / "unit.service"
    unit.write_text(f"Environment=LLAMA_MODEL={tmp_path}/nothing/absent.gguf\n")
    data, _ = run(tmp_path, PRONIS_LLAMA_UNIT=str(unit))
    assert data["model"]["present"] is False
    assert data["model"]["gigabytes"] is None
    assert data["model"]["context_tokens"] is None, "no LLAMA_CTX_SIZE line is not a window of 0"


def test_the_memory_tile_names_every_tier_including_the_unwired_ones(tmp_path):
    """A tier the box has not connected is the point of the tile, not a gap.

    Two of the five are designed and waiting on a decision rather than on code,
    so a tile that listed only the stores holding rows would report a system
    that remembers one way.
    """
    home = tmp_path / "home/.openjarvis"
    home.mkdir(parents=True)
    (home / "memory_facts.jsonl").write_text('{"fact": "one"}\n{"fact": "two"}\n')
    con = sqlite3.connect(home / "memory.db")
    con.execute("create table documents (id integer primary key, body text)")
    con.execute("insert into documents (body) values ('indexed')")
    con.commit()
    con.close()

    data, _ = run(tmp_path)
    tiers = {t["tier"]: t for t in data["memory"]["tiers"]}
    assert set(tiers) == {"facts", "documents", "knowledge", "anneal", "memoryfield"}
    assert tiers["facts"]["count"] == 2
    assert tiers["documents"]["count"] == 1
    # No knowledge.db in this fixture: absent must read as "nothing there yet",
    # never as a zero that looks like an empty store.
    assert tiers["knowledge"]["count"] is None
    for tier in ("anneal", "memoryfield"):
        assert tiers[tier]["wired"] is False
        assert tiers[tier]["store"] == "unset"
        assert tiers[tier]["enable"], f"{tier} says it is off without saying how to turn it on"
    # The gate that decides what may become an instruction, from the one copy
    # of it in memory/memory_policy.py.
    assert data["memory"]["policy"]["instruction_grade"] == [
        "constraint", "preference", "principle"
    ]
    assert "owner_decision" in data["memory"]["policy"]["provenance"]


def test_the_anneal_store_is_never_guessed_at(tmp_path):
    """Several `memory.db` files exist on a real box; only a declared one counts.

    Opening the wrong one would report another tool's store as this system's
    memory — and opening the right one while `anneal-memory serve` holds it
    unlinks the WAL. The tile reads the path from the seam that configures it,
    and reports size rather than a row count even then.
    """
    store = tmp_path / "declared" / "memory.db"
    store.parent.mkdir(parents=True)
    store.write_bytes(b"x" * 4096)
    decoy = tmp_path / "home/.anneal-memory/memory.db"
    decoy.parent.mkdir(parents=True)
    decoy.write_bytes(b"y" * 999_999)

    data, _ = run(tmp_path, PRONIS_ANNEAL_MCP_COMMAND=f"anneal-memory --db {store} serve --stdio")
    anneal = next(t for t in data["memory"]["tiers"] if t["tier"] == "anneal")
    assert anneal["store"] == str(store), "the declared store was not the one reported"
    assert anneal["count"] == 4, "size on disk in KB, not a row count"
    assert anneal["unit"] == "KB on disk"


def _jsonl(path: Path, records: list[dict], mtime: float, junk: bool = False) -> Path:
    """One agent transcript, dated: `recent` is ordered by mtime, not by name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r) + "\n" for r in records)
    path.write_text(text + ("{ this line was half-written\n" if junk else ""))
    os.utime(path, (mtime, mtime))
    return path


def _fixture_stores(tmp_path: Path) -> None:
    """Two stores, three sessions, in the shapes the two agents actually write."""
    claude = tmp_path / "home/.claude/projects"
    # "-tmp" decodes to /tmp, which exists; the other name does not decode to
    # anything real and must survive as itself.
    _jsonl(
        claude / "-tmp/aaaa-1111.jsonl",
        [{"type": "user", "message": "SECRET-MESSAGE-BODY one"},
         {"type": "ai-title", "aiTitle": "an early guess"},
         {"type": "assistant", "message": "SECRET-MESSAGE-BODY two"},
         {"type": "attachment", "content": "SECRET-MESSAGE-BODY three"},
         {"type": "ai-title", "aiTitle": "Queue processing"}],
        1757000200.0, junk=True,
    )
    _jsonl(
        claude / "-nope-not-a-path/bbbb-2222.jsonl",
        [{"type": "user", "message": "SECRET-MESSAGE-BODY four"},
         {"type": "user", "message": "SECRET-MESSAGE-BODY five"},
         {"type": "assistant", "message": "SECRET-MESSAGE-BODY six"}],
        1757000100.0,
    )
    _jsonl(
        tmp_path / "home/.omp/agent/sessions/-Documents-GitHub/2026-08-17T09-04-33Z_cccc.jsonl",
        [{"type": "title", "title": "an early guess"},
         {"type": "session", "id": "cccc", "cwd": "/home/someone/Documents/GitHub",
          "title": "Activate file-list.ts rendering"},
         {"type": "message", "content": "SECRET-MESSAGE-BODY seven"},
         {"type": "message", "content": "SECRET-MESSAGE-BODY eight"},
         {"type": "message", "content": "SECRET-MESSAGE-BODY nine"},
         {"type": "message", "content": "SECRET-MESSAGE-BODY ten"},
         {"type": "custom", "content": "SECRET-MESSAGE-BODY eleven"}],
        1757000300.0,
    )


def test_recent_sessions_carry_the_agents_own_title_and_nothing_else_it_said(tmp_path):
    """Newest first, the last title each agent wrote, and the turns it took."""
    _fixture_stores(tmp_path)
    data, _ = run(tmp_path)
    recent = data["sessions"]["recent"]
    assert [r["id"] for r in recent] == [
        "2026-08-17T09-04-33Z_cccc", "aaaa-1111", "bbbb-2222"], recent

    omp, newest, older = recent
    # oh-my-pi rewrites the title as it goes; the session record here is the
    # last one, so an early guess must not be what the tile shows.
    assert omp["title"] == "Activate file-list.ts rendering"
    assert omp["project"] == "/home/someone/Documents/GitHub", "the session's cwd names its project"
    assert omp["turns"] == 4, "only `message` records are turns"
    assert omp["agent"] == "oh-my-pi"

    assert newest["title"] == "Queue processing", "the last ai-title is the title"
    assert newest["project"] == "/tmp", "a directory name that decodes to a real path is decoded"
    assert newest["turns"] == 2, "only user and assistant records are turns"
    assert newest["at"].startswith("2025-09-04")

    assert older["title"] is None, "no title record must not fall back to message text"
    assert older["project"] == "-nope-not-a-path", "a name that decodes to nothing stays raw"
    assert older["turns"] == 3
    # The aggregate rows the tile already had are untouched by any of this.
    assert [s["sessions"] for s in data["sessions"]["stores"]] == [2, 1]


def test_a_sessions_own_cwd_names_its_project_when_the_directory_cannot(tmp_path):
    """A subagent's log sits under a name that encodes no path — the turns do."""
    _fixture_stores(tmp_path)
    _jsonl(
        tmp_path / "home/.claude/projects/subagents/dddd-3333.jsonl",
        [{"type": "user", "cwd": "/home/someone/Documents/GitHub/pronis",
          "message": "SECRET-MESSAGE-BODY nine"}],
        1757000300.0,
    )
    recent = run(tmp_path)[0]["sessions"]["recent"]
    subagent = next(r for r in recent if r["id"] == "dddd-3333")
    assert subagent["project"] == "/home/someone/Documents/GitHub/pronis"
    # And the decode still answers for a log that wrote no cwd at all.
    assert next(r for r in recent if r["id"] == "aaaa-1111")["project"] == "/tmp"


def test_a_coding_agent_transcript_never_reaches_the_snapshot(tmp_path):
    """Titles, counts and dates ship. What was typed into the agent does not."""
    _fixture_stores(tmp_path)
    data, out = run(tmp_path)
    assert len(data["sessions"]["recent"]) == 3
    raw = out.read_text()
    assert "SECRET-MESSAGE-BODY" not in raw, "a transcript line reached the snapshot"


def box_file(tmp: Path, host: str, *, day: str, hours: float, top: list[tuple[str, int]],
             tokens: int = 0, cost: float = 0.0, by_host: dict[str, float] | None = None) -> None:
    """One other box's published reading, in the shape `observe.py` publishes.
    `by_host` is set once aw-sync has brought other boxes' windows to it; a box
    published before that carries none."""
    (tmp / "boxes").mkdir(parents=True, exist_ok=True)
    activity = {"window_hours": 24, "tracked_hours": hours,
                "top": [{"app": a, "minutes": m} for a, m in top]}
    if by_host is not None:
        activity["by_host"] = by_host
    (tmp / "boxes" / f"{host}.json").write_text(json.dumps({
        "generated": f"{day}T09:00:00+00:00",
        "host": host,
        "activity": activity,
        "context": {"day": day, "tokens_spent": tokens, "local_calls": 1, "local_tokens": tokens,
                    "cloud_calls": 0, "cloud_tokens": 0, "cloud_cost_usd": cost},
    }))


def test_the_hours_and_the_tokens_are_the_sum_of_every_box(tmp_path):
    """What the owner asked for: not this machine's day, the day. The other
    box's reading is a file it published; this one adds its own and sums."""
    today = __import__("datetime").date.today().isoformat()
    box_file(tmp_path, "new-device", day=today, hours=3.5,
             top=[("konsole", 60), ("firefox", 30)], tokens=1200, cost=0.25)
    data, _ = run(tmp_path)

    both = data["boxes"]
    assert [h["host"] for h in both["hosts"]] == sorted(h["host"] for h in both["hosts"])
    assert "new-device" in [h["host"] for h in both["hosts"]], both["hosts"]
    # This box has no ActivityWatch and no ledger in the harness, so the totals
    # are the peer's numbers — the sum is still what is being asserted.
    assert both["totals"]["tracked_hours"] == 3.5, both["totals"]
    assert both["totals"]["tokens_spent"] == 1200, both["totals"]
    assert both["totals"]["cloud_cost_usd"] == 0.25, both["totals"]
    assert {r["app"]: r["minutes"] for r in both["top"]} == {"konsole": 60, "firefox": 30}


def test_two_boxes_that_both_ran_today_add_up_app_by_app(tmp_path):
    today = __import__("datetime").date.today().isoformat()
    box_file(tmp_path, "one", day=today, hours=2.0, top=[("konsole", 60), ("brave", 10)], tokens=100)
    box_file(tmp_path, "two", day=today, hours=1.5, top=[("konsole", 30)], tokens=50)
    data, _ = run(tmp_path)
    both = data["boxes"]
    assert both["totals"]["tracked_hours"] == 3.5, both["totals"]
    assert both["totals"]["tokens_spent"] == 150, both["totals"]
    assert {r["app"]: r["minutes"] for r in both["top"]}["konsole"] == 90, both["top"]


def test_hours_aw_sync_already_combined_are_counted_once(tmp_path):
    """D.93: with aw-sync each box's activity already holds the other's windows,
    so summing the two readings would count every hour twice. The reading that
    covers the most boxes is taken; one covering only boxes already counted is not
    — which also holds while the other box still publishes only its own."""
    today = __import__("datetime").date.today().isoformat()
    box_file(tmp_path, "one", day=today, hours=3.5, top=[("konsole", 150), ("brave", 60)],
             by_host={"one": 2.0, "two": 1.5})
    box_file(tmp_path, "two", day=today, hours=3.4, top=[("konsole", 145), ("brave", 59)],
             by_host={"one": 1.9, "two": 1.5})
    box_file(tmp_path, "three", day=today, hours=1.5, top=[("konsole", 90)])
    data, _ = run(tmp_path)
    both = data["boxes"]
    # "three" carries no by_host, so it counts as covering itself only.
    assert both["totals"]["tracked_hours"] == 5.0, both["totals"]
    assert {r["app"]: r["minutes"] for r in both["top"]} == {"konsole": 240, "brave": 60}
    # Each box is still named by its own hours, not the combined figure.
    hours = {h["host"]: h["tracked_hours"] for h in both["hosts"]}
    assert (hours["one"], hours["two"], hours["three"]) == (2.0, 1.5, 1.5), hours


def test_activity_reads_every_box_aw_sync_brought_here(tmp_path):
    """The window buckets aw-sync imports carry their own box's hostname; the
    tile is the sum of all of them, split by that field rather than the id."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    buckets = {
        "aw-watcher-window_here": {"type": "currentwindow", "hostname": "here"},
        "aw-watcher-window_there-synced-from-there": {"type": "currentwindow", "hostname": "there"},
        "aw-watcher-afk_here": {"type": "afkstatus", "hostname": "here"},
    }
    events = {
        "aw-watcher-window_here": [{"duration": 3600, "data": {"app": "konsole"}}],
        "aw-watcher-window_there-synced-from-there": [
            {"duration": 1800, "data": {"app": "konsole"}},
            {"duration": 1800, "data": {"app": "brave"}}],
        "aw-watcher-afk_here": [{"duration": 99999, "data": {"status": "not-afk"}}],
    }

    class AW(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            body = buckets if path == "/api/0/buckets/" else events[path.split("/")[4]]
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), AW)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        data, _ = run(tmp_path, PRONIS_AW_BASE=f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
    activity = data["activity"]
    assert activity["tracked_hours"] == 2.0, activity
    assert activity["by_host"] == {"here": 1.0, "there": 1.0}, activity
    assert {r["app"]: r["minutes"] for r in activity["top"]} == {"konsole": 90, "brave": 30}


def test_a_box_that_has_been_off_for_a_week_adds_nothing_to_today(tmp_path):
    """Its `context` block is last Tuesday's. Summing it would report spend
    that did not happen today, so it is listed stale and counted as zero."""
    box_file(tmp_path, "new-device", day="2026-01-01", hours=9.0,
             top=[("konsole", 500)], tokens=99999, cost=12.5)
    data, _ = run(tmp_path)
    both = data["boxes"]
    stale = [h for h in both["hosts"] if h["host"] == "new-device"]
    assert stale and stale[0]["stale"] is True, both["hosts"]
    assert stale[0]["day"] == "2026-01-01", "the stale box must still say when it last reported"
    assert both["totals"]["tokens_spent"] == 0, both["totals"]
    assert both["totals"]["tracked_hours"] == 0, both["totals"]
    assert both["top"] == [], both["top"]


def test_what_a_box_publishes_is_its_own_reading_and_never_a_total(tmp_path):
    """A published total would be totalled again by whoever reads it."""
    data, _ = run(tmp_path)
    published = json.loads((tmp_path / "boxes" / f"{os.uname().nodename}.json").read_text())
    assert "boxes" not in published, "a box published a total of totals"
    assert published["host"] == os.uname().nodename
    assert "boxes" in data, "the local snapshot is the one that carries the sum"


def test_the_memoryfield_count_includes_the_shared_checkout(tmp_path):
    """D.52: learned pages live in the shared git checkout, generated ones under the root."""
    root = tmp_path / "field"
    (root / "pages").mkdir(parents=True)
    (root / "pages" / "generated-00000001.md").write_text("---\n---\n")
    shared = tmp_path / "memoryfield"
    (shared / ".git").mkdir(parents=True)
    (shared / "pages").mkdir()
    (shared / "pages" / "learned-00000002.md").write_text("---\n---\n")
    # Generated pages sit in category folders (skills/, code/...); the index walks them all.
    (root / "pages" / "skills" / "dev").mkdir(parents=True)
    (root / "pages" / "skills" / "dev" / "skill-00000003.md").write_text("---\n---\n")
    (shared / "pages" / "measurements").mkdir()
    (shared / "pages" / "measurements" / "learned-00000004.md").write_text("---\n---\n")

    data, _ = run(tmp_path, PRONIS_MEMORYFIELD_ROOT=str(root), PRONIS_MEMORYFIELD_SHARED_ROOT=str(shared))
    tiers = {t["tier"]: t for t in data["memory"]["tiers"]}
    assert tiers["memoryfield"]["count"] == 4


def test_a_tombstoned_chunk_is_not_counted(tmp_path):
    """`stores.py forget` tombstones rather than deletes; the tiles count what search can still find."""
    db = tmp_path / "home/.openjarvis/knowledge.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("create table knowledge_chunks (id text, doc_id text, source text, title text,"
                " timestamp text, created_at real, deleted_at real)")
    con.executemany("insert into knowledge_chunks values (?, ?, ?, ?, '', 1.0, ?)",
                    [("a", "a", "upload", "kept", None), ("b", "b", "upload", "gone", 9.0)])
    con.commit()
    con.close()

    data, _ = run(tmp_path)
    tiers = {t["tier"]: t for t in data["memory"]["tiers"]}
    assert tiers["knowledge"]["count"] == 1
    assert data["knowledge"]["chunks"] == 1
    assert data["knowledge"]["by_source"] == [{"source": "upload", "chunks": 1}]
    assert [r["title"] for r in data["knowledge"]["recent"]] == ["kept"]


def test_newest_lists_a_chunked_document_once(tmp_path):
    """A long mail is stored as several chunks of one doc_id; Newest shows the document, not each chunk."""
    db = tmp_path / "home/.openjarvis/knowledge.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("create table knowledge_chunks (id text, doc_id text, source text, title text,"
                " timestamp text, created_at real, deleted_at real)")
    con.executemany("insert into knowledge_chunks values (?, ?, 'imap', ?, '', ?, null)",
                    [("m0", "mail", "long", 2.0), ("m1", "mail", "long", 2.1),
                     ("m2", "mail", "long", 2.2), ("s0", "short", "short", 3.0),
                     ("o0", "old", "old", 1.0)])
    con.commit()
    con.close()

    data, _ = run(tmp_path)
    assert data["knowledge"]["chunks"] == 5
    assert [r["title"] for r in data["knowledge"]["recent"]] == ["short", "long", "old"]


def _wired(tmp_path, modules: str) -> bool:
    home = tmp_path / "home/.openjarvis"
    home.mkdir(parents=True)
    (home / "config.toml").write_text(f"[plugins]\nmodules = [{modules}]\n")
    data, _ = run(tmp_path, PRONIS_ANNEAL_DB=str(tmp_path / "anneal.db"))
    return {t["tier"]: t for t in data["memory"]["tiers"]}["anneal"]["wired"]


def test_the_anneal_tier_is_wired_by_the_plain_plugin_name(tmp_path):
    assert _wired(tmp_path, '"context.memory.plugin"') is True


def test_the_anneal_tier_is_not_wired_by_the_old_plugin_name(tmp_path):
    assert _wired(tmp_path, '"hai_context.memory.plugin"') is False


def test_the_default_stores_are_the_ones_surface_and_senses_write():
    # observe.py restates both paths; one that drifts reads a missing file, and the tile is empty with no error.
    text, checked = OBSERVE.read_text(), 0
    for config, needle, observe_call, count in (
            ("surface/src/surface/config.py", '"surface", "sessions.db"', '_under_home("state", "surface", "hai-surface", "sessions.db")', 2),
            ("senses/src/senses/config.py", 'state_path("queue.db")', '_under_home("state", "senses", "hai-senses", "queue.db")', 1)):
        if not (REPO / config).is_file():
            continue  # that sidecar is not on this box
        assert needle in (REPO / config).read_text(), config
        assert text.count(observe_call) == count, observe_call
        checked += 1
    if not checked:
        pytest.skip("neither surface nor senses is beside this checkout")


# Only the sample values and interleaving are controlled. Both processes run
# main(), acquire real kernel locks, and publish via the real atomic writer.
RACE_WRITER = """
import fcntl
import os
import sys
sys.path.insert(0, sys.argv[1])
import observe

real_flock = fcntl.flock
role = sys.argv[2]
if role == 'ordered-first':
    def pause_after_first_lock(fd, operation):
        real_flock(fd, operation)
        fcntl.flock = real_flock
        print('first lock', flush=True)
        assert input() == 'publish'
    fcntl.flock = pause_after_first_lock
elif role == 'second':
    def signal_contention(fd, operation):
        try:
            return real_flock(fd, operation | fcntl.LOCK_NB)
        except BlockingIOError:
            print('blocked', flush=True)
            return real_flock(fd, operation)
    fcntl.flock = signal_contention

def sample():
    if role == 'first':
        print('sampled', flush=True)
        assert input() == 'publish'
    return {'host': os.uname().nodename, 'generated': role}

observe.snapshot = sample
observe.SECTIONS = ()
raise SystemExit(observe.main([]))
"""


@contextmanager
def observer_child(args, env):
    with subprocess.Popen([sys.executable, *args], env=env, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.kill()


def next_line(child):
    assert select.select([child.stdout], [], [], 10)[0], "observer sent no progress event"
    return child.stdout.readline().strip()


def finish(child, input=None):
    stdout, stderr = child.communicate(input, timeout=10)
    assert child.returncode == 0, f"stdout={stdout}\nstderr={stderr}"


@pytest.mark.parametrize("overlap", ["boxes", "snapshot", "swapped", "same-directory"])
def test_observers_serialize_sampling_and_publication_for_either_output(tmp_path, overlap):
    boxes = tmp_path / "boxes"
    boxes.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(boxes, target_is_directory=True)
    local = tmp_path / "local"
    out = local / "snapshot.json"
    first_env = observer_env(tmp_path, PRONIS_BOXES=str(boxes), PRONIS_SNAPSHOT=str(out))
    second_env = observer_env(tmp_path, PRONIS_BOXES=str(alias),
                              PRONIS_SNAPSHOT=str(tmp_path / "other" / "snapshot.json"))
    if overlap == "boxes":
        shared_output = boxes / f"{os.uname().nodename}.json"
    elif overlap == "snapshot":
        second_env.update(PRONIS_BOXES=str(tmp_path / "other-boxes"), PRONIS_SNAPSHOT=str(out))
        shared_output = out
    elif overlap == "swapped":
        local.mkdir()
        # Pause with only one lock held. If reversed roles mean reversed
        # acquisition, the second writer takes the other lock and deadlocks.
        second_env.update(PRONIS_BOXES=str(local), PRONIS_SNAPSHOT=str(alias / "board.out"))
        shared_output = None
    else:
        out = alias / "board.out"
        first_env["PRONIS_SNAPSHOT"] = second_env["PRONIS_SNAPSHOT"] = str(out)
        shared_output = out

    cmd = ["-c", RACE_WRITER, str(OBSERVE.parent)]
    first_role = "ordered-first" if overlap == "swapped" else "first"
    with observer_child([*cmd, first_role], first_env) as first:
        assert next_line(first) == ("first lock" if overlap == "swapped" else "sampled")
        with observer_child([*cmd, "second"], second_env) as second:
            blocked = next_line(second) == "blocked"
            if not blocked:
                # On the broken build, force the newer reading to publish
                # before releasing the already-sampled old reading.
                finish(second)
            finish(first, "publish\n")
            if blocked:
                finish(second)
    if shared_output is not None:
        assert json.loads(shared_output.read_text())["generated"] == "second", "stale overwrite"
    assert blocked, "the second observer did not contend on the shared lock set"


def test_atomic_output_keeps_legacy_umask_and_replaces_final_symlinks(tmp_path):
    target = tmp_path / "untouched"
    target.write_text("never open this through an output symlink")
    out = tmp_path / "snapshot.json"
    out.symlink_to(target)
    old_temp = out.with_suffix(".json.tmp")
    old_temp.symlink_to(target)
    for mask, expected in (("0o022", 0o644), ("0o027", 0o640), ("0o077", 0o600)):
        result = subprocess.run(
            [sys.executable, "-c", "import os, runpy, sys; "
             "os.umask(int(sys.argv.pop(1), 8)); sys.path.insert(0, sys.argv[1]); "
             "runpy.run_path(sys.argv[2], run_name='__main__')", mask, str(OBSERVE.parent), str(OBSERVE)],
            env=observer_env(tmp_path), capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0, result.stderr
        shared = tmp_path / "boxes" / f"{os.uname().nodename}.json"
        assert stat.S_IMODE(out.stat().st_mode) == stat.S_IMODE(shared.stat().st_mode) == expected
        assert not out.is_symlink()
        assert old_temp.is_symlink()
        assert target.read_text() == "never open this through an output symlink"


def test_local_snapshot_cannot_alias_the_shared_output(tmp_path):
    shared = tmp_path / "boxes"
    shared.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(shared, target_is_directory=True)
    name = f"{os.uname().nodename}.json"
    (shared / name).write_text('{"previous": true}\n')
    result = subprocess.run([sys.executable, str(OBSERVE)],
                            env=observer_env(tmp_path, PRONIS_SNAPSHOT=str(alias / name)),
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "must not overwrite this box's shared reading" in result.stderr
    assert (shared / name).read_text() == '{"previous": true}\n'


def test_stdout_ignores_publication_lock_and_does_not_write(tmp_path):
    out = tmp_path / "snapshot.json"
    shared = tmp_path / "boxes"
    out.write_text('{"previous": true}\n')
    held = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        child = subprocess.run([sys.executable, str(OBSERVE), "--stdout"], env=observer_env(tmp_path),
                               capture_output=True, text=True, timeout=10)
    finally:
        os.close(held)
    assert child.returncode == 0, child.stderr
    assert json.loads(child.stdout)["boxes"]
    assert out.read_text() == '{"previous": true}\n'
    assert not shared.exists()


def test_failed_atomic_replace_keeps_the_previous_snapshot_and_cleans_its_temp(tmp_path, monkeypatch):
    sys.path.insert(0, str(OBSERVE.parent))
    import observe

    path = tmp_path / "snapshot.json"
    path.write_text('{"previous": true}\n')
    def fail(*args, **kwargs):
        raise OSError("disk failed")

    monkeypatch.setattr(observe.os, "replace", fail)
    with observe._publication_directories(tmp_path) as (directory,):
        with pytest.raises(OSError, match="disk failed"):
            observe._write(directory, path.name, '{"next": true}\n')
    assert path.read_text() == '{"previous": true}\n'
    assert list(tmp_path.iterdir()) == [path]


def test_runner_run_observe_publishes_both_files(tmp_path):
    out = tmp_path / "snapshot.json"
    out.write_text('{"previous": true}\n')
    manifest = tmp_path / "jobs.toml"
    manifest.write_text(
        "[jobs.observe]\nenabled = true\n"
        f"repo = {str(REPO)!r}\nentrypoint = \"background/observe.py\"\n"
        "trigger = \"idle\"\ngates = []\n"
    )
    result = subprocess.run(
        [sys.executable, str(REPO / "background/runner.py"), "--manifest", str(manifest), "--run", "observe"],
        env=observer_env(tmp_path, PRONIS_JOBS_TOML=str(manifest)), capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    shared = tmp_path / "boxes" / f"{os.uname().nodename}.json"
    assert "boxes" not in json.loads(shared.read_text())
    assert json.loads(out.read_text())["boxes"]["hosts"]
