"""The observability snapshot: what this box actually holds, as one JSON file.

The cockpit page could only ever show what arrived over its socket, so with the
composition down it showed nothing — and with it up, only events minted after
the page connected. Everything the system already knows about itself sat in
files and SQLite databases no browser can open: the doctor's last board, the
KnowledgeStore, the engine's audit trail and managed agents, the coding-agent
session logs, ActivityWatch, this repo's own progress trail and component map.

This reads all of it, read-only, and writes one snapshot the page fetches. No
service, no port: `hai-scheduler.timer` already fires `runner.py` every five
minutes, and a static file is readable when every daemon is down, which is
exactly when a status page has to work.

stdlib only (RULES.md keeps hai-os python on stdlib + openjarvis + pytest).

Secret hygiene, deliberate and load-bearing:
  - `security_events.content_preview` is never read. Those rows are
    `secret_detected` findings; the preview is the matched text.
  - Coding-agent transcripts (Claude Code, oh-my-pi) are counted and dated,
    never opened. The gateway's own session log is the one exception, decided
    by the owner 2026-09-08 (DECISIONS.md B.16): the board replays what the
    surface itself recorded, message text included, because that thread is the
    system talking to its owner rather than a third party's data.
  - The shared token is never touched — nothing here authenticates to anything.

Run it: `background/observe.py [--stdout]`. Writes `$HAI_SNAPSHOT`, default
`~/.local/state/hai/snapshot.json`.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("HAI_HOME_OVERRIDE") or Path.home())
OPENJARVIS_HOME = Path(os.environ.get("OPENJARVIS_HOME") or HOME / ".openjarvis")
DEFAULT_SNAPSHOT = HOME / ".local/state/hai/snapshot.json"
AW_BASE = os.environ.get("HAI_AW_BASE", "http://127.0.0.1:5600")

#: Long enough to be worth reading, short enough that no row is a document.
CAP = 90


def _cap(text: object, limit: int = CAP) -> str:
    s = "" if text is None else str(text)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _rows(path: Path, sql: str, args: tuple = ()) -> list[tuple]:
    """Query read-only, without creating the -wal/-shm a plain open would.

    `mode=ro` sees rows still only in the WAL but must open those sidecar
    files, which fails where the directory is not writable; `immutable=1`
    needs neither and cannot. Try the truthful one, fall back to the readable
    one — and try it at the query, not the connect: sqlite3 opens lazily, so a
    connect to an unopenable file succeeds and only `execute` raises.
    """
    if not path.is_file():
        raise FileNotFoundError(str(path))
    last: sqlite3.Error | None = None
    for uri in (f"file:{path}?mode=ro", f"file:{path}?mode=ro&immutable=1"):
        con = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            return con.execute(sql, args).fetchall()
        except sqlite3.Error as exc:
            last = exc
        finally:
            con.close()
    raise last if last else sqlite3.Error("no readable open mode")


# -- sections ---------------------------------------------------------------
# Each returns a plain dict. `section()` below turns a raised exception into an
# `error` key, so one dead source degrades its own tile instead of the file.


def doctor() -> dict:
    """D5's last board, verbatim. The one section that is already JSON."""
    path = Path(os.environ.get("HAI_DOCTOR_JSON") or REPO / "machine/doctor/last.json")
    report = json.loads(path.read_text())
    # D5 writes `parts` as a list of rows, each already carrying its own name,
    # status and verbatim output — the same order the printed board uses.
    parts = [
        {
            "name": p.get("name"),
            "status": p.get("status"),
            "wired": p.get("wired", True),
            "output": _cap(p.get("output"), 160),
        }
        for p in report.get("parts", [])
    ]
    return {
        "generated": report.get("generated_at") or report.get("generated"),
        "up": sum(1 for p in parts if p["status"] == "up"),
        "wired": sum(1 for p in parts if p["wired"]),
        "total": len(parts),
        "parts": parts,
    }


def knowledge() -> dict:
    """The KnowledgeStore: how much the system has read, and where it came from."""
    db = OPENJARVIS_HOME / "knowledge.db"
    total = _rows(db, "select count(*) from knowledge_chunks")[0][0]
    by_source = [
        {"source": s, "chunks": n}
        for s, n in _rows(
            db,
            "select source, count(*) from knowledge_chunks group by 1 order by 2 desc limit 12",
        )
    ]
    recent = [
        {"title": _cap(t), "source": s, "at": _cap(ts, 24)}
        for t, s, ts in _rows(
            db,
            "select title, source, timestamp from knowledge_chunks "
            "order by created_at desc limit 8",
        )
    ]
    return {"chunks": total, "by_source": by_source, "recent": recent}


def security() -> dict:
    """The engine's audit trail. Counts and verdicts only — never the preview."""
    db = OPENJARVIS_HOME / "audit.db"
    total = _rows(db, "select count(*) from security_events")[0][0]
    by_type = [
        {"event": e or "?", "count": n}
        for e, n in _rows(
            db, "select event_type, count(*) from security_events group by 1 order by 2 desc limit 8"
        )
    ]
    recent = [
        {"at": _iso(ts), "event": e or "?", "action": _cap(a, 40)}
        for ts, e, a in _rows(
            db,
            "select timestamp, event_type, action_taken from security_events "
            "order by timestamp desc limit 10",
        )
    ]
    return {"events": total, "by_type": by_type, "recent": recent}


def agents() -> dict:
    """Managed agents and their work, from the engine's own store."""
    db = OPENJARVIS_HOME / "agents.db"
    named = [
        {"id": _cap(i, 24), "name": _cap(n, 40)}
        for i, n in _rows(db, "select id, name from managed_agents order by rowid desc limit 10")
    ]
    counts = {}
    for table in ("agent_tasks", "agent_messages", "agent_checkpoints", "agent_learning_log"):
        try:
            counts[table] = _rows(db, f"select count(*) from {table}")[0][0]
        except sqlite3.Error:
            counts[table] = None
    return {"agents": named, "counts": counts}


def sessions() -> dict:
    """Coding-agent transcripts on this box: counted and dated, never opened.

    Both agents log the same way — one append-only JSONL per session under a
    per-project directory — so one shape covers Claude Code and oh-my-pi.
    """
    out = []
    for name, root in (
        ("claude-code", HOME / ".claude/projects"),
        ("oh-my-pi", HOME / ".omp/agent/sessions"),
    ):
        files = sorted(root.rglob("*.jsonl")) if root.is_dir() else []
        newest = max((f.stat().st_mtime for f in files), default=0)
        out.append(
            {
                "agent": name,
                "projects": len([d for d in root.iterdir() if d.is_dir()]) if root.is_dir() else 0,
                "sessions": len(files),
                "megabytes": round(sum(f.stat().st_size for f in files) / 1e6, 1),
                "last": _iso(newest) if newest else None,
            }
        )
    return {"stores": out}


def activity() -> dict:
    """ActivityWatch, if its server is up: where the last day actually went."""
    host = os.uname().nodename
    from urllib.parse import urlencode  # noqa: PLC0415

    url = f"{AW_BASE}/api/0/buckets/aw-watcher-window_{host}/events"
    now = datetime.now(UTC)
    # urlencode, not an f-string: an ISO timestamp ends in "+00:00", and a raw
    # "+" in a query string decodes to a space — which AW answers with a 500.
    query = urlencode({"start": (now - timedelta(days=1)).isoformat(), "end": now.isoformat()})
    with urllib.request.urlopen(f"{url}?{query}", timeout=3) as res:
        events = json.loads(res.read())
    spent: Counter = Counter()
    for e in events:
        spent[e.get("data", {}).get("app") or "?"] += e.get("duration") or 0
    total = sum(spent.values())
    return {
        "window_hours": 24,
        "tracked_hours": round(total / 3600, 1),
        "top": [{"app": a, "minutes": round(s / 60)} for a, s in spent.most_common(8)],
    }


def work() -> dict:
    """This repo's own progress trail — what was actually built, newest first."""
    lines = (REPO / "PROGRESS.md").read_text().splitlines()
    out = []
    for line in reversed(lines):
        if not line.startswith("- 20"):
            continue
        cells = [c.strip() for c in line[2:].split("|")]
        if len(cells) < 3:
            continue
        date, _, lane = cells[0].partition(" ")
        out.append({"date": date, "lane": lane, "title": _cap(cells[1]), "status": cells[2]})
        if len(out) == 12:
            break
    return {"entries": out}


def vault() -> dict:
    """The owner's own knowledge base — note names and dates, never contents.

    A tile cannot usefully hold a note, so each row carries an `obsidian://`
    URI instead: the dashboard shows what moved and hands the reading to the
    app that owns it. Names only is the vault's own rule, and it is also all a
    dashboard needs.
    """
    root = Path(os.environ.get("HAI_VAULT") or HOME / "Documents/vault")
    if not root.is_dir():
        raise FileNotFoundError(str(root))
    name = root.name
    notes = [f for f in root.rglob("*.md") if ".obsidian" not in f.parts]

    def uri(rel: str) -> str:
        from urllib.parse import quote  # noqa: PLC0415

        return f"obsidian://open?vault={quote(name)}&file={quote(rel)}"

    recent = sorted(notes, key=lambda f: f.stat().st_mtime, reverse=True)[:8]
    pinned = [p for p in ("Focus point.md", "Conductor.md", "Vault Map.md") if (root / p).is_file()]
    return {
        "vault": name,
        "notes": len(notes),
        "recent": [
            {
                "note": _cap(f.relative_to(root).as_posix(), 60),
                "at": _iso(f.stat().st_mtime),
                "href": uri(f.relative_to(root).as_posix()),
            }
            for f in recent
        ],
        "pinned": [{"note": p, "href": uri(p)} for p in pinned],
    }


def components() -> dict:
    """SYSTEM.md's component table, parsed by the map's own parser."""
    sys.path.insert(0, str(REPO))
    from machine.system.system_map import components as parse  # noqa: PLC0415

    return {
        "components": [
            {"repo": c.repo, "port": c.port, "contract": _cap(c.contract, 60)} for c in parse()
        ]
    }


def surface() -> dict:
    """The gateway's own accountability log — what it recorded, and the last words.

    `hai_surface.sessionlog` appends one row per model-visible event under one
    session id per gateway run, so this is the only store that knows what the
    page itself did before anyone opened it.

    Measured when this was wired: five runs, 1443 events, and no conversation
    at all — 1441 of them the thirty-second budget poll, both MESSAGES_SNAPSHOTs
    empty. A run row therefore reports its span and how much of it was *not*
    that poll, which is the difference between a gateway that idled and one that
    was used; the transcript rows appear once there is a transcript.
    """
    db = Path(
        os.environ.get("HAI_SURFACE_SESSION_LOG")
        or HOME / ".local/state/hai-surface/sessions.db"
    )
    # The poll is a STATE_DELTA writing /budget every 30s. Counting around it in
    # SQL keeps this one pass over a file the surface caps at 64 MB.
    poll = '%"path": "/budget"%'
    runs = []
    for sid, total, live in _rows(
        db,
        "select session_id, count(*), sum(case when payload like ? then 0 else 1 end) "
        "from events group by session_id order by min(id) desc limit 6",
        (poll,),
    ):
        span = [
            json.loads(row[0]).get("timestamp")
            for row in (
                _rows(db, "select payload from events where session_id=? order by id limit 1", (sid,))
                + _rows(
                    db,
                    "select payload from events where session_id=? order by id desc limit 1",
                    (sid,),
                )
            )
        ]
        first, last = (span + [None, None])[:2]
        runs.append(
            {
                "run": _cap(sid, 22),
                "events": total,
                "beyond_poll": live,
                "at": _iso(first),
                "minutes": round((last - first) / 60, 1) if first and last else None,
            }
        )
    # The gateway hands a connecting client the whole thread as one
    # MESSAGES_SNAPSHOT, so the newest non-empty one is the transcript — no
    # reassembly of a TEXT_MESSAGE stream needed to show what was said.
    said = []
    for (payload,) in _rows(
        db,
        "select payload from events where payload like '%MESSAGES_SNAPSHOT%' order by id desc limit 20",
    ):
        messages = json.loads(payload).get("messages") or []
        if messages:
            said = [
                {"role": m.get("role") or "?", "text": _cap(m.get("content"), 120)}
                for m in messages[-8:]
            ]
            break
    return {"runs": runs, "messages": said}


SECTIONS = {
    "doctor": doctor,
    "knowledge": knowledge,
    "security": security,
    "agents": agents,
    "sessions": sessions,
    "activity": activity,
    "work": work,
    "vault": vault,
    "components": components,
    "surface": surface,
}


def _iso(epoch: float | None) -> str | None:
    if not epoch:
        return None
    try:
        return datetime.fromtimestamp(float(epoch), UTC).isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return None


def section(name: str) -> dict:
    """One tile's data, or the reason there is none. Never raises.

    A missing source is the normal case on a box mid-build — nothing here has
    been installed wrong because ActivityWatch is off — so the error text is
    the tile's content rather than a failure of the snapshot.
    """
    try:
        return SECTIONS[name]()
    except FileNotFoundError as exc:
        return {"error": f"not on this box: {exc}"}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"error": f"unreachable: {exc}"}
    except Exception as exc:  # noqa: BLE001 - one bad source must not cost the rest
        return {"error": f"{type(exc).__name__}: {exc}"}


def snapshot() -> dict:
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "host": os.uname().nodename,
        **{name: section(name) for name in SECTIONS},
    }


def main(argv: list[str]) -> int:
    data = snapshot()
    text = json.dumps(data, indent=1, sort_keys=False)
    if "--stdout" in argv:
        print(text)
        return 0
    path = Path(os.environ.get("HAI_SNAPSHOT") or DEFAULT_SNAPSHOT)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written whole, then moved: the page polls this file, and a half-written
    # one is a parse error in the browser rather than a stale-but-valid tile.
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(text)
    tmp.replace(path)
    live = [n for n in SECTIONS if "error" not in data[n]]
    print(f"observe: {path} — {len(live)}/{len(SECTIONS)} sections live: {', '.join(live)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
