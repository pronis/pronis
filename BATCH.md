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
