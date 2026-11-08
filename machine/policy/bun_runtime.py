"""The runtime the omp hook tests drive a hook under.

bun itself where it is installed; otherwise omp's own binary, which is bun
compiled in and acts as the bun CLI when `BUN_BE_BUN=1` is in its environment.
omp moved from `~/.bun` to a mise install, and every hook test had been
skipping since on a box with no separate bun.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def _find() -> tuple[list[str], dict[str, str]] | None:
    for bun in (Path.home() / ".bun" / "bin" / "bun", shutil.which("bun")):
        if bun and Path(bun).exists():
            return [str(bun)], {}
    if omp := shutil.which("omp"):
        return [omp], {"BUN_BE_BUN": "1"}
    return None


RUNTIME = _find()


def argv(*args: str) -> list[str]:
    assert RUNTIME is not None, "no bun runtime: guard the test with `RUNTIME is None`"
    return [*RUNTIME[0], *args]


def env(base: dict[str, str] | None = None) -> dict[str, str]:
    """`base` (the inherited environment when None) plus what the runtime needs;
    only the child's copy, so nothing else this process spawns turns into bun."""
    assert RUNTIME is not None, "no bun runtime: guard the test with `RUNTIME is None`"
    return {**(os.environ if base is None else base), **RUNTIME[1]}
