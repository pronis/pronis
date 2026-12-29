# Dreaming

While the owner is away from the machine, Pronis can do quiet work on its own: write him a short briefing, look back at what went wrong, and pick out what his working sessions taught that is worth remembering. This is called dreaming. It never changes anything he relies on: everything it produces is either a note for him to read or a proposal waiting for his decision.

## The idea in one paragraph

A machine that only learns while someone watches it learns slowly, and a machine that learns unsupervised learns its own mistakes. Dreaming sits between the two. It runs only when the owner is not using the machine and only inside a daily budget. It may not promote its own conclusions into anything that steers later behaviour. What it finds about itself comes back as a question; what it finds in his sessions comes back as a draft for him to check. The owner decides what the machine believes.

## Two jobs

Dreaming is an addon, off by default: switch it on with its card in the [Marketplace](marketplace.md), which also installs anneal, the store the second job works on. It is two background jobs, then listed with the others in the Background panel of the cockpit, each with its own switch, off until you turn it on there or in the details of the Dreaming card.

- **dream-tick** does the dreaming itself: the briefing, the reflection and the harvest described below.
- **dream-wrap** consolidates the machine's episodic memory (anneal) once an hour, one day of episodes at a time and up to seven days a run, whether or not the owner is present.

Both are driven by the same runner, which a systemd timer wakes every five minutes. Neither job has its own loop. Other background jobs, such as `inbox-drafts` (which writes reply drafts for the waiting Inbox conversations, see `docs/inbox.md`), are listed in the same panel and manifest and run on the same terms.

The panel opens with a **General** block: **away for (min)** (how long the owner must have been idle before a job that names the `afk` gate runs) **coding sessions at most** (a gated job waits while more coding sessions are at work), **memory to spare (GB)**, **load per core at most** and **notice after held (days)** (every job, even one that names no gate, waits until the machine has free the memory the job itself used at its peak over its last ten runs (forgetting runs older than 30 days) plus this margin, 2 GB by default; a job that names a gate also waits for a 5-minute load average per processor core no higher than this, so a heavy job starts only once the machine has room for it; a job held this many days without running gets one notice in Activity). They hold every job, not only dreaming. The **Dreaming** block sits directly above the first dream job and holds the numbers only dream-tick and dream-wrap use: **spec search every** and **wrap timeout (s)**.

Each job is one line that wraps when the panel is narrow, each setting staying beside its label. In order: the **up and down arrows**, the switch and the job's name, the gates (hover one to read what it asks, click it to wait for it or to drop it), **from** (a local time of day, such as `17:00`; before it the job is skipped as `start`; an empty box shows the placeholder "any time"), **every** (the least time between two runs, such as `30m`, `12h` or `7d`; empty shows "no floor"), **model** on a job that calls one (a job that calls none shows nothing there), the runner's last pass, **Run now** and, while it runs, its Stop. A switched-off job has its name dimmed and struck through. Pointing at a job's name shows what the job does.

A job that works on a folder of yours (`meeting-inbox`, which takes the recordings dropped in a meetings folder) has a **folder** box on that line: the full path of that folder on this machine, such as `~/Documents/meetings`. It is saved for this machine only, so another box sharing the folder through sync does not take the same files; an empty box means the job does nothing here. A path that is not a folder on this machine is refused, and the refusal shows under the panel's title.

A job that reads a number of items (`morning-brief`, the job of the "Morning brief, mail" addon, which rates the newest unread messages of each inbox for the Morning page) has a **reads** box on that line: how many it reads per inbox on this machine, from 1 to 2000, saved like the folder. Empty is the job's own default, shown greyed in the box (30). Raise it for one deep **Run now** and clear it after.

The runner's last pass is the grey text just before **Run now**. In a narrow panel it is cut short with an ellipsis; hovering it shows the whole line and when the runner last looked at the job.

- `ran 3m ago` is a pass that ran the job, three minutes ago.
- `<status> · ran 2h ago` is a pass that looked at the job and did not run it, with the reason as the status (for example `skipped (afk)`), then when the job last really ran (or `never ran`).
- A switched-off job shows only when it last ran, since its struck-through name already says why it was skipped. It is still looked at on every pass; the hover says when.
- A job whose last run failed reads `FAILED` in red.
- `never ran` alone, on a job that is switched on, is one the runner has not visited yet.

A job that has a configuration note of its own (the prospecting jobs, for instance) has a second line: **looks for**, the headings of that note that steer the job (or "nothing set"), and an **Edit focus** button that opens the note in the library editor.

The order of the rows is the priority: the top job runs first when several come due on one pass. The arrows swap a job with its neighbour, and with Shift held they send it to the top or the bottom.

**Run now** starts that job at once. It skips the gates, the job's `enabled` switch and its interval. The run is recorded like a scheduled one and counts toward the interval, and only the cockpit itself can send it, not a coding agent. It is off while the job is already running (hover text "already running"). The run is its own user unit, `pronis-job-<job>`, so restarting the cockpit does not stop it; `journalctl --user -u pronis-job-<job>` shows its output.

Every change made in the panel belongs to this machine alone and is not synced. When no job is defined, the panel says "No jobs in background/jobs.toml.".

## When a tick is allowed to run

Before any step runs, every gate must say yes. They are asked cheapest first, and a gate that cannot answer counts as a no, never as a guess. The first column is the name on the gate's chip in the Background panel:

| Gate (chip) | Asks | A no means |
| --- | --- | --- |
| `change` | has anything changed since the last tick, or does a finished coding session wait to be read by the harvest? | nothing new to dream about |
| `battery` | is the machine on mains power? | it is on battery, or the battery state is unknown |
| `signed-in` | is a session logged in? | nobody is signed in, or it cannot tell |
| `afk` | has the owner been idle for at least 10 minutes (ActivityWatch)? | he is at the machine, or ActivityWatch cannot answer |
| `soft-budget` | is today's spend under the daily cap? | the cap is reached, or the spend cannot be read |
| (no chip) coding sessions | are no more than 2 cockpit coding sessions at work (an agent mid-turn, or its subagents still running)? | more are at work and each holds gigabytes of memory, or tmux cannot answer |
| (no chip) busy | does the machine have free the memory this job used at its peak over its last ten runs plus 2 GB, and, for a job that names a gate, a 5-minute load average of at most 0.5 per core? | it is short of memory, or a job that names a gate finds it still loaded or `/proc/meminfo` unreadable (a job with no gates then runs); it shows as `skipped (busy)`, and after 3 days of it without a run, one notice says so |
| (no chip) model box | for a job that calls a model: is the model free of your own work? Under `background_wait` `absolute` in Sharing, that means none of your requests in flight and none started or ended in the last 2 minutes | your own work (a chat, a Red Team scan) holds it, and the job's calls would only wait behind it; it shows as `skipped (model-box)` and is asked again on the next pass. If context cannot say (it is down, or older than this check), the job runs as before |

A chip that is lit green is a gate the job waits for; an unlit one is not waited for. Hovering a chip reads "Waits until ..." followed by what it asks, and "Click to stop waiting for it."; on an unlit chip the hover text offers to make the job wait. The coding-sessions and busy checks have no chip. The coding-sessions check and the load half of the busy check hold every background job that names at least one gate, not only the dream tick; the memory half of the busy check holds every job, so a job with no gates at all (`stores`) waits only when the machine lacks the memory it needs.

The model-box check has no chip either and holds jobs that name at least one gate, when they call a model. A job that started while the model was free and is then cut at its time limit while your own work holds the model is recorded as `waited`, not as a failure, and the next pass asks again. A job that names a `kind` of work (`human`, for the briefings) and meets no model cleared for it is recorded the same way and shows `skipped (waiting for a model cleared for human work)`, and one notice follows after `busy_notice_days` of waiting. On a stock box the small Nemotron is cleared for `human` by default, so the wait happens only where the clearance panel or `capabilities.json` takes that away; it never falls back to a cloud model, and a model named in the job's own setting that is not cleared fails instead of waiting (`docs/local-model.md`).

A job can bring its own `change` check instead (`change_check` in `jobs.toml`): a short piece of plain code, with no model, that asks whether the job has work right now. Its chip's tooltip says what it looks for. When you tick `change` on such a job, the runner asks that check on every pass, about every 5 minutes, once the job's `min_interval` has passed since its last run: the job runs on the first such pass where the check finds work and the other gates agree, so `min_interval` stays the most often it can run. A check that cannot answer counts as a no. Today `bridges-update` has one, which looks for a bridge release old enough to update to, and so does `myst-update`, which looks for a Mysterium node release a day old that its review has not held back. A job that installs releases from GitHub can use `background/release_gate.py` for that check and for the model's one-time review of each version.

`engine-upstream` only tells. Once a week it compares the engine with OpenJarvis, the project it is a fork of, and posts one line in Activity: how many changes the engine lacks, which ones read like security fixes by their title, and which files a merge would conflict in. It merges nothing, because a merge can touch the engine's own security patches and needs someone to read it. It is off until you switch it on in the Background panel, and only the box that maintains the engine's fork has a use for it.

`web-release-watch` also only tells. Once a day, while the browser site is on, it checks whether Caddy or oauth2-proxy has published a release at least a day old that is newer than the version `machine/install/web.sh` pins, and posts one line in Activity per program and version. It installs nothing, because moving a pin means reading the release notes and updating its checksum. It is off until you switch it on in the Background panel.

The daily cap comes from the trust dial (the Trust panel). Each dial position carries a dollar cap per task, per day and per month, and a daily token limit. A tick that crosses the cap mid-way stops where it is.

## What a tick does

A tick that passes the gates runs these steps in order. The briefing and the harvest ask the model picked on the dream tick's row in the Background panel, by default `ctx-any-local`. That is the inference box's chat model when one is loaded, on this computer or another of yours; when none is, the model the box last ran, started first; otherwise this computer's own. Only a model that answers in one completion can be picked there (a `ctx-` tier or a box's model); an agent tier stops the tick before any call, saying why.

**1. Briefing.** The local model reads the last day of the engine's own turns (its conversations and tool runs) and writes a short note into the owner's private vault at `Briefings/dream-briefing.md`. A day with no turns becomes one line and costs no model call. The note carries `generated-*` frontmatter so it is always recognisable as machine-written.

**2. Reflection.** The engine's failed turns since the last tick are turned into proposals. A proposal names the files that were loaded when the failure happened and asks the owner which one caused it. It never names a cause itself: the model cannot observe its own generation, and a guessed cause is worse than an open question. The memory policy refuses to let such a finding become an instruction, so it is only ever a proposal. Proposals and the owner's refusals both expire after 30 days, and a listing page shows every one with its dates.

**3. Harvest.** The owner's finished coding sessions (Claude Code and omp transcripts, quiet for at least 30 minutes) are read for things worth remembering: a number that was measured, a tool that behaved differently from its documentation, a decision he stated. Only what was said is read, never tool calls, tool results or the model's thinking. Each long session is read in pieces of 20,000 characters with one model call per piece, because the local model reading one long window answered the session instead of the task.

Each piece gives at most five findings, and only three kinds count: a measured number, a tool that behaved differently from its documentation or from what was expected, and a rule the owner stated. What the session built or fixed, and the state of its work, are left out. The prompt also asks the model to keep only what would change how an agent works on something else next month, and names the trivia it should drop: test counts, issue numbers, checks that passed, a value set in one file.

At most three sessions are read per tick, oldest first, so a busy day drains over later ticks. Sessions under 2,000 characters are skipped. A session the owner resumes after it was read is read again only from where the harvest stopped, once the new part is at least 2,000 characters. Its new candidates go in a file of their own (`<session>+<characters already read>.md`) so the first file can still be reviewed.

A finding that is already written down is dropped before it is staged. Each one is compared, by meaning rather than wording, with every paragraph of the owner's CLAUDE.md files and rules, Claude Code's memory notes, the memoryfield pages and the candidates already waiting for review. One that comes close enough to any of them (a similarity of 0.75 with the local embedding model) is left out. It judges meaning, so now and then it drops a new fact that sits close to an old one. The comparison uses the computer's own embedding server; if it does not answer, the session is left for the next tick, as when the model does not answer.

When a finding repeats a candidate already waiting for review, it is not staged a second time. Instead that candidate gains a line under its title naming every session it was found in (`<!-- seen in 3 sessions: … -->`). A fact that keeps turning up in different sessions is usually worth keeping, while trivia turns up once. Candidates staged before this check can be pruned and counted by hand with `background/prune_staged.py`.

What comes back is a set of candidate pages for the memoryfield, the knowledge base that every Pronis instance shares. They are not written there: a page reaches every instance the moment it is written, and these drafts mix real findings with noise. Each waits for the owner, or a session he is in, to check it against the transcript it came from.

**4. State.** What carries from one tick to the next (the tick count, where the harvest stopped, open proposals, expired refusals, how often the owner has approved) is saved in `dream-state.json`. Only a tick that ran writes it.

## Where the results are

| What | Where |
| --- | --- |
| The briefing | the private vault, `Briefings/dream-briefing.md` |
| Proposals from reflection | `~/.local/state/pronis/dream/dream-review/proposals/` |
| Candidate pages from harvest | `~/.local/state/pronis/dream/dream-review/pages/`, one file per session, plus one per later part of a resumed session |
| The listing of proposals and refusals | `~/.local/state/pronis/dream/dream-review/listing/SUPPRESSED.md` |
| What carries across ticks | `~/.local/state/pronis/dream/dream-state.json` |

The review directory is a git repository with one commit per file written, so any earlier version can be restored.

## Using what it found

To keep a candidate page, open a coding session and ask it to promote the dream candidates. The session reads each file in `dream-review/pages/`, checks every claim against the transcript named at the top of the file, writes the ones that hold with `memory_write`, and deletes the file. Candidates seen in the most sessions are the ones to start with (`grep -r 'seen in' dream-review/pages`). Nothing else writes those pages.

To judge dreaming before switching it on, run one tick by hand with every output sent to a scratch directory:

```
cd ~/.local/share/pronis/root/background
S=$(mktemp -d)
PRONIS_RUNNER_JOB=1 ../engine/.venv/bin/python dream_tick.py \
  --vault "$S/vault" --conductor-path "$S/Conductor.md" --review-dir "$S/review"
```

`PRONIS_RUNNER_JOB=1` skips the presence gates, as the runner does after asking them itself; the budget still applies.

## Seeing and stopping a run

A job that is running now shows "running since 22:00" on its row in the Background panel, with a Stop button. Stop takes two clicks (the first only arms it), and only the cockpit itself can send it, not a coding agent. It ends that run's process and nothing else: the job stays switched on and is offered again at the runner's next pass, by its own gates and its "at most every" floor. Use the switch to keep it from coming back.

## Settings

| Setting | Where | Default |
| --- | --- | --- |
| On or off, per job | Background panel (written to `~/.config/pronis/jobs.local.toml`); the shipped default is `enabled` in `background/dreaming/jobs.toml` | both off, and unlisted until the addon is on |
| Minutes away before a tick | Background panel, General block | 10 |
| Seconds allowed for a wrap | Background panel, Dreaming block | 120 |
| Days of memory one wrap run rewrites at most | `wrap_max_steps` in `[operator.gates]` in `background/dream.local.toml` | 7 |
| Coding sessions at work before gated jobs wait | Background panel, General block ("coding sessions at most"), or `max_coding_sessions` in `[operator.gates]` | 2 |
| Memory to spare before any job waits, load before gated jobs wait, and the held notice | Background panel, General block ("memory to spare (GB)", "load per core at most", "notice after held (days)"), or `min_free_gb`, `max_load_per_core` and `busy_notice_days` in `[operator.gates]`; a key removed from both files is no limit (no notice) | 2 GB, 0.5, 3 days |
| Days a briefing that waited for a model keeps skipping its spent `change` gate on retries | `owed_retry_days` in `[operator.gates]` (no panel field; at most 365); past it the change gate applies again | 1 day |
| Sessions read per tick | `[operator.harvest] max_sessions` in `background/dream.local.toml` | 3 |
| How close a finding must be to something already written to be dropped (0 keeps every finding) | `[operator.harvest] covered_score` in `background/dream.local.toml` | 0.75 |
| Daily spend cap | the trust dial, in the Trust panel | per dial |

The owner's own values live in `background/dream.local.toml`, which is not tracked by git and is carried between his machines; it overrides the tracked `dream.toml` key by key.

## Not covered yet

- Both jobs are switched off until the owner has seen enough of their output to trust it.
- The briefing reads the engine's turns only, not the coding sessions the harvest reads.
- `~/.claude/projects` is shared between the owner's two machines, so with dreaming on in both, each stages the same candidates in its own review directory.
- There is no command that promotes a candidate; a session does it.

## Technical details

**Overview.** The code lives in `background/dream_tick.py` (the steps and their order), `background/dream_ports.py` (what each step reads and writes on this machine) and `background/dream_wrap.py` (the memory wrap, whose job sits beside the dream's). The decisions behind it are D.25, D.32, D.52, D.59 and D.60 in `DECISIONS.md`.

**Two jobs.**

- The two dream jobs are defined in `background/dreaming/jobs.toml`, the Dreaming addon's; every other job is in `background/jobs.toml` or its own addon's file. These are the shipped defaults.
- The runner is `background/runner.py`.
- The folder is saved in this machine's `~/.config/pronis/jobs.local.toml`, and so is the reads number, as the same `~/.config/pronis/jobs.local.toml` file the panel writes.
- Behind the arrows the panel rewrites every job's `priority` key in `~/.config/pronis/jobs.local.toml` in one write, so no number is shown. The other keys are `start` and `min_interval`.
- Run now goes through `runner.py --run <job>`.
- Nothing the panel changes touches `background/jobs.toml`, which holds the composition's shipped defaults and is tracked by git. Every change made in the panel (the switch, the gates, `start`, `min_interval`, the order and the model) is written to `~/.config/pronis/jobs.local.toml`, which belongs to this machine alone and is not synced. The runner reads the two together, key by key: a value in the local file wins, and a key it does not hold falls back to the shipped one.

**What a tick does.**

- The memory policy is `memory/memory_policy.py`.
- On 200 of the first 1,586 staged candidates, half scored that close, and nearly all of those read restated a rule or a note; across all of them, with repeats between sessions counted, about a third were kept.

**Seeing and stopping a run.** The runner writes the process's number beside the run in `~/.local/state/pronis/jobs/runs.jsonl`, and the panel signals it only while that process still has the command line the runner started.

**Not covered yet.** Both jobs have been switched off since 2026-09-16, until the owner has seen enough of their output to trust it. Two steps exist in `dream_tick.py` but have nothing connected to them when the job runs: the spec search (suggested configuration edits, meant for every sixth tick) and parked lines for `Conductor.md` (work that would change a repository, meant to be queued rather than done).
