#!/usr/bin/env python3
"""Live end-to-end check of the approval relay against the running box.

Drives the real Claude Code hook script as a subprocess, against the live
engine on :8000 and the live surface gateway on :18700. Secrets are read from
their own files inside this process and never reach a command line or an env
var.

Legs:
  1. the hook parks a row the engine lists as pending, attributed to claude-code
  2. the surface gateway pushes that row to a connected body as approval.requested
  3. the owner's denial with a message reaches the hook's decision verbatim
  4. an approval reaches it as allow
  5. killing the hook (the terminal answered first) withdraws its row
"""

import json
import os
import pathlib
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from machine.pronis_env import home as pronis_home  # noqa: E402

HOOK = ROOT / "machine/policy/claude_permission_hook.py"
PY = ROOT / "engine/.venv/bin/python"
ENGINE = "http://127.0.0.1:8000"
GATEWAY = "ws://127.0.0.1:18700"
TOKENS = pronis_home("config") / "tokens"

failures = []


def check(ok, line):
    print(("ok   " if ok else "FAIL ") + line)
    if not ok:
        failures.append(line)


def secret(principal):
    return (TOKENS / principal).read_text(encoding="utf-8").strip()


def call(path, method="GET", body=None, principal="cockpit"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(ENGINE + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + secret(principal))
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def start_hook(tool="Bash", command="touch /tmp/pronis-relay-check"):
    event = {
        "hook_event_name": "PermissionRequest",
        "tool_name": tool,
        "tool_input": {"command": command},
        "session_id": "live-check",
        "cwd": str(ROOT),
    }
    env = dict(os.environ, PRONIS_APPROVAL_POLL_S="0.4", PRONIS_APPROVAL_WAIT_S="60")
    proc = subprocess.Popen(
        [str(PY), str(HOOK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, env=env,
    )
    proc.stdin.write(json.dumps(event))
    proc.stdin.close()
    proc.stdin = None  # communicate() would try to flush it again
    return proc


def wait_for_row(tool, deadline=20):
    end = time.time() + deadline
    while time.time() < end:
        status, body = call("/v1/approvals/pending")
        for action in body.get("actions", []):
            if action.get("payload", {}).get("tool") == tool:
                return action
        time.sleep(0.3)
    return None


def decision_of(proc):
    out, err = proc.communicate(timeout=30)
    if err.strip():
        print("   hook stderr:", err.strip()[:300])
    if not out.strip():
        return None
    return json.loads(out)["hookSpecificOutput"]["decision"]


# -- leg 1+3: the row is parked, and a denial carries the owner's message ----

proc = start_hook(tool="LiveCheckDeny")
row = wait_for_row("LiveCheckDeny")
check(row is not None, "the hook parked a row the engine lists as pending")
if row:
    check(row["payload"].get("agent") == "claude-code",
          f"attributed to the authenticated principal: {row['payload'].get('agent')!r}")
    check(row["action_type"] == "agent_permission_prompt",
          f"action_type is the relay's own: {row['action_type']!r}")

    # -- leg 2: the same row reaches a connected body through the surface ----
    frames = []

    def listen():
        try:
            from websockets.sync.client import connect
        except Exception as exc:  # pragma: no cover - reported, not raised
            frames.append(("import failed", str(exc)))
            return
        try:
            with connect(GATEWAY, open_timeout=10) as ws:
                ws.send(json.dumps({"token": secret("cockpit")}))
                end = time.time() + 20
                while time.time() < end:
                    try:
                        ev = json.loads(ws.recv(timeout=max(0.1, end - time.time())))
                    except Exception:
                        break
                    if ev.get("name") == "approval.requested":
                        frames.append(ev)
                        return
        except Exception as exc:
            frames.append(("connect failed", str(exc)))

    listener = threading.Thread(target=listen, daemon=True)
    listener.start()
    listener.join(25)
    pushed = [f for f in frames if isinstance(f, dict)]
    check(bool(pushed), f"the surface gateway pushed approval.requested ({frames[:1]})")
    if pushed:
        value = pushed[0].get("value", {})
        check(value.get("payload", {}).get("tool") == "LiveCheckDeny",
              f"the pushed row names the tool in its payload: "
              f"{value.get('payload', {}).get('tool')!r}")

    message = "use the Write tool instead"
    status, denied = call(f"/v1/approvals/{row['id']}/deny", "POST", {"message": message})
    check(status == 200, f"the owner's denial was accepted: {status} {denied}")
    decision = decision_of(proc)
    check(decision and decision.get("behavior") == "deny",
          f"the hook answered the dialog with a denial: {decision}")
    check(decision and message in (decision.get("message") or ""),
          f"the owner's message reached the model verbatim: {decision}")
else:
    proc.kill()

# -- leg 4: an approval is an allow ------------------------------------------

proc = start_hook(tool="LiveCheckAllow")
row = wait_for_row("LiveCheckAllow")
if row:
    status, _ = call(f"/v1/approvals/{row['id']}/approve", "POST", {})
    check(status == 200, f"the owner's approval was accepted: {status}")
    decision = decision_of(proc)
    check(decision and decision.get("behavior") == "allow",
          f"the hook answered the dialog with an allow: {decision}")
else:
    check(False, "no row parked for the allow leg")
    proc.kill()

# -- leg 5: the terminal answered first, so the hook withdraws its row -------

proc = start_hook(tool="LiveCheckWithdraw")
row = wait_for_row("LiveCheckWithdraw")
if row:
    proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=20)
    gone = None
    end = time.time() + 10
    while time.time() < end:
        _, body = call("/v1/approvals/pending")
        if not any(a["id"] == row["id"] for a in body.get("actions", [])):
            gone = True
            break
        time.sleep(0.3)
    check(bool(gone), "killing the hook took its card back down")
else:
    check(False, "no row parked for the withdraw leg")
    proc.kill()

# -- and the relay's own refusals, live --------------------------------------

status, _ = call("/v1/approvals", "POST", {"tool": "X"}, principal="claude-code")
check(status == 200, f"claude-code may raise a prompt: {status}")
_, pending = call("/v1/approvals/pending")
raised = [a for a in pending.get("actions", []) if a["payload"].get("tool") == "X"]
if raised:
    status, _ = call(f"/v1/approvals/{raised[0]['id']}/approve", "POST", {},
                     principal="claude-code")
    check(status == 403, f"the agent that asked may not answer itself: {status}")
    status, _ = call(f"/v1/approvals/{raised[0]['id']}/approve", "POST", {"always": True})
    check(status == 422, f"a relayed prompt cannot be always-allowed: {status}")
    call(f"/v1/approvals/{raised[0]['id']}/withdraw", "POST", {}, principal="claude-code")

print()
print("FAILURES: " + str(len(failures)) if failures else "OK: the relay works on the live box")
sys.exit(1 if failures else 0)
