# Talk starts a coding session, on the owner's yes

Status: asked by the owner 2026-10-23 and narrowed 2026-11-11. Parked by the owner on 2026-11-11 ("not that useful at this stage"), before any code was written. Chunk 1's gap did not depend on spawning, so it landed on its own on 2026-11-11.

## The ask

The Talk panel's AI gets a tool that starts a new coding session in a cockpit tab. Two conditions from the owner: the new session may never have more permissions than Talk itself has, and nothing runs until he approves it. After he approves, the tab starts working on the ask at once, with no second step (owner, 2026-11-11). Out of scope, by the owner's word: a session started from outside HAI OS (he judged it too risky), agents inside tabs starting sessions (later, on the same path), and a Codex launcher (omp-cloud covers that plan).

## What "the same permissions" means here

Talk's own tool calls are judged by the engine's approval policy, at the bars the dial sets. The only launchers whose every tool call goes through that same policy are the gated omp entries in `hai-surface/terminals.toml`: those whose argv carries `machine/policy/omp_hook.js` (today `omp-hai` and `omp-cloud`). `claude` and plain `omp` are judged by their own prompts, not by the engine, so Talk may not start them. The gated set is read from the table, never kept as a second list.

A gap made that untrue on 2026-11-11: the policy classed `cat ~/.config/hai/tokens/cockpit` as `read`, which runs unasked at a `write` bar, and the gated omp's file `read` tool fell to `write`, also unasked. A gated tab could read the cockpit token and then approve its own cards, and it could read the owner's private vault, which Talk itself may only reach through the always-ask `research_private`. Chunk 1 closes the plain path. What stays true after it: at a `write` bar an interpreter (`python -c "open(...)"`) still runs unasked, so the gate stops mistakes and injected instructions that take the ordinary path, not an agent set on escaping it. That is the strength of the bar the owner chose, not something spawning adds.

## Chunks

### 1. Secret paths always ask (EvolveJarvis, branch `evolve`)

Done 2026-11-11, EvolveJarvis `8ce371bd` (D.116), checked on the running engine: `/v1/policy/decide` asks for both the `cat` and the `read` of the cockpit token and allows `cat README.md`. Beyond the plan: only `always_ask_approvers` approve a secret card, an "always" on one is refused, and a remembered deny still refuses the call.

- Files: `src/openjarvis/security/approval_policy.py`, `src/openjarvis/security/approval_gate.py`, `src/openjarvis/server/approval_routes.py` (`decide_tool_call`), `src/openjarvis/core/config.py` (`SecurityConfig`), their tests.
- A tool call whose input names a path under a secret root asks the owner in every context: no bar and no remembered "always" answers it, as `install` and `ALWAYS_ASK` already work. The roots are `~/.config/hai` (the composition's tokens and settings) plus `security.secret_paths`, a list in the engine config, empty by default (the owner's private vault goes there in his own config, never in code).
- Every string in the input is looked at (a shell `command`'s words and redirect targets, a file tool's `path`), after `~` and `$HOME` expansion.
- `spawn_session` joins `ALWAYS_ASK`.
- Done-check: tests show `cat ~/.config/hai/tokens/cockpit` through `/v1/policy/decide` at a `write` bar returns `ask`, the same for omp's `read` tool with that `path`, a remembered `always` on `bash` does not cover it, an ordinary `cat README.md` is still `allow`; seen failing with the check removed. Suite green.

### 2. The surface starts a session for the engine (hai-surface)

- Files: `src/hai_surface/terminals/serve.py` (the `launch` block), `src/hai_surface/terminals/records.py`, a handler module under `src/hai_surface/handlers/`, `src/hai_surface/handlers/__init__.py` / `gateway.py` (`_dispatch`), tests.
- One copy of the start: the steps of a `launch` (name, record, create, remember, log `terminal.launched`, broadcast) move into one function both `launch` and the new message use.
- New message `terminal.spawn` `{launcher, cwd?, task}`, accepted only from the engine's principal (`gateway`) or the owner. Refused with the allowed list when the launcher is not a gated one. `cwd` is pinned under the browse root as `cd` is, defaulting to the launcher's own. The task is cleaned like a prefill (one line, capped) and passed to omp as its first message, behind a fixed lead-in so it can never start with `-` or `@` (omp reads `@x` as a file). It is not stored in the record, so a restore after a reboot never sends it twice. The dial's skip-permissions flag is never added (it only ever applies to Claude keys, which are refused here anyway).
- Reply on the same socket: `{"spawned": "<session>"}` or `{"spawn_error": "..."}`.
- Done-check: tests with a fake tmux for refused launcher, refused principal, cwd outside home, the argv ending in the lead-in plus task, the record without the task; suite green; gate closing line quoted.

### 3. The `spawn_session` tool (hai-os)

- Files: `background/plugin.py`, `background/test_plugin.py`, `machine/install/engine_config.py` and `install.sh` (`ENABLED_TOOLS`), `docs/talk.md` (the panel's page), `docs/HAI-OS.html` if it lists Talk's tools, `DECISIONS.md`.
- The tool sends `terminal.spawn` with the gateway token (as `machine/notify.py` does) and waits for the reply, so Talk can say which tab opened. `requires_confirmation=True`; the approval itself is the engine's always-ask gate from chunk 1, answered only by `always_ask_approvers`.
- Done-check: unit tests against a fake socket; the module imported with the engine's interpreter; the tool listed by the running engine after a restart.

### 4. Seen on the running system

- Restart the engine and hai-surface (the tabs survive a surface restart since the tmux cgroup fix; check before restarting).
- A Talk turn asking for a session parks a card; the owner approves; a tab `hai-omp-hai-<n>` opens working on the ask, gated. A denial opens nothing.
