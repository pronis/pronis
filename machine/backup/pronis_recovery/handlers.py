"""Private request/response only: never emit interview data to the replay feed."""

import json

from surface import llm
from surface.config import SURFACE, token_for
from surface.handlers import COCKPIT_ONLY, handles

from . import desk
from .policy import Refused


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


def respond(gw, message):
    try:
        action = message.get("action")
        if action == "summary":
            view = desk.request({"action": "status"})
            return {"summary": True, "needsReview": bool(view["alerts"])}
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
