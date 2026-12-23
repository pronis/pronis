# background — Blueprint slot 13

`dream.toml` is the operator OpenJarvis's own `TaskScheduler` runs; there is no second scheduler here. `dream_tick.py` is the glue around it: the gates, the wrap that lands even when it times out, the reflection pass and its refusals, the SpecSearchLoop → ApprovalStore bridge, the parked conductor line, and the git-backed review directory.

Every seam is a port on `DreamPorts`: `dream_tick.py` opens no socket, and the real adapter behind each port lives in `dream_ports.py`, still stdlib plus openjarvis only (RULES.md). The wiring that supplies real ports is BG2's gate substrate and D4's supervision unit. `trust.py` is the R7/R9 UX layer: the one owner-facing trust dial and the daily soft-budget line, both read by `dream_tick.py` rather than reimplemented there.

## Contracts it consumes

| Port | Comes from | Contract |
| --- | --- | --- |
| `afk_gate` | senses C6 `adapters.dream_gate.away_for_at_least` | `True` / `False` / `None`; `None` blocks the tick |
| `change_gate` | senses C6 `adapters/dream_gate.sh` | `wakeAgent` — a `stat()`, no network |
| `battery_gate` | upower (not yet wired to a real adapter) | `True` = on AC or no battery, `False` = on battery, `None` = unknown; same "unknown blocks" contract as AFK |
| `signed_in_gate` | loginctl (not yet wired to a real adapter) | `True` = a session is logged in, `False`/`None` block the same way |
| `daily_tokens_spent` | context `GET /v1/tokens/spent`, via BG3's `runner.read_daily_tokens_spent` | tokens spent today, read not estimated — feeds the R9 soft/hard budget line; any read failure answers `inf`, failing the soft-budget gate closed |
| `traces` | OpenJarvis `TraceStore` | `list_traces(outcome=…, since=…)` |
| `spec_search` | OpenJarvis `SpecSearchLoop` | `run()`; `review`-tier edits bridge to `ApprovalStore`, `auto_approve` set from the trust dial and then by policy |
| `hook_layers` | `machine/policy/hooks_policy.py` (P1) | `LayerPaths(system=…, owner=…, project=…)`; all absent means no hook matches and the dial decides alone |
| `approvals` | OpenJarvis `ApprovalStore` (`dream_ports.ApprovalQueue`) | `queue_action(action_type="config_edit", tier="review", auto_approve=…, …)`; the store has no `auto_approve`, so an auto-approved action is queued and then marked approved in the same table |
| `cost_so_far` | context `GET /v1/cloud/ledger` (`dream_ports.CloudSpend`) | dollars spent since the tick's first read; an unreadable ledger answers `inf` |
| `briefing` | the local model through context (`dream_ports.briefing`) | the last day's engine turns written up; a day with no turns is one line and no model call |
| `obsidian` | the private vault on disk (`dream_ports.VaultNotes`) | `put_note(path, content)`: atomic, `generated-*` frontmatter, a folder note for a new folder, refuses a path outside the vault |
| `harvest` | the owner's Claude Code and omp transcripts (`~/.claude/projects`, `~/.omp/agent/sessions`) read by the local model (`dream_ports.harvest`) | `harvest(since)` → `(source, last written, candidate pages or "")` per finished session, oldest first, at most `[operator.harvest] max_sessions` (default 3) a tick, each read in 20,000-character chunks with one model call per chunk; a finding within `covered_score` (0.75) cosine of a paragraph already written (`dream_ports.Known`: CLAUDE.md files, rules, memory notes, memoryfield pages, staged candidates) is dropped, and a repeat of a staged candidate adds its session to that candidate's `seen in N sessions` line instead; a session written in the last 30 minutes waits, and one under 2,000 characters gets no model call |

Harvest stages, it never writes. Each session that taught something becomes `pages/<session id>.md` in the review directory: the model's candidate pages under a comment naming the transcript. A memoryfield page is pushed to every instance the moment `memory_write` lands it (D.52), so a candidate reaches the field only after the owner, or a session he is in, has checked each claim against its source and written it. The transcript the model sees is only what was said: tool calls, tool results, thinking, subagent and harness rows are left out.

What carries across ticks (`TickState`: the tick count, the harvest watermark, suppressions, staged proposals, the approval rate) is `dream-state.json` beside the review directory, or `--state`. Only a tick that ran writes it.

Run by `runner.py`, the tick finds `PRONIS_RUNNER_JOB` in its environment and does not ask the gates again: the runner already did, and the change gate stamps its marker when it answers yes, so a second asking always reads "nothing changed". The runner asks the change gate last for the same reason — a run another gate turns away must not spend the change. Run by hand, the tick gates itself.

The anneal wrap is not a tick port. `dream_wrap.py` runs it hourly as the `dream-wrap` job (`jobs.toml`, `min_interval = "1h"`) through `dream_ports.EngineAnneal`: the engine's `POST /v1/memory/wrap/{prepare,save,cancel}` open and save it, context's `wrap` cloud purpose compresses it (a free OpenRouter model, the one purpose the scheduler may escalate for), and a step that cannot be compressed is cancelled, never left open. A wrap is a rolling rewrite: each step covers the oldest day with episodes and sends anneal's fixed prompt as it is, in a session of its own. The job lands steps until nothing is left or `wrap_max_steps` (`[operator.gates]`, 7) have landed, and ends the run at the first step that fails. It exits 1 when a step did not land compressed and 0 otherwise. `anneal-memory revert-wrap` undoes the newest step.

The engine routes accept only a principal named in `[security] memory_wrap_principals` (`["scheduler"]` on this box), and they exist because nothing but the engine may open the composition's anneal store while its server runs.

## R7/R9: the trust dial (`trust.py`)

One owner-facing knob, `Dial` (`observer` / `assistant` / `partner`), collapses what used to be four sliders — `TRUST_TABLE` is the only place the numbers live:

| Dial | $/task | $/day | $/month | daily tokens | auto-approves | max proactive items/tick | approval bars (interactive / autonomous / headless) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `observer` | $0.05 | $0.25 | $2.00 | 20,000 | (none) | 0 | write / none / none |
| `assistant` | $0.25 | $2.00 | $20.00 | 150,000 | `info` | 1 | write / read / none |
| `partner` | $1.00 | $10.00 | $100.00 | 750,000 | `info`, `review` | 1 | write / write / read |
| `experimental` | $2.50 | $25.00 | $250.00 | no limit | `info`, `review` | 1 | write / write / read |

The three dollar columns are hard caps on cloud spend, and every dial has all three — Experimental included, which is the position that drops the token stop on purpose. They replaced a per-tick ceiling on 2026-09-17, along with the `cost_ceiling_usd` line `dream.toml` used to be able to override it with: a tick is not a boundary the owner can see, so the number he was being asked to set did not answer the question he was asking ("how much can this spend while I am asleep"). `TRUST_TABLE` holds the presets; the owner's own numbers, typed into the cockpit's trust panel, live in `[operator.budget.<dial>]` in `dream.local.toml`, the owner's gitignored overlay on `dream.toml` (D.59), and are read by `read_overrides()` / `caps_for()` per field, so a level he never touched follows the table. The same edit is published to `~/.config/pronis/cloud-caps.json`, which is where context reads the caps it judges an escalation against (D.32).

The last column is the same knob asked of the gateway rather than of this loop: the engine's own approval policy ranks a command none < read < write < network < destructive per execution context, and `security_toml(dial)` renders that row as the `[security.approval_policy]` and `[acp.permissions]` sections `machine/install/install.sh --trust` writes into `~/.openjarvis/config.toml` on a fresh config. `install` asks whatever the bar says, upstream's invariant, and `interactive` is `write` for every dial because that context is `jarvis ask` at a TTY with the owner present. The seam is pinned by `machine/contracts/test_approval_preset_reaches_the_gate.py`.

`review` is the tier `_spec_search_step` queues a `SpecSearchLoop` config edit under — so at `partner`, a background pass that rewrites its own configuration auto-approves that edit, with no human in the approvals queue. This is the dial working as designed, not a gap; `TickResult.auto_approved` names which queued actions this happened to, so a self-approved edit stays distinguishable from one the owner actually reviewed.

## The policy layer over the dial (P1)

The dial answers "how much does the owner trust this loop"; P1's `hooks.json` layers answer "is this particular action allowed at all", and the second question outranks the first. Before the tick takes an action the dial would auto-approve, `_spec_search_step` calls `hooks_policy.evaluate()` with the event `beforeAutoApprovedAction` and the action's permission key (`spec_search:<target>`) as `payload["command"]`, so a layer file matches on it the way a Cursor layer matches a shell command:

- **deny** — the action is dropped, whatever tier the dial auto-approves. It is never queued, because a policy deny is not an approval the owner can still grant; its permission key lands in `TickResult.policy_blocked`.
- **ask** — queued for the owner with the dial's auto-approval taken off it, and listed in `TickResult.policy_asked`.
- **allow**, or no hook at all — the dial's decision stands.

Only the auto-approved path consults the layers: an edit the owner will see anyway already has the stricter gate in front of it, and a deny there would remove the owner's own chance to approve it.

No dial ever exceeds one proactive item per tick — the table can only tighten that to zero, never loosen it. `CostLedger` holds the tick to the dial's per-day cap against context's cloud ledger, before the gates and again between every phase, so a run that crosses the cap stops where it is; `runner.py` applies the same cap to any job declaring the `soft-budget` gate. `run_tick` reads `daily_tokens_spent` against the same table to decide **normal** / **terse** (80% of the daily line, `SOFT_BUDGET_RATIO`) / **blocked** (mercury-agent's soft-then-hard shape) and sets `TickResult.terse_mode` for the caller to switch to a cheaper model. `experimental` stays locked until `pronis trust unlock-unsafe` writes `~/.config/pronis/unsafe-unlocked`: `effective_dial` makes the tick read it as `partner` without the flag. `experimental` is the one row with no token line at all, so it is never terse and never blocked on tokens — its dollar cap is what stops it. `TriggerKind` (`heartbeat` / `cron`, on `DreamPorts.trigger`) decides `TickResult.reported`: cron always reports, heartbeat only when the tick actually has a proposal, a repo-work line, or a review finding to show (nanobot's split).

## BG3 — the job manifest (`jobs.toml`, `runner.py`)

`jobs.toml` is the general registration mechanism BG1 (dream-tick, hardcoded into `dream.toml`'s schedule) had no sibling for. Each entry names a job id, its owning repo, an entrypoint relative to that repo, a trigger (`idle` / `event`), which of BG2's gates it needs (`afk`, `change`, `battery`, `signed-in`, `soft-budget`), an optional `min_interval` cadence floor (`"7d"`, `"12h"` — one integer, one unit), an optional `start = "HH:MM"` (local time; before it each day the job is skipped as `start`) and an optional `priority` (a whole number, default 0).

`priority` is the order of one pass, not a second scheduler: every job whose gates pass still runs on the pass it came due, highest priority first, and jobs sharing a priority keep the order the manifest lists them in. `load_jobs` does that ranking, so the runner and the cockpit's Background panel read one order — the panel lists jobs top to bottom in the order they are offered a turn, and raising a job there moves its row up.

There is no `cron` trigger. It loaded cleanly but `run_job` gated only `idle` jobs, so a `cron` entry would have skipped every AFK/battery/budget check and gone straight to `subprocess.run` — a hole in the gate, not a feature. Decided 2026-09-05: no scheduler was built to replace it; a job that needs a floor instead of an event declares `trigger = "idle"` plus `min_interval`, and `load_jobs` rejects `trigger = "cron"` outright, naming the replacement in the error.

`runner.py` gates every job — `idle` and `event` alike — by calling `check_job_gates`, which reuses `dream_tick.check_gates` and `trust.daily_budget_mode` rather than reimplementing their `bool | None` contract, then checks `min_interval` against a last-run store. The trigger decides _when_ a job is offered; the gates (declared per job, possibly none) decide _whether_ it runs — a job that names no gates runs ungated by its author's own choice, not by accident of which trigger it picked. On a pass it subprocess-invokes `<repo>/<entrypoint>` inside that repo's own venv (falling back to the current interpreter when no `.venv` exists) and never imports the job's code, so a job's real dependencies (voice V2's onnx-asr) never touch this directory's stdlib-only environment.

A job with `min_interval` is checked against `jobs_last_run.json`, written beside the manifest it was loaded from. `run_all` reads it once, skips a job whose last run is inside its floor (reported the same way any other gate failure is — a skip, with a reason), and rewrites the file after a run, atomically (temp file plus rename) since the timer fires every 300 seconds and a torn write would lose every job's history, not just one. A store that fails to parse (missing, empty, torn) is read as "no history" rather than raised — the next successful write replaces it whole.

A job carries `enabled = true` unless the manifest says `false`. A disabled job is skipped as `disabled` in `run_job`, before any gate is asked: the change gate stamps its marker when it is read, so asking it for a job that will not run would eat the change a sibling is waiting for. After every pass `main` writes `jobs_status.json` beside the manifest — each job's last status (`ran`, `skipped (<gate>)`, `FAILED`) with the pass time, and `ran_at`, which carries over until the job next runs. The cockpit's Background panel (`surface/src/surface/jobs.py`) reads that file and edits `enabled`, `gates`, `min_interval` and `priority` here, plus `afk_minutes`, `spec_search_every_k`, `wrap_timeout_s`, `max_coding_sessions`, `min_free_gb`, `max_load_per_core` and `busy_notice_days` in the `dream.local.toml` overlay, one line at a time; the runner reads both files fresh each pass, so a change lands on the next timer fire.

Every job that names at least one gate is also held, as `skipped (sessions)`, while more than `max_coding_sessions` (`[operator.gates]`, default 2) cockpit coding sessions are at work: `runner.coding_sessions` counts the panes on the cockpit tmux server whose agent is mid-turn or still has subagents running, read the way surface's `terminal.py` reads them. A gated job that is due is also held as `skipped (busy)` while the machine has less memory free (`MemAvailable`, read by `runner.box_room`) than the job's own peak plus `min_free_gb` (default 2), or a 5-minute load average per core above `max_load_per_core` (default 0.5). A job's peak is the most memory its process group held that the kernel cannot drop (`Pss_Anon` + `Pss_Shmem` + `SwapPss`, sampled every 5 seconds while it runs) over its last ten runs, forgetting any older than 30 days, kept in `jobs_memory.json` beside the manifest; a job never measured needs only the margin, and work in its own session or handed to another service (systemd-run, docker) escapes the count. A job due for `busy_notice_days` (default 3) without running, and held for room at that moment, gets one Activity notice (`jobs_held.json`); the clock starts at its first `busy` hold and restarts once it runs (a Run now included), fails, is not due, finds no work (`change`), lacks its folder or is switched off. A job with `gates = []` is never held.

`dream.toml`'s own `[operator.schedule]` block still registers dream-tick directly; folding it into `jobs.toml` as the `dream-tick` entry below is a follow-up, not part of this landing, since dream-tick runs in-process through OpenJarvis's `TaskScheduler` rather than as a standalone script today.

```toml
[jobs.dream-tick]
repo = "~/.local/share/pronis/root"
entrypoint = "background/dream_tick.py"
trigger = "idle"
gates = ["afk", "change", "soft-budget"]

[jobs.voice-transcribe]
repo = "voice"
entrypoint = "scripts/transcribe_queue.py"
trigger = "idle"
gates = ["afk", "battery", "soft-budget"]

[jobs.bench-slice]
repo = "~/.local/share/pronis/root"
entrypoint = "machine/bench/bench_slice.py"
trigger = "idle"
gates = ["afk", "battery", "soft-budget"]
```

`bench-slice` (`machine/bench/bench_slice.py`) is the idle home for X5's bench plan runner (`machine/bench/plan.py`): each tick runs the next unfinished cell of `machine/bench/plan.toml` — turn x variant x repeat — and exits, never the whole matrix, since `run_job` waits for its entrypoint and would otherwise block every other idle job behind it. Resume comes from `plan.py`'s own `results.jsonl`, not a second progress store. No plan is committed (a real one names a task set built from real transcripts), so until one exists at that path the job runs and spends nothing every tick. Cost per cell is capped by `HarnessCandidate.max_budget_usd` ($2.00 by default); a plan the size of `plan.example.toml` (10 turns x 3 variants incl. self-check x 3 repeats) is 90 cells, so 90 ticks at up to $2.00 each in the worst case, far less in the typical one.

## The Inbox drafts job (`inbox-drafts`)

`[jobs.inbox-drafts]` runs surface's `scripts/inbox_drafts.py` (the entry is in the `surface` repo, like `work-summary`). It drafts, once each, every waiting Inbox thread of an app that is ticked in the Inbox menu, whatever the app's Instant draft switch says (that switch is the gateway's immediate path; `docs/inbox.md`), and exits. Gates `afk` and `battery`, `min_interval = "15m"`, off by default. A thread whose draft fails is attempted once in the run; a thread still receiving messages is left for the next one.

## The anneal sync (`anneal_sync.py`)

The server (the Galaxy Book) holds the one real anneal-memory store and is the only box that wraps. The client laptop records episodes into its own local store and the `anneal-sync` job (`jobs.toml`, every 15 minutes, off by default) reconciles them. The runner passes an entrypoint no arguments, so one entry covers both boxes: with no subcommand the script runs `push` on the client and `import` on the server by hostname, and each half refuses on the other box. The server is named by `[anneal_sync] server_host` in the owner's gitignored `dream.local.toml` overlay, which Syncthing carries to both boxes; unset, the job does nothing.

`push` copies `memory.db` and `memory.db-wal` as plain files to a temp dir, exports the copy, and writes the export to `~/.levain/sync/<hostname>.json` (temp name, then rename), skipping the write when the episode ids are unchanged. Only the client writes that file, so the `dot-levain` Syncthing folder carries it to the server; there is no ssh. `import` runs `anneal-memory import` on each other box's file that changed since its last import, only while no process holds the live `memory.db` (a scan of `/proc/*/fd` links); with a holder it waits. The file stays where it is, since deleting it would sync the deletion back to the client. Import carries episodes only, ids preserved and repeats skipped, never associations, continuity or wrap history. Continuity is not the job's: the server is its only writer, so Syncthing carries it down. Config comes from the `ANNEAL_SYNC_*` env vars listed in the module docstring; `test_anneal_sync.py` drives both halves against throwaway stores. See D.64.

## Snapshot scheduling

On a new account the full installer connects `pronis-observe.timer` to `pronis.target`. The first run is a minute after activation, then every five minutes. A long job in the shared scheduler no longer holds the snapshot up. The timer and **Run now** (`runner.py --run observe`) start the same `pronis-observe.service` oneshot. systemd coalesces overlapping starts. `pronis down` stops the timer and the service. Running `observe.py` directly is not a scheduled start; use `--stdout` for inspection.

**Upgrades keep the shared runner.** To switch, finish setup, check `pronis status`, then run `pronis observe-timer` once with the normal scheduler running under an active `pronis.target` enabled for login. An independently started scheduler is not evidence that the observer will start at the next login. The command leaves nonstandard schedules and customized or disabled jobs alone. It does not stop or restart the scheduler. Until your next normal reboot, the existing runner still owns both paths: a pre-upgrade pass may already have loaded the job. Restarting the target is not a reboot. There is no need to reboot now. Repeating the command after an interrupted preparation is safe.

On Fedora the scheduler and observer services can inherit `/usr/lib/systemd/user/service.d/10-timeout-abort.conf`. This package-wide policy only changes how systemd handles a stop timeout. Opt-in accepts that file alone on those services, not timer drop-ins or additional service overrides.

**Stop** ends the current run without disabling the timer. The observer oneshot treats termination by `SIGTERM` as a clean cancellation, not proof of publication. Other signals and nonzero exit codes remain failures.

After that boot only the oneshot writes. `pronis status` shows current timer enablement, activity and the service result separately from verification. Changing the runner queue order cannot disable an adopted timer. A disabled job is shown as off: the service exits successfully without publishing or verifying, and stale failures raise no alert. An incompatible job is also shown as off, but the service reports the configuration error. The snapshot's operator row names the timer instead of repeating an old runner result.

Verification requires a timer-triggered run that replaces **both** outputs with matching JSON. The service uses systemd's `TRIGGER_UNIT` (systemd 252 or later, best effort); without it publication still works but verification stays pending. A manual run, an existing file or merely starting the timer is not confirmation. The choice lives in `~/.local/state/pronis/observe-timer`, not the checkout or a shared config. Setup never re-enables an adopted timer. A disabled job, stopped timer or failed service does not put the job back on the runner. Previous snapshots stay in place until replaced. Check `systemctl --user status pronis-observe.timer` and `journalctl --user -u pronis-observe.service` for missed runs; correct the cause rather than deleting the choice file.

For panel maintainers: `trust.load_jobs_table` applies `observe_timer.effective` to the merged `observe` row. Surface has a separate loader (`surface/dreamfile.py`); it must apply the same projection **after** its local merge, not treat `independent_timer` as an unconditional timer. Until that companion change, the Background panel still lists a runner job even on adopted boxes. Use `pronis status` for the current schedule.

## The snapshot (`observe.py`)

The cockpit could only ever draw what arrived over its socket, so with the composition down it drew nothing. Everything the box already knows about itself sits in files and SQLite databases a browser cannot open: the doctor's last board, the five memory tiers, the `KnowledgeStore`, the engine's audit trail, traces and managed agents, the ingest queue, context's cloud ledger, the coding-agent session logs, ActivityWatch, this repo's `PROGRESS.md`, `SYSTEM.md` and `jobs.toml`, the owner's vault, the gateway's own accountability log, and the systemd unit that says which model this box would answer with.

`observe.py` reads all seventeen read-only and writes one file — `~/.local/state/pronis/snapshot.json`, overridable with `$PRONIS_SNAPSHOT` — which `pronis-cockpit.service` symlinks into the static root as `cockpit/data/snapshot.json`. A static file is readable when every daemon is down, which is exactly when a status page has to work. The unit owns that link because it is the one place that already knows both repos' paths.

Boxes sharing a directory must have distinct hostnames: the hostname identifies both the published file and its writer namespace. Both outputs are published by replacing the destination with an exclusively created sibling. New files follow the process umask; existing regular files keep their permission bits. Concurrent runs can finish in either order. The next write to the same destination can remove a killed writer's `.pronis-observe-…tmp` only in this box's hostname and PID namespace and only if the PID is gone. An unknown namespace, a reused PID, an old unmarked `.json.tmp` or a peer's file is left alone. There is no age cutoff or writer lock.

The board groups them by the stage of a request they report on — running, coming in, thinking, remembering, acting — so the page reads top to bottom as the architecture. A section belongs to the stage it describes, not to the store it happens to come from: `traces.db` and the cloud ledger both land under _thinking_ because both answer what an answer cost.

Three rules the code enforces and `test_observe.py` pins:

- **A missing source is a tile, not a failure.** `section()` catches per section, so ActivityWatch being off costs its own tile and nothing else; the page prints the reason where the rows would be.
- **The board says a session happened; the reader says what happened in it.** `sessions.recent` is deliberately the shape of a session and nothing else, because `snapshot.json` is served by a static server with no token. Reading a transcript is `surface/src/surface/transcripts.py`, over the authenticated socket, answered only to the client that asked.
- **Counts ship, contents do not.** `security_events.content_preview` is never read — those rows are `secret_detected` findings and the preview is the matched secret. Coding-agent transcripts are read for their own titles, turn counts and timestamps — the eight newest ship as `sessions.recent` — and never quoted: no line of what was said crosses into the file. A session's project is the `cwd` its own records carry, not a decode of the directory name, which is lossy and for a subagent encodes no path at all. The vault gives note names, dates and an `obsidian://` URI per row, never a body. The one exception is the gateway's own session log, whose message text the board does show — the owner's call, `DECISIONS.md` B.16, on the ground that the thread is the system talking to its owner and not a third party's data. Two stores are closed for the same reason the audit preview is: `queue.db.payload` is a path into the private vault, so the payload _is_ the content, and the engine's own session messages are quoted only on `HUMAN_CHANNELS` — an ingest channel's "message" is that same payload wearing a chat role. Today every engine turn is on `senses`, so the tile reports 22 turns and quotes none of them, which is the honest reading. That log is also where "did the gateway do anything today" is answered: it writes a budget delta every thirty seconds regardless, so a run is reported by how many of its events were _not_ that poll.
- **An empty tile names the command that fills it.** A fresh box has almost nothing in most of these stores, and "nothing here" leaves the reader stuck with no way to tell an empty store from a broken one. Every tile that can be empty says what would fill it and prints the one command that does — the smoke test for traces, the scheduler timer for the operator, the model backend script for a box with no GGUF on disk. The `model` section exists for that reason: it reads `pronis-llama-server.service` for the served path and the window, so a box whose model was never downloaded says so instead of showing a budget against a model that cannot answer.
- **The write is atomic** (temp file, then rename): the page polls this file, and a half-written one is a parse error rather than a stale-but-valid tile.

**Five kinds of memory, and two of them are off.** The `memory` section names every tier the composition has — the facts ledger, the engine's documents, the knowledge store, anneal's episodes and continuity, the memoryfield pages — with what each holds, its store, its row count, and for the unwired ones what is lost by their absence and the one line that turns them on. `memory_policy.py` is imported rather than restated, so the four provenance labels and the instruction-grade set are one copy, the same way `context` reuses `trust.py`. Anneal is the exception on both counts: its store is **described and never opened** — a second process on that SQLite file while `anneal-memory serve` holds it unlinks the WAL, and every write after that lands in a dead inode while the server keeps reporting success — and its path is never guessed at. It comes from `$PRONIS_ANNEAL_DB` or the `--db` in `$PRONIS_ANNEAL_MCP_COMMAND`, and is otherwise reported `unset`: there are several `memory.db` files on a developer's box, and pointing the tile at a plausible one would report somebody else's store as this system's memory.

**Nothing here authenticates to anything.** Today's token spend is summed from `traces.db` and context's `cloud_calls` ledger rather than from the proxy's `/v1/tokens/spent`, which would need the shared token. Reading the two structured stores instead costs no credential, opens no message content, and still answers with the proxy down — which is the whole reason this is a file.

It registers in `jobs.toml` as an `idle` job with **no gates**: it only reads files, costs no tokens, and a status page is least useful when it is stale. It has run on every timer pass since 2026-09-08; the board's _Acting_ tile reads each job's last status and last run from `jobs_status.json`.
