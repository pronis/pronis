"""The clearance fold: measured coding results per model and kind, and the
`capabilities.json` line suggested from them. Rows are copied in shape from the real
bench results and ledger (content fields left out)."""

from __future__ import annotations

import json

import pytest

import clearance


@pytest.fixture(autouse=True)
def no_owner_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HAI_CAPABILITIES_FILE", str(tmp_path / "none.json"))


def bench(model, resolved, task_type="code"):
    return {"model": model, "resolved": resolved, "task_type": task_type, "grader": "fail-to-pass",
            "variant": model.partition("/")[2].partition("@")[0]}


def ledger(model, ok=True, runner="omp", **extra):
    return {"at": "2026-11-20T10:00:00+00:00", "model": model, "runner": runner, "class": "code",
            "check": "pass" if ok else "fail", "verdict": "keep" if ok else "drop", **extra}


TIERS = {"tiiny": "qwen3.6-35b-a3b", "tiiny-think": "qwen3.6-35b-a3b", "any-local": "any-local"}


def test_the_real_tiers_file_maps_the_aliases_the_published_bench_used():
    tiers = clearance.tier_models()
    assert tiers, "tiers.toml read as empty"
    assert tiers["tiiny"] == tiers["tiiny-think"] == "qwen3.6-35b-a3b"
    rows = clearance.read_rows(clearance.PUBLISHED)
    assert len(rows) > 200, "the published results are missing"
    runs = clearance.bench_runs(rows, tiers)
    assert runs and {r[0] for r in runs} == {"qwen3.6-35b-a3b"}


def test_controls_are_skipped_and_both_task_types_are_code():
    rows = [bench("(golden)", True), bench("(start)", False), bench("agent/coder@tiiny", True),
            bench("agent/coder@tiiny", False, "test")]
    runs = clearance.bench_runs(rows, TIERS)
    assert runs == [("qwen3.6-35b-a3b", "code", True, False), ("qwen3.6-35b-a3b", "code", False, False)]


def test_an_alias_maps_through_the_tier_and_a_suffix_is_dropped():
    rows = [bench("agent/planned-test@tiiny+test-by-openrouter-coder", True),
            bench("agent/coder-think@tiiny-think", True), bench("cli/pi:pi@any-local", True),
            bench("cli/pi:pi@mystery", True)]
    assert [r[0] for r in clearance.bench_runs(rows, TIERS)] == [
        "qwen3.6-35b-a3b", "qwen3.6-35b-a3b", "any-local", "mystery"]


def test_the_ledger_prefers_answered_by_strips_the_provider_and_flags_cloud():
    rows = [ledger("hai/any-local", answered_by="Qwen/Qwen3.8-27B"), ledger("hai/hai-local", ok=False),
            ledger("sonnet", runner="claude")]
    runs = clearance.ledger_runs(rows)
    assert runs == [("qwen3.8-27b", "code", True, False), ("hai-local", "code", False, False),
                    ("sonnet", "code", True, True)]


def test_a_pass_needs_the_check_and_the_judge():
    row = ledger("hai/x")
    row["verdict"] = "drop"
    assert clearance.ledger_runs([row])[0][2] is False


def folded(model, runs, passes, cloud=False):
    return {(model, "code"): {"runs": runs, "passes": passes, "cloud": cloud}}


def test_too_few_runs_gives_no_line():
    message, kinds = clearance.judge("m", "code", folded("m", 19, 19)[("m", "code")], 20, 0.5)
    assert kinds is None and "not enough runs to clear for code" in message


def test_a_low_rate_removes_code_from_the_current_kinds():
    entry = {"runs": 30, "passes": 5, "cloud": False}
    message, kinds = clearance.judge("qwen3.6-35b-a3b", "code", entry, 20, 0.5)
    assert message == "not cleared for code"
    assert kinds == ["research", "reasoning", "human", "memory"]


def test_a_good_rate_adds_code_to_a_small_models_kinds():
    entry = {"runs": 30, "passes": 20, "cloud": False}
    _, kinds = clearance.judge("nemotron-3-nano-4b", "code", entry, 20, 0.5)
    assert kinds == ["code", "human", "memory"]


def test_thresholds_are_flags(tmp_path, capsys):
    results = tmp_path / "r.jsonl"
    results.write_text("\n".join(json.dumps(bench("agent/coder@tiiny", i < 3)) for i in range(5)))
    usage = tmp_path / "usage"
    usage.mkdir()
    assert clearance.main(["--results", str(results), "--usage", str(usage),
                           "--min-runs", "5", "--min-pass", "0.5"]) == 0
    out = capsys.readouterr().out
    assert "qwen3.6-35b-a3b  code: 3/5 (60%)" in out and "cleared for code" in out
    assert "replaces" in out
    clearance.main(["--results", str(results), "--usage", str(usage), "--min-runs", "5", "--min-pass", "0.7"])
    out = capsys.readouterr().out
    assert "not cleared for code" in out


def test_a_cloud_model_is_listed_and_gets_no_line_or_file_entry(tmp_path, capsys):
    usage = tmp_path / "usage"
    usage.mkdir()
    (usage / "a.jsonl").write_text("\n".join(json.dumps(ledger("sonnet", runner="claude")) for _ in range(25)))
    results = tmp_path / "none.jsonl"
    assert clearance.main(["--results", str(results), "--usage", str(usage)]) == 0
    out = capsys.readouterr().out
    assert "sonnet  code: 25/25 (100%)" in out and '"models"' not in out
