# The cockpit stays usable while background work runs

The owner reported on 2026-10-14, around 22:00, that typing in the cockpit's
Morning page was barely responsive while this terminal and Obsidian stayed
fine. At that moment the hourly `work-summary` job was running the local model
(llama-server near 90% CPU) and a gate's headless Chrome was using six cores.
He asked for two things: the work summary should run only when he is not using
the computer, or at least be stoppable and visible; and the cockpit's typing lag
must be dealt with.

## Chunks

### A. The work summary waits until the owner is away — [ ]

- `background/jobs.toml` `[jobs.work-summary]`: add the existing `afk` gate
  (ActivityWatch idle for 10 minutes, `docs/dreaming.md`) beside `battery`, and
  update the comment above it. The owner's uncommitted `bridges-update` hunk in
  the same file is never staged.
- Stoppable and visible: check whether the Background panel already shows a job
  that is running now and can stop it. If it cannot, add the smallest version:
  the panel shows "running since HH:MM" for a running job and a Stop that ends
  that run (the runner's child, by PID, never `pkill -f`).
- Docs: `docs/dreaming.md` and `docs/morning.md` say when the summaries are written.

Done: the runner test shows work-summary skipped as `afk` while the owner is
present; panel change (if any) tested and screenshotted; gates pass.

### B. Why the cockpit lags when other apps do not — [ ]

- Diagnose before fixing, with measurements: which process is busy while the
  page takes keys (WebKitWebProcess, the gateway, Xwayland, kwin), whether the
  Morning page runs timers or redraws on every key, whether the gateway's event
  loop stalls (a blocking call in an async handler), and how the page behaves
  with the CPU loaded (e.g. `stress`-like busy loops on all cores), measured
  headless, never on the owner's desktop.
- Fix only a cause the measurements prove, with a check that fails before.
  Otherwise write the findings here for the owner to read.

Done: the cause named with its numbers, and either a fix verified the same way
or the findings written here.

### C. Inbox drafts become a background job, off on the owner's box — [ ]

The owner asked (2026-10-14, 22:45) for the Inbox's reply drafts (hai-surface
`Gateway._inbox_drafts`, which wakes the local model on every message from a
chosen app) to be a background job, disabled for him. Messages are still
collected and shown; only the automatic local-model drafting moves.

- A per-box overlay `background/jobs.local.toml`, gitignored, like
  `dream.local.toml` (`hai-surface/src/hai_surface/dreamfile.py`): the runner
  merges its per-job keys (`enabled`, `gates`, `min_interval`, `start`,
  `priority`, `model`) over `jobs.toml`, and the Background panel's saves write
  only the overlay. A toggle on one box then never reaches the other through git.
  The owner's uncommitted `bridges-update` `enabled = true` moves into his
  overlay, and the tracked file goes back to HEAD for that line, with the
  effective setting checked unchanged before and after.
- `[jobs.inbox-drafts]` in `jobs.toml`, enabled by default (a friend's box keeps
  drafting), gates `afk` off by default (a friend chose immediate drafts), runs a
  hai-surface script that drafts every due thread once (`Inbox.next_draft`,
  `Inbox.draft`, the Messages history as the gateway reads it) and exits.
  `min_interval` short (5m), so a draft still arrives within minutes.
- The gateway stops drafting on its own; a draft the owner asks for from the
  page (`inbox.draft`, `inbox.redraft`) still runs there. The page learns of new
  drafts on its next inbox read.
- This box's overlay: `inbox-drafts` disabled.
- Docs: hai-os `docs/inbox.md` (or wherever the inbox is documented),
  `docs/dreaming.md`, `background/README.md`.

Done: runner test for the overlay merge (fails before); a test that the
gateway no longer drafts on a notification; the job's script run once by hand
against a test inbox dir; panel save lands in the overlay; both suites and the
hai-surface gate pass; on this box the job shows disabled in the panel.
