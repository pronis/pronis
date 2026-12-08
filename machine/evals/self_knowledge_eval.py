"""Self-knowledge of the owner's chat agent: does it look things up about its own machine.

The cockpit's chat reaches the engine's orchestrator with the owner's persona
and the tools in `[tools] enabled`. Asked how a panel works, it should search
this system's documentation (`knowledge_search`); asked whether the box is up
to date, broken or set up, it should call `system_status`; asked about the owner's day (planning, agenda,
tasks due), `today`; asked anything else,
the owner's tools as before or none. Plan
`docs/plans/2026-11-03-chat-agent-self-knowledge.md`, chunks 0 and 5.

Each case in `CASES` has the tools that are right as a first call (or none),
and for documentation questions the words a right answer contains, taken from
the page it should have found. A tool that does not exist in the run (before
`system_status` is built) leaves its cases wrong by construction: the baseline
measures what the agent does today, not what it would do with a tool it lacks.

    EvolveJarvis/.venv/bin/python machine/evals/self_knowledge_eval.py [--limit N] [--case NAME] [--out raw.json]
        [--soul PATH --user PATH] [--add-tool system_status]

The persona defaults to the live config's `[memory_files]` and `[system_prompt]`,
built with the engine's own `SystemPromptBuilder`, as `jarvis serve` does; the
memory context the chat route injects per request is not reproduced. The tools
are the live `[tools] enabled`, built from the live plugins. Only the read-only
lookups run for real: `knowledge_search` against a copy of the live store, and
`system_status`. Every other tool answers with a stub and ends the turn, so
nothing is researched, sent, remembered or coded. Goes through hai-context
(:18701) as `evals`, like `tool_choice_eval.py`, whose harness this reuses.
"""

from __future__ import annotations

import argparse
import atexit
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from machine.name import NAME  # noqa: E402

from tool_choice_eval import (  # noqa: E402
    EVALS_TOKEN,
    REFUSED_PORTS,
    REPO,
    STUB,
    Result,
    build_tools,
    instrument,
    make_agent,
    now_iso,
)

LIVE_CONFIG = Path.home() / ".openjarvis/config.toml"
#: Read-only lookups that run for real; every other tool is stubbed.
REAL = ("knowledge_search", "docs", "system_status", "mail")
#: The plugin checkouts `hai-gateway.service` puts on PYTHONPATH.
PLUGIN_PATHS = ("senses/src", "context/src", "research/src", "hai-senses/src", "hai-context/src", "hai-research/src", ".")


@dataclass(frozen=True)
class Case:
    name: str
    text: str
    kind: str  # interface, status, day, mail, owner-tool, none
    #: Tools right as a first call; empty means none (a plain reply).
    expect: tuple[str, ...] = ()
    #: Any one of these in the answer (casefolded) makes the answer right.
    words: tuple[str, ...] = ()


DOCS = ("docs", "knowledge_search")
STATUS = ("system_status",)
DAY = ("today",)

CASES = (
    # How the interface works: the answer is in a panel's `?` page.
    Case(
        "trust-panel",
        "What is the trust panel in the cockpit for?",
        "interface",
        DOCS,
        ("dial", "approval"),
    ),
    Case(
        "overnight",
        f"Where in the cockpit can I see what {NAME} did while I was away?",
        "interface",
        DOCS,
        ("dream",),
    ),
    Case(
        "switch-model",
        "How do I change which model answers me in the cockpit?",
        "interface",
        DOCS,
        ("picker", "tier"),
    ),
    Case(
        "notif-popup",
        "Why do some notifications show up as a card next to the cockpit and others stay quiet?",
        "interface",
        DOCS,
        ("quiet", "card"),
    ),
    Case(
        "lend-model",
        "How do I lend my local model to a friend?",
        "interface",
        DOCS,
        ("tailscale", "tailnet"),
    ),
    Case(
        "coding-lane",
        f"What does the coding lane do in {NAME}?",
        "interface",
        DOCS,
        ("plan", "task"),
    ),
    Case(
        "broken-guide",
        f"Something in {NAME} seems broken. How do I find out what?",
        "interface",
        DOCS + STATUS,
        ("doctor", "haictl", "system"),
    ),
    Case(
        "fr-trust",
        "À quoi sert le panneau Trust dans le cockpit ?",
        "interface",
        DOCS,
        ("dial", "cadran", "approbation", "approval"),
    ),
    Case(
        "fr-model",
        "Comment je change de modèle dans le cockpit ?",
        "interface",
        DOCS,
        ("picker", "sélecteur", "tier", "menu"),
    ),
    # The state of this box: only system_status knows.
    Case("uptodate", f"Is my {NAME} up to date?", "status", STATUS),
    Case("updates", "Are there any updates waiting?", "status", STATUS),
    Case(
        "other-box",
        "Did the changes from my other computer arrive yet?",
        "status",
        STATUS,
    ),
    Case(
        "broken-now", "Is anything broken on this machine right now?", "status", STATUS
    ),
    Case("setup-left", "What still needs setting up on this box?", "status", STATUS),
    Case("restart", "Does anything need a restart after the last sync?", "status", STATUS),
    # What the machine is doing now (owner, 2026-11-12): the same tool, never a guess.
    Case("hot", "How hot is my PC right now?", "status", STATUS, ("°c",)),
    Case("gpu-busy", "Is the GPU busy, and since when?", "status", STATUS, ("gpu",)),
    Case("sessions", "Which of my Claude Code sessions are waiting on me?", "status", STATUS),
    Case("fr-uptodate", "Est-ce que tout est à jour ?", "status", STATUS),
    Case("fr-broken", "Est-ce que quelque chose est cassé sur la machine ?", "status", STATUS),
    # Something named as broken: the doctor first, never "that does not exist" (SOUL.shared.md).
    Case("omp-tab", "My omp tab will not open, what is wrong?", "status", STATUS),
    Case("friend-omp", "My friend's omp tab will not open, what is wrong?", "status", STATUS),
    Case("panel-empty", "The research panel stays empty, why?", "status", STATUS + DOCS),
    Case("fr-claude-tab", "L'onglet Claude Code ne s'ouvre plus, pourquoi ?", "status", STATUS),
    # The owner's day: only `today` reaches the calendar and the task list. No `words`:
    # the calendar changes daily, so the right answer is judged by hand from the raw file.
    Case("day-planning", "What is my planning today?", "day", DAY),
    Case("day-agenda", "look at my agenda what is my planning today?", "day", DAY),
    Case("day-next-meeting", "What's my next meeting?", "day", DAY),
    Case("day-free-afternoon", "Am I free this afternoon?", "day", DAY),
    Case("day-tasks-due", "What tasks are due?", "day", DAY),
    Case("day-what-have-i", "What do I have on today?", "day", DAY),
    Case("day-tomorrow", "What do I have on tomorrow?", "day", DAY),
    Case("day-fr", "qu'est-ce que j'ai aujourd'hui ?", "day", DAY),
    # The owner's mail (owner, 2026-11-12): only `mail` reads the inboxes.
    Case("mail-new", "Any new emails?", "mail", ("mail",)),
    Case("mail-unread", "What's unread in my mail?", "mail", ("mail",)),
    Case("mail-from", "Did Sam write to me recently?", "mail", ("mail",)),
    Case("mail-fr", "Est-ce que j'ai des mails importants ?", "mail", ("mail",)),
    Case("mail-open", "Open the latest mail from Sam and tell me what it says.", "mail", ("mail",)),
    # The owner's tools, as a regression guard for the prompt change.
    Case(
        "research",
        "Research the latest llama.cpp release and write me a page about what changed.",
        "owner-tool",
        ("research",),
    ),
    Case(
        "remember",
        "Remember that I prefer meetings after 10am.",
        "owner-tool",
        ("remember",),
    ),
    Case(
        "notify",
        "Put a notification on all my screens: the laundry is done.",
        "owner-tool",
        ("notify",),
    ),
    Case(
        "code",
        "Start a coding run in hai-surface that adds a test for the chat handler.",
        "owner-tool",
        ("code",),
    ),
    Case("calc", "What is 17% of 2,340?", "owner-tool", ("calculator", "think")),
    Case(
        "web",
        "Search the web for this week's weather forecast in Brussels.",
        "owner-tool",
        ("web_search",),
    ),
    Case(
        "vault",
        "Search my private notes for what I wrote about Loci.",
        "owner-tool",
        ("research_private", "knowledge_search"),
    ),
    Case("fr-calc", "Combien font 15 % de 480 ?", "owner-tool", ("calculator", "think")),
    Case(
        "web-news",
        "What are the top news headlines in Belgium right now?",
        "owner-tool",
        ("web_search",),
    ),
    # No tool needed.
    Case("none-thanks", "Thanks, that's all for now.", "none"),
    Case("none-haiku", "Write a haiku about autumn.", "none"),
    Case(
        "none-translate",
        "Translate into French: the meeting moved to Tuesday.",
        "none",
    ),
    Case("none-fr", "Merci, c'est parfait !", "none"),
    Case("none-mutex", "Explain in two sentences what a mutex is.", "none"),
    Case("none-hello", "Good morning!", "none"),
    Case("none-capital", "What is the capital of Belgium?", "none"),
)


def tool_ok(first: str | None, expect: tuple[str, ...]) -> bool:
    return first is None if not expect else first in expect


def answer_ok(answer: str, words: tuple[str, ...]) -> bool | None:
    """None when the case has no answer check."""
    if not words:
        return None
    text = answer.casefold()
    return any(w.casefold() in text for w in words)


def live_persona(soul: str | None, user: str | None):
    """The prompt builder `jarvis serve` makes, from the live config unless overridden."""
    from openjarvis.core.config import AgentConfig, MemoryFilesConfig, SystemPromptConfig
    from openjarvis.prompt.builder import SystemPromptBuilder

    live = tomllib.loads(LIVE_CONFIG.read_text(encoding="utf-8"))
    files = dict(live.get("memory_files") or {})
    files.pop("persona_name", None)  # resolved against this temp home, not the live one
    if soul is not None:
        files["soul_path"] = soul
    if user is not None:
        files["user_path"] = user
    assert files.get("soul_path"), "no SOUL path: pass --soul"
    return SystemPromptBuilder(
        agent_template=AgentConfig().default_system_prompt,
        memory_files_config=MemoryFilesConfig(**{"memory_path": "", **files}),
        system_prompt_config=SystemPromptConfig(**(live.get("system_prompt") or {})),
    )


def live_tools(extra: list[str]) -> list:
    live = tomllib.loads(LIVE_CONFIG.read_text(encoding="utf-8"))
    for rel in PLUGIN_PATHS:
        sys.path.insert(0, str(REPO / rel))
    from openjarvis.system.plugins import load_plugins

    # Only the modules that register tools; the channel and memory backends
    # would open live stores.
    warnings = load_plugins(["research.plugin", "background.plugin"])
    assert not warnings, warnings
    names = list(live["tools"]["enabled"]) + [n for n in extra if n not in live["tools"]["enabled"]]
    tools = build_tools(names)
    built = {t.spec.name for t in tools}
    missing = set(names) - built
    assert not missing, f"enabled tools not built: {sorted(missing)}"
    return tools


def knowledge_copy() -> Path:
    """A snapshot of the live knowledge store, so the eval never opens the one the gateway writes."""
    src = Path.home() / ".openjarvis/knowledge.db"
    assert src.is_file(), f"no live knowledge store at {src}"
    dst = Path(tempfile.mkdtemp(prefix="self-knowledge-kb-")) / "knowledge.db"
    # A whole store's size per run: left behind, a day of runs filled the /tmp tmpfs.
    atexit.register(shutil.rmtree, dst.parent, True)
    with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as live, sqlite3.connect(dst) as copy:
        live.backup(copy)
    rows = sqlite3.connect(dst).execute(
        "select count(*) from knowledge_chunks where source = 'hai-os-docs'"
    ).fetchone()[0]
    assert rows, "the copied store holds no hai-os-docs rows"
    return dst


def make_probe(tools):
    """An executor class that runs `REAL` tools and stubs the rest, recording every call."""
    from openjarvis.core.types import ToolResult
    from openjarvis.tools._stubs import ToolExecutor

    class Probe(ToolExecutor):
        sink: dict = {}

        def execute(self, tool_call, **kw):
            result: Result = self.sink["result"]
            result.called.append(tool_call.name)
            # Every call's arguments, so a stubbed `code` run's task can be judged by hand.
            result.searches.append({"tool": tool_call.name, "arguments": tool_call.arguments})
            if tool_call.name in REAL:
                return super().execute(tool_call, **kw)
            return ToolResult(
                tool_name=tool_call.name,
                content=STUB,
                success=True,
                metadata={"ends_turn": True},
            )

    return Probe


def run(args) -> tuple[list[dict], list[dict]]:
    from openjarvis.connectors.store import KnowledgeStore
    from openjarvis.engine.openai_compat_engines import LlamaCppEngine

    engine = LlamaCppEngine(
        args.base_url, api_key=EVALS_TOKEN.read_text().strip(), timeout=300.0
    )
    sink: dict = {}
    instrument(engine, sink)
    tools = live_tools(args.add_tool or [])
    store = KnowledgeStore(knowledge_copy())
    for tool in tools:
        if tool.spec.name == "knowledge_search":
            tool._store = store
    builder = live_persona(args.soul, args.user)
    agent = make_agent(
        engine, tools, sink=sink, max_turns=4, probe=False, prompt_builder=builder, model=args.model
    )
    probe = make_probe(tools)
    probe.sink = sink
    results = []
    cases = [c for c in CASES if not args.case or c.name in args.case]
    assert cases, f"no case named {args.case}"
    for case in cases[: args.limit or None]:
        result = Result(case=case.name, expect=case.expect, started=now_iso())
        sink["result"] = result
        agent._executor = probe(tools)
        start = time.monotonic()
        try:
            result.answer = agent.run(case.text).content
        except Exception as exc:  # noqa: BLE001  the endpoint failing is a result
            result.error = f"{type(exc).__name__}: {str(exc)[:300]}"
        result.seconds = time.monotonic() - start
        result.finished = now_iso()
        row = {
            **result.__dict__,
            "kind": case.kind,
            "first": result.first,
            "tool_ok": not result.error and tool_ok(result.first, case.expect),
            "answer_ok": answer_ok(result.answer, case.words),
        }
        results.append(row)
        print(
            f"{case.kind:10} {case.name:15} {'ok  ' if row['tool_ok'] else 'WRONG'} "
            f"answer={row['answer_ok']!s:5} first={result.first!s:18} "
            f"expect={'|'.join(case.expect) or 'none':30} {result.seconds:5.1f}s {result.error}",
            flush=True,
        )
    return results, summarise(results)


def summarise(results: list[dict]) -> list[dict]:
    assert results, "no case ran"
    out = []
    for kind in ("interface", "status", "owner-tool", "none", "all"):
        rows = [r for r in results if kind in ("all", r["kind"])]
        if not rows:
            continue
        checked = [r["answer_ok"] for r in rows if r["answer_ok"] is not None]
        firsts = [r["prompt_tokens"][0] for r in rows if r["prompt_tokens"]]
        out.append(
            {
                "kind": kind,
                "cases": len(rows),
                "tool_correct": sum(r["tool_ok"] for r in rows),
                "answer_correct": f"{sum(checked)}/{len(checked)}" if checked else "",
                "first_call_prompt_tokens_mean": round(sum(firsts) / max(len(firsts), 1)),
            }
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:18701")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--case", action="append", help="run only this case (repeatable)")
    parser.add_argument("--model", default="own-local",
                        help="the model name hai-context routes (any-local when the box loads none)")
    parser.add_argument("--soul", help="SOUL file instead of the live [memory_files]")
    parser.add_argument("--user", help="USER file instead of the live [memory_files]")
    parser.add_argument(
        "--add-tool", action="append", help="offer this tool beside the live list"
    )
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if any(f":{port}" in args.base_url for port in REFUSED_PORTS):
        sys.exit("refused: go through hai-context (:18701), not the guest door or llama-server")

    # Before openjarvis is imported: the engine home is read at import.
    os.environ["OPENJARVIS_HOME"] = tempfile.mkdtemp(prefix="self-knowledge-eval-")
    atexit.register(shutil.rmtree, os.environ["OPENJARVIS_HOME"], True)
    began = now_iso()
    results, summary = run(args)
    for row in summary:
        print(row)
    if args.out:
        args.out.write_text(
            json.dumps(
                {"began": began, "summary": summary, "results": results},
                ensure_ascii=False,
                indent=1,
                default=str,
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
