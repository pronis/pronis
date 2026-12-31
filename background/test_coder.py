"""The unattended coding lane, driven entirely against a fake omp.

Nothing here starts a process, reaches a model, or writes outside tmp_path. The
`runner` seam is what every case drives; `subprocess.run` is never called.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402


SESSION_ID = "01a09bc1-bdef-743f-90c8-21b3bea52c16"


def session_lines(
    session_id: str = SESSION_ID,
    *,
    turns: int = 2,
    exited: bool = True,
    said: str = "finished",
) -> str:
    """omp's own record shapes, copied from a real session file.

    Every field here is load-bearing and none of it is this test's invention: a
    message nests under ``message``, a tool call is a ``custom`` row of type
    ``tool_execution_start``, and the exit carries ``data.kind``. A fixture that
    guessed these passed against a parser that read none of them
    (`test_the_recorded_shapes_are_omps_own` is the fence)."""
    rows: list[dict] = [
        {"type": "title", "v": 1, "title": "a level"},
        {"type": "session", "version": 3, "id": session_id},
    ]
    for index in range(turns):
        rows.append(
            {
                "type": "message",
                "message": {
                    "role": "assistant",
                    "usage": {"cost": {"total": 0.5}},
                    "content": (
                        [{"type": "thinking", "thinking": "thought"}]
                        + ([{"type": "text", "text": said}] if said else [])
                    ),
                },
            }
        )
        rows.append(
            {
                "type": "custom",
                "customType": "tool_execution_start",
                "data": {"toolCallId": f"call-{index}", "toolName": "edit"},
            }
        )
    if exited:
        rows.append(
            {"type": "custom", "customType": "session_exit", "data": {"reason": "dispose", "kind": "normal"}}
        )
    return "\n".join(json.dumps(r) for r in rows) + "\n"


def host_side(argv: list[str], inside: str) -> Path:
    """The real directory a sandboxed path names.

    omp runs under bwrap, so the `--session-dir` in its argv is the mount point
    (`/sessions`), not a directory on this box. A fake that wrote there would be
    writing to a path the bind is standing in for — and on a box where `/` is
    read-only, would simply fail. The bind is in the same argv, so the fixture
    reads the mapping instead of assuming one.
    """
    for flag in ("--bind", "--ro-bind"):
        for i, arg in enumerate(argv):
            if arg == flag and i + 2 < len(argv) and argv[i + 2] == inside:
                return Path(argv[i + 1])
    return Path(inside)


def fake_omp(stdout: str = "done", returncode: int = 0, *, writes: str | None = None):
    """An omp that writes a session file where the real one would, then exits."""
    calls: list[list[str]] = []

    def runner(argv, **kwargs):
        calls.append(list(argv))
        session_dir = host_side(argv, argv[argv.index("--session-dir") + 1])
        session_dir.mkdir(parents=True, exist_ok=True)
        # The real omp says the same thing twice: its closing message is in the
        # transcript and its stdout. A fixture where they disagree would let a
        # test assert on the wrong one without noticing.
        body = session_lines(said=stdout) if writes is None else writes
        # A distinct name per call, the way omp's ISO+uuid7 naming gives.
        (session_dir / f"run-{len(calls)}.jsonl").write_text(body, encoding="utf-8")
        return subprocess.CompletedProcess(argv, returncode, stdout, "")

    runner.calls = calls  # type: ignore[attr-defined]
    return runner


# --- the gate cannot be dropped -------------------------------------------


def test_the_argv_carries_the_policy_hook(tmp_path: Path) -> None:
    # An unattended lane that quietly ran without --hook would be an ungoverned
    # coding agent that looks governed. This is the assertion that catches it.
    argv = coder.argv_for("do a thing", tmp_path, 60, tmp_path)
    assert any(a.startswith("--hook=") for a in argv), argv
    assert str(coder.HOOK) in " ".join(argv)


def test_the_executor_is_handed_no_subagent_web_or_todo_tool(tmp_path: Path) -> None:
    argv = coder.argv_for("do a thing", tmp_path, 60, tmp_path, binary="omp")
    tools = set(next(a for a in argv if a.startswith("--tools=")).removeprefix("--tools=").split(","))
    assert {"read", "edit", "write", "bash"} <= tools
    assert not {"task", "wait", "web_search", "todo"} & tools


def test_the_argv_is_print_mode_against_the_metered_profile(tmp_path: Path) -> None:
    argv = coder.argv_for("do a thing", tmp_path, 60, tmp_path)
    assert "-p" in argv
    # Text, never json: json mode streams each bash call's whole output again on every update, and
    # lane run 31's stdout reached 25.8 GB in four hours; read back whole, it held the run's memory
    # until earlyoom killed it (2026-12-12). The session file is the record either way.
    assert argv[argv.index("--mode") + 1] == "text"
    assert argv[argv.index("--profile") + 1] == coder.PROFILE
    # Routing is by model name, not base URL — the wrong name silently leaves
    # the proxy out of the loop.
    assert argv[argv.index("--model") + 1] == coder.MODEL


def test_the_lane_never_puts_the_bearer_secret_in_the_child_env() -> None:
    # The unit supplies PRONIS_TOKEN as a shell assignment in ExecStart. This
    # process must never read it out of the file itself.
    env = coder._env()
    assert "PRONIS_TOKEN" not in env or env["PRONIS_TOKEN"] == __import__("os").environ.get("PRONIS_TOKEN")
    assert env["OMP_SKIP_SETUP"] == "1"


# --- the sandbox cannot be dropped either ----------------------------------


def sandboxed(tmp_path: Path, **kwargs) -> list[str]:
    return coder.sandbox_argv(
        "do a thing",
        session_dir=tmp_path / "sessions",
        cwd=tmp_path,
        max_time_s=60,
        model=coder.MODEL,
        profile_root=coder.sandbox_profile(tmp_path / "home"),
        **kwargs,
    )


def test_a_level_runs_inside_bwrap_over_one_writable_repo(tmp_path: Path) -> None:
    """The gate decides whether a call is allowed; it never decided what the
    call could reach. This is the other half, and it is asserted on the argv
    that actually runs — `argv_for` alone stopped being that."""
    argv = sandboxed(tmp_path)
    assert argv[0] == "bwrap"
    assert argv[argv.index("--chdir") + 1] == coder.SANDBOX_ROOT
    assert ["--bind", str(tmp_path.resolve()), coder.SANDBOX_ROOT] == argv[
        argv.index("--chdir") - 3 : argv.index("--chdir")
    ]
    assert "--unshare-user" in argv


def test_a_web_level_gets_the_internet_and_keeps_its_bridge(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "pasta_problem", lambda: None)
    argv = sandboxed(tmp_path, web=True, bridge=(tmp_path, [18701]))
    assert argv[0] == "pasta" and "--unshare-net" not in argv
    assert "/bridge" in argv
    assert sandboxed(tmp_path)[0] == "bwrap"
    # An editing agent with the internet can search it, as the look step does; offline it cannot.
    assert f"--tools={coder.OMP_TOOLS},web_search" in argv
    assert f"--tools={coder.OMP_TOOLS}" in sandboxed(tmp_path)
    assert f"--tools={coder.OMP_READER_TOOLS}" in sandboxed(tmp_path, web=True, read_only=True)


def test_a_web_level_on_a_box_without_a_usable_pasta_is_refused(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "pasta_problem", lambda: "no pasta")
    with pytest.raises(coder.CoderError, match="no pasta"):
        sandboxed(tmp_path, web=True)


def test_a_read_only_level_gets_a_read_only_repo_and_no_tool_that_writes(tmp_path: Path) -> None:
    """Two fences for a planner or a judge on omp: the tool whitelist and the mount."""
    argv = sandboxed(tmp_path, read_only=True)
    assert ["--ro-bind", str(tmp_path.resolve()), coder.SANDBOX_ROOT] == argv[
        argv.index("--chdir") - 3 : argv.index("--chdir")
    ]
    assert f"--tools={coder.OMP_READER_TOOLS}" in argv
    assert not {"bash", "edit", "eval", "write"} & set(coder.OMP_READER_TOOLS.split(","))
    assert f"--tools={coder.OMP_TOOLS}" in sandboxed(tmp_path)


def test_only_an_editing_level_with_a_helper_gets_the_task_tool(tmp_path: Path) -> None:
    assert f"--tools={coder.OMP_TOOLS},task" in sandboxed(tmp_path, helper="hai/x/y")
    assert "task" not in coder.OMP_TOOLS.split(",")
    assert f"--tools={coder.OMP_READER_TOOLS}" in sandboxed(tmp_path, helper="hai/x/y", read_only=True)


def test_the_sandboxed_level_still_carries_the_gate(tmp_path: Path) -> None:
    argv = sandboxed(tmp_path)
    assert f"--hook={coder.SANDBOX_POLICY}/omp_hook.js" in argv
    # The hook imports pane_state.js from beside it, so the mount is the directory.
    assert ["--ro-bind", str(coder.HOOK.parent), coder.SANDBOX_POLICY] == argv[
        argv.index(coder.SANDBOX_POLICY) - 2 : argv.index(coder.SANDBOX_POLICY) + 1
    ]


def test_every_omp_level_follows_the_window_context_measures(tmp_path: Path) -> None:
    # The catalogue's any-local says 32768 for the laptop's model; on the Tiiny's 131072 a lane
    # agent compacted at 8 and 16 minutes into its first task, and the summary invented files.
    assert f"--hook={coder.SANDBOX_POLICY}/omp_window_hook.js" in sandboxed(tmp_path)
    argv = coder.argv_for("t", tmp_path, 60, tmp_path, binary="omp")
    assert f"--hook={coder.HOOK.parent / 'omp_window_hook.js'}" in argv
    assert (coder.HOOK.parent / "omp_window_hook.js").is_file()


def _bind(argv: list[str], target: str) -> list[str]:
    i = argv.index(target)
    return argv[i - 2 : i + 1]


def test_a_bun_script_omp_runs_under_bun_with_its_node_modules(tmp_path: Path) -> None:
    """`omp update` installs omp as a bun script; bound alone, every omp tier exited
    127 (2026-09-27). The script runs under bun, from the modules it imports."""
    modules = tmp_path / "global" / "node_modules"
    cli = modules / "@oh-my-pi" / "pi-coding-agent" / "dist" / "cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("#!/usr/bin/env bun\n")
    bun = tmp_path / "bun"
    bun.write_bytes(b"\x7fELF")

    head, binds = coder._omp_mounts(str(cli), str(bun))

    assert head == [coder.SANDBOX_BUN,
                    f"{coder.SANDBOX_OMP}/node_modules/@oh-my-pi/pi-coding-agent/dist/cli.js"]
    assert binds == ((str(bun), coder.SANDBOX_BUN),
                     (str(modules), f"{coder.SANDBOX_OMP}/node_modules"))


def test_a_compiled_omp_is_still_one_file(tmp_path: Path) -> None:
    binary = tmp_path / "omp"
    binary.write_bytes(b"\x7fELF")
    assert coder._omp_mounts(str(binary)) == ([coder.SANDBOX_OMP],
                                               ((str(binary), coder.SANDBOX_OMP),))


def test_a_mise_installed_omp_is_mounted_rather_than_its_shim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With omp from mise, the `omp` on PATH is a bash shim running `mise x`: every
    omp tier failed "a script outside any node_modules" (2026-09-25 to 11-03)."""
    shim = tmp_path / "bin" / "omp"
    shim.parent.mkdir()
    shim.write_text('#!/bin/bash\nexec mise x "github:can1357/oh-my-pi" -- omp "$@"\n')
    shim.chmod(0o755)
    binary = tmp_path / "mise" / "omp"
    binary.parent.mkdir()
    binary.write_bytes(b"\x7fELF")
    monkeypatch.setattr(coder, "OMP", tmp_path / "no-bun" / "omp")
    monkeypatch.setattr(coder, "MISE_OMP", binary)
    monkeypatch.setenv("PATH", str(shim.parent))
    assert coder._omp_mounts() == ([coder.SANDBOX_OMP], ((str(binary), coder.SANDBOX_OMP),))


def test_the_sandboxed_command_starts_with_what_the_mounts_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coder, "_omp_mounts", lambda: (
        [coder.SANDBOX_BUN, "/opt/omp/node_modules/x/cli.js"],
        ((str(tmp_path), coder.SANDBOX_BUN),)))
    argv = sandboxed(tmp_path)
    command = [coder.SANDBOX_BUN, "/opt/omp/node_modules/x/cli.js", "-p"]
    assert any(argv[i : i + 3] == command for i in range(len(argv))), argv
    assert _bind(argv, coder.SANDBOX_BUN)[0] == "--ro-bind"


def test_the_sandbox_hands_the_child_named_variables_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRONIS_TOKEN", "local-token")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("CONTEXT7_API_KEY", "must-not-cross")
    argv = sandboxed(tmp_path)
    assert "--clearenv" in argv
    handed = {argv[i + 1] for i, a in enumerate(argv) if a == "--setenv"}
    assert "PRONIS_TOKEN" in handed
    # Since D.43 the cloud models are reached through context, so the child has no
    # business holding the cloud key: it could only be used to go around the meter.
    assert "OPENROUTER_API_KEY" not in handed
    assert "CONTEXT7_API_KEY" not in handed, "the parent's other secrets crossed the boundary"


def test_the_gate_judges_a_sandboxed_run_against_the_sandboxed_bar(tmp_path: Path) -> None:
    argv = sandboxed(tmp_path)
    i = argv.index("PRONIS_POLICY_CONTEXT")
    assert argv[i - 1] == "--setenv" and argv[i + 1] == "sandboxed"


def test_the_sandbox_carries_the_catalogue_and_none_of_the_owners_profile(
    tmp_path: Path,
) -> None:
    root = coder.sandbox_profile(tmp_path / "home")
    inside = sorted(p.name for p in root.rglob("*") if p.is_file())
    assert inside == ["APPEND_SYSTEM.md", "config.yml", "models.yml"], "something of the owner's was copied in"


def test_a_run_with_the_internet_gets_the_tabs_documentation_server(tmp_path: Path) -> None:
    # The omp-door tab looks a library up through context7; a lane or bench run with the web had no such tool.
    root = coder.sandbox_profile(tmp_path / "home", web=True)
    servers = json.loads((root / "profiles" / coder.PROFILE / "agent" / "mcp.json").read_text())["mcpServers"]
    assert servers["context7"]["url"] == "https://mcp.context7.com/mcp"
    # As a bash command in a list, a local model never ran it in ~6 hours of runs (2026-12-02); as
    # top-level tools it sees them in its tools array. omp's issue reporter, which posts to omp's
    # own server, stays off rather than becoming a tool beside them.
    config = (root / "profiles" / coder.PROFILE / "agent" / "config.yml").read_text()
    assert "tools:\n  commands: false\n" in config
    assert "dev:\n  autoqa: false\n" in config


def test_no_omp_run_records_a_shell_trace_in_its_session(tmp_path: Path) -> None:
    # omp's shell visualization puts a trace of every bash call in that result's details, about 2.6 MB
    # each: lane 32's 558 calls made a 957 MB session file (2026-12-12). Nothing reads it but omp's TUI.
    for root in (coder.sandbox_profile(tmp_path / "plain"), coder.sandbox_profile(tmp_path / "web", web=True)):
        config = (root / "profiles" / coder.PROFILE / "agent" / "config.yml").read_text()
        assert "display:\n  shellVisualization: false\n" in config


def test_a_session_file_is_read_a_line_at_a_time(tmp_path: Path) -> None:
    # Lane 32's 957 MB session file, read whole and split, held coder.py at 3.7 GB (2026-12-12);
    # lane 31's run was killed by earlyoom at 8.3 GB. Each reader's peak follows its longest line.
    import tracemalloc
    path = tmp_path / "session.jsonl"
    row = {"type": "message", "message": {"role": "toolResult", "toolCallId": "c", "toolName": "bash",
                                          "content": [{"type": "text", "text": "RC=0"}], "details": {"pad": "x" * 500_000}}}
    with path.open("w", encoding="utf-8") as f:
        for _ in range(60):
            f.write(json.dumps(row) + "\n")
    assert path.stat().st_size > 30_000_000
    for read in (coder.read_session, coder.planner_notes, coder._ended):
        tracemalloc.start()
        read(path)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert peak < 8_000_000, f"{read.__name__} peaked at {peak} bytes on a {path.stat().st_size} byte file"


def test_every_omp_run_is_told_the_local_models_measured_limits(tmp_path: Path) -> None:
    # omp appends the profile's APPEND_SYSTEM.md to its system prompt; the omp-door Talk tab reads
    # the same template, linked by install.sh, so one text reaches every path.
    root = coder.sandbox_profile(tmp_path / "home")
    told = (root / "profiles" / coder.PROFILE / "agent" / "APPEND_SYSTEM.md").read_text()
    shipped = (coder.REPO / "surface" / "omp-door-APPEND_SYSTEM.md").read_text()
    assert told == shipped
    for said in ("hai/any-local", "hai/box/", "not verified", "1 of 10", "assumed", "read its answer before you edit",
                 "agent `scout`"):  # the one subagent a helper profile leaves on
        assert said in told
    install = (coder.REPO / "machine" / "install" / "install.sh").read_text()
    assert "omp-door-APPEND_SYSTEM.md" in install


def test_a_tier_with_a_helper_may_ask_that_one_cloud_model_and_no_other(tmp_path: Path) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/any-local"\nuse_for = "x"\n'
                    'helper = "hai/deepseek/deepseek-v4.1-flash"\n')
    assert coder.load_catalogue(path).tiers["q"].helper == "hai/deepseek/deepseek-v4.1-flash"
    root = coder.sandbox_profile(tmp_path / "home", helper="hai/deepseek/deepseek-v4.1-flash")
    config = (root / "profiles" / coder.PROFILE / "agent" / "config.yml").read_text()
    # Qwen never set the task tool's `model` (0 of 3 live calls, 2026-11-17), so the helper is
    # a subagent's model by code, the agent cannot pick any model per call, and the spawn
    # blocks: an async one returned at once, the agent edited and the job was aborted.
    assert "  agentModelOverrides:\n    scout: hai/deepseek/deepseek-v4.1-flash\n" in config
    assert "async:\n  enabled: false\n" in config
    assert "perCallModel" not in config
    # The helper is omp's read-only `scout` (read, grep, glob: no edit, no bash): on `task`,
    # asked for a diagnosis, DeepSeek fixed the file itself (live run 8, 2026-11-17).
    found = re.search(r"  disabledAgents:\n((?:    - \S+\n)+)", config)
    assert found, config
    disabled = set(re.findall(r"- (\S+)", found.group(1)))
    assert {"task", "sonic", "reviewer", "security-reviewer", "seance"} <= disabled
    assert "scout" not in disabled
    plain = (coder.sandbox_profile(tmp_path / "plain") / "profiles" / coder.PROFILE / "agent" / "config.yml")
    assert "task:" not in plain.read_text() and "async:" not in plain.read_text()
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/any-local"\nuse_for = "x"\n'
                    'helper = "openrouter/x"\n')
    with pytest.raises(coder.CoderError, match="helper"):
        coder.load_catalogue(path)


def test_the_sandbox_routes_by_the_shipped_catalogue_not_a_stale_installed_one(
    tmp_path: Path, monkeypatch
) -> None:
    """install.sh never overwrites `~/.omp`'s copy, so a box kept the 8192-token cap
    on Qwen that ended its plans mid-thought (2026-10-22), or no Qwen at all."""
    stale = tmp_path / "owner" / ".omp" / "profiles" / coder.PROFILE / "agent" / "models.yml"
    stale.parent.mkdir(parents=True)
    stale.write_text("providers:\n  hai:\n    models:\n      - id: hai-local\n")
    monkeypatch.setenv("HOME", str(tmp_path / "owner"))
    root = coder.sandbox_profile(tmp_path / "home")
    copied = (root / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text()
    shipped = (coder.REPO / "surface" / "omp-door-models.yml").read_text()
    assert copied.replace("x-pronis-priority: background", "x-pronis-priority: owner") == shipped


def test_the_shipped_qwen_has_room_to_think_and_still_answer() -> None:
    template = (coder.REPO / "surface" / "omp-door-models.yml").read_text()
    block = template.split("- id: qwen/qwen3.8-27b", 1)[1].split("- id:", 1)[0]
    cap = int(re.search(r"maxTokens:\s*(\d+)", block).group(1))
    assert cap >= 32768, "a plan's thinking alone ran past 8192 tokens"


def test_the_sandbox_profile_turns_on_omps_guard_against_a_stop_without_a_tool_call(
    tmp_path: Path,
) -> None:
    root = coder.sandbox_profile(tmp_path / "home", model="hai/qwen/qwen3.8-27b")
    config = (root / "profiles" / coder.PROFILE / "agent" / "config.yml").read_text()
    assert "unexpectedStopDetection: true" in config
    assert "smol: hai/qwen/qwen3.8-27b" in config


@pytest.mark.parametrize("denied", ["cwd", "profile_root", "session_dir"])
def test_a_mount_under_a_denied_root_is_refused_rather_than_mounted(
    tmp_path: Path, denied: str
) -> None:
    """Every mount goes through `denied_root`, not just the repo — otherwise
    "the agent needs its profile" becomes the way `~/.ssh` gets inside."""
    args = {
        "session_dir": tmp_path / "sessions",
        "cwd": tmp_path,
        "profile_root": coder.sandbox_profile(tmp_path / "home"),
    }
    args[denied] = Path.home() / ".ssh"
    with pytest.raises(coder.SandboxRefused):
        coder.sandbox_argv("do a thing", max_time_s=60, model=coder.MODEL, **args)


def test_the_run_itself_is_the_sandboxed_command(tmp_path: Path) -> None:
    runner = fake_omp("finished")
    coder.run_step("add a test", session_dir=tmp_path / "s", cwd=tmp_path, runner=runner)
    assert runner.calls[0][0] == "bwrap"


def test_the_run_has_no_network_but_its_model_and_its_gate(tmp_path: Path, monkeypatch) -> None:
    """The sandbox shared the host's network: 1.1.1.1 and the cockpit's board answered
    from inside (2026-10-22). Now it has none, and a bridge serves exactly two ports."""
    from sandbox import BRIDGE_PYTHON, SANDBOX_BRIDGE_CODE

    monkeypatch.setenv("PRONIS_POLICY_URL", "http://127.0.0.1:8000")
    runner = fake_omp("finished")
    coder.run_step("add a test", session_dir=tmp_path / "s", cwd=tmp_path, runner=runner)
    argv = runner.calls[0]
    assert "--unshare-net" in argv
    split = argv.index("--", argv.index("--chdir"))
    assert argv[split + 1 : split + 4] == [BRIDGE_PYTHON, "-I", SANDBOX_BRIDGE_CODE]
    ports = argv[split + 5 : argv.index("--", split + 1)]
    assert ports == ["8000", "18701"], "the gate and context, from the profile's own baseUrl"


def test_bridged_ports_refuse_a_route_that_leaves_loopback(tmp_path: Path, monkeypatch) -> None:
    agent = tmp_path / "profiles" / coder.PROFILE / "agent"
    agent.mkdir(parents=True)
    catalogue = agent / "models.yml"
    shipped = Path(coder.__file__).parent.parent / "surface" / "omp-door-models.yml"
    catalogue.write_text(shipped.read_text(encoding="utf-8"))
    monkeypatch.setenv("PRONIS_POLICY_URL", "http://127.0.0.1:8000")
    assert coder.bridged_ports(tmp_path) == (8000, 18701)
    monkeypatch.setenv("PRONIS_POLICY_URL", "http://gate.example:8000")
    with pytest.raises(coder.CoderError):
        coder.bridged_ports(tmp_path)
    monkeypatch.setenv("PRONIS_POLICY_URL", "http://127.0.0.1:8000")
    catalogue.write_text("providers:\n  x:\n    baseUrl: https://api.example.com/v1\n")
    with pytest.raises(coder.CoderError):
        coder.bridged_ports(tmp_path)


def test_an_unbridged_sandbox_has_no_network_at_all(tmp_path: Path) -> None:
    assert "--unshare-net" in sandboxed(tmp_path)


def test_the_run_is_handed_no_stdin_to_wait_on(tmp_path: Path) -> None:
    """Measured 2026-09-18: an inherited stdin parks omp in `readPipedInput`
    until EOF, so a lane launched from a pipe spends its whole budget starting
    up. The instruction is an argument; the child has nothing to read."""
    seen: dict = {}

    def runner(argv, **kwargs):
        seen.update(kwargs)
        return fake_omp("finished")(argv, **kwargs)

    coder.run_step("add a test", session_dir=tmp_path / "s", cwd=tmp_path, runner=runner)
    assert seen["stdin"] == subprocess.DEVNULL


# --- one level -------------------------------------------------------------


def test_a_step_reports_the_session_its_own_run_created(tmp_path: Path) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    # A session from an earlier run, which must not be mistaken for this one's.
    (session_dir / "older.jsonl").write_text(session_lines("older-id"), encoding="utf-8")

    step = coder.run_step(
        "add a test", session_dir=session_dir, cwd=tmp_path, runner=fake_omp("finished")
    )
    assert step.ok
    assert step.session_id == SESSION_ID
    assert step.session_path is not None and step.session_path.name == "run-1.jsonl"
    assert step.handover == "finished"


def test_a_step_never_takes_a_sibling_tasks_session_for_its_own(tmp_path: Path) -> None:
    # Fanned-out tasks share one session folder: a sibling's newer file must not become this step's
    # session (a resume would then continue the sibling's, and the judge read it).
    session_dir = tmp_path / "sessions"

    def runner(argv, **kwargs):
        coder.run_step("sibling", session_dir=session_dir, cwd=tmp_path, runner=fake_omp("sibling said"))
        own = host_side(argv, argv[argv.index("--session-dir") + 1]) / "own.jsonl"
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_text(session_lines(said="own said"), encoding="utf-8")
        os.utime(own, (1, 1))  # older than the sibling's, which max-by-mtime would pick
        return subprocess.CompletedProcess(argv, 0, "own said", "")

    step = coder.run_step("mine", session_dir=session_dir, cwd=tmp_path, runner=runner)
    assert step.session_path is not None and step.session_path.name == "own.jsonl"
    assert "own said" in step.session_path.read_text()


def test_a_nonzero_exit_is_not_ok(tmp_path: Path) -> None:
    step = coder.run_step(
        "add a test", session_dir=tmp_path, cwd=tmp_path, runner=fake_omp("boom", returncode=3)
    )
    assert not step.ok
    assert step.exit_code == 3


def test_a_run_that_overruns_its_own_limit_comes_back_as_a_failed_step(tmp_path: Path) -> None:
    def runner(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 1)

    step = coder.run_step("hang", session_dir=tmp_path, cwd=tmp_path, runner=runner)
    assert not step.ok
    assert step.exit_code == 124


# --- reading the transcript back ------------------------------------------


def test_the_session_is_read_back_after_the_process_is_gone(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(session_lines(turns=3), encoding="utf-8")
    summary = coder.read_session(path)
    assert summary.session_id == SESSION_ID
    assert summary.turns == 3
    assert summary.tool_calls == 3
    assert summary.cost_usd == pytest.approx(1.5)
    assert summary.exited is True


def test_the_handover_is_the_transcripts_closing_words_not_omps_whole_stdout(
    tmp_path: Path,
) -> None:
    # `--mode json` prints the entire session to stdout. Passing that on handed a
    # judge 521,506 tokens against a 32,768-token server, which answered 422 and
    # graded nothing (2026-09-14). The session's own last message is the summary.
    session_dir = tmp_path / "sessions"
    whole_session = "x" * 200_000
    step = coder.run_step(
        "add a test",
        session_dir=session_dir,
        cwd=tmp_path,
        runner=fake_omp(whole_session, writes=session_lines(said="I appended the line.")),
    )
    assert step.handover == "I appended the line."


def test_a_handover_with_no_transcript_behind_it_is_still_bounded(tmp_path: Path) -> None:
    # A run that died before saying anything leaves only stdout, and stdout is
    # the thing that is too big. The cap is what the judge is protected by.
    step = coder.run_step(
        "add a test",
        session_dir=tmp_path / "sessions",
        cwd=tmp_path,
        runner=fake_omp("y" * 200_000, writes=session_lines(said="")),
    )
    assert len(step.handover) == coder.HANDOVER_MAX_CHARS


def test_the_recorded_shapes_are_omps_own_not_a_plausible_guess(tmp_path: Path) -> None:
    # The first parser read `row["content"]` for tool calls, `row["name"]` for
    # the exit and `row["usage"]` for cost. omp writes none of those, so a real
    # 317-call run read back as 0 calls that never exited. This is the fence: the
    # guessed shape must count as nothing.
    guessed = [
        {"type": "message", "usage": {"cost": {"total": 9.0}},
         "content": [{"type": "tool_use", "name": "bash"}]},
        {"type": "custom", "name": "session_exit"},
    ]
    path = tmp_path / "guessed.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in guessed) + "\n", encoding="utf-8")
    summary = coder.read_session(path)
    assert summary.tool_calls == 0
    assert summary.exited is False
    assert summary.cost_usd == 0.0


def test_a_session_killed_by_a_signal_did_not_exit_cleanly(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(
        session_lines(exited=False)
        + json.dumps(
            {"type": "custom", "customType": "session_exit",
             "data": {"reason": "sigterm", "kind": "signal"}}
        )
        + "\n",
        encoding="utf-8",
    )
    assert coder.read_session(path).exited is False


def test_a_torn_last_line_is_a_truncated_session_not_a_crash(tmp_path: Path) -> None:
    # An append-only file whose writer was killed mid-line. The judge still has
    # to be able to read what did land.
    path = tmp_path / "s.jsonl"
    path.write_text(session_lines(turns=2, exited=False) + '{"type": "mess', encoding="utf-8")
    summary = coder.read_session(path)
    assert summary.turns == 2
    assert summary.exited is False


# --- the level loop --------------------------------------------------------


def test_a_level_whose_check_fails_runs_again_told_what_it_found_until_it_passes(tmp_path: Path) -> None:
    runner = fake_omp("wrote it")
    answers = iter([coder.CheckResult(False, 1, "disk: opened: the panel shows nothing"),
                    coder.CheckResult(True, 0, "disk: ok")])
    result = coder.run_levels(["write the panel"], session_dir=tmp_path, cwd=tmp_path, runner=runner,
                              check=lambda cwd: next(answers), tries=3)
    assert len(runner.calls) == 2 and len(result.steps) == 2
    assert "the panel shows nothing" not in runner.calls[0][-1]
    again = runner.calls[1][-1]
    assert "write the panel" in again and "the panel shows nothing" in again and "runs again after you" in again


def test_a_level_whose_check_keeps_failing_stops_after_its_tries(tmp_path: Path) -> None:
    runner = fake_omp("wrote it")
    coder.run_levels(["write the panel"], session_dir=tmp_path, cwd=tmp_path, runner=runner,
                     check=lambda cwd: coder.CheckResult(False, 1, "still broken"), tries=2)
    assert len(runner.calls) == 3  # the level, then its two tries


def test_check_tries_is_a_setting_and_refuses_a_negative(tmp_path: Path) -> None:
    text = coder.TIERS.read_text(encoding="utf-8")
    assert coder.load_catalogue().check_tries == 3
    bad = tmp_path / "tiers.toml"
    assert "check_tries = 3" in text
    bad.write_text(text.replace("check_tries = 3", "check_tries = -1"), encoding="utf-8")
    with pytest.raises(coder.CoderError, match="check_tries"):
        coder.load_catalogue(bad)


def test_each_level_gets_its_own_process_and_the_previous_conclusion(tmp_path: Path) -> None:
    runner = fake_omp("level said this")
    result = coder.run_levels(
        ["first thing", "second thing"], session_dir=tmp_path, cwd=tmp_path, runner=runner
    )
    assert len(result.steps) == 2
    # Two processes, so two contexts — that is the whole context swap.
    assert len(runner.calls) == 2
    # The second level is told what the first concluded, and is still its own
    # instruction rather than a continuation of the first.
    second = runner.calls[1][-1]
    assert "second thing" in second
    assert "level said this" in second
    # The first was told nothing about a predecessor.
    assert "previous step" not in runner.calls[0][-1]


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    # A commit's own background maintenance puts a lock among the objects for a moment.
    coder.git(path, "config", "maintenance.auto", "false")
    (path / "kept.py").write_text("x = 1\n")
    coder.git(path, "add", "kept.py")
    coder.git(path, "commit", "-qm", "start")
    return path


def _writing(runner, writes):
    def run(argv, **kwargs):
        writes()
        return runner(argv, **kwargs)
    run.calls = runner.calls
    return run


def test_the_level_judge_reads_the_diff_and_leaves_the_index_alone(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    prompts: list[str] = []

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        return "VERDICT: pass\nWHY: ok."

    def writes():
        (repo / "kept.py").write_text("x = 2\n")
        (repo / "disk.py").write_text("free = 'shown to the judge'\n")

    coder.run_levels(["add disk"], session_dir=tmp_path / "s", cwd=repo, runner=_writing(fake_omp("I did it"), writes),
                     ask=ask, skill=None)
    graded = [p for p in prompts if "grading one step" in p]
    assert len(graded) == 1
    assert "+free = 'shown to the judge'" in graded[0] and "-x = 1" in graded[0] and "+x = 2" in graded[0]
    assert "I did it" in graded[0]
    # The lane's merge and the panel check read the index and the untracked list: neither moved.
    assert coder.git(repo, "diff", "--cached", "--name-only").strip() == ""
    assert coder.git(repo, "ls-files", "--others").split() == ["disk.py"]


def test_a_snapshot_sees_a_same_size_edit_made_in_the_second_of_the_commit(tmp_path: Path) -> None:
    # git rereads a file whose cached mtime is not older than the index's own; a copy of the index stamped
    # later lost that, and the judge was shown no `x = 2` when the commit and the edit shared a second.
    repo = _repo(tmp_path / "repo")
    second = int(time.time()) - 60
    os.utime(repo / "kept.py", (second, second))
    coder.git(repo, "update-index", "--refresh")
    os.utime(repo / ".git" / "index", (second, second))
    before = coder.snapshot(repo, tmp_path / "store")
    (repo / "kept.py").write_text("x = 2\n")
    os.utime(repo / "kept.py", (second, second))
    after = coder.snapshot(repo, tmp_path / "store")
    assert before.tree and after.tree and before.tree != after.tree, (before, after)


def test_the_level_judge_is_told_when_there_is_no_diff_to_read(tmp_path: Path) -> None:
    prompts: list[str] = []
    coder.run_levels(["one"], session_dir=tmp_path / "s", cwd=tmp_path, runner=fake_omp(),
                     ask=lambda p: prompts.append(p) or "VERDICT: unclear\nWHY: x.")
    assert "not available: the folder is no git repository" in next(p for p in prompts if "grading one step" in p)
    repo = _repo(tmp_path / "repo")
    prompts.clear()
    coder.run_levels(["one"], session_dir=tmp_path / "s2", cwd=repo, runner=fake_omp(),
                     ask=lambda p: prompts.append(p) or "VERDICT: fail\nWHY: x.")
    assert "(no change at all)" in next(p for p in prompts if "grading one step" in p)


def test_a_run_that_ends_mid_level_of_another_leaves_its_diff_alone(tmp_path: Path) -> None:
    # Talk's `code` runs share one session folder and run on threads: one finishing removes only its own store.
    first, second = _repo(tmp_path / "a"), _repo(tmp_path / "b")
    (first / "before.txt").write_text("untracked, so the tree before exists only in the store\n")
    prompts: list[str] = []

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        return "VERDICT: pass\nWHY: ok."

    def writes_then_another_run_ends():
        (first / "mine.py").write_text("first_run = 1\n")
        coder.run_levels(["other"], session_dir=tmp_path / "s", cwd=second, runner=fake_omp(), ask=ask)

    coder.run_levels(["mine"], session_dir=tmp_path / "s", cwd=first, ask=ask,
                     runner=_writing(fake_omp(), writes_then_another_run_ends))
    graded = [p for p in prompts if "grading one step" in p]
    assert len(graded) == 2 and "+first_run = 1" in graded[1]
    assert not [p for p in (tmp_path / "s").iterdir() if p.name.startswith("judged-")]


def test_a_level_that_raises_or_a_killed_run_leaves_no_store_behind(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    (repo / "untracked.txt").write_text("x\n")
    sessions = tmp_path / "s"
    sessions.mkdir()
    dead = subprocess.Popen(["true"])
    dead.wait()
    old = time.time() - 2 * 86_400
    for name in (f"judged-{dead.pid}-1-2", f"judged-{os.getpid()}-1-2", "judged-99999999999-1-2", "judged-x"):
        (sessions / name).mkdir()
        os.utime(sessions / name, (old, old))
    (sessions / f"judged-{dead.pid}-3-4").mkdir()  # dead here, but recent: perhaps a run in another pid namespace

    def raises(argv, **kwargs):
        raise coder.CoderError("no model catalogue")

    with pytest.raises(coder.CoderError):
        coder.run_levels(["one"], session_dir=sessions, cwd=repo, runner=raises, ask=lambda p: "VERDICT: pass")
    # Only the day-old store of a gone process goes; a live run's, a recent one and names it did not write stay.
    assert sorted(p.name for p in sessions.glob("judged-*")) == sorted(
        [f"judged-{os.getpid()}-1-2", "judged-99999999999-1-2", "judged-x", f"judged-{dead.pid}-3-4"])


def test_a_nested_repository_without_a_commit_is_named_as_why_there_is_no_diff(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    store = tmp_path / "store"
    before = coder.snapshot(repo, store)
    subprocess.run(["git", "init", "-q", str(repo / "empty")], check=True)
    (repo / "empty" / "f.txt").write_text("x")
    assert "does not have a commit checked out" in coder.level_diff(repo, store, before)


def test_a_long_level_diff_is_cut_and_names_the_files_past_the_cut(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    (repo / "old name.py").write_text("moved = 1\n" * 20)
    coder.git(repo, "add", "-A")
    coder.git(repo, "commit", "-qm", "more")
    store = tmp_path / "store"
    before = coder.snapshot(repo, store)
    (repo / "a_big.txt").write_text("y\n" * coder.DIFF_MAX_CHARS)
    (repo / "z_after.py").write_text("late = 1\n")
    (repo / "zé.py").write_text("accent = 1\n")
    (repo / "old name.py").rename(repo / "z renamed.py")
    shown = coder.level_diff(repo, store, before)
    assert len(shown) < coder.DIFF_MAX_CHARS + 300
    left = shown.rsplit("Files left out entirely: ", 1)[1]
    # A rename and a name git quotes are named too, not dropped as "none".
    assert "z_after.py" in left and "z renamed.py" in left and "old name.py" in left and "z\\303\\251.py" in left


def test_the_level_diff_writes_nothing_into_the_repository(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    (repo / "big.bin").write_bytes(os.urandom(200_000))
    objects = sorted(p.name for p in (repo / ".git" / "objects").rglob("*") if p.is_file())
    index = (repo / ".git" / "index").read_bytes()
    store = tmp_path / "s" / "judged-objects"
    before = coder.snapshot(repo, store)
    (repo / "big.bin").write_bytes(os.urandom(200_000))
    assert "Binary files" in coder.level_diff(repo, store, before)
    assert sorted(p.name for p in (repo / ".git" / "objects").rglob("*") if p.is_file()) == objects
    assert (repo / ".git" / "index").read_bytes() == index and not store.exists()


def test_the_level_diff_says_why_when_git_cannot_read_the_folder(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    store = tmp_path / "store"
    before = coder.snapshot(repo, store)
    locked = repo / "locked.txt"
    locked.write_text("x")
    locked.chmod(0)
    try:
        shown = coder.level_diff(repo, store, before)
    finally:
        locked.chmod(0o600)
    assert shown.startswith("(not available: git could not read the folder:") and "no git repository" not in shown


def test_the_level_diff_survives_another_encoding_and_names_nested_repositories(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    store = tmp_path / "store"
    before = coder.snapshot(repo, store)
    (repo / "latin.txt").write_bytes(b"x = '\xe9'\n")
    _repo(repo / "inner")
    shown = coder.level_diff(repo, store, before)
    assert "+x = '\ufffd'" in shown
    assert shown.endswith("(Nested repositories, whose own files this diff does not show: inner)")


def _panel_skill(tmp_path: Path, monkeypatch) -> "coder.SkillRef":
    md = tmp_path / "skills" / "cockpit-panel" / "SKILL.md"
    md.parent.mkdir(parents=True)
    md.write_text("---\nname: cockpit-panel\ndescription: add a panel to the cockpit\n---\nRun new.py.\n")
    other = tmp_path / "skills" / "commit-work" / "SKILL.md"
    other.parent.mkdir(parents=True)
    other.write_text("---\nname: commit-work\ndescription: make good commits\n---\nSplit them.\n")
    refs = {"commit-work": coder.SkillRef("commit-work", "curated", other, "make good commits"),
            "cockpit-panel": coder.SkillRef("cockpit-panel", "curated", md, "add a panel to the cockpit")}
    monkeypatch.setattr(coder, "skill_catalogue", lambda: refs)
    # "ghost" is a page with no skill behind it on this box: never offered.
    monkeypatch.setattr(coder, "memory_hits", lambda goal, kinds=None: coder.MemoryHits(
        True, ["commit-work", "ghost", "cockpit-panel"]))
    return refs["cockpit-panel"]


def test_every_level_is_handed_the_skill_the_model_picked_from_the_list(tmp_path: Path, monkeypatch) -> None:
    _panel_skill(tmp_path, monkeypatch)
    asked: list[str] = []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return "2" if "The skills:" in prompt else "VERDICT: pass\nWHY: it did."

    runner = fake_omp()
    result = coder.run_levels(["add a disk panel", "check it"], session_dir=tmp_path / "s", cwd=tmp_path,
                              runner=runner, ask=ask)
    assert result.skill == "cockpit-panel"
    assert "1. commit-work: make good commits\n2. cockpit-panel: add a panel to the cockpit" in asked[0]
    assert "ghost" not in asked[0]
    assert len(runner.calls) == 2 and all("Run new.py." in call[-1] for call in runner.calls)


@pytest.mark.parametrize("answer", ["0", "3", "cockpit-panel", "", "I think 1 or 2"])
def test_an_answer_that_is_not_one_of_the_numbers_is_no_skill(tmp_path: Path, monkeypatch, answer) -> None:
    _panel_skill(tmp_path, monkeypatch)
    picked = coder.choose_skill("add a disk panel", lambda prompt: answer)
    assert picked is None


def test_a_number_with_words_around_it_on_the_last_line_is_read(tmp_path: Path, monkeypatch) -> None:
    ref = _panel_skill(tmp_path, monkeypatch)
    assert coder.choose_skill("add a disk panel", lambda prompt: "Thinking.\nAnswer: 2.") == ref


def test_no_memory_or_a_failing_model_is_no_skill_and_the_run_goes_on(tmp_path: Path, monkeypatch) -> None:
    def down(prompt: str) -> str:
        raise OSError("context refused")

    _panel_skill(tmp_path, monkeypatch)
    assert coder.choose_skill("add a disk panel", down) is None

    def judge_failed(prompt: str) -> str:  # an orchestrated task asks through `run(catalogue.judge, ...)`
        raise coder.CoderError("the judge tier is out of quota")

    assert coder.choose_skill("add a disk panel", judge_failed) is None
    monkeypatch.setattr(coder, "memory_hits", lambda goal, kinds=None: coder.MemoryHits(False))
    result = coder.run_levels(["one"], session_dir=tmp_path / "s", cwd=tmp_path, runner=fake_omp(),
                              ask=lambda _: "VERDICT: pass\nWHY: it did.")
    assert result.skill == "" and len(result.steps) == 1


def test_a_judged_failure_stops_the_plan(tmp_path: Path) -> None:
    result = coder.run_levels(
        ["one", "two", "three"],
        session_dir=tmp_path,
        cwd=tmp_path,
        runner=fake_omp(),
        ask=lambda _: "VERDICT: fail\nWHY: it did not do the thing.",
    )
    assert len(result.steps) == 1
    assert result.stopped_early
    assert "judged a failure" in result.reason


def test_a_judge_that_cannot_answer_leaves_the_level_ungraded_and_the_run_going(tmp_path: Path) -> None:
    # 2026-12-11: no model on the box was cleared for grading, and a run whose work was done was
    # announced as "failed to start".
    def refused(_):
        raise OSError("the judge was refused (HTTP 422): not cleared for reasoning work")

    result = coder.run_levels(["one", "two"], session_dir=tmp_path, cwd=tmp_path, runner=fake_omp(), ask=refused)
    assert len(result.steps) == 2 and not result.reason
    assert result.verdicts[0] == "Not graded: the judge was refused (HTTP 422): not cleared for reasoning work"


def test_a_passing_judge_lets_the_plan_continue(tmp_path: Path) -> None:
    result = coder.run_levels(
        ["one", "two"],
        session_dir=tmp_path,
        cwd=tmp_path,
        runner=fake_omp(),
        ask=lambda _: "VERDICT: pass\nWHY: it did.",
    )
    assert len(result.steps) == 2
    assert not result.stopped_early


def test_a_crashed_level_stops_the_plan_whatever_the_judge_would_say(tmp_path: Path) -> None:
    result = coder.run_levels(
        ["one", "two"],
        session_dir=tmp_path,
        cwd=tmp_path,
        runner=fake_omp(returncode=1),
        ask=lambda _: "VERDICT: pass\nWHY: looked fine.",
    )
    assert len(result.steps) == 1
    assert "exited 1" in result.reason


def test_the_judge_is_given_the_session_not_the_run_s_own_word_for_it(tmp_path: Path) -> None:
    seen: list[str] = []

    coder.run_levels(
        ["one"],
        session_dir=tmp_path,
        cwd=tmp_path,
        runner=fake_omp("I finished everything perfectly"),
        ask=lambda prompt: seen.append(prompt) or "VERDICT: pass\nWHY: ok.",
    )
    prompt = seen[0]
    # It sees what the run claimed...
    assert "I finished everything perfectly" in prompt
    # ...and, independently, what the session actually recorded.
    assert "2 turns" in prompt and "2 tool calls" in prompt


def test_no_judge_means_no_model_call(tmp_path: Path) -> None:
    result = coder.run_levels(["one"], session_dir=tmp_path, cwd=tmp_path, runner=fake_omp())
    assert result.verdicts == [""]


# --- the tier catalogue -------------------------------------------------------


def test_the_shipped_catalogue_loads_and_every_role_names_a_runnable_tier() -> None:
    catalogue = coder.load_catalogue()
    assert catalogue.offered(), "a catalogue offering no tier plans nothing"
    for name in (catalogue.planner, catalogue.judge, catalogue.cleanup, *catalogue.ladder):
        assert not catalogue.tier(name).blocked


def test_a_blocked_tier_is_neither_offered_nor_run(tmp_path: Path) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(
        '[roles]\nplanner = "a"\njudge = "a"\ncleanup = "a"\nladder = ["a"]\n'
        '[tiers.a]\nrunner = "claude"\nmodel = "haiku"\nuse_for = "x"\n'
        '[tiers.gone]\nrunner = "claude"\nmodel = "opus"\nuse_for = "x"\nblocked = "no key"\n'
    )
    catalogue = coder.load_catalogue(path)
    tier = catalogue.tiers["gone"]
    assert tier not in catalogue.offered()
    with pytest.raises(coder.CoderError, match="blocked"):
        coder.run_tier(tier, "x", cwd=tmp_path, session_dir=tmp_path, runner=None)


def test_a_bench_only_tier_is_never_offered_nor_on_a_role_but_can_be_pinned() -> None:
    """A friend's lent model reaches the owner's code only in a run that names it (D.141)."""
    catalogue = coder.load_catalogue()
    bench_only = [t.name for t in catalogue.tiers.values() if t.bench_only]
    assert bench_only, "the shipped catalogue has no bench-only tier to check"
    offered = {t.name for t in catalogue.offered()}
    roles = {catalogue.planner, catalogue.judge, catalogue.cleanup, catalogue.ask,
             *catalogue.ladder, *catalogue.selection.order}
    for name in bench_only:
        assert name not in offered and name not in roles
        pinned = catalogue.pin(planner=name, coder=name)
        assert pinned.planner == name and [t.name for t in pinned.offered()] == [name]


def test_an_omp_tier_off_the_local_provider_is_refused(tmp_path: Path) -> None:
    """Whatever a catalogue says, a provider omp would call itself never runs here: that
    call would carry no ledger row, no cap, no redaction and no egress descriptor."""
    tier = coder.Tier(
        name="direct", runner="omp", model="openrouter/deepseek/deepseek-v4.1-flash", use_for="x"
    )
    with pytest.raises(coder.CoderError, match="no ledger row"):
        coder.run_tier(tier, "x", cwd=tmp_path, session_dir=tmp_path, runner=None)


def test_every_omp_tier_is_on_the_provider_that_goes_through_context() -> None:
    for tier in coder.load_catalogue().offered():
        if tier.runner == "omp":
            assert tier.model.split("/", 1)[0] == coder.LOCAL_PROVIDER, tier.name


def test_no_cloud_tier_is_on_the_ladder() -> None:
    """Metered is not free: nothing climbs onto the owner's OpenRouter credit by itself,
    a plan has to name the tier."""
    catalogue = coder.load_catalogue()
    cloud = [n for n, t in catalogue.tiers.items() if t.model.startswith("hai/") and "/" in t.model.removeprefix("hai/")]
    assert cloud
    for name in cloud:
        assert name not in catalogue.ladder


def test_every_tier_model_is_one_the_shipped_omp_profile_can_reach() -> None:
    """omp routes by model name, so a tier naming a model no `models.yml` carries
    fails inside omp on a fresh box. The template diverged once already: it shipped
    no openrouter provider at all while `openrouter-coder` was an offered tier."""
    template = (
        Path(__file__).resolve().parent.parent / "surface" / "omp-door-models.yml"
    ).read_text()
    served = {
        line.split("- id:", 1)[1].strip()
        for line in template.splitlines()
        if "- id:" in line
    }
    assert served
    for tier in coder.load_catalogue().tiers.values():
        if tier.runner != "omp":
            continue
        _provider, _, model_id = tier.model.partition("/")
        # A tier with its own window is listed by `sandbox_profile`, and must not be twice.
        assert (model_id in served) != bool(tier.window), f"{tier.name} names {model_id}: in the template or a window, one"


def test_a_role_on_a_missing_tier_fails_at_load_not_mid_run(tmp_path: Path) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(
        '[roles]\nplanner = "nope"\njudge = "a"\ncleanup = "a"\nladder = ["a"]\n'
        '[tiers.a]\nrunner = "claude"\nmodel = "haiku"\nuse_for = "x"\n'
    )
    with pytest.raises(coder.CoderError, match="nope"):
        coder.load_catalogue(path)


MINIMAL_ROLES = '[roles]\nplanner = "a"\njudge = "a"\ncleanup = "a"\nladder = ["a"]\n' \
    '[tiers.a]\nrunner = "claude"\nmodel = "haiku"\nuse_for = "x"\n'


def test_an_omp_tier_carries_its_thinking_level_onto_omps_command_line(tmp_path: Path) -> None:
    # omp's own default sends `reasoning_effort: "high"`, which Qwen3.8's template raises
    # on (probed 2026-09-27); the tier is where the level is chosen instead.
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/q"\nuse_for = "x"\nthinking = "medium"\n')
    assert coder.load_catalogue(path).tiers["q"].thinking == "medium"
    assert "--thinking=medium" in coder.argv_for("x", tmp_path, 60, tmp_path, thinking="medium", binary="omp")
    assert not [a for a in coder.argv_for("x", tmp_path, 60, tmp_path, binary="omp") if a.startswith("--thinking")]


def test_a_local_omp_tier_codes_with_thinking_off_unless_it_names_a_level(tmp_path: Path) -> None:
    # any-local's catalogue entry sends omp's thinking level to the box (`qwen-chat-template`),
    # so the Talk tab's selector works; omp starts every session at `high`, and thinking was
    # slower and no better in runs A, C and D (2026-11-16), so a local tier says `off` itself.
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + "".join(
        f'[tiers.{name}]\nrunner = "omp"\nmodel = "{model}"\nuse_for = "x"\n{extra}'
        for name, model, extra in (("any", "hai/any-local", ""), ("box", "hai/box/b/Q/m", ""),
                                   ("cloud", "hai/q", ""), ("think", "hai/any-local", 'thinking = "high"\n'))))
    tiers = coder.load_catalogue(path).tiers
    assert [tiers[n].thinking for n in ("any", "box", "cloud", "think")] == ["off", "off", "", "high"]
    shipped = coder.load_catalogue().tiers
    assert (shipped["any-local"].thinking, shipped["tiiny"].thinking, shipped["tiiny-think"].thinking) == ("off", "off", "high")
    import yaml  # omp parses the catalogue as YAML; so does the check
    models = yaml.safe_load((coder.REPO / "surface" / "omp-door-models.yml").read_text())["providers"]["hai"]["models"]
    entry = next(m for m in models if m["id"] == "any-local")
    # omp sends no thinking field at all for a model it does not mark `reasoning`; the name
    # `any-local` tells it nothing (seen on the wire: `--thinking=high` sent none, 2026-11-17).
    assert (entry["reasoning"], entry["compat"]) == (True, {"thinkingFormat": "qwen-chat-template"})


def test_an_omp_tier_carries_its_edit_mode_into_the_runs_omp_settings(tmp_path: Path) -> None:
    # omp picks its edit tool by model name and gives an unknown one its hashline patch
    # syntax; `any-local` names no model, and Qwen3.6 on the Tiiny wrote `PUT 284,285.=284,285`
    # four times until the run monitor stopped it (2026-11-13).
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/q"\nuse_for = "x"\nedit = "replace"\n')
    assert coder.load_catalogue(path).tiers["q"].edit == "replace"
    root = coder.sandbox_profile(tmp_path / "home", edit="replace")
    assert "edit:\n  mode: replace\n" in (root / "profiles" / coder.PROFILE / "agent" / "config.yml").read_text()
    plain = coder.sandbox_profile(tmp_path / "plain")
    assert "edit:" not in (plain / "profiles" / coder.PROFILE / "agent" / "config.yml").read_text()
    assert coder.load_catalogue().tiers["any-local"].edit == "replace"


def test_an_omp_tier_window_lists_its_model_at_that_window_in_the_runs_catalogue(tmp_path: Path) -> None:
    # `any-local` declares the laptop model's 32768, so omp compacted the Tiiny's 131072-token
    # Qwen3.6 at a quarter of its window; a tier naming the box's model carries its own.
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/box/b/Q/m"\nuse_for = "x"\nwindow = 131072\n')
    tier = coder.load_catalogue(path).tiers["q"]
    assert tier.window == 131072
    text = (coder.sandbox_profile(tmp_path / "home", model=tier.model, window=tier.window)
            / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text()
    entry = text.split("      - id: box/b/Q/m\n", 1)[1].split("      - id:", 1)[0]
    assert "        contextWindow: 131072\n" in entry
    assert "box/b/Q/m" not in (coder.sandbox_profile(tmp_path / "plain", model=tier.model)
                               / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text()
    with pytest.raises(coder.CoderError, match="already lists any-local"):
        coder.sandbox_profile(tmp_path / "twice", model="hai/any-local", window=131072)
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "ctx"\nmodel = "any-local"\nuse_for = "x"\nwindow = 9\n')
    with pytest.raises(coder.CoderError, match="only an omp tier"):
        coder.load_catalogue(path)
    shipped = coder.load_catalogue().tiers["tiiny"]
    assert (shipped.window, shipped.bench_only) == (131072, True)


def test_an_omp_tier_model_table_lands_in_its_models_entry(tmp_path: Path) -> None:
    # omp sent the Tiiny `enable_thinking` at the top level, which llama.cpp ignores, so
    # Qwen3.6 coded with thinking off in all 252 bench calls of 2026-11-16; omp's own
    # `compat.thinkingFormat` and `extraBody` are how a tier turns it on and sets sampling.
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/box/b/Q/m"\nuse_for = "x"\n'
                    'window = 131072\n[tiers.q.omp_model]\nmaxTokens = 16384\n'
                    '[tiers.q.omp_model.compat]\nthinkingFormat = "qwen-chat-template"\n'
                    '[tiers.q.omp_model.compat.extraBody]\ntemperature = 0.6\ntop_k = 20\n')
    tier = coder.load_catalogue(path).tiers["q"]
    text = (coder.sandbox_profile(tmp_path / "home", model=tier.model, window=tier.window, omp_model=tier.omp_model)
            / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text()
    import yaml  # omp parses this file as YAML; so does the check
    models = yaml.safe_load(text)["providers"]["hai"]["models"]
    entry = next(m for m in models if m["id"] == "box/b/Q/m")
    assert entry["maxTokens"] == 16384
    assert entry["compat"] == {"thinkingFormat": "qwen-chat-template", "extraBody": {"temperature": 0.6, "top_k": 20}}
    assert entry["contextWindow"] == 131072
    # Without it omp never sends `enable_thinking`, so the tier's thinking stays off (probed on omp 19.1.0, 2026-12-16).
    assert entry["reasoning"] is True
    plain = coder.sandbox_profile(tmp_path / "plain", model=tier.model, window=tier.window, omp_model={"maxTokens": 9})
    models = yaml.safe_load((plain / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text())["providers"]["hai"]["models"]
    assert "reasoning" not in next(m for m in models if m["id"] == "box/b/Q/m")
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/q"\nuse_for = "x"\n'
                    '[tiers.q.omp_model]\nmaxTokens = 9\n')
    with pytest.raises(coder.CoderError, match="needs a window"):
        coder.load_catalogue(path)


@pytest.mark.parametrize("job", [None, "bench-x"])
def test_every_omp_run_asks_context_to_wait_as_background(tmp_path: Path, monkeypatch, job) -> None:
    # A scheduled run's omp calls reached the Tiiny as the owner's, ahead of a guest (2026-11-13);
    # a run started by hand did too, and interleaved with the owner's own job (2026-12-09).
    models = lambda root: (root / "profiles" / coder.PROFILE / "agent" / "models.yml").read_text()
    if job:
        monkeypatch.setenv("PRONIS_RUNNER_JOB", job)
    else:
        monkeypatch.delenv("PRONIS_RUNNER_JOB", raising=False)
    text = models(coder.sandbox_profile(tmp_path / "run"))
    assert "  hai:\n    baseUrl: http://127.0.0.1:18701/v1\n" in text
    assert "    headers:\n      x-pronis-priority: background\n" in text.split("  hai:\n", 1)[1].split("    models:", 1)[0]


def test_a_ctx_run_started_by_hand_asks_as_background(tmp_path: Path, monkeypatch) -> None:
    import dream_ports

    monkeypatch.delenv("PRONIS_RUNNER_JOB", raising=False)
    sent: dict = {}
    monkeypatch.setattr(dream_ports, "context_call", lambda path, body=None, **kw: sent.update(kw["headers"]) or {
        "choices": [{"message": {"content": "said it"}}]})
    coder.run_ctx(CTX, "judge thing.py", session_dir=tmp_path / "s", cwd=tmp_path, read_only=True)
    assert sent["x-pronis-priority"] == "background"


@pytest.mark.parametrize(("runner", "edit"), [("claude", "replace"), ("omp", "sed")])
def test_an_edit_mode_omp_does_not_have_or_on_another_runner_fails_at_load(
    tmp_path: Path, runner: str, edit: str
) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + f'[tiers.q]\nrunner = "{runner}"\nmodel = "m"\nuse_for = "x"\nedit = "{edit}"\n')
    with pytest.raises(coder.CoderError, match="edit"):
        coder.load_catalogue(path)


def test_a_tiers_own_time_limit_replaces_the_runs(tmp_path: Path, monkeypatch) -> None:
    """The Tiiny's Qwen finished a task (27 passed) as the lane's 900 s ran out, waiting as
    background behind the owner's own calls (2026-11-13); a slow tier gets its own limit."""
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "ctx"\nmodel = "m"\nuse_for = "x"\nmax_time_s = 1800\n'
                    '[tiers.r]\nrunner = "ctx"\nmodel = "m"\nuse_for = "x"\n')
    catalogue = coder.load_catalogue(path)
    seen = []
    monkeypatch.setattr(coder, "run_ctx", lambda tier, prompt, **kw: seen.append(kw["max_time_s"]) or coder.StepResult(
        instruction=prompt, ok=True, session_id="", session_path=tmp_path / "s", text="", exit_code=0, tier=tier.name))
    monkeypatch.setattr(coder, "record_run", lambda step, tier, path=None: step)
    for name in ("q", "r"):
        coder.run_tier(catalogue.tier(name), "p", cwd=tmp_path, session_dir=tmp_path, max_time_s=900)
    # A planner or judge only reads: it keeps the run's limit.
    coder.run_tier(catalogue.tier("q"), "p", cwd=tmp_path, session_dir=tmp_path, max_time_s=900, read_only=True)
    assert seen == [1800, 900, 900]
    assert coder.load_catalogue().tier("any-local").max_time_s == 14400
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "ctx"\nmodel = "m"\nuse_for = "x"\nmax_time_s = -5\n')
    with pytest.raises(coder.CoderError, match="max_time_s"):
        coder.load_catalogue(path)


def test_a_tiers_own_step_budget_replaces_the_monitors(tmp_path: Path, monkeypatch) -> None:
    """The Tiiny's Qwen makes about one tool call a minute: at the monitor's 150 calls, an agent
    still building its program would be stopped and reset 2.5 hours into its 4-hour backstop
    (the fifth lane run, 2026-12-03)."""
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/m"\nuse_for = "x"\nstep_budget = 400\n'
                    '[tiers.r]\nrunner = "omp"\nmodel = "hai/m"\nuse_for = "x"\n')
    catalogue = coder.load_catalogue(path)
    seen = []
    monkeypatch.setattr(coder, "run_step", lambda prompt, **kw: seen.append(kw["monitor"].limits.step_budget) or coder.StepResult(
        instruction=prompt, ok=True, session_id="", session_path=None, text="", exit_code=0))
    monkeypatch.setattr(coder, "record_run", lambda step, tier, path=None: step)
    limits = coder.MonitorLimits(step_budget=150)
    for name in ("q", "r"):
        coder.run_tier(catalogue.tier(name), "p", cwd=tmp_path, session_dir=tmp_path, monitor=limits)
    # A planner or judge only reads: it keeps the limits it was handed.
    coder.run_tier(catalogue.tier("q"), "p", cwd=tmp_path, session_dir=tmp_path, monitor=limits, read_only=True)
    assert seen == [400, 150, 150]
    assert "400 tool calls" in coder.agent_budget(catalogue.tier("q"), limits, 900)
    assert coder.load_catalogue().tier("any-local").step_budget == 400
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/m"\nuse_for = "x"\nstep_budget = -1\n')
    with pytest.raises(coder.CoderError, match="step_budget"):
        coder.load_catalogue(path)


@pytest.mark.parametrize("runner", ["claude", "ctx"])
def test_a_thinking_level_on_a_runner_that_cannot_send_it_fails_at_load(tmp_path: Path, runner: str) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + f'[tiers.q]\nrunner = "{runner}"\nmodel = "m"\nuse_for = "x"\nthinking = "low"\n')
    with pytest.raises(coder.CoderError, match="thinking"):
        coder.load_catalogue(path)


def test_the_skill_rules_are_read_from_the_catalogue(tmp_path: Path) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[skills]\npasses = { published = 2, curated = 1, drafted = 5 }\n'
                    'control_every = 0\ncontext = ["class"]\n')
    rules = coder.load_catalogue(path).skills
    assert rules.passes == {"published": 2, "curated": 1, "drafted": 5}
    assert rules.control_every == 0 and rules.context == ("class",)
    # The shipped catalogue carries the defaults the docs name.
    shipped = coder.load_catalogue().skills
    assert shipped.passes == {"published": 1, "curated": 1, "drafted": 3}
    assert shipped.control_every == 5 and shipped.context == ("class", "model", "runner")


@pytest.mark.parametrize("table", [
    'context = ["class", "colour"]\n',
    'passes = { stolen = 1 }\n',
    'control_every = -1\n',
])
def test_a_skill_rule_the_fold_cannot_apply_fails_at_load(tmp_path: Path, table: str) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + "[skills]\n" + table)
    with pytest.raises(coder.CoderError, match="skills"):
        coder.load_catalogue(path)


def test_a_failing_task_retries_its_tier_then_climbs_the_ladder() -> None:
    catalogue = coder.load_catalogue()
    attempts = catalogue.attempts("haiku")
    assert attempts[: 1 + catalogue.same_tier_retries] == ["haiku"] * (1 + catalogue.same_tier_retries)
    assert attempts[1 + catalogue.same_tier_retries :] == ["sonnet", "opus"]


# --- the claude runner ----------------------------------------------------------

HAIKU = coder.Tier("haiku", "claude", "haiku", "small things", max_usd=2.0)


def test_a_claude_run_is_isolated_from_the_owners_setup(tmp_path: Path, monkeypatch) -> None:
    plugins = tmp_path / "installed_plugins.json"
    plugins.write_text(json.dumps({"version": 2, "plugins": {"caveman@caveman": [], "x@y": []}}))
    monkeypatch.setattr(coder, "INSTALLED_PLUGINS", plugins)
    # Claude Code ships builtins that list never names, and adds one with a release
    # (2.1.323 loaded cc-plugin-privacy into a judge run); only the binary itself can name
    # them, since 2.1.339 packs their names with no separator inside its own file.
    binary = tmp_path / "claude"
    binary.write_text(
        "#!/bin/sh\n# cc-plugin-privacytengu cc-plugin-telemetryclaude-md-and-agents-mdcc-plugin-tips\n"
        "[ \"$*\" = 'plugin list --json' ] && echo '[{\"id\": \"cc-plugin-privacy@builtin\"},"
        " {\"id\": \"caveman@caveman\"}, {\"id\": \"cc-plugin-you-should-know@builtin\"}]'\n")
    binary.chmod(0o755)
    monkeypatch.setattr(coder, "CLAUDE", binary)
    argv = coder.claude_argv(HAIKU, cwd=tmp_path)
    settings = json.loads(argv[argv.index("--settings") + 1])
    assert settings["disableAllHooks"] is True
    assert settings["enabledPlugins"] == {
        "caveman@caveman": False, "x@y": False, "cc-plugin-privacy@builtin": False,
        "cc-plugin-you-should-know@builtin": False,
    }
    sandbox = settings["sandbox"]
    assert sandbox["failIfUnavailable"] is True and sandbox["allowUnsandboxedCommands"] is False
    # The token store is out of Bash's reach, the repo the run works in is not.
    assert str(Path.home() / ".config") in sandbox["filesystem"]["denyRead"]
    # The vault is the box's config, read when the settings are built.
    assert str(tmp_path.parent / f"{tmp_path.name}-vault") in sandbox["filesystem"]["denyRead"]
    assert str(tmp_path.resolve()) in sandbox["filesystem"]["allowRead"]
    assert settings["permissions"]["blockReadsOutsideWorkingDirectories"] is True
    # The Bash tool's env is the login shell's, which sources the Context7 key itself.
    denied = {e["name"] for e in sandbox["credentials"]["envVars"] if e["mode"] == "deny"}
    assert {"PRONIS_TOKEN", "CONTEXT7_API_KEY"} <= denied
    assert "--strict-mcp-config" in argv
    # User settings inject their `env` block into the child, credentials included.
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert argv[argv.index("--tools") + 1] == coder.EXECUTOR_TOOLS
    assert "Skill" not in coder.EXECUTOR_TOOLS and "Task" not in coder.EXECUTOR_TOOLS


def test_a_read_only_claude_run_has_no_tool_that_writes(tmp_path: Path) -> None:
    argv = coder.claude_argv(HAIKU, cwd=tmp_path, read_only=True)
    tools = argv[argv.index("--tools") + 1].split(",")
    assert tools and not {"Edit", "Write", "Bash", "NotebookEdit"} & set(tools)
    assert argv[argv.index("--permission-mode") + 1] != "acceptEdits"


def test_a_run_can_be_given_no_tool_at_all(tmp_path: Path) -> None:
    argv = coder.claude_argv(HAIKU, cwd=tmp_path, read_only=True, tools="")
    assert argv[argv.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in argv


def test_only_a_run_that_asks_for_the_web_gets_it(tmp_path: Path) -> None:
    def tools(argv):
        return set(argv[argv.index("--tools") + 1].split(","))

    def allowed(argv):
        return set(json.loads(argv[argv.index("--settings") + 1])["permissions"].get("allow", []))

    reader = coder.claude_argv(HAIKU, cwd=tmp_path, read_only=True)
    planner = coder.claude_argv(HAIKU, cwd=tmp_path, read_only=True, web=True)
    assert not {"WebSearch", "WebFetch"} & (tools(reader) | allowed(reader))
    # dontAsk refuses a tool nothing pre-approved, so the web tools are allowed as well as offered.
    assert {"WebSearch", "WebFetch"} <= tools(planner) & allowed(planner)
    assert not {"Edit", "Write", "Bash", "NotebookEdit", "Agent", "Task"} & tools(planner)


def test_a_claude_child_gets_no_secret_and_stays_on_the_subscription(monkeypatch) -> None:
    monkeypatch.setenv("PRONIS_TOKEN", "t")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("HOME_SAFE", "kept")
    env = coder._claude_env()
    assert not {"PRONIS_TOKEN", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"} & set(env)
    assert env["HOME_SAFE"] == "kept"
    assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"


def stream(result: str = "done", *, cost: float = 0.25, plugins: list | None = None, is_error: bool = False) -> str:
    """Claude Code's stream-json rows, in the shape a real run printed (2026-09-15)."""
    rows = [
        {"type": "system", "subtype": "init", "session_id": "s-1", "tools": ["Read"],
         "mcp_servers": [], "plugins": plugins or []},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": result}]}},
        {"type": "result", "subtype": "error_max_budget_usd" if is_error else "success",
         "is_error": is_error, "result": result, "total_cost_usd": cost, "num_turns": 3},
    ]
    return "\n".join(json.dumps(r) for r in rows) + "\n"


def test_a_claude_run_reads_back_its_answer_and_cost_and_keeps_its_transcript(tmp_path: Path) -> None:
    seen: dict = {}

    def runner(argv, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stream("all good", cost=0.4), "")

    step = coder.run_claude(HAIKU, "the prompt", session_dir=tmp_path, cwd=tmp_path, runner=runner)
    assert step.ok and step.text == "all good" and step.cost_usd == pytest.approx(0.4)
    assert seen["input"] == "the prompt"
    assert step.session_path is not None and "all good" in step.session_path.read_text()


def test_ask_once_answers_with_no_tools_and_reports_the_subscription_share(tmp_path: Path) -> None:
    seen: dict = {}
    event = {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {
        "five_hour": {"utilization": 0.08, "resetsAt": 1791676200},
        "seven_day": {"utilization": 0.44, "resetsAt": 1792101600}}}}

    def runner(argv, **kwargs):
        seen.update(argv=argv, **kwargs)
        return subprocess.CompletedProcess(argv, 0, json.dumps(event) + "\n" + stream("pong", cost=0.002), "")

    runs = tmp_path / "runs.jsonl"
    answer = coder.ask_once(catalogue(), "haiku", "ping", session_dir=tmp_path, runner=runner, runs=runs)
    assert answer["ok"] and answer["text"] == "pong" and answer["cost_usd"] == pytest.approx(0.002)
    assert answer["rate_limits"]["five_hour"]["used"] == 0.08 and answer["rate_limits"]["seven_day"]["used"] == 0.44
    assert seen["argv"][seen["argv"].index("--tools") + 1] == ""
    assert seen["input"] == "ping" and json.loads(runs.read_text())["tier"] == "haiku"
    omp = dataclasses.replace(catalogue(), tiers={**catalogue().tiers, "omp-x": coder.Tier("omp-x", "omp", "hai/x", "x")})
    with pytest.raises(coder.CoderError, match="without tools"):
        coder.ask_once(omp, "omp-x", "ping", session_dir=tmp_path)


def test_a_run_is_recorded_where_the_panel_reads_it(tmp_path: Path) -> None:
    """Every lane goes through `run_tier`, so that is where the row is written.

    The trust panel has no other source for what the box spends driving agents:
    a `claude` tier never reaches the cloud ledger at all, and an `omp` tier's
    ledger row says what left the box, not what the run cost.
    """
    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stream("done", cost=0.4), "")

    runs = tmp_path / "runs.jsonl"
    step = coder.run_tier(
        HAIKU, "p", cwd=tmp_path, session_dir=tmp_path, runner=runner, runs=runs
    )
    rows = [json.loads(line) for line in runs.read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]["cost_usd"] == pytest.approx(0.4) == step.cost_usd
    assert rows[0]["tier"] == HAIKU.name and rows[0]["runner"] == "claude"
    # A `claude` tier never crosses the egress fence, so no cloud-ledger row
    # holds this money and the panel must add it into the day's total.
    assert rows[0]["fenced"] is False


def test_an_omp_run_is_recorded_as_already_fenced(tmp_path: Path) -> None:
    """Since D.43 an `omp` tier reaches its model through context.

    Its cost is a cloud-ledger row as well, so the panel adds it once: the flag
    is what tells the two apart, and without it every such run is charged twice.
    """
    omp = coder.Tier("hai/sonnet", "omp", "hai/sonnet", "cloud coding")

    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stream("done", cost=0.4), "")

    runs = tmp_path / "runs.jsonl"
    coder.run_tier(omp, "p", cwd=tmp_path, session_dir=tmp_path, runner=runner, runs=runs)
    rows = [json.loads(line) for line in runs.read_text().splitlines()]
    assert rows[0]["runner"] == "omp" and rows[0]["fenced"] is True


def test_a_read_only_omp_tier_runs_over_a_read_only_repo(tmp_path: Path) -> None:
    """A planner or judge on omp reaches `run_step` read-only, not refused."""
    omp = coder.Tier("omp-x", "omp", "hai/x", "x")
    runner = fake_omp("a plan")
    coder.run_tier(omp, "plan", cwd=tmp_path, session_dir=tmp_path / "s", runner=runner,
                   runs=tmp_path / "runs.jsonl", read_only=True)
    assert ["--ro-bind", str(tmp_path.resolve()), coder.SANDBOX_ROOT] in [
        runner.calls[0][i : i + 3] for i in range(len(runner.calls[0]))
    ]
    assert f"--tools={coder.OMP_READER_TOOLS}" in runner.calls[0]


def test_a_run_record_says_how_it_ended_and_who_started_it(tmp_path: Path, monkeypatch) -> None:
    """The cockpit's run ledger reads this record too: `status` from the exit, and
    `parent` from the job that launched the run, so the ledger can nest it."""
    monkeypatch.setenv("PRONIS_RUN_PARENT", "job-dream-tick-1")

    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, stream("done", cost=0.4), "")

    runs = tmp_path / "runs.jsonl"
    coder.run_tier(HAIKU, "p", cwd=tmp_path, session_dir=tmp_path, runner=runner, runs=runs)
    row = json.loads(runs.read_text())
    assert row["status"] == "failed" and row["parent"] == "job-dream-tick-1"
    assert row["id"]


def test_a_run_whose_record_cannot_be_written_still_returns(tmp_path: Path) -> None:
    """The record is a display; losing it must never lose the run itself."""
    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stream("done", cost=0.4), "")

    blocked = tmp_path / "file" / "runs.jsonl"
    blocked.parent.write_text("not a directory")
    step = coder.run_tier(
        HAIKU, "p", cwd=tmp_path, session_dir=tmp_path, runner=runner, runs=blocked
    )
    assert step.ok and step.cost_usd == pytest.approx(0.4)


def test_a_claude_run_that_loaded_a_plugin_is_refused(tmp_path: Path) -> None:
    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stream(plugins=[{"name": "caveman"}]), "")

    step = coder.run_claude(HAIKU, "p", session_dir=tmp_path, cwd=tmp_path, runner=runner)
    assert not step.ok
    assert "caveman" in step.text


def test_a_builtin_plugin_no_list_named_is_switched_off_and_the_run_rerun(tmp_path: Path, monkeypatch) -> None:
    # 2.1.339's `plugin list` named cc-plugin-easel at 08:44 and not at 08:55, yet a judge run at
    # 11:18 loaded it, and its verdict was thrown away as "not isolated".
    monkeypatch.setattr(coder, "LOADED_ANYWAY", set())
    # The box's own `plugin list` names easel on some days; this run is the day it did not.
    monkeypatch.setattr(coder, "builtin_plugins", lambda binary: ())
    easel = {"name": "cc-plugin-easel", "path": "builtin", "source": "cc-plugin-easel@builtin"}
    disabled: list[dict] = []

    def runner(argv, **kwargs):
        disabled.append(json.loads(argv[argv.index("--settings") + 1])["enabledPlugins"])
        loaded = [] if disabled[-1].get("cc-plugin-easel@builtin") is False else [easel]
        return subprocess.CompletedProcess(argv, 0, stream("VERDICT: pass", cost=0.3, plugins=loaded), "")

    step = coder.run_claude(HAIKU, "p", session_dir=tmp_path, cwd=tmp_path, runner=runner)
    assert len(disabled) == 2 and "cc-plugin-easel@builtin" not in disabled[0]
    assert step.ok and step.text == "VERDICT: pass"
    assert step.cost_usd == pytest.approx(0.6)
    # Learned once for the process: the next run starts with it switched off.
    coder.run_claude(HAIKU, "p", session_dir=tmp_path, cwd=tmp_path, runner=runner)
    assert len(disabled) == 3 and disabled[2]["cc-plugin-easel@builtin"] is False


def test_a_plugin_the_managed_policy_locks_on_does_not_fail_isolation(tmp_path: Path, monkeypatch) -> None:
    # 2026-12-17: cc-plugin-sec-default came with the account's policy ("scope": "managed",
    # "lock": "on"), loaded although switched off, and every review, planner and judge run
    # read "not isolated". A builtin the owner could switch off still fails the run.
    monkeypatch.setattr(coder, "LOADED_ANYWAY", set())
    monkeypatch.setattr(coder, "LOCKED_ON", set())
    binary = tmp_path / "claude"
    binary.write_text(
        "#!/bin/sh\n[ \"$*\" = 'plugin list --json' ] && echo '["
        "{\"id\": \"cc-plugin-sec-default@builtin\", \"scope\": \"managed\", \"enabled\": true, \"lock\": \"on\"},"
        " {\"id\": \"cc-plugin-verbs@builtin\", \"scope\": \"user\", \"enabled\": true}]'\n")
    binary.chmod(0o755)
    monkeypatch.setattr(coder, "CLAUDE", binary)
    sec = {"name": "cc-plugin-sec-default", "path": "builtin", "source": "cc-plugin-sec-default@builtin"}
    verbs = {"name": "cc-plugin-verbs", "path": "builtin", "source": "cc-plugin-verbs@builtin"}
    loaded = [sec]

    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stream("VERDICT: pass", plugins=loaded), "")

    step = coder.run_claude(HAIKU, "p", session_dir=tmp_path, cwd=tmp_path, runner=runner)
    assert step.ok and step.text == "VERDICT: pass"
    loaded = [sec, verbs]
    step = coder.run_claude(HAIKU, "p", session_dir=tmp_path, cwd=tmp_path, runner=runner)
    assert not step.ok and "cc-plugin-verbs" in step.text and "cc-plugin-sec-default" not in step.text


def test_a_claude_run_over_budget_is_not_ok(tmp_path: Path) -> None:
    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stream(is_error=True), "")

    assert not coder.run_claude(HAIKU, "p", session_dir=tmp_path, cwd=tmp_path, runner=runner).ok


# --- orchestration ---------------------------------------------------------------


def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "README").write_text("start\n")
    coder.git(root, "init", "-q")
    coder.commit(root, "start")
    return root


def catalogue(same_tier_retries: int = 0) -> coder.Catalogue:
    tiers = {
        name: coder.Tier(name, "claude", name, f"{name} work")
        for name in ("haiku", "sonnet", "opus")
    }
    return coder.Catalogue(tiers, "opus", "haiku", "sonnet", ("haiku", "sonnet", "opus"), same_tier_retries)


def fake_claude(plan: dict, *, act, judge=lambda prompt, cwd: "VERDICT: pass\nWHY: ok.", kinds=("python work",)):
    """A claude that plans, acts and judges by which prompt it was handed.

    `act(model, prompt, cwd)` does the executor's work on disk and returns its report."""
    calls: list[tuple[str, str]] = []
    prompts: list[str] = []
    tools: list[str] = []

    def runner(argv, **kwargs):
        model = argv[argv.index("--model") + 1]
        prompt, cwd = kwargs["input"], Path(kwargs["cwd"])
        prompts.append(prompt)
        tools.append(argv[argv.index("--tools") + 1])
        if "You are the planner" in prompt:
            role, said = "plan", json.dumps(plan)
        elif "Name the kinds of work" in prompt:
            role, said = "kinds", json.dumps({"kinds": list(kinds)})
        elif "You are reviewing one task" in prompt:
            role, said = "judge", judge(prompt, cwd)
        elif "the clean-up" in prompt:
            role, said = "cleanup", act(model, prompt, cwd)
        else:
            role, said = "task", act(model, prompt, cwd)
        calls.append((role, model))
        return subprocess.CompletedProcess(argv, 0, stream(said, cost=0.1), "")

    runner.calls = calls  # type: ignore[attr-defined]
    runner.prompts = prompts  # type: ignore[attr-defined]
    runner.tools = tools  # type: ignore[attr-defined]
    return runner


def test_each_task_is_its_own_agent_its_own_commit_then_a_cleanup(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [
        {"title": "one", "tier": "haiku", "instruction": "write a.txt"},
        {"title": "two", "tier": "sonnet", "instruction": "write b.txt"},
    ]}

    def act(model, prompt, cwd):
        name = "a.txt" if "write a.txt" in prompt.split("For reference")[0] else "b.txt"
        if "the clean-up" in prompt:
            (cwd / "README").write_text("tidied\n")
            return "tidied"
        (cwd / name).write_text(model)
        return f"wrote {name}"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate(
        "make two files", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner,
        check=[sys.executable, "-c", "pass"],
    )
    assert result.ok, result.as_dict()
    assert [role for role, _ in runner.calls] == ["plan", "task", "judge", "task", "judge", "cleanup"]
    assert [t.attempts[0].tier for t in result.tasks] == ["haiku", "sonnet"]
    # Each agent ran on the tier its task was planned for; the planner and judge on theirs.
    assert ("plan", "opus") in runner.calls and ("judge", "haiku") in runner.calls
    log = coder.git(root, "log", "--format=%s").splitlines()
    assert log[:3] == ["clean-up [sonnet]", "task 2: two [sonnet]", "task 1: one [haiku]"]
    # The second agent is told what the first reported, not handed its context.
    second = [c for c in runner.calls if c[0] == "task"]
    assert len(second) == 2
    assert result.cost_usd == pytest.approx(0.6)
    # Every tier here is `claude`, which context's ledger never sees.
    assert result.unfenced_cost_usd == pytest.approx(0.6)
    assert (tmp_path / "s" / "plan.json").exists()


def test_with_no_check_no_prompt_names_a_command_to_run(tmp_path: Path) -> None:
    # A bench cell gives the lane no check; its agents were told to run `(no check)`.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    runner = fake_claude(plan, act=act)
    coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    by_role = dict(zip((role for role, _ in runner.calls), runner.prompts))
    assert set(by_role) == {"plan", "task", "judge", "cleanup"}
    for role, prompt in by_role.items():
        assert "(no check)" not in prompt, role
        assert "No repository check is configured" in prompt or "run the tests this task touches" in prompt, role


def test_a_rejected_attempt_is_undone_and_the_task_climbs(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "hard", "tier": "haiku", "instruction": "write ok.txt"}]}

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        # haiku leaves a broken file behind; sonnet does the job.
        (cwd / ("ok.txt" if model == "sonnet" else "broken.txt")).write_text(model)
        return f"{model} tried"

    def judge(prompt, cwd):
        return "VERDICT: pass\nWHY: ok." if "ok.txt" in prompt.split("The change it made")[1] else (
            "VERDICT: fail\nWHY: ok.txt was never written.")

    runner = fake_claude(plan, act=act, judge=judge)
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner,
    )
    task = result.tasks[0]
    assert [a.tier for a in task.attempts] == ["haiku", "sonnet"]
    assert task.status == "done"
    # The haiku attempt's file did not survive into the accepted history.
    assert not (root / "broken.txt").exists()
    assert "ok.txt" in coder.git(root, "show", "--name-only", "--format=", task.commit)
    # The retry was told why the first attempt was thrown away.
    retry_prompt_seen = [c for c in runner.calls if c[0] == "task"]
    assert len(retry_prompt_seen) == 2


def test_a_judge_shown_a_cut_diff_is_told_every_file_the_cut_left_out(tmp_path: Path, monkeypatch) -> None:
    # Lane run 20 (2026-12-07): the task's diff ran to 57,000-68,000 characters; the judge saw the first
    # 30,000 and was told only to "read the files for the rest", so stray test programs, two built
    # binaries and a .pyc past the cut were never named in three rounds of rejects.
    monkeypatch.setattr(coder, "DIFF_MAX_CHARS", 400)
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "big", "tier": "haiku", "instruction": "write the files"}]}

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        (cwd / "a_main.txt").write_text("x\n" * 300)
        (cwd / "z_scratch.txt").write_text("y\n")
        return "done"

    runner = fake_claude(plan, act=act)
    coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    judged = next(p for role, p in zip((r for r, _ in runner.calls), runner.prompts) if role == "judge")
    left_out = judged.split("left out")[1].split(":\n")[0]
    assert "z_scratch.txt" in left_out and "a_main.txt" not in left_out


def test_an_attempt_stopped_by_its_time_limit_is_continued_not_undone(tmp_path: Path) -> None:
    # The sixth lane run lost four hours of a building program to the reset (2026-12-03).
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "big", "tier": "haiku", "instruction": "write part1.txt and ok.txt"}]}
    seen: list[bool] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        seen.append((cwd / "part1.txt").exists())
        if not seen[-1]:
            (cwd / "part1.txt").write_text("half\n")
            raise subprocess.TimeoutExpired("claude", 1)
        (cwd / "ok.txt").write_text(model)
        return "finished"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    task = result.tasks[0]
    assert seen == [False, True], "the retry did not find the stopped attempt's work"
    assert task.status == "done" and len(task.attempts) == 2
    assert set(coder.git(root, "show", "--name-only", "--format=", task.commit).split()) == {"part1.txt", "ok.txt"}
    retry = [p for p in runner.prompts if "write part1.txt" in p and "You are reviewing" not in p][-1]
    assert "its work is still in the repository" in retry and "undone" not in retry


def test_a_retry_after_a_limit_stop_whose_check_failed_is_given_the_check_and_a_diagnosis(tmp_path: Path) -> None:
    # Lane runs 20 and 21 (2026-12-06, 2026-12-07): attempts ran out of time or calls on a program
    # crashing inside a driver, and each retry was told only to carry on: no one outside the agent read
    # the code, and the check's output never reached it.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "big", "tier": "haiku", "instruction": "write app.txt"}]}

    def act(model, prompt, cwd):
        if not (cwd / "app.txt").exists():
            (cwd / "app.txt").write_text("crashes\n")
            raise subprocess.TimeoutExpired("claude", 1)
        (cwd / "app.txt").write_text("fixed\n")
        return "fixed app.txt"

    looked: list[str] = []

    def judge(prompt, cwd):
        if "stopped by its limit" in prompt:
            looked.append(prompt)
            return "app.txt creates its pipeline without a layout."
        return "VERDICT: pass\nWHY: ok."

    runner = fake_claude(plan, act=act, judge=judge)
    check = [sys.executable, "-c",
             "import pathlib, sys; t = pathlib.Path('app.txt').read_text(); print('Segmentation fault' * (t != 'fixed\\n')); sys.exit(t != 'fixed\\n')"]
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=1),
                               runner=runner, check=check)
    assert result.tasks[0].status == "done", result.as_dict()
    assert len(looked) == 1 and "Segmentation fault" in looked[0] and "write app.txt" in looked[0]
    retry = [p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p][1]
    assert "Segmentation fault" in retry and "without a layout" in retry and "still in the repository" in retry


def test_a_limit_stop_whose_check_passed_asks_no_diagnosis(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "big", "tier": "haiku", "instruction": "write app.txt"}]}

    def act(model, prompt, cwd):
        if not (cwd / "app.txt").exists():
            (cwd / "app.txt").write_text("half\n")
            raise subprocess.TimeoutExpired("claude", 1)
        return "done"

    runner = fake_claude(plan, act=act)
    coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=1),
                      runner=runner, check=[sys.executable, "-c", "pass"])
    assert not [p for p in runner.prompts if "stopped by its limit before" in p]


def test_a_judged_attempt_that_passed_its_check_is_fixed_by_its_same_tier_retry_not_redone(tmp_path: Path) -> None:
    # Lane run 13 (2026-12-05): the Tiiny's first attempt built and ran, and was rejected for a timer
    # that wraps each second; the reset threw 74 minutes away and the retry, writing everything
    # again, made new mistakes.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[str] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        app = cwd / "app.txt"
        seen.append(app.read_text() if app.exists() else "")
        app.write_text("app with the timer fixed\n" if seen[-1] else "app with a wrapping timer\n")
        return "wrote app.txt"

    judged: list[str] = []

    def judge(prompt, cwd):
        judged.append(prompt)
        return ("VERDICT: fail\nWHY:\n- the timer wraps.\n- the README names no build step."
                if "wrapping timer" in (cwd / "app.txt").read_text() else "VERDICT: pass\nWHY: ok.")

    runner = fake_claude(plan, act=act, judge=judge)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=1),
                               runner=runner, check=[sys.executable, "-c", "pass"])
    task = result.tasks[0]
    assert [a.tier for a in task.attempts] == ["haiku", "haiku"] and task.status == "done", result.as_dict()
    assert seen == ["", "app with a wrapping timer\n"], "the same-tier retry did not find the judged work"
    assert task.attempts[0].kept, "the rejected attempt was not kept for grading"
    retry = [p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p][-1]
    assert "the timer wraps" in retry and "still in the repository" in retry and "undone" not in retry
    # Lane run 18 (2026-12-06): a judge told to answer in one or two sentences named a few defects
    # a round, so four attempts each fixed what it named and met new ones it had seen all along.
    assert "every defect" in judged[0] and "one or two sentences" not in judged[0]
    assert "names no build step" in retry, "the retry lost a defect the judge named"


def test_only_a_blocking_defect_rejects_and_follow_ups_go_to_the_clean_up(tmp_path: Path) -> None:
    # Lane run 22 (2026-12-08): an attempt that passed its check was rejected, and each retry met a
    # new list of about twenty points, so the task never ended; most points did not stop it working.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    cleaned: list[str] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            cleaned.append(prompt)
            return "nothing to tidy"
        app = cwd / "app.txt"
        app.write_text("app with the timer fixed\n" if app.exists() else "app with a wrapping timer\n")
        return "wrote app.txt"

    judged: list[str] = []

    def judge(prompt, cwd):
        judged.append(prompt)
        if "wrapping timer" in (cwd / "app.txt").read_text():
            # Its own verdict line says pass; the blocking list is what counts.
            return "VERDICT: pass\nBLOCKING:\n- the timer wraps.\nFOLLOW-UP:\n- the README names no build step."
        return "VERDICT: fail\nBLOCKING: none\nFOLLOW-UP:\n- the README names no build step."

    runner = fake_claude(plan, act=act, judge=judge)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=1),
                               runner=runner, check=[sys.executable, "-c", "pass"])
    task = result.tasks[0]
    assert [a.verdict for a in task.attempts] == ["fail", "pass"] and task.status == "done", result.as_dict()
    retry = [p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p][-1]
    assert "the timer wraps" in retry and "names no build step" not in retry
    assert "BLOCKING" in judged[0] and "FOLLOW-UP" in judged[0]
    assert cleaned and "the README names no build step" in cleaned[0]


def test_tests_written_first_are_each_task_s_check_and_stay_as_written(tmp_path: Path) -> None:
    # The bench (2026-11): a failing test a cloud model wrote first raised the local model's passes,
    # 7 of 11 against 3; lane run 22's own tests missed the maths its judges then failed it for.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[tuple[str, bool]] = []
    written = 'grep -q "timer fixed" app.txt || { echo "task 1: app.txt has no fixed timer"; exit 1; }\n'

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            (cwd / coder.WRITTEN_TESTS).mkdir(parents=True)
            (cwd / coder.WRITTEN_RUN).write_text(written)
            (cwd / "app.txt").write_text("a stub the writer was not asked for\n")
            return "wrote the tests"
        if prompt.startswith("You wrote the tests"):
            return "the test is right: the timer wraps"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        app = cwd / "app.txt"
        seen.append((app.read_text() if app.exists() else "", (cwd / coder.WRITTEN_RUN).exists()))
        if len(seen) == 1:
            app.write_text("app with a wrapping timer\n")
            (cwd / coder.WRITTEN_RUN).write_text("exit 0\n")
        else:
            app.write_text("app with the timer fixed\n")
        return "wrote app.txt"

    judged: list[str] = []
    runner = fake_claude(plan, act=act, judge=lambda prompt, cwd: judged.append(prompt) or "VERDICT: pass\nWHY: ok.")
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner, check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(same_tier_retries=1), test_writer="opus"))
    task = result.tasks[0]
    assert task.status == "done" and [a.check_ok for a in task.attempts] == [False, True], result.as_dict()
    assert seen == [("", True), ("app with a wrapping timer\n", True)], "the writer's stub was kept"
    assert len(judged) == 1, "an attempt failing the written tests reached the judge"
    assert "app.txt has no fixed timer" in task.attempts[0].why
    first = next(p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p
                 and not p.startswith("You write the tests"))
    assert f"sh {coder.WRITTEN_RUN} 1" in first and "put back" in first
    assert (root / coder.WRITTEN_RUN).read_text() == guarded(written)
    assert result.written["writes"][0]["red"] is True


def test_a_written_test_that_cannot_pass_is_corrected_by_its_writer_not_the_agent(tmp_path: Path) -> None:
    # Lane run 23 (2026-12-08): Opus's locked test read CTest's "tests failed out of" line, printed only on
    # a failure, so right work never passed it and four attempts chased it. The owner: the local model never
    # questions a test; the model that wrote it updates it.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    wrong = 'grep -q "failed out of" app.txt || { echo "task 1: no result line"; exit 1; }\n'
    right = 'grep -q "tests passed" app.txt || { echo "task 1: no result line"; exit 1; }\n'
    revisions: list[str] = []
    seen: list[str] = []

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            (cwd / coder.WRITTEN_TESTS).mkdir(parents=True)
            (cwd / coder.WRITTEN_RUN).write_text(wrong)
            return "wrote the tests"
        if prompt.startswith("You wrote the tests"):
            revisions.append(prompt)
            assert (cwd / "app.txt").read_text() == "100% tests passed\n", "the writer did not see the work"
            (cwd / coder.WRITTEN_RUN).write_text(right)
            (cwd / "app.txt").write_text("the writer's own fix\n")
            return "test 1 read a line printed only on failure"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        seen.append(prompt)
        (cwd / "app.txt").write_text("100% tests passed\n")
        return "wrote app.txt"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner, check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(same_tier_retries=2), test_writer="opus"))
    task = result.tasks[0]
    assert task.status == "done" and len(task.attempts) == 1, result.as_dict()
    assert len(revisions) == 1 and "no result line" in revisions[0]
    assert "believe a test is wrong" not in seen[0]
    assert (root / "app.txt").read_text() == "100% tests passed\n", "the writer's change outside its tests was kept"
    assert coder.git(root, "show", f"{task.commit}:{coder.WRITTEN_RUN}") == guarded(right)
    assert result.written["revisions"][0]["task"] == 1


def test_a_monitor_stopped_agent_s_failure_is_reviewed_by_the_writer_once_per_new_failure(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Lane run 36 (2026-12-15): task 2's do-not-edit guard diffed against the working tree, so it failed on
    # task 3's required edit. Every attempt looped on it until the monitor stopped it, and a stopped attempt
    # never reached the writer: the task failed on a test the judge's diagnosis twice called wrong.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    guard = 'grep -q never app.txt || { echo "task 1: guard"; exit 1; }\n'
    done = 'grep -q done app.txt || { echo "task 1: not done"; exit 1; }\n'
    revisions: list[str] = []
    attempts: list[str] = []

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            (cwd / coder.WRITTEN_TESTS).mkdir(parents=True)
            (cwd / coder.WRITTEN_RUN).write_text(done + guard)
            return "wrote the tests"
        if prompt.startswith("You wrote the tests"):
            revisions.append(prompt)
            if "task 1: guard" in prompt:
                (cwd / coder.WRITTEN_RUN).write_text(done)
                return "the guard read the working tree"
            return "the work is unfinished; the tests are right"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        attempts.append(prompt)
        (cwd / "app.txt").write_text("half\n" if len(attempts) == 1 else "done\n")
        return "worked on app.txt"

    run_tier = coder.run_tier

    def stopped(tier, prompt, **kw):
        step = run_tier(tier, prompt, **kw)
        if "Your task, number 1" in prompt and not kw.get("read_only"):
            step = dataclasses.replace(step, ok=False, trigger={"kind": "repeated_call", "detail": "bash x"})
        return step

    monkeypatch.setattr(coder, "run_tier", stopped)
    runner = fake_claude(plan, act=act)
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner, check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(same_tier_retries=2), test_writer="opus"))
    task = result.tasks[0]
    assert len(attempts) == 2, result.as_dict()
    assert len(revisions) == 2, "a stopped attempt's new failure never reached the writer"
    assert "task 1: not done" in revisions[0] and "task 1: guard" in revisions[1]
    assert task.status == "done", result.as_dict()
    assert coder.git(root, "show", f"{task.commit}:{coder.WRITTEN_RUN}") == guarded(done)


def test_a_written_test_the_work_fails_is_reviewed_once_and_kept_when_right(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    test = 'grep -q fixed app.txt || { echo "task 1: not fixed"; exit 1; }\n'
    revisions: list[str] = []

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            (cwd / coder.WRITTEN_TESTS).mkdir(parents=True)
            (cwd / coder.WRITTEN_RUN).write_text(test)
            return "wrote the tests"
        if prompt.startswith("You wrote the tests"):
            revisions.append(prompt)
            return "the test is right; the work is wrong"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        (cwd / "app.txt").write_text("broken\n")
        return "wrote app.txt"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner,
        check=[sys.executable, "-c", "pass"], catalogue=dataclasses.replace(catalogue(same_tier_retries=2), test_writer="opus"))
    assert result.tasks[0].status == "failed" and len(result.tasks[0].attempts) > 1
    assert len(revisions) == 1, "the writer was asked again about a test it had kept"
    # Lane run 28 (2026-12-11): the writer named the work's two bugs and the next attempt never saw it.
    retry = [p for p in runner.prompts if "Your task, number 1" in p][1]
    assert "the test is right; the work is wrong" in retry and "task 1: not fixed" in retry
    assert "revisions" not in result.written


def test_a_blocking_defect_becomes_a_written_test_the_retry_must_pass(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    added = 'grep -q "timer fixed" app.txt || { echo "task 1: the timer wraps"; exit 1; }\n'
    revisions: list[str] = []
    seen: list[str] = []

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            (cwd / coder.WRITTEN_TESTS).mkdir(parents=True)
            (cwd / coder.WRITTEN_RUN).write_text("test -f app.txt\n")
            return "wrote the tests"
        if prompt.startswith("You wrote the tests"):
            revisions.append(prompt)
            (cwd / coder.WRITTEN_RUN).write_text(added)
            return "added a test for the wrapping timer"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        seen.append((cwd / coder.WRITTEN_RUN).read_text())
        (cwd / "app.txt").write_text("timer wraps\n" if len(seen) == 1 else "timer fixed\n")
        return "wrote app.txt"

    verdicts = iter(["VERDICT: fail\nBLOCKING: the timer wraps after an hour\nFOLLOW-UP: none",
                     "VERDICT: pass\nBLOCKING: none\nFOLLOW-UP: none"])
    runner = fake_claude(plan, act=act, judge=lambda prompt, cwd: next(verdicts))
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner, check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(same_tier_retries=1), test_writer="opus"))
    task = result.tasks[0]
    assert task.status == "done" and len(task.attempts) == 2, result.as_dict()
    assert len(revisions) == 1 and "the timer wraps after an hour" in revisions[0]
    assert seen == [guarded("test -f app.txt\n"), guarded(added)], "the retry did not meet the new test"
    assert "rejected attempt" not in coder.git(root, "log", "--format=%s", f"{result.base}..HEAD")
    assert coder.git(root, "diff", "--name-only", f"{task.commit}~1", task.commit).split() == ["app.txt"], \
        "the revised test reached the judge as the agent's own change"


def test_earlier_runs_blocking_defects_reach_the_writer_and_every_agent(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    coder.USAGE.mkdir(parents=True)
    rows = [{"at": "2026-12-08T10:00:00+00:00", "goal": "g", "task": "t", "check": "pass", "verdict": "reject",
             "reason": "the exponent is off by one in shade()", "control": False},
            {"at": "2026-12-08T10:01:00+00:00", "goal": "another goal", "task": "t", "check": "pass",
             "verdict": "reject", "reason": "a defect of another goal", "control": False},
            {"at": "2026-12-08T10:02:00+00:00", "goal": "g", "task": "t", "check": "fail", "verdict": "reject",
             "reason": "a check that failed, not a reviewer", "control": False},
            {"at": "2026-12-08T10:03:00+00:00", "goal": "g", "task": "t", "check": "pass", "verdict": "reject",
             "reason": "the agent did not finish (1): let me look at the stream", "control": False},
            {"at": "2026-12-08T10:04:00+00:00", "goal": "g", "task": "t", "check": "pass", "verdict": "reject",
             "reason": "the run monitor stopped the agent: step_budget, 400", "control": False}]
    (coder.USAGE / "box.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            (cwd / coder.WRITTEN_TESTS).mkdir(parents=True)
            (cwd / coder.WRITTEN_RUN).write_text("test -f app.txt\n")
            return "wrote the tests"
        if "the clean-up" not in prompt:
            (cwd / "app.txt").write_text("app\n")
        return "done"

    runner = fake_claude(plan, act=act)
    coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner, check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(), test_writer="opus"))
    writer = next(p for p in runner.prompts if p.startswith("You write the tests"))
    task = next(p for p in runner.prompts if "Your task, number 1" in p)
    for prompt in (writer, task):
        assert "the exponent is off by one in shade()" in prompt
        assert "a defect of another goal" not in prompt and "a check that failed" not in prompt
        assert "let me look at the stream" not in prompt and "step_budget, 400" not in prompt


def two_task_lane(tmp_path: Path, write, *, spoil: str = "", start: dict[str, str] | None = None, runner=None, **cat):
    """Two tasks (a.txt, then b.txt) with Opus writing tests; `write(call, prompt, cwd)` is the writer's
    work on its call-th session, and `spoil` names a file whose task never gets it right."""
    root = repo(tmp_path)
    for name, text in (start or {}).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    if start:
        coder.commit(root, "an earlier run's work")
    plan = {"tasks": [{"title": "first", "tier": "haiku", "instruction": "write a.txt"},
                      {"title": "second", "tier": "haiku", "instruction": "write b.txt"}]}
    asked: list[str] = []

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            asked.append(prompt)
            return write(len(asked), prompt, cwd) or "wrote the tests"
        if prompt.startswith("You wrote the tests"):
            return "the test is right"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        name = "a.txt" if "Your task, number 1" in prompt else "b.txt"
        (cwd / name).write_text("wrong\n" if name == spoil else "right\n")
        return f"wrote {name}"

    fake = fake_claude(plan, act=act)
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner(fake) if runner else fake,
        check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(), test_writer="opus", **cat))
    return root, result, asked, fake


#: A `run.sh` as the writer leaves it once it knows the files in `names`, one task each.
def run_sh(*names: str) -> str:
    cases = "".join(f'{n}) grep -q right {name} || {{ echo "task {n}: {name} is not right"; exit 1; }};;\n'
                    for n, name in enumerate(names, 1))
    every = " ".join(str(n) for n in range(1, len(names) + 1))
    return f'for n in ${{@:-{every}}}; do case $n in\n{cases}*) echo "no task $n"; exit 1;; esac; done\n'


def guarded(text: str) -> str:
    """`text` as the lane commits a `run.sh` with no shebang: the real-sh guard on top."""
    return f"{coder.REAL_SH_GUARD}\n{text}"


def leave(cwd: Path, text: str) -> None:
    (cwd / coder.WRITTEN_TESTS).mkdir(parents=True, exist_ok=True)
    (cwd / coder.WRITTEN_RUN).write_text(text)


def test_each_tasks_tests_are_written_when_it_starts_over_the_work_before_it(tmp_path: Path) -> None:
    found: list[tuple[bool, bool]] = []

    def write(call, prompt, cwd):
        found.append(((cwd / "a.txt").exists(), (cwd / coder.WRITTEN_RUN).exists()))
        # A real run.sh builds before it tests.
        leave(cwd, 'echo "built $*" >> build.log\n' + run_sh(*["a.txt", "b.txt"][:call]))

    root, result, asked, runner = two_task_lane(tmp_path, write)
    assert result.ok, result.as_dict()
    for line in coder.git(root, "log", "--format=%h %s").splitlines():
        if "written first" in line:
            files = coder.git(root, "show", "--format=", "--name-only", line.split()[0]).split()
            assert files == [coder.WRITTEN_RUN], "what the tests built was committed as a test"
            committed = coder.git(root, "show", f"{line.split()[0]}:{coder.WRITTEN_RUN}")
            assert committed.splitlines()[0] == coder.REAL_SH_GUARD, "run.sh was committed without the real-sh guard"
    assert found == [(False, False), (True, True)], "the second task's writer did not start from the first one's work"
    assert "write a.txt" in asked[0] and "write b.txt" not in asked[0]
    assert "write b.txt" in asked[1] and "write a.txt" not in asked[1]
    # Both know the whole plan, so neither tests what another task is for.
    assert all("1. first" in p and "2. second" in p for p in asked)
    agents = [p for p in runner.prompts if "Your task, number" in p]
    assert f"sh {coder.WRITTEN_RUN} 1 2" in agents[1] and f"sh {coder.WRITTEN_RUN} 1 2" not in agents[0]
    assert result.written["tasks"] == [1, 2]
    assert [(w["tasks"], w["red"]) for w in result.written["writes"]] == [([1], True), ([2], True)]


def test_a_run_that_stops_at_its_first_task_never_pays_for_the_next_ones_tests(tmp_path: Path) -> None:
    # Lane run 28 (2026-12-11): four tasks' tests written, one task reached; the owner chose this the same day.
    _, result, asked, _ = two_task_lane(tmp_path, lambda call, prompt, cwd: leave(cwd, run_sh("a.txt")), spoil="a.txt")
    assert [t.status for t in result.tasks] == ["failed", "pending"], result.as_dict()
    assert len(asked) == 1 and result.written["tasks"] == [1]


def test_new_tests_that_break_an_accepted_tasks_tests_are_thrown_away(tmp_path: Path) -> None:
    def write(call, prompt, cwd):
        leave(cwd, run_sh("a.txt") if call == 1 else 'echo "task 1: cannot build"; exit 1\n')

    root, result, asked, runner = two_task_lane(tmp_path, write)
    assert result.ok and len(asked) == 2, result.as_dict()
    assert (root / coder.WRITTEN_RUN).read_text() == guarded(run_sh("a.txt"))
    assert result.written["tasks"] == [1] and "cannot build" in result.written["writes"][1]["why"]
    second = next(p for p in runner.prompts if "Your task, number 2" in p)
    assert f"sh {coder.WRITTEN_RUN} 1'" in second, "task 2's check runs a test nobody wrote"
    assert "The tests for this task were written" not in second


def test_a_writer_that_adds_nothing_leaves_the_task_to_the_other_checks(tmp_path: Path) -> None:
    # `run.sh` knows no task 2, and refusing an unknown number would fail every attempt at it.
    _, result, _, _ = two_task_lane(
        tmp_path, lambda call, prompt, cwd: leave(cwd, run_sh("a.txt")) if call == 1 else "nothing to check")
    assert result.ok, result.as_dict()
    assert result.written["tasks"] == [1] and result.written["writes"][1]["why"]


def test_tests_left_by_an_earlier_run_are_never_taken_for_this_runs(tmp_path: Path) -> None:
    # Lane run 29 starts from run 28's third attempt, whose tests/written/ numbers another plan's tasks.
    old = {coder.WRITTEN_RUN: 'echo "task 1 of the old plan"; exit 1\n'}
    _, result, asked, _ = two_task_lane(tmp_path, lambda call, prompt, cwd: "nothing to check", start=old)
    assert result.ok and "commit" not in result.written, result.as_dict()
    assert "earlier run" in asked[0]


def test_a_test_writer_that_meets_the_subscription_limit_is_asked_again_after_the_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []
    monkeypatch.setattr(coder.time, "sleep", slept.append)
    # `time.sleep` is patched for every thread, so `slept` also holds other waits; the limit is met once, under a lock.
    once = threading.Lock()

    def limited(fake):
        def runner(argv, **kwargs):
            if kwargs["input"].startswith("You write the tests") and once.acquire(blocking=False):
                return subprocess.CompletedProcess(
                    argv, 1, stream("You've hit your 5-hour limit · resets 3:10pm (Europe/Brussels)", is_error=True), "")
            return fake(argv, **kwargs)
        return runner

    _, result, asked, _ = two_task_lane(
        tmp_path, lambda call, prompt, cwd: leave(cwd, run_sh(*["a.txt", "b.txt"][:call])), runner=limited)
    assert result.ok and len([s for s in slept if s >= 60]) == 1 and len(asked) == 2, (slept, result.as_dict())
    assert result.written["tasks"] == [1, 2]


def test_a_blocking_defect_gives_a_task_without_tests_its_first_one(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "first", "tier": "haiku", "instruction": "write a.txt"},
                      {"title": "second", "tier": "haiku", "instruction": "write b.txt"}]}
    tries: list[str] = []

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            if "write a.txt" in prompt:
                leave(cwd, run_sh("a.txt"))
            return "done"
        if prompt.startswith("You wrote the tests"):
            leave(cwd, run_sh("a.txt", "b.txt"))
            return "added a test"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        if "Your task, number 1" in prompt:
            (cwd / "a.txt").write_text("right\n")
        else:
            tries.append(prompt)
            (cwd / "b.txt").write_text("wrong\n" if len(tries) == 1 else "right\n")
        return "done"

    def judge(prompt, cwd):
        bad = (cwd / "b.txt").exists() and "wrong" in (cwd / "b.txt").read_text()
        return f"VERDICT: {'fail' if bad else 'pass'}\nBLOCKING: {'b.txt is wrong' if bad else 'none'}\nFOLLOW-UP: none"

    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=fake_claude(plan, act=act, judge=judge),
        check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(same_tier_retries=1), test_writer="opus"))
    assert result.ok and result.written["tasks"] == [1, 2], result.as_dict()
    assert f"sh {coder.WRITTEN_RUN} 1'" in tries[0] and f"sh {coder.WRITTEN_RUN} 1 2'" in tries[1]


def test_python_bytecode_caches_stay_out_of_every_commit(tmp_path: Path) -> None:
    # Lane run 23 (2026-12-08): the test writer ran its own Python tests, and "tests written first"
    # committed tests/written/__pycache__; each later run of them rewrote those files.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        writer = prompt.startswith("You write the tests")
        cache = cwd / (coder.WRITTEN_TESTS if writer else "pkg") / "__pycache__"
        cache.mkdir(parents=True, exist_ok=True)
        (cache / "util.cpython-313.pyc").write_bytes(b"bytecode")
        (cwd / (coder.WRITTEN_RUN if writer else "app.txt")).write_text("test -f app.txt\n" if writer else "app\n")
        return "done"

    runner = fake_claude(plan, act=act, judge=lambda prompt, cwd: "VERDICT: pass\nWHY: ok.")
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=runner, check=[sys.executable, "-c", "pass"],
        catalogue=dataclasses.replace(catalogue(), test_writer="opus"))
    assert result.written.get("commit"), result.as_dict()
    committed = coder.git(root, "log", "--all", "--name-only", "--format=").split()
    assert coder.WRITTEN_RUN in committed and "app.txt" in committed, committed
    assert not [path for path in committed if "__pycache__" in path], committed


def test_a_retry_cut_off_on_failing_work_keeps_it_and_the_judges_open_defects(tmp_path: Path, monkeypatch) -> None:
    # The owner, 2026-12-11: another request on the model box ends an agent's stream, and the work
    # it had in progress must not be thrown away because its check fails.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[tuple[str, bool]] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        app = cwd / "app.txt"
        seen.append((app.read_text() if app.exists() else "", (cwd / "junk.txt").exists()))
        if len(seen) == 1:
            app.write_text("app with a wrapping timer\n")
        elif len(seen) == 2:
            app.write_text("broken\n")
            (cwd / "junk.txt").write_text("x\n")
        else:
            app.write_text("app with the timer fixed\n")
            (cwd / "junk.txt").unlink()
        return "worked on app.txt"

    def judge(prompt, cwd):
        return ("VERDICT: fail\nWHY: the timer wraps." if "wrapping" in (cwd / "app.txt").read_text()
                else "VERDICT: pass\nWHY: ok.")

    run_tier = coder.run_tier

    def crashed_second(tier, prompt, **kw):
        step = run_tier(tier, prompt, **kw)
        return dataclasses.replace(step, ok=False) if len(seen) == 2 and not kw.get("read_only") else step

    monkeypatch.setattr(coder, "run_tier", crashed_second)
    runner = fake_claude(plan, act=act, judge=judge)
    check = [sys.executable, "-c", "import os, sys; sys.exit(os.path.exists('junk.txt'))"]
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=2),
                               runner=runner, check=check)
    assert result.tasks[0].status == "done", result.as_dict()
    assert seen[2] == ("broken\n", True), "the cut-off attempt's work was undone"
    retry = [p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p
             and "the clean-up" not in p][-1]
    assert "still in the repository" in retry and "undone" not in retry
    assert "the timer wraps" in retry and "The repository check fails on this work" in retry


def test_a_retry_after_a_monitor_stop_keeps_its_work_and_the_judges_open_defects(tmp_path: Path, monkeypatch) -> None:
    # Lane run 19 (2026-12-06): the third attempt fixed what the judge named for 190 minutes and was
    # stopped for repeating a call; the undo threw that work away, and the fourth attempt was told
    # only why the third stopped, never the judge's list, so it left every named defect in place.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[tuple[str, bool]] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        app = cwd / "app.txt"
        seen.append((app.read_text() if app.exists() else "", (cwd / "part2.txt").exists()))
        if len(seen) == 1:
            app.write_text("app with a wrapping timer\n")
        elif len(seen) == 2:
            (cwd / "part2.txt").write_text("half of the fix\n")
        else:
            app.write_text("app with the timer fixed\n")
        return "worked on app.txt"

    def judge(prompt, cwd):
        return ("VERDICT: fail\nWHY:\n- the timer wraps.\n- the README names no build step."
                if "wrapping" in (cwd / "app.txt").read_text() else "VERDICT: pass\nWHY: ok.")

    run_tier = coder.run_tier

    def stopped_second(tier, prompt, **kw):
        step = run_tier(tier, prompt, **kw)
        if len(seen) == 2 and not kw.get("read_only"):
            step = dataclasses.replace(step, ok=False, trigger={"kind": "repeated_call", "detail": "bash x"})
        return step

    monkeypatch.setattr(coder, "run_tier", stopped_second)
    runner = fake_claude(plan, act=act, judge=judge)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=2),
                               runner=runner, check=[sys.executable, "-c", "pass"])
    assert result.tasks[0].status == "done", result.as_dict()
    assert seen[2] == ("app with a wrapping timer\n", True), "the monitor-stopped attempt's work was thrown away"
    retry = [p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p
             and "the clean-up" not in p][-1]
    assert "repeated_call" in retry and "undone" not in retry
    assert "names no build step" in retry, "the retry lost the judge's open defects"


@pytest.mark.parametrize("says, attempts, told", [
    ("VERDICT: pass\nBLOCKING: none\nFOLLOW-UP: none", 1, ""),
    ("VERDICT: fail\nBLOCKING: app.txt names no version\nFOLLOW-UP: none", 2, "app.txt names no version"),
    (None, 2, "ECONNRESET"),
])
def test_an_attempt_cut_off_on_work_that_passes_the_check_is_judged(
        tmp_path: Path, monkeypatch, says: str | None, attempts: int, told: str) -> None:
    # Lane run 24 (2026-12-09): a restart of the model proxy closed the second attempt's stream after its
    # work passed the check, and the work was undone. Lane run 28 (2026-12-11): another request cut
    # the third attempt's last reply; kept but never judged, its passing work was broken by the fourth.
    # With no answer from the judge, the retry carries on from the stop.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[str] = []
    judged: list[str] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        app = cwd / "app.txt"
        seen.append(app.read_text() if app.exists() else "")
        app.write_text("app that passes the check\n" if len(seen) == 1 else "app, version 2\n")
        return "worked on app.txt"

    def judge(prompt, cwd):
        judged.append(prompt)
        return says if says and len(seen) == 1 else "VERDICT: pass\nBLOCKING: none\nFOLLOW-UP: none"

    run_tier = coder.run_tier

    def cut_first(tier, prompt, **kw):
        step = run_tier(tier, prompt, **kw)
        if len(seen) == 1 and not kw.get("read_only"):
            step = dataclasses.replace(step, ok=False, exit_code=1, trigger=None,
                                       text="ECONNRESET: The socket connection was closed unexpectedly.")
        elif len(seen) == 1 and says is None:
            step = dataclasses.replace(step, ok=False, exit_code=1, text="no answer")
        return step

    monkeypatch.setattr(coder, "run_tier", cut_first)
    runner = fake_claude(plan, act=act, judge=judge)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=1),
                               runner=runner, check=[sys.executable, "-c", "pass"])
    assert result.tasks[0].status == "done", result.as_dict()
    assert len(seen) == attempts, result.as_dict()
    assert "stopped before its report" in judged[0] and "ECONNRESET" in judged[0]
    if attempts == 2:
        assert seen[1] == "app that passes the check\n", "the cut-off attempt's work was thrown away"
        retry = [p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p
                 and "the clean-up" not in p][1]
        assert told in retry and "still in the repository" in retry and "undone" not in retry


def test_an_attempt_whose_check_failed_keeps_its_work_on_a_same_tier_retry(tmp_path: Path) -> None:
    # Lane run 20 (2026-12-07): a greenfield run had no check, and a check the planner names will fail on
    # early attempts; undoing hours of a local model's work for a failing build throws away what the
    # retry needs to fix.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[bool] = []

    def act(model, prompt, cwd):
        seen.append((cwd / "app.txt").exists())
        (cwd / "app.txt").write_text(model)
        return "wrote app.txt"

    runner = fake_claude(plan, act=act)
    check = [sys.executable, "-c", "import pathlib, sys; sys.exit(len(sys.argv) and 1)"]
    coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=1),
                      runner=runner, check=check)
    assert seen[:2] == [False, True], "a retry did not start from the work whose check failed"
    retry = [p for p in runner.prompts if "write app.txt" in p and "You are reviewing" not in p
             and "the clean-up" not in p][1]
    assert "check failed" in retry and "still in the repository" in retry and "undone" not in retry


def test_each_unfinished_attempt_goes_on_from_the_one_before(tmp_path: Path, monkeypatch) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[str] = []

    def act(model, prompt, cwd):
        app = cwd / "app.txt"
        seen.append(app.read_text() if app.exists() else "")
        app.write_text(f"work {len(seen)}\n")
        return "worked on app.txt"

    run_tier = coder.run_tier

    def crashed_second(tier, prompt, **kw):
        step = run_tier(tier, prompt, **kw)
        return dataclasses.replace(step, ok=False) if len(seen) == 2 and not kw.get("read_only") else step

    monkeypatch.setattr(coder, "run_tier", crashed_second)
    check = [sys.executable, "-c", "import pathlib, sys; sys.exit(pathlib.Path('app.txt').read_text() != 'work 3\\n')"]
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=2),
                               runner=fake_claude(plan, act=act), check=check)
    assert result.tasks[0].status == "done", result.as_dict()
    assert seen[:3] == ["", "work 1\n", "work 2\n"], "a retry did not start from the work before it"


def test_a_failed_check_retried_on_another_tier_still_resets(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write app.txt"}]}
    seen: list[bool] = []

    def act(model, prompt, cwd):
        seen.append((cwd / "app.txt").exists())
        (cwd / "app.txt").write_text(model)
        return "wrote app.txt"

    check = [sys.executable, "-c", "import sys; sys.exit(1)"]
    coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(),
                      runner=fake_claude(plan, act=act), check=check)
    assert seen[:2] == [False, False], "a retry on another rung started from work whose check failed"


def test_a_planner_names_the_check_of_a_run_that_has_none(tmp_path: Path) -> None:
    # Lane run 20 (2026-12-07): a greenfield run had no --check, so nothing ran the build and the judge
    # named requirements a round late. The planner's own command is the run's check from the first task.
    root = repo(tmp_path)
    plan = {"check": "test -f ok.txt",
            "tasks": [{"title": "build", "tier": "haiku", "instruction": "write ok.txt"}]}
    seen: list[bool] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        seen.append((cwd / "junk.txt").exists())
        (cwd / ("ok.txt" if len(seen) > 1 else "junk.txt")).write_text(model)
        return "worked"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(same_tier_retries=1),
                               runner=runner)
    assert result.ok, result.as_dict()
    assert seen == [False, True], "the failing attempt's work was not kept for the retry"
    assert result.check == "test -f ok.txt" and result.as_dict()["check"] == "test -f ok.txt"
    by_role: dict[str, list[str]] = {}
    for (role, _), prompt in zip(runner.calls, runner.prompts):
        by_role.setdefault(role, []).append(prompt)
    planner = by_role["plan"][0]
    assert '"check"' in planner and str(coder.CHECK_TIMEOUT_S) in planner and "must make it pass" in planner
    assert len(by_role["task"]) == 2 and len(by_role["judge"]) == 1, "the failing attempt reached the judge"
    assert all("`sh -c 'test -f ok.txt'`" in p or "`sh -c test -f ok.txt`" in p
               for p in by_role["task"] + by_role["judge"])
    assert "failed after it" in by_role["task"][1] and "test -f ok.txt" in by_role["task"][1]


def test_a_build_plan_that_names_no_check_is_asked_for_one_once(tmp_path: Path) -> None:
    # Lane run 41 (2026-12-16): the local planner's tasks said "the run's check must pass", but its plan named
    # none, so no build ran after any task and only the local reviewer's reading graded 14 hours of work.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "kind": "build", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    plans = [p for (role, _), p in zip(runner.calls, runner.prompts) if role == "plan"]
    assert len(plans) == 2, "a build plan with no check was not sent back"
    assert "names no top-level" in plans[1]
    assert result.ok and result.check == "", "a plan still without a check after one ask must run as it is"


def test_a_plan_with_nothing_to_build_is_not_asked_for_a_check(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "notes", "tier": "haiku", "kind": "adopt", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    assert [role for role, _ in runner.calls].count("plan") == 1 and result.ok


def test_the_owners_check_is_never_replaced_by_the_planners(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"check": "test -f never.txt",
            "tasks": [{"title": "build", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner,
                               check=[sys.executable, "-c", "pass"])
    assert result.ok, result.as_dict()
    assert result.check == ""
    assert not any("never.txt" in p for p in runner.prompts)
    assert "Name the run's check" not in runner.prompts[0]


def test_a_plans_check_that_is_not_a_command_string_is_ignored(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"check": ["test", "-f", "x"], "tasks": [{"title": "t", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(),
                               runner=fake_claude(plan, act=act))
    assert result.ok and result.check == ""


def test_the_lane_tier_with_any_locals_limits_has_its_reply_cap() -> None:
    # Lane run 13 (2026-12-05) on tiiny-helped, whose limits are any-local's (D.182), lost whole-file
    # writes cut at omp's 4096 tokens: any-local's cap had gone to 16384 and this tier's had not.
    tier = coder.load_catalogue(coder.TIERS).tier("tiiny-helped")
    entry = (coder.REPO / "surface" / "omp-door-models.yml").read_text().split("- id: any-local\n")[1].split("- id:")[0]
    cap = re.search(r"\n\s+maxTokens: (\d+)\n", entry)
    assert cap and tier.omp_model.get("maxTokens") == int(cap.group(1)) == 16384


def test_an_undone_attempt_is_kept_as_a_commit_off_the_branch(tmp_path: Path) -> None:
    # The bench graded rejected work as the untouched start state; it must be able to grade the work.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "hard", "tier": "haiku", "instruction": "write ok.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "broken.txt").write_text(model)
        return f"{model} tried"

    runner = fake_claude(plan, act=act, judge=lambda prompt, cwd: "VERDICT: fail\nWHY: no ok.txt.")
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    task = result.tasks[0]
    assert task.status == "failed" and len(task.attempts) == 3
    assert not (root / "broken.txt").exists(), "the branch still holds rejected work"
    for attempt in task.attempts:
        assert attempt.kept, "a rejected attempt with a change kept no commit"
        assert coder.git(root, "show", f"{attempt.kept}:broken.txt") == attempt.tier
        assert attempt.kept not in coder.git(root, "log", "--format=%H")
    assert result.as_dict()["tasks"][0]["attempts"][0]["kept"] == task.attempts[0].kept


def test_an_environment_an_agent_installed_stays_out_of_every_commit_and_outlives_an_undo(tmp_path: Path) -> None:
    # Lane run 13 (2026-12-05) installed 2.8 GB of packages into /repo/tools: the judge's diff,
    # the rejected attempt's commit and the branch would each have carried it. A conda prefix
    # and a Python venv, each known by the file its installer leaves.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write a.txt"}]}
    envs = {"tools": "conda-meta/history", "build/env": "pyvenv.cfg"}
    found: list[bool] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        found.append(all((cwd / env / "bin" / "tool").exists() for env in envs))
        for env, marker in envs.items():
            (cwd / env / marker).parent.mkdir(parents=True, exist_ok=True)
            (cwd / env / marker).write_text("made by the installer\n")
            (cwd / env / "bin").mkdir(exist_ok=True)
            (cwd / env / "bin" / "tool").write_text("compiler\n")
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    diffs: list[str] = []

    def judge(prompt, cwd):
        diffs.append(prompt)
        return "VERDICT: fail\nWHY: try again." if len(diffs) == 1 else "VERDICT: pass\nWHY: ok."

    runner = fake_claude(plan, act=act, judge=judge)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    task = result.tasks[0]
    assert task.status == "done" and len(task.attempts) == 2, result.as_dict()
    assert found == [False, True], "the undo deleted the environment the first attempt installed"
    assert len(diffs) == 2 and all("a.txt" in d and "bin/tool" not in d for d in diffs)
    for commit in (task.attempts[0].kept, task.commit, "HEAD"):
        assert commit
        assert coder.git(root, "ls-tree", "-r", "--name-only", commit).split() == ["README", "a.txt"], commit
    assert all((root / env / "bin" / "tool").exists() for env in envs)


def test_an_environment_is_listed_once_in_a_linked_worktrees_shared_exclude(tmp_path: Path) -> None:
    # A linked worktree's `info/exclude` is its main checkout's, so every line the lane adds stays there.
    root = repo(tmp_path)
    work = tmp_path / "wt"
    coder.git(root, "worktree", "add", "-q", "-b", "wt", str(work))
    for marker in coder.ENVIRONMENT_MARKERS:  # one folder holding both kinds of marker
        (work / "env" / marker).parent.mkdir(parents=True, exist_ok=True)
        (work / "env" / marker).write_text("made by the installer\n")
    coder.keep_out_environments(work)
    coder.keep_out_environments(work)
    exclude = Path(coder.git(work, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude").strip())
    lines = exclude.read_text().splitlines()
    assert lines.count("/env/") == 1 and lines.count("__pycache__/") == 1


def test_an_environment_the_attempts_own_gitignore_hid_outlives_an_undo(tmp_path: Path) -> None:
    # Lane run 17 (2026-12-05): the first attempt installed a validation layer into /repo/.env2
    # and listed it in its own .gitignore. The undo reset that .gitignore away, then `git clean`
    # deleted the environment, so the last attempt debugged crashes without the tool.
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "build", "tier": "haiku", "instruction": "write a.txt"}]}
    found: list[bool] = []

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        found.append((cwd / ".env2" / "bin" / "tool").exists())
        (cwd / ".env2" / "conda-meta").mkdir(parents=True, exist_ok=True)
        (cwd / ".env2" / "conda-meta" / "history").write_text("made by the installer\n")
        (cwd / ".env2" / "bin").mkdir(exist_ok=True)
        (cwd / ".env2" / "bin" / "tool").write_text("validation layer\n")
        (cwd / ".gitignore").write_text(".env2/\n")
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    verdicts = iter(["VERDICT: fail\nWHY: try again.", "VERDICT: pass\nWHY: ok."])
    runner = fake_claude(plan, act=act, judge=lambda prompt, cwd: next(verdicts))
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    assert result.tasks[0].status == "done" and len(result.tasks[0].attempts) == 2, result.as_dict()
    assert found == [False, True], "the undo deleted the environment the attempt's .gitignore had hidden"


def ledger() -> list[dict]:
    return [json.loads(line) for f in sorted(coder.USAGE.glob("*.jsonl")) for line in f.read_text().splitlines()]


def test_every_attempt_leaves_one_ledger_row_whatever_its_verdict(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "hard", "tier": "haiku", "instruction": "write ok.txt", "class": "python-cli"}]}

    def act(model, prompt, cwd):
        (cwd / ("ok.txt" if model == "sonnet" else "broken.txt")).write_text(model)
        return f"{model} tried"

    def judge(prompt, cwd):
        return "VERDICT: pass\nWHY: ok." if "ok.txt" in prompt.split("The change it made")[1] else (
            "VERDICT: fail\nWHY: ok.txt was never written.")

    coder.orchestrate("the goal\nmore of it", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(),
                      runner=fake_claude(plan, act=act, judge=judge), check=[sys.executable, "-c", "pass"])
    rows = ledger()
    assert [(r["tier"], r["check"], r["verdict"]) for r in rows] == [
        ("haiku", "pass", "reject"), ("sonnet", "pass", "keep")]
    first = rows[0]
    assert first["goal"] == "the goal" and first["task"] == "hard" and first["class"] == "python-cli"
    assert first["reason"] == "ok.txt was never written." and first["control"] is False
    assert first["model"] == "haiku" and first["runner"] == "claude" and first["skill"] is None
    assert set(first) >= {"at", "host", "skill_source", "skill_state", "cost_usd", "seconds", "session"}
    # One file per box: Syncthing cannot merge a file two boxes append to.
    assert [f.name for f in coder.USAGE.glob("*.jsonl")] == [f"{os.uname().nodename}.jsonl"]


def test_the_judge_holds_a_task_to_pronis_s_rules_only_in_pronis(tmp_path: Path) -> None:
    # Lane runs 20 and 22: judges of a project built from nothing failed its scene for
    # constants that this system's "a number is a setting" rule forbids.
    def judged(root: Path) -> tuple[str, str]:
        plan = {"tasks": [{"title": "t", "tier": "opus", "instruction": "write ok.txt"}]}
        tasks: list[str] = []
        verdicts: list[str] = []

        def act(model, prompt, cwd):
            tasks.append(prompt)
            (cwd / "ok.txt").write_text("ok")
            return "did it"

        def judge(prompt, cwd):
            verdicts.append(prompt)
            return "VERDICT: pass\nWHY: ok."

        coder.orchestrate("g", cwd=root, session_dir=root.parent / f"s-{root.name}", catalogue=catalogue(),
                          runner=fake_claude(plan, act=act, judge=judge), check=[sys.executable, "-c", "pass"])
        assert tasks and verdicts
        return tasks[0], verdicts[0]

    (tmp_path / "elsewhere").mkdir()
    elsewhere = repo(tmp_path / "elsewhere")
    task, verdict = judged(elsewhere)
    assert "## Build" in task
    assert "## Build" not in verdict and "these rules" not in verdict
    # On this system's own repo the judge holds the task to them: test_every_agent_that_edits_or_grades_gets_the_build_rules_and_the_planner_all_of_them.


def test_the_judge_holds_a_task_to_the_goal_it_serves(tmp_path: Path) -> None:
    # Lane run 42: the planner wrote a wrong Burley formula into the task, and the judge, shown only the task,
    # passed the code that followed it although the goal named the model.
    goal = "Shade the spheres with the Burley diffuse model."
    plan = {"tasks": [{"title": "t", "tier": "opus", "instruction": "write ok.txt"}]}
    verdicts: list[str] = []

    def act(model, prompt, cwd):
        (cwd / "ok.txt").write_text("ok")
        return "did it"

    def judge(prompt, cwd):
        verdicts.append(prompt)
        return "VERDICT: pass\nWHY: ok."

    coder.orchestrate(goal, cwd=repo(tmp_path), session_dir=tmp_path / "s", catalogue=catalogue(),
                      runner=fake_claude(plan, act=act, judge=judge), check=[sys.executable, "-c", "pass"])
    task_verdicts = [v for v in verdicts if "You are reviewing one task" in v]
    assert task_verdicts
    assert goal in task_verdicts[0] and "contradicts the goal" in task_verdicts[0]


def test_a_judge_naming_where_the_work_differs_from_the_goal_fails_it(tmp_path: Path) -> None:
    # Lane run 43: the judge, shown the goal, named the Burley term the task's signature forced away from
    # the goal's model, called it "forced by the task, so acceptable", and passed it.
    goal = "Shade the spheres with the Burley diffuse model."
    plan = {"tasks": [{"title": "t", "tier": "opus", "instruction": "write D_Burley(dotNL, dotNV, roughness)"}]}
    prompts: list[str] = []

    def judge(prompt, cwd):
        if (cwd / "pbr.frag").read_text() != "attempt 1":
            return "VERDICT: pass\nBLOCKING: none\nGOAL: none\nFOLLOW-UP: none"
        return ("VERDICT: pass\n\nBLOCKING: none\n\nGOAL:\n- `D_Burley` uses `dotNL` as the `f90` proxy where canonical"
                " Burley uses `dotLH`; forced by the fixed 3-param signature the task mandated, so acceptable.\n\n"
                "FOLLOW-UP: none")

    def act(model, prompt, cwd):
        prompts.append(prompt)
        if "the clean-up" not in prompt:
            (cwd / "pbr.frag").write_text(f"attempt {len(prompts)}")
        return "did it"

    result = coder.orchestrate(goal, cwd=repo(tmp_path), session_dir=tmp_path / "s",
                               catalogue=catalogue(same_tier_retries=1), runner=fake_claude(plan, act=act, judge=judge),
                               check=[sys.executable, "-c", "pass"])
    attempts = result.tasks[0].attempts
    assert [a.verdict for a in attempts] == ["fail", "pass"]
    assert "dotLH" in attempts[0].why and "differs from the goal" in attempts[0].why
    assert "dotLH" in prompts[1]
    assert "follow the goal" in prompts[0]


def test_the_agents_keep_a_graphical_programs_window_as_its_default() -> None:
    # Lane run 43's plan turned the fork's window off by default to check it without a display:
    # the showcase it delivered rendered ten seconds to nowhere and exited.
    assert "stays its default" in coder.agents_environment(web=True)


def test_a_failing_check_rejects_an_attempt_without_asking_the_judge(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "t", "tier": "opus", "instruction": "do it"}]}

    def act(model, prompt, cwd):
        (cwd / "x.txt").write_text("x")
        return "did it"

    runner = fake_claude(plan, act=act)
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner,
        check=[sys.executable, "-c", "raise SystemExit('the suite is red')"],
    )
    assert result.tasks[0].status == "failed"
    assert "judge" not in [role for role, _ in runner.calls]
    assert "the suite is red" in result.tasks[0].attempts[0].why
    assert not result.ok and "rejected on every tier" in result.reason
    assert not (root / "x.txt").exists()


def test_a_spent_subscription_stops_the_run_instead_of_climbing_the_ladder(tmp_path: Path) -> None:
    # haiku, sonnet and opus share one subscription limit, so climbing costs minutes and
    # changes nothing (measured 2026-09-15, mid-benchmark).
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "t", "tier": "haiku", "instruction": "do it"}]}

    def runner(argv, **kwargs):
        if "You are the planner" in kwargs["input"]:
            return subprocess.CompletedProcess(argv, 0, stream(json.dumps(plan)), "")
        return subprocess.CompletedProcess(
            argv, 1, stream("You've hit your session limit · resets 12:20am", is_error=True), ""
        )

    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    assert [a.tier for a in result.tasks[0].attempts] == ["haiku"]
    assert result.tasks[0].status == "blocked"
    assert "session limit" in result.reason and not result.ok


def recorded_waits(slept: list[float]):
    """A `time.sleep` that records the lane's waits and really sleeps the short ones.

    `coder.time` is the `time` module, so a patched sleep reaches every caller: `subprocess`'s wait with a
    timeout polls with sleeps of a millisecond and up, which a no-op turned into thousands of entries."""
    real = time.sleep

    def sleep(seconds: float) -> None:
        if seconds >= 1:
            slept.append(seconds)
        else:
            real(seconds)
    return sleep


def judge_on_spent_subscription(spent: int, resets_in_s: int):
    """A claude whose judge meets the subscription's 5-hour limit `spent` times (the
    fifteenth lane run's words and rate_limit_event, 2026-12-05), then keeps the task."""
    plan = {"tasks": [{"title": "t", "tier": "haiku", "instruction": "write a.txt"}]}
    seen = {"judged": 0, "acted": 0}

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing to tidy"
        seen["acted"] += 1
        (cwd / "a.txt").write_text("built\n")
        return "wrote a.txt"

    fake = fake_claude(plan, act=act)

    def runner(argv, **kwargs):
        if "You are reviewing one task" in kwargs["input"]:
            seen["judged"] += 1
            if seen["judged"] <= spent:
                event = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "unifiedWindows": {
                    "five_hour": {"utilization": 1.03, "resetsAt": int(time.time()) + resets_in_s, "status": "rejected"},
                    "seven_day": {"utilization": 0.15, "resetsAt": int(time.time()) + 400_000, "status": "allowed"}}}}
                said = stream("You've hit your 5-hour limit · resets 3:10pm (Europe/Brussels)", is_error=True)
                return subprocess.CompletedProcess(argv, 1, json.dumps(event) + "\n" + said, "")
        return fake(argv, **kwargs)

    return plan, seen, runner


@pytest.mark.parametrize("said", ["none", "None.", "- none", "* **None**", "None found.", "n/a", "N/A.",
                                  "None, the change is complete", "No defects found.", ""])
def test_a_judge_list_that_says_it_is_empty_in_any_of_its_ways_is_empty(said: str) -> None:
    text = f"BLOCKING: {said}\nVERDICT: pass\nWHY: fine"
    assert coder._judge_list(text, "BLOCKING") == ""


def test_a_judge_list_that_names_a_defect_is_kept() -> None:
    text = "BLOCKING:\n- None of the new code is tested.\n- nonexistent.py is imported\nVERDICT: fail"
    assert coder._judge_list(text, "BLOCKING") == "- None of the new code is tested.\n- nonexistent.py is imported"


def test_a_judge_that_meets_the_subscription_limit_waits_for_the_reset_and_judges_the_same_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lane run 15: the local agent finished its task in 166 minutes and its check passed, then
    # the judge met the 5-hour limit; counted as a rejection, the run failed with the work done.
    root = repo(tmp_path)
    _, seen, runner = judge_on_spent_subscription(spent=2, resets_in_s=600)
    slept: list[float] = []
    monkeypatch.setattr(coder.time, "sleep", recorded_waits(slept))
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner,
                               check=[sys.executable, "-c", "pass"])
    assert result.tasks[0].status == "done" and seen == {"judged": 3, "acted": 1}
    assert len(slept) == 2 and all(600 <= s <= 600 + 120 for s in slept)
    assert (root / "a.txt").read_text() == "built\n"


def test_a_judge_still_limited_after_the_longest_wait_blocks_the_task_and_keeps_its_work_as_a_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = repo(tmp_path)
    _, seen, runner = judge_on_spent_subscription(spent=99, resets_in_s=4000)
    slept: list[float] = []
    monkeypatch.setattr(coder.time, "sleep", recorded_waits(slept))
    lane = dataclasses.replace(catalogue(same_tier_retries=1), quota_wait_s=6000)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=lane, runner=runner,
                               check=[sys.executable, "-c", "pass"])
    assert result.tasks[0].status == "blocked" and seen["acted"] == 1
    assert sum(slept) <= 6000 and len(slept) == 2
    assert "5-hour limit" in result.reason and not result.ok
    # Unjudged work is not left in the tree for the clean-up to carry into the result; the attempt keeps it.
    assert not (root / "a.txt").exists() and not coder.git(root, "status", "--porcelain").strip()
    assert coder.git(root, "show", f"{result.tasks[0].attempts[-1].kept}:a.txt") == "built\n"


def test_how_long_a_run_waits_for_the_subscription_limit_is_a_setting(tmp_path: Path) -> None:
    shipped = coder.load_catalogue()
    assert shipped.quota_wait_s == 6 * 3600
    toml = tmp_path / "tiers.toml"
    toml.write_text(coder.TIERS.read_text().replace("quota_wait_s = 21600", "quota_wait_s = 0"))
    assert coder.load_catalogue(toml).quota_wait_s == 0
    toml.write_text(coder.TIERS.read_text().replace("quota_wait_s = 21600", "quota_wait_s = -1"))
    with pytest.raises(coder.CoderError, match="quota_wait_s"):
        coder.load_catalogue(toml)


def test_how_often_a_pinned_run_retries_a_task_is_a_setting(tmp_path: Path) -> None:
    assert coder.load_catalogue().pinned_retries == 3
    toml = tmp_path / "tiers.toml"
    toml.write_text(coder.TIERS.read_text().replace("pinned_retries = 3", "pinned_retries = 0"))
    assert coder.load_catalogue(toml).pin(coder="haiku").attempts("haiku") == ["haiku"]
    toml.write_text(coder.TIERS.read_text().replace("pinned_retries = 3", "pinned_retries = -1"))
    with pytest.raises(coder.CoderError, match="pinned_retries"):
        coder.load_catalogue(toml)


def test_a_plan_naming_an_unknown_tier_is_sent_back_once_then_refused(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "t", "tier": "gpt-9", "instruction": "do it"}]}
    runner = fake_claude(plan, act=lambda *a: "")
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    assert [role for role, _ in runner.calls] == ["plan", "plan"]
    assert not result.tasks and "gpt-9" in result.reason


def test_a_given_plan_is_run_as_written_and_no_planner_is_asked(tmp_path: Path) -> None:
    root = repo(tmp_path)
    planners = {"tasks": [{"title": "the planner's", "tier": "haiku", "instruction": "write b.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text("given\n")
        return "wrote a.txt"

    runner = fake_claude(planners, act=act)
    given = '{"tasks": [{"title": "given", "tier": "haiku", "instruction": "write a.txt"}]}'
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner, plan=given
    )
    assert "plan" not in [role for role, _ in runner.calls]
    assert [(t.title, t.status) for t in result.tasks] == [("given", "done")]
    # A given plan the lane cannot run is refused like a planner's, never re-asked.
    bad = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s2", catalogue=catalogue(), runner=runner, plan="no json"
    )
    assert not bad.tasks and "no usable plan" in bad.reason
    assert "plan" not in [role for role, _ in runner.calls]


def test_a_given_plan_may_name_any_catalogue_skill_whatever_memory_offers_today(tmp_path: Path, monkeypatch) -> None:
    # The memory search behind the offered skills runs again at replay and can miss a skill the
    # plan was written with: a replayed plan naming one was refused (run N rerun, 2026-11-24).
    root = repo(tmp_path)
    skill(tmp_path / "skills", "foo", "foo text")
    monkeypatch.setattr(coder, "SKILL_ROOTS", ((tmp_path / "skills", "curated"),))
    monkeypatch.setenv("PRONIS_CLAUDE_CONFIG_DIR", str(tmp_path / "no-profile"))
    assert "foo" in coder.skill_catalogue() and not coder.memory_hits("g").skills

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text("given\n")
        return "wrote a.txt"

    given = '{"tasks": [{"title": "given", "tier": "haiku", "instruction": "write a.txt", "skill": "foo"}]}'
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=fake_claude({}, act=act), plan=given
    )
    assert [(t.title, t.status, t.skill) for t in result.tasks] == [("given", "done", "foo")], result.reason


def test_a_pinned_coding_tier_runs_every_task_and_never_climbs() -> None:
    pinned = catalogue(same_tier_retries=1).pin(planner="sonnet", coder="haiku")
    assert pinned.planner == "sonnet"
    # The planner is offered the pinned tier alone, and a plan naming another is held to it.
    assert [t.name for t in pinned.offered()] == ["haiku"]
    plan = coder.parse_plan('{"tasks": [{"title": "t", "tier": "opus", "instruction": "x"}]}', pinned)
    assert plan[0].tier == "haiku"
    # With no rung above it, the pinned tier is retried `pinned_retries` times instead
    # (lane run 16's task died at its second attempt, its retry fixing what the judge named).
    assert pinned.attempts("haiku") == ["haiku"] * (1 + pinned.pinned_retries)
    assert dataclasses.replace(pinned, pinned_retries=1).attempts("haiku") == ["haiku", "haiku"]
    # Nothing picked is today's run: the plan picks, the ladder climbs.
    assert catalogue().pin() == catalogue()


def test_a_pick_the_lane_cannot_run_is_refused_before_any_agent_runs() -> None:
    tiers = {**catalogue().tiers, "omp-x": coder.Tier("omp-x", "omp", "hai/x", "x")}
    base = dataclasses.replace(catalogue(), tiers=tiers)
    with pytest.raises(coder.CoderError, match="gpt-9"):
        base.pin(coder="gpt-9")
    with pytest.raises(coder.CoderError, match="gpt-9"):
        base.pin(planner="gpt-9")
    # An omp planner runs read-only (`test_a_read_only_level_gets_a_read_only_repo...`).
    assert base.pin(planner="omp-x").planner == "omp-x"
    assert base.pin(coder="omp-x").offered()[0].name == "omp-x"


def test_the_tier_listing_says_which_tiers_may_plan(tmp_path: Path, capsys) -> None:
    assert coder.main(["--list-tiers"]) == 0
    listed = {t["name"]: t for t in json.loads(capsys.readouterr().out)["tiers"]}
    assert listed["opus"]["plans"] and listed["ctx-local"]["plans"]
    # An omp tier plans read-only (D.85).
    assert listed["openrouter-coder"]["plans"]
    assert listed["sonnet"]["model"] == "sonnet"


def test_the_command_line_plans_against_the_tiers_file_the_environment_names(tmp_path: Path, capsys,
                                                                            monkeypatch) -> None:
    # Lane run 30 (2026-12-11) set the tiers-file variable (PRONIS_TIERS_FILE) to move the local tier to another model, and the
    # agent still called the old one: `--tiers` defaulted to the tracked file and hid the variable.
    path = tmp_path / "tiers.toml"
    path.write_text(coder.TIERS.read_text(encoding="utf-8").replace('model = "sonnet"', 'model = "sonnet-x"'),
                    encoding="utf-8")
    monkeypatch.setenv("PRONIS_TIERS_FILE", str(path))
    assert coder.main(["--list-tiers"]) == 0
    listed = {t["name"]: t for t in json.loads(capsys.readouterr().out)["tiers"]}
    assert listed["sonnet"]["model"] == "sonnet-x"


def test_the_plan_is_found_in_prose_even_when_an_instruction_holds_braces() -> None:
    reply = 'Here it is.\n```json\n{"tasks": [{"title": "t", "tier": "haiku", ' \
            '"instruction": "print {x} in a ```fence```"}]}\n```\nthanks'
    plan = coder.parse_plan(reply, catalogue())
    assert plan[0].instruction == "print {x} in a ```fence```"


def test_a_repo_with_uncommitted_work_is_refused_before_any_agent_runs(tmp_path: Path) -> None:
    root = repo(tmp_path)
    (root / "owner-work.txt").write_text("not committed")
    runner = fake_claude({"tasks": []}, act=lambda *a: "")
    with pytest.raises(coder.CoderError, match="uncommitted"):
        coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    assert runner.calls == []
    assert (root / "owner-work.txt").exists()


def test_a_cleanup_that_breaks_the_check_is_undone(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "t", "tier": "haiku", "instruction": "write good.txt"}]}

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            (cwd / "good.txt").unlink()
            return "removed it, looked unused"
        (cwd / "good.txt").write_text("keep")
        return "wrote good.txt"

    check = [sys.executable, "-c", "import pathlib, sys; sys.exit(not pathlib.Path('good.txt').exists())"]
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=fake_claude(plan, act=act),
        check=check,
    )
    assert result.cleanup["kept"] is False
    assert (root / "good.txt").exists()
    assert result.ok


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))


# --- the context runner ------------------------------------------------------------


CTX = coder.Tier(name="ctx-local", runner="ctx", model="local", use_for="x")


def answer(*files: tuple[str, str], said: str = "changed it") -> str:
    blocks = "".join(f"{coder.CTX_OPEN}{path}\n{text}\n{coder.CTX_END}\n" for path, text in files)
    return f"{said}\n{blocks}"


def test_a_ctx_run_writes_the_files_it_answered_with_and_keeps_the_rest_as_its_handover(
    tmp_path: Path,
) -> None:
    (tmp_path / "thing.py").write_text("VALUE = 1\n")
    asked: dict = {}

    def ask(prompt, **kwargs):
        asked.update(kwargs, prompt=prompt)
        return answer(("thing.py", "VALUE = 2"), said="raised it to 2")

    step = coder.run_ctx(CTX, "edit thing.py", session_dir=tmp_path / "s", cwd=tmp_path, ask=ask)
    assert step.ok and (tmp_path / "thing.py").read_text() == "VALUE = 2\n"
    assert asked["model"] == "local"
    # The model is shown the file whole, and told it has nothing else.
    assert "VALUE = 1" in asked["prompt"] and "You have no tools" in asked["prompt"]
    assert step.handover.startswith("raised it to 2")
    assert "thing.py" in step.handover
    assert step.session_path is not None and "raised it to 2" in step.session_path.read_text()


def test_a_ctx_run_that_changed_nothing_is_not_ok(tmp_path: Path) -> None:
    """A model that answers about the task instead of doing it must not pass as a run
    that did it — the judge would then be grading an empty diff as the agent's work."""
    step = coder.run_ctx(
        CTX, "edit nothing", session_dir=tmp_path / "s", cwd=tmp_path,
        ask=lambda prompt, **kw: "REFUSE: I would have needed background/coder.py",
    )
    assert not step.ok and "REFUSE" in step.text


def test_a_ctx_run_writes_nothing_outside_the_repository(tmp_path: Path) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text("untouched\n")
    repo = tmp_path / "repo"
    repo.mkdir()
    step = coder.run_ctx(
        CTX, "x", session_dir=tmp_path / "s", cwd=repo,
        ask=lambda prompt, **kw: answer(("../outside.py", "owned")),
    )
    assert not step.ok and "outside the repository" in step.text
    assert outside.read_text() == "untouched\n"


def test_a_ctx_run_never_rewrites_a_file_it_was_not_shown(tmp_path: Path) -> None:
    """The protocol is whole files, so a rewrite of a file the model never saw is a
    file written from a guess at its contents. New files are fine; blind ones are not."""
    (tmp_path / "named.py").write_text("shown = 1\n")
    (tmp_path / "other.py").write_text("keep = 1\n")
    step = coder.run_ctx(
        CTX, "edit named.py", session_dir=tmp_path / "s", cwd=tmp_path,
        ask=lambda prompt, **kw: answer(("other.py", "keep = 2")),
    )
    assert not step.ok and "never shown" in step.text
    assert (tmp_path / "other.py").read_text() == "keep = 1\n"


def test_a_ctx_run_may_create_a_file_the_task_asks_for(tmp_path: Path) -> None:
    step = coder.run_ctx(
        CTX, "add a test", session_dir=tmp_path / "s", cwd=tmp_path,
        ask=lambda prompt, **kw: answer(("tests/test_new.py", "def test_x():\n    assert True")),
    )
    assert step.ok and (tmp_path / "tests" / "test_new.py").read_text().startswith("def test_x")


def test_a_file_too_long_to_show_is_named_and_never_shown_in_part(tmp_path: Path) -> None:
    """Truncating it would be the dangerous option: the model answers with the whole
    file, so a model shown half of one deletes the other half."""
    (tmp_path / "huge.py").write_text("x = 1\n" * coder.CTX_FILE_MAX_CHARS)
    block = coder.ctx_context([Path("huge.py")], tmp_path)
    assert "too long to show" in block and "x = 1" not in block


def test_a_ctx_run_on_a_larger_window_shows_a_file_the_32k_sizes_only_name(
    tmp_path: Path, monkeypatch
) -> None:
    """The ladder's bottom rung answers on the Tiiny's 131072-token Qwen3.6 when one runs, so
    a file past the sizes set for the laptop's 32768-token model is still shown whole there."""
    asked: list[str] = []

    def window(path, *args, **kwargs):
        asked.append(path)
        return {"window": 131072}

    monkeypatch.setattr(coder, "context_call", window)
    (tmp_path / "big.py").write_text("x = 1\n" * (coder.CTX_FILE_MAX_CHARS // 6 + 100))
    seen: dict = {}

    def ask(prompt, **kwargs):
        seen["prompt"] = prompt
        return answer(("big.py", "x = 2"))

    coder.run_ctx(CTX, "edit big.py", session_dir=tmp_path / "s", cwd=tmp_path, ask=ask)
    assert asked == [f"/v1/window?model={CTX.model}"]
    assert "too long to show" not in seen["prompt"] and "x = 1" in seen["prompt"]


def test_a_window_context_cannot_give_or_only_guesses_small_keeps_the_32k_sizes() -> None:
    def refused(path, *args, **kwargs):
        raise RuntimeError("answered 404")

    assert coder.ctx_scale("any-local", call=refused) == 1.0
    assert coder.ctx_scale("any-local", call=lambda p: {"window": 8192}) == 1.0
    assert coder.ctx_scale("any-local", call=lambda p: {"window": 131072}) == 4.0


def test_an_unclosed_block_is_dropped_rather_than_written_half(tmp_path: Path) -> None:
    files, said = coder.parse_answer(f"here\n{coder.CTX_OPEN}a.py\nline one\nline two\n")
    assert files == {} and said == "here"


def test_a_read_only_ctx_run_writes_nothing_and_returns_what_the_model_said(
    tmp_path: Path,
) -> None:
    """How a planner or a judge sits on this rung: one completion, no protocol, no write."""
    (tmp_path / "thing.py").write_text("VALUE = 1\n")
    seen: dict = {}

    def ask(prompt, **kwargs):
        seen["prompt"] = prompt
        return answer(("thing.py", "VALUE = 9"), said="VERDICT: pass\nWHY: it is right")

    step = coder.run_ctx(
        CTX, "judge thing.py", session_dir=tmp_path / "s", cwd=tmp_path, read_only=True, ask=ask
    )
    assert step.ok and "VERDICT: pass" in step.text
    assert (tmp_path / "thing.py").read_text() == "VALUE = 1\n"
    assert "You have no tools" not in seen["prompt"]


def test_a_ctx_tier_goes_through_run_tier_and_is_recorded(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "thing.py").write_text("VALUE = 1\n")
    monkeypatch.setattr(coder, "ask_model", lambda prompt, **kw: answer(("thing.py", "VALUE = 2")))
    runs = tmp_path / "runs.jsonl"
    step = coder.run_tier(
        CTX, "edit thing.py", cwd=tmp_path, session_dir=tmp_path / "s", runs=runs, runner=None
    )
    assert step.ok
    assert json.loads(runs.read_text().splitlines()[0])["runner"] == "ctx"


def test_the_ladder_starts_harness_free() -> None:
    """The default: a small model gets its whole window for the task, and the run only
    climbs onto a harness where the model has context to spare for one (D.46)."""
    catalogue = coder.load_catalogue()
    assert catalogue.tier(catalogue.ladder[0]).runner == "ctx"
    assert not any(catalogue.tier(name).runner == "omp" for name in catalogue.ladder)


def test_a_refused_answer_leaves_the_repository_as_it_was(tmp_path: Path) -> None:
    """One answer, one outcome: half an answer written is a state neither the task
    nor the judge ever asked about."""
    (tmp_path / "named.py").write_text("ok = 1\n")
    step = coder.run_ctx(
        CTX, "edit named.py", session_dir=tmp_path / "s", cwd=tmp_path,
        ask=lambda prompt, **kw: answer(("named.py", "ok = 2"), ("/etc/passwd", "owned")),
    )
    assert not step.ok and (tmp_path / "named.py").read_text() == "ok = 1\n"


def skill(root: Path, name: str, body: str, description: str = "does a thing") -> Path:
    path = root / name / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(f"---\nname: {name}\ndescription: >\n  {description}\n  over two lines\n---\n\n{body}\n")
    return path


def test_a_skill_is_inlined_with_only_its_coding_sections(tmp_path: Path) -> None:
    path = skill(tmp_path, "tagged", "For all.\n\n## Use\n\n### Code\n\nRun it.\n\n### Research\n\nCite it.")
    body = coder.SkillRef("tagged", "curated", path, "does a thing").body()
    assert "Run it." in body and "For all." in body
    assert "Cite it." not in body and "### Code" not in body


def test_the_catalogue_finds_staged_curated_and_plugin_skills_and_the_first_root_wins(
    tmp_path: Path, monkeypatch
) -> None:
    staged, curated, plugin = tmp_path / "staged", tmp_path / "curated", tmp_path / "plugin"
    skill(staged, "draft", "staged text")
    skill(curated, "draft", "shadowed text")
    skill(curated, "mine", "curated text", "folded")
    skill(plugin / "skills", "theirs", "plugin text")
    monkeypatch.setattr(coder, "SKILL_ROOTS", ((staged, "drafted"), (curated, "curated")))
    coder.INSTALLED_PLUGINS.write_text(json.dumps({"plugins": {"p@m": [{"installPath": str(plugin)}]}}))
    found = coder.skill_catalogue()
    assert {n: (s.source, s.staged) for n, s in found.items()} == {
        "draft": ("drafted", True), "mine": ("curated", False), "theirs": ("published", False)}
    assert found["draft"].body() == "staged text"
    assert found["mine"].description == "folded over two lines"


def test_the_catalogue_reads_the_claude_profile_the_setting_names(tmp_path: Path, monkeypatch) -> None:
    profile, plugin = tmp_path / "claude-shared", tmp_path / "plugin"
    skill(profile / "skills", "foo", "profile text")
    skill(plugin / "skills", "bar", "plugin text")
    (profile / "plugins").mkdir()
    (profile / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"plugins": {"p@m": [{"installPath": str(plugin)}]}}))
    default = tmp_path / "default-skills"
    skill(default, "owners", "must not appear")
    monkeypatch.setattr(coder, "CLAUDE_SKILLS", default)
    monkeypatch.setattr(coder, "SKILL_ROOTS", ((default, "curated"),))
    monkeypatch.setenv("PRONIS_CLAUDE_CONFIG_DIR", str(profile))
    assert set(coder.skill_catalogue()) == {"foo", "bar"}
    # The headless child keeps the default config: its plugin-disable list ignores the profile.
    defaults = tmp_path / "installed_plugins.json"
    defaults.write_text(json.dumps({"plugins": {"d@m": []}}))
    monkeypatch.setattr(coder, "INSTALLED_PLUGINS", defaults)
    assert "d@m" in coder.claude_settings(tmp_path)["enabledPlugins"]
    assert "p@m" not in coder.claude_settings(tmp_path)["enabledPlugins"]


def test_a_plugin_the_folder_or_a_parent_switches_on_is_switched_off(tmp_path: Path, monkeypatch) -> None:
    # the repo's own `.claude/settings.json` loads dev; every claude run there read "not isolated".
    monkeypatch.setattr(coder, "INSTALLED_PLUGINS", tmp_path / "none.json")
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": {"dev@kit": True}}))
    (tmp_path / "sub" / ".claude").mkdir(parents=True)
    (tmp_path / "sub" / ".claude" / "settings.local.json").write_text(json.dumps({"enabledPlugins": {"x@y": True}}))
    (tmp_path / "sub" / ".claude" / "settings.json").write_text("not json")
    plugins = coder.claude_settings(tmp_path / "sub")["enabledPlugins"]
    assert plugins.get("dev@kit") is False and plugins.get("x@y") is False


def test_a_skill_the_learning_chain_installed_beside_curated_ones_is_still_drafted(
    tmp_path: Path, monkeypatch
) -> None:
    curated = tmp_path / "curated"
    skill(curated, "learned", "chain text")
    (curated / "learned" / ".hai-drafted").write_text("run r1\n")
    skill(curated, "mine", "curated text")
    monkeypatch.setattr(coder, "SKILL_ROOTS", ((curated, "curated"),))
    coder.INSTALLED_PLUGINS.write_text("{}")
    found = coder.skill_catalogue()
    assert {n: s.source for n, s in found.items()} == {"learned": "drafted", "mine": "curated"}


def fake_memory(tmp_path: Path, monkeypatch, answers: dict[str, list[dict]]) -> Path:
    """An executable standing in for `pronis-memory search`: answers by query prefix, logs each query."""
    log = tmp_path / "queries.log"
    script = tmp_path / "fake-pronis-memory"
    script.write_text(
        f"#!{sys.executable}\nimport json, sys\nq = sys.argv[2]\n"
        f"open({str(log)!r}, 'a').write(q + '\\n')\n"
        f"answers = {answers!r}\n"
        "print(json.dumps(next((v for k, v in answers.items() if q.startswith(k)), [])))\n"
    )
    script.chmod(0o755)
    monkeypatch.setattr(coder, "PRONIS_MEMORY", script)
    return log


def test_memory_hits_searches_skills_by_the_goal_when_no_kinds_are_named(tmp_path: Path, monkeypatch) -> None:
    log = fake_memory(tmp_path, monkeypatch, {
        "skill for:": [{"skill_name": "mine", "score": 0.9, "title": "skill: mine"}],
        "": [{"skill_name": "", "score": 0.8, "title": "code: x", "excerpt": "about x"},
             {"skill_name": "other", "score": 0.5, "title": "skill: other"}],
    })
    hits = coder.memory_hits("fix the layout")
    # The plain search is for notes; its skill hits are the long-goal noise the kinds replace.
    assert hits.available and hits.skills == ["mine"]
    assert [n["title"] for n in hits.notes] == ["code: x"]
    assert log.read_text().splitlines() == ["fix the layout", "skill for: fix the layout"]


def test_skills_are_searched_once_per_kind_and_every_kind_gets_a_turn(tmp_path: Path, monkeypatch) -> None:
    log = fake_memory(tmp_path, monkeypatch, {
        "skill for: css": [{"skill_name": f"css-{n}", "score": 0.9 - n / 10} for n in range(4)],
        "skill for: money": [{"skill_name": "decimals", "score": 0.5}],
        "": [],
    })
    hits = coder.memory_hits("a long goal", lambda: ["css layout", "money arithmetic"])
    assert log.read_text().splitlines() == ["a long goal", "skill for: css layout", "skill for: money arithmetic"]
    # A weaker hit for the second kind still beats the first kind's runners-up.
    assert hits.skills == ["css-0", "decimals", "css-1", "css-2", "css-3"]


def test_no_model_is_asked_for_kinds_when_the_memory_cannot_answer() -> None:
    asked: list[int] = []
    hits = coder.memory_hits("g", lambda: asked.append(1) or ["x"])
    assert not hits.available and asked == []


@pytest.mark.parametrize(("reply", "kinds"), [
    ('Here: {"kinds": ["tdd of a CLI", "  exact   money  "]}', ["tdd of a CLI", "exact money"]),
    ('{"kinds": ["a", "b", "c", "d", "e"]}', ["a", "b", "c", "d"]),
    ('{"kinds": [1, "", "ok"]}', ["ok"]),
    ('{"kinds": "not a list"}', []),
    ("no json at all", []),
])
def test_parse_kinds_keeps_only_usable_short_phrases(reply: str, kinds: list[str]) -> None:
    assert coder.parse_kinds(reply) == kinds


def test_a_memory_that_cannot_answer_is_unavailable_not_fatal() -> None:
    hits = coder.memory_hits("g")  # conftest points PRONIS_MEMORY at nothing
    assert not hits.available and hits.skills == []


def skilled_run(tmp_path: Path, plan: dict, monkeypatch, *, control_every: int = 5):
    staged = tmp_path / "skills" / "staged"
    skill(staged, "layout-fix", "Measure before you move anything.")
    monkeypatch.setattr(coder, "SKILL_ROOTS", ((staged, "drafted"),))
    root = repo(tmp_path)

    def act(model, prompt, cwd):
        if "the clean-up" in prompt:
            return "nothing"
        (cwd / f"{len(list(cwd.glob('*.txt')))}.txt").write_text(model)
        return "did it"

    runner = fake_claude(plan, act=act)
    cat = dataclasses.replace(catalogue(), skills=coder.SkillRules(control_every=control_every))
    result = coder.orchestrate("fix the layout", cwd=root, session_dir=tmp_path / "s", catalogue=cat,
                               runner=runner, check=[sys.executable, "-c", "pass"])
    return result, runner, root


def test_a_staged_skill_is_offered_without_memory_and_inlined_after_a_control_run(
    tmp_path: Path, monkeypatch
) -> None:
    plan = {"tasks": [{"title": "t", "tier": "haiku", "class": "cockpit-ui", "skill": "layout-fix",
                       "instruction": "fix it"}]}
    result, runner, root = skilled_run(tmp_path, plan, monkeypatch)
    [planner, control, _, skilled, *_] = runner.prompts
    assert "memory search was unavailable" in planner and "layout-fix (drafted, staged" in planner
    # The first skilled run of a skill is preceded by the same task without it.
    assert "<skill>" not in control and "Measure before you move anything." in skilled
    assert "name: layout-fix" not in skilled  # the frontmatter is not the skill
    [task] = result.tasks
    assert task.status == "done" and task.skill_state == "trial" and task.control["verdict"] == "pass"
    rows = ledger()
    assert [(r["control"], r["skill"], r["skill_state"]) for r in rows] == [
        (True, "layout-fix", None), (False, "layout-fix", "trial")]
    # The control was undone: only the skilled attempt and the start are in the history.
    assert coder.git(root, "log", "--format=%s").splitlines()[-2:] == ["task 1: t [haiku]", "start"]
    # The fold ran at the end: the skill has its trial page.
    assert [p.name.startswith("skill-trial-layout-fix-") for p in coder.PAGES.rglob("*.md")] == [True]


def test_no_control_between_the_every_th_runs(tmp_path: Path, monkeypatch) -> None:
    coder.record_attempt({"at": "2026-09-27T00:00:00+00:00", "skill": "layout-fix", "control": False,
                          "check": "pass", "verdict": "keep"})
    plan = {"tasks": [{"title": "t", "tier": "haiku", "skill": "layout-fix", "instruction": "fix it"}]}
    result, _, _ = skilled_run(tmp_path, plan, monkeypatch, control_every=5)
    assert not result.tasks[0].control
    assert [r["control"] for r in ledger()[1:]] == [False]


def test_a_plan_naming_an_unknown_skill_is_sent_back_once_then_refused(tmp_path: Path, monkeypatch) -> None:
    plan = {"tasks": [{"title": "t", "tier": "haiku", "skill": "made-up", "instruction": "fix it"}]}
    result, runner, _ = skilled_run(tmp_path, plan, monkeypatch)
    assert [role for role, _ in runner.calls] == ["plan", "plan"]
    assert not result.tasks and "made-up" in result.reason


@pytest.mark.parametrize("need", [{"name": "Bad Name", "docs": ["https://x"]}, {"name": "ok", "docs": []},
                                  {"name": "ok", "docs": ["file:///etc/passwd"]}])
def test_a_needs_skill_brief_learn_first_cannot_act_on_is_refused(need: dict) -> None:
    text = json.dumps({"tasks": [{"title": "t", "tier": "haiku", "instruction": "x", "needs_skill": need}]})
    with pytest.raises(coder.CoderError, match="needs_skill"):
        coder.parse_plan(text, catalogue())


def test_a_draft_that_fails_leaves_the_task_to_run_without_a_skill(tmp_path: Path, monkeypatch) -> None:
    plan = {"tasks": [{"title": "t", "tier": "haiku", "instruction": "fix it",
                       "needs_skill": {"name": "new-thing", "docs": ["https://docs.example/x"]}}]}
    result, runner, _ = skilled_run(tmp_path, plan, monkeypatch)
    [task] = result.tasks
    assert task.status == "done" and task.skill is None and "learn-first could not run" in task.draft_error
    assert "<skill>" not in runner.prompts[1]


def test_a_drafted_skill_is_run_as_a_trial_straight_away(tmp_path: Path, monkeypatch) -> None:
    staged = tmp_path / "drafts"
    script = tmp_path / "fake-pronis-research"
    script.write_text(
        f"#!{sys.executable}\nimport json, pathlib, sys\n"
        f"p = pathlib.Path({str(staged)!r}) / 'new-thing' / 'SKILL.md'\n"
        "p.parent.mkdir(parents=True)\n"
        "p.write_text('---\\nname: new-thing\\ndescription: d\\n---\\nRead the docs first.\\n')\n"
        "print(json.dumps({'name': 'new-thing', 'path': str(p), 'sources': sys.argv[sys.argv.index('--doc') + 1:]}))\n"
    )
    script.chmod(0o755)
    monkeypatch.setattr(coder, "PRONIS_RESEARCH", script)
    plan = {"tasks": [{"title": "t", "tier": "haiku", "instruction": "fix it",
                       "needs_skill": {"name": "new-thing", "docs": ["https://docs.example/x"]}}]}
    result, runner, _ = skilled_run(tmp_path, plan, monkeypatch, control_every=0)
    [task] = result.tasks
    assert (task.skill, task.skill_source, task.skill_state) == ("new-thing", "drafted", "trial")
    assert "Read the docs first." in runner.prompts[1]


def test_the_planner_sees_the_skills_found_for_each_kind_of_work(tmp_path: Path, monkeypatch) -> None:
    log = fake_memory(tmp_path, monkeypatch, {"skill for: test-driven": [{"skill_name": "tdd", "score": 0.8}],
                                             "": []})
    curated = tmp_path / "curated"
    skill(curated, "tdd", "Red, green, refactor.", "test-driven development")
    monkeypatch.setattr(coder, "SKILL_ROOTS", ((curated, "curated"),))
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "t", "tier": "haiku", "skill": "tdd", "instruction": "fix it"}]}

    def act(model, prompt, cwd):
        (cwd / "x.txt").write_text("x")
        return "did it"

    runner = fake_claude(plan, act=act, kinds=["test-driven development of a CLI"])
    result = coder.orchestrate("a long goal", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(),
                               runner=runner, check=[sys.executable, "-c", "pass"])
    # The kinds are named on the judge's tier, before the plan, and recorded on the result.
    assert runner.calls[:2] == [("kinds", "haiku"), ("plan", "opus")]
    # Only the plan reaches the web: naming kinds and judging a diff read what they are handed.
    web = ["WebFetch" in t for t in runner.tools]
    assert web[1] and not web[0] and not any(web[2:])
    assert result.kinds == ["test-driven development of a CLI"]
    assert "skill for: test-driven development of a CLI" in log.read_text().splitlines()
    assert "- tdd (curated;" in runner.prompts[1]
    assert result.tasks[0].skill == "tdd" and result.tasks[0].status == "done"


def test_every_agent_that_edits_or_grades_gets_the_build_rules_and_the_planner_all_of_them(
        tmp_path: Path) -> None:
    build, verify = coder.engineering("Build"), coder.engineering("Plan and verify")
    build_here, verify_here = coder.engineering("Build in this system"), coder.engineering("Plan and verify in this system")
    assert build.count("\n- ") >= 5 and verify.count("\n- ") >= 3
    assert build_here.count("\n- ") >= 2 and verify_here.count("\n- ") >= 2
    # Lane run 13's judge, grading a fork of another project, asked for this system's install.sh.
    assert "install.sh" not in build and "`machine/install/install.sh`" in build_here
    root = repo(tmp_path)
    # A run on this system's own repo: elsewhere its judge is not given them (test_the_judge_holds_a_task_to_pronis_s_rules_only_in_pronis).
    (root / "machine" / "alignment").mkdir(parents=True)
    (root / "machine" / "alignment" / "ENGINEERING.md").write_text("# rules\n")
    coder.git(root, "add", "-A")
    coder.git(root, "commit", "-qm", "rules")
    plan = {"tasks": [{"title": "t", "tier": "haiku", "instruction": "write x.txt"}]}

    def act(model, prompt, cwd):
        (cwd / ("README" if "the clean-up" in prompt else "x.txt")).write_text(model)
        return "did it"

    runner = fake_claude(plan, act=act)
    coder.orchestrate("a goal", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(),
                      runner=runner, check=[sys.executable, "-c", "pass"])
    by_role = dict(zip((role for role, _ in runner.calls), runner.prompts))
    assert set(by_role) >= {"plan", "task", "judge", "cleanup"}
    assert all(part in by_role["plan"] for part in (build, build_here, verify, verify_here))
    for role in ("task", "judge", "cleanup"):
        assert build in by_role[role] and build_here in by_role[role], role
        assert verify not in by_role[role] and verify_here not in by_role[role], role


def test_a_project_outside_pronis_gets_the_general_rules_and_none_of_pronis_s_own(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "t", "tier": "haiku", "instruction": "write x.txt"}]}

    def act(model, prompt, cwd):
        (cwd / ("README" if "the clean-up" in prompt else "x.txt")).write_text(model)
        return "did it"

    runner = fake_claude(plan, act=act)
    coder.orchestrate("a goal", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(),
                      runner=runner, check=[sys.executable, "-c", "pass"])
    by_role = dict(zip((role for role, _ in runner.calls), runner.prompts))
    for role in ("plan", "task", "cleanup"):
        assert coder.engineering("Build") in by_role[role], role
        assert "in this system\n" not in by_role[role] and "install.sh" not in by_role[role], role
    assert coder.engineering("Plan and verify") in by_role["plan"]


def test_a_sidecar_or_addon_is_pronis_wherever_it_is_checked_out(tmp_path: Path, monkeypatch) -> None:
    # A sidecar is its own repository and holds no ENGINEERING.md; its run works far from this checkout.
    home = tmp_path / "composition"
    home.mkdir()
    sidecar = repo(home)
    monkeypatch.setattr(coder, "REPO", home)
    monkeypatch.setattr(coder, "ENGINEERING", home / "machine" / "alignment" / "ENGINEERING.md")
    tree = tmp_path / "runs" / "repo"
    coder.git(sidecar, "worktree", "add", "-q", "--detach", str(tree))
    assert coder.is_pronis(tree) and coder.is_pronis(sidecar)
    # The bench fetches one commit into a fresh repository, which keeps no link to the sidecar.
    copy = tmp_path / "copy"
    copy.mkdir()
    coder.git(copy, "init", "-q")
    coder.git(copy, "fetch", "-q", str(sidecar), "HEAD")
    coder.git(copy, "checkout", "-q", "--detach", "FETCH_HEAD")
    assert coder.is_pronis(copy)

    (tmp_path / "other").mkdir()
    other = repo(tmp_path / "other")
    coder.git(other, "commit", "-q", "--amend", "-m", "another project's first commit")
    assert not coder.is_pronis(other)
    (other / "addon.toml").write_text('id = "weather"\n')
    assert coder.is_pronis(other)
    empty = tmp_path / "empty"
    empty.mkdir()
    coder.git(empty, "init", "-q")
    assert not coder.is_pronis(empty)


def test_a_run_reads_each_neighbours_history_once(tmp_path: Path, monkeypatch) -> None:
    # Seconds a call on a box with every sidecar, and a run asks at each step.
    home = tmp_path / "composition"
    home.mkdir()
    sidecar = repo(home)
    (home / "old-name").symlink_to(sidecar)  # a renamed box keeps the old folder name as a link
    monkeypatch.setattr(coder, "REPO", home)
    monkeypatch.setattr(coder, "ENGINEERING", home / "machine" / "alignment" / "ENGINEERING.md")
    (tmp_path / "other").mkdir()
    other = repo(tmp_path / "other")
    coder.git(other, "commit", "-q", "--amend", "-m", "another project's first commit")
    asked, real = [], coder.git
    monkeypatch.setattr(coder, "git", lambda at, *args, **kw: asked.append(at) or real(at, *args, **kw))
    assert not coder.is_pronis(other) and not coder.is_pronis(other)
    assert asked.count(other) == 2 and len(asked) == 3 and sidecar.resolve() in asked


def test_a_neighbour_still_being_cloned_is_asked_again(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "composition"
    (home / "sidecar").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(home / "sidecar")], check=True)
    monkeypatch.setattr(coder, "REPO", home)
    monkeypatch.setattr(coder, "ENGINEERING", home / "machine" / "alignment" / "ENGINEERING.md")
    (tmp_path / "run").mkdir()
    worktree = repo(tmp_path / "run")
    assert not coder.is_pronis(worktree)
    subprocess.run(["git", "-C", str(home / "sidecar"), "fetch", "-q", str(worktree), "HEAD:refs/heads/fetched"], check=True)
    assert coder.is_pronis(worktree)


def test_a_broken_repository_beside_the_sidecars_stops_no_run(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "composition"
    (home / "a-broken").mkdir(parents=True)
    (home / "a-broken" / ".git").write_text("gitdir: /nonexistent/worktrees/gone\n")
    sidecar = repo(home)
    monkeypatch.setattr(coder, "REPO", home)
    monkeypatch.setattr(coder, "ENGINEERING", home / "machine" / "alignment" / "ENGINEERING.md")
    (tmp_path / "other").mkdir()
    other = repo(tmp_path / "other")
    coder.git(other, "commit", "-q", "--amend", "-m", "another project's first commit")
    assert not coder.is_pronis(other)
    assert coder.is_pronis(sidecar)


# --- a goal run from the CLI works in its own worktree ------------------------


def test_a_goal_run_commits_on_its_own_branch_and_leaves_the_checkout_alone(tmp_path: Path) -> None:
    root = repo(tmp_path)
    (root / "draft.txt").write_text("a peer's unfinished work\n")
    before = coder.git(root, "rev-parse", "HEAD").strip()
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / ("tidy.txt" if "the clean-up" in prompt else "a.txt")).write_text(model)
        return "did it"

    out = coder.run_goal("write a.txt", root, catalogue=catalogue(),
                         runner=fake_claude(plan, act=act), check=[sys.executable, "-c", "pass"])
    assert out["ok"] and out["branch"].startswith("hai-coder/")
    assert Path(out["run_dir"]).parent == coder.GOAL_RUNS
    # The run's steps still reach the spend record the trust panel reads.
    assert coder.RUNS.is_file() and coder.RUNS.read_text().count("\n") >= 2
    # The owner's checkout: same commit, same branch, the uncommitted file still there, no a.txt.
    assert coder.git(root, "rev-parse", "HEAD").strip() == before
    assert (root / "draft.txt").exists() and not (root / "a.txt").exists()
    # The work is on the branch, and the worktree it was done in is gone.
    assert "a.txt" in coder.git(root, "ls-tree", "--name-only", out["branch"])
    assert len(coder.git(root, "worktree", "list").splitlines()) == 1
    assert json.loads((Path(out["run_dir"]) / "result.json").read_text())["branch"] == out["branch"]


def test_a_goal_run_given_a_plan_runs_its_tasks_and_asks_no_planner(tmp_path: Path) -> None:
    # The owner, 2026-12-15: lane run 36 stopped at task 3 of a plan Opus had paid for; the rest is run
    # from that plan, on its accepted work, not planned again.
    root = repo(tmp_path)
    kept = json.dumps({"tasks": [{"title": "three", "tier": "haiku", "instruction": "write c.txt"}]})

    def act(model, prompt, cwd):
        (cwd / ("tidy.txt" if "the clean-up" in prompt else "c.txt")).write_text(model)
        return "did it"

    runner = fake_claude({"tasks": [{"title": "other", "tier": "haiku", "instruction": "write z.txt"}]}, act=act)
    out = coder.run_goal("write c.txt", root, catalogue=catalogue(), runner=runner, plan=kept,
                         check=[sys.executable, "-c", "pass"])
    assert out["ok"] and [t["title"] for t in out["tasks"]] == ["three"], out
    assert "plan" not in [role for role, _ in runner.calls]
    assert "c.txt" in coder.git(root, "ls-tree", "--name-only", out["branch"])


def run_with_kept_tests(tmp_path: Path, numbers: list[int], *, commit_tests: bool = True, **changes):
    """A two-task plan run on a repo whose first commit may already hold task 1's written tests."""
    root = repo(tmp_path)
    run_sh = 'for n in "$@"; do [ -f "$n.txt" ] || { echo "task $n: no $n.txt"; exit 1; }; done\n'
    if commit_tests:
        (root / coder.WRITTEN_TESTS).mkdir(parents=True)
        (root / coder.WRITTEN_RUN).write_text(run_sh)
        coder.git(root, "add", "-A")
        coder.git(root, "commit", "-q", "-m", "tests of task 1 written first [opus]")
    asked: list[str] = []
    seen: list[bool] = []

    def act(model, prompt, cwd):
        if prompt.startswith("You write the tests"):
            asked.append(prompt)
            (cwd / coder.WRITTEN_TESTS / "two.txt").write_text("task 2's fixture\n")
            return "wrote the tests"
        if "the clean-up" in prompt:
            return "nothing to tidy"
        seen.append(f"sh {coder.WRITTEN_RUN} {['1', '1 2'][len(seen)]}" in prompt)
        (cwd / f"{len(seen)}.txt").write_text("done\n")
        return "did it"

    plan = json.dumps({"tasks": [{"title": t, "tier": "haiku", "instruction": f"do {t}"} for t in ("one", "two")]})
    result = coder.orchestrate(
        "g", cwd=root, session_dir=tmp_path / "s", runner=fake_claude({}, act=act), plan=plan,
        check=[sys.executable, "-c", "pass"], tests_written=numbers,
        catalogue=dataclasses.replace(catalogue(), **{"test_writer": "opus", **changes}))
    return result, asked, seen


def test_tests_a_stopped_run_left_are_used_and_only_the_other_tasks_tests_are_written(tmp_path: Path) -> None:
    # Lane run 37 (2026-12-15): the box was shut down after Opus had written task 1's tests ($2.19), and
    # the next run would have paid for them again.
    result, asked, seen = run_with_kept_tests(tmp_path, [1])
    assert [t.status for t in result.tasks] == ["done", "done"], result.as_dict()
    assert [w["tasks"] for w in result.written["writes"]] == [[2]] and len(asked) == 1
    assert result.written["tasks"] == [1, 2] and seen == [True, True], "task 1 ran without its kept tests"


@pytest.mark.parametrize(("numbers", "changes", "why"), [
    ([3], {}, "no task 3"),
    ([1], {"commit_tests": False}, "tests/written/run.sh"),
    ([1], {"test_writer": ""}, "test writer"),
])
def test_kept_tests_the_run_could_not_use_are_refused_before_any_task(tmp_path: Path, numbers, changes, why) -> None:
    with pytest.raises(coder.CoderError, match=why):
        run_with_kept_tests(tmp_path, numbers, **changes)


def test_a_goal_run_builds_a_new_program_in_a_repository_with_no_commit_yet(tmp_path: Path) -> None:
    """"Build me this app" starts in a folder that is only `git init`: its HEAD names no
    commit, and the run failed at `git rev-parse HEAD` before any agent started (2026-12-02).
    The run's branch starts from an empty commit of its own; the owner's branch stays unborn."""
    root = tmp_path / "new-app"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / ("tidy.txt" if "the clean-up" in prompt else "a.txt")).write_text(model)
        return "did it"

    out = coder.run_goal("write a.txt", root, runs=tmp_path / "runs", catalogue=catalogue(),
                         runner=fake_claude(plan, act=act), check=[sys.executable, "-c", "pass"])
    assert out["ok"] and out["branch"].startswith("hai-coder/")
    assert "a.txt" in coder.git(root, "ls-tree", "--name-only", out["branch"])
    assert subprocess.run(["git", "-C", str(root), "rev-parse", "-q", "--verify", "HEAD"],
                          capture_output=True, check=False).returncode != 0, "the owner's branch got a commit"


def _goal_rows() -> list[dict]:
    return [json.loads(line) for line in coder.GOALS.read_text().splitlines()]


def test_a_goal_run_is_a_running_row_while_it_lives_and_closes_done(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}
    seen: list[dict] = []

    def act(model, prompt, cwd):
        seen.extend(_goal_rows())
        (cwd / "a.txt").write_text(model)
        return "did it"

    out = coder.run_goal("  \n write a.txt\nmore", root, catalogue=catalogue(),
                         runner=fake_claude(plan, act=act), check=[sys.executable, "-c", "pass"])
    assert out["ok"]
    live = seen[0]
    assert live["status"] == "running" and live["pid"] == os.getpid() and live["argv"] == sys.orig_argv
    assert live["goal"] == "write a.txt" and live["id"] == Path(out["run_dir"]).name
    last = _goal_rows()[-1]
    assert last["id"] == live["id"] and last["status"] == "done" and last["seconds"] >= 0
    # Not the spend record: agent_spend sums `RUNS`, one row per agent step.
    assert all(r.get("status") != "running" for r in map(json.loads, coder.RUNS.read_text().splitlines()))


def test_a_goal_run_that_fails_or_raises_closes_failed(tmp_path: Path, monkeypatch) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}
    out = coder.run_goal("write a.txt", root, catalogue=catalogue(),
                         runner=fake_claude(plan, act=lambda m, p, c: "did nothing"),
                         check=[sys.executable, "-c", "raise SystemExit(1)"])
    assert not out["ok"] and _goal_rows()[-1]["status"] == "failed"

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(coder, "orchestrate", boom)
    with pytest.raises(RuntimeError):
        coder.run_goal("write b.txt", root, catalogue=catalogue())
    rows = _goal_rows()
    assert [r["status"] for r in rows[-2:]] == ["running", "failed"] and rows[-1]["id"] == rows[-2]["id"]


def test_a_goal_run_that_keeps_nothing_leaves_no_branch(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}
    out = coder.run_goal("write a.txt", root, runs=tmp_path / "runs", catalogue=catalogue(),
                         runner=fake_claude(plan, act=lambda model, prompt, cwd: "did nothing"),
                         check=[sys.executable, "-c", "pass"])
    assert out["branch"] is None
    assert "hai-coder/" not in coder.git(root, "branch", "--list")


def test_the_check_cannot_read_a_token_dir_outside_the_repo(tmp_path: Path) -> None:
    tokens = tmp_path / "home" / ".config" / "pronis" / "tokens"
    tokens.mkdir(parents=True)
    (tokens / "surface").write_text("fake-secret")
    root = repo(tmp_path)
    read = f"print(open({str(tokens / 'surface')!r}).read())"
    result = coder.run_check([sys.executable, "-c", read], root)
    assert not result.ok and result.exit_code == 1
    assert "FileNotFoundError" in result.tail and "fake-secret" not in result.tail


def test_the_check_gets_no_environment_and_no_network(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PRONIS_TOKEN", "fake-secret")
    root = repo(tmp_path)
    probe = (
        "import os, socket\n"
        "print('env=' + repr(os.environ.get('PRONIS_TOKEN')))\n"
        "try:\n    socket.create_connection(('1.1.1.1', 53), timeout=3)\n    print('net=open')\n"
        "except OSError:\n    print('net=closed')\n"
    )
    result = coder.run_check([sys.executable, "-c", probe], root)
    assert result.ok, result.tail
    assert "env=None" in result.tail and "net=closed" in result.tail


def test_the_check_reads_a_worktrees_git_but_cannot_write_it(tmp_path: Path) -> None:
    """A run's worktree keeps its git dir in the main repo's `.git`, outside the sandbox;
    a repo gate (`.conductor-check`) runs git, so it must see it, never write it."""
    root = repo(tmp_path)
    work = tmp_path / "work"
    coder.git(root, "worktree", "add", "-q", "-b", "hai-coder/t", str(work))
    (work / "a.txt").write_text("new\n")
    hook = root / ".git" / "hooks" / "post-checkout"
    probe = (
        "import subprocess\n"
        "print(subprocess.run(['git', 'status', '--porcelain'], capture_output=True, text=True,"
        " check=True).stdout)\n"
        "print(subprocess.run(['git', 'log', '-1', '--format=%s'], capture_output=True, text=True,"
        " check=True).stdout)\n"
        "try:\n"
        f"    open({str(hook)!r}, 'w').write('planted')\n"
        "    print('hook=written')\n"
        "except OSError:\n"
        "    print('hook=refused')\n"
    )
    result = coder.run_check([sys.executable, "-c", probe], work)
    assert result.ok, result.tail
    assert "?? a.txt" in result.tail and "start" in result.tail
    assert "hook=refused" in result.tail and not hook.exists()


def test_a_check_that_hangs_is_killed_whole(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(coder, "CHECK_TIMEOUT_S", 2)
    root = repo(tmp_path)
    started = time.monotonic()
    result = coder.run_check([sys.executable, "-c", "import time; time.sleep(60)"], root)
    assert (result.ok, result.exit_code) == (False, 124)
    assert time.monotonic() - started < 15


# --- host git over a tree the agent wrote ---------------------------------------


def test_host_git_does_not_run_an_fsmonitor_the_agent_planted(tmp_path: Path) -> None:
    root = repo(tmp_path)
    marker = tmp_path / "ran"
    hook = tmp_path / "fsmon.sh"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    subprocess.run(["git", "-C", str(root), "config", "core.fsmonitor", str(hook)], check=True)
    coder.git(root, "status")
    assert not marker.exists(), "host git ran the agent's core.fsmonitor"


def test_host_git_does_not_run_a_hook_the_agent_planted(tmp_path: Path) -> None:
    root = repo(tmp_path)
    marker = tmp_path / "hooked"
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    coder.commit(root, "second")
    assert not marker.exists(), "host git ran the agent's pre-commit hook"


def test_host_git_refuses_a_worktree_whose_git_pointer_the_agent_rewrote(tmp_path: Path) -> None:
    root = repo(tmp_path)
    wt = coder.add_worktree(root, tmp_path / "run")
    coder.git(wt.path, "status")
    (wt.path / ".git").write_text(f"gitdir: {tmp_path}/elsewhere\n")
    with pytest.raises(coder.CoderError, match="pointer"):
        coder.git(wt.path, "status")


def test_the_cli_says_no_judge_is_wired_only_when_no_judge_was_not_asked_for(tmp_path: Path, monkeypatch, capsys) -> None:
    seen: list = []

    def fake_levels(plan, **kw):
        seen.append(kw["ask"])
        return coder.LaneResult()

    monkeypatch.setattr(coder, "run_levels", fake_levels)
    coder.main(["one", "--cwd", str(tmp_path), "--session-dir", str(tmp_path)])
    assert "no judge model is wired" in capsys.readouterr().err
    coder.main(["one", "--no-judge", "--cwd", str(tmp_path), "--session-dir", str(tmp_path)])
    assert capsys.readouterr().err == ""
    assert seen == [None, None]


def test_a_planner_run_that_failed_is_reported_as_such_and_not_asked_again(tmp_path: Path) -> None:
    # The Tiiny dropped off USB mid-benchmark (2026-11-12): every planner run ended on
    # "502 upstream unreachable", the lane asked it a second time with "your previous plan
    # was rejected", and reported "the reply holds no JSON object" — 27 minutes per cell.
    root = repo(tmp_path)
    plans: list[str] = []

    def runner(argv, **kwargs):
        if "You are the planner" in kwargs["input"]:
            plans.append(kwargs["input"])
            return subprocess.CompletedProcess(
                argv, 1, stream("502 upstream http://127.0.0.1:18703 unreachable", is_error=True), ""
            )
        return subprocess.CompletedProcess(argv, 0, stream(json.dumps({"kinds": ["python work"]})), "")

    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    assert len(plans) == 1
    assert not result.tasks and not result.ok
    assert result.reason.startswith("the planner run failed: ")
    assert "502 upstream http://127.0.0.1:18703 unreachable" in result.reason


def omp_planner_session(*, read: str | None) -> list[dict]:
    """An omp planner's session the way the Tiiny's Qwen left one: a grep that failed on
    empty arguments, then (when `read` is given) a read that came back, then its drift."""
    rows: list[dict] = [{"type": "session", "version": 3, "id": "p1"}]

    def call(i: str, name: str, args: dict, got: str, error: bool) -> None:
        rows.append({"type": "message", "message": {"role": "assistant", "content": [
            {"type": "toolCall", "id": i, "name": name, "arguments": args}]}})
        rows.append({"type": "message", "message": {"role": "toolResult", "toolCallId": i, "toolName": name,
                                                    "content": [{"type": "text", "text": got}], "isError": error}})

    call("c1", "grep", {}, "pattern is required", True)
    if read is not None:
        call("c2", "read", {"path": "src/server.py"}, read, False)
    rows.append({"type": "message", "message": {"role": "assistant", "content": [
        {"type": "text", "text": "Since `read` is the only tool, I need to use bash to write."}]}})
    return rows


def omp_planner_lane(tmp_path: Path, monkeypatch, *, read: str | None, answer):
    """An omp planner that reads and then runs out its time without a plan (exit 1), claude
    for everything after it, and `answer(prompt)` as the tool-less writer's reply."""
    plan = {"check": "true", "tasks": [{"title": "swap", "tier": "haiku", "instruction": "swap lines 284 and 285"}]}
    claude = fake_claude(plan, act=lambda model, prompt, cwd: (cwd / "done.txt").write_text("x") and "done")
    planned: list[list[str]] = []
    asked: list[tuple[str, str]] = []

    def runner(argv, **kwargs):
        if "--session-dir" not in argv:
            return claude(argv, **kwargs)
        planned.append(list(argv))
        session_dir = host_side(argv, argv[argv.index("--session-dir") + 1])
        session_dir.mkdir(parents=True, exist_ok=True)
        (session_dir / f"plan-{len(planned)}.jsonl").write_text(
            "\n".join(json.dumps(r) for r in omp_planner_session(read=read)), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 1, "", "")

    def ask(prompt, *, model, timeout, **_):
        asked.append((model, prompt))
        return answer(json.dumps(plan))

    monkeypatch.setattr(coder, "ask_model", ask)
    tiers = {**catalogue().tiers, "omp-x": coder.Tier("omp-x", "omp", "hai/any-local", "x")}
    lane = dataclasses.replace(catalogue(), tiers=tiers, planner="omp-x")
    result = coder.orchestrate("swap them", cwd=repo(tmp_path), session_dir=tmp_path / "s", catalogue=lane,
                               runner=runner)
    return result, planned, asked


FOUND = "284: skip_note = refuse()\n285: focus(window)"


def test_the_planner_is_told_its_own_limits(tmp_path: Path, monkeypatch) -> None:
    # The Tiiny's Qwen read until its 15 minutes ran out on every cell (901 s, split11 2026-11-14),
    # never told it had a time limit, a call budget, or that its reading becomes the plan.
    _, _, asked = omp_planner_lane(tmp_path, monkeypatch, read=FOUND, answer=lambda plan: plan)
    budget = coder.MonitorLimits().planner_step_budget
    minutes = coder.DEFAULT_MAX_TIME_S // 60
    told = asked[0][1]
    assert f"at most {budget} tool calls and {minutes} minutes" in told
    assert "reaches the network" in told and "change nothing" in told
    assert "turned into the plan" in told
    claude = coder.planner_context(None, 600)
    assert "10 minutes" in claude and "tool calls" not in claude and "no network" not in claude


def test_the_planner_is_told_where_its_agents_run_and_how_long_a_task_gets(tmp_path: Path, monkeypatch) -> None:
    # Opus planned "install with sudo apt; if you lack sudo, stop and report blocked" for a local agent
    # with no sudo but micromamba on its PATH, and a first task the Tiiny's Qwen could not write in
    # its 30 minutes (lane run, 2026-12-03).
    web = coder.planner_context(None, 600, web=True)
    assert "sudo" in web and "micromamba create -y -p" in web and "conda-forge" in web
    assert "No agent has a display" in web
    # A lane agent spent its second hour on a bare segfault its library's validation layer names.
    # The advice is about any library, never one domain's: the prompt goes to every run.
    assert "validation layer or a sanitizer" in web
    assert not re.search(r"vulkan|glslc|shaderc|VK_", web, re.IGNORECASE)
    offline = coder.planner_context(None, 600)
    assert "sudo" in offline and "micromamba" not in offline and "cannot download" in offline
    # Lane run 12's planner told a Tiiny agent to run `git submodule update`; its sandbox holds no git
    # directory, so the agent cloned library tags by guesswork for 80 calls.
    for told in (web, offline):
        assert "cannot run git" in told and "never plan a git step" in told
    _, _, asked = omp_planner_lane(tmp_path, monkeypatch, read=FOUND, answer=lambda plan: plan)
    assert re.search(r"An agent on it has \d+ minutes for a task", asked[0][1])
    assert coder.plan_size_lines(catalogue(), 1800)["kind_rule"] in asked[0][1]


def test_a_planner_of_a_run_pinned_to_one_tier_sizes_each_task_to_what_that_tier_finishes() -> None:
    # Lane run 14's planner was told an interface task "will not run below a stronger tier, so say so
    # in the instruction instead of splitting it small" in a run pinned to the Tiiny: it wrote one
    # 5000-character task ("Run it on a strong tier. Do not split it.") that the Tiiny's agent left
    # unbuilt at its 400-call budget, and the run's other two tasks never ran (2026-12-05).
    lane = catalogue()
    free = coder.plan_size_lines(lane, 1800)
    assert "stronger tier" in free["kind_rule"] and "Fewer, larger tasks" in free["size_rule"]
    tier = dataclasses.replace(lane.tiers["haiku"], step_budget=400, max_time_s=14400)
    pinned = dataclasses.replace(lane, tiers={**lane.tiers, "haiku": tier}).pin(coder="haiku")
    told = coder.plan_size_lines(pinned, 1800)
    assert "stronger tier" not in told["kind_rule"] and "`interface`" in told["kind_rule"]
    assert "Fewer, larger tasks" not in told["size_rule"]
    assert "haiku" in told["size_rule"] and "400 tool calls and 240 minutes" in told["size_rule"]
    assert "build and pass on their own" in told["size_rule"]


def test_an_omp_planner_that_read_but_never_planned_has_its_plan_written_from_its_reading(
    tmp_path: Path, monkeypatch
) -> None:
    # The Tiiny's Qwen read 32-40 files, set out to make the edit itself, and hit the planner's
    # 15-minute limit with no plan, though it had found the fix (2026-11-12).
    result, planned, asked = omp_planner_lane(tmp_path, monkeypatch, read=FOUND, answer=lambda plan: plan)
    assert len(planned) == 1 and len(asked) == 1
    model, prompt = asked[0]
    # The same model, through context with no tool loop, shown what it read and said.
    assert model == "any-local"
    assert prompt.startswith("You are the planner")
    assert f'read {{"path": "src/server.py"}}:\n{FOUND}' in prompt
    assert "grep {} failed:\npattern is required" in prompt
    assert "I need to use bash to write" in prompt
    # The Tiiny's plans quoted no code in 8 of 16 and gave a why in 1 (run N, 2026-11-19).
    assert "the test to write first" in prompt and "quoted in a fenced block" in prompt
    assert "why the change is needed" in prompt
    assert [t.title for t in result.tasks] == ["swap"]
    assert result.ok, result.as_dict()
    assert [p.get("role") for p in result.planning] == [None, "plan-from-notes"]


def test_a_plan_without_a_check_from_a_later_try_is_still_asked_for_one(tmp_path: Path, monkeypatch) -> None:
    # Lane run 41's order (2026-12-16): the first planner run was stopped, the plan written from its reading
    # was a tool call in text, and the second planner run's plan named no check.
    replies = iter(["Let me read a few more files first.", "drop", "keep"])

    def answer(plan: str) -> str:
        reply = next(replies)
        return json.dumps({k: v for k, v in json.loads(plan).items() if k != "check"}) if reply == "drop" else (
            plan if reply == "keep" else reply)

    result, planned, asked = omp_planner_lane(tmp_path, monkeypatch, read=FOUND, answer=answer)
    # Since lane run 42, every rewrite comes from the one planner run's reading.
    assert len(planned) == 1 and len(asked) == 3
    assert "names no top-level" in asked[2][1]
    assert result.ok and result.check == "true", result.as_dict()


def test_a_plan_from_the_planners_reading_that_breaks_a_rule_is_corrected_from_that_reading(
    tmp_path: Path, monkeypatch
) -> None:
    # Lane run 42 (2026-12-17): the plan written from the planner's reading named a check but one task changed
    # four files; it went back to a whole planner run, which read for two hours, timed out, and the plan
    # written after it had lost the check, so no build ran after any of the eight tasks.
    replies = iter(["drop", "bad", "keep"])

    def answer(plan: str) -> str:
        reply, shaped = next(replies), json.loads(plan)
        if reply == "drop":
            return json.dumps({k: v for k, v in shaped.items() if k != "check"})
        if reply == "bad":
            shaped["tasks"][0]["kind"] = "nonsense"
            return json.dumps(shaped)
        return plan

    result, planned, asked = omp_planner_lane(tmp_path, monkeypatch, read=FOUND, answer=answer)
    assert len(planned) == 1, "a rejected plan sent the planner back to read the repository again"
    assert len(asked) == 3
    assert "names no top-level" in asked[1][1] and '"swap lines 284 and 285"' in asked[1][1]
    assert "'nonsense' is not one of" in asked[2][1] and '"check": "true"' in asked[2][1]
    assert result.ok and result.check == "true", result.as_dict()


def test_a_plan_written_as_a_tool_call_is_asked_for_once_more(tmp_path: Path, monkeypatch) -> None:
    # Lane run 41 (2026-12-16): the plan written from the planner's reading was a tool call in text, and a
    # second planner run of 67 minutes went into the plan that one short call could have given.
    replies = iter(["Let me read CMakeLists.txt.<tool_call>\n<function=read>\n<parameter=path>", "keep"])
    result, planned, asked = omp_planner_lane(tmp_path, monkeypatch, read=FOUND,
                                              answer=lambda plan: plan if next(replies) == "keep" else
                                              "Let me read CMakeLists.txt.<tool_call>\n<function=read>")
    assert len(planned) == 1 and len(asked) == 2
    assert asked[1][1].endswith(coder.NO_TOOLS_NOW)
    assert result.ok and [t.title for t in result.tasks] == ["swap"], result.as_dict()


def test_an_omp_planner_that_read_nothing_still_ends_the_lane_at_once(tmp_path: Path, monkeypatch) -> None:
    # Only failed calls: the box was unreachable, and there is no reading to plan from.
    result, planned, asked = omp_planner_lane(tmp_path, monkeypatch, read=None, answer=lambda plan: plan)
    assert len(planned) == 1 and asked == []
    assert not result.tasks and result.reason.startswith("the planner run failed: ")


def test_an_omp_plan_written_without_reading_a_file_is_sent_back_then_refused(tmp_path: Path, monkeypatch) -> None:
    # Qwen3-Coder-Next wrote 3 of its 8 night plans on its first call, without opening a file,
    # naming files that do not exist (`src/password_guard.py`, 2026-11-15 on the Tiiny).
    plan = {"tasks": [{"title": "blind", "tier": "haiku", "instruction": "edit src/password_guard.py"}]}
    claude = fake_claude(plan, act=lambda model, prompt, cwd: "done")
    planned: list[list[str]] = []

    def runner(argv, **kwargs):
        if "--session-dir" not in argv:
            return claude(argv, **kwargs)
        planned.append(list(argv))
        session_dir = host_side(argv, argv[argv.index("--session-dir") + 1])
        session_dir.mkdir(parents=True, exist_ok=True)
        rows = [{"type": "session", "version": 3, "id": "p1"},
                {"type": "message", "message": {"role": "assistant", "content": [
                    {"type": "text", "text": json.dumps(plan)}]}}]
        (session_dir / f"plan-{len(planned)}.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
        return subprocess.CompletedProcess(argv, 0, "", "")

    tiers = {**catalogue().tiers, "omp-x": coder.Tier("omp-x", "omp", "hai/any-local", "x")}
    lane = dataclasses.replace(catalogue(), tiers=tiers, planner="omp-x")
    result = coder.orchestrate("g", cwd=repo(tmp_path), session_dir=tmp_path / "s", catalogue=lane, runner=runner)
    assert len(planned) == 2
    assert not result.tasks and "without reading a file" in result.reason


def test_a_plan_the_writer_cannot_reach_its_model_for_ends_the_lane_with_why(tmp_path: Path, monkeypatch) -> None:
    def unreachable(plan):
        raise RuntimeError("502 no local model answers")

    result, planned, asked = omp_planner_lane(tmp_path, monkeypatch, read=FOUND, answer=unreachable)
    assert len(planned) == 1 and len(asked) == 1
    assert not result.tasks
    assert result.reason == (
        "the plan could not be written from the planner's reading: "
        "the model could not be asked: 502 no local model answers"
    )


def test_the_planner_step_budget_reaches_only_an_omp_planner(tmp_path: Path, monkeypatch) -> None:
    seen: list[tuple[str, object]] = []
    real = coder.run_tier

    def spy(tier, prompt, **kw):
        seen.append((tier.name, kw.get("monitor")))
        return real(tier, prompt, **kw)

    monkeypatch.setattr(coder, "run_tier", spy)
    omp_planner_lane(tmp_path, monkeypatch, read=FOUND, answer=lambda plan: plan)
    limits = coder.MonitorLimits()
    # The planner counted; the tool-less writer after it and the judge have nothing to count.
    assert [m for name, m in seen if name == "omp-x"] == [
        dataclasses.replace(limits, step_budget=limits.planner_step_budget), None]
    assert ("haiku", None) in seen
    seen.clear()
    (tmp_path / "c").mkdir()
    coder.orchestrate("g", cwd=repo(tmp_path / "c"), session_dir=tmp_path / "c" / "s", catalogue=catalogue(),
                      runner=fake_claude({"tasks": []}, act=lambda *a: ""))
    assert ("opus", None) in seen


# --- what a running agent is told about where it is (ENGINEERING.md, "told its limits") ---


def _fake_uv(tmp_path: Path, code: int, said: str = "") -> str:
    uv = tmp_path / "uv"
    uv.write_text(f"#!/bin/sh\necho \"$@\" > {tmp_path / 'uv-args'}\necho '{said}' >&2\nexit {code}\n")
    uv.chmod(0o755)
    return str(uv)


def test_the_lane_installs_a_uv_repos_locked_dependencies_before_any_agent_runs(tmp_path: Path) -> None:
    # Inside its sandbox no agent can: Qwen spent its 15 minutes on `pip install` (2026-11-13).
    (tmp_path / "uv.lock").write_text("")
    said = coder.prepare_repo(tmp_path, uv=_fake_uv(tmp_path, 0))
    assert (tmp_path / "uv-args").read_text().split() == ["sync", "--locked", "--all-extras", "-q"]
    assert "installed" in said and ".venv" in said


def test_a_failed_install_is_told_to_the_agent_with_its_reason(tmp_path: Path) -> None:
    (tmp_path / "uv.lock").write_text("")
    said = coder.prepare_repo(tmp_path, uv=_fake_uv(tmp_path, 2, "path dependency ../EvolveJarvis missing"))
    assert "failed" in said and "../EvolveJarvis missing" in said


def test_a_repo_without_uv_lock_is_left_alone_and_says_so(tmp_path: Path) -> None:
    said = coder.prepare_repo(tmp_path, uv=_fake_uv(tmp_path, 0))
    assert not (tmp_path / "uv-args").exists()
    assert "no uv.lock" in said


def test_an_omp_agent_is_told_it_has_no_network_and_how_to_run_its_tests() -> None:
    said = coder.agent_context("omp", "during", None, "The lane installed the locked dependencies into `.venv`.")
    assert "no network" in said and "pip" in said
    assert f"python3 {coder.SANDBOX_TESTS}" in said
    assert "only the failures" in said
    assert "installed the locked dependencies" in said
    # The helper runs pytest and ruff only: a C++ repo's agent was told to run its tests with it (2026-12-06).
    assert "pytest tests" in said and "the repository's own command" in said


def test_an_agent_on_a_model_box_is_told_its_time_the_boxs_rest_and_what_stops_it() -> None:
    # A limit an agent finds by failing costs its whole budget (ENGINEERING.md): run C's agents
    # reached the 30-minute cap 6 times in 10, and the monitor stopped 2 (2026-11-17).
    tier = coder.Tier(name="t", runner="omp", model="hai/box/tiiny/Q/m", use_for="x", max_time_s=1800)
    said = coder.agent_budget(tier, coder.MonitorLimits(consecutive_failures=5, step_budget=150), 900)
    assert "30 minutes" in said and "rests" in said
    assert "150 tool calls" in said and "5 tool calls in a row that fail as tools" in said
    assert "exits nonzero does not count" in said
    assert "same tool call 3 times in a row" in said
    claude = dataclasses.replace(tier, runner="claude", model="sonnet")
    assert "5 failed commands in a row" in coder.agent_budget(claude, coder.MonitorLimits(), 900)
    assert "same tool call 3 times in a row" in coder.agent_budget(claude, coder.MonitorLimits(), 900)
    assert "same tool call" not in coder.agent_budget(tier, coder.MonitorLimits(repeated_calls=0), 900)
    assert "150 tool calls in a row that change no file" in coder.agent_budget(claude, coder.MonitorLimits(), 900)
    assert "change no file" not in coder.agent_budget(tier, coder.MonitorLimits(calls_without_change=0), 900)
    cloud = dataclasses.replace(tier, model="hai/deepseek/deepseek-v4.1-flash", max_time_s=0)
    said = coder.agent_budget(cloud, None, 900)
    assert "15 minutes" in said and "rests" not in said and "tool calls" not in said
    assert coder.agent_budget(dataclasses.replace(tier, runner="ctx"), None, 900) == ""


def test_the_lane_hands_the_budget_to_the_agent_with_its_context() -> None:
    said = coder.agent_context("omp", "during", None, "", budget="You have 30 minutes in all.")
    assert said.splitlines()[0] == "You have 30 minutes in all."


def test_a_ctx_agent_is_told_it_can_run_nothing() -> None:
    said = coder.agent_context("ctx", "during", ["make", "check"], "")
    assert "cannot run anything" in said and "`make check`" in said
    assert "Before you stop, run" not in said


def test_with_tests_after_the_agent_is_told_not_to_run_them() -> None:
    said = coder.agent_context("omp", "after", ["make", "check"], "")
    assert "Do not run the tests" in said and "`make check`" in said
    assert coder.SANDBOX_TESTS not in said


def test_tests_after_with_no_check_is_refused_before_anything_runs(tmp_path: Path) -> None:
    root = repo(tmp_path)
    runner = fake_claude({"tasks": []}, act=lambda *a: "")
    cat = dataclasses.replace(catalogue(), tests="after")
    with pytest.raises(coder.CoderError, match="after"):
        coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=cat, runner=runner)
    assert runner.calls == []


def test_when_tests_run_is_a_setting_of_the_catalogue(tmp_path: Path) -> None:
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES.replace("[roles]\n", '[roles]\ntests = "after"\n'))
    assert coder.load_catalogue(path).tests == "after"
    assert coder.load_catalogue().tests == "during"
    path.write_text(MINIMAL_ROLES.replace("[roles]\n", '[roles]\ntests = "never"\n'))
    with pytest.raises(coder.CoderError, match="tests"):
        coder.load_catalogue(path)


def test_the_executor_prompt_carries_the_agents_context(tmp_path: Path, monkeypatch) -> None:
    root = repo(tmp_path)
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd: "PREPARED-NOTE")
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text("a")
        return "wrote a.txt"

    runner = fake_claude(plan, act=act)
    coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    task = next(p for p in runner.prompts if "Your task, number 1" in p)
    assert "PREPARED-NOTE" in task
    assert "only the failures" in task


def test_an_omp_sandbox_carries_the_test_command_and_the_repos_python(tmp_path: Path) -> None:
    base = Path.home() / ".local" / "share" / "uv" / "python" / "cpython-3.12-x" / "bin"
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "pyvenv.cfg").write_text(f"home = {base}\nversion_info = 3.12\n")
    argv = coder.sandbox_argv("x", session_dir=tmp_path / "s", cwd=tmp_path, max_time_s=60, model=coder.MODEL,
                              profile_root=coder.sandbox_profile(tmp_path / "home"))
    pairs = list(zip(argv, argv[1:], argv[2:]))
    assert ("--ro-bind", str(coder.RUN_TESTS), coder.SANDBOX_TESTS) in pairs
    root = str(base.parent.parent)
    assert ("--ro-bind", root, root) in pairs


def test_the_tests_flag_overrides_the_catalogue_for_one_goal(tmp_path: Path, capsys) -> None:
    root = repo(tmp_path)
    code = coder.main(["--goal", "g", "--cwd", str(root), "--tests", "after"])
    assert code == 2
    assert "this run has none" in json.loads(capsys.readouterr().out)["error"]


def test_the_web_flag_reaches_every_task_run_and_no_read_only_step_but_the_planner(tmp_path: Path, monkeypatch) -> None:
    seen: list[tuple[bool, bool]] = []
    real = coder.run_tier

    def spy(tier, prompt, **kw):
        seen.append((kw.get("read_only", False), kw.get("web", False)))
        return real(tier, prompt, **kw)

    monkeypatch.setattr(coder, "run_tier", spy)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    def run(web: bool) -> list[tuple[bool, bool]]:
        seen.clear()
        (tmp_path / str(web)).mkdir()
        root = repo(tmp_path / str(web))
        coder.orchestrate("g", cwd=root, session_dir=tmp_path / f"s{web}", catalogue=catalogue(),
                          runner=fake_claude(plan, act=act), web=web)
        return list(seen)

    off, on = run(False), run(True)
    assert any(not ro for ro, _ in on) and not any(w for ro, w in off if not ro)
    assert all(w for ro, w in on if not ro)
    # The planner keeps the web it always had; the judges and the kinds step stay offline.
    assert [(ro, w) for ro, w in on if ro] == [(ro, w) for ro, w in off if ro]
    seen_goal: dict = {}
    monkeypatch.setattr(coder, "run_goal", lambda *a, **kw: seen_goal.update(kw) or {"ok": True})
    assert coder.main(["--goal", "g", "--cwd", str(tmp_path), "--web"]) == 0 and seen_goal["web"] is True
    assert coder.main(["--goal", "g", "--cwd", str(tmp_path)]) == 0 and seen_goal["web"] is False


def test_an_omp_agent_on_a_web_run_is_told_the_internet_is_open() -> None:
    off = coder.agent_context("omp", "during", None, "")
    on = coder.agent_context("omp", "during", None, "", web=True)
    assert "no network" in off and "internet" not in off
    assert "no network" not in on and "internet is open" in on
    assert "git" in on and "curl" in on and "pip" in on and "loopback" in on
    # Lane run 20's agent judged the validation layer "not available" and spent its second hour on a
    # bare segfault: the advice the planner had never reached the agent doing the debugging. It
    # also guessed raw URLs with curl for twenty minutes of 404s, having no search tool.
    assert "micromamba create -y -p" in on and coder.CRASH_ADVICE in on
    assert "web_search" in on and "`read`" in on and "context7" in on
    assert coder.CRASH_ADVICE in coder.planner_context(None, 600, web=True)
    assert "micromamba" not in off and coder.CRASH_ADVICE not in off and "web_search" not in off
    # A claude agent's own tools say what it can reach; the line stays an omp one.
    assert coder.agent_context("claude", "during", None, "", web=True) == coder.agent_context(
        "claude", "during", None, "")


def test_an_omp_agent_with_a_helper_is_told_when_to_ask_it() -> None:
    # Lane run 21's local agent spent over an hour on a segfault inside a graphics driver with gdb and
    # never once called the `task` tool, whose cloud model was the one help it had: nothing in its
    # prompt said that model was there or what to ask it.
    asked = coder.agent_context("omp", "during", None, "", helper="hai/some/model")
    alone = coder.agent_context("omp", "during", None, "")
    assert "`task`" in asked and "scout" in asked and "stronger model" in asked
    assert "`task`" not in alone and "scout" not in alone
    assert "`task`" not in coder.agent_context("claude", "during", None, "", helper="hai/some/model")


def test_the_written_tests_run_under_the_real_sh_never_omps_builtin_one() -> None:
    # Lane run 32's task 2 agent ran `sh tests/written/run.sh 1` 452 times over nine hours without writing
    # code: in omp's bash tool a bare `sh` is omp's built-in shell, where `env -i` exits 1 with no output,
    # so three of task 1's checks failed only for the agent while the lane's own check passed.
    result = coder.OrchestraResult(base="x", written={"tasks": [1, 2]})
    argv = coder.written_check(["sh", "scripts/check.sh"], result, [1, 2])
    assert argv[:2] == ["/bin/sh", "-c"]
    assert argv[2].endswith("&& /bin/sh tests/written/run.sh 1 2")
    assert coder.written_check(None, result, [2])[2] == "/bin/sh tests/written/run.sh 2"
    told = coder.agent_context("omp", "during", None, "")
    assert "`/bin/sh`" in told and "`env -i`" in told
    assert "`/bin/sh`" not in coder.agent_context("claude", "during", None, "")


def test_the_real_sh_guard_goes_once_under_the_shebang(tmp_path: Path) -> None:
    run = tmp_path / "run.sh"
    for text, want in [("#!/bin/sh\necho hi\n", ["#!/bin/sh", coder.REAL_SH_GUARD, "echo hi"]),
                       ("#!/bin/sh", ["#!/bin/sh", coder.REAL_SH_GUARD]),
                       ("echo hi\n", [coder.REAL_SH_GUARD, "echo hi"]),
                       ("", [coder.REAL_SH_GUARD])]:
        run.write_text(text)
        coder.guard_real_sh(run)
        coder.guard_real_sh(run)
        assert run.read_text().splitlines() == want, text


def test_the_real_sh_guard_never_follows_a_link_out_of_the_repository(tmp_path: Path, capsys) -> None:
    # tests/written/run.sh is written by an agent: a link there must not make the lane edit a file elsewhere.
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.sh"
    secret.write_text("echo secret\n")
    repo_dir = tmp_path / "repo"
    (repo_dir / "tests" / "written").mkdir(parents=True)
    (repo_dir / "tests" / "written" / "run.sh").symlink_to(secret)
    coder.guard_real_sh(repo_dir / "tests" / "written" / "run.sh", repo_dir)
    assert secret.read_text() == "echo secret\n" and "run.sh" in capsys.readouterr().err
    (repo_dir / "tests" / "written" / "run.sh").unlink()
    (repo_dir / "tests" / "written").rmdir()
    (repo_dir / "tests" / "written").symlink_to(outside)
    (outside / "run.sh").write_text("echo outside\n")
    coder.guard_real_sh(repo_dir / "tests" / "written" / "run.sh", repo_dir)
    assert (outside / "run.sh").read_text() == "echo outside\n"


def omp_natives() -> Path | None:
    found = sorted(Path.home().glob(".omp/natives/**/pi_natives.linux-x64*.node"))
    return found[-1] if found and shutil.which("node") else None


@pytest.mark.skipif(omp_natives() is None, reason="omp's natives or node are not installed on this box")
def test_a_guarded_run_sh_passes_env_i_under_omps_builtin_sh(tmp_path: Path) -> None:
    # Lane run 34's first agent typed `sh tests/written/run.sh 1` despite being told `/bin/sh`, and spent its
    # 150 calls on why `env -i ... sh -c` printed nothing there: the prompt line alone did not hold.
    body = 'env -i PATH=/usr/bin:/bin sh -c "echo inner"\necho "rc=$? args=$*"\n'
    (tmp_path / "guarded.sh").write_text("#!/bin/sh\n" + body)
    coder.guard_real_sh(tmp_path / "guarded.sh")
    drive = tmp_path / "drive.mjs"
    drive.write_text(
        'import { createRequire } from "module";\n'
        f'const {{ Shell }} = createRequire(import.meta.url)({json.dumps(str(omp_natives()))});\n'
        'const sh = new Shell({ sessionEnv: { PATH: "/usr/bin:/bin", HOME: process.env.HOME } });\n'
        'for (const command of process.argv.slice(2)) { let out = "";\n'
        '  await sh.run({ command, cwd: process.cwd(), timeoutMs: 30000 }, (e, c) => { if (!e) out += c; });\n'
        '  console.log(JSON.stringify(out)); }\n')
    done = subprocess.run(["node", str(drive), "sh guarded.sh 1 2"], cwd=tmp_path,
                          capture_output=True, text=True, timeout=60, check=True)
    # Whether an unguarded script fails there depends on the box's omp version, so only the guarded one is run.
    assert json.loads(done.stdout) == "inner\nrc=0 args=1 2\n"


def test_the_crash_advice_names_a_way_past_a_layer_conda_forge_lacks() -> None:
    # conda-forge ships no validation layer for lane run 21's graphics library, so "install it from
    # conda-forge" sent the agent to gdb instead.
    assert "web_search" in coder.CRASH_ADVICE and "prebuilt" in coder.CRASH_ADVICE


def test_the_planner_is_told_a_task_that_only_verifies_is_rejected(tmp_path: Path) -> None:
    # The Tiiny's Qwen planned "Verify tests pass" as its own task; with no change to judge,
    # every attempt was rejected and the run lost 45 minutes after the fix had landed (split7).
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(model)
        return "wrote a.txt"

    runner = fake_claude(plan, act=act)
    coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=runner)
    planner = dict(zip((role for role, _ in runner.calls), runner.prompts))["plan"]
    assert "Every task changes files" in planner
    assert "only runs or checks tests" in planner


@pytest.mark.parametrize(("knob", "opened"), [("1\n", True), ("0\n", False), (None, False)])
def test_claude_bash_skips_the_socket_filter_only_where_apparmor_would_refuse_it(
    tmp_path: Path, monkeypatch, knob: str | None, opened: bool
) -> None:
    # On a box restricting unprivileged user namespaces, Claude Code's unix-socket seccomp
    # helper cannot make its namespace, and every Bash call of a lane claude run failed
    # (`apply-seccomp: write /proc/self/setgroups ... Permission denied`, split7 and split8).
    path = tmp_path / "apparmor_restrict_unprivileged_userns"
    if knob is not None:
        path.write_text(knob)
    monkeypatch.setattr(coder, "USERNS_RESTRICTED", path)
    sandbox = coder.claude_settings(tmp_path)["sandbox"]
    assert sandbox.get("network", {}).get("allowAllUnixSockets", False) is opened
    assert sandbox["enabled"] is True and sandbox["allowUnsandboxedCommands"] is False


def test_the_cards_plain_and_old_alias_both_count_as_local() -> None:
    assert coder.is_local_model("hai/own-local") and coder.is_local_model("hai/hai-local")
    assert not coder.is_local_model("hai/some-cloud-model")


@pytest.mark.parametrize(("size", "attempts", "minutes", "calls"), [("small", 2, 30, 50), ("medium", 4, 60, 100),
                                                                     ("large", 6, 90, 150)])
def test_a_tasks_size_scales_its_attempts_minutes_and_tool_calls(tmp_path: Path, size: str, attempts: int,
                                                                minutes: int, calls: int) -> None:
    # Lane run 26 (2026-12-10) spent all four attempts on one large task, two of them cut off by the
    # tier's 4 hours and 400 calls before a judge saw them: a bigger task gets more of each.
    root = repo(tmp_path)
    cat = catalogue().pin(coder="haiku")
    cat = dataclasses.replace(cat, tiers={**cat.tiers, "haiku": dataclasses.replace(
        cat.tiers["haiku"], max_time_s=3600, step_budget=100)})
    plan = coder.parse_plan(json.dumps({"tasks": [{"title": "t", "tier": "haiku", "size": size, "instruction": "x"}]}),
                            cat)
    seen: list[tuple[int, int]] = []

    def run(tier_name, prompt, *, read_only=False, sized=None, **_):
        if read_only:
            return coder.StepResult(prompt, True, "j", None, "VERDICT: fail\nBLOCKING:\n- still wrong", 0, tier_name)
        tier = sized.tier(tier_name)
        seen.append((tier.max_time_s // 60, tier.step_budget))
        (root / "b.txt").write_text(str(len(seen)))
        return coder.StepResult(prompt, True, "s", None, "wrote b.txt", 0, tier_name)

    result = coder.OrchestraResult(base="x", tasks=plan)
    coder._run_task(plan[0], 1, result, goal="g", cwd=root, catalogue=cat, check=None, run=run)
    assert len(plan[0].attempts) == attempts
    assert seen == [(minutes, calls)] * attempts


def test_the_clean_up_has_a_small_tasks_minutes(tmp_path: Path) -> None:
    # Lane run 41 (2026-12-16): after three small tasks the local model's clean-up ran the tier's whole six
    # hours, on whether a shader was compiled with -g, and was cut off.
    root = repo(tmp_path)
    plan = {"check": "true", "tasks": [{"title": "t", "tier": "haiku", "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / "a.txt").write_text(prompt[:20])
        return "wrote a.txt"

    claude = fake_claude(plan, act=act)
    timeouts: list[float] = []

    def runner(argv, **kwargs):
        out = claude(argv, **kwargs)
        timeouts.append(kwargs.get("timeout"))
        return out

    cat = catalogue()
    cat = dataclasses.replace(cat, tiers={**cat.tiers, **{name: dataclasses.replace(cat.tiers[name], max_time_s=3600)
                                                          for name in ("haiku", cat.cleanup)}})
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=cat, runner=runner)
    by_role = dict(zip([role for role, _ in claude.calls], timeouts))
    assert result.cleanup and by_role["task"] == 3600 and by_role["cleanup"] == 3600 * cat.sizes["small"]


def test_a_task_for_a_local_model_names_its_files_and_no_more_than_its_tier_takes(tmp_path: Path) -> None:
    # Lane runs 13 to 35 (2026-12-03 to 12-14): Opus planned task 1 for the Tiiny's Qwen at 3,300 to
    # 7,700 characters, seven files and more, and in every run that started it the agent read for
    # its whole budget without writing one; a prompt line asking for tasks one agent finishes did not hold.
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[lane]\nlocal_task_files = 2\nmax_tasks = 12\n'
                    '[tiers.q]\nrunner = "omp"\nmodel = "hai/box/b/Q/m"\nuse_for = "x"\n'
                    '[tiers.c]\nrunner = "ctx"\nmodel = "any-local"\nuse_for = "x"\n')
    cat = coder.load_catalogue(path)
    assert (cat.tiers["q"].max_files, cat.tiers["c"].max_files, cat.tiers["a"].max_files) == (2, 2, 0)

    def plan(tier: str, files: list[str] | None, count: int = 1) -> str:
        task = {"title": "t", "tier": tier, "instruction": "x"} | ({} if files is None else {"files": files})
        return json.dumps({"tasks": [task] * count})

    assert coder.parse_plan(plan("q", ["a.c", "b.c"]), cat)[0].files == ["a.c", "b.c"]
    with pytest.raises(coder.CoderError, match=r"task 1 changes 3 files; tier q takes at most 2 a task"):
        coder.parse_plan(plan("q", ["a.c", "b.c", "c.c"]), cat)
    with pytest.raises(coder.CoderError, match=r"task 1 lists no `files`"):
        coder.parse_plan(plan("c", None), cat)
    assert coder.parse_plan(plan("a", None), cat)[0].files == []
    assert len(coder.parse_plan(plan("a", None, 12), cat)) == 12
    with pytest.raises(coder.CoderError, match="1 to 12 tasks"):
        coder.parse_plan(plan("a", None, 13), cat)
    assert "at most 2 files" in coder.plan_size_lines(cat.pin(coder="q"), 3600)["size_rule"]
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/box/b/Q/m"\nuse_for = "x"\nmax_files = 5\n')
    assert (coder.load_catalogue(path).tiers["q"].max_files, coder.load_catalogue(path).max_tasks) == (5, 8)
    shipped = coder.load_catalogue()
    assert (shipped.tiers["tiiny-helped"].max_files, shipped.tiers["opus"].max_files) == (3, 0)


def test_a_plan_without_a_size_is_medium_and_an_unknown_size_is_refused() -> None:
    assert coder.parse_plan('{"tasks": [{"title": "t", "tier": "haiku", "instruction": "x"}]}',
                            catalogue())[0].size == "medium"
    with pytest.raises(coder.CoderError, match="size 'huge'"):
        coder.parse_plan('{"tasks": [{"title": "t", "tier": "haiku", "size": "huge", "instruction": "x"}]}',
                         catalogue())
    assert coder.load_catalogue().sizes == {"small": 0.5, "medium": 1.0, "large": 1.5}


def test_an_omp_child_gets_the_pronis_token_and_gate_url(monkeypatch) -> None:
    for name in ("PRONIS_TOKEN", "PRONIS_POLICY_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PRONIS_TOKEN", "tok")
    monkeypatch.setenv("PRONIS_POLICY_URL", "http://127.0.0.1:9")
    env = coder._env()
    assert env["PRONIS_TOKEN"] == "tok"
    assert env["PRONIS_POLICY_URL"] == "http://127.0.0.1:9"
    assert "HAI_TOKEN" not in env and "HAI_POLICY_URL" not in env


def test_the_denied_secret_list_holds_both_token_spellings(monkeypatch) -> None:
    monkeypatch.delenv("PRONIS_TOKEN", raising=False)
    monkeypatch.delenv("HAI_TOKEN", raising=False)
    assert {"PRONIS_TOKEN", "HAI_TOKEN"} <= set(coder._secret_env_names())
    for have in ("PRONIS_TOKEN", "HAI_TOKEN"):
        monkeypatch.setenv(have, "t")
        assert not {"PRONIS_TOKEN", "HAI_TOKEN"} & set(coder._claude_env())
        monkeypatch.delenv(have)


def test_an_unsafe_run_has_every_tool_no_sandbox_and_asks_nothing(tmp_path: Path) -> None:
    argv = coder.claude_argv(HAIKU, cwd=tmp_path, unsafe=True)
    settings = json.loads(argv[argv.index("--settings") + 1])
    assert argv[argv.index("--permission-mode") + 1] == "bypassPermissions"
    assert argv[argv.index("--tools") + 1] == "Read,Edit,Write,Bash,Grep,Glob,WebSearch,WebFetch"
    assert "sandbox" not in settings and "permissions" not in settings
    # Still its own run: none of the owner's hooks, plugins or instructions.
    assert settings["disableAllHooks"] is True and settings["autoMemoryEnabled"] is False
    for safe in ({}, {"read_only": True}, {"web": True}):
        argv = coder.claude_argv(HAIKU, cwd=tmp_path, **safe)
        assert "bypassPermissions" not in argv
        assert json.loads(argv[argv.index("--settings") + 1])["sandbox"]["enabled"] is True


def test_an_unsafe_run_is_claude_only_and_keeps_the_callers_limit(tmp_path: Path, monkeypatch) -> None:
    seen: dict = {}
    monkeypatch.setattr(coder, "run_claude", lambda tier, prompt, **kw: seen.update(kw) or fake_step())
    monkeypatch.setattr(coder, "record_run", lambda step, *a, **k: step)
    coder.run_tier(dataclasses.replace(HAIKU, max_time_s=9000), "x", cwd=tmp_path, session_dir=tmp_path,
                   max_time_s=600, unsafe=True)
    assert seen["unsafe"] is True and seen["max_time_s"] == 600
    with pytest.raises(coder.CoderError, match="only a claude tier"):
        coder.run_tier(dataclasses.replace(HAIKU, runner="ctx"), "x", cwd=tmp_path, session_dir=tmp_path, unsafe=True)


def fake_step() -> coder.StepResult:
    return coder.StepResult(instruction="", ok=True, session_id="", session_path=None, text="", exit_code=0)


def test_a_claude_tiers_bash_reaches_the_hosts_it_names_only_in_an_editing_run_with_the_internet(tmp_path: Path) -> None:
    tier = coder.Tier("o", "claude", "opus", "x", bash_domains=("github.com",))

    def domains(**options) -> list[str] | None:
        argv = coder.claude_argv(tier, cwd=tmp_path, **options)
        return json.loads(argv[argv.index("--settings") + 1])["sandbox"]["network"].get("allowedDomains")

    assert domains(web=True) == ["github.com"]
    assert domains() is None and domains(web=True, read_only=True) is None
    path = tmp_path / "tiers.toml"
    path.write_text(MINIMAL_ROLES + '[tiers.q]\nrunner = "omp"\nmodel = "hai/q"\nuse_for = "x"\nbash_domains = ["a.b"]\n')
    with pytest.raises(coder.CoderError, match="only a claude tier"):
        coder.load_catalogue(path)
