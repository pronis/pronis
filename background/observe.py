"""The observability snapshot: what this box actually holds, as one JSON file.

The cockpit page could only ever show what arrived over its socket, so with the
composition down it showed nothing — and with it up, only events minted after
the page connected. Everything the system already knows about itself sat in
files and SQLite databases no browser can open: the doctor's last board, the
KnowledgeStore, the engine's audit trail and managed agents, the coding-agent
session logs, ActivityWatch, this repo's own progress trail and component map.

This reads all of it, read-only, and writes one snapshot the page fetches. No
service, no port: `pronis-scheduler.timer` already fires `runner.py` every five
minutes, and a static file is readable when every daemon is down, which is
exactly when a status page has to work.

stdlib only (RULES.md keeps this repo's python on stdlib + openjarvis + pytest).

Secret hygiene, deliberate and load-bearing:
  - `security_events.content_preview` is never read. Those rows are
    `secret_detected` findings; the preview is the matched text.
  - Coding-agent transcripts (Claude Code, oh-my-pi) are streamed for their own
    titles, turn counts and timestamps, and never quoted: no line of what was
    said crosses into the file. The gateway's own session log is the one
    exception, decided by the owner 2026-09-08 (DECISIONS.md B.16): the board
    replays what the surface itself recorded, message text included, because
    that thread is the system talking to its owner rather than a third party's.
  - `queue.db.payload` is never read. senses ingests the owner's private
    vault, so a payload is a path inside it and the payload IS the content.
    Sources, kinds, taints and counts answer "is anything backing up" without
    naming a file.
  - The engine's session messages are quoted only on `HUMAN_CHANNELS`. Ingest
    channels carry the same payloads wearing a chat role; B.16 opened the owner
    talking to the system, not the system relaying the vault to itself.
  - The shared token is never touched — nothing here authenticates to anything.

Run it: `background/observe.py [--stdout]`. Writes `$PRONIS_SNAPSHOT`, default
`~/.local/state/pronis/snapshot.json`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from openjarvis.core.pronis import env as pronis_env
import secrets
import shlex
import sqlite3
import stat
import sys
import tomllib
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import vault_paths
from trust import load_jobs_table  # run as a script from background/, which is on sys.path

REPO = Path(__file__).resolve().parent.parent
HOME = Path(pronis_env("PRONIS_HOME_OVERRIDE") or Path.home())
sys.path.insert(0, str(REPO))
from background import job_files  # noqa: E402
from machine import box_paths  # noqa: E402
from machine.addons.addons import switched_off, switched_on  # noqa: E402


def _under_home(kind: str, new: str, old: str, name: str) -> Path:
    """A per-service file under `HOME` (which a test or `PRONIS_HOME_OVERRIDE` moves), under whichever name holds it now."""
    base = HOME / box_paths._BASES[kind]
    return box_paths.pick(base / "pronis" / new / name, base / old / name)
OPENJARVIS_HOME = Path(os.environ.get("OPENJARVIS_HOME") or HOME / ".openjarvis")
DEFAULT_SNAPSHOT = HOME / ".local/state/pronis/snapshot.json"
#: Where each box leaves its own last snapshot for the others to read. One file
#: per box, named by that box's hostname, and no box ever writes another's —
#: which is the whole reason this can sit in a Syncthing folder: two writers
#: never touch one file, so there is nothing to conflict over. It is inside the
#: repository because the repository is what syncs; `~/.local/state/pronis` is
#: deliberately per-box, and the stores themselves stay there. None of them
#: crosses: a live SQLite file cannot, without losing whatever sits in its `-wal`
#: (`~/.levain/.levain/memory.db` is the standing proof of that).
BOXES = Path(pronis_env("PRONIS_BOXES") or box_paths.shared(REPO, "boxes"))
AW_BASE = pronis_env("PRONIS_AW_BASE", "http://127.0.0.1:5600")

#: Long enough to be worth reading, short enough that no row is a document.
CAP = 90

# Channels a person types on. Only these have their message text read; every
# other channel is machine traffic whose "message" is the ingested content
# itself, and is counted only. Adding a channel here publishes its text.
HUMAN_CHANNELS = ("cli", "chat", "surface", "voice", "api")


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
    path = Path(pronis_env("PRONIS_DOCTOR_JSON") or REPO / "machine/doctor/last.json")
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
    total = _rows(db, "select count(*) from knowledge_chunks where deleted_at is null")[0][0]
    by_source = [
        {"source": s, "chunks": n}
        for s, n in _rows(
            db,
            "select source, count(*) from knowledge_chunks where deleted_at is null group by 1 order by 2 desc limit 12",
        )
    ]
    # One row per document: a long mail is stored as several chunks of one doc_id.
    recent = [
        {"title": _cap(t), "source": s, "at": _cap(ts, 24)}
        for t, s, ts, _ in _rows(
            db,
            "select title, source, timestamp, max(created_at) from knowledge_chunks "
            "where deleted_at is null group by doc_id order by 4 desc limit 8",
        )
    ]
    # The fact ledger is a second, much smaller store of the same kind — what
    # the system decided it knows, rather than what it read.
    ledger = OPENJARVIS_HOME / "memory_facts.jsonl"
    facts = sum(1 for _ in ledger.open()) if ledger.is_file() else 0
    return {"chunks": total, "facts": facts, "by_source": by_source, "recent": recent}


def _lines(path: Path) -> int | None:
    return sum(1 for _ in path.open()) if path.is_file() else None


def _count(path: Path, sql: str) -> int | None:
    """A row count, or None where the store is absent or has no such table."""
    try:
        return _rows(path, sql)[0][0]
    except (FileNotFoundError, sqlite3.Error):
        return None


def _engine_plugins() -> list[str]:
    """`[plugins] modules` from the engine's config — which tiers are activated.

    A tier can exist, hold data and still be unreachable: registration happens
    on a plugin import, so the module list is the difference between a store on
    disk and a memory the system can actually use. Only that key is read; the
    rest of the file is the engine's business.
    """
    config = OPENJARVIS_HOME / "config.toml"
    if not config.is_file():
        return []
    return list((tomllib.loads(config.read_text()).get("plugins") or {}).get("modules") or [])


def _anneal_store() -> Path | None:
    """Where *this composition's* anneal store is, or None if it has not said.

    Deliberately not a default path. There are several `memory.db` files on a
    developer's box — other tools run their own anneal — and pointing the tile
    at a plausible one would report somebody else's store as the system's
    memory. The only honest sources are the two seams that actually configure
    it: `PRONIS_ANNEAL_DB`, or the `--db` of the launch command
    `context.memory.plugin` reads. Neither set means not configured, which
    is a real answer — and was this box's answer until D.9 closed on
    2026-09-08 and the units started naming `~/.local/state/pronis/anneal`.
    """
    explicit = pronis_env("PRONIS_ANNEAL_DB")
    if explicit:
        return Path(explicit)
    argv = shlex.split(pronis_env("PRONIS_ANNEAL_MCP_COMMAND", ""))
    if "--db" in argv:
        index = argv.index("--db") + 1
        if index < len(argv):
            return Path(argv[index])
    return None


def memory() -> dict:
    """Every kind of memory the composition has, wired or not.

    The board showed the knowledge store and called it "memory", which says the
    box remembers one way. It has five, they hold different things, and two of
    them are designed but not yet connected — which is the part worth seeing,
    because each is waiting on a decision rather than on code.

    **The anneal store is described here and never opened.** A second process
    on that SQLite file while `anneal-memory serve` holds it unlinks the WAL,
    and every write after that lands in a dead inode while the server keeps
    reporting success. Size and mtime come from the directory entry, which
    costs the holder nothing; the episode count is deliberately absent rather
    than taken at that price.

    The policy block is imported from `memory/memory_policy.py` rather than
    restated, the same way `context()` imports `trust.py`: those four labels
    gate every write in this composition and there is one copy of them.
    """
    sys.path.insert(0, str(REPO / "memory"))
    from memory_policy import INSTRUCTION_GRADE, Provenance  # noqa: PLC0415

    off = switched_off("memory")
    dreaming = switched_on("dreaming")
    plugins = _engine_plugins()
    anneal_db = _anneal_store()
    field_root = pronis_env("PRONIS_MEMORYFIELD_ROOT")
    pages = Path(field_root) / "pages" if field_root else None
    # Learned pages live in the shared checkout (D.52), under the same default
    # context's memoryfield.DEFAULT_SHARED_ROOT uses; it counts only once cloned.
    shared = Path(pronis_env("PRONIS_MEMORYFIELD_SHARED_ROOT") or REPO / "memoryfield")
    shared_pages = shared / "pages" if (shared / ".git").exists() and not off else None
    staged = Path(field_root) / "staged" if field_root else None

    tiers = [
        {
            "tier": "facts",
            "holds": "short facts about the owner, saved by `remember` or picked out of a conversation; every prompt carries them",
            "store": str(OPENJARVIS_HOME / "memory_facts.jsonl"),
            "count": _lines(OPENJARVIS_HOME / "memory_facts.jsonl"),
            "unit": "facts",
            "wired": True,
            "without": None,
            "enable": None,
        },
        {
            "tier": "documents",
            "holds": "what was indexed into the engine's default backend, searchable full-text",
            "store": str(OPENJARVIS_HOME / "memory.db"),
            "count": _count(OPENJARVIS_HOME / "memory.db", "select count(*) from documents"),
            "unit": "documents",
            "wired": True,
            "without": None,
            "enable": "engine/.venv/bin/jarvis memory index <path>",
        },
        {
            "tier": "knowledge",
            "holds": "text somebody else wrote, kept with where it came from and never injected whole",
            "store": str(OPENJARVIS_HOME / "knowledge.db"),
            "count": _count(
                OPENJARVIS_HOME / "knowledge.db",
                "select count(*) from knowledge_chunks where deleted_at is null"
            ),
            "unit": "chunks",
            "wired": True,
            "without": None,
            "enable": "machine/system/system_map.py index",
        },
        {
            "tier": "anneal",
            "holds": "episodes and continuity across sessions — the only tier that carries identity",
            "store": str(anneal_db) if anneal_db else "unset",
            # Never a row count: see the docstring. Bytes on disk is what can
            # be known about a store another process is holding open.
            "count": (round(anneal_db.stat().st_size / 1024)
                      if anneal_db and anneal_db.is_file() else None),
            "unit": "KB on disk",
            # What the box does not have while this stays off — the row above
            # already says what the tier holds, so repeating that in the hint
            # tells the reader nothing they have not just read.
            "without": "Nothing carries over between sessions: every conversation "
                       "starts from an empty history.",
            "wired": bool(anneal_db) and "context.memory.plugin" in set(plugins) and dreaming,
            "enable": "switch Dreaming on in the Marketplace, then restart the engine" if not dreaming else
                      'add "context.memory.plugin" to [plugins] modules in '
                      "~/.openjarvis/config.toml, and point PRONIS_ANNEAL_MCP_COMMAND at a "
                      "store of this deployment's own (pronis-gateway.service)",
        },
        {
            "tier": "memoryfield",
            "holds": "pages the agent writes for itself, recalled semantically; the index is disposable",
            "store": field_root or "unset",
            "count": (
                # rglob by stem, as context's memoryfield.py walks its pages: they sit in category folders.
                len({p.stem for d in (pages, shared_pages) if d and d.is_dir() for p in d.rglob("*.md")})
                if pages and pages.is_dir() else None
            ),
            "unit": "pages",
            "without": "The system cannot write anything down for itself — only "
                       "what you index for it.",
            "wired": bool(field_root),
            "enable": "set PRONIS_MEMORYFIELD_ROOT and restart the engine",
        },
    ]
    return {
        "tiers": tiers,
        "staged": len(list(staged.glob("*.json"))) if staged and staged.is_dir() else None,
        "policy": {
            "provenance": [p.value for p in Provenance],
            "instruction_grade": sorted(t.value for t in INSTRUCTION_GRADE),
        },
    }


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
    # The approval queue is the other half of "what may act": an agent exists,
    # and something is or is not waiting for the owner to say yes.
    pending = None
    try:
        pending = _rows(
            OPENJARVIS_HOME / "approvals.db", "select count(*) from pending_actions"
        )[0][0]
    except (FileNotFoundError, sqlite3.Error):
        pending = None
    return {"agents": named, "counts": counts, "approvals_pending": pending}


#: A transcript reaches tens of MB and this runs every five minutes, so a
#: session is streamed a line at a time and never held. The cap is what stops
#: one runaway log from owning the pass; nothing after it changes a tile row.
MAX_LINES = 200_000


def _transcript(path: Path, agent: str, mtime: float) -> dict:
    """One session's shape, without a word of what was said in it.

    The title is the agent's own — both write a summary record they rewrite as
    the session goes, so the last one wins — and a session that never earned
    one reports none rather than borrowing its first message, which is content.
    """
    turns, title, cwd = 0, None, None
    counted = ("user", "assistant") if agent == "claude-code" else ("message",)
    with path.open(errors="ignore") as fh:
        for n, line in enumerate(fh):
            if n >= MAX_LINES:
                break
            try:
                record = json.loads(line)
            except ValueError:
                continue  # a live session's last line is often half-written
            kind = record.get("type")
            if kind in counted:
                turns += 1
            elif kind == "ai-title":
                title = record.get("aiTitle") or title
            elif kind in ("session", "title"):
                title = record.get("title") or title
            if cwd is None and isinstance(record.get("cwd"), str):
                # Any record that carries it will do, and Claude Code puts it on
                # every turn rather than on a header: the log's own answer to
                # "which project was this" beats decoding the directory name.
                cwd = record["cwd"]
    if cwd is None and agent == "claude-code":
        # That decode is lossy — the directory name is the path with every
        # separator turned into "-", and a hyphen inside a directory name is the
        # same character — so it is trusted only where it lands on a directory
        # that exists, and the raw name is shown otherwise. A subagent's log
        # sits under a "subagents" directory that encodes no path at all.
        decoded = path.parent.name.replace("-", "/")
        cwd = decoded if Path(decoded).is_dir() else path.parent.name
    return {
        "agent": agent,
        "id": path.stem,
        "project": cwd or path.parent.name,
        "title": _cap(title, 70) if title else None,
        "turns": turns,
        "megabytes": round(path.stat().st_size / 1e6, 2),
        "at": _iso(mtime),
    }


def sessions() -> dict:
    """Coding-agent transcripts on this box: titled, counted, never quoted.

    Both agents log the same way — one append-only JSONL per session under a
    per-project directory — so one shape covers Claude Code and oh-my-pi.

    The store rows say how much of it there is; `recent` says what the last few
    were. Only what an agent wrote *about* a session crosses into the snapshot:
    its own title, the turn count, the project and the times. This file is
    served without authentication, so no line of a transcript may reach it.
    """
    out = []
    logs: list[tuple[float, str, Path]] = []
    for name, root in (
        ("claude-code", HOME / ".claude/projects"),
        ("oh-my-pi", HOME / ".omp/agent/sessions"),
    ):
        files = sorted(root.rglob("*.jsonl")) if root.is_dir() else []
        newest = max((f.stat().st_mtime for f in files), default=0)
        logs += [(f.stat().st_mtime, name, f) for f in files]
        out.append(
            {
                "agent": name,
                "projects": len([d for d in root.iterdir() if d.is_dir()]) if root.is_dir() else 0,
                "sessions": len(files),
                "megabytes": round(sum(f.stat().st_size for f in files) / 1e6, 1),
                "last": _iso(newest) if newest else None,
            }
        )
    # Only the eight that will be shown are opened at all: mtime orders them
    # from the directory entry, so the other few hundred are never read.
    return {
        "stores": out,
        "recent": [
            _transcript(path, agent, mtime)
            for mtime, agent, path in sorted(logs, key=lambda r: r[0], reverse=True)[:8]
        ],
    }


def activity() -> dict:
    """ActivityWatch, if its server is up: where the last day actually went, on
    this box and every box whose window bucket aw-sync has imported here (D.93).
    `by_host` splits the hours by the bucket's own hostname field."""
    from urllib.parse import urlencode  # noqa: PLC0415

    with urllib.request.urlopen(f"{AW_BASE}/api/0/buckets/", timeout=3) as res:
        buckets = json.loads(res.read())
    now = datetime.now(UTC)
    # urlencode, not an f-string: an ISO timestamp ends in "+00:00", and a raw
    # "+" in a query string decodes to a space — which AW answers with a 500.
    query = urlencode({"start": (now - timedelta(days=1)).isoformat(), "end": now.isoformat()})
    spent: Counter = Counter()
    by_host: Counter = Counter()
    for bucket_id, info in buckets.items():
        if (info or {}).get("type") != "currentwindow":
            continue
        url = f"{AW_BASE}/api/0/buckets/{bucket_id}/events"
        with urllib.request.urlopen(f"{url}?{query}", timeout=3) as res:
            events = json.loads(res.read())
        for e in events:
            spent[e.get("data", {}).get("app") or "?"] += e.get("duration") or 0
            by_host[info.get("hostname") or bucket_id] += e.get("duration") or 0
    total = sum(spent.values())
    return {
        "window_hours": 24,
        "tracked_hours": round(total / 3600, 1),
        "by_host": {h: round(s / 3600, 1) for h, s in sorted(by_host.items())},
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
    root = vault_paths.private()
    if not root.is_dir():
        raise FileNotFoundError(str(root))
    name = root.name
    # Like Obsidian, skip hidden folders: .stversions (Syncthing's old copies), .trash, .obsidian.
    notes = [f for f in root.rglob("*.md") if not any(p.startswith(".") for p in f.relative_to(root).parts)]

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

    `surface.sessionlog` appends one row per model-visible event under one
    session id per gateway run, so this is the only store that knows what the
    page itself did before anyone opened it.

    Measured when this was wired: five runs, 1443 events, and no conversation
    at all — 1441 of them the thirty-second budget poll, both MESSAGES_SNAPSHOTs
    empty. A run row therefore reports its span and how much of it was *not*
    that poll, which is the difference between a gateway that idled and one that
    was used; the transcript rows appear once there is a transcript.
    """
    db = Path(
        pronis_env("PRONIS_SURFACE_SESSION_LOG")
        or _under_home("state", "surface", "hai-surface", "sessions.db")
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


def traces() -> dict:
    """What the engine actually did, per query — the closest thing to a bill.

    `TraceStore` is the richest store on the box and the only one that answers
    "what did it cost": one row per query with the model, the outcome, the token
    total and the wall-clock latency. Everything else on this page says what
    exists; this says what happened and what it took.
    """
    db = OPENJARVIS_HOME / "traces.db"
    rows = _rows(
        db,
        "select query, agent, model, engine, outcome, total_tokens, "
        "total_latency_seconds, started_at from traces order by started_at desc limit 10",
    )
    recent = [
        {
            "query": _cap(q, 70),
            "agent": _cap(a, 20),
            # The model is an absolute .gguf path for a local backend; the file
            # name is the part that identifies it.
            "model": _cap(Path(m).name if m else "?", 30),
            "engine": _cap(e, 12),
            "outcome": _cap(o or "-", 12),
            "tokens": tok,
            "seconds": round(lat, 1) if lat else None,
            "at": _iso(ts),
        }
        for q, a, m, e, o, tok, lat, ts in rows
    ]
    total, tokens = _rows(db, "select count(*), coalesce(sum(total_tokens), 0) from traces")[0]
    seconds = sorted(s for s in (r["seconds"] for r in recent) if s is not None)
    return {
        "traces": total,
        "tokens": tokens,
        "median_seconds": seconds[len(seconds) // 2] if seconds else None,
        "steps": _rows(db, "select count(*) from trace_steps")[0][0],
        "recent": recent,
    }


def conversation() -> dict:
    """The engine's own thread — what was said, and only where a person said it.

    B.16 (2026-09-08) opened the owner talking to the system. It did not open
    machine traffic, and on this box every turn so far is machine traffic: the
    `senses` channel carries the ingest payload itself, so its "messages" are
    vault file paths wearing a chat role. Text is quoted only for a channel a
    person types on; every other channel is counted and never opened. That the
    counts and the quotes disagree is the finding, not a gap — it says the box
    has been talking to itself.
    """
    db = OPENJARVIS_HOME / "sessions.db"
    sessions, = _rows(db, "select count(*) from sessions")[0]
    total, = _rows(db, "select count(*) from session_messages")[0]
    by_channel = [
        {"channel": c or "?", "messages": n, "quotable": (c or "?") in HUMAN_CHANNELS}
        for c, n in _rows(
            db,
            "select channel, count(*) from session_messages group by 1 order by 2 desc limit 6",
        )
    ]
    marks = ", ".join("?" * len(HUMAN_CHANNELS))
    said = [
        {"role": r or "?", "text": _cap(c, 110), "channel": _cap(ch or "?", 12), "at": _iso(ts)}
        for r, c, ch, ts in _rows(
            db,
            "select role, content, channel, timestamp from session_messages "
            f"where channel in ({marks}) order by id desc limit 8",
            HUMAN_CHANNELS,
        )
    ][::-1]
    return {"sessions": sessions, "messages": total, "by_channel": by_channel, "recent": said}


def senses() -> dict:
    """The ingest queue: what reached the box, and how much of it was handled.

    `payload` is never read. Those payloads are file paths out of the owner's
    private vault, so the payload IS the content — the same rule the audit
    trail's `content_preview` gets. Source, kind, taint and acked answer the
    question a dashboard has ("is anything backing up, and from where") without
    naming a single file.
    """
    db = Path(
        pronis_env("PRONIS_SENSES_QUEUE") or _under_home("state", "senses", "hai-senses", "queue.db")
    )
    total, acked, newest = _rows(
        db, "select count(*), coalesce(sum(acked), 0), max(received_at) from events"
    )[0]

    def tally(column: str) -> list[dict]:
        return [
            {"name": str(v or "?"), "events": n}
            for v, n in _rows(
                db, f"select {column}, count(*) from events group by 1 order by 2 desc limit 6"
            )
        ]

    return {
        "events": total,
        "acked": acked,
        "pending": total - acked,
        "newest": _iso(newest),
        "by_source": tally("source"),
        "by_kind": tally("kind"),
        "by_taint": tally("taint"),
    }


def dial_the_gateway_last_set() -> str | None:
    """Which dial the running surface last published, or None if it never has.

    Taken from the gateway's own `/budget` delta rather than a config file, so
    the tile reports the belief the live system acted on. Split out from
    `context()` because it is the only part of that section testable without a
    proxy on the box.
    """
    log = Path(
        pronis_env("PRONIS_SURFACE_SESSION_LOG")
        or _under_home("state", "surface", "hai-surface", "sessions.db")
    )
    try:
        for (payload,) in _rows(
            log,
            "select payload from events where payload like ? order by id desc limit 1",
            ('%"path": "/budget"%',),
        ):
            for op in json.loads(payload).get("delta") or []:
                if op.get("path") == "/budget":
                    return (op.get("value") or {}).get("dial")
    except (FileNotFoundError, sqlite3.Error, ValueError, AttributeError):
        return None
    return None


def context() -> dict:
    """Today's spend against the dial's caps — counted, never estimated.

    The proxy publishes the same number at `/v1/tokens/spent`, and that endpoint
    is not used here because it needs the shared token. Reading the two
    structured stores instead keeps this file authenticating to nothing and
    opening no message content, and — the point of a snapshot file — it still
    answers when the proxy is down.

    Both paths a token can leave by are counted: `traces.db` for local
    inference, context's `cloud_calls` ledger for anything that went out.
    Both caps come from `trust.py`, the same import `runner.py` uses;
    `TRUST_TABLE` is the preset and `[operator.budget]` in `dream.toml` is
    whatever the owner set from the cockpit over it. `daily_usd` is the one of
    the three the dream tick's `CostLedger` enforces against this same cloud
    figure; `daily_tokens` is the token stop, which Experimental alone
    does without.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from trust import Dial, budget_for, caps_for, daily_budget_mode, read_overrides  # noqa: PLC0415

    day = datetime.now().astimezone().date().isoformat()
    since = datetime.fromisoformat(f"{day}T00:00:00").astimezone().timestamp()

    local = _rows(
        OPENJARVIS_HOME / "traces.db",
        "select count(*), coalesce(sum(total_tokens), 0) from traces where started_at >= ?",
        (since,),
    )[0]
    ledger = Path(
        pronis_env("PRONIS_CONTEXT_DB")
        or HOME / ".local/share/pronis/context/transcripts.sqlite3"
    )
    try:
        cloud = _rows(
            ledger,
            "select count(*), coalesce(sum(prompt_tokens + completion_tokens), 0), "
            "coalesce(sum(cost_usd), 0) from cloud_calls where day = ?",
            (day,),
        )[0]
    except (FileNotFoundError, sqlite3.Error):
        # No proxy on this box yet, or no cloud upstream configured. Local spend
        # is still a real answer; a missing ledger must not blank the tile.
        cloud = (0, 0, 0.0)

    spent = local[1] + cloud[1]
    published = dial_the_gateway_last_set()
    try:
        dial = Dial(published) if published else Dial.ASSISTANT
    except ValueError:
        dial = Dial.ASSISTANT
    budget = budget_for(dial)
    caps = caps_for(dial, read_overrides(REPO / "background/dream.toml"))
    return {
        "day": day,
        "tokens_spent": spent,
        "local_calls": local[0],
        "local_tokens": local[1],
        "cloud_calls": cloud[0],
        "cloud_tokens": cloud[1],
        "cloud_cost_usd": round(cloud[2], 4),
        "dial": dial.value,
        "dial_from_gateway": published is not None,
        "daily_tokens": budget.daily_tokens,
        "caps_usd": caps.as_dict(),
        "daily_usd": caps.per_day_usd,
        "mode": daily_budget_mode(spent, budget),
    }


def operator() -> dict:
    """Blueprint slot 13: what the box does on its own, and when it last did it.

    `runner.py` writes `jobs_status.json` (`job_files.state`) on every pass —
    each job's last status and when it last actually ran — so a missing store
    is not an error: it is the answer on a box whose scheduler never fired.
    """
    manifest = Path(pronis_env("PRONIS_JOBS_TOML") or REPO / "background/jobs.toml")
    jobs = load_jobs_table(manifest)
    store = job_files.state(manifest) / "jobs_status.json"
    status = json.loads(store.read_text()) if store.is_file() else {}
    rows = []
    for name, spec in sorted(jobs.items()):
        seen = status.get(name) if isinstance(status.get(name), dict) else {}
        if name == "observe" and "observer_status" in spec:
            # The runner's last row predates the handoff. Do not pass it off as this timer's result.
            seen = {"status": spec["observer_status"]}
        rows.append({
            "job": name,
            "trigger": spec.get("trigger") or "?",
            "gates": ", ".join(spec.get("gates") or []) or "none",
            "enabled": spec.get("enabled", True) is not False,
            "status": seen.get("status"),
            "last": seen.get("ran_at"),
        })
    return {"jobs": rows, "ever_run": any(row["last"] for row in rows), "store": str(store)}


def model() -> dict:
    """What the box would answer with, read from the unit that serves it.

    The unit is the only place the model path and the window are written down
    (`machine/install/model-backend.sh` reads them out of it too), so this asks
    the same file rather than keeping a second copy. Nothing is started and
    nothing is probed: the question is what is installed, which is answerable
    with the composition down — and a box with no model on disk is exactly the
    box whose page has to say so.
    """
    unit = Path(pronis_env("PRONIS_LLAMA_UNIT")
                or REPO / "machine/boot/units/pronis-llama-server.service")
    text = unit.read_text()

    def field(prefix: str) -> str:
        # `Environment=LLAMA_MODEL=` has two `=`, so the prefix is stripped
        # rather than split on: splitting kept the variable name in the path.
        for line in text.splitlines():
            if line.startswith(prefix):
                return line[len(prefix):].lstrip("=").strip().replace("%h", str(HOME))
        return ""

    gguf = Path(field("Environment=LLAMA_MODEL"))
    server = Path(field("ConditionPathExists"))
    window = field("Environment=LLAMA_CTX_SIZE")
    # Every other GGUF beside it, so "install a model" and "point at the other
    # one you already have" are distinguishable answers on the page.
    beside = sorted(q.name for q in gguf.parent.glob("*.gguf") if q != gguf) if gguf.parent.is_dir() else []
    return {
        "model": gguf.name,
        "path": str(gguf),
        "present": gguf.is_file(),
        "gigabytes": round(gguf.stat().st_size / 1024**3, 2) if gguf.is_file() else None,
        "context_tokens": int(window) if window.isdigit() else None,
        "server": str(server),
        "server_present": server.is_file(),
        "beside": beside,
    }


SECTIONS = {
    "doctor": doctor,
    "knowledge": knowledge,
    "memory": memory,
    "security": security,
    "agents": agents,
    "sessions": sessions,
    "activity": activity,
    "work": work,
    "vault": vault,
    "components": components,
    "surface": surface,
    "traces": traces,
    "conversation": conversation,
    "senses": senses,
    "context": context,
    "operator": operator,
    "model": model,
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


def boxes() -> dict:
    """Every box's last snapshot, and the totals across them.

    The question this answers is "how much of my day, and how many of my tokens,
    on all of my machines" — never "on this one". Each box writes its own file
    and reads the rest, so the sum needs no server, no merge and no database
    crossing a sync: what travels is a reading, not a store.

    Day-scoped numbers are summed only for boxes whose snapshot is from today.
    A box that has been off for a week still carries a `context` block, and
    adding last Tuesday's tokens to today's would read as spend that did not
    happen; a stale box is listed with its date and counted as nothing.

    Sessions are deliberately not totalled. `~/.claude/projects` already syncs,
    so both boxes count the same files and a sum would be double.
    """
    today = datetime.now().astimezone().date().isoformat()
    totals = dict.fromkeys(
        ("tracked_hours", "local_calls", "local_tokens",
         "cloud_calls", "cloud_tokens", "cloud_cost_usd", "tokens_spent"), 0.0
    )
    minutes: Counter = Counter()
    hosts = []
    readings = []
    for path in sorted(BOXES.glob("*.json")):
        try:
            box = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        host = box.get("host") or path.stem
        activity = box.get("activity") or {}
        context = box.get("context") or {}
        fresh = context.get("day") == today
        hosts.append({
            "host": host,
            "generated": box.get("generated"),
            "day": context.get("day"),
            "stale": not fresh,
            "tracked_hours": (activity.get("by_host") or {}).get(host, activity.get("tracked_hours")),
            "tokens_spent": context.get("tokens_spent"),
            "cloud_cost_usd": context.get("cloud_cost_usd"),
        })
        if not fresh:
            continue
        readings.append((set(activity.get("by_host") or ()) | {host}, activity))
        for field in ("local_calls", "local_tokens", "cloud_calls",
                      "cloud_tokens", "cloud_cost_usd", "tokens_spent"):
            totals[field] += context.get(field) or 0
    # aw-sync puts every box's windows in each box's reading (D.93): the widest
    # reading is taken and one naming a box already counted is not, or each hour
    # would count once per box.
    # shortcut: assumes coverage is nested, true for two boxes; three boxes that
    # each saw a different subset would undercount.
    counted: set[str] = set()
    for covers, activity in sorted(readings, key=lambda r: -len(r[0])):
        if covers & counted:
            continue
        counted |= covers
        totals["tracked_hours"] += activity.get("tracked_hours") or 0
        for row in activity.get("top") or []:
            minutes[row.get("app", "")] += row.get("minutes") or 0
    totals["tracked_hours"] = round(totals["tracked_hours"], 1)
    totals["cloud_cost_usd"] = round(totals["cloud_cost_usd"], 4)
    for count in ("local_calls", "local_tokens", "cloud_calls", "cloud_tokens", "tokens_spent"):
        totals[count] = int(totals[count])
    return {
        "day": today,
        "hosts": sorted(hosts, key=lambda h: h["host"]),
        "totals": totals,
        "top": [{"app": a, "minutes": m} for a, m in minutes.most_common(8)],
    }


def snapshot() -> dict:
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "host": os.uname().nodename,
        **{name: section(name) for name in SECTIONS},
    }


def _temp_prefix(path: Path) -> str:
    # BOXES syncs. A missing PID means nothing on a peer or in another PID namespace.
    # Hash the exact basename, too: no glob syntax, suffix assumptions or NAME_MAX issue.
    try:
        namespace = os.readlink("/proc/self/ns/pid")
    except OSError:
        return ".pronis-observe-unknown-"
    key = f"{os.uname().nodename}\0{namespace}\0{path.name}"
    return f".pronis-observe-{hashlib.sha256(os.fsencode(key)).hexdigest()[:32]}-"


def _dead(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False  # a reused PID costs us a leftover, never a live writer


def _reap(path: Path, prefix: str) -> None:
    if prefix == ".pronis-observe-unknown-":
        return
    pattern = re.compile(re.escape(prefix) + r"([1-9][0-9]{0,8})-[0-9a-f]{32}\.tmp")
    try:
        snapshot = Path(pronis_env("PRONIS_SNAPSHOT") or DEFAULT_SNAPSHOT)
        outputs = {p.resolve() for p in (snapshot, BOXES / f"{os.uname().nodename}.json", path)}
        for candidate in path.parent.iterdir():
            match = pattern.fullmatch(candidate.name)
            if not match:
                continue
            try:
                info = candidate.lstat()
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                        or info.st_nlink != 1 or candidate.resolve() in outputs):
                    continue
                if _dead(int(match[1])) and os.path.samestat(info, candidate.lstat()):
                    candidate.unlink()
            except OSError:
                continue  # permission denied isn't proof of death; another writer may also reap
    except (OSError, RuntimeError):
        pass  # cleanup is optional even in a write-only directory or with a symlink loop


def _write(path: Path, text: str) -> None:
    """Whole, then moved: the page polls one of these files and the other box
    reads the other, and a half-written one is a parse error at both ends."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        previous = path.lstat()
    except FileNotFoundError:
        previous = None
    prefix = _temp_prefix(path)
    _reap(path, prefix)
    tmp = path.with_name(f"{prefix}{os.getpid()}-{secrets.token_hex(16)}.tmp")
    # An open reader keeps its descriptor across chmod. Never grant wider access,
    # even before the first byte; only a new file uses the usual 0666 & ~umask.
    mode = previous.st_mode & 0o777 if previous and stat.S_ISREG(previous.st_mode) else None
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else mode)
    created = os.fstat(fd)
    try:
        with os.fdopen(fd, "w") as stream:
            if mode is not None:
                os.fchmod(fd, mode)  # restore bits a tighter current umask may have removed
            stream.write(text)
        tmp.replace(path)
    finally:
        try:
            if os.path.samestat(created, tmp.lstat()):
                tmp.unlink()
        except FileNotFoundError:
            pass


def main(argv: list[str]) -> int:
    data = snapshot()
    if "--stdout" in argv:
        print(json.dumps({**data, "boxes": boxes()}, indent=1, sort_keys=False))
        return 0
    # This box's reading goes out first, carrying no `boxes` of its own: what
    # every box publishes is what it measured, and the sum is each reader's own
    # arithmetic over all of them. A published total would be a total of totals.
    _write(BOXES / f"{data['host']}.json", json.dumps(data, indent=1, sort_keys=False))
    data["boxes"] = boxes()
    path = Path(pronis_env("PRONIS_SNAPSHOT") or DEFAULT_SNAPSHOT)
    _write(path, json.dumps(data, indent=1, sort_keys=False))
    live = [n for n in SECTIONS if "error" not in data[n]]
    seen = ", ".join(h["host"] for h in data["boxes"]["hosts"]) or "none"
    print(f"observe: {path} — {len(live)}/{len(SECTIONS)} sections live: {', '.join(live)}")
    print(f"observe: boxes {seen} — {data['boxes']['totals']['tracked_hours']}h tracked today")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
