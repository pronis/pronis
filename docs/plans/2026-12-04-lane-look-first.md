# Plan: the coding lane looks for an existing project before it builds from nothing

**Date:** 2026-12-04 · **Area:** the coding lane (`background/coder.py`, `docs/coding-lane.md`) · **Status:** approved by the owner on 2026-12-04 ("agreed on the 4 step stuff for the lane"); chunks 1 to 4 built in pull request #3 (D.184), the lane 8 rerun not yet

## Why

A goal run on an empty repository starts from nothing every time. In the lane's greenfield test (`docs/research/2026-12-02-pbr-greenfield-harnesses.md`), none of the first seven runs produced a working program; each began from an empty folder, and its first task was writing the setup code that permissively licensed projects already contain (a thousand lines before the first build, by the research page's count). A person starting the same project would search first, as the owner's `batman-new` skill makes Claude do: does it exist, can it be used or forked, or is building justified.

The owner's direction (2026-12-04): the local model does that search itself, as part of the lane, and no cloud reasoning comes in until every lane option has been tried. A proposal where the planner names a project to fork was rejected for that reason: the local model searches, code checks what it found.

## The four steps

1. **Code triggers it.** A goal run whose repository is empty at its base (only `git init`ed, so its branch starts from the empty commit of `add_worktree`, or holding nothing but a README, a LICENSE and git's dotfiles) runs a look step before the planner, every time. A run on a repository with code never does.
2. **The local model searches.** The look step runs on the planner's tier when it is `omp` (the Tiiny's local model today), else on the pinned coding tier when that is, read-only, with the internet: omp's keyless `web_search` and GitHub's unauthenticated search API (`https://api.github.com/search/repositories?q=…`, through its fetch tool). Its prompt carries `batman-new` step 1 as its skill, vendored into the repository so every box has it (the plugin is the owner's own, so copying it is fine), and says what it can reach and what it cannot.
3. **A fixed answer, checked by code.** The model replies with one JSON object: three candidates, each `{url, licence, covers, lacks}`, a verdict `USE`, `FORK` or `BUILD`, and the chosen URL. Code then checks every claim it can: each URL resolves; for `USE` or `FORK` the chosen URL is one of the three and is a GitHub repository, whose licence code reads from GitHub's API (never from the model) and finds in a permissive set (a setting, default MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, Zlib, ISC, Unlicense), and whose size is under a limit (a setting). A failed check is sent back with its reason, once; a second failure plans as `BUILD`, with the reason recorded.
4. **USE or FORK starts from that code.** Code fetches the chosen repository at its default branch's current commit into the run's repository as one commit ("start from <url> at <sha>"), keeping its LICENSE, and records the URL, commit and licence in the run's `look.json` and the run page. The planner is told it plans against that code: what it covers and what it lacks. `BUILD` plans from nothing, and the planner is still handed the three candidates as references.

## Chunks

Each chunk is verified before the next starts. Tests are written first and seen failing for the missing behaviour.

### Chunk 1: trigger and answer checking (pure code)

- **Files:** `background/coder.py` (an `is_empty_start(cwd, base)` check; `parse_look(text)` and `check_look(answer, http=…)` returning the checked answer or the reason it was refused), `background/test_coder.py`.
- **Constraints:** stdlib only (`urllib.request` for GitHub's API, with a timeout); the HTTP call is a parameter so tests pass a fake; licence and size come from GitHub's answer, never from the model; the permissive set and the size limit are settings in the catalogue (`tiers.toml`), with the defaults above.
- **Done-check:** unit tests for an empty repository, a README-only one and one with code; for an answer with fewer than three candidates, an unknown verdict, a chosen URL outside the three, a URL that does not resolve, a GPL repository, a repository over the size limit and a good answer.

### Chunk 2: the look step in `orchestrate`

- **Files:** `background/coder.py` (`LOOK_PROMPT`, the vendored skill text, the call before the planner loop in `orchestrate`, one retry with the refusal's reason), `background/skills/look-first/SKILL.md` or the lane's existing skill root, whichever `skill_catalogue` already reads, `background/test_coder.py`.
- **Constraints:** read-only, web on, the planner's tier and its tool-call budget; a run without the internet skips the step and says so in the planner's prompt and the run's record; a crashed look run never ends the lane: it plans as `BUILD`.
- **Done-check:** an end-to-end lane test with a fake `omp` that answers `FORK` with a local bare repository standing in for GitHub (the HTTP fake answers its licence), from `orchestrate` to the planner's prompt; plus a refused answer retried once, then `BUILD`.

### Chunk 3: start from the chosen code

- **Files:** `background/coder.py` (fetch at a pinned commit, one commit on the run's branch, `look.json` in the session folder, the planner's prompt gains the start), `background/test_coder.py`.
- **Constraints:** the fetch is shallow (`--depth 1`) and lands only on the run's own branch (`hai-coder/<run>`), never the owner's; the licence file stays; a fetch that fails plans as `BUILD` with the reason.
- **Done-check:** the end-to-end test from chunk 2 sees the start commit, the LICENSE and the URL and commit in `look.json` and in the planner's prompt.

### Chunk 4: docs, decision, gate

- **Files:** `docs/coding-lane.md` (a "Looking first" part under "1. Plan", and the run page's new line), `DECISIONS.md` (the next free number: the trigger, the checks, the rejected planner-picks option), the run page in hai-surface only if it shows `look.json` (a second pull request there, merged together).
- **Done-check:** `EvolveJarvis/.venv/bin/python -m pytest -q background machine/bench` unsandboxed, the gate's closing line quoted, the draft pull request marked ready only after the owner has looked.

## Afterwards (not in this pull request)

- Rerun the greenfield test goal from this branch as lane 8 (`pbr-coder8`, `--web`, the launch of lane 7), only once the Tiiny is free under the model-box rule, and grade it like lane 7 in the research page.
- The other steps of the approved direction, each its own pull request: a skill drafted for the hard part (`needs_skill`), the planner's test as the task's check, and continuing after a judged rejection on a goal from nothing (that one changes D.182 and needs the owner's answer first).

## Second part: the planner's test as the run's check (2026-12-07)

The twentieth lane run's first task built, rendered and passed its own `ctest` by attempt 2, yet four attempts were rejected on a cheap judge's reading alone: a run started in an empty repository has no `--check`, so nothing ran the build, and the judge named requirements a round late. This part is the approved direction's "the planner's test as the task's check", landed in this pull request at the owner's request.

### Chunk 5: the planner names the check of a run that has none

- **Files:** `background/coder.py` (`PLANNER_PROMPT` and `check_lines` for a run without `--check`; `parse_plan` reads an optional top-level `"check"`, a shell command string; `orchestrate` uses it as the run's check, as `["sh", "-c", command]`, for every task and the final check), `background/test_coder.py`.
- **Constraints:** only when the owner gave no `--check`; his is never replaced. The check runs in `run_check`'s existing confinement (repository at `/repo`, no network, its own `CHECK_TIMEOUT_S`). The planner is told that, that the first task must make the command pass, and that it runs after every task. A plan without `check` behaves as today. The chosen command is saved in `plan.json`'s neighbour `result.json` (`check`) and shown to agents and the judge through `check_lines`, as an owner's check is.
- **Done-check:** an end-to-end `orchestrate` test with a fake planner answering a plan with `check`: the task prompt and judge prompt name the command, a task whose tree fails it is rejected before the judge with the command's tail, one that passes reaches the judge. A plan without `check` and a run with `--check` behave as before (existing tests stay green). Red first, mutation-checked.

### Chunk 6: a failed check on a same-tier retry keeps the work

- **Files:** `background/coder.py` (`_run_task`'s retry branches), `background/test_coder.py` (`test_a_judged_attempt_whose_check_failed_is_still_undone` changes to the new behaviour, with the lane run 20 reason).
- **Constraints:** an attempt whose agent finished but whose check failed, retried on the same tier, keeps its work in place and the retry is given the check's tail (and the judge's last list, as a monitor stop is); a retry on another rung still resets. An undone retry still puts back the work it carried (2ee3233b).
- **Done-check:** the changed test and the existing retry tests green; mutation-checked.

### Chunk 7: the judge model

- **Files:** `background/tiers.toml` (`judge = "sonnet"`), any doc naming the judge model (`docs/coding-lane.md`).
- **Why:** the prompt already asks for every defect (30798748) and haiku still named them a round late in lane run 20 (debug messenger and depth target absent in attempt 2, named after attempt 3); ENGINEERING's rule gives a role a model still fails after its prompt was fixed to another model.

## Third part: a judge that blocks only on what breaks the task, and tests written first (2026-12-08)

In 22 lane runs no task was accepted. The twenty-second run's first attempt passed its check and was rejected; its three retries met a new list each time, and the judge's lists never shrank. The bench (`docs/research/2026-11-local-coding-bench.md`) found the same pattern on real fixes (7 of 8 rejected attempts passed the author's tests) and found that a failing test written first by a cloud model raised the local model's passes (7 of 11 against 3 of 11), while a test the local model wrote itself lowered them. The owner, 2026-12-08: build both before lane 23, with Opus as the test writer for now; a test writer is not the lasting answer to the model's own mistakes.

### Chunk 8: the judge separates blocking defects from follow-ups

- **Files:** `background/coder.py` (`TASK_JUDGE_PROMPT`, `parse_verdict`, `TaskRecord.follow_ups`, `CLEANUP_PROMPT`), `background/test_coder.py`.
- **Constraints:** the judge lists `BLOCKING:` (the task does not do what it asks, or breaks behaviour it did not ask to change) and `FOLLOW-UP:` (everything else), each one per line or `none`. Code decides the verdict: fail when anything is blocking, whatever its `VERDICT:` line says. A retry is told the blocking list only. An accepted task's follow-ups go to the clean-up agent, which already runs after the tasks and is undone whole if it breaks the check. An answer with no `BLOCKING:` section is read as before.
- **Done-check:** an `orchestrate` test whose judge answers a pass verdict with a blocking item rejects the attempt; one with only follow-ups accepts it and the clean-up prompt carries them. Red first, mutation-checked.

### Chunk 9: tests written first by a stronger tier

- **Files:** `background/coder.py` (`[roles] test_writer`, `--test-writer`, a writing step between the plan and the first task, the per-task check), `background/tiers.toml`, `background/test_coder.py`, `docs/coding-lane.md`.
- **Constraints:** off unless `[roles] test_writer` or `--test-writer` names a tier. After the plan, that tier gets the goal and the numbered tasks and writes tests only under `tests/written/`, with `tests/written/run.sh <n>...` running the listed tasks' tests (none listed: all); code throws away anything it wrote elsewhere and commits the rest. Each task's check becomes the run's check and then `run.sh` with the done tasks and its own number; after every attempt `tests/written/` is put back as written before the check runs. The agents are told the tests are fixed and to report one they believe wrong. A writer that leaves no `run.sh` leaves the run as it was, and says so.
- **Done-check:** an `orchestrate` test with a fake writer: its file outside `tests/written/` is gone, an agent's edit to a written test is undone, a task whose `run.sh` fails is rejected before the judge with its tail, and the task prompt names the command. Red first, mutation-checked.
