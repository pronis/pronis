# background

The jobs the box runs on its own: the dream tick, the observer, the coder lane. The composition's own rules are in `../CLAUDE.md`.

## The snapshot, and the two boxes

- `dream.toml` is read only through `trust.load_dream`, which merges the owner's gitignored `dream.local.toml` over it; the dial, his caps and the dream knobs are written to the overlay, never to the tracked file.
- `observe.py` publishes this box's snapshot to `.hai-shared/boxes/<hostname>.json` and sums every box's file into the local snapshot's `boxes` section; the published file never carries that section, or a reader would total the totals.
- Only a box whose `context.day` is today is added to a total — a box that has been off for a week still carries a `context` block, and its numbers are last week's.
- Sessions are never totalled across boxes: `~/.claude/projects` syncs, so both boxes count the same files.
- A file under `.hai-shared/` is written by exactly one box (its own hostname), which is what makes the directory safe to carry over Syncthing; no live SQLite store ever crosses.
- `PRONIS_BOXES` moves that directory, and a test that runs `observe.py` must set it, or the suite publishes a phantom box into the synced directory.
- `stores.py` (D.36) carries the same single-writer rule one step further: it dumps `knowledge_chunks`/`documents`/`sessions`/`session_messages` rows (named columns, never the live `.db`, never the FTS5 shadow tables) and a copy of the facts file to `.hai-shared/stores/<hostname>-*`. `stores_import.py` (job `stores-import`) merges the _other_ host's files in through a TEMP staging table, accepting only the exact INSERT form `stores.py` writes; a hard delete does not cross.
- The owner's fact review crosses as `<hostname>-facts-decisions.json`, written and merged only by surface's `facts.decisions`/`facts.merge` (imported from the composition): the later archive or restore wins, and the import never appends a fact back over this box's archive.
- A knowledge document is deleted with `stores.py forget <doc_id>` (a `deleted_at` tombstone the import carries, D.96), never a DELETE, which the other box's dump undoes.
- Rows a box derives from files git carries (`stores.LOCAL`: `hai-os-docs`, `system:*`) never cross; the dump leaves them out and the import drops them (D.97).

## Driving omp

- omp's session JSONL nests role, content and usage under `message`; a tool call is a `custom` row whose `customType` is `tool_execution_start`, and the exit is one carrying `data.kind` (`normal` when clean).
- An omp hook has 30 seconds to answer a `tool_call`; past that omp logs `Extension handler timed out` and runs the call as if no hook objected, so a gate that waits longer than 30s fails _open_ (`machine/policy/omp_hook.js`'s `APPROVAL_WAIT_MS` cannot be reached).
- `omp -p --mode json` prints the whole session to stdout — never pass that on as a summary; the transcript's last assistant message is the run's own handover.

- An `omp` tier names the `hai` provider and nothing else: context meters and fences the cloud models as well as the local one, and `run_tier` refuses any other provider (DECISIONS D.43).
- The coder sandbox carries no cloud key and allows no egress but `127.0.0.1`; a tier that needs a cloud model gets it through context.
- `run_tier` appends every run it launches to `coder.RUNS` (`~/.local/state/pronis/coder/runs.jsonl`), which the trust panel reads as real money; a new lane records nothing unless it goes through `run_tier`.
- Each row carries `fenced` (true for an `omp` runner, which reaches its model through context): the panel adds only the unfenced rows to the fenced ledger, so a run is never charged twice. A row with no such key predates D.43 and counts as unfenced.
- That path is read off the module per call, never bound as a default argument, and `background/conftest.py` redirects it for the whole suite — a fake runner otherwise writes fabricated spend into the owner's own record. A shared setup never imports `coder.py` or `runner.py` only to redirect them (`machine/patch_on_load.py` patches them as they load): every test beside it would then run again on each edit of theirs.
- Every omp level runs inside `machine/bench/sandbox.py`'s bwrap (D.45): repo writable at `/repo`, omp and `machine/policy` read-only, a throwaway `~/.omp` holding only `models.yml` (copied from `surface/omp-door-models.yml`), and no lane at all on a box without `bwrap`.
- A goal run (`run_goal`, `--goal`/`--goal-file`) works in its own worktree on branch `hai-coder/<run>`, never in the checkout it was pointed at; the branch is deleted when its tree matches the base, since the lane can leave empty commits.
- An omp executor gets only `OMP_TOOLS` (`--tools=`, a whitelist); a new omp tool reaches it only by being added there.
- A read-only omp run (planner, judge) gets `OMP_READER_TOOLS` and its repo `--ro-bind`; both fences stay (D.91).
- Only the planner's `claude` run gets `WEB_TOOLS`, allowed in `permissions.allow` as well as listed: `dontAsk` refuses a tool nothing pre-approved.
- `thinking` is set only on an `omp` tier (`load_catalogue` refuses it elsewhere); omp's own default is `high`, which Qwen3.8's template refuses.
- An omp child with an inherited stdin parks in its `readPipedInput` phase until EOF and burns the run's budget before the first token; `run_step` hands it `stdin=DEVNULL`.
- The hook blocks a parked approval at 20s and remembers the row, so the model's retry resumes it rather than parking a second one — that is what makes a wait shorter than a person honest.

## Skills and the ledger

- Every attempt, control runs included, appends one row to `coder.USAGE` (`.hai-shared/usage/<hostname>.jsonl`); `background/conftest.py` redirects it, the skill roots, the plugin list, `PRONIS_MEMORY`, `PRONIS_RESEARCH`, the pages and the summary for the whole suite.
- `track_record.py` writes pages only through a content-hashed id: the memoryfield index heals on a file appearing or disappearing, never on a file changing.
- The memoryfield and learn-first are reached only by subprocess (`pronis-memory search`, `research skill-draft`); a failure of either leaves the task running without a skill, never stops the run.
- A skill is inlined with only its untagged and `Code`-tagged blocks (`compose.select`, D.84), and `pronis-memory search` runs with `--kind code`.

## The harness-free runner

- `runner = "ctx"` is one completion through context: the files the task names inlined whole, whole files back between `<<<FILE`/`>>>END`, no tool loop (D.46). The default ladder starts there and climbs onto a harness only above it.
- A `ctx` task's instruction must name every file the model needs; it cannot search, and `ctx_paths` reads the paths out of the instruction text.
- A `ctx` answer may create a new file but may only rewrite a file it was shown, and never one outside the repo — under whole files, a rewrite of an unseen file is written from a guess.
- A file over `CTX_FILE_MAX_CHARS` is named to the model and not shown: half a file shown comes back as half a file written.
- A `ctx` step's `cost_usd` is 0.0 on purpose — context's ledger prices the call, this process would be guessing.

## Driving a headless claude

- A headless `claude -p` Bash tool snapshots the owner's login zsh outside its sandbox, so stripping the child env leaks rc exports; `sandbox.credentials.envVars` deny is the fence (`coder.py` `claude_settings`).
- `permissions.blockReadsOutsideWorkingDirectories` masks Bash reads outside cwd too; `sandbox.filesystem.allowRead` must reopen the interpreter, uv's `cpython-3.12-*` symlink dir included.
- `claude --setting-sources project` still loads every installed plugin; only `enabledPlugins` false per name turns them off.
- Claude Code's unix-socket seccomp helper needs a nested user namespace, which `kernel.apparmor_restrict_unprivileged_userns = 1` refuses, failing every Bash call; `claude_settings` sets `allowAllUnixSockets` only on such a box (D.134).
