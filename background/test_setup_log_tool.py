"""The `setup_log` tool against a fake `journalctl -o json`, its fields as journald writes them (systemd 259)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background import plugin  # noqa: E402,F401 - the plugin is what registers the tool
from background.setup_log_tool import MAX_LINES, SetupLogTool  # noqa: E402
from machine.install import setup_log  # noqa: E402
from openjarvis.core.registry import ToolRegistry  # noqa: E402

HOME = str(Path.home())


def entry(pid: int, message, t: int = 1_765_095_601_000_000) -> str:
    return json.dumps({"SYSLOG_IDENTIFIER": "hai-install", "_PID": str(pid), "_BOOT_ID": "b1",
                       "__REALTIME_TIMESTAMP": str(t), "MESSAGE": message})


class FakeJournal:
    def __init__(self, lines: list[str], code: int = 0):
        self.out, self.code, self.argv = "\n".join(lines) + "\n", code, None

    def __call__(self, argv, **kwargs):
        self.argv = argv
        return subprocess.CompletedProcess(argv, self.code, self.out, "no journal" if self.code else "")


def test_registered_and_reads_only_setups_identifier():
    assert ToolRegistry.get("setup_log") is SetupLogTool
    fake = FakeJournal([entry(1, "== 1/6  tools")])
    SetupLogTool(run=fake).execute()
    assert fake.argv[:4] == ["journalctl", "--user", "-t", "hai-install"]


def test_the_last_run_by_default_and_more_on_request():
    fake = FakeJournal([entry(1, "first run"), entry(2, "second run, line 1"), entry(2, "second run, line 2"),
                        entry(3, [104, 105])])  # a non-UTF-8 message is a byte list: skipped
    got = SetupLogTool(run=fake).execute().content
    assert "second run, line 2" in got and "first run" not in got
    both = SetupLogTool(run=fake).execute(runs=2).content
    assert both.index("first run") < both.index("second run, line 1")
    assert both.count("== setup run started") == 2


def test_home_and_tokens_never_leave():
    secret = "a" * 40
    fake = FakeJournal([entry(1, f"   + cd {HOME}/x && open http://127.0.0.1:18704/?token=abc123"),
                        entry(1, f"   key {secret} written")])
    got = SetupLogTool(run=fake).execute().content
    assert HOME not in got and "~/x" in got
    assert "abc123" not in got and secret not in got and got.count("[redacted]") == 2


def test_long_runs_keep_their_header_and_their_end():
    fake = FakeJournal([entry(1, f"line {n}") for n in range(MAX_LINES + 50)]
                       + [entry(2, f"other {n}") for n in range(MAX_LINES)])
    one = SetupLogTool(run=fake).execute().content
    assert one.startswith("== setup run started") and f"other {MAX_LINES - 1}" in one and "other 0\n" in one
    two = SetupLogTool(run=fake).execute(runs=2).content.splitlines()
    assert sum(line.startswith("== setup run started") for line in two) == 2
    assert f"line {MAX_LINES + 49}" in two and f"other {MAX_LINES - 1}" in two
    assert "(its first 250 lines left out)" in two and "other 199" not in two


def test_no_run_and_a_failing_journal_say_so():
    assert "No setup run" in SetupLogTool(run=FakeJournal([])).execute().content
    failed = SetupLogTool(run=FakeJournal([], code=1)).execute()
    assert not failed.success and "no journal" in failed.content


def test_runs_is_capped():
    fake = FakeJournal([entry(n, f"run {n}") for n in range(10)])
    assert len(setup_log.runs(99, run=fake)) == setup_log.MAX_RUNS
