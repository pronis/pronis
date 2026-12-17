"""The coding-agent configuration this composition ships is answerable.

Two defects this exists for. A `.mcp.json` command is spawned verbatim, so a
path that has moved fails at session start with an ENOENT the agent never
explains; and a relative command is resolved against the session's working
directory rather than the project root, so one written relative works from the
root and fails from every subdirectory. Both are silent in review.
"""

import json
import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MCP = REPO / ".mcp.json"

# `${VAR}` or `${VAR:-default}` — the name, and the default when it carries one.
VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def _expand(value: str) -> str:
    """What Claude Code spawns: the environment, else the `:-` default."""
    return VARIABLE.sub(lambda m: os.environ.get(m.group(1)) or m.group(2) or m.group(0), value)


def _servers():
    return json.loads(MCP.read_text())["mcpServers"]


def test_every_declared_server_names_an_executable_that_exists():
    servers = _servers()
    assert servers, f"{MCP.name} declares no server — did the file lose its content?"
    for name, server in servers.items():
        command = _expand(server["command"])
        assert "${" not in command, f"{name}: {server['command']} has no default to fall back on"
        assert Path(command).is_absolute(), (
            f"{name}: {command} is relative, and a relative command is resolved against the "
            "session's working directory, not the project root"
        )
        assert os.access(command, os.X_OK), f"{name}: {command} is not an executable on this box"


def test_no_default_nests_another_variable():
    """Claude Code does not expand a `${VAR}` inside a `:-` default: the first
    `}` closes the outer one, so `${X:-${HOME}/y}` is spawned as `${X}/y}`
    (measured 2026-09-21 — the server simply never connected). It is the
    obvious way to keep an override and lose the box-specific default at once,
    which is why this says so before the next edit tries it."""
    nested = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*:-[^}]*\$\{")
    values = []
    for server in _servers().values():
        values.append(server["command"])
        values.extend(server.get("args", []))
        values.extend(server.get("env", {}).values())
    assert values, f"{MCP.name} carries no values to check"
    offenders = [v for v in values if nested.search(v)]
    assert not offenders, f"a variable nested in a default is never expanded: {offenders}"


def test_the_memoryfield_server_is_pointed_at_a_field():
    root = _expand(_servers()["hai-memory"]["env"]["PRONIS_MEMORYFIELD_ROOT"])
    assert "${" not in root, f"{root} has no default to fall back on"
    assert Path(root).is_absolute(), f"{root} is relative"


def test_every_area_with_its_own_rules_still_has_them():
    # The root file was split on 2026-09-16 so a session pays only for the area
    # it reads in; an area losing its file silently returns to no rules at all.
    # Each sidecar is its own repository and carries its own file, so an area
    # that is not checked out beside this one is skipped rather than failed.
    areas = ["surface", "context", "voice", "research", "machine", "background"]
    present = [area for area in areas if (REPO / area).is_dir()]
    assert "machine" in present and "background" in present, "this repo's own areas are missing"
    missing = [area for area in present if not (REPO / area / "CLAUDE.md").is_file()]
    assert not missing, f"no CLAUDE.md in: {', '.join(missing)}"


def test_the_experimental_claude_settings_still_park_and_still_stamp_the_tab():
    """`machine/policy/claude_shared_settings.json` is the file to edit when trying
    something out on the cockpit's `claude-shared` launcher, so it is allowed to
    drift from `claude_hooks.json` — except in the two places that are not
    decoration. Without the `PermissionRequest` hook that launcher's questions
    reach the orb from nowhere; without the state hooks its tab row dot never
    moves, and `effective_state` reads a pane that has simply gone quiet as
    still working."""
    settings = json.loads((REPO / "machine/policy/claude_shared_settings.json").read_text())
    hooks = settings["hooks"]
    commands = [
        hook["command"] for event in hooks.values() for entry in event for hook in entry["hooks"]
    ]
    assert any("claude_permission_hook.py" in c for c in commands), (
        "no PermissionRequest hook: claude-shared's permission prompts are answerable "
        "in its terminal and nowhere else"
    )
    assert any("pane_state.sh" in c for c in commands), (
        "no state hooks: the claude-shared tab's dot never leaves where it started"
    )
    assert "PermissionRequest" in hooks and "Stop" in hooks, (
        "a parked row is swept by Stop; without it an answered dialog leaves a card behind"
    )


def test_the_experimental_claude_settings_keep_the_owner_out_of_their_context():
    """`--setting-sources project` drops the owner's user *settings*; his
    `~/.claude/CLAUDE.md` is not one of them and loads anyway — measured
    2026-09-21, the phrase "Seat on, seat off" was in a `claude-shared` child's
    context until `claudeMdExcludes` named that file. The patterns are globs
    with no expansion: `~/...` and `$HOME/...` both matched nothing and the
    file still loaded, `**/.claude/CLAUDE.md` is what kept it out and stays
    true on a box that is not this one.
    """
    excludes = json.loads(
        (REPO / "machine/policy/claude_shared_settings.json").read_text()
    )["claudeMdExcludes"]
    assert any(p.startswith("**/") for p in excludes), (
        "an absolute or ~-prefixed exclude: the first is this box's home, the second "
        "expands to nothing and silently excludes no file"
    )
    assert any(p.endswith(".claude/CLAUDE.md") for p in excludes), (
        "nothing excludes the owner's global instructions, so they load into a "
        "launcher whose whole point is that they do not"
    )
