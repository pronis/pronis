# A benchmark that shows what the setup unlocks

Started 2026-10-22. Follows `2026-10-22-collaborator-setup-and-setup-benchmark.md`.

The owner's question: what is the setup (skills, memoryfield, ENGINEERING.md) worth,
measured as tasks a cheap configuration could not do before and can do with it,
including a lane where Qwen3.8 both plans and executes.

## Why the current harnesses cannot answer it

- The ledger fixture saturates: every arm scores 21/21, so nothing can flip.
- `machine/bench/plan.py` reports one pass rate per variant; a task that flips from
  fail to pass is averaged away.
- `plan.py` runs `claude -p` only; the coding lane (where Qwen3.8 runs) is not a variant.
- The lane refuses an omp tier as planner (`Catalogue.pin`, `run_tier`): omp could not be
  held read-only. Running Qwen inside Claude Code instead was rejected by the owner
  (2026-10-22): the harness is too context-hungry for it.

## Method

1. Candidate tasks from real transcripts (`taskset.py`).
2. Calibration: the cheap configuration without the setup, 3 repeats, and Opus alone once
   as the ceiling. Keep the frontier: tasks the cheap run mostly fails and the ceiling
   passes. Saturated and impossible tasks (and broken graders) drop out.
3. On the frontier set, with and without the setup, 3 repeats: Opus plans and Qwen
   executes; Qwen plans and executes.
4. Report per task which flipped, and cost per solved task.

## Chunks

### 1. omp can run read-only (hai-os: `background/coder.py`, `machine/bench/sandbox.py`)

- `bwrap_argv` takes `repo_read_only`; the repo is then `--ro-bind`.
- A read-only omp run gets `read,glob,grep` instead of `OMP_TOOLS`, and the read-only
  mount: two fences, the whitelist and the kernel.
- `run_tier` and `Catalogue.pin` stop refusing an omp planner or judge.
- Done-check: unit tests on the argv; a live run on `openrouter-selfhost` asked to write
  a file leaves the repo untouched; a goal planned with `--planner openrouter-selfhost`
  yields a parsed plan.

### 2. Per-task flips and cost per solve in the report (`machine/bench/plan.py`)

- A table task by variant: passes out of runs; a column marking tasks that flipped
  relative to the first variant (the baseline).
- Cost per solved task per variant.
- Done-check: test on fixture rows with a known flip; existing tests pass.

### 3. Frontier selection (`machine/bench/frontier.py`, new)

- Reads a calibration plan's results, writes the frontier task set (cheap pass rate at
  or under a threshold, ceiling passed), and names what it dropped and why.
- Done-check: test on fixture rows covering saturated, impossible and frontier tasks.

### 4. The lane as a bench variant (`machine/bench/candidate.py`, `plan.py`, README)

- A variant with a `lane` table (`planner`, `coder`, `setup = true|false`) runs
  `coder.orchestrate` on the task's repo copy with the catalogue pinned; `setup = false`
  offers no skills and no memory hits.
- Graded by the plan's existing gate; cost from the steps.
- Done-check: unit tests with a fake runner; one live two-task run, Qwen planning and
  executing, end to end.

Chunks 1 and 2+3 touch disjoint files and run in parallel; 4 starts after both.

## Not in scope

- Qwen inside Claude Code (rejected above).
- Running the full frontier measurement here: that is the collaborator's run, with the
  README runbook.

## Status (2026-10-22)

- Chunk 1 landed (1b82a6d, 7496dca with the run-monitor work, D.91 in 8a74939). Live:
  Qwen3.8 on `openrouter-selfhost`, read-only and told to write, saw only
  read/glob/grep and left the repo clean; pinned as planner and coder it planned and
  fixed a one-bug repo for 0.06 USD; a write under `--ro-bind` fails with
  "Read-only file system".
- Chunks 2-4 landed (6043758).
- Found while preparing the live run, fixed in 0526b82: the grader was the repo's
  gate alone, which a past turn's start state already passes, so doing nothing
  scored as solved; the task set held 2100 turns for 510 golden commits. Grading is
  now fail-to-pass with a start-state check, one turn per golden commit. Of the 511
  deduplicated hai-os tasks, 276 have golden tests and can be graded fail-to-pass.
- A first paid two-task Qwen lane run (about 0.87 USD on OpenRouter) is invalid: the
  grader failed most golden patches on this box, so no row in it measures the lane.
  Fixed since then: each grade's copy is deleted (25ad190; 4110 leaked copies had
  filled `/tmp` and every later grade failed on ENOSPC), `--checks-only` and the
  golden check grade the reference patch before paying for a candidate (5272891).
  Then bd7f6f5: the copy carries its source's name and gitignored state (nested sidecars, `SOUL.md`). The grade is also
  pass-to-pass. Tests and ruff findings the gate fails on the golden patch are
  that task's baseline, because they read today's box or are lint debt the
  commit already carried.
- Live check after that fix (10 sampled tasks: 2 hai-texting, 3 hai-surface, 3
  hai-os, 2 hai-context): every golden patch passes and every start state fails,
  so all 10 are gradeable. Before it, 4 of 10 were.
- Not covered: the gate runs a candidate's code unsandboxed, with the live
  sidecars linked in; a crash during grading records a plain fail (the task drops,
  the safe direction); sidecars are linked at today's HEAD, and the baseline
  absorbs that drift rather than removing it; in a sidecar the gate stops at ruff,
  so its own pytest never runs there and pass-to-pass covers lint only.
