"""terminal_bench.py: reading Harbor's result, the fixed sample, and the agent config."""

import json

import terminal_bench as tb

# Shaped as Harbor 0.27 wrote jobs/oracle-probe/result.json on 2026-11-25, plus a failure and an error.
RESULT = {"stats": {"evals": {"oracle__terminal-bench/terminal-bench-2": {
    "reward_stats": {"reward": {"1.0": ["write-compressor__HdvA8Bh", "fix-git__a1"],
                                "0.0": ["build-pmars__b2"]}},
    "exception_stats": {"AgentTimeoutError": ["fix-git__c3"]},
}}}}


def test_a_task_passes_only_when_no_trial_failed_or_errored():
    passed, other = tb.passed_tasks(RESULT)
    assert passed == ["write-compressor"]
    assert other == ["build-pmars", "fix-git"]


def test_an_empty_result_passes_nothing():
    assert tb.passed_tasks({}) == ([], [])


def test_the_sample_is_fixed_and_bounded():
    tasks = [f"task-{i}" for i in range(40)]
    assert tb.pick(tasks, 5) == tb.pick(list(reversed(tasks)), 5)
    assert len(tb.pick(tasks, 5)) == 5
    assert tb.pick(tasks[:3], 5) == sorted(tasks[:3])


def test_the_agent_config_names_no_dataset(tmp_path):
    """A config's `datasets` appends to `-d`, which would run all 89 tasks again."""
    config = json.loads(tb.agent_config(tmp_path, 131072).read_text())
    assert "datasets" not in config
    agent = config["agents"][0]
    assert agent["name"] == "terminus-2"
    assert agent["override_timeout_sec"] == 3 * 3600
    assert agent["kwargs"]["llm_call_kwargs"]["extra_body"]["chat_template_kwargs"] == {"enable_thinking": True}
    assert agent["kwargs"]["model_info"]["max_input_tokens"] == 131072
    # LiteLLM's 600 s default counts the box's rest before the call, so a reply the box
    # finished was dropped and asked again (dry run 2026-11-26).
    assert agent["kwargs"]["llm_call_kwargs"]["timeout"] == tb.CALL_TIMEOUT_S
    assert tb.CALL_TIMEOUT_S >= 1800


def test_task_filters_carry_the_org_harbor_matches_on():
    assert tb.filters(["fix-git", "write-compressor"]) == [
        "-i", "terminal-bench/fix-git", "-i", "terminal-bench/write-compressor"]


def test_only_finished_tasks_lose_their_images(tmp_path):
    """The disk filled after 53 oracle tasks (dry run 2026-11-26); a task still running keeps its image."""
    for trial, done in (("install-windows-3-11__a1", True), ("fix-git__b2", False)):
        (tmp_path / trial).mkdir()
        if done:
            (tmp_path / trial / "result.json").write_text("{}")
    images = ["alexgshaw/install-windows-3.11:20251031", "alexgshaw/fix-git:20251031",
              "searxng/searxng:latest"]
    assert tb.finished_images(images, tmp_path) == ["alexgshaw/install-windows-3.11:20251031"]


def test_teardown_stops_its_own_model_before_putting_the_others_back(monkeypatch):
    calls = []
    monkeypatch.setattr(tb.tiiny_bench, "stop", lambda box, model: calls.append(("stop", model)) or {"status": 200})
    monkeypatch.setattr(tb.tiiny_bench, "put_back",
                        lambda box, found, name: calls.append(("put_back", [r["model_id"] for r in found]))
                        or {"not_back": []})
    found = [{"model_id": "Qwen/Qwen3-Embedding-0.6B"}, {"model_id": "hexgrad/Kokoro-82M"}]
    assert tb.restore(object(), found) == {"stopped": 200, "not_back": []}
    assert calls == [("stop", tb.BOX_MODEL), ("put_back", ["Qwen/Qwen3-Embedding-0.6B", "hexgrad/Kokoro-82M"])]


def test_teardown_keeps_the_model_when_it_was_running_before(monkeypatch):
    monkeypatch.setattr(tb.tiiny_bench, "stop", lambda box, model: (_ for _ in ()).throw(AssertionError("stopped")))
    monkeypatch.setattr(tb.tiiny_bench, "put_back", lambda box, found, name: {"not_back": []})
    assert tb.restore(object(), [{"model_id": tb.BOX_MODEL}]) == {"not_back": []}


def test_named_tasks_skip_the_oracle_and_go_straight_to_terminus(tmp_path, monkeypatch):
    """A rerun on tasks already graded (the 2026-11-26 dry run) needs no 2-hour oracle pass first."""
    tb.cb.write_json(tmp_path / "meta.json", {"until_epoch": 9e12, "smoke": 5, "tasks": ["circuit-fibsqrt"]})
    runs = []
    monkeypatch.setattr(tb, "harbor", lambda directory, name, args, **_: runs.append((name, args)) or {"passed": []})
    monkeypatch.setattr(tb.cb, "wait_until_idle", lambda box: None)
    monkeypatch.setattr(tb.cb, "open_box", lambda box: object())
    monkeypatch.setattr(tb.cb, "declare", lambda *a, **k: {})
    monkeypatch.setattr(tb.cb, "read_token", lambda name: "x")
    monkeypatch.setattr(tb.tiiny_bench, "running", lambda handle: [{"model_id": tb.BOX_MODEL}])
    monkeypatch.setattr(tb, "window", lambda handle, model: 131072)
    monkeypatch.setattr(tb, "probe", lambda: {"error": None})
    monkeypatch.setattr(tb, "restore", lambda handle, found: {})
    assert tb.run(tmp_path) == 0
    assert [name for name, _ in runs] == ["terminus"]
    assert runs[0][1][-2:] == ["-i", "terminal-bench/circuit-fibsqrt"]
