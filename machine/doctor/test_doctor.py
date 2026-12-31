"""doctor against fakes: every status of every probe kind, and the two
things the output must never contain — a summary, or the shared token."""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import subprocess
import time
import urllib.error
from dataclasses import replace
from pathlib import Path

import doctor
import vault_paths

#: The real reader; the autouse fixture stands an empty one in for every other test.
ADDON_PARTS = doctor.addon_parts
import pytest


@pytest.fixture(autouse=True)
def _never_the_real_token_store(tmp_path, monkeypatch):
    """A test must never read the owner's live ~/.config/pronis/tokens. Point the store
    at a directory that does not exist, so every probe falls to the file branch a
    test controls through PRONIS_TOKEN_FILE."""
    monkeypatch.setenv("PRONIS_TOKEN_DIR", str(tmp_path / "no-token-store"))


@pytest.fixture(autouse=True)
def _never_the_real_addons(monkeypatch):
    """`collect()` adds the enabled addons' rows; no test reads this box's own."""
    monkeypatch.setattr(doctor, "addon_parts", lambda root=None: [])


class FakeResponse:
    def __init__(self, status: int, body: bytes = b""):
        self.status = status
        self._body = io.BytesIO(body)

    def read(self, size: int = -1) -> bytes:
        return self._body.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def urlopen_returning(status: int, body: bytes = b"", *, seen: list | None = None):
    def _urlopen(request, timeout=None):
        if seen is not None:
            seen.append(request)
        return FakeResponse(status, body)

    return _urlopen


def urlopen_raising(exc: BaseException):
    def _urlopen(request, timeout=None):
        raise exc

    return _urlopen


def patch_urlopen(monkeypatch, stub):
    """Patch both names doctor.py may call: DEFAULT_URLOPEN is bound at
    import time, so patching only urllib.request.urlopen leaves it live."""
    monkeypatch.setattr(doctor, "DEFAULT_URLOPEN", stub)
    monkeypatch.setattr(doctor.urllib.request, "urlopen", stub)


# --- http probe: up / impaired / absent ------------------------------------


def test_http_up_prints_status_and_body_verbatim():
    result = doctor.probe_http(
        "http://127.0.0.1:18701/healthz", urlopen=urlopen_returning(200, b'{"status":"ok"}')
    )
    assert result.status == doctor.UP
    assert result.output == 'GET http://127.0.0.1:18701/healthz -> 200 {"status":"ok"}'


def test_http_non_2xx_is_impaired_when_strict():
    result = doctor.probe_http(
        "http://127.0.0.1:18703/health",
        urlopen=urlopen_raising(
            urllib.error.HTTPError("http://127.0.0.1:18703/health", 503, "loading model", {}, None)
        ),
    )
    assert result.status == doctor.IMPAIRED
    assert "503" in result.output


def test_http_non_2xx_is_up_when_not_strict():
    """The surface speaks WebSocket only: a 4xx to a plain GET still proves it is alive."""
    result = doctor.probe_http(
        "http://127.0.0.1:18700/",
        strict=False,
        urlopen=urlopen_raising(
            urllib.error.HTTPError("http://127.0.0.1:18700/", 426, "Upgrade Required", {}, None)
        ),
    )
    assert result.status == doctor.UP
    assert "426" in result.output


def test_http_refused_is_absent_with_the_exact_error():
    result = doctor.probe_http(
        "http://127.0.0.1:18702/healthz",
        urlopen=urlopen_raising(urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))),
    )
    assert result.status == doctor.ABSENT
    assert "Connection refused" in result.output


def test_http_body_is_truncated_not_summarised():
    result = doctor.probe_http("http://x/", urlopen=urlopen_returning(200, b"y" * 500))
    assert result.output.endswith("…")
    assert "y" * doctor.BODY_CHARS in result.output


def test_bearer_sent_only_when_the_part_authenticates():
    seen: list = []
    doctor.check(
        doctor.Part("context", "http", "http://127.0.0.1:18701/healthz", auth=True),
        token="s3cret",
        urlopen=urlopen_returning(200, b"ok", seen=seen),
    )
    doctor.check(
        doctor.Part("model", "http", "http://127.0.0.1:18703/health"),
        token="s3cret",
        urlopen=urlopen_returning(200, b"ok", seen=seen),
    )
    assert seen[0].get_header("Authorization") == "Bearer s3cret"
    assert seen[1].get_header("Authorization") is None


# --- token probe -----------------------------------------------------------


def test_token_missing_is_absent(tmp_path, monkeypatch):
    monkeypatch.delenv("PRONIS_TOKEN_FILE", raising=False)
    result = doctor.probe_token(str(tmp_path / "token"))
    assert result.status == doctor.ABSENT


def test_token_empty_is_impaired(tmp_path, monkeypatch):
    monkeypatch.delenv("PRONIS_TOKEN_FILE", raising=False)
    path = tmp_path / "token"
    path.write_text("\n")
    path.chmod(0o600)
    result = doctor.probe_token(str(path))
    assert result.status == doctor.IMPAIRED
    assert "empty" in result.output


def test_token_world_readable_is_impaired(tmp_path, monkeypatch):
    monkeypatch.delenv("PRONIS_TOKEN_FILE", raising=False)
    path = tmp_path / "token"
    path.write_text("deadbeef")
    path.chmod(0o644)
    result = doctor.probe_token(str(path))
    assert result.status == doctor.IMPAIRED
    assert "want 0600" in result.output


def test_token_ok_and_never_printed(tmp_path, monkeypatch):
    path = tmp_path / "token"
    path.write_text("deadbeefdeadbeef")
    path.chmod(0o600)
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(path))
    result = doctor.probe_token("~/.config/pronis/token")
    assert result.status == doctor.UP
    assert "deadbeef" not in result.output
    assert "16 bytes, mode 0600" in result.output


# --- path and command probes ----------------------------------------------


def test_path_missing_is_absent(tmp_path):
    assert doctor.probe_path(str(tmp_path / "nope")).status == doctor.ABSENT


def test_path_unreadable_is_impaired(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads any mode")
    closed = tmp_path / "closed"
    closed.mkdir()
    closed.chmod(0o000)
    try:
        assert doctor.probe_path(str(closed)).status == doctor.IMPAIRED
    finally:
        closed.chmod(0o700)


def test_path_readable_dir_counts_entries_without_reading_them(tmp_path):
    (tmp_path / "a.md").write_text("secret note body")
    result = doctor.probe_path(str(tmp_path))
    assert result.status == doctor.UP
    assert "1 entries" in result.output
    assert "secret note body" not in result.output


def test_path_require_missing_is_impaired(tmp_path):
    """A readable, populated directory is not proof of *this* directory — an
    empty mktemp -d passes the plain readability check too. ``require`` names
    something the real target must structurally contain."""
    (tmp_path / "unrelated.md").write_text("x")
    result = doctor.probe_path(str(tmp_path), require="AGENTS.md")
    assert result.status == doctor.IMPAIRED
    assert "AGENTS.md" in result.output


def test_path_require_present_is_up(tmp_path):
    (tmp_path / "AGENTS.md").write_text("x")
    result = doctor.probe_path(str(tmp_path), require="AGENTS.md")
    assert result.status == doctor.UP


def test_command_missing_is_absent(tmp_path):
    assert doctor.probe_command(str(tmp_path / "nope")).status == doctor.ABSENT


def test_command_not_executable_is_impaired(tmp_path):
    plain = tmp_path / "plain"
    plain.write_text("")
    plain.chmod(0o600)
    assert doctor.probe_command(str(plain)).status == doctor.IMPAIRED


def test_command_nonzero_exit_is_impaired(tmp_path):
    """Present and executable is not proof it answers correctly — invoked and
    read, same as the task requires: a version/help flag, exit status read."""
    broken = tmp_path / "broken"
    broken.write_text("#!/bin/sh\necho boom >&2\nexit 1\n")
    broken.chmod(0o700)
    result = doctor.probe_command(str(broken))
    assert result.status == doctor.IMPAIRED
    assert "boom" in result.output


def test_command_success_reads_the_exit_status_and_output(tmp_path):
    good = tmp_path / "good"
    good.write_text("#!/bin/sh\necho fake-tool 1.0\nexit 0\n")
    good.chmod(0o700)
    result = doctor.probe_command(str(good))
    assert result.status == doctor.UP
    assert "fake-tool 1.0" in result.output


def test_command_expect_warns_when_the_version_is_not_the_pin(tmp_path):
    tool = tmp_path / "tool"
    tool.write_text("#!/bin/sh\necho anneal-memory 1.0.1\n")
    tool.chmod(0o700)
    result = doctor.probe_command(str(tool), expect="4.0.5")
    assert result.status == doctor.IMPAIRED and "not the pinned 4.0.5" in result.output
    assert doctor.probe_command(str(tool), expect="1.0.1").status == doctor.UP


def test_the_anneal_row_expects_the_companion_pin():
    import sys
    sys.path.insert(0, str(doctor.REPO_ROOT / "machine" / "install"))
    import companions
    row = next(r for r in companions.TABLE if r["id"] == "anneal")
    part = next(p for p in doctor.PARTS if p.name == "anneal mcp")
    assert part.expect == row["version"] == row["current"]["has"]


# --- import probe: real code executing, not a directory listing -----------


def test_import_probe_missing_dir_is_absent(tmp_path):
    result = doctor.probe_import(str(tmp_path / "nope"), "greet", lambda mod: "unused")
    assert result.status == doctor.ABSENT


def test_import_probe_broken_module_is_impaired(tmp_path):
    (tmp_path / "greet.py").write_text("def shout(\n")  # syntax error
    result = doctor.probe_import(str(tmp_path), "greet", lambda mod: "unused")
    assert result.status == doctor.IMPAIRED
    assert "greet" in result.output


def test_import_probe_call_failure_is_impaired(tmp_path):
    (tmp_path / "greet.py").write_text("def shout(name):\n    raise ValueError('boom')\n")
    result = doctor.probe_import(str(tmp_path), "greet", lambda mod: mod.shout("world"))
    assert result.status == doctor.IMPAIRED
    assert "boom" in result.output


def test_import_probe_success_runs_the_real_function(tmp_path):
    (tmp_path / "greet.py").write_text("def shout(name):\n    return f'HELLO {name.upper()}!'\n")
    result = doctor.probe_import(str(tmp_path), "greet", lambda mod: mod.shout("world"))
    assert result.status == doctor.UP
    assert result.output == "HELLO WORLD!"


def test_import_probe_drops_a_stale_cached_module(tmp_path):
    """A directory-only check cannot tell a rebuilt sidecar from a stale one;
    neither can an import that trusts ``sys.modules``. Two different ``src``
    roots, same module name — the second call must see the second one's code,
    not a cached copy of the first (this is what makes pointing a Part's path
    at an empty mktemp -d a valid way to break the row in a live process)."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "greet.py").write_text("def shout(name):\n    return 'first'\n")
    (b / "greet.py").write_text("def shout(name):\n    return 'second'\n")
    first = doctor.probe_import(str(a), "greet", lambda mod: mod.shout("x"))
    second = doctor.probe_import(str(b), "greet", lambda mod: mod.shout("x"))
    assert first.output == "first"
    assert second.output == "second"


# --- queue probe: growth without a reader (T12) -----------------------------


def senses_queue(tmp_path, rows, name="queue.db"):
    """A queue db with senses' own schema, from `rows` of (received_at, acked).

    Built with sqlite3 rather than by importing senses: the doctor reads
    this file with no sidecar on sys.path, and the test must too.
    """
    path = tmp_path / name
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,"
        " kind TEXT NOT NULL, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,"
        " urgency REAL NOT NULL, sender TEXT, taint TEXT NOT NULL, received_at REAL NOT NULL,"
        " leased_until REAL NOT NULL DEFAULT 0, acked INTEGER NOT NULL DEFAULT 0,"
        " attempts INTEGER NOT NULL DEFAULT 0)"
    )
    db.executemany(
        "INSERT INTO events (source, kind, payload, payload_hash, urgency, taint,"
        " received_at, acked) VALUES ('aw', 'window', '{}', 'h', 0.1, 'EXTERNAL', ?, ?)",
        [(received_at, acked) for received_at, acked in rows],
    )
    db.commit()
    db.close()
    return path


def test_queue_missing_db_is_absent(tmp_path):
    result = doctor.probe_queue(str(tmp_path / "nope.db"))
    assert result.status == doctor.ABSENT


def test_queue_with_depth_and_no_reader_is_impaired(tmp_path):
    """The T12 condition itself: the queue has real depth and its head has sat
    unread. Both halves, and the numbers, are in the line."""
    now = 10_000_000.0
    path = senses_queue(tmp_path, [(now - 7200, 0)] * doctor.QUEUE_DEPTH_LIMIT)
    result = doctor.probe_queue(str(path), now=now)
    assert result.status == doctor.IMPAIRED
    assert "growing with no reader" in result.output
    assert f"{doctor.QUEUE_DEPTH_LIMIT} unacked" in result.output


def test_queue_a_drained_queue_is_up(tmp_path):
    """The healthy shape, and the one the live box is in: old rows, all acked."""
    now = 10_000_000.0
    path = senses_queue(tmp_path, [(now - 7200, 1)] * doctor.QUEUE_DEPTH_LIMIT)
    result = doctor.probe_queue(str(path), now=now)
    assert result.status == doctor.UP
    assert "0 unacked" in result.output


def test_queue_a_deep_burst_a_reader_is_working_through_is_up(tmp_path):
    """Depth alone is not the fault — a reader draining 32 rows a second is
    allowed a backlog, so long as the head is not sitting there."""
    now = 10_000_000.0
    path = senses_queue(tmp_path, [(now - 5, 0)] * (doctor.QUEUE_DEPTH_LIMIT * 10))
    result = doctor.probe_queue(str(path), now=now)
    assert result.status == doctor.UP


def test_queue_one_old_unacked_row_is_not_the_fault(tmp_path):
    """A stalled head alone is not the fault either — one poison row retrying
    behind a queue that is otherwise draining must not red the box."""
    now = 10_000_000.0
    path = senses_queue(tmp_path, [(now - 7200, 0)])
    result = doctor.probe_queue(str(path), now=now)
    assert result.status == doctor.UP


def test_queue_size_on_disk_counts_the_wal(tmp_path):
    """The incident's 140 MB was mostly WAL; a size that ignored it would have
    read as a 266 KB db while the store was unbounded."""
    path = senses_queue(tmp_path, [(1.0, 1)])
    (tmp_path / "queue.db-wal").write_bytes(b"x" * 4096)
    result = doctor.probe_queue(str(path))
    assert f"{path.stat().st_size + 4096} bytes on disk" in result.output


def test_queue_a_file_that_is_not_a_queue_is_impaired(tmp_path):
    path = tmp_path / "queue.db"
    path.write_text("not a database")
    result = doctor.probe_queue(str(path))
    assert result.status == doctor.IMPAIRED


def test_queue_env_override_redirects_the_path(tmp_path, monkeypatch):
    """senses reads $PRONIS_SENSES_QUEUE (config.py:36); the doctor must ask
    about the queue that sidecar is actually writing, not the default one."""
    now = 10_000_000.0
    path = senses_queue(tmp_path, [(now - 7200, 0)] * doctor.QUEUE_DEPTH_LIMIT)
    monkeypatch.setenv("PRONIS_SENSES_QUEUE", str(path))
    assert doctor.probe_queue("~/nope.db", now=now).status == doctor.IMPAIRED


def test_queue_row_is_wired_and_reds_the_exit_code(tmp_path, monkeypatch):
    """A wired row: a queue nothing reads is a failure doctor exits 1 on,
    which is the whole point of the condition — the day of running that found
    it last time did not have to."""
    now = 10_000_000.0
    path = senses_queue(tmp_path, [(now - 7200, 0)] * doctor.QUEUE_DEPTH_LIMIT)
    monkeypatch.setenv("PRONIS_SENSES_QUEUE", str(path))
    monkeypatch.setattr(doctor.time, "time", lambda: now)
    part = next(p for p in doctor.PARTS if p.name == "senses queue")
    assert part.wired
    rows = doctor.collect([part])
    assert doctor.failures(rows)[0]["name"] == "senses queue"


# --- D4's port table -------------------------------------------------------


def test_port_table_read_from_d4_units():
    table = doctor.load_port_table()
    assert table["pronis-context.service"] == ("http://127.0.0.1:18701/healthz", "strict")
    assert table["pronis-surface.service"] == ("http://127.0.0.1:18700/", "any")


def test_model_rows_probe_the_socket_not_the_backend_that_idles_off():
    """An idle embedder read as `absent` (2026-11-03): its row probed the backend port."""
    sockets = set(re.findall(r"^ListenStream=(\S+)$", "".join(
        p.read_text(encoding="utf-8") for p in doctor.UNITS_DIR.glob("*.socket")), re.MULTILINE))
    assert len(sockets) >= 2
    parts = {part.name: part for part in doctor.resolve()}
    for name in ("model endpoint", "embed endpoint"):
        assert parts[name].target.split("//")[1].split("/")[0] in sockets, parts[name].target


def test_port_table_resolves_environment_substitution(tmp_path):
    unit = tmp_path / "pronis-llama-server.service"
    unit.write_text(
        "[Service]\nEnvironment=LLAMA_PORT=9099\n"
        "ExecStartPost=/bin/sh wait-healthy.sh http://127.0.0.1:${LLAMA_PORT}/health 30 strict\n"
    )
    assert doctor.load_port_table(tmp_path)["pronis-llama-server.service"] == (
        "http://127.0.0.1:9099/health",
        "strict",
    )


def test_port_table_absent_falls_back_to_the_local_table(tmp_path):
    assert doctor.load_port_table(tmp_path / "gone") == {}
    parts = {part.name: part for part in doctor.resolve(table={})}
    assert parts["context :18701"].target == "http://127.0.0.1:18701/healthz"


def test_d4_table_overrides_the_local_one():
    parts = {
        part.name: part
        for part in doctor.resolve(table={"pronis-context.service": ("http://127.0.0.1:1/healthz", "any")})
    }
    assert parts["context :18701"].target == "http://127.0.0.1:1/healthz"
    assert parts["context :18701"].strict is False


# --- table, twin, exit code ------------------------------------------------


def fake_parts() -> list[doctor.Part]:
    return [
        doctor.Part("context :18701", "http", "http://127.0.0.1:18701/healthz", auth=True),
        doctor.Part("voice", "path", "/nonexistent/voice", wired=False, note="no daemon"),
    ]


def test_render_is_one_line_per_part_with_the_probe_output():
    rows = doctor.collect(fake_parts(), urlopen=urlopen_returning(200, b"ok"))
    lines = doctor.render(rows).splitlines()
    assert lines[0] == "doctor  2 parts: 1 up, 1 absent"
    assert lines[2].split() == ["●", "context", ":18701", "up", "GET", "http://127.0.0.1:18701/healthz", "->", "200", "ok"]
    assert lines[3].split()[:3] == ["○", "voice", "absent"]
    assert "\033[" not in doctor.render(rows)


def test_render_wraps_long_output_under_its_column_and_keeps_every_word():
    output = " ".join(f"word{i}" for i in range(60))
    rows = [{"name": "cockpit", "status": doctor.UP, "wired": True, "output": output}]
    lines = doctor.render(rows, width=80).splitlines()[2:]
    assert len(lines) > 1 and all(len(line) <= 80 for line in lines)
    column = lines[0].index("word0")
    assert all(line[:column].strip() == "" and line[column] != " " for line in lines[1:])
    assert " ".join(line[column:] for line in lines).split() == output.split()


def test_render_shows_home_as_tilde_and_paints_only_when_asked(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    rows = [{"name": "vault", "status": doctor.IMPAIRED, "wired": True, "output": f"{tmp_path}/v: no AGENTS.md"},
            {"name": "voice", "status": doctor.ABSENT, "wired": False, "output": "missing"}]
    plain = doctor.render(rows)
    assert "~/v: no AGENTS.md" in plain and str(tmp_path) not in plain
    painted = doctor.render(rows, color=True)
    assert "\033[33m◐\033[0m" in painted  # impaired and wired: yellow
    assert "\033[2m○\033[0m" in painted  # unwired and absent cannot fail the run: dimmed


def test_twin_carries_wired_false_for_parts_with_no_call_site():
    rows = doctor.collect(fake_parts(), urlopen=urlopen_returning(200, b"ok"))
    wired = {row["name"]: row["wired"] for row in rows}
    assert wired == {"context :18701": True, "voice": False}


def test_real_table_marks_every_unwired_part():
    unwired = {part.name for part in doctor.PARTS if not part.wired}
    assert unwired == {"voice", "texting", "research", "hands", "background", "memory", "anneal mcp"}


# --- five rows that used to pass no matter what was wrong -----------------
#
# voice, texting and research were `kind: "path"`, which only proves the
# checkout exists; vault was the same, plus never checked it was *this*
# vault; anneal mcp only proved the binary was executable, "not invoked".
# Each is now checked against its real target on this box (skipping clean if
# that target isn't checked out here), then broken exactly the way the task
# describes — an empty mktemp -d, or a scratch broken binary — to prove the
# row can actually go red.


def _real_part(name: str) -> doctor.Part:
    return next(part for part in doctor.PARTS if part.name == name)


def _skip_unless_present(target: str) -> None:
    if not Path(target).expanduser().exists():
        pytest.skip(f"not checked out on this box: {target}")


def test_voice_row_flips_to_impaired_when_its_src_dir_is_empty(tmp_path):
    part = _real_part("voice")
    _skip_unless_present(part.target)
    assert doctor.check(part)["status"] == doctor.UP
    assert doctor.check(replace(part, target=str(tmp_path)))["status"] == doctor.IMPAIRED


def test_texting_row_flips_to_impaired_when_its_src_dir_is_empty(tmp_path):
    part = _real_part("texting")
    _skip_unless_present(part.target)
    assert doctor.check(part)["status"] == doctor.UP
    assert doctor.check(replace(part, target=str(tmp_path)))["status"] == doctor.IMPAIRED


def test_research_row_flips_to_impaired_when_its_src_dir_is_empty(tmp_path):
    part = _real_part("research")
    _skip_unless_present(part.target)
    assert doctor.check(part)["status"] == doctor.UP
    assert doctor.check(replace(part, target=str(tmp_path)))["status"] == doctor.IMPAIRED


def test_vault_row_flips_to_impaired_when_agents_md_is_missing(tmp_path):
    part = _real_part("vault")
    _skip_unless_present(str(vault_paths.private()))
    assert doctor.check(part)["status"] == doctor.UP
    broken = doctor.check(replace(part, target=str(tmp_path)))
    assert broken["status"] == doctor.IMPAIRED
    assert "AGENTS.md" in broken["output"]


def test_anneal_mcp_row_flips_to_impaired_on_a_broken_binary(tmp_path):
    part = _real_part("anneal mcp")
    _skip_unless_present(part.target)
    # up on the pinned version, impaired on any other: the box's own copy may lag the pin until install.sh runs
    part = replace(part, addon="")  # the box's own switch never decides a test
    assert doctor.check(replace(part, expect=""))["status"] == doctor.UP
    broken = tmp_path / "anneal-memory"
    broken.write_text("#!/bin/sh\necho boom >&2\nexit 1\n")
    broken.chmod(0o700)
    result = doctor.check(replace(part, target=str(broken)))
    assert result["status"] == doctor.IMPAIRED
    assert "boom" in result["output"]


def test_agent_launchers_row_names_the_program_a_tab_cannot_start(tmp_path, monkeypatch):
    """The real row, run by surface's own interpreter against a table of our own."""
    part = _real_part("agent launchers")
    _skip_unless_present(part.target)
    table = tmp_path / "terminals.toml"
    monkeypatch.setenv("PRONIS_SURFACE_TERMINALS", str(table))
    good = tmp_path / "claude"
    good.write_text("#!/bin/sh\necho 'claude 9.9'\n")
    good.chmod(0o700)
    table.write_text(f'[terminals.claude]\ntitle = "c"\nargv = ["{good}"]\ncwd = "/tmp"\n')
    result = doctor.check(part)
    assert result["status"] == doctor.UP, result["output"]
    assert "claude 9.9 (claude)" in result["output"]
    good.write_text("#!/bin/sh\necho 'bun: not found' >&2\nexit 127\n")
    result = doctor.check(part)
    assert result["status"] == doctor.IMPAIRED, result["output"]
    assert "--version exit 127 bun: not found" in result["output"]
    good.unlink()
    result = doctor.check(part)
    # Claude Code and omp are optional companions: never installed is a note, not a red line.
    assert result["status"] == doctor.MISSING, result["output"]
    assert "not installed where the cockpit looks, so the claude tabs cannot open" in result["output"]
    assert doctor.failures([{**result, "wired": True}]) == []


def system_md_components() -> dict[str, str]:
    """The repo/port table SYSTEM.md carries by hand, parsed the same way a
    reader does: name -> port column, `—` for anything with no daemon port."""
    text = (Path(__file__).resolve().parents[2] / "SYSTEM.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `([^`]+)` \| ([^|]+) \|", text, re.MULTILINE)
    return {name: port.strip() for name, port in rows}


def test_parts_cover_every_daemonless_component_in_system_md():
    """SYSTEM.md is the map of what the composition is built from; doctor's
    PARTS is the map of what it asks. Every component with no port there — no
    daemon to probe — must still show up as a wired=False row, the same
    honesty smoke's own skip line gives it. `pronis` itself is the root
    doctor.py lives in, not a part it probes."""
    components = system_md_components()
    # This file parses SYSTEM.md itself rather than importing system_map, so a table
    # this regex stops matching leaves `daemonless` empty and the subset below true
    # of nothing. `rules_ports` sat half-dead for a week that way (83d1b52), so the
    # population is asserted before it is used, not merely relied on.
    assert components, "SYSTEM.md parsed to no rows at all — the row regex no longer matches"
    daemonless = {name for name, port in components.items() if port == "—" and name != "pronis"}
    assert daemonless, "SYSTEM.md lists no component without a port — nothing to check"

    def normalize(name: str) -> str:
        return name.removeprefix("pronis/")

    expected = {normalize(name) for name in daemonless}
    unwired = {part.name for part in doctor.PARTS if not part.wired}
    assert expected <= unwired, f"SYSTEM.md components with no PARTS row: {expected - unwired}"


def test_absent_unwired_part_is_not_a_failure():
    rows = doctor.collect(fake_parts(), urlopen=urlopen_returning(200, b"ok"))
    assert doctor.failures(rows) == []


def test_part_switched_off_on_this_box_is_never_probed_nor_red(tmp_path):
    # The laptop's model, turned off for the Tiiny (docs/models.md): the doctor
    # showed "model endpoint absent" in red, and probing :18703 would start it.
    switch = tmp_path / "off.conf"
    switch.write_text("[Unit]\n", encoding="utf-8")
    part = doctor.Part("model endpoint", "http", "http://127.0.0.1:18703/health",
                       off_switch=str(switch))
    row = doctor.check(part, urlopen=urlopen_raising(AssertionError("probed")))
    assert row["status"] == doctor.ABSENT
    assert row["wired"] is False
    assert row["off"] is True
    assert row["output"] == f"turned off on this box: {switch} exists"
    assert doctor.failures([row]) == []
    switch.unlink()
    row = doctor.check(part, urlopen=urlopen_raising(urllib.error.URLError("refused")))
    assert row["wired"] is True and doctor.failures([row]) == [row]


def test_model_endpoint_reads_the_documented_off_switch():
    part = next(p for p in doctor.PARTS if p.name == "model endpoint")
    assert part.off_switch == "~/.config/systemd/user/pronis-llama-server.service.d/off.conf"


def test_model_endpoint_waits_out_a_cold_load(tmp_path):
    # 2026-11-14: the probe's socket started llama-server, which answered 7 s later;
    # a 2 s probe had already written "absent" and the cockpit read IMPAIRED.
    part = next(p for p in doctor.PARTS if p.name == "model endpoint")
    # The box's own off switch would skip the probe: point it somewhere absent.
    part = replace(part, off_switch=str(tmp_path / "off.conf"))
    waited = []

    def _urlopen(request, timeout=None):
        waited.append(timeout)
        return FakeResponse(200, b"ok")

    doctor.check(part, urlopen=_urlopen)
    assert waited == [60.0]


def test_wired_part_down_is_the_first_red_line():
    rows = doctor.collect(
        fake_parts(), urlopen=urlopen_raising(urllib.error.URLError("refused"))
    )
    red = doctor.failures(rows)
    assert [row["name"] for row in red] == ["context :18701"]


def test_require_judges_exactly_the_named_parts():
    rows = doctor.collect(fake_parts(), urlopen=urlopen_returning(200, b"ok"))
    assert doctor.failures(rows, ["voice"])[0]["name"] == "voice"
    assert doctor.failures(rows, ["context"]) == []


def test_main_writes_the_twin_and_returns_zero(tmp_path, monkeypatch, capsys):
    out = tmp_path / "last.json"
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts())
    patch_urlopen(monkeypatch, urlopen_returning(200, b"ok"))
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(tmp_path / "no-token"))
    assert doctor.main(["--json", str(out)]) == 0
    twin = json.loads(out.read_text())
    assert [part["name"] for part in twin["parts"]] == ["context :18701", "voice"]
    assert twin["generated_at"]
    assert "json twin" in capsys.readouterr().out


def test_env_override_redirects_the_default_json_path(tmp_path, monkeypatch, capsys):
    """No ``--json`` given: ``PRONIS_DOCTOR_JSON`` must win over ``DEFAULT_JSON``, or
    any unattended caller of ``main()`` with no flag (the installer's step 6,
    a test driving it) overwrites the live last.json a real run produced."""
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts())
    patch_urlopen(monkeypatch, urlopen_returning(200, b"ok"))
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(tmp_path / "no-token"))
    out = tmp_path / "doctor-last.json"
    monkeypatch.setenv("PRONIS_DOCTOR_JSON", str(out))
    before = doctor.DEFAULT_JSON.stat().st_mtime_ns if doctor.DEFAULT_JSON.exists() else None

    assert doctor.main([]) == 0

    assert [part["name"] for part in json.loads(out.read_text())["parts"]] == ["context :18701", "voice"]
    after = doctor.DEFAULT_JSON.stat().st_mtime_ns if doctor.DEFAULT_JSON.exists() else None
    assert before == after


def test_cli_flag_still_wins_over_the_env_override(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts())
    patch_urlopen(monkeypatch, urlopen_returning(200, b"ok"))
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(tmp_path / "no-token"))
    monkeypatch.setenv("PRONIS_DOCTOR_JSON", str(tmp_path / "env-path.json"))
    flag_path = tmp_path / "flag-path.json"

    assert doctor.main(["--json", str(flag_path)]) == 0

    assert flag_path.exists()
    assert not (tmp_path / "env-path.json").exists()


def test_main_returns_one_and_names_the_first_red_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts())
    patch_urlopen(monkeypatch, urlopen_raising(urllib.error.URLError("refused")))
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(tmp_path / "no-token"))
    assert doctor.main(["--no-json"]) == 1
    assert "first red line: context :18701" in capsys.readouterr().out


def recheck(tmp_path, monkeypatch, rows, answer):
    """``main --recheck`` over a report holding ``rows``; the rows it leaves, and the parts it asked."""
    out = tmp_path / "last.json"
    out.write_text(json.dumps({"generated_at": "2026-12-11T16:54:59+0100", "parts": rows}))
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts())
    monkeypatch.setattr(doctor, "addon_parts", lambda *a, **k: [])
    asked = []
    real = doctor.check
    monkeypatch.setattr(doctor, "check", lambda part, **k: asked.append(part.name) or real(part, **k))
    patch_urlopen(monkeypatch, answer)
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(tmp_path / "no-token"))
    doctor.main(["--recheck", "--json", str(out)])
    twin = json.loads(out.read_text())
    assert twin["generated_at"] == "2026-12-11T16:54:59+0100"  # the up rows are still that old
    return {row["name"]: row for row in twin["parts"]}, asked


def saved_row(name, status, **extra):
    return {"name": name, "status": status, "wired": True, "off": False, "output": "then", **extra}


def test_recheck_asks_only_the_red_part_and_clears_it(tmp_path, monkeypatch):
    """A cockpit down for one minute during install.sh stayed "absent" on its own page for 85 (2026-12-11)."""
    rows, asked = recheck(tmp_path, monkeypatch, [saved_row("context :18701", "absent"), saved_row("voice", "up")],
                          urlopen_returning(200, b"ok"))
    assert asked == ["context :18701"]
    assert rows["context :18701"]["status"] == "up" and rows["context :18701"]["checked_at"]
    assert rows["voice"] == saved_row("voice", "up")


def test_recheck_of_a_part_still_down_says_when_it_looked(tmp_path, monkeypatch):
    rows, _ = recheck(tmp_path, monkeypatch, [saved_row("context :18701", "absent")],
                      urlopen_raising(urllib.error.URLError("refused")))
    assert rows["context :18701"]["status"] == "absent" and rows["context :18701"]["checked_at"]


def test_recheck_leaves_an_off_part_alone_and_drops_one_that_is_gone(tmp_path, monkeypatch):
    """Asking a part the owner turned off would start it; a disabled addon's red row has nothing to ask."""
    rows, asked = recheck(tmp_path, monkeypatch, [
        saved_row("context :18701", "absent", wired=False, off=True), saved_row("an addon gone", "absent")],
        urlopen_returning(200, b"ok"))
    assert asked == [] and list(rows) == ["context :18701"]


def test_recheck_never_writes_over_a_full_run_that_finished_meanwhile(tmp_path, monkeypatch):
    out = tmp_path / "last.json"
    out.write_text(json.dumps({"generated_at": "before", "parts": [saved_row("context :18701", "absent")]}))
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts())
    newer = json.dumps({"generated_at": "after", "parts": [saved_row("context :18701", "up")]})
    monkeypatch.setattr(doctor, "check", lambda part, **k: out.write_text(newer) and saved_row(part.name, "absent"))
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(tmp_path / "no-token"))
    doctor.main(["--recheck", "--json", str(out)])
    assert out.read_text() == newer


def test_recheck_without_a_report_writes_none(tmp_path, monkeypatch):
    assert doctor.main(["--recheck", "--json", str(tmp_path / "last.json")]) == 0
    assert not (tmp_path / "last.json").exists()


# --- engine rows: `jarvis doctor --json`, shown as ours --------------------

SAMPLE = Path(__file__).with_name("jarvis_doctor_sample.json")  # recorded from a real run, 2026-12-25
SECRET = "t0ken-for-the-engine"


def sample_stdout() -> str:
    text = SAMPLE.read_text(encoding="utf-8")
    assert json.loads(text), "the recorded engine output is empty"
    return text


def engine_part(tmp_path, **kw) -> doctor.Part:
    jarvis = tmp_path / "jarvis"
    jarvis.write_text("#!/bin/sh\n")
    jarvis.chmod(0o700)
    return doctor.Part("engine doctor", "engine", str(jarvis), args=("doctor", "--json"), timeout=15.0, **kw)


def fake_run(monkeypatch, stdout="", stderr="", code=0, raises=None):
    """Stands in for the child process; the calls it saw are returned."""
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        if raises:
            raise raises
        return subprocess.CompletedProcess(cmd, code, stdout, stderr)

    monkeypatch.setattr(doctor.subprocess, "run", run)
    return calls


def shown_sample() -> list[dict]:
    """The recorded run's rows our board shows: all but their notes."""
    return [r for r in json.loads(sample_stdout()) if r["status"] != "info"]


def test_engine_rows_map_the_recorded_run_one_to_one(tmp_path, monkeypatch):
    theirs = json.loads(sample_stdout())
    fake_run(monkeypatch, stdout=sample_stdout())
    rows = doctor.engine_rows(engine_part(tmp_path), token=SECRET)
    assert {r["status"] for r in theirs} >= {"ok", "info", "warn"}, "the sample has every kind to judge"
    shown = [r for r in theirs if r["status"] != "info"]
    # Their notes (an engine not configured, a package not installed) stay in `jarvis doctor`: on our board
    # each would be one more amber chip on every box, for a choice nobody has to make.
    assert len(rows) == len(shown)
    by_name = {row["name"]: row for row in rows}
    assert "engine: llamacpp" in by_name, "their 'Engine: ' prefix is not doubled after ours"
    for row in shown:
        mine = by_name[f"engine: {row['name'].removeprefix('Engine: ')}"]
        # A warning is their advice: our amber note, never red.
        assert mine["status"] == {"ok": doctor.UP, "warn": doctor.MISSING}[row["status"]]
        assert row["message"] in mine["output"]
        assert mine["wired"] is True and mine["off"] is False
    assert doctor.failures(rows) == []


def test_engine_row_statuses_error_and_fail_are_impaired_and_details_are_kept(tmp_path, monkeypatch):
    fake_run(monkeypatch, stdout=json.dumps([
        {"name": "A", "status": "fail", "message": "m", "details": "why"},
        {"name": "B", "status": "error", "message": "m", "details": None},
        {"name": "C", "status": "surprise", "message": "m", "details": None}]))
    rows = doctor.engine_rows(engine_part(tmp_path), token=None)
    assert [r["status"] for r in rows] == [doctor.IMPAIRED] * 3
    assert "why" in rows[0]["output"]
    # Broken, not advice: each fails the exit code.
    assert doctor.failures(rows) == rows


def test_engine_run_carries_the_token_in_the_environment_never_the_command_line(tmp_path, monkeypatch):
    calls = fake_run(monkeypatch, stdout=sample_stdout())
    rows = doctor.engine_rows(engine_part(tmp_path), token=SECRET)
    (cmd, kw), = calls
    assert cmd[1:] == ["doctor", "--json"] and "--deep" not in cmd
    assert SECRET not in " ".join(cmd) and kw["env"]["LLAMACPP_API_KEY"] == SECRET
    assert kw["timeout"] == 15.0
    assert SECRET not in json.dumps(rows)


def test_engine_run_takes_the_gateway_units_environment_then_addons_env(tmp_path, monkeypatch):
    units = tmp_path / "units"
    units.mkdir()
    (units / "pronis-gateway.service").write_text(
        "[Service]\nEnvironment=PYTHONPATH=%h/a:%h/b\nEnvironment=\"QUOTED=%h/x y\"\n"
        "EnvironmentFile=-%h/.config/pronis/addons.env\nExecStart=/bin/true\n")
    addons = tmp_path / "addons.env"
    addons.write_text("# comment\nPYTHONPATH=/addon:/core\nOTHER='q'\n")
    env = doctor.gateway_env(units, addons)
    home = str(Path.home())
    assert env["PYTHONPATH"] == "/addon:/core"
    assert env["QUOTED"] == f"{home}/x y" and env["OTHER"] == "q"
    (units / "pronis-gateway.service").write_text("[Service]\nEnvironment=PYTHONPATH=%h/a:%h/b\n")
    assert doctor.gateway_env(units, tmp_path / "none.env")["PYTHONPATH"] == f"{home}/a:{home}/b"
    assert doctor.gateway_env(tmp_path / "no-units", addons) == {"PYTHONPATH": "/addon:/core", "OTHER": "q"}


def test_engine_rows_name_the_program_that_was_asked(tmp_path, monkeypatch):
    part = engine_part(tmp_path)
    asked = tmp_path / "another"
    monkeypatch.setenv("PRONIS_DOCTOR_ENGINE", str(asked))
    (row,) = doctor.engine_rows(part, token=None)
    assert row["status"] == doctor.ABSENT and row["probe"] == str(asked)
    asked.write_text("#!/bin/sh\n")
    calls = fake_run(monkeypatch, stdout=sample_stdout())
    rows = doctor.engine_rows(part, token=None)
    assert calls[0][0][0] == str(asked) and rows and {r["probe"] for r in rows} == {str(asked)}


def test_engine_binary_missing_is_absent(tmp_path):
    part = doctor.Part("engine doctor", "engine", str(tmp_path / "nope"), args=("doctor", "--json"))
    (row,) = doctor.engine_rows(part, token=None)
    assert row["name"] == "engine doctor" and row["status"] == doctor.ABSENT and row["wired"] is True


def test_engine_timeout_is_one_impaired_row_with_the_error(tmp_path, monkeypatch):
    fake_run(monkeypatch, raises=subprocess.TimeoutExpired("jarvis", 15.0))
    (row,) = doctor.engine_rows(engine_part(tmp_path), token=None)
    assert row["name"] == "engine doctor" and row["status"] == doctor.IMPAIRED
    assert "TimeoutExpired" in row["output"] and "15" in row["output"]


def test_engine_bad_json_and_a_crash_are_one_impaired_row_saying_what_it_printed(tmp_path, monkeypatch):
    fake_run(monkeypatch, stdout="not json at all")
    (row,) = doctor.engine_rows(engine_part(tmp_path), token=None)
    assert row["status"] == doctor.IMPAIRED and "not json at all" in row["output"]
    fake_run(monkeypatch, stderr="Traceback: boom", code=2)
    (row,) = doctor.engine_rows(engine_part(tmp_path), token=None)
    assert row["status"] == doctor.IMPAIRED and "exit 2" in row["output"] and "boom" in row["output"]
    fake_run(monkeypatch, stdout="[]")
    (row,) = doctor.engine_rows(engine_part(tmp_path), token=None)
    assert row["status"] == doctor.IMPAIRED


def test_engine_rows_still_count_when_the_engine_exits_nonzero_after_printing_rows(tmp_path, monkeypatch):
    fake_run(monkeypatch, stdout=sample_stdout(), code=1)
    assert len(doctor.engine_rows(engine_part(tmp_path), token=None)) == len(shown_sample())


def test_collect_expands_the_engine_part_into_its_rows(tmp_path, monkeypatch):
    fake_run(monkeypatch, stdout=sample_stdout())
    rows = doctor.collect([engine_part(tmp_path)], token=SECRET)
    assert len(rows) == len(shown_sample()) and rows[0]["name"].startswith("engine: ")


def test_the_real_table_has_the_engine_part_on_the_engine_venv():
    part = _real_part("engine doctor")
    assert part.kind == "engine" and part.args == ("doctor", "--json") and part.target.endswith("engine/.venv/bin/jarvis")


def test_recheck_reruns_the_engine_doctor_once_when_an_engine_row_was_red(tmp_path, monkeypatch):
    out = tmp_path / "last.json"
    old = [saved_row("engine: Config file", "up"), saved_row("engine: Engine: ollama", "impaired"),
           saved_row("engine: Engine: lmstudio", "impaired"), saved_row("voice", "up")]
    out.write_text(json.dumps({"generated_at": "then", "parts": old}))
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: [engine_part(tmp_path)])
    calls = fake_run(monkeypatch, stdout=sample_stdout())
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(tmp_path / "no-token"))
    doctor.main(["--recheck", "--json", str(out)])
    assert len(calls) == 1
    names = [r["name"] for r in json.loads(out.read_text())["parts"]]
    assert len(names) == len(shown_sample()) + 1 and names[-1] == "voice"


def test_recheck_leaves_the_engine_rows_alone_when_only_notes_and_ups(tmp_path, monkeypatch):
    out = tmp_path / "last.json"
    out.write_text(json.dumps({"generated_at": "then", "parts": [
        saved_row("engine: Config file", "up"), saved_row("engine: Optional: X", "missing")]}))
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: [engine_part(tmp_path)])
    calls = fake_run(monkeypatch, stdout=sample_stdout())
    doctor.main(["--recheck", "--json", str(out)])
    assert calls == []


def test_main_never_prints_the_token(tmp_path, monkeypatch, capsys):
    token = tmp_path / "token"
    token.write_text("t0kenvalue")
    token.chmod(0o600)
    monkeypatch.setenv("PRONIS_TOKEN_FILE", str(token))
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts() + [
        doctor.Part("shared local token", "token", str(token))
    ])
    patch_urlopen(monkeypatch, urlopen_returning(200, b"ok"))
    out = tmp_path / "last.json"
    doctor.main(["--json", str(out)])
    assert "t0kenvalue" not in capsys.readouterr().out
    assert "t0kenvalue" not in out.read_text()


def test_entrypoint_is_executable():
    assert os.access(Path(__file__).with_name("doctor"), os.X_OK)
    assert os.access(Path(__file__).with_name("smoke"), os.X_OK)


# --- reap.sh: TERM, wait, escalate to KILL ---------------------------------


def test_reap_kills_a_process_that_ignores_term():
    """The leak this guards: smoke's old cleanup() sent one TERM, never
    waited, and rm -rf'd the work dir underneath whatever hadn't exited —
    measured live against `jarvis serve`, still alive 202s after the trap."""
    reap_sh = Path(__file__).with_name("reap.sh")
    proc = subprocess.Popen(
        ["sh", "-c", 'trap "" TERM; sleep 60'], start_new_session=True
    )
    try:
        subprocess.run(
            ["sh", "-c", f". '{reap_sh}' && reap '{proc.pid}' 1"],
            check=True,
            timeout=10,
        )
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and proc.poll() is None:
            time.sleep(0.1)
        assert proc.poll() is not None, "process ignoring TERM was not reaped"
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, 9)
        else:
            try:
                os.killpg(proc.pid, 9)
            except ProcessLookupError:
                pass
        proc.wait()


# --- the token store: one file per principal -------------------------------


def store(tmp_path, **principals):
    token_dir = tmp_path / "tokens"
    token_dir.mkdir()
    for name, secret in principals.items():
        path = token_dir / name
        path.write_text(secret, encoding="utf-8")
        path.chmod(0o600)
    return token_dir


def test_one_file_per_principal_becomes_one_entry_per_principal(tmp_path):
    token_dir = store(tmp_path, gateway="g\n", doctor="d", evals="e")

    assert doctor.read_tokens(token_dir, tmp_path / "absent") == {
        "gateway": "g", "doctor": "d", "evals": "e"
    }


def test_an_already_installed_box_keeps_working_off_the_shared_file(tmp_path):
    """No tokens/ directory yet: the one pre-migration secret is the gateway's, which
    is the authority every holder of that file already has. Nothing loses access."""
    legacy = tmp_path / "token"
    legacy.write_text("shared\n", encoding="utf-8")
    legacy.chmod(0o600)

    tokens = doctor.read_tokens(tmp_path / "tokens", legacy)

    assert tokens == {doctor.GATEWAY: "shared"}
    assert doctor.token_for(tokens, doctor.DOCTOR) == "shared"
    assert doctor.token_for(tokens, "scheduler") == "shared"


def test_after_migration_an_unminted_principal_gets_no_token_at_all(tmp_path):
    tokens = doctor.read_tokens(store(tmp_path, gateway="g", doctor="d"), tmp_path / "absent")

    assert doctor.token_for(tokens, doctor.DOCTOR) == "d"
    # Never the gateway's: that one may drive context's cloud escalation lane.
    assert doctor.token_for(tokens, "scheduler") is None


def test_no_store_at_all_is_empty_not_an_error(tmp_path):
    assert doctor.read_tokens(tmp_path / "tokens", tmp_path / "token") == {}
    assert doctor.token_for({}, doctor.DOCTOR) is None


def test_the_probe_reports_the_principals_by_name_and_never_a_secret(tmp_path, monkeypatch):
    token_dir = store(tmp_path, gateway="g0ldenticket", doctor="d0ctorsecret")
    monkeypatch.setenv("PRONIS_TOKEN_DIR", str(token_dir))

    result = doctor.probe_token("~/.config/pronis/token")

    assert result.status == doctor.UP
    assert "2 principals (doctor, gateway)" in result.output
    assert "g0ldenticket" not in result.output and "d0ctorsecret" not in result.output


def test_a_world_readable_principal_token_impairs_the_probe(tmp_path, monkeypatch):
    token_dir = store(tmp_path, gateway="g", doctor="d")
    (token_dir / "doctor").chmod(0o644)
    monkeypatch.setenv("PRONIS_TOKEN_DIR", str(token_dir))

    result = doctor.probe_token("~/.config/pronis/token")

    assert result.status == doctor.IMPAIRED
    assert "readable by other users: doctor" in result.output


def test_main_sends_the_doctors_own_token_not_the_gateways(tmp_path, monkeypatch):
    token_dir = store(tmp_path, gateway="gateway-secret", doctor="doctor-secret")
    monkeypatch.setenv("PRONIS_TOKEN_DIR", str(token_dir))
    monkeypatch.setattr(doctor, "resolve", lambda *a, **k: fake_parts())
    seen: list = []
    patch_urlopen(monkeypatch, urlopen_returning(200, b"ok", seen=seen))

    doctor.main(["--no-json"])

    bearers = {r.get_header("Authorization") for r in seen}
    assert bearers == {"Bearer doctor-secret"}


# --- addon rows: [[doctor]] in addon.toml, expected only while the owner's choice says so ----------


@pytest.fixture
def addon_box(tmp_path, monkeypatch):
    """A catalogue with one enabled addon whose manifest carries two doctor rows, in a fake HOME."""
    home = tmp_path / "home"
    (home / ".config/pronis").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    repos = tmp_path / "repos"
    (repos / "stand-in").mkdir(parents=True)
    (repos / "stand-in/addon.toml").write_text(
        'core_api = 1\nid = "stand-in"\nname = "Stand-in"\ndescription = "Test addon."\n'
        'slots = ["connectors"]\ntier = "supported"\n'
        '[[doctor]]\nname = "chosen :1"\nurl = "http://127.0.0.1:1/v"\nnote = "only when chosen"\n'
        'when_file = "stand-in-choice"\nwhen_words = ["own"]\n'
        '[[doctor]]\nname = "always :2"\nurl = "http://127.0.0.1:2/v"\n')
    catalogue = tmp_path / "catalogue.toml"
    catalogue.write_text('[addons.stand-in]\nrepo = "x"\ncommit = "0" \ndir = "stand-in"\ndefault = true\n')
    monkeypatch.setenv("PRONIS_ADDONS_CATALOGUE", str(catalogue))
    monkeypatch.setenv("PRONIS_REPOS", str(repos))
    monkeypatch.setattr(doctor, "addon_parts", ADDON_PARTS)
    return home / ".config/pronis"


def test_an_addon_row_with_a_condition_appears_only_while_the_choice_says_so(addon_box):
    assert [p.name for p in doctor.addon_parts()] == ["always :2"]
    (addon_box / "stand-in-choice").write_text("off\n")
    assert [p.name for p in doctor.addon_parts()] == ["always :2"]
    (addon_box / "stand-in-choice").write_text("own\n")
    parts = doctor.addon_parts()
    assert [(p.name, p.kind, p.target, p.note) for p in parts] == [
        ("chosen :1", "http", "http://127.0.0.1:1/v", "only when chosen"),
        ("always :2", "http", "http://127.0.0.1:2/v", ""),
    ]


def test_a_box_with_no_addon_rows_has_none_and_core_lists_no_messages_row():
    assert not [p for p in doctor.PARTS if "messages" in p.name or p.kind == "messages"]


def test_addon_rows_find_the_checkout_by_its_plain_name(tmp_path, monkeypatch):
    # A fresh VM (2026-12-08) clones the addons as research/ and hands/; the rows looked only elsewhere and reported them absent.
    monkeypatch.setenv("PRONIS_REPOS", str(tmp_path))
    hands = _real_part("hands")
    assert doctor.check(hands)["status"] == doctor.ABSENT
    (tmp_path / "hands/src").mkdir(parents=True)
    assert doctor.check(hands)["status"] == doctor.UP
    assert {_real_part(name).target for name in ("texting", "research")} == {"@addon:texting/src", "@addon:research/src"}


def test_vault_row_probes_the_vault_the_box_configures(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("x")
    monkeypatch.setenv("PRONIS_VAULT", str(tmp_path))
    assert doctor.check(_real_part("vault"))["status"] == doctor.UP
    monkeypatch.setenv("PRONIS_VAULT", str(tmp_path / "moved"))
    assert doctor.check(_real_part("vault"))["status"] == doctor.ABSENT


def test_the_avatar_window_row_reads_its_unit_and_a_mask_as_off(tmp_path):
    """The window has no port, so it crash-looped while every row read up (2026-12-08); install.sh masks it on a
    box with no desktop session, which is off, not broken."""
    fake = tmp_path / "systemctl"

    def state(active: str, sub: str, file: str) -> str:
        fake.write_text(f"#!/bin/sh\nprintf 'ActiveState={active}\\nSubState={sub}\\nUnitFileState={file}\\n'\n")
        fake.chmod(0o755)
        return doctor.probe_unit("pronis-window.service", systemctl=str(fake)).status

    assert state("active", "running", "enabled") == doctor.UP
    assert state("activating", "auto-restart", "enabled") == doctor.IMPAIRED
    assert state("failed", "failed", "enabled") == doctor.IMPAIRED
    assert state("inactive", "dead", "masked") == doctor.ABSENT
    assert state("inactive", "dead", "") == doctor.ABSENT
    assert [p.target for p in doctor.PARTS if p.kind == "unit"] == ["pronis-window.service"]


def test_a_unit_masked_on_this_box_is_off_and_never_the_first_red_line(tmp_path, monkeypatch):
    """A guest with no desktop masks the window; the doctor still exited 1 on it, "first red line: avatar
    window absent" (VM run, 2026-12-08). A unit that stops without the mask stays red."""
    fake = tmp_path / "systemctl"
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    window = next(p for p in doctor.PARTS if p.kind == "unit")

    fake.write_text("#!/bin/sh\nprintf 'ActiveState=inactive\\nSubState=dead\\nUnitFileState=masked\\n'\n")
    fake.chmod(0o755)
    row = doctor.check(window)
    assert (row["status"], row["off"], row["wired"]) == (doctor.ABSENT, True, False)
    assert doctor.failures([row]) == []

    fake.write_text("#!/bin/sh\nprintf 'ActiveState=failed\\nSubState=failed\\nUnitFileState=enabled\\n'\n")
    row = doctor.check(window)
    assert doctor.failures([row]) == [row]


def test_engine_run_never_hands_the_child_the_anneal_store(tmp_path, monkeypatch):
    """The gateway's anneal command in the child lets any plugin import start a
    second server on the live store, which two servers must never share."""
    monkeypatch.setattr(doctor, "gateway_env", lambda: {
        "PYTHONPATH": "/x", "PRONIS_ANNEAL_MCP_COMMAND": "anneal-memory --db live.db serve"})
    calls = fake_run(monkeypatch, stdout=sample_stdout())
    doctor.engine_rows(engine_part(tmp_path), token=SECRET)
    (_, kw), = calls
    assert kw["env"]["PYTHONPATH"] == "/x" and "PRONIS_ANNEAL_MCP_COMMAND" not in kw["env"]


def test_engine_run_without_a_token_drops_an_inherited_key(tmp_path, monkeypatch):
    monkeypatch.setenv("LLAMACPP_API_KEY", "someone-elses")
    calls = fake_run(monkeypatch, stdout=sample_stdout())
    doctor.engine_rows(engine_part(tmp_path), token=None)
    (_, kw), = calls
    assert "LLAMACPP_API_KEY" not in kw["env"]


def test_an_engine_row_with_a_status_of_the_wrong_type_is_impaired_not_a_crash(tmp_path, monkeypatch):
    fake_run(monkeypatch, stdout=json.dumps([{"name": "x", "status": ["ok"], "message": "m"}]))
    rows = doctor.engine_rows(engine_part(tmp_path), token=None)
    assert [r["status"] for r in rows] == [doctor.IMPAIRED]


def test_an_engine_run_of_only_notes_is_one_up_row(tmp_path, monkeypatch):
    fake_run(monkeypatch, stdout=json.dumps([{"name": "Engine: mlx", "status": "info", "message": "Not configured"}]))
    rows = doctor.engine_rows(engine_part(tmp_path), token=None)
    assert [(r["name"], r["status"]) for r in rows] == [("engine doctor", doctor.UP)]


def test_an_engine_older_than_this_doctor_is_not_run(tmp_path, monkeypatch):
    """An engine from before its quick doctor imports every plugin on each run,
    which starts the memory store's server."""
    part = engine_part(tmp_path)
    source = tmp_path / "src/openjarvis/cli/doctor_cmd.py"
    source.parent.mkdir(parents=True)
    monkeypatch.setattr(doctor, "engine_doctor_source", lambda binary: source)
    calls = fake_run(monkeypatch, stdout=sample_stdout())
    source.write_text("def doctor(): load_plugins(modules)\n")
    rows = doctor.engine_rows(part, token=None)
    assert calls == []
    assert [(r["name"], r["status"]) for r in rows] == [("engine doctor", doctor.MISSING)]
    # The cockpit's chip shows the start of this text: the advice leads, never a path.
    assert rows[0]["output"].startswith("the engine is older than this doctor")
    source.write_text('message = f"{n}/{m} found (--deep imports them)"\n')
    assert len(doctor.engine_rows(part, token=None)) == len(shown_sample()) and len(calls) == 1


def test_the_engine_doctor_source_sits_in_the_engine_checkout_beside_its_venv():
    binary = Path("/root-of-it/engine/.venv/bin/jarvis")
    assert doctor.engine_doctor_source(binary) == Path("/root-of-it/engine/src/openjarvis/cli/doctor_cmd.py")


def test_a_jarvis_with_no_checkout_above_it_has_no_doctor_source():
    assert doctor.engine_doctor_source(Path("/jarvis")) is None


def test_the_anneal_row_reads_as_off_unless_dreaming_is_on(monkeypatch):
    part = _real_part("anneal mcp")
    assert part.addon == "dreaming"
    monkeypatch.setattr(doctor, "switched_on", lambda aid: aid != "dreaming")
    row = doctor.check(replace(part, target="/nowhere/anneal-memory"))
    assert (row["status"], row["off"]) == (doctor.ABSENT, True)
    assert "off in the Marketplace" in row["output"]
