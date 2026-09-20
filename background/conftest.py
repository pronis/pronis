"""Keep the suite out of the box's own state.

`coder.run_tier` records every run it launches to `coder.RUNS`, which the trust
panel reads as real spend. A test that drives it with a fake runner writes a row
there too unless it is pointed somewhere else — 44 of them landed in the owner's
record on 2026-09-18, $5.00 of money nobody spent, and the panel showed it.
This is `HAI_BOXES` in `background/CLAUDE.md` again: a job that publishes has to
be aimed at a temporary path for the whole suite, not per test that remembers.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402


@pytest.fixture(autouse=True)
def runs_elsewhere(tmp_path, monkeypatch):
    monkeypatch.setattr(coder, "RUNS", tmp_path / "runs.jsonl")
