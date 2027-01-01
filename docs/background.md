# Background jobs

## The idea in one paragraph

Everything this machine does on a schedule is listed in the **Background** panel: the jobs Pronis ships (the dream, the mail rating, the store dumps), the jobs systemd runs on timers of their own (git sync), and any job you added yourself, such as a command that deploys your website every day or a prompt a model answers every morning. Each row says when the job last ran, how that run ended and when it runs next, and has a Run now button. Nothing that runs on a schedule should be missing from this panel, and the panel points out a timer that is. The play button left of the panel's **?** plays a short narrated tour of it ([The tour](surface.md#the-tour)).

The **runs** button on the panel's heading opens the run ledger on top of the screen: every run a job, a talk or an agent made, with its time and cost ([run ledger](run-ledger.md)). Close, Escape or a click beside it puts it away.

## The runner's line

The top line is the runner: the timer (`pronis-scheduler.timer`) that passes over the job list every five minutes and starts each job whose turn has come. It shows when it last passed and when it passes next. When it reads "runner stopped", none of the jobs in the first list run; `systemctl --user start pronis-scheduler.timer` starts it again.

## The jobs the runner starts

The first list holds the jobs the runner starts, one row per job under a line of column names, which stays at the top of the panel while you scroll through the jobs. Each row has a switch (a job switched off is greyed), a dot under each gate it may wait for, "every" (at most once per, for example `1d`), "from" (not before this time of day; a job whose manifest also sets a `window`, such as `trim-model-log` and `clean-caches`, which start at 23:00 for 7 hours, is offered a turn only that long after it, past midnight if need be, and the window moves with the time you type), its last pass and a Run now button. A filled dot means the job waits for that gate (for example `afk`: you have stepped away from the keyboard); click a dot to turn it on or off, and point at a gate's name for what it asks (`mains` is the battery gate, `login` signed-in, `budget` soft-budget). A dash under "every" or "from" means none is set; click it to type one. A job that picks a model, takes a number (how many messages to read, how many days of model call text to keep) or works on a folder shows those on a line under its row. A job that deletes something for good (`trim-model-log`, which empties the old text of model calls, and `clean-caches`, which empties caches and old temporary files) is switched on or run by pressing twice: the first press says under the row what will go, and wears off after a few seconds. While a job runs, its last pass reads "running since" with a Stop button, which ends the run on a second click. When the panel is a little narrow, the last pass moves under the job's name and the columns stay; when it is too narrow for the columns, the gate names, "every" and "from" move under the job's name and each says its own name.

The list order is the order the runner offers jobs a turn when several are due; drag a job by its grip (⠿, left of its switch) to another place, and the other jobs slide aside to show where it lands. From the keyboard, Tab to a job's grip and press the up or down arrow key to move it one place, or hold Shift to send it to the top or the bottom. The grip and Run now stay faint until you point at the row. These settings are kept per machine and are not shared between machines. How the dream jobs work is on the Dreaming page.

## The map of the tests

The `test-map` job is for whoever changes Pronis's code. It runs Pronis's own tests once each and notes which files and folders every one of them uses. `python3 background/run_tests.py` then runs only the tests a change can affect and says how many it left out: for half of the past commits it was tried on, under a minute of tests instead of twenty ([how it works](coding-lane.md#running-the-tests-a-change-can-affect)).

No AI model is involved, so it uses no tokens and none of your Claude usage: it is a plain program that runs the tests, two at a time, and what it costs is processor time while you are away, at most one run an hour. After the first map, each run repeats only the tests that use something that changed, each about twice as slow as normal because it is being watched. It also keeps the map of any repository inside Pronis, such as `surface`, where you made a first one by hand ([how](coding-lane.md#running-the-tests-a-change-can-affect)).

It is off until you switch it on in the Background panel, because it runs the real tests while you are away and only helps on a computer where someone edits the code. The first time you run `run_tests.py` without a map, a notice says so, once. Switched on, it starts while you are away and the computer is on mains power, and begins no new tests after ten minutes; the ones under way finish first, at the lowest priority, usually within minutes, for the slowest at worst about half an hour, even if you come back. So the first map takes a few runs; after that it records only what changed. These are the same tests, run the same way, as the repository's gate: what they need of this computer (a home folder, a session) is the real one. It needs the program `strace`, which the notice names when it is missing. With several computers, each keeps its own map and its own switch: the map lives in the clone's git folder, so neither git nor a file sync of other folders carries it, and a computer without one runs every test. Switched off again, the map stays as it is: the command still works, and runs more tests as the code moves away from the map.

## Adding a job

**Add a job** on the runner's line opens a form. A job runs one of two things:

- **A command**: a shell command, run by `/bin/sh` in the folder you give (your home folder when empty), for example `./deploy.sh` in the folder of your website. What it prints goes to the scheduler's log (`journalctl --user -u pronis-scheduler`, or `-u pronis-job-<name>` for a Run now).
- **A prompt**: a task for a model, on the model you pick, working in the folder you give. It runs unattended, so it cannot ask you anything. It may only read files there unless you tick "may change files in its folder". On a model answered in one go (the `ctx-` tiers, such as `ctx-any-local`), it reads only the files your prompt names, which are handed to it whole. An agent model (Claude or omp) can look around the folder itself. The start of its answer appears as a notice in Activity, and the whole answer is kept in `~/.local/state/pronis/jobs/answers/<job>.md`. A run on a cloud model is recorded with the day's spending like any other model run; tick the `soft-budget` gate to have it wait while the day's budget is spent.

Give it a name (lowercase letters, digits and dashes), and set "from", "every" and the gates as for any other job. With no "every", the job runs on every pass of the runner, every five minutes. A job you added has a line showing what it runs, with its Edit and Remove buttons at the end of that line. It runs on this machine only.

The same can be done from a terminal, which is how an agent adds a job for you:

```sh
cd ~/.local/share/pronis/root/surface
.venv/bin/python -m surface.jobs add deploy-site --command ./deploy.sh --folder ~/Documents/GitHub/site --every 1d --from 13:00
.venv/bin/python -m surface.jobs add overdue --prompt "Read Focus point.md and list what is overdue." --model haiku --folder ~/Documents/vault --every 1d --gate afk
.venv/bin/python -m surface.jobs list
.venv/bin/python -m surface.jobs remove deploy-site
```

Only the cockpit itself can add or remove a job, not a coding agent or a model talking through the cockpit's connection, because a job runs whatever its author typed, every day, with nobody watching.

## Jobs on their own timers

The second list, "On their own timers", holds jobs systemd runs on a schedule of its own rather than the runner, git sync first among them. They wait for no gate and take no place in the order. Each row shows when its timer last fired, how the run ended ("last run failed (exit-code)" in red when it did not end well) and when it fires next; the hover names the command that shows its log. When a job starts failing, on its own timer or in the list above, the runner also sends one notice, "<job> is failing"; it says nothing more while the job keeps failing, and sends another only if the job fails again after a run that worked. Run now starts it at once, and Stop ends a run in progress.

Git sync has a switch and an **every** picker of its own. Keep it on unless you have a reason: it is how this machine receives every fix to Pronis. A commit made on this machine and not pushed yet is notified only once it has waited an hour, since whoever made it usually pushes it within minutes.

- The switch turns this machine's sync off or back on. While it is off, the row reads "off", the machine neither fetches updates nor pushes its memoryfield pages, and Run now still runs one pass by hand.
- The picker sets how often the timer fires, from every 5 minutes to once a day (15 minutes when untouched).

Both are this machine's settings and take effect at once. The installer leaves a sync switched off alone.

**Observe** writes the cockpit snapshot. On existing machines it stays in the runner list until you choose `pronis observe-timer` and reboot normally. New installations use the independent timer. With the matching Surface update, the row then moves here. **Run now** starts `pronis-observe.service` once, and **Stop** ends that run without changing the schedule. “Enabled” describes future starts; “active” means the timer is armed now. “Awaiting first verified publication” means a scheduled run has yet to confirm both snapshots. An off row explains why Run now is unavailable. A disabled job does nothing and raises no failure notice. For an incompatible job check the local job settings. Use `pronis status` to check the schedule even on an older panel.

The other timers have no switch here. A timer you added yourself is switched with `systemctl --user disable --now <name>.timer`. A regular job is better added with **Add a job**, which gives it the same switch, start time, period and gates as the jobs in the first list.

## Timers that are not in the list

"Not in this list" names every timer installed for you on this machine (its unit file is in `~/.config/systemd/user`) that no job in the panel shows, so a scheduled job cannot run unseen. The distribution's own timers are left out. **Add** puts one on the list under "On their own timers", with its systemd description; a timer you added this way also has a Remove button, which takes it off the list without touching the timer itself. When the panel reads "systemd did not answer", it can neither show the timers nor check them.

The same list shows every line of your crontab (`crontab -l`), with its schedule and command, because a cron job runs outside the panel just as an unlisted timer does. Its **Add** opens the Add a job form holding the command. Set when it runs, save it, then delete the line with `crontab -e`, or the command runs twice. When the panel reads "your crontab could not be read", it cannot check it.

## Settings

| Setting | Where |
| --- | --- |
| A shipped job's switch, gates, from, every, model, order | Background panel, written to `~/.config/pronis/jobs.local.toml` |
| A job you added | Background panel's Add a job or `python -m surface.jobs`, written to `~/.config/pronis/jobs.local.toml` as `command` or `prompt`, with `workdir`, `model` and `edits` |
| A timer you added | Background panel's Add under "Not in this list", written as `timer` |
| Pronis's own timers | `background/jobs.toml` |

## Technical details

**Where they are kept.** Your settings are in `~/.config/pronis/jobs.local.toml`, and the record of what ran and when is in `~/.local/state/pronis/jobs/`. Neither is part of the code, so an update, a fresh copy of the code or a cleaned folder leaves them alone. Earlier releases kept both in the code's `background/` folder. Run setup says that they will move, and the next background run moves them; until then they are read and written where they were. Links to the new files stay in `background/`, so a computer put back on an earlier release keeps its switches and history. The move waits while a job you started by hand is running or the cockpit has not restarted since the update; a wait longer than a day shows in the Activity panel, with the reason.

**The jobs the runner starts.** These settings are kept in `~/.config/pronis/jobs.local.toml`. When an update renames a job, the runner moves this box's settings to the new name before it starts any job; if it cannot move them all, it starts nothing and its log says which job to rename by hand.

**Jobs on their own timers.** Git sync's switch and picker are kept in `~/.config/pronis/jobs.local.toml` and take effect at once as a systemd drop-in beside the timer (`~/.config/systemd/user/pronis-git-sync.timer.d/50-hai-panel.conf`).

**Timers that are not in the list.** Every timer Pronis itself installs (`machine/boot/units/*.timer`) must have an entry in `background/jobs.toml`; a test fails when one does not.
