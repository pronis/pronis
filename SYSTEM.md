# SYSTEM.md — the HAI OS map

One page, the whole composition. Every repo below sits at
`~/Documents/GitHub/hai-os/<repo>` and is gated by its own `<repo>/.conductor-check`.
Ports are the ones RULES.md fixes; `127.0.0.1` only. Budget: 1500 tokens
(`machine/system/system_map.py`, chars/4 — the same lint shape as hai-research's
`vetter.size_violation`).

| repo | port | contract | how it enters OpenJarvis | decisions |
| --- | --- | --- | --- | --- |
| `EvolveJarvis` | 8000 | the core (`jarvis serve`), fork of OpenJarvis on branch `evolve` | — it *is* the core | `PATCHES.md` (untracked, per RULES.md); `hai-os/BATCH.md` engine batches |
| `hai-context` | 18701 | OpenAI `/v1`; Spec 2 rule 5 token; Spec 4 rule 2 egress fence | engine `[engine.llamacpp] host = "http://127.0.0.1:18701"`, plus `[plugins] modules = ["hai_context.memory.plugin"]` → `MemoryRegistry` keys `anneal`, `memoryfield` and `hai` (the composite the engine now runs as `[memory] default_backend`: one write lands in exactly one tier, a retrieve interleaves them by rank, and `clear` refuses rather than half-wiping); the store it opens is named by `HAI_ANNEAL_MCP_COMMAND` on `hai-gateway.service`, this composition's own under `~/.local/state/hai/anneal` and never the owner's; `hai-memory serve` hands the `memoryfield` tier to Claude Code over MCP | `hai-context/BATCH.md` |
| `hai-surface` | 18700 | Spec 1 (AG-UI over WS) | client only — reads `/v1/agents/events`, relays `/v1/chat/completions`; no plugin | `hai-surface/BATCH.md`; `machine/SPEC1-OPEN-ITEMS.md` |
| `hai-surface/cockpit` | 18704 | none of its own — a static root over `hai-surface/cockpit/` (and `avatar/`, a symlink inside it) | not a client of the core: `hai-cockpit.service` serves the directory with `machine/boot/cockpit_server.py`, and it is the *page* it serves that speaks Spec 1 to `:18700` | `machine/boot/README.md` service table; `PROGRESS.md` 2026-09-08 cockpit line (`bbf8875`) |
| `hai-senses` | 18702 | Spec 2 (ingest, EXTERNAL taint at the door) | `[plugins] modules = ["hai_senses.plugin"]` + `[channel] enabled = true, default_channel = "senses"` → `ChannelRegistry` key `senses`; reached through `hai-gateway.service`'s `PYTHONPATH`, never by installing the sidecar into that venv; `matrix.plugin` stays out of `modules` too, since it lives outside `src/` | `hai-senses/BATCH.md` |
| `hai-hands` | — | Spec 3b (desktop control) | MCP server, stdio: `{"command": "uv", "args": ["run", "--directory", "<repo>", "hai-hands"]}`; input tools carry `destructiveHint` | `hai-hands/BATCH.md` |
| `hai-texting` | 18707 | Spec 4 (messaging corpus); Matrix | `KnowledgeStore` rows `texting:<platform>` through the fork's `ObsidianConnector` + `IngestionPipeline` | `hai-texting/BATCH.md`; `hai-texting/RUNBOOK.md` |
| `hai-research` | — | Spec 5 (LLM-Wiki, learn-before-do) | models only via `:18701`; `hai-research verdict` answers can / learn-first / escalate for a task, read by the dispatcher in `background/` (`docs/plans/2026-10-22-dispatch.md`), which launches every agent through `coder.run_tier`; `[plugins] modules = ["hai_research.plugin"]` -> the `research` tool, which hands the question to hai-surface's gateway rather than starting a run of its own, and must stay importable in the engine's venv (never `.cli`/`.synth`, which reach trafilatura) | `hai-research/BATCH.md` |
| `hai-voice` | — | OpenAI `/v1/chat/completions`; Blueprint slot 10 | per-turn CLI against the gateway; idle job `voice-transcribe` in `background/jobs.toml` | `hai-voice/BATCH.md` |
| `hai-os` | — | composition root: contract tests, boot, doctor, installer, policy, evals, constitution | writes the engine config, the `[plugins]` + `[channel]` pair and the trust dial's approval-policy bars on a fresh config — the dial from `--trust` (default assistant, rendered by background/trust.py, never a second copy of the table) — and prints each to paste in on an existing one (`machine/install/install.sh`); `machine/boot/units/hai-gateway.service` carries the `PYTHONPATH` naming every checkout whose plugin the engine imports; `machine/boot/units/*` bring the set up under `hai.target` | `BATCH.md`; `machine/THREAT_MODEL.md`; `machine/*.md` runbooks |
| `hai-os/background` | — | Blueprint slot 13 (the operator) | `dream.toml` is an operator OpenJarvis's own `TaskScheduler` runs; `jobs.toml` runs off `hai-scheduler.timer`; `[plugins] modules = ["background.plugin"]` -> the `notify` tool (`machine/notify.py`: one `notify` message on hai-surface's socket, relayed to every open surface; `notify-send` only when the surface is down) and the `code` tool (`coder.py`'s lane, one omp process per level, judged from the session JSONL it leaves behind) | `background/README.md`; `PROGRESS.md` BG lines |
| `hai-os/memory` | — | Spec 5 guards a/b — instruction-grade memory policy | consumed in-process by `background/dream_tick.py`'s reflection pass | `PROGRESS.md` "Memory W2" |

Not a repo: `llama.cpp` at `~/Documents/GitHub/llama.cpp` serves the local model
on `:18703` and is `hai-context`'s upstream (`HAI_CONTEXT_UPSTREAM`) — never on a
port OpenJarvis probes by default (`:8080` is `mlx`'s, and discovery there routes
inference around the proxy). The default model is Nemotron 3 Nano (RULES.md). `~/Documents/GitHub/nexus` is the archived
v0.3 prototype — read-only, never extended.

## How to change one of them

1. Read that repo's `docs/ARCHITECTURE.md` — the same shape everywhere
   (blank copy: `hai-os/docs/ARCHITECTURE.template.md`): what it owns, its
   seams, what breaks it.
2. Read the decisions cell above before proposing a different shape; the
   alternatives were already weighed there.
3. A contract change (Spec 1–5) is not a repo's to make — RULES.md, "Contracts".
4. Land it with that repo's `.conductor-check`, then one `PROGRESS.md` line.

`machine/system/system_map.py index` puts this page and every
`docs/ARCHITECTURE.md` into OpenJarvis's `KnowledgeStore` under provenance
`system:<repo>`, so the system can answer "how do I change X" about itself.
Boot order, health URLs and live state: `machine/boot/units/`, `hai-doctor`.
