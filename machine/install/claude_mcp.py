#!/usr/bin/env python3
"""Points Claude Code's user-scope `anneal-memory` MCP entry at the pinned binary.

    machine/install/claude_mcp.py     # prints one line when it changed (or could not change) the entry, else nothing

An entry that launches anneal-memory any other way (an unpinned `uvx`, levain's pipx copy) runs a version
that is not the box's pin, and an unpinned one rewrote a synced continuity file from another box.
The entry's `--db …` arguments and every other key stay as they are; no other part of ~/.claude.json
is printed or touched. Stdlib only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import companions  # noqa: E402

NAME = "anneal-memory"
#: The entry's key: levain and `claude mcp add` wrote it as anneal_memory on the owner's boxes.
KEYS = ("anneal_memory", "anneal-memory")


def pin() -> str:
    return next(row["version"] for row in companions.table() if row["id"] == "anneal")


def runs_pin(binary: str) -> bool:
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return pin() in out.split()


def repoint_anneal() -> str | None:
    home = Path.home()
    config = home / ".claude.json"
    binary = str(home / ".local/bin/anneal-memory")
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:  # caught mid-write by a running session; the next install run retries
        return f"{config}: unreadable just now, the anneal-memory MCP entry is checked next run"
    servers = data.get("mcpServers") or {}
    entry = next((servers[key] for key in KEYS if key in servers), None)
    if not isinstance(entry, dict) or entry.get("command") == binary:
        return None
    args = entry.get("args") or []
    if "--db" not in args:
        return f"{config}: the {NAME} MCP entry has no --db argument, left as it is"
    if not runs_pin(binary):
        # A declined anneal update leaves levain's 0.9.9 (or nothing) there, which cannot open a 4.x store.
        return f"{binary} is not the pinned {NAME} {pin()} yet, so the {NAME} MCP entry was left as it is"
    old = entry.get("command")
    entry["command"] = binary
    entry["args"] = args[args.index("--db"):]
    tmp = config.with_name(config.name + ".mcp-tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, config.stat().st_mode & 0o777)
    tmp.replace(config)
    return f"Claude Code's {NAME} MCP entry ran {old}, now runs {binary}"


if __name__ == "__main__":
    line = repoint_anneal()
    if line:
        print(line)
    sys.exit(0)
