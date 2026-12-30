"""The affected tests inside the coding lane's own sandbox: a real map, a real worktree, the real bwrap."""

from __future__ import annotations

import dataclasses
import http.server
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import affected
import coder
import pytest

FILES = {
    "background/coder.py": "",  # What tells the lane that this repository is its own, whose tests run with the engine's Python.
    "lib.py": "def twice(x):\n    return x * 2\n",
    "test_lib.py": "import lib\n\n\ndef test_twice():\n    assert lib.twice(2) == 4\n",
    "other.py": "def add(a, b):\n    return a + b\n",
    "test_other.py": "import other\n\n\ndef test_add():\n    assert other.add(1, 2) == 3\n",
    ".gitignore": "/engine/\n__pycache__/\n",
}
MAPPED = {"mapped": True, "after_edit_s": 10}


@pytest.fixture
def clone(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "clone"
    for name, text in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "one"]):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgsign=false", *args],
                       cwd=root, check=True)
    monkeypatch.delenv("PRONIS_TEST_MAP", raising=False)
    return root


def inside(worktree: Path, scratch: Path, *command: str, seconds: float = 0) -> str:
    """What `command` prints where an editing omp agent of the lane runs its own."""
    argv = coder.sandbox_argv("x", session_dir=scratch / "s", cwd=worktree, max_time_s=60, model=coder.MODEL,
                              profile_root=coder.sandbox_profile(scratch / "home"), tests_after_edit_s=seconds,
                              mounts=coder.test_mounts(worktree, scratch))
    done = subprocess.run([*argv[:argv.index("--")], "--", *command], capture_output=True, text=True, check=False, timeout=60)
    return done.stdout + done.stderr


@pytest.mark.skipif(not (shutil.which("bwrap") and shutil.which("strace")), reason="needs bwrap and strace")
@pytest.mark.skipif(not (coder.REPO / "engine" / ".venv").exists(), reason="needs the engine's environment")
def test_an_agent_in_the_lane_runs_only_the_tests_its_edit_can_affect(clone, tmp_path):
    path = affected.map_path(clone)
    python = str(coder.REPO / "engine" / ".venv" / "bin" / "python")
    assert affected.record(clone, python, path, say=pytest.fail)["recorded"] == 2
    work = coder.add_worktree(clone, tmp_path / "run").path
    scratch = [tmp_path / str(n) for n in range(4)]
    for folder in scratch:
        (folder / "s").mkdir(parents=True)
    command = ("python3", coder.SANDBOX_TESTS)
    said = inside(work, scratch[0], *command)
    assert said.startswith("No recorded test uses what changed (2 others use nothing that changed)"), said

    (work / "lib.py").write_text(FILES["lib.py"].replace("x * 2", "x * 30"))
    said = inside(work, scratch[1], *command)
    assert "FAILED test_lib.py::test_twice" in said and "test_add" not in said and "1 failed" in said, said
    assert "--all" not in said, "a small model would run it"

    assert inside(work, scratch[2], "sh", "-c", 'echo "$PRONIS_TESTS_AFTER_EDIT"', seconds=7).strip() == "7"
    assert "Read-only" in inside(work, scratch[3], "sh", "-c", f"echo x >> {coder.SANDBOX_TEST_MAP}")
    assert coder.git(work, "status", "--porcelain").split() == ["M", "lib.py"], "the engine's mount left nothing to commit"


def test_a_repository_without_a_map_gets_neither_the_promise_nor_the_run_after_an_edit(clone, tmp_path):
    assert coder.tests_told(clone, coder.load_catalogue())["mapped"] is False
    argv = coder.sandbox_argv("x", session_dir=tmp_path / "s", cwd=clone, max_time_s=60, model=coder.MODEL,
                              profile_root=coder.sandbox_profile(tmp_path / "home"), tests_after_edit_s=9)
    assert "PRONIS_TESTS_AFTER_EDIT" not in argv


def test_the_agent_is_told_the_command_that_fits_its_repository():
    said = coder.agent_context("omp", "during", None, "", tested=MAPPED)
    assert f"run `python3 {coder.SANDBOX_TESTS}` with no arguments" in said and "run by themselves" in said
    assert "run by themselves" not in coder.agent_context("omp", "during", None, "", tested={**MAPPED, "after_edit_s": 0})
    for other in (coder.agent_context("omp", "during", None, "", tested={**MAPPED, "mapped": False}),
                  coder.agent_context("omp", "during", None, ""), coder.agent_context("claude", "during", None, "", tested=MAPPED)):
        assert "<test files>" in other and "run by themselves" not in other
    after = coder.agent_context("omp", "after", ["make"], "", tested=MAPPED)
    assert "Do not run the tests" in after and "run by themselves" not in after


def test_the_run_after_an_edit_is_a_setting_on_by_default(tmp_path):
    shipped = coder.load_catalogue()
    assert shipped.edit_tests_s() == 10
    assert dataclasses.replace(shipped, tests="after").edit_tests_s() == 0, "no test output for an agent told not to run any"
    text = coder.TIERS.read_text() if hasattr(coder, "TIERS") else Path(coder.__file__).with_name("tiers.toml").read_text()
    path = tmp_path / "tiers.toml"
    path.write_text(text.replace("tests_after_edit_s = 10", "tests_after_edit_s = 0"))
    assert coder.load_catalogue(path).edit_tests_s() == 0
    path.write_text(text.replace("tests_after_edit_s = 10\n", ""))
    assert coder.load_catalogue(path).edit_tests_s() == 10, "a box with its own older tiers.toml"
    path.write_text(text.replace("tests_after_edit_s = 10", "tests_after_edit_s = 40"))
    with pytest.raises(coder.CoderError, match="tests_after_edit_s"):
        coder.load_catalogue(path)


def test_every_module_the_command_imports_is_mounted_with_it():
    given = {source.name for source, _ in coder.TEST_TOOL}
    assert given == {"run_tests.py", "affected.py", "affected_plugin.py"} and all(source.is_file() for source, _ in coder.TEST_TOOL)


class FakeModel(http.server.BaseHTTPRequestHandler):
    """A model that writes one file and stops, and a permission gate that allows it."""

    asked: list[dict]
    write: dict

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.path.endswith("/decide"):
            return self.answer(json.dumps({"decision": "allow", "class": "write", "reason": "a test"}).encode(), "application/json")
        self.asked.append(body)
        wrote = any(m["role"] == "tool" for m in body["messages"])
        delta = {"content": "Done."} if wrote or not body.get("tools") else {"tool_calls": [{
            "index": 0, "id": "call_1", "type": "function", "function": {"name": "write", "arguments": json.dumps(self.write)}}]}
        chunks = [{"delta": {"role": "assistant", **delta}, "finish_reason": None},
                  {"delta": {}, "finish_reason": "tool_calls" if "tool_calls" in delta else "stop"}]
        lines = [json.dumps({"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [{"index": 0, **c}]})
                 for c in chunks]
        return self.answer("".join(f"data: {line}\n\n" for line in [*lines, "[DONE]"]).encode(), "text/event-stream")

    def answer(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_) -> None:
        pass


@pytest.mark.skipif(not all(map(shutil.which, ("bwrap", "strace", "omp"))), reason="needs bwrap, strace and omp")
@pytest.mark.skipif(not (coder.REPO / "engine" / ".venv").exists(), reason="needs the engine's environment")
def test_the_model_reads_what_its_edit_broke_in_the_edits_own_result(clone, tmp_path, monkeypatch):
    python = str(coder.REPO / "engine" / ".venv" / "bin" / "python")
    affected.record(clone, python, affected.map_path(clone), say=pytest.fail)
    work = coder.add_worktree(clone, tmp_path / "run").path
    FakeModel.asked = []
    FakeModel.write = {"path": "lib.py", "content": FILES["lib.py"].replace("x * 2", "x * 30")}
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("PRONIS_POLICY_URL", url)
    monkeypatch.setenv("PRONIS_TOKEN", "a-test")
    real = coder.sandbox_profile

    def profile(*args, **kwargs) -> Path:
        root = real(*args, **kwargs)
        for models in root.rglob("models.yml"):
            models.write_text(re.sub(r"http://127\.0\.0\.1:\d+", url, models.read_text()))
        return root

    monkeypatch.setattr(coder, "sandbox_profile", profile)
    try:
        step = coder.run_step("break it", session_dir=tmp_path / "s", cwd=work, max_time_s=60, tests_after_edit_s=10)
    finally:
        server.shutdown()
        server.server_close()
    assert step.ok, step.text
    results = [json.dumps(m["content"]) for body in FakeModel.asked for m in body["messages"] if m["role"] == "tool"]
    assert results, "the model was never shown its edit's result"
    assert "Tests this edit can affect" in results[-1] and "test_twice" in results[-1] and "test_add" not in results[-1], results[-1]
