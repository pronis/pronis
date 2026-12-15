"""The `setup_log` tool against a fake `journalctl -o json`, its fields as journald writes them (systemd 259)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from background import plugin  # noqa: E402,F401 - the plugin is what registers the tool
from background.setup_log_tool import MAX_LINES, SetupLogTool  # noqa: E402
from machine.install import setup_log  # noqa: E402
from machine.sync import git_sync  # noqa: E402
from openjarvis.core.registry import ToolRegistry  # noqa: E402

HOME = str(Path.home())
SYNC = "pronis-git-sync.service"


def entry(stream: int, message, *, tag: str = "install", unit: str = "tmux-spawn-1.scope") -> dict:
    return {"SYSLOG_IDENTIFIER": tag, "_SYSTEMD_USER_UNIT": unit, "_STREAM_ID": f"s{stream}",
            "__REALTIME_TIMESTAMP": "1765095601000000", "MESSAGE": message}


def sync(stream: int, message: str) -> dict:
    return entry(stream, message, tag="sh", unit=SYNC)


class FakeJournal:
    """Answers the FIELD=value matches it is given, as journalctl does with `+` between them."""

    def __init__(self, entries: list[dict], code: int = 0):
        self.entries, self.code = entries, code

    def __call__(self, argv, **kwargs):
        assert argv[:2] == ["journalctl", "--user"]
        wanted = [tuple(a.split("=", 1)) for a in argv[2:] if re.match(r"_?[A-Z]", a)]
        assert wanted, "a read with no match is the whole journal, chat traffic included"
        kept = [e for e in self.entries if any(e.get(k) == v for k, v in wanted)]
        if "-n" in argv:
            kept = kept[-int(argv[argv.index("-n") + 1]):]
        return subprocess.CompletedProcess(argv, self.code, "".join(json.dumps(e) + "\n" for e in kept),
                                           "no journal" if self.code else "")


def ask(entries: list[dict], **params) -> str:
    return SetupLogTool(run=FakeJournal(entries)).execute(**params).content


def test_the_tag_and_units_are_the_ones_setup_and_the_sync_really_use():
    assert ToolRegistry.get("setup_log") is SetupLogTool
    tag = re.search(r"^journal_tee (\S+)$", (ROOT / "machine/install/install.sh").read_text(), re.M)
    assert f"SYSLOG_IDENTIFIER={tag[1]}" in setup_log.LOGS["setup"]
    assert f"_SYSTEMD_USER_UNIT={git_sync.SETUP_UNIT}.service" in setup_log.LOGS["setup"]
    assert setup_log.LOGS["sync"] == [f"_SYSTEMD_USER_UNIT={SYNC}"]
    assert list(ROOT.glob(f"machine/**/{SYNC}")), "no such unit in this repository"


def test_the_last_run_by_default_and_more_on_request():
    runs = [entry(1, "first run"), entry(2, "second run, line 1"), entry(2, "second run, line 2"),
            entry(3, [104, 105]),  # a non-UTF-8 message is a byte list: skipped
            entry(4, "a chat's name", tag="bridge", unit="pronis-texting.service")]
    got = ask(runs)
    assert "second run, line 2" in got and "first run" not in got and "chat" not in got
    both = ask(runs, runs=5)
    assert both.index("first run") < both.index("second run, line 1")
    assert both.count("== setup run started") == 2 and "chat" not in both


def test_a_run_started_by_an_update_is_read_whole():
    # No terminal, so no tag; and journald loses the unit of a line whose command ended at once.
    unit = f"{git_sync.SETUP_UNIT}.service"
    lost = entry(2, "cargo: command failed", tag="python")
    del lost["_SYSTEMD_USER_UNIT"]
    got = ask([entry(1, "by hand"), entry(2, "== 1/6  tools", tag="python", unit=unit), lost])
    assert "== 1/6  tools" in got and "cargo: command failed" in got and "by hand" not in got


def test_a_sync_is_its_last_pass_that_did_something():
    passes = [sync(1, "context: fast-forwarded 2 commit(s) to 93fdc2f"), sync(1, "voice: level at 3ca4cd2"),
              sync(2, "context: level at 93fdc2f"), sync(2, "prospects: at its addons catalogue pin"),
              entry(3, "a setup run")]
    got = ask(passes, log="sync")
    assert got.splitlines()[1:] == ["context: fast-forwarded 2 commit(s) to 93fdc2f"]
    assert "None of the sync passes" in ask(passes[2:], log="sync")
    assert "a setup run" in ask(passes)


def test_the_routine_lines_are_the_ones_git_sync_writes():
    source = (ROOT / "machine/sync/git_sync.py").read_text()
    assert 'f"{name}: at its addons catalogue pin"' in source and 'f"{name}: level at {local[:7]}"' in source


@pytest.mark.parametrize(("line", "secret"), [
    ("open http://127.0.0.1:18704/?token=abc123&x=1", "abc123"),
    ("git clone https://me:hunter2pw@git.example/x", "hunter2pw"),
    ("postgres://me:hunter2pw@127.0.0.1/db", "hunter2pw"),
    ("password: hunter2pw", "hunter2pw"),
    ("the admin password is set, password = 'two words'", "two words"),
    ("OPENROUTER_API_KEY=abcdef12", "abcdef12"),
    ("api_key: abcdef12", "abcdef12"),
    ('{"access_token": "abcdef12"}', "abcdef12"),
    ("Authorization: Bearer abcdef12", "abcdef12"),
    ("git clone https://me:hunt@er2pw@git.example/x", "er2pw"),
    ("+ login --password hunter2pw --now", "hunter2pw"),
    ("GET https://x.example/f?sig=abcdef12", "abcdef12"),
    ("Authorization: abcdef12", "abcdef12"),
    ("got sk-abcdefghij0123456789", "abcdefghij0123456789"),
    ("key " + "a1" * 20 + " written", "a1" * 20),
])
def test_a_secret_never_leaves(line, secret):
    got = ask([entry(1, f"{HOME}/x: {line}")])
    assert secret not in got and "redacted" in got.lower()
    assert HOME not in got and "~/x" in got


def test_an_ordinary_line_is_left_as_it_is():
    for line in ("== 4/6  local tokens (one per principal)", "WARN  voice model not downloaded: run pronis voice",
                 "http://127.0.0.1:18704/ answers", "install.sh stopped with exit code: 1", "context: fast-forwarded 1 commit(s) to 4d197e1"):
        assert setup_log.redact(line) == line


@pytest.mark.parametrize("unit", ["a", "a-", "token", "a1", "://a", "key=", "--key"])
def test_a_very_long_line_is_cut_and_never_holds_the_chat(unit):
    # journald splits a line only at 48,000 characters; one pattern took minutes on that.
    began = time.monotonic()
    got = setup_log.redact(unit * (48_000 // len(unit)))
    assert time.monotonic() - began < 1
    assert "more characters left out)" in got and len(got) < setup_log.MAX_LINE * 8


def test_long_runs_keep_their_header_and_their_end():
    entries = [entry(1, f"line {n}") for n in range(MAX_LINES + 50)] + [entry(2, f"other {n}") for n in range(MAX_LINES)]
    one = ask(entries)
    assert one.startswith("== setup run started") and f"other {MAX_LINES - 1}" in one and "other 0\n" in one
    two = ask(entries, runs=2).splitlines()
    assert sum(line.startswith("== setup run started") for line in two) == 2
    assert f"line {MAX_LINES + 49}" in two and f"other {MAX_LINES - 1}" in two
    assert "(its first 250 lines left out)" in two and "other 199" not in two


def test_no_run_a_wrong_log_and_a_failing_journal_say_so():
    assert "No setup run" in ask([])
    wrong = SetupLogTool(run=FakeJournal([])).execute(log="mail")
    assert not wrong.success and "setup" in wrong.content
    failed = SetupLogTool(run=FakeJournal([], code=1)).execute()
    assert not failed.success and "no journal" in failed.content


def test_runs_is_capped():
    assert len(setup_log.runs(99, run=FakeJournal([entry(n, f"run {n}") for n in range(10)]))) == setup_log.MAX_RUNS
