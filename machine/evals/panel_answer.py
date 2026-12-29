"""What an addon's panel answers, without a browser: `panel_eval.py`'s probe of a built panel.

    surface/.venv/bin/python machine/evals/panel_answer.py <addon folder> <panel id> [action ...]

Imports the addon's `[surface] handlers` as surface does (through `cockpit/panelcheck.py`) and prints
one JSON list: the panel's answer to `read`, then to each action given, in order, each as
`surface.panels.answer` returns it (`{"tree", "data"}` or `{"error"}`). An action may carry a
payload as `name:{"json": "object"}`. Runs under surface's interpreter, which has `surface`;
`XDG_STATE_HOME` is the caller's, so a probe's state stays where the caller put it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SURFACE = Path(__file__).resolve().parents[2] / "surface"
sys.path.insert(0, str(SURFACE / "cockpit"))
sys.path.insert(0, str(SURFACE / "src"))

import panelcheck

from surface import panels


def main(argv: list[str]) -> int:
    folder, pid, actions = Path(argv[0]).resolve(), argv[1], argv[2:]
    panelcheck.load_handlers(folder, panelcheck.manifest(folder))
    out = [panels.answer(pid, {"action": "read"})]
    for action in actions:
        name, _, payload = action.partition(":")
        out.append(panels.answer(pid, {**(json.loads(payload) if payload else {}), "action": name}))
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
