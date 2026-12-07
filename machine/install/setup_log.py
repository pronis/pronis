"""The last setup runs, read back from the journal, for the owner's agents.

`install.sh` sends every run's output to the user journal under the identifier
`hai-install` (`journal_tee`), so a run the owner started from the setup card or a
terminal can be read after the fact. This reads only that identifier: the rest of
the journal carries chat traffic (bridge logs name rooms and handles), which an
agent asking "what did setup say?" has no need for.

Before a line leaves, the home folder becomes `~` and anything shaped like a token
is replaced, since a setup line can print a URL that carries one.

    setup_log.py [--runs N]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

IDENTIFIER = "hai-install"
#: Journal entries read back: one full install run is about 300 lines.
MAX_ENTRIES = 5000
MAX_RUNS = 5
_TOKEN_PARAM = re.compile(r"(?i)\b(token|key|secret|password|access_token)=[^\s&\"']+")
_TOKEN_LIKE = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")


def redact(line: str, home: str = str(Path.home())) -> str:
    line = line.replace(home, "~")
    line = _TOKEN_PARAM.sub(lambda m: f"{m.group(1)}=[redacted]", line)
    return _TOKEN_LIKE.sub("[redacted]", line)


def runs(count: int = 1, *, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[dict]:
    """The last `count` setup runs, oldest first: {"started": ISO time, "lines": [...]}.

    One run is one `journal_tee` process, so entries are grouped by their pid."""
    done = run(["journalctl", "--user", "-t", IDENTIFIER, "-o", "json", "--no-pager", "-n", str(MAX_ENTRIES)],
               capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise OSError(f"journalctl failed: {done.stderr.strip()[-200:]}")
    grouped: dict[str, dict] = {}
    for raw in done.stdout.splitlines():
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        message = entry.get("MESSAGE")
        if not isinstance(message, str):  # journald stores non-UTF-8 text as a byte list
            continue
        key = f"{entry.get('_BOOT_ID')}:{entry.get('_PID')}"
        if key not in grouped:
            when = datetime.fromtimestamp(int(entry.get("__REALTIME_TIMESTAMP", 0)) / 1e6).astimezone()
            grouped[key] = {"started": when.isoformat(timespec="seconds"), "lines": []}
        grouped[key]["lines"].append(redact(message))
    return list(grouped.values())[-max(1, min(count, MAX_RUNS)):]


def main() -> int:
    ap = argparse.ArgumentParser(description="The last setup runs, read back from the journal.")
    ap.add_argument("--runs", type=int, default=1, help=f"how many of the last runs (at most {MAX_RUNS})")
    found = runs(ap.parse_args().runs)
    if not found:
        print("No setup run is in the journal.")
    for r in found:
        print(f"== setup run started {r['started']}", *r["lines"], sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
