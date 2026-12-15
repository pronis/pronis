# Desktop senses

Pronis watches the computer it runs on: whether the disk is filling up, whether memory is running out, whether the processor is too hot, and whether Pronis's own services are working. When something needs you, it sends a notification and keeps an alert open in the **Desktop senses** panel until the problem is gone. This page explains that panel. Plain code does all the measuring and deciding; no AI model takes part, so it works with every model switched off.

The panel has three tabs. **Now** shows the alerts and the state of the computer, **Watching** is where you change what is watched, and **Events** lists what was noticed on your desktop. If none of your cockpit pages has the panel, add it with the cockpit's edit mode, or open it over the page you are on with **Jump**.

## Alerts

An open alert is a box at the top of Now. It says what is wrong, whether it is a warning or critical, and how long ago it started. The number in the panel's heading counts the open alerts and turns red when one is critical.

Each alert has these buttons:

- **Ask Claude** opens a new agent tab in the Terminal panel with the alert typed into its box. Nothing is sent until you press Enter, so you can read and change it first.
- **Tell** followed by a tab's name, on a memory or heat alert, opens the Claude Code tab that is the likely cause (see below).
- **Make space**, on a disk alert, lists what takes the space (see below).
- **Snooze 1 day** stops the notifications about this alert until the same time tomorrow.
- **Expected** says that this is normal on your computer, and stops the notifications until you press **Undo**.

A snoozed or expected warning still notifies you if it turns critical. If you press either button on an alert that is already critical, it stays silent. The alert itself stays in the panel, dimmed, until the problem is gone.

You are notified when an alert opens and when it turns critical. After that you are reminded at most every 6 hours, and once a day for the disk and for a service that logs errors. An alert that comes back within an hour of ending is treated as the same one and waits for that reminder; after a longer quiet you are notified again. An alert that is over closes by itself without a notification, and moves to the folded list at the bottom, which keeps the last 7 days.

## When a Claude Code tab is the cause

Coding agents run tests and builds, which can fill the memory or keep the processor busy. When memory or heat has an open alert, Pronis measures each Claude Code tab of the Terminal panel and names the one that uses the most, in the alert and in its notification. A tab is named only from 1 GB of memory, or one processor core kept busy. Files the computer merely keeps at hand for a tab are not counted, because it gives that memory back by itself.

Press **Tell**, or double-click the notification, and that tab opens with a short message typed in. It says what the problem is and how much the tab uses, and asks the agent to pause or reduce its test runs. Nothing is sent until you press Enter. If the alert is over, the tab is closed, a question is open in it or its box already holds text of yours, nothing is typed and the reason is shown.

Pronis can also send that message by itself. The switch **When critical, message the Claude Code tab at fault by itself** is under Memory and under Heat in Watching, and it is off until you turn it on. It sends only while the alert is critical and neither snoozed nor marked as expected, to each tab at most once every half hour, and never over a question or text of yours. Each time, a notification says which tab was asked. The text is always the same apart from the figure, so nothing a program calls itself can end up in the message.

## The state of the computer

Under the alerts there is one row per check, with its main figure, the last 24 hours as a small line, and its state. Click a row to see every figure that check reads; services with nothing to report are only counted.

| Check | What it reads | Warning | Critical |
| --- | --- | --- | --- |
| Disk space | free space on each disk, how soon it is full at the current rate, the drive's temperature | 10% free | 5% or 10 GB free, or full within 3 days |
| Memory | RAM and swap left, how long programs stood still waiting for memory, programs closed to free memory | 15% of RAM left with swap nearly full too, for a minute | programs stood still for 10% of a minute, or a program was closed |
| Heat | the processor's temperature and load | 90 °C for 2 minutes | 95 °C for 2 minutes |
| Background services | the services Pronis runs on: stopped or restarting, and the errors they log | down for 1 minute, or 100 errors in an hour | down for 10 minutes |

A large disk does not warn on its percentage alone: 10% of a 4 TB disk is still plenty, so the percentage counts only while the free space is small too. In the same way, the 10 GB line counts only when less than 10% is free, so a small partition is not critical just for being small, and a partition under 20 GB gets no estimate of when it is full.

The grey band behind a line is what is usual on this computer at this hour, with working days and weekends kept apart. It appears after 14 days; until then, hovering over the line says how many days have been learned. The dashed line is where the check warns. A gap means the computer was off or asleep. A figure your computer cannot give reads "not available"; it is never guessed.

## Making space

**Make space** measures your home folder and the system places known to grow, and lists what takes 1 GB or more, largest first, with what it holds. The folders of your home folder each have their own row, and so do those inside `Documents`, `.cache`, `.config` and `.local`; a folder deeper than that counts in the one it is in, and folders under 1 GB count together in the row of the folder around them. A single large file has no row: it counts in the folder it is in. Each Steam game and each working copy of code has its own row, and a working copy says whether all its work is committed and pushed. A copy that is a repository of its own is asked about all its branches and stashes, since deleting it would lose them. That check does not see files git ignores, such as a key, nor a commit that no branch holds, and it has 15 seconds for all the copies together: a copy it did not get to says git cannot tell. Nothing is counted twice: a folder's size leaves out the folders inside it that have their own row. The one exception is Docker set up to run without root, whose images also count in its own folder. From the second day you use it, a folder that gained or lost 0.1 GB or more since the oldest list of the last week says so under what it holds, with that day. A program can also hold a deleted file open, which takes space that no folder shows; it is listed under the program's name, and the space comes back when the program closes the file. It can take two minutes on a full disk, and it only runs when you ask. It stops after two minutes and names the folders it did not get to; a very large folder is the likeliest cause, so look at those too. Only the disk your home folder is on is measured; a listed place on another disk is named under the list and not counted.

A **Clean** button appears only where the files are a cache that its own program can clean: Python packages (uv), Node packages (npm) and Docker images no container uses. The first press says what will be removed, the second press does it, and the button goes back to Clean after a few seconds if you do nothing. The packages are downloaded again when something needs them. A Docker image you built yourself is not: it has to be built again. The list is then measured again. Nothing is ever cleaned without those two presses. Folders that can hold work or files you chose to keep, such as working copies of code and AI models, are listed without a button. **Sort it out with Claude** opens an agent tab with the list typed in, unsent.

## Watching

Each check has a switch and the limits it warns at. A change counts as soon as you leave the field, and **Reset** puts a limit back to the value it ships with. A limit you move to warn sooner counts by itself: the conditions above about large and small disks, and the one about swap for memory, no longer apply to it. One rule always stays: a partition under 20 GB gets no estimate of the days until it is full. Limits are shared by all your disks, so on a computer with a small partition of its own, such as `/boot`, move the percentage and not the GB: a limit of 100 GB would alert about that partition for good. A limit that makes no sense, such as a warning that would come after the critical line, is refused with the reason under that check. Switching a check off closes its alerts and stops its reading.

## Events

What was noticed on your desktop (a notification, a window, a changed file) and what the engine decided about it. These events come from the Desktop senses addon, which the Marketplace switches on; with it off, the tab stays empty. The table has one row per distinct thing the lane decided, most recently updated first, up to 50. The table fills as decisions arrive and starts empty after a reboot. The number on the tab is the rows shown.

- **What** is the app the event came from (the notifying app, or the focused window's app), or the source when the event names no app.
- **kind** is the event's kind.
- **score** is its urgency to two decimals.
- **decision** is what the lane did.
- **last** is the time it last happened.

The notification's text and the message itself never reach this table, only the app's name, the source, the kind and the decision.

A repeat of the same source, app, kind and decision is folded into its row rather than added below it: the row moves back to the top with the latest score, and the decision reads "acknowledge ×24" once it has happened 24 times. A repeat that the lane's change gate answered without scoring (an unchanged reading from the same source) gets no decision and no row. Hovering a row shows the source, the lane's reason (the score against the bands that decided it) and how many times it happened.

The decision colours the row: escalate in red, react in amber, acknowledge in the accent colour and drop dimmed. Drops are hidden, since they are most of the feed and ask nothing of you. The button above the table reads "N dropped" and shows them, and reads "hide drops" while they are shown; it is absent while nothing has been dropped.

Above the table, a dim line counts the whole queue from the system snapshot: "N events in, all handled" or "N events in, M waiting", then the events per source, per kind and per trust (the taint the lane assigned), for example "12 events in, 2 waiting · source desktop 8, vault 4 · kind window 8, note 4 · trust trusted 12". The payloads are never opened. The line is left out until the box has taken a snapshot, or while nothing has been noticed.

## When the panel shows no figures

A line under the tabs says why:

- "Desktop senses does not answer": the service `pronis-senses` is stopped.
- "The checks are not running": the service `pronis-senses-machine` is stopped, and the figures are from the time shown.
- "older than this panel": the service still runs the version from before the last update; restart `pronis-senses` and `pronis-senses-machine`.
- "Your settings file cannot be read": `senses.json` was damaged, most likely by an edit by hand. The last good settings stay in force until it is repaired.

## Technical details

**Where it runs.** `pronis-senses-machine` reads the checks and raises the alerts; `pronis-senses` (port 18702) answers the panel at `/v1/senses/health`. Only the `surface` token is let in (on a computer set up before each program had its own token, the shared one), and the cockpit passes on a change only from its own page. An agent in a terminal tab holds that token too, so this keeps other programs out, not a determined agent.

**What is stored, on this computer only.** `~/.local/state/pronis/senses/health.db` holds one line a minute for 14 days and one an hour for a year, figures only. `~/.config/pronis/senses.json` holds your switches and limits.

**Notifications** go through `machine/notify.py` with the key `health:<alert>`. **The space list** is `machine/system/space.py --json`, which also runs from a terminal. It keeps each scan's folder sizes for 30 scan days in `~/.local/state/pronis/space.json`.

**The tab at fault** is found by the cockpit's gateway, not by senses: each tab runs in a systemd scope of its own, whose memory and processor time the kernel counts. With the switch on, the gateway looks at the alerts every 30 seconds, and keeps when it last messaged each tab in `~/.local/state/pronis/health-told.json`.

**Events.** The snapshot behind the line above the table is written by `background/observe.py`.
