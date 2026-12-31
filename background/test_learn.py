"""The learning chain's driver (D.83): the two runs, the install and its proposal."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import learn  # noqa: E402
import proposals  # noqa: E402  (learn put machine/ on the path)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_PROPOSALS_DIR", str(tmp_path / "proposals"))
    monkeypatch.setenv("PRONIS_AGENT_SKILLS", str(tmp_path / "skills"))
    monkeypatch.setenv("PRONIS_LEARN_STATE", str(tmp_path / "learn"))


def fake_research(tmp_path: Path, monkeypatch, *, ask: dict, staged_name: str = "html-to-md") -> Path:
    staged = tmp_path / "skills" / "staged" / staged_name
    log = tmp_path / "research-calls.jsonl"
    script = tmp_path / "research"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys, pathlib\n"
        f"open({str(log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
        f"open({str(log) + '.env'!r}, 'a').write(os.environ.get('PRONIS_RESEARCH_CRITIC_ESCALATE', '-') + '\\n')\n"
        "if sys.argv[1] == 'ask':\n"
        f"    print(json.dumps({ask!r}))\n"
        "else:\n"
        f"    d = pathlib.Path({str(staged)!r}); d.mkdir(parents=True, exist_ok=True)\n"
        "    (d / 'SKILL.md').write_text('---\\nname: html-to-md\\n---\\nsteps\\n')\n"
        f"    print(json.dumps({{'name': {staged_name!r}, 'path': str(d / 'SKILL.md'), 'sources': ['https://docs.example/x']}}))\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PRONIS_RESEARCH_CLI", str(script))
    return log


def test_the_skill_run_researches_drafts_from_that_page_and_stages_it_as_pending(tmp_path, monkeypatch):
    log = fake_research(tmp_path, monkeypatch, ask={"slug": "html-to-markdown", "sources": [{"url": "u"}]})

    result = learn.skill_run("convert HTML to Markdown", "r1", 5, tmp_path / "run")

    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 2
    assert calls[0][0] == "ask" and "--critic" in calls[0]
    assert Path(f"{log}.env").read_text().split()[0] == "cheap", "the ranking is not left to the local model"
    assert calls[1][0] == "skill-draft"
    draft = dict(zip(calls[1][1::2], calls[1][2::2]))
    assert draft["--from-page"] == "html-to-markdown" and draft["--task"] == "convert HTML to Markdown"
    assert draft["--root"] == str(tmp_path / "run" / "draft") and draft["--escalate"] == "reason"
    installed = tmp_path / "skills" / "html-to-md"
    assert result["stage"] == "staged"
    assert not installed.exists(), "nothing is installed before the owner approves"
    assert not (tmp_path / "skills" / "staged" / "html-to-md").exists()
    (record,) = proposals.listing()
    assert (record["kind"], record["state"]) == ("skill", proposals.PENDING)

    proposals.approve(record["id"])

    assert (installed / "SKILL.md").read_text().endswith("steps\n")
    assert (installed / learn.DRAFTED_MARK).is_file(), "a drafted skill keeps its standing"


def test_a_draft_of_a_skill_already_in_the_library_leaves_it_alone_until_approved(tmp_path, monkeypatch):
    fake_research(tmp_path, monkeypatch, ask={"slug": "p"})
    old = tmp_path / "skills" / "html-to-md"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text("the owner's version\n")

    learn.skill_run("need", "r2", 3, tmp_path / "run")
    (record,) = proposals.listing()

    assert (old / "SKILL.md").read_text() == "the owner's version\n", "staging leaves the library alone"
    proposals.reject(record["id"])
    assert (old / "SKILL.md").read_text() == "the owner's version\n"


def test_a_research_run_that_names_no_page_stops_before_drafting(tmp_path, monkeypatch):
    log = fake_research(tmp_path, monkeypatch, ask={"answer": "nothing"})

    result = learn.skill_run("need", "r3", 3, tmp_path / "run")

    assert result["stage"] == "research" and "named no page" in result["error"]
    assert len(log.read_text().splitlines()) == 1
    assert proposals.listing() == []


def test_a_child_that_prints_no_json_is_reported_not_guessed(tmp_path):
    script = tmp_path / "noisy"
    script.write_text("#!/bin/sh\necho 'Traceback: boom' >&2\nexit 3\n")
    script.chmod(0o755)

    out = learn._json_run([str(script)], 10)

    assert "exited 3" in out["error"] and "boom" in out["error"]


def test_no_passing_repository_hands_the_lane_a_build_goal():
    step = learn.next_step("parse widgets", {"verdict": "none"})

    assert step["kind"] == "build" and "parse widgets" in step["goal"]
    assert learn.next_step("x", {"verdict": "adopt", "adopted": "a/b"}) == {"kind": "adopt", "repo": "a/b"}


def fake_memory(tmp_path: Path, monkeypatch, hits: list[dict]) -> None:
    """The memoryfield search answering `hits` for any query (coder runs it)."""
    import coder

    script = tmp_path / "pronis-memory"
    script.write_text(f"#!/usr/bin/env python3\nimport json\nprint(json.dumps({hits!r}))\n")
    script.chmod(0o755)
    monkeypatch.setattr(coder, "PRONIS_MEMORY", script)


WEB_TO_MARKDOWN = {"score": 0.788, "skill_name": "web-to-markdown", "title": "skill: web-to-markdown",
                   "source": "skill:research@kit:web-to-markdown", "id": "skill-web-to-markdown"}


def no_repo_run(monkeypatch) -> list:
    started: list = []
    monkeypatch.setattr(learn, "repo_run", lambda *a: started.append(a) or {"verdict": "none"})
    monkeypatch.setattr(learn, "next_step", lambda need, repos: {"kind": "build"})
    return started


def test_a_need_the_setup_already_covers_stops_and_names_what_exists(tmp_path, monkeypatch, capsys):
    log = fake_research(tmp_path, monkeypatch, ask={"slug": "p"})
    fake_memory(tmp_path, monkeypatch, [WEB_TO_MARKDOWN, {"score": 0.55, "skill_name": "remotion-maps"}])
    repos = no_repo_run(monkeypatch)

    assert learn.main(["--need", "convert an HTML page to Markdown in Python"]) == 0

    result = json.loads(capsys.readouterr().out)
    assert result["stage"] == "exists"
    assert result["found"] == [{"title": "skill: web-to-markdown", "where": WEB_TO_MARKDOWN["source"],
                                "score": 0.788}]
    assert not log.exists(), "nothing is researched for a need that is covered"
    assert repos == [] and proposals.listing() == []


def test_a_need_nothing_covers_drafts_as_before(tmp_path, monkeypatch, capsys):
    log = fake_research(tmp_path, monkeypatch, ask={"slug": "p"})
    fake_memory(tmp_path, monkeypatch, [{"score": 0.703, "skill_name": "ghost-scan-secrets", "title": "t"}])
    repos = no_repo_run(monkeypatch)

    learn.main(["--need", "design a PCB layout"])

    result = json.loads(capsys.readouterr().out)
    assert "stage" not in result and result["skill"]["stage"] == "staged"
    assert len(log.read_text().splitlines()) == 2 and len(repos) == 1


def test_the_bar_for_already_covered_is_a_setting(tmp_path, monkeypatch, capsys):
    fake_research(tmp_path, monkeypatch, ask={"slug": "p"})
    fake_memory(tmp_path, monkeypatch, [WEB_TO_MARKDOWN])
    no_repo_run(monkeypatch)
    monkeypatch.setenv("PRONIS_LEARN_EXISTS_SCORE", "0.9")

    learn.main(["--need", "convert HTML to Markdown"])

    assert json.loads(capsys.readouterr().out)["skill"]["stage"] == "staged"


def test_draft_anyway_skips_the_look(tmp_path, monkeypatch, capsys):
    fake_research(tmp_path, monkeypatch, ask={"slug": "p"})
    fake_memory(tmp_path, monkeypatch, [WEB_TO_MARKDOWN])
    no_repo_run(monkeypatch)

    learn.main(["--need", "convert HTML to Markdown", "--draft-anyway"])

    assert json.loads(capsys.readouterr().out)["skill"]["stage"] == "staged"


def test_a_memoryfield_that_cannot_answer_never_stops_the_run(tmp_path, monkeypatch, capsys):
    fake_research(tmp_path, monkeypatch, ask={"slug": "p"})
    no_repo_run(monkeypatch)  # conftest points coder.PRONIS_MEMORY at a path that does not exist

    learn.main(["--need", "convert HTML to Markdown"])

    result = json.loads(capsys.readouterr().out)
    assert result["skill"]["stage"] == "staged" and result["looked"] == {"available": False}
