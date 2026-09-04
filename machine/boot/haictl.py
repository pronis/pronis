"""``haictl status`` — one line per HAI OS service, degraded state visible,
never silent (PRD R12). ``systemctl --user`` gives process state; a short GET
against each service's own health path (or, for a WS-only endpoint with none,
plain reachability) catches a process that is running but wedged — a state
"active" alone would miss. Voice and the MCP servers have no long-running
daemon at all (see README.md), so they carry no unit and no health probe;
listing them anyway, flagged, is the point of R12 — an unbuilt piece stays
visible rather than dropping out of the picture.

stdlib only (RULES.md: hai-os python is stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_RUN: Callable = subprocess.run
DEFAULT_URLOPEN: Callable = urllib.request.urlopen


@dataclass(frozen=True)
class ServiceCheck:
    name: str
    unit: str | None  # None: no systemd unit exists for this service yet
    health_url: str | None = None  # None: systemd state is the only signal
    gap: str = ""  # why there's no unit, when unit is None


SERVICES: tuple[ServiceCheck, ...] = (
    ServiceCheck("llama-server", "hai-llama-server.service", "http://127.0.0.1:8080/health"),
    ServiceCheck("context proxy", "hai-context.service", "http://127.0.0.1:18701/healthz"),
    ServiceCheck("gateway", "hai-gateway.service", "http://127.0.0.1:8000/health"),
    ServiceCheck("surface gateway", "hai-surface.service", "http://127.0.0.1:18700/"),
    ServiceCheck("senses daemon", "hai-senses.service", "http://127.0.0.1:18702/healthz"),
    ServiceCheck("senses: activitywatch", "hai-senses-activitywatch.service"),
    ServiceCheck("senses: watchdog", "hai-senses-watchdog.service"),
    ServiceCheck("senses: dbus notify", "hai-senses-dbus-notify.service"),
    ServiceCheck("scheduler", "hai-scheduler.timer"),
    ServiceCheck(
        "voice",
        None,
        gap="no daemon exists — hai-voice ships a per-call CLI (`python -m hai_voice`) "
        "and an idle-triggered batch job, neither a long-running process",
    ),
    ServiceCheck(
        "mcp servers",
        None,
        gap="`jarvis mcp serve` / `hai-hands` speak JSON-RPC over stdio for one caller "
        "per process — a client spawns it, so there is no persistent listener to hold up",
    ),
)


def systemctl_state(unit: str, *, run: Callable = DEFAULT_RUN) -> str:
    """``active`` / ``inactive`` / ``failed`` / ... straight from systemd; never raises."""
    result = run(
        ["systemctl", "--user", "is-active", unit],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() or "unknown"


def probe_health(url: str, *, urlopen: Callable = DEFAULT_URLOPEN, timeout: float = 2.0) -> str:
    """"ok" for any HTTP response at all — even a 401/403 proves the process answered,
    which is all a status probe needs (RULES.md: never handle a shared secret here).
    """
    try:
        with urlopen(url, timeout=timeout):
            return "ok"
    except urllib.error.HTTPError:
        return "ok"
    except Exception:
        return "unreachable"


def check_service(
    svc: ServiceCheck, *, run: Callable = DEFAULT_RUN, urlopen: Callable = DEFAULT_URLOPEN
) -> dict:
    if svc.unit is None:
        return {"name": svc.name, "state": "n/a", "detail": svc.gap, "ok": False}
    state = systemctl_state(svc.unit, run=run)
    if svc.health_url is None:
        detail = "-"
    else:
        detail = probe_health(svc.health_url, urlopen=urlopen)
    ok = state == "active" and detail in ("-", "ok")
    return {"name": svc.name, "state": state, "detail": detail, "ok": ok}


def collect(*, run: Callable = DEFAULT_RUN, urlopen: Callable = DEFAULT_URLOPEN) -> list[dict]:
    return [check_service(svc, run=run, urlopen=urlopen) for svc in SERVICES]


def render(rows: list[dict]) -> str:
    lines = []
    for row in rows:
        flag = "--" if row["state"] == "n/a" else ("OK" if row["ok"] else "!!")
        lines.append(f"{flag:<3} {row['name']:<24} {row['state']:<10} {row['detail']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="haictl — HAI OS composition status")
    parser.add_argument("command", choices=["status"], nargs="?", default="status")
    parser.parse_args(argv)
    rows = collect()
    print(render(rows))
    degraded = any(not row["ok"] and row["state"] != "n/a" for row in rows)
    return 1 if degraded else 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["SERVICES", "ServiceCheck", "check_service", "collect", "main", "render", "systemctl_state", "probe_health"]
