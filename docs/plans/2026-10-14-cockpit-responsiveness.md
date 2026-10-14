# The cockpit stays usable while background work runs

The owner reported on 2026-10-14, around 22:00, that typing in the cockpit's
Morning page was barely responsive while this terminal and Obsidian stayed
fine. At that moment the hourly `work-summary` job was running the local model
(llama-server near 90% CPU) and a gate's headless Chrome was using six cores.
He asked for two things: the work summary should run only when he is not using
the computer, or at least be stoppable and visible; and the cockpit's typing lag
must be dealt with.

## Chunks

### A. The work summary waits until the owner is away — [x]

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

### B. Why the cockpit lags when other apps do not — [x] fixed in hai-surface 860afc4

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

### C. Inbox drafts: off by default, and a background job as a second path — [x]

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

Landed 2026-10-15: hai-surface 74131aa (default, Instant draft label,
`scripts/inbox_drafts.py`, shared `inbox.draft_thread`, tests; gate OK) and
hai-os ed44753 (`[jobs.inbox-drafts]`, disabled; docs). The job counts only apps
that are ticked: a thread kept from an unticked app by a listed person is not
drafted by it. Not done: the job is not switched on and the live hai-surface is
not restarted (the owner does both); the owner's other uncommitted `jobs.toml`
hunks are untouched.

## Chunk A, as landed

- `afk` gate on `[jobs.work-summary]`: hai-os 5205afb.
- The Background panel did not show a running job or stop it. Now: the runner
  records `pid` and `argv` on a job's `running` line (hai-os e0a7bdc, `Popen`
  instead of `subprocess.run`); `jobs.read` carries `running: {run, since, pid}`
  only while that pid is alive and its `/proc` argv equals the recorded one;
  `jobs.stop` sends SIGTERM to it, cockpit principal only (hai-surface 3323874).
  The row says "running since HH:MM" and a Stop that arms on the first click.
  Docs: `docs/dreaming.md` (Seeing and stopping a run), `docs/morning.md`.
- Not done: the full `hai-surface` gate has not closed green since. The cockpit
  leg failed under load 18-27 in places unrelated to the jobs leg (a later
  screenshot timeout; once at the strip check, which also failed on the commit
  before mine on a rerun), and the python leg's two ruff errors in my commit
  were fixed afterwards but are not committed yet when this was written.

## Chunk B, findings (2026-10-14 night, measured)

**Cause found: the Inbox's read/push loop.** Every `inbox` request the page
sends makes the gateway answer it and then call `_inbox_push()`
(`gateway.py`, the `INBOX_ACTIONS` branch of `_on_client_message`), which sends
`{"type":"inbox.changed"}` to every cockpit socket. `app.js` answers that frame
with `inboxChanged`, which sends `{"type":"inbox"}` again. Each cycle is two
`asyncio.to_thread` database reads on the gateway plus a repaint of the inbox
panel on the page, with no delay anywhere, so each open cockpit page and the
gateway ping-pong as fast as they can. It arrived with the inbox commits
47bc02f / 65825ba / 53e5481, live since the 22:16 and 22:47 restarts.

Numbers:

- The live gateway used 100-103% of one core in every one of 45 consecutive
  one-second samples, and again from its first seconds after the 22:47 restart;
  its 24 asyncio worker threads (the default pool's cap) each ran about 4%, all
  waiting on the GIL (`R`/`S` states: one or two running at a time). An idle
  gateway started on an empty home, with and without one client, used 1.5% and
  4% (py-spy, 40 s).
- A throwaway gateway (read-only bwrap of this checkout, empty tokens) with one
  cockpit page in WebKitGTK under `xvfb-run`: 485 mutations of `#inbox-note` and
  `#inbox-count` in about 12 s, roughly 40 cycles a second; gateway 17% of a
  core. With `_inbox_push()` skipped when `kind == "inbox"` (a read changes
  nothing): 30 page mutations in total, gateway 0%. The patch was a temporary
  edit, restored with `cp`.
- Real inbox store (read-only): `threads` 0, `messages` 0, so no draft has run
  today and `_inbox_drafts` is not the cost; the loop runs with an empty inbox.

How this reaches typing: the gateway holds the GIL and the event loop busy, so
every socket (terminal tabs included) is served late; each open cockpit page
repaints the inbox panel dozens of times a second; and both take cores from the
WebKit processes while a gate and the local model also run. The page never waits
on the gateway to take a key, so this is contention, not a blocked key handler.

Ruled out, with numbers:

- Typing handlers on the Morning page: `input` stores the draft to localStorage
  and arms one 1.5 s-ish timer; no per-key network call. Timers: a 1 s clock
  tick, a 5 min refresh. Neither is a cost.
- The ring canvas (`requestAnimationFrame`) and CSS animation/backdrop-filter:
  switching each off changed the page's WebKit CPU by under 20 points of ~75-100%
  in a software-rendered 1440x900 window (not the cause, though that figure is
  still high and unexplained; it did not move when the inbox loop was removed).
- Key-to-frame latency of the Morning page in WebKitGTK under Xvfb with
  `WEBKIT_DISABLE_DMABUF_RENDERER=1`, 40 keys each: idle p50 6-8 ms (max 17-20);
  with 24 busy-loop processes added p50 10-13 ms (max 24-39); no long task
  over 50 ms. CPU contention alone makes the page about 1.5-2x slower, not
  unusable. That is without a compositor: kwin_wayland and Xwayland (about 13% and
  4-8% of a core at idle on the live box) are in the owner's path and not in this
  measurement.
- a friend's drafting (`_inbox_drafts`): not running, see above. It remains ungated
  while the owner is present; proposal below.

Also seen, not proven to matter: `sources.poll_terminal_activity` runs
`terminal.active_sessions()` (a `tmux` subprocess) synchronously inside an async
generator every 2 s, so the event loop waits on a process spawn that slows with
load.

### Proposed fixes (not applied: the inbox is a friend's, I was told not to change it)

Applied 2026-10-15: fix 1 (hai-surface 860afc4), its gateway test seen failing
first; the selftest request-count leg was not added. Live gateway CPU after
the restart: 1-2% with the cockpit open, against 103-110% before. Fix 2 is not
needed once the loop is gone; fix 3 was never measured as a cost, so it waits;
fix 4 is chunk C.

1. `gateway.py`: skip `_inbox_push()` and `_inbox_kick()` when `kind == "inbox"`
   (the read). A check that fails first: a gateway test that sends one `inbox`
   and asserts no `inbox.changed` frame follows, and a selftest leg that counts
   `inbox` requests over two seconds on an idle page (must be 0-1).
2. `app.js` `inboxChanged`: ignore a frame whose `waiting` equals the last one
   shown unless something changed; belt and braces.
3. Wrap the `poll_terminal_activity` call in `asyncio.to_thread`.
4. Decide whether drafting should wait for the `afk` idea (ActivityWatch idle)
   like the work summary now does: drafting reads up to 30 messages through the
   local model while the owner is at the machine.

Left undone: the 75-100% WebProcess CPU of the Morning page under Xvfb stays
unexplained (not rendering effects, not the inbox loop); measure it with
WebKit's own inspector once the loop is gone.
