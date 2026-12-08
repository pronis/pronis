"""install.sh, started by git_sync for an update that changed setup (D.193).

The person sees it begin and end in the Activity panel: one notice when the run starts and one when it
ends, saying whether it finished. git_sync runs this in a cockpit terminal tab the cockpit does not
switch to, or in a background unit on a box whose cockpit is down.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from machine import notify  # needs ROOT on sys.path first
from machine.name import NAME

#: The started notice's own name, which the closing notice marks read.
REF = "setup-by-itself"
#: How many of the update's titles the started notice names; the rest are counted.
SHOWN = 5


def _say(title: str, body: str, urgency: str = "normal", ref: str = "") -> None:
    # A notice that cannot be shown must never stop the setup run.
    try:
        notify.send(title, body, urgency, ref=ref)
    except (OSError, subprocess.SubprocessError):
        pass


def updating(titles: list[str]) -> str:
    """The started notice's first line: the update's commit titles, the first few by name."""
    if not titles:
        return ""
    more = len(titles) - SHOWN
    return "Updating: " + "; ".join(titles[:SHOWN]) + (f"; and {more} more" if more > 0 else "") + ". "


def main(titles: list[str], install: Path = ROOT / "machine/install/install.sh") -> int:
    _say(f"{NAME} update started",
         updating(titles) + "It changed setup, so install.sh is running by itself, shown in an install.sh tab "
         "when the cockpit is open. "
         "At its end it restarts the services with nothing running in them.", ref=REF)
    # Nobody started it, so nothing waits on a question: with no tty on its input, install.sh asks none.
    code = subprocess.run(["sh", str(install)], stdin=subprocess.DEVNULL, check=False).returncode
    # No token, no surface, no websockets: the started notice just stays unread.
    with contextlib.suppress(Exception):
        notify.done(REF)
    if code == 0:
        _say(f"{NAME} update done",
             "Setup finished and the idle services restarted. A service that was busy restarts "
             "at a later sync, or from the cockpit's restart button.")
    else:
        _say(f"{NAME} update did not finish",
             f"install.sh stopped with exit code {code}: its install.sh tab in the cockpit "
             "(or journalctl --user -u pronis-setup) shows why. "
             "Run setup on the setup card to try again.", "critical")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
