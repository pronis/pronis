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
