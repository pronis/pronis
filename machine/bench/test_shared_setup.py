"""The bench suite's own guard (`conftest.py`)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_the_lane_loaded_during_a_test_searches_no_memory(monkeypatch):
    import candidate

    monkeypatch.delitem(sys.modules, "coder", raising=False)
    assert candidate._coder()._memory_run(["search"], 1) == []


def test_the_shared_setup_does_not_load_the_lane():
    code = "import sys, pytest; assert pytest.main(['-q', '-p', 'no:cacheprovider', 'test_frontier.py']) == 0; print('coder' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent, capture_output=True, text=True, check=True)
    assert done.stdout.splitlines()[-1] == "False"
