"""dream_ports: the adapters behind the dream tick's seams, against fakes.

Nothing here reaches context, the engine's stores or the model: every
network call goes through an injected `urlopen` or `fetch`, and the token
lookup is replaced so the real `~/.config/pronis/tokens` is never read.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
from datetime import UTC, datetime
from types import SimpleNamespace

import dream_ports
import pytest
from dream_ports import ApprovalQueue, CloudSpend, EngineAnneal, VaultNotes, ask_model, briefing
from dream_tick import land_wrap


def test_cloud_spend_reads_nothing_until_asked_then_reports_the_days_total():
    """The day's total, not a delta from the tick's first read: the cap it is
    checked against is `TrustBudget.daily_usd`, a daily one (2026-09-17)."""
    readings = iter([2.00, 2.30])
    calls = []

    def fetch():
        calls.append(1)
        return {"spent_today_usd": next(readings)}

    spend = CloudSpend(fetch)
    assert calls == []
    assert spend() == pytest.approx(2.00)
    assert spend() == pytest.approx(2.30)


def test_cloud_spend_fails_closed_when_the_ledger_cannot_be_read():
    def broken():
        raise OSError("connection refused")

    assert math.isinf(CloudSpend(broken)())
    readings = iter([{"spent_today_usd": 1.0}, {}])
    spend = CloudSpend(lambda: next(readings))
    assert spend() == pytest.approx(1.0)
    assert math.isinf(spend())


class FakeStore:
    def __init__(self):
        self.queued = []
        self.statuses = []

    def queue_action(self, **fields):
        self.queued.append(fields)
        return SimpleNamespace(id=f"a{len(self.queued)}")

    def update_status(self, action_id, status):
        self.statuses.append((action_id, status))


def test_an_auto_approved_action_is_queued_then_marked_approved():
    store = FakeStore()
    queue = ApprovalQueue(store=store)
    queue.queue_action(action_type="config_edit", description="d", payload={},
                       permission_key="spec_search:x", tier="review", auto_approve=True)
    queue.queue_action(action_type="config_edit", description="d", payload={},
                       permission_key="spec_search:y", tier="review", auto_approve=False)
    assert [q["permission_key"] for q in store.queued] == ["spec_search:x", "spec_search:y"]
    assert "auto_approve" not in store.queued[0]
    assert store.statuses == [("a1", "approved")]


NOW = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)


class FakeTraces:
    def __init__(self, rows):
        self.rows = rows
        self.asked = []

    def list_traces(self, **filters):
        self.asked.append(filters)
        return self.rows


def test_a_day_without_turns_is_briefed_without_a_model_call():
    asked = []
    text = briefing(FakeTraces([]), word_budget=800, ask=asked.append, now=lambda: NOW)()
    assert asked == []
    assert "No engine turns" in text


def test_the_briefing_hands_the_days_turns_to_the_model():
    turns = FakeTraces([SimpleNamespace(started_at=NOW.timestamp(), outcome="failure",
                                        query="rebuild the cockpit layout")])
    prompts = []
    text = briefing(turns, word_budget=300, ask=lambda p: prompts.append(p) or "# Briefing\n\nok\n",
                    now=lambda: NOW)()
    assert text == "# Briefing\n\nok\n"
    assert turns.asked == [{"since": NOW.timestamp() - 86400, "limit": 50}]
    assert "[failure] 'rebuild the cockpit layout'" in prompts[0]
    assert "at most 300 words" in prompts[0]


def _answer(content):
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    sent = []

    def urlopen(request, timeout):
        sent.append(request)
        return Response(body)

    return urlopen, sent


def test_ask_model_asks_the_local_model_as_the_scheduler_without_thinking(monkeypatch):
    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, name: f"token-for-{name}")
    urlopen, sent = _answer("# Briefing\n")
    assert ask_model("hello", urlopen=urlopen) == "# Briefing"
    body = json.loads(sent[0].data)
    assert sent[0].full_url.endswith("/v1/chat/completions")
    assert sent[0].get_header("Authorization") == "Bearer token-for-scheduler"
    assert body["model"] == "local"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_an_escalated_ask_names_its_purpose_and_its_own_session(monkeypatch):
    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, name: "t")
    urlopen, sent = _answer("## State\n")
    ask_model("compress", urlopen=urlopen, escalate="wrap", session="dream-wrap-x")
    assert sent[0].get_header("X-pronis-escalate") == "wrap"
    assert sent[0].get_header("X-pronis-session") == "dream-wrap-x"
    urlopen, local = _answer("# Briefing\n")
    ask_model("brief", urlopen=urlopen)
    assert local[0].get_header("X-pronis-escalate") is None


def test_a_local_ask_from_a_scheduler_job_names_the_job_as_its_task(monkeypatch):
    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, name: "t")
    monkeypatch.setenv(dream_ports.RUNNER_JOB_ENV, "work-summary")
    urlopen, sent = _answer("ok\n")
    ask_model("summarise", urlopen=urlopen)
    assert sent[0].get_header("X-pronis-task") == "work-summary"
    assert sent[0].get_header("X-pronis-priority") == "background"
    monkeypatch.delenv(dream_ports.RUNNER_JOB_ENV)
    urlopen, sent = _answer("ok\n")
    ask_model("summarise", urlopen=urlopen)
    assert sent[0].get_header("X-pronis-task") is None
    assert sent[0].get_header("X-pronis-priority") is None


def test_an_empty_answer_is_a_failure_not_an_empty_briefing(monkeypatch):
    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, name: "t")
    urlopen, _ = _answer("")
    with pytest.raises(RuntimeError, match="nothing"):
        ask_model("hello", urlopen=urlopen)


def test_no_scheduler_token_is_refused_before_any_request(monkeypatch):
    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, name: None)
    urlopen, sent = _answer("x")
    with pytest.raises(RuntimeError, match="no scheduler token"):
        ask_model("hello", urlopen=urlopen)
    assert sent == []


PACKAGE = """Ready: 2 episode(s) of 2026-12-07.
Wrap token: {token}
Step: 2026-12-07 (2 episode(s)); {more} more step(s) after this one.
Memory limit: 26,000 characters.

The prompt is everything from the SYSTEM banner below to the end: run only that, in a FRESH context, with nothing else, and save the model's whole reply (the complete memory file) with the token above.

=== SYSTEM ===
rewrite the memory file
=== USER ===
the episodes"""
PROMPT = PACKAGE[PACKAGE.index("=== SYSTEM ==="):]


#: anneal 4.x refusing an over-limit save, as the engine's 502 reaches `context_call`.
REFUSED_TOO_LONG = (
    "answered 502: {\"detail\":\"anneal MCP tool 'save_continuity' failed: the memory file is"
    " 27,000 characters, over the 26,000 limit. Nothing was saved and the step is still open."
    " Run the same step again and append this to the user message:\\n\\n(Your previous output"
    " was too long. Write at most 18,000 characters this time.)\"}"
)
RETRY_LINE = "(Your previous output was too long. Write at most 18,000 characters this time.)"


class FakeEngine:
    """The engine's /v1/memory/wrap/* routes over `steps` pending days, recording what the adapter sent."""

    def __init__(self, *, steps=1, save_refusals=0, with_prompt=True):
        self.sent = []
        self._left = steps
        self._refusals = save_refusals
        self._with_prompt = with_prompt

    def __call__(self, path, body, timeout):
        self.sent.append((path, body))
        if path.endswith("/prepare"):
            if not self._left:
                return {"ready": False, "package": "No episodes since last wrap. Nothing to compress.",
                        "wrap_token": None}
            token = "t" * 31 + str(self._left)
            package = PACKAGE.format(token=token, more=self._left - 1)
            wrap = {"ready": True, "package": package, "wrap_token": token}
            if self._with_prompt:
                wrap |= {"prompt": PROMPT, "steps_after": self._left - 1}
            return wrap
        if path.endswith("/save"):
            if self._refusals:
                self._refusals -= 1
                raise RuntimeError(REFUSED_TOO_LONG)
            self._left -= 1
        return {"detail": "ok"}


@pytest.mark.parametrize("with_prompt", [True, False])
def test_a_wrap_is_compressed_by_the_wrap_purpose_and_saved_with_its_token(with_prompt):
    engine = FakeEngine(with_prompt=with_prompt)
    asked = []
    anneal = EngineAnneal(engine, ask=lambda prompt, **how: asked.append((prompt, how)) or "the memory file")
    wrap = land_wrap(anneal, timeout_s=5)
    assert (wrap.landed, wrap.degraded) == (True, False)
    token = "t" * 31 + "1"
    # The step's prompt as anneal wrote it: nothing before the banner, nothing appended.
    assert asked == [(PROMPT, {"timeout": 5, "escalate": "wrap", "session": "dream-wrap-" + token})]
    assert engine.sent[-1] == ("/v1/memory/wrap/save", {"text": "the memory file", "wrap_token": token})


def test_a_wrap_the_model_could_not_compress_is_cancelled_not_left_open():
    def timed_out(prompt, **_):
        raise TimeoutError("model too slow")

    engine = FakeEngine()
    wrap = land_wrap(EngineAnneal(engine, ask=timed_out), timeout_s=5)
    assert (wrap.landed, wrap.degraded) == (True, True)
    assert engine.sent[-1] == ("/v1/memory/wrap/cancel", {"wrap_token": "t" * 31 + "1"})


def test_a_save_refused_as_too_long_is_asked_again_with_anneals_retry_line():
    engine = FakeEngine(save_refusals=1)
    asked = []
    replies = iter(["x" * 27_000, "the shorter file"])
    anneal = EngineAnneal(engine, ask=lambda prompt, **how: asked.append((prompt, how)) or next(replies))
    wrap = land_wrap(anneal, timeout_s=5)
    assert (wrap.landed, wrap.degraded) == (True, False)
    token = "t" * 31 + "1"
    # A fresh scroll again: the retry is the step's prompt plus the line anneal named, nothing else.
    assert asked[1] == (
        f"{PROMPT}\n\n{RETRY_LINE}",
        {"timeout": 5, "escalate": "wrap", "session": f"dream-wrap-{token}-retry"},
    )
    assert engine.sent[-1] == ("/v1/memory/wrap/save", {"text": "the shorter file", "wrap_token": token})


def test_a_refused_save_is_cancelled_and_still_reported_as_a_failure():
    engine = FakeEngine(save_refusals=2)
    wrap = land_wrap(EngineAnneal(engine, ask=lambda prompt, **_: "too long"), timeout_s=5)
    assert wrap.landed is False and "over the 26,000 limit" in wrap.detail
    assert engine.sent[-1] == ("/v1/memory/wrap/cancel", {"wrap_token": "t" * 31 + "1"})


def test_nothing_to_wrap_opens_nothing_and_asks_no_model():
    engine = FakeEngine(steps=0)
    anneal = EngineAnneal(engine, ask=lambda *a, **k: pytest.fail("asked the model"))
    wrap = land_wrap(anneal, timeout_s=5)
    assert wrap.landed is False and "nothing to wrap" in wrap.detail
    assert [path for path, _ in engine.sent] == ["/v1/memory/wrap/prepare"]


def test_an_engine_refusal_carries_its_reason(monkeypatch):
    import urllib.error

    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {"scheduler": "s"})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, who: tokens.get(who))

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b"may not wrap"))

    with pytest.raises(RuntimeError, match="answered 403: may not wrap"):
        dream_ports.context_call("/v1/memory/wrap/prepare", {}, urlopen=refuse, base=dream_ports.ENGINE)


def _vault(root):
    return VaultNotes(root, today=lambda: "2026-09-15")


def test_a_note_carries_generated_frontmatter_and_its_new_folder_gets_a_folder_note(tmp_path):
    written = _vault(tmp_path).put_note("Briefings/dream-briefing.md", "# Briefing\n")
    assert written.read_text() == (
        "---\ngenerated-by: pronis dream-tick (local model)\ngenerated-at: 2026-09-15\n"
        "generated-confidence: 60\ntags: [llmwritten]\n---\n# Briefing\n"
    )
    folder_note = (tmp_path / "Briefings" / "Briefings.md").read_text()
    assert folder_note.startswith("---\ndescription: ") and "generated-by:" in folder_note
    assert "publish" not in written.read_text() + folder_note
    assert sorted(p.name for p in (tmp_path / "Briefings").iterdir()) == ["Briefings.md", "dream-briefing.md"]


def test_an_existing_folder_note_is_never_rewritten(tmp_path):
    (tmp_path / "Briefings").mkdir()
    (tmp_path / "Briefings" / "Briefings.md").write_text("the owner's own words")
    _vault(tmp_path).put_note("Briefings/dream-briefing.md", "x")
    assert (tmp_path / "Briefings" / "Briefings.md").read_text() == "the owner's own words"


def test_a_folder_is_never_created_under_an_existing_notes_name(tmp_path):
    (tmp_path / "Briefings.md").write_text("an existing note")
    with pytest.raises(ValueError, match="share its name"):
        _vault(tmp_path).put_note("Briefings/dream-briefing.md", "x")
    assert not (tmp_path / "Briefings").exists()


@pytest.mark.parametrize("path", ["../outside.md", "/etc/passwd.md", "Briefings/note.txt", "a/../../x.md"])
def test_a_path_outside_the_vault_or_not_a_note_is_refused(tmp_path, path):
    vault = tmp_path / "vault"
    vault.mkdir()
    with pytest.raises(ValueError, match="not a note inside"):
        _vault(vault).put_note(path, "x")
    assert [p for p in tmp_path.rglob("*") if p != vault] == []


def _wrap_job(tmp_path, engine, ask, max_steps=None):
    import dream_wrap

    toml = tmp_path / "dream.toml"
    toml.write_text("[operator.gates]\nwrap_timeout_s = 7.0\n" + (f"wrap_max_steps = {max_steps}\n" if max_steps else ""))
    return dream_wrap.main(["--dream-toml", str(toml)], anneal=EngineAnneal(engine, ask=ask))


def _saves(engine):
    return [path for path, _ in engine.sent if path.endswith(("/save", "/cancel"))]


@pytest.mark.parametrize("engine, ask, code", [
    (FakeEngine(), lambda prompt, **_: "the memory file", 0),
    (FakeEngine(steps=0), lambda prompt, **_: pytest.fail("asked the model"), 0),
    (FakeEngine(), lambda prompt, **_: (_ for _ in ()).throw(TimeoutError("slow")), 1),
    (FakeEngine(save_refusals=2), lambda prompt, **_: "too long", 1),
])
def test_the_hourly_wrap_job_fails_only_when_a_wrap_did_not_land_compressed(tmp_path, engine, ask, code):
    assert _wrap_job(tmp_path, engine, ask) == code


def test_two_pending_days_land_in_one_run(tmp_path):
    engine = FakeEngine(steps=2)
    assert _wrap_job(tmp_path, engine, lambda prompt, **_: "the memory file") == 0
    assert _saves(engine) == ["/v1/memory/wrap/save"] * 2
    assert engine.sent[-1][0] == "/v1/memory/wrap/prepare"  # asked again, heard nothing left


def test_the_cap_stops_a_run_and_leaves_the_rest_for_the_next(tmp_path):
    engine = FakeEngine(steps=3)
    assert _wrap_job(tmp_path, engine, lambda prompt, **_: "the memory file", max_steps=2) == 0
    assert _saves(engine) == ["/v1/memory/wrap/save"] * 2
    assert engine._left == 1


def test_an_empty_reply_cancels_its_step_and_ends_the_run(tmp_path):
    engine = FakeEngine(steps=2)
    assert _wrap_job(tmp_path, engine, lambda prompt, **_: "  ") == 1
    assert _saves(engine) == ["/v1/memory/wrap/cancel"]
    assert engine._left == 2


# --------------------------------------------------------------------------
# Harvest: candidate pages from the owner's sessions
# --------------------------------------------------------------------------


def _session(root, name, rows, mtime):
    path = root / "project" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    os.utime(path, (mtime, mtime))
    return path


CLAUDE_ROWS = [
    {"type": "user", "message": {"role": "user", "content": "why is the tab blank?<system-reminder>ignore me</system-reminder>"}},
    {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "private"},
        {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
    ]}},
    {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "secret listing"}]}},
    {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "omp moved to mise."}]}},
    {"type": "user", "isMeta": True, "message": {"role": "user", "content": "harness row"}},
    {"type": "assistant", "isSidechain": True, "message": {"role": "assistant", "content": [{"type": "text", "text": "subagent"}]}},
    {"type": "attachment"},
]
OMP_ROWS = [
    {"type": "session"},
    {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "bench the model"}]}},
    {"type": "custom", "customType": "tool_execution_start", "data": {"toolName": "bash"}},
    {"type": "message", "message": {"role": "assistant", "content": [{"type": "text", "text": "26x faster on Vulkan."}]}},
]


def test_a_transcript_keeps_what_was_said_and_drops_tools_thinking_and_harness_rows(tmp_path):
    claude = _session(tmp_path, "c", CLAUDE_ROWS, NOW.timestamp())
    omp = _session(tmp_path, "o", OMP_ROWS, NOW.timestamp())
    assert dream_ports.transcript_text(claude) == "user: why is the tab blank?\n\nassistant: omp moved to mise."
    assert dream_ports.transcript_text(omp) == "user: bench the model\n\nassistant: 26x faster on Vulkan."


def test_only_sessions_quiet_for_the_settle_time_and_newer_than_since_are_read(tmp_path):
    t = NOW.timestamp()
    old = _session(tmp_path, "old", OMP_ROWS, t - 7200)
    done = _session(tmp_path, "done", OMP_ROWS, t - 3600)
    _session(tmp_path, "live", OMP_ROWS, t - 60)
    assert dream_ports.finished_sessions([tmp_path, tmp_path / "missing"], t - 5000, t) == [done]
    assert dream_ports.finished_sessions([tmp_path], 0, t) == [old, done]


def test_harvest_reads_the_oldest_first_and_reports_sessions_that_taught_nothing(tmp_path):
    t = NOW.timestamp()
    first = _session(tmp_path, "a", OMP_ROWS, t - 9000)
    second = _session(tmp_path, "b", CLAUDE_ROWS, t - 8000)
    _session(tmp_path, "c", OMP_ROWS, t - 7000)
    answers = iter(["NONE", "## omp moved to mise\n\nThe bun copy is gone."])
    prompts = []
    run = dream_ports.harvest([tmp_path], max_sessions=2, now=lambda: NOW, min_chars=0,
                              ask=lambda p: prompts.append(p) or next(answers))
    read = run(0)
    assert read == [
        (str(first), t - 9000, ""),
        (str(second), t - 8000, "## omp moved to mise\n\nThe bun copy is gone."),
    ]
    assert "assistant: 26x faster on Vulkan." in prompts[0]
    assert "secret listing" not in prompts[1]


def test_harvest_stops_before_a_session_the_model_could_not_read(tmp_path):
    t = NOW.timestamp()
    first = _session(tmp_path, "a", OMP_ROWS, t - 9000)
    _session(tmp_path, "b", OMP_ROWS, t - 8000)
    answers = iter(["NONE"])

    def ask(prompt):
        return next(answers)  # StopIteration on the second: the model failed

    read = dream_ports.harvest([tmp_path], max_sessions=5, now=lambda: NOW, ask=ask, min_chars=0)(0)
    assert read == [(str(first), t - 9000, "")]  # the watermark stays before "b"


def test_a_long_session_is_read_in_chunks_and_every_chunk_is_kept(tmp_path):
    t = NOW.timestamp()
    rows = [{"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "x" * 50}]}}] * 6
    path = _session(tmp_path, "long", rows, t - 9000)
    answers = iter(["## first\n\nA.", "NONE", "## third\n\nC."])
    prompts = []
    read = dream_ports.harvest([tmp_path], max_sessions=1, now=lambda: NOW, chunk_chars=150, min_chars=0,
                               ask=lambda p: prompts.append(p) or next(answers))(0)
    assert len(prompts) == 3  # six 56-character turns, 150 characters a chunk
    assert read == [(str(path), t - 9000, "## first\n\nA.\n\n## third\n\nC.")]


def test_a_piece_keeps_at_most_max_findings_pages_and_the_prompt_says_so(tmp_path):
    """The laptop's 4B wrote 437 pages for one session; a count in the prompt alone
    does not hold it, so the pages past the limit are dropped here, with any chatter
    before the first page."""
    path = _session(tmp_path, "s", OMP_ROWS, NOW.timestamp() - 9000)
    answer = "Here are the findings:\n\n" + "\n\n".join(f"## f{i}\n\nBody {i}." for i in range(1, 8))
    prompts = []
    read = dream_ports.harvest([tmp_path], max_sessions=1, now=lambda: NOW, min_chars=0, max_findings=3,
                               ask=lambda p: prompts.append(p) or answer)(0)
    assert read == [(str(path), NOW.timestamp() - 9000, "## f1\n\nBody 1.\n\n## f2\n\nBody 2.\n\n## f3\n\nBody 3.")]
    assert "at most 3 facts" in prompts[0]


def test_a_probe_session_is_passed_without_a_model_call(tmp_path):
    path = _session(tmp_path, "probe", OMP_ROWS, NOW.timestamp() - 9000)
    read = dream_ports.harvest([tmp_path], max_sessions=1, now=lambda: NOW, ask=pytest.fail)(0)
    assert read == [(str(path), NOW.timestamp() - 9000, "")]  # the watermark still moves past it


def test_a_resumed_session_is_read_from_where_harvest_stopped(tmp_path):
    """A resumed 1,000,000-character session was read whole again each time it
    went quiet (2026-11-11). The new part alone is read, and a new part shorter
    than min_chars waits without moving the offset."""
    t = NOW.timestamp()
    turn = lambda text: {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
    path = _session(tmp_path, "s", [turn("a" * 50), turn("b" * 50)], t - 9000)
    whole = dream_ports.transcript_text(path)
    prompts = []
    read_to = {str(path): len(whole)}
    _session(tmp_path, "s", [turn("a" * 50), turn("b" * 50), turn("c" * 50)], t - 9000)
    run = dream_ports.harvest([tmp_path], max_sessions=1, now=lambda: NOW, min_chars=0,
                              ask=lambda p: prompts.append(p) or "NONE")
    run(0, read_to)
    assert len(prompts) == 1 and "c" * 50 in prompts[0] and "a" * 50 not in prompts[0]
    assert read_to[str(path)] == len(dream_ports.transcript_text(path))

    _session(tmp_path, "s", [turn("a" * 50), turn("b" * 50), turn("c" * 50), turn("ok")], t - 9000)
    before = dict(read_to)
    dream_ports.harvest([tmp_path], max_sessions=1, now=lambda: NOW, min_chars=100, ask=pytest.fail)(0, read_to)
    assert read_to == before  # "ok" alone is no model call, and waits for more


def test_harvest_with_no_sessions_allowed_reads_nothing(tmp_path):
    _session(tmp_path, "a", OMP_ROWS, NOW.timestamp() - 9000)
    assert dream_ports.harvest([tmp_path], max_sessions=0, now=lambda: NOW, ask=pytest.fail)(0) == []


def test_a_dream_job_asks_the_completion_tier_the_panel_picked(monkeypatch):
    """The Background panel's pick (`PRONIS_JOB_MODEL`) is a tier name; context routes on
    that tier's model. No pick keeps `local`; an agent tier names an omp slug context
    cannot route, so it is refused before any call."""
    monkeypatch.delenv(dream_ports.JOB_MODEL_ENV, raising=False)
    assert dream_ports.job_model() == "local"
    monkeypatch.setenv(dream_ports.JOB_MODEL_ENV, "ctx-any-local")
    assert dream_ports.job_model() == "any-local"
    monkeypatch.setenv(dream_ports.JOB_MODEL_ENV, "box/tiiny/Qwen/Qwen3.6-35B-A3B")
    assert dream_ports.job_model() == "box/tiiny/Qwen/Qwen3.6-35B-A3B"
    monkeypatch.setenv(dream_ports.JOB_MODEL_ENV, "any-local")
    with pytest.raises(ValueError, match="agent tier"):
        dream_ports.job_model()
    monkeypatch.setenv(dream_ports.JOB_MODEL_ENV, "no-such-tier")
    with pytest.raises(ValueError, match="no tier"):
        dream_ports.job_model()


def _word_embed(calls):
    """Stand-in embedder: one axis per word, so shared words make texts close."""
    vocab = {}

    def embed(texts):
        calls.append(list(texts))
        out = []
        for text in texts:
            words = re.findall(r"[a-z]+", text.lower())
            for w in words:
                vocab.setdefault(w, len(vocab))
            out.append([float(words.count(w)) for w in sorted(vocab, key=vocab.get)] + [0.0] * 64)
        width = max(len(v) for v in out)
        return [v + [0.0] * (width - len(v)) for v in out]

    return embed


def test_known_drops_a_finding_already_written_and_a_repeat_within_the_run(tmp_path):
    rules = tmp_path / "CLAUDE.md"
    rules.write_text("# Rules\n\n- never copy a live secret out of the file that holds it, not into a scratch file\n")
    calls = []
    embed = _word_embed(calls)  # one vocabulary, so cached vectors stay comparable
    known = dream_ports.Known(lambda: [rules], tmp_path / "known.sqlite3", embed=embed, score=0.75)
    assert known.covers("## never copy a live secret out of the file that holds it into a scratch file")
    fresh = "## the tiiny serves one request at a time in arrival order measured over twelve runs"
    assert not known.covers(fresh)
    assert known.covers(fresh)  # its repeat later in the same run
    assert len(calls[0]) == 1  # the one rule paragraph; the heading is too short to carry a fact

    calls.clear()
    again = dream_ports.Known(lambda: [rules], tmp_path / "known.sqlite3", embed=embed, score=0.75)
    assert not again.covers("## a different fact about bluetooth codecs and their bitrates measured today")
    assert calls[0] == ["## a different fact about bluetooth codecs and their bitrates measured today"]  # cached


def test_known_with_score_zero_keeps_everything_without_embedding(tmp_path):
    known = dream_ports.Known(lambda: pytest.fail("read"), tmp_path / "k.sqlite3", embed=pytest.fail, score=0)
    assert not known.covers("## anything")


def test_harvest_drops_the_findings_covered_says_are_already_written(tmp_path):
    path = _session(tmp_path, "s", OMP_ROWS, NOW.timestamp() - 9000)
    answer = "## old rule\n\nAlready in CLAUDE.md.\n\n## new fact\n\nNot written anywhere."
    read = dream_ports.harvest([tmp_path], max_sessions=1, now=lambda: NOW, min_chars=0, ask=lambda p: answer,
                               covered=lambda f, source: f.startswith("## old"))(0)
    assert read == [(str(path), NOW.timestamp() - 9000, "## new fact\n\nNot written anywhere.")]


def test_a_repeat_of_a_staged_candidate_is_dropped_and_counted_once_per_session(tmp_path):
    staged = tmp_path / "pages"
    staged.mkdir()
    (staged / "a.md").write_text(
        "<!-- source: /p/a.jsonl -->\n\n## the tiiny serves one request at a time in arrival order\n\nTwelve runs.\n"
    )
    known = dream_ports.Known(lambda: list(staged.glob("*.md")), tmp_path / "k.sqlite3", staged=staged,
                              embed=_word_embed([]), score=0.75)
    repeat = "## the tiiny serves one request at a time in arrival order\n\nTwelve runs."
    assert known.covers(repeat, "/p/b.jsonl")
    assert known.covers(repeat, "/p/b.jsonl")  # the same session again is no new sighting
    assert known.covers(repeat, "/p/a.jsonl")  # nor is the candidate's own session
    heading = "## the tiiny serves one request at a time in arrival order"
    assert known.seen_again() == {heading: {"a", "b"}}

    fresh = "## bluetooth aptx drops at forty percent volume on the fairbuds measured twice"
    assert not known.covers(fresh, "/p/c.jsonl")
    assert known.covers(fresh, "/p/d.jsonl")  # kept earlier this run, so counted too
    assert known.seen_again()[fresh] == {"c", "d"}


def test_mark_seen_adds_then_replaces_the_seen_line_and_staged_findings_reads_it_back():
    text = "<!-- source: /p/a.jsonl -->\n\n## fact one\n\nBody.\n\n## fact two\n\nOther.\n"
    once = dream_ports.mark_seen(text, "## fact one", {"a", "b"})
    twice = dream_ports.mark_seen(once, "## fact one", {"a", "b", "c"})
    assert twice == "<!-- source: /p/a.jsonl -->\n\n## fact one\n<!-- seen in 3 sessions: a, b, c -->\n\nBody.\n\n## fact two\n\nOther.\n"
    assert dream_ports.staged_findings(twice) == [
        ("## fact one", "## fact one\n\nBody.", {"a", "b", "c"}),  # the seen line is not part of the fact
        ("## fact two", "## fact two\n\nOther.", {"a"}),
    ]


def _cut_then(answers):
    """urlopen answering each of `answers` in turn: an (status, code, retry_after) cut or a content str."""
    import urllib.error

    ok, _ = _answer("done\n")
    calls = []

    def urlopen(request, timeout):
        calls.append(request)
        step = answers[min(len(calls), len(answers)) - 1]
        if isinstance(step, str):
            return ok(request, timeout)
        status, code, wait = step
        body = json.dumps({"error": {"message": "m", "type": "invalid_request_error", "code": code}})
        raise urllib.error.HTTPError(request.full_url, status, "x", {"Retry-After": wait}, io.BytesIO(body.encode()))

    return urlopen, calls


def _tokens(monkeypatch):
    monkeypatch.setattr(dream_ports, "read_tokens", lambda *a: {})
    monkeypatch.setattr(dream_ports, "token_for", lambda tokens, name: "t")


def test_a_cut_request_waits_retry_after_and_is_asked_again(monkeypatch):
    _tokens(monkeypatch)
    urlopen, calls = _cut_then([(503, "owner_first", "7"), "ok"])
    slept = []
    assert ask_model("hi", urlopen=urlopen, sleep=slept.append) == "done"
    assert slept == [7.0] and len(calls) == 2


def test_a_request_cut_every_time_raises_the_refusal_after_the_last_try(monkeypatch):
    _tokens(monkeypatch)
    urlopen, calls = _cut_then([(503, "owner_first", "7")])
    slept = []
    with pytest.raises(RuntimeError, match="answered 503: .*owner_first"):
        ask_model("hi", urlopen=urlopen, sleep=slept.append)
    assert len(calls) == dream_ports.CUT_TRIES and len(slept) == dream_ports.CUT_TRIES - 1


def test_a_503_that_is_not_a_cut_is_not_asked_again(monkeypatch):
    _tokens(monkeypatch)
    urlopen, calls = _cut_then([(503, "box_busy", "7"), "ok"])
    with pytest.raises(RuntimeError, match="answered 503"):
        ask_model("hi", urlopen=urlopen, sleep=lambda s: pytest.fail("slept"))
    assert len(calls) == 1


def _fails_then_answers(failures):
    """A urlopen that raises each of `failures` in turn (an exception, or an HTTP status), then answers."""
    import urllib.error

    ok, _ = _answer("done\n")
    calls = []

    def urlopen(request, timeout):
        calls.append(request)
        if len(calls) > len(failures):
            return ok(request, timeout)
        failure = failures[len(calls) - 1]
        if isinstance(failure, int):
            raise urllib.error.HTTPError(request.full_url, failure, "x", {}, io.BytesIO(b"{}"))
        raise failure

    return urlopen, calls


def test_a_background_call_waits_out_a_box_turn_before_its_own_timeout(monkeypatch):
    """surface's work-summary timed out three times in context's gate behind a coding lane's
    5 to 7 minute calls and their rests, each retry rejoining the back (2026-12-13)."""
    _tokens(monkeypatch)
    waited = []

    def urlopen(request, timeout):
        waited.append(timeout)
        raise TimeoutError("timed out")

    monkeypatch.setenv(dream_ports.RUNNER_JOB_ENV, "dream-tick")
    with pytest.raises(TimeoutError):
        ask_model("hi", urlopen=urlopen, timeout=60.0, sleep=lambda s: None)
    assert dream_ports.BOX_TURN_S >= 2 * (600 + 300)
    assert waited[0] == 60.0 + dream_ports.BOX_TURN_S
    monkeypatch.delenv(dream_ports.RUNNER_JOB_ENV)
    waited.clear()
    with pytest.raises(TimeoutError):
        ask_model("hi", urlopen=urlopen, timeout=60.0, sleep=lambda s: None)
    assert waited[0] == 60.0


@pytest.mark.parametrize("failure", [
    TimeoutError("timed out"), ConnectionRefusedError(111, "refused"), ConnectionResetError(),
    __import__("urllib.error").error.URLError(ConnectionRefusedError(111, "refused")), 500, 502, 504,
])
def test_a_call_that_hit_a_restart_or_a_timeout_is_asked_again_after_a_wait(monkeypatch, failure):
    """context restarted under morning-brief (500, then ConnectError) and the Tiiny's queue outran the
    read timeout; each failed a whole job that the next call would have served (2026-12-12)."""
    _tokens(monkeypatch)
    urlopen, calls = _fails_then_answers([failure])
    slept = []
    assert ask_model("hi", urlopen=urlopen, sleep=slept.append) == "done"
    assert len(calls) == 2 and slept == [dream_ports.TRANSIENT_WAITS_S[0]]


def test_a_call_that_fails_every_time_raises_after_the_last_try(monkeypatch):
    _tokens(monkeypatch)
    urlopen, calls = _fails_then_answers([TimeoutError("timed out")] * 9)
    slept = []
    with pytest.raises(TimeoutError):
        ask_model("hi", urlopen=urlopen, sleep=slept.append)
    assert len(calls) == dream_ports.TRANSIENT_TRIES and slept == list(dream_ports.TRANSIENT_WAITS_S)


@pytest.mark.parametrize("status", [400, 401, 422, 503])
def test_a_refusal_that_waiting_cannot_change_is_not_asked_again(monkeypatch, status):
    _tokens(monkeypatch)
    urlopen, calls = _fails_then_answers([status, status])
    with pytest.raises(RuntimeError, match=f"answered {status}"):
        ask_model("hi", urlopen=urlopen, sleep=lambda s: pytest.fail("slept"))
    assert len(calls) == 1


def test_the_briefing_note_goes_to_the_vault_the_box_configures(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_VAULT", str(tmp_path / "mine"))
    assert VaultNotes()._root == tmp_path / "mine"
