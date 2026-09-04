# background — Blueprint slot 13

`dream.toml` is the operator OpenJarvis's own `TaskScheduler` runs; there is no
second scheduler here. `dream_tick.py` is the glue around it: the gates, the
wrap that lands even when it times out, the reflection pass and its refusals,
the SpecSearchLoop → ApprovalStore bridge, the parked conductor line, and the
git-backed review directory.

Every seam is a port on `DreamPorts` — nothing in this directory opens a socket,
and its python stays stdlib-only (RULES.md). The wiring that supplies real
ports is BG2's gate substrate and D4's supervision unit. `trust.py` is the
R7/R9 UX layer: the one owner-facing trust dial and the daily soft-budget
line, both read by `dream_tick.py` rather than reimplemented there.

## Contracts it consumes

| Port | Comes from | Contract |
| --- | --- | --- |
| `afk_gate` | hai-senses C6 `adapters.dream_gate.away_for_at_least` | `True` / `False` / `None`; `None` blocks the tick |
| `change_gate` | hai-senses C6 `adapters/dream_gate.sh` | `wakeAgent` — a `stat()`, no network |
| `battery_gate` | upower (not yet wired to a real adapter) | `True` = on AC or no battery, `False` = on battery, `None` = unknown; same "unknown blocks" contract as AFK |
| `signed_in_gate` | loginctl (not yet wired to a real adapter) | `True` = a session is logged in, `False`/`None` block the same way |
| `daily_tokens_spent` | the runtime's own token meter | tokens spent today, read not estimated — feeds the R9 soft/hard budget line |
| `traces` | OpenJarvis `TraceStore` | `list_traces(outcome=…, since=…)` |
| `spec_search` | OpenJarvis `SpecSearchLoop` | `run()`; `review`-tier edits bridge to `ApprovalStore`, `auto_approve` set from the trust dial |
| `approvals` | OpenJarvis `ApprovalStore` | `queue_action(action_type="config_edit", tier="review", auto_approve=…, …)` |
| `obsidian` | Obsidian Local REST plugin | `put_note(path, content)` |
| `anneal` | anneal-memory over MCP | `prepare_wrap` / `compress` / `save_continuity`, each taking `timeout` |

## R7/R9: the trust dial (`trust.py`)

One owner-facing knob, `Dial` (`observer` / `assistant` / `partner`), collapses
what used to be four sliders — `TRUST_TABLE` is the only place the numbers
live:

| Dial | per-tick ceiling | daily tokens | auto-approves | max proactive items/tick |
| --- | --- | --- | --- | --- |
| `observer` | $0.05 | 20,000 | (none) | 0 |
| `assistant` | $0.25 | 150,000 | `info` | 1 |
| `partner` | $1.00 | 750,000 | `info`, `review` | 1 |

No dial ever exceeds one proactive item per tick — the table can only tighten
that to zero, never loosen it. `TickConfig.from_dial(dial, …)` is the config
path that fills `cost_ceiling_usd` from the table; `run_tick` reads
`daily_tokens_spent` against the same table to decide **normal** / **terse**
(80% of the daily line, `SOFT_BUDGET_RATIO`) / **blocked** (mercury-agent's
soft-then-hard shape) and sets `TickResult.terse_mode` for the caller to
switch to a cheaper model. `TriggerKind` (`heartbeat` / `cron`, on
`DreamPorts.trigger`) decides `TickResult.reported`: cron always reports,
heartbeat only when the tick actually has a proposal, a repo-work line, or a
review finding to show (nanobot's split).

## BG3 — the job manifest (`jobs.toml`, `runner.py`)

`jobs.toml` is the general registration mechanism BG1 (dream-tick, hardcoded
into `dream.toml`'s schedule) had no sibling for. Each entry names a job id,
its owning repo, an entrypoint relative to that repo, a trigger
(`idle` / `cron` / `event`), and which of BG2's gates it needs
(`afk`, `change`, `battery`, `signed-in`, `soft-budget`).

`runner.py` reads the manifest; for each `idle` job it calls
`check_job_gates`, which reuses `dream_tick.check_gates` and
`trust.daily_budget_mode` rather than reimplementing their `bool | None`
contract — no job gets to invent its own gate logic. On a pass it
subprocess-invokes `<repo>/<entrypoint>` inside that repo's own venv
(falling back to the current interpreter when no `.venv` exists) and never
imports the job's code, so a job's real dependencies (hai-voice V2's
onnx-asr) never touch this directory's stdlib-only environment. `cron`/
`event` jobs run ungated by `run_job` — their own trigger mechanism owns
when they fire.

`dream.toml`'s own `[operator.schedule]` block still registers dream-tick
directly; folding it into `jobs.toml` as the `dream-tick` entry below is a
follow-up, not part of this landing, since dream-tick runs in-process
through OpenJarvis's `TaskScheduler` rather than as a standalone script today.

```toml
[jobs.dream-tick]
repo = "~/Documents/GitHub/hai-os"
entrypoint = "background/dream_tick.py"
trigger = "idle"
gates = ["afk", "change", "soft-budget"]

[jobs.voice-transcribe]
repo = "hai-voice"
entrypoint = "scripts/transcribe_queue.py"
trigger = "idle"
gates = ["afk", "battery", "soft-budget"]
```
