"""The setup card is not a private channel. Never list device or access details."""

import json
import subprocess
import sys
from pathlib import Path


def steps(root):
    ready = False
    try:
        result = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("backup.py")), "status"],
                                capture_output=True, timeout=5, check=True)
        ready = not json.loads(result.stdout)["alerts"]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
    return [dict(id="backup", label="Backup & Recovery", ok=ready, blocking=False, fix=None,
                 missing=[] if ready else ["private review"],
                 detail="Open Backup & Recovery privately under Trust and spend. Use ? for offline recovery.")]
