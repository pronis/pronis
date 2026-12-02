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


def test_an_unknown_arm_is_refused_before_anything_runs(tmp_path):
    task = tmp_path / "task.md"
    task.write_text("x")
    with pytest.raises(SystemExit):
        greenfield.main(["--task", str(task), "--out", str(tmp_path / "out"), "--arms", "aider"])
    assert not (tmp_path / "out").exists()
