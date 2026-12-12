"""The loop proven both ways on a fixture, and the mount set proven closed.

No real transcript is read and no model is called: the fixture is a synthetic
`.jsonl` plus a scratch git repo with two commits and a trivial gate, so the
whole pipeline runs offline. bwrap is asserted as argv only here — it does
nest inside a conductor task's own sandbox (RULES.md), and the live exec
proof against that argv lives in `test_sandbox_escape.py`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pytest

import reconstruct as reconstruct_mod
import run as bench_run
import sandbox
from candidate import (
    AiderCandidate,
    CandidateResult,
    HarnessCandidate,
    HarnessVariant,
    StubCandidate,
    parse_claude_result,
)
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
    assert not bench_run.score(copy, fixture["golden"], fixture["repo"])[0], "the gate must fail before the work"


def test_the_copy_holds_no_commit_after_the_start(fixture, tmp_path):
    # A full clone kept every branch: an agent ran `git log main` and read the fix it was graded on
    # (run O, 2026-11-27).
    copy = bench_run.checkout(fixture["repo"], fixture["start"], tmp_path / "copy")
    assert bench_run._git(copy, "rev-parse", "HEAD").stdout.strip() == fixture["start"]
    assert bench_run._git(copy, "cat-file", "-e", fixture["golden"], check=False).returncode != 0
    assert fixture["golden"] not in bench_run._git(copy, "log", "--all", "--format=%H").stdout


ROW_KEYS = {
    "schema", "grader", "model", "task_type", "repo", "turn_id", "resolved", "fidelity", "cost_usd", "turns",
    "wall_clock_s", "diff_files_touched", "diff_lines_changed", "file_overlap_precision",
    "file_overlap_recall", "tree_dirty", "gate_failing", "gate_tail", "candidate_tail", "ts", "started_at",
}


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
    assert row["schema"] == 2
    assert row["diff_files_touched"] == 1, "the golden patch touches exactly answer.txt"
    assert row["file_overlap_precision"] == 1.0
    assert row["file_overlap_recall"] == 1.0
    assert row["wall_clock_s"] >= 0
    # `ts` is written after grading; cells.py places the candidate's calls from `started_at`
    assert datetime.fromisoformat(row["started_at"]).replace(microsecond=0) <= datetime.fromisoformat(row["ts"])
    assert json.loads(results.read_text().splitlines()[-1]) == row


def test_a_bench_with_no_workdir_leaves_no_copy_behind(fixture, tmp_path, monkeypatch):
    # One ~400 MB clone left per row filled a 7.6 GB tmpfs /tmp mid-run.
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(bench_run.tempfile, "tempdir", str(scratch))
    patch = bench_run.golden_patch(fixture["repo"], fixture["start"], fixture["golden"])
    row = bench_run.bench(
        fixture["transcript"], fixture["repo"], StubCandidate(patch), results=tmp_path / "results.jsonl"
    )
    assert row["resolved"] is True
    assert list(scratch.iterdir()) == []


def test_a_candidate_that_rewrites_an_unrelated_file_still_resolves_but_scores_lower_precision(
    fixture, tmp_path, capsys
):
    """The case that proves file-overlap earns its place: two candidates both pass
    the gate, but the one that also rewrote something unrelated is worse and a bare
    `resolved` bool cannot tell them apart."""
    patch = bench_run.golden_patch(fixture["repo"], fixture["start"], fixture["golden"])

    @dataclass(frozen=True)
    class NoisyCandidate:
        patch: str
        name: str = "stub/noisy"

        def run(self, repo_copy, prompt):
            subprocess.run(
                ["git", "-C", str(repo_copy), "apply", "-"],
                input=self.patch, text=True, capture_output=True, check=True,
            )
            (repo_copy / "unrelated.txt").write_text("noise\n")
            return CandidateResult(cost_usd=0.0, turns=1)

    results = tmp_path / "results.jsonl"
    row = bench_run.bench(
        fixture["transcript"],
        fixture["repo"],
        NoisyCandidate(patch),
        results=results,
        workdir=tmp_path / "w-noisy",
    )
    with capsys.disabled():
        print(f"\nnoisy row: {json.dumps(row, sort_keys=True)}")
    assert row["resolved"] is True, "the gate only checks answer.txt, so the noise does not fail it"
    assert row["diff_files_touched"] == 2
    assert row["file_overlap_precision"] == 0.5, "half of what it touched was unrelated to the golden diff"
    assert row["file_overlap_recall"] == 1.0, "it still covered everything the golden diff needed"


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
    assert set(row) == ROW_KEYS
    assert row["diff_files_touched"] == 0
    assert row["file_overlap_precision"] is None, "nothing touched, so precision is undefined not zero"
    assert row["file_overlap_recall"] is None
    assert row["tree_dirty"] is False


def test_an_old_schema_row_is_still_parseable(tmp_path):
    """v1 rows (no `schema`, no observables) sit in the same file as v2 rows —
    a reader must not choke on either."""
    results = tmp_path / "results.jsonl"
    old_row = {
        "model": "stub/v1", "task_type": "code", "repo": "/tmp/x", "turn_id": "t0",
        "resolved": True, "fidelity": "exact", "cost_usd": 0.0, "turns": 1, "ts": "2026-01-01T00:00:00+00:00",
    }
    results.write_text(json.dumps(old_row, sort_keys=True) + "\n")
    bench_run.append_row({"schema": 2, "model": "stub/v2"}, results)
    lines = [json.loads(line) for line in results.read_text().splitlines()]
    assert lines[0] == old_row and "schema" not in lines[0]
    assert lines[1]["schema"] == 2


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


def test_a_backup_older_than_the_start_commit_is_not_laid_on_it(tmp_path):
    """The backup is the file before an edit; once a commit holds that edit, laying the
    backup on the start state reverts committed work (seen live on hai-texting)."""
    history_root = tmp_path / "file-history"
    session_dir = history_root / "sess-hist"
    session_dir.mkdir(parents=True)
    (session_dir / "old@v1").write_text("ANSWER=before-the-commit\n")
    repo, start, turn = _history_turn(
        tmp_path, delta_records=[_delta("answer.txt", "old@v1", "2026-01-01T09:59:00Z")]
    )
    plan = reconstruct_turn(turn, repo, file_history_root=history_root)
    assert plan.overlay == {}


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


def test_a_session_started_above_the_repo_overlays_only_its_files_relative_to_it(tmp_path):
    """A session launched in hai-os that later cds into a sidecar tracks
    `texting/src/x.py`, relative to where it started, not to the turn's cwd;
    laid on the sidecar's copy unmapped it lands at `texting/texting/…`."""
    history_root = tmp_path / "file-history"
    session_dir = history_root / "sess-hist"
    session_dir.mkdir(parents=True)
    (session_dir / "a@v1").write_text("ANSWER=uncommitted\n")
    (session_dir / "b@v1").write_text("elsewhere\n")
    repo, start, turn = _history_turn(
        tmp_path,
        delta_records=[
            {"type": "system", "cwd": str(tmp_path)},
            _delta("repo/answer.txt", "a@v1", C1_TIME),
            _delta("other/x.txt", "b@v1", C1_TIME),
        ],
    )
    plan = reconstruct_turn(turn, repo, file_history_root=history_root)
    assert plan.overlay == {"answer.txt": b"ANSWER=uncommitted\n"}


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
    assert not any(a.startswith("PRONIS_BENCH_EGRESS") for a in argv)


def test_an_allowlist_opens_the_namespace_and_is_handed_to_the_child(tmp_path):
    argv = sandbox.bwrap_argv(["aider"], tmp_path, ["openrouter.ai", "pypi.org"])
    assert "--unshare-net" not in argv
    i = argv.index("PRONIS_BENCH_EGRESS_ALLOWLIST")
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


@pytest.mark.skipif(not __import__("shutil").which("bwrap"), reason="bwrap is not installed")
def test_an_agent_cannot_replace_a_worktrees_git_file(tmp_path):
    # Lane 25 (2026-12-09): inside the sandbox the worktree's `.git` file points at a git
    # directory that is not mounted, so Qwen deleted it and ran `git init`; the lane then
    # could neither commit the work nor remove the worktree, and the whole run was lost.
    pointer = "gitdir: /home/someone/repo/.git/worktrees/repo\n"
    (tmp_path / ".git").write_text(pointer)
    argv = sandbox.bwrap_argv(["sh", "-c", "rm -f .git; git init -q; echo done > work.txt"], tmp_path)
    subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert (tmp_path / ".git").is_file() and (tmp_path / ".git").read_text() == pointer
    assert (tmp_path / "work.txt").read_text() == "done\n", "the rest of the repo stays writable"


@pytest.mark.parametrize("denied", sandbox.DENIED)
def test_nothing_of_his_is_ever_mounted(tmp_path, denied):
    argv = sandbox.bwrap_argv(["true"], tmp_path)
    assert not any(str(Path.home() / denied) in a for a in argv)
    with pytest.raises(sandbox.SandboxRefused, match=denied.split("/")[-1]):
        sandbox.bwrap_argv(["true"], Path.home() / denied / "copy")


def test_the_configured_vaults_are_never_mounted(tmp_path, monkeypatch):
    """The vaults are the box's config (`vault_paths.denied`), read on every check: the private
    one from PRONIS_VAULT, the others from vaults.toml's `[vaults]` and `denied`."""
    vaults_file = tmp_path / "vaults.toml"
    vaults_file.write_text(f'denied = ["{tmp_path}/company"]\n[vaults]\nteam = "{tmp_path}/team"\n')
    monkeypatch.setenv("PRONIS_VAULTS_FILE", str(vaults_file))
    monkeypatch.setenv("PRONIS_VAULT", str(tmp_path / "mine"))
    for name in ("mine", "company", "team"):
        with pytest.raises(sandbox.SandboxRefused, match=name):
            sandbox.bwrap_argv(["true"], tmp_path / name / "copy")
    monkeypatch.setenv("PRONIS_VAULT", str(tmp_path / "moved"))
    with pytest.raises(sandbox.SandboxRefused, match="moved"):
        sandbox.bwrap_argv(["true"], tmp_path / "moved")
    sandbox.bwrap_argv(["true"], tmp_path / "mine")  # no longer the vault: read at call time


def test_an_ancestor_of_a_denied_root_is_refused_too(tmp_path, monkeypatch):
    """Containment runs both ways: mounting a path that CONTAINS a denied root
    would still expose that root at some depth once bound, so it is refused
    exactly like a path INSIDE one."""
    fake_home = tmp_path / "home"
    (fake_home / "Elsewhere" / "notes").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("PRONIS_VAULT", str(fake_home / "Elsewhere" / "notes"))
    with pytest.raises(sandbox.SandboxRefused, match="notes"):
        sandbox.bwrap_argv(["true"], fake_home / "Elsewhere")


def test_a_symlinked_denied_root_is_refused_by_its_real_target(tmp_path, monkeypatch):
    """A stow/chezmoi-style `~/.config -> ~/dotfiles/config` must not let the
    real target slip past DENIED just because its literal name differs."""
    fake_home = tmp_path / "home"
    real_target = fake_home / "dotfiles" / "config"
    real_target.mkdir(parents=True)
    (fake_home / ".config").symlink_to(real_target)
    monkeypatch.setenv("HOME", str(fake_home))
    with pytest.raises(sandbox.SandboxRefused, match="config"):
        sandbox.bwrap_argv(["true"], real_target)


def test_the_default_candidate_is_wired_but_unexercised():
    aider = AiderCandidate("deepseek/deepseek-v4-flash")
    assert aider.name == "openrouter/deepseek/deepseek-v4-flash"
    assert aider.argv("do it")[:4] == ["aider", "--model", aider.name, "--yes"]
    os.environ.pop("OPENROUTER_API_KEY", None)
    with pytest.raises(RuntimeError, match="unset"):
        aider.run(Path("/nonexistent"), "do it")


def test_harness_candidate_argv_mirrors_conductors_flags():
    """The other axis from AiderCandidate: model fixed, harness varied — argv
    asserted against a fake, exactly as AiderCandidate's is above; no test
    execs `claude`."""
    variant = HarnessVariant(
        name="bare", model="claude-sonnet-5", settings={"sandbox": {"enabled": True}}
    )
    harness = HarnessCandidate(variant, max_budget_usd=1.5)
    assert harness.name == "harness/bare@claude-sonnet-5"
    argv = harness.argv("fix the bug")
    assert argv[:3] == ["claude", "-p", "fix the bug"]
    assert argv[argv.index("--permission-mode") + 1] == "auto"
    assert argv[argv.index("--model") + 1] == "claude-sonnet-5"
    assert argv[argv.index("--output-format") + 1] == "json"
    assert argv[argv.index("--max-budget-usd") + 1] == "1.5"
    assert json.loads(argv[argv.index("--settings") + 1]) == {"sandbox": {"enabled": True}}


def test_harness_candidate_omits_settings_when_the_variant_names_none():
    variant = HarnessVariant(name="bare", model="claude-sonnet-5")
    argv = HarnessCandidate(variant).argv("do it")
    assert "--settings" not in argv


def test_a_variant_writes_claude_md_and_skills_into_the_copy_and_never_into_home(
    tmp_path, monkeypatch
):
    """The invariant the task names: everything a variant changes lands inside
    the repo copy — never `~/.claude`. `Path.home` is monkeypatched to an empty
    tmp dir so "the real path" for this test is one we control, and the
    assertion is that `write_into` never puts anything there."""
    fake_home = tmp_path / "fakehome"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    skill_src = tmp_path / "skill-src"
    skill_src.mkdir()
    (skill_src / "SKILL.md").write_text("do the thing")

    repo_copy = tmp_path / "copy"
    repo_copy.mkdir()
    variant = HarnessVariant(
        name="v1", model="claude-sonnet-5", claude_md="# variant rules", skills={"my-skill": skill_src}
    )
    variant.write_into(repo_copy)

    assert (repo_copy / "CLAUDE.md").read_text() == "# variant rules"
    assert (repo_copy / ".claude" / "skills" / "my-skill" / "SKILL.md").read_text() == "do the thing"
    assert not (fake_home / ".claude").exists(), "a variant must never write into ~/.claude"


@pytest.mark.parametrize("stdout", ["", "not json", '{"total_cost_usd": 0.4, "num_turns":'])
def test_a_budget_exhausted_or_killed_child_parses_without_raising(stdout):
    result = parse_claude_result(stdout)
    assert result == CandidateResult(cost_usd=0.0, turns=0, stdout=stdout)


def test_a_clean_child_reads_cost_and_turns_the_way_conductor_does():
    stdout = json.dumps({"total_cost_usd": 0.42, "num_turns": 7, "result": "done"})
    result = parse_claude_result(stdout)
    assert result.cost_usd == 0.42
    assert result.turns == 7
    assert result.stdout == stdout


# --- config_dir: a whole Claude Code profile, per-cell copy ------------------


def _fake_profile(root: Path) -> Path:
    """A profile whose rules are symlinks into a checkout, as install-profile.sh builds."""
    checkout = root / "checkout"
    checkout.mkdir()
    (checkout / "code.md").write_text("rule")
    profile = root / "prof"
    (profile / "rules").mkdir(parents=True)
    (profile / "rules" / "code.md").symlink_to(checkout / "code.md")
    (profile / "CLAUDE.md").write_text("PINEAPPLE")
    return profile


def _capture(monkeypatch):
    import candidate as cand

    seen = {}

    def fake(argv, repo, egress, *, env=None, rw_binds=(), timeout=None, **_):
        seen["argv"] = list(argv)
        (src, target), = rw_binds
        seen.update(env=dict(env), target=target, files=sorted(p.name for p in Path(src).iterdir()),
                    login=(Path(src) / ".credentials.json").read_text() if (Path(src) / ".credentials.json").exists() else None,
                    claude_md=(Path(src) / "CLAUDE.md").read_text() if (Path(src) / "CLAUDE.md").exists() else None,
                    rule_is_link=(Path(src) / "rules" / "code.md").is_symlink() if (Path(src) / "rules").exists() else None,
                    src=Path(src))
        return subprocess.CompletedProcess(argv, 0, "{}", "")

    monkeypatch.setattr(cand, "bwrap_run", fake)
    monkeypatch.setattr(cand.shutil, "which", lambda name: "/usr/bin/true")
    return seen


def test_profile_cell_gets_a_dereferenced_copy_at_the_profiles_own_path(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / ".credentials.json").write_text("LOGIN")
    (home / ".claude" / "CLAUDE.md").write_text("OWNER GLOBAL")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    profile = _fake_profile(tmp_path)
    seen = _capture(monkeypatch)

    harness = HarnessCandidate(HarnessVariant("p", "m", config_dir=profile))
    harness.run_in_sandbox(["claude"], tmp_path)

    assert seen["env"] == {"CLAUDE_CONFIG_DIR": str(profile)}
    assert seen["argv"][0] == "/opt/claude/claude"
    assert seen["target"] == str(profile)
    assert seen["claude_md"] == "PINEAPPLE"          # the profile's, not ~/.claude's
    assert seen["login"] == "LOGIN"
    assert seen["rule_is_link"] is False             # dereferenced: readable inside bwrap
    assert not seen["src"].exists(), "the credential copy must be deleted after the cell"
    assert not (profile / ".credentials.json").exists(), "the real profile is never written"


def test_bare_cell_holds_only_the_login_and_never_the_owners_global_config(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / ".credentials.json").write_text("LOGIN")
    (home / ".claude" / "CLAUDE.md").write_text("OWNER GLOBAL")
    (home / ".claude" / "settings.json").write_text("{}")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    seen = _capture(monkeypatch)

    HarnessCandidate(HarnessVariant("bare", "m")).run_in_sandbox(["claude"], tmp_path)

    assert seen["files"] == [".credentials.json"]
    assert seen["env"] == {"CLAUDE_CONFIG_DIR": "/cfg"}


def test_login_copy_is_0600_and_missing_login_refuses_without_an_api_key(tmp_path, monkeypatch):
    from candidate import prepare_config

    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / ".credentials.json").write_text("LOGIN")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    cfg, _ = prepare_config(HarnessVariant("bare", "m"), tmp_path / "cfg")
    assert (cfg / ".credentials.json").stat().st_mode & 0o777 == 0o600

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "nobody")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _capture(monkeypatch)
    with pytest.raises(RuntimeError, match="could not log in"):
        HarnessCandidate(HarnessVariant("bare", "m")).run_in_sandbox(["claude"], tmp_path)


def test_a_config_dir_over_a_denied_root_or_missing_is_refused(tmp_path, monkeypatch):
    from candidate import prepare_config
    from sandbox import SandboxRefused

    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    with pytest.raises(SandboxRefused):
        prepare_config(HarnessVariant("x", "m", config_dir=home / ".claude"), tmp_path / "c")
    with pytest.raises(FileNotFoundError):
        prepare_config(HarnessVariant("x", "m", config_dir=tmp_path / "nope"), tmp_path / "c")


def _mini_repo(tmp_path, *, gate: str, golden_tests: bool = True):
    """Start: `f()` returns 0. Golden: `f()` returns 1 and, if `golden_tests`, a
    test that fails at the start and passes at the golden commit."""
    repo = tmp_path / "mini"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    g = repo / ".conductor-check"
    g.write_text(gate)
    g.chmod(0o755)
    (repo / "calc.py").write_text("def f():\n    return 0\n")
    start = _commit(repo, "start", C1_TIME)
    (repo / "calc.py").write_text("def f():\n    return 1\n")
    if golden_tests:
        (repo / "test_calc.py").write_text("from calc import f\n\n\ndef test_f():\n    assert f() == 1\n")
    return repo, start, _commit(repo, "golden", C2_TIME)


def _copy(repo, start, tmp_path):
    return bench_run.checkout(repo, start, tmp_path / "copy")


def test_a_candidate_that_does_nothing_fails_fail_to_pass_even_when_the_gate_passes(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    assert bench_run.score(_copy(repo, start, tmp_path), golden, repo)[:2] == (False, "fail-to-pass")


def test_a_candidate_that_makes_the_golden_tests_pass_resolves(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    copy = _copy(repo, start, tmp_path)
    (copy / "calc.py").write_text("def f():\n    return 1\n")
    assert bench_run.score(copy, golden, repo)[:2] == (True, "fail-to-pass")


def test_a_regression_the_gate_catches_fails_even_with_the_golden_tests_green(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\n! test -f BROKEN\n")
    copy = _copy(repo, start, tmp_path)
    (copy / "calc.py").write_text("def f():\n    return 1\n")
    (copy / "BROKEN").write_text("x\n")
    assert bench_run.score(copy, golden, repo)[:2] == (False, "fail-to-pass")


def test_with_no_golden_test_file_the_grade_is_the_gate_alone(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\ngrep -q 'return 1' calc.py\n", golden_tests=False)
    copy = _copy(repo, start, tmp_path)
    assert bench_run.score(copy, golden, repo)[:2] == (False, "gate-only")
    (copy / "calc.py").write_text("def f():\n    return 1\n")
    assert bench_run.score(copy, golden, repo)[:2] == (True, "gate-only")


def test_the_row_records_which_grader_applied(fixture, tmp_path):
    row = bench_run.bench(
        fixture["transcript"], fixture["repo"], StubCandidate(), turn_id="turn-1", results=tmp_path / "r.jsonl"
    )
    assert row["grader"] == "gate-only"


def test_the_gate_finds_the_siblings_the_source_repo_sits_beside(tmp_path):
    """A sidecar's gate resolves `../EvolveJarvis`; a copy in a temp dir has no such
    sibling, and every candidate (the golden patch too) failed on it."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "dep").mkdir()
    (root / "dep" / "marker").write_text("x\n")
    repo, start, golden = _mini_repo(root, gate="#!/bin/sh\ntest -f ../dep/marker\n")
    copy = bench_run.checkout(repo, start, tmp_path / "work" / "copy")
    (copy / "calc.py").write_text("def f():\n    return 1\n")
    assert bench_run.score(copy, golden, repo)[:2] == (True, "fail-to-pass")


def test_the_golden_tests_import_the_candidates_code_not_the_sources(tmp_path):
    """The source's `.venv` holds the source installed editable, so its `src/` is on
    the path; the copy's `src/` must come first or the grade tests the owner's tree."""
    repo = tmp_path / "pkg"
    (repo / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    gate = repo / ".conductor-check"
    gate.write_text("#!/bin/sh\nexit 0\n")
    gate.chmod(0o755)
    (repo / "src" / "calc.py").write_text("def f():\n    return 0\n")
    start = _commit(repo, "start", C1_TIME)
    (repo / "src" / "calc.py").write_text("def f():\n    return 1\n")
    (repo / "test_calc.py").write_text("from calc import f\n\n\ndef test_f():\n    assert f() == 1\n")
    golden = _commit(repo, "golden", C2_TIME)
    # The source's tree is at golden, so its own src/ passes: only the copy's may count.
    venv_python = repo / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text(f'#!/bin/sh\nPYTHONPATH="$PYTHONPATH:{repo}/src" exec {sys.executable} "$@"\n')
    venv_python.chmod(0o755)
    copy = bench_run.checkout(repo, start, tmp_path / "work" / "copy")
    assert bench_run.score(copy, golden, repo)[:2] == (False, "fail-to-pass")


# A gate replayed at a past commit fails a test that reads today's box; the copy
# here fails `test_box` whatever the code, and `test_calc_gate` only when BROKEN.
_BOX_GATE = """#!/bin/sh
rc=0
echo 'FAILED t.py::test_box - reads the live box'; rc=1
if [ -f BROKEN ]; then echo 'FAILED t.py::test_calc_gate - broken'; rc=1; fi
exit $rc
"""


def _solved(copy):
    (copy / "calc.py").write_text("def f():\n    return 1\n")
    return copy


def test_the_golden_patch_records_the_tests_its_gate_fails_as_the_baseline(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_BOX_GATE)
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo, reference=True) == (True, "fail-to-pass", ["t.py::test_box"])


def test_a_test_failing_on_the_golden_patch_too_is_not_a_regression(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_BOX_GATE)
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo, baseline=["t.py::test_box"])[:2] == (True, "fail-to-pass")


def test_with_no_baseline_every_test_the_gate_fails_fails_the_grade(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_BOX_GATE)
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo)[:2] == (False, "fail-to-pass")


def test_a_test_the_golden_patch_passes_and_the_candidate_breaks_is_a_regression(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_BOX_GATE)
    copy = _solved(_copy(repo, start, tmp_path))
    (copy / "BROKEN").write_text("x\n")
    assert bench_run.score(copy, golden, repo, baseline=["t.py::test_box"]) == (
        False, "fail-to-pass", ["t.py::test_box", "t.py::test_calc_gate"],
    )


def test_a_gate_failing_on_no_named_test_fails_even_the_golden_patch(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\necho 'ruff: 1 error'\nexit 1\n")
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo, reference=True) == (False, "fail-to-pass", None)


def _legs_gate(python_fails: bool) -> str:
    """hai-surface's shape: legs run at once, the closing line names every failed
    one. Its cockpit leg always fails under that load and passes alone unless
    BROKEN_UI; its python leg fails `test_box`, which reads the live box."""
    python = "echo 'FAILED t.py::test_box - reads the live box'; echo 'FAIL: python (rc=1)'\n"
    return f"""#!/bin/sh
if [ "$1" = cockpit ]; then
  if [ -f BROKEN_UI ]; then echo 'FAIL: cockpit (rc=1)'; echo 'FAIL: cockpit'; exit 1; fi
  echo 'PARTIAL OK: ./cockpit/check.sh'; exit 0
fi
echo '--- running at once: cockpit python'
{python if python_fails else ""}echo 'FAIL: cockpit (rc=1)'
echo 'FAIL: cockpit{" python" if python_fails else ""}'
exit 1
"""


def test_a_leg_that_fails_only_under_the_gates_load_does_not_fail_the_grade(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_legs_gate(python_fails=False))
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo, reference=True) == (True, "fail-to-pass", [])


def test_a_flaky_leg_stays_out_of_the_golden_patchs_baseline(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_legs_gate(python_fails=True))
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo, reference=True) == (True, "fail-to-pass", ["t.py::test_box"])


def test_a_leg_that_fails_alone_too_fails_the_grade_behind_a_baselined_test(tmp_path):
    """The python leg's baselined failure named a test, which hid the broken cockpit."""
    repo, start, golden = _mini_repo(tmp_path, gate=_legs_gate(python_fails=True))
    copy = _solved(_copy(repo, start, tmp_path))
    (copy / "BROKEN_UI").write_text("x\n")
    out: list[str] = []
    assert bench_run.score(copy, golden, repo, baseline=["t.py::test_box"], gate_output=out) == (
        False, "fail-to-pass", None,
    )
    assert "FAIL: cockpit" in out[-1]


def _readable(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def test_a_gate_that_hangs_is_killed_with_what_it_started_and_fails_the_grade(tmp_path, monkeypatch):
    """hai-surface's music check once deadlocked under the gate's load and held
    its gate for hours. The sleeper is a grandchild holding the gate's pipes."""
    monkeypatch.setattr(bench_run, "CHECK_TIMEOUT", 2)
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nsleep 601.37 &\nwait\n")
    copy = _solved(_copy(repo, start, tmp_path))
    out: list[str] = []
    began = time.monotonic()
    assert bench_run.score(copy, golden, repo, gate_output=out) == (False, "fail-to-pass", None)
    assert time.monotonic() - began < 30
    assert "killed: still running after 2 s" in out[-1]
    time.sleep(0.2)
    # The gate's pid namespace hides its pid from here, so the sleeper is found by its argv.
    alive = [p for p in Path("/proc").glob("[0-9]*/cmdline") if _readable(p).startswith(b"sleep\x00601.37")]
    assert not alive


def test_the_gate_sees_the_sources_ignored_state_but_not_its_venv(tmp_path):
    """hai-os's gate reads sidecars nested in it and a local SOUL.md, all gitignored."""
    repo, start, golden = _mini_repo(
        tmp_path, gate="#!/bin/sh\ntest -f nested/local.md && ! test -e .venv\n"
    )
    (repo / ".gitignore").write_text("nested/\n.venv/\n")
    (repo / "nested").mkdir()
    (repo / "nested" / "local.md").write_text("x\n")
    (repo / ".venv").mkdir()
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo)[:2] == (True, "fail-to-pass")


def test_the_copy_is_named_as_its_source(fixture, tmp_path):
    """hai-os's tests find the composition root by its directory name."""
    source = tmp_path / "src" / "hai-os"
    subprocess.run(["git", "clone", "-q", str(fixture["repo"]), str(source)], check=True, capture_output=True)
    bench_run.bench(fixture["transcript"], source, StubCandidate(), results=tmp_path / "r.jsonl", workdir=tmp_path / "w")
    assert (tmp_path / "w" / "hai-os").is_dir()


def test_removing_the_copy_leaves_the_linked_source_state_alone(fixture, tmp_path, monkeypatch):
    """The copy holds links into the live sidecars; its cleanup must unlink them, never follow."""
    repo = Path(fixture["repo"])
    (repo / ".gitignore").write_text("nested/\n")
    (repo / "nested").mkdir()
    (repo / "nested" / "local.md").write_text("x\n")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(bench_run.tempfile, "tempdir", str(scratch))
    bench_run.bench(fixture["transcript"], repo, StubCandidate(), results=tmp_path / "r.jsonl")
    assert list(scratch.iterdir()) == []
    assert (repo / "nested" / "local.md").read_text() == "x\n"


def test_a_path_only_the_sources_own_exclude_ignores_leaves_the_copy_clean(tmp_path):
    """`.claude` ignored by the source's `.git/info/exclude` turned up untracked in the
    copy, and hai-texting's dirty-tree check failed its golden patch on it."""
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\ntest -z \"$(git status --porcelain)\"\n")
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text(".claude\n")
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text("{}\n")
    copy = _solved(_copy(repo, start, tmp_path))
    assert bench_run.score(copy, golden, repo)[:2] == (True, "fail-to-pass")
    assert (copy / ".claude").is_symlink()


# ruff's full output format, as a sidecar gate prints it before pytest ever runs.
_RUFF_OUT = """E501 Line too long (108 > 100)
   --> window/keepcheck.py:224:101
    |
224 |         said = until(lambda: next((p for p in probes())))
    |

F401 [*] `http.server` imported but unused
  --> window/keepcheck.py:24:8
   |

E501 Line too long (106 > 100)
   --> window/keepcheck.py:230:101
    |

Found 3 errors.
"""


def test_each_ruff_finding_is_named_by_file_rule_and_occurrence():
    assert bench_run._failed_tests(_RUFF_OUT) == [
        "ruff window/keepcheck.py E501 #1",
        "ruff window/keepcheck.py E501 #2",
        "ruff window/keepcheck.py F401 #1",
    ]


def _ruff_gate(findings: int) -> str:
    out = "".join(f"E501 Line too long\\n  --> a.py:{n}:101\\n" for n in range(findings))
    extra = "E501 Line too long\\n  --> a.py:99:101\\n"
    return f"#!/bin/sh\nprintf '{out}'\n[ -f BROKEN ] && printf '{extra}'\nexit 1\n"


def test_lint_debt_the_golden_patch_carries_is_the_baseline_not_a_failure(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_ruff_gate(2))
    copy = _solved(_copy(repo, start, tmp_path))
    ruff = ["ruff a.py E501 #1", "ruff a.py E501 #2"]
    assert bench_run.score(copy, golden, repo, reference=True) == (True, "fail-to-pass", ruff)
    assert bench_run.score(copy, golden, repo, baseline=ruff)[:2] == (True, "fail-to-pass")


def test_one_more_finding_of_a_baselined_rule_is_a_regression(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate=_ruff_gate(2))
    copy = _solved(_copy(repo, start, tmp_path))
    baseline = bench_run.score(copy, golden, repo, reference=True)[2]
    (copy / "BROKEN").write_text("x\n")
    assert bench_run.score(copy, golden, repo, baseline=baseline)[:2] == (False, "fail-to-pass")


def _box_bound_golden_test(tmp_path):
    """A golden commit whose new test file also holds `test_box`, which fails on the
    golden patch too (it reads the box) and which the gate names."""
    gate = "#!/bin/sh\necho 'FAILED test_calc.py::test_box - reads the live box'\nexit 1\n"
    repo, start, _ = _mini_repo(tmp_path, gate=gate)
    with (repo / "test_calc.py").open("a") as f:
        f.write("\n\ndef test_box():\n    assert False\n")
    subprocess.run(["git", "-C", str(repo), "reset", "-q", "--soft", "HEAD~1"], check=True)
    return repo, start, _commit(repo, "golden", C2_TIME)


def test_a_golden_test_failing_on_the_golden_patch_too_is_not_fail_to_pass(tmp_path):
    repo, start, golden = _box_bound_golden_test(tmp_path)
    copy = _solved(_copy(repo, start, tmp_path))
    baseline = ["test_calc.py::test_box"]
    assert bench_run.score(copy, golden, repo, reference=True) == (True, "fail-to-pass", baseline)
    assert bench_run.score(copy, golden, repo, baseline=baseline)[:2] == (True, "fail-to-pass")


def test_the_golden_tests_left_after_the_baseline_still_grade_the_candidate(tmp_path):
    repo, start, golden = _box_bound_golden_test(tmp_path)
    copy = _copy(repo, start, tmp_path)
    assert bench_run.score(copy, golden, repo, baseline=["test_calc.py::test_box"])[:2] == (False, "fail-to-pass")


def _marking_gate(mark):
    """A gate that leaves `mark` behind when it runs and fails a dirty tree."""
    return f"#!/bin/sh\ntouch {mark}\n[ -z \"$(git status --porcelain)\" ] || {{ echo dirty; exit 1; }}\n"


def test_a_candidate_failing_the_golden_tests_never_waits_for_the_gate(tmp_path):
    mark = tmp_path / "gate-ran"
    repo, start, golden = _mini_repo(tmp_path, gate=_marking_gate(mark))
    assert bench_run.score(_copy(repo, start, tmp_path), golden, repo) == (False, "fail-to-pass", None)
    assert not mark.exists()


def test_golden_tests_run_first_leave_the_gate_a_clean_tree(tmp_path):
    mark = tmp_path / "copy" / ".git" / "gate-ran"  # inside the copy (the only writable mount), where status cannot see it
    repo, start, golden = _mini_repo(tmp_path, gate=_marking_gate(mark))
    assert bench_run.score(_solved(_copy(repo, start, tmp_path)), golden, repo) == (True, "fail-to-pass", [])
    assert mark.exists()


def test_a_repo_whose_gate_builds_a_venv_runs_the_gate_first(tmp_path):
    mark = tmp_path / "copy" / ".git" / "gate-ran"
    repo, start, golden = _mini_repo(tmp_path, gate=_marking_gate(mark))
    copy = _copy(repo, start, tmp_path)
    (copy / "pyproject.toml").write_text("[project]\nname = 'mini'\n")
    assert bench_run.score(copy, golden, repo)[:2] == (False, "fail-to-pass")
    assert mark.exists()


def test_a_failing_gate_leaves_its_output_tail_in_the_row(tmp_path):
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\necho 'ruff: 1 error'\nexit 1\n")
    out = []
    bench_run.score(_solved(_copy(repo, start, tmp_path)), golden, repo, reference=True, gate_output=out)
    assert out == ["ruff: 1 error\n"]


@pytest.mark.parametrize("builds_venv", [False, True])
def test_golden_tests_that_fail_leave_their_output_tail_in_the_row(tmp_path, builds_venv):
    # A live cell passed its gate and failed the golden tests with both tails empty.
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    copy = _copy(repo, start, tmp_path)
    if builds_venv:
        (copy / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    out = []
    assert not bench_run.score(copy, golden, repo, gate_output=out)[0]
    assert len(out) == 1 and "failed" in out[0], out


def test_the_golden_tests_are_put_back_so_a_clean_end_state_reads_clean(tmp_path):
    # The row's `tree_dirty` is read after `score`; the grader's own checkout made it always true.
    repo, start, golden = _mini_repo(tmp_path, gate="#!/bin/sh\nexit 0\n")
    for kwargs in ({"reference": True}, {}):
        copy = _solved(_copy(repo, start, tmp_path / str(len(kwargs))))
        assert bench_run.score(copy, golden, repo, **kwargs)[0]
        assert bench_run._git(copy, "status", "--porcelain").stdout == "", kwargs


def test_a_row_keeps_why_the_candidate_stopped(fixture, tmp_path):
    class Says:
        name = "stub/says"

        def run(self, repo_copy, prompt):
            return CandidateResult(cost_usd=0.0, turns=1, stdout="x" * 3000 + "task 1 rejected: judge said no")

    row = bench_run.bench(fixture["transcript"], fixture["repo"], Says(), results=tmp_path / "r.jsonl")
    assert row["candidate_tail"].endswith("task 1 rejected: judge said no")
    assert len(row["candidate_tail"]) == bench_run.GATE_TAIL
