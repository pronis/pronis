# Where things go

## What each directory owns

| path | owns |
| --- | --- |
| `machine/install/` | `install.sh`, the engine-config key table, setup state — every change to a box |
| `machine/boot/` | systemd units under `pronis.target`, `pronis` up/down/restart (old name `haictl`) |
| `machine/policy/` | Claude Code and omp permission hooks, the pane state the cockpit reads |
| `machine/alignment/` | `SOUL.md`/`USER.md` (the box's constitution), `compose.py`, `ENGINEERING.md` |
| `machine/contracts/` | tests that hold one repo to another's contract |
| `machine/bench/`, `machine/evals/` | the agent sandbox (`sandbox.py`) and measurements |
| `machine/sync/` | `git_sync` and the Syncthing setup between boxes |
| `machine/system/`, `machine/doctor/` | the system map, the all-gates run, `doctor` |
| `background/` | the dream tick, the observer, the trust dial, the coding lane |
| `memory/` | the instruction-grade memory policy |
| `docs/` | documentation for people and agents: six subject hubs (`messaging.md`, `talk-and-models.md`, `memory-and-learning.md`, `agents-and-coding.md`, `your-day.md`, `the-box.md`), each linking its pages; tutorials; how-tos; `ARCHITECTURE.md` |
| `.pronis-shared/` (`.hai-shared` on a box that has not moved it) | state carried between boxes, one writer per file (its hostname) |
| `memoryfield/` | learned pages and the `kit` plugin marketplace, its own repo, a private repository in the `pronis` GitHub organisation |
| `surface/` | everything the owner sees and touches: the AG-UI gateway, the cockpit page and its panels (Messages included), the avatar, the native window |
| `context/` | every model call: the proxy on `:18701`, the memory tiers, the cloud fence and its ledger |
| `senses/` | what the machine notices: the ingest door on `:18702`, the notification, ActivityWatch and file feeds, the engine's own Matrix channel |
| `texting/` | messaging, all of it: imported exports (WhatsApp, Signal, Discord…) and the live Matrix hub — Tuwunel, the mautrix bridges |
| `hands/` | desktop control: the MCP server for screenshots, pointer and keyboard |
| `voice/` | listening and speaking |
| `research/` | every look-up of the web, the code, the docs or the vault: `pronis-research ask "<question>" --no-save` returns claims with their URL and quote, each quote checked on the fetched page. Code that needs a sourced fact (an agent, the coding lane, a job) calls it, never a search and fetch of its own. Also the LLM-Wiki and skill drafting |
| `money/` | bank statements: import into Actual Budget, classification by the local model, the Spending notes. A Node sidecar, installed by `machine/install/install.sh` when the server has it; it runs only when started with `bin/run`, and its settings live in `~/.config/pronis/money/config.json` |
| `engine/` | the engine fork; nothing describing Pronis goes in it |

New code or config lands in the repo whose row above names its domain. If no row fits, or two do, the owner decides before anything is written. `SYSTEM.md` says which process and port each one runs.

## Where a piece of knowledge goes

| what | where |
| --- | --- |
| how agents must work in one area | that area's `CLAUDE.md`, one rule per bullet, no reasoning |
| how every coding agent must work | `machine/alignment/ENGINEERING.md` |
| a choice weighed, with what it rejected | `DECISIONS.md` (`B.n` open, `D.n` decided) |
| a fact true on any box: a measured number, a seam unlike its docs, an incident's cause | a memoryfield page, through `memory_write`, which reaches other people's boxes ([memory](docs/memory.md#what-belongs-on-a-page)) |
| a fact about one box or the owner (names, paths, people, his hardware and schedule) | private memory: the agent's own (Claude memory) or the owner's vault, never a page |
| how a part of the system works today | that part's docs, linked from its subject's hub, in the same change; a page keeps only the measurement that taught it |
| a step a person runs | `docs/` how-to or runbook, in the same change |
| a task finished | one line in that repo's `PROGRESS.md` |
| what the box itself values | `SOUL.md` / `USER.md`, edited from the cockpit |
