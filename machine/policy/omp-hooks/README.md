# omp-hooks, forked

An omp extension that runs Claude Code-format command hooks (`settings.json` `hooks`) from omp's own events, so the `omp-cloud` launcher runs the hooks the owner's Claude Code runs. It is [ZeR020/omp-hooks](https://github.com/ZeR020/omp-hooks) 0.0.5 (MIT, `LICENSE`), copied from the npm tarball (`sha512-Y6uI06H4+OrzjEd+vCgC1Tq54PCYLSnDBOizyLsDCPDty5qyEkMnWoUvjdt+Mdc1ij4aCIiW8EmNJq57JVRimg==`, git `e88b93d`) and loaded straight from source with `omp -e machine/policy/omp-hooks/src/omp-hooks.ts`. Its upstream README documents the events and output fields it supports.

## What the fork changes

Each change is marked `hai-os fork` in the source, and `../test_omp_hooks_fork.py` fails on the upstream copy for each one.

- A hook's `session_id` is omp's session id. Upstream passed the session file's path, and a hook that names a file after the id, as `context-rules.sh` names its once-per-context marker, failed to write it and injected its rule on every call.
- A `PostToolUse` or `PostToolUseFailure` context is appended to that tool's result, where Claude Code puts it. Upstream queued it as a hidden `nextTurn` message, which omp delivers only with the next user prompt.
- `OMP_HOOKS_SETTINGS` accepts a leading `~/`, since `terminals.toml` hands a launcher's env over unexpanded.
- A hook that exits without reading its input, as a blocking `echo reason >&2; exit 2` does, no longer crashes omp. Upstream left the stdin pipe's error unhandled, so the `EPIPE` of a write landing after the hook exited killed the whole run; it showed under load only, as a flaky `test_omp_hooks_fork.py`.

## What it does not cover

- Claude Code plugins' own `hooks.json` files (caveman, batman, superpowers): only the `hooks` of the one settings file named by `OMP_HOOKS_SETTINGS` run.
- Events with no omp counterpart: `InstructionsLoaded`, `Notification`, `PermissionRequest`, `SubagentStart`, `SubagentStop`.
- A hook that reads `transcript_path` as a Claude Code transcript: it gets omp's session file, whose lines have another shape. `context-rules.sh` reads the context size there, so its `anneal-end` and `self-compact` rules never fire inside omp.
- The Read tool: Claude Code loads a rule with `paths:` itself when a matching file is read, and omp does not, so `rules/code.md` arrives on the first Bash, Edit or Write that touches code.

## Updating it

Unpack a newer tarball (`npm pack omp-hooks@<version>`) over `src/`, re-apply the three changes, update the version and integrity above, and run `EvolveJarvis/.venv/bin/python -m pytest machine/policy/test_omp_hooks_fork.py`.
