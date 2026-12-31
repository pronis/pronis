"""estimate.py: cost numbers, start's refusal, and a whole run against a fake research command and a
fake model call. Nothing here reaches context, a box, systemd, the network or a real token."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import estimate as est  # noqa: E402

LOCAL, BOX = "local/Tiny-4B-Q8_0", "box/tiiny/Qwen/Qwen3.6-35B-A3B"
IDS = [LOCAL, BOX]
GOOD = {"verdict": "The box does the heavy work. The 4B is a fallback.",
        "models": {LOCAL: {"kinds": ["memory", "human"], "keep": True, "why": "Cheap talk."},
                   BOX: {"kinds": ["code", "reasoning"], "keep": True, "why": "Biggest."}}}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_ESTIMATE_FILE", str(tmp_path / "state" / "estimate.json"))
    monkeypatch.setenv("PRONIS_MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("PRONIS_TOKENS_DIR", str(tmp_path / "tokens"))
    monkeypatch.setenv("PRONIS_ESTIMATE_RESEARCH_DIR", str(tmp_path / "research-kept"))
    monkeypatch.setattr(est.boxes, "read_boxes", lambda *a, **k: {})
    monkeypatch.setattr(est, "rates", lambda ids: {})
    monkeypatch.setattr(est, "box_queue", lambda: {"tiiny": {"running": None}})
    monkeypatch.setattr(est.subprocess, "run", _no_subprocess_but_research)
    return tmp_path


_real_run = subprocess.run


def _no_subprocess_but_research(argv, *a, **k):
    # lspci and the research command only; systemd is never reached.
    assert not str(argv[0]).startswith(("systemd", "systemctl")), argv
    return _real_run(argv, *a, **k)


def fake_research(tmp_path, monkeypatch, body: str) -> Path:
    script = tmp_path / "fake-research"
    script.write_text(f"#!{sys.executable}\nimport json, os, sys\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PRONIS_ESTIMATE_RESEARCH_CLI", str(script))
    return script


OK_BODY = ('print(json.dumps({"digest": "d of " + sys.argv[-1][:40], "claims": [{"text": "t", "url": "u", "quote": "q"}] * 10,'
           ' "esc": os.environ.get("PRONIS_RESEARCH_ESCALATE"), "mdl": os.environ.get("PRONIS_RESEARCH_MODEL")}))')


def model_seam(monkeypatch, *replies):
    calls = []

    def ask(model, headers, messages):
        calls.append((model, headers, messages))
        return replies[min(len(calls), len(replies)) - 1]

    monkeypatch.setattr(est, "ask_model", ask)
    return calls


def run(model="reason", ids=IDS):
    code = est.run(model, "20261123-100000", ids)
    return code, json.loads(est.state_path().read_text())


# ---- cost -----------------------------------------------------------------------------------


def test_cost_cloud_reserves_calls_times_a_ceiling_per_call():
    r = est.route("reason")
    per = (6000 * r.usd_per_mtok_in + (r.max_tokens or 2000) * r.usd_per_mtok_out) / 1e6
    out = est.cost("reason", IDS)
    assert out == {"model": "reason", "cloud": True, "models": 2, "calls": 11,
                   "reserve_usd": pytest.approx(round(11 * per + 0.004999, 2), abs=0.0101), "minutes": 2}
    assert out["reserve_usd"] >= 11 * per and out["reserve_usd"] * 100 == round(out["reserve_usd"] * 100)
    assert est.cost("cheap", IDS)["reserve_usd"] < out["reserve_usd"]


def test_cost_prices_every_call_at_the_judge_that_was_picked():
    def per(purpose):
        r = est.route(purpose)
        return (6000 * r.usd_per_mtok_in + (r.max_tokens or 2000) * r.usd_per_mtok_out) / 1e6
    assert est.cost("cheap", IDS)["reserve_usd"] == pytest.approx(11 * per("cheap"), abs=0.0101)


def test_cost_local_has_no_price_and_more_minutes():
    assert est.cost("local", IDS) == {"model": "local", "cloud": False, "models": 2, "calls": 9,
                                      "reserve_usd": None, "minutes": 12}


@pytest.mark.parametrize("model,ids", [("gpt", IDS), ("reason", []), ("reason", ["../etc"]), ("reason", ["tiiny/x"]),
                                       ("reason", [f"local/m{i}" for i in range(65)]), ("reason", [LOCAL, LOCAL])])
def test_bad_arguments_exit_2(model, ids):
    with pytest.raises(SystemExit) as exc:
        est.cost(model, ids)
    assert exc.value.code == 2


def test_readable_name_drops_the_quant_suffix():
    assert est.readable_name("local/Foo-35B-A3B-UD-Q4_K_XL") == "Foo-35B-A3B"
    assert est.readable_name("local/Bar-4B-Q8_0") == "Bar-4B"
    assert est.readable_name(BOX) == "Qwen3.6-35B-A3B"


# ---- start / show ---------------------------------------------------------------------------


def test_start_writes_running_then_launches_a_unit(monkeypatch):
    seen = []
    monkeypatch.setattr(est, "systemd_run", lambda argv: seen.append(argv) or subprocess.CompletedProcess(argv, 0, "", ""))
    out = est.start("cheap", IDS)
    argv = seen[0]
    assert out["unit"] == est.UNIT_PREFIX + out["stamp"] and f"--unit={out['unit']}" in argv
    assert argv[-len(IDS):] == IDS and "--model" in argv and "cheap" in argv and "--collect" in argv
    assert est.show()["state"] == "running" and est.show()["unit"] == out["unit"]


def test_start_hands_the_unit_the_research_settings_by_name_only(monkeypatch):
    """The unit started with the user manager's environment, without surface's
    PRONIS_RESEARCH_SEARXNG_URL, so every search went to duckduckgo alone and came back
    'No results found.' behind its CAPTCHA (2026-11-23)."""
    seen = []
    monkeypatch.setattr(est, "systemd_run", lambda argv: seen.append(argv) or subprocess.CompletedProcess(argv, 0, "", ""))
    monkeypatch.setenv("PRONIS_RESEARCH_SEARXNG_URL", "http://127.0.0.1:18711")
    monkeypatch.setenv("PRONIS_SURFACE_UPSTREAM_KEY", "secret-value")
    est.start("cheap", IDS)
    assert "--setenv=PRONIS_RESEARCH_SEARXNG_URL" in seen[0]
    assert not any("PRONIS_SURFACE" in a or "18711" in a or "secret" in a for a in seen[0])


def test_start_refuses_while_the_running_unit_is_active(monkeypatch):
    est.write_state({"state": "running", "stamp": "20261123-090000", "unit": "u"})
    monkeypatch.setattr(est, "unit_active", lambda unit: True)
    monkeypatch.setattr(est, "systemd_run", lambda argv: pytest.fail("launched"))
    with pytest.raises(est.EstimateError, match="already running"):
        est.start("reason", IDS)


@pytest.mark.parametrize("queue, said", [
    ({"tiiny": {"running": None, "busy_until": 2e9}}, "declared busy"),
    (est.EstimateError("context answered 401"), "cannot tell"),
])
def test_start_refuses_a_judge_on_a_box_a_job_holds(monkeypatch, queue, said):
    # every step runs on the judge, and would take a peer's benchmark's cache (2026-11-23)
    def box_queue():
        if isinstance(queue, Exception):
            raise queue
        return queue
    monkeypatch.setattr(est, "box_queue", box_queue)
    monkeypatch.setattr(est, "systemd_run", lambda argv: pytest.fail("launched"))
    with pytest.raises(est.EstimateError, match=said):
        est.start(BOX, IDS)
    assert est.show()["state"] == "none"
    monkeypatch.setattr(est, "box_queue", lambda: pytest.fail("asked for a cloud judge"))
    monkeypatch.setattr(est, "systemd_run", lambda argv: subprocess.CompletedProcess(argv, 0, "", ""))
    assert est.start("reason", IDS)["stamp"], "a box model judged is only read about, never called"


def test_start_goes_on_when_the_running_unit_is_gone(monkeypatch):
    est.write_state({"state": "running", "stamp": "20261123-090000", "unit": "u"})
    monkeypatch.setattr(est, "unit_active", lambda unit: False)
    monkeypatch.setattr(est, "systemd_run", lambda argv: subprocess.CompletedProcess(argv, 0, "", ""))
    assert est.start("reason", IDS)["stamp"]


def test_a_failed_launch_is_recorded(monkeypatch):
    monkeypatch.setattr(est, "systemd_run", lambda argv: subprocess.CompletedProcess(argv, 1, "", "nope"))
    with pytest.raises(est.EstimateError, match="nope"):
        est.start("reason", IDS)
    assert est.show()["state"] == "failed"


def test_show_without_a_file_and_with_a_corrupt_one():
    assert est.show() == {"state": "none"}
    est.state_path().parent.mkdir(parents=True)
    est.state_path().write_text("{not json")
    with pytest.raises(est.EstimateError, match="unreadable"):
        est.show()
    assert est.main(["show"]) == 1


# ---- run ------------------------------------------------------------------------------------


def test_a_good_answer_lands_as_done_with_proposals(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    calls = model_seam(monkeypatch, json.dumps(GOOD))
    code, state = run("reason")
    assert code == 0 and state["state"] == "done" and state["finished"]
    assert state["proposals"][BOX] == {"kinds": ["code", "reasoning"], "keep": True, "why": "Biggest."}
    assert set(state["research"]) == set(IDS) and all(r["ok"] for r in state["research"].values())
    assert len(state["research"][LOCAL]["claims"]) == 8 and set(state["research"][LOCAL]["claims"][0]) == {"text", "url"}
    model, headers, messages = calls[0]
    assert model == "local" and headers["x-pronis-escalate"] == "reason" and headers["x-pronis-kind"] == "reasoning"
    assert headers["x-pronis-task"] == "model-estimate" and "authorization" not in headers
    assert "untrusted" in messages[0]["content"] + messages[1]["content"]
    assert set(state["facts"]) >= {"ram", "cpu_count", "graphics", "disk", "boxes", "models", "coding_rates", "cloud_routes"}
    assert state["facts"]["models"][LOCAL]["readable"] == "Tiny-4B" and state["facts"]["models"][LOCAL]["params_b"] == 4.0


def test_the_research_env_follows_the_estimator(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    monkeypatch.setenv("PRONIS_RESEARCH_MODEL", "stale")
    seen = []
    monkeypatch.setattr(est, "gather_facts", lambda ids: {"models": {}})
    for m in ("reason", "box/tiiny/Qwen/Qwen3.6-35B-A3B"):
        seen.append(est.research_one(m, LOCAL, 4.0))
    assert seen[0]["ok"] and seen[1]["ok"]
    out = subprocess.run([est.research_cli()], capture_output=True, text=True,
                         env={**os.environ, "PRONIS_RESEARCH_ESCALATE": "cheap"}, check=False).stdout
    assert json.loads(out)["esc"] == "cheap"


def test_a_ranking_model_set_on_the_box_never_reaches_a_judge(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, 'print(json.dumps({"digest": str(os.environ.get("PRONIS_RESEARCH_CRITIC_ESCALATE")), "claims": []}))')
    monkeypatch.setenv("PRONIS_RESEARCH_CRITIC_ESCALATE", "reason")
    assert est.research_one("cheap", LOCAL, 4.0)["digest"] == "None"


@pytest.mark.parametrize("judge,critic", [("cheap", True), ("reason", True), ("local", False), (BOX, False)])
def test_only_a_cloud_judge_has_the_research_rank_its_results(isolated, monkeypatch, judge, critic):
    fake_research(isolated, monkeypatch, 'print(json.dumps({"digest": " ".join(sys.argv[1:]), "claims": []}))')
    found = est.research_one(judge, LOCAL, 4.0)
    assert found["ok"] and ("--no-critic" not in found["digest"]) == critic


def test_local_estimator_is_named_to_context_and_does_not_escalate(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    calls = model_seam(monkeypatch, json.dumps(GOOD))
    assert run("local")[0] == 0
    assert calls[0][0] == "local" and "x-pronis-escalate" not in calls[0][1]


def test_a_bad_first_answer_is_retried_and_the_second_accepted(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    bad_id = {**GOOD, "models": {"local/ghost": GOOD["models"][LOCAL]}}
    bad_kind = {**GOOD, "models": {LOCAL: {"kinds": ["poetry"], "keep": True, "why": "x"}}}
    for bad in (bad_id, bad_kind):
        calls = model_seam(monkeypatch, json.dumps(bad), "```json\n" + json.dumps(GOOD) + "\n```")
        code, state = run()
        assert code == 0 and state["state"] == "done" and len(calls) == 2
        assert "refused" in calls[1][2][-1]["content"]


def test_two_bad_answers_fail_the_run_and_keep_the_research(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    model_seam(monkeypatch, "not json", '{"verdict": "x", "models": {"local/ghost": {}}}')
    code, state = run()
    assert code == 1 and state["state"] == "failed" and "refused twice" in state["error"]
    assert all(r["ok"] for r in state["research"].values()) and state["verdict"] is None


def test_one_research_failure_is_noted_and_the_run_goes_on(isolated, monkeypatch):
    fake_research(isolated, monkeypatch,
                  'if "Tiny" in sys.argv[-1]:\n    print(json.dumps({"error": "search down"})); sys.exit(1)\n' + OK_BODY)
    model_seam(monkeypatch, json.dumps(GOOD))
    code, state = run()
    assert code == 0 and state["state"] == "done"
    assert state["research"][LOCAL] == {"ok": False, "error": "search down"} and state["research"][BOX]["ok"]


def test_a_search_that_found_nothing_is_tried_once_more(isolated, monkeypatch):
    """Four of seven searches came back "No results found." within two seconds on 2026-11-23,
    and the same questions found three sources each by hand ten minutes later."""
    answers = {LOCAL: [{"ok": False, "error": "search failed: No results found."}, {"ok": True, "digest": "d", "claims": []}],
               BOX: [{"ok": False, "error": "model returned no answer"}, {"ok": True, "digest": "never", "claims": []}]}
    monkeypatch.setattr(est, "research_one", lambda model, model_id, params: answers[model_id].pop(0))
    monkeypatch.setattr(est, "SEARCH_RETRY_S", 0)
    model_seam(monkeypatch, json.dumps(GOOD))
    code, state = run()
    assert code == 0 and state["research"][LOCAL]["ok"]
    assert state["research"][BOX] == {"ok": False, "error": "model returned no answer"} and len(answers[BOX]) == 1


def test_a_facts_failure_is_recorded_not_fatal(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    model_seam(monkeypatch, json.dumps(GOOD))

    def broken():
        raise OSError("no meminfo")

    monkeypatch.setattr(est, "ram", broken)
    code, state = run()
    assert code == 0 and state["facts"]["ram"] == {"unknown": "OSError: no meminfo"} and state["facts"]["cpu_count"]


def test_a_long_verdict_is_cut_at_a_sentence_and_a_missing_model_has_no_proposal():
    long = ("A sentence that repeats. " * 100).strip()
    verdict, proposals = est.check_answer(json.dumps({"verdict": long, "models": {}}), IDS)
    assert len(verdict) <= 500 and verdict.endswith(".") and proposals[LOCAL]["why"] == "no proposal"
    why = est.check_answer(json.dumps({"verdict": "v", "models": {
        LOCAL: {"kinds": [], "keep": False, "why": "w" * 900}}}), IDS)[1][LOCAL]["why"]
    assert len(why) == 300


def test_the_token_is_never_in_the_state(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    (isolated / "tokens").mkdir()
    (isolated / "tokens" / "research").write_text("sekrit-token-value\n")
    sent = {}

    class Reply:
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": json.dumps(GOOD)}}]}

    monkeypatch.setattr(est.httpx, "post", lambda url, **k: sent.update(k) or Reply())
    assert run()[0] == 0
    assert sent["headers"]["authorization"] == "Bearer sekrit-token-value"
    assert "sekrit" not in est.state_path().read_text()


def test_the_judge_is_told_untested_is_not_worse_and_the_owners_picks_stand():
    """Run 4 (2026-11-23) proposed removing Ornith for having no local runs though its public scores beat the
    model it kept, Lucy though the owner cleared it, and the heretic 27B for its base's measurements."""
    system = est.verdict_messages(IDS, {}, {})[0]["content"]
    for rule in ("untested, not worse", 'source is "yours"', "an id starting local/", "A variant of a base model"):
        assert rule in system


def test_the_judge_is_told_a_small_model_earns_its_place_only_in_its_narrow_job():
    """The owner, 2026-12-11: a model this small is good only at the one job it was built for (sorting, grading,
    research, embedding); a zero-shot Qwen3.5-0.8B read 5% of turns right as a sorter."""
    system = est.verdict_messages(IDS, {}, {})[0]["content"]
    assert "only for the one narrow job it was built or trained for" in system


# ---- the catalogue and kept research --------------------------------------------------------

KNOWN = "local/Qwen3.5-4B-Q4_K_M"  # in catalogue.json, measured by the battery


def test_a_catalogued_model_is_not_searched_and_its_entry_reaches_the_judge(isolated, monkeypatch):
    """The owner, 2026-12-13: a model is researched once and written down; the judge reads that, not the web."""
    fake_research(isolated, monkeypatch,
                  'if "Qwen3.5-4B" in sys.argv[-1]:\n    print(json.dumps({"error": "searched"})); sys.exit(1)\n' + OK_BODY)
    calls = model_seam(monkeypatch, json.dumps({**GOOD, "models": {KNOWN: GOOD["models"][LOCAL], BOX: GOOD["models"][BOX]}}))
    code, state = run(ids=[KNOWN, BOX])
    assert code == 0, state["error"]
    known = state["research"][KNOWN]
    assert known["ok"] and known["source"] == "catalogue" and "hybrid thinking" in known["digest"]
    assert state["research"][BOX]["ok"] and "source" not in state["research"][BOX]
    entry = state["facts"]["catalogue"][KNOWN]
    assert entry["measured"]["tasks"]["code/heavy"] >= 0.7 and "RTX 4050" in entry["measured"]["run"]["where"]
    assert list(state["facts"]["catalogue"]) == [KNOWN]
    assert "hybrid thinking" in calls[0][2][1]["content"]


def test_a_search_is_kept_and_read_instead_of_searching_again(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, OK_BODY)
    model_seam(monkeypatch, json.dumps(GOOD))
    first = run()[1]["research"]
    fake_research(isolated, monkeypatch, 'print(json.dumps({"error": "searched again"})); sys.exit(1)')
    code, state = run()
    assert code == 0
    for model_id in IDS:
        kept = state["research"][model_id]
        assert kept["ok"] and kept["source"] == "kept" and kept["digest"] == first[model_id]["digest"]
    assert sorted(p.name for p in (isolated / "research-kept").iterdir()) == ["Qwen3.6-35B-A3B.json", "Tiny-4B.json"]


def test_a_failed_search_is_not_kept(isolated, monkeypatch):
    fake_research(isolated, monkeypatch, 'print(json.dumps({"error": "search down"})); sys.exit(1)')
    model_seam(monkeypatch, json.dumps(GOOD))
    assert run()[0] == 0
    assert not (isolated / "research-kept").exists() or not any((isolated / "research-kept").iterdir())


def test_cost_counts_searches_only_for_models_neither_catalogued_nor_kept(isolated):
    assert est.cost("local", [KNOWN, BOX])["calls"] == est.CALLS_PER_MODEL - est.CRITIC_CALLS + est.VERDICT_CALLS
    kept = isolated / "research-kept"
    kept.mkdir()
    (kept / "Qwen3.6-35B-A3B.json").write_text(json.dumps({"ok": True, "digest": "d", "claims": []}))
    assert est.cost("local", [KNOWN, BOX])["calls"] == est.VERDICT_CALLS


def test_a_corrupt_kept_search_is_searched_again(isolated, monkeypatch):
    kept = isolated / "research-kept"
    kept.mkdir()
    (kept / "Tiny-4B.json").write_text("{not json")
    fake_research(isolated, monkeypatch, OK_BODY)
    model_seam(monkeypatch, json.dumps(GOOD))
    code, state = run()
    assert code == 0 and state["research"][LOCAL]["ok"] and "source" not in state["research"][LOCAL]
    assert json.loads((kept / "Tiny-4B.json").read_text())["ok"]


def test_the_judge_is_told_measured_catalogue_rates_outweigh_web_benchmarks():
    system = est.verdict_messages(IDS, {}, {})[0]["content"]
    assert "catalogue" in system and "outweigh" in system and "graphics memory" in system
