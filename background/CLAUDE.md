# background

The jobs the box runs on its own: the dream tick, the observer, the coder lane.
The composition's own rules are in `../CLAUDE.md`.

## Driving omp

- omp's session JSONL nests role, content and usage under `message`; a tool call is a `custom` row whose `customType` is `tool_execution_start`, and the exit is one carrying `data.kind` (`normal` when clean).
- `omp -p --mode json` prints the whole session to stdout — never pass that on as a summary; the transcript's last assistant message is the run's own handover.

## Driving a headless claude

- A headless `claude -p` Bash tool snapshots the owner's login zsh outside its sandbox, so stripping the child env leaks rc exports; `sandbox.credentials.envVars` deny is the fence (`coder.py` `claude_settings`).
- `permissions.blockReadsOutsideWorkingDirectories` masks Bash reads outside cwd too; `sandbox.filesystem.allowRead` must reopen the interpreter, uv's `cpython-3.12-*` symlink dir included.
- `claude --setting-sources project` still loads every installed plugin; only `enabledPlugins` false per name turns them off.
