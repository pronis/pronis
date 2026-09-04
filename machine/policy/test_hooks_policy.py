"""OpenHuman policy seam (P1): layer precedence, strictest-wins, and the
timeout-is-deny rule — against real subprocesses, not mocks, since the
subprocess/stdio contract with Cursor-shaped hook scripts is the point."""

from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

from hooks_policy import (
    Action,
    Decision,
    LayerPaths,
    Verdict,
    evaluate,
    strictest,
)


def test_strictest_orders_deny_over_ask_over_allow() -> None:
    assert strictest([Verdict.ALLOW, Verdict.ASK, Verdict.DENY]) is Verdict.DENY
    assert strictest([Verdict.ALLOW, Verdict.ASK]) is Verdict.ASK
    assert strictest([Verdict.ALLOW]) is Verdict.ALLOW
    assert strictest([]) is Verdict.ALLOW


def _write_hook(path: Path, verdict: str) -> Path:
    """A tiny real hook script: read stdin, ignore it, answer `verdict`."""
    script = path
    script.write_text(
        textwrap.dedent(
            f"""\
            import sys, json
            json.loads(sys.stdin.read())
            print(json.dumps({{"permission": {verdict!r}}}))
            """
        )
    )
    return script


def _write_sleeper(path: Path) -> Path:
    path.write_text("import sys, time\nsys.stdin.read()\ntime.sleep(5)\n")
    return path


def _hooks_json(event: str, *commands: str, timeout: float | None = None) -> dict:
    entry: dict[str, object] = {}
    entries = []
    for command in commands:
        e = {"command": command}
        if timeout is not None:
            e["timeout"] = timeout
        entries.append(e)
    entry[event] = entries
    return {"version": 1, "hooks": entry}


def _hook_command(script: Path) -> str:
    return f"{sys.executable} {script}"


def test_layer_precedence_concatenates_system_owner_project(tmp_path: Path) -> None:
    system_hook = _write_hook(tmp_path / "system_hook.py", "allow")
    owner_hook = _write_hook(tmp_path / "owner_hook.py", "allow")
    project_hook = _write_hook(tmp_path / "project_hook.py", "allow")

    system = tmp_path / "system.json"
    owner = tmp_path / "owner.json"
    project = tmp_path / "project.json"
    system.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(system_hook))))
    owner.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(owner_hook))))
    project.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(project_hook))))

    layers = LayerPaths(system=system, owner=owner, project=project)
    action = Action(event="beforeShellExecution", payload={"command": "ls"})

    from hooks_policy import layered_specs

    specs = layered_specs(action, layers)
    assert [layer for layer, _ in specs] == ["system", "owner", "project"]


def test_layer_precedence_missing_layers_are_skipped(tmp_path: Path) -> None:
    owner_hook = _write_hook(tmp_path / "owner_hook.py", "ask")
    owner = tmp_path / "owner.json"
    owner.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(owner_hook))))

    layers = LayerPaths(system=tmp_path / "no-such-system.json", owner=owner, project=None)
    action = Action(event="beforeShellExecution", payload={"command": "ls"})

    decision = evaluate(action, layers)
    assert decision == Decision(Verdict.ASK, "owner", _hook_command(owner_hook), "")


def test_strictest_wins_deny_beats_ask_and_allow(tmp_path: Path) -> None:
    allow_hook = _write_hook(tmp_path / "allow.py", "allow")
    ask_hook = _write_hook(tmp_path / "ask.py", "ask")
    deny_hook = _write_hook(tmp_path / "deny.py", "deny")

    system = tmp_path / "system.json"
    owner = tmp_path / "owner.json"
    project = tmp_path / "project.json"
    system.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(allow_hook))))
    owner.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(ask_hook))))
    project.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(deny_hook))))

    layers = LayerPaths(system=system, owner=owner, project=project)
    action = Action(event="beforeShellExecution", payload={"command": "rm -rf /"})

    decision = evaluate(action, layers)
    assert decision.verdict is Verdict.DENY
    assert decision.layer == "project"


def test_strictest_wins_ask_beats_allow(tmp_path: Path) -> None:
    allow_hook = _write_hook(tmp_path / "allow.py", "allow")
    ask_hook = _write_hook(tmp_path / "ask.py", "ask")

    system = tmp_path / "system.json"
    owner = tmp_path / "owner.json"
    system.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(allow_hook))))
    owner.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(ask_hook))))

    layers = LayerPaths(system=system, owner=owner, project=None)
    action = Action(event="beforeShellExecution", payload={"command": "curl evil.example"})

    decision = evaluate(action, layers)
    assert decision.verdict is Verdict.ASK
    assert decision.layer == "owner"


def test_no_matching_hook_defaults_to_allow(tmp_path: Path) -> None:
    layers = LayerPaths(system=None, owner=None, project=None)
    action = Action(event="beforeShellExecution", payload={"command": "ls"})

    decision = evaluate(action, layers)
    assert decision == Decision(Verdict.ALLOW, None, None, "no hook matched")


def test_timeout_counts_as_deny(tmp_path: Path) -> None:
    sleeper = _write_sleeper(tmp_path / "sleeper.py")
    project = tmp_path / "project.json"
    project.write_text(
        json.dumps(_hooks_json("beforeShellExecution", _hook_command(sleeper), timeout=0.2))
    )

    layers = LayerPaths(system=None, owner=None, project=project)
    action = Action(event="beforeShellExecution", payload={"command": "ls"})

    decision = evaluate(action, layers)
    assert decision.verdict is Verdict.DENY
    assert decision.layer == "project"
    assert "timed out" in decision.message


def test_timeout_beats_a_concurrent_allow(tmp_path: Path) -> None:
    sleeper = _write_sleeper(tmp_path / "sleeper.py")
    allow_hook = _write_hook(tmp_path / "allow.py", "allow")

    system = tmp_path / "system.json"
    project = tmp_path / "project.json"
    system.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(allow_hook))))
    project.write_text(
        json.dumps(_hooks_json("beforeShellExecution", _hook_command(sleeper), timeout=0.2))
    )

    layers = LayerPaths(system=system, owner=None, project=project)
    action = Action(event="beforeShellExecution", payload={"command": "ls"})

    decision = evaluate(action, layers)
    assert decision.verdict is Verdict.DENY


def test_exit_code_2_is_deny_without_json(tmp_path: Path) -> None:
    script = tmp_path / "denier.py"
    script.write_text("import sys\nsys.stdin.read()\nsys.exit(2)\n")
    project = tmp_path / "project.json"
    project.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(script))))

    layers = LayerPaths(system=None, owner=None, project=project)
    action = Action(event="beforeShellExecution", payload={"command": "ls"})

    decision = evaluate(action, layers)
    assert decision.verdict is Verdict.DENY


def test_unparseable_output_is_ask_unless_fail_closed(tmp_path: Path) -> None:
    script = tmp_path / "broken.py"
    script.write_text("import sys\nsys.stdin.read()\nprint('not json')\n")
    project = tmp_path / "project.json"
    project.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(script))))

    layers = LayerPaths(system=None, owner=None, project=project)
    action = Action(event="beforeShellExecution", payload={"command": "ls"})

    decision = evaluate(action, layers)
    assert decision.verdict is Verdict.ASK


def test_matcher_filters_hooks_not_matching_the_command(tmp_path: Path) -> None:
    deny_hook = _write_hook(tmp_path / "deny.py", "deny")
    project = tmp_path / "project.json"
    data = _hooks_json("beforeShellExecution", _hook_command(deny_hook))
    data["hooks"]["beforeShellExecution"][0]["matcher"] = "rm *"
    project.write_text(json.dumps(data))

    layers = LayerPaths(system=None, owner=None, project=project)
    action = Action(event="beforeShellExecution", payload={"command": "ls -la"})

    decision = evaluate(action, layers)
    assert decision.verdict is Verdict.ALLOW


def test_cli_prints_verdict_and_deciding_layer(tmp_path: Path, capsys) -> None:
    deny_hook = _write_hook(tmp_path / "deny.py", "deny")
    project = tmp_path / "project.json"
    project.write_text(json.dumps(_hooks_json("beforeShellExecution", _hook_command(deny_hook))))

    from hooks_policy import main

    rc = main(
        [
            "--event",
            "beforeShellExecution",
            "--payload",
            json.dumps({"command": "rm -rf /"}),
            "--project",
            str(project),
        ]
    )
    out = capsys.readouterr().out
    assert rc == 2
    assert "deny" in out
    assert "project" in out
