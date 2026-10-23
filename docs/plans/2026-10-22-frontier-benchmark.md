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
- After that live check, grading got faster and more legible (80ee155, dcf2ec4).
  - In a repo without its own `pyproject.toml`, the golden tests run before the
    gate, so a hai-os start row takes seconds instead of about 90 s.
  - The grader's checkout no longer leaks into `tree_dirty`.
  - Each row keeps the tail of whatever failed the grade (`gate_tail`) and of
    the lane's reason for stopping (`candidate_tail`).
- A lane cell now costs what hai-context's ledger grew by, plus the Claude
  tiers at list price (ffb3d58). The omp steps' own estimate had read $1.94
  where the ledger grew by $1.23. On the next run, rows summed to $1.79 against
  a ledger delta of $1.76 plus the Claude judge and clean-up.
- A second paid two-task Qwen run (lane-live-2, $1.76 in the ledger) found why
  the Qwen planner produced no plan on 801c0850: its thinking counts against
  omp's `maxTokens`. At 8192 tokens, the planning turn ended twice on `length`
  mid-thought, and the planner timed out after about 15 minutes per attempt.
  - The cap is now 32768 (hai-surface a40464d; OpenRouter allows 65536).
  - The lane reads the shipped catalogue rather than the installed
    `~/.omp` copy, which install.sh never refreshes (ebf3731).
  - Rerun live: the planner wrote a plan on its first attempt in 404 s, the
    executor touched 3 files, the judge kept the work, and the golden tests
    still failed. That cell is a real lane result, not a harness fault.
  - On 28d3aa2a both cells planned and executed; the judge rejected the
    work. The golden commit is a large feature, the kind of task
    calibration should drop.
- Lane cells take 19 to 36 minutes and $0.20 to $0.73 each (five cells), so a
  frontier run over many tasks with 3 repeats takes days, not hours, and
  should start from a small `max_tasks`.
- Not covered: the gate runs a candidate's code unsandboxed, with the live
  sidecars linked in; a crash during grading records a plain fail (the task drops,
  the safe direction); sidecars are linked at today's HEAD, and the baseline
  absorbs that drift rather than removing it; in a sidecar the gate stops at ruff,
  so its own pytest never runs there and pass-to-pass covers lint only.

## Two task sources (2026-10-23)

The owner chose both, with the shared one as the default.

- **Shared HAI OS tasks** (`taskset.py --from-commits`): every commit of hai-os
  and its sidecars up to `COMMITS_UNTIL` that changed a test file. The parent
  is the start, the commit the golden patch, and the message's subject and
  first paragraph the prompt. Everyone who runs HAI OS builds the same set, so
  results compare across people. On this box at the 2026-10-23 cut-off: 807
  tasks (hai-surface 302, hai-os 275, hai-context 78, others 152), 995 commits
  rejected for changing no test. A golden test is now a file pytest collects
  (`test_*.py`, `*_test.py`): the old rule ("test" in the name) also took
  `cockpit/selftest.py`, a script pytest never collects, so 159 hai-surface
  commits touching only it had a grade that could not pass. A commit message explains the change, so these
  prompts read easier than real requests; with-setup against without stays fair.
- **Personal tasks** (`taskset.py ~/.claude/projects`): the owner's or a
  collaborator's own past turns. The truer test, but private and not
  comparable between people.
- Live checks-only on commit tasks: hai-os 3 of 3 gradeable; hai-surface 2 of
  3. Both hai-surface golden failures seen so far (b6afea0b, 9cbba49d) were a
  browser leg (`FAIL: integration`, `FAIL: cockpit`) with every named test
  passing; the integration leg alone passed on the same tree. The gate runs its
  legs in parallel and the browser legs flake under that load. A golden flake
  only drops the task; a candidate flake would score a solve as a fail. Fixed
  three ways. hai-surface's checks lost five test-side races and bounds
  (54894af); before the fix 2 of 5 sequential gate runs flaked, after it 4
  of 5 were clean, and the fifth was the last race, fixed in the same
  commit. The grader reruns each failed browser leg alone, since task trees
  older than that fix still carry the races; a leg that also fails alone
  fails the grade, even when python's named failures are baselined. A hang
  is capped: the gate kills a leg after 900 s (90f121b), and the grader
  kills a gate or golden-test run after an hour and fails its grade
  (8c2449a). The music check once deadlocked in GStreamer for 1 h 49; its
  cause is open, and a recurrence now prints every thread's stack. Also
  open: one live run showed the Messages view at the overlay's full size
  (ce6b935 records every size it reports). It did not recur in 57 runs of
  the Messages check alone (12 idle, 45 under 18 busy loops); one of those
  showed the full size briefly before the frame's, and in 30 runs that
  logged GTK's allocation the view was always given the frame's size.
  Reloading the hidden view before showing it is not the cause: with the
  show delayed 1.5 s, the page kept its old size and then took the
  frame's. The same loaded runs found a second flake, fixed in d5758fd:
  the check's window search could return the previous run's closing window.
