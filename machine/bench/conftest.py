import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[2]))
from machine.patch_on_load import patch_on_load  # noqa: E402


@pytest.fixture(autouse=True)
def _no_restart_check(monkeypatch):
    """No test reads this box's real context start time; the cut-cell tests set their own.
    Here rather than in test_plan.py: a module importing its helpers gets no autouse fixture."""
    import plan

    monkeypatch.setattr(plan, "service_starts", lambda: None)


@pytest.fixture(autouse=True)
def _no_memory_call(monkeypatch):
    """No test searches this box's real memory: the search brings the live index level first, which
    from a worktree took minutes of embedding and removed the box's own pages from it."""
    with patch_on_load({"coder": lambda coder: monkeypatch.setattr(coder, "_memory_run", lambda args, timeout: [])}):
        yield


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Say how many escape-suite live checks skipped, so the argv half never
    reports green by itself without that being visible in the output."""
    from test_sandbox_escape import LIVE_SKIP_REASON

    skipped = terminalreporter.stats.get("skipped", [])
    live_skips = [r for r in skipped if LIVE_SKIP_REASON in str(getattr(r, "longrepr", ""))]
    terminalreporter.write_line(
        f"sandbox escape suite: {len(live_skips)} live check(s) skipped ({LIVE_SKIP_REASON})"
    )
