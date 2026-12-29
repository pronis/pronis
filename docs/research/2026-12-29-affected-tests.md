# Running only the tests an edit can affect, 2026-12-29

The question: can the tests that an edit can affect be found automatically and run right after it, so that a coding agent, above all a small local model, gets its answer in seconds instead of minutes? Measured on the root suite of this repository; the design at the end was built the same day (`docs/plans/2026-12-29-affected-tests.md`; how it works is in `docs/coding-lane.md`).

## Answer

Yes for speed, with a recorded map of what each test really touches. No ready-made tool covers this repository, because most of its test files read files that are not Python or start other programs, and the tools follow Python imports or Python coverage only. In a check against 59 past commits, the selection held every test that really failed (370 of 370, "Does it select the right tests?" below). The full gate still stays before a merge, because that check leaves some cases out.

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

### The same check on the finished code

`proof/judge_built.py` undoes the same 59 commits in a real worktree and asks the code that ships, with a map its own recorder made: 370 of 370 failing tests chosen, none missed (2 of them only because they always run). The median is 109 tests and 31 of 1,192 test-seconds, the 90th percentile 236 test-seconds, and choosing takes about 1 s. Tests with no valid record come on top, on every run: 170 here, most of them because a repository linked into the worktree had a new commit.

Past commits only show breaks somebody made. Three reviews by agents that built edits to fool it found more than thirty it missed, among them a module only a `conftest.py` imports, a function moved below its use, and a folder listed by a child process. Each now has a test in `background/test_affected.py` or is named as a limit in `docs/coding-lane.md`. Closing them is why the selection is wider than the 57 tests and 14 seconds of the first version.

`proof/seeded.py` then broke code at random (before the third review's fixes, which only make more tests run): in eight rounds, functions that raise, modules that fail to import and emptied data files, 8 functions, 2 modules or 15 files at a time. The 27,000 runs of tests that were left out all passed. A round counts only what the selection leaves out, so it says nothing about how much it runs too many.

A map from other days leaves out less, and what it leaves out still holds. With the first version's map on the code of one day before, 1,013 tests were left out, and of six days before, 536; all of them pass there (`proof/left_out.py`). The map was newer than the code here, where in use it is older; the comparison is the same both ways.

## Existing tools

- **[pytest-testmon](https://pypi.org/project/pytest-testmon/) 2.4.2** is maintained and selects by executed code block. Files that are not Python are [not dependencies](https://github.com/tarpas/pytest-testmon/issues/178), and reading its source suggests child processes are not followed either (not run). Edits made during a run are an [open false negative](https://github.com/tarpas/pytest-testmon/issues/297), which matters with an agent editing.
- **[pytest-impacted](https://github.com/promptromp/pytest-impacted) 0.47.3** follows imports and lets data files be declared by hand. It does not mention child processes.
- **`codegraph affected`** follows symbol references across files: too wide or empty here, as measured.
- **Predictive selection** ([Meta](https://arxiv.org/abs/1810.05286), CloudBees) learns from a large history of failures, which this repository does not have.
- **`surface/scripts/gate_trace.py`** already audits with `strace` what each browser leg of surface's gate reads, and the gate skips a leg whose files are unchanged since it passed. The proposal applies the same idea to each test.

## Does it help a local model?

Partly supported, not settled. [TDAD](https://arxiv.org/html/2603.17973v2) gave Qwen3-Coder 30B a map from code to tests: on 100 SWE-bench Verified instances, the share of passing tests it broke fell from 6.08% to 1.82%, while the share of issues solved went from 31% to 29%. Telling the model to work test-first without the map made breakage worse (9.94%). In this repository's own bench a failing test written by a cloud model raised the local model's passes on real fixes from 3 to 7 of 11 (`2026-11-local-coding-bench.md`). No controlled study of running affected tests after every edit was found.

## Design (suggested by Claude, built since)

1. **Record.** A background job runs the suite and stores, per test, the files it opened (child processes included), the functions it executed and its duration. Tests that run later refresh their own entry.
2. **Select.** `background/run_tests.py`, which the lane's agent already calls, runs with no arguments (built as the default, not as an option): it compares the working tree with the recorded map and runs the affected tests, the quickest and closest first, within a time limit that is a setting. A test with no entry always runs; a changed `conftest.py` or lock file runs everything. It says how many affected tests it did not reach.
3. **Feed back.** A hook runs it after an edit, in the lane and in Claude Code, and shows the model failures only. (Built for the lane; Claude Code gets the command in `CLAUDE.md` instead, because a hook runs outside the tab's sandbox.)
4. **Keep the gate.** The full suite still runs before a merge, and each failure the selection had left out is logged as a miss.

It is done when the 73 tests above are recorded and judged too, when a map some days old still shows no miss, and when the lane's bench has been run with and without the hook on the local model.

## Limits of these numbers

The map is today's, so old commits are approximated. One test file fails under `strace` (`machine/policy/test_tab_sandbox.py`) and one failed once (`machine/boot/test_box_arrival.py`), so their entries may be incomplete. A test that lists a folder, or checks that a file is absent, depends on something the map does not record. Only the root suite was measured, not the sidecars or the engine.

The scripts are in `data/2026-12-29-affected-tests/`: the first measurements at its top, the check against past commits in `proof/`.
