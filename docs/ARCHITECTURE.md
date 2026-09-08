# hai-os — ARCHITECTURE

## What it owns

The composition: everything that makes eight independent repos one system, and
nothing any one of them owns alone — the build rules, the contract tests against
the engine, the hardware profile, the installer, boot, the doctor, the policy
evaluator, the alignment evals and constitution, the background operator, the
memory policy, `SYSTEM.md`, and the week report.

Callers do their own work: a sidecar owns its own code, its own gate and its own
`docs/ARCHITECTURE.md`. This repo never edits a sidecar; it composes them.

## Contract

- Spec: none of its own. It asserts the others' — Spec 1–5 as frozen in the
  vault's `HAI OS Fabric Specs.md`, and the engine seams the fork must keep
  (`machine/contracts/`).
- Port: none. It assigns them (`RULES.md`, "Contracts") and boots the processes
  that hold them.
- Auth: the shared local token every sidecar checks; the installer mints it.

## How it enters OpenJarvis

By writing the engine's config, not by loading into it. `machine/install/install.sh`
writes, on a fresh config, the `[engine.llamacpp] host` pointing at `hai-context`,
the `[plugins] modules` + `[channel]` pair, and the trust dial's approval-policy
bars from `--trust` (default `assistant`, rendered by `background/trust.py`, never
a second copy of the table). On an existing config it prints each block to paste
in rather than editing it. `machine/boot/units/*` bring the set up under
`hai.target`.

`machine/system/system_map.py index` writes this page and every other
`docs/ARCHITECTURE.md` into OpenJarvis's `KnowledgeStore` under provenance
`system:<repo>`.

## Seams

| seam | direction | contract |
| --- | --- | --- |
| engine seams | out | `machine/contracts/` asserts Spec 1 event names, the `ws_bridge` payload/forward set, `ApprovalStore` + `/v1/approvals`, and `ChannelRegistry`/`MemoryRegistry` register+create against the checked-out `evolve`. A fake must register under the same key and return the same event names. |
| engine config | out | The TOML blocks above. A fake must accept them without the engine running. |
| `SYSTEM.md` | in | One table, five cells a row, parsed by `machine/system/system_map.py`. A row that does not match its repo on disk fails the gate. |
| `KnowledgeStore` | out | `store(...)` + `delete_by_source(...)` + `distinct_sources()`; re-indexing replaces a source rather than appending. |
| `.conductor-check` | out | Every component root carries an executable one; conductor reverts the commit when it fails. |

## Modules

| path | what it is |
| --- | --- |
| `machine/contracts/` | contract tests against the checked-out `evolve` |
| `machine/system/system_map.py` | `SYSTEM.md` as data: component table, size lint, KnowledgeStore index |
| `machine/system/run_all_gates.py` | runs every component's `.conductor-check` |
| `machine/install/install.sh` | fresh account to a running box; `model-backend.sh` builds llama.cpp and serves `:18703` |
| `machine/boot/haictl.py`, `machine/boot/units/` | one-command boot; systemd user units under `hai.target` |
| `machine/doctor/` | what every part of the composition actually says, stdlib-only |
| `machine/policy/hooks_policy.py` | the policy evaluator |
| `machine/alignment/` | constitution proposals (`proposals/SOUL.md`) and the seed |
| `machine/evals/` | three Inspect-AI-shaped alignment tasks |
| `machine/bench/` | measured facts (sandbox escape, `bwrap`) |
| `machine/self-change/` | the `hai-self-change` skill and its change proposer |
| `machine/scripts/profile_hardware.py` | generates `machine/PROFILE.md` |
| `background/runner.py`, `dream_tick.py`, `trust.py` | the operator: `jobs.toml` off `hai-scheduler.timer`, `dream.toml` off the engine's own `TaskScheduler` |
| `background/observe.py` | the observability snapshot: every store this box holds, read read-only into one JSON file the cockpit's board fetches |
| `memory/memory_policy.py` | Spec 5 guards a/b — instruction-grade memory policy |
| `scripts/` | one-off maintenance run by hand, unsandboxed |

## Gate

`./.conductor-check` — EvolveJarvis's venv runs `pytest -q machine background memory`,
then fails if the tree is dirty (character devices dropped: a task sandbox
bind-mounts `/dev/null` over denied dotfiles). Closes with `OK: pytest machine
background memory`.

## What breaks it

- An upstream rename in OpenJarvis behind a seam `machine/contracts/` asserts.
- A key moving in the engine config, which `install.sh` writes blind.
- A `SYSTEM.md` row edited without the repo behind it moving — the parser reads
  the page, not the disk.
- The EvolveJarvis venv losing `openjarvis` or `pytest`: the gate cannot run at all.
- A sidecar dropping its `.conductor-check`, which `run_all_gates.py` requires.

## Decisions

`BATCH.md` — the batch reports, one section per conductor batch.
`DECISIONS.md` — what is still open and who may decide it.
`machine/THREAT_MODEL.md`, `machine/TIINY.md` — runbooks.
`docs/how-to/` — the task-shaped guides, indexed in its own README.
