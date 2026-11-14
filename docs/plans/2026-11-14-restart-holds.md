# Restart holds and boot order

## Why

On 2026-11-14 at 15:00, a git_sync tick restarted hai-context in the middle of a research run that was 14 minutes in. The run's model call came back as `HTTP Error 500`. c0e95d5 fixed that one case, by deferring the restart for owner model calls and live research runs. But git_sync still guards each kind of work with its own probe (guests, `@jarvis`, coding processes, sound), so any new long-running job is unprotected until someone writes a probe for it.

The owner's other box also hits a second symptom. At boot, a scheduled morning job can run before the Tiiny answers, and before the boot's first sync pass has pulled and restarted the stale units.

## Decisions (owner, 2026-11-14)

- **Read existing records, not hold files.** git_sync reads the records the work already keeps (the run ledger, hai-context's queue, the engine's database), through a single `holders(unit)` table. Writing a second hold file per run was rejected: every lane would keep two records of one run, and a lane that forgets its hold is invisible.
- **The header's restart button forces.** "Restart what changed" (`hai-surface/src/hai_surface/stack.py`) restarts the unit even when a holder is live, and its report names what it cut.
- **A turn parked on an approval does not hold a restart.** A restart may abandon it today. Making that turn resume after a restart is separate work in the engine fork and is not part of this plan.
- **One notice after an hour.** A restart that has been deferred for an hour sends one notice saying which unit is held and by what. Each tick keeps retrying.
- **The system updates itself first at boot.** The boot's first sync pass runs, and only then do scheduled jobs start. A job that needs a model box waits for that box to answer, rather than failing.

## Inventory

The full list of what a restart can cut off, by unit, is the Explore report of 2026-11-14. Its gaps, in order:

1. Background-priority calls (`Gate._background`) and cloud passthrough calls (`ledger._held`) are left out of `Gate.snapshot()`, so `owner_requesting()` cannot see them.
2. The coder lane writes no `running` row and no pid (`background/coder.py` writes rows only after a step finishes).
3. hai-gateway has no in-flight probe. `managed_agents.status='running'` in the engine's `agents.db` is the readable record.
4. A bridge install (`hai-surface/src/hai_surface/bridges.py`) dies with the hai-surface cgroup and can leave a half-done install. Its state lives only in memory.
5. Guest engines inside hai-context are seen only through the guest queue and how recently guests used it.

Already safe:

- tmux terminals, which run in their own scope.
- `hai-scheduler` and `hai-job-*`, which git_sync never restarts.
- Senses, whose queue re-delivers.

## Chunks

Each chunk is a single commit with its test. A chunk is verified before the next one starts.

1. **`holders(unit)` table (git_sync).** Write one function that returns the live holders of a unit, each as a short reason string. Fold `unit_busy`, `unit_sounding`, `guest_chatting`, `owner_requesting`, `research_running` and `jarvis_turn_running` into it, with no change in behaviour. Add a property test that goes through every unit in `RUNS` and requires each to have a holder entry or a written reason it has none. Add `--force` to `--restart-only`, have `stack.py` pass it, and have the forced report name the holders it cut.
   - Files: `machine/sync/git_sync.py`, `machine/sync/test_git_sync.py`, `hai-surface/src/hai_surface/stack.py` and its test, `machine/sync/README.md`.
   - Done when: the machine/sync tests pass, the property test fails when a unit is removed from the table, and the hai-surface stack test passes.
2. **hai-context reports every in-flight call.** Add `background` and `cloud_held` to `Gate.snapshot()`, so `/v1/guests/queue` carries them. `owner_requesting()` (to be renamed `model_in_flight`) reads all three. Restart hai-context, then read the queue live.
   - Files: `hai-context/src/hai_context/gate.py`, `app.py`, `ledger.py`, and their tests; `machine/sync/git_sync.py`.
   - Done when: the hai-context gate passes, and the live queue shows the new fields.
3. **One run ledger read.** Coder runs get a `running` row with pid and argv, in the shape `hai_research/cli.py` already writes. git_sync gets a single `ledger_running()` over the ledger sources of `hai-surface/src/hai_surface/runs.py`, which replaces `research_running()`. Coder and research rows hold hai-surface and hai-context. Bridge installs get a row too, which holds hai-surface.
   - Files: `background/coder.py`, `hai-surface/src/hai_surface/bridges.py`, `machine/sync/git_sync.py`, and their tests.
   - Done when: each lane's test sees its row appear and clear, and a run started from the cockpit shows up in `holders()` live.
4. **Engine holder.** hai-gateway is held while `managed_agents` has a row with `status='running'` (the database is opened read-only, the way `jarvis_turn_running` opens `hits.db`). `pending_actions` is deliberately not a holder.
   - Files: `machine/sync/git_sync.py`, test.
   - Done when: a test with a throwaway `agents.db` passes, and the path is read from the engine config, not assumed.
5. **One-hour notice.** git_sync keeps the time each unit was first deferred in a small state file (written atomically). At 1 hour it sends one notice through `machine/notify`. The record clears when the unit restarts. Built on git_sync's existing notice path rather than a new state file: a `held` reason under `GRACE_S` (1 hour), which `notify.notice` already escalates every 6 hours and clears once the condition resolves.
   - Done when: a test asserts that a deferral line maps to `held` and that `held` is graced.
6. **Boot order.** git_sync writes the boot id once this boot's first pass has finished. The runner gets a `settled` gate that defers every job until that mark exists, or until 10 minutes after boot so an unreachable git server cannot hold jobs forever. A job whose model box does not answer is deferred, not failed. Before building, first confirm the morning error from the other box's `jobs/runs.jsonl`.
   - Files: `machine/sync/git_sync.py`, `background/runner.py`, `background/jobs.toml` docs, and tests.
   - Done when: runner tests cover both "deferred until settled" and "runs after the cap", and the next boot on this box shows the jobs starting after the sync line in the journal.

## State

- 2026-11-14: c0e95d5 is live (owner model calls and research runs hold restarts). The plan is agreed.
- 2026-11-14: chunks 1, 2 and 5 are done. hai-context 2dc9380 reports `background` and `cloud_in_flight`. git_sync has `UNIT_HOLDERS`, `holders()`, `model_in_flight()`, `--force` and the `held` notice, and the header button forces. Chunks 3, 4 and 6 are next.
- 2026-11-14: chunks 3 and 4 are done. `ledger_running(lane)` over `LEDGERS` (research, goal, bridge, job, talk) replaced `research_running`; coding goals write `coder/goals.jsonl`, bridge installs `bridges/runs.jsonl`, and the ledger reads both. A peer found a fifth gap the inventory missed: a cockpit Talk turn, cut by a restart between model calls at 17:37. hai-surface's `_chat_turn` now writes `talk/turns.jsonl`, which holds hai-surface, hai-gateway and hai-context. `agent_ticking` holds hai-gateway. Both turn holders release while the engine's `approvals.db` has a pending approval. Not seen live yet: a run started from the cockpit showing in `holders()`. Chunk 6 is next and waits for the morning rows of the other box's `jobs/runs.jsonl`.
