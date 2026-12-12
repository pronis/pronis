"""The coding lane says what kind of work it sends, and the ledger names who answered (fleet chunk 6)."""

from __future__ import annotations

import re
import io
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "machine"))

import coder  # noqa: E402
import dream_ports  # noqa: E402
import runner as job_runner  # noqa: E402
import tier_selection as ts  # noqa: E402
from test_coder import CTX, answer, catalogue, repo  # noqa: E402,F401

REFUSAL = ('http://127.0.0.1:18701/v1/chat/completions answered 422: '
           '{"error": {"code": "model_not_cleared", "message": "x"}}')


def _answer(content="ok", headers=None):
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    Response.headers = headers or {}
    sent = []

    def urlopen(request, timeout):
        sent.append(request)
        return Response(body)

    return urlopen, sent


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, name: "t")
    monkeypatch.delenv(dream_ports.RUNNER_JOB_ENV, raising=False)
    monkeypatch.delenv(dream_ports.RUNNER_KIND_ENV, raising=False)


def test_ask_model_sends_a_kind_only_when_given_one():
    urlopen, sent = _answer()
    dream_ports.ask_model("x", urlopen=urlopen)
    assert sent[0].get_header("X-pronis-kind") is None
    dream_ports.ask_model("x", urlopen=urlopen, kind="code")
    assert sent[1].get_header("X-pronis-kind") == "code"


def test_a_scheduler_jobs_kind_is_sent_unless_the_caller_names_one(monkeypatch):
    monkeypatch.setenv(dream_ports.RUNNER_KIND_ENV, "memory")
    urlopen, sent = _answer()
    dream_ports.ask_model("x", urlopen=urlopen)
    dream_ports.ask_model("x", urlopen=urlopen, kind="code")
    assert [r.get_header("X-pronis-kind") for r in sent] == ["memory", "code"]


@pytest.mark.parametrize("header", ["x-pronis-answered-by", "x-hai-answered-by"])
def test_ask_model_reports_who_answered(header):
    urlopen, _ = _answer(headers={header: "qwen-35b"})
    meta: dict = {}
    dream_ports.ask_model("x", urlopen=urlopen, meta=meta)
    assert meta == {"answered_by": "qwen-35b"}
    urlopen, _ = _answer()  # a proxy that names nobody leaves the field out
    meta = {}
    dream_ports.ask_model("x", urlopen=urlopen, meta=meta)
    assert meta == {}


def test_a_ctx_run_sends_code_and_keeps_who_answered(tmp_path: Path):
    (tmp_path / "thing.py").write_text("VALUE = 1\n")
    seen: dict = {}

    def ask(prompt, **kw):
        seen.update(kw)
        kw["meta"]["answered_by"] = "tiiny-35b"
        return answer(("thing.py", "VALUE = 2"))

    step = coder.run_ctx(CTX, "edit thing.py", session_dir=tmp_path / "s", cwd=tmp_path, ask=ask, kind="code")
    assert seen["kind"] == "code" and step.answered_by == "tiiny-35b" and not step.not_cleared


def test_a_not_cleared_refusal_is_marked_on_the_step(tmp_path: Path):
    def refuse(prompt, **kw):
        raise RuntimeError(REFUSAL)

    def broken(prompt, **kw):
        raise RuntimeError("answered 500: boom")

    step = coder.run_ctx(CTX, "edit thing.py", session_dir=tmp_path / "s", cwd=tmp_path, ask=refuse, kind="code")
    assert not step.ok and step.not_cleared
    other = coder.run_ctx(CTX, "x", session_dir=tmp_path / "s", cwd=tmp_path, ask=broken)
    assert not other.ok and not other.not_cleared


def test_the_lane_sends_code_and_a_chat_does_not(tmp_path: Path, monkeypatch):
    kinds: list = []
    monkeypatch.setattr(coder, "ask_model", lambda prompt, **kw: kinds.append(kw.get("kind")) or "said it")
    coder.run_tier(CTX, "plan", cwd=tmp_path, session_dir=tmp_path / "s", read_only=True, runner=None,
                   runs=tmp_path / "r")
    assert kinds == ["code"]
    cat = catalogue()
    cat.tiers["ctx-local"] = CTX
    coder.ask_once(cat, "ctx-local", "hi", session_dir=tmp_path / "s2", runs=tmp_path / "r")
    assert kinds == ["code", None]


def _headers(root: Path) -> dict:
    text = (root / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text()
    return yaml.safe_load(text)["providers"]["hai"].get("headers", {})


def test_an_omp_run_profile_sends_code_through_its_provider_headers(tmp_path: Path):
    assert "x-pronis-kind" not in _headers(coder.sandbox_profile(tmp_path / "plain"))
    assert _headers(coder.sandbox_profile(tmp_path / "lane", kind="code"))["x-pronis-kind"] == "code"
    shipped = (coder.REPO / "surface" / "omp-hai-models.yml").read_text()
    assert "x-pronis-kind" not in shipped


def test_only_the_owners_own_omp_profile_says_owner(tmp_path: Path):
    """hai-context counts a request as the owner only when it says so (2026-12-12): the shipped
    profile, which his own omp terminal links, carries the mark; a lane run's copy never does."""
    shipped = yaml.safe_load((coder.REPO / "surface" / "omp-hai-models.yml").read_text())
    assert shipped["providers"]["hai"]["headers"] == {coder.PRIORITY_HEADER: "owner"}
    for root in (coder.sandbox_profile(tmp_path / "plain"), coder.sandbox_profile(tmp_path / "lane", kind="code")):
        assert _headers(root)[coder.PRIORITY_HEADER] == "background"


def test_a_lane_profile_drops_any_headers_the_shipped_profile_carries(tmp_path: Path, monkeypatch):
    """The surface repo reaches a box apart from this one: whatever `headers` its profile
    carries (an owner mark, another key, another order), a lane run's copy has one block, its own."""
    shipped = (coder.REPO / "surface" / "omp-hai-models.yml").read_text()
    anchor = "    authHeader: true\n"
    plain = re.sub(r"    headers:\n(?:      .*\n)+", "", shipped)
    assert plain.count(anchor) == 1
    other = plain.replace(anchor, anchor + "    headers:\n      x-other: y\n"
                          f"      {coder.PRIORITY_HEADER}: owner\n")
    copy = tmp_path / "repo" / "surface"
    copy.mkdir(parents=True)
    for f in (coder.REPO / "surface").glob("omp-*"):
        (copy / f.name).write_bytes(f.read_bytes())
    (copy / "omp-hai-models.yml").write_text(other)
    monkeypatch.setattr(coder, "REPO", tmp_path / "repo")
    root = coder.sandbox_profile(tmp_path / "lane", kind="code")
    text = (root / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text()
    assert text.count("headers:") == 1
    assert _headers(root) == {coder.PRIORITY_HEADER: "background", "x-pronis-kind": "code"}


def test_an_omp_run_profile_keeps_the_background_priority_beside_the_kind(tmp_path: Path, monkeypatch):
    monkeypatch.setenv(dream_ports.RUNNER_JOB_ENV, "job")
    assert _headers(coder.sandbox_profile(tmp_path / "x", kind="code")) == {
        coder.PRIORITY_HEADER: "background", "x-pronis-kind": "code"}


def test_the_ledger_row_names_the_model_that_answered():
    task = coder.TaskRecord("t", "haiku", "edit a.py")
    ok = coder.CheckResult(True, 0, "")
    step = coder.StepResult("i", True, "s", None, "t", 0, answered_by="tiiny-35b")
    assert coder.ledger_row(task, "g", CTX, step, ok, "pass", "")["answered_by"] == "tiiny-35b"
    bare = coder.StepResult("i", True, "s", None, "t", 0)
    assert coder.ledger_row(task, "g", CTX, bare, ok, "pass", "")["answered_by"] is None


def _row(tier, ok, answered_by=None):
    return {"class": "py", "tier": tier, "check": "pass" if ok else "fail", "verdict": "keep" if ok else "reject",
            "cost_usd": 0.0, "answered_by": answered_by}


def test_any_local_on_two_boxes_is_two_records():
    sel = ts.Selection(order=("any-local",), min_runs=2, min_pass=0.5)
    rows = [_row("any-local", True, "tiiny-35b")] * 3 + [_row("any-local", False, "nemotron-4b")] * 3
    assert rows
    got = ts.fold_tiers(rows)
    assert got[("py", "any-local@tiiny-35b")]["passes"] == 3
    assert got[("py", "any-local@nemotron-4b")]["passes"] == 0
    assert ("py", "any-local") not in got
    # A row from before the ledger named its answerer stays under the tier's own name.
    assert ts.fold_tiers([_row("any-local", True)])[("py", "any-local")]["runs"] == 1
    # The tier's lookup follows the model that has answered it most.
    lopsided = ts.fold_tiers(rows + [_row("any-local", True, "tiiny-35b")])
    assert not ts.failing(lopsided, "py", "any-local", sel)
    assert ts.failing(ts.fold_tiers([_row("any-local", False, "nemotron-4b")] * 3), "py", "any-local", sel)
    assert ts.record_lines("any-local", got) == [
        "py (nemotron-4b): 3 runs, 0 kept, $0.00 mean", "py (tiiny-35b): 3 runs, 3 kept, $0.00 mean"]


def test_a_tier_refused_as_not_cleared_is_skipped_without_an_attempt_or_a_ledger_row(tmp_path: Path):
    root = repo(tmp_path)
    task = coder.TaskRecord("t", "haiku", "edit a.txt")
    result = coder.OrchestraResult(tasks=[task])

    def run(tier_name, prompt, **kw):
        if kw.get("read_only"):
            return coder.StepResult("i", True, "s", None, "VERDICT: pass\nWHY: ok", 0, tier=tier_name)
        if tier_name == "haiku":
            return coder.StepResult("i", False, "s", None, "the model could not be asked: " + REFUSAL, 1,
                                    tier=tier_name, not_cleared=True)
        (root / "a.txt").write_text("x")
        return coder.StepResult("i", True, "s", None, "done", 0, tier=tier_name)

    coder._run_task(task, 1, result, goal="g", cwd=root, catalogue=catalogue(), check=None, run=run)
    assert task.status == "done"
    assert [a.tier for a in task.attempts] == ["sonnet"]
    rows = [json.loads(line) for f in coder.USAGE.glob("*.jsonl") for line in f.read_text().splitlines()]
    assert [r["tier"] for r in rows] == ["sonnet"]


def test_a_job_may_name_its_kind(tmp_path: Path):
    manifest = tmp_path / "jobs.toml"
    base = 'repo = "r"\nentrypoint = "e.py"\ntrigger = "idle"\n'
    manifest.write_text(f'[jobs.a]\n{base}kind = "memory"\n[jobs.b]\n{base}')
    jobs = {j.id: j for j in job_runner.load_jobs(manifest, repos_base=tmp_path)}
    assert jobs["a"].kind == "memory" and jobs["b"].kind == ""


def test_a_job_naming_an_unknown_kind_is_refused_at_load(tmp_path: Path):
    manifest = tmp_path / "jobs.toml"
    manifest.write_text('[jobs.a]\nrepo = "r"\nentrypoint = "e.py"\ntrigger = "idle"\nkind = "chatting"\n')
    with pytest.raises(job_runner.JobManifestError, match="kind"):
        job_runner.load_jobs(manifest, repos_base=tmp_path)


def test_the_runner_and_ask_model_name_the_same_variable():
    assert job_runner.KIND_ENV == dream_ports.RUNNER_KIND_ENV


def test_a_task_every_tier_refuses_says_why_it_was_not_tried(tmp_path: Path):
    root = repo(tmp_path)
    task = coder.TaskRecord("t", "haiku", "edit a.txt")
    result = coder.OrchestraResult(tasks=[task])

    def run(tier_name, prompt, **kw):
        return coder.StepResult("i", False, "s", None, "the model could not be asked: " + REFUSAL, 1,
                                tier=tier_name, not_cleared=True)

    coder._run_task(task, 1, result, goal="g", cwd=root, catalogue=catalogue(), check=None, run=run)
    assert task.status == "failed" and task.attempts == []
    assert task.handover.startswith("not tried: no model behind haiku, sonnet, opus is cleared for code")
