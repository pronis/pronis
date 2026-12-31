# Running only the tests an edit can affect, 2026-12-29

The question: can the tests that an edit can affect be found automatically and run right after it, so that a coding agent, above all a small local model, gets its answer in seconds instead of minutes? Measured on the root suite of this repository; the design at the end was built the same day (`docs/plans/2026-12-29-affected-tests.md`; how it works is in `docs/coding-lane.md`).

## Answer

Yes for speed, with a recorded map of what each test really touches. No ready-made tool covers this repository, because most of its test files read files that are not Python or start other programs, and the tools follow Python imports or Python coverage only. In a check against past commits undone one at a time, the selection held every test that really failed ("Does it select the right tests?" below). The full gate still stays before a merge, because that check leaves some cases out. Following whole files does nearly as well as following single functions, with less code to trust ("Functions or whole files").

## Measurements

Galaxy Book, load average 10 to 18 from other work, root suite without the two legs the gate already skips when unchanged (`machine/install/test_install*.py`, `machine/bench`).

| What | Result |
|---|---|
| Full suite, 8 workers | 3,300 tests passed, 175 s wall, 908 test-seconds |
| Same, recording coverage per test | 257 s wall |
| Recording opened files with `strace`, 6 test files at once | 840 s wall |
| Test files that read a tracked file that is not Python | 112 of 137 |
| `codegraph affected` with its default patterns | matches none of the 163 root test files |
| `codegraph affected background/coder.py -f '**/test_*.py'` | 144 of 163 test files |

The last 200 commits were replayed against the recorded map, giving the test-seconds each would have needed (the full suite is 908):

| Map | Median | 90th percentile | Mean |
|---|---|---|---|
| Files each test file opened | 56 | 495 | 159 |
| Files each test opened, plus the functions it executed | 28 | 341 | 93 |

An agent edits one function at a time, which is smaller than a commit. Over 137 function edits found in the last 400 commits, the median selection was 29 tests and 21 test-seconds, and the 90th percentile 273 test-seconds. Six edited functions were drawn at random and their selections run for real: five took 8 to 16 s wall, and one in `background/coder.py` (141 tests) took 56 s.

Three costs stand out:

- **Changes outside any function.** 341 file changes touched a constant, an import or other top-level code, against 137 function edits. Such a change selects every test that imports the file. Following which functions use the changed name would narrow it.
- **Tests that scan the whole tree.** `machine/addons/test_guards.py` and a few like it read nearly every file, so every edit selects them. They belong at the commit, not after each edit.
- **Slow single tests.** `background/test_coder.py` holds 227 of the 908 test-seconds.

## Does it select the right tests?

Each past commit was undone on today's code, its tests kept, and the suite was run to see which tests really fail. A failing test the selection does not hold is a miss. The commits are the 59 of the last 500 that change both code and a root test and whose code change undoes cleanly. The map was recorded once, on today's code, in one pass of `strace` and coverage together (1,186 s, nearly all of it `background/test_coder.py`).

| | Result |
|---|---|
| Commits that broke at least one test | 56 of 59 |
| Failing tests selected | 370 of 370 |
| Same map without file reads, only imports and executed functions | misses 44, in 17 commits |
| Selected per commit, median | 62 tests, 27 of 1,192 test-seconds |
| Selected per commit, 90th percentile | 517 test-seconds |
| Commits selecting under 60 test-seconds | 41 of 59 |

The first scoring had one miss: the recorder stored a test name holding a backslash with the backslash doubled. It was fixed in the recorder and in the recorded names, and the same commits scored again.

What this check does not show:

- 73 tests fail in the private copy of the checkout even on clean code, most of them because they start a sandbox of their own. They could not be judged, and most are in `background/test_coder.py`. With the 7 others that have no usable recording they are left out of the sizes above; running them every time would add about 300 test-seconds.
- Three commits account for 240 of the 370 failing tests, so the count of commits says more than the count of tests.
- A commit whose tests did not cover its change shows nothing here.

### Functions or whole files

The first finished version followed the functions a test executed. A second look on 2026-12-30 found that it mostly did not: a module holding a word such as `__doc__` or `getsource` was tracked as a whole, because its code may read other code, and `affected.py` held those words itself, in the set it searched for. `coder.py` imports it, so 2,052 tests were tied to whole files by accident. With that removed, both rules were scored on one map, on the 58 commits that still undo:

| Test-seconds beyond the always-run | Median | 75th percentile | 90th percentile | Mean |
|---|---|---|---|---|
| Single functions | 30 | 53 | 776 | 134 |
| Whole files | 35 | 159 | 894 | 226 |

Neither missed any of the 369 broken tests. Whole files cost most in the edits between the small and the large, and remove every way for code that reads code to escape, so the version that ships follows whole files.

### The same check on the finished code

`proof/judge.py` undoes the commits in real worktrees and asks the code that ships, with a map its own recorder made on 2026-12-30: of 59 commits 58 still undo, they broke 369 tests, and none was missed. With nothing changed, 23 of 4,149 tests run, because they have no record: they were skipped or failed when they were recorded. None of the 369 was chosen only for that reason.

| Selected per commit | |
|---|---|
| Median | 190 tests, 42 of 1,192 test-seconds |
| 75th percentile | 170 test-seconds |
| 90th percentile | 906 test-seconds |
| Mean | 219 test-seconds |
| The first 10 seconds hold a test that breaks | 51 of the 55 commits that broke a test |

An earlier count the same day gave a median of 15 and a mean of 146 test-seconds. It left out the tests without a record, 40 at that moment. Those were not shown to explain the whole difference, so use the figures here, where nearly every test is recorded.

The figures in the first table assume an otherwise unchanged checkout, and three things outdate many records at once, measured on this map:

| What happened | Tests selected | Their time when recorded |
|---|---|---|
| Nothing | 23 | 23 s |
| A new file in the root folder | 595 | 3,008 s |
| A new file in `background/` | 203 | 1,505 s |

(A recording makes a test slower, and several ran side by side, so these seconds compare only with each other.) Of the 595, 572 list the root while they run. A new file in `background/` first selected 1,819: `background/conftest.py` loads `openjarvis`, which asks for its own version, and `importlib.metadata` lists every folder of `sys.path` to answer. The recorder now leaves that listing out in pytest's own process; in a Python that a test starts it still counts. The map keeps a folder's whole list of names, not the pattern a test asked for. A commit in a linked sidecar outdates about 120 tests (counted on the map before this one), the slow install tests, which read that repository's last commit. All of these run too much, never too little.

One commit in ten still selects most of the suite: it touches a file nearly everything imports. The last row is what a lane's agent sees right after an edit: a pass there is a good sign, not a proof.

Recording all of it takes about 11 minutes with nine workers, and took 23 with six on a computer short of memory. It took 21 with four workers and a log reader that did not yet skip lines it had already read; how much of the difference each made was not measured.

Past commits only show breaks somebody made. Five reviews by agents that built edits to fool it found some forty it missed, among them a module only a `conftest.py` imports and a folder listed by a child process. Each now has a test in `background/test_affected.py`, went away with the functions, or is named as a limit in `docs/coding-lane.md`.

`proof/seeded.py` breaks code at random and then runs everything the selection leaves out. Six rounds on 2026-12-30 broke 1 to 15 places each and ran 8,867 left-out tests, those recorded at up to 5 seconds. One failed once, and passed six times out of six on the same break: it allowed a program 1.5 seconds to start on a busy computer. The version that followed functions had 27,000 such runs without a failure. A round counts only what the selection leaves out, so it says nothing about how much it runs too many.

A map from other days leaves out less, and what it leaves out still holds. With the first version's map on the code of one day before, 1,013 tests were left out, and of six days before, 536; all of them pass there (`proof/left_out.py`; not repeated with whole files, which leave out fewer). The map was newer than the code here, where in use it is older; the comparison is the same both ways.

## Existing tools

- **[pytest-testmon](https://pypi.org/project/pytest-testmon/) 2.4.2** is maintained and selects by executed code block. Files that are not Python are [not dependencies](https://github.com/tarpas/pytest-testmon/issues/178), and reading its source suggests child processes are not followed either (not run). Edits made during a run are an [open false negative](https://github.com/tarpas/pytest-testmon/issues/297), which matters with an agent editing.
- **[pytest-impacted](https://github.com/promptromp/pytest-impacted) 0.47.3** follows imports and lets data files be declared by hand. It does not mention child processes.
- **`codegraph affected`** follows symbol references across files: too wide or empty here, as measured.
- **Predictive selection** ([Meta](https://arxiv.org/abs/1810.05286), CloudBees) learns from a large history of failures, which this repository does not have.
- **`surface/scripts/gate_trace.py`** already audits with `strace` what each browser leg of surface's gate reads, and the gate skips a leg whose files are unchanged since it passed. The proposal applies the same idea to each test.

## Does it help a local model?

Partly supported, not settled. [TDAD](https://arxiv.org/html/2603.17973v2) gave Qwen3-Coder 30B a map from code to tests: on 100 SWE-bench Verified instances, the share of passing tests it broke fell from 6.08% to 1.82%, while the share of issues solved went from 31% to 29%. Telling the model to work test-first without the map made breakage worse (9.94%). In this repository's own bench a failing test written by a cloud model raised the local model's passes on real fixes from 3 to 7 of 11 (`2026-11-local-coding-bench.md`). No controlled study of running affected tests after every edit was found.

### Measured here: whether it solves more tasks, which is not what it is for

The feature is there for speed: the full suite is too slow to run after every edit, and the tests a change can affect usually are not (the sizes are under "The same check on the finished code" above). This comparison asked something else, whether the local model also finishes more tasks with it. It saw no difference and could hardly have shown one. It did not measure speed: the times below are whole attempts, reading and thinking included, so they say nothing about how long the tests took.

On 2026-12-30 and 31, `Qwen/Qwen4-35B-A3B` on the Tiiny attempted seven past fixes of this repository (an eighth was dropped: its tests already passed before the fix), with and without the tests that run after an edit. Both variants had the grading tests in their prompt and were told to run tests before stopping: the affected ones with the feature, the touched test files without it. Two attempts per task and variant were planned; the run reached its 14-hour limit after 21 of 28. One earlier attempt, with the feature, is left out: it was made before the grading was repaired and its grading stopped because the engine was missing there. It was made again, and passed; both edited files.

| | Passed | Ended with no file changed | Mean time |
|---|---|---|---|
| Tests run after each edit | 2 of 10 | 7 of 10 | 33 min |
| Without | 2 of 11 | 8 of 11 | 37 min |

- **The model rarely got as far as an edit.** In 15 of 21 attempts it changed nothing. In 14 of those the run monitor stopped it while it was still reading and searching, for 150 calls without a change or for repeating a call; in the other it ended by itself with unfinished code in its reply. A result that arrives after an edit cannot help there. Each variant won two tasks, none of them the same, which fits chance.
- **Where it did edit, the results arrived but were mostly noise.** Three of the counted attempts with the feature changed files and got 16 results: two ran out of time and 14 showed failures. Of the 172 failures in those (counted from the attempts' session logs, which the bench does not keep), about 98 are tests that also fail in this sandbox with the correct fix in place. The tests the task was about were among them in all three attempts, two of which passed.
- **Limits.** One model, seven tasks from one repository, no more than two counted attempts each. 293 to 360 of more than 4,000 tests fail in the grading sandbox even on the reference fix, so a break only they catch goes unseen, equally for both.

Two things would have to change before measuring again (suggested by Claude): the results leave out tests that failed before the first edit, and the attempts start from a point where the model does edit, for example with the files to change named in the task.

## Design (suggested by Claude, built since)

1. **Record.** A background job runs the suite and stores, per test, the files it opened (child processes included), the functions it executed and its duration. (Built with whole files instead of functions, and off until switched on.) Tests that run later refresh their own entry.
2. **Select.** `background/run_tests.py`, which the lane's agent already calls, runs with no arguments (built as the default, not as an option): it compares the working tree with the recorded map and runs the affected tests, the quickest and closest first, within a time limit that is a setting. A test with no entry always runs; a changed `conftest.py` or lock file runs everything. It says how many affected tests it did not reach.
3. **Feed back.** A hook runs it after an edit, in the lane and in Claude Code, and shows the model failures only. (Built for the lane; Claude Code gets the command in `CLAUDE.md` instead, because a hook runs outside the tab's sandbox.)
4. **Keep the gate.** The full suite still runs before a merge, and each failure the selection had left out is logged as a miss.

It is done when the 73 tests above are recorded and judged too, when a map some days old still shows no miss, and when the lane's bench has shown whether the hook helps the local model (run once, without an answer: see above).

## Limits of these numbers

The map is today's, so old commits are approximated. One test file fails under `strace` (`machine/policy/test_tab_sandbox.py`) and one failed once (`machine/boot/test_box_arrival.py`), so their entries may be incomplete. A test that lists a folder, or checks that a file is absent, depends on something the map does not record. Only the root suite was measured, not the sidecars or the engine.

The first measurements came from throwaway scripts that are gone (the last commit holding them is `a2845834`). What can serve again is in `data/2026-12-29-affected-tests/proof/`: `plan.py` and `truth.py` find past commits that undo and the tests each really breaks, `judge.py` scores the selection against them, `seeded.py` breaks code at random, `left_out.py` lists what an older checkout would leave out. `lane_tasks.py`, beside that folder, makes the tasks and maps of the comparison on the local model.
