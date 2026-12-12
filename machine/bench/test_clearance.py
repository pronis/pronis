"""The clearance fold: measured coding results per model and kind, and the
`capabilities.json` line suggested from them. Rows are copied in shape from the real
bench results and ledger (content fields left out)."""

from __future__ import annotations

import json

import pytest

import clearance


@pytest.fixture(autouse=True)
def no_owner_file(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_CAPABILITIES_FILE", str(tmp_path / "none.json"))


def bench(model, resolved, task_type="code"):
    return {"model": model, "resolved": resolved, "task_type": task_type, "grader": "fail-to-pass",
            "variant": model.partition("/")[2].partition("@")[0]}


def ledger(model, ok=True, runner="omp", **extra):
    return {"at": "2026-11-20T10:00:00+00:00", "model": model, "runner": runner, "class": "code",
            "check": "pass" if ok else "fail", "verdict": "keep" if ok else "drop", **extra}


TIERS = {"tiiny": "qwen3.6-35b-a3b", "tiiny-think": "qwen3.6-35b-a3b", "any-local": "any-local"}


def test_an_alias_names_the_model_it_named_when_the_row_was_measured():
    rows = [{"model": "agent/coder@tiiny", "task_type": "code", "resolved": True, "ts": ts}
            for ts in ("2026-11-20T10:00:00+00:00", "2026-12-12T16:00:00+00:00")]
    tiers = {"tiiny": "qwen4-35b-a3b-uncensored"}
    assert [r[0] for r in clearance.bench_runs(rows, tiers)] == ["qwen3.6-35b-a3b", "qwen4-35b-a3b-uncensored"]


def test_the_real_tiers_file_maps_the_aliases_the_published_bench_used():
    tiers = clearance.tier_models()
    assert tiers, "tiers.toml read as empty"
    # The tiers moved to Qwen4 on 2026-12-12; the published rows, which name only the alias, stay Qwen3.6's.
    assert tiers["tiiny"] == tiers["tiiny-think"] == "qwen4-35b-a3b-uncensored"
    rows = clearance.read_rows(clearance.PUBLISHED)
    assert len(rows) > 200, "the published results are missing"
    runs = clearance.bench_runs(rows, tiers)
    assert runs and {r[0] for r in runs} == {"qwen3.6-35b-a3b"}
    assert clearance.JUDGED_SETUP in {r[1] for r in runs}, "the judged setup has no published rows"


def test_controls_are_skipped_and_both_task_types_are_code():
    rows = [bench("(golden)", True), bench("(start)", False), bench("agent/coder@tiiny", True),
            bench("agent/coder@tiiny", False, "test")]
    runs = clearance.bench_runs(rows, TIERS)
    assert runs == [("qwen3.6-35b-a3b", "agent/coder", "code", True, False),
                    ("qwen3.6-35b-a3b", "agent/coder", "code", False, False)]


def test_an_alias_maps_through_the_tier_and_a_suffix_is_dropped():
    rows = [bench("agent/planned-test@tiiny+test-by-openrouter-coder", True),
            bench("agent/coder-think@tiiny-think", True), bench("cli/pi:pi@any-local", True),
            bench("cli/pi:pi@mystery", True)]
    assert [r[0] for r in clearance.bench_runs(rows, TIERS)] == [
        "qwen3.6-35b-a3b", "qwen3.6-35b-a3b", "any-local", "mystery"]


def test_a_lane_row_counts_for_its_coder_not_its_planner():
    # candidate.py labels a lane cell `lane/<variant>@<planner>+<coder>`; the coder wrote the fix.
    rows = [bench("lane/lane-opus-plan@opus+tiiny", True), bench("lane/lane-tiiny-plan@tiiny+tiiny", False)]
    assert clearance.bench_runs(rows, TIERS) == [
        ("qwen3.6-35b-a3b", "lane/lane-opus-plan", "code", True, False),
        ("qwen3.6-35b-a3b", "lane/lane-tiiny-plan", "code", False, False)]


def test_the_ledger_prefers_answered_by_strips_the_provider_and_flags_cloud():
    rows = [ledger("hai/any-local", answered_by="Qwen/Qwen3.8-27B"), ledger("hai/hai-local", ok=False),
            ledger("sonnet", runner="claude")]
    runs = clearance.ledger_runs(rows)
    assert runs == [("qwen3.8-27b", "lane", "code", True, False), ("hai-local", "lane", "code", False, False),
                    ("sonnet", "lane", "code", True, True)]


def test_a_pass_needs_the_check_and_the_judge():
    row = ledger("hai/x")
    row["verdict"] = "drop"
    assert clearance.ledger_runs([row])[0][3] is False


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
    results.write_text("\n".join(json.dumps(bench("agent/told@tiiny", i < 3)) for i in range(5)))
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


def test_fold_is_per_setup_and_the_verdict_uses_only_the_judged_setup_and_the_lane():
    rows = ([bench("agent/told@tiiny", i < 4) for i in range(5)]
            + [bench("agent/coder@tiiny", False) for _ in range(30)]
            + [bench("cli/pi:pi@tiiny", True) for _ in range(3)])
    runs = clearance.bench_runs(rows, TIERS) + clearance.ledger_runs(
        [ledger("hai/box/tiiny/Qwen/Qwen3.6-35B-A3B") for _ in range(3)])
    f = clearance.fold(runs)
    m = "qwen3.6-35b-a3b"
    assert f[(m, "agent/told", "code")]["runs"] == 5 and f[(m, "agent/coder", "code")]["passes"] == 0
    assert f[(m, "cli/pi:pi", "code")]["passes"] == 3 and f[(m, "lane", "code")]["runs"] == 3
    # 4/5 judged + 3/3 lane; the 30 failing agent/coder runs are evidence only
    assert clearance.judged(f, m, "code") == {"runs": 8, "passes": 7, "cloud": False}
    lines, _ = clearance.report(f, 5, 0.5)
    text = "\n".join(lines)
    assert "7/8 (88%) on agent/told + lane" in text
    assert "agent/coder: 0/30 (0%) [evidence]" in text and "agent/told: 4/5 (80%) [judged]" in text
    assert "cleared for code" in text


def test_a_model_with_only_evidence_rows_has_no_judged_runs_and_no_line():
    f = clearance.fold(clearance.bench_runs([bench("agent/coder@tiiny", True) for _ in range(30)], TIERS))
    lines, models = clearance.report(f, 20, 0.5)
    assert models == {} and "0/0 on agent/told + lane" in lines[0]
    assert "not enough runs" in lines[-1]


def test_json_is_the_only_stdout_and_has_the_panels_shape(tmp_path, capsys):
    results = tmp_path / "r.jsonl"
    rows = [bench("agent/told@tiiny", i < 4) for i in range(5)] + [bench("agent/coder@tiiny", False)]
    results.write_text("\n".join(json.dumps(r) for r in rows))
    usage = tmp_path / "usage"
    usage.mkdir()
    assert clearance.main(["--results", str(results), "--usage", str(usage), "--min-runs", "5", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["models"], "no models in the json"
    entry = data["models"]["qwen3.6-35b-a3b"]
    assert set(entry) == {"kinds", "source", "setups", "verdict", "suggested"}
    assert entry["source"] == "table" and entry["kinds"] == ["code", "research", "reasoning", "human", "memory"]
    assert entry["setups"] == {"agent/told": {"code": {"runs": 5, "passes": 4}},
                               "agent/coder": {"code": {"runs": 1, "passes": 0}}}
    assert entry["verdict"] == "cleared for code" and entry["suggested"] == entry["kinds"]


def test_json_suggested_is_null_without_a_line(tmp_path, capsys):
    results = tmp_path / "r.jsonl"
    results.write_text(json.dumps(bench("agent/told@tiiny", True)))
    usage = tmp_path / "usage"
    usage.mkdir()
    clearance.main(["--results", str(results), "--usage", str(usage), "--json"])
    entry = json.loads(capsys.readouterr().out)["models"]["qwen3.6-35b-a3b"]
    assert entry["suggested"] is None and "not enough runs" in entry["verdict"]
