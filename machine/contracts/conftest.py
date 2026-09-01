"""Make the EvolveJarvis fork importable for the contract tests.

The gate runs these with the evolve worktree's venv, where ``openjarvis`` is an
editable install; the path fallback keeps them runnable from any interpreter
that has fastapi + pytest (RULES.md: stdlib + openjarvis + pytest only).
"""

from __future__ import annotations

import sys
from pathlib import Path

_EVOLVE_SRC = Path.home() / "Documents" / "GitHub" / ".wt" / "evolve" / "src"

try:  # noqa: SIM105 — the import is the probe, not the goal
    import openjarvis  # noqa: F401
except ImportError:  # pragma: no cover — only when no editable install exists
    sys.path.insert(0, str(_EVOLVE_SRC))
