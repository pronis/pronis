"""List the cockpit's recent Activity notices and whether each is still unread, never their text.

The Activity panel (surface `cockpit/stream.js`) draws its notice rows from the events
surface logs in its session store (`~/.local/state/pronis/surface/sessions.db`, table `events`):
a CUSTOM `notification` event is one notice, keyed by its timestamp, and a CUSTOM
`notification.seen` event marks rows read by `key`, `keys` (mark all read) or daemon `id` (its
app closed the card). A `before` seen is only the page coming on screen, which reads nothing.
A notice sent from a cockpit terminal (`terminal`) also dims when that tab is shown, which the
page keeps in its browser storage, out of reach here: such a row reads "unread or tab shown".

For each notice this prints its time, app, kind, the cockpit terminal and the Claude Code
session running there (name from `~/.claude/sessions/*.json`), and its state. A Claude Code
question or plan (machine/policy/claude_permission_hook.py) often reaches the surface with no
terminal: its session is the one the hook's `claude-approvals.log` names within a few seconds. Only those
labels leave the store: never a summary, a body or a sender.

    engine/.venv/bin/python machine/scripts/activity.py [--hours 6] [--unread]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from openjarvis.core.pronis import env as pronis_env
import sqlite3
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from machine import box_paths  # noqa: E402

STORE = "~/.local/state/pronis/surface/sessions.db"
SESSIONS = "~/.claude/sessions"
QUESTIONS = "~/.local/state/pronis/claude-approvals.log"
TRANSCRIPTS = "~/.claude/projects"
#: How far a hook's log line may sit from its notice and still name it.
JOIN_S = 5.0


def _store() -> Path:
    return Path(pronis_env("PRONIS_SURFACE_SESSION_LOG") or box_paths.service("state", "surface", "hai-surface", "sessions.db")).expanduser()


def session_names(folder: Path) -> dict[str, str]:
    """Cockpit terminal (tmux session name) and Claude Code session id -> that session's name;
    for a terminal, the newest session living there wins."""
    out: dict[str, tuple[float, str]] = {}
    for f in folder.glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pane, name = str(d.get("tmux") or ""), str(d.get("name") or d.get("sessionId") or "")
        if not pane or not name:
            continue
        tab, at = pane.split(":", 1)[0], float(d.get("updatedAt") or 0)
        if at >= out.get(tab, (-1.0, ""))[0]:
            out[tab] = (at, name)
        if d.get("sessionId"):
            out[str(d["sessionId"])] = (at, name)
    return {k: v[1] for k, v in out.items()}


def ended_title(sid: str, projects: Path) -> str:
    """A session no longer running: the title Claude Code gave its transcript, else its id."""
    title = ""
    for f in projects.glob(f"*/{sid}.jsonl"):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"customTitle"' in line or '"aiTitle"' in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                title = str(d.get("customTitle") or d.get("aiTitle") or title)
    return title or sid


def questions(log: Path) -> list[tuple[float, str]]:
    """(time, session id) of each question the permission hook announced."""
    out = []
    try:
        lines = log.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 4 and parts[3].startswith("a question") and parts[1] != "-":
            try:
                out.append((time.mktime(time.strptime(parts[0], "%Y-%m-%dT%H:%M:%S%z")), parts[1]))
            except ValueError:
                continue
    return out


def kind(v: dict) -> str:
    """The row's icon in the panel (stream.js `sender`)."""
    if v.get("work"):
        return "work"
    for k in ("mail", "message", "terminal"):
        if v.get(k):
            return k
    return "talk" if (v.get("open") or {}).get("talk") else "notice"


def notices(events: list[dict], since: float, names: dict[str, str],
            asked: list[tuple[float, str]] = (), title=lambda sid: sid) -> list[dict]:
    """The panel's notice rows from logged events, oldest first, as stream.js builds them."""
    seen_keys: set[float] = set()
    seen_ids: set[tuple[int, str]] = set()
    rows: list[dict] = []
    for e in events:
        if e.get("type") != "CUSTOM":
            continue
        v = e.get("value") or {}
        if e.get("name") == "notification.seen":
            seen_keys.update(k for k in [v.get("key"), *(v.get("keys") or [])] if isinstance(k, (int, float)))
            if isinstance(v.get("id"), int):
                seen_ids.add((v["id"], str(e.get("threadId"))))
        elif e.get("name") == "notification" and float(e.get("timestamp") or 0) >= since:
            said = f"{v.get('app') or 'pronis'}\n{v.get('summary', '')}\n{v.get('body', '')}"
            rows.append({"ts": float(e["timestamp"]), "app": v.get("app") or "pronis", "kind": kind(v),
                         "terminal": v.get("terminal") or "", "id": v.get("id"),
                         "thread": str(e.get("threadId")), "same": hashlib.sha256(said.encode()).hexdigest()})
    # A repeat of the same app and text replaces the older row (stream.js `_same`).
    newest = {r["same"]: r["ts"] for r in rows}
    out = []
    for r in rows:
        if newest[r["same"]] != r["ts"]:
            continue
        read = r["ts"] in seen_keys or (r["id"], r["thread"]) in seen_ids
        session = names.get(r["terminal"], "")
        if not session and r["app"] == "Claude Code":
            sid = next((s for at, s in asked if abs(at - r["ts"]) <= JOIN_S), "")
            session = names.get(sid) or (title(sid) if sid else "")
        out.append({"time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"])), "app": r["app"],
                    "kind": r["kind"], "terminal": r["terminal"], "session": session,
                    "state": "read" if read else "unread or tab shown" if r["terminal"] else "unread"})
    return out


def read_events(store: Path, since: float) -> list[dict]:
    """Every notification event from the store; `seen` ones from any time, since they can name old rows."""
    db = sqlite3.connect(f"file:{store}?mode=ro", uri=True)  # read-only: surface is writing it
    try:
        out = []
        for (payload,) in db.execute("SELECT payload FROM events WHERE payload LIKE '%\"notification%' ORDER BY id"):
            e = json.loads(payload)
            if e.get("name") == "notification.seen" or float(e.get("timestamp") or 0) >= since:
                out.append(e)
        return out
    finally:
        db.close()


def demo() -> None:
    ev = [
        {"type": "CUSTOM", "name": "notification", "timestamp": 100.0, "threadId": "t",
         "value": {"app": "Claude Code", "summary": "secret words", "body": "secret", "terminal": "claude-1"}},
        {"type": "CUSTOM", "name": "notification", "timestamp": 110.0, "threadId": "t", "value": {"app": "Mail", "mail": "app", "body": "secret"}},
        {"type": "CUSTOM", "name": "notification", "timestamp": 120.0, "threadId": "t", "value": {"app": "pronis", "id": 7, "body": "a"}},
        {"type": "CUSTOM", "name": "notification", "timestamp": 130.0, "threadId": "t", "value": {"app": "pronis", "id": 8, "body": "a"}},
        {"type": "CUSTOM", "name": "notification.seen", "timestamp": 140.0, "threadId": "t", "value": {"keys": [110.0]}},
        {"type": "CUSTOM", "name": "notification.seen", "timestamp": 141.0, "threadId": "t", "value": {"id": 8}},
        {"type": "CUSTOM", "name": "notification.seen", "timestamp": 142.0, "threadId": "t", "value": {"before": 142.0}},
        {"type": "CUSTOM", "name": "notification", "timestamp": 50.0, "threadId": "t", "value": {"app": "old"}},
        {"type": "CUSTOM", "name": "notification", "timestamp": 150.0, "threadId": "t", "value": {"app": "Claude Code", "body": "b"}},
    ]
    got = notices(ev, 60.0, {"claude-1": "pronis-addon-marketplace", "abc": "matrix-fix"}, [(20.0, "zzz"), (152.0, "abc")])
    assert [(r["app"], r["kind"], r["state"]) for r in got] == [
        ("Claude Code", "terminal", "unread or tab shown"), ("Mail", "mail", "read"), ("pronis", "notice", "read"),
        ("Claude Code", "notice", "unread")], got
    assert got[0]["session"] == "pronis-addon-marketplace" and got[3]["session"] == "matrix-fix", got
    assert "secret" not in json.dumps(got), "notice text leaked"


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--hours", type=float, default=6.0)
    p.add_argument("--unread", action="store_true", help="only rows not yet read")
    p.add_argument("--demo", action="store_true", help="run the self-check")
    a = p.parse_args()
    if a.demo:
        demo()
        print("demo ok")
        return
    since = time.time() - a.hours * 3600
    rows = notices(read_events(_store(), since), since, session_names(Path(SESSIONS).expanduser()),
                   questions(Path(QUESTIONS).expanduser()),
                   lambda sid: ended_title(sid, Path(TRANSCRIPTS).expanduser()))
    rows = [r for r in rows if r["state"] != "read"] if a.unread else rows
    if not rows:
        print(f"no {'unread ' if a.unread else ''}notice in the last {a.hours:g} h")
    for r in rows:
        where = (f"  terminal {r['terminal']}" if r["terminal"] else "") + (f"  session {r['session']}" if r["session"] else "")
        print(f"{r['time']}  {r['state']:<19} {r['kind']:<8} {r['app']}{where}")


if __name__ == "__main__":
    main()
