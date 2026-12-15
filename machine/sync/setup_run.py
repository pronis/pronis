"""install.sh, started by git_sync for an update that changed setup (D.193).

The person sees it begin and end in the Activity panel: one row, which says the run started and is
replaced when it ends by whether it finished. git_sync runs this in a cockpit terminal tab the cockpit does not
switch to, or in a background unit on a box whose cockpit is down.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from machine import notify  # needs ROOT on sys.path first
from machine.name import NAME

#: The started notice's own name, which the closing notice reuses to replace its row.
REF = "setup-by-itself"
def _say(title: str, body: str, urgency: str = "normal", ref: str = "") -> None:
    # A notice that cannot be shown must never stop the setup run.
    try:
        notify.send(title, body, urgency, ref=ref)
    except (OSError, subprocess.SubprocessError):
        pass


def main(updating: str, install: Path = ROOT / "machine/install/install.sh") -> int:
    _say(f"{NAME} update started",
         updating + "It changed setup, so install.sh is running by itself, shown in an install.sh tab "
         "when the cockpit is open. "
         "At its end it restarts the services with nothing running in them.", ref=REF)
    # Nobody started it, so nothing waits on a question: with no tty on its input, install.sh asks none.
    code = subprocess.run(["sh", str(install)], stdin=subprocess.DEVNULL, check=False).returncode
    # Under the started notice's ref, so the Activity panel shows one row per update, its "started"
    # turned into how it ended (owner, 2026-12-09).
    if code == 0:
        _say(f"{NAME} update done",
             "Setup finished and the idle services restarted. A service that was busy restarts "
             "at a later sync, or from the cockpit's restart button.", ref=REF)
    else:
        _say(f"{NAME} update did not finish",
             f"install.sh stopped with exit code {code}: its install.sh tab in the cockpit "
             "(or journalctl --user -u pronis-setup) shows why. "
             "Run setup on the setup card to try again.", "critical", ref=REF)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
