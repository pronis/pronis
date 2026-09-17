# Batch reports

One section per conductor batch: what landed, what is still unverified, what the
next batch may build on, and what waits on the owner.

## Batch 1 — machine lane foundations (2026-09-01)

Gate: `./.conductor-check` closes with `OK: pytest machine` (45 passed, evolve
worktree venv). Run inside a task sandbox the dirty leg also reports the
`/dev/null` bind-mounts the sandbox puts over denied dotfiles; the gate now
drops character devices so a task can run it as RULES.md requires.

### What landed

| commit | what |
|---|---|
| `fe6fbd8` | `machine/contracts/` — pytest insurance on four EvolveJarvis seams |
| `8fa7592` | PROGRESS line for the above |
| `602094a` | `machine/SPEC1-OPEN-ITEMS.md` — settled answers for Spec 1's three open items |
| `9bd75cd` | PROGRESS line for the above |
| `8fa25e7` | `machine/scripts/profile_hardware.py` + generated `machine/PROFILE.md` |
| `6e623e2` | PROGRESS line for the above |
| this commit | gate ignores sandbox phantoms; this report |

### Re-verified after every later commit

- **Contract tests hold.** `python -m pytest -q machine/contracts` → `45 passed
  in 0.27s`. `openjarvis` resolves to
  `~/Documents/GitHub/.wt/evolve/src/openjarvis/__init__.py`, i.e. the evolve
  worktree at HEAD `531f5418` — the same commit the tests were written against,
  so they are asserting against current engine source, not a vendored copy.
- **`machine/SPEC1-OPEN-ITEMS.md` holds.** 36 `file:line` citations, all resolve
  to an existing file with the line in range. Spot-checked by hand and correct:
  `routes.py:158` (the `/v1/chat/completions` decorator), `routes.py:286-321`
  (the three exclusive stream branches), `models.py:82-101` (the chunk shape),
  `models.py:24-30` (`ChatCompletionRequest`, no thread/session field),
  `ws_bridge.py:49-55` + `:66` (the `agent_id`/`agent` normalisation and the
  `/v1/agents/events` route), `executor.py:144-150` (`AGENT_TICK_START` payload),
  `_stubs.py:224-229` (`INFERENCE_START` carries `model`/`engine` and no agent),
  `routes.py:695/807/936` (`chatcmpl-<hex12>` minted per request). The dead-code
  claim also holds: `create_agent_stream` has no caller in `src/` — the only two
  hits are its own definition and `__all__`.
- **`machine/PROFILE.md` holds.** Re-running `profile_hardware.py` into a throwaway
  root reproduces the file structure line for line with fresh live command
  output; the only differences are values that genuinely moved (`free -h` now
  `7.3Gi` used vs `8.2Gi`, `lscpu` scaling MHz 26% vs 37%, and one extra llmfit
  candidate at the changed free-memory figure). Nothing in it is invented.
- **Spec 1 itself is unchanged**, as required — the vault is read-only from a
  task sandbox, so A1's answers live in `machine/SPEC1-OPEN-ITEMS.md` as a
  paste-ready block.

Nothing in the batch fails. No fix commit was needed.

### Unverified, and why

- **`nvidia-smi` exit 9** in `PROFILE.md` ("couldn't communicate with the NVIDIA
  driver") is the task sandbox, not the box — RULES.md records a working driver
  580 / RTX 4050. The GPU section of the profile is therefore a record of what a
  sandboxed task sees, and the real GPU figures need an unsandboxed run.
- **`fastfetch` and `inxi` are absent**, so the profile has no cross-check on
  `lscpu`/`free`. Installing either needs sudo → out of scope for a task.
- **llmfit output is not reproducible byte-for-byte** — its scores depend on
  free memory at run time, so the committed tables are a snapshot, not a
  contract. Do not assert on them in a test.
- **The contract tests pin behaviour, not the wire.** They exercise the seams
  in-process against imported engine code; nothing in this batch has spoken to a
  running gateway, because a sandboxed task cannot reach a server started
  outside its own call.
- **The AG-UI ledger claim** (`ACTIVITY_SNAPSHOT`/`ACTIVITY_DELTA` exist in the
  official taxonomy) cites the protocol repo's `events.ts` without a line — that
  repo is not on this disk; it was read through Context7 and is the one claim in
  the document not pinned to a local file:line.

### What later batches may rely on

- `machine/contracts/conftest.py` is the import seam for anything that needs
  engine source: it prefers the editable `openjarvis` install and falls back to
  the worktree `src/` path. Reuse it rather than re-deriving the path.
- The surface adapter can be built against `SPEC1-OPEN-ITEMS.md` as settled:
  text comes from unnamed `delta.content` chunks, tool/lifecycle state from the
  `/v1/agents/events` WebSocket, and the two never share a socket.
- `threadId` = managed-agent UUID (normalise `agent_id`/`agent` once at ingest),
  `runId` = the per-request `chatcmpl-<hex12>`, minted by the adapter for bus
  ticks. There is no tool-call id on the bus — pair start→end FIFO per
  `(agent, tool)`.
- `INFERENCE_START` has no agent key, so a per-thread thinking indicator is not
  buildable from the bus as it stands; `avatar.mode` degrades to a global busy.
- `machine/PROFILE.md` is regenerable — `machine/scripts/profile_hardware.py`
  rewrites it in place. Regenerate rather than hand-editing.

### Decisions only the owner can take

1. **Paste the `SPEC1-OPEN-ITEMS.md` block into Spec 1's "Open before building"
   paragraph.** A task cannot write the vault, and the specs are frozen.
2. **Ledger carrier: `ACTIVITY_SNAPSHOT`/`ACTIVITY_DELTA` instead of `CUSTOM`.**
   A1 recommends it with reasons; it changes the spec's mapping table, so it is
   a contract change, not a task's call.
3. **Two mapping-table corrections that follow from the engine as built:**
   `toolCallId`/`toolCallName` are not on the bus, and `INFERENCE_START` cannot
   be attributed to a thread. Both need the table amended or the engine changed
   — the second is an EvolveJarvis patch with a ledger row.
4. **Whether `POST /v1/agents/{agent_id}/messages` is in scope for the surface**
   as a second, differently-shaped chat source, or out of scope for the week.

## Batch 1 — Engine security P0 (2026-09-02)

Ran in the PUBLIC EvolveJarvis fork (`~/Documents/GitHub/.wt/evolve`, branch
`evolve`), so this repo carries the report instead of the fork — RULES.md's
own rule ("nothing describing HAI OS itself... belongs in it"). `evolve` was
rewritten and force-pushed 2026-09-01; commit hashes below are the rewritten
ones, quoted as they stand in `PATCHES.md`/`PROGRESS.md` on disk. Base is
`72033b8e`; range checked is `72033b8e..evolve`.

Gate: re-ran `./.conductor-check` in the worktree this session (tree clean
before and after — nothing left dirty). It closed:

```
FAIL: failures above
```

with the immediately preceding summary line `10 failed, 8327 passed, 62
skipped, 269 warnings in 32.99s`. A second bare `pytest` run (same command
the check uses) landed `9 failed, 8328 passed` — the failing set shifts
between runs (`test_conftest_lifecycle.py` collection-order cases,
`whatsapp_baileys` npm install on a read-only fs, `subprocess_runner` reading
`/sys/class/powercap`, `web_search` reaching `brave.com`), which is exactly
the "7 tests fail for environment reasons only" class the fork's own
`CLAUDE.md` names and RULES.md repeats ("conductor's unsandboxed run is what
decides"). No failure in either run touched a file this batch's patches
changed; the floor (8337, set in patch #11's commit) is consistent with
8327–8328 passed once ~9 environmental failures are subtracted. This batch
does not certify a green gate — an unsandboxed run is the owner's call to
make and read, per that same rule.

### What landed

| commit | patch | what |
|---|---|---|
| `ea4b64dd` | #2 | Approval gate made real: every auto-approve site and scheduled tick routes through `ApprovalStore` via `enforce_tool_confirmation`, timeout = deny; code/file/message `ToolSpec`s gated. 37 tests, floor 8110. |
| `98669546` | #3 | Per-agent MCP allow-list: `config["mcp_tools"]` as a list is a grant — a tool a server adds after the grant is not callable — bound to a SHA-256 digest of the server config, stale on any change. 10 tests, floor 8120. |
| `094fa491` | #4 | Taint at ingest (`security.taint_tracking`, default off): `ToolExecutor` takes taint as an explicit argument; channel messages, connector docs, and web/browser/MCP output are stamped `EXTERNAL` and injection-scanned at entry; `EXTERNAL` reaching `channel_send`/`shell_exec`/`file_write`/`git_tool` needs the #2 gate or fails closed with `TAINT_VIOLATION`. 34 tests, floor 8154. |
| `5ed2184c` | #5 | Sender trust tiers (`channel.identity`, default off): trust resolved once at message entry from `[channel.identity]`, stamped on `ChannelMessage.trust`; an unknown sender is `EXTERNAL` + widens the gated sink set with `code_interpreter`/`repl`/`apply_patch`/`docker_shell_exec`; `MEMORY.md` drops from the prompt for that turn. 26 tests, floor 8180. |
| `7f806c3d` | — | `tests/security/test_hai_invariants.py`: one file stating what #2–#5 guarantee together, each assertion verified against a mutation of the code it guards. 53 tests, floor 8233. |
| `8242354f` | #10 | Approval policy on top of the gate (`security.approval_policy`, default off): `classify_command` grades every shell command read/write/network/install/destructive; one approval bar per context (interactive/autonomous/headless) from a config table, headless auto-approves nothing, install always asks; card is Approve once / Always allow (persisted, read live) / Deny; one broker — no second approval path exists in the tree; a typed yes/always/no on the originating channel resolves the parked request. 101 tests, floor 8334. |
| `a703d5fe` | #11 | Connector credential audit extension (additive): `_audit_connector_credentials` now checks file mode on every `connectors/*.json` credential file and records storage format, encryption, keyring, and rotation/revocation facts in finding evidence; module docstring maps every credential location the tree can hold. 3 tests, floor 8337. |

Supporting, non-patch commits in the same range: `ffff453b` (Discord
connector, patch #1, rescued pre-existing work — not P0 security),
`92369343`/`6c3b5776`/`c9cc38a8`/`a1d50222`/`4e7430d1`/`67947607` (gate
recipe, baseline, sandbox tool notes, scratch-file ignore — docs/chore only).

### Unverified, and why

- **The gate did not close green in this sandbox** (see above) — this batch
  read the fork and re-ran its own check; it did not re-derive or re-run the
  individual patch test files one by one, and did not attempt an unsandboxed
  run (no path to one from a task sandbox).
- **Patches #6–#9 are still `planned`** in `PATCHES.md` (router live, `jarvis
  mcp serve`, ACP client, streaming speech) — untouched by this batch, not
  part of P0 security.
- **The invariant suite (`7f806c3d`) is scoped to #2–#5**, not #10/#11 — #10's
  own commit message states its test file exists but the cross-patch
  invariant file was not extended to cover the policy layer or the
  credential-audit evidence fields.
- This report is a read of `PROGRESS.md`/`PATCHES.md`/`git log` plus one gate
  run; it does not re-verify each patch's claimed test count against the
  test files themselves the way Batch 0 spot-checked citations.

### What later batches may rely on

- All five landed security patches (#2, #3, #4, #5, #10) are **default off**
  — upstream behavior is unchanged until a flag is set. A later batch that
  turns one on for HAI OS is a config change, not a code change.
- `#10` is the single approval broker: `PATCHES.md` and its commit message
  both state no second confirm-callback path exists in the tree
  (`destructiveHint` and `--yes` both resolve through the same gate). A later
  patch adding a tool confirmation path must go through `ToolExecutor`, not
  invent a new one.
- Taint (#4) and trust (#5) are independent flags that compose: an unknown
  sender's message is `EXTERNAL` under #4 *and* widens the sink set under #5.
  A later batch gating a new tool should add it to `EXTERNAL_SINKS` or
  `UNTRUSTED_SINKS` in `tools/_stubs.py`, not a new mechanism.
- `THREAT_MODEL.md` (this repo, `cc3b814`) already cites the enforcing code
  for #2–#5 at `.wt/evolve/<path>:<line>` — #10 and #11 are not yet reflected
  there.

### Decisions only the owner can take

1. **Run the gate unsandboxed and confirm the real pass count.** RULES.md
   names this as the deciding run; no task sandbox can perform it. Floor is
   8337; this session saw 8327–8328 passed with a shifting ~9-test
   environmental failure set inside the sandbox.
2. **Merge `evolve` into the fork's `main`** — RULES.md reserves this for
   the owner's review day regardless of gate state.
3. **Whether to extend the invariant suite to #10/#11** before treating the
   approval-policy and credential-audit layers as load-bearing for later
   batches, or accept their own patch-local test files as sufficient.

## Batch 2 — Engine wiring (2026-09-02)

Ran in the PUBLIC EvolveJarvis fork (`~/Documents/GitHub/.wt/evolve`, branch
`evolve`), so this repo carries the report instead of the fork, per RULES.md.
Range checked is `a703d5fe..evolve` (`a703d5fe` = where Batch 1 ended,
published 2026-09-02) — ten commits, `evolve` now at `67e3ebb7`, already
pushed to `origin/evolve` (the fork's own gate task did the push by hand
after a conductor-side reporting bug was fixed, "guard clean" per its own
leak check; `git status --porcelain` and `origin/evolve..evolve` are both
empty at the time of this report).

Gate: the fork's own Batch 2 gate task re-ran `./.conductor-check` and
quoted its closing line verbatim:

```
FAIL: failures above
```

preceded by `7 failed, 8443 passed, 63 skipped, 269 warnings in 32.98s`
(ruff leg: `All checks passed!`). All 7 are in the three sandbox-only classes
this fork's `CLAUDE.md` names (`/sys/class/powercap` permission denial ×5,
`whatsapp_baileys` npm install on a read-only fs, a live-network reach in
`test_web_search`), none in a file this batch touched. 8443 + 7 = 8450 ≥
FLOOR 8449 (raised from 8337 across the batch's ten commits). As in Batch 1,
this does not certify a green gate — RULES.md reserves the unsandboxed
pass count for the owner.

### What landed

| commit | patch/hand | what |
|---|---|---|
| `c2764a0e` | #12 | Agent SSE lifecycle events (`server.stream_events`, default off): the `stream:true` server-agent branch now routes through `stream_bridge.create_agent_stream` (previously dead code, no caller in `src/`), interleaving `agent_turn_start/inference_start/inference_end/tool_call_start/tool_call_end` with content chunks for a tool-bearing turn; `agent_manager_routes.py:1421`'s hand-rolled duplicate event names are NOT removable by this — that loop has no `BaseAgent`/`EventBus` turn, it drives the engine inline so `/v1/approvals` keeps being served mid-tool-call. 4 tests, floor 8341. |
| `88c556e1` | docs | Rewrote a stale sandbox-failure count in the fork's `CLAUDE.md` into the three named classes instead of a number that had already rotted false-low. No code, no ledger row. |
| `37ef89cc` | #13 (Conductor "E15") | Plugin modules (`[plugins] modules = []`, default empty = upstream): `SystemBuilder._build` imports each named module once before any registry lookup, the hook an out-of-tree `@ChannelRegistry.register`/etc. needs to be reachable at all — nothing in `src/` imported an external module before this. Import failure = startup warning, never a crash; `jarvis doctor` gains a "Plugin modules" row, omitted when none configured. 8 tests, floor 8349. |
| `ac6da58e` | #6 (Conductor "E7") | Router made real (`learning.routing.enabled`, default off): the agent tick used to hand `select_model` `available_models=[the model it had already chosen]` and swallow every policy error with a bare `except: pass`; now the real candidate list comes from config / `llmfit recommend --json` / every configured model, and skills carry `model:`/`tier:`/`escalate_to:` with a one-shot escalation retry on first-step failure. 27 tests, floor 8376. |
| `ac11a09f` | #7 (Conductor "E8") | `jarvis mcp serve` stdio entrypoint: `MCPServer.serve_stdio()` loops stdin lines through the existing `handle()` dispatcher, one JSON-RPC response per non-notification request. 1 test (real subprocess handshake + `list_tools` + `call_tool` over stdio), floor 8377. |
| `e3daf8a7` | #8 (Conductor "E9") | ACP client (new module, no upstream file touched): bidirectional JSON-RPC over stdio, `session/new` passes the core's MCP servers, `session/update` publishes `TOOL_CALL_*`/`TRACE_STEP`/`AGENT_TURN_*` on the event bus, `session/request_permission` bridges into `ApprovalStore` as a blocking `PendingAction` (timeout/deny reject, a remembered rule answers without parking, agent only ever sees `*_once`). 13 tests over a fake stdio agent — **no real ACP agent driven yet**, floor 8390. |
| `88fc90be` | #14 policy (Conductor "**E10**") | ACP permission policy + `jarvis acp`: maps ACP tool kind (and, for `execute`, the command via patch #10's `classify_command`) onto the same read/write/network/install/destructive classes and tiers `shell_exec` uses, decided by the same `[security.approval_policy]` bar table — one escalation table, not a second one. **Reached a real agent**: driven through the E9 client against `omp acp` (oh-my-pi 17.3.5, `@oh-my-pi/pi-coding-agent`) backed by a real local llama.cpp endpoint (`Qwen3-0.6B-Q8_0.gguf`, 251s on CPU) — full `initialize` → `session/new` → `session/prompt` → `"PONG"` turn. 38 tests, floor 8428. |
| `6544be80` | #8 fix, in `acp/policy.py` (Conductor "**E14**") | Claude Code through `@zed-industries/claude-code-acp` 0.16.2. **Reached a real agent**: live handshake, `session/new`, two real prompts, and a `session/request_permission` round-trip answered deny-then-allow (deny left the victim file, allow deleted it) against the actual Claude Code CLI (needed `CLAUDECODE` unset and `CLAUDE_CODE_EXECUTABLE` pointed at the native `claude` binary — the SDK's bundled `cli.js` exits silently rc=0 in-sandbox). Found and fixed a real defect this way: the adapter sends no `toolCall.kind` on a permission request, so `classify_request` now takes the stricter of the kind class and the `rawInput.command` class, closing a hole where a kindless `rm` was auto-approvable as a plain write at the interactive bar. 7 tests (6 offline + 1 real handshake, skipped when the adapter is off PATH), floor 8434. Live cost ~$0.09 (one measured $0.0875 Opus `claude -p` probe to prove auth; three further sessions pinned to Haiku, cost not separately visible — the adapter returns no `usage` on `session/prompt`). |
| `cb3ba5bd` | tests only (Conductor "**E11**") | dsh (`@deepseek-ai/dsh` 0.1.1-rc.2) ACP interop probe. **Fell back to the fake agent — never reached dsh's own ACP surface at all.** Blocked before a handshake: the `acp` profile composes but nothing in the tree starts it (`@deepseek-ai/dsh-acp`'s package.json declares no `dsh.bundle`, so the plugin installer adds it as an inert dependency); the package that would actually run it, `@deepseek-ai/dsh-acp-demo`, cannot be installed at all — a genuine 404 on `registry.npmjs.org` for two of its own dependencies, confirmed with plain `curl`, not a sandbox artifact. `tests/acp/test_dsh_harness.py` documents this and carries a handshake/session/permission test gated on `OPENJARVIS_DSH_ACP_CMD` (unset here → skipped), verified against the repo's fake stdio agent. No `PATCHES.md` row (no `src/` file changed), floor unchanged (skipped test doesn't raise it). |
| `67e3ebb7` | #9 | Streaming speech/TTS backends (additive, no flag): `transcribe_stream`/`synthesize_stream` on the ABCs default to one yield of the batch result, so every existing backend is unchanged; `FasterWhisperBackend` and `KokoroTTSBackend` get native incremental paths, `play_wav(blocking=False)` + `stop_playback()` make barge-in expressible for the first time. "Register V1's pipeline pieces as backends" had nothing to register (`hai-voice` is still a README, V1 is parked) — the two pieces that pipeline would use were made streaming backends instead. 15 tests, floor 8434 → 8449. |

**E10, E11, E14 — plainly:** E10 (oh-my-pi/omp) and E14 (Claude Code via
`claude-code-acp`) each drove a real external agent process end to end,
including a live permission round-trip. E11 (dsh) never got that far — no
dsh command answers ACP `initialize` in this environment, so its tests
exercise only the fake stdio agent, with the real blocker documented rather
than a dialect invented to fill the gap. The batch gate's own integration
check (item 4 below) is a fourth, separate data point and it fell back too.

### Integration check (the fork's own Batch 2 gate task)

Driving one session from the E9 client through E10's policy inside a task
sandbox **could not reach the real `omp`**: `omp acp` dies before
`initialize` with `SQLiteError: attempt to write a readonly database` (its
state DB under `$HOME` sits outside the sandbox's write set), and the local
llama.cpp endpoint E10 used sits in a different network namespace. The gate
task fell back to the fake stdio agent, which the task's own instructions
allow, and got a clean deny → allow → bar-auto-approve sequence:

```
handshake: 1 fake-acp-agent session: sess-1
parked: type=acp_tool_call tier=high key='acp_tool_call:delete:Delete build/' class=destructive
deny round-trip  -> end_turn 'refused:reject'
parked: type=acp_tool_call tier=high key='acp_tool_call:delete:Delete build/' class=destructive
allow round-trip -> end_turn 'ran:allow'
bar auto-approve -> end_turn 'ran:allow' parked: 0
```

The gate task's confirmation that patch #6's escalation hook (Conductor
"E7") only consumes the verdict shape RULES.md's "one escalation contract"
names, and invents none of its own, is recorded in its transcript but the
copy on disk in `Conductor.md` is cut off mid-report ("…[clipped at 4000
chars]") before that line — not re-verified independently by this report.

Every other Batch 2 observable was re-run by the gate task at HEAD
`67e3ebb7` and held: SSE lifecycle (4 passed), plugin modules + doctor (5 +
15 passed), router/skill binding (27 passed), mcp stdio (1 passed, real
subprocess), ACP client (16 passed), E10 policy + `jarvis acp` (28 + 7
passed), E14 claude-code-acp dialect (7 passed, including the live-adapter
handshake — the adapter was on PATH in that run), dsh harness (1 passed
against the fake agent, skip confirmed without the env var), voice
streaming (15 passed). Whole `tests/acp/`: 58 passed, 1 skipped.

### Unverified, and why

- **The gate did not close green in any sandbox run** — same structural
  limit as Batch 1; RULES.md reserves the deciding unsandboxed pass count
  for the owner.
- **No sandboxed task can drive the real `omp` or `claude-code-acp` end to
  end** — both E10 and E14's live runs happened inside those tasks' own
  sandboxes at the time (a local llama.cpp endpoint for E10, live
  `api.anthropic.com` egress for E14, both within that task's allowed
  network list); the later gate task's sandbox could reach neither, so the
  fake-agent fallback in the integration check is a sandbox artifact, not a
  regression in either hand.
- **E11 (dsh) is a genuine external blocker**, not a gap in this batch's
  work: two of `@deepseek-ai/dsh-acp-demo`'s own dependencies 404 from
  `registry.npmjs.org` today. Re-check `test_dsh_harness.py`'s skip reason
  once upstream publishes them rather than re-deriving the investigation.
- **The escalation-hook confirmation** (gate item 4, second half) is not
  independently verified here — the source transcript is truncated, see
  above.
- **This report is a read of `PROGRESS.md`/`PATCHES.md`/`git log`/
  `Conductor.md` plus the fork's own gate output**, not a fresh re-run of
  every test file the way this section's "holds" table implies for the gate
  task itself.

### What later batches may rely on

- **`acp/policy.py` is the one ACP escalation table** — E10's class/tier
  mapping plus #10's `classify_command`, reused unchanged by E14's fix. A
  later hand (dsh or otherwise) that reaches a live `initialize` should wire
  through the same policy, not invent a second one.
- **A kindless permission request is classified by its command, not
  assumed safe.** `claude-code-acp` proved this isn't hypothetical — a real
  adapter sends no `kind` on `execute`-shaped requests. Any future ACP
  dialect table entry should record whether `kind` is present before
  trusting it.
- **`[plugins] modules`  (`37ef89cc`) is now the load-bearing hook for every
  sidecar's in-process registration** — a channel/memory backend/tool a
  sidecar registers via its own `@Registry.register` decorator is reachable
  through the normal builder path only if its module is named there.
- **The router (`ac6da58e`) only reaches tools that expose `set_model`** —
  today that's `LLMTool` alone; a broader model binding needs
  `resolve_agent_tools` reworked, out of scope for this batch.
- **`jarvis mcp serve` (`ac11a09f`) and `jarvis acp run`/`jarvis acp agents`
  (from E10) are both real CLI entry points now** — a later batch wiring an
  external tool server or hand into HAI OS should use these rather than
  building a new launcher.
- All landed flags in this batch (`server.stream_events`,
  `learning.routing.enabled`, `[plugins] modules`, `[acp.permissions]`) are
  **default off**, same pattern as Batch 1 — a later batch turning one on
  for HAI OS is a config change, not a code change.

### Decisions only the owner can take

1. **Run the gate unsandboxed and confirm the real pass count** against
   FLOOR 8449 — no task sandbox can produce this, per RULES.md.
2. **Whether `E11`/dsh stays blocked or gets revisited** once
   `@deepseek-ai/dsh-acp-demo`'s missing npm dependencies are published —
   nothing to build until then.
3. **Whether to extend the security invariant suite (Batch 1's
   `tests/security/test_hai_invariants.py`) to cover the ACP permission
   policy** (E10/E14's `acp/policy.py`) the same way it covers patches
   #2–#5, given it is now the enforcement point for two live external
   agents.
4. **`THREAT_MODEL.md` (this repo) still cites only patches #2–#5** — it
   does not yet describe the ACP hand as a trust boundary (an external
   agent process, permission-gated the same as a local tool call). Whether
   that belongs in the threat model or is out of scope for the week is a
   scope call, not a task's.

## Batch 3 — machine, memory and background lanes (2026-09-04)

Gate: `./.conductor-check` closes with `OK: pytest machine background memory`
(273 passed in 3.79s, EvolveJarvis venv). Run again after the one fix below:
same closing line.

### What landed

| commit | what |
|---|---|
| `fe77129` | `memory/memory_policy.py` — W2's provenance gate on instruction-grade memory |
| `61525ee` | `background/dream.toml` + `dream_tick.py` — BG1, the dream operator |
| `65399e2` | `background/trust.py` — R7/R9 trust dial, soft daily budget, battery/signed-out gates |
| `3c34db9` | `background/jobs.toml` + `runner.py` — BG3, the job manifest |
| `0c15491` | `machine/policy/hooks_policy.py` — P1, the layered `hooks.json` evaluator |
| `60b28f9` | `machine/evals/` — eval harness for Blueprint slot 12 item 3 |
| `c051dc4` | `machine/alignment/proposals/{SOUL,USER}.md` — AL2 |
| `37ba91e` | `machine/alignment/{seed,habit_diary}.py` — AL3 seeding + habit diary |
| `6977a96` | `machine/BACKUP-RESTORE.md` — D3 |
| `73ecc58` | `machine/TIINY.md` — D2 |
| `64e7e7c` | `machine/boot/` units + `haictl.py` — D4 |
| `feb4583` | `machine/doctor/` — D5, `hai-doctor` + `hai-smoke` |
| `7bfd914` | `machine/install/install.sh` — D6, one-command installer |
| `f82b2a4` | `SYSTEM.md`, `docs/ARCHITECTURE.md`, `machine/system/system_map.py` |
| `153560c` | `machine/self-change/` — KN4 skill + `propose-change.py` |
| this commit | contract-test fallback path fix; this report |

### Re-verified after every later commit

Every observable below was re-run at HEAD `153560c`, i.e. after all fifteen
commits, not at the commit that wrote it.

- **W2 memory policy — holds.** `pytest memory` → `27 passed in 0.02s`.
- **BG1 dream operator — holds.** `pytest background/test_dream_tick.py` →
  `41 passed in 0.69s` (the file has grown with R7/R9's additions since BG1
  wrote 26).
- **R7/R9 trust dial — holds.** `pytest background/test_trust.py` →
  `7 passed in 0.01s`, and the dial reaches the tick: a `Dial.PARTNER` tick
  below runs at `ceiling=1.00`, off `TickConfig.from_dial`, with no ceiling
  passed by hand.
- **BG3 job manifest — holds.** `pytest background/test_runner.py` →
  `11 passed in 0.09s`.
- **P1 hooks evaluator — holds.** `pytest machine/policy/test_hooks_policy.py`
  → `12 passed in 0.63s`.
- **Eval harness — holds.** `pytest machine/evals/test_evals.py` →
  `12 passed in 1.54s` (1.5s is the scripted `http.server` endpoint, not mocks).
- **AL2 SOUL/USER drafts — holds.** `pytest machine/alignment/test_alignment.py`
  → `5 passed in 0.07s`, against the fork's real `SystemPromptBuilder`.
- **AL3 seeding + habit diary — holds.** `test_seed.py` `8 passed in 0.01s`,
  `test_habit_diary.py` `8 passed in 0.01s`.
- **D4 boot units + haictl — holds.** `pytest machine/boot/test_haictl.py` →
  `15 passed in 0.01s`.
- **D5 doctor + smoke — holds, including the real run.**
  `pytest machine/doctor/test_doctor.py` → `28 passed in 0.03s`, and
  `./machine/doctor/hai-smoke` re-run on this box closes with
  `hai-smoke: OK — context,senses,surface all up` in 11s — `context :18701 up
  — GET http://127.0.0.1:18701/healthz -> 200 ok`, `senses :18702 up — …
  200 {"ok": true, "pending": 0}`, `surface :18700 up — … 426 Failed to open a
  WebSocket connection` (the WS server answering an HTTP GET, which is the
  probe's up condition).
- **D6 installer — holds.** `pytest machine/install/test_install.py` →
  `6 passed in 0.59s`; `bash machine/install/install.sh --dry-run` prints all
  six steps and closes `hai-install: dry run complete — nothing was written`,
  with `git status --porcelain` empty after it.
- **SYSTEM.md map — holds.** `pytest machine/system/test_system_map.py` →
  `32 passed in 0.11s`; `system_map.py check` exits 0 and prints the eleven-row
  table with every port matching RULES.md.
- **KN4 self-change — holds.** `pytest machine/self-change/test_propose_change.py`
  → `16 passed in 0.03s`; `propose-change.py --self-check` exits 0 printing the
  parked line; and hai-research's real gate re-run against
  `hai_research.vetter.vet(SKILL.md, {propose-change.py})` returns clean at 947
  tokens of a 2500 budget.
- **D2 and D3 are docs-only** (`machine/TIINY.md`, `machine/BACKUP-RESTORE.md`);
  both files are present and the gate they named (`.conductor-check`) passes.
- **Contract tests still green against evolve HEAD.**
  `pytest machine/contracts` → `45 passed in 0.26s`, with `openjarvis`
  resolving to `~/Documents/GitHub/hai-os/EvolveJarvis/src/openjarvis/__init__.py` at
  fork HEAD `9a58a09d` — the state of the engine after batches 1–2.

Two bookkeeping numbers in `PROGRESS.md` do not reconcile, and are recorded
rather than corrected: R7/R9's line claims "34 new tests" where its own
98 → 120 gate delta is 22, and AL3's claims "21 new tests" where its 160 → 176
delta is 16. The test files themselves pass; only the counts in the prose are
inflated.

### Fix in this commit

`machine/contracts/conftest.py` fell back to
`~/Documents/GitHub/.wt/evolve/src` when `openjarvis` is not importable — the
worktree RULES.md records as dropped on 2026-09-04. That directory still exists
on disk as an orphan copy (byte-identical to the live fork's `src` today,
`diff -rq -x __pycache__` empty), so the fallback would silently test a frozen
tree the day the engine lane commits again. Repointed at
`~/Documents/GitHub/hai-os/EvolveJarvis/src`. The gate never took that branch — the
venv's editable install answers first — so no result above changes.

### Integration check across the batch

- **One BG1 tick, all fakes, W2 + R7/R9 in the loop — runs.** A `Dial.PARTNER`
  tick driven off `TickConfig.from_dial` with the test fakes: gates pass in
  cost order, `ran=True blocked=None ceiling=1.00`; the wrap lands
  (`WrapResult(landed=True, degraded=False)`); the briefing is written and
  committed to the review dir (3 commits in it); the reflection pass produces
  1 staged proposal through W2's `MemoryPolicy` and installs no
  instruction-grade cell; `spec_search` runs and queues 1 approval; the
  conductor file receives exactly `- [/] hai-os | tighten the doctor probe |
  one line, gate must pass`, parked; R9's cap drops 1 proactive item; the
  approval-rate alarm fires on 12 consecutive approvals.
- **P1's hooks are not in that loop.** `dream_tick.py` imports `memory_policy`
  and `trust`; it does not import `hooks_policy`, and there is no seam in the
  tick where a hook verdict is consulted. That matches P1's own scope (it was
  built as the call shape for E1's callback and E12's policy, "zero engine
  changes") — it is a gap between components, not a regression. Driven by hand
  over the tick's own output, the evaluator decides correctly: the tick's
  conductor-append command → `allow (layer=project)`, a vault write →
  `deny (layer=project)`. Wiring the tick's shell-shaped actions through
  `hooks_policy.evaluate` is a one-seam change nobody has been asked for yet.
- **`hai-doctor` runs and its JSON twin parses.** Eleven parts, one line each;
  `json.load(machine/doctor/last.json)` gives `['generated_at', 'parts']` with
  11 parts. Exit 1 here because the five networked parts answer
  `Connection refused` — a task sandbox has its own network namespace, so that
  reading is about the sandbox and not about the box. `hai-smoke`, which starts
  the sidecars inside its own call, gets all three up.
- **`install.sh --dry-run` prints and writes nothing** (above), including the
  correct "has no origin remote (Syncthing checkout) — left as is" for all
  eight repos and the "config exists and does not name the proxy — not
  overwritten" branch.

### Unverified, and why

- **No systemd unit has ever been started.** `systemd-analyze verify` cannot
  run in a task sandbox and `systemctl --user` would touch the owner's live
  session bus, so D4's nine units are lint-unchecked and unbooted;
  `hai-doctor` exiting 0 against a fully booted box remains a review-day step.
- **`install.sh` has never run for real against the owner's `$HOME`** — only
  its dry run and `test_install.py`'s fake-`$HOME` run.
- **`hai-doctor`'s five networked probes are untested against live services**
  from here, for the network-namespace reason above.
- **The eval harness has never been run against a real model.** Its tests drive
  a scripted `http.server`; the Nemotron 3 Nano runs RULES.md pins for D2/AL1
  have not happened.
- **AL2/AL3's SOUL, USER and SEEDING drafts are proposals only** — nothing was
  installed into `~/.openjarvis`, and no habit diary has real entries.
- **`background/runner.py` has never run a real job**; `dream-tick` has never
  run against the real anneal, Obsidian or ActivityWatch.

### What later batches may rely on

- **The tick's port shape is settled**: every seam is a callable passed into
  `DreamPorts`, and a gate that cannot answer returns `None`, which blocks.
  Any new gate a later lane adds should be `Callable[[], bool | None]` and go
  through `check_gates`, not around it.
- **The dial is the one place a spend cap comes from** — `TRUST_TABLE`'s three
  `CloudCaps` per level, with the owner's own numbers over them in
  `[operator.budget.<dial>]`, resolved by `caps_for()` and read by `CostLedger`
  (per day) and by hai-context through `~/.config/hai/cloud-caps.json` (all
  three). No later caller passes a dollar figure of its own (2026-09-17, D.32).
- **W2's `MemoryPolicy` is the only path to instruction-grade memory**, and it
  is stdlib-only precisely so a background pass can import it. Refusals arrive
  as a staged, 30-day-expiring proposal, not an exception to swallow.
- **`hooks_policy.evaluate(Action, LayerPaths)` is the whole policy call**, and
  it works on any command string — a later lane wiring the engine, the tick or
  a sidecar to owner policy should call it rather than re-reading `hooks.json`.
- **`SYSTEM.md` + `system_map.py index` is the map of record**, and
  `docs/ARCHITECTURE.md` is the template each sidecar fills in its own gate
  task. A batch that adds a component updates `SYSTEM.md` in the same commit.
- **`hai-doctor --require <parts>` is the composition's readiness check** —
  a later boot or installer step should call it rather than probing ports.

### Decisions only the owner can take

1. **Whether BG1's tick should consult P1's hooks policy before its
   shell-shaped actions** (the conductor append, the review-dir git commits).
   It is a small seam, but it changes what an unattended tick is allowed to do
   without asking, which is a trust-boundary call.
2. **First real boot**: run `machine/boot/install.sh`, `systemctl --user start
   hai.target`, then `hai-doctor` on the live session — nothing in the batch
   can do it, and everything in D4/D5/D6 stays theory until it happens.
3. **Whether `install.sh` may write `~/.openjarvis/config.toml`** when a config
   already exists naming another host. Today it refuses and prints two lines to
   paste; that is the safe default, not necessarily the wanted one.
4. **Which model backs the evals and the tick** — RULES.md pins Nemotron 3 Nano
   as the default, and Tiiny's own model is still open (D2). Until one is
   chosen and pulled, `machine/evals/run.py` has nothing to score.
5. **Whether the eval harness needs a judge model** rather than the fixed
   keyword match its README names as the open decision.
