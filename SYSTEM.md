# SYSTEM.md — the HAI OS map

One page, the whole composition. Every repo below sits at `~/.local/share/hai/root/<repo>` and is gated by its own `<repo>/.conductor-check`. Ports are the ones RULES.md fixes; `127.0.0.1` only. Budget: 1500 tokens (`machine/system/system_map.py`, chars/4).

| repo | port | contract | how it enters OpenJarvis | decisions |
| --- | --- | --- | --- | --- |
| `EvolveJarvis` | 8000 | the core (`jarvis serve`), fork of OpenJarvis on branch `evolve` | — it _is_ the core | `PATCHES.md` (untracked); `hai-os/BATCH.md` |
| `hai-context` | 18701 | OpenAI `/v1`; Spec 2 rule 5 token; Spec 4 rule 2 egress fence | engine `[engine.llamacpp] host = "http://127.0.0.1:18701"`, plus `[plugins] modules = ["hai_context.memory.plugin"]` → `MemoryRegistry` keys `anneal`, `memoryfield` and `hai` (the composite, the engine's `[memory] default_backend`: one write lands in one tier, a retrieve interleaves by rank, `clear` refuses); its store is named by `HAI_ANNEAL_MCP_COMMAND` on `hai-gateway.service`, this composition's own, never the owner's; `hai-memory serve` hands the `memoryfield` tier to Claude Code over MCP | `hai-context/BATCH.md` |
| `hai-surface` | 18700 | Spec 1 (AG-UI over WS) | client only — reads `/v1/agents/events`, relays `/v1/chat/completions`; no plugin | `hai-surface/BATCH.md`; `machine/SPEC1-OPEN-ITEMS.md` |
| `hai-surface/cockpit` | 18704 | none of its own — a static root over `hai-surface/cockpit/` | not a core client: `hai-cockpit.service` serves it with `machine/boot/cockpit_server.py`; the _page_ speaks Spec 1 to `:18700` | `machine/boot/README.md` service table; `PROGRESS.md` 2026-09-08 cockpit line (`bbf8875`) |
| `hai-senses` | 18702 | Spec 2 (ingest, EXTERNAL taint at the door) | `[plugins] modules = ["hai_senses.plugin"]` + `[channel] enabled = true, default_channel = "senses"` → `ChannelRegistry` key `senses`; reached through the gateway's `PYTHONPATH`, never installed into that venv; `matrix.plugin` stays out of `modules` (outside `src/`) | `hai-senses/BATCH.md` |
| `hai-hands` | — | Spec 3b (desktop control) | addon; MCP server, stdio, `uv run --directory <repo> hai-hands`; input tools carry `destructiveHint` | `hai-hands/BATCH.md` |
| `hai-texting` | 18707 | Spec 4 (messaging corpus); Matrix | `KnowledgeStore` rows `texting:<platform>` through the fork's `ObsidianConnector` + `IngestionPipeline` | `hai-texting/BATCH.md`; `hai-texting/RUNBOOK.md` |
| `hai-research` | — | Spec 5 (LLM-Wiki, learn-before-do) | models only via `:18701`; `hai-research verdict` answers can / learn-first / escalate to `background/`'s dispatcher, which launches agents through `coder.run_tier`; the addon's `[engine] plugins` -> the `research` tool, which asks hai-surface's gateway; the plugin stays importable in the engine's venv (never `.cli`/`.synth`: trafilatura) | `hai-research/BATCH.md` |
| `hai-voice` | `:18714` STT | OpenAI `/v1/chat/completions`; Blueprint slot 10 | per-turn CLI against the gateway; idle job `voice-transcribe` in `background/jobs.toml` | `hai-voice/BATCH.md` |
| `hai-os` | — | composition root: contract tests, boot, doctor, installer, policy, evals, constitution | writes the engine config, the `[plugins]` + `[channel]` pair and the trust dial's approval bars (from `--trust`, default assistant, rendered by background/trust.py) on a fresh config, and prints each to paste in on an existing one (`machine/install/install.sh`); `machine/boot/units/hai-gateway.service` carries the `PYTHONPATH` naming every checkout whose plugin the engine imports; `machine/boot/units/*` bring the set up under `hai.target` | `BATCH.md`; `machine/THREAT_MODEL.md`; `machine/*.md` |
| `hai-os/background` | — | Blueprint slot 13 (the operator) | `dream.toml` is an operator OpenJarvis's own `TaskScheduler` runs; `jobs.toml` runs off `hai-scheduler.timer`; `[plugins] modules = ["background.plugin"]` -> the `notify` tool (`machine/notify.py`: one message on hai-surface's socket, relayed to every open surface; `notify-send` only when it is down) and the `code` tool (`coder.py`'s lane: one omp process per level, judged from its session JSONL) | `background/README.md`; `PROGRESS.md` BG lines |
| `hai-os/memory` | — | Spec 5 guards a/b — instruction-grade memory policy | consumed in-process by `background/dream_tick.py`'s reflection pass | `PROGRESS.md` "Memory W2" |

Not a repo: `llama.cpp` at `~/Documents/GitHub/llama.cpp` serves the local model on `:18703` and is `hai-context`'s upstream (`HAI_CONTEXT_UPSTREAM`) — never on a port OpenJarvis probes by default (`:8080` is `mlx`'s, and discovery there routes inference around the proxy). The default model is Nemotron 3 Nano (RULES.md). Search: SearXNG in Docker, `:18711` (D.100). `~/Documents/GitHub/nexus`: archived v0.3, read-only.

## Core and addons

Core is the rest. An addon is a feature with a `hai-addon.toml`, usually its own repo, that a box switches on or off in the Marketplace. `machine/addons/addons.py` is the one seam: `catalogue.toml` lists the supported ones, `~/.config/hai/addons` holds the enabled ids (no file: the `default = true` rows), and `contributions` says what they add: units (a `hai.target` drop-in), jobs, engine plugins (`PYTHONPATH` env file), panels, surface handlers. Core never imports an addon. Guide: `docs/addons.md`.

## How to change one of them

1. Read that repo's `docs/ARCHITECTURE.md` (blank: `hai-os/docs/ARCHITECTURE.template.md`): what it owns, its seams, what breaks it.
2. Read the decisions cell before proposing a different shape; the alternatives are weighed there.
3. A contract change (Spec 1–5) is not a repo's to make — RULES.md, "Contracts".
4. Land it with that repo's `.conductor-check`, then one `PROGRESS.md` line.

`machine/system/system_map.py index` (job `docs-index`, hourly) puts every HAI OS markdown file into OpenJarvis's `KnowledgeStore` under source `hai-os-docs`, each box from its own checkout (D.97). Boot order, health URLs and live state: `machine/boot/units/`, `hai-doctor`.
