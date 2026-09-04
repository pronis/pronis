# background — Blueprint slot 13

`dream.toml` is the operator OpenJarvis's own `TaskScheduler` runs; there is no
second scheduler here. `dream_tick.py` is the glue around it: the gates, the
wrap that lands even when it times out, the reflection pass and its refusals,
the SpecSearchLoop → ApprovalStore bridge, the parked conductor line, and the
git-backed review directory.

Every seam is a port on `DreamPorts` — nothing in this directory opens a socket,
and its python stays stdlib-only (RULES.md). The wiring that supplies real
ports is BG2's gate substrate and D4's supervision unit.

## Contracts it consumes

| Port | Comes from | Contract |
| --- | --- | --- |
| `afk_gate` | hai-senses C6 `adapters.dream_gate.away_for_at_least` | `True` / `False` / `None`; `None` blocks the tick |
| `change_gate` | hai-senses C6 `adapters/dream_gate.sh` | `wakeAgent` — a `stat()`, no network |
| `traces` | OpenJarvis `TraceStore` | `list_traces(outcome=…, since=…)` |
| `spec_search` | OpenJarvis `SpecSearchLoop` | `run()`; `review`-tier edits bridge to `ApprovalStore` |
| `approvals` | OpenJarvis `ApprovalStore` | `queue_action(action_type="config_edit", tier="review", …)` |
| `obsidian` | Obsidian Local REST plugin | `put_note(path, content)` |
| `anneal` | anneal-memory over MCP | `prepare_wrap` / `compress` / `save_continuity`, each taking `timeout` |

## BG3

BG3 has not landed (its conductor line is parked), so the tick is registered by
`dream.toml`'s own schedule. When BG3's `jobs.toml` exists this becomes one
manifest entry and the schedule block comes out — one registration mechanism,
not two:

```toml
[jobs.dream-tick]
repo = "~/Documents/GitHub/hai-os"
entrypoint = "background/dream_tick.py"
trigger = "idle"
gates = ["afk", "change", "soft-budget"]
```
