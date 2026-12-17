# Desktop senses: one health and alert engine, with a panel

## Context

Desktop senses should look after this computer (disk, memory, heat, services, network), notice uncommon operations, learn what normal use looks like, and hand problems to the right place: a notice, a Claude Code session, later an agent. It should also be the base the cybersecurity plan builds on (draft PR senses-sources#5).

What is there today:

- **Solid, to be reused:** the event door and queue, the 5-second machine reader, the notice sender, the notice double-click that opens Claude Code, and the addon system.
- **Missing:** nothing reads disk, swap, memory stalls, network, failed services or containers. Nothing is stored, so there is no "normal" to compare with. Machine events are capped below the level that reaches you, so a hot CPU or full memory has never notified anyone.
- **The need is real on this box (measured 2026-12-15):** the disk is 93% full with 53 GB free, and `~/.cache` holds 102 GB. The low-memory killer `earlyoom` logged kill signals on 21 of the last 25 days: 284 on 14 December and 55 by midday today, mostly browser tabs.

Your decisions:

1. The engine, history, alerts, panel and machine-health checks are in core. Desktop watching and security plug into it from the addon.
2. A notice names the Claude Code session at fault. A switch per alert, off by default, lets Pronis send the message itself.
3. Window switches and vault edits are off by default and can be switched back on. Uncommon events are on. Notifications are chosen per app, and messages are excluded except work.
4. First alerts: disk, memory and heat, services, Mysterium including its quality score, network use and network quality.

## Design

**Code detects and decides. A model only sorts and explains, later, once measured.**

```
checks (core, addon, this box's own)  ->  runner  ->  history + normal range
                                             |
                                          alerts  ->  panel, notice, session message
```

### 1. Checks

- A check has an id, a title, an interval, a `read()` that returns numbers plus a few facts, and default rules.
- A rule has a warn line, a critical line, how long it must hold, and a lower line at which it clears. This generalises `_latch` in `senses/adapters/machine.py`.
- A reading the box cannot give is left out and shown as "not available", never guessed.
- Each check has a timeout and runs apart from the others, so a hung `docker` call cannot stop the temperature reading.
- Checks come from three places:
  - **Core:** `senses/src/senses/checks/`.
  - **Addons:** a new `[senses] checks = ["module"]` table in `addon.toml`, validated in `machine/addons/addons.py`.
  - **This box:** entries in `~/.config/pronis/senses.json` of kind `unit`, `container`, `http` or `command`. A command is an argument list that prints JSON and never goes through a shell. The panel can switch these on and off and change limits, but cannot create or edit a command.

The runner extends the existing `pronis-senses-machine` service, so no new service is needed. The `machine` context file keeps its current format, because other parts read it.

### 2. History and "normal"

- `~/.local/state/pronis/senses/health.db`, on this box only: one row a minute kept for 14 days, hourly summaries kept for a year.
- Normal is the median and usual spread per metric and hour of day, with weekdays and weekends apart. It is shown as "still learning" until there are 14 days.
- Only network use and disk fill speed alert against normal. Memory, heat and free disk use fixed lines, since a box that is always nearly full would otherwise learn that this is fine.
- `senses.json` has room for a normal you set yourself. The setup flow that asks for it comes later.

### 3. First checks

The limits are starting guesses, to be tuned on the first week of history.

| Check | Reads | Warn / critical |
| --- | --- | --- |
| Disk | free space, days until full at the current rate, NVMe temperature | under 10% free / under 5% or 10 GB, or full within 3 days |
| Memory | available RAM, free swap, kernel stall figures (`/proc/pressure/memory`), `earlyoom` kills | RAM under 15% and swap under 20% for 1 min / a kill, or programs stalling |
| Heat | CPU package temperature held over time, with CPU load | 90 °C for 2 min / 95 °C for 2 min |
| Services | failed or restarting Pronis units, errors per hour | stopped or restarting / still down after 10 min |
| Mysterium (this box) | container running, quality score, monitoring status, online percentage | score under 1.8, or 0.3 below its 7-day median / under 0.5, or stopped |
| Network quality | delay, jitter and loss to the router and to one outside address, retransmitted packets, link speed, Wi-Fi signal | clearly worse than normal for 10 min / no connection |
| Network use | bytes on the default connection | far above normal for that hour, after 14 days |

- **Mysterium:** `background/myst.py` gains a `--json` output that reuses `_quality` and `status_text`'s readings, and this box's `senses.json` calls it as a `command` check. I confirmed on your node that the endpoints answer: quality 2.3, monitoring `success`, online 99.65%. The score averages measurements over 1 to 14 days, so it reacts late; the network-quality check is the early warning.
- **Router against provider:** measuring both tells you whether your own link or the provider is slow.
- **Speed:** delay and loss do not show a slower line. A small timed download once a day does, but it uses data and competes with the node. It ships off, and I switch it on for this box since you asked for speed.
- **Mysterium's traffic:** the container shares the computer's network, so its traffic cannot be read per container. I would subtract what the node itself reports. Whether that figure is fresh enough is unverified, so it is checked first; if it is not, network use stays in the panel and does not notify.
- **GPU temperature stays out** until `machine/scripts/gpu_wake_watch.py` shows that reading it does not keep the card awake.

### 4. Alerts and notices

- An alert is open, snoozed, marked expected, or resolved. It notifies when it opens and when it turns critical, then at most every 6 hours (disk: 24), using `notice()` in `machine/notify.py`. Resolving is silent.
- **Double-click on a general alert** (disk, service, network) opens a new Claude Code session with the details typed in and not sent. This exists today (`askAbout` in `surface/cockpit/stream.js`); the alert supplies better details.
- **Double-click on a memory or heat alert with a session at fault** opens that session's tab with a message typed in and not sent, for example: "Memory on this computer is nearly full and this session uses 2.5 GB. Pause or reduce your test runs, then say what you stopped."
- **Automatic sending** is a switch per alert, off by default. It acts only on critical, once per session per 30 minutes, and posts a notice each time. It uses `submit_claude` in `surface/src/surface/terminals/tmux.py`, which refuses when a dialog is open or you have half-typed text.
- **Finding the session:** each cockpit tab already runs in its own systemd scope, so its memory, swap and CPU are readable. `surface/src/surface/terminals/records.py --tabs` gains those figures. File cache is not counted, since it would blame the wrong session.
- **Safety:** messages to a session are fixed text plus numbers. Process names and paths can be chosen by an attacker, so they never enter an automatically sent message, and typed-in details mark them as data.

### 5. Making space

- `machine/system/space.py` lists the largest known folders with a size, what each is, and whether it can be rebuilt. It scans only during a disk alert or when you press Scan.
- Clean buttons exist only for caches whose own tool cleans them (`uv cache prune`, npm, Docker's unused images). Each needs a second press. Nothing is cleaned by itself.
- Worktrees, models and `~/.cache/pronis-routing` are listed but never offered for cleaning, because they hold work or files you chose to keep. "Sort it out with Claude" opens a session with the list.

### 6. The panel

The existing Senses panel becomes **Desktop senses**, keeping its id so saved layouts still work:

- **Now:** one row per check with its value, state and a small 24-hour line against normal.
- **Alerts:** open ones first, with Snooze, Expected and the action that fits.
- **Watching:** a switch and limits for every check and watcher, the automatic-message switch, and one switch per app for notifications.
- **Events:** today's triage table, unchanged.

Surface reads it through new authenticated routes on the senses door (`GET /v1/senses/health`, `POST /v1/senses/health/settings`). The messages are `health.read`, `health.set` and `health.act`, for the cockpit only, modelled on `surface/src/surface/handlers/shutdown.py`.

### 7. Desktop watching (addon)

- **Off by default:** window switches and vault edits. When off, the code does not poll at all. Away detection stays on, because background jobs may depend on it; I check every reader before changing it.
- **Notifications:** a switch per app. Personal messengers are off and work is on, using the cockpit's existing work rule (`translate.is_work`, Slack and its bridge). The text of work messages is still removed before any model, as today.
- **Uncommon events, on by default:** a new program starting at login, a new user service or scheduled job, a new program listening on the network, a new executable in Downloads. The first run records what exists without alerting. Each alert says whether a system package owns the file. Expected adds it to the known list.
- Listening programs are known by their path, only count if reachable from outside this computer, and must last 10 minutes. Development servers would otherwise alert all day.
- Boxes that already run the watchers would notice the change, so the setup card names it.

### 8. Cybersecurity and the sorting model (later, on this base)

- **Security:** the uncommon events are the first part of senses-sources#5. Its on-demand snapshot (osquery, ClamAV, package integrity) becomes more checks in the addon, its learned baseline is the Expected list, and its findings use this alert store. Falco and OpenSnitch stay later and opt-in.
- **Sorting model:** no model measured in pronis#41 is ready for this. The best sorter, d3.1-nano (0.82), takes about 30 s per item on the CPU, and it was tested on chat turns, not alerts.
- A published test on system logs suggests small models can work when shown similar past examples: Gemma3-1B 85% and Qwen3-0.6B 88%, though on large GPUs ([arXiv 2601.07790](https://arxiv.org/abs/2601.07790)).
- Once there are about 200 real alerts with your Snooze and Expected answers, I measure rules, the embedder already running, those two models and d3.1-nano on this CPU, with a set kept aside.
- The winner becomes a `senses-triage` background job, off by default, through context. It may group, explain and lower the order of an alert, and never closes one or lowers a critical. If nothing beats the rules, the rules stay.

## Build order

Each repository has one branch and one draft PR for the whole plan (senses, surface, pronis, senses-sources), and the steps are commits on them. This plan is first committed as `docs/plans/2026-12-15-desktop-senses.md`.

1. **Fix first:** `pronis-llama-proxy` logged 41,247 "connection refused" errors in 14 days. Find what keeps calling a stopped server and fix it as its own `fix:` commit.
2. **Engine** (senses): checks, runner, history, alerts, door routes, with disk, memory, heat and services.
3. **Panel and notices** (surface, root): the Desktop senses panel, notices, the space list. Disk and memory are covered from here.
4. **Sessions** (surface): usage per tab, the typed message, the opt-in automatic send.
5. **Mysterium and network** (senses, root, this box's `senses.json`).
6. **Watchers and uncommon events** (senses-sources). The `[senses]` manifest table and the new catalogue pin land in the same root PR, because an older core refuses an unknown table.
7. **Later, each with its own go:** security snapshot, sorting model, your own normal in setup, agents that act.

## Files

- **senses:** `adapters/machine.py`, new `src/senses/checks/`, `health.py` (runner and alerts), `history.py`; `ingest.py` for the routes.
- **surface:** `cockpit/senses.js`, `cockpit/index.html`, `cockpit/stream.js`, `terminals/records.py`, new `handlers/health.py`, `library.py`.
- **root:** `machine/addons/addons.py`, `machine/notify.py` (a command-line entry if it has none, since senses cannot import it), `background/myst.py`, new `machine/system/space.py`, `machine/addons/catalogue.toml`.
- **senses-sources:** the three adapters, new `checks/`, `addon.toml`.
- **Docs in the same PRs:** a Desktop senses page under the box hub, `docs/notifications.md`, `docs/addons.md`, `docs/pronis.html`, and a `DECISIONS.md` entry that extends D.157.

## Verification

- **Unit tests** on fake `/proc` and `/sys` trees (`machine.read` already takes a root): each rule raises, holds, clears and does not flap; a missing reading is left out; a hung check does not delay the others; a torn `senses.json` is reported and never read as empty.
- **One end-to-end test per journey:**
  - disk low, then notice, double-click and a new session with the details typed in;
  - memory critical, the right tab found, the message typed and not sent;
  - automatic sending on: sent once, refused with half-typed text or an open dialog;
  - a listed container stops, then alerts and resolves;
  - a new login program alerts once, and Expected silences it.
- **Arrival states:** no `senses.json`; a box still on the old adapter; old `PRONIS_MACHINE_*` limits still honoured; the addon off; no battery, Docker, NVIDIA card, `earlyoom` or journal access.
- **Privacy:** no message text, window title or vault path in `health.db` or any notice, checked by a test.
- **Cost:** the runner's CPU and memory measured on this box over an hour, and the NVIDIA card still goes to sleep.
- **Live:** every repo's `./.conductor-check`, then the services restarted and the panel shown to you. The disk alert should fire straight away, since the box is already past its line. After one week I compare alerts with what happened and tune the limits.

## Open risks

- I could not find which notices warned you that watching was too much. Turning the noisy watchers off should address it, and if they come back, the notice itself will name the source.
- Several alerts may fire in the first days because real problems are already there. The disk one needs a clean-up, not a higher limit.

## Progress

- 2026-12-15: step 1 landed (context `81db82c`). Step 2 is senses#9. Step 3 is built on the branches `desktop-senses-panel` (surface) and `desktop-senses-plan` (pronis). Merge order: senses, pronis, surface, since surface's library test reads the help page from pronis.
- 2026-12-15: step 4 is built on the same three branches. The tab is found in surface, which owns the tabs, and not in senses. The gateway looks at the alerts every 30 seconds rather than acting on a notice, because an alert that stays critical sends no second notice. The gateway reads the alert again and writes the message itself, so neither a forged notice nor the page can put words in a tab.
- 2026-12-15: three reviews of the branches found 24 defects. Their fixes are in the same branches, except three left as they are: the hour of quiet below, an alert marked as expected that can be told once more after a start on a full disk, and a crash-looping service whose alert can close and reopen when the checks restart while it is briefly up. Open gap: heat reads the `x86_pkg_temp` sensor only, so a computer without it (likely any AMD one) shows Heat as "not available" and gets no heat alert. `k10temp` in `/sys/class/hwmon` is the likely source there.
- To tune after a week of real alerts: how long a quiet makes a returning alert new again (one hour now; replayed over this computer's earlyoom kills, all since 21 November: 35 notices in 24 days, at most 4 a day, against 24 with six hours).
- 2026-12-15: a check for crashes is added to step 6, in core, at the owner's request: programs that keep crashing, and a computer that went down without shutting down.
- A stand-in for senses' door must be checked against the real door: the first one answered a switched-off check as off when the real one still said on.
- 2026-12-15: steps 1 to 4 are merged and live on the owner's computer. Step 5 is built on the branch `senses-network` in senses, surface and pronis, merged in that order. GPU temperature is in after all: one question to a sleeping NVIDIA card wakes it for about 22 seconds, but the driver's own file says whether it sleeps without waking it, so only a card that is awake is asked. Mysterium's traffic could be taken out of network use, because the kernel counts each visitor's device as it happens. Cloudflare's speed test refuses 100 MB and Python's own name for itself, hence 50 MB and a plain name.
- 2026-12-15: step 6 is built on the branch `senses-desktop` in senses, senses-sources, surface and pronis, on top of step 5. Merge order: senses, pronis, senses-sources, surface, then the catalogue's new pin and description as a `fix:` commit. The table and the pin do not land together after all: an older core refuses a manifest with a table it does not know, so the core that knows it goes first, on the old pin. A day of learning was added for programs reachable from the network, since not everything a person uses runs at the first look.
- 2026-12-15: steps 5 and 6 are merged, and the catalogue points at the new addon. Left, each with its own go: the security snapshot (senses-sources#5 says what it needs from this engine first), the sorting model, a normal you set yourself, agents that act. To check on real use: alerts against "usual" after 14 days of history, and the limits after a week.
