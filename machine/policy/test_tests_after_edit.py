"""The tests that run after each edit of a sandboxed agent (`tests_after_edit.js`), driven under omp's own runtime."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import bun_runtime

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(bun_runtime.RUNTIME is None, reason="needs bun, omp's own runtime")

#: Registers the real hook on a fake omp, then plays `events` through it.
DRIVER = """
const [hook, events, options] = process.argv.slice(2);
const handlers = {};
const module = await import(hook);
if (options) handlers.tool_result = module.testsAfterEdit(JSON.parse(options));
else module.default({ on: (name, handler) => { handlers[name] = handler; } });
const answers = [];
for (const event of JSON.parse(events)) answers.push((await handlers.tool_result?.(event)) ?? null);
console.log(JSON.stringify({ registered: Object.keys(handlers), answers }));
process.exit(0);
"""


def play(tmp_path: Path, events: list[dict], *, hook: str = "tests_after_edit.js", options: dict | None = None,
         env: dict | None = None) -> dict:
    driver = tmp_path / "driver.mjs"
    driver.write_text(DRIVER)
    argv = bun_runtime.argv(str(driver), str(HERE / hook), json.dumps(events), *([json.dumps(options)] if options else []))
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False, env=bun_runtime.env(env))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.splitlines()[-1])


def event(tool: str = "edit", *, error: bool = False) -> dict:
    return {"toolName": tool, "isError": error, "content": [{"type": "text", "text": "done"}]}


def options(tmp_path: Path, script: str, **more) -> dict:
    tool = tmp_path / "tool.py"
    tool.write_text(script)
    return {"env": {"PRONIS_TESTS_AFTER_EDIT": "7"}, "command": [sys.executable, str(tool)], **more}


def test_an_edit_gets_the_tests_result_and_other_calls_do_not(tmp_path: Path) -> None:
    given = options(tmp_path, "import os, sys\nprint(*sys.argv[1:], float(os.environ['PRONIS_TESTS_SINCE']) > 1.7e9)")
    answers = play(tmp_path, [event(), event("write"), event("bash"), event(error=True)], options=given)["answers"]
    assert answers[0]["content"] == [{"type": "text", "text": "done"},
                                     {"type": "text", "text": "Tests this edit can affect: --limit 7 True"}]
    assert answers[1] is not None and answers[2:] == [None, None]


def test_each_run_is_about_what_was_written_since_the_one_before(tmp_path: Path) -> None:
    given = options(tmp_path, "import os, time\nprint(os.environ['PRONIS_TESTS_SINCE'])\ntime.sleep(0.05)")
    said = [float(a["content"][-1]["text"].split()[-1]) for a in play(tmp_path, [event()] * 3, options=given)["answers"]]
    assert said[0] <= said[1] and said[2] - said[1] >= 0.05


def test_the_same_failures_are_not_repeated(tmp_path: Path) -> None:
    given = options(tmp_path, "import time\nprint(f'E   assert 1 == 2\\n1 failed in {time.time() % 9:.2f}s')")
    answers = play(tmp_path, [event(), event()], options=given)["answers"]
    assert "assert 1 == 2" in answers[0]["content"][-1]["text"]
    assert answers[1]["content"][-1]["text"].endswith("the same failures as after your previous edit")


def test_a_test_that_hangs_is_stopped_with_what_it_started(tmp_path: Path) -> None:
    pid = tmp_path / "pid"
    for kill_ms in (1500, 10_000):  # A loaded computer can take longer than the first to start Python.
        given = options(tmp_path, f"import subprocess\np = subprocess.Popen(['sleep', '60'])\nopen({str(pid)!r}, 'w').write(str(p.pid))\np.wait()",
                        killMs=kill_ms)
        said = play(tmp_path, [event()], options=given)["answers"][0]["content"][-1]["text"]
        assert f"did not finish within {kill_ms / 1000:g} s" in said
        if pid.exists():
            break
    state = Path(f"/proc/{pid.read_text()}/stat")
    assert not state.exists() or state.read_text().rsplit(")", 1)[1].split()[0] == "Z"


def test_a_command_that_cannot_start_says_so(tmp_path: Path) -> None:
    given = {"env": {"PRONIS_TESTS_AFTER_EDIT": "7"}, "command": ["/none/python"]}
    assert "could not be started" in play(tmp_path, [event()], options=given)["answers"][0]["content"][-1]["text"]


def test_only_a_sandbox_that_sets_the_seconds_gets_it(tmp_path: Path) -> None:
    # An omp terminal carries the same hook file with no sandbox around it: code just written must not run there.
    assert play(tmp_path, [], hook="omp_hook.js", env={"PATH": "/usr/bin"})["registered"] == ["tool_call"]
    on = play(tmp_path, [], hook="omp_hook.js", env={"PATH": "/usr/bin", "PRONIS_TESTS_AFTER_EDIT": "5"})
    assert on["registered"] == ["tool_result", "tool_call"]
