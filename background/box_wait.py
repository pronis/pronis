"""How long one of the owner's model boxes was serving someone else while a coding agent ran.

hai-context's gate puts a lane's calls behind everyone's who is not a background job, and cuts
the one running when the owner's arrives (`context/src/context/gate.py`). An agent's time limit
is for its own work, so `coder.run_step` gives this time back (2026-12-15: a red-team scan may
hold the box for hours). Read from hai-context's record of calls, read-only: the agent's own
session shows only a slow reply, whatever made it slow.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from openjarvis.core.pronis import env as pronis_env, home as pronis_home

#: Whose calls the lane's never wait behind: its own and the box's other background jobs.
BACKGROUND_PRINCIPALS = frozenset({"omp", "evals", "scheduler"})
#: `gate.OWNER_HOLD_S`, restated: under `background_wait` `absolute` the gate holds background
#: calls this long after a person's last one.
HOLD_S = 120.0


def _read_json(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _config(key: str, name: str) -> dict:
    return _read_json(Path(pronis_env(key) or pronis_home("config") / name).expanduser())


def _box_url(model: str) -> str:
    """The address of the box `hai/box/<name>/<model>` names, or "" when it names none."""
    parts = model.split("/")
    if parts[1:2] != ["box"] or len(parts) < 4:
        return ""
    boxes = _config("PRONIS_BOXES_FILE", "boxes.json").get("boxes")
    entry = boxes.get(parts[2]) if isinstance(boxes, dict) else None
    url = entry.get("url") if isinstance(entry, dict) else None
    return url.rstrip("/") if isinstance(url, str) else ""


def box_wait_s(model: str, since: float, until: float) -> float:
    """Seconds between `since` and `until` (epoch) in which `model`'s box was someone else's.

    Overlapping calls count once. The time an agent spent in its own tools meanwhile is counted
    too: the record cannot tell, and the error is in the agent's favour. 0 when the model is on
    no box, or when the record cannot be read (said on stderr)."""
    url = _box_url(model)
    if not url:
        return 0.0
    hold = HOLD_S if _config("PRONIS_SHARING_FILE", "sharing.json").get("background_wait") == "absolute" else 0.0
    path = Path(pronis_env("PRONIS_CONTEXT_DB") or pronis_home("share") / "context" / "transcripts.sqlite3").expanduser()
    spans: list[tuple[float, float]] = []
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            # Newest first, stopping an hour before `since`: the table has no index on time and takes
            # 5 s to scan whole. No call lasts an hour (a Tiiny cuts a reply at 600 s).
            for started, finished, upstream, who in db.execute(
                    "select started_at, finished_at, upstream, principal from exchanges order by id desc"):
                begun = datetime.fromisoformat(started).timestamp()
                if begun < since - 3600:
                    break
                if who in BACKGROUND_PRINCIPALS or not upstream.startswith(f"{url}/"):
                    continue
                # A row a restart left open says only when the call began.
                ended = datetime.fromisoformat(finished).timestamp() if finished else begun
                spans.append((max(begun, since), min(ended + hold, until)))
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError) as err:
        print(f"box wait: cannot read {path}: {err}; no time is given back", file=sys.stderr)
        return 0.0
    total, reached = 0.0, since
    for begun, ended in sorted(spans):
        total += max(0.0, ended - max(begun, reached))
        reached = max(reached, ended)
    return round(total, 1)
