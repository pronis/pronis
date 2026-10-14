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

### C. Inbox drafts: off by default, and a background job as a second path — [ ]

The owner asked (2026-10-14, 22:45) for the Inbox's automatic reply drafts to be
off by default, with a background job as another way to get them, while a friend's
immediate drafting stays. He had already switched his apps' drafts off in the
Inbox menu.

- hai-surface `inbox.Inbox._choice`: an app with no choice of the owner's own
  defaults to drafts off (it was on for every messaging app); an explicit
  choice in `prefs.json` still wins. Collection (`on`) keeps its default.
- The gateway's immediate drafting (`Gateway._inbox_drafts`) stays as it is
  for apps whose drafts are switched on in the menu.
- The per-app draft switch in the Inbox menu (`cockpit/inbox.js`) is labelled
  "Instant draft", since it is the immediate path; the stored key stays `draft`,
  so existing choices keep their meaning.
- `[jobs.inbox-drafts]` in hai-os `background/jobs.toml`, `enabled = false`,
  gates `afk` and `battery`, `min_interval = "15m"`: a hai-surface script that
  drafts every waiting thread of an app ticked in the Inbox menu (collected) once (`Inbox.next_draft`,
  `Inbox.draft`, the Messages history as the gateway reads it), whatever its
  Instant draft switch says, and exits. The page sees the drafts on its next
  inbox read.
- Docs: where the Inbox is documented (hai-os `docs/inbox.md`), the job in
  `docs/dreaming.md` and `background/README.md`. Name in the commit that a friend's
  apps without an explicit choice stop drafting until he switches them on.

Done: a test that an unset messaging app no longer drafts (fails before); a
test that an explicit draft choice still drafts; the job's script run once by
hand against a test inbox dir; runner loads the manifest; both suites and the
hai-surface gate pass.
