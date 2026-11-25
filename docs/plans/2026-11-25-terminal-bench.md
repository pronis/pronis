# Terminal-Bench on the Tiiny

The owner wants the local coding setup measured on a public benchmark, so it can be compared with published results and other agents rather than only with this repository's own tasks (2026-11-25). The model is Qwen3.6-35B-A3B on the Tiiny. The benchmark is Terminal-Bench 2.0 (89 tasks, run by Harbor), on which Qwen published 51.5 with the Terminus-2 agent. Other published results on the same version: Qwen3.6-27B with Terminus-2 at 44.9 (Vals), and Villani Code with Qwen3.6-27B at 44.0 (its own run). The real run is likely done once, so the setup is proven first.

## Chunks

1. **Dry run** (`machine/bench/terminal_bench.py`, queued for 01:00 on 11-26 until 12:00). The oracle on all 89 tasks, no model; then a probe chat with Qwen's settings; then Terminus-2 on 5 tasks the oracle passed. Done when `status.json` reads `finished` and the box's models are back.
2. **Read the dry run.** Which tasks the oracle failed (left out of the real run, and named in the write-up). Whether thinking came back and the settings took effect, read from the trial trajectories rather than the config. The context window the box reports. Minutes per Terminus-2 task, and whether each ended on its own, by its limit, or on an error. Whether any guest or job called the box during the run (`cells.py`-style check over hai-context's exchanges). Whether the evals token appears anywhere under the run's `jobs/` directory. Done when the real run's duration can be stated from measured times.
3. **Our agent on the benchmark.** A Harbor adapter for omp, which today runs on a repository on this machine and would have to work inside each task's container. Smoke it on the same 5 tasks. Done when its 5 trials end on their own and are graded.
4. **The real run**, in a window the owner picks: Terminus-2, then omp, on every task the oracle passed. Write-up in `docs/research/`.

## Constraints

- The Tiiny is used only while declared busy and otherwise idle; every model that ran before is running again after (`tiiny_bench.put_back`).
- Calls go through hai-context as `evals`, never `surface`.
- Settings are Qwen's published ones, and any difference that cannot be matched (the box's context window, its quantisation, the rest between requests) is named beside the result.

## State

- 2026-11-25 22:45: Harbor 0.27 installed; one oracle task passed in 2.5 minutes (about 0.8 GB of images). Dry run queued as `tiiny-tb-20261125-224509`, 01:00 to 12:00 on 11-26.
