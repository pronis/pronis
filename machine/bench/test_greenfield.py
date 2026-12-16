"""greenfield.py: every arm gets a fresh repo and the same prompt, a crash keeps the next arms, a rerun resumes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import greenfield
from candidate import CandidateResult


class Fake:
    def __init__(self, arm, seen):
        self.arm, self.seen = arm, seen

    def run(self, repo: Path, prompt: str) -> CandidateResult:
        self.seen.append((self.arm, repo, prompt))
        if self.arm == "pi":
            raise RuntimeError("harness fell over")
        (repo / "main.cpp").write_text("int main() {}\n")
        return CandidateResult(cost_usd=0.0, turns=1, stdout="exit 0\nbuilt it")


def test_each_arm_builds_in_its_own_repo_and_a_crash_spares_the_rest(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(greenfield, "candidate", lambda arm, tier: Fake(arm, seen))
    task = tmp_path / "task.md"
    task.write_text("Make a PBR demo.")
    out = tmp_path / "out"
    assert greenfield.main(["--task", str(task), "--out", str(out), "--arms", "omp,pi,qwen-code"]) == 0

    assert [arm for arm, _, _ in seen] == ["omp", "pi", "qwen-code"]
    assert len({repo for _, repo, _ in seen}) == 3
    prompts = {prompt for _, _, prompt in seen}
    assert len(prompts) == 1
    prompt = prompts.pop()
    assert prompt.startswith("Make a PBR demo.") and greenfield.ENVIRONMENT in prompt and "90 minutes" in prompt
    rows = {arm: json.loads((out / arm / "result.json").read_text()) for arm in ("omp", "pi", "qwen-code")}
    assert rows["omp"]["files"] == [".gitignore", "main.cpp"] and rows["omp"]["error"] == ""
    assert rows["pi"]["error"] == "RuntimeError: harness fell over"
    assert json.loads((out / "status.json").read_text())["running"] is None

    seen.clear()
    greenfield.main(["--task", str(task), "--out", str(out), "--arms", "omp,pi,qwen-code"])
    assert seen == []


def test_an_arm_cut_by_the_owner_taking_the_box_is_void_and_stops_the_run(tmp_path, monkeypatch):
    seen = []

    class Cut(Fake):
        def run(self, repo, prompt):
            seen.append((self.arm, repo, prompt))
            # qwen-code's real last words when hai-context's box lane cut it (2026-12-02).
            return CandidateResult(cost_usd=0.0, turns=1, stdout="exit 1\n[API Error: 503 service unavailable: "
                                   "the owner needs the box now; retry in a minute]")

    monkeypatch.setattr(greenfield, "candidate", lambda arm, tier: (Cut if arm == "qwen-code" else Fake)(arm, seen))
    task = tmp_path / "task.md"
    task.write_text("Make a PBR demo.")
    out = tmp_path / "out"
    args = ["--task", str(task), "--out", str(out), "--arms", "omp,qwen-code,little-coder"]
    assert greenfield.main(args) == greenfield.EXIT_VOID
    assert [arm for arm, _, _ in seen] == ["omp", "qwen-code"]
    assert not (out / "qwen-code").exists()
    (void,) = out.glob("qwen-code.void-*")
    assert json.loads((void / "result.json").read_text())["void"] == "the owner took the box"

    seen.clear()
    monkeypatch.setattr(greenfield, "candidate", lambda arm, tier: Fake(arm, seen))
    assert greenfield.main(args) == 0
    assert [arm for arm, _, _ in seen] == ["qwen-code", "little-coder"]


def test_an_unknown_arm_is_refused_before_anything_runs(tmp_path):
    task = tmp_path / "task.md"
    task.write_text("x")
    with pytest.raises(SystemExit):
        greenfield.main(["--task", str(task), "--out", str(tmp_path / "out"), "--arms", "aider"])
    assert not (tmp_path / "out").exists()


def test_a_claude_tier_runs_the_claude_arm_alone_told_where_micromamba_comes_from(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(greenfield, "candidate", lambda arm, tier: Fake(arm, seen))
    task = tmp_path / "task.md"
    task.write_text("Make a PBR demo.")
    run = ["--task", str(task), "--out", str(tmp_path / "out"), "--tier", "opus-greenfield"]
    with pytest.raises(SystemExit):
        greenfield.main([*run, "--arms", "omp"])
    with pytest.raises(SystemExit):
        greenfield.main(["--task", str(task), "--out", str(tmp_path / "out"), "--arms", "claude"])
    assert seen == []
    assert greenfield.main([*run, "--arms", "claude"]) == 0
    prompt = seen[0][2]
    assert "micromamba-linux-64" in prompt and "already on your PATH" not in prompt and "240 minutes" in prompt
    assert json.loads((tmp_path / "out/claude/result.json").read_text())["cost_usd"] == 0.0
