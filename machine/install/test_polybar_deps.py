"""Every program a tracked Polybar script runs is installed by setup on another box.

The bar's scripts are symlinked from this repo, so a new program one of them calls
reaches the other box on the next pull while its package does not. The GPU module
once called `sqlite3` with nothing in setup to install it (2026-10-27), and only
the owner noticed. Any command these scripts run is therefore a shell keyword or
builtin, a base tool every install has, a program the hardware's own driver ships, or
a package the Polybar companion's install line names.
"""

from __future__ import annotations

import re
from pathlib import Path

import companions

SCRIPTS = Path(__file__).with_name("polybar") / "scripts"

SHELL = {
    "case", "do", "done", "elif", "else", "esac", "fi", "for", "if", "then", "while",
    "continue", "break", "echo", "exec", "exit", "read", "return", "set", "shift", "test",
}
#: Present on every box this installs on (coreutils, util-linux, findutils, iproute2,
#: grep, sed, gawk): never a package of its own to add.
BASE = {
    "awk", "cat", "cut", "date", "dirname", "find", "grep", "head", "ls", "paste", "readlink",
    "sed", "sleep", "sort", "ip", "ss", "tail", "tr", "uniq", "wc",
}
#: Installed with the hardware's own driver, never by this repo.
DRIVER = {"nvidia-smi"}

# A word in command position: line start, after a pipe, `;`, `{`, `$(`, `&&`, `||`,
# or a keyword that starts a command. An assignment (`x=`) or case label (`x)`) is not one.
COMMAND = re.compile(
    r"(?:^|[|;]|(?<!\$)\{|\$\(|&&|\|\||\b(?:then|do|else|exec)\s)\s*([a-z][a-z0-9_.-]*)(?![=)*\w.-])",
    re.M,
)


def commands(script: Path) -> set[str]:
    lines = [ln for ln in script.read_text().splitlines() if not ln.lstrip().startswith("#")]
    src = re.sub(r"'[^']*'", "''", "\n".join(lines))  # awk and SQL bodies are data
    functions = set(re.findall(r"^([a-z_]+)\(\)", src, re.M))
    return set(COMMAND.findall(src)) - functions - SHELL


def test_every_command_a_bar_script_runs_is_installed_by_setup():
    scripts = sorted(SCRIPTS.glob("*.sh"))
    assert scripts, f"no bar scripts under {SCRIPTS}"
    (polybar,) = [app for app in companions.TABLE if app["id"] == "polybar"]
    named = set(re.findall(r"[a-z0-9][a-z0-9.+-]*", polybar["command"]))
    seen = {s.name: commands(s) for s in scripts}
    assert "nvidia-smi" in seen["gpu.sh"] and "awk" in seen["watts.sh"], seen  # the parse finds real calls
    missing = {
        name: sorted(c for c in cmds if c not in BASE | DRIVER | named)
        for name, cmds in seen.items()
    }
    assert not any(missing.values()), (
        f"bar scripts run programs setup never installs: {missing}; name the package in"
        " the Polybar entry's command in companions.py (and warn in post_polybar)"
    )
