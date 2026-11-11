# Talk starts a coding session, on the owner's yes

Status: asked by the owner 2026-10-23, narrowed and parked 2026-11-11, resumed the same day in a wider shape: Talk's existing `code` tool gains a choice of runner. Chunk 1 landed on its own (D.116); chunks 2 to 5 are this shape and landed the same day (D.118), seen working on the running system; chunk 6 moved omp-hai onto the Tiiny (D.120).

## The ask

The Talk panel's AI can start coding work on any of the runners the box has, each one an option of the same tool (owner, 2026-11-11): the coding lane it already calls (`code`: a planner, then a coder per level, through hai-context), Claude Code, omp, and the other agent launchers in the cockpit. A launcher added later joins the options on its own. Talk picks the runner per task (owner's pick over a fixed setting); the Terminal panel's ask setting stays as it is, for notices. Every start asks the owner first, and once he approves, the runner starts working on the task at once, with no second step.

Out of scope, by the owner's word: a session started from outside HAI OS, agents inside tabs starting sessions, and a Codex launcher (omp-cloud covers that plan).

## The approval is oversight, not a permission

The owner put it this way: the approval is there so he sees the AI doing something that makes sense, not to fence what the started session may do. So a tab Talk starts is the same tab his own click would start, with the same argv, the dial's flags included: a Claude Code tab at the experimental dial runs with skip-permissions as it would from the button. The card is what he judges, and it shows the runner, the folder and the whole task.

This replaces the earlier "same permissions" rule, which allowed only the gated omp launchers. What follows from the wider shape, written down so it is chosen rather than found: the task text comes from Talk, which reads web pages and mail, so an injected instruction could reach an unfenced Claude Code tab through a task. The card showing the whole task before anything runs is the check against that.

## What the options are

- `lane`: today's `code` behaviour, unchanged (levels, a worktree on `hai-coder/<run>`, one run at a time, a notification when done).
- Every launcher in `hai-surface/terminals.toml` for which `records.takes_prefill` holds: the same list the Terminal panel's ask setting offers (today `claude`, `claude-hai`, `omp`, `omp-hai`, `omp-cloud`). The rule lives in hai-surface only; the engine's plugin asks hai-surface for the list rather than repeating it.

## Chunks

### 1. Secret paths always ask (EvolveJarvis, branch `evolve`)

Done 2026-11-11, EvolveJarvis `8ce371bd` (D.116), checked on the running engine: `/v1/policy/decide` asks for both the `cat` and the `read` of the cockpit token and allows `cat README.md`. Beyond the plan: only `always_ask_approvers` approve a secret card, an "always" on one is refused, and a remembered deny still refuses the call.

- Files: `src/openjarvis/security/approval_policy.py`, `src/openjarvis/security/approval_gate.py`, `src/openjarvis/server/approval_routes.py` (`decide_tool_call`), `src/openjarvis/core/config.py` (`SecurityConfig`), their tests.
- A tool call whose input names a path under a secret root asks the owner in every context: no bar and no remembered "always" answers it, as `install` and `ALWAYS_ASK` already work. The roots are `~/.config/hai` (the composition's tokens and settings) plus `security.secret_paths`, a list in the engine config, empty by default (the owner's private vault goes there in his own config, never in code).
- Every string in the input is looked at (a shell `command`'s words and redirect targets, a file tool's `path`), after `~` and `$HOME` expansion.
- Done-check: tests show `cat ~/.config/hai/tokens/cockpit` through `/v1/policy/decide` at a `write` bar returns `ask`, the same for omp's `read` tool with that `path`, a remembered `always` on `bash` does not cover it, an ordinary `cat README.md` is still `allow`; seen failing with the check removed. Suite green.

### 2. Every `code` call asks (EvolveJarvis, branch `evolve`)

Done 2026-11-11, EvolveJarvis `4e18ac51`: full gate 10305 passed, committed right after chunk 4 so the engine never refused `code` for lack of `requires_confirmation`.

- Files: `src/openjarvis/security/approval_policy.py` (`ALWAYS_ASK`), its tests.
- `code` joins `ALWAYS_ASK` and `spawn_session` leaves it (no tool of that name will exist). Approved only by `always_ask_approvers`, never by a bar or a remembered "always", as `imap_draft` and `research_private`.
- Done-check: the invariant gate, which iterates `ALWAYS_ASK`, passes with `code` in it; full gate green.

### 3. The surface starts a tab working on a task (hai-surface)

Done 2026-11-11, hai-surface merge `94e88a2` (branch commit `6df7f68`): one `records.launch_session` for both starts, a `GATEWAY_OR_COCKPIT` principal rule, `terminals/spawn.py`; the reply is a bare frame on the asking connection. Gate at `96bb749`: `OK: ./cockpit/check.sh ./integration/check.sh ruff pytest ./avatar/check.sh(unchanged) ./avatar/rive/check.sh(unchanged) ./window/check.sh(unchanged)` (the window leg failed once with every leg at once and passed alone).

- Files: `src/hai_surface/terminals/serve.py` (the `launch` block), `src/hai_surface/terminals/records.py`, `src/hai_surface/terminals/tmux.py`, a handler under `src/hai_surface/handlers/`, `handlers/__init__.py` and `gateway.py` (`_dispatch`) for the principal rule, `tests/support/message_kinds.txt` if it lists engine-sent kinds, tests.
- One copy of the start: the steps of a `launch` (name, record, create, remember, broadcast) move into one function that the socket's `launch` and the new message both use.
- New gateway-socket message `terminal.spawn` `{launcher, cwd, task}`, accepted from the `gateway` principal (the engine's plugin, which sends notices the same way) and the cockpit; any other token is refused. Refused with the allowed list when `takes_prefill` does not hold for the launcher. `cwd` must be an existing directory under the home directory. The task is cleaned as a prefill is (control characters out) with its own larger cap, and passed as the agent's first message: the last positional argument, behind a fixed lead-in naming it as a task the owner approved from Talk, so it never starts with `-` or `@` (omp reads `@x` as a file). It is never stored in the record, so a restore after a reboot never sends it again. The argv is otherwise the one a click builds.
- Reply on the same socket: `{"spawned": "<session>", "title": ...}` or `{"spawn_error": "...", "allowed": [...]}`; the tab row updates as for any launch.
- A way for the engine to read the options: `python -m hai_surface.terminals.records --launchers` (or the module that owns `load_table`) prints the `takes_prefill` launchers as JSON `[{key, title}]`.
- Done-check: tests with the fake tmux for a refused launcher, a refused principal, a `cwd` outside home, the argv ending in lead-in plus task for one Claude and one omp key, the record without the task, the launcher listing; suite green; gate closing line quoted.

### 4. `code` takes a runner (hai-os)

Done 2026-11-11, hai-os `f9c24b3` (D.118, the Talk, coding-lane and trust pages): `notify.surface_socket` is the one connect path for notices and the spawn. Imported with the engine's interpreter, the spec lists `lane, claude, claude-hai, omp, omp-hai, omp-cloud` from the live surface.

- Files: `background/plugin.py` (`CodeTool`), `background/test_plugin.py`, `docs/talk.md` and `docs/coding-lane.md` (the pages the panels' `?` open), `docs/trust.md` (the always-ask list), `DECISIONS.md`.
- `code` gets `runner`: `lane` (default) or a launcher key. The spec lists the options with their titles, read from chunk 3's listing through hai-surface's interpreter (as `today` already calls hai-surface), cached on `terminals.toml`'s mtime; if the listing fails, the tool offers `lane` alone.
- `requires_confirmation=True`. For `lane`, nothing else changes. For a launcher, the levels become one task ("Do these steps in order: 1. … 2. …") and the tool sends `terminal.spawn` with the gateway token as `machine/notify.py` does, waits for the reply, and returns the tab's session name, or the error.
- Done-check: unit tests against a fake socket and a fake listing; the module imported with the engine's interpreter; the tool listed by the running engine after a restart, its schema showing the runners.

### 5. Seen on the running system

Done 2026-11-11 on omarchy, through `/v1/chat/completions` as `evals` with the local model: each `code` call parked a card naming the runner, folder and task. Approved from the cockpit, `runner=omp-hai` opened `hai-omp-hai-1` whose omp started on "Task from the Talk panel, approved by the owner: List the files in this folder, then stop. Change nothing."; a denied card returned "execution denied by user" and opened no tab; `runner=lane` started a run on `hai-coder/20261111T114724-581385`. With two agent tabs on the same local model, the model took about five minutes to make the call.

- Restart the engine and hai-surface (the tabs survive a surface restart since the tmux scope fix; check no Talk turn is running first).
- In-process as `evals`: a `code` call with `runner=omp-hai` parks a card naming the runner, folder and task; approved from the cockpit, a tab `hai-omp-hai-<n>` opens working on it. A denial opens nothing. The same for `lane`.

### 6. The omp runner reaches the Tiiny (after the live check)

The first three Talk-started omp-hai tabs got their task and did nothing: this box's small model never made a tool call. On the owner's pick, `any-local` now reaches a model box on another of his boxes and omp-hai runs on it (D.120; hai-context `c3b432e`, hai-surface `47025fb`, hai-os `c6d688a`). hai-context restarted 13:33; `any-local` answers on the Tiiny's Qwen3.6-35B-A3B with tool calls.

Done 2026-11-11 on omarchy. A `code` call with `runner=omp-hai`, sent as `evals` and approved from the cockpit, opened `hai-omp-hai-1` at 13:35; its session log shows `model_change` to `hai/any-local`, a `bash` call `ls -1` on the folder 16 s after the task, and a one-sentence answer 31 s in. hai-surface restarted 13:36 (the tabs survived, the tmux server sits in its own scope) so the spend panel counts `any-local` as local. hai-context gate at `c3b432e`: `OK: ruff pytest` (958 passed). hai-surface gate at `47025fb`: `OK: ./cockpit/check.sh ./integration/check.sh ./window/check.sh ruff pytest ./avatar/check.sh(unchanged) ./avatar/rive/check.sh(unchanged)`. Not recorded anywhere: which box served an `any-local` call (hai-context's `turns` ledger keeps the requested name only).
