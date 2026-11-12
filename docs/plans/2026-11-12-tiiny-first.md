# Tiiny first: no Nemotron on the owner's laptop, and how well HAI OS uses the Tiiny's Qwen

The owner, 2026-11-12: "move the system to using [the Tiiny] instead of nemotron and then run some benchmarks with it comparing our use of the qwen with other tools like bare omp and fixing everything"; "make nemotron not even get loaded on this pc".

## Done so far (2026-11-12)

- Box-local drop-in `~/.config/systemd/user/hai-llama-server.service.d/off.conf` (`ConditionPathExists=/nonexistent/hai-local-model-off`): systemd skips llama-server, seen live ("skipped, unmet condition"). Documented in `docs/models.md`.
- `~/.openjarvis/config.toml` `[intelligence] default_model` and `fallback_model` = `any-local` (were the Nemotron GGUF; an engine turn woke it at 10:03:45).
- hai-surface 89839b9: `llm.complete` with no pick asks `any-local` (Morning text, reply drafts).
- hai-os a632eb1: the tier ladder and selection order start at `ctx-any-local` / `any-local`.
- hai-context 393956e: plain `/v1/models` answers 200 `any-local` when the card is down and a box is configured, so the engine's health probe passes. Gate OK. **Needs a hai-context restart to go live** (wait 5 min with no new `guest_usage` row and an idle `/v1/guests/queue`); until then `hai-gateway` loops "Requested engine 'llamacpp' is unavailable for model 'any-local'".

- Chunk 1 seen live (10:31-10:33 local): hai-gateway active once a peer's guest-app test engine freed :8000; no Nemotron process (only the nomic embedding server on :18716); an `evals` chat on `any-local` answered "ready" in 0.7 s straight through hai-context and "17*23 = 391." in 15.7 s through the engine, both with exchange upstream `http://172.16.242.13/...#Qwen/Qwen3.6-35B-A3B`; `/v1/models?shared=boxes` lists the Tiiny's 4 models. The engine's `/v1/models` probes still start `hai-llama-proxy.service`, which logs "Connection refused" and exits; llama-server itself is skipped.
- Chunk 2 done (`run4.json`, measured from this laptop through hai-context to the Tiiny over USB, 10:34-10:37): Qwen3.6-35B-A3B 23.6 tok/s generated and 56.8 prompt tok/s (run3: 26.2 and 54.0, one speed sample each), reference cases 35/36 over 3 samples (run3: 55/60 over 5), tool call 3.0 s (run3 2.9 s); it was already running, and `put_back` relaunched it in 12.1 s. No regression from routing everything through `any-local`.
- Chunk 3 needed a bare-omp variant kind: `agent = "<tier>"` in a plan (`machine/bench/candidate.py` `AgentCandidate`, test `test_agent_variant.py`). Plan and 3-task set in `~/.local/state/hai/tiiny-bench/agentic/` (hai-texting commits 44ace2d, b62a081, 8c1713c: the smallest with 2-3 files and 20-30 diff lines).

- Chunk 3, first defect (fixed, d81a94a): the bench's grading sandbox could not find uv where every sidecar gate calls it (`$HOME/.local/bin/uv`, HOME a tmpfs), so all three hai-texting golden patches graded as failed and no model cell ran. Second limit (README only): hai-texting, hai-senses and hai-research depend on `../EvolveJarvis` by path and grade against today's checkout, so their older commits fail `uv sync --locked`. The task set was rebuilt from path-free sidecars: hai-hands 6686520 and 014a041, hai-voice 1374a10, hai-context 56a46a2. Rerun launched 10:45 local as unit `tiiny-agentic-bench`; hai-hands 6686520 grades golden True, start False. During the run, the owner's `scheduler` jobs share the Tiiny, so wall-clock figures include that contention.
- That run is void: the Tiiny dropped off USB at 11:00:32 local ("device not accepting address", port power cycle failed) during the first lane-setup planner step, and every later cell ran against no model (kept as `results-tiiny-unplugged.jsonl`). It showed two defects. First, the lane retried a crashed planner run as if it had sent a bad plan, and reported "the reply holds no JSON object with `tasks`": about 27 minutes per cell. Fixed in hai-os 3d67215, which now stops with "the planner run failed: …". Second, `any-local` with no box falls through to this laptop's switched-off card, and 2170 chats came back "upstream http://127.0.0.1:18703 unreachable". Fixed in hai-context, which now says no AI box is reachable and this computer runs no model; hai-context was restarted 14:49 local, and the fix is covered by a test but not yet seen live. A third fix makes prettier skip `.pytest_cache`, which failed the hai-context gate after a local test run. omp itself retries an unreachable upstream for about 13 minutes per run; that is omp's own behaviour and was not changed.
- The owner power-cycled the Tiiny. The run was relaunched at 14:50 local on the same plan, as unit `tiiny-agentic-bench`.

## Chunks

1. **Live check.** hai-context restarted on 393956e; `hai-gateway` active; no `Nemotron` process; a cockpit-path chat as `evals` on `any-local` answers from the Tiiny (exchange row upstream = the box); the header lists the Tiiny group. Done when all four are seen.
2. **Micro-bench, rerun.** `EvolveJarvis/.venv/bin/python machine/scripts/tiiny_bench.py Qwen/Qwen3.6-35B-A3B --out ~/.local/state/hai/tiiny-bench/run4.json` (unsandboxed; it puts back what ran). Compare with run3 (2026-11-09: 26.2 tok/s generated, 54 prompt/s, 12/12 reference, tool call 2.9 s). Done when run4 is written and compared.
3. **Agentic comparison** on the same Qwen on the Tiiny, through `machine/bench/plan.py` (README "The coding lane as a variant"): `lane = {planner = "any-local", coder = "any-local", setup = true}` against `setup = false`, plus **bare omp** (one `omp -p` with the task prompt and the `hai` provider's `any-local`, no lane, no skills). If plan.py has no bare-omp variant kind, adding one is its own sub-chunk with a test. Small first: 2-3 tasks from `taskset.py --from-commits`, `repeats = 1`, then scale if the numbers are readable. Done when `report.md` exists for all three variants.
4. **Fix what the runs show**, each with a test that fails before, committed separately.

## Constraints

- Before loading or stopping a Tiiny model: no owner or peer job using it (`/v1/guests/queue`, exchanges in the last minutes); afterwards what ran is running again.
- Live checks authenticate as `tokens/evals`, never `surface`.
- Commit with pathspecs; peers are active in hai-os.
