# Spec 1 — replacement for the "Open before building" paragraph

Read-only against the EvolveJarvis worktree at `531f5418` (`~/Documents/GitHub/.wt/evolve`).
Paste the block below over the current `**Open before building:** …` sentence in
Spec 1 of `HAI OS Fabric Specs.md`; the "Sources read" list is for the review, not
for the spec.

---

**Settled before building (read at `531f5418`).** The chat path is **OpenAI-compatible SSE over
`POST /v1/chat/completions`** (`server/routes.py:158`), `media_type="text/event-stream"` with
`Cache-Control: no-cache` (`routes.py:775-779`), and it has **three mutually exclusive branches**
picked per request (`routes.py:286-321`): client-supplied `tools` → `_handle_stream_tools`
(`routes.py:782`), a tool-bearing server agent → `_handle_agent_stream` (`routes.py:674`), otherwise
direct engine tokens → `_handle_stream` (`routes.py:912`). All three frame **unnamed `data:` lines
only** — `{id:"chatcmpl-<hex12>", object:"chat.completion.chunk", model, created,
choices:[{index, delta:{role|content|tool_calls}, finish_reason}]}` (`server/models.py:82-101`),
a leading `role:"assistant"` chunk, then a finish chunk whose dict is widened *after* serialisation
with keys the pydantic model does not declare — `usage` on the agent branch (`routes.py:760-763`),
`telemetry.engine` plus `complexity` on the engine branches (`routes.py:1086-1096`,
`routes.py:887-894`) — then `data: [DONE]`
(`routes.py:773`, `routes.py:903`, `routes.py:1097`) — so **there are no named `event:` frames on
`/v1/chat/completions` at all**. The named-event bridge the mapping table assumed
(`server/stream_bridge.py:29-35`, `_format_named_event` at `stream_bridge.py:111-119`, emitting
`event: agent_turn_start|inference_start|inference_end|tool_call_start|tool_call_end` plus
`tool_results`) is **dead code**: `create_agent_stream` (`stream_bridge.py:315`) has no caller
anywhere in `src/`, only the test `tests/server/test_stream_bridge.py:17`. The only route that does
emit named SSE frames is the managed-agent chat, `POST /v1/agents/{agent_id}/messages`
(`api_routes.py:64` prefix + `agent_manager_routes.py:1981` → `_stream_managed_agent`,
`agent_manager_routes.py:846`, called at `:2083`), which interleaves `event: tool_call_start` /
`event: tool_call_end` (`agent_manager_routes.py:1136`, `:1177`, `:1433`, `:1506`) with the same
unnamed chunk shape (`agent_manager_routes.py:804-820`). **Consequence for the adapter:** the surface
gateway takes text from the unnamed `delta.content` chunks of whichever branch answers and takes
tool/lifecycle state from the WebSocket bus (`/v1/agents/events`, `ws_bridge.py:66`) — it must not
expect the two to arrive on one socket, and it must treat `/v1/agents/{id}/messages` as a *second*,
differently-shaped chat source rather than a variant of the first.

**`threadId` / `runId` cannot be read off the wire; the adapter mints them.** The request model has
no session, thread or conversation field (`models.py:24-30`), and the bus payloads carry no run
identifier: `AGENT_TICK_START` is `{agent_id, agent_name}` (`agents/executor.py:144-150`),
`AGENT_TICK_END` `{agent_id, duration, status}` (`agents/executor.py:777-783`), `AGENT_TICK_ERROR`
`{agent_id, error, error_type, duration}` (`agents/executor.py:794-801`, `:816-827`), while
`AGENT_TURN_START` is `{agent, input}` (`agents/_stubs.py:118-123`), `INFERENCE_START` is
`{model, engine}` with **no agent key at all** (`agents/_stubs.py:224-229`), and `TOOL_CALL_START` /
`TOOL_CALL_END` are `{tool, arguments, agent}` / `{tool, success, latency, result, metadata, agent}`
(`tools/_stubs.py:342-349`, `:414-422`). So: **`threadId` = the managed-agent UUID** (`agent_id` on
tick events, `agent` on turn/tool events — the same value under two keys, which is exactly what
`ws_bridge.py:49-55` already papers over, and what the adapter should normalise once at ingest), or
the sidecar's own session id for plain `/v1/chat/completions` traffic, which has no agent. **`runId`
= the per-request `chatcmpl-<hex12>`** minted at `routes.py:695`, `:807`, `:936`,
`agent_manager_routes.py:947` and `stream_bridge.py:82` for chat runs; for bus ticks there is no id
to reuse, so the adapter assigns one on `AGENT_TICK_START` and closes it on the next
`AGENT_TICK_END`/`AGENT_TICK_ERROR` for that `agent_id` — single-flight is safe because
`start_tick` rejects a concurrent tick for the same agent (`agents/executor.py:131-137`).
Two corrections to the mapping table follow from this: the table's "`toolCallId`, `toolCallName`
from `data`" is **not available** — there is no tool-call id on the bus, so the adapter synthesises
one and pairs start→end FIFO per `(agent, tool)`; and `INFERENCE_START`, having no agent key, can
only be attributed to a thread when exactly one agent is mid-tick, so the `avatar.mode` thinking
indicator must degrade to a global "busy" rather than a per-thread one. `messageId` for
`TEXT_MESSAGE_*` has one real source only on the managed-agent route, the stored message id passed
in as `message_id` (`agent_manager_routes.py:850`, `:2087`); on `/v1/chat/completions` the adapter
reuses the `chatcmpl-` id.

**Cockpit ledger: `ACTIVITY_SNAPSHOT`/`ACTIVITY_DELTA`, not `CUSTOM`.** Both are in the current
official taxonomy alongside `CUSTOM` (`sdks/typescript/packages/core/src/events.ts` `EventType`;
same list in the Python and Ruby SDKs), and they are the purpose-built carrier for structured
progress state: `ActivitySnapshotEvent {messageId, activityType, content, replace?}` and
`ActivityDeltaEvent {messageId, activityType, patch}` where `patch` is JSON Patch — i.e. a keyed,
incrementally-updatable record with defined replace-vs-merge semantics, which is what a ledger row
is. `CUSTOM {name, value}` is an opaque escape hatch with no update semantics, so a ledger built on
it re-sends the whole row on every change and every consumer invents its own merge rule. So the
cockpit ledger uses one `ACTIVITY_SNAPSHOT` per run/tick/approval row (`activityType` =
`"run" | "tool" | "approval" | "security"`, `messageId` = the `runId` above) and `ACTIVITY_DELTA`
for cost/token/status updates to that row. `CUSTOM` stays only where the spec already uses it for
things that are *not* ledger rows and have no AG-UI equivalent — `sense.message`, `a2ui.panel`,
`security.event`, `approval.requested/resolved` — and those keep their paired `STATE_DELTA`, since
`STATE_DELTA` remains the shared-state channel and `ACTIVITY_DELTA` is per-activity-row.

## Sources read

- `~/Documents/GitHub/.wt/evolve` @ `531f5418` (2026-09-01), read-only:
  - `src/openjarvis/server/routes.py` — `/v1/chat/completions` and the three stream handlers
  - `src/openjarvis/server/models.py` — request/chunk pydantic shapes
  - `src/openjarvis/server/stream_bridge.py` — named-event bridge (unreferenced)
  - `src/openjarvis/server/agent_manager_routes.py` — `_stream_managed_agent`, agent-message route
  - `src/openjarvis/server/api_routes.py` — router prefixes, WS bridge mount
  - `src/openjarvis/server/ws_bridge.py` — `/v1/agents/events` payload and filter
  - `src/openjarvis/core/events.py` — `EventType` enum, `Event` dataclass
  - `src/openjarvis/agents/executor.py` — `AGENT_TICK_*` publishes
  - `src/openjarvis/agents/_stubs.py` — `AGENT_TURN_*`, `INFERENCE_START` publishes
  - `src/openjarvis/tools/_stubs.py` — `TOOL_CALL_START/END` publishes
- AG-UI protocol event taxonomy and activity-event schemas, via Context7
  (`/ag-ui-protocol/ag-ui`: `docs/sdk/{js,python,ruby,dotnet}/core/events`,
  `sdks/typescript/packages/core/src/events.ts`).
