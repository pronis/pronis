# Running only the tests an edit can affect, 2026-12-29

The question: can the tests that an edit can affect be found automatically and run right after it, so that a coding agent, above all a small local model, gets its answer in seconds instead of minutes? Measured on the root suite of this repository; nothing described under "Proposed design" is built.

## Answer

Yes for speed, with a recorded map of what each test really touches. No ready-made tool covers this repository, because most of its test files read files that are not Python or start other programs, and the tools follow Python imports or Python coverage only. Whether such a selection ever leaves out a test that would have failed is not measured, so the full gate stays before a merge.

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

## Existing tools

- **[pytest-testmon](https://pypi.org/project/pytest-testmon/) 2.4.2** is maintained and selects by executed code block. Files that are not Python are [not dependencies](https://github.com/tarpas/pytest-testmon/issues/178), and reading its source suggests child processes are not followed either (not run). Edits made during a run are an [open false negative](https://github.com/tarpas/pytest-testmon/issues/297), which matters with an agent editing.
- **[pytest-impacted](https://github.com/promptromp/pytest-impacted) 0.47.3** follows imports and lets data files be declared by hand. It does not mention child processes.
- **`codegraph affected`** follows symbol references across files: too wide or empty here, as measured.
- **Predictive selection** ([Meta](https://arxiv.org/abs/1810.05286), CloudBees) learns from a large history of failures, which this repository does not have.
- **`surface/scripts/gate_trace.py`** already audits with `strace` what each browser leg of surface's gate reads, and the gate skips a leg whose files are unchanged since it passed. The proposal applies the same idea to each test.

## Does it help a local model?

Partly supported, not settled. [TDAD](https://arxiv.org/html/2603.17973v2) gave Qwen3-Coder 30B a map from code to tests: on 100 SWE-bench Verified instances, the share of passing tests it broke fell from 6.08% to 1.82%, while the share of issues solved went from 31% to 29%. Telling the model to work test-first without the map made breakage worse (9.94%). In this repository's own bench a failing test written by a cloud model raised the local model's passes on real fixes from 3 to 7 of 11 (`2026-11-local-coding-bench.md`). No controlled study of running affected tests after every edit was found.

## Proposed design (suggested by Claude, not built)

1. **Record.** A background job runs the suite and stores, per test, the files it opened (child processes included), the functions it executed and its duration. Tests that run later refresh their own entry.
2. **Select.** `background/run_tests.py`, which the lane's agent already calls, gains a `--changed` option: it compares the working tree with the recorded map and runs the affected tests, the quickest and closest first, within a time limit that is a setting. A test with no entry always runs; a changed `conftest.py` or lock file runs everything. It says how many affected tests it did not reach.
3. **Feed back.** A hook runs it after an edit, in the lane and in Claude Code, and shows the model failures only.
4. **Keep the gate.** The full suite still runs before a merge, and each failure the selection had left out is logged as a miss.

It is done when seeded breaks show no unexplained miss (break a function, run the selection and the full suite, compare), and when the lane's bench has been run with and without the hook on the local model.

## Limits of these numbers

The map is today's, so old commits are approximated. One test file fails under `strace` (`machine/policy/test_tab_sandbox.py`) and one failed once (`machine/boot/test_box_arrival.py`), so their entries may be incomplete. A test that lists a folder, or checks that a file is absent, depends on something the map does not record. Only the root suite was measured, not the sidecars or the engine.

The scripts are in `data/2026-12-29-affected-tests/`.
