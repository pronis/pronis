# The best way to code on a local model: the night of 2026-11-16

The owner, 2026-11-16 22:20-23:00: "run more tests on the tiiny with previous commits that were done with claude to really get to the bottom of why the new context limit does not help it more than it should and find a way to really make the system actually freaking work for coding"; "come back to me tomorrow with a full report of what the best way to run code on a local model is, spare no efforts on this, and write out the results in obsidian alongside the thing from download which you should put in the hai os folder"; "also do some tests to see how to make it able to find bugs (and maybe fix them) within hai os itself from indications"; "make sure it can all work from the coder or omp-hai for new users basically, or called from the cockpit".

His material: `~/Downloads/I saw there was a harness that helped opus 4.8 rea.md` (an AI research chat on local-model harnesses). Its claims were checked against primary sources in `docs/research/2026-11-16-local-coding-harnesses.md` (uncommitted when written; commit it with this plan's first result).

## What is known before the night

- 131k vs 32k (`docs/plans/2026-11-12-tiiny-first.md`, window1): 11 of 16 at 131k over two runs against 7 of 8 at 32k from one; every pass faster. Of Qwen3.6's 7 failures over the night and window1, 3 were ruff findings the agent never saw (its test helper `background/run_tests.py` runs pytest only, while the grade includes the repo's ruff), 2 were partial fixes, 2 were the lane judge rejecting.
- Thinking was off: omp sends `enable_thinking` at the body's top level, llama.cpp reads only `chat_template_kwargs`, and hai-context's `BoxLane.wire` adds `enable_thinking: false`. 252 of 252 Tiiny coding calls on 2026-11-16 returned no reasoning. No sampling was sent (server defaults), and replies were capped at 4096 tokens.
- hai-os 5c1cf7c: a tier's `[omp_model]` table lands in its model entry (`maxTokens`, `compat.thinkingFormat`, `compat.extraBody`); bench-only tier `tiiny-think` = `tiiny` + thinking on (qwen-chat-template), temperature 0.6, top_p 0.95, top_k 20, maxTokens 16384. Seen on the wire: a direct thinking-on call returned 4121 chars of reasoning, 1597 tokens, 67 s for a one-line question.
- Research verdicts: the 1360-run harness benchmark is real (Pi 123/160, Qwen Code 120/160; Qwen3.6-35B-A3B + Qwen Code 15/16, run with thinking OFF at 131k); Pi > OMP 20/30 vs 17/30 was on a cloud DeepSeek, weak for us; little-coder's numbers are self-reported; Villani has no headless mode (skip). Qwen's coding-in-thinking sampling: temperature 0.6, top_p 0.95, top_k 20, presence_penalty 0.

## Task set

`~/.local/state/hai/tiiny-bench/agentic/claude1/`: `taskset-claude.json` holds the 179 commits co-authored by Claude in hai-hands, hai-voice and hai-context (path-free sidecars) that changed a test file; `taskset-candidates.json` is 17 of them (8-80 diff lines, at most 4 files, not the 4 used before), graded start/golden by `checks.toml` into `checks.jsonl` (unit `claude1-checks`).

## Chunks

1. **Run A, thinking.** `claude1/runA.toml`: `agent = "tiiny"` vs `agent = "tiiny-think"` over the gradeable candidates (`max_tasks = 10`), `repeats = 1`, results into the same `checks.jsonl` so the checks are reused. Launched by `claude1/after_checks.sh` as unit `tiiny-claude1-a`. Done when `report.md` exists; read each failure for its environment first (void vs model).
2. **Lint in the agent's loop.** `background/run_tests.py` also runs the repo's ruff on the files changed against HEAD and prints its findings, failing the run when there are any. Test first (fails before). Then the agent sees what the grade sees.
3. **Run B, harness.** A bench variant kind for an external harness (Qwen Code `@qwen-code/qwen-code`, Pi `@earendil-works/pi-coding-agent`), run in the lane's bwrap sandbox with only hai-context's port bridged, telemetry and update checks off, config written per run into a throwaway HOME. Same tasks as run A, the better thinking setting. Install into an isolated npm prefix, after checking each package's publisher and version (research file).
4. **Run C, bug finding from indications.** Tasks from `fix` commits whose prompt is only the symptom (what the owner would report), never the fix: written per task by reading the commit's message and test, kept to what a user sees. Two modes: diagnose read-only (graded by whether the named file and function match the golden diff) and fix (graded fail-to-pass as usual). Best config from A/B.
5. **Ship the winner to every path.** Whatever wins becomes what `any-local` (the lane's coder, Talk tabs through omp-hai, the cockpit's `code` tool) uses on a box with a model box: the `hai-surface/omp-hai-models.yml` template and `background/tiers.toml`, installed by `install.sh` for a new user, with a test. Not bench-only.
6. **Report.** In the private vault's HAI OS folder (find it in `Vault Map.md`), beside a copy of the downloaded research chat: what was tested, the numbers per variant with how many runs, what is noise, what to run, and what is still unknown. Written for a reader arriving cold.

## State (23:15)

- Chunk 1: run A runs as unit `tiiny-claude1-a` (from 22:41, after the first watcher was relaunched: it lacked `HAI_TOKEN`, so every omp call would have been refused). Unit `tiiny-claude1-chain` (`claude1/chain.sh`) stops it once its first 6 tasks have both cells, renders `reportA6.md`, then runs B, then C.
- Chunk 2 done: hai-os b482c95, `run_tests.py` lints the files changed since HEAD and fails on new ruff findings; verified inside bwrap. Run A's cells already use it (the file is mounted at run time), so A measures thinking with the lint fix on both sides.
- Chunk 3 done: hai-os 32eefb1, `harness = "qwen-code" | "pi"` on an `agent` variant (`machine/bench/cli_agent.py`), Qwen Code 0.27.4 and Pi 1.5.2 in `~/.local/share/hai/harnesses/`, both fixed a toy bug live in the sandbox. Run B (`claude1/runB.toml`) keeps run A's plan name so A's omp cells are reused, and adds Pi and Qwen Code on the `tiiny` tier (thinking off, as in the published benchmark), 6 tasks.
- Chunk 4 code done: hai-os 2fea4a8, a task record's `prompt` replaces the commit message. `claude1/taskset-symptoms.json` holds 12 `fix` commits told as symptoms (`symptoms.json`, written by a subagent, read by me); checks-only grading runs as unit `claude1-checksC` into `symptoms.jsonl`; run C (`claude1/runC.toml`, omp `tiiny` vs Pi, 8 tasks) runs after B. The file precision/recall columns say whether an agent found the right place when its fix fails.
- 23:10: cut to A 4 tasks, B 4, C 6 (unit `tiiny-claude1-chain2`, `claude1/chain2.sh`, report `reportA4.md`): A's first thinking-off cell took 23 min, so 6/6/8 would have run past noon. That cell failed on a hidden-API mismatch (right fix, but the test calls a function the prompt never names), so failed cells are classed API mismatch / partial / wrong in the report.
- Prompt cache: a request from another caller between two agent turns resets the Tiiny's cache (cache_n 0, a 13-18k prompt re-read in 25-30 s instead of about 1 s); tonight the owner's `prospect-news` job (up to 1 h from 22:55) interleaves with A. Over the day's 1718 bench calls 1552 hit the cache, and generation (about 24 tok/s) took twice the prompt-reading time.
- The research chat is copied into the vault at `Work/Plans/HAI OS/HAI OS Research/Harnesses for local models (research chat 2026-11-16).md`.
- Time: hai-context paces every Tiiny request (D.127: one at a time, then a rest as long as the request took), so the box works at most half the wall clock and parallel runs gain nothing. Every wall time tonight includes that rest.

## Constraints

- The Tiiny is used only while the owner and peers are not using it; bench calls go as background; every model that ran is running again after (`tiiny_bench.put_back`).
- hai-context and the gateway are never restarted by hand while a `tiiny-*` unit runs.
- Commit with pathspecs; peers are active.
