"""claude_mcp.py: Claude Code's user-scope anneal-memory entry must run the pinned binary, whatever launched it before."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import claude_mcp

SCRIPT = Path(claude_mcp.__file__)


def binary(home, version):
    """A ~/.local/bin/anneal-memory that answers `--version` like the real one."""
    path = home / ".local/bin/anneal-memory"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho 'anneal-memory {version}'\n")
    path.chmod(0o755)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    binary(tmp_path, claude_mcp.pin())
    return tmp_path


def write(home, entry, key="anneal-memory", **extra):
    cfg = home / ".claude.json"
    cfg.write_text(json.dumps({"secret": "s3cr3t", "mcpServers": {key: entry, "other": {"command": "x"}}, **extra}))
    return cfg


def test_the_underscore_key_levain_writes_is_repointed_too(home):
    cfg = write(home, {"type": "stdio", "command": "uvx", "args": ["anneal-memory==4.0.5", "--db", "/d/m.db", "serve"]},
                key="anneal_memory")
    assert claude_mcp.repoint_anneal()
    entry = json.loads(cfg.read_text())["mcpServers"]["anneal_memory"]
    assert (entry["command"], entry["args"]) == (pinned(home), ["--db", "/d/m.db", "serve"])


def pinned(home):
    return str(home / ".local/bin/anneal-memory")


@pytest.mark.parametrize("command,args", [
    ("uvx", ["anneal-memory==4.0.5", "--db", "/d/memory.db", "serve"]),
    ("uvx", ["anneal-memory", "--db", "/d/memory.db", "serve"]),
    ("/home/x/.local/share/pipx/venvs/levain/bin/anneal-memory", ["--db", "/d/memory.db", "serve"]),
])
def test_another_command_is_pointed_at_the_pinned_binary_keeping_its_db(home, command, args):
    cfg = write(home, {"type": "stdio", "command": command, "args": args, "env": {"A": "1"}})
    line = claude_mcp.repoint_anneal()
    assert line and "anneal-memory" in line and "s3cr3t" not in line
    data = json.loads(cfg.read_text())
    assert data["mcpServers"]["anneal-memory"] == {
        "type": "stdio", "command": pinned(home), "args": ["--db", "/d/memory.db", "serve"], "env": {"A": "1"}}
    assert data["secret"] == "s3cr3t" and data["mcpServers"]["other"] == {"command": "x"}


def test_a_correct_entry_is_left_alone_byte_for_byte(home):
    cfg = write(home, {"type": "stdio", "command": pinned(home), "args": ["--db", "/d/memory.db", "serve"]})
    before = cfg.read_text()
    assert claude_mcp.repoint_anneal() is None
    assert cfg.read_text() == before


def test_absent_file_or_entry_changes_nothing(home):
    assert claude_mcp.repoint_anneal() is None
    cfg = home / ".claude.json"
    cfg.write_text(json.dumps({"mcpServers": {}}))
    assert claude_mcp.repoint_anneal() is None
    assert json.loads(cfg.read_text()) == {"mcpServers": {}}


def test_unreadable_json_is_reported_and_never_rewritten(home):
    cfg = home / ".claude.json"
    cfg.write_text("{half")
    assert "unreadable" in claude_mcp.repoint_anneal()
    assert cfg.read_text() == "{half"


def test_an_entry_without_a_db_is_reported_not_guessed(home):
    cfg = write(home, {"command": "uvx", "args": ["anneal-memory", "serve"]})
    before = cfg.read_text()
    assert "--db" in claude_mcp.repoint_anneal()
    assert cfg.read_text() == before


def test_file_mode_survives_and_the_cli_prints_one_line(home):
    cfg = write(home, {"command": "uvx", "args": ["anneal-memory", "--db", "/d/m.db", "serve"]})
    cfg.chmod(0o600)
    out = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True,
                         env={"HOME": str(home), "PATH": os.environ["PATH"]})
    assert out.returncode == 0 and len(out.stdout.strip().splitlines()) == 1 and "s3cr3t" not in out.stdout
    assert cfg.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("version", ["0.9.9", None])
def test_an_entry_is_not_pointed_at_a_binary_that_is_not_the_pin(home, version):
    # Someone declined the anneal update: ~/.local/bin still holds levain's 0.9.9 (or nothing),
    # which cannot open a 4.x store, so the working uvx entry stays until the pin is installed.
    entry = {"type": "stdio", "command": "uvx", "args": ["anneal-memory==4.0.5", "--db", "/d/m.db", "serve"]}
    cfg = write(home, entry)
    if version:
        binary(home, version)
    else:
        (home / ".local/bin/anneal-memory").unlink()
    line = claude_mcp.repoint_anneal()
    assert line and "not the pinned" in line
    assert json.loads(cfg.read_text())["mcpServers"]["anneal-memory"] == entry
