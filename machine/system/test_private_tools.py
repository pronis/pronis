"""A tool the engine calls private marks its talk private in the cockpit too.

The engine names them in `security/taint.py` (`PRIVATE_OUTPUT_TOOLS`), the cockpit in surface's
`gateway.SECRET_TOOLS`. A tool on the first list alone would let what it read follow the talk to
a cloud model (D.130).
Run: engine/.venv/bin/python -m pytest machine/system/test_private_tools.py
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: The model sees note names from the first and nothing from the second (D.129).
NO_MARK = {"vault_find", "research_private"}


def _names(path: str, constant: str) -> set[str]:
    for node in ast.parse((ROOT / path).read_text(encoding="utf-8")).body:
        target = getattr(node, "target", None) or (getattr(node, "targets", None) or [None])[0]
        if getattr(target, "id", "") == constant:
            return set(ast.literal_eval(node.value.args[0]))
    raise AssertionError(f"{path} has no {constant}")


def test_every_tool_the_engine_calls_private_marks_its_talk():
    private = _names("engine/src/openjarvis/security/taint.py", "PRIVATE_OUTPUT_TOOLS")
    assert {"mail", "vault_read", "gmail_get_thread"} <= private
    assert private - NO_MARK <= _names("surface/src/surface/gateway.py", "SECRET_TOOLS")
