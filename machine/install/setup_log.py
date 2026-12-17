"""What the last setup runs and the sync's own passes printed, read back from the journal.

A setup run on a terminal reaches the user journal under the tag `install`
(`journal_tee`); one git_sync started with the cockpit down runs in the unit
`pronis-setup`, whose output the journal has anyway. The timer's sync passes are
in their own unit. Only those are read: the rest of the journal carries chat
traffic (bridge logs name rooms and handles).

Before a line leaves, the home folder becomes `~` and anything that reads like a
secret is replaced, since a setup line can print a URL or an error that carries one.
A harmless word after "password:" goes too: hiding too much is the safe mistake.

    engine/.venv/bin/python machine/install/setup_log.py [--log setup|sync] [--runs N]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

from openjarvis.security.scanner import SecretScanner

#: The journal fields that find each log's runs; `+` is journalctl's "or".
LOGS = {
    "setup": ["SYSLOG_IDENTIFIER=install", "+", "_SYSTEMD_USER_UNIT=pronis-setup.service"],
    "sync": ["_SYSTEMD_USER_UNIT=pronis-git-sync.service"],
}
#: Entries searched for the last runs: a setup run is about 350 lines, a sync pass 15.
MAX_ENTRIES = 5000
MAX_RUNS = 5
#: What a sync pass says of a repository it left alone; a pass of only these is not worth a place.
_ROUTINE = re.compile(r": (level at [0-9a-f]+|at its addons catalogue pin)$")

#: A line is cut here before the patterns run: journald lets one reach 48,000 characters.
MAX_LINE = 2000

_URL_LOGIN = re.compile(r"(://)[^/\s]+@")
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}")
_NAMED = re.compile(
    r"(?i)((?:token|key|secret|password|passwd|pwd|passphrase|signature|[?&]sig|[?&]code|\bsession|\bauthorization)"
    r"[\"']?\s*[=:]\s*|--[a-z-]*(?:token|key|secret|password|passphrase)\s+)"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s&\"']+)")
_TOKEN_LIKE = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")
_SCANNER = SecretScanner()


def redact(line: str, home: str = str(Path.home())) -> str:
    if len(line) > MAX_LINE:
        line = f"{line[:MAX_LINE]} ({len(line) - MAX_LINE} more characters left out)"
    line = _SCANNER.redact(line.replace(home, "~"))
    line = _URL_LOGIN.sub(r"\1[redacted]@", line)
    line = _BEARER.sub(r"\1 [redacted]", line)
    line = _NAMED.sub(r"\1[redacted]", line)
    return _TOKEN_LIKE.sub("[redacted]", line)


def _entries(run: Callable[..., subprocess.CompletedProcess], *args: str) -> list[dict]:
    """The journal's text entries for these matches, oldest first."""
    done = run(["journalctl", "--user", "-o", "json", "--no-pager", *args],
               capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise OSError(f"journalctl failed: {done.stderr.strip()[-200:]}")
    found = []
    for raw in done.stdout.splitlines():
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        # journald stores non-UTF-8 text as a byte list, and a run's lines share one stream.
        if isinstance(entry.get("MESSAGE"), str) and entry.get("_STREAM_ID"):
            found.append(entry)
    return found


def runs(count: int = 1, log: str = "setup", *,
         run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[dict]:
    """The last `count` runs of `log`, oldest first: {"started": ISO time, "lines": [...]}.

    A sync pass that changed nothing is left out, and so is each line saying a repository was level."""
    def routine(entry: dict) -> bool:
        return log == "sync" and bool(_ROUTINE.search(entry["MESSAGE"]))

    streams = list(dict.fromkeys(
        e["_STREAM_ID"] for e in _entries(run, "-n", str(MAX_ENTRIES), *LOGS[log]) if not routine(e)))
    streams = streams[-max(1, min(count, MAX_RUNS)):]
    if not streams:
        return []
    grouped: dict[str, dict] = {}
    # Read again by stream: journald loses the unit of a line whose command ended at once, which
    # is how a command that failed looks, and the search above may have cut the oldest run.
    for e in _entries(run, *(f"_STREAM_ID={s}" for s in streams)):
        when = datetime.fromtimestamp(int(e.get("__REALTIME_TIMESTAMP", 0)) / 1e6).astimezone()
        one = grouped.setdefault(e["_STREAM_ID"], {"started": when.isoformat(timespec="seconds"), "lines": []})
        if not routine(e):
            one["lines"].append(redact(e["MESSAGE"]))
    return list(grouped.values())


def main() -> int:
    ap = argparse.ArgumentParser(description="The last setup runs or sync passes, read back from the journal.")
    ap.add_argument("--log", choices=sorted(LOGS), default="setup")
    ap.add_argument("--runs", type=int, default=1, help=f"how many of the last runs (at most {MAX_RUNS})")
    args = ap.parse_args()
    found = runs(args.runs, args.log)
    if not found:
        print(f"No {args.log} run with anything to report is in the journal.")
    for r in found:
        print(f"== {args.log} run started {r['started']}", *r["lines"], sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
