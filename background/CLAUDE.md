# background

The jobs the box runs on its own: the dream tick, the observer, the coder lane.
The composition's own rules are in `../CLAUDE.md`.

## The snapshot, and the two boxes

- `observe.py` publishes this box's snapshot to `.hai-shared/boxes/<hostname>.json` and sums every box's file into the local snapshot's `boxes` section; the published file never carries that section, or a reader would total the totals.
- Only a box whose `context.day` is today is added to a total — a box that has been off for a week still carries a `context` block, and its numbers are last week's.
- Sessions are never totalled across boxes: `~/.claude/projects` syncs, so both boxes count the same files.
- A file under `.hai-shared/` is written by exactly one box (its own hostname), which is what makes the directory safe to carry over Syncthing; no live SQLite store ever crosses.
- `HAI_BOXES` moves that directory, and a test that runs `observe.py` must set it, or the suite publishes a phantom box into the synced directory.
- `stores.py` (D.36) carries the same single-writer rule one step further: it dumps `knowledge_chunks`/`documents` rows — never the live `.db`, never the FTS5 shadow tables `iterdump()` also yields — to `.hai-shared/stores/<hostname>-*.sql`. Loading the *other* box's dump back in opens the target `.db` read-write, so that step is manual, not something a job does unattended; stop whatever holds the store open first.

## Driving omp

- omp's session JSONL nests role, content and usage under `message`; a tool call is a `custom` row whose `customType` is `tool_execution_start`, and the exit is one carrying `data.kind` (`normal` when clean).
- An omp hook has 30 seconds to answer a `tool_call`; past that omp logs `Extension handler timed out` and runs the call as if no hook objected, so a gate that waits longer than 30s fails *open* (`machine/policy/omp_hook.js`'s `APPROVAL_WAIT_MS` cannot be reached).
- `omp -p --mode json` prints the whole session to stdout — never pass that on as a summary; the transcript's last assistant message is the run's own handover.

- An `omp` tier names the `hai` provider and nothing else: hai-context meters and fences the cloud models as well as the local one, and `run_tier` refuses any other provider (DECISIONS D.43).
- The coder sandbox carries no cloud key and allows no egress but `127.0.0.1`; a tier that needs a cloud model gets it through hai-context.
- `run_tier` appends every run it launches to `coder.RUNS` (`~/.local/state/hai/coder/runs.jsonl`), which the trust panel reads; a new lane records nothing unless it goes through `run_tier`.
- Every omp level runs inside `machine/bench/sandbox.py`'s bwrap (D.45): repo writable at `/repo`, omp and `machine/policy` read-only, a throwaway `~/.omp` holding only `models.yml`, and no lane at all on a box without `bwrap`.
- An omp child with an inherited stdin parks in its `readPipedInput` phase until EOF and burns the run's budget before the first token; `run_step` hands it `stdin=DEVNULL`.
- The hook blocks a parked approval at 20s and remembers the row, so the model's retry resumes it rather than parking a second one — that is what makes a wait shorter than a person honest.

## Driving a headless claude

- A headless `claude -p` Bash tool snapshots the owner's login zsh outside its sandbox, so stripping the child env leaks rc exports; `sandbox.credentials.envVars` deny is the fence (`coder.py` `claude_settings`).
- `permissions.blockReadsOutsideWorkingDirectories` masks Bash reads outside cwd too; `sandbox.filesystem.allowRead` must reopen the interpreter, uv's `cpython-3.12-*` symlink dir included.
- `claude --setting-sources project` still loads every installed plugin; only `enabledPlugins` false per name turns them off.
