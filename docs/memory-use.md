# What Pronis costs in RAM

Pronis replaces several desktop apps: a chat app per network, a mail client's notifications, a dashboard. Each of those desktop apps is usually an Electron app costing 300 to 500 MB, so Pronis is only worth running if it costs less than they would together. This page says what each part costs, how to measure it on your own box, and what to look at when the number climbs.

All numbers below were measured on one box, a laptop with 15.5 GB of RAM and a 16 GB swap file, on 2026-11-29, about 15 minutes after the window and the surface were restarted. They are a starting point for comparison, not a promise: your pages, rooms and tabs change them.

## Where the memory goes

**The window** (`pronis-window`) is the largest part. It is one GTK process plus one WebKit web process per page it shows, and one network process they share:

| Part                                  | RAM + swap               |
| ------------------------------------- | ------------------------ |
| The window's own process              | about 105 MB             |
| Network process (shared by all pages) | about 60 MB              |
| The orb page                          | about 65 MB when healthy |
| The cockpit page                      | about 225 MB             |
| Messages (Cinny)                      | about 400 MB             |

Messages starts with the window, even if you never open it, so that opening it is instant. It is nearly half of the window's cost.

**The services behind the window:**

| Service | RAM + swap |
| --- | --- |
| `pronis-surface` (the cockpit's gateway, terminals, background loops) | about 280 MB |
| `pronis-tuwunel` (the Matrix server) | about 240 MB, 125 MB of it resident (400 MB before 2026-11-30) |
| `pronis-context` (model calls, caps, ledger) | about 310 MB |
| `pronis-gateway` (the engine) | about 260 MB |
| `pronis-wake` (wake word) | about 100 MB while on, 25 MB while off (2026-12-28) |
| The chat bridges (WhatsApp, Signal, Slack, Telegram) | about 120 MB together |
| The senses and the other small units | under 100 MB together |

**Claude Code sessions** in the cockpit's terminals are not part of Pronis, but they are often the biggest cost on the box. Each session takes 150 to 300 MB, and each also starts its own copy of every MCP server configured for it. On 2026-11-29, twelve idle tabs held about 4.4 GB, and their MCP servers about 3.3 GB more, until the servers were limited to the projects that use them (below).

## What was fixed on 2026-11-29

- **MCP servers per project.** A server configured in user scope starts once per Claude session, in every project. mcp-image alone was about 1 GB across 42 processes. Servers now live in local scope (`claude mcp add -s local`, stored per folder in `~/.claude.json`): Playwright and mcp-image only where pages are built, codegraph only where a `.codegraph/` index exists. The shared profile installer does the same for other boxes.
- **The surface's spend counter** kept every Claude turn ever written in memory, 82 MB at 149k turns; it now keeps two days in full and the rest as small ids (20 MB).
- **The surface's heap** grew in 35 MB steps, one per worker thread, from 390 MB to 1.2 GB over a day; it now uses at most two heap arenas.
- **The pages' memory limit.** WebKit's default limit is 3 GB per page, so it never released caches on a 16 GB box. The window now gives each page a 600 MB limit: from a third of it WebKit frees caches and collects garbage, and harder from half. No page is ever ended for its size.
- **The cockpit's Jobs panel** rebuilt its model pickers every minute and kept the old ones alive, about 1,300 page nodes a minute, even while the cockpit was hidden. Measured after the fix: 32.6k nodes at 30 seconds, 33.6k at 8 minutes, flat.
- **The orb's heap.** The orb's web process held 7.2 GB after 9 hours, all of it in the C library's main heap (`[heap]` in its `smaps`), most of it swapped out. The C library raises its threshold for serving a large block from its own mapping each time such a block is freed, so the orb's canvas buffers ended up in the main heap, which can only shrink from its top and so kept the freed space. The window now fixes that threshold at 128 KB for its web processes (`MALLOC_MMAP_THRESHOLD_`). Measured after the fix on the laptop's own display, every 30 minutes from 21:51 on 2026-11-29 to 08:51 the next morning: the orb's main heap stayed at 7.7 MB, resident plus swapped, in all 23 readings.

## What changed on 2026-11-30

- **The Matrix server's threads.** Tuwunel sizes its database worker pool by the disk's queue count, which gave 1,642 threads on a 20-queue NVMe drive, and its cache by the core count. The installer now caps the pool at 64 workers, sets `db_cache_capacity_mb = 128` and `cache_capacity_modifier = 0.1` (256 and 0.5 until 2026-12-12). The 128 MB covers only the row cache and the shared block cache, half each; the twelve per-table block caches are sized by `cache_capacity_modifier` and the core count, and their ceilings add up to about 985 MiB on a 12-core box and 1,450 MiB on a 20-core one at 0.5, so about 200 and 290 MiB at 0.1. They fill only with data actually read, so the ceiling is not what the server holds: the 20-core laptop's caches held 135 MiB, plus 54 MiB of write buffers, 2.5 hours after a restart (`!admin server memory-usage`, Tuwunel 1.9.3, 2026-12-11). Tuwunel 2.x renames the three keys and still honours these names. The laptop has run 2.1.0 with the lower caps since 2026-12-12: an hour after the upgrade it held 123 MiB resident plus 114 MiB swapped, with 106 threads. Measured 4 minutes after the restart: 106 threads, 132 MB resident plus 113 MB swapped, against about 130 MB resident plus 250 MB swapped before.
- **The cockpit's panels** kept their entrance animation's last frame (`animation-fill-mode: both`), which keeps each panel a composited layer with its own graphics tiles; they now fill only backwards. Fix applied, effect unverified: it shows only once the cockpit has been open a while.
- **Tried and taken back:** keeping 10 events per room instead of 50 in the Pronis Messages view's sync store. The view measured 403 MB both before and after, so the store is not where its memory goes.
- **Where the Pronis Messages view's memory goes**, measured on 2026-11-30 with JavaScriptCore's GC log (`JSC_logGC=1` in the window's environment), 8 minutes after a restart, when the view's web process held 441 MB: about 183 MB is live JavaScript objects after each collection, 10 MB the encryption module's WebAssembly memory, 23 MB shared libraries, and the remaining ~220 MB is native memory the processes' maps cannot split further (the page's own structures, and pages the allocator kept after the JavaScript heap peaked at 544 MB while the view loaded). The JavaScript heap follows the account's size: it holds 399 rooms, tracks 7,351 users' devices and saved a 14.6 MB sync snapshot, against 9 rooms, 6 users and 223 KB for the other account, whose view keeps a 33 MB JavaScript heap. Which kind of room data fills those 183 MB would take a heap snapshot.
- **The orb with no face.** While the screen was switched off (its power state `off`) and the orb was the window's visible page, the orb's web process grew about 6 MB a minute: 107 to 224 MB from 09:47 to 10:10, measured once a minute. The minute the screen came back it held 1.85 GB, 2.3 GB of it live in its main heap, and the orb had no face. A switched-off screen shows no frame but leaves the page visible, so the orb's timer kept drawing, and this WebKit keeps a canvas's drawing until a frame is shown. The same growth on 2026-11-29 began at 19:43:18, the second the screen went. The orb now stops drawing after 20 frames with none shown and starts again on the next shown frame (surface `8f133d7`). Some nights stayed flat, probably because the cockpit was open: the orb page then counts as hidden and does not draw (not checked).

## What changed on 2026-12-27

- **The wake word gives its memory back when switched off.** Off used to close only the microphone, and the process kept its models: 307 MB on the laptop. It now starts itself over with nothing loaded. Measured with the real models and a stand-in microphone: 301 MB on, 25 MB off, and listening again 1.9 seconds after being switched back on.
- **Where the surface's memory goes**, measured in separate processes on the same laptop, when the surface itself held about 235 MB: its code 34 MB, the spending counter 70 to 115 MB (every counted turn's id, and spending per folder for every past day), the Day panel about 12 MB, the session list 4 MB. The remaining 70 to 110 MB is not yet explained. The surface was not growing over the 50 seconds it was watched.

## What changed on 2026-12-28

- **The wake word listens without PyTorch.** Its speech detector now runs from the ONNX file its makers publish, on a library that was already installed. With the detector and the "hey jarvis" spotter loaded, 295 MB became 99 MB. Processor use is about the same, and no speech start or end differed over 2,877 windows of recordings. Kokoro, the voice that speaks, still needs PyTorch, in its own process.
- **The spending counter keeps its figures on disk.** They were held in memory and are now one SQLite file in the cache folder. Measured alone on 122 days of transcripts, right after a restart: 106 MB became 15 MB, with the same total for every day.
- **Coding sessions share one memory server.** Each session used to open the whole memoryfield in a process of its own, 23 MB each. `pronis-context` now answers for all of them, and the process each session starts only passes messages on, 8 MB each. A session that finds `pronis-context` down opens the memoryfield itself, as before, and stays at the old size until it ends. The sandboxed `omp-door` tab always does.

## What changed on 2026-12-30

- **The window's pages paint on the processor.** The window's memory group had reached 4.1 GB a day after a restart, about 2.3 GB of it graphics buffers: the cockpit page held 1.5 GB of them and a Messages view 0.6 GB, most of it pushed out to swap. When a page is painted on the graphics chip, WebKitGTK 2.52 keeps a cache for each painting thread and never empties it, neither when the page is hidden nor under memory pressure, so the 600 MB limit above has no hold on it. The window now sets `WEBKIT_SKIA_ENABLE_CPU_RENDERING=1` for its web processes: the processor paints, and the graphics chip still puts the layers together. Measured on the laptop in a private KWin on the same Intel graphics, with made-up data, before and after the same 14 seconds of switching modes and scrolling, twice: the cockpit page's graphics memory went from 498 and 471 MB to 181 and 180 MB, for the same processor time. Scrolling a long page kept its frame rate and cost about 45 % more processor time while it lasted. The orb page went from 58 to 38 MB. On the laptop's own window, an hour after the restart, the cockpit page held 353 MB of graphics memory, against 1.1 to 1.3 GB at a similar age on 2026-11-30; whether it stays there over a day is not yet known. To go back, set the variable to `0` in the window's service.
- **What opening the cockpit costs.** The window went from 0.8 to 1.6 GB when the cockpit was opened full screen, about 540 MB of it graphics buffers: the cockpit page 334 MB, the window's own process 176 MB, the orb 34 MB. Opening Messages added about 200 MB more. The cockpit's layers, listed by WebKit's inspector on a private copy, add up to about 50 MB of the 350 MB its page holds, so fewer panels or effects would not change much (what the rest is: next section).
- **Tried and rejected, for that remainder:**
  - Drawing without the graphics chip at all (`HardwareAccelerationPolicy.NEVER`) takes a page from 365 to 2 MB of graphics memory. On the laptop's own screen, full screen, a scrolling page fell from 58 to 26 frames a second, with 33 gaps over 50 ms in ten seconds against none.
  - Switching that policy off while a page is hidden and on again when it is shown freed about 130 of 317 MB the first time and nothing the second, and after the second switch the page never reported drawing again.
  - Emptying the page before hiding it (`display: none` or `content-visibility: hidden`) freed nothing.

- **The window measured 1.7 to 2.1 GB that evening, moving but not climbing.** RAM plus swap counts a page twice while it sits in both, 500 MB of them that evening, so the plain sum read too high. With `swapcached` from `memory.stat` taken off, it read 1.72 GB at 18:11, about an hour after the restart with everything opened, then between 1.77 and 2.07 GB from 18:17 to 18:35, on a box busy with test runs, and the last three minutes were the lowest. A day of use is not measured yet. At 18:11 that was Messages 446 MB, the cockpit page 336 MB, the window's own process 110 MB, the orb and the network process about 60 MB together, and nearly all the rest graphics buffers.
- **Messages is heavy by itself.** A private copy against a made-up server with 399 rooms and 12.9 MB of chat data reached 280 to 380 MB within a minute or so, and was still loading. With 40 rooms it settled at 187 MB; with 399 rooms but 5 messages each instead of 45 it held 277 MB, against 343 MB. So roughly 190 MB is the app, 90 MB the rooms and their members, and 65 MB the messages. None of the settings the window controls made it smaller: a page limit of 200 MB instead of 600, the C library's allocator, or telling the page engine the box has 1 or 2 GB of RAM. What did help is a change in Cinny itself. Its Matrix library kept a `Map` and a function per event name for every member and message; sharing one function per event name took live data from 107 to 68 MB and the process from 392 to 347 MB (one run each, 399 rooms fully loaded). The Messages addon's `install-cinny` applies it since 2026-12-30.

## What changed on 2026-12-31

- **The window did not climb over 18 hours.** Restarted at 19:17 with the lighter Messages, it had a median of 1.20 GB over 165 readings until 09:03 the next morning, from 1.17 to 1.40, then 1.23 to 1.49 GB until it was restarted at 13:14. Messages had not been opened in that run. With the cockpit and Messages both opened, 18 minutes after the restart, it read 1.83 to 1.88 GB, against 1.77 to 2.07 GB the evening before: Messages held about 440 MB plus 243 MB of graphics, so the saving measured on a private copy does not show on the laptop's own window yet.
- **What the cockpit's graphics memory is.** Mesa's own buffer log (`INTEL_DEBUG=buf`) on a private copy at 2880 by 1800, which held 338 MB where the laptop's own window held 343, names nearly all of it:
  - The finished frames. WebKit gives each output buffer (20.6 MB) its own depth buffer (22.7 MB) and stencil buffer (5.1 MB), about 48 MB together, and keeps two to four of them. The size follows the screen. No setting changes it.
  - The page's tiles, 100 to 170 MB, most of them in 2 MB blocks that the driver frees only when every tile in the block is gone.
  - Two single textures of 20 and 9 MB, not identified. Turning off every blur, filter, mask and blend in the cockpit's styles removed none of the large buffers.
- **Why it stays while the cockpit is closed.** The driver empties its cache of freed buffers only while something draws, and a hidden page draws nothing. Clearing the page and drawing for six more seconds before hiding it freed 45 of 255 MB, too little for the delay. Larger tiles (512 by 512 up to 2048 by 512) did not lower the total.
- **The cockpit's own code is small.** Its JavaScript heap held 5 MB with made-up data, and 5 MB again after switching through every mode three times.

## Measuring it yourself

- **RAM plus swap overstates:** take `swapcached` (in `memory.stat`) off the sum, since those pages are counted in both.
- **Per service:** systemd counts each unit's memory. `systemctl --user status pronis-window` prints it, and `/sys/fs/cgroup/user.slice/user-$(id -u).slice/user@$(id -u).service/app.slice/<unit>/memory.stat` splits it into `anon` (the processes' own), `shmem` and `file`.
- **Per process:** add `Pss` and `SwapPss` from `/proc/<pid>/smaps_rollup`. Resident size alone misleads when swap is busy: it falls while the process's real memory does not.
- **What the graphics memory is:** start a private copy with `INTEL_DEBUG=buf` in its environment; Mesa then prints every buffer it creates and frees, with name and size.
- **Graphics memory:** on a laptop whose graphics share the system's RAM (Intel), the buffers a page draws into count as `shmem` in the window's memory group but appear in no process's `smaps`. Each process's share is in its `/proc/<pid>/fdinfo/*` lines `drm-total-system0` and `drm-resident-system0`, in KiB; count each `drm-client-id` once. On 2026-11-30, right after a restart, this was about 820 MB: the cockpit page about 580 MB, the window's own process about 230 MB, the orb 50 MB.
- **Which web process is which page:** WebKit gives no direct link, but the threads tell them apart (`cat /proc/<pid>/task/*/comm`): the Messages pages run `CryptoQueue` threads, and the cockpit runs `JITWorker` threads. The `ServiceWorker` thread does not tell the two Messages views apart: on 2026-11-30 it showed in one view's process and, after a restart, in the other's. Tell them apart by size instead (the account with more rooms is the larger).

## Still open

- **The orb with no face**, as of 2026-11-30: fix applied above, effect unverified on the desktop. The next time the screen switches off with the orb showing, `~/.local/state/pronis/orbsample.tsv` (`machine/scripts/orbsample.sh`, one row a minute: time, process, MB, CPU ticks, screens, screen power, locked and idle) should stay flat, and the orb should keep its face when the screen comes back.
- Whether the window's graphics buffers stay small over a full day of use, after the change of 2026-12-30; overnight they did. Before it they were 600 to 800 MB right after a restart and 2.3 GB after a day, most of it the cockpit page's. Swapped out, they move from `shmem` to `swap`, which is why the window's swap read about 2 GB overnight while its processes' own swap was far lower.
- Whether to start the Messages views only when first opened, or unload them after a while hidden, is undecided: it would save 140 to 400 MB each, but an unloaded view sends no notifications.
