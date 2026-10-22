"""notify.py against a fake `send` — this suite must never fire a real
`notify-send`, so every test injects its own and asserts on what it recorded.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import notify


class Recorder:
    """A fake `send`: records calls, never touches the desktop."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def __call__(self, title: str, body: str, urgency: str = "normal") -> None:
        self.calls.append((title, body, urgency))


@pytest.fixture
def state_file(tmp_path: Path) -> Path:
    return tmp_path / "notices.json"


def test_first_sighting_notifies(state_file):
    fake = Recorder()
    fired = notify.notice("k", "title", "body", state_file=state_file, send=fake, now=1000.0)
    assert fired is True
    assert fake.calls == [("title", "body", "normal")]


def test_a_repeat_within_the_window_is_suppressed(state_file):
    fake = Recorder()
    notify.notice("k", "t", "b", state_file=state_file, send=fake, now=1000.0)
    fired = notify.notice("k", "t", "b", state_file=state_file, send=fake, now=1010.0, escalate_s=3600)
    assert fired is False
    assert len(fake.calls) == 1  # only the first sighting actually notified


def test_a_repeat_past_the_escalate_window_notifies_again(state_file):
    """This is the T12 guarantee: a condition that has not resolved must be
    heard from again, not go silent for six days."""
    fake = Recorder()
    notify.notice("k", "t", "b", state_file=state_file, send=fake, now=1000.0, escalate_s=3600)
    fired = notify.notice("k", "t", "b", state_file=state_file, send=fake, now=1000.0 + 3600, escalate_s=3600)
    assert fired is True
    assert len(fake.calls) == 2


def test_a_grace_holds_the_first_notice_until_the_condition_outlasts_it(state_file):
    """A sleeping server or a push racing the other box clears by itself:
    nothing within the grace, one notice once it has lasted that long, and
    the usual escalation after that."""
    fake = Recorder()

    def at(now: float) -> bool:
        return notify.notice("k", "t", "b", state_file=state_file, send=fake,
                             grace_s=3600, escalate_s=7200, now=now)

    assert [at(1000.0), at(2800.0), at(4600.0), at(6400.0), at(11800.0)] == [
        False, False, True, False, True]
    assert len(fake.calls) == 2


def test_distinct_keys_each_notify_once(state_file):
    fake = Recorder()
    notify.notice("a", "t", "b", state_file=state_file, send=fake, now=1000.0)
    notify.notice("b", "t", "b", state_file=state_file, send=fake, now=1000.0)
    assert len(fake.calls) == 2


def test_a_failing_send_does_not_raise_and_reports_not_sent(state_file):
    def boom(*_args, **_kwargs):
        raise subprocess.CalledProcessError(1, ["notify-send"])

    fired = notify.notice("k", "t", "b", state_file=state_file, send=boom, now=1000.0)
    assert fired is False


def test_clear_resolved_drops_a_key_not_reported_this_run(state_file):
    fake = Recorder()
    notify.notice("git_sync:hai-surface:dirty", "t", "b", state_file=state_file, send=fake, now=1000.0)
    notify.clear_resolved(set(), prefix="git_sync:", state_file=state_file)
    # The condition resolved and was pruned, so its next sighting is new again.
    fired = notify.notice(
        "git_sync:hai-surface:dirty", "t", "b", state_file=state_file, send=fake, now=1001.0
    )
    assert fired is True
    assert len(fake.calls) == 2


def test_clear_resolved_never_touches_another_prefix(state_file):
    fake = Recorder()
    notify.notice("other-job:x", "t", "b", state_file=state_file, send=fake, now=1000.0)
    notify.clear_resolved(set(), prefix="git_sync:", state_file=state_file)
    # A key under a different job's prefix survives a git_sync-scoped clear:
    # the same key immediately after must still be suppressed as a repeat.
    fired = notify.notice("other-job:x", "t", "b", state_file=state_file, send=fake, now=1001.0)
    assert fired is False


def test_clear_resolved_keeps_a_key_still_active(state_file):
    fake = Recorder()
    notify.notice("git_sync:hai-surface:dirty", "t", "b", state_file=state_file, send=fake, now=1000.0)
    notify.clear_resolved({"git_sync:hai-surface:dirty"}, prefix="git_sync:", state_file=state_file)
    fired = notify.notice(
        "git_sync:hai-surface:dirty", "t", "b", state_file=state_file, send=fake, now=1001.0
    )
    assert fired is False  # still the same, unresolved condition — still suppressed


def test_a_quiet_notice_is_dropped_when_the_surface_is_down(monkeypatch):
    """Quiet means an Activity row or nothing: never a desktop popup instead."""
    def down(*a, **k):
        raise OSError("no surface")
    popped = []
    monkeypatch.setattr(notify, "to_surface", down)
    monkeypatch.setattr(notify.subprocess, "run", lambda *a, **k: popped.append(a))
    notify.send("job finished", "did a thing", "low", quiet=True)
    assert popped == []
    notify.send("loud", "body")
    assert len(popped) == 1


def test_report_appends_a_line_only_under_the_runner(tmp_path, monkeypatch):
    monkeypatch.delenv("HAI_JOB_REPORT", raising=False)
    notify.report("by hand")  # no runner: nothing written, nothing raised
    line = tmp_path / "r.txt"
    monkeypatch.setenv("HAI_JOB_REPORT", str(line))
    notify.report("one")
    notify.report("two")
    assert line.read_text() == "one\ntwo\n"
