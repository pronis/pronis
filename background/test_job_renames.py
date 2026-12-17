"""A renamed job keeps this box's settings, whichever way the runner is started."""

import tomllib
from pathlib import Path

import pytest

from background import job_renames, runner

BEFORE = """[jobs.dream-tick]
gates = ["afk"]

[jobs.chat-text]
enabled = true

[jobs.chat-text.env]
PRONIS_CHAT_TEXT_DAYS = "30"
"""
CARRIED = {"enabled": True, "env": {"PRONIS_MODEL_LOG_DAYS": "30"}}


def _overlay(tmp_path: Path, text: str) -> Path:
    overlay = tmp_path / "jobs.local.toml"
    overlay.write_text(text)
    overlay.chmod(0o600)
    return overlay


def _jobs(overlay: Path) -> dict:
    return tomllib.loads(overlay.read_text())["jobs"]


def test_settings_move_to_the_new_id_and_other_jobs_stay(tmp_path):
    overlay = _overlay(tmp_path, BEFORE)
    assert job_renames.carry_over(overlay) == [
        "this box's settings for chat-text now apply to its new name, trim-model-log"]
    assert _jobs(overlay) == {"dream-tick": {"gates": ["afk"]}, "trim-model-log": CARRIED}
    assert overlay.stat().st_mode & 0o777 == 0o600
    assert job_renames.carry_over(overlay) == []
    assert job_renames.carry_over(tmp_path / "absent.toml") == []


@pytest.mark.parametrize("new, expected", [
    ("[jobs.trim-model-log]\nenabled = true\n", CARRIED),
    ("[jobs.trim-model-log]\nenabled = false", {**CARRIED, "enabled": False}),
    ('[jobs.trim-model-log.env]\nPRONIS_MODEL_LOG_DAYS = "90"\n',
     {"enabled": True, "env": {"PRONIS_MODEL_LOG_DAYS": "90"}}),
])
def test_a_job_switched_under_its_new_name_first_still_gets_the_old_days(tmp_path, new, expected):
    for text in (BEFORE + "\n" + new, new + "\n\n" + BEFORE):
        overlay = _overlay(tmp_path, text)
        assert len(job_renames.carry_over(overlay)) == 1
        assert _jobs(overlay) == {"dream-tick": {"gates": ["afk"]}, "trim-model-log": expected}


def test_another_job_s_own_env_key_is_left_alone(tmp_path):
    overlay = _overlay(tmp_path, BEFORE + '\n[jobs.mine.env]\nPRONIS_CHAT_TEXT_DAYS = "1"\n')
    job_renames.carry_over(overlay)
    assert _jobs(overlay)["mine"] == {"env": {"PRONIS_CHAT_TEXT_DAYS": "1"}}


@pytest.mark.parametrize("text", [
    '[jobs.chat-text]\nenv = { PRONIS_CHAT_TEXT_DAYS = "30" }\n',
    '[jobs."chat-text"]\nenabled = true\n',
    "[jobs]\nchat-text.enabled = true\n",
])
@pytest.mark.parametrize("start", [[], ["--run", "trim-model-log"]])
def test_settings_it_cannot_move_stop_the_runner_before_any_job(tmp_path, monkeypatch, capsys, text, start):
    monkeypatch.setattr(runner, "load_jobs", lambda *a, **k: pytest.fail("a job was about to run"))
    overlay = _overlay(tmp_path, text)
    assert runner.main(["--manifest", str(tmp_path / "jobs.toml"), *start]) == 2
    assert "rename them by hand" in capsys.readouterr().err
    assert overlay.read_text() == text


@pytest.mark.parametrize("start", [[], ["--run", "trim-model-log"]])
def test_both_ways_to_start_the_runner_read_the_moved_settings(tmp_path, monkeypatch, start):
    overlay = _overlay(tmp_path, BEFORE)
    seen = []

    def loading(*args, **kwargs):
        seen.append(_jobs(overlay)["trim-model-log"])
        raise runner.JobManifestError("stop here")

    monkeypatch.setattr(runner, "load_jobs", loading)
    runner.main(["--manifest", str(tmp_path / "jobs.toml"), *start])
    assert seen == [CARRIED]


def test_every_renamed_job_names_a_job_the_manifest_ships():
    shipped = tomllib.loads(Path(runner.__file__).with_name("jobs.toml").read_text())["jobs"]
    assert job_renames.JOB_RENAMES
    for old, (new, env) in job_renames.JOB_RENAMES.items():
        assert new in shipped and old not in shipped
        assert set(env.values()) <= {shipped[new].get("count")}
