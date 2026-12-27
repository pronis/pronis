"""The dream tick's real ports on this box: what `dream_tick.main` hands `DreamPorts`.

`dream_tick.py` opens no sockets and reads no store of its own, so the adapter
behind each seam lives here. Each one fails the way its gate contract says: a
spend that cannot be read is spend over the ceiling, never spend of zero.

The tick calls context as the `scheduler` principal. context lets every
principal use its proxy, but only the gateway may escalate to the cloud for any
purpose; the scheduler may escalate for `wrap` alone. So the briefing is written
by the local model, and a wrap is compressed by the cloud model context pins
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
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import re
import sys
import time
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
import vault_paths
from machine.addons.addons import switched_off  # runner has put the repo root on sys.path
from machine.name import NAME  # runner has put the repo root on sys.path

#: context's base URL, from the one knob `runner.py` already reads for its meter.
CONTEXT = TOKEN_METER_URL.removesuffix("/v1/tokens/spent")
#: The engine (pronis-gateway.service), which holds the composition's anneal server.
ENGINE = "http://127.0.0.1:8000"
#: context's cloud purpose for compressing a wrap, the one the scheduler may use.
WRAP_PURPOSE = "wrap"
#: What `EngineAnneal.prepare_wrap` raises with when the store has no episodes;
#: `dream_wrap.py` reads it as a clean run, not a failure.
NOTHING_TO_WRAP = "nothing to wrap"
#: Where the step's prompt starts in anneal's `prepare_wrap` package.
PROMPT_START = "=== SYSTEM ==="
#: anneal 4.x refusing an over-limit save keeps the step open and names the line
#: to append to the prompt; it reaches here JSON-escaped inside the engine's 502.
RETRY_LINE = re.compile(r"append this to the user message:(?:\s|\\n)*(\([^)]*\))")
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


# context cuts a running background request when the owner's arrives (D.166): 503 with this
# error code and a Retry-After. The gate holds the asked-again request until the owner is done.
OWNER_FIRST = "owner_first"
CUT_TRIES = 4
CUT_WAIT_CAP_S = 300.0
CUT_WAIT_DEFAULT_S = 60.0
# A call that met a restart of context (500, a refused or reset connection) or outran its read
# timeout behind the box's queue is asked again after these waits, then raises: one such call failed a
# whole scheduled job that the next call would have served (2026-12-12).
TRANSIENT_WAITS_S = (30.0, 90.0)
#: How long a background call may wait in the model box's gate before its own timeout starts to
#: count: the call ahead (a Tiiny cuts a reply at 600 s) and the box's rest after it (context's
#: `REST_MAX_S`, 300 s), twice, since a coding lane's next request can be queued ahead of it. A
#: shorter wait ran out in the queue and the retry rejoined its back (surface work-summary, 2026-12-13).
BOX_TURN_S = 1800.0
TRANSIENT_TRIES = len(TRANSIENT_WAITS_S) + 1
TRANSIENT_STATUSES = (500, 502, 504)


class ContextRefused(RuntimeError):
    """A refusal from the server: `status`, the error `code` its JSON body names, and the
    `Retry-After` header's value (None when absent or not a number)."""

    def __init__(self, message: str, status: int, code: str, retry_after: float | None):
        super().__init__(message)
        self.status, self.code, self.retry_after = status, code, retry_after


def context_call(
    path: str,
    body: dict | None = None,
    *,
    timeout: float = 5.0,
    urlopen: Callable | None = None,
    base: str = CONTEXT,
    headers: dict[str, str] | None = None,
    response_headers: dict[str, str] | None = None,
) -> Any:
    """One authenticated call as the scheduler, to context unless `base` says the engine.

    Raises on any failure; a refusal carries the server's own reason, which
    urllib's HTTPError leaves out of its message. `response_headers`, when given,
    is filled with the answer's headers, lower-cased.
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
            if response_headers is not None:
                response_headers.update((k.lower(), v) for k, v in getattr(response, "headers", {}).items())
            return json.loads(response.read())
    except urllib.error.HTTPError as refused:
        text = refused.read().decode(errors="replace")
        try:
            code = str(json.loads(text)["error"]["code"])
        except (ValueError, KeyError, TypeError):
            code = ""
        try:
            retry_after = float(refused.headers["Retry-After"])
        except (TypeError, ValueError, KeyError):
            retry_after = None
        raise ContextRefused(
            f"{base}{path} answered {refused.code}: {text[:500]}", refused.code, code, retry_after
        ) from refused


class CloudSpend:
    """`cost_so_far`: dollars context's cloud ledger has recorded today.

    The day's total, not a per-tick delta: the dial's cap is a daily one
    (`trust.TrustBudget.daily_usd`, 2026-09-17), so the figure it is checked
    against has to be the day's. A ledger that cannot be read answers
    infinite, so the tick stops at the ledger's next check instead of
    spending blind.
    """

    def __init__(self, fetch: Callable[[], Any] | None = None) -> None:
        self._fetch = fetch or (lambda: context_call("/v1/cloud/ledger"))

    def __call__(self) -> float:
        try:
            return float(self._fetch()["spent_today_usd"])
        except Exception as exc:  # URLError, HTTPError, a missing key, a bad body
            print(
                f"cost_so_far: cloud ledger unreadable ({type(exc).__name__}: {exc}), failing closed",
                file=sys.stderr,
            )
            return math.inf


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

    The engine opens the wrap and saves the result; context's `wrap` cloud
    purpose does the compressing. A wrap opens one day's step with a fixed prompt
    that is sent as it is; a reply that is empty cancels the step rather than
    saving it, so its episodes go back to wait for the next wrap and nothing is
    left open.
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
        self._prompt = ""
        self._token: str | None = None

    def prepare_wrap(self, *, timeout: float) -> str:
        wrap = self._call("/v1/memory/wrap/prepare", {}, timeout)
        if not wrap.get("ready"):
            raise RuntimeError(f"{NOTHING_TO_WRAP}: {wrap.get('package', '')}")
        # context's `prompt` is the package from its banner on; an older
        # one sends only the package, whose prompt starts at the same marker.
        package = wrap["package"]
        self._prompt = wrap.get("prompt") or package[max(package.find(PROMPT_START), 0):]
        self._token = wrap["wrap_token"]
        return self._token

    def compress(self, *, wrap_token: str, timeout: float, retry: str = "") -> str:
        return self._ask(
            f"{self._prompt}\n\n{retry}" if retry else self._prompt,
            timeout=timeout,
            escalate=WRAP_PURPOSE,
            # Its own scroll: context sends the cloud every turn of the session
            # key, and a fresh key per wrap means that is this prompt and nothing else.
            session=f"dream-wrap-{wrap_token}" + ("-retry" if retry else ""),
        )

    def save_continuity(self, *, summary: str, wrap_token: str | None, timeout: float) -> None:
        if wrap_token is None or not summary.strip():
            self._call("/v1/memory/wrap/cancel", {"wrap_token": self._token}, timeout)
            return
        try:
            try:
                self._call("/v1/memory/wrap/save", {"text": summary, "wrap_token": wrap_token}, timeout)
            except Exception as refused:
                retry = RETRY_LINE.search(str(refused))
                if retry is None:
                    raise
                shorter = self.compress(wrap_token=wrap_token, timeout=timeout, retry=retry.group(1))
                self._call("/v1/memory/wrap/save", {"text": shorter, "wrap_token": wrap_token}, timeout)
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
        root: Path | None = None,
        *,
        folder_description: str = f"Notes {NAME}'s dream tick writes while the owner is away.",
        confidence: int = 60,
        today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
    ) -> None:
        # The owner's private vault; the briefing is a note in it, never a published page.
        self._root = root or vault_paths.private()
        self._folder_description = folder_description
        self._confidence = confidence
        self._today = today

    def _frontmatter(self, *extra: str) -> str:
        return "\n".join((
            "---", *extra,
            "generated-by: pronis dream-tick (local model)",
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


#: The job id `runner.py` exports to the job it launches (`runner.GATED_ENV`).
RUNNER_JOB_ENV = "PRONIS_RUNNER_JOB"
#: The kind of work a scheduler job declared in `jobs.toml` (`kind`), sent as `x-pronis-kind`.
RUNNER_KIND_ENV = "PRONIS_RUNNER_KIND"
#: The tier the Background panel picked for the job (`runner.MODEL_ENV`).
JOB_MODEL_ENV = "PRONIS_JOB_MODEL"
#: Sent by a call made inside a scheduled job: the model's gate holds it behind the
#: owner's own requests and, as `sharing.json` `background_yield` says, guests'.
PRIORITY_HEADER = "x-pronis-priority"


def job_model(default: str = MODEL) -> str:
    """The name context routes on for a job's own model calls: the model of the
    completion tier picked in the Background panel, else `default`. An agent tier names
    an omp provider/slug, which context cannot route, so it is refused, not sent."""
    name = pronis_env(JOB_MODEL_ENV, "").strip()
    if not name:
        return default
    import coder  # coder imports this module, so not at the top

    try:
        tier = coder.load_catalogue().tier(name)
    except coder.CoderError as err:
        raise ValueError(str(err)) from None
    if tier.runner != "ctx":
        raise ValueError(f"{name} is an agent tier; this job asks one completion, a ctx tier")
    return tier.model


def ask_model(
    prompt: str,
    *,
    timeout: float = BRIEFING_TIMEOUT_S,
    urlopen: Callable | None = None,
    escalate: str | None = None,
    session: str | None = None,
    model: str = MODEL,
    kind: str | None = None,
    meta: dict | None = None,
    background: bool = False,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """One non-streaming completion through context: the local model, or with
    `escalate` the cloud model context pins to that purpose.

    `kind` is `x-pronis-kind`: context serves it only from a model cleared for that kind,
    else with 422 `model_not_cleared`. None sends the running job's kind (`PRONIS_RUNNER_KIND`)
    or nothing. `meta`, when given, gains `answered_by`, the model that answered. `background`
    marks the call as background work even outside a scheduled job (a lane run started by hand).

    A request the owner's cut (503 `owner_first`) waits `Retry-After` and is asked again, up to
    `CUT_TRIES` times; a 500, 502 or 504, a refused or reset connection and a timeout are asked
    again after `TRANSIENT_WAITS_S`; any other refusal raises at once.

    `model` is a name context routes on, never a GGUF path and never omp's
    `provider/slug` (`coder.py`'s `ctx` runner passes a tier's model through here)."""
    headers: dict[str, str] = {}
    if escalate:
        headers["x-pronis-escalate"] = escalate
        headers["x-pronis-escalate-reason"] = f"dream tick: {escalate}"
        headers["x-pronis-task"] = f"dream-{escalate}"
    elif job := pronis_env(RUNNER_JOB_ENV, "").strip():
        # The scheduler job asking, so the bar's GPU label names it (context records it).
        headers["x-pronis-task"] = job
    if session:
        headers["x-pronis-session"] = session
    if background or pronis_env(RUNNER_JOB_ENV, "").strip():
        headers[PRIORITY_HEADER] = "background"
        timeout += BOX_TURN_S
    if kind := kind or pronis_env(RUNNER_KIND_ENV, "").strip():
        headers["x-pronis-kind"] = kind
    seen: dict[str, str] = {}
    cuts = failures = 0
    while True:
        try:
            answer = context_call(
                "/v1/chat/completions",
                {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    # Nemotron otherwise writes the whole answer into `reasoning_content`
                    # and leaves `content` empty (research's synth.py, 2026-09-15).
                    "chat_template_kwargs": {"enable_thinking": False},
                },
                timeout=timeout,
                urlopen=urlopen,
                headers=headers,
                response_headers=seen,
            )
            break
        except ContextRefused as refused:
            if refused.status == 503 and refused.code == OWNER_FIRST:
                cuts += 1
                if cuts == CUT_TRIES:
                    raise
                sleep(min(refused.retry_after or CUT_WAIT_DEFAULT_S, CUT_WAIT_CAP_S))
            elif refused.status in TRANSIENT_STATUSES and failures < len(TRANSIENT_WAITS_S):
                sleep(TRANSIENT_WAITS_S[failures])
                failures += 1
            else:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if failures == len(TRANSIENT_WAITS_S):
                raise
            sleep(TRANSIENT_WAITS_S[failures])
            failures += 1
    # The old spelling comes from a context not restarted since the rename.
    if meta is not None and (answered := seen.get("x-pronis-answered-by")):
        meta["answered_by"] = answered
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


#: Where the owner's coding sessions leave their transcripts: Claude Code's and omp's.
SESSION_ROOTS = (Path.home() / ".claude" / "projects", Path.home() / ".omp" / "agent" / "sessions")
#: A transcript written to this recently may still be a live session; it waits for the next tick.
SESSION_SETTLE = timedelta(minutes=30)
#: A session is read in pieces this long, one model call each. Handed the last
#: 60,000 characters of a 161,000-character session in one call, the local model
#: answered NONE; in 20,000-character pieces it found what that session had
#: written into memory notes (measured 2026-09-28).
SESSION_CHUNK_CHARS = 20_000
#: Shorter than this, a session is a probe ("say ok") and gets no model call; the
#: local model turned one into a page titled "Session concluded with Ok" (2026-09-28).
SESSION_MIN_CHARS = 2_000
#: Findings kept per piece. Asked for "what was learned" with no limit, the Tiiny's
#: Qwen3.6 wrote 74 pages for one 20,000-character piece, mostly the session's own
#: progress; asked for at most five it wrote 5 (2026-11-10). The laptop's 4B wrote
#: 437 for one session under the old prompt, so the cut is also made here.
SESSION_MAX_FINDINGS = 5
#: What the owner's harness injects into a user turn; none of it is the owner speaking.
_INJECTED = re.compile(r"<(system-reminder|local-command-\w+|command-\w+)>.*?</\1>", re.DOTALL)


def _texts(content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    return [p.get("text", "") for p in content or () if isinstance(p, dict) and p.get("type") == "text"]


def transcript_text(path: Path) -> str:
    """The conversation in one session JSONL: what was said, never tool calls or results.

    Claude Code writes `{"type": "user"|"assistant", "message": {...}}`; omp writes
    `{"type": "message", "message": {"role": ...}}` (memory note omp-session-jsonl-shapes).
    Both nest role and content under `message`, so one reader covers the two.
    Subagent rows (`isSidechain`) and harness rows (`isMeta`) are left out.
    """
    lines = []
    with path.open(encoding="utf-8", errors="replace") as rows:
        for raw in rows:
            try:
                row = json.loads(raw)
            except ValueError:
                continue  # a row cut off mid-write
            message = row.get("message") if isinstance(row, dict) else None
            if not isinstance(message, dict) or row.get("isSidechain") or row.get("isMeta"):
                continue
            role = message.get("role")
            if role not in ("user", "assistant"):
                continue
            text = _INJECTED.sub("", "\n".join(_texts(message.get("content")))).strip()
            if text:
                lines.append(f"{role}: {text}")
    return "\n\n".join(lines)


def finished_sessions(
    roots: Sequence[Path], since: float, now: float, *, settle: timedelta = SESSION_SETTLE
) -> list[Path]:
    """Session JSONLs last written after `since` and quiet for `settle`, oldest first."""
    until = now - settle.total_seconds()
    found = [
        path
        for root in roots
        if root.is_dir()
        for path in root.glob("*/*.jsonl")
        if since < path.stat().st_mtime <= until
    ]
    return sorted(found, key=lambda p: p.stat().st_mtime)


#: The transcript comes first and the task last: with the task above sixty
#: thousand characters of conversation, the local model answered the
#: session's last message instead (measured 2026-09-28).
HARVEST_PROMPT = """\
<session>
{transcript}
</session>

Above, between the session tags, is a finished working session between the
owner of this machine and a coding agent. Do not reply to it or continue it.

Your task: pick out at most {limit} facts from it that a different agent, working
on a different task next month, would be glad to read. Only three kinds count:
- a number that was measured (a time, a size, a count), with what it measured;
- a tool, library or interface that behaved differently from its documentation
  or from what the agent expected;
- a rule or preference the owner stated for how work should be done.

Leave out everything else, in particular: what the session built, changed,
fixed or committed; the state of the work (what passes, what is left, what is
running); bugs in the code being written and their fixes; plans, guesses and
anything only true while that task was open. Never write a cause the session
did not establish. Fewer findings is better than weak ones.

Before keeping a finding, ask: would an agent working on something else next
month act differently because it read this? If not, drop it. These are dropped:
a count of tests that went up, an issue's number or length, a check that
passed, a value set in one file of the code, which command the session ran.

Write each finding as a page:

## <one-line title that states the finding>
<the finding in full sentences, for a reader who never saw this session: what
was observed, where (file, command, tool), and the number or quote that shows it>

If nothing qualifies, answer exactly NONE.
"""


#: Where the owner's agents already have their knowledge in writing: his
#: CLAUDE.md files and rules, Claude Code's memory notes, the memoryfield pages.
#: A box without one of these simply matches nothing there.
_ROOT = Path(__file__).resolve().parent.parent
KNOWN_GLOBS = (
    (Path.home() / ".claude", "CLAUDE.md"),
    (Path.home() / ".claude", "rules/*.md"),
    (Path.home() / ".claude", "projects/*/memory/*.md"),
    (_ROOT, "CLAUDE.md"),
    (_ROOT, "*/CLAUDE.md"),
    (_ROOT, "*/*/CLAUDE.md"),
    (_ROOT, "machine/alignment/*.md"),
    (_ROOT, "memoryfield/pages/**/*.md"),
)
#: A finding at least this close (cosine, nomic-embed-text-v1.5) to a paragraph
#: already written is dropped. Measured 2026-11-13 on 200 of the 1,586 staged
#: candidates against 3,898 paragraphs: 100 scored 0.75 or more and nearly all
#: restated a rule or a memory note; the 0.70-0.75 band held mostly new facts.
#: It is a property of the embedder, so another model needs it measured again.
COVERED_SCORE = 0.75
#: The box's embedding server, the one the memoryfield index uses (context
#: `llamacpp_embedder`). Local and unmetered, so it is called directly.
EMBED_URL = "http://127.0.0.1:18706"
EMBED_KEY_FILE = pronis_home("config") / "credentials" / "llama"
#: Text past this is not embedded; the threshold above was measured with it.
EMBED_CHARS = 1_500


def known_files(*extra_dirs: Path) -> list[Path]:
    """Every file `KNOWN_GLOBS` names, plus the `.md` files in `extra_dirs`."""
    off = switched_off("memory")  # a finding is not "already known" from a page no agent may read
    found = [p for base, pattern in KNOWN_GLOBS if not (off and pattern.startswith("memoryfield/"))
             for p in base.glob(pattern) if p.name != "MEMORY.md"]
    return found + [p for d in extra_dirs for p in d.glob("*.md")]


def embed(texts: Sequence[str], *, url: str | None = None, key_file: Path = EMBED_KEY_FILE,
          urlopen: Callable | None = None) -> list[list[float]]:
    """One vector per text from the box's llama-server `/v1/embeddings` (`PRONIS_LLAMACPP_EMBED_URL` moves it)."""
    url = url or pronis_env("PRONIS_LLAMACPP_EMBED_URL", EMBED_URL)
    try:
        key = key_file.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        key = ""
    vectors: list[list[float]] = []
    for start in range(0, len(texts), 64):
        body = {"model": "nomic-embed-text", "input": [t[:EMBED_CHARS] for t in texts[start : start + 64]]}
        request = urllib.request.Request(f"{url}/v1/embeddings", data=json.dumps(body).encode(), method="POST")
        request.add_header("Content-Type", "application/json")
        if key:
            request.add_header("Authorization", f"Bearer {key}")
        with (urlopen or urllib.request.urlopen)(request, timeout=600) as response:
            rows = json.loads(response.read())["data"]
        vectors += [row["embedding"] for row in sorted(rows, key=lambda row: row["index"])]
    return vectors


def _unit(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


#: The line under a staged candidate's heading naming every session it was found
#: in, kept by `mark_seen` so a reviewer can start with what recurs.
_SEEN = re.compile(r"^<!-- seen in \d+ sessions: (.*) -->$", re.MULTILINE)


def staged_findings(text: str) -> list[tuple[str, str, set[str]]]:
    """`(heading, finding, sessions)` for each candidate in a staged file.

    `sessions` is the file's own source session plus any its seen line names.
    """
    source = re.search(r"<!-- source: (.*?) -->", text)
    own = {Path(source.group(1)).stem} if source else set()
    found = []
    for part in re.split(r"(?m)^(?=## )", text):
        if part.startswith("## "):
            seen = _SEEN.search(part)
            sessions = own | ({s.strip() for s in seen.group(1).split(",")} if seen else set())
            found.append((part.splitlines()[0], re.sub(r"(?m)^<!-- seen in \d+ sessions: .* -->\n", "", part).strip(), sessions))
    return found


def mark_seen(text: str, heading: str, sessions: set[str]) -> str:
    """`text` with the seen line under `heading` saying `sessions`."""
    line = f"<!-- seen in {len(sessions)} sessions: {', '.join(sorted(sessions))} -->"
    pattern = re.compile(rf"^{re.escape(heading)}\n(?:<!-- seen in \d+ sessions: .* -->\n)?", re.MULTILINE)
    return pattern.sub(lambda _: f"{heading}\n{line}\n", text)


class Known:
    """What is already written down, so `harvest` can drop a finding that restates it.

    Of 1,586 candidates staged by 2026-11-12, none was promoted and many repeated a
    CLAUDE.md rule or a memory note. Each paragraph of `files()` is embedded once and
    kept in `cache` by its hash, so a tick embeds only what changed since the last one
    (the first fill took 16 minutes on the laptop's CPU for 3,898 paragraphs).

    A finding that repeats a staged candidate (in `staged`, or kept earlier this run)
    is dropped too, but the session it came from is added to that candidate's
    sightings: a fact found in several sessions is the one worth reviewing first,
    where trivia turns up once. `seen_again()` names the candidates that gained one.
    """

    def __init__(self, files: Callable[[], Sequence[Path]], cache: Path, *,
                 staged: Path | None = None,
                 embed: Callable[[Sequence[str]], list[list[float]]] = embed,
                 score: float = COVERED_SCORE) -> None:
        self._files, self._cache, self._staged, self._embed, self.score = files, cache, staged, embed, score
        self._vectors: list[list[float]] | None = None
        #: For each vector, the staged candidate's heading it came from, or None for written knowledge.
        self._origins: list[str | None] = []
        self._sightings: dict[str, set[str]] = {}
        self._grown: set[str] = set()

    def _load(self) -> list[list[float]]:
        import array
        import hashlib
        import sqlite3

        paragraphs: dict[str, str] = {}
        origins: dict[str, str | None] = {}
        for path in self._files():
            text = path.read_text(encoding="utf-8", errors="replace")
            if self._staged is not None and path.parent == self._staged:
                for heading, finding, sessions in staged_findings(text):
                    key = hashlib.sha256(finding[:EMBED_CHARS].encode()).hexdigest()
                    paragraphs[key], origins[key] = finding[:EMBED_CHARS], heading
                    self._sightings.setdefault(heading, set()).update(sessions)
                continue
            for part in re.split(r"\n\s*\n|\n(?=- )", text):
                part = part.strip()[:EMBED_CHARS]
                if len(part) >= 60:  # a heading or a bare link carries no fact
                    key = hashlib.sha256(part.encode()).hexdigest()
                    paragraphs[key] = part
                    origins.setdefault(key, None)
        self._cache.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._cache) as db:
            db.execute("CREATE TABLE IF NOT EXISTS known (hash TEXT PRIMARY KEY, vector BLOB NOT NULL)")
            have = {h: v for h, v in db.execute("SELECT hash, vector FROM known")}
            missing = [h for h in paragraphs if h not in have]
            # Committed a batch at a time, so a first fill cut off midway keeps what it embedded.
            for start in range(0, len(missing), 64):
                batch = missing[start : start + 64]
                for h, vector in zip(batch, self._embed([paragraphs[h] for h in batch]), strict=True):
                    have[h] = array.array("f", _unit(vector)).tobytes()
                    db.execute("INSERT INTO known VALUES (?, ?)", (h, have[h]))
                db.commit()
            db.executemany("DELETE FROM known WHERE hash = ?", [(h,) for h in have if h not in paragraphs])
        self._origins = [origins[h] for h in paragraphs]
        return [array.array("f", have[h]).tolist() for h in paragraphs]

    def covers(self, finding: str, source: str = "") -> bool:
        if self.score <= 0:
            return False
        if self._vectors is None:
            self._vectors = self._load()
        [vector] = self._embed([finding])
        vector = _unit(vector)
        scores = [sum(a * b for a, b in zip(vector, known)) for known in self._vectors]
        best = max(range(len(scores)), key=scores.__getitem__, default=None)
        session = Path(source).stem
        if best is not None and scores[best] >= self.score:
            heading = self._origins[best]
            if heading is not None and session and session not in self._sightings[heading]:
                self._sightings[heading].add(session)
                self._grown.add(heading)
            return True
        heading = finding.splitlines()[0]
        self._vectors.append(vector)
        self._origins.append(heading)
        self._sightings.setdefault(heading, set()).update({session} - {""})
        return False

    def seen_again(self) -> dict[str, set[str]]:
        """Each staged candidate found again this run, with every session it was found in."""
        return {heading: self._sightings[heading] for heading in self._grown}


def harvest(
    roots: Sequence[Path] = SESSION_ROOTS,
    *,
    max_sessions: int,
    ask: Callable[[str], str] = ask_model,
    covered: Callable[[str, str], bool] = lambda finding, source: False,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    chunk_chars: int = SESSION_CHUNK_CHARS,
    min_chars: int = SESSION_MIN_CHARS,
    max_findings: int = SESSION_MAX_FINDINGS,
) -> Callable[[float], list[tuple[str, float, str]]]:
    """`harvest`: candidate memoryfield pages from the owner's finished sessions.

    Returns `(source, mtime, pages)` for every session it read, `pages` empty
    when the session taught nothing, so the tick can move its watermark past it.
    Nothing here writes a page: the tick stages what comes back for review,
    because a page pushes to every instance (D.52) and this is the local model
    reading a transcript. The oldest `max_sessions` are read per tick, so a
    backlog drains over later ticks instead of being skipped.

    `read_to` maps a session's path to how many characters of its conversation
    were read, and is updated in place: a session resumed after a harvest is
    read from there on, never again from the start (a resumed 1,000,000-character
    session cost 49 model calls each time, 2026-11-11). A new part shorter than
    `min_chars` waits until the session grows again.

    A finding `covered` says is already written down is dropped (`Known.covers`).
    """

    def run(since: float, read_to: dict[str, int] | None = None) -> list[tuple[str, float, str]]:
        read: list[tuple[str, float, str]] = []
        if max_sessions < 1:
            return read
        read_to = {} if read_to is None else read_to
        for path in finished_sessions(roots, since, now().timestamp())[:max_sessions]:
            mtime = path.stat().st_mtime
            text = transcript_text(path)
            done = read_to.get(str(path), 0)
            if done > len(text):
                done = 0  # the file was rewritten, not continued
            if len(text) - done < min_chars:
                done = len(text)
            pages = []
            try:
                for start in range(done, len(text), chunk_chars):
                    piece = text[start : start + chunk_chars]
                    answer = ask(HARVEST_PROMPT.format(transcript=piece, limit=max_findings)).strip()
                    found = [f for f in re.split(r"(?m)^(?=## )", answer) if f.startswith("## ")]
                    found = [f for f in found[:max_findings] if not covered(f.strip(), str(path))]
                    if found:
                        pages.append("".join(found).strip())
            except Exception as exc:
                # Stop at the first session the model could not read, without
                # passing it: the watermark stays before it and the next tick retries.
                print(f"harvest: {path} not read ({type(exc).__name__}: {exc})", file=sys.stderr)
                break
            if done < len(text):
                read_to[str(path)] = len(text)
            read.append((str(path), mtime, "\n\n".join(pages)))
        return read

    return run


__all__ = [
    "SESSION_ROOTS",
    "ApprovalQueue",
    "CloudSpend",
    "EngineAnneal",
    "Known",
    "mark_seen",
    "staged_findings",
    "TraceReader",
    "VaultNotes",
    "ask_model",
    "briefing",
    "context_call",
    "finished_sessions",
    "harvest",
    "transcript_text",
]
