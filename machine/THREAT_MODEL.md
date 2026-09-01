# HAI OS — threat model

Read against EvolveJarvis (private engine fork) worktree `~/Documents/GitHub/.wt/evolve`
at `5c25bbf` (2026-09-01). Code pointers below cite `.wt/evolve/<path>:<line>` — that
directory is a git worktree of the fork on branch `evolve`, so a reader with the fork
checked out at that commit can follow every citation directly.

## What this defends against

HAI OS runs one owner's agents against channels (Discord, WhatsApp, …) and tools
(shell, code interpreters, file writes, MCP servers) on the owner's own machine. The
threats in scope are the ones that follow from that shape:

- **A message from someone who is not the owner** carrying an instruction the agent
  executes as if the owner had typed it (prompt injection via a channel message, a
  fetched web page, a tool result).
- **A tool result or connector sync bringing untrusted bytes into the same lane** the
  owner's own conversation runs in, and that lane later acting on them without the
  owner having seen them.
- **An unattended background tick** (a scheduled agent, a queued channel reply) using
  the same privileged sinks a live, owner-supervised session can use, with nobody
  present to catch a bad call.
- **An MCP server the owner approved once** growing new tools after that approval and
  those tools becoming reachable without a fresh grant.
- **A stranger on a channel reaching a code-execution sink** (`code_interpreter`,
  `repl`, `apply_patch`, a shell) at all, approved or not.

## What this does not defend against

- **The owner's own compromised machine.** Everything here runs as one OS user with
  one set of file permissions; there is no sandboxing between HAI OS and the rest of
  the box, and no defense against a kernel-level or root-level attacker.
- **A supply-chain compromise of a dependency or MCP server binary itself.** The MCP
  allow-list (#3) controls which *names* are callable, not whether the server behind
  an approved name has been tampered with — that trust is placed once, at approval
  time, in the operator who picked the server.
- **Model-level manipulation that stays inside the taint/trust boundary.** A prompt
  injection that convinces the model to do something with tools it is already
  entitled to use (no gated sink, no taint mismatch) is not caught by anything below;
  the injection scanner (`stamp_external`) flags and logs known patterns but never
  blocks on its own — it is a signal for the approval prompt and the audit trail, not
  a gate (`.wt/evolve/src/openjarvis/security/taint.py:186-223`).
- **Confidentiality between the owner's own trusted contacts.** `trusted` and `owner`
  are both full-privilege tiers here (`resolve_trust`,
  `.wt/evolve/src/openjarvis/security/trust.py:70-74`); nothing separates what a
  trusted contact can trigger from what the owner can.
- **Availability/DoS.** Rate limiting exists upstream (`SecurityConfig.rate_limit_*`,
  `.wt/evolve/src/openjarvis/core/config.py:1454-1455`) but nothing in patches #2-#5
  adds resilience against a flood of approval requests or tool calls; a determined
  unknown sender can still make the owner's approval queue noisy.

## Capability matrix, per trust tier

Tier is resolved once, at message entry, from `[channel.identity]`
(`resolve_trust`, `.wt/evolve/src/openjarvis/security/trust.py:61-74`) and never
recomputed downstream — a later owner message in the same lane clears a prior
stranger's tier (verified by
`tests/security/test_hai_invariants.py::TestStrangerNeverComputes::test_an_owner_message_clears_the_previous_stranger`).
With `channel.identity.enabled = False` (the default,
`.wt/evolve/src/openjarvis/core/config.py:1389`) no tier is ever resolved and every
row below collapses to upstream (no gating at all).

| Sink class | owner | trusted | unknown |
|---|---|---|---|
| Read-only tools (search, memory read, `think`) | allow | allow | allow |
| `EXTERNAL_SINKS` — `channel_send`, `shell_exec`, `file_write`, `git_tool` | allow (no taint on owner-authored content) | allow | needs approval if the *content* driving the call carries `EXTERNAL` taint (e.g. relaying a fetched page); the sender being `unknown` also stamps the message itself `EXTERNAL`, so in practice every call in this lane needs approval |
| `UNTRUSTED_SINKS` — `code_interpreter`, `code_interpreter_docker`, `repl`, `apply_patch`, `docker_shell_exec` | allow | allow | closed outright unless approved — widened into the gated set on top of `EXTERNAL_SINKS` (`ToolExecutor.execute`, `.wt/evolve/src/openjarvis/tools/_stubs.py:355-357`) |
| Persona memory (`MEMORY.md`) in the system prompt | included | included | dropped for the turn (`apply_private_session`, `.wt/evolve/src/openjarvis/security/trust.py:123-132`) |
| MCP tools outside the agent's `mcp_tools` grant | n/a — grant is per-agent, not per-tier | n/a | n/a — see MCP allow-list below; this axis is orthogonal to trust tier |

Notes:
- Tier only ever *widens* what needs an approval; it never grants a capability
  upstream didn't already have. An `owner` or `trusted` message that carries no
  taint runs exactly as it would with `channel.identity` off.
- Even with a confirm callback wired and an approver answering, a stranger's call to
  an `UNTRUSTED_SINKS` tool still requires that explicit approval — there is no path
  where `unknown` reaches `code_interpreter` silently
  (`TestStrangerNeverComputes::test_an_approval_is_the_only_way_in`).
- `enforce_tool_confirmation` and `taint_tracking` are independent flags
  (`.wt/evolve/src/openjarvis/core/config.py:1447,1450`); the matrix above assumes
  both on, which is the combination the invariant suite exercises. With
  `taint_tracking` off, taint-based gating in the table's second and third rows does
  not apply — only `ToolSpec.requires_confirmation` on the tool itself still gates.

## Where the trust boundary sits

Two boundaries, at two different points in the pipeline, doing different jobs:

**1. Taint at ingest — data is labelled the moment it enters the process, never
re-derived.** Every entry point that brings content in from outside the owner's own
keystrokes stamps it `EXTERNAL` and runs the injection scanner once, there, via the
single `stamp_external` helper
(`.wt/evolve/src/openjarvis/security/taint.py:171-223`):

- A channel message: `system/core.py`'s `_on_channel_message`
  (`.wt/evolve/src/openjarvis/system/core.py:246-257`), the server's
  `ChannelBridge.handle_incoming` (`.wt/evolve/src/openjarvis/server/channel_bridge.py:159-165`),
  and `ChannelAgent`'s own handler
  (`.wt/evolve/src/openjarvis/agents/channel_agent.py:140-146`) — three call sites
  because a channel message can enter through any of three wiring paths (the
  system's own bus, the HTTP server's bridge, a managed `ChannelAgent`), and each
  needs the stamp applied before the content reaches a tool.
- A connector sync (RSS, etc.): `IngestionPipeline(taint_external=True)`
  (`.wt/evolve/src/openjarvis/connectors/pipeline.py:194-199`), wired from the
  connectors router by the `taint_tracking` flag
  (`.wt/evolve/src/openjarvis/server/connectors_router.py:379`).
- A non-local tool result (web/browser/MCP) inside the executor: stamped once the
  result comes back, keyed off `tool.is_local` — false for every `MCPToolAdapter`
  (`.wt/evolve/src/openjarvis/tools/mcp_adapter.py:29`) — so MCP output is always
  external (`ToolExecutor.execute`, `.wt/evolve/src/openjarvis/tools/_stubs.py:463-473`).
- A scheduled tick's queued message: the taint labels ride along in the
  `agent_messages.taint` column (`.wt/evolve/src/openjarvis/agents/manager.py:134-135`,
  write at `:592-606`, read at `:712-731`) so a tick started later still carries the
  taint the bridge stamped at the moment the message actually arrived.

The running label lives on the `ToolExecutor` itself as a per-lane set
(`self._taint`, `reset_taint`/`add_taint`,
`.wt/evolve/src/openjarvis/tools/_stubs.py:220-241`) — one lane, one running taint,
seeded at message entry and only ever widened within a turn, never narrowed. It is
checked, and the gated-sink list built, inside `ToolExecutor.execute` itself
(`.wt/evolve/src/openjarvis/tools/_stubs.py:343-383`) — there is exactly one place in
the codebase that decides whether a call proceeds past the taint check.

**2. Approval at the tool boundary — the gate a taint or trust violation escalates
into, not a separate mechanism.** `ApprovalGate.confirm`
(`.wt/evolve/src/openjarvis/security/approval_gate.py:77-121`) is a blocking
`confirm_callback`: it parks the call as a `PendingAction` on the `ApprovalStore`,
polls until `/v1/approvals` resolves it
(`.wt/evolve/src/openjarvis/server/approval_routes.py:59-71`) or the timeout expires,
and **timeout is a denial** — `store.update_status(action.id, STATUS_EXPIRED)` then
`return False`
(`.wt/evolve/src/openjarvis/security/approval_gate.py:117-121`), so an unattended
agent can never simply outwait the owner. `make_confirm_callback`
(`.wt/evolve/src/openjarvis/security/approval_gate.py:124-137`) is the single
constructor for this callback, and it is wired at every path that can run a tool,
not just the interactive CLI: `cli/ask.py:409-411`, `cli/agent_cmd.py:840-842`,
`server/agent_manager_routes.py:486-488` (the streaming HTTP path), and —
load-bearing for the background lane — `AgentExecutor._execute_agent_tick`
(`.wt/evolve/src/openjarvis/agents/executor.py:422-435`): a scheduled tick with no
caller-supplied `confirm_callback` gets the real `ApprovalGate` when
`enforce_tool_confirmation` is on, not upstream's silent "no callback means the tool
just runs" default. Inside `ToolExecutor.execute`, the gate is reached from two
independent triggers that both build the identical prompt string so one
`ApprovalGate` instance serves both: a taint violation on a gated sink
(`.wt/evolve/src/openjarvis/tools/_stubs.py:358-383`) and a tool's own
`ToolSpec.requires_confirmation=True` (`.wt/evolve/src/openjarvis/tools/_stubs.py:386-403`,
set on `code_interpreter`/`code_interpreter_docker`/`repl`/`file_write`/`apply_patch`/
`docker_shell_exec`/`channel_tools` per the patch #2 ledger row). Everything the
`ApprovalGate` decides is heard by the `AuditLogger`, which subscribes to
`TOOL_CALL_START`/`END` and `APPROVAL_REQUESTED`/`RESOLVED`
(`.wt/evolve/src/openjarvis/security/audit.py:21-26,70-74`) — the approval trail and
the tool-call trail are the same audit stream, not two logs to reconcile.

**MCP allow-list is a third, narrower boundary** on top of both: `config["mcp_tools"]`
as a list is a fixed set resolved once
(`.wt/evolve/src/openjarvis/agents/tool_resolver.py:448-473`) — a tool the server
adds after the grant was written is filtered out at resolution and never reaches the
`ToolExecutor` at all, so it is unreachable regardless of taint or trust
(`TestMcpGrantIsAFixedSet::test_a_tool_registered_after_the_grant_stays_out`). The
grant binds to the SHA-256 of the normalised server set
(`mcp_servers_digest`, `.wt/evolve/src/openjarvis/agents/tool_resolver.py:65-80`); a
changed server config makes the stored grant stale (`_mcp_grant_is_fresh`,
`.wt/evolve/src/openjarvis/agents/tool_resolver.py:88-100`) and every MCP tool drops
out until the grant is cleared and re-approved
(`TestMcpGrantIsAFixedSet::test_a_changed_server_set_makes_the_grant_stale`).

**All four flags default off or upstream-preserving** — `enforce_tool_confirmation`
defaults `True` but was already the upstream default before this fork (row is a real
enforcement of an existing upstream flag, not a new one);
`taint_tracking` (`.wt/evolve/src/openjarvis/core/config.py:1450`) and
`channel.identity.enabled` (`.wt/evolve/src/openjarvis/core/config.py:1389`) default
`False`; the MCP allow-list only activates when `mcp_tools` is configured as a list
(absent/`True` = upstream "every discovered tool"). `TestFlagsOffIsUpstream` in the
invariant suite exercises every row above with the flags off and asserts the upstream
behavior (nothing gated, nothing dropped, no callback wired).

## Matrix hub — crown jewel, not built this week

Not implemented yet, but the shape it will take makes it the single highest-value
target in HAI OS once it exists, and the boundary above needs to already account for
it: a Matrix homeserver bridging the owner's other messengers (WhatsApp, Discord,
Signal, …) puts **every plaintext conversation across every bridged network into one
database** on the owner's machine. Today, compromising HAI OS means compromising
whatever one channel's own bridge exposes; a Matrix hub collapses that into one
target whose breach is a breach of everything. Two consequences for the design
already committed here, ahead of the hub landing:

- **Third-party bridge processes are themselves untrusted input sources**, no
  different in kind from an MCP server — a bridge relays bytes it did not originate
  and cannot itself vouch for, so every message crossing it must be stamped
  `EXTERNAL` at the same `stamp_external` ingest point channels use today, not
  treated as same-process/trusted because it arrived over a local bridge socket.
- **The hub's own database becomes the single highest-value file on the box.** None
  of patches #2-#5 protect data at rest — they gate what a *tool* may do with tainted
  content and who may drive a *sink*, not who may read the hub's SQLite/Postgres file
  directly off disk. That is out of scope for the taint/approval boundary as built
  and needs its own control (encryption at rest, file permissions) before the hub
  ships.

## Sources read

- `~/Documents/GitHub/.wt/evolve` @ `5c25bbf` (2026-09-01), read-only:
  `security/{taint,trust,approval_gate,audit}.py`, `tools/_stubs.py`
  (`ToolExecutor`), `agents/tool_resolver.py`, `agents/{executor,manager,
  channel_agent}.py`, `system/core.py`, `server/{channel_bridge,connectors_router,
  agent_manager_routes,approval_routes}.py`, `connectors/pipeline.py`,
  `cli/{ask,agent_cmd}.py`, `core/config.py`, `prompt/builder.py`,
  `tools/mcp_adapter.py`, `tests/security/test_hai_invariants.py` (the contract
  statement this document narrates).
- `~/Documents/GitHub/.wt/evolve/PATCHES.md` — patch ledger rows #2-#5, landed
  status and file list, as the index into the above.
