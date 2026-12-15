"""Every command this repo runs out of a sidecar's virtualenv is one that sidecar installs.

A wrong name fails silently: the caller reports "no research" and carries on (the rename wrote
`research/.venv/bin/research`, which no sidecar ships, 2026-12-11).
"""

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SIDECARS = ("context", "research", "senses", "surface", "texting", "voice")
#: `research/.venv/bin/pronis-research`, also written as `"research" / ".venv" / "bin" / "pronis-research"`.
USE = re.compile(r"\b(%s)[\"' /]+\.venv[\"' /]+bin[\"' /]+([a-z][a-z0-9-]+)" % "|".join(SIDECARS))
#: In every virtualenv, or a dependency's command rather than the sidecar's own.
COMMON = {"python", "python3", "pytest", "ruff", "pip", "uv"}


def _uses() -> dict[tuple[str, str], str]:
    files = subprocess.run(["git", "ls-files", "*.py", "*.sh", "*.service", "*.json", "*.toml"], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.split()
    found = {}
    for name in files:
        path = ROOT / name
        if path.name.startswith("test_") or not path.is_file():
            continue
        for repo, command in USE.findall(path.read_text(encoding="utf-8", errors="replace")):
            if command not in COMMON:
                found[repo, command] = name
    return found


def test_each_sidecar_command_is_one_the_sidecar_installs():
    uses = _uses()
    assert ("research", "pronis-research") in uses and ("context", "pronis-context") in uses
    here = {repo for repo, _ in uses if (ROOT / repo / "pyproject.toml").is_file()}
    if not here:
        pytest.skip("no sidecar beside the root")
    scripts = {repo: set(tomllib.loads((ROOT / repo / "pyproject.toml").read_text())["project"].get("scripts", {}))
               for repo in here}
    wrong = {use: where for use, where in uses.items() if use[0] in here and use[1] not in scripts[use[0]]}
    assert not wrong, wrong
