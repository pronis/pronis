"""Claude Code's permission prompts, answerable from the orb and cockpit.

A `PermissionRequest` hook (Claude Code's own event; wired only into the
cockpit's `claude` terminal by `claude_hooks.json`). Claude Code runs it at the
moment it shows its permission dialog, and keeps that dialog on screen while
the hook waits, so the question can be answered from two places:

* the terminal, as always — Claude Code kills this process where it can,
  which withdraws the parked row so the orb's card goes away with it. It does
  not always kill it (2.1.274 leaves the hook polling an answered dialog), so
  the row is also keyed on disk and swept by `--sweep`, wired into
  `PostToolUse`, `Stop`, `Interrupt`, `UserPromptSubmit` and `SessionEnd`: the
  call that ran, the turn that ended or was cancelled with Esc, a new prompt or
  the session's end is what says the question is closed;
* the orb or the cockpit — this process sees the row resolved and answers the
  dialog on the owner's behalf: approved allows, denied denies with the owner's
  message (or a plain one) as what Claude is told.

Claude Code runs no hook when a dialog is answered, only when the approved call
ends, so this process also gives the cockpit tab its working mark back: on the
card's answer, or once the dialog it saw has left the pane's screen.

A question is not a permission. `AskUserQuestion` and `ExitPlanMode` reach
this hook too, but their dialog takes a choice among options, free text or a
plan read end to end, and Approve/Deny can carry none of that. Those park no
row: the hook sends one desktop notification naming the question and pointing
at the terminal, and leaves the dialog to him. It marks the session under
`ANNOUNCED_DIR` so the desktop's Notification hook drops Claude Code's generic
"Claude needs your permission" popup for the same dialog. The sweep clears the
mark and, through the notice's `ref` (`question_ref`), marks its Activity row read:
the question was answered.

It only relays. Claude Code's own rules decided the call needs asking, so the
engine never classifies it (`POST /v1/approvals`, not `/v1/policy/decide`).
That is also why every failure here is silent: no token, an engine that is
down, a row that expires — the hook prints nothing, which leaves Claude Code's
dialog exactly where it was; why no card came is one line in `SKIP_LOG`. The dialog is the gate; this is a second door to
it, never a replacement.

Verified on Claude Code 2.1.272 (2026-09-15): the dialog shows while the hook
runs, a hook decision closes it, and a terminal answer kills the hook.

Environment:
  PRONIS_POLICY_URL         the engine (default http://127.0.0.1:8000)
  PRONIS_CLAUDE_TOKEN_FILE  this caller's token (default ~/.config/pronis/tokens/claude-code);
                         read here rather than handed over in the environment,
                         so Claude Code's own tool calls never inherit it
"""

from __future__ import annotations

import importlib.util
import json
import os
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from machine import notify  # noqa: E402 — needs the composition root on sys.path first
from machine.name import NAME  # noqa: E402

POLICY_URL = pronis_env("PRONIS_POLICY_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN_FILE = Path(
    pronis_env("PRONIS_CLAUDE_TOKEN_FILE", str(pronis_home("config") / "tokens/claude-code"))
).expanduser()
#: One HTTP call. Past this the engine counts as unreachable for that call.
CALL_TIMEOUT_S = 5.0
#: How often the parked row is re-read.
POLL_S = float(pronis_env("PRONIS_APPROVAL_POLL_S", "1"))
#: How long to wait before giving the card up: inside the engine's one-hour row
#: TTL and inside the hook timeout `claude_hooks.json` gives Claude Code.
WAIT_S = float(pronis_env("PRONIS_APPROVAL_WAIT_S", str(55 * 60)))
#: What Claude is told when the owner denied without writing anything.
PLAIN_DENIAL = f"The owner denied this from {NAME}."
#: Dialogs whose answer is more than yes or no: announced, never parked.
TERMINAL_ONLY = frozenset({"AskUserQuestion", "ExitPlanMode"})
PANE_STATE = Path(__file__).resolve().parent / "pane_state.sh"
#: Where a parked row is remembered while its dialog is up, so `--sweep` can
#: retire it when the dialog closes without this process being killed. Per box,
#: never synced: a row is only live on the machine whose engine holds it.
STATE_DIR = Path(
    pronis_env("PRONIS_APPROVAL_STATE_DIR")
    or (Path(os.environ.get("XDG_STATE_HOME", "~/.local/state")).expanduser()
        / "pronis" / "claude-approvals")
).expanduser()
#: A file per session whose question this hook has announced. The desktop's own
#: Notification hook (`~/.claude/hooks/notify.sh`) reads it to drop Claude Code's
#: generic "Claude needs your permission" popup for that same dialog.
ANNOUNCED_DIR = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "claude-notified"
#: The owner's chat-send gate (a PreToolUse hook in memoryfield): its `describe`
#: turns a send command into who gets what, which the card shows instead of a file path.
SEND_GATE = Path(pronis_env("PRONIS_SEND_GATE") or (
    Path(__file__).resolve().parents[2] / "memoryfield/claude/hooks/matrix-send-gate.py"))


def _safe(value: object) -> str:
    """One path segment out of an id the hook was handed, or "" for anything else."""
    text = str(value or "")
    return text if text and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", text) else ""


def marker(event: dict, action_id: str) -> Path | None:
    """The file that says "this row belongs to that tool call", or None.

    Named for the tool call rather than the row: `PostToolUse` carries the same
    `tool_use_id` back, so the sweep retires exactly the question that was
    answered and leaves a sibling dialog's row parked.
    """
    session = _safe(event.get("session_id"))
    if not session:
        return None
    return STATE_DIR / session / f"{_safe(event.get('tool_use_id')) or action_id}"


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


def question_ref(session: str) -> str:
    """The surface's name for a session's question notice, which the sweep marks read."""
    return f"question-{session}" if session else ""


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
    session = _safe(event.get("session_id"))
    try:
        notify.send(summary, body, "critical", app_name="Claude Code", token_files=(TOKEN_FILE,),
                    ref=question_ref(session))
    except (OSError, subprocess.SubprocessError):
        return  # no notifier on this box: the dialog is still on screen
    try:
        if session:
            ANNOUNCED_DIR.mkdir(parents=True, exist_ok=True)
            (ANNOUNCED_DIR / session).touch()
    except OSError:
        pass  # unmarked, the generic popup shows too: one extra notice, nothing lost


def addons_module():
    """machine/addons/addons.py, loaded by path: the category comes from its catalogue."""
    spec = importlib.util.spec_from_file_location(
        "pronis_addons", Path(__file__).resolve().parents[1] / "addons" / "addons.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def category(command: str, sent: bool) -> str:
    """The add-on name a command falls under, from the add-on catalogue, or "".

    A send belongs to the messaging add-on, whose gate recognised it; any other
    command belongs to the first add-on whose `commands` pattern matches it."""
    try:
        addons = addons_module()
        catalogue = addons.load_catalogue()
        return catalogue["messages"]["name"] if sent else addons.category_of(command, catalogue) or ""
    except (OSError, ImportError, SyntaxError, AttributeError, KeyError, ValueError, re.error):
        return ""  # no catalogue: the card carries no category


def preview(event: dict) -> dict:
    """`{"preview": <what the card says about the command>}` for a Bash call, else `{}`.

    The card shows the call's arguments, and a send's arguments name a text file:
    without this the owner would approve a message he cannot read. A send keeps
    its recipient and text under its add-on's name; any other command reads
    "<Add-on>: <agent's description>." The card has few lines, so nothing says what
    the command is not. A gate that is missing or broken previews nothing, and the
    card falls back to the command."""
    tool_input = event.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if event.get("tool_name") != "Bash" or not isinstance(command, str):
        return {}
    try:
        spec = importlib.util.spec_from_file_location("matrix_send_gate", SEND_GATE)
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        said = gate.describe(command, event.get("cwd"))
    except (OSError, ImportError, SyntaxError, AttributeError):
        return {}
    sent = isinstance(said, str) and bool(said)
    label = category(command, sent)
    if sent:
        return {"preview": f"{label}\n{said}" if label else said}
    assert isinstance(tool_input, dict)  # a str command came out of it above
    what = tool_input.get("description")
    what = what.strip().rstrip(".") + "." if isinstance(what, str) and what.strip() else ""
    outside = " Runs outside the sandbox." if tool_input.get("dangerouslyDisableSandbox") else ""
    what = what or "Runs a shell command."
    body = f"{label}: {what}" if label else what
    return {"preview": f"{body}{outside}".strip()}


def cockpit_tab() -> dict:
    """`{"terminal": <session>}` when this agent runs in a cockpit tab, else `{}`.

    The cockpit marks the approval seen once that tab is on screen."""
    try:
        name = subprocess.run(["sh", str(PANE_STATE), "name"], capture_output=True,
                              text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return {}
    return {"terminal": name} if name else {}


def mark_tab(word: str, event: dict) -> None:
    """Tell `pane_state.sh` this dialog is `answered`, or `waiting` again."""
    try:
        subprocess.run(["sh", str(PANE_STATE), word], input=json.dumps(event), text=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass  # the call's own end still marks the tab


def dialog_on_screen() -> bool | None:
    """Whether this pane shows a permission dialog now; None where there is no pane to read.

    Read off the dialog's footer, and only in the last lines: the conversation above
    may quote it. Joined, because a narrow tab wraps it."""
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return None
    try:
        shown = subprocess.run(["tmux", "capture-pane", "-p", "-t", pane], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    if shown.returncode != 0:
        return None
    last = [line for line in shown.stdout.splitlines() if line.strip()][-3:]
    return "esc to cancel" in " ".join(" ".join(last).split()).lower()


def sweep() -> int:
    """`PostToolUse` / `Stop` / `Interrupt` / `UserPromptSubmit` / `SessionEnd`: retire rows whose dialog is gone.

    Claude Code does not reliably kill the waiting hook when the owner answers
    in the terminal, and an orphan left polling keeps a card on the orb for the
    row's whole hour. The call that ran names its own `tool_use_id`; the end of
    a turn retires whatever is left, because no dialog can still be open then.
    """
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict):
        return 0
    session = _safe(event.get("session_id"))
    if not session:
        return 0
    try:
        (ANNOUNCED_DIR / session).unlink()  # the question is answered: its row reads as read
    except OSError:
        pass  # none: nothing was announced, or it is already marked read
    else:
        try:
            notify.done(question_ref(session), token_files=(TOKEN_FILE,))
        except Exception:  # noqa: BLE001 - no token, no surface, no websockets: the row stays unread
            pass
    folder = STATE_DIR / session
    # Esc on a dialog runs Interrupt, not Stop; on a Claude Code without that event, the
    # next prompt or the session's end says it is gone.
    name = str(event.get("hook_event_name") or "")
    ends_turn = name.startswith("Stop") or name in ("Interrupt", "UserPromptSubmit", "SessionEnd")
    one = _safe(event.get("tool_use_id"))
    if not one and not ends_turn:
        return 0  # a tool call that does not name itself retires nothing
    try:
        trails = sorted(folder.iterdir()) if ends_turn else [folder / one]
    except OSError:
        return 0
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return 0
    for trail in trails:
        try:
            action_id = trail.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        trail.unlink(missing_ok=True)
        if not action_id or not token:
            continue
        try:
            call("POST", f"/v1/approvals/{action_id}/withdraw", token)
        except (OSError, ValueError, urllib.error.URLError):
            pass  # the row still expires on the engine's own clock
    return 0


#: One line per dialog that got no card in the orb or the cockpit, with why: a dialog left
#: unanswered in a tab no one looks at held the 20:00 shutdown for 2.5 h (2026-11-13), and
#: nothing said why it never reached the app. Tool name and reason only, never the input.
SKIP_LOG = STATE_DIR.parent / "claude-approvals.log"


def skipped(event: object, reason: str) -> int:
    tool = event.get("tool_name") if isinstance(event, dict) else None
    session = _safe(event.get("session_id")) if isinstance(event, dict) else ""
    try:
        SKIP_LOG.parent.mkdir(parents=True, exist_ok=True)
        with SKIP_LOG.open("a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')}\t{session or '-'}\t"
                      f"{_safe(tool) or repr(tool)[:40]}\t{reason}\n")
    except OSError:
        pass
    return 0


def main() -> int:
    if "--sweep" in sys.argv[1:]:
        return sweep()
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return skipped(None, "the event is not JSON")
    if not isinstance(event, dict) or not event.get("tool_name"):
        return skipped(event, "the event names no tool")
    if event["tool_name"] in TERMINAL_ONLY:
        point_at_terminal(event)
        return skipped(event, "a question: answered in the terminal only")
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return skipped(event, "no token file")
    if not token:
        return skipped(event, "the token file is empty")

    try:
        parked = call("POST", "/v1/approvals", token,
                      {"tool": event["tool_name"], "input": event.get("tool_input") or {},
                       **cockpit_tab(), **preview(event)})
        action_id = str(parked["action_id"])
    except (OSError, ValueError, KeyError, urllib.error.URLError) as exc:
        return skipped(event, f"the engine refused the card: {type(exc).__name__}")
    poll = str(parked.get("poll") or f"/v1/approvals/{action_id}")
    trail = marker(event, action_id)
    try:
        if trail is not None:
            trail.parent.mkdir(parents=True, exist_ok=True)
            trail.write_text(action_id, encoding="utf-8")
    except OSError:
        trail = None  # no trail is a card that waits out its TTL, never a failed call

    def forget() -> None:
        try:
            if trail is not None:
                trail.unlink(missing_ok=True)
        except OSError:
            pass

    def withdraw(*_: object) -> None:
        forget()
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
    seen: bool | None = None  # None until the dialog was drawn once: before that, absent says nothing
    while time.monotonic() < deadline:
        time.sleep(POLL_S)
        shown = dialog_on_screen()
        if shown is not None and shown != seen and (shown or seen):
            if seen is not None:
                mark_tab("waiting" if shown else "answered", event)
            seen = shown
        try:
            row = call("GET", poll, token)
        except (OSError, ValueError, urllib.error.URLError):
            continue  # a blip is not an answer; the dialog is still up meanwhile
        status = row.get("status")
        if status == "pending":
            continue
        forget()  # answered, denied or expired: the row is the engine's now
        if status in ("approved", "denied") and not (trail and any(trail.parent.iterdir())):
            mark_tab("answered", event)  # no sibling dialog of this session is still open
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
