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
