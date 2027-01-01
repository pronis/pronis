# Desktop senses

Pronis watches the computer it runs on: whether the disk is filling up, whether memory is running out, whether the processor is too hot, whether the network and the internet connection are good, whether programs keep crashing, and whether Pronis's own services are working. When something needs you, it sends a notification and keeps an alert open in the **Desktop senses** panel until the problem is gone. This page explains that panel. Plain code does all the measuring and deciding; no AI model takes part, so it works with every model switched off.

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

You are notified when an alert opens and when it turns critical. After that you are reminded at most every 6 hours, and once a day for the disk, the internet speed and a service that logs errors or holds too much memory. An alert that comes back within an hour of ending is treated as the same one and waits for that reminder; after a longer quiet you are notified again. An alert whose figure this computer stops giving, such as the Wi-Fi signal once the cable is in, ends after 5 minutes without it. While a check gets no answer at all, its alert stays. An alert that is over closes by itself without a notification, and moves to the folded list at the bottom, which keeps the last 7 days.

## When a Claude Code tab is the cause

Coding agents run tests and builds, which can fill the memory or keep the processor busy. When memory or heat has an open alert, Pronis measures each Claude Code tab of the Terminal panel and names the one that uses the most, in the alert and in its notification. A tab is named only from 1 GB of memory, or one processor core kept busy. Files the computer merely keeps at hand for a tab are not counted, because it gives that memory back by itself.

Press **Tell**, or double-click the notification, and that tab opens with a short message typed in. It says what the problem is and how much the tab uses, and asks the agent to pause or reduce its test runs. Nothing is sent until you press Enter. If the alert is over, the tab is closed, a question is open in it or its box already holds text of yours, nothing is typed and the reason is shown.

Pronis can also send that message by itself. The switch **When critical, message the Claude Code tab at fault by itself** is under Memory and under Heat in Watching, and it is off until you turn it on. It sends only while the alert is critical and neither snoozed nor marked as expected, to each tab at most once every half hour, and never over a question or text of yours. Each time, a notification says which tab was asked. The text is always the same apart from the figure, so nothing a program calls itself can end up in the message.

## The state of the computer

Under the alerts there is one row per check, with its main figure, the last 24 hours as a small line, and its state. Click a row to see every figure that check reads; services with nothing to report are only counted.

| Check | What it reads | Warning | Critical |
| --- | --- | --- | --- |
| Disk space | free space on each disk, how soon it is full at the current rate, the drive's temperature | 10% free for 10 minutes | 5% free or full within 3 days, for 10 minutes; 10 GB free at once |
| Memory | RAM and swap left, how long programs stood still waiting for memory, programs closed to free memory | 15% of RAM left with swap nearly full too, for a minute | programs stood still for 10% of a minute, or a program was closed |
| Heat | the processor's temperature and load | 90 °C for 2 minutes | 95 °C for 2 minutes |
| Graphics | how busy the Intel and NVIDIA graphics chips are, and the NVIDIA card's temperature and memory | 87 °C for 2 minutes | 93 °C for 2 minutes |
| Network quality | delay and lost packets to your router and to the internet, the share of packets sent again, the cable's speed or the Wi-Fi signal | 3% lost for 11 minutes; or for 5 minutes: 3 times the usual delay (from 40 ms to the internet, 20 ms to the router), 150 ms to the internet, half the usual cable speed or 25% Wi-Fi signal | no connection for 2 minutes |
| Internet speed, off until you switch it on | a download and an upload once a day | half the usual speed, in two tests in a row | none |
| Network use | what this computer receives and sends, which programs send the most, and what the connection carried today | sending at twice the usual rate for 15 minutes, sooner the faster it goes, or receiving at twice the usual for half an hour; the day's total once you set a limit in GB | none |
| Background services | the services Pronis runs on: stopped or restarting, the errors they log, and the memory each holds from 1 GB up (RAM and swap; the ones that run a model or a background job are left out) | down for 1 minute, 100 errors in an hour, or 3 GB held for 10 minutes | down for 10 minutes, or 5 GB held for 10 minutes |
| Crashes | installed programs that crashed in the last 24 hours, and whether the computer went down without shutting down before its last start | the same program 3 times, or the computer once | none |
| Web door: the site's figures only while the browser site is switched on; friends' problem reports always | whether the site's web server and sign-in service run, the days left on its certificate, whether the domain points at this connection, how many requests were turned away and how many scanner probes came in the last hour, and how many people signed in today and how many failed | certificate under 14 days; turned away, or probes, 10 times the usual for 10 minutes; 100 "too many requests" answers to one address in 10 minutes; 5 failed sign-ins in a day | certificate under 3 days; the domain pointing somewhere else for 10 minutes |

A large disk does not warn on its percentage alone: 10% of a 4 TB disk is still plenty, so the percentage counts only while the free space is small too. In the same way, the 10 GB line counts only when less than 10% is free, so a small partition is not critical just for being small, and a partition under 20 GB gets no estimate of when it is full.

The disk has to stay under its line for 10 minutes because a program can write a large temporary file and remove it again. A program that crashes once or twice is listed and raises no alert; move the limit to 1 in Watching to be told at the first crash, and then at most once a day for each program. Programs in your own folders or in a container are only counted, because software being developed crashes all day. A computer that went down without shutting down is told at its next start, with the time it happened, and the alert ends a day after that start, or earlier when you restart it the normal way. The crashes are read from what systemd-coredump records, so on a computer without it the row says it has no figures.

An NVIDIA card that is asleep is left asleep: the row then shows 0% busy, and opening it shows that the card is not awake. An AMD graphics chip is not read yet.

The grey band behind a line is what is usual on this computer at this hour, with working days and weekends kept apart. It appears once a full day has passed after the first whole hour recorded, a day's worth of hours (24) has been recorded (or something has been recorded on five days, for a check like Internet speed that measures once a day), and that hour has been seen. It is worked out again at every reading from the last 8 weeks, so it keeps refining; until three days of the same kind are in, it is that hour on any day. The dashed line is where the check warns. A gap means the computer was off or asleep, or, for the network, that it was on another one. A figure your computer cannot give reads "not available"; it is never guessed.

## The network

**Network quality** tells you where a fault is. Once a minute it sends ten small packets to your router and ten to one address on the internet, and the figures are the middle of the last 10 minutes. When your router answers well and the internet does not, the fault is past your home; when the router answers badly too, look at your own cable or Wi-Fi first. An alert says which of the two it is. A network that drops these packets and carries everything else is not reported as down: the check then tries to open a connection before it says so. Lost packets have to outlast those 10 minutes, so a single bad minute is told to nobody.

What is usual is learned on the network this computer is on most days. On another one, such as your phone's hotspot or the office, the figures are shown, but they are not kept and nothing is compared, so the line has a gap there. A network is recognised by its router, so cable and Wi-Fi at home are the same one. At home with a VPN counts as another network than home without it: the one you use for longer is the usual one. It takes at least 3 days to learn which network that is, and a computer that is on two networks equally often has none; until one leads, the figures are kept and nothing is compared.

**Internet speed** is the only check that uses much data, so it is off until you switch it on in Watching. Once a day, from 5 in the morning or as soon as the computer is on after that, it downloads at most 50 MB and uploads at most 25 MB. A slow result is measured once more an hour later, and you are told only when both were slow in the same direction. A test that fails is tried again an hour later, and at most three run in a day. Until five results are in, it may run three times a day, an hour apart, and a result is compared with the usual only once the results kept reach back a full day. It runs only on your usual network, so it does not use up a phone's data. In the days before that network is known, it runs on any network that NetworkManager does not take for a metered one, and the speed is shown without being compared or told. An Android phone's hotspot says that it is metered; an iPhone's is not recognised, so leave the check off until those days have passed if you use one. Without NetworkManager the first test comes after those 3 days. One case is not recognised: a VPN that removes your own network's route hides which network it runs on. What your other programs moved at the same moment is counted in, so a busy line does not read as a slow one.

**Network use** watches two things. The first is the rate: how many Mbit/s this computer receives and sends at the moment, compared with what is usual on your computer at that hour, weekdays and weekends apart. It warns once sending has stayed at twice the usual for up to 15 minutes, or receiving for half an hour. Receiving has to be above 20 Mbit/s as well, because twice very little is still very little. Sending has to be above what your own computer passes only one minute in a hundred, so that one that often sends a lot does not warn you every day, and never warns under 1.5 Mbit/s. That figure comes from the last two weeks, and is 1.5 Mbit/s until a day's worth is in. The faster the computer sends, the sooner the warning comes, since a program that copies your files away does it as fast as it can: after 15 minutes at the rate it warns at, which Watching shows, 7.5 minutes at twice that rate, and at the next look, within a minute or so, from about 15 times. The warning tells you about a copy and does not stop it, and one kept slower than that rate is not noticed. Sending a large file yourself can cause the warning too. The alert about sending names the program that sent most of it, when one sent at least half, and the row's details list up to three programs that send the most at the moment. A program is named by its service, or by its file name when it is installed on the system; the others count together as "programs in your own folders". Only the programs of your own account can be told apart, and a video call or a browser can send in a way (UDP) that is not counted per program, so the list can be shorter than the total. A service that passes on what others ask of it, such as `pronis-context` for the AI models, is the one named, not the program that asked. Watching says what that line comes to at the current hour, in GB an hour and in Mbit/s. Before that, nothing is said about what is usual and it cannot alert on the rate; Watching then says it is not known yet, and the least it will warn at. If you know better what is usual for you, type it in the "usual" field beside the warning, in Mbit/s: from then on that figure is used at every hour, including one not yet learned, and learning never moves it, and the band in Now shows it too. Empty the field to have it learned again. The second is a daily limit in GB on what the line carried today: what this computer received and sent, what a Mysterium node passed on for other people (counted twice, because it travels once in each direction), and what a model box finished downloading. No limit fits every data plan, so it is off until you type one in Watching, and clearing the field switches it off again. A model box plugged in here, such as a Tiiny, downloads over its own Wi-Fi, which this computer cannot measure, so its finished downloads are counted instead: every 10 minutes Pronis asks the box what it has installed, and each model that was not there before adds its size to the day's total and to its own line, "Downloaded by a model box". What the box holds when it is first seen is not counted, nor a download still in progress, the box's own system updates, or a model updated under the same name; a download that finished while the box was unplugged, or while Pronis's model service was not answering, is counted once the box answers again, on that day. A model is taken as deleted once it has been missing for an hour, so one deleted and downloaded again within the hour is not counted. If this computer runs a Mysterium node, what the node passes on for other people is taken out of both figures and shown as a figure of its own. Its details also give how much this computer has received and sent today and since the first of the month, what the node passed on, and what a model box downloaded, so you can compare them with the data your subscription includes. Beside each total of the day is a bar for each of the last 31 days; point at a bar for its day and amount, and a day with no bar is one the computer was off, Pronis was not running, or nothing moved. A day the computer was switched off within its first hour may have no bar either. The totals start again at zero on the first of each month and count only while Pronis is running.

The address on the internet and the speed test both belong to Cloudflare, which therefore sees your internet address, as any website does. Nothing else is sent. "Technical details" below says how to use another one.

## The web door

When the browser site is switched on (`~/.config/pronis/web.json` says `"on": true`, see [Open your assistant in a browser](how-to/web-access.md)), **Web door** watches it as part of this computer. While the site is off the row says so and none of the site's figures are read or alerted.

The row shows whether the web server and the sign-in service run, how many days the certificate has left, whether the domain's address record is the address your internet connection has now, how many requests the site turned away in the last hour (split into other country, blocklist and too many requests), how many scanner probes it answered "not found" in the last hour (requests for paths only a scanner asks for, such as `/.env` or `/wp-admin`, counted apart because every public address gets them daily), and how many people signed in today and how many failed. Each sign-in attempt that names a Google address also gets its own line in Activity, with the address (see [Notifications](notifications.md#web-sign-ins)). It alerts when the certificate has 14 days left (critical at 3: Caddy renews it by itself, so this means renewal is failing), when the domain points somewhere else for 10 minutes (your connection's address changed and the record was not updated), when the site turns away 10 times the usual for 10 minutes (not under 20 an hour), when scanner probes run at 10 times the usual for 10 minutes (not under 200 an hour, so one routine scan stays quiet), when 5 sign-ins fail in a day, and when one address is answered "too many requests" 100 times in 10 minutes. A stopped web server or sign-in service is alerted by **Background services**, like every other Pronis service. While no usual is learned for the hour (the first day, or an hour the computer was never on), both spike alerts count against 20 an hour. Each limit can be moved in Watching.

Only counts are kept. No visitor's address or email appears in a figure, an alert or the history; the one exception is the Activity line for each Google sign-in, which names the address that tried (see [Notifications](notifications.md)). The domain's address is looked up with the normal DNS, and your current address is asked from Cloudflare, the same outside party as the network checks.

The same check tells you when a friend sends a chat as a problem report, whether the site is on or off, since reports also come from the desktop and phone apps: one Activity line, "Feedback from a friend", naming no one. It reads context's report store (`~/.local/share/pronis/context/guest-reviews.sqlite3`, or `PRONIS_GUEST_REVIEWS`) without writing to it. Reports already there the first time the check runs are not told, unless the store did not exist yet then. At most 6 an hour pop up; the rest are quiet rows, and the count starts again when senses restarts (`"report_popups_per_hour"` under `web` in `checks` in `~/.config/pronis/senses.json`).

## Checks of your own

You can have Pronis watch something only your computer has: a service, a Docker container, a web address, or any figure a program can print. These checks are written by hand in `~/.config/pronis/senses.json`, in a list named `own`. They show up within a minute of saving the file, and then have a row, limits and a switch like the others. The panel cannot add one or change what it runs, since whoever could do that could run any program as you.

Each entry needs an `id` (small letters, digits and dashes), a `title` and a `kind`:

| `kind` | What else it needs | What it watches |
| --- | --- | --- |
| `unit` | `unit`, and `"system": true` for a service of the whole computer and not of your account | the service is running |
| `container` | `container`, its name | the container is running, and healthy where it says so |
| `http` | `url` | the address answers without an error, and how fast |
| `command` | `command`, `metrics` and usually `rules` | the figures the program prints |

The first three alert once the thing has been down for 2 minutes; `hold_s` changes that time, in seconds, and `"level": "warn"` makes the alert a warning instead of critical. Every entry can have `about`, a line of explanation, `interval_s`, how often it is read (60 seconds unless you say otherwise), and `timeout_s`, how long an answer may take (20 seconds, at most 60).

This example watches a web page and a Mysterium node. Replace `/path/to/pronis` with the folder Pronis is in.

```json
{
  "own": [
    {
      "id": "my-page",
      "title": "My web page",
      "kind": "http",
      "url": "https://example.org"
    },
    {
      "id": "mysterium",
      "title": "Mysterium node",
      "about": "Whether the node runs, and the quality score the network gives it.",
      "kind": "command",
      "command": [
        "/path/to/pronis/engine/.venv/bin/python",
        "/path/to/pronis/background/myst.py",
        "--json"
      ],
      "interval_s": 300,
      "timeout_s": 60,
      "metrics": {
        "quality": { "label": "Quality", "unit": "of 3" },
        "online_pct": { "label": "Online", "unit": "%" },
        "running": { "label": "Running", "unit": "yes/no", "keep": false },
        "monitoring": {
          "label": "Passes the network's test",
          "unit": "yes/no",
          "keep": false
        },
        "drop": {
          "label": "Quality below its usual",
          "drop_of": "quality",
          "days": 7,
          "keep": false
        }
      },
      "rules": [
        {
          "metric": "running",
          "title": "The Mysterium node stopped",
          "text": "Its container is not running",
          "critical": 0,
          "below": true,
          "hold_s": 300
        },
        {
          "metric": "monitoring",
          "title": "The Mysterium node fails the network's test",
          "text": "Visitors may not reach it",
          "warn": 0,
          "below": true,
          "hold_s": 1800
        },
        {
          "metric": "quality",
          "title": "The Mysterium node's quality is low",
          "text": "Its quality score is {quality:.2f} of 3",
          "warn": 1.8,
          "critical": 0.5,
          "below": true,
          "margin": 0.1,
          "hold_s": 900
        },
        {
          "metric": "drop",
          "title": "The Mysterium node's quality fell",
          "text": "Its quality score is {quality:.2f}, which is {drop:.2f} under its usual",
          "warn": 0.3,
          "margin": 0.1,
          "hold_s": 900
        }
      ]
    }
  ]
}
```

A command is a list: the program, then each argument. It never goes through a shell, so `|`, `*` and `$` mean nothing in it. It prints one JSON object, such as `{"quality": 2.3, "running": true}`, and only the figures named under `metrics` are read. `"unit": "yes/no"` marks something that is so or not so. `"keep": false` leaves a figure out of the history. `drop_of` makes a figure out of another one: how far that one is under the middle of its last `days` (4 or more), once 3 days are known.

A rule alerts when its figure reaches `warn` or `critical`: at that number or more, or with `"below": true`, at that number or less. Each figure has one rule, with both numbers in it if you want both. `hold_s` is how long that has to last. `margin` is how far back the figure has to go before the alert ends. `{quality:.2f}` in a text is replaced by the figure, with two decimals.

An entry with a mistake in it stays in the panel as "not available" with the reason, and the other checks go on.

## Making space

**Make space** measures your home folder and the system places known to grow, and lists what takes 1 GB or more, largest first, with what it holds. The folders of your home folder each have their own row, and so do those inside `Documents`, `.cache`, `.config` and `.local`; a folder deeper than that counts in the one it is in, and folders under 1 GB count together in the row of the folder around them. A single large file has no row: it counts in the folder it is in. Each Steam game and each working copy of code has its own row, and a working copy says whether all its work is committed and pushed. A copy that is a repository of its own is asked about all its branches and stashes, since deleting it would lose them. That check does not see files git ignores, such as a key, nor a commit that no branch holds, and it has 15 seconds for all the copies together: a copy it did not get to says git cannot tell. Nothing is counted twice: a folder's size leaves out the folders inside it that have their own row. The one exception is Docker set up to run without root, whose images also count in its own folder. From the second day you use it, a folder that gained or lost 0.1 GB or more since the oldest list of the last week says so under what it holds, with that day. A program can also hold a deleted file open, which takes space that no folder shows; it is listed under the program's name, and the space comes back when the program closes the file. It can take two minutes on a full disk, and it only runs when you ask. It stops after two minutes and names the folders it did not get to; a very large folder is the likeliest cause, so look at those too. The system places, such as `/tmp` and `/var/log`, are measured at the same time as your home folder, so a home folder too large to measure in time does not hide them. Only the disk your home folder is on is measured; a listed place on another disk is named under the list and not counted.

A **Clean** button appears only where the files are a cache that its own program can clean: Python packages (uv), Node packages (npm), Docker images no container uses, and what Docker kept from building images that no build uses now. The first press says what will be removed, the second press does it, and the button goes back to Clean after a few seconds if you do nothing. The packages are downloaded again when something needs them. A Docker image you built yourself is not: it has to be built again, and the next build of an image takes longer once its build cache is cleaned. The list is then measured again. Nothing is ever cleaned without those two presses. Folders that can hold work or files you chose to keep, such as working copies of code and AI models, are listed without a button. **Sort it out with Claude** opens an agent tab with the list typed in, unsent.

## Watching

Each check has a switch and the limits it warns at. A change counts as soon as you leave the field, and **Reset** puts a limit back to the value it ships with. A limit you move to warn sooner counts by itself: the conditions above about large and small disks, and the one about swap for memory, no longer apply to it. One rule always stays: a partition under 20 GB gets no estimate of the days until it is full. Limits are shared by all your disks, so on a computer with a small partition of its own, such as `/boot`, move the percentage and not the GB: a limit of 100 GB would alert about that partition for good. A limit that makes no sense, such as a warning that would come after the critical line, is refused with the reason under that check. Switching a check off closes its alerts and stops its reading.

The Desktop senses addon, which the Marketplace switches on, adds rows of its own. Three checks alert you once when something new starts by itself, can be reached from the network or can run in your Downloads folder. Three watchers alert nobody and decide what your assistant is told: desktop notifications, with a switch for each app, and window switches and file changes, both off at first. The addon's card in the Marketplace explains them.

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

**What is stored, on this computer only.** `~/.local/state/pronis/senses/health.db` holds one line a minute for 14 days and one an hour for a year, the alerts, and the latest word on each check. Checks of your own are in it as you wrote them, so only your user account can read the file. `speed.json`, beside it, holds when today's speed tests ran. `~/.config/pronis/senses.json` holds your switches, your limits and the checks of your own. `networks.json`, beside the history, holds on which days of the last 28 this computer was on which network, by its router's hardware address.

**Checks from addons.** An addon that is on can bring checks, named in the `[senses]` table of its `addon.toml`. `pronis-senses-machine` gets them from `~/.config/pronis/senses-addons.env`, which Pronis writes itself. One that cannot be loaded stays in the panel as "not available" with the reason.

**Addresses the network checks use.** Set `PRONIS_SENSES_OUTSIDE` to another address to ping (`1.1.1.1` unless you change it) and `PRONIS_SENSES_SPEED_SERVER` to another server for the speed test (`https://speed.cloudflare.com`; it has to offer the same `/__down` and `/__up` pages), both in the environment of `pronis-senses-machine`, then restart it. The pings come to about 5 MB a day, half of it to the internet.

**Notifications** go through `machine/notify.py` with the key `health:<alert>`. **The space list** is `machine/system/space.py --json`, which also runs from a terminal. It keeps each scan's folder sizes for 30 scan days in `~/.local/state/pronis/space.json`.

**The tab at fault** is found by the cockpit's gateway, not by senses: each tab runs in a systemd scope of its own, whose memory and processor time the kernel counts. With the switch on, the gateway looks at the alerts every 30 seconds, and keeps when it last messaged each tab in `~/.local/state/pronis/health-told.json`.

**Events.** The snapshot behind the line above the table is written by `background/observe.py`.
