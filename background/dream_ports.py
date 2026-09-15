"""The dream tick's real ports on this box: what `dream_tick.main` hands `DreamPorts`.

`dream_tick.py` opens no sockets and reads no store of its own, so the adapter
behind each seam lives here. Each one fails the way its gate contract says: a
spend that cannot be read is spend over the ceiling, never spend of zero.

The tick calls hai-context as the `scheduler` principal. hai-context lets every
principal use its proxy, but only the gateway may escalate to the cloud for any
purpose; the scheduler may escalate for `wrap` alone. So the briefing is written
by the local model, and a wrap is compressed by the cloud model hai-context pins
to `wrap`. The wrap itself is opened and saved through the engine, because the
engine already holds the composition's anneal server and a second process
opening the store unlinks that server's WAL.

Every store is opened on first use, not when the ports are built: a tick that a
gate turns away never reads the cloud ledger, the traces or the approvals.
"""

from __future__ import annotations

import json
import math
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from runner import (
    SCHEDULER,
    TOKEN_DIR,
    TOKEN_FILE,
    TOKEN_METER_URL,
    read_tokens,
    token_for,
)

#: hai-context's base URL, from the one knob `runner.py` already reads for its meter.
CONTEXT = TOKEN_METER_URL.removesuffix("/v1/tokens/spent")
#: The engine (hai-gateway.service), which holds the composition's anneal server.
ENGINE = "http://127.0.0.1:8000"
#: The owner's private vault; the briefing is a note in it, never a published page.
VAULT = Path.home() / "Documents" / "private"
#: hai-context's cloud purpose for compressing a wrap, the one the scheduler may use.
WRAP_PURPOSE = "wrap"
#: What `EngineAnneal.prepare_wrap` raises with when the store has no episodes;
#: `dream_wrap.py` reads it as a clean run, not a failure.
NOTHING_TO_WRAP = "nothing to wrap"
#: The proxy routes on this name, not on the GGUF the server loaded (plugin.py).
MODEL = "local"
#: A briefing is one completion on the local model, which can take minutes on
#: this box; the scheduler unit is a oneshot with no start timeout of its own.
BRIEFING_TIMEOUT_S = 900.0
#: The engine's own stores (`~/.openjarvis/`), the same files it writes.
TRACES_DB = Path.home() / ".openjarvis" / "traces.db"
APPROVALS_DB = Path.home() / ".openjarvis" / "approvals.db"
#: How much of the day the briefing reads, and how many turns at most.
BRIEFING_WINDOW = timedelta(days=1)
BRIEFING_MAX_TURNS = 50


def context_call(
    path: str,
    body: dict | None = None,
    *,
    timeout: float = 5.0,
    urlopen: Callable | None = None,
    base: str = CONTEXT,
    headers: dict[str, str] | None = None,
) -> Any:
    """One authenticated call as the scheduler, to hai-context unless `base` says the engine.

    Raises on any failure; a refusal carries the server's own reason, which
    urllib's HTTPError leaves out of its message.
    """
    token = token_for(read_tokens(TOKEN_DIR, TOKEN_FILE), SCHEDULER)
    if token is None:
        raise RuntimeError(f"no scheduler token in {TOKEN_DIR}")
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"{base}{path}", data=data, method="GET" if data is None else "POST"
    )
    request.add_header("Authorization", f"Bearer {token}")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with (urlopen or urllib.request.urlopen)(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as refused:
        reason = refused.read().decode(errors="replace")[:500]
        raise RuntimeError(f"{base}{path} answered {refused.code}: {reason}") from refused


class CloudSpend:
    """`cost_so_far`: dollars hai-context's cloud ledger recorded since this tick began.

    The baseline is taken on the first call, which `run_tick` makes only once the
    gates have passed. A ledger unreadable at either end reads as infinite, so
    the tick stops at the ledger's next check instead of spending blind.
    """

    def __init__(self, fetch: Callable[[], Any] | None = None) -> None:
        self._fetch = fetch or (lambda: context_call("/v1/cloud/ledger"))
        self._start: float | None = None

    def _spent_today(self) -> float:
        try:
            return float(self._fetch()["spent_today_usd"])
        except Exception as exc:  # URLError, HTTPError, a missing key, a bad body
            print(
                f"cost_so_far: cloud ledger unreadable ({type(exc).__name__}: {exc}), failing closed",
                file=sys.stderr,
            )
            return math.inf

    def __call__(self) -> float:
        now = self._spent_today()
        if self._start is None:
            self._start = now
        if math.isinf(now) or math.isinf(self._start):
            return math.inf
        # ponytail: a tick that runs across midnight sees the day's total restart
        # below its baseline and reports 0 for the part after it; a per-call
        # ledger query would close that gap if a tick ever spends real money there.
        return max(0.0, now - self._start)


class TraceReader:
    """`traces`: the engine's own `TraceStore`, opened on the first read."""

    def __init__(self, db_path: Path = TRACES_DB) -> None:
        self._db_path = db_path
        self._store: Any = None

    def list_traces(self, **filters: Any) -> list[Any]:
        if self._store is None:
            from openjarvis.traces.store import TraceStore

            self._store = TraceStore(self._db_path)
        return self._store.list_traces(**filters)


class ApprovalQueue:
    """`approvals`: OpenJarvis's `ApprovalStore`, taking the `auto_approve` the tick passes.

    The store has no such argument: it queues every action as pending. An action
    the trust dial and the hook layers already let through is marked approved
    straight after, in the same table the owner's queue reads, so what the loop
    nodded through stays visible next to what the owner decided.
    """

    def __init__(self, db_path: Path = APPROVALS_DB, store: Any = None) -> None:
        self._db_path = db_path
        self._store = store

    def queue_action(self, *, auto_approve: bool = False, **fields: Any) -> Any:
        from openjarvis.tools.approval_store import STATUS_APPROVED, ApprovalStore

        if self._store is None:
            self._store = ApprovalStore(str(self._db_path))
        action = self._store.queue_action(**fields)
        if auto_approve:
            self._store.update_status(action.id, STATUS_APPROVED)
        return action


class EngineAnneal:
    """`anneal`: the wrap `land_wrap` drives, landed through the engine's anneal server.

    The engine opens the wrap and saves the result; hai-context's `wrap` cloud
    purpose does the compressing. anneal refuses a continuity file without its sections, so a
    wrap the tick cannot compress is cancelled rather than saved empty: the
    episodes go back to wait for the next wrap and nothing is left open.
    """

    def __init__(
        self,
        call: Callable[[str, dict, float], Any] | None = None,
        ask: Callable[..., str] | None = None,
    ) -> None:
        self._call = call or (
            lambda path, body, timeout: context_call(path, body, timeout=timeout, base=ENGINE)
        )
        self._ask = ask or ask_model
        self._package = ""
        self._token: str | None = None

    def prepare_wrap(self, *, timeout: float) -> str:
        wrap = self._call("/v1/memory/wrap/prepare", {}, timeout)
        if not wrap.get("ready"):
            raise RuntimeError(f"{NOTHING_TO_WRAP}: {wrap.get('package', '')}")
        self._package, self._token = wrap["package"], wrap["wrap_token"]
        return self._token

    def compress(self, *, wrap_token: str, timeout: float) -> str:
        return self._ask(
            f"{self._package}\n\nAnswer with only the complete continuity file,"
            " nothing before or after it.",
            timeout=timeout,
            escalate=WRAP_PURPOSE,
            # Its own scroll: hai-context sends the cloud every turn of the session
            # key, and a fresh key per wrap means that is this prompt and nothing else.
            session=f"dream-wrap-{wrap_token}",
        )

    def save_continuity(self, *, summary: str, wrap_token: str | None, timeout: float) -> None:
        if wrap_token is None or not summary.strip():
            self._call("/v1/memory/wrap/cancel", {"wrap_token": self._token}, timeout)
            return
        try:
            self._call("/v1/memory/wrap/save", {"text": summary, "wrap_token": wrap_token}, timeout)
        except Exception:
            self._call("/v1/memory/wrap/cancel", {"wrap_token": wrap_token}, timeout)
            raise


class VaultNotes:
    """`obsidian`: whole notes written straight into the owner's private vault.

    The vault's own rules (its `AGENTS.md`) are what this enforces: a note an
    agent writes start to finish carries `generated-*` frontmatter, a new folder
    gets its folder note with a `description:`, and no folder is created under
    a name an existing note already holds. Nothing here sets `publish`.
    """

    def __init__(
        self,
        root: Path = VAULT,
        *,
        folder_description: str = "Notes HAI OS's dream tick writes while the owner is away.",
        confidence: int = 60,
        today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
    ) -> None:
        self._root = root
        self._folder_description = folder_description
        self._confidence = confidence
        self._today = today

    def _frontmatter(self, *extra: str) -> str:
        return "\n".join((
            "---", *extra,
            "generated-by: hai-os dream-tick (local model)",
            f"generated-at: {self._today()}",
            f"generated-confidence: {self._confidence}",
            "tags: [llmwritten]",
            "---", "",
        ))

    def put_note(self, path: str, content: str) -> Path:
        root = self._root.resolve()
        target = (root / path).resolve()
        if target.suffix != ".md" or not target.is_relative_to(root) or target == root:
            raise ValueError(f"{path!r} is not a note inside {root}")
        folder = target.parent
        if folder != root and not folder.exists():
            if folder.with_name(f"{folder.name}.md").exists():
                raise ValueError(f"{folder} would share its name with an existing note")
            folder.mkdir(parents=True)
            _write_atomic(
                folder / f"{folder.name}.md",
                self._frontmatter(f"description: {self._folder_description}"),
            )
        _write_atomic(target, self._frontmatter() + content)
        return target


def _write_atomic(target: Path, text: str) -> None:
    # A dotfile beside the note: Obsidian indexes only `.md`, so a half-written
    # temp is never synced to the phone as a note.
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)


def ask_model(
    prompt: str,
    *,
    timeout: float = BRIEFING_TIMEOUT_S,
    urlopen: Callable | None = None,
    escalate: str | None = None,
    session: str | None = None,
) -> str:
    """One non-streaming completion through hai-context: the local model, or with
    `escalate` the cloud model hai-context pins to that purpose."""
    headers: dict[str, str] = {}
    if escalate:
        headers["x-hai-escalate"] = escalate
        headers["x-hai-escalate-reason"] = f"dream tick: {escalate}"
        headers["x-hai-task"] = f"dream-{escalate}"
    if session:
        headers["x-hai-session"] = session
    answer = context_call(
        "/v1/chat/completions",
        {
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            # Nemotron otherwise writes the whole answer into `reasoning_content`
            # and leaves `content` empty (hai-research's synth.py, 2026-09-15).
            "chat_template_kwargs": {"enable_thinking": False},
        },
        timeout=timeout,
        urlopen=urlopen,
        headers=headers,
    )
    text = str(answer["choices"][0]["message"].get("content") or "").strip()
    if not text:
        raise RuntimeError(f"the {escalate or 'local'} model answered with nothing")
    return text


def briefing(
    traces: Any,
    *,
    word_budget: int,
    ask: Callable[[str], str] = ask_model,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Callable[[], str]:
    """`briefing`: the last day's engine turns, written up by the local model.

    A day with no turns is said in one line without asking the model: a
    briefing about nothing is a model call with nothing to show for it.
    """

    def write() -> str:
        since = (now() - BRIEFING_WINDOW).timestamp()
        turns: Sequence[Any] = traces.list_traces(since=since, limit=BRIEFING_MAX_TURNS)
        if not turns:
            return "# Briefing\n\nNo engine turns in the last 24 hours.\n"
        rows = "\n".join(
            f"- {datetime.fromtimestamp(t.started_at or 0, UTC):%Y-%m-%d %H:%M} UTC"
            f" [{t.outcome or 'unknown'}] {(t.query or '')[:200]!r}"
            for t in turns
        )
        return ask(
            "Write a short Markdown briefing for the owner of this machine about the"
            " last 24 hours, from the engine turns listed below. Start with a"
            " `# Briefing` heading. Facts and open loops only, no filler, at most"
            f" {word_budget} words. Never say why something happened; where a cause"
            " matters, ask the owner instead.\n\n"
            f"Engine turns (time, outcome, request):\n{rows}\n"
        )

    return write


__all__ = [
    "ApprovalQueue",
    "CloudSpend",
    "EngineAnneal",
    "TraceReader",
    "VaultNotes",
    "ask_model",
    "briefing",
    "context_call",
]
