# Loading tools on demand, and where external connectors come from

Status: chunks 1 and 2 agreed on 2026-10-31, reshaped below under "Agreed
2026-10-31"; the connector choice (chunks 3 and 4) is still open. Nothing here is
built. Written 2026-10-26 after D.98, when the owner asked whether the agent
sees a short tool list with details on demand, and how Composio or Ingram
Cloud would fit once MCP servers are added.

## The problem

Every chat turn, the engine sends the local model the full definition of every
enabled tool: name, description and complete parameter schema. Measured on
omarchy, 2026-10-26, in the request hai-context recorded: 10 tools, about
6,800 characters (roughly 1,700 tokens), next to a 13,800-character system
prompt that never mentions the tools. The engine has no way to send a tool's
name alone and its schema later.

That is affordable at 10 tools. A single MCP server commonly brings 20 to 50,
and their definitions are sent on every turn whether the turn needs them or
not. A small local model pays twice: a longer prompt to read, and more tools
to choose between, which makes it pick worse.

A separate, smaller problem showed up while measuring: the model does not
reliably call a tool it has. Asked "how does a knowledge deletion cross between
the two boxes?", it answered from nothing ("decision 4") without calling
`knowledge_search`; asked to "use the knowledge_search tool", it searched and
answered correctly. Deferred loading does not fix that; it is a matter of
what the prompt tells the model about when to look things up.

## The proposed shape

The pattern is the one Claude Code uses for its own deferred tools, and the
one Composio's Tool Router is built on.

- **Core tools are sent in full**, as today: the few the model needs on most
  turns (think, remember, knowledge_search, research, notify).
- **Every other tool is sent as its name and one line**, with no schema. This
  could be a short block in the system prompt, or the description of the
  search tool below.
- **One `tool_search` tool** takes a query, returns the matching tools'
  descriptions, and marks them loaded for this conversation. From the next
  model call on, their full definitions are sent and they can be called.

The cost is one extra round trip, only on a turn that needs a tool that was
not loaded. The approval gate does not change: a loaded tool is executed by
the same executor and gated exactly as a core tool is.

Seam found, to build on: in the function-calling loop the tool definitions are
computed once, before the turn loop
(`EvolveJarvis/src/openjarvis/agents/orchestrator.py`, `openai_tools =
self._executor.get_openai_tools()` around line 361). Deferred loading needs
that list recomputed on each turn. To check before building: whether any other
agent class or the channel path builds its tool list the same way.

## Where the external tools come from

The connector choice matters more than the loading mechanism, because two of
the three candidates already do the discovery themselves.

### Composio

Composio's Tool Router hands the agent a handful of meta tools rather than the
app tools themselves: `COMPOSIO_SEARCH_TOOLS` finds the relevant tools and
returns their schemas, `COMPOSIO_MANAGE_CONNECTIONS` gives a link to connect an
account, and `COMPOSIO_MULTI_EXECUTE_TOOL` runs them (docs.composio.dev,
"How your agent uses a toolkit"). That is deferred loading already done: the
local model would see about four tools, whatever the number of apps behind them.

Against it: the owner's OAuth tokens for every connected app live on
Composio's servers. The HAI OS blueprint rejected Composio on exactly that
ground in August 2026 (`docs/hai-os-blueprint.html`, "credentials on someone
else's server"). And HAI OS's approval gate would see one tool,
`COMPOSIO_MULTI_EXECUTE_TOOL`, for every action. To gate "send an email"
differently from "read the calendar", the gate would have to look inside its
arguments at the real tool name. To check: where Composio hosts the tokens
and runs the calls (region), and what the free tier allows.

### Ingram Cloud

Ingram Cloud is built the other way round: it always runs the model itself
("Ingram Cloud always runs the model; the model only ever asks for a tool",
`cloud.ingram.tech/docs/tool-execution`). Its MCP servers, its curated catalog
(Stripe, GitHub, Notion…) with OAuth handled in its own token vault, and its
per-tool approval policies all serve its own agents, called smiths. It does
not hand its catalog tools to an outside agent one by one.

What HAI OS could connect to is an Ingram Cloud agent deployed as an MCP
server (`cloud.ingram.tech/docs/deployments`, "MCP server"). That server
exposes exactly one tool, `ask`: send a message, get the smith's reply. The
smith keeps its own memory and history and calls its own tools in the cloud.
For the local model this is one tool, so no deferred loading is needed for it.

What that would mean:

- **Every external action becomes a cloud model run.** It is billed from the
  Ingram Cloud balance, and the request text leaves the machine without passing
  through hai-context's fence, ledger and egress record. HAI OS would have to
  treat `ask` as an egress of its own: approval, budget and taint on the reply.
- **Approvals can land with HAI OS.** A run that pauses on an approval-gated
  tool answers the `ask` call with `input_required` and the approval reference
  (`cloud.ingram.tech/docs/deployments`, "Approvals in-band"); the caller
  accepts or declines it with a second call. So HAI OS could be the only
  approver, if its gate shows that pending approval instead of approving the
  `ask` call blind. Without that, the owner is asked twice.
- **The tokens live with Ingram Cloud, in the EU** ("Agent state is hosted in
  the EU"). That is the same objection as Composio, softened by the region and
  by the owner's own access to the company that runs it.
- **Everything a run touches is kept, readable, with no end date.** Read in
  its code on 2026-10-27: messages, reasoning, and every tool call's arguments
  and output (an email fetched through a connector, say) are stored as
  plaintext in its database; only credentials are encrypted. Nothing expires
  until the whole project is deleted, plus 60 days. Ingram staff can read it
  with an operator token or database access, and the tenant sees no trace of
  that read. So anything HAI OS sends through it would leave HAI OS's own
  fence for good.
- **It cannot reach the machine's own tools.** Ingram Cloud refuses an MCP
  server on a private or loopback address, so the vault, ActivityWatch or the
  memoryfield cannot be added to the smith; they stay on HAI OS's side.
- Its connectors are its own, not Composio's: Ingram Cloud brokers OAuth with
  its own client (or the tenant's) and keeps the tokens in its own vault
  (`cloud.ingram.tech/docs/tools`, "Auth"). The docs never mention Composio;
  the backend was not checked.
- It would make HAI OS a real user of an Ingram Cloud MCP deployment, which
  could be worth something as a showcase. That is the owner's call, not a
  technical one.

### open-connector (the blueprint's default)

The blueprint picked open-connector: a self-hosted gateway, Apache-2.0, that
holds the credentials for over a thousand services and exposes an allow-listed
set of actions through one MCP endpoint (`docs/hai-os-blueprint.html`). The
tokens stay on the owner's machine. To check: whether it exposes each action
as its own MCP tool (then deferred loading is needed) or a search-and-execute
pair like Composio's.

## Suggested by Claude

- Choose the connector first. With Composio or Ingram Cloud, the provider does
  the discovery, and the engine's own deferred loading could wait until
  enough local MCP servers are mounted directly to need it.
- With open-connector, or several local MCP servers mounted directly, build
  deferred loading in the engine before mounting them.
- Whatever the connector, the approval gate must see the real action, not the
  wrapper's name. That holds for `COMPOSIO_MULTI_EXECUTE_TOOL` and for
  Ingram Cloud's `ask` alike, and it is the part most likely to be skipped.

## Chunks, once a connector is chosen

1. **Recompute tools each turn.** `orchestrator.py`'s function-calling loop,
   and every other place the engine builds a tool list once per run. Done when
   a test shows a tool added to the agent mid-run is offered on the next model
   call.
2. **`tool_search` and the deferred list.** An engine tool, plus a
   `[tools] deferred` setting naming the tools sent by name only. Done when a
   live chat through the gateway, asked for something only a deferred tool can
   do, calls `tool_search`, then the tool, and hai-context's recorded request
   shows the deferred tool's schema absent on the first call and present on the
   next.
3. **The connector,** mounted through `[tools.mcp]` with its allow-list in
   `engine_config.py`'s `keys()` table so the other box gets it. Done when one
   real action runs from chat and the approval card names the real action.
4. **The gate sees through wrappers** (only if the connector is Composio or
   Ingram Cloud). Done when a test shows an `ask` or `MULTI_EXECUTE` call that
   carries a sending action raises the same card as a direct send.

## Agreed 2026-10-31: chunks 1 and 2, before any connector

Why now: chunk 9i of `2026-10-30-sharing-inference.md` gave NGO staff eleven
Google tools, so a staff chat offers about 22 tools to Nemotron 3 Nano 4B,
and this box's own engine grows the same way. The owner asked that the
model not drown in tools, agreed to offering a tool only while its account
is connected and to measuring tool choice, and added two conditions: the
model must still know what else it can do (a keyword list alone is not
enough), and the work stays in the engine, shared by this box and the staff
app, not custom code for one of them.

What changes from the shape above:

- **Connected only.** A tool whose account is not connected is neither sent
  nor listed. The tools already know: each Google tool holds its connector,
  and `is_connected()` reads the granted scopes (EvolveJarvis e278dba4).
  Seam: `BaseTool` gains `available() -> bool`, default `True`, and
  `ToolExecutor.get_openai_tools` (with the executor's tool listing and
  `build_tool_descriptions`) leaves out a tool that answers `False`. Not at
  build time: `jarvis serve` and `SystemBuilder` build the tool list once at
  startup, so a tool dropped there would never come back after the user
  connects the account (found building chunk 2, 2026-10-31). In the executor
  it is checked on every model call, so connecting an account takes effect on
  the next one.
- **Pre-loading by plain code, with the same scorer as `tool_search`.**
  Before each run the engine scores every deferred tool's name and
  description against the user's message and the last few turns, and sends
  the best matches in full from the first call. A message saying "calendar
  today" gets the calendar tools with no round trip, as the owner asked, but
  from the tools' own descriptions rather than a hand-kept keyword list, so
  a new tool needs no new keywords. The scorer is the engine's existing BM25
  (`tools/storage/bm25.py`, in memory, Rust), not a new one.
- **Awareness.** Every deferred tool not pre-loaded is still listed by name
  and one line, built by `tools/_stubs.py` `build_tool_descriptions` (the
  engine's one place that describes tools in text), and `tool_search` loads
  any of them. A phrasing the scorer misses ("am I free Thursday?") still
  reaches the calendar through the list.
- **Settings, not constants.** `[tools] core` (sent in full every turn) and
  `[tools] preload` (how many deferred tools the scorer may pre-load, default
  4). Reshaped 2026-10-31 against the code, so each setting has one meaning:
  an empty `core`, the engine default, means no deferral and today's full
  list; `preload = 0` keeps deferral but pre-loads nothing, so only
  `tool_search` loads. The off switch for chunk 4 is an empty `core`.
  `machine/install/engine_config.py` `keys()` sets this box's `core` to its
  enabled tools, so nothing here is deferred today and a tool enabled later
  (a Google tool, an MCP server's) is deferred by default. The staff app's
  guest config in `frontend/src-tauri/src/lib.rs`, beside `GUEST_TOOLS`, sets
  `core` to the tools that need no account (think, calculator, web_search,
  pages_search, pages_read).
- **Where it sits (read 2026-10-31).** Both the staff app and this box serve
  chats through the orchestrator agent (`server.agent` default), whose
  executor is built in `agents/_stubs.py` and is shared by every request,
  one run at a time under the agent's lock. So the executor holds the
  deferral: it builds `tool_search` itself when `core` is set and puts it
  among its tools, so a `tool_search` call and a loaded tool go through the
  same `execute` and approval gate as a core tool. `tool_search` is offered
  only while some deferred tool is available, and its description carries
  the one-line list. The four loops pass their messages to
  `get_openai_tools`, which pre-loads from the last few user messages; the
  set `tool_search` loaded is dropped when that query changes, that is at
  the next request. A deferred tool the model calls by name without loading
  it still runs, through the same gate. The orchestrator's structured
  (text) mode and the agents that build no OpenAI list keep today's
  behaviour.

Chunks (9j in the sharing plan), each verified before the next:

1. **Connected only.** `tools/_stubs.py` (`available`, the filter in
   `ToolExecutor` and `build_tool_descriptions`), `tools/_google.py` and the
   Gmail tools (`gmail_read.py`, `gmail_move.py`, `gmail_draft.py`;
   `available` returns the connector's `is_connected()`). Done when a test
   gives an executor every staff tool under a Gmail-only token and its OpenAI
   list holds the Gmail tools and none of Drive, Calendar or Contacts, the
   same executor offers Drive after the token gains the Drive scope, and a
   mutation (`available` always true) fails it. Done in EvolveJarvis 9c9f27b5
   (6 tests; `available` forced true fails 5, the executor filter removed fails
   4; gate 10056 passed with the known failure). Gmail's three tool modules
   share `_GmailAccountTool`. Left out: `agents/deep_research.py` and the
   learning teacher agent build their own OpenAI lists outside the executor;
   neither is a staff chat path.
2. **Recompute per turn**, as chunk 1 above: `agents/orchestrator.py:361`,
   `operative.py:119`, `monitor_operative.py:244`, `native_openhands.py:308`
   read the list on each model call. Done in EvolveJarvis 302690bb (4 tests,
   mutation caught, gate 10050 passed with the known failure).
3. **`tool_search`, the deferred list and the pre-load.** A new
   `tools/tool_search.py`, the scorer wrapper reusing `BM25Memory`, the two
   settings in `core/config.py`, `engine_config.py` and `lib.rs`. Done when
   unit tests cover a pre-loaded match, a miss found through `tool_search`,
   an empty `core` sending today's list unchanged, and `preload = 0`
   pre-loading nothing, and a live chat on this
   box shows in hai-context's recorded request a deferred tool's schema absent
   on the first call and present after `tool_search`.
   Done in EvolveJarvis 054f3fb4 (engine: `tools/tool_search.py`, executor
   `core`/`preload`, `build_tool_descriptions(brief=)`, 14 tests, nine
   mutations each caught, gate 10071 passed with the known failure) and
   0393f040 (guest config `core` and `preload`, `cargo test --lib` 76, the
   core upsert removed fails it); hai-os `tool_loading` key in
   `engine_config.py` and `install.sh` (a fresh install missing `core` fails
   `test_install.py`). The scorer is the Rust `BM25Memory` used directly: the
   Python wrapper's MEMORY_RETRIEVE event is recorded by the trace collector
   as a memory retrieval of the run. Live, 2026-10-31, as `evals` through
   hai-context with core = think, Calculator deferred and preload 0:
   exchange 6918 offered `think, tool_search` (Calculator listed in its
   description), the model called `tool_search` then `calculator`, and
   6919 offered `think, calculator, tool_search`; answer 47104101, correct.
   Found live: from the second call, hai-context's schema compaction (B2,
   `hai_context/toolschemas.py`) cuts an already-called tool to its first
   description line with no parameters, so `tool_search`'s list of loadable
   tools is gone after its first use. Chunk 4 measures whether a second
   search suffers; the fix, if needed, is exempting `tool_search` there.
   Offline probe with the real staff tools: "what's on my calendar today"
   pre-loads the four calendar tools, "any new emails?" ranks Gmail search
   first, "am I free Thursday afternoon?" pre-loads nothing (the list carries it).
4. **Eval on hai-local** (`machine/evals/tool_choice_eval.py`, beside
   `long_input_eval.py`): about 30 staff requests, half naming their service
   ("what's on my calendar today") and half implicit ("am I free Thursday
   afternoon?", "what's the accountant's number?"), plus requests that need no tool.
   Scored by plain code: the first tool called, or none, against the
   expected one. Run under three tool sets: all 22, connected only (Gmail
   alone, then all Google), and connected plus deferred with pre-load.
   Done when the table is in this plan with the prompt size of each set. If
   deferred with pre-load picks worse than connected only, it ships off
   (an empty `core`, no deferral) and the table says why.
   **Done 2026-10-31: deferral ships off.** hai-os `machine/evals/tool_choice_eval.py`,
   37 single-turn cases (16 naming their service, 9 implicit, 6 French, 6
   needing no tool) and 3 multi-step ones for a second `tool_search`, run as
   `evals` through hai-context on this box (Nemotron 3 Nano 4B Q4_K_XL,
   Vulkan llama-server :18703). Every non-search tool is stubbed, so no call
   reaches Google. The first run found `web_search` missing from every chat
   (the registry bug fixed in EvolveJarvis cb756f47); the rerun has it.

   | Set | Tools in full | Correct, first run | Correct, rerun | First-call prompt tokens (rerun) | Wall (rerun) |
   |---|---|---|---|---|---|
   | a. all 22 staff tools | 22 | 29/37 | not rerun (same list as c) | 3390 (first run) | |
   | b. Gmail connected only | 10 | 17/37 | 20/37 | 1669 | 71 s |
   | c. all Google connected | 23 | 29/37 | 29/37 | 3495 | 64 s |
   | d. c deferred, core 5, preload 4 | 5 to 9 | 20/37 | 22/37 | 1551 (1271 to 1965) | 95 s |

   By kind in the rerun, c against d: named 15/16 against 12/16, implicit
   5/9 against 2/9, French 3/6 against 2/6, no tool 6/6 for both. The 4B
   model never called `tool_search`, in any case of either run: a request
   the pre-load missed went to a wrong tool or none, and the one-line list
   in `tool_search`'s description did not bring it back. It never searched
   twice either (3 of 3 multi-step requests), and hai-context's B2 schema
   compaction strips `tool_search` to one line with no parameters from the
   second call on (exchanges 7100 to 7103, 7107 to 7109, 7113 to 7115:
   1662 to 183 characters), so a second search would have been blind. The
   prompt saving (about 1900 tokens a call) does not pay for 7 lost picks.
   Reverted in EvolveJarvis 76162241 (the staff app sets no `core`; its
   test asserts the key is absent) and hai-os a9153a0 (no `tool_loading`
   key). The mechanism stays in the engine, off by default; connected-only
   (chunk 1) and per-call recompute (chunk 2) stay on. DECISIONS.md D.101.
   Follow-up idea, not built: in set b the model rarely tells the user an
   account is not connected; it reaches for a Gmail tool or answers without
   one.

Not in scope: merging tools into fewer, wider ones. Weighed on 2026-10-31
and left until the eval shows picks degrade with the shape above.
