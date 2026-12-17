"""The setup card is not a private channel. Never list device or access details."""

import json
import subprocess
import sys
from pathlib import Path


def steps(root):
    alerts = None
    try:
        result = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("backup.py")), "status"],
                                capture_output=True, timeout=5, check=True)
        alerts = json.loads(result.stdout)["alerts"]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
    ready = alerts == []
    where = "Open Backup & Recovery privately under Trust and spend"
    detail = (f"It is on, but there is no checked backup yet. {where} to make the first one."
              if "not-proven" in (alerts or []) else f"{where}. Use ? for offline recovery.")
    return [dict(id="backup", label="Backup & Recovery", ok=ready, blocking=False, fix=None,
                 missing=[] if ready else ["private review"],
                 detail=detail)]
