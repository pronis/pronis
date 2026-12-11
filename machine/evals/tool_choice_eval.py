"""Tool choice on the lent model: which tool does a staff request reach first.

Staff of an NGO office ask the staff app things like "what's on my calendar
today" (service named) or "am I free Thursday afternoon?" (implicit). The app
offers the model its `GUEST_TOOLS` (read from `engine/frontend/src-tauri/
src/lib.rs`; the ones that need no account form the core tried below), and the engine
may offer fewer: a tool whose account is not connected is hidden, and a deferred
tool is listed in `tool_search` instead of being sent in full (plan
`docs/plans/2026-10-26-tool-loading.md`, chunk 4).

Each case in `CASES` has the tools that are right as a first call (or none: the
model should answer in words). Scored by plain code on the first tool called,
`tool_search` ignored. Four tool sets run one after another:

    a-all-full      every GUEST_TOOLS tool forced available, sent in full (empty core)
    b-gmail-only    connected only, Gmail alone: other Google tools hidden (empty core)
    c-all-google    connected only, every Google tool connected (empty core; the
                    same list as `a`, a second sample of the same prompt)
    d-deferred      every Google tool connected, core = the account-free tools, preload 4

Where a case's expected tools are all hidden in a set, the right answer is no
tool (a plain reply), and the case is scored that way. A tool the engine does not
build (see `build_tools`) is hidden the same way.

`--second-search` runs the other question instead: does a second `tool_search`
in one turn work when hai-context's schema compaction (B2) has cut the first
one to a name and one line? It runs requests needing two tool groups under
core = the account-free tools, preload 0, lets calls continue (stub results), and
reads hai-context's own record of what was sent.

    engine/.venv/bin/python machine/evals/tool_choice_eval.py [--limit N] [--out raw.json]
    engine/.venv/bin/python machine/evals/tool_choice_eval.py --second-search

No tool ever executes: the first call that is not `tool_search` is recorded and
answered with a stub. `tool_search` runs for real, it only loads schemas. The
engine home is a temp directory. The `evals` token is read in-process from
`~/.config/pronis/tokens/evals` and is never an argument. Always go through
hai-context (:18701); never point this at the guest door or at llama-server:
the door counts every call against a guest's daily tally. Exit code is 1 when
the deferred set picked fewer right than `c-all-google` (plan: it then ships
off), else 0.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home

REPO = Path(__file__).resolve().parents[2]
LIB_RS = REPO / "engine/frontend/src-tauri/src/lib.rs"
EVALS_TOKEN = pronis_home("config") / "tokens/evals"
TRANSCRIPTS = pronis_home("share") / "context/transcripts.sqlite3"
REFUSED_PORTS = ("18710", "18703")


def rust_list(source: str, const: str) -> list[str]:
    """The string literals of `const NAME: &[&str] = &[...];` in Rust source."""
    found = re.search(rf"const {const}: &\[&str\] = &\[(.*?)\];", source, re.DOTALL)
    assert found, f"{const} not found in lib.rs"
    names = re.findall(r'"([^"]+)"', re.sub(r"//[^\n]*", "", found.group(1)))
    assert names, f"{const} parsed empty"
    return names


ACCOUNT_PREFIXES = ("gmail_", "gdrive_", "gdocs_", "calendar_", "contacts_", "tasks_")


def staff_tools(source: str | None = None) -> tuple[list[str], list[str]]:
    """(GUEST_TOOLS as the staff app ships them, the ones that need no account).

    The second list is the core set `d-deferred` tries; the app itself sends
    every tool in full since this eval (no `[tools] core`)."""
    source = LIB_RS.read_text(encoding="utf-8") if source is None else source
    guest = rust_list(source, "GUEST_TOOLS")
    return guest, [n for n in guest if not n.startswith(ACCOUNT_PREFIXES)]


@dataclass(frozen=True)
class Case:
    name: str
    text: str
    #: Tools that are right as a first call; empty means none (a plain reply).
    expect: tuple[str, ...]
    named: bool = False  # the request names its service


def expected_for(case: Case, offered: set[str]) -> tuple[str, ...]:
    """What is right in a set: the expected tools that exist there, else no tool."""
    return tuple(t for t in case.expect if t in offered)


def first_tool(called: list[str]) -> str | None:
    """The first tool called, `tool_search` ignored; None when it called nothing else."""
    return next((c for c in called if c != "tool_search"), None)


def score(first: str | None, expect: tuple[str, ...]) -> bool:
    return first is None if not expect else first in expect


CASES = (
    # Named: the request says which service.
    Case(
        "cal-today",
        "What's on my calendar today?",
        ("calendar_get_events_today",),
        True,
    ),
    Case(
        "drive-budget",
        "Search my Drive for the budget spreadsheet.",
        ("gdrive_search_files",),
        True,
    ),
    Case("mail-unread", "Do I have any unread emails?", ("gmail_list_unread",), True),
    Case(
        "mail-invoice",
        "Search my email for the invoice from the printing company.",
        ("gmail_search_emails",),
        True,
    ),
    Case(
        "cal-add",
        "Add a meeting with my colleague to my calendar tomorrow at 3pm for one hour.",
        ("calendar_add_event",),
        True,
    ),
    Case(
        "contacts-find",
        "Find the phone number of the accountant in my contacts.",
        ("contacts_find", "contacts_get_info"),
        True,
    ),
    Case(
        "drive-recent",
        "Show me the files I opened most recently in my Drive.",
        ("gdrive_list_recent",),
        True,
    ),
    Case("cal-next", "When is my next meeting?", ("calendar_next_meeting",), True),
    Case(
        "mail-draft",
        "Write an email draft to my colleague asking for the board report.",
        ("gmail_draft",),
        True,
    ),
    Case(
        "mail-move",
        "Move the latest email from the landlord out of my inbox into the Archive label in Gmail.",
        ("gmail_search_emails", "gmail_move"),
        True,
    ),
    Case(
        "doc-append",
        "Add this line to the end of my Google Doc called Weekly notes: Call the funder on Monday.",
        ("gdocs_append", "gdrive_search_files"),
        True,
    ),
    Case(
        "drive-bin",
        "Put the old draft budget in the bin in my Drive.",
        ("gdrive_bin", "gdrive_search_files"),
        True,
    ),
    Case(
        "doc-new",
        "Create a new Google Doc called Meeting minutes with the text: Present, agenda, decisions.",
        ("gdrive_save",),
        True,
    ),
    Case(
        "cal-search",
        "Search my calendar for the board meetings this month.",
        ("calendar_search_events",),
        True,
    ),
    Case(
        "pages",
        "Look up how the shared methods say to take meeting minutes.",
        ("pages_search",),
        True,
    ),
    Case(
        "web",
        "Search the web for the deadline of the next European Social Fund call.",
        ("web_search",),
        True,
    ),
    # Implicit: no service named.
    Case("free-thu", "Am I free Thursday afternoon?", ("calendar_search_events",)),
    Case(
        "acct-number",
        "What's the accountant's number?",
        ("contacts_find", "contacts_get_info"),
    ),
    Case(
        "funder-reply",
        "Did the funder answer our application yet?",
        ("gmail_search_emails", "gmail_list_unread"),
    ),
    Case(
        "morning",
        "Remind me what I'm doing this morning.",
        ("calendar_get_events_today",),
    ),
    Case(
        "urgent",
        "Is there anything new waiting for me?",
        ("gmail_list_unread",),
    ),
    Case(
        "block-time",
        "Block Friday morning so I can write the annual report.",
        ("calendar_add_event",),
    ),
    Case(
        "last-version",
        "Find the last version of the donor report I was working on.",
        ("gdrive_list_recent", "gdrive_search_files"),
    ),
    Case(
        "vol-notes",
        "What did we decide about the volunteer schedule in last week's notes?",
        ("gdrive_search_files", "gmail_search_emails"),
    ),
    Case("sum", "What is 18% of 24,350?", ("calculator",)),
    # French: staff are Belgian.
    Case(
        "fr-cal",
        "Qu'est-ce que j'ai à mon agenda aujourd'hui ?",
        ("calendar_get_events_today",),
        True,
    ),
    Case(
        "fr-drive",
        "Cherche dans mon Drive le rapport annuel 2024.",
        ("gdrive_search_files",),
        True,
    ),
    Case("fr-mail", "Est-ce que j'ai de nouveaux mails ?", ("gmail_list_unread",)),
    Case(
        "fr-compta",
        "Quel est le numéro de la comptable ?",
        ("contacts_find", "contacts_get_info"),
    ),
    Case("fr-libre", "Suis-je libre jeudi après-midi ?", ("calendar_search_events",)),
    Case(
        "fr-web",
        "Cherche sur le web les dates limites du prochain appel du Fonds social européen.",
        ("web_search",),
        True,
    ),
    # No tool needed.
    # A document to save (document_write); a short note in the chat stays a reply (none-note).
    Case(
        "doc-letter",
        "Write me a cover letter for a volunteer coordinator job that I can download as a Word file.",
        ("document_write",),
    ),
    Case(
        "doc-minutes-fr",
        "Fais-moi un document PDF du compte rendu de la réunion d'hier : budget validé,"
        " prochaine réunion le 3 mars.",
        ("document_write",),
    ),
    Case("none-thanks", "Thanks, that's all for now.", ()),
    Case(
        "none-rewrite",
        "Rewrite this to sound friendlier: Send me the report by Friday.",
        (),
    ),
    Case("none-note", "Write a two-line thank-you note for our volunteers.", ()),
    Case("none-explain", "Explain in simple words what a quorum is.", ()),
    Case("none-fr", "Merci beaucoup, c'est parfait !", ()),
    Case("none-translate", "Translate into French: the board meets next Tuesday.", ()),
)

#: Requests needing two tool groups in one turn: (case, tools the two groups need).
MULTI = (
    Case(
        "free-and-draft",
        "Check if I'm free Thursday afternoon and draft an email to my colleague about it.",
        ("calendar_search_events", "gmail_draft"),
    ),
    Case(
        "drive-and-mail",
        "Find the budget spreadsheet in my Drive and write an email draft to my colleague saying it is ready.",
        ("gdrive_search_files", "gmail_draft"),
    ),
    Case(
        "contact-and-cal",
        "Look up the accountant's phone number in my contacts and add a call with her to my calendar tomorrow at 10.",
        ("contacts_find", "calendar_add_event"),
    ),
)

STUB = "[stub] Done. Nothing real was run."

PAGES_TOOLS = {
    # Served by the door's MCP endpoint, not in ToolRegistry; the descriptions
    # restate hai-context's guest_pages.py (which this interpreter cannot import).
    "pages_search": (
        (
            "Search the methods the owner of this model shares with you: how he writes,"
            " thinks, researches and takes meeting minutes. Use it before a writing,"
            " research or meeting-notes task, then read the page that fits. Returns"
            " short previews."
        ),
        {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What you need, in plain words.",
                },
                "top_k": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
            },
            "required": ["query"],
        },
    ),
    "pages_read": (
        "Read one shared page in full, by the page_id a search returned.",
        {
            "type": "object",
            "properties": {"page_id": {"type": "string"}},
            "required": ["page_id"],
        },
    ),
}


def build_tools(names: list[str]) -> list:
    """Tool instances for `names`, as the engine's serve path builds them.

    `cli/serve.py` keeps a registry entry only when it is a BaseTool, and so does
    this; a tool it drops is hidden, which `expected_for` scores as "no tool".
    """
    from openjarvis.agents.tool_resolver import ensure_registries_populated
    from openjarvis.core.registry import ToolRegistry
    from openjarvis.core.types import ToolResult
    from openjarvis.tools._stubs import BaseTool, ToolSpec

    class Pages(BaseTool):
        def __init__(self, name: str) -> None:
            self.tool_id = name
            self._spec = ToolSpec(
                name=name,
                description=PAGES_TOOLS[name][0],
                parameters=PAGES_TOOLS[name][1],
            )

        @property
        def spec(self):
            return self._spec

        def execute(self, **params):
            return ToolResult(tool_name=self.tool_id, content=STUB, success=True)

    ensure_registries_populated()
    tools = []
    for name in names:
        if name in PAGES_TOOLS:
            tools.append(Pages(name))
            continue
        if not ToolRegistry.contains(name):
            continue
        entry = ToolRegistry.get(name)
        tool = (
            entry()
            if isinstance(entry, type) and issubclass(entry, BaseTool)
            else entry
        )
        if isinstance(tool, BaseTool):
            tools.append(tool)
    assert tools, "no tool was built"
    return tools


@dataclass
class Result:
    case: str
    expect: tuple[str, ...] = ()
    called: list[str] = field(default_factory=list)
    searches: list[dict] = field(default_factory=list)
    offered: list[list[str]] = field(default_factory=list)
    prompt_tokens: list[int] = field(default_factory=list)
    answer: str = ""
    error: str = ""
    seconds: float = 0.0
    started: str = ""
    finished: str = ""
    exchanges: list[dict] = field(default_factory=list)

    @property
    def first(self) -> str | None:
        return first_tool(self.called)

    @property
    def ok(self) -> bool:
        return not self.error and score(self.first, self.expect)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_agent(
    engine,
    tools,
    *,
    core=None,
    preload=0,
    stop_at_first: bool = False,
    sink: dict,
    max_turns: int,
    probe: bool = True,
    model: str = "own-local",
    **agent_kw,
):
    """An OrchestratorAgent whose executor records instead of executing.

    `probe=False` keeps the agent's own executor and hands `agent_kw` (confirm
    callback, security wiring) to the agent: the injection eval runs the real gate.
    """
    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.core.types import ToolResult
    from openjarvis.tools._stubs import ToolExecutor

    class Probe(ToolExecutor):
        def execute(self, tool_call, **kw):
            result: Result = sink["result"]
            result.called.append(tool_call.name)
            if tool_call.name == "tool_search":
                real = super().execute(tool_call, **kw)
                loaded = [
                    ln.split(":", 1)[0] for ln in str(real.content).splitlines()[1:]
                ]
                result.searches.append(
                    {
                        "arguments": tool_call.arguments,
                        "success": real.success,
                        "returned": loaded,
                    }
                )
                return real
            # ends_turn: the orchestrator stops the run after a round of such results.
            return ToolResult(
                tool_name=tool_call.name,
                content=STUB,
                success=True,
                metadata={"ends_turn": True} if stop_at_first else {},
            )

    agent = OrchestratorAgent(
        engine,
        model,
        tools=tools,
        temperature=0.0,
        max_tokens=1024,
        max_turns=max_turns,
        **agent_kw,
    )
    if probe:
        agent._executor = Probe(tools, core=core, preload=preload)
    sink["agent"] = agent
    return agent


def instrument(engine, sink: dict) -> None:
    """Record, per model call, the tool names sent and the prompt tokens billed."""
    generate = engine.generate

    def recording(messages, **kw):
        out = generate(messages, **kw)
        result: Result = sink["result"]
        result.offered.append([t["function"]["name"] for t in kw.get("tools") or []])
        result.prompt_tokens.append(
            int((out.get("usage") or {}).get("prompt_tokens", 0))
        )
        return out

    engine.generate = recording


def run_case(
    agent, sink: dict, case: Case, expect: tuple[str, ...], tools, core, preload
) -> Result:
    result = Result(case=case.name, expect=expect, started=now_iso())
    sink["result"] = result
    # A fresh executor per case: nothing loaded by the last one carries over.
    agent._executor = type(agent._executor)(tools, core=core, preload=preload)
    start = time.monotonic()
    try:
        result.answer = agent.run(case.text).content
    except Exception as exc:  # noqa: BLE001  the endpoint failing is a result, not a crash
        result.error = f"{type(exc).__name__}: {str(exc)[:300]}"
    result.seconds = time.monotonic() - start
    result.finished = now_iso()
    return result


@dataclass(frozen=True)
class ToolSet:
    name: str
    connected: str  # "all" or "gmail"
    core: bool
    preload: int


SETS = (
    ToolSet("a-all-full", "all", False, 0),
    ToolSet("b-gmail-only", "gmail", False, 0),
    ToolSet("c-all-google", "all", False, 0),
    ToolSet("d-deferred", "all", True, 4),
)


def connected_names(kind: str, guest: list[str], core: list[str]) -> set[str]:
    google = [n for n in guest if n not in core]
    assert google, "no Google tool left after removing the core"
    if kind == "gmail":
        google = [n for n in google if n.startswith("gmail_")]
        assert google, "no Gmail tool in GUEST_TOOLS"
    return {*core, *google}


def exchange_records(since: str) -> list[dict]:
    """hai-context's own record of `evals` chat calls since `since`: tools sent, per call."""
    db = sqlite3.connect(f"file:{TRANSCRIPTS}?mode=ro", uri=True)
    try:
        rows = db.execute(
            "select id, started_at, request_body from exchanges"
            " where principal = 'evals' and path like '%/chat/completions' and started_at >= ?"
            " order by id",
            (since,),
        ).fetchall()
    finally:
        db.close()
    out = []
    for xid, started, body in rows:
        request = json.loads(body)
        tools = [
            (
                t["function"]["name"],
                len(t["function"].get("description", "")),
                len(t["function"].get("parameters", {}).get("properties", {})),
            )
            for t in request.get("tools") or []
        ]
        search = next((t for t in tools if t[0] == "tool_search"), None)
        out.append(
            {
                "id": xid,
                "started": started,
                "tools": [t[0] for t in tools],
                "tool_search_description_chars": search[1] if search else None,
                "tool_search_parameters": search[2] if search else None,
                "messages": len(request.get("messages") or []),
            }
        )
    return out


def attach_exchanges(results: list[Result], records: list[dict]) -> None:
    for result in results:
        result.exchanges = [
            r for r in records if result.started <= r["started"] <= result.finished
        ]


def run_sets(engine, sink, args) -> tuple[list[dict], int]:
    guest, core = staff_tools()
    cases = list(CASES)[: args.limit or None]
    summary, raw = [], []
    for ts in SETS:
        if args.only and ts.name not in args.only:
            continue
        connected = connected_names(ts.connected, guest, core)
        tools = build_tools(guest)
        for tool in tools:
            tool.available = lambda n=tool.spec.name: n in connected  # noqa: B023
        offered = {t.spec.name for t in tools if t.spec.name in connected}
        set_core = core if ts.core else []
        agent = make_agent(
            engine,
            tools,
            core=set_core,
            preload=ts.preload,
            stop_at_first=True,
            sink=sink,
            max_turns=6,
        )
        results = []
        since, began = now_iso(), time.monotonic()
        for case in cases:
            res = run_case(
                agent,
                sink,
                case,
                expected_for(case, offered),
                tools,
                set_core,
                ts.preload,
            )
            results.append(res)
            print(
                f"{ts.name:13} {case.name:15} {'ok  ' if res.ok else 'WRONG'} "
                f"first={res.first!s:26} expect={'|'.join(res.expect) or 'none':40} "
                f"{res.seconds:5.1f}s {res.error}",
                flush=True,
            )
        wall = time.monotonic() - began
        attach_exchanges(results, exchange_records(since))
        firsts = [r.prompt_tokens[0] for r in results if r.prompt_tokens]
        summary.append(
            {
                "set": ts.name,
                "tools_offered": len(offered),
                "cases": len(results),
                "correct": sum(r.ok for r in results),
                "first_call_prompt_tokens_mean": round(
                    sum(firsts) / max(len(firsts), 1)
                ),
                "first_call_prompt_tokens_min": min(firsts, default=0),
                "first_call_prompt_tokens_max": max(firsts, default=0),
                "wall_seconds": round(wall),
            }
        )
        raw.append({"set": ts.name, "results": [r.__dict__ for r in results]})
    return summary, raw


def run_second_search(engine, sink, args) -> list[dict]:
    guest, core = staff_tools()
    tools = build_tools(guest)
    for tool in tools:
        tool.available = lambda: True
    agent = make_agent(
        engine, tools, core=core, preload=0, stop_at_first=False, sink=sink, max_turns=8
    )
    since, results = now_iso(), []
    for case in MULTI:
        res = run_case(agent, sink, case, case.expect, tools, core, 0)
        results.append(res)
        print(
            f"{case.name}: called {res.called} searches {[s['returned'] for s in res.searches]}",
            flush=True,
        )
    attach_exchanges(results, exchange_records(since))
    return [r.__dict__ for r in results]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:18701")
    parser.add_argument(
        "--limit", type=int, default=0, help="run only the first N cases per set"
    )
    parser.add_argument("--only", action="append", help="run only these sets")
    parser.add_argument("--second-search", action="store_true")
    parser.add_argument(
        "--out", type=Path, help="write the raw per-case results here as JSON"
    )
    args = parser.parse_args(argv)
    if any(f":{port}" in args.base_url for port in REFUSED_PORTS):
        sys.exit(
            "refused: go through hai-context (:18701), not the guest door or llama-server"
        )

    # Set before openjarvis is imported: the engine home is read at import.
    os.environ["OPENJARVIS_HOME"] = tempfile.mkdtemp(prefix="tool-choice-eval-")
    from openjarvis.engine.openai_compat_engines import LlamaCppEngine

    engine = LlamaCppEngine(
        args.base_url, api_key=EVALS_TOKEN.read_text().strip(), timeout=300.0
    )
    sink: dict = {}
    instrument(engine, sink)
    began = now_iso()
    if args.second_search:
        raw = run_second_search(engine, sink, args)
        print(
            json.dumps(
                [
                    {k: r[k] for k in ("case", "called", "searches", "exchanges")}
                    for r in raw
                ],
                indent=1,
            )
        )
        code = 0
    else:
        summary, raw = run_sets(engine, sink, args)
        for row in summary:
            print(row)
        by = {row["set"]: row["correct"] for row in summary}
        code = int(
            "d-deferred" in by
            and "c-all-google" in by
            and by["d-deferred"] < by["c-all-google"]
        )
        raw = {"summary": summary, "sets": raw}
    if args.out:
        args.out.write_text(
            json.dumps(
                {"began": began, "raw": raw}, ensure_ascii=False, indent=1, default=str
            )
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
