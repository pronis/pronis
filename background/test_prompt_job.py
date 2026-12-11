"""prompt_job.py against a fake tier: the framed prompt, the read-only default, the answer kept."""

from __future__ import annotations

from types import SimpleNamespace

import coder
import prompt_job


def _run(tmp_path, monkeypatch, *, edits: bool, text: str, ok: bool = True, runner: str = "claude",
         prompt: str = "Is the site up?"):
    seen = {}

    def fake_run_tier(tier, prompt, **kw):
        seen.update(tier=tier, prompt=prompt, **kw)
        return SimpleNamespace(text=text, ok=ok)

    monkeypatch.setattr(coder, "load_catalogue", lambda: SimpleNamespace(
        tier=lambda name: SimpleNamespace(name=name, runner=runner, model="local"), monitor=None))
    monkeypatch.setattr(coder, "run_tier", fake_run_tier)
    monkeypatch.setattr(prompt_job, "ANSWERS", tmp_path / "answers")
    monkeypatch.setattr(prompt_job, "SESSIONS", tmp_path / "sessions")
    report = tmp_path / "report.txt"
    monkeypatch.setenv("PRONIS_RUNNER_JOB", "check-site")
    monkeypatch.setenv("PRONIS_JOB_PROMPT", prompt)
    monkeypatch.setenv("PRONIS_JOB_MODEL", "haiku")
    monkeypatch.setenv("PRONIS_JOB_WORKDIR", str(tmp_path))
    monkeypatch.setenv("PRONIS_JOB_REPORT", str(report))
    if edits:
        monkeypatch.setenv("PRONIS_JOB_EDITS", "1")
    else:
        monkeypatch.delenv("PRONIS_JOB_EDITS", raising=False)
    return prompt_job.main(), seen, report


def test_a_prompt_job_runs_read_only_and_keeps_the_whole_answer(tmp_path, monkeypatch):
    code, seen, report = _run(tmp_path, monkeypatch, edits=False, text="x" * 1000)
    assert code == 0
    assert seen["tier"].name == "haiku" and seen["read_only"] is True and seen["cwd"] == tmp_path
    assert seen["prompt"].endswith("Is the site up?") and "unattended" in seen["prompt"]
    assert "not change them" in seen["prompt"]
    assert (tmp_path / "answers" / "check-site.md").read_text() == "x" * 1000 + "\n"
    notice = report.read_text()
    assert notice.startswith("x" * 400 + "…") and "check-site.md" in notice


def test_a_prompt_job_may_edit_only_when_asked_and_a_failed_run_fails(tmp_path, monkeypatch):
    code, seen, _ = _run(tmp_path, monkeypatch, edits=True, text="half", ok=False)
    assert seen["read_only"] is False and "change files" in seen["prompt"]
    assert code == 1


def test_a_read_only_ctx_prompt_gets_the_files_it_names_and_no_other(tmp_path, monkeypatch):
    """A ctx tier has no tools and a read-only ctx run inlines nothing itself (measured
    2026-11-15: the model answered that README.txt was empty)."""
    (tmp_path / "README.txt").write_text("the deploy script lives here\n")
    (tmp_path / "secret.txt").write_text("not named\n")
    code, seen, _ = _run(tmp_path, monkeypatch, edits=False, text="ok", runner="ctx",
                         prompt="Read README.txt and summarise it.")
    assert code == 0 and "the deploy script lives here" in seen["prompt"]
    assert "not named" not in seen["prompt"]
