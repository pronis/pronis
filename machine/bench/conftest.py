import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Say how many escape-suite live checks skipped, so the argv half never
    reports green by itself without that being visible in the output."""
    from test_sandbox_escape import LIVE_SKIP_REASON

    skipped = terminalreporter.stats.get("skipped", [])
    live_skips = [r for r in skipped if LIVE_SKIP_REASON in str(getattr(r, "longrepr", ""))]
    terminalreporter.write_line(
        f"sandbox escape suite: {len(live_skips)} live check(s) skipped ({LIVE_SKIP_REASON})"
    )
