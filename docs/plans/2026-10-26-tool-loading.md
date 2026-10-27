# Loading tools on demand, and where external connectors come from

Status: proposed, not agreed. Nothing here is built. Written 2026-10-26 after
D.98, when the owner asked whether the agent sees a short tool list with
details on demand, and how Composio or Ingram Cloud would fit once MCP
servers are added.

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
