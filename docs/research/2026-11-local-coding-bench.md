# Coding on a local model: what a 35B model on a small box can fix in a real codebase

Measured 2026-11-16 to 2026-12-01 with this repository's bench (`machine/bench`). Every number below comes from a graded run; where a run was still going when a section was written, the section says so.

## Conclusions

Most cells are one run of one task. The same setup run twice differed by 4 of 17 tasks (run I), and by 3 of 11 in totals, with 6 of 11 tasks changing result between its two repeats, when run Q repeated run G's best variant (see Noise below). A gap of four tasks or fewer between two variants is within chance.

- **A local model fixes real code well when a test already says what "fixed" means.** Shown the test the original author wrote, Qwen3.6-35B-A3B on the home model box passed 8 to 14 of 17 real past commits. Given only the commit message, it passed none of 8.
- **Part of that gain may be the test naming what the grader checks.** The hidden tests call functions and fields the commit message never names, so an agent without the test built the right behaviour under other names and failed. A test written in advance does the same job in real use: it fixes the names as well as the behaviour. So the claim the runs support is "write the tests first, as the specification, then the local model makes them pass", not "the local model can work from a description alone".
- **A test written first by a cloud model also helped, with no such leak.** On 11 tasks described only as a user's symptom, a cheap cloud model (DeepSeek V4.1 Flash) wrote one failing test, then the local model made it pass. It passed 7 of 11 against 3 of 11 without the test (6 and 4 of 11 in two later runs without it, run S), graded by the author's hidden tests, at about $0.03 a task. That one run is above all three of the bare agent's, by one to four tasks.
- **Opus as the test writer did not add to telling the agent its sandbox.** Opus wrote the failing test from the symptom, the local model was told its sandbox and made the test pass. Over three runs of each on the same 11 tasks (runs G, O and Q), both passed 18 of 33; each run of either landed between 4 and 9 of 11. Each variant passed some tasks the other mostly failed (Opus's test cadce0f and 9a5bf5d in all three runs, the sandbox text alone 5e5ce06 and b220748), so the test changed which tasks pass, not how many. Opus's test made the agent quicker: 11.1 minutes a cell against 16.2.
- **Telling the agent its sandbox helps less than first measured, and its gain is now within the noise.** The text says: no network, the dependencies are installed, and the command that runs the tests and the lint. Over three runs each on the same 11 symptom tasks, the bare agent passed 13 of 33 (3, 6 and 4 of 11; runs G and S) and the agent told its sandbox 18 of 33 (8, 5 and 5; runs G and Q), then 6 and 5 of 11 a week later (run W), 29 of 55 over five runs. Task by task over all its runs, the told agent did better on 7 tasks and worse on 2 (p = 0.18). Run G's 3 against 8 paired the bare agent's lowest run with the told agent's highest. What stays clear is the lint: the bare agent ran it in none of its 33 cells. The coding lane already gives the sandbox text, and nothing measured argues for removing it.
- **Asking the local model to write its own failing test first did not help.** With a one-line request in its prompt, it passed 4 of 11 against 8 of 11 without in the same week (5 and 5 of 11 in later repeats); it spent its 30 minutes debugging its own test. With 60 minutes it passed 3. As a step of its own, a first session writing only the test and a fresh one fixing the code (run P), it passed 2 of 11: of the 9 cells that kept its test only 1 passed. Under the project's full test-driven-development skill instead of a one-line request, it passed 5, 6 and 2 of 11 over three runs (runs R and V), 13 of 33 against `told`'s 29 of 55 over five runs, worse on 8 tasks and better on 1 (p = 0.04). Placed after the sandbox text instead of before it, the skill passed 3 and 4 of 11 against `told`'s 6 and 5 the same week (run W), so the cost comes with the skill, not with its place in the prompt. The skill's p = 0.04 is the only sign test here under 0.05, among ten, so it is a lead rather than a result; the other gaps are within the noise. No run with a local test step beat any run without one; the test is worth a cloud model, not the local one.
- **No other lever showed a gain**: thinking (which may never have been on, see "What is not known"), more time, a cloud helper the agent may call, other agent harnesses, the project's reference pages (9 of 11 in their first run, then 4 and 4: 17 of 33, a rate of 0.52 against `told`'s 0.53 over five runs, run V), or a larger reply cap (14 of 17 in its first run, then level with the default over two more: 39 of 51 against 36 of 51, run T).
- **The whole coding lane did worse than the bare agent** (8 of 17 and 8 of 16, against 11 and 14 of 17; over three runs each, 30 of 48 with the local plans against 36 and 39 of 51, runs T and U). Opus planned and judged, and most of the gap is its judge rejecting work the tests pass: a rerun (run N2) found 7 of 8 rejected attempts passing. About half of the judge's reasons named behaviour those tests do not check.
- **Telling the local planner what each instruction must carry** (run Nd) passed 12 of 16 in both repeats. The old plans, run twice more (run U), passed 11 of 16 both times, against 8 in their first run, so most of the three-task lead was the old plans' low first run: 24 of 32 against 30 of 48, better on 6 tasks and worse on 3 (p = 0.51).
- **Ornith-1.5-35B-A3B-Turbo is no replacement for Qwen3.6-35B-A3B**: with the same agent it passed none of 5 symptom tasks, against Qwen3.6's 3, and made no edit in four of them.

## How to use it best

Suggested by Claude, at the strength the runs above measured:

- **Give the local model a test to pass.** Write the failing test yourself, or have a strong model write it from the bug report, and hand the local model the test with the task. A description alone is where it fails, and a test the local model wrote itself did worse than none (runs L and P).
- **Tell it where it runs.** The coding lane's agents already get the sandbox text (`agent_context` in `background/coder.py`); a bare agent started by hand should get the same: no network, what is installed, and the one command that runs the tests and the lint. The bench now gives it to every local agent unless a plan asks for the bare control with `context = false` (hai-os 4fc1978).
- **Keep its prompt short.** Every paragraph added beside the sandbox text (reference pages, a test-first request, the test-driven-development skill) went with as many passes or fewer: over three runs each, the reference pages passed 17 of 33 and the skill 13 of 33, against `told`'s 29 of 55 without them. Moving the skill after the sandbox text did not recover the passes (7 of 22, run W). Only the skill's gap reaches p < 0.05, and only as a lead (see Statistics).
- **Review what the judge rejected before discarding it.** The lane now keeps each rejected attempt as a commit outside its branch (hai-os 3f2ddb4); most of them passed the tests.

## What would settle it next

Suggested by Claude. Opus writing the test with the sandbox text ran as run O, the local model writing it as run P, the repeats as run Q, the test-driven-development skill as run R, two more runs of the bare agent as run S, of the reply cap as run T, of the old local plans as run U, of the reference pages and the test-driven-development skill as run V, and the skill placed after the sandbox text as run W, all reported above:

- **Length or content.** Run W ruled out the skill's place in the prompt as the cost: after the sandbox text it passed 7 of 22 against `told`'s 11 of 22 the same week. The skill is long and asks for a test before every change. Run L's one-line request for a failing test first passed 4 of 11 in its only run. Two more runs of that line beside `told` would tell whether the skill's length or its demand for a test first costs the passes.
- **Larger samples before a ranking.** With 5 of 11 tasks changing result between two runs of the same setup, a comparison between variants on these 11 tasks needs three or more runs each to read a gap below four.

## The question

Pronis has a background coding lane: an agent takes a goal, edits a copy of the repository in a sandbox, and the result is graded by the repository's own tests before anyone sees it. On a cloud model that works. The question here is how far the same lane gets on a model that runs at home, and which levers move it: the agent harness, the model's thinking mode, more time, telling the agent its limits, letting it ask a cloud model for help, and how the task is written.

## Setup

- **The model.** Qwen3.6-35B-A3B (a mixture-of-experts model with about 3B active parameters) served by llama.cpp on a model box on the local network, with a 131,072-token window. Thinking is off unless a variant says otherwise; sampling is the server's default.
- **The gateway.** Every request goes through the project's local gateway (`hai-context`), which keeps the cost ledger and paces the box: one request at a time, then a rest as long as the request took, so the box computes for at most half of the wall clock. Every time below includes that rest.
- **The agent.** By default the omp coding agent (`@oh-my-pi/pi-coding-agent`), given seven tools (read, bash, edit, eval, glob, grep, write). Other harnesses, each run the same way: Pi (`@earendil-works/pi-coding-agent` 1.5.2), Qwen Code (`@qwen-code/qwen-code` 0.27.4), little-coder 1.20.0 and Villani Code 0.1.5. Why these: `docs/research/2026-11-16-local-coding-harnesses.md` checks the published claims about each against their primary sources.
- **The sandbox.** Each run edits a fresh clone inside bubblewrap, with no network except the gateway's port. The repository's Python dependencies are already installed in its `.venv`. A run has 30 minutes (one variant has 60) and is stopped by a run monitor after 150 tool calls or after 5 failed commands in a row.
- **What the agent knows about the project.** Only the repository itself. omp, Pi and little-coder put the repository's `CLAUDE.md` into the model's prompt on their own; in the traces Qwen Code (which looks for `QWEN.md`) never did and Villani Code almost never, so the harness comparison also differs in what each agent was told about the project. Agents opened any other Markdown file in 11 of 78 traced runs. No agent could reach the project's shared memory (the memoryfield) or the documentation pages of the main repository: the sandbox holds only the task's repository, and the coding lane's memory search happens in its planner, which the bench's agent variants skip.
- **The note.** From run E on, omp appends a short text to its system prompt when its model is local (`surface/omp-hai-APPEND_SYSTEM.md`): what was measured about local models in runs A to D, that it should reproduce a symptom before fixing it, and that it reports "not verified" unless its test command ran and passed.

## Tasks

The tasks are this project's own past commits, so the model works on real code it has never seen with real tests the original author wrote. Each task is a commit: its parent is the start state and the commit itself is the golden fix.

- **The pool.** 179 commits in three sidecar repositories (`hai-context`, `hai-hands`, `hai-voice`) that were written with an AI coding assistant and changed a test file. 17 were kept as candidates: 8 to 80 changed lines, at most 4 files (13 in `hai-context`, 3 in `hai-voice`, 1 in `hai-hands`).
- **Three ways of telling the task:**
  - _commit message_: the commit's subject and first paragraph, as a developer would write it after the fact. The golden tests stay hidden.
  - _test shown_: the commit message plus the golden commit's test diff, so the agent sees the check it must pass.
  - _symptom_: 12 `fix` commits (11 in `hai-context`, 1 in `hai-hands`) rewritten as what a user would report, with no hint of the cause. A model wrote each from the commit message and test; each was then read by hand to remove any mention of the fix. One task's start state already passes its tests, so 11 can be graded.

## Grading

A cell is one agent run on one task. It passes only if two things hold on the repository's end state:

1. The golden commit's test files, checked out over the agent's work, pass (fail-to-pass, as in SWE-bench). An agent that edits or weakens those tests gains nothing.
2. The repository's own gate passes: pytest, ruff and prettier. A fix that breaks something else, or leaves a lint finding, fails.

Before any model ran, each task's start state and golden commit were graded the same way: the start must fail and the golden must pass, or the task is dropped or marked trivial. A failed cell is read for its environment first (a skipped test, an unreachable gateway, a cache file the gate rejects): such a cell is void and moved out of the results, never counted as the model's failure. One cell was void over the whole bench (`.pytest_cache/` in a repository that did not ignore it); the bench now deletes run caches before grading.

Each cell's whole conversation is rebuilt afterwards from the gateway's request log (`machine/bench/cells.py`): every call, every tool call, each test and lint run and the result the agent last saw, the files it edited, prompt sizes and the seconds spent reading the prompt versus generating.

## Results

n is the number of graded cells; every cell is one run (no repeats), so a single cell is one sample.

| Run | Prompt | Variant | Passed | Mean time |
| --- | --- | --- | --- | --- |
| A | commit message | omp, thinking off | 0/4 | 9.7 min |
| A | commit message | omp, thinking on | 0/4 | 8.9 min |
| D | test shown | omp, thinking off | 4/4 | 8.4 min |
| D | test shown | omp, thinking on | 4/4 | 11.8 min |
| D | test shown | Pi | 3/4 | 7.5 min |
| D | test shown | Qwen Code | 4/4 | 8.2 min |
| H | test shown | little-coder | 3/4 |  |
| H | test shown | Villani Code | 3/4 |  |
| C | symptom | omp, thinking off | 1/5 | 20 min |
| C | symptom | omp, thinking on | 0/5 | 29 min |
| E | symptom | omp + note (`noted`) | 0/1 | 18.4 min |
| E | symptom | `noted` + cloud helper (`helped`) | 0/1 | 24.5 min |
| E | symptom | `noted` with 60 minutes (`long`) | 0/1 | 20.4 min |
| G | symptom, fixed sandbox | `noted` | 3/11 | 16.0 min |
| G | symptom, fixed sandbox | `noted` + a cloud model writes the failing test (`planned-test`) | 7/11 | 11.3 min |
| G | symptom, fixed sandbox | `noted` + told its sandbox (`told`) | 8/11 | 16.3 min |
| I | test shown, all 17, fixed sandbox | omp | 12/17 | 12.8 min |
| I | test shown, all 17, fixed sandbox | omp again (`coder-selfcheck`, same settings) | 8/17 | 13.6 min |
| I | test shown, all 17, fixed sandbox | little-coder | 13/17 | 12.8 min |
| I | test shown, all 17, fixed sandbox | Villani Code | 11/17 | 20.2 min |
| I | test shown, all 17, fixed sandbox | Qwen Code | 12/17 | 13.5 min |
| J | symptom, all 11, fixed sandbox | `noted` + a cloud helper it may ask (`helped`) | 5/11 | 18.2 min |
| J | symptom, all 11, fixed sandbox | `noted` with 60 minutes instead of 30 (`long`) | 4/11 | 26.7 min |
| K | symptom, all 11, fixed sandbox | `told` + the help pages mounted (`told-docs`) | 9/11 | 17.8 min |
| K | symptom, all 11, fixed sandbox | `told` + the memoryfield mounted (`told-memory`) | 4/11 | 19.3 min |
| K | symptom, all 11, fixed sandbox | `told` + both mounted (`told-both`) | 6/11 | 18.5 min |
| L | symptom, all 11, fixed sandbox | `told`, asked to reproduce the symptom in a failing test first | 4/11 | 16.6 min |
| L60 | symptom, all 11, fixed sandbox | as L, with 60 minutes instead of 30 | 3/11 | 21.6 min |
| M | symptom, all 11, fixed sandbox | little-coder, not told its sandbox | 6/11 | 15.2 min |
| M | symptom, all 11, fixed sandbox | Villani Code, not told its sandbox | 2/11 | 23.3 min |
| N | test shown, all 17, fixed sandbox | the whole lane: an Opus plan, the local model codes and retries once, Opus judges (`lane-opus-plan`) | 8/17 | 24.7 min |
| N | test shown, all 17, fixed sandbox | the whole lane with a plan the local model wrote (`lane-tiiny-plan`) | 8/16 | 14.2 min |
| N | test shown, all 17, fixed sandbox | omp told its sandbox (`coder-context`) | 11/17 | 10.1 min |
| N | test shown, all 17, fixed sandbox | `coder-context` with a 16,384-token reply cap (`coder-reply16k`) | 14/17 | 10.3 min |
| O | symptom, all 11, fixed sandbox | `told` + Opus writes the failing test first (`opus-test-told`) | 9/11 | 12.2 min |
| P | symptom, all 11, fixed sandbox | `told` + the local model writes the failing test first, in a session of its own (`tiiny-test-told`) | 2/11 | 24.4 min |
| Q | symptom, all 11, fixed sandbox | `told`, run twice more | 5/11, 5/11 | 16.2 min |
| Q | symptom, all 11, fixed sandbox | `opus-test-told`, run twice more | 5/11, 4/11 | 10.5 min |
| R | symptom, all 11, fixed sandbox | `told` + the project's test-driven-development skill in its prompt (`tdd-told`) | 5/11 | 15.9 min |
| S | symptom, all 11, fixed sandbox | `noted`, run twice more | 6/11, 4/11 | 13.0 min |
| T | test shown, all 17, fixed sandbox | `coder-context`, run twice more | 13/17, 12/17 | 8.8 min |
| T | test shown, all 17, fixed sandbox | `coder-reply16k`, run twice more | 12/17, 13/17 | 10.9 min |
| U | test shown, all 17, fixed sandbox | `lane-tiiny-plan` with run N's plans, run twice more | 11/16, 11/16 | 14.0 min |
| V | symptom, all 11, fixed sandbox | `tdd-told`, run twice more | 6/11, 2/11 | 15.2 min |
| V | symptom, all 11, fixed sandbox | `told-docs`, run twice more | 4/11, 4/11 | 12.1 min |
| W | symptom, all 11, fixed sandbox | the skill placed after the sandbox text (`tdd-after`), twice | 3/11, 4/11 | 13.8 min |
| W | symptom, all 11, fixed sandbox | `told`, twice, as the same-week control | 6/11, 5/11 | 13.7 min |

Runs A to E ran in a sandbox with a defect (next section); run E was stopped after its first task when the defect was found, and everything after it reruns on new plan names in the fixed sandbox, so no comparison mixes the two.

What runs A to D show, on 4 tasks:

- **Seeing the test decides the result.** The same 4 tasks went from 0 of 8 to 15 of 16 when the prompt showed the golden test diff. In run A the agent changed the right files every time (file precision 1.0) and its own tests passed, yet the hidden tests called functions, fields or fakes that the commit message never named. That is not a wrong fix; it is a guess at an interface the agent had no way to know.
- **Thinking and harness did not change the pass rate** on this sample. Whether the thinking-on cells really thought can no longer be checked (see "What is not known"). Thinking on was slower when the test was shown (11.8 vs 8.4 minutes) and passed the same. Pi, Qwen Code, little-coder and Villani Code each passed 3 or 4 of 4; none beat omp. The little-coder and Villani Code failures were the model's: an undefined name left for lint to find (little-coder never ran lint), a patch applied at import time where the test patched the function (Villani Code, which then claimed the test passed).
- **A symptom alone is mostly beyond it in one run.** Told only what a user sees, the agent changed only the right files in 7 of 10 runs and fixed 1. Two more were right fixes that failed on a single ruff finding each; six of the ten reached the 30-minute limit. Part of that is the sandbox defect described below, so run G measures it again.
- **The window is not the limit.** Over 2,212 calls the median prompt was 13.8k tokens and 1.8% went past 32k.

What run G shows, on all 11 gradeable symptom tasks in the fixed sandbox:

- **Telling the agent its sandbox turns 3 of 11 into 8 of 11.** (Run Q repeated `told` twice: 5 and 5 of 11, so 8 was its best run; see What run Q shows.) Against `noted`, `told` passed 5 more tasks and lost none. With one run per task that is still a small sample, but five one-way flips out of five have a probability of 0.06 under a coin flip (exact sign test). (First read as 2 of 11 and six flips; `noted`'s cell on 56a46a2 was crowded, and its rerun on 2026-11-22 passed.) The text it was given is the one the coding lane already gives its own agents (`agent_context` in `background/coder.py`): no network, the dependencies are installed, and the test command to run.
- **Much of that is the lint.** The lane's test command also runs ruff on the changed files. `noted` ran a lint in none of its 11 cells, `told` in 8 and `planned-test` in 9. Three of `noted`'s eight failures were a single ruff finding (E501, I001, F401) on a fix the other two variants also made; two more ran out of time.
- **A cloud-written test does about as well, faster.** `planned-test` passed 7 of 11 (4 more than `noted`, none fewer; p = 0.13) and took 11 minutes a task against 16. The cloud stage wrote a test in 10 of 11 tasks; in one the local agent edited that test and the bench put it back before grading. Its cost was $0.30 for the 11 tasks, $0.010 to $0.080 each, because the cloud model explores the repository with its own tool calls before writing the test.
- **Between the two levers there is no difference yet**: `told` alone passed 2 tasks `planned-test` failed, and `planned-test` alone passed 1. Together they cover 9 of 11.
- **Two tasks no variant solved.** One golden test asserts an exact number (8000 completion tokens) for a symptom that asks only for "enough room", so it cannot be inferred. The other is a text-merging bug where two agents ran out of output in a single reply while reasoning aloud and the third could not find the test file.
- **Two cells were void, found later** by the crowding check (run M below): `noted` on 56a46a2, rerun and counted above, and `told` on 4d7e228, which ran again with run K's reruns and failed again. One grade hit a network time-out while installing a lint tool on the host, on a cell where the agent had changed nothing, so its failure stands. One `told` pass was stopped by the 30-minute clock with its work already passing; the grade counts the end state.

What run I shows, on all 17 test-shown tasks in the fixed sandbox:

- **The same setup, run twice, differs by 4 of 17 tasks.** omp passed 12 the first time and 8 the second, with the same model, prompt, sandbox and time limit. All four disagreements went the same way, and none of the eight failures of the second run was the environment's. With one run per task, a gap of 4 between two variants is therefore within chance here.
- **No harness beats omp beyond that.** little-coder passed 13, Qwen Code 12, Villani Code 11. Against omp's first run, little-coder gained 3 tasks and lost 2, Qwen Code gained 4 and lost 4, Villani Code gained 1 and lost 2; omp's own second run lost 4. Run D's reading, no harness clearly better, now holds on 17 tasks instead of 4. One difference in what they are given: omp and little-coder read the repository's `CLAUDE.md` on their own, Qwen Code and Villani Code do not.
- **Crowding had made Qwen Code look slow and weak.** On the first read it passed 9, spent 23% of its wall clock reading prompts and reached the 30-minute limit in 5 cells. Six of its cells had shared the box with another caller; all six passed when they ran again on 2026-11-22. Now it spends 13% reading (10 to 16% for the others) and reached the limit once (omp in 1 and 3, little-coder in 2, Villani Code in 4).
- **Three Villani Code cells were void at first**, and the cause was the bench's setup. Villani's client gives up on a reply after 300 seconds without a byte, and the bench ran it without streaming behind a relay that held each reply until it was complete, so a long generation crashed it with `ReadTimeout` while the model was still writing. A fourth cell hit the same crash after its fix had landed and passed. Fixed in hai-os 4a60658: the reply now streams through, and a live call through the relay to the Tiiny streamed and ended normally. The three cells ran again on 2026-11-22 with the fix, and the count stayed at 11 passes, now of 17.
- **One task no variant solved.** All five cells on it ended with one golden test failing; in the four read first it was the same one (the 61st review post within an hour must be refused with 429).
- **Nine more cells were crowded**, found later by the crowding check (run M below): Qwen Code's six and three in omp's pair with its twin. All nine ran again on 2026-11-22, none of the reruns crowded, and the numbers above are the reruns; omp's pair still reads 12 and 8. Every failed grade shows golden tests that ran and failed an assertion, or a ruff finding; the network errors in some test output (503, connection refused) are the tests' own scenarios and appear in the untouched start state too.

What run J shows, on run G's 11 symptom tasks, each variant given only the symptom like `noted`:

- **Neither a helper nor more time moved the pass rate beyond the noise.** `helped` passed 5 of 11 against `noted`'s 3 (3 gained, 1 lost); `long` passed 4 (1 gained, none lost). Both gaps are inside run I's floor of 4, and well short of what telling the agent its sandbox did on the same tasks (8 of 11).
- **The agent almost never asked the helper.** The tool was offered in every `helped` request and called in one cell of 11, a fail; the cloud model behind it then made 11 calls of its own exploring the repository, for $0.016, the whole cost of the variant.
- **An extra half hour bought one task.** `long` went past 30 minutes in 3 cells: one passed after 50 minutes (the task it gained), and two ran into the 60-minute limit and failed. Its cells took 27 minutes on average against 16 to 18.
- **Neither ran the lint, but for one cell each**, like `noted`, which ran it in none: without the lane's test command in their prompt, the bare variants miss run G's main lever.
- **All 33 cells are clean, after a long rerun.** Of the 22 new cells, 11 first timed out with no call answered while the bench's proxy leaked every connection in its pool (fixed in hai-context c103be7), and ten more were crowded by another project's classification job sharing the model, which threw away the agent's cache between its calls. All of them ran again in quiet conditions by 2026-11-23, and the crowding check finds none of the 33 crowded.

What run K shows, on run G's 11 symptom tasks with run G's `told` agent, now also given read-only copies of the project's reference pages as they stood at each task's start commit, and told in its prompt where they are: the help pages of every repository (`/docs`), the memoryfield, a page per skill, repository, tool and lesson that agents here consult (`/memory`), or both:

- **The agent almost never opened them.** None of the 11 `told-docs` cells read anything under `/docs`; 1 of 11 `told-memory` cells read `/memory`; 3 of 11 `told-both` cells read either. Whatever the pages hold, this agent did not go looking for it.
- **The pages did not help, and the memoryfield variant did worse.** Against `told`'s 8 of 11, `told-docs` passed 9 of 11 (2 tasks gained, 1 lost), `told-both` 6 of 11 (none gained, 2 lost) and `told-memory` 4 of 11 (1 gained, 5 lost). Five losses against one gain is at the edge of run I's noise floor (p = 0.22, exact sign test), so it does not show the memoryfield hurts; it shows no gain anywhere.
- **What changed is how the agent worked, not what it read.** With a mount in the prompt, the agent checked its work (a test run, whose command also runs ruff on the changed files, or ruff by hand) in 7 to 9 of its 11 cells against 10 for `told`, and reached the 30-minute limit more often: 5 of 11 cells for `told-memory`, 4 for `told-both`, 2 for `told-docs`, 1 for `told`. 9 of the three variants' 14 failed cells ended at the clock, 6 of them before any test run. One `told-memory` cell stopped after three and a half minutes of reading, with no edit. A possible reading, not tested here: the paragraph describing the mounts sits beside the sandbox text that made `told` work, and the agent follows that text less; a run with the mount paragraph and the sandbox text in another order, or the mount offered only as a tool, would tell.
- **All 44 cells are clean.** `told-docs` on 14c31b0 was crowded twice, once by an engine job and once by the owner's own use of the box; it ran a third time on 2026-11-23 in quiet conditions and passed, without opening `/docs`. The other four crowded run K cells had already run again, and the crowding check finds none of the 44 crowded.

What run L shows, on run G's 11 symptom tasks with run G's `told` agent, now also asked to reproduce the symptom in a failing test before changing code (the request run E's note made):

- **Asking for a failing test first did not help, and may cost passes.** `told` with the request passed 4 of 11, against 8 of 11 without it; it lost 4 tasks and gained none. Four one-way flips is exactly run I's noise floor (p = 0.125, exact sign test), so this does not show the request hurts, but it shows no gain.
- **The agent did what it was asked, and the clock took the rest.** It wrote or edited a test file in 8 of 11 cells (run G's `told` in 6). Three of the four lost tasks ended at the 30-minute limit while it was still running and debugging its own test (6 to 7 test runs each); one of them had changed the right files and left one golden test failing, the other two had changed the wrong files and left ruff findings. It checked its work in 9 cells, against 10 for run G's `told`.
- **The fourth loss was the run monitor.** On 014a041 the agent tried five ways to read an `ARCHITECTURE.md` the repository does not have, and the monitor stopped it after 49 seconds at its limit of five failed commands in a row. The file is named nowhere in the prompt, so that cell is the model's.
- **No cell was void.** No other job's calls reached the model during any cell's calls except one (3 calls, cache kept), and every failed grade shows golden tests that ran and failed or a ruff finding.

What run L60 shows, on the same 11 tasks with run L's agent and request, given 60 minutes instead of 30 to see whether the failing-test-first request pays once the clock is not the limit:

- **More time did not help.** It passed 3 of 11, against run L's 4 and run G's `told` 8. Against run L it gained no task and lost one; against run G's `told` it gained none and lost five (p = 0.06, exact sign test), the same size as `told`'s own lead over `noted`.
- **The clock was not what stopped it this time.** Only one cell reached the 60-minute limit (cadce0f, with its own last test run still failing). Of run L's three clock losses, 14c31b0 and 4e33b87 now ended on their own after 26 and 30 minutes with the agent's own test and the suite passing and a golden test failing: given the time, the agent wrote a test that matched its own reading of the symptom, made it pass, and stopped. 92d22cb was stopped by the run monitor after 21 minutes with a debug script left in the repository.
- **Three cells were stopped for reading the same file twice in a row.** The monitor stops an agent whose tool call repeats the previous one exactly; omp's read tool shortens a long file, and the agent asked for the same path again to see the rest. Two of those stops came in the first one to two minutes (014a041, 5e5ce06), before any edit; 5e5ce06 is a task run G's `told` and run L both passed. The rule is the lane's own, so these cells count as the agent's, but it costs this variant more than the others: run L60 has three such stops, and no other symptom variant has one.
- **It ran the lint in 3 of 11 cells**, as run L did, against 8 for run G's `told`.
- **All 11 cells are clean**: no other caller's calls reached the model during any cell, and every failed grade shows golden tests that ran and failed.

What run M shows, on run G's 11 symptom tasks with two other harnesses (little-coder and Villani Code), each given only the symptom, like run G's `noted` and unlike `told`:

- **little-coder did a little better than omp, Villani Code a little worse, and neither difference is above the noise.** On all 11 tasks, little-coder passed 6 against `noted`'s 3 (3 gained, none lost; p = 0.25); Villani Code passed 2 (1 gained, 2 lost). Both gaps are inside run I's floor of 4.
- **Neither ran the lint, but for one cell.** little-coder ran it in none of its 11 cells and Villani Code in one. Like `noted`, which ran it in none of its 11 cells, the bare harnesses were never told the lane's test command, so run G's main lever (telling the agent its sandbox) is missing from all three variants here.
- **Villani Code ran out of time.** It reached the 30-minute limit in 4 of its 11 cells (little-coder and `noted` in 2 each), three of them with its own last test run still failing, and its cells took 23 minutes on average against 15 to 16.
- **The model worked about half of each cell's clock.** In every variant, the median cell spent 47 to 49% of its wall time in model calls (prompt reading plus generation); only a few short cells went above half. The cause is the box's pacing on this setup: after each call the model box rests at least 5 seconds and as long as the call took (`rest_ratio = 1.0` in this box's `boxes.json`; the code's default is no rest). A 30-minute limit is therefore about 15 minutes of model time, and an agent that needs more calls, as Villani Code does here, meets the limit first.
- **All 33 cells are now clean; 7 had to run again.** Six were crowded at first: other callers held the model box during the cell, either throwing away its conversation cache or keeping it waiting at the gate for a quarter of its clock or more (three during a guest's coding agent's use of the lent box, one during the cockpit's own calls, one during an engine job, and run G's `noted` on 56a46a2, from 11-17). The seventh was cut when hai-context restarted for a fix to its connection handling. All seven ran again on 2026-11-22, and the same check found none of the reruns crowded. The numbers above are the reruns; on the first, partial read (8 tasks a variant) little-coder passed 4 and Villani Code 1.
- **This touched run G's headline.** `noted` on 56a46a2 was one of the six tasks `told` won over `noted`; its rerun passed, so `told`'s lead is 5 flips of 5 (p = 0.06), as the run G section now says. Run G's `told` 4d7e228 (a fail) ran again with run K's reruns and failed again, so `told` stays at 8 of 11.

What run N shows, on run I's 17 test-shown tasks, with the coding lane itself around the local model. In the two lane variants a plan comes first, then the local model codes, then Opus (on the subscription) judges the result, and a rejected attempt is retried once on the local model with the judge's reason attached. To keep the planner from varying between cells, a planning pass wrote one plan per task once: Opus in 38 seconds a plan, the local model in 8.7 minutes. Every cell replays its plan. Against these, two bare omp variants: `coder-context`, told its sandbox like run G's `told`, and `coder-reply16k`, the same with the model's reply capped at 16,384 tokens instead of the 4,096 omp uses when a tier sets none.

- **The lane did worse than the bare agent.** `lane-opus-plan` passed 8 of 17 and `lane-tiiny-plan` 8 of 16, against 11 and 14 of 17 for the bare variants. Against `coder-reply16k`, the Opus-planned lane lost 8 tasks and gained 2 (p = 0.11, exact sign test), the locally planned one lost 7 and gained 2 (p = 0.18). Against `coder-context` the gaps are 3 gained and 6 lost, and 3 gained and 5 lost. With run I's floor of 4, the direction is consistent but not proven.
- **Most of the gap is the judge.** Nine lane cells ended with every attempt rejected: five with an Opus plan, four with a local plan. The lane keeps no rejected work, so such a cell is graded on the untouched start state. On all seven tasks where it happened, a bare variant passed the golden tests. The judge's reasons, as recorded in the rows: a README, docstring or architecture line missing or wrong (three tasks), code reformatted beyond what was asked (one), a test not written as the plan specified (one), and two real defects (an assignment that missed a `global`, a 401 answer unlike every other route's). The golden tests check none of the first three kinds. Whether the rejected work would have passed them is not known, because it was discarded.
- **The rest ran out of time, hit the run monitor, or exited early.** On 4cdcc85 both attempts reached the 30-minute limit in both lanes, and on 398bf82 (which no variant solved) the last attempt did. The monitor stopped the last attempt in two cells, once for re-reading the same file and once for five failed commands in a row. On 21692bb the local-plan lane's agent exited on its own after 135 and 26 seconds without finishing. Its log went with the cell, so the cause is not known, and the cell counts as the agent's. One Opus-planned change the judge accepted failed the gate on a prettier finding in a README (8a39f44).
- **The planner made no difference to the pass rate.** On the 16 tasks both planned, the two lanes differ by 2 tasks each way. The plans differ a lot. Opus wrote one task per plan, with a median of 3,790 characters, code blocks in 16 of 17, and the lint named in all 17. It asked for a README, docstring or other documentation change in 16 of 17, while only 6 of the 17 golden commits touch a Markdown file. The local model's plans had a median of 1,503 characters, code blocks in 8 of 16, the lint named in 2 and documentation in 4. Both named the files the golden commit changes equally often. The longer plans took longer to carry out: 25 minutes a cell against 14, with 6 cells against 2 running past 30 minutes over their two attempts. The local model wrote no plan for one task (d312304): the lane refused its task kind, so `lane-tiiny-plan` has 16 cells.
- **The reply cap may help, within the noise.** `coder-reply16k` passed 14 of 17, the best on these tasks so far: 4 gained and 1 lost against `coder-context` (p = 0.375), 3 and 1 against run I's omp, 7 and 1 against omp's twin (p = 0.07). It ran the lint in 13 cells against 10. Only one `coder-context` cell stopped on the 4,096-token cap, so the cap alone explains at most one of the four. Two more runs of both (run T) did not repeat the lead.
- **Telling the agent its sandbox did not matter here.** `coder-context` passed 11 against run I's omp 12 (1 gained, 2 lost). When the prompt shows the test, the agent already knows what to run.
- **All 67 cells are clean; 12 had to run again, some more than once.** The first pass lost three cells to hai-context restarts and six to other callers on the model box. A rerun without the gateway token failed every cell in seconds, a setup error now refused by `plan.py` (hai-os 7ce5cc9). Two harness defects each spoiled one more cell. A replayed plan was refused for naming a skill that the cell's memory search did not offer again (fixed in 2a6ffb1). A lane step's run monitor crashed on a log row it did not expect (fixed in bb92edc). That cell's rerun was then crowded (other callers held the box for 366 of its 1,409 seconds) and ran a third time. Every voided row is kept in a side file.

The same check, run over every earlier plan, also flags 10 of run I's 82 cells (three of them in omp's pair with its twin, which sets the noise floor) and 3 of run A's 8. Run A's were rerun with run A4; run I's (9 by the time they were moved) ran again on 2026-11-22 with run M's six, then run J's last void cell and run K's.

What run N2 shows: whether the judge stops bad fixes or good ones. It reran both lanes, with the same replayed plans, on the 7 tasks where run N's lane had every attempt rejected, one run per cell, 14 cells, none crowded. The lane now keeps each rejected attempt (hai-os 3f2ddb4), and the bench grades the last one with the golden tests beside the cell's end state.

- **On a rerun, 5 of the 14 cells passed outright**: 2 with the Opus plan and 3 with the local plan, on tasks where run N's lane passed none. The judge and the coder vary from run to run as much as the variants do.
- **In 7 of the 8 cells where every attempt was rejected, the last rejected attempt passed the golden tests.** In the eighth (8a39f44, Opus plan) the agent did not finish its last attempt. Had the lane kept what the judge rejected, it would have passed 12 of 14 cells instead of 5.
- **About half of those rejections name behaviour the golden tests do not check.** By the judge's own reasons in the rows, which this page has not checked against the diffs: three were about documentation or scope (a README line left contradicting itself, a comment moved off the constant it explains along with added formatting markers, a new `DECISIONS.md` created beside the project's existing log). Four named a behaviour change: two lead-in fixes that drop or remove the live partial transcript (e054984, both lanes), a tool allowlist kept in a module global that outlives the session (8a39f44), and a bare 401 for every unauthenticated model list where only the new query should change (1c0f895). So the judge does not only stop good fixes: passing the golden tests does not make a fix right.
- **One change the judge accepted failed the gate**, on a prettier finding in the `DECISIONS.md` the agent edited (21692bb, local plan), the same kind of failure as run N's 8a39f44. The judge does not run the repository's lint.

What run Nd shows: whether telling the local planner what each instruction must carry helps the lane. Its plan-writing prompt now says the agent doing each task starts with nothing but its instruction, so each one carries the test file and the test to write first, the code to change quoted as it was read, and one sentence on why (hai-os 7945ff1). A planning pass wrote 16 plans this way (10.5 minutes a plan), then the lane ran each twice with the local model coding and Opus judging, as in run N's `lane-tiiny-plan`. 32 cells, none crowded.

- **The new plans passed 12 of 16 tasks in each repeat.** On the 15 tasks both local plan sets cover, that is 11 of 15 in each repeat, against 8 of 15 for run N's local plans, 7 for its Opus plans, and 10 and 12 for the two bare variants. Three tasks failed with the old plans in run N and run N2 and passed both times with the new ones (1c0f895, 21692bb, 8a39f44); one passed with the old plans in run N and failed both times with the new ones (364690e). A gain of three tasks is below this bench's noise floor of four, so this is a lead, not a result: the two repeats agree, but the baseline is a single run. Run U repeated that baseline twice; it passed 11 of 16 both times.
- **The plans changed in the asked direction, partly.** 13 of 16 quote code in a fenced block, against 8 of 16 before, and one asks for documentation, against four. The median plan grew from 1,503 to 1,787 characters. They named fewer of the golden commit's files (25 of 42, against 32 of 41) and no more test files (11 plans, against 12), so the gain, if it is one, does not come from pointing at the right files.
- **The judge still ended 4 cells with every attempt rejected**, as many as with the old plans in run N; in 3 of them the last rejected attempt passed the golden tests.
- **One task got no plan.** For 6d1c85c the planner answered without reading a file, and the lane refused that plan by code ("written without reading a file of the repository"), so the task has no cells. In run N a different task (d312304) was the one left unplanned.

What the Ornith clearance run shows: whether Ornith-1.5-35B-A3B-Turbo, the fastest of the models tried on the box (29 tokens a second generated, against 26 for Qwen3.6), could take Qwen3.6-35B-A3B's place as the coding agent. On 2026-11-09 it scored lowest of the four models tried on a single small task (43 of 60 answer-key cases, against 55 for Qwen3.6; `docs/plans/2026-10-30-sharing-inference.md`). This run gave it run G's `told` agent on the first 6 symptom tasks, one run per cell, through `clearance_bench.py` on 2026-11-25 (11:20 to 13:31, the box put back after, none of its models missing). A first attempt at 11:05 failed in seconds because the queued unit did not pass the gateway token to `plan.py` (fixed in hai-os 7797c8f).

- **It passed none of the 5 tasks that can be graded** (the sixth, 9b85248, already passes at its start state). Run G's `told` agent on Qwen3.6 passed 3 of the same 5 (14c31b0, 92d22cb, 4e33b87).
- **It rarely edited anything.** Four of its five cells ended with no change to the repository. Two reached the 30-minute limit while still reading and explaining the code (14c31b0, cadce0f), one ended on its own after 12 minutes in the middle of its reasoning (4e33b87), and the run monitor stopped one for repeating the same `glob` call (9a5bf5d). The only edit, 12 lines on 92d22cb after 28 minutes, failed the golden tests.
- **One run on five tasks is a small sample**, and a gap of three tasks is below this bench's noise floor of four. Because four of the five cells ended without any edit, the result counts against Ornith as the coding agent, but it is not a measured ranking. The rows stay in the run's own directory (`~/.local/state/pronis/bench/clearance-20261125-111743/`) and are not in the published data, whose export reads the bench's numbered plans only.

## Noise

No run before I carries a self-comparison: with one run per cell, a difference of one task between two variants can be chance. Run I runs omp twice on the same 17 tasks (`coder` and its twin `coder-selfcheck`): 12 passes against 8, four tasks flipping with nothing changed. That is the floor below which no difference between variants on a sample this size means anything. The harness numbers are read as "no harness clearly better", not as a ranking; run G's `told` result (five one-way flips, none back) is just above it, while any gap of four tasks or fewer is not.

Run Q repeated two symptom variants twice each on the same 11 tasks. `told` passed 8, 5 and 5 of 11 over its three runs, and 6 of 11 tasks changed result between its two run Q repeats; `opus-test-told` passed 9, 5 and 4, with 3 tasks changing. On these 11 tasks, a single run of one setup can land anywhere in a range of about three tasks, and which tasks pass changes more than the count. A single-run gap of three, as between `told` and the bare agent, is therefore not a measured effect, though it is the direction all three `told` runs took.

## Statistics

Computed by `stats.py` in the data folder (below) from the published rows; it uses the standard library only and rebuilds every number in this section.

**How cells are grouped.** A variant's cells are pooled across runs only when the runs share a task set and a sandbox. The same variant name was used on the commit-message, test-shown and symptom sets, and runs A to E ran in the sandbox whose test command failed (see "The sandbox defect"), so `coder` is four groups, not one. Run L's `told` asked for a failing test first and is counted apart from run G's, Q's and W's. Intervals are Wilson 95% intervals over cells, which treats a task's repeats as independent and so understates the spread when one task passes or fails every time.

The variants with two runs or more:

| variant (task set) | runs | passes per run | passes | rate, Wilson 95% | tasks changed between two runs (mean) |
| --- | --- | --- | --- | --- | --- |
| `told` (symptom) | G, Q, Q, W, W | 8, 5, 5, 6, 5 | 29 of 55 | 0.53 (0.40 to 0.65) | 31% |
| `opus-test-told` (symptom) | O, Q, Q | 9, 5, 4 | 18 of 33 | 0.55 (0.38 to 0.70) | 36% |
| `noted` (symptom) | G, S, S | 3, 6, 4 | 13 of 33 | 0.39 (0.25 to 0.56) | 24% |
| `told-docs` (symptom) | K, V, V | 9, 4, 4 | 17 of 33 | 0.52 (0.35 to 0.67) | 48% |
| `tdd-told` (symptom) | R, V, V | 5, 6, 2 | 13 of 33 | 0.39 (0.25 to 0.56) | 48% |
| `tdd-after` (symptom) | W, W | 3, 4 | 7 of 22 | 0.32 (0.16 to 0.53) | 27% |
| `coder-context` (test shown) | N, T, T | 11, 13, 12 | 36 of 51 | 0.71 (0.57 to 0.81) | 31% |
| `coder-reply16k` (test shown) | N, T, T | 14, 12, 13 | 39 of 51 | 0.76 (0.63 to 0.86) | 16% |
| `lane-tiiny-plan` (test shown) | N, U, U | 8, 11, 11 | 30 of 48 | 0.62 (0.48 to 0.75) | 25% |

Paired over the same tasks, each task scored by its share of passing repeats. The sign test counts the tasks where one variant did better and ignores ties; the difference in pass rate is bootstrapped over tasks:

| A against B | tasks | A better | B better | sign test p | pass rate A, B | A minus B, 95% bootstrap |
| --- | --- | --- | --- | --- | --- | --- |
| `told` against `noted` (symptom) | 11 | 7 | 2 | 0.18 | 0.53, 0.39 | +0.13 (+0.01 to +0.26) |
| `planned-test` against `noted` (symptom) | 11 | 5 | 1 | 0.22 | 0.64, 0.39 | +0.24 (+0.03 to +0.48) |
| `opus-test-told` against `told` (symptom) | 11 | 5 | 5 | 1.0 | 0.55, 0.53 | +0.02 (-0.27 to +0.33) |
| `tdd-told` against `told` (symptom) | 11 | 1 | 8 | 0.04 | 0.39, 0.53 | -0.13 (-0.23 to -0.04) |
| `told-docs` against `told` (symptom) | 11 | 4 | 5 | 1.0 | 0.52, 0.53 | -0.01 (-0.21 to +0.17) |
| `tdd-after` against `told` (symptom) | 11 | 2 | 7 | 0.18 | 0.32, 0.53 | -0.21 (-0.38 to -0.05) |
| `tdd-after` against `tdd-told` (symptom) | 11 | 3 | 5 | 0.73 | 0.32, 0.39 | -0.08 (-0.24 to +0.09) |
| `tiiny-test-told` against `told` (symptom) | 11 | 2 | 7 | 0.18 | 0.18, 0.53 | -0.35 (-0.60 to -0.11) |
| `coder-reply16k` against `coder-context` (test shown) | 17 | 6 | 4 | 0.75 | 0.76, 0.71 | +0.06 (-0.10 to +0.22) |
| `lane-tiiny-plan-d` against `lane-tiiny-plan` (test shown) | 15 | 6 | 3 | 0.51 | 0.73, 0.64 | +0.09 (-0.18 to +0.36) |

One sign test reaches p < 0.05: the test-driven-development skill against `told` (1 task better, 8 worse, p = 0.04). With ten comparisons in the table, at least one such result is expected about two times in five by chance alone, so it is read as a lead. Five bootstrap intervals exclude zero: `told` and the cloud-written test over the bare agent, and three losses against `told`: the local model's own test (one run against five), the skill placed before the sandbox text (three runs against five) and the skill placed after it (two runs against five). The skill's place made no clear difference (`tdd-after` against `tdd-told`, 3 better and 5 worse, p = 0.73). The bootstrap resamples 11 tasks and is optimistic on so few, so these too are leads, not results.

**What "false pass" means here.** In the failure tables, a "false pass" is a failed cell whose last test run in the agent's own conversation passed: the agent saw green and stopped while the author's hidden tests failed. It is a proxy read from the rebuilt conversation (`cells.tsv`, `last_test`): the agent's last run may have covered only some tests, and a cell with no test run counts as none.

**Crowded and cut cells.** Runs were made while the model box was also in other use. A cell whose calls shared the box with another job, had one call cut for the owner's own request, or was refused because the owner had switched the model was voided whatever its result and run again (see "The data"). The check covers the coding cells only. The planning passes of runs N and Nd, where the local model wrote every plan before any cell ran, were not checked: a planning call that shared the box loses its cache and runs slower, which can stretch a plan's time (run Nd's 10.5 minutes a plan) but is not what the cells grade.

## Why cells fail

Every failed cell of runs A to E (23 of 45) was classified from its rebuilt conversation, by the cause that decided it:

| Cause | Commit message (8 failed of 8) | Test shown (3 of 24) | Symptom (12 of 13) | All |
| --- | --- | --- | --- | --- |
| Guessed an interface the prompt never named | 8 |  | 1 | 9 |
| Ran out of time |  |  | 5 | 5 |
| Stopped by the run monitor (5 failed commands in a row) |  |  | 4 | 4 |
| Partial fix, or one lint finding left |  | 2 | 2 | 4 |
| Claimed a pass its own run contradicts |  | 1 |  | 1 |
| Wrong file, or never ran a check |  |  |  | 0 |

- **Interface guesses** are run A's whole story. The hidden tests call `name_process(path)`, `_lead_in_frames()` or read a `scale` key that the commit message never names; the agent built the same behaviour another way, and in two cells changed its own test mock so that its version passed. Its tests passed; the hidden ones could not.
- **Lint decided three cells**: E501, B007, and B009/E501/F821. Two of those agents never ran the lint.
- **The one false claim** (Villani Code): the agent never added the shown test to the test file, imitated it with `python -c`, and reported that it passed.
- **Monitor stops and time-outs** are where the sandbox defect shows (below): three of the four monitor stops, and two of the time-outs, began with the same loop of `python -m pytest`, `pip install -e .`, `--break-system-packages` and import probes. The fourth stop re-read a configuration file that exists on the host but not in the sandbox.

**Where the time goes.** Over all 45 cells, reading prompts took 12.5% of the wall clock and generating 32.7%. The other 54.8% is mostly the gateway's rest between requests, plus the agent's own commands. A median cell took 11 minutes; a median failed one 18.

## The sandbox defect

The traces show the agent trying `pip install` in 37 of 45 cells, passing ones included, and the reason is not the model. The repository's dependencies are installed in its `.venv` before the agent starts, editable, so the venv's import path and its scripts name the repository's path on the host. The sandbox mounted the repository at `/repo` only. Inside it, `.venv/bin/python` could not import the repository's own package (`ModuleNotFoundError: No module named 'hai_context'`), `.venv/bin/pytest` did not start, and `python` on the `PATH` was the system interpreter with none of the dependencies. Only the bench's test helper (`python3 /opt/hai-tests.py`) worked, and the bare agent was never told about it. An agent that ran its tests the usual way saw an import error, tried to install, failed for lack of network, and retried until the run monitor or the clock stopped it.

Fixed in hai-os 3bc9c33: the repository is also mounted at its host path and its `.venv/bin` comes first on the `PATH`. In a real `hai-context` copy inside the sandbox, `python -m pytest tests/test_box_lane.py` now passes 87 tests. Runs A to E stand as measured with that defect: their passes are real, but some of their failures were the environment's. Runs G, I and J repeat the questions in the fixed sandbox.

## Two levers built from the traces

**The agent is not told its sandbox.** The coding lane tells its own agents that they have no network, that the dependencies are installed and which test command to run (`background/coder.py`, `agent_context`); the bare agent the bench ran was told none of it. Variant `told` gives it the same text; in run G it took the agent from 3 to 8 of 11.

**A cloud model writes the failing test.** Run D says the test is what the local model lacks; on a symptom task nobody has written it yet. Variant `planned-test` asks a cloud model (DeepSeek V4.1 Flash, through the same gateway and its caps) to write one failing test that reproduces the symptom and to change nothing else. Only its test files are kept; then the local model makes that test pass, and the test is put back as the cloud model wrote it before grading, so a weakened test cannot pass the cell. The golden tests still grade it, so a wrong test that the local model fits does not pass either. On a toy repository the cloud stage took 48 seconds and cost $0.025; on run G's tasks it took 24 to 111 seconds and $0.010 to $0.080.

## What run O shows

Run O asked whether the two levers of run G add up: Opus (on the subscription, so no metered cost) wrote one failing test from the symptom in under 70 seconds, then the local model, told its sandbox, made it pass. It passed 9 of 11, one more than the sandbox text alone (8 of 11) and two more than DeepSeek's test alone (7 of 11), in 12.2 minutes a task against 16.3 for `told` and 11.3 for DeepSeek's test. Its two repeats in run Q passed 5 and 4, so 9 was its best draw, as 8 was `told`'s: over three runs each the levers did not add up.

Per task, besides 4d7e228, the three variants fail different tasks: `told` misses 9a5bf5d and cadce0f, `planned-test` misses 4e33b87, 92d22cb and cadce0f, and run O misses b220748. Together they solve 10 of 11; only 4d7e228 beats all three. On 4d7e228 run O's agent got its tests to pass (403 of them) while the golden tests still failed; on b220748 it reached the 30-minute limit with one test failing.

Seven of run O's cells ran again. Five, run on the afternoon of 2026-11-27, had a call cut by hai-context for the owner's own request on the box (`owner_first`, D.166): omp reads the cut stream as the end of its run and stops, so the cell measured the owner's use of the box. Those five held all four of run O's first failures and one pass; `void_cells.py` now voids such a cell whatever its result (hai-os c156f8f), and their five reruns on 2026-11-28 passed three, so run O's first reading of 7 of 11 became 9. Of the other two, one, on cadce0f, shared the model box with another job and lost its cache (`void_cells.py`); its rerun passed. The other, on 5e5ce06, read the answer: the bench's repository copy was a full clone, so the agent could list every branch, and it ran `git log --all` and `git show` on the very commit it was graded against. That cell failed anyway. The bench now copies only the history up to the task's start commit and fetches the fixing commit only to grade (hai-os a00cd4d); the cell's rerun on the fixed copy passed. A search of the 385 earlier cells whose tool calls the gateway logged found no other agent reading past its start commit, so no earlier result in this page depended on the leak. Cells that ran entirely on a cloud agent are not in that log and were not checked.

## What run P shows

Run P asked whether the local model can write that first test itself, as a step of its own, so that no cloud model is needed. A first session, told its sandbox, was asked only to write one failing test from the symptom and run it; everything but its test files was thrown away; then a fresh session made the test pass, as in run O with the local model in Opus's place. It passed 2 of 11 (5e5ce06 and 014a041), against 9 of 11 with Opus's test and 8 of 11 with no test step in the same week (5 of 11 in each of `told`'s later repeats, run Q), in 24.4 minutes a task on average. Its first reading was 4 of 11: two more cells, on 14c31b0 and 92d22cb, passed, but hai-context cut one of their calls for the owner's own request on the box (`owner_first`, D.166, the same as five of run O's), so they were voided whatever their result. Both ran again on 2026-11-29, uncut, and both failed. The traces of the writer's own session (`cells.py`, its `writer` field) show where it went wrong:

- **In 2 cells it wrote no test file.** On 014a041 it read the code and stopped without writing anything, and on cadce0f it ran Python snippets through its eval tool and never wrote a file. The fresh session then got the goal alone, as `told` does, and 1 of the 2 passed.
- **In the 9 cells that kept its test, 1 passed (5e5ce06).** The writer ran its test in 5 of those 9 and saw it fail, as asked, in 3 (4d7e228, a865a3a and 92d22cb). On 56a46a2 and 14c31b0 its test passed when it ran it, so it reproduced nothing. Twice (4e33b87 and 5e5ce06) it also edited the source, which the bench threw away. Writing a test took it 6 to 28 minutes in the six cells that recorded the time.
- **Two fixing sessions stopped almost at once.** On 56a46a2 and b220748 the run monitor stopped the agent for repeating a call within its first few calls, both on a test the writer had left.

Run L asked for the same thing inside one session and passed 4 of 11, so moving the test into a step of its own did not help. With the sandbox text kept in both sessions, the reading these runs support is that the test is worth a cloud model: written by Opus or DeepSeek it held the local agent at 7 to 9 of 11 in single runs, written by the local model it cost tasks against having no test at all (2 of 11, against 5 to 8 of 11 for `told`; paired over the 11 tasks, `told` did better on 7 and worse on 1, sign test p = 0.07). No answer leaked: no session of run P ran a git command reaching past its start commit, and no cell shared the model box with another job.

## What run Q shows

Run Q repeated run G's `told` and run O's `opus-test-told` twice each on the same 11 symptom tasks (2026-11-27 21:51 to 2026-11-28 08:37), to read the one-task gap between them. `told` passed 5 and 5 of 11, `opus-test-told` 5 and 4. With runs G and O, that is 18 of 33 each.

| task    | `told` (G, Q, Q) | `opus-test-told` (O, Q, Q) |
| ------- | ---------------- | -------------------------- |
| 5e5ce06 | 3/3              | 1/3                        |
| a865a3a | 3/3              | 2/3                        |
| b220748 | 2/3              | 0/3                        |
| 92d22cb | 2/3              | 1/3                        |
| 4e33b87 | 2/3              | 2/3                        |
| 014a041 | 2/3              | 2/3                        |
| 56a46a2 | 2/3              | 3/3                        |
| 14c31b0 | 1/3              | 1/3                        |
| cadce0f | 1/3              | 3/3                        |
| 9a5bf5d | 0/3              | 3/3                        |
| 4d7e228 | 0/3              | 0/3                        |

- **Run G's 8 of 11 was `told`'s best draw.** Its two repeats passed 5 and 5, and 6 of the 11 tasks changed result between them. Run O's 9 of 11 was `opus-test-told`'s, against 5 and 4 in its repeats. The page's earlier reading of `told` against the other variants used that 8.
- **Opus's test moved which tasks pass, not how many.** It passed cadce0f and 9a5bf5d in all three runs, which `told` passed once and never; `told` passed 5e5ce06 in all three runs and b220748 in two, which Opus's test held to one and none. Only 4d7e228 beat both every time.
- **The two fail differently.** In run Q, `told` failed 12 cells: 5 at the 30-minute limit, one stopped by the run monitor, and in 7 its last test run passed though the golden tests did not. `opus-test-told` failed 13 cells, and was quicker (10.5 minutes a cell against 16.2): one reached the limit, the run monitor stopped 4 (three for repeating the same read, two of them within the first two minutes), and in 7 the agent's last test run passed. A passing test the agent wrote or was given, with the golden tests failing, means it fixed what that test checks and not what the author's tests check.
- **Rerun cells.** Two cells shared the model box with another job and lost its cache (`void_cells.py`) and ran again. One of the reruns, at 08:26, met the owner's own chat on the box: the box switched models, the agent's calls were refused, and it ran a third time. Two more, `told`'s second runs on 4e33b87 and 014a041, both passes, had a call cut by hai-context for the owner's own request (`owner_first`, see run O) and ran again on 2026-11-28: 4e33b87 failed, 014a041 passed. A further cell, `told`'s first run on 014a041, was rerun by mistake: it ended in 20 seconds and looked like an environment failure, but its log shows the model answered its first turn by restating the task, with no tool call, so its first result (a fail) is the one kept. No cell read past its start commit: one agent ran `git log --all`, after the repository copy had stopped holding later commits (hai-os a00cd4d).

## What run R shows

Run L's request to write a failing test first was one line. Run R gave the local agent the project's own test-driven-development skill instead, its full text inlined after the goal as the coding lane does, with the sandbox text kept (`tdd-told`, on the same 11 symptom tasks). It passed 5 of 11 (014a041, 5e5ce06, a865a3a, b220748 and cadce0f) in 15.9 minutes a cell on average, the same as `told`'s two repeats in run Q and 18 of 33 over its three runs. Paired task by task against `told`'s three runs, it did better on 3 and worse on 4 (sign test p = 1.0). Run V ran it twice more (6 and 2 of 11); over three runs it is behind `told` (see "What run V shows").

- **It passed the tasks `told` passes most.** Four of its five passes are tasks `told` passed in two or three of its three runs; the fifth, cadce0f, `told` passed once. It failed three tasks `told` passed twice (92d22cb, 4e33b87 and 56a46a2).
- **The run monitor stopped it three times**, each for repeating a read or a search: on 56a46a2 after 2.6 minutes, on 14c31b0 after 6, both before any edit, and on 9a5bf5d after 24 minutes, also without an edit. One cell reached the 30-minute limit (92d22cb) with its own test failing, and in two (4e33b87 and 4d7e228) its last test run passed while the golden tests did not.
- **It followed the skill's form.** In each of the 8 cells where it edited code it also edited a test file and ran the tests 4 to 11 times, yet passed no more tasks than `told`.

Its first pass, on 2026-11-28, ran while the owner used the box: hai-context cut calls in some cells for the owner's own requests, and in seven the box refused the agent's calls because the owner had switched the model (`unloaded_calls`, hai-os 5ae0828). Those cells were voided and rerun on 2026-11-29 until none was left. No cell read past its start commit.

## What run S shows

Run S ran `noted`, the bare agent (only the symptom, not told its sandbox), twice more on run G's 11 symptom tasks, so that it has three runs like `told` and `opus-test-told`.

- **It passed 6 and 4 of 11, against 3 of 11 in run G.** Over its three runs it passed 13 of 33, against `told`'s 18 of 33. Run G's headline gap, 3 against 8, compared the bare agent's lowest run with the told agent's highest.
- **The told agent still leads, by less.** Task by task over the three runs each, it did better on 5 tasks (14c31b0, 4e33b87, 92d22cb, a865a3a, cadce0f) and worse on 1 (b220748), with 5 ties (p = 0.22, exact sign test). Three tasks passed only when told (14c31b0, 4e33b87 and cadce0f, each in one or two of its three runs); none passed only bare.
- **The bare agent changed less between repeats than the told one.** 2 of 11 tasks changed result between run S's two repeats (56a46a2 and 92d22cb passed only in the first), against 6 of 11 between run Q's two repeats of `told`.
- **It never ran the lint.** In none of its 22 cells, as in none of run G's 11; it ran the tests in 17 of 22. One cell reached the 30-minute limit, and a cell took 13.0 minutes on average, against `told`'s 16.2.
- **All 22 cells are clean.** Four were crowded at first and ran again (three, then one); the history check found no cell reading a later commit.

## What run T shows

Run T ran run N's two bare agents twice more on the 17 test-shown tasks: `coder-context` (told its sandbox) and `coder-reply16k` (the same with a 16,384-token reply cap), to tell whether the cap's three-task lead in run N was noise before the tier's default changes.

- **The lead did not repeat.** `coder-context` passed 13 and 12 of 17, `coder-reply16k` 12 and 13. Over three runs each, 36 of 51 against 39 of 51; task by task the cap did better on 6 tasks and worse on 4, with 7 ties (p = 0.75).
- **No cell stopped on the cap.** None of run T's 68 cells ended a reply on the token limit, with the 4,096 cap or the 16,384 one; in run N one `coder-context` cell did.
- **Tasks swapped between runs.** On 0b6452a the cap passed in run N and failed both times in run T, while `coder-context` did the reverse. 5 of 17 tasks changed result between run T's two repeats of `coder-context`, 3 of 17 for `coder-reply16k`.
- **The capped agent ran the lint more often and took longer:** in 26 of 34 cells against 20, and 10.9 minutes a cell against 8.8.
- **All 68 cells are clean; 15 ran again.** Seven were refused as "not loaded" after the model on the box was switched during the run, five were cut, for the owner's own requests or by a hai-context restart,, and three were crowded. No cell read past its start commit.

## What run U shows

Run U ran run N's `lane-tiiny-plan`, the whole lane replaying the plans the local model wrote in run N, twice more on the same tasks, to tell whether run Nd's new plan-writing prompt (12 of 16 in both its repeats) beat the old plans (8 of 16 in one run).

- **The old plans passed 11 of 16 in both repeats.** Over three runs that is 30 of 48, against the new plans' 24 of 32. On the 15 tasks both plan sets cover, the new plans did better on 6 and worse on 3 (p = 0.51). Run N's 8 was the old plans' low run.
- **Some tasks favour one plan set every time.** 364690e passed in all three runs with the old plans and in neither with the new; 1c0f895 and 4cdcc85 the reverse.
- **Every failed cell was the judge's rejection.** In all 10 failed cells every attempt was rejected. The lane kept the last rejected attempt in 7 of them, and 3 of those 7 passed the golden tests, fewer than run N2's 7 of 8.
- **All 32 cells are clean; 9 ran again.** Seven were cut, for the owner's own requests or by a hai-context restart, and two were crowded. No cell read past its start commit.

## What run V shows

Run V ran `tdd-told` (run R, 5 of 11) and `told-docs` (run K, 9 of 11, the best single run on the symptom tasks) twice more each on the same 11 tasks, so both have three runs like `told`. The reference pages are cut at each task's start commit, as in run K.

- **The reference pages' 9 of 11 did not repeat.** `told-docs` passed 4 and 4 of 11, 17 of 33 over three runs against `told`'s 18 of 33: better on 2 tasks (9a5bf5d and cadce0f), worse on 2 (92d22cb and 5e5ce06), p = 1.0. Run K's 9 was its high run, as run G's 8 was `told`'s.
- **The test-driven-development skill passed 6 and 2 of 11**, 13 of 33 over three runs, the same as the bare agent `noted`. Against `told` it did worse on 5 tasks (14c31b0, 4e33b87, 5e5ce06, 92d22cb and a865a3a), each by one pass of three, and better on none (sign test p = 0.06; bootstrap -0.15, -0.24 to -0.06). It is the closest any comparison here comes to p < 0.05, and the bootstrap over 11 tasks is optimistic, so it is a lead, not a result.
- **The skill made the agent write tests, not pass more.** In all 15 of its cells that edited code it also edited a test file, against 8 of 17 for `told-docs`. It reached the 30-minute limit in 5 of 22 cells against 2, and took 15.2 minutes a cell against 12.1.
- **The agent opened the pages more than in run K.** 4 of the 22 `told-docs` cells read something under `/docs`, 2 of them passing; in run K none of 11 did. Why it now reads them more is not known.
- **Many failures ended early.** The run monitor stopped 6 of `told-docs`' 14 failed cells and 5 of `tdd-told`'s 14 for repeating a read or a search, six of them in under two minutes and before any edit.
- **All 44 cells are clean; one ran again.** The bench's crowding and cut checks voided one `tdd-told` cell (9a5bf5d) after the first pass, and no cell read past its start commit.

## What run W shows

Runs R and V gave the test-driven-development skill between the goal and the sandbox text, as the coding lane does, and it passed fewer tasks than `told`. Run W (2026-12-01 13:43 to 2026-12-02 07:04) put the same skill after the sandbox text instead (`tdd-after`) and ran it twice on the same 11 symptom tasks, with `told` twice beside it as the same-week control.

- **The place did not matter.** `tdd-after` passed 3 and 4 of 11 (7 of 22), against `told`'s 6 and 5 the same week (11 of 22): worse on 3 tasks (92d22cb, a865a3a and b220748) and better on none. Against the skill before the sandbox text (`tdd-told`, 13 of 33 over runs R and V) it did better on 3 tasks and worse on 5 (p = 0.73). Wherever it sits, the skill goes with fewer passes.
- **`told` held its level.** Its two new runs, 6 and 5 of 11, sit inside its earlier 8, 5 and 5, so `told` is now 29 of 55 over five runs, a week apart.
- **The skill again made the agent write tests.** It edited a test file in all 16 of its cells that edited code, against 10 of 17 for `told`, as it did in run V (15 of 15). Both variants took 13.8 and 13.7 minutes a cell; `tdd-after` reached the 30-minute limit in 4 cells, `told` in 3.
- **Early stops.** The run monitor stopped 5 of `tdd-after`'s 15 failed cells and 4 of `told`'s 11 for repeating a read or a search, 6 of them in under two minutes.
- **Seven cells got no reply and ran again.** From 00:13 to 02:09 local time on 2026-12-02, one request from the `scheduler` caller held the model box for almost two hours and ended in an error (its prompt was longer than the model's window); the box then rested for as long. Seven `tdd-after` and `told` cells of the second repeat each waited out their 30 minutes without a single answered call, and the bench had graded them as failures. The bench now voids a cell with no answered call (`void_cells.py`, "unanswered", hai-os 3376c9f); the seven ran again in quiet conditions (6 passed). The crowding and cut checks now void none of the 44 cells, and no cell read past its start commit.

## What it means for the coding lane

Most points below rest on single runs per task; where a variant ran three times, the point gives all three. A gap of four tasks or fewer on these samples is within the noise.

- **A local model can fix real commits when it can see the test.** Who writes the test mattered less than having one, as long as a cloud model wrote it: DeepSeek's and Opus's tests did about as well (7 and 9 of 11, run G and run O; Opus's 18 of 33 over three runs, as many as `told` without a test), and the local model's own did worse than none (4 of 11 in run L, 2 of 11 in run P). Shown the golden test, omp on the local model passed 8 to 14 of 17 tasks across runs I and N. Given only a symptom, it passed 3 of 11 bare and 5 to 8 of 11 (18 of 33 over three runs) when told its sandbox. For the lane, that suggests handing the local coder a test to pass whenever one can be had: the person's own, or one a cloud model writes first, which passed 7 of 11 at about $0.03 a task in run G.
- **Telling the agent its sandbox is the best-supported lever**, though over three runs each its gain over the bare agent is under two tasks a run (18 of 33 against 13 of 33, runs G, Q and S), within the noise, and the lane already does it (`agent_context`). Text added beside it, such as the reference-page mounts (run K) or a request to write a failing test first (runs L and L60), went with fewer passes in four of those five variants (`told-docs` passed one more in its first run, then fewer in two more, run V), and the test-driven-development skill passed fewer over three runs (13 of 33 against `told`'s 29 of 55), whether placed before or after the sandbox text (run W). That is a pattern, not a proven effect. An earlier version of this page also saw fewer lint runs there; that was the bench not counting the test command, which lints too, and counted, the drop is one to three cells.
- **More time, a cloud helper the agent may call, other harnesses and the reference pages showed no gain.** The helper was almost never called, and the pages were almost never opened.
- **The lane's judge rejects work the golden tests would grade, and the lane then throws the work away.** In run N this cost the lane its lead over the bare agent: on seven tasks every attempt was rejected while a bare variant passed. Most rejections were about documentation, scope or how a test was written, which the project's rules ask for and the golden tests do not check. Two were real defects. Since run N, the lane keeps each rejected attempt as a commit outside its branch, and the bench grades the last one beside the end state (hai-os 3f2ddb4). Run N2 reran those cells: 7 of 8 rejected attempts passed the golden tests, and in 4 of the 7 the judge's reason named a behaviour change the tests miss. The judge stops both kinds, so neither dropping it nor trusting it alone is supported. Suggested by Claude: show that kept attempt to the person for review, instead of only its rejection.
- **Opus plans ask for more than the commit did.** They asked for documentation in 16 of 17 tasks, where 6 golden commits touched a Markdown file. Each extra request is more work for the local model and one more thing for the judge to find missing. A plan written by the local model did as well in the lane, in half the time. Told what each instruction must carry, the local planner's plans passed 11 of 15 shared tasks in both of two repeats, but the old plans, run twice more, passed 10 and 11 of those 15 (run U).
- **A larger reply cap gave nothing measurable.** `coder-reply16k` passed 14 of 17 in run N, then level with `coder-context` over two more runs (run T), and no reply in those runs reached the old cap. Suggested by Claude: keep the tier's default.

## The data

Everything the tables above count is published beside this page, in `docs/research/data/2026-11-local-coding-bench/`:

- `plans/`: the plan file of each run, with every variant's settings.
- `tasks/`: the task sets, each task's repository, start and golden commit, and the exact prompt the agent was given (`prompt`; absent for commit-message tasks, which use the commit message).
- `results.jsonl`: one graded row per cell, as the bench wrote it: pass or fail, wall time, cloud cost, files touched, file precision and recall, the gate's failing checks and the tail of its output.
- `cells.tsv`: one line per cell, rebuilt from the gateway's request log: calls, edits, test and lint runs and the last test result the agent saw, tool errors, largest prompt, seconds reading versus generating, cloud calls. Rebuilt on 2026-11-27 after two fixes (hai-os 7c2141f and 8f670a4): the test command a told agent is given (`python3 /opt/hai-tests.py`) now counts as a test run, where earlier copies of this file missed it in every told and lane cell, and a local test writer's session is read apart from the agent it hands to. Rows from run Q's last cell on carry `started_at`, the candidate's start; earlier rows are placed from `ts`, written after grading, so their window starts late by the grading time and its 30-second slack may miss a cell's first calls (hai-os 0cd7c17). Repeats of one task share a key; their lines follow `results.jsonl`'s order.
- Voided cells are left out of both files: a cell other callers crowded off the model box, a cell one of whose calls hai-context cut for the owner's own request (`owner_first`, D.166; hai-os c156f8f), and a cell the box refused as "not loaded" because its model was swapped out under the run (hai-os 5ae0828). Each is voided whatever its result, and each count above is its rerun. Until 2026-11-28 the cut check did not exist, and earlier copies of this page counted five cut cells of run O, two of run P and two of run Q.
- `reports/`: the report the bench wrote for each run.

The repositories the tasks come from are this project's own sidecars, so every start and golden commit can be checked out and graded again. `export.py` in the same folder rebuilds the folder from a bench's state directory and strips absolute paths and the host's name.

## How to rerun it

The bench and its documentation are in `machine/bench` (`README.md`, "Measuring a whole setup"). In short:

1. Build a task set from commits: `engine/.venv/bin/python machine/bench/taskset.py --from-commits --out taskset.json`. A task set whose records carry a `prompt` field replaces the commit message with that prompt; that is how the test-shown and symptom sets were made.
2. Write a plan (`machine/bench/plan.example.toml`): one `[variants.<name>]` per configuration. An `agent` variant names a tier from `background/tiers.toml`; `harness = "pi" | "qwen-code" | "little-coder" | "villani"` swaps the agent; `test_by = "<tier>"` has that tier write the failing test first; an omp agent is given the lane's description of its sandbox unless the variant sets `context = false` (the bare control; plans before 2026-11-27 defaulted to false and now name it). `skill = "<name>"` inlines one of the lane's skills, such as `test-driven-development`, as the lane inlines it for its coder. `self_comparison = true` adds a twin of the first variant.
3. Grade the start and golden states first, free: `plan.py plan.toml --checks-only`.
4. Run it: `engine/.venv/bin/python machine/bench/plan.py plan.toml`. It resumes where it stopped and writes a report with pass rates, spreads and a verdict that names a winner only when the gap beats the twin's noise.
5. Rebuild each cell's conversation: `machine/bench/cells.py plan.toml > cells.tsv`.

A different model box or model is a tier's `model` and `window` in `background/tiers.toml`.

## What is not known

- Most cells are one run. Ten variants ran two times or more: `told` five times, `opus-test-told`, `noted`, `told-docs` and `tdd-told` three times and `tdd-after` twice on the 11 symptom tasks, each moving by three to five tasks between runs, and `coder-context`, `coder-reply16k` and `lane-tiiny-plan` three times and `lane-tiiny-plan-d` twice on the test-shown tasks, each moving by two to three. Every other comparison here is a single run against a single run.
- All tasks come from one project, mostly one repository (`hai-context`), all Python.
- Sampling was the server's default; Qwen's recommended coding sampling was used only with thinking on.
- Whether the "thinking on" cells of runs A, C and D really thought is not known. On 2026-12-16 a lane with thinking set on turned out to run without it: omp 19.1.0 sends the switch only for a model its catalogue marks as a reasoning model, the lane's entry lacked that mark, and the model box then turned thinking off. The session files of these runs are gone, so it cannot be checked whether the same happened here. Read "thinking showed no gain" as untested until a run whose replies hold thinking blocks repeats it.
- Whether the judge's reasons in run N2 are right: the four behaviour changes it named are its own account, not checked against the kept diffs.
- Whether run Nd's planner prompt helps the lane: over three runs of the old plans and two of the new, the new lead by at most one task a run, with 6 tasks better and 3 worse (p = 0.51).
