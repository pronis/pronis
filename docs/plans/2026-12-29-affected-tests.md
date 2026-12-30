# Run the tests a change can affect

The owner asked for it on 2026-12-29 and said go the same day: planned, tested thoroughly, optional, and on by default when the tests are run. After a review on 2026-12-30 he agreed to two changes, marked below: it follows whole files, and the recording is off until somebody switches it on. The measurements behind it are in [`docs/research/2026-12-29-affected-tests.md`](../research/2026-12-29-affected-tests.md). Branch `affected-tests`.

## Who uses it

| Who | How | What goes wrong around them |
| --- | --- | --- |
| The coding lane's agent, often a small local model | `python3 /opt/pronis-tests.py` in its sandbox, and by itself after an edit | no git, no network, a read-only map, a half-finished edit, a test that hangs |
| A person or Claude Code in a checkout or a worktree | `run_tests.py` with no arguments | no map yet, a map from another branch, uncommitted edits, a peer editing the same tree |
| The box, when idle | the `test-map` job | a file edited while a test is recorded, a test that fails under the trace, no `strace`, the run stopped halfway |
| Someone who never works on the code | nothing | the job must cost them nothing |

## Design

- **`background/affected.py`**, standard library only, because the lane's sandbox runs it with the system's Python. It holds the map (one SQLite file, `pronis-gate/tests.sqlite` in the clone's common git folder, so every worktree reads the same one), the selection, and the pytest plugin that records.
- **What is recorded for each test that passed:** a hash of every file it opened or started, child processes included (`strace`); whether each path it looked for existed; the names in each folder it listed; and a hash of each module its file imported. (Until 2026-12-30: of each function it executed. `DECISIONS.md` D.220 says why that went.) What ran before the first test, or in a fixture wider than one test, counts for every test of the file.
- **Selection:** a test runs when it has no record or when any of its hashes differs from the tree in front of it. It needs no git and works on uncommitted edits, on any branch.
- **Running does not record.** Tracing doubles a run's time. It is safe to leave out: a changed file keeps its tests selected until they are recorded again, so a second edit in something the first one started calling is still caught. The cost is a selection that grows until the next recording.
- **Recording** is the `test-map` job, on idle: only tests without a valid record, in small groups so one slow file does not hold the rest. A test whose files changed while it ran is not recorded.
- **Settings:** the job is off until switched on (2026-12-30; it first armed itself when somebody ran the command), and a notice says so once to whoever runs the tests without a map. With a map the selection is on by default: `--all` or `PRONIS_AFFECTED_TESTS=0` runs everything. Named test files run exactly as asked, as today. No map, or no `strace` to make one, means every test runs, and it says so.
- **The gate stays whole.** It also checks the map: a test that fails there though its record says nothing it uses changed is a miss, printed and logged.
- **Claude Code is told, never run for.** A hook runs outside a tab's sandbox, so a hook that started the tests would run code an agent just wrote with none of its limits. A line in `CLAUDE.md`, which every session loads, says which command to run; the agent runs it under its own permissions. The lane's agent and its hook are both inside the sandbox, so there the hook does run them.
- **In a lane's worktree, only what was written since it was ready is a change.** The worktree has none of the sidecars, so every test that reads one differs from its record before the agent does anything.
- **What git answers from is an input too:** the list of tracked files for a test that opened the index, the last commit's tree for one that read objects or refs. A test that starts a sandbox of its own is traced without seccomp, which a nested sandbox does not survive.

Turned down: coverage.py (monitoring does it for free and adds no dependency); recording on every run (twice the time in the loop it is meant to shorten); pytest-testmon and `codegraph affected` (the research note); making a bare `pytest` skip tests (someone reading "passed" would believe the suite ran).

## Chunks

Each ends with its tests passing and a commit.

1. **Map, recorder, selection** (`background/affected.py`, `background/test_affected.py`). Done when, on a small repository built in the test, each kind of change selects exactly the tests it should: code, docstring only, data file, shell script run by a child, script imported by a child Python, new file in a listed folder, a looked-for file appearing, module fixture, conftest, test name with spaces, quotes and a backslash, failing test, file edited during the recording, stopped recording, no map, damaged map.
2. **The command** (`background/run_tests.py`). Done when no arguments runs the affected tests, the closest to the change first, then the quickest; a test that failed before the change too is named as such; `--limit` says how many it did not reach; `--all`, the setting and named files behave as above; and its output stays one line when all pass.
3. **The job** (`background/jobs.toml`, `docs/background.md`). Done when it records this repository on this box, ships off, and carries on after being killed.
4. **The gate's miss check** (`.conductor-check`). Done when a planted miss is printed and logged and the gate's verdict is unchanged.
5. **The lane and Claude Code** (`background/coder.py`, `machine/policy/`, `docs/coding-lane.md`). Done when an agent's sandbox really selects from the map, a failing edit comes back with the failure, and a hanging test cannot hold the agent.
6. **Proof on the finished code.** The 59 commits again with the real recorder and selector; the sandbox tests the first proof could not judge; a map several days old. Any miss is explained and fixed before this is called done.

Not in this change: the engine's and the sidecars' maps (the job takes a list of repositories, the root alone at first), and measuring on the local model whether the hook improves its work, which needs the model box for an evening the owner picks.
