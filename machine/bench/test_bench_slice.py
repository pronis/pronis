"""The idle-lane entrypoint: one cell per call, nothing spent when there's
nothing to do. `run_plan`'s own matrix/resume behaviour is covered by
test_plan.py; this only checks the slice wrapper around it.
"""

from __future__ import annotations

from pathlib import Path

from bench_slice import run_one_slice
from test_plan import TWO_VARIANTS, WriteStub, _factory, _fast_grade, _plan, bench_fixture  # noqa: F401


def test_no_plan_file_is_a_clean_no_op(tmp_path):
    summary = run_one_slice(tmp_path / "nowhere.toml")
    assert "no plan at" in summary
    assert "nothing to run" in summary


def test_one_slice_runs_exactly_one_cell(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=2, self_comparison=False)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    factory = _factory(stubs)

    summary = run_one_slice(plan.results.parent / "plan.toml", candidate_factory=factory)

    assert "ran 1 cell" in summary
    assert len(stubs["alpha"].calls) + len(stubs["beta"].calls) == 1
    assert plan.report.is_file()


def test_a_finished_plan_spends_nothing_on_the_next_slice(bench_fixture):
    plan = _plan(bench_fixture, variants=TWO_VARIANTS, repeats=1, self_comparison=False)
    stubs = {"alpha": WriteStub("alpha"), "beta": WriteStub("beta")}
    factory = _factory(stubs)
    plan_path = plan.results.parent / "plan.toml"

    # Drain the whole (small) matrix first, one slice at a time.
    while "no unfinished cell left" not in run_one_slice(plan_path, candidate_factory=factory):
        pass
    calls_after_drain = len(stubs["alpha"].calls) + len(stubs["beta"].calls)
    assert calls_after_drain == 4, "2 turns x 2 variants x 1 repeat"

    summary = run_one_slice(plan_path, candidate_factory=factory)

    assert "no unfinished cell left, nothing spent" in summary
    assert len(stubs["alpha"].calls) + len(stubs["beta"].calls) == calls_after_drain, (
        "no candidate ran again once the plan was complete"
    )
