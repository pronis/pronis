#!/usr/bin/env python3
"""Zed's cockpit tasks, labelled with the system's name: a Claude or omp tab started from Zed in the open project, shown in the
cockpit's tab row too, or a cockpit tab already working there joined from Zed's terminal.

    machine/install/zed_tasks.py          # writes or updates ~/.config/zed/tasks.json

Each task runs surface's `project_tab` (docs/terminal.md, "From Zed"). The tasks this
owns are the ones whose label starts with that name (or the "HAI: " an earlier run wrote,
which starts a module that is gone); every other task in the file is kept as it was. A file this cannot read as JSON (Zed allows trailing commas) is left untouched and
named, with the tasks to paste. Nothing happens on a box without Zed's config folder.

Stdlib only; idempotent.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from machine.name import NAME  # noqa: E402

PREFIX = f"{NAME}: "
OLD_PREFIX = "HAI: "
PYTHON = "$HOME/.local/share/pronis/root/surface/.venv/bin/python"


def _task(label: str, *args: str) -> dict:
    return {
        "label": PREFIX + label,
        "command": PYTHON,
        "args": ["-m", "surface.terminals.project_tab", *args, "$ZED_WORKTREE_ROOT"],
        "use_new_terminal": True,
        "allow_concurrent_runs": True,
        "reveal": "always",
        # Detaching exits 0, so the spent terminal closes; a refusal stays on screen.
        "hide": "on_success",
        "show_summary": False,
        "show_command": False,
    }


TASKS = [
    _task("new Claude tab in this project", "new", "claude"),
    _task("new omp tab in this project", "new", "omp"),
    _task("join a cockpit tab in this project", "attach"),
]


def _jsonc(text: str) -> list:
    """Zed writes whole-line `//` comments in a fresh tasks.json; those are dropped."""
    kept = [line for line in text.splitlines() if not line.lstrip().startswith("//")]
    value = json.loads("\n".join(kept) or "[]")
    if not isinstance(value, list):
        raise ValueError("not a list of tasks")
    return value


def merge(text: str | None) -> str:
    current = [] if text is None else _jsonc(text)
    others = [t for t in current if not str(t.get("label", "")).startswith((PREFIX, OLD_PREFIX))]
    return json.dumps(others + TASKS, indent=2) + "\n"


def main() -> int:
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "zed"
    if not folder.is_dir():
        print("zed-tasks: no Zed config folder, nothing to do")
        return 0
    path = folder / "tasks.json"
    try:
        new = merge(path.read_text() if path.exists() else None)
    except (ValueError, AttributeError) as exc:
        print(f"zed-tasks: {path} is not plain JSON ({exc}); left as it is. Add these tasks by hand:")
        print(json.dumps(TASKS, indent=2))
        return 0
    if path.exists() and path.read_text() == new:
        print(f"zed-tasks: {path} already current")
        return 0
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(new)
    tmp.replace(path)
    print(f"zed-tasks: {path} has the {NAME} tasks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
