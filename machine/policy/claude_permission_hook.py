"""Claude Code's permission prompts, answerable from the HAI OS orb and cockpit.

A `PermissionRequest` hook (Claude Code's own event; wired only into the
cockpit's `claude` terminal by `claude_hooks.json`). Claude Code runs it at the
moment it shows its permission dialog, and keeps that dialog on screen while
the hook waits, so the question can be answered from two places:

* the terminal, as always — Claude Code then kills this process, which
  withdraws the parked row so the orb's card goes away with it;
* the orb or the cockpit — this process sees the row resolved and answers the
  dialog on the owner's behalf: approved allows, denied denies with the owner's
  message (or a plain one) as what Claude is told.

A question is not a permission. `AskUserQuestion` and `ExitPlanMode` reach
this hook too, but their dialog takes a choice among options, free text or a
plan read end to end, and Approve/Deny can carry none of that. Those park no
row: the hook sends one desktop notification naming the question and pointing
at the terminal, and leaves the dialog to him.

It only relays. Claude Code's own rules decided the call needs asking, so the
engine never classifies it (`POST /v1/approvals`, not `/v1/policy/decide`).
That is also why every failure here is silent: no token, an engine that is
down, a row that expires — the hook prints nothing, which leaves Claude Code's
dialog exactly where it was. The dialog is the gate; this is a second door to
it, never a replacement.

Verified on Claude Code 2.1.272 (2026-09-15): the dialog shows while the hook
runs, a hook decision closes it, and a terminal answer kills the hook.

Environment:
  HAI_POLICY_URL         the engine (default http://127.0.0.1:8000)
  HAI_CLAUDE_TOKEN_FILE  this caller's token (default ~/.config/hai/tokens/claude-code);
                         read here rather than handed over in the environment,
                         so Claude Code's own tool calls never inherit it
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

POLICY_URL = os.environ.get("HAI_POLICY_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN_FILE = Path(
    os.environ.get("HAI_CLAUDE_TOKEN_FILE", "~/.config/hai/tokens/claude-code")
).expanduser()
#: One HTTP call. Past this the engine counts as unreachable for that call.
CALL_TIMEOUT_S = 5.0
#: How often the parked row is re-read.
POLL_S = float(os.environ.get("HAI_APPROVAL_POLL_S", "1"))
#: How long to wait before giving the card up: inside the engine's one-hour row
#: TTL and inside the hook timeout `claude_hooks.json` gives Claude Code.
WAIT_S = float(os.environ.get("HAI_APPROVAL_WAIT_S", str(55 * 60)))
#: What Claude is told when the owner denied without writing anything.
PLAIN_DENIAL = "The owner denied this from HAI OS."
#: Dialogs whose answer is more than yes or no: announced, never parked.
TERMINAL_ONLY = frozenset({"AskUserQuestion", "ExitPlanMode"})


def call(method: str, path: str, token: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        f"{POLICY_URL}{path}",
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"authorization": f"Bearer {token}", "content-type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=CALL_TIMEOUT_S) as response:  # noqa: S310 - fixed local URL
        answer = json.load(response)
    if not isinstance(answer, dict):
        raise ValueError(f"{path} answered a {type(answer).__name__}, not an object")
    return answer


def decision(behavior: str, **fields: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": {"behavior": behavior, **fields},
        }
    }))


def point_at_terminal(event: dict) -> None:
    """Tell him a question is waiting in the terminal; never answer it."""
    tool_input = event.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if event["tool_name"] == "ExitPlanMode":
        summary, said = "Claude Code has a plan to review", ""
    else:
        questions = [q for q in tool_input.get("questions") or [] if isinstance(q, dict)]
        summary = "Claude Code is asking you"
        said = str(questions[0].get("question") or "") if questions else ""
        if len(questions) > 1:
            said += f" (+{len(questions) - 1} more)"
    body = f"{said}\n\nAnswer it in the claude terminal." if said else "Answer it in the claude terminal."
    try:
        subprocess.run(
            ["notify-send", "--app-name=Claude Code", "--urgency=critical", summary, body],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=CALL_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass  # no notifier on this box: the dialog is still on screen


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict) or not event.get("tool_name"):
        return 0
    if event["tool_name"] in TERMINAL_ONLY:
        point_at_terminal(event)
        return 0
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return 0
    if not token:
        return 0

    try:
        parked = call("POST", "/v1/approvals", token,
                      {"tool": event["tool_name"], "input": event.get("tool_input") or {}})
        action_id = str(parked["action_id"])
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return 0
    poll = str(parked.get("poll") or f"/v1/approvals/{action_id}")

    def withdraw(*_: object) -> None:
        try:
            call("POST", f"/v1/approvals/{action_id}/withdraw", token)
        except (OSError, ValueError, urllib.error.URLError):
            pass  # the row still expires on the engine's own clock

    def answered_elsewhere(*_: object) -> None:
        withdraw()
        os._exit(0)

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, answered_elsewhere)

    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        time.sleep(POLL_S)
        try:
            row = call("GET", poll, token)
        except (OSError, ValueError, urllib.error.URLError):
            continue  # a blip is not an answer; the dialog is still up meanwhile
        status = row.get("status")
        if status == "pending":
            continue
        if status == "approved":
            decision("allow")
        elif status == "denied":
            message = (row.get("payload") or {}).get("message") or PLAIN_DENIAL
            decision("deny", message=str(message))
        # expired, or a word this does not know: no decision, the dialog decides
        return 0
    withdraw()
    return 0


if __name__ == "__main__":
    sys.exit(main())
