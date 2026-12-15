# The owner goes first on the box, and his failed requests try again

On 2026-11-26 the owner's `@jarvis` turns (11:18, 11:22) and a research run (11:20 to 11:32) failed while an overnight Terminal-Bench run held the Tiiny. Detection took one second; the time went to waiting. The bench's calls reached hai-context as ordinary owner requests (the `evals` token, no `x-hai-priority` header), so the gate's background rules (`gate.py`, `background_yield`) never applied, and one bench call can run 10 to 30 minutes. The `@jarvis` context decision timed out (ReadTimeout), research's synthesis got "context proxy did not answer: timed out", and a gateway restart at 11:40 ended the 11:22 turn as `failed`. Nothing tried again: the owner was told to resend.

The owner decided (2026-11-26): an owner request that arrives while a background call is running cuts that call, and the background caller retries later. "The system should handle stuff failing": a request of his that fails for a passing reason tries again by itself.

## Chunks

### A. hai-context: benches count as background, and the owner cuts them

Status: built on branch `owner-first` (hai-context 23ae36e), verified; waits for the peer's `boxes.py` work to land before it is rebased onto main.

- Files: `hai-context/src/hai_context/gate.py`, `hai-context/src/hai_context/boxes.py` (only the background path), `hai-context/tests/`, `hai-context/README.md` or `machine/TIINY.md` §5 where the gate is described.
- A request authenticated as `evals` or `scheduler` is background unless it says otherwise; `x-hai-priority: background` keeps working for every other principal. The cockpit (`surface`, `cockpit`), `gateway` and `phone` stay owner.
- `background_start` hands back a cancel event beside the release. `owner_start` (a counted owner request) sets it. The box lane races the upstream call against that event; when it fires, the upstream request is closed and the caller gets `503` with `Retry-After` and code `owner_first`, and the exchange row records it.
- Constraints: a peer session has uncommitted work in `boxes.py` and `tests/test_box_lane.py` (streamed whole replies): work in a worktree, rebase onto their commit, never touch their hunks. A gate change restarts hai-context only after the rule in `../CLAUDE.md` (five minutes with no new `guest_usage` row).
- Done: a test where a background call is in flight, an owner request arrives, the background caller gets 503 `owner_first` and the owner request is sent; a test that an `evals` request without the header waits behind an owner request; the suite and `./.conductor-check` pass.

### B. hai-texting: a failed `@jarvis` turn tries again

Status: done (hai-texting 4df4dfe, hai-os 96d59c5), verified.

- Files: `hai-texting/surface/hai_messages/jarvis_live.py`, its tests, `docs/jarvis-mentions.md`.
- When `run_hit` ends with a note (failed) and the turn is not an empty answer or a refused caller, the hit is run again with `RESUME_ASK` in the same talk after 1, 5 and 15 minutes, three tries at most; the status reads `retrying` meanwhile, and only the last failure announces "Failed, see Talk". An exception out of the turn (the gateway gone) counts the same.
- `resume()` at start-up also takes `retrying` rows.
- Done: a test where the first turn fails and the second answers, ending `answered` with one announcement; a test where all tries fail, ending `failed` with one announcement; the hai-texting suite passes.

### C. hai-surface: a failed research run tries again

Status: done (hai-surface fbce61b, hai-os 2a64b67), verified.

- Files: `hai-surface/src/hai_surface/handlers/agents.py` (the `research.run` handler), its tests, the research page in `docs/`.
- A run that fails because hai-context did not answer (timed out, refused, `owner_first`) is started again once, after a few minutes; a run that failed for its own reason (no sources found, a bad question) is not.
- Done: a test for each case; the hai-surface suite passes.

### E. Background callers try again after a cut

Status: done (hai-os 46003b9, hai-surface ba8105a; docs hai-os 8f1d7cd), verified.

- Files: `background/dream_ports.py` (`ask_model`, the one call every scheduled job's completion goes through), `hai-surface/src/hai_surface/llm.py` (`complete`, when it runs inside a job), their tests.
- A `503` answered with code `owner_first` is waited out (`Retry-After`, 60 s by default) and asked again, a few times at most; the gate holds the new try until the owner is done. Any other error is unchanged.
- Benchmark harnesses (Harbor's agents, `cli_agent.py`) keep their own retry rules; not changed here.
- Done: a test where the first answer is `503 owner_first` and the second answers; a test where every try is cut, ending in the same error as before; the suites pass.

### F. The cut is a setting, and the box's rest holds

Status: done (hai-context 593bab7, c5bae2e, 927eeaf; hai-surface fd52fdd; hai-os 6bc4f9a, c46af7b), verified by tests; the switch is live since the owner's hai-surface restart (21:17).

- `sharing.json` `owner_first`, off by default on every box, on in the owner's own config; a Sharing panel switch sets it.
- A background request still waiting for the box when the owner asks gives way before it is sent, and owes no rest (live rows 42273/42274 showed the race).
- A box's rest end is kept in `~/.local/state/hai/box-rest.json`, so a restart right after long work does not wipe it.
- A person (owner or guest) waits only `person_rest_ratio` of the box's rest, at most `person_rest_max_s` (owner's box: 0.2, 120), and the skipped part comes after their request (hai-context 8a00f59, D.166 amended at night). Live check pending: the owner's next Tiiny chat after a long background job.

### D. Decision and docs

- `DECISIONS.md` D.166, amending D.127's "a running one is never cut".
- The Tiiny page (`machine/TIINY.md` §5) and `docs/jarvis-mentions.md` say what the owner now sees.

### G. Absolute priority for the owner's whole job (2026-12-10)

Status: done, verified by tests; this box's owner turns it on in his own `sharing.json`.

- Every coding-lane run is background-class (`background/coder.py`, `ask_model(background=True)`), not only a scheduled one.
- `sharing.json` `background_wait`: `turns` (default) or `absolute`, which holds a background call until no owner request has started or ended for `OWNER_HOLD_S` (120 s in `hai-context` `gate.py`); a timer wakes the waiter, and the cut of a running call is unchanged.
- Shown in the Sharing panel under "when you use the model, background jobs"; `DECISIONS.md` D.166 (amended 2026-12-10).
