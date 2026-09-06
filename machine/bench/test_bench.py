"""The loop proven both ways on a fixture, and the mount set proven closed.

No real transcript is read and no model is called: the fixture is a synthetic
`.jsonl` plus a scratch git repo with two commits and a trivial gate, so the
whole pipeline runs offline. bwrap is asserted as argv, never exec'd — it cannot
nest inside a conductor task's own sandbox.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

import reconstruct as reconstruct_mod
import run as bench_run
import sandbox
from candidate import AiderCandidate, StubCandidate
from reconstruct import reconstruct, reconstruct_turn, turns

C1_TIME = "2026-01-01T10:00:00+00:00"
TURN_TIME = "2026-01-01T11:00:00+00:00"
C2_TIME = "2026-01-01T12:00:00+00:00"
GATE = "#!/bin/sh\ngrep -q '^ANSWER=42$' answer.txt\n"


def _commit(repo: Path, message: str, when: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", message],
        check=True,
        capture_output=True,
        env=env,
    )
    out = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    )
    return out.stdout.strip()


@pytest.fixture
def fixture(tmp_path):
    """A repo whose gate fails at the start commit and passes at the golden one."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    gate = repo / ".conductor-check"
    gate.write_text(GATE)
    gate.chmod(0o755)
    (repo / "answer.txt").write_text("ANSWER=0\n")
    start = _commit(repo, "start", C1_TIME)
    (repo / "answer.txt").write_text("ANSWER=42\n")
    golden = _commit(repo, "the session's commit", C2_TIME)

    transcript = tmp_path / "session.jsonl"
    records = [
        # A tool result is also type:"user" — content blocks, not a prompt.
        {
            "type": "user",
            "uuid": "tool-result-1",
            "timestamp": TURN_TIME,
            "gitBranch": "main",
            "message": {"content": [{"type": "tool_result", "content": "ok"}]},
        },
        {
            "type": "user",
            "uuid": "turn-1",
            "timestamp": TURN_TIME,
            "cwd": str(repo),
            "gitBranch": "main",
            "sessionId": "sess-1",
            "message": {"content": "make the gate pass"},
        },
        {"type": "assistant", "uuid": "a-1", "message": {"content": [{"type": "text", "text": "ok"}]}},
    ]
    transcript.write_text("".join(json.dumps(r) + "\n" for r in records))
    return {"repo": repo, "transcript": transcript, "start": start, "golden": golden}


def test_only_a_string_content_user_record_is_a_prompt(fixture):
    found = turns(fixture["transcript"])
    assert [t.turn_id for t in found] == ["turn-1"]
    assert found[0].prompt == "make the gate pass"


def test_reconstruct_names_start_prompt_and_golden(fixture, capsys):
    plan = reconstruct(fixture["transcript"], fixture["repo"])
    with capsys.disabled():
        print(f"\nstart_sha={plan.start_sha}\nprompt={plan.prompt!r}\ngolden_commit={plan.golden_commit}")
    assert plan.start_sha == fixture["start"]
    assert plan.golden_commit == fixture["golden"]
    assert plan.prompt == "make the gate pass"


def test_the_start_state_is_the_state_before_the_turn(fixture, tmp_path):
    copy = bench_run.checkout(fixture["repo"], fixture["start"], tmp_path / "copy")
    assert (copy / "answer.txt").read_text() == "ANSWER=0\n"
    assert not bench_run.score(copy, fixture["golden"]), "the gate must fail before the work"


def test_the_golden_patch_resolves(fixture, tmp_path, capsys):
    patch = bench_run.golden_patch(fixture["repo"], fixture["start"], fixture["golden"])
    results = tmp_path / "results.jsonl"
    row = bench_run.bench(
        fixture["transcript"],
        fixture["repo"],
        StubCandidate(patch, name="stub/golden"),
        results=results,
        workdir=tmp_path / "w1",
    )
    with capsys.disabled():
        print(f"\nresolved row: {json.dumps(row, sort_keys=True)}")
    assert row["resolved"] is True
    assert row["turn_id"] == "turn-1" and row["model"] == "stub/golden"
    assert json.loads(results.read_text().splitlines()[-1]) == row


def test_a_candidate_that_changes_nothing_does_not_resolve(fixture, tmp_path, capsys):
    results = tmp_path / "results.jsonl"
    row = bench_run.bench(
        fixture["transcript"],
        fixture["repo"],
        StubCandidate("", name="stub/noop"),
        results=results,
        workdir=tmp_path / "w2",
    )
    with capsys.disabled():
        print(f"unresolved row: {json.dumps(row, sort_keys=True)}")
    assert row["resolved"] is False
    assert row["fidelity"] == "sha-only", "the fixture transcript carries no file-history records"
    assert set(row) == {
        "model", "task_type", "repo", "turn_id", "resolved", "fidelity", "cost_usd", "turns", "ts",
    }


def _history_turn(tmp_path, *, delta_records=None, session_id="sess-hist", turn_time=TURN_TIME):
    """A repo at one commit plus a transcript whose sole turn carries `delta_records`."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    (repo / "answer.txt").write_text("ANSWER=0\n")
    start = _commit(repo, "start", C1_TIME)

    transcript = tmp_path / "session.jsonl"
    records = list(delta_records or []) + [
        {
            "type": "user",
            "uuid": "turn-1",
            "timestamp": turn_time,
            "cwd": str(repo),
            "gitBranch": "main",
            "sessionId": session_id,
            "message": {"content": "finish the edit"},
        },
    ]
    transcript.write_text("".join(json.dumps(r) + "\n" for r in records))
    turn = turns(transcript)[0]
    return repo, start, turn


def _delta(tracking_path, backup_file, when):
    return {
        "type": "file-history-delta",
        "messageId": "m1",
        "snapshotMessageId": "m0",
        "trackingPath": tracking_path,
        "backup": {"backupFileName": backup_file, "version": 1, "backupTime": when, "realParentDir": "x"},
        "timestamp": when,
    }


def test_an_exact_overlay_recovers_uncommitted_state(tmp_path):
    history_root = tmp_path / "file-history"
    session_dir = history_root / "sess-hist"
    session_dir.mkdir(parents=True)
    (session_dir / "deadbeef@v1").write_text("ANSWER=uncommitted\n")

    repo, start, turn = _history_turn(
        tmp_path, delta_records=[_delta("answer.txt", "deadbeef@v1", C1_TIME)]
    )
    plan = reconstruct_turn(turn, repo, file_history_root=history_root)
    assert plan.fidelity == "exact"
    assert plan.overlay == {"answer.txt": b"ANSWER=uncommitted\n"}

    copy = bench_run.checkout(repo, plan.start_sha, tmp_path / "copy", plan.overlay)
    assert (copy / "answer.txt").read_text() == "ANSWER=uncommitted\n"


def test_a_missing_backup_file_degrades_to_partial_and_still_runs(tmp_path):
    history_root = tmp_path / "file-history"  # no session dir created — the backup is "gone"
    repo, start, turn = _history_turn(
        tmp_path, delta_records=[_delta("answer.txt", "gone@v1", C1_TIME)]
    )
    plan = reconstruct_turn(turn, repo, file_history_root=history_root)
    assert plan.fidelity == "partial"
    assert plan.overlay == {}
    copy = bench_run.checkout(repo, plan.start_sha, tmp_path / "copy", plan.overlay)
    assert (copy / "answer.txt").read_text() == "ANSWER=0\n", "falls back to the committed content"


def test_no_file_history_records_is_sha_only_and_unchanged(tmp_path):
    """The regression that matters: a transcript like every one before this change."""
    repo, start, turn = _history_turn(tmp_path, delta_records=[])
    plan = reconstruct_turn(turn, repo, file_history_root=tmp_path / "file-history")
    assert plan.fidelity == "sha-only"
    assert plan.overlay == {}
    copy = bench_run.checkout(repo, plan.start_sha, tmp_path / "copy", plan.overlay)
    assert (copy / "answer.txt").read_text() == "ANSWER=0\n"


@pytest.mark.parametrize("bad_path", ["../evil.txt", "a/../../evil.txt", "/etc/passwd"])
def test_a_traversal_or_absolute_tracking_path_is_refused(tmp_path, bad_path):
    with pytest.raises(ValueError):
        reconstruct_mod.safe_tracking_path(tmp_path, bad_path)


def test_checkout_refuses_to_write_a_traversal_overlay_outside_the_copy(fixture, tmp_path):
    with pytest.raises(ValueError):
        bench_run.checkout(fixture["repo"], fixture["start"], tmp_path / "copy3", {"../evil.txt": b"pwned"})
    assert not (tmp_path / "evil.txt").exists()


def test_no_network_unless_a_host_is_allowlisted(tmp_path):
    argv = sandbox.bwrap_argv(["true"], tmp_path)
    assert "--unshare-net" in argv
    assert not any(a.startswith("HAI_BENCH_EGRESS") for a in argv)


def test_an_allowlist_opens_the_namespace_and_is_handed_to_the_child(tmp_path):
    argv = sandbox.bwrap_argv(["aider"], tmp_path, ["openrouter.ai", "pypi.org"])
    assert "--unshare-net" not in argv
    i = argv.index("HAI_BENCH_EGRESS_ALLOWLIST")
    assert argv[i - 1] == "--setenv" and argv[i + 1] == "openrouter.ai,pypi.org"


def test_the_repo_copy_is_the_only_writable_mount(tmp_path):
    argv = sandbox.bwrap_argv(["true"], tmp_path)
    assert argv[argv.index("--bind") + 1 : argv.index("--bind") + 3] == [
        str(tmp_path.resolve()),
        sandbox.SANDBOX_ROOT,
    ]
    assert argv.count("--bind") == 1, "one writable bind, and it is the repo copy"
    for path in sandbox.RO_BIND:
        assert argv[argv.index(path) - 1] == "--ro-bind"
    assert argv[-2:] == ["--", "true"]


@pytest.mark.parametrize("denied", sandbox.DENIED)
def test_nothing_of_his_is_ever_mounted(tmp_path, denied):
    argv = sandbox.bwrap_argv(["true"], tmp_path)
    assert not any(str(Path.home() / denied) in a for a in argv)
    with pytest.raises(sandbox.SandboxRefused, match=denied.split("/")[-1]):
        sandbox.bwrap_argv(["true"], Path.home() / denied / "copy")


def test_the_default_candidate_is_wired_but_unexercised():
    aider = AiderCandidate("deepseek/deepseek-v4-flash")
    assert aider.name == "openrouter/deepseek/deepseek-v4-flash"
    assert aider.argv("do it")[:4] == ["aider", "--model", aider.name, "--yes"]
    os.environ.pop("OPENROUTER_API_KEY", None)
    with pytest.raises(RuntimeError, match="unset"):
        aider.run(Path("/nonexistent"), "do it")
