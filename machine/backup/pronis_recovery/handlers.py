"""Private request/response only: never emit interview data to the replay feed."""

import re
import time

from surface.handlers import COCKPIT_ONLY, handles

from . import desk
from .policy import Refused


def summary():
    """What the closed panel may show on a shared screen: how far along and what comes next, in the
    lifecycle's fixed words, and the plan's counts and sizes. Never a device, set, place, access answer or alert name."""
    for attempt in range(8):
        if attempt:
            time.sleep(0.25)  # A page load reads the setup card too: only one gets the lock.
        try:
            view = desk.request({"action": "status"})
        except desk.Busy:
            continue
        life, x, plan = view["lifecycle"], view.get("answers"), view["plan"]
        chosen = [x["sets"][i - 1] for i in plan["required"]] if x else []
        return {"summary": True, "needsReview": bool(view["alerts"]), "stage": life["stage"], "next": life["next"],
                "automatic": life["armed"], "lastAutomatic": life["lastAutomatic"],
                "checked": view["proof"].get("checked"),
                # worker.tick captures once half the loss window has passed.
                "plan": dict(sets=len(chosen), gib=sum(s["gib"] for s in chosen), copies=plan["copies"],
                             everyHours=x["rpo"] / 2) if chosen else None}
    return {"summary": True, "needsReview": False, "stage": "busy", "next": "Wait for it to finish, then open this again."}


def respond(gw, message):
    try:
        action = message.get("action")
        if action == "summary":
            return summary()
        if action == "advice":
            return {"error": "AI is disabled. Choose a drill in Risks."}
        from . import assistant
        if action == "launch":
            return assistant.launch(message)
        return desk.request(message) | {"setup": assistant.setup_state(), "title": assistant.TITLE}
    except Refused as exc:
        return {"error": str(exc)}
    except BlockingIOError:
        return {"error": "A check is running. Refresh after it finishes."}
    except Exception:
        return {"error": "Unavailable. Check local access and private state, then retry."}


@handles("backup.request", principal=COCKPIT_ONLY)
async def on_backup(gw, connection, client, message):
    if client.principal == COCKPIT_ONLY:
        if message.get("action") == "interview":
            # Reserve the turn on the event loop, not in the private worker thread.
            # Only the last number lives on the connection; no planning history.
            n = message.get("requestId")
            numbered = type(n) is int and 0 < n < 2**53
            if not numbered or connection.close_code is not None or n <= getattr(connection, "backup_interview_number", 0):
                error = {"error": "Invalid interview turn."}
                await gw.private(connection, "backup.read", lambda: error | {"requestId": n} if numbered else error)
                return
            connection.backup_interview_number = n

        def reply():
            # Echo only a bounded correlation number, never arbitrary client text.
            if "requestId" not in message:
                return respond(gw, message)
            packet = message.copy()
            number = packet.pop("requestId")
            if type(number) is not int or not 0 < number < 2**53:
                return {"error": "Invalid request number."}
            if packet.get("action") == "interview":
                from . import interview
                try:
                    if (connection.close_code is None and connection.backup_interview_number == number and
                            packet.keys() == {"type", "action", "mode", "facts", "revision"} and
                            packet["type"] == "backup.request" and isinstance(packet["revision"], str) and
                            re.fullmatch("(?:[0-9a-f]{32})?", packet["revision"])):
                        turn = interview.turn(packet["facts"], packet["mode"])
                        return {"turn": turn, "requestId": number}
                except Exception:
                    pass
                return {"error": "Cannot continue this interview. Check the choices.", "requestId": number}
            if packet.get("action") == "setup":
                try:
                    from . import setup
                    return setup.request(connection, packet, number) | {"requestId": number}
                except Exception:
                    return {"error": "Setup unavailable. Refresh Status and try again.", "requestId": number}
            return respond(gw, packet) | {"requestId": number}

        await gw.private(connection, "backup.read", reply)
