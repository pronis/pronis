"""The two actuation tools, against fakes.

Nothing here spawns `notify-send`, opens a socket, or starts an omp process:
`send`, `run_plan` and the lane are all injected. The engine's registry is
touched only by importing the module, which is what the plugin loader does.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background import coder, plugin  # noqa: E402


@pytest.fixture(autouse=True)
def _slot_free():
    """No test may leave the one-run slot held for the next one."""
    yield
    if plugin._running.locked():
        plugin._running.release()


class Recorder:
    def __init__(self, boom: Exception | None = None) -> None:
        self.calls: list[tuple] = []
        self._boom = boom

    def __call__(self, *args) -> None:
        self.calls.append(args)
        if self._boom is not None:
            raise self._boom


# --- notify ---------------------------------------------------------------


def test_a_notification_reaches_the_bus_with_the_app_name_every_surface_filters_on() -> None:
    sent = Recorder()
    result = plugin.NotifyTool(notify=sent).execute(
        title="Approval waiting", body="rm -rf", urgency="critical"
    )
    assert result.success
    assert sent.calls == [("Approval waiting", "rm -rf", "critical")]


def test_an_urgency_notify_send_would_reject_never_reaches_it() -> None:
    sent = Recorder()
    result = plugin.NotifyTool(notify=sent).execute(title="x", body="y", urgency="screaming")
    assert not result.success
    assert sent.calls == []


def test_a_notification_that_did_not_land_is_reported_as_a_failure() -> None:
    # The model has to know the owner was not told; a silent success here is how
    # something urgent goes nowhere.
    sent = Recorder(boom=FileNotFoundError("notify-send"))
    result = plugin.NotifyTool(notify=sent).execute(title="x", body="y")
    assert not result.success
    assert "not delivered" in result.content


def test_a_titleless_notification_is_refused() -> None:
    assert not plugin.NotifyTool(notify=Recorder()).execute(title="  ", body="y").success


# --- code -----------------------------------------------------------------


def test_a_run_starts_with_the_levels_and_the_repo_it_was_given(tmp_path: Path) -> None:
    started = Recorder()
    result = plugin.CodeTool(run=started).execute(levels=["one", "two"], cwd=str(tmp_path))
    assert result.success
    assert started.calls == [(["one", "two"], tmp_path)]


def test_a_second_run_is_refused_while_one_is_going(tmp_path: Path) -> None:
    # The thread this starts never releases the slot, because `run` is a stub
    # that is not `run_plan` — which is the state a live run is in for minutes.
    held = Recorder()
    plugin._running.acquire()
    result = plugin.CodeTool(run=held).execute(levels=["one"], cwd=str(tmp_path))
    assert not result.success
    assert "already going" in result.content
    assert held.calls == []


def test_a_finished_run_gives_the_slot_back(tmp_path: Path) -> None:
    done = Recorder()
    plugin.CodeTool(run=done).execute(levels=["one"], cwd=str(tmp_path))
    for thread in __import__("threading").enumerate():
        if thread.name == "hai-coder":
            thread.join(timeout=5)
    assert not plugin._running.locked()


def test_a_run_in_a_directory_that_is_not_there_never_starts(tmp_path: Path) -> None:
    started = Recorder()
    result = plugin.CodeTool(run=started).execute(levels=["one"], cwd=str(tmp_path / "nope"))
    assert not result.success
    assert started.calls == []
    assert not plugin._running.locked(), "a refused run must not eat the slot"


def test_an_empty_plan_is_refused(tmp_path: Path) -> None:
    assert not plugin.CodeTool(run=Recorder()).execute(levels=[], cwd=str(tmp_path)).success


# --- what the finished run says -------------------------------------------


def test_a_finished_lane_announces_itself(tmp_path: Path) -> None:
    told = Recorder()
    result = coder.LaneResult()
    result.steps.append(
        coder.StepResult(
            instruction="one",
            ok=True,
            session_id="s1",
            session_path=None,
            text="done",
            exit_code=0,
        )
    )
    result.verdicts.append("VERDICT: pass\nWHY: it did the thing.")
    plugin.run_plan(["one"], tmp_path, ask=None, notify=told, lane=lambda *a, **k: result)
    (title, body, _urgency), = told.calls
    assert "1/1" in title
    assert "did the thing" in body


def test_a_lane_that_stopped_says_why_rather_than_reporting_a_finish(tmp_path: Path) -> None:
    told = Recorder()
    result = coder.LaneResult()
    result.reason = "level 2 was judged a failure"
    plugin.run_plan(["one", "two"], tmp_path, ask=None, notify=told, lane=lambda *a, **k: result)
    assert "stopped" in told.calls[0][0]
    assert "judged a failure" in told.calls[0][1]


def test_a_lane_that_could_not_start_is_still_announced(tmp_path: Path) -> None:
    # A run that vanishes without a word is worse than one that failed loudly.
    told = Recorder()

    def boom(*_a, **_k):
        raise coder.CoderError("omp is not installed")

    plugin.run_plan(["one"], tmp_path, ask=None, notify=told, lane=boom)
    assert "failed to start" in told.calls[0][0]
    assert "omp is not installed" in told.calls[0][1]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
