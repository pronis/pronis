# The coding lane

Pronis can take a coding goal, split it into tasks and have agents carry them out with nobody at the keyboard. A strong model plans the work and a cheaper model does it, preferably one the owner can run on his own hardware. Every run leaves a record behind, so the next plan can see what worked. This page describes that lane end to end. How well a local model does in it, and why writing the tests first matters most, is measured in [What a local model can code](research/2026-11-local-coding-bench.md). Every step below is built; what is not built is listed under "Not covered yet".

## The idea in one paragraph

A small model does good work when it is handed exactly what it needs and nothing else: one task, the files it touches, and the one skill that says how this kind of work is done well. Deciding what the task is, which skill applies and whether the work came out right takes a stronger model. The lane therefore splits the two jobs. A planner decides, an executor (ideally a local model) does the work in a fresh context, and a judge grades the result. The outcome is written down, so a skill earns trust by being seen to work instead of by anyone's opinion of it.

## The flow

```
goal
 0 look      a goal in an empty repository first searches for an open-source project
             to start from; code checks the answer, and USE or FORK fetches that code.
 1 plan      a strong model reads the goal, the memoryfield and each skill's track
             record, and splits the goal into tasks. Each task names its tier, its
             skill (or none) and a short task class.
 2 verdict   per task, mechanical: a trusted skill runs as is; a trial skill runs,
             marked trial; a task that needs a skill nobody has gets one looked for,
             first among published skills, then drafted by a research run.
 3 define    the task instruction is written with the skill's text inline.
 4 execute   a fresh agent on the task's tier: Qwen3.8-27B through omp, or any other.
 5 assess    the repository's check, then a read-only judge.
 6 record    one row per attempt in the usage ledger, written by the runner.
 7 promote   the ledger is folded into one track-record page per skill.
```

What crosses from one step to the next is always something written: a plan, a report, a drafted skill, a ledger row. Context never crosses. Each step is a new process, so its window holds only what that step needs and clearing the model's memory is never a separate operation. A research run starts empty and hands back one `SKILL.md`, and the task that asked for it starts empty again with that file inline.

## Starting a run — built

A run is one command, and each way of starting one runs that same command:

```sh
engine/.venv/bin/python background/coder.py \
  --goal="<the goal>" --cwd <repository> --check="<command that must pass>"
```

`--goal-file <path>` reads the goal from a file instead. `--check` is optional; without one, only the judge grades each task. A run without `--check` uses one the planner names: a top-level `"check"` shell command in its plan, run with `sh -c` after every task from the first on, in the same confinement as an owner's check, and saved as `check` in `result.json`. The planner is told to name one only when the repository will have a build or tests, and an owner's `--check` is never replaced.

Two options override the catalogue for one run.

- `--planner=<tier>` plans the goal on that tier instead of `[roles] planner`. Any tier can plan, because the planner runs read-only: a `claude` tier gets only its reading tools, a `ctx` tier writes nothing back, and an omp tier gets `read,glob,grep` over a repository mounted read-only.
- `--coder=<tier>` runs every task on that one tier. The planner is offered no other, and a failing task retries there and never climbs the ladder. The planner is told to size each task to what one agent on that tier finishes within its tool calls and minutes, splitting a large change into tasks that each build and pass on their own; without a pin it is told an interface change goes whole to a stronger tier, which in the fourteenth lane run (2026-12-05) produced one task the Tiiny's agent left unbuilt at its 400-call budget.
- `--plan-file=<file>` runs a planner's reply written earlier instead of asking the planner: a JSON object with `tasks` (each with its `title`, `tier`, `instruction`, and the optional `kind`, `class`, `size` and `files`) and an optional `check`. It continues a stopped run without paying for its plan again: give it the tasks the run had left, from its `sessions/plan.json`, and start from the run's branch (lane run 37, 2026-12-15, ran lane run 36's tasks 3 to 8 on its tasks 1 and 2).
- `--tests-written=<n>[,<n>]` goes with `--plan-file`: the numbered tasks of that plan already have their tests under `tests/written` in the commit the run starts from, so the test writer is asked only for the others (and still reviews the kept ones when the work fails them). It continues a run cut off after its tests were paid for: start from that run's "tests of task N written first" commit. Lane run 37 was cut off by a shutdown with $2.19 of task 1's tests just written (2026-12-15).
- `--web` gives every task (and the clean-up) the internet: an `omp` agent runs through pasta, so git, curl and pip work, only context and the gate stay reachable on loopback, and its prompt says so, along with how to install a missing tool from conda-forge without sudo (every sandbox has a `micromamba` command on its `PATH`, `machine/bench/tools/micromamba`, which downloads itself on first use, and an environment it makes inside the repository (a conda prefix or a Python venv) is listed in the repository's `info/exclude`, even one the attempt's own `.gitignore` hides (an undo resets that file away), so no commit or judged diff carries it and an undone attempt keeps it); a program that crashes inside any sandbox dies as before but leaves no core dump, so its crash never reaches the desktop's crash handler (`machine/bench/nodump/nodump.c`, built on first use where a C compiler is); it also gets context7, the documentation lookup the omp-door tab has, and omp's `web_search`, and its prompt names both, along with the planner's advice that a crashing program is run under its library's validation layer or a sanitizer, installed if missing (from conda-forge, or the project's prebuilt release where conda-forge lacks it), before its code changes; a `claude` task gets its web tools. Without it an `omp` agent has no network. The planner and judges are unchanged, and a box without a usable pasta refuses the run.

`--list-tiers` prints the tiers a run may be given, as JSON, with `plans` set on each (every tier). The cockpit's coder form (the terminal's **coder** launcher) offers exactly that list in its two menus; left on "auto", a run is the default one described below.

The run never touches the checkout it is pointed at. It cuts a git worktree from that repository's `HEAD` into `~/.local/state/pronis/coder/runs/<run>/repo`, on a new branch named `hai-coder/<run>`, and every task commits there. A repository that is only `git init`ed, with no commit yet, works too: a program built from nothing starts the branch from an empty commit, and your own branch stays without a commit until you merge it. When the run ends, the worktree is removed. The branch stays if it changed any file, and is deleted if it did not. A run cut off midway (a restart, a full memory, a power cut) cannot remove its own: the daily git sync then removes the packages it had installed (a conda or micromamba folder, a Python venv), which can take over a gigabyte, and names them in its log. The worktree itself stays, since it can hold work that was never committed, and so do the sessions (`coder_leftovers`, `machine/sync/git_sync.py`). A repository with submodules has them checked out in the worktree at the commits it pins, over https only and without the owner's git config, since an agent cannot run git; one that cannot be fetched stays an empty folder.

The run's answer is one JSON object, printed on stdout and saved as `result.json` in the run's directory beside the agents' session transcripts. It names the branch, what each task did and what the run cost. Reviewing a run means reviewing that branch (`git diff main hai-coder/<run>`), then merging or deleting it. The command exits 0 when every task was kept, 1 when the run stopped part-way, and 2 when it could not start (`{"error": ...}`).

The engine's `code` tool, which hands the lane a list of levels rather than a goal, follows the same rule: it refuses a directory that is not inside a git repository, runs the levels in a worktree on `hai-coder/<run>`, and its notice names that branch. Unlike a goal run, it files no pending proposal; the branch is reviewed by hand. Each level is graded by a judge that reads what the agent reported and the level's diff: the whole worktree, new files included, before and after the level and its check retries, cut at 30,000 characters with the files past the cut named, and a line naming any nested repository, whose own files a diff cannot show. The before and after copies are written to a folder of the level's own inside the lane's session folder and removed once graded or when the step fails (a killed run's folder is removed by a later run once it is a day old), so the repository's index and objects are untouched (its exclude list gains `__pycache__/` and any environment folder, as at every commit); a file the attempt's own `.gitignore` hides is not in the diff.

That tool can also start a cockpit tab instead of the lane, when it is given a `runner` that is a terminal launcher: the tab opens in the folder with its agent already working on the task, and the lane, its worktree and its branch are not involved. Either way the start puts an approval card in the cockpit, showing the runner, the folder and the task, and nothing runs until you approve it. Talk's page describes the card.

The omp executor reaches its model through context and asks the engine's gate before each tool call, so the command needs a credential in `PRONIS_TOKEN`. From a shell, that is the gateway principal's token, read inside the command so the secret never lands on a command line. A transient unit also keeps the run alive if the shell goes away:

```sh
systemd-run --user --wait --pipe --quiet --working-directory="$HOME/.local/share/pronis/root" \
  /bin/sh -c 'PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/gateway)" exec \
  engine/.venv/bin/python background/coder.py --goal="…" --cwd … --check="…"' </dev/null
```

A run takes tens of minutes (the ledger fixture took 25–30), so a Claude Code session launches it in the background and reads `result.json` when it lands. That is today's main way to start a run.

The **coder** button in the cockpit terminal's launcher row starts the same command from a goal and a check typed into the form it opens, in the folder the terminal is in. [The terminal's page](terminal.md) describes that form. The gateway refuses a run before any process exists when:

- the caller is not the cockpit itself. A coding agent holds the `surface` token and can reach the gateway's socket, and a run spends money and writes to a repository, so no agent may start one. Approving a skill is refused the same way.
- the repository is not the top of a git checkout under `~/Documents/GitHub`.
- another run is still going. One run at a time.

The avatar announces each run's end with the branch it left and what it cost, and that notice opens the run ledger, which lists every run. A run still going after three hours is killed and reported as failed.

The status line under the form's fields reads "planning…" from the moment you press start. The form closes when the run starts, and the button reads **coder · running** until it ends.

When the run ends, the status line holds a one-line result, `kept 2/3 · $0.41 · hai-coder/<run>` (the tasks kept out of those planned, the cost when known, the branch the work landed on), or `... · no change` when nothing was kept. It is followed by ` · plan <tier>, code <tier>` when a tier was chosen by hand. A run that did not succeed starts with `stopped` instead of `kept`.

Other texts: "The gateway is not connected." when the page has no connection, and "the connection dropped during that run; its end arrives as a notification" when the page lost its connection mid-run (the run goes on in the gateway). A refusal such as the ones above shows its reason there, and opens the form again if it was closed.

## 1. Plan — built

The runner sends the goal to the planner role (`[roles] planner` in `tiers.toml`, Claude opus today). The planner reads the repository and replies with a JSON plan of one to eight tasks, each with a title, a tier and a self-contained instruction. It is one of the two steps allowed on the web, with the look below: it runs with Read, Grep and Glob plus WebSearch and WebFetch, so it can check a library or an API before it writes the tasks. Naming the kinds of work and judging a diff get the three read tools only, and no step can edit or run a command.

A planner on an `omp` tier (a local or open model) is split in two when it does not plan. Such a planner is stopped past `planner_step_budget` tool calls.

When its run ends without a plan the lane parses, whether it was stopped, ran out of time or replied with prose, what it read is taken from its session file: each tool call with its arguments and result, and what it said, newest kept within about 10k tokens. One completion on the same model through context, with no tools, is then asked for the plan from that reading. It is told that each instruction carries the test to write first, the code to change quoted as read, and why.

A run that read nothing, because every call failed or the model was never reached, ends the lane at once with its error. A plan an omp planner wrote without a single successful read is sent back once and then refused ("written without reading a file of the repository"). A planner on `claude` is unchanged.

Every planner's prompt says what stops it. An omp planner is told it runs read-only with no network, its tool-call budget and its minutes, and that its reading becomes the plan when either runs out. A `claude` planner is told its minutes and that a run stopped by them writes no plan. Every planner is also told where the agents it writes for run: no sudo and no system package manager, conda-forge through `micromamba` when the run has the internet (nothing to download when it has not), and no display, so a graphical program is checked through a mode that renders to an image file, added beside its window, which stays the program's default (lane run 43's plan made a forked sample headless by default, and the program it delivered showed nothing). Each tier's line says how many minutes an agent on it has for a task. Without these, Opus planned an `apt` install and a first task the Tiiny's model could not write in its 30 minutes (a C++ goal, 2026-12-03).

Before it plans, the runner searches the memoryfield through `pronis-memory search`. The first search uses the goal as written and supplies notes: up to five pages that are not skills. Skills are searched differently, because a long goal embeds as the average of everything it mentions and finds no skill that fits (see "Measured"). The judge's tier (Claude Sonnet today) first names one to four kinds of work the goal involves, described as work rather than as the project ("exact decimal arithmetic for money"). Each kind is then searched as "skill for: <kind>", and the results are merged in turn, so one kind cannot fill the list alone. That call is made only once the memory has answered, so no model call is spent on a search that cannot run.

The planner is handed the skills found this way and every skill still staged for trial, each with where it came from, its description and its track-record line (below). The planner, not a score, decides whether a skill fits: no search score separates a fitting skill from a near miss (`help` scored 0.71 for "command-line interface with argument parsing" and does not fit; `frontend-design` scored 0.64 for "CSS layout that holds at phone width" and does). If the search cannot run (the embedder is down, the binary is missing), the planner is told so and plans without skills from memory.

Both the catalogue and the pages that search finds read skills from one Claude configuration directory, `~/.claude` unless `PRONIS_CLAUDE_CONFIG_DIR` names another (a separate Claude Code profile such as `~/.claude-shared`; the unattended `claude` child keeps the default config).

The search only finds what `pronis-memory seed` has written, so a fresh box needs the seed once the embedder is up. `install.sh` runs it then, or prints the command when it cannot.

Beneath each tier's description the planner is shown that tier's record in this lane, one line per task class it has run, such as "python-cli: 4 runs, 3 kept, $0.21 mean". Runs with no record show nothing. The record is folded from the usage ledger of every box; a run counts as kept when its check passed and the judge said keep, and a control run counts too, because it was a real attempt on that tier.

Each planned task carries these further fields:

- `kind`: what the task does. `adopt` means using a repository or skill that already exists, `build` means writing new code (the default), and `interface` means changing a UI or an interface that other code depends on. The kind sets the weakest tier the task may run on (see "Choosing the tier" below). An unknown kind sends the plan back once, like an unknown tier.
- `class`: a short label for the kind of work (`cockpit-ui`, `python-cli`, `test-fix`), which is what a track record is counted by. It defaults to `general`.
- `skill`: the name of the one skill the executor should follow, or `null`. A name that is not among those listed sends the plan back once, like an unknown tier.
- `needs_skill`: `{"name": ..., "docs": [one to three URLs]}` when no listed skill fits and a short one written from the primary documentation would help.
- `after`: the 1-based numbers of the tasks this one needs done first. A task with no `after` waits for the one before it, so a plan that never says it runs as a chain, exactly as before; `"after": []` means it needs none of the others. See "Fanning out" below.

### Looking first

A goal whose repository is empty would otherwise start from nothing every time: in the lane's greenfield test (`docs/research/2026-12-02-pbr-greenfield-harnesses.md`), none of the first seven runs produced a working program, and each spent its first task writing setup code that permissively licensed projects already contain. So before it plans, a run whose base holds nothing but a README, a licence and git's dotfiles (or nothing at all, the empty commit a run on a folder only `git init`ed starts from) first looks for a project to build on, as a person would. A repository with any other file never does.

The look is the local model's: it runs on the planner's tier when that is an `omp` tier (the model box's model today), else on the coding tier the run is pinned to (`--coder`) when that one is, with the planner's tool-call budget (a URL read twice does not stop it, as it stops an agent that edits), read-only, with the internet and four tools: `read` (a file, or a URL), `glob`, `grep` and `web_search`. Its prompt carries the look-first skill (`background/skills/look-first/SKILL.md`, step 1 of the batman-new skill), how to reach GitHub's unauthenticated search API through `read`, GitHub's hourly limit, its own tool-call budget and minutes, and every check its answer will face. It answers with one JSON object: three candidates, each with its URL, licence, what of the goal it covers and what it lacks, a verdict (`USE`, `FORK` or `BUILD`), and for `USE` or `FORK` the chosen URL.

Code then checks what it can. Every candidate's URL must answer (a GitHub repository through GitHub's API). For `USE` or `FORK` the chosen project must be one of the three and a GitHub repository, and its licence and size are read from GitHub's API, never from the model's answer: the licence must be one of `[look] licences` in `tiers.toml` (MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, Zlib, ISC and Unlicense by default) and the repository no larger than `[look] max_size_mb` (1000). That size is GitHub's, which counts the repository's whole history, so it guards the disk rather than judging how much code a model can read. A URL that gives no answer or a server error is asked again (`[look] check_tries`, 3, `check_wait_s`, 20 seconds apart); one that never answers is the network's failure, not the model's, so the run plans as `BUILD` without asking the model again. A refused answer is sent back with the reason until the look has given `[look] tries` answers (2); a look stopped before it answered (its tool-call budget, its time) that had read something answers from that reading, the way the planner does: the same model, with no tools, is shown what its tools returned and asked for the answer, which is then checked like any other. A refusal on the last try, or a run that read nothing (a crash, an unreachable model), plans as `BUILD`, with the reason recorded.

The planner is told, on every run, to build on the working code the repository holds and to say what that code cannot do before planning a second version of it: the twenty-seventh lane run started from a Vulkan renderer and its plan told the agent not to reuse it. `USE` or `FORK` fetches the chosen project's default branch as it is now (`git fetch --depth 1`, so none of its history) and commits its files over the run's base as one commit on the run's own branch, "start from <url> at <commit>". Its own files win a clash, so its LICENSE stays. Its submodules are then checked out at the commits it pins, shallow, on the host, because an agent's sandbox holds no git directory and can never fetch them; they come over https only, since the project's own `.gitmodules` could otherwise name a repository on this box. Submodules that cannot be fetched are left as empty folders, and the planner is told which and at what commits. The files land in the run's folder (`runs/<stamp>/repo`), but the fetched objects and the start commit land in the target repository's `.git`, on the run's branch, because that branch is the run's result; to free the space, delete the branch (`git branch -D hai-coder/<run>`) and run `git gc --prune=now` in that repository, or delete the repository if it was made for the run. The planner is told the run starts from that code at that commit, what it covers and lacks, to read what the goal touches first, to keep the LICENSE and to plan only what the goal needs beyond it. The fetched project's dependencies are not installed on the host, because `uv sync` would run its build backend outside any sandbox. A rejected plan is undone back to that commit, not to the empty start. A fetch that fails, or takes longer than `[look] fetch_timeout_s` (600 seconds), plans as `BUILD`. `BUILD` plans from nothing, and the planner is handed the three candidates as references.

A `BUILD` whose candidates include one that could be started from (an allowed licence, within the size limit) is judged once more: the model gets its own answer back with the facts code read from GitHub's API for each candidate (licence, size, last push, stars, archived, description) and the list of those it may pick, and answers again with only its verdict and the project it chose: the candidates stay the ones code already checked (the sixteenth lane run's review reached a right `FORK` but rewrote the candidates into half objects, and that refusal threw the `FORK` away). A small model misreads search results (the eighth lane run called an MIT repository pushed that week "BSD-3-Clause, dated 2018"), and its verdict should rest on what code saw. `BUILD` remains a valid answer; a refused review keeps the first `BUILD`. The record says what the review changed.

A run without `--web`, or with neither an `omp` planner nor a pinned `omp` coding tier, skips the look; the planner is told no project was looked for, and why. Every look is recorded as `look` in `result.json` and as `look.json` beside the run's sessions, with the candidates, the verdict, the chosen project's licence, size and commit, and any reason it fell back to `BUILD`. The cockpit's run list does not show it yet.

`background/scout.py` ("The repository run", below) is the older, heavier search: a model writes the queries, code filters GitHub's results, a model ranks them, and each candidate is installed and tested in a sandbox. The look step is the local model's own search with code checking its claims, run before every goal from nothing. The two could share one search once a look has been measured on real goals (suggested by Claude).

### Tests written first

With `[roles] test_writer` (or `--test-writer`) naming a tier, that tier writes each task's tests when the task starts, before its code and over the work of the tasks before it: tests only, one for each requirement of a task a command can check (each exact number, path, flag and way it is run: lane run 26's judge twice found such a requirement untested and undone), under `tests/written/`, with `tests/written/run.sh` running the listed tasks' tests (`sh tests/written/run.sh 2 3`, or all with none named). It is shown the whole plan's titles but only the starting task's instruction; tasks that start together ("Fanning out", below) get theirs in one session. Until 2026-12-11 one session wrote every task's tests up front, and lane run 28 paid for four tasks' tests and reached one; a run that does all its tasks now starts one session per task instead of one, and whether that costs more is not measured. Anything it writes elsewhere is thrown away, its tests are committed, and they are run once to see them fail. Before they are committed, the lane puts one line under `run.sh`'s shebang that runs the script again under the real `/bin/sh`: in omp's bash tool a bare `sh` is omp's built-in shell, where `env -i` fails without a word, and lane run 34's agent typed `sh tests/written/run.sh 1` though its prompt said `/bin/sh`, then spent its 150 calls on why. New tests that make an accepted task's tests fail are thrown away, because no later attempt could pass them. A writer that meets the subscription's limit is asked again after the reset, like a judge. Tests an earlier run left in the repository number another plan's tasks: the first session is told so, and they never join a check unless it writes `run.sh` anew. Each task's check then becomes the run's check followed by `run.sh` with every accepted task's number and its own, leaving out a task with no tests, so an attempt that fails them is rejected before the judge with their output. After every attempt `tests/written/` is put back as written before the check runs, and the agents are told so; they never question a test. The writer updates its own tests, through `revise_tests`, in two cases. When they fail on an agent's work while the repository's own check passes, the writer reads the failure and the work once for each failure line naming a task it has not yet seen, even when the run monitor stopped the agent, and corrects a test that is wrong or keeps it and says why it is right (lane run 23 lost four attempts to a test reading a line CTest prints only on failure; in lane run 36 an earlier task's do-not-edit guard diffed against the working tree, every attempt looped on it until the monitor stopped it, and a stopped attempt was never reviewed). What it says of the work goes to the retry beside the check's output: lane run 28's writer named both bugs, and a retry shown only the output spent 158 minutes without fixing either. When a judge rejects work that passed them, the writer adds a test for each blocking defect a command can check, so the retry cannot pass while it remains. Anything the writer changes outside `tests/written/` is put back, the agent's work comes back as it was, and a revision is committed on the run's branch before the next attempt, apart from the agent's work; `result.json`'s `written.revisions` lists each one. A writer that leaves no new test, or no `run.sh`, leaves its task to the run's check and the judge. `result.json`'s `written.writes` has one entry per session: the tasks it was for, what it cost, whether its tests failed before the code, and why they were not used. Off by default: the bench found a failing test a cloud model wrote first raised the local model's passes on real fixes (7 of 11 against 3), and a test the local model wrote itself lowered them (`docs/research/2026-11-local-coding-bench.md`); on a program built from nothing it is not measured yet.

Every run, with or without a test writer, also reads the blocking lists judges gave earlier runs toward the same goal (the ledger's rejected rows whose check passed, matched on the goal's first line, newest kept up to 6,000 characters) and shows them to the test writer, which tests the ones its tasks could repeat, and to every task's agent, told not to repeat them. `result.json`'s `earlier` holds what was shown.

### Preparing a task

A plan may give a task two more fields, and the planner is asked for the first on every task.

- `done_when` says what can be seen once the task works: the command to run and what it then shows. It is added to the end of the task's instruction, so the agent, the test writer and the judge all hold the task to the same end.
- `prepare` says what to look up before the task starts: how a library's calls are really used, which tool shows why this kind of program fails, or existing code that does nearly the same. Before the first attempt, a read-only run on the task's own tier looks it up in the repository and, in a run with the internet, on the web, within `planner_step_budget` tool calls and a quarter of the run's time limit. Its notes, cut to 3,000 characters, go into the prompt of every attempt. A run stopped at its budget has its notes written from what it had read, as the planner's plan is; such a written answer that comes back as a tool call in text (a model with no tools writing one in its own format) is asked for once more.

The same step chooses the task's skill when the planner named none. The memoryfield is searched for "skill for: <the task's title>" and for what `prepare` asks, and the run picks one of those found or none; the chosen skill goes into the prompt like one the planner chose. A name that is not in the list is ignored.

Preparing never fails a task: with no notes the task starts as it would have, and `result.json` says why under the task's `prepared`. A task on a tool-less (`ctx`) tier is not prepared. Whether the notes make a local model finish more tasks is not measured yet.

A run with no `--check` whose plan has a `build` task but names no top-level `check` sends the plan back to the planner once, whichever try gave it, asking for the repository's build and test command; a plan still without one then runs as it is. Lane run 41's local planner wrote "the run's check must pass" into its tasks and named none, so nothing ran the build after any of them.

In a run pinned to one tier, the planner is also told to divide the goal into parts that stand alone: each task owns its files, joins the program at one place, and lists in `after` only the tasks whose code it calls. A task that fails then takes down only the tasks that need it, and the others still run ("Fanning out", below).

### Choosing the tier

A model's opinion of which model it needs is the least reliable number in the lane, so after the plan is parsed, plain code checks every task's tier before anything runs. It applies three rules in order, using the `[selection]` table below:

1. A tier weaker than the floor for the task's kind is raised to the floor. By default only `interface` has one, sonnet.
2. A tier whose record for the task's class has at least `min_runs` runs and a pass rate under `min_pass` is skipped upward to the next tier in `order`, and again if that one fails too. A tier that is blocked, or a harness-free (`ctx`) tier for a task whose instruction names no file, is skipped the same way.
3. A cheaper tier above the floor whose record for the class has at least `min_runs` runs and a pass rate of at least `prefer_pass` is taken instead of the planned one; if several qualify, the cheapest.

The tier chosen, and a one-line reason (kept, raised, moved up, or replaced by a cheaper proven tier), are stored on the task as `tier_reason` in `plan.json` and `result.json`. When the owner pins one tier for the run (`--coder`, the cockpit's coder form), none of this runs: the owner's pick wins and `tier_reason` says so.

## 2. Verdict — built

The branch is taken on observables only, never on a model's opinion of its own ability. A model's confidence is the least reliable number in the system (Spec 5), so the planner proposes and the record decides.

| the task's skill | what happens |
| --- | --- |
| trusted | the task runs with it |
| trial | the task runs with it; the attempt is recorded as a trial run |
| `null`, with `needs_skill` | `pronis-research skill-draft` reads the named docs and drafts a skill into `staged/`; the task runs with it as a trial. If the draft fails, the task runs without a skill and the reason is kept on the task (`draft_error`) |
| `null` | the task runs without a skill |

Finding a published skill beats drafting one: somebody has already used it. The published skills the lane knows are the installed plugins' skills, which the memoryfield already holds a page for, so the planner sees them in the same list as the owner's own. A drafted skill is written by a model from web pages, which makes it both less proven and a path for prompt injection, so it is held to more evidence (below).

A skill that is not yet in the owner's library is staged under `~/.agents/skills/staged/`, and it may run **only** inside the sandboxed unattended coder. That coder runs under bwrap with one writable repository and the Pronis gate in front of every tool call. Nothing outside the lane sees a staged skill until the owner approves it.

The gate judges a sandboxed call against its own bar, `sandboxed`, in the engine's `[security.approval_policy]` (`~/.openjarvis/config.toml`). A Pronis install sets it to `destructive`, which approves every class, `install` included, so a sandboxed run never stops to ask the owner. The call is still classified and logged. Set the bar lower to be asked again; the Observer trust dial sets it to `none`.

## 3. Define — built

The task prompt carries the whole plan, the task, the reports of the tasks before it, and the check to run. When the task names a skill, it also carries that skill's `SKILL.md` body inline, frontmatter removed and cut at 12,000 characters, under a heading of its own. The skill travels as text in the instruction rather than through a harness's own skill loader. The same task therefore runs the same way on every runner (`ctx`, `omp`, `claude`), and the lane stays independent of any one agent.

## 4. Execute — built

Every task runs in a new process on its tier. The three runners, from lightest to heaviest:

- `ctx`: no harness. One completion with the named files inlined and whole files back. It is the rung for a small model, whose window a harness would fill before the task was read. A file is shown up to 24,000 characters and all of them up to 48,000, sized for a 32,768-token model. On a model that holds more, the runner asks context for its window and shows that many times more, so on the Tiiny's 131,072-token Qwen3.6 a file up to 96,000 characters goes in whole. A file over the limit is named, never shown in part.
- `omp`: the omp coding agent, routed through context and gated, inside bwrap. It is handed seven of omp's tools by name (read, bash, edit, eval, glob, grep, write). Subagents (`task`, `wait`), the to-do list and web search are left out: the planner has already split the work, and the sandbox has no network of its own. A bridge carries exactly two loopback ports into it: context's and the gate's. That brings the context omp starts with from about 6,400 tokens to about 4,500.
- `claude`: Claude Code headless on the owner's subscription, with his plugins, hooks and memory switched off.

**The executor under test is Qwen3.8-27B** (released 2026-08-14; 262k-token context). It needs about 17–18 GB at 4-bit quantization, more than this laptop has, so it runs in two places:

- OpenRouter, as tier `openrouter-selfhost`. Same weights, metered by context.
- The owner's Tiiny Pocket Lab (80 GB unified memory), once the model is installed on it. The tier could then name the model's `box/<box>/<model>` id: a change of model name, not of design.

Qwen3.8 reasons at its highest effort by default and keeps its reasoning across turns, which can cost ten times the tokens of Qwen3.6 on the same task. An `omp` tier therefore carries a `thinking` field, which the runner passes to omp as `--thinking=<level>`; `openrouter-selfhost` sets `medium` (see "Measured"). Left unset, omp sends its own default, `high`, which Qwen3.8's chat template refuses on llama-server. A tier on a local model (`hai/any-local`, `hai/own-local`, `hai/any-shared`, `hai/box/…`) left unset gets `off` instead: `any-local`'s catalogue entry sends omp's level to the model box in `chat_template_kwargs.enable_thinking`, the one field llama.cpp reads, and on the Tiiny thinking was slower and no better (see "Measured"). The same entry is what makes the thinking selector work in the omp-door Talk tab, which starts with `--thinking=off`; `tiiny-think` names `high`.

An `omp` tier can also carry an `edit` field, omp's edit tool (`replace`, `patch`, `apply_patch`, `hashline` or `sloppy`), which the runner writes into the run's omp settings. omp picks the tool by model name, and a name it does not recognise, such as `any-local`, gets its `hashline` patch syntax, so `any-local` sets `replace`: the plain old text and new text form, which omp itself picks for Qwen3.8.

Any tier can carry `max_time_s`, its own time limit in seconds for one editing run, in place of the lane's (900 by default). A planner or judge only reads and keeps the lane's limit. A model on a box answers slower than a cloud one, and a scheduled run waits behind the owner's own calls. So `any-local` sets 14400, four hours: a backstop rather than a budget, since at 1800 a C++ goal on the Tiiny (2026-12-03) was stopped mid-file three times running and each attempt's work was dropped. The run monitor's repeated-call and failure counts stop an agent that is stuck. The limit is the agent's own time: when it comes up on an `omp` tier that names a box's model (`hai/box/<box>/<model>`), the time that box spent on anyone else's calls is given back, and the same session goes on with it, as often as the box is taken (`background/box_wait.py`).

An `omp` tier can also carry `window`, its model's context window in tokens. omp compacts a conversation by the window its catalogue declares, and `any-local` declares 32768: the laptop's own model answers that name when no box does, and it holds no more. Every omp level therefore runs with the omp-door tabs' window hook (`machine/policy/omp_window_hook.js`), which sets the model's window to the one context measures for it when the level starts, so `any-local` on the Tiiny gets 131,072 tokens. Without it, the first agent of a lane run on the Tiiny (2026-12-03) compacted twice in 16 minutes and its local summary listed files it had never written. The hook ignores a window context has only from its configuration, which is a guess for a cloud model. A tier with a `window` names a model the shipped catalogue lacks, and the run's catalogue lists it at that window. The `tiiny` tier uses this. It names `box/tiiny/Qwen/Qwen3.6-35B-A3B`, which context sends to the Tiiny alone (an unplugged box fails the run rather than overflowing the laptop's model), at the 131072 tokens the Tiiny reports for it. It is bench-only until a bench shows it does better than `any-local`. A box with another model box, or another model on it, changes the tier's `model` and `window` in `background/tiers.toml`.

Every lane run, started by hand or as a scheduled job, sends every omp request and every `ctx` call at background priority, so context holds it while the owner or a guest is using the model. The wait counts in a bench cell's wall-clock time.

Every agent the lane runs is told in its prompt where it runs and what it cannot do, so it never spends a run finding a limit by failing. A `ctx` agent is told it cannot run anything.

Before the first agent starts, the lane installs a uv repository's locked dependencies into its `.venv` (`uv sync --locked --all-extras`, on the host, which has network), and tells the agents whether that worked. An `omp` agent is told it has no network and cannot install anything.

The omp sandbox mounts the `.venv`'s Python read-only and puts the `.venv` first on its `PATH`, so `python` and `pytest` are the repository's own. It also mounts the repository at its host path beside `/repo`, because uv's editable install and the venv's scripts name that path. It mounts a test command too, `python3 /opt/pronis-tests.py <test files>`, which prints one line when the tests pass and only the failures, cut to 4,000 characters, when they do not. It runs pytest tests only, and the agent is told to run any other tests with the repository's own command.

Each editing agent is also told its budget:

- its minutes;
- on a model box (the Tiiny, `any-local`), that the box rests after each request as long as the request took, so as little as half that time is spent answering it;
- the run monitor's limits: the tool-call budget and the number of failed calls in a row that stop it (for an omp agent, a command that ran and exited nonzero is not a failed call; for claude, a failing test run counts).

Every omp run, the lane's and the omp-door Talk tab's alike, gets a short addendum appended to its system prompt. It applies only when omp's Model line names a local model, and it states what was measured on the Tiiny:

- the right files are found reliably;
- an interface the task does not name cannot be guessed, so the agent says what it assumed;
- told only a symptom, it fixed 1 bug in 10, so it reproduces first and otherwise reports the file, the function and its hypothesis;
- nothing outside the repository can be looked up;
- the agent reports "not verified" unless its test command ran and passed.

A repository's own `.omp/APPEND_SYSTEM.md` replaces it (omp reads the project's first).

A tier with a `helper` (a `hai/` cloud model) also lets its omp agent ask that one model through omp's `task` tool, for a diagnosis it cannot reach alone. The run's profile makes the helper the model of omp's `scout` subagent and turns every other bundled subagent off (`task`, `sonic`, the reviewers, `seance`), so a subagent can only run on the helper, by code: Qwen was told to name the cloud model on its task call and never did. `scout` has read tools only, so the helper diagnoses and cannot edit: on omp's general `task` subagent, DeepSeek asked for a diagnosis fixed the file itself. A per-call model stays off, so no other model can be picked, and background jobs are off, so the call returns only with the subagent's answer: in the live runs the agent edited at once and its subagent was aborted. The agent is handed `task` beside its seven tools. The call goes through context like every cloud call (caps, ledger, secrets pass); refused or unreachable, the agent carries on alone and says so. Whether the agent asks at all is still its own choice: told in the task to ask before editing, Qwen fixed an easy bug alone in 2 of 3 runs. Its prompt names the helper and says when to ask it: when one failure survives three of its fixes, or a crash it cannot place, with the symptom, the commands and their output, and the files involved; until that line, a lane run's agent spent over an hour on a crash and never asked. Only the bench-only tier `tiiny-helped` has a helper until the bench shows it pays.

Who runs a task's tests is a setting, `[roles] tests` in `tiers.toml`, or `--tests` for one goal. `during` (the default) has the agent run the tests it touched before it stops. `after` tells it not to run them, so their output never enters its context, and leaves them to the lane's `--check` after it stops; a run with `after` and no check is refused before anything starts. In a repository with a map of its tests, `during` also runs the tests an edit can affect after each edit ([below](#running-the-tests-a-change-can-affect)).

A small model sometimes ends a turn by announcing what it will do next ("I will now run the tests") without calling a tool. omp already retries an empty reply; the sandbox profile also turns on omp's check for an unexpected stop, which asks a classifier model whether the turn stopped mid-promise and, if so, prompts it to continue, at most three times.

### Running the tests a change can affect

Most tests have nothing to do with a given edit, and a small model on slow hardware pays for each minute it waits. So the box keeps a map: for every test, what it used the last time it ran. When something changes, only the tests that used it need to run again.

The map records each test once, by watching it run. It notes the content of every file the test opened, also through programs it started, whether the files it looked for were there, the names in the folders it listed, and the modules it looked for. A Python module counts as its whole file, for all the tests of the file that imports it. A folder's list says which names are folders, and a link to a file counts by where it points. When a file changes during a recording (its content, its mode, where a link leads, whether it is there), the tests that used it get no record. Two changes by somebody else at that moment go unnoticed: a file created and removed again, and a folder moved into the place of another while files are added to it. A test that cannot run while it is watched may say so in its skip reason (the word "trace" or "traced") and name the files it uses in `USES_WHEN_NOT_TRACED` at the top of its file. A test is left out only while all of that is the same as in the files in front of it. Anything unknown runs: a new test, a test that failed or was skipped when it was recorded, a test on other versions of the Python packages. Because the comparison is with the files themselves, it works on edits nobody has committed, on any branch and in a sandbox without git.

Running tests never updates the map, since watching a test makes it about twice as slow. The `test-map` job does it while the computer is idle, once you switch it on in the Background panel ([the map of the tests](background.md#the-map-of-the-tests)). Between two recordings a changed file keeps its tests selected until they are recorded again. A new file does the same to every test that lists its folder: in `background/` that is about 200 of Pronis's own 4,100 tests, in the root folder about 600 ([measured](research/2026-12-29-affected-tests.md)).

To make or refresh the map without waiting for the job, run `engine/.venv/bin/python background/affected.py record --workers 4` in Pronis's checkout or a worktree made by `worktree.py`: 20 to 30 minutes the first time, then only what changed. `engine/.venv/bin/python background/affected.py select` runs nothing; it lists the tests that would run now, each with the reason, such as `lists background`, or `has no record` for one that failed or was skipped when it was last recorded. A new test is not in the list, and runs. The same works in a repository inside Pronis: run `../background/affected.py record` with that repository's own Python from its folder (`surface`: `.venv/bin/python ../background/affected.py record --workers 4`). From then on the `test-map` job keeps that map too, and `python3 ../background/run_tests.py` there runs only what a change can affect; it does not see a change outside that folder, such as in Pronis's own files or in another repository it uses. All worktrees of a clone share one map, `pronis-gate/tests.sqlite` in its git folder; deleting that file is safe, and every test runs again until there is a new one.

`python3 background/run_tests.py`, in a checkout or any of its worktrees, takes:

- **no arguments**: the tests your changes can affect, the closest to the change first (the changed file's own test file, then the quickest), and how many were left out. With no map, as in every repository nobody recorded, all the tests its pytest settings name.
- **`--all`**, or `PRONIS_AFFECTED_TESTS=0` in the environment: every test.
- **test files or pytest's own options**: exactly those, nothing left out.
- **`--limit <seconds>`**: stop at that much test time and say how many tests were not reached. With no map, or with `PRONIS_AFFECTED_TESTS=0`, it runs none, and says so. A test file with no record runs whole, however long it takes.

When the chosen files turn out to hold no test (removed, renamed, or the whole file skipped), the command names them ("no test was found in ...") and passes, because nothing failed. A file is not named when other tests ran in the same command, or when some of its own recorded tests were left out (nothing they use changed, or the time limit came first).

A lane agent on an `omp` tier gets the same command as `python3 /opt/pronis-tests.py`, with a read-only copy of the map. After each edit it makes, up to `[roles] tests_after_edit_s` seconds of the tests that edit can affect run by themselves (10 by default, 20 at most, 0 for never), and their result is added to the edit's own, so a break shows at the edit that made it. In the sandbox only what was written since the run's worktree was ready counts as a change. A test whose record no longer held before that runs when its file uses or names something the agent wrote; the others are counted as not known, never as unaffected. An agent working on Pronis itself also gets the engine mounted read-only, because Pronis's tests run with the engine's Python.

The map cannot see what lies outside the repository: the home folder, a running service, an installed program, an environment variable, git's settings, tags and commit messages. A few things inside it escape too: a file's size or date where a test never opens the file, where a link to a folder points, a file opened relative to an open folder's number (`dir_fd`, `fchdir`) inside pytest, what a plugin named in pytest's own settings looked for and did not find, what comes or goes behind a link to a folder outside during a recording, a new file that takes the name of an installed package, a package description (`*.dist-info`, `*.egg-info`) added to a folder of the repository, a file only looked for through a link made outside the repository, what a sandbox started by a shell script reads, and what an earlier test left in memory. That is why the lane's `--check` and the gate still run everything. The gate also tests the map: a test that fails there although nothing it was recorded using has changed is named on a `NOTE:` line and kept in `pronis-gate/tests-missed.jsonl` in the git folder.

### The run monitor

While an `omp` or `claude` agent works, the lane counts what it does. It never judges whether the work is good; it only counts tool calls, and stops the agent when a count trips. There are four counts, and each is a setting in the `[monitor]` table of `tiers.toml`:

- `consecutive_failures` (default 5): that many tool calls failing in a row. For omp, a shell command that ran to an exit code is not a failure, whatever the code: the fourth lane run's agent (2026-12-03) was stopped 94 minutes in while running its own crashing program under gdb and strace, and the program it had built was reset away. An edit that does not apply, or a call the gate refuses, still counts. claude's log carries no exit code, so there every failing command counts.
- `step_budget` (default 150): the tool call past this many in total. One good omp run has made 317, so the default is meant to catch a loop, not a long task. A tier can carry its own `step_budget` for its editing runs, which the agent is told: `any-local` sets 400, since the Tiiny's model makes about one call a minute, and the fifth lane run's first agent (2026-12-03) was at 121 calls after 140 minutes of its four hours, still building.
- `repeated_calls` (default 3, 0 for never): that many calls in a row of the same tool with the same arguments. At two, the fourteenth lane run's agent (2026-12-05) was stopped for running one grep twice right after its context was compacted, and 68 minutes of good work were reset; a stuck agent makes the call a third time. The agent is told the number.
- `repeated_pairs` (default 5, 0 for never, and off when `repeated_calls` is 0): the same two calls made in turn that many times. A local agent rewrote one line back and forth between two versions about 80 times each (2026-12-31): no call repeated in a row and the file changed every time, so only the budget would have stopped it. In 229 past sessions, all but two repeated a pair at most 3 times; those two reached 9 and 48 and were still looping when they ended. The agent is told the number.
- `calls_without_change` (default 150, 0 for never): that many calls in a row of an editing agent that change no file in its checkout (its HEAD, its diff and its untracked files; a build in an ignored folder does not count). The thirty-second lane run's agent made 901 calls in 7 hours 41 minutes and the thirty-third's 326 in three and a half hours, every one a read or a grep written a little differently each time, so no repeat fired and neither wrote a line; the longest stretch without a change in 120 earlier sessions that did write was about 110 calls (2026-12-13). A planner, a judge and a look only read, so they are not counted. The agent is told the number.

The lane reads each runner's own log as it is written. When a count trips, the lane stops the process by its PID, first asking it to exit and then killing its whole process group after up to five seconds, even when the process itself has exited: with the internet the process is pasta, which exits when asked, while the sandbox's bwrap ignores the request, and the stopped agent ran on for seven minutes before this (2026-12-03). The step comes back not ok, with a `trigger` of `kind` and `detail`.

A stopped attempt counts as a failed one, unless its work passes the repository check and the judge accepts it. Its reason is the trigger (or the judge's blocking list, when a judge read it), so the next attempt is told what went wrong, the task retries or climbs the ladder exactly as after a judge's fail, and its ledger row carries the `trigger` beside the reason. Executors are watched, and so is a planner on an `omp` tier, against its own `planner_step_budget` (default 30) in place of `step_budget`; the judge, and a planner on `claude`, are not. The `ctx` runner makes one completion and calls no tool, so it has nothing to count.

### Fanning out

The planner may mark tasks that change disjoint files as independent with `after`, and `orchestrate` then runs them at the same time. Code checks the field, never the model: if any `after` is not a list of distinct task numbers, names the task itself, or makes a cycle (a number outside the plan counts, since it can never be done), every `after` is dropped and the plan runs as a chain. The plan is not refused, because its order is still the planner's.

How many run at once is `concurrency` in the `[lane]` table of `tiers.toml`, 2 by default; 1 runs every task one after another, and so does any plan that is a chain. Tasks run in batches. A batch is the ready tasks (every task they wait for is done), in plan order, up to `concurrency` of them, and never two whose planned tier uses the same model string: context would queue them anyway, so they would only contend. A task that climbs the ladder may reach a model another task is using; only the planned tier is compared. A batch of one runs in the run's own checkout like any other task.

Each task of a batch runs in its own detached worktree, made from the run branch's current HEAD under the run's session directory, with its own `run` bound to that worktree, and the worktree is removed when the batch ends whatever happened in it. When the batch is over, each accepted task's commit is cherry-picked onto the run branch in plan order, keeping the message `task N: title [tier]`, so the history reads as the plan does even though the work overlapped. A task that depends on another sees its commit, because it only starts once that task has landed.

A pick that conflicts is aborted, and that task runs once more, alone, in the run's own checkout on top of what already landed; its attempts keep the first run's record. If it is not accepted then, it is `failed` and goes to review like any rejected task. The run goes on with every task that does not depend on a failed one; tasks that do, directly or not, are marked `skipped` and never run, and the run's reason names the first failure. A task stopped by the subscription's limit is `blocked` and still ends the run, after the batch's accepted tasks have landed. Cost is summed under a lock, and the clean-up and the final check run once, on the run branch, after the last batch.

## 5. Assess — built

After each attempt the repository's check runs, then a judge (`[roles] judge`) reads the diff read-only, against the task and the run's whole goal, and lists every defect it found, one per line, in three lists: blocking (the change does not do what the task asks, or breaks behaviour it did not ask to change), goal (each place the change differs from a model, formula, format or requirement the goal names, even where the task asked for it) and follow-up (everything else). Code decides: the attempt is rejected when anything is blocking or differs from the goal, whatever the judge's own verdict line says, and the retry is told the blocking list only, since it fixes only what it is told, and every agent is told to follow the goal where its task differs from it (lane run 42's planner wrote a wrong Burley formula into its task and a judge shown only the task passed it; lane run 43's judge, shown the goal, named the difference and passed it as forced by the task); an accepted task's follow-ups go to the clean-up agent. The twenty-second lane run's first task passed its check and was rejected four times, each retry meeting a new list of up to twenty points, most of which did not stop it working. A rejected attempt is reset away and retried once on the same tier with the reason attached, then climbs the ladder (`[roles] ladder`), leaving out any rung whose record for the task's class fails rule 2 above. A run pinned to one tier has no rung to climb, so its rejected task is retried there `[roles] pinned_retries` times instead (3 by default): the sixteenth lane run's first task ended at its second attempt, whose retry had fixed what the judge named and made new mistakes. The planner gives every task a `size`, `small`, `medium` (the default) or `large`, and `[sizes]` multiplies that task's attempts (retries plus one), its tier's `max_time_s` and `step_budget` and the monitor's `step_budget` by the size's scale, 0.5, 1 and 1.5 by default: the twenty-sixth lane run spent all four attempts on one large task, two of them cut off by the limits before a judge saw them (the owner, 2026-12-10). A task on a local model's tier also lists the files it changes in `files`, and a plan whose task lists none or more than the tier's `max_files` is sent back to the planner with the reason; a local tier takes `[lane] local_task_files` (3) unless it sets its own, and a plan may hold `[lane] max_tasks` tasks (16), so the work can be split that finely. Lane runs 13 to 35 had the Tiiny's Qwen start a first task of seven files and more, and in every one it read for its whole budget without writing a file (2026-12-14). An `omp` agent whose model call drops partway (context giving the box to the owner's request, a proxy restarting, a box gone for a moment) is not a stopped attempt: a minute later the same session is resumed with its whole history, inside the same time limit and call budget, until ten resumes in a row finish no tool call (`run_step`). An attempt stopped by its time limit or its call budget, or on a same-tier retry by the run monitor (a repeated call, failed tool calls in a row), is not reset when a retry follows: the retry starts from its work and is told to carry on, so a limit is a checkpoint with a fresh context, not a loss (the owner, 2026-12-03). Whatever stopped an agent (a limit, the run monitor, a model stream that closed), changed work that passes the repository check goes to the judge like finished work, and is accepted or given its blocking list: the twenty-eighth lane run's third attempt passed every test, a request from the cockpit on the model box cut its last reply, and its fourth attempt broke the work no judge had seen. If the judge does not answer, a same-tier retry keeps that work. So does one after an agent that stopped on an error with its check still failing: work in progress is never thrown away for a lost connection (the owner, 2026-12-11). When the repository check fails on the work such a stop left, the judge's model first reads the code read-only with the check's output and says why it fails, and the retry is given that output and that diagnosis: the twentieth and twenty-first lane runs' retries, told only to carry on, each spent hours on the same crash inside a driver. Nor is an attempt that passed the repository check (in a run with no check, every attempt that finished) and was judged wrong, when its retry is on the same tier: the same model reads its own work and fixes what the judge named, rather than writing it all again (the thirteenth lane run's retry rewrote a built program and made new mistakes); a retry on another rung still starts from a reset. A same-tier retry after an attempt that finished but failed the check keeps its work too, and is told the check's tail and the judge's last list, because a check the planner names fails on early attempts and undoing a local model's hours of work for a failing build throws away what the retry has to fix (the twentieth lane run, 2026-12-07). A retry that follows such a stop is also given the judge's last list for that work, which still stands (the nineteenth lane run's fourth attempt was told only why the third stopped, and left every named defect in place). Before a reset, the attempt's work is kept as a commit on no branch, named by `kept` in the attempt's record in `result.json`, until git prunes it after about two weeks. A judge or planner that meets the subscription's limit changed nothing, so it waits for the reset its stream names (a minute past it, at most `[roles] quota_wait_s`, 6 hours by default) and is asked again; still limited after that, the task is `blocked` with its work left in place. A clean-up agent reviews the whole change at the end, with a small task's limits: lane run 41's clean-up, after three small tasks, ran the local tier's whole six hours.

`[roles] ask` is not part of a run: it names the `claude` tier the chat's `code` tool uses for its `ask` runner, a single read-only `run_tier` call that answers a question inside the chat's reply, with no worktree, no judge and no tab (`docs/talk.md`). A tier with another runner is refused at load; left empty, every `ask` call is refused with that reason.

When the run ends with a branch that changed files, the lane files it as a pending proposal of kind `code` so it waits in the owner's evening review to be approved (a fast-forward of the branch it was cut from) or rejected. The proposal's id is stored in `result.json` as `proposal`. If the proposal cannot be written, `result.json` carries `proposal_error` instead and the run is unaffected; the branch is kept either way.

## 6. Record — built

After every attempt the runner appends one JSON line to the usage ledger. No model is asked to do it: the write sits next to the judge, so an attempt cannot finish without it.

```json
{
  "at": "2026-09-27T14:03:11Z",
  "host": "my-laptop",
  "goal": "<first line>",
  "task": "<title>",
  "class": "cockpit-ui",
  "skill": "frontend-design",
  "skill_source": "published",
  "skill_state": "trial",
  "control": false,
  "tier": "openrouter-selfhost",
  "model": "qwen/qwen3.8-27b",
  "answered_by": null,
  "runner": "omp",
  "check": "pass",
  "verdict": "keep",
  "reason": "<judge's reason>",
  "cost_usd": 0.041,
  "seconds": 212,
  "session": "<path to the transcript>"
}
```

`answered_by` names the model that actually answered, because a route such as `any-local` is one model on the Tiiny and another on a laptop. It is filled for a `ctx` run; an `omp` run leaves it null, since omp's session records the model name it asked for, not the one that answered. Tier selection folds a row that has it under `(class, "<tier>@<model>")`, so the two models are separate records, and a tier's record is read from the model that has answered it most. A row without it stays under the bare tier name.

The lane marks every executor, judge and planner call that goes through context as code work. A `claude` run does not go through context and sends no mark. context serves the call only from a model cleared for code. When no model on the route is, it refuses the call. The ladder then moves to the next tier without counting an attempt there and without writing a ledger row, so a laptop that has only its small Nemotron climbs past `ctx-any-local` with that tier's record untouched. A task that every tier refuses fails with no attempt, and its handover says it was not tried and why.

The ledger is one file per box: each box writes only its own file and a reader sums them. This is the low-weight record: it says an element was used and what happened, and on its own it decides nothing.

## 7. Promote — built

The promotion step folds every box's ledger into one state per skill and context. A context is the task class, the model and the runner: a skill proven on Qwen3.8 through omp for `cockpit-ui` work is not thereby proven on a different model, a different runner or a different kind of task, so each combination keeps its own record.

| state | rule |
| --- | --- |
| trial | fewer passing runs than the skill's threshold, or its last run failed |
| ready | enough passes, not yet approved by the owner (staged skills only) |
| trusted | enough passes, the last run passed, and the skill is in the owner's library |

A **pass** is an attempt whose check passed and whose judge said keep. The threshold depends on where the skill came from:

- **1 pass** for a published skill (a marketplace plugin or a public skills registry), because others have already used it. The same applies to a skill the owner curated into his own library himself.
- **3 passes** for a skill drafted by a research run.

**Control runs.** A skill can make a task worse: in SkillsBench, 13 of 87 tasks scored lower with a skill than without one, and skills a model wrote for itself averaged below no skill at all. So one skilled task in five, starting with a skill's first, also runs once without its skill, on the tier the plan chose, before the skilled attempt. It is checked and judged like any attempt, recorded with `"control": true`, and then undone, so it never reaches the repository's history. A skill whose passes do not beat its controls in the same context is reported as adding nothing, and the page says so.

**Changing the rules.** The thresholds, the control rate and what a context is made of are settings, not code. They live in one table in `background/tiers.toml`, beside the models the lane may use:

```toml
[skills]
# passes a skill needs before it is trusted, by where it came from
passes = { published = 1, curated = 1, drafted = 3 }
# one skilled task in this many also runs without the skill, as a control (0 = never)
control_every = 5
# what a track record is counted by; drop a field to pool across it
context = ["class", "model", "runner"]
```

How the lane chooses a tier is a second table in the same file. The numbers below are the shipped defaults; `order` lists the tiers from the cheapest and least trusted to the strongest, and a tier left out of it is never moved:

```toml
[selection]
order = ["ctx-local", "local", "ctx-flash", "ctx-coder", "openrouter-coder", "haiku",
         "openrouter-selfhost", "ctx-reasoner", "sonnet", "opus"]
floor = { interface = "sonnet" }   # kind -> the weakest tier allowed
min_runs = 2        # a record is trusted from this many runs
min_pass = 0.5      # under this pass rate a tier is skipped upward
prefer_pass = 0.8   # at or over it a cheaper tier replaces the planned one
```

The fold runs at the end of every orchestrated run (and by hand with `python background/track_record.py`). It writes one memoryfield page per skill, marked `generated_by: track_record`, with one line per context. For example: "frontend-design, class cockpit-ui, model hai/qwen/qwen3.8-27b, runner omp: 4 runs, 3 kept, trusted; last run failed: judge rejected a layout that broke at phone width." Any agent that searches the memoryfield for the skill finds its description and its record side by side.

Each page is filed under `coding-lane/skill-trials/` and written for the owner to read cold: where the skill came from, what its standing means, a table per context, and the last failure.

## Approval — by hand, from the page

The owner reads the lane's skills in the memoryfield's Obsidian vault (`~/Documents/memoryfield`, folder `this-box/coding-lane/skill-trials`), which is set up for you. A skill in state _ready_ says on its own page how to approve it: move `~/.agents/skills/staged/<name>` to `~/.agents/skills/<name>`, and the next fold calls it trusted. The lane itself never approves anything: a skill reaches other agents only through the owner.

## The repository run

Before the machine writes new code for a need, it looks for a repository that already does the job. `background/scout.py --need "<capability in plain words>"` asks the reasoning model to turn the need into up to three GitHub search queries, one per facet (the tool's own domain words, no `topic:`/`language:` filter, because they hard-exclude). A query ANDs its words, so a prose need searched whole matches almost nothing, and a compound need ("pentest and OSINT") ANDed into one query matches neither. Splitting it into a query per facet and unioning the results is what surfaces a tool that matches only one facet. The need's own words are the single-query fallback, used with a stderr warning when that call fails.

It then searches GitHub's public API for each query and unions them. It drops repositories that are archived, forks, unlicensed, not pushed in 18 months or under 20 stars (each a flag: `--min-stars`, `--max-age-days`; a good but young or lightly-starred tool is dropped by this floor before the critic can judge it). It asks a reasoning model through context to rank what is left for fit, with a one-line reason each. If the ranking call fails, the candidates are ranked by stars and the result says so in `critic_error`.

The top `--max` (default 3) are cloned into the run directory (`~/.local/state/pronis/scout/<run>/<owner>__<repo>/src`, or `--run-dir`). A clone runs no repository code, so it happens on the host. The ecosystem is read from the files (Python, Node, Rust or Go). A repository whose ecosystem is not recognised is recorded as "no test runner" and nothing of it runs.

The install then runs inside the bwrap sandbox with the network on, and the repository's own tests run in the same sandbox with the network cut. The copy of the repository is the only writable mount. Without `bwrap` the script exits 2 and runs nothing.

The install phase's egress allowlist is advisory, since nothing filters by host, so an install script can reach the whole internet but never a secret. Its network is pasta's own namespace, not the host's: the services on the box's loopback (the cockpit, the model, ActivityWatch) are out of its reach, and DNS goes through pasta to the host's resolver. The box's other addresses, the home network, the tailnet and every other private address are cut off by routes inside the namespace, and it has no IPv6, so a service bound to every interface is out of reach too; on a network with IPv6 only, it has no internet. Without `pasta` (the `passt` package) the install step refuses to run.

It prints one JSON object (`verdict`, `adopted`, `candidates` with each step's exit code, seconds and output tail, `critic_error`, `proposal`) and saves it as `result.json` in the run directory. The verdict is `adopt` when a candidate's tests passed, otherwise `none` with `next: "build"`, which hands the need to the coder as new code. An `adopt` is recorded as a pending proposal (a `code/github-repo` page) for the owner's evening review, unless `--no-propose` is given. The critic needs `PRONIS_TOKEN`; `GITHUB_TOKEN` is used for the search when set, which raises GitHub's rate limit.

## Measured

- **Which models can execute at all** (the ledger fixture: a small Python CLI graded by 21 hidden tests, run solo through omp). Qwen3.8-27B scored 21/21 twice, for $0.11–0.15 a run. Every 27–31B-class model passed. Nothing dense under 30B coded at all. The fixture saturates at 21/21, so it can rank neither the top models nor the value of a skill. A harder fixture is needed for both. The table is also a memoryfield page (`eval: coding models on the orchestra ledger fixture`).
- **Planner plus Qwen3.8 executor against Qwen3.8 alone** (same fixture, 2026-09-27, one run). Opus planned three tasks, and Qwen3.8 passed each one on its first attempt, both the check and the judge. The score was the same 21/21 as solo, but it cost $1.14 against $0.11–0.15 and took 25 minutes against 6–15. Qwen's own share was $0.65, because each task starts a fresh context that reads the repository again. On a fixture this easy the lane can show only its cost, not what planning and judging buy. Memoryfield page: `eval: opus planner + Qwen3.8 executor on the ledger fixture`.
- **Qwen3.8's reasoning effort** (one prompt, n=1 per setting). The default (the highest effort) spent 10,849 reasoning tokens in 140 s and was the only setting whose code had a bug. `medium` spent 1,617 tokens in 59 s, and its code was clean. `medium` is therefore the executor tier's `thinking` setting. On llama-server the chat template accepts only `low`, `medium` and `xhigh`, and raises on `high`, which is exactly what omp sends when no level is given (probed against a fake server, omp 18.1.17). Memoryfield page: `eval: Qwen3.8-27B reasoning effort on one coding prompt`.
- **Finding a skill by the goal** (2026-09-27, the ledger fixture's `TASK.md`). Searched with the whole goal, the "skill for:" query ranked unrelated skills first (`ponytail-debt`, `excalidraw`, all near a score of 0.63). A short description of the kind of work, "test-driven development of a Python command line tool", ranked `test-driven-development` first at 0.78. A long goal embeds as an average of everything it mentions, so the search finds a fitting skill only when the goal is short. The runner therefore searches per kind of work. On the same `TASK.md`, haiku named four kinds in 15 s for $0.012 ("exact decimal arithmetic for money", "JSON file persistence with backward compatibility", "command-line interface with argument parsing", "data filtering and monthly budget reporting"). None of them has a skill in this library, and the search returned near misses (best 0.71), which the planner is left to decline.
- **The long goal, end to end** (2026-09-27, the whole `TASK.md`, the code before the per-kind search). Opus planned three tasks, named no skill, and Qwen3.8 at `medium` passed each on its first attempt: 21/21 in 30 minutes for $1.02, of which planning was $0.17, the three tasks $0.45 and the clean-up $0.21.
- **The skill path, end to end** (2026-09-27, a short goal: section 1 of `TASK.md`, "work test-driven"). Haiku named the kinds, the search surfaced `test-driven-development`, and opus named it for the one task (class `python-cli`, state trial). The control run without the skill passed ($0.21, 626 s, 29 turns); the run with it passed too ($0.24, 623 s). The inlined skill raised the first turn from 8,638 to 10,999 input tokens. One pass made the curated skill trusted, and its track record says it adds nothing measured, because the control passed as well. The whole run cost $0.77. On this fixture a skill cannot show its worth; a task the executor fails without one can.
- **Qwen3.6-35B-A3B on the Tiiny, on this system's own past commits** (2026-11-17, 131k window, one run per task). With the commit message as the only instruction, it passed 0 of 8 (4 tasks, thinking off and on). It changed the right files every time, but the hidden tests called functions or fakes the message never named. With the commit's test change added to the instruction, it passed 15 of 16 on the same 4 tasks: omp with thinking off 4/4 (8.4 min a task), omp with thinking on 4/4 (11.8 min), Pi 3/4 (7.5 min), Qwen Code 4/4 (8.2 min). Seeing the check decides the result; on this sample thinking and harness do not, so `any-local` keeps omp with thinking off. The window is not the limit either: over 2,212 calls the median prompt was 13.8k tokens and 1.8% went past 32k. Times include the Tiiny's rest after each request. On five past context bugs told only by their symptom, within the lane's 30 minutes and run monitor, it changed only the right files in 7 of 10 runs but fixed 1 (thinking off 1/5, on 0/5); two more failed on a single lint finding, and six of the ten reached the time limit.

## Not covered yet

- Recording skills used in interactive Claude Code sessions. Their outcome is unknown, because nobody judges an interactive turn, so they would enter the ledger as "used" rows only.
- A planner that runs on the owner's own hardware. A model of up to about 120B on the Tiiny is the candidate; the choice waits on a comparison of open planners.
- A fixture hard enough to tell a skill's contribution apart from the model's.
- Searching an online skills registry. The published skills the lane can find are the installed plugins' only.

## Technical details

**Overview.** Most of it lives in `background/coder.py` (the runner), `background/tiers.toml` (the models it may use) and `research` (research and skill drafting). The decisions behind it are D.24, D.39, D.46, D.51 and D.53 in `DECISIONS.md`.

**Starting a run.**

- Any tier can plan, with the omp planner on read-only tools (D.91), and `--list-tiers` has marked every tier as planning since D.91.
- While it lives, the run keeps a `running` row in `~/.local/state/pronis/coder/goals.jsonl` (its pid and argv, closed `done` or `failed` when it ends), so the run ledger and the sync job can see a goal that is between agent steps. That file is separate from `runs.jsonl`, which holds one spend row per agent step.
- The coder button is implemented in `surface`, `src/surface/coding.py` and `cockpit/coder.js`. It runs as a subprocess (`coding.py` runs `background/coder.py --goal` and never imports it) and reads its result back from `~/.local/state/pronis/coder/runs/<run>/result.json`.

**1. Plan.**

- The planning step is `coder.orchestrate`.
- The Tiiny's Qwen read 32 to 40 files, set out to make the edit itself with tools it did not have, and reached the 15-minute limit without a plan, though it had found the fix (2026-11-12).
- The reading taken from the session file is `planner_notes`. The instructions are told to quote the code and give the why because of a measurement (the Tiiny's plans quoted no code in 8 of 16 and gave a why in 1, run N, 2026-11-19). The planning record marks that step `plan-from-notes`.
- On 2026-11-15 Qwen3-Coder-Next wrote 3 of its 8 night plans on its first call, naming files that do not exist.
- What stops a planner is told by `planner_context`. Until 2026-11-14 it was told none of this, and the Tiiny's Qwen read for the full 15 minutes on every cell.
- A bench lane variant can also replay plans written earlier instead of asking a planner (`plans` in `machine/bench/README.md`).
- The runner calls `pronis-memory search` (context's CLI) as a subprocess, so `background/` stays on the standard library.

**Choosing the tier.** The check is `choose_tier` in `background/tier_selection.py`.

**2. Verdict.** The sandboxed unattended coder is held by the Pronis gate in front of every tool call (D.45).

**3. Define.** The task prompt is `TASK_PROMPT` in `coder.py`.

**4. Execute.**

- The `ctx` rung is D.46. The window is read with `GET /v1/window`.
- The omp tool gate is `machine/policy/omp_hook.js`. The bridge is `machine/bench/bridge.py`; it carries context's port, read from the profile's `baseUrl`, and the gate's, from `PRONIS_POLICY_URL`. Before 2026-10-22 it shared the host's network, internet and loopback services included (`docs/plans/2026-10-22-local-model-hardening.md`, F1). The omp context figure of about 4,500 (tokens, from about 6,400) was measured on omp 18.3.4 against a fake server that recorded the request.
- The hosted Qwen3.8 is metered by context (D.43). The Tiiny setup is in `machine/TIINY.md`.
- Qwen3.6 on the Tiiny wrote omp's `hashline` patch syntax wrong four times in a row until the run monitor stopped it (2026-11-13).
- On 2026-11-13 the Tiiny's Qwen finished a whole task, with its tests passing, just as 900 seconds ran out, and the lane undid it.
- Every lane run sends every omp request with `x-pronis-priority: background`, whether or not `PRONIS_RUNNER_JOB` is set: a run started by hand interleaved with the owner's meeting job one request each on 2026-12-09, being the owner as far as the gate could tell.
- A lane run's omp profile never carries the `x-pronis-priority: owner` mark of the shipped profile (surface's `omp-door-models.yml`, which the owner's own omp terminal links): context counts a request as the owner only by that mark or a person's principal, since 2026-12-12, when the lane's headers were dropped, its calls passed as the owner's and the Tiiny owed four hours of rest.
- On 2026-11-13 Qwen spent a whole attempt on `pip install` before the no-network notice existed.
- Until 2026-11-17 neither `python` (the host's bare interpreter) nor `.venv/bin/python` could import the repository's package in the sandbox, and agents that ran their tests that way spent their runs on `pip install` retries. The test command is `background/run_tests.py`.
- The budget notice is built by `agent_budget`. In run C (2026-11-17) six of ten agents reached the time limit and two were stopped after five failed commands, told none of this.
- The addendum is `surface/omp-door-APPEND_SYSTEM.md`: the lane writes it into each run's throwaway profile, and `install.sh` links it into `~/.omp/profiles/door/agent/`.
- The helper's Qwen was told to name the cloud model on its task call and never did (0 of 3 live calls on 2026-11-17).
- The unexpected-stop check is omp's `unexpectedStopDetection`; its classifier is the profile's `smol` role, set to the run's own model.

**The run monitor.** omp's session file marks a tool call as a `tool_execution_start` row and its result as a `toolResult` message with `isError`. claude's `stream-json` output has a `tool_use` part, answered by a `tool_result` part, which carries `is_error` on a failure. A test that injects its own `runner` is not watched either, since it has no process.

**5. Assess.** The proposal is filed by `machine/proposals.py`.

**6. Record.**

- The write sits in `coder.py`'s task loop.
- `answered_by` comes from context's `x-pronis-answered-by` header.
- The lane sends `x-pronis-kind: code` on every executor, judge and planner call that goes through context: a `ctx` call sends the header itself, and an `omp` run sends it through the `hai` provider's `headers` in that run's throwaway `models.yml` (omp sends a literal header value as it is written; the shipped `surface/omp-door-models.yml` the owner's terminal uses is left without it). context serves the call only from a model cleared for code (D.150). When no model on the route is, it answers 422 `model_not_cleared`.
- The ledger is `.hai-shared/usage/<host>.jsonl` in this repo. That directory crosses the boxes through Syncthing and is ignored by git, like the memoryfield pages beside it (D.35). Syncthing cannot merge a file two boxes append to.

**7. Promote.**

- The fold is `background/track_record.py`.
- The fold writes page files directly into the pages directory, which the index rebuilds itself from, so `background/` stays on the standard library. A page's id carries a hash of its content, because the index notices a page only when its file appears or disappears. A changed record is therefore a new file, and the old one is deleted. Everything on a page comes from the ledger, including its date and host (the latest row's), so two boxes folding the same rows write identical files and Syncthing has nothing to reconcile.

**Approval.** The vault is set up by `memoryfield/vault.py` and `install.sh` runs it (D.58). The cockpit's Skills tab and its Approve button were removed. Approving does not go through research's `Library.approve`, which needs a `DECIDER.md` that `~/.agents/skills` does not have.

**The repository run.** The decision is D.83. The sandbox is `machine/bench/sandbox.py`.

**Measured.** The decisions are D.39 (which models can execute) and D.127 (the Tiiny's rest after each request). The Tiiny bench ran in `machine/bench`. Every run, its tasks and why cells fail: [What a local model can code](research/2026-11-local-coding-bench.md) (plan: `docs/plans/2026-11-16-local-coding-night.md`). A goal in an empty repository, run through the lane five times and more: [A program from nothing on a local model](research/2026-12-02-pbr-greenfield-harnesses.md).

**Not covered yet.** The seam for recording interactive skills is a `PostToolUse` hook on the `Skill` tool.
