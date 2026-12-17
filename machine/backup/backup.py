"""Run with python3 -I backup.py; only fixed private-owner verbs, no shell."""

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
        case ["install-restic", pin]:
            with desk.locked():
                routes.install(pin)
            return "Installed privately."
        case ["guide"]:
            from pronis_recovery import window
            return window.run()
        case ["kit"]:
            from pronis_recovery import owner
            return owner.kit()
        case ["setup"] | ["ready"] | ["document"]:
            from pronis_recovery import owner
            policy.require(sys.stdin.isatty() and sys.stdout.isatty(), "Use a private interactive terminal.")
            return {"setup": owner.setup, "ready": owner.ready, "document": owner.document}[args[0]](input)
        case ["review"]:
            return worker.review()
        case ["prove", ticket]:
            return summary(worker.prove(ticket))
        case ["refresh", ticket]:
            return summary(worker.refresh(ticket))
        case ["restore", name] if name in ("primary", "second"):
            return {"restored": str(worker.restore(name))}
        case ["arm", ticket]:
            worker.arm(ticket)
            return "Installed only. Owner: review the user units, then reload and enable the timer separately."
        case ["pause"]:
            view = desk.request({"action": "status"})
            return summary(desk.request({"action": "pause", "revision": view["revision"]}))
        case ["tick"]:
            try:
                result = worker.tick()
            except desk.Busy:
                # A concurrent review or backup owns the state. Retry on the next
                # timer event without reporting a failed service or a heartbeat.
                return "Skipped: another action is in progress."
            except Exception:
                worker.notice(["worker-failed"])
                raise
            if result["scheduled"]:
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
        sys.exit("Use status, guide, document, setup, ready, kit, review, prove TICKET, refresh TICKET, restore primary|second, arm TICKET, pause or install-restic SHA256.")
    print(json.dumps(result, indent=2))
