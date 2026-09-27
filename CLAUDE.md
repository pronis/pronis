# hai-os

Composition root of HAI OS: this repo, the `hai-*` sidecars beside it and the
`EvolveJarvis` engine fork. Each area carries its own `CLAUDE.md` and loads it
when you read a file there — `hai-surface/`, `hai-context/`, `hai-voice/`,
`hai-research/`, `machine/`, `background/`. This file holds what is true
everywhere.

## Before any task

- Read `RULES.md` — it names repos, ports, gates and hard stops; `SYSTEM.md` names the processes and what each one owns.
- Python lives under `machine/`, `background/`, `memory/`; run with EvolveJarvis's venv (`~/Documents/GitHub/hai-os/EvolveJarvis/.venv/bin/python`), stdlib + openjarvis + pytest only.
- The v0.3 prototype in `~/Documents/GitHub/nexus` is read-only source material; never extend its `start.sh`, `core/` or `channels/`.
- Never read a prose bullet of `RULES.md`/`SYSTEM.md` one physical line at a time — they wrap, and the parse silently returns part of the list (`rules_ports` did for a week, `83d1b52`).

## Memory

Five tiers, composed by hai-context's `hai` backend as the engine's `[memory]
default_backend`: the facts ledger, the engine's document store, the knowledge
store, anneal (episodes and continuity) and the memoryfield (agent-written
Markdown pages). `SYSTEM.md` says what each one holds; `hai-context/README.md`
documents the memoryfield and `hai-memory`.

- The memoryfield is reachable here over MCP as `hai-memory` (`.mcp.json` in this repo). Search it before asking where something lives: it holds a page per skill, repo, installed tool and script on this box.
- Learn something durable while working here and it goes somewhere the same turn: a fact into a page, an instruction into the `CLAUDE.md` that governs it, a tradeoff into `DECISIONS.md`.
- Learned pages (no `generated_by:`) live in the `hai-memoryfield` checkout (`$HAI_MEMORYFIELD_SHARED_ROOT`), committed and pushed on write so every instance on the Forgejo remote reads them (D.52); never hand-edit or hand-commit a page there.
- Write a page (`memory_write`) for a fact that outlives the session and belongs to no file — a measured number, a seam that turned out different from its docs. Instructions never go in a page; they go in the `CLAUDE.md` that governs them.
- Every page carries a provenance and `external_untrusted` is refused, so nothing a web page or another agent said is ever paged; it is staged as JSON instead.
- Pages live under `$HAI_MEMORYFIELD_ROOT` (`.hai-shared/memoryfield` in this repo, D.35) and sync across both boxes — each page names the box that wrote it (`host:` frontmatter). The index stays per-box (`$HAI_MEMORYFIELD_INDEX_ROOT`, default `~/.local/state/hai/memoryfield`, never synced: it's a live SQLite file) and self-heals against whatever pages are on disk the next time it opens. A fresh box starts with no pages of its own: `hai-memory seed` fills it, and needs the embedder on `:18706` (`hai-llama-embed.service`, D.42).
- A `.mcp.json` command is spawned verbatim and a relative one resolves against the session's working directory, not the project root; the shipped paths are `${HOME}/…`, which Claude Code expands. Never nest a variable in a `:-` default — `${X:-${HOME}/y}` is spawned as `${X}/y}`. `machine/system/test_agent_config.py` is the check.
- anneal is the cross-session self-model: `recall` before an architectural decision, `record` as you go, one wrap per session (`prepare_wrap` → compress → `save_continuity`).
- Write this composition's anneal store only through `HAI_ANNEAL_MCP_COMMAND` on `hai-gateway.service`; the owner's store has a server holding it, and two servers unlink each other's WAL. Never open either store from a second process.

## The engine

- Registering a tool does not offer it: `[tools] enabled` in the engine config is what the agent is handed,
  and with no such section `cli/serve.py` falls back to `{think, calculator, web_search}` and nothing else.
- That list replaces the engine's defaults rather than extending them, so name the defaults again in it.
- Every `##` section of `proposals/SOUL.md` and `USER.md` carries an `**Audience:**` line; `machine/alignment/compose.py` splits them into `~/.openjarvis/personas/<audience>/`, which is the engine's `persona_name` seam.
- A lane that reaches a model with no agent loop gets no constitution unless it sends `x-hai-audience`; hai-context's `identity.py` prepends that audience's sections as a marked `identity` block.
- The engine routes chat by model name, so a request must carry a name its `MultiEngine` owns; `/v1/info` answers with the running backend, `/v1/models` leaves it out.
- The engine authenticates only with a credential to check: `require_auth = true` without `OPENJARVIS_TOKEN_DIR` on `hai-gateway.service` makes every `/v1/*` path 401, its own callers included.
- llama-server runs with `LLAMA_ARG_REASONING=off` (D.22 stopgap); with thinking on, Nemotron can return `content` `""` with the answer in `reasoning_content`.
- A lane that needs bare JSON still sends `"chat_template_kwargs": {"enable_thinking": false}` itself (`hai-research` `synth.proxy_chat`, `hai-texting` `call_ctxproxy`), so it survives thinking coming back on.

## The coding lane

`background/coder.py` turns a goal into tasks: opus plans, each task runs on the tier the plan names (Qwen3.8 through omp by default), a check and a judge grade it. `docs/coding-lane.md` is the whole system.

- Start a run with `coder.py --goal="…" --cwd <repo> [--check="…"]` under `systemd-run --user --wait --pipe`, reading `HAI_TOKEN` from `~/.config/hai/tokens/gateway` inside the command; the exact line is in `docs/coding-lane.md` "Starting a run".
- A run takes tens of minutes: launch it in the background and read `~/.local/state/hai/coder/runs/<run>/result.json` when it lands.
- The work lands on branch `hai-coder/<run>` of the target repo, never in its checkout; review with `git diff main hai-coder/<run>`, merging or deleting it is the owner's call.
- A `hai-coder/*` branch is the lane's own and needs no request; every other branch still does.
- The cockpit's Coder panel starts the same command; only the `cockpit` principal may start a run or approve a skill.

## Sidecar seams

- Sidecar auth is per principal: `auth.principal()` names the caller from `~/.config/hai/tokens/<principal>`; a box with only the legacy `~/.config/hai/token` authenticates that secret as `gateway`.
- A plugin module is proven only by importing it with EvolveJarvis's own interpreter: the engine's venv has openjarvis and no sidecar's dependencies, and `load_plugins` logs an ImportError and carries on, so the tool silently never registers.
- A plugin file therefore imports only what that venv can resolve; constants it needs from a heavy sibling are restated and pinned by a test in the repo whose venv can import both (`hai-research/tests/test_plugin.py`).

## Tests and commits

- A tier or seam is unproven until the real binary answers it once: a fake in `tests/support/` records its author's guess, not a contract (`hai-context` called a `retrieve_relevant` that never existed).
- A check over a parsed table or bullet asserts its population is non-empty before asserting anything about the contents; a subset or `all()` over nothing passes.
- Test file basenames must be unique repo-wide: pytest collects from the root and two `test_install_sh.py`
  abort the whole gate at collection.
- Commit on `main`; never push from a conductor child.
- `machine/sync/git_sync.py` pushes local commits on its timer, so a commit here is published within minutes: verify before committing, not before pushing.
