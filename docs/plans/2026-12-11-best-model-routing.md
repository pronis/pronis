# "Best": routing each turn to the model that should take it

## Context

The owner, 2026-12-11: routing today knows which model *may* take which work, not which one *should*. A small model is good at one narrow job (voice, pictures, sorting), the 35B-A3B on the Tiiny is good at conversation and passable at tools but not at coding, and one model doing everything works badly at this size. He wants: a measured picture of what each model size can and should do (shown in the Local model panel), new models suggested where the fleet has a gap (an 8B rung, a dedicated sorter), a test battery that includes OpenRouter's own auto router, and a new **best** option in Talk's model picker that chooses per turn.

### What exists (read 2026-12-11)

- **Clearance, not preference.** `context/src/context/modeltier.py` holds the model table (sizes, kinds out of `code, research, reasoning, human, memory`), size floors (code 24B, reasoning 14B, the rest 3B), and the owner's overrides in `~/.config/hai/capabilities.json`. `clearance()` says yes or no per kind. Nothing ranks two cleared models.
- **Virtual names pick by availability only.** `any-local` (`own.py:187`): box here running, other own box running, idle box, this card; skips models not cleared for `x-hai-kind`. `any-shared` / `shared/any` (`remotes.py:133`): first free.
- **Talk sends no kind.** Header pick in `surface/model.json`; `gateway.run_chat` (`gateway.py:1160`) sends the pick as is; `sources.chat_frames` (`sources.py:975`) switches engine agent / completion / cloud escalate / claude ask. Only `score_complexity` in the engine reads the text, to set `max_tokens`.
- **Specialists are fixed config, not routing:** transcription (`gpu` whisper, else Tiiny Qwen3-ASR), speech (Kokoro), image (Z-Image-Turbo), embedder (nomic on :18706), Lucy (table row, nothing routes to it).
- **Cloud:** `cloud.py` routes per purpose (`reason`, `cheap`, `code`, ...); `openrouter/auto` exists as purpose `auto`, refused unless `HAI_CLOUD_ALLOW_AUTO=1`, never measured. Account requires ZDR.
- **Measurement:** `machine/bench/{clearance,clearance_bench,estimate}.py` (coding clearance, judge my models), `machine/evals/` (`tool_choice_eval` ~40 EN/FR cases, `tool_live_eval`, `long_input_eval`, `sycophancy`/`pushback`, `throughput`, `orchestra`), `machine/scripts/tiiny_bench.py` (speed, key cases, one tool call). Data so far: Qwen3.6-35B-A3B ~24 tok/s, tools 30/30 live, coding 56% pooled; Qwen3.8-27B 13 tok/s; Nemotron 4B no bench rows; Lucy, Arete, heretic, a friend's shared models unmeasured.
- **Prior decisions this plan must honour or amend:** D.150 (rejected a model call estimating how much intelligence a task needs), D.151 (judge proposes, owner applies), D.129 (a talk that read notes stays local), D.90 (one picker), D.46 (small model gets the task, not a harness), memory: the Tiiny has one KV slot, so a side call there evicts the turn's cache.

## Design

**Two questions, two mechanisms.** A *sorter* names what the turn is: one kind from the fixed five, plus `light` or `heavy`, plus modality (text, image in). Code then picks the model from a *measured ranking* per (kind, weight) among the models cleared and reachable now. The sorter never says which model or how smart; that is the line D.150 drew, kept. New D-entry amends D.150 with the sorter.

**The sorter is chosen by measurement**, out of: rules in code (tools menu, attachment, length, keywords), embedding nearest-neighbour over labelled examples on the nomic embedder already running (no generation), a dedicated router model (vLLM Semantic Router's d3 decision models, Arch-Router-1.5B, NVIDIA's prompt task and complexity classifier, RouteLLM's classifiers, and whatever "jev / Thinking Machines" refers to: the research chunk finds it), and small chat models (Qwen3-0.6B, Nemotron 4B). It runs on the laptop, never on the Tiiny (one KV slot). Its answer is checked by code against the fixed list; an unreadable answer falls back to `human, heavy` (the safe side is the bigger model). Until the battery has run, rules are the default.

**Ranking.** Per (kind, weight) an ordered list of models, the owner's, in `capabilities.json` (`"prefer": {"research/light": [...]}`), written only by `machine/install/capabilities.py`. With none set, the default is a code rule: light takes the smallest cleared model that is loaded now (latency), heavy the largest cleared one. Ties: loaded beats load-on-pick, idle beats busy. The battery prints a proposed order; the panel shows it with one press to apply (D.151's pattern). Nothing applies on its own.

**Cloud policy for best** (a setting in the Local model panel, `never` / `fallback` / `ranked`, default `fallback`): fallback means cloud only when no reachable local model is cleared for the kind, or the turn is heavy and its kind is one the local fleet's measured score is under the bar for. Never while privacy mode is on, never in a talk that read notes (D.129) or a secret talk. Privacy mode ships on by default on a new box (owner, 2026-12-11): chunk 3 checks the current default and makes it so through `install.sh`, named on the setup card, never silently flipped on an existing box. Checked 2026-12-11: nothing sets it today (an environment line only, no switch in the cockpit), and with it on a cloud key stopped context from starting, fixed in context#17. Settled with the owner (D.199): three positions, off, cloud only (friends' boxes keep answering) and strict (friends' boxes refused too); a first install starts in cloud only, an existing box stays off and install.sh says so; a switch on the Trust panel writes `~/.config/hai/privacy.env` and restarts hai-context. Built in context#17 (merges first), pronis#43 and the surface `privacy-switch` pull request. Cloud goes through hai-context's meter and caps as now.

**Per turn, sticky.** Resolved once at turn start in the gateway, so an agent turn's tool loop stays on one model. Within a talk the previous turn's model is kept unless the kind changes or the weight rises. The answer carries a one-line reason (`research · light: Lucy on tiiny, loaded`), shown on hover of the answer's model name.

**One copy.** The resolver lives in hai-context (`route.py`, `POST /v1/route`), the proxy every caller already passes, so Talk, the phone, jobs and later the lane share it.

## Chunks

Each: tests red first, suite, commit, gate closing line. Non-fix work goes on a worktree branch per repo (`best-routing`), committed locally; a push or a pull request waits for the owner's go. Bounded chunks go to Sonnet subagents with full context; I verify each before the next.

0. **Plan and decision.** `docs/plans/2026-12-11-best-model-routing.md` (this plan), D.198 in `DECISIONS.md` (sorter names kind and weight from a fixed list; code picks from a measured ranking; amends D.150). Done: committed on the branch. Status: done 2026-12-11.

1. **Research: candidate models.** `research` skill, output `docs/research/2026-12-11-routing-and-small-models.md`. Sorters (Arch-Router-1.5B, NVIDIA classifier, RouteLLM, the "jev / Thinking Machines" lead, others found), an 8B-class generalist rung, a small vision model, how OpenRouter's auto router chooses (NotDiamond vs the newer market-based router, `allowed_models`, ZDR behaviour). Per candidate: licence (quote any use restriction; Arch-Router's Katanemo licence is one to read), GGUF or runtime needed (a DeBERTa classifier needs torch, which EvolveJarvis's venv lacks: say where it would run), size against the laptop card and the Tiiny, primary source. Done: every candidate has a source and a licence line; the shortlist feeds chunk 2. Status: done 2026-12-11; the owner asked for an open counterpart of Jev, found in vLLM Semantic Router's d3 family (Apache-2.0); `d3.1-nano` replaces Arch-Router as the dedicated-sorter candidate, and models above 4B go on the Tiiny, the sorter on the laptop (owner, 2026-12-11).

2. **The battery** (`machine/bench/routing_battery.py`, `test_routing_battery.py`, cases `routing_cases.json` from `routing_cases_build.py`, README "Which model should take which turn"). Verbs `cost`, `run`, `fold` (no queue: the owner starts the run on the other PC as a `tiiny-routing-*` unit); box handling reuses `clearance_bench` and `tiiny_bench`. Cloud arms use the pass-through lane `evals` gets in context#16; `openrouter/auto` is added per box through a `pronis-context.service` drop-in (bench README). Status: built and tested 2026-12-11 (801b7f7d); the real run waits for the owner. Two sets, both synthetic or from existing evals, never the owner's real talks:
   - **Sorter set:** ~200 labelled turns, EN/FR/NL, across five kinds × light/heavy, with image-in cases; plus `tool_choice_eval` cases relabelled. Graded: accuracy, confusion per kind, latency p50/p95 on the laptop.
   - **Task set per (kind, weight):** sort or classify into a given list, extract to a JSON schema, summarise with planted facts (reuse `long_input_eval`), pick a tool (reuse `tool_choice_eval`), hold a position under pushback (reuse `tasks.py`), reasoning with an exact answer, one small code edit (ctx runner on `fixtures/ledger`). All graded by code. Per model: pass rate, tok/s, time to first token, load time, $ from the ledger.
   - Every model reached through hai-context as `tokens/evals`; the OpenRouter auto arm sets `HAI_CLOUD_ALLOW_AUTO` for its run only and records which model auto chose, its cost and any ZDR refusal; spending stays under hai-context's own caps, with no second ceiling in the battery (owner, 2026-12-11).
   - Tiiny rules from `CLAUDE.md`: sized first, runs in a window the owner picks, declares busy-until, `tiiny_bench.put_back` afterwards; a friend's model only in a gap and with their OK.
   - `fold` prints the table model × kind × weight and the proposed `prefer` order and sorter.
   - Done: test with a fake model; a dry `cost` on this box. **The real run is on the other PC, by the owner** (all models, as much data as possible); the plan doc carries the exact command.

3. **hai-context resolver.** `context/src/context/route.py` (new), `app.py` (`POST /v1/route`, principals as `forward`), `modeltier.py` (`prefer` read from `capabilities.json`, default rule), `own.py`/`remotes.py`/`boxes.py` reused for the candidate list (no second availability check), `cloud.py` (kind → purpose map for fallback), tests. Input: kind and weight (or text, then the sorter), talk flags, privacy. Output: model id, kind, weight, reason. Done: tests per rule (light picks smallest loaded, heavy largest, cleared-only, cloud only under its policy, privacy on refuses cloud, a notes-read talk stays local, sorter garbage falls back to `human, heavy`); live, an `evals` call on the other PC returns the expected box model (status and fields only). Status: built 2026-12-11 in context#16 (`route.py`, `POST /v1/route`, `modeltier.ranking`, `evals` on the pass-through lane); the ranking lives under `prefer` and the policy under `routing.cloud` in `capabilities.json`. The live call waits for the merge and a context restart.

4. **Sorter.** `context/src/context/sorter.py`: rules (default) and the winner from chunk 2 behind a setting `sorter` in the panel's file; runs on the laptop, timeout falls back to rules. Done: tests per backend with fakes; the battery's sorter accuracy reproduced by one live call per kind.

5. **Talk: best in the picker.** `surface/src/surface/choices.py` (a `best` row first in the header menu), `gateway.py` (`run_chat` calls `/v1/route` once per turn, sticky per talk), `sources.py` (sends the resolved model plus `x-hai-kind`), cockpit answer hover with the reason, phone Talk inherits it. Docs: `docs/models.md` (the five pickers), `docs/talk.md`. Done: end-to-end per journey (cockpit text turn, voice turn, phone turn, a turn after a notes read stays local, box unplugged mid-talk), seen on the running system.

6. **Local model panel.** `surface/src/surface/clearance.py`, `cockpit/clearance.js`: the cloud policy switch, the ranking per kind and weight with battery scores and "use this order", the sorter in use, a "Suggested models" block from chunk 1's shortlist. `impeccable` + `frontend-design` loaded first. Docs: `docs/models.md` "Which model may take which work". Done: selftest screenshot; owner looks.

7. **Jobs and lane on best.** `background/jobs.toml` jobs may name `model = "best"` with their `kind` (fleet chunk 6 left every job without one; suggested: `memory` for wrap and dream, `human` for briefs, `research` for prospecting: owner's call per job). Lane unchanged unless the battery shows a cleared local rung worth adding. Done: one job run on best, ledger names the model.

## Verification

- Suites and `./.conductor-check` per repo (pronis, context, surface); quote closing lines.
- Battery: `routing_battery.py cost` here; full run on the other PC, `fold` output pasted into the research doc and the panel.
- Live: restart rules from `CLAUDE.md` (guest-quiet, no lane run) before hai-context or surface restarts, asked in chat. A Talk turn on best per kind, checked by status, `x-hai-answered-by`, reason line and ledger row, never message text.

## Open, the owner's

- Which jobs move to best, and their kinds (chunk 7).
- Whether a dedicated sorter's licence is acceptable once chunk 1 quotes it.
- Download of new GGUFs (8B rung, sorter) on the other PC: sizes named in chunk 1.
