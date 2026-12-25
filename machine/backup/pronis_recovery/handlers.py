"""Private request/response only: never emit interview data to the replay feed."""

import json
import time

from surface import llm
from surface.config import SURFACE, token_for
from surface.handlers import COCKPIT_ONLY, handles

from . import desk, interview
from .policy import Refused, require


def advice(gw):
    view = desk.request({"action": "status"})
    x, plan = view.get("answers"), view["plan"]
    if not x:
        return {"error": "Build a plan first."}
    # No names, paths, clues, access answers, risk labels or free text. No generated instructions.
    data = dict(devices=len(x["devices"]), datasets=len(x["sets"]), copies=plan["copies"],
                hours=x["rpo"], exports=sum(s["method"] == "export" for s in x["sets"]))
    answer = llm.complete(token_for(gw.config.tokens, SURFACE),
                          "Pick one backup loss scenario to rehearse. Reply with just one word: "
                          "device, deletion, site, lockout or ransomware.", json.dumps(data),
                          local_only=True, parent="backup", waited_on=True, max_tokens=16,
                          timeout=20, local_extra={"temperature": 0}).strip().lower()
    if answer not in plan["losses"]:
        return {"error": "No usable local suggestion. Choose a scenario yourself."}
    return {"scenario": answer, "advice": plan["losses"][answer]}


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
    if "requestId" in message or message.get("action") == "interview":
        number = message.get("requestId")
        if type(number) is not int or not 0 < number < 2**53:
            return {"error": "Invalid private request number."}
        packet = {key: value for key, value in message.items() if key != "requestId"}
        return reply(gw, packet) | {"requestId": number}
    return reply(gw, message)


def reply(gw, message):
    try:
        action = message.get("action")
        if action == "interview":
            require(message.keys() == {"type", "action", "facts"} and message["type"] == "backup.request")
            return {"turn": interview.turn(message["facts"])}
        if action == "summary":
            return summary()
        if action == "launch":
            from . import assistant
            return assistant.launch(message)
        if action == "advice":
            return advice(gw)
        return desk.request(message)
    except Refused as exc:
        return {"error": str(exc)}
    except BlockingIOError:
        return {"error": "A check is running. Refresh after it finishes."}
    except Exception:
        return {"error": "Unavailable. Check local access and private state, then retry."}


@handles("backup.request", principal=COCKPIT_ONLY)
async def on_backup(gw, connection, client, message):
    if client.principal == COCKPIT_ONLY:
        await gw.private(connection, "backup.read", lambda: respond(gw, message))
