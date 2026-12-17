"""Internal entry points for the desktop, setup card and native units."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pronis_recovery import desk, policy, routes, worker  # noqa: E402


def summary(view):
    return {k: view[k] for k in ("approved", "goals", "proof", "secondary", "refresh", "alerts", "scheduled", "arm", "lifecycle")}


def main(args):
    match args:
        case ["status"]:
            return summary(desk.request({"action": "status"}))
        case ["guide"]:
            from pronis_recovery import window
            return window.run()
        case ["watch", name]:
            sys.stdin.buffer.read(1)
            desk.reap(name)
            return "Checked."
        case ["cleanup"]:
            try:
                with desk.locked():
                    return "Checked."
            except desk.Busy:
                return "Another operation owns cleanup."
        case ["job", nonce]:
            worker.job(nonce)
            return "Checked."
        case ["tick"]:
            try:
                result = worker.tick()
            except desk.Busy:
                # A concurrent review or backup owns the state. Retry on the next
                # timer event without reporting a failed service or a heartbeat.
                return "Skipped: another action is in progress."
            except Exception:
                worker.notice()
                raise
            if result["scheduled"] or "automation-interrupted" in result["alerts"]:
                worker.notice(result["alerts"])
            return "Checked."
        case _:
            return None


if __name__ == "__main__":
    os.umask(0o077)
    try:
        result = main(sys.argv[1:])
    except (policy.Refused, routes.CapacityError) as error:
        sys.exit("Recovery check failed." if sys.argv[1:] == ["tick"] else str(error))
    except BlockingIOError:
        sys.exit("Another operation is running. Check status again later.")
    except Exception:
        sys.exit("Recovery check failed. Review status, consent, mounts, space, keys and handoffs privately.")
    if result is None:
        sys.exit("Open Backup & Recovery on the owner desktop.")
    print(json.dumps(result, indent=2))