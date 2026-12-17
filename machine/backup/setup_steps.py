"""The setup card is not a private channel. Never list device or access details."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RESTIC = "/usr/bin/restic"  # the one path the worker accepts (routes.binary)
INSTALL = {"apt": "sudo apt install restic", "pacman": "sudo pacman -S restic", "dnf": "sudo dnf install restic"}
BUSY = b"Another operation is running"
TRIES, WAIT_S = 8, 0.25


def _alerts():
    """The worker's alerts; "busy" while something else holds its lock, None when it cannot say."""
    for attempt in range(TRIES):
        if attempt:
            time.sleep(WAIT_S)  # The page asks for the panel and this card together: only one gets the lock.
        try:
            result = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("backup.py")), "status"],
                                    capture_output=True, timeout=5)
            if result.returncode == 0:
                return json.loads(result.stdout)["alerts"]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            return None
        if BUSY not in result.stderr:
            return None
    return "busy"


def steps(root):
    alerts, fix = _alerts(), None
    ready = alerts in ([], "busy")  # Busy past the wait is a backup or a check at work: nothing to ask for.
    where = "Backup & Recovery privately under Trust and spend"
    if not os.path.lexists(RESTIC) and not ready:
        fix = next((c for tool, c in INSTALL.items() if shutil.which(tool)), "install restic with your package manager")
        detail = f"Needs restic first. In a terminal: {fix}\nThen open {where}."
    elif "not-proven" in (alerts or []):
        detail = f"It is on, but there is no checked backup yet. Open {where} to make the first one."
    else:
        detail = f"Open {where}. Use ? for offline recovery."
    return [dict(id="backup", label="Backup & Recovery", ok=ready, blocking=False, fix=fix,
                 missing=[] if ready else ["restic"] if fix else ["private review"],
                 detail=detail)]
