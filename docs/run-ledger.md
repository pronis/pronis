# The run ledger

The run ledger is the cockpit panel that lists the work the machine has done recently, one row per run: a conversation turn, a coding agent, a research question, a background job. It shows at a glance what is running now, whether each run finished or failed, and what it cost. It sits on no page: the **runs** button on the Background panel's heading (Setup page) opens it on top of the screen.

## The idea in one paragraph

Work on this machine happens in several places that do not talk to each other: the conversation runs in the engine, while coding agents, research and background jobs each run as their own programs. None reports to a central service. Each writes its own runs to a small file, and the cockpit reads all of those files the same way. So a run shows up in the ledger whether or not you started it from the cockpit, and the record stays on disk after the cockpit forgets it.

## Reading a row

The newest run is at the top. The columns are:

- **run** is the run's name. Rows from the coding lane, research and jobs start with the lane (`coder:`, `research:`, `job:`); conversation turns show the engine's own id.
- **agent** says what ran, in plain words: `coder · sonnet` is a coding agent on the Sonnet model, `research · <your question>` is a research question, `job · dream-tick` is a background job. A run that another run started says so: `coder · haiku (via dream-tick)` is a coding agent that the dreaming job launched, not one you asked for. A long run name or agent is cut to one line; click the cell to read it whole, and click again to fold it.
- **status** is `running` while the run is going, then `done`, `failed` or `error`. `lost` means the program was killed before it could write down how it ended, for example by a restart of the cockpit's server in the middle of a research question. The ledger checks that a running row's program is still alive and marks it `lost` within about five seconds once it is not. A `lost` run did not finish; ask again if you still want the answer.
- **dur** is how long the run took, in seconds.
- **tokens** is how much text the model read and wrote, where the run reports it. Conversation turns do; research and background jobs do not, and show a dash.
- **cost** is the money paid to a cloud model for that run. Work on the local model costs nothing and shows a dash or $0.

The **total** line sums the tokens and cost of the rows on screen. It is not your spending for the day: the Trust panel shows that, against the limits the dial sets (see [Trust, approvals and spending](trust.md)).

## What appears here

- **Conversation turns** and the engine's own agents, the moment they start.
- **Coding agents** from the coding lane (see [The coding lane](coding-lane.md)). One goal usually takes several agents: one plans, one does the work, one checks it. Each is its own row, with its own cost. The goal itself also has a row, `goal · <its first line>`, which stays `running` from the plan to the last check.
- **Research questions**, whether you asked from the Research panel, Talk, the avatar or a terminal (the Research addon's page explains them).
- **Background jobs** such as dreaming, the hourly memory wrap and the store check (see [Dreaming](dreaming.md)). A job that repeats keeps a single row that its latest run replaces; the store check runs every few minutes when the machine is idle and would otherwise fill the whole table.
- **Messaging bridge installs** started from the Messages dialog, as `bridge · <network>`.

Rows from the coding lane, research and jobs appear within about five seconds of the run starting or ending, however it was started.

While any of these is `running`, the sync job does not restart the services it runs through: it waits for a later pass rather than cut it off. The cockpit's server is held only by a run that lives inside it: a coding lane started as its own service keeps running through a cockpit restart, so it holds only the services it calls.

## What it keeps, and for how long

A freshly started cockpit shows the fifty most recent runs from the coding lane, research and jobs. Each lane keeps every run in its own file under `~/.local/state/pronis/` (`coder/runs.jsonl`, `coder/goals.jsonl`, `research/runs.jsonl`, `jobs/runs.jsonl`, `bridges/runs.jsonl`), one line per run, which you can read or search directly.

Conversation turns are the exception. They are not written to a file, only held in memory by the cockpit's server: reloading the page keeps them, but restarting the cockpit's server clears them.

## When it looks wrong

- **The ledger is empty.** Nothing has run since the cockpit's server started, and no lane has written a record yet. Ask the avatar something, and a row should appear.
- **A job you expected is missing.** The job has not run on this machine yet; the background jobs panel shows when each one last ran.
- **A cost looks too low for a coding goal.** Add up the goal's rows: planning, doing and checking are billed separately.

## Technical details

**Opening.** The code lives in `surface/src/surface/runs.py` (reads the lanes' records), `surface/src/surface/translate.py` (turns them into ledger rows) and the ledger section of `surface/cockpit/app.js` (draws the table). The decision behind it is D.61 in `DECISIONS.md`.

**What appears here.** The sync job's wait for a running row is described in `machine/sync/README.md`.

A lane joins the ledger by appending lines `{id, at, status, seconds, cost_usd?, parent?, pid?, argv?}` to its own `runs.jsonl` and getting a line in `runs.SOURCES`. `parent` is the `PRONIS_RUN_PARENT` that `background/runner.py` hands a job's child. A `running` line carries the working process's `pid` and `/proc` argv; without them a run killed before its closing line reads `running` forever instead of `lost`.
