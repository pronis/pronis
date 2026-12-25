"""The image tool tells the model the limits the door enforces.

A friend asked for "an image from all of this" and the model, knowing no limit, tried
outside it (report of 2026-12-24). The door (`context/src/context/boxes.py`) refuses a
prompt over MAX_IMAGE_PROMPT and an area over MAX_IMAGE_CELLS 16x16 cells; the engine's
tool description (`image_tool.py`) states both. Context is parsed, not imported: its
dependencies are not in the engine's venv.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

from openjarvis.tools.image_tool import ImageGenerateTool

BOXES = Path(__file__).resolve().parents[2] / "context" / "src" / "context" / "boxes.py"


def _door_constant(name: str) -> int:
    for node in ast.parse(BOXES.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
            return int(ast.literal_eval(node.value))
    raise AssertionError(f"{name} is no longer a constant in {BOXES}")


def test_the_tool_states_the_doors_limits():
    spec = ImageGenerateTool().spec
    prompt = _door_constant("MAX_IMAGE_PROMPT")
    side = math.isqrt(_door_constant("MAX_IMAGE_CELLS")) * 16
    assert f"{prompt} characters" in spec.description
    assert f"{prompt} characters" in spec.parameters["properties"]["prompt"]["description"]
    assert f"{side}x{side}" in spec.parameters["properties"]["size"]["description"]
