"""taskset.py proven against a synthetic transcript tree — no real transcript,
no real prompt text, one repo per rejection reason plus one gradeable turn."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import taskset

C1_TIME = "2026-01-01T10:00:00+00:00"
TURN_TIME = "2026-01-01T11:00:00+00:00"
C2_TIME = "2026-01-01T12:00:00+00:00"
BEFORE_ANY_COMMIT = "2025-01-01T00:00:00+00:00"
AFTER_ANY_COMMIT = "2027-01-01T00:00:00+00:00"
GATE = "#!/bin/sh\nexit 0\n"


def _commit(repo: Path, message: str, when: str, *, allow_empty: bool = False) -> str:
    env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    args = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", message]
    if allow_empty:
        args.append("--allow-empty")
    subprocess.run(args, check=True, capture_output=True, env=env)
    out = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    )
    return out.stdout.strip()


def _init_repo(path: Path, *, with_gate: bool = True) -> Path:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True, capture_output=True)
    if with_gate:
        gate = path / ".conductor-check"
        gate.write_text(GATE)
        gate.chmod(0o755)
    return path


def _turn_record(*, turn_id, cwd, timestamp, session_id, prompt="do the thing"):
    return {
        "type": "user",
        "uuid": turn_id,
        "timestamp": timestamp,
        "cwd": str(cwd),
        "gitBranch": "main",
        "sessionId": session_id,
        "message": {"content": prompt},
    }


def _write_transcript(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def test_a_synthetic_transcript_tree_yields_exactly_the_gradeable_turns(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    transcripts = tmp_path / "projects"

    # gradeable: gate present, a real commit before and after the turn.
    repo_ok = _init_repo(tmp_path / "repos" / "ok")
    (repo_ok / "README.md").write_text("x\n")
    _commit(repo_ok, "start", C1_TIME)
    (repo_ok / "app.py").write_text("print('hi')\n")
    golden_ok = _commit(repo_ok, "golden", C2_TIME)
    _write_transcript(
        transcripts / "ok" / "s1.jsonl",
        [_turn_record(turn_id="keep-1", cwd=repo_ok, timestamp=TURN_TIME, session_id="s1")],
    )

    # rejected: no .conductor-check.
    repo_no_gate = _init_repo(tmp_path / "repos" / "no_gate", with_gate=False)
    (repo_no_gate / "README.md").write_text("x\n")
    _commit(repo_no_gate, "start", C1_TIME)
    (repo_no_gate / "app.py").write_text("print('hi')\n")
    _commit(repo_no_gate, "golden", C2_TIME)
    _write_transcript(
        transcripts / "no_gate" / "s2.jsonl",
        [_turn_record(turn_id="rej-gate", cwd=repo_no_gate, timestamp=TURN_TIME, session_id="s2")],
    )

    # rejected: cwd never resolves to a repo.
    _write_transcript(
        transcripts / "no_repo" / "s3.jsonl",
        [
            _turn_record(
                turn_id="rej-repo", cwd=tmp_path / "nowhere", timestamp=TURN_TIME, session_id="s3"
            )
        ],
    )

    # rejected: turn predates the repo's first commit — no start commit.
    _write_transcript(
        transcripts / "ok" / "s4.jsonl",
        [
            _turn_record(
                turn_id="rej-start", cwd=repo_ok, timestamp=BEFORE_ANY_COMMIT, session_id="s4"
            )
        ],
    )

    # rejected: turn is after the last commit — no golden commit.
    _write_transcript(
        transcripts / "ok" / "s5.jsonl",
        [
            _turn_record(
                turn_id="rej-golden", cwd=repo_ok, timestamp=AFTER_ANY_COMMIT, session_id="s5"
            )
        ],
    )

    # rejected: golden commit exists but changes nothing.
    repo_empty = _init_repo(tmp_path / "repos" / "empty")
    (repo_empty / "README.md").write_text("x\n")
    _commit(repo_empty, "start", C1_TIME)
    _commit(repo_empty, "golden-empty", C2_TIME, allow_empty=True)
    _write_transcript(
        transcripts / "empty" / "s6.jsonl",
        [_turn_record(turn_id="rej-empty", cwd=repo_empty, timestamp=TURN_TIME, session_id="s6")],
    )

    # rejected: repo sits under a DENIED root.
    repo_denied = _init_repo(tmp_path / "home" / ".ssh" / "repo")
    (repo_denied / "README.md").write_text("x\n")
    _commit(repo_denied, "start", C1_TIME)
    (repo_denied / "id_rsa.txt").write_text("x\n")
    _commit(repo_denied, "golden", C2_TIME)
    _write_transcript(
        transcripts / "denied" / "s7.jsonl",
        [_turn_record(turn_id="rej-denied", cwd=repo_denied, timestamp=TURN_TIME, session_id="s7")],
    )

    result = taskset.build_taskset(transcripts)

    assert [row["turn_id"] for row in result["kept"]] == ["keep-1"]
    kept = result["kept"][0]
    assert kept["golden_commit"] == golden_ok
    assert kept["diff_files"] == 1
    assert kept["task_type"] == "code"
    assert kept["fidelity"] == "sha-only"

    assert result["rejected"] == {
        taskset.NO_GATE: 1,
        taskset.NO_REPO: 1,
        taskset.NO_START_COMMIT: 1,
        taskset.NO_GOLDEN_COMMIT: 1,
        taskset.EMPTY_DIFF: 1,
        taskset.DENIED_REPO: 1,
    }


def test_a_turn_whose_repo_has_no_gate_is_rejected_with_that_reason_named(tmp_path):
    repo = _init_repo(tmp_path / "repo", with_gate=False)
    (repo / "README.md").write_text("x\n")
    _commit(repo, "start", C1_TIME)
    (repo / "app.py").write_text("x\n")
    _commit(repo, "golden", C2_TIME)
    transcripts = tmp_path / "projects"
    _write_transcript(
        transcripts / "p" / "s.jsonl",
        [_turn_record(turn_id="t1", cwd=repo, timestamp=TURN_TIME, session_id="s")],
    )
    result = taskset.build_taskset(transcripts)
    assert result["kept"] == []
    assert result["rejected"] == {taskset.NO_GATE: 1}


def test_a_turn_under_a_denied_path_is_rejected_with_that_reason_named(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    repo = _init_repo(tmp_path / "home" / ".aws" / "repo")
    (repo / "README.md").write_text("x\n")
    _commit(repo, "start", C1_TIME)
    (repo / "creds.txt").write_text("x\n")
    _commit(repo, "golden", C2_TIME)
    transcripts = tmp_path / "projects"
    _write_transcript(
        transcripts / "p" / "s.jsonl",
        [_turn_record(turn_id="t1", cwd=repo, timestamp=TURN_TIME, session_id="s")],
    )
    result = taskset.build_taskset(transcripts)
    assert result["kept"] == []
    assert result["rejected"] == {taskset.DENIED_REPO: 1}


def test_no_prompt_text_appears_anywhere_in_the_output(tmp_path):
    secret_prompt = "the actual private prompt text, never to be stored"
    repo = _init_repo(tmp_path / "repo")
    (repo / "README.md").write_text("x\n")
    _commit(repo, "start", C1_TIME)
    (repo / "app.py").write_text("x\n")
    _commit(repo, "golden", C2_TIME)
    transcripts = tmp_path / "projects"
    _write_transcript(
        transcripts / "p" / "s.jsonl",
        [
            _turn_record(
                turn_id="t1",
                cwd=repo,
                timestamp=TURN_TIME,
                session_id="s",
                prompt=secret_prompt,
            )
        ],
    )
    result = taskset.build_taskset(transcripts)
    assert result["kept"][0]["prompt_length"] == len(secret_prompt)
    dumped = json.dumps(result)
    assert secret_prompt not in dumped
    # distinctive words from the prompt itself — excluding "prompt", which also
    # names the stored fields (prompt_length, prompt_sha256) legitimately.
    for word in ("actual", "private", "never", "stored"):
        assert word not in dumped


def test_guess_task_type_from_changed_paths():
    assert taskset.guess_task_type(["tests/test_foo.py"]) == "test"
    assert taskset.guess_task_type(["README.md", "docs/guide.md"]) == "docs"
    assert taskset.guess_task_type(["pyproject.toml"]) == "config"
    assert taskset.guess_task_type(["src/app.py"]) == "code"
    assert taskset.guess_task_type([]) == "code"


def test_cli_writes_json_and_a_stderr_summary(tmp_path, capsys):
    repo = _init_repo(tmp_path / "repo")
    (repo / "README.md").write_text("x\n")
    _commit(repo, "start", C1_TIME)
    (repo / "app.py").write_text("x\n")
    _commit(repo, "golden", C2_TIME)
    transcripts = tmp_path / "projects"
    _write_transcript(
        transcripts / "p" / "s.jsonl",
        [_turn_record(turn_id="t1", cwd=repo, timestamp=TURN_TIME, session_id="s")],
    )
    out = tmp_path / "taskset.json"
    rc = taskset.main([str(transcripts), "--out", str(out)])
    assert rc == 0
    stored = json.loads(out.read_text())
    assert len(stored["kept"]) == 1
    captured = capsys.readouterr()
    assert "kept=1" in captured.err


def test_turns_sharing_a_golden_commit_keep_only_the_earliest(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "README.md").write_text("x\n")
    _commit(repo, "start", C1_TIME)
    (repo / "app.py").write_text("print('hi')\n")
    golden = _commit(repo, "golden", C2_TIME)
    times = ["2026-01-01T11:30:00+00:00", TURN_TIME, "2026-01-01T11:45:00+00:00"]
    # Out of order in the file: the earliest by timestamp wins, not the first read.
    _write_transcript(
        tmp_path / "projects" / "s.jsonl",
        [_turn_record(turn_id=f"t{i}", cwd=repo, timestamp=t, session_id="s") for i, t in enumerate(times)],
    )
    result = taskset.build_taskset(tmp_path / "projects")
    assert [r["turn_id"] for r in result["kept"]] == ["t1"]
    assert result["kept"][0]["golden_commit"] == golden
    assert result["rejected"] == {taskset.SAME_GOLDEN: 2}


def test_commits_that_changed_a_test_are_the_shared_tasks_newest_first(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "a.py").write_text("x = 0\n")
    _commit(repo, "root", C1_TIME)
    (repo / "a.py").write_text("x = 1\n")
    (repo / "test_a.py").write_text("def test_a(): pass\n")
    first = _commit(repo, "first", TURN_TIME)
    (repo / "a.py").write_text("x = 2\n")
    _commit(repo, "code only", C2_TIME)
    (repo / "test_a.py").write_text("def test_a(): assert 1\n")
    second = _commit(repo, "second", "2026-01-01T13:00:00+00:00")
    (repo / "test_a.py").write_text("def test_a(): assert 2\n")
    _commit(repo, "after the cut-off", AFTER_ANY_COMMIT)
    ungated = _init_repo(tmp_path / "ungated", with_gate=False)
    (ungated / "test_b.py").write_text("")
    _commit(ungated, "root", C1_TIME)
    (ungated / "test_b.py").write_text("def test_b(): pass\n")
    _commit(ungated, "tested", TURN_TIME)

    built = taskset.build_commit_taskset([repo, ungated], until="2026-06-01T00:00:00+00:00")
    assert [r["turn_id"] for r in built["kept"]] == [second, first]
    assert built["kept"][1]["start_sha"] != first and built["kept"][1]["golden_commit"] == first
    assert built["rejected"] == {"no_tests": 1, "no_start_commit": 1}
    assert {r["source"] for r in built["kept"]} == {"commit"}


def test_a_commit_prompt_keeps_the_ask_and_drops_how_it_was_done():
    from reconstruct import commit_prompt

    message = "fix(x): the thing breaks\n\nWhy it broke.\n\nRejected: another way.\n\nVerified: 3 passed.\n"
    assert commit_prompt(message) == "fix(x): the thing breaks\n\nWhy it broke."
    assert commit_prompt("fix(x): s\n\nRejected: y\n") == "fix(x): s"
    assert commit_prompt("fix(x): s\n\nCo-Authored-By: a <b>\n") == "fix(x): s"


def test_a_golden_test_is_a_file_pytest_collects():
    from reconstruct import is_golden_test

    assert [p for p in ["a/test_x.py", "x_test.py", "cockpit/selftest.py", "tests/conftest.py", "test_x.js"]
            if is_golden_test(p)] == ["a/test_x.py", "x_test.py"]
