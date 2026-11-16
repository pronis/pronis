# machine/bench — measured, not assumed

## Does bwrap actually run here? (Bench X0, measured 2026-09-06)

Yes, and the recorded blocker that said otherwise was a misreading.

Measured by hand from an unsandboxed shell on `my-laptop` — Ubuntu 24.04.4 LTS, kernel 7.0.0-30-generic, bubblewrap 0.9.0 at `/usr/bin/bwrap`. The other box (Arch/Omarchy) is a different measurement and is not covered here; the AppArmor sysctl below is a Debian/Ubuntu patch that does not exist there at all.

### The blocker was an empty filesystem, not a permission denial

`machine/DRYRUN.md` recorded, on 2026-08-31, that `bwrap --unshare-all true` fails and concluded "bwrap cannot execute anything in this sandbox", with AppArmor's unprivileged-userns restriction as the suspected cause. The command does fail, and so do the two controls that note cites, but all three fail for a mundane reason the error message states outright:

```
$ bwrap --unshare-all true      ; # exit 1
bwrap: execvp true: No such file or directory
$ bwrap true                    ; # exit 1 — same
$ bwrap --unshare-user true     ; # exit 1 — same
```

`execvp: No such file or directory` is ENOENT — a missing file, not EPERM. bwrap always creates a fresh mount namespace, so with no bind arguments the sandbox has an empty root and there is no `true` inside it to exec. The three probes agreeing was read as "the unshare flag is irrelevant, so it must be the kernel"; they agree because none of them mounted a filesystem. Bind one and the same command passes:

```
$ bwrap --unshare-all --ro-bind / / /bin/true   ; # exit 0
```

AppArmor's restriction is in fact **on** here and does not block this: `/proc/sys/kernel/apparmor_restrict_unprivileged_userns` is present and set to `1`, `unprivileged_userns_clone` is `1`, and `/etc/apparmor.d/bwrap` exists — bwrap is profiled rather than denied (the profile was installed 2026-08-08 for exactly this reason). So the sysctl being `1` is not evidence of a block. Read the errno, not the sysctl.

### `sandbox.py` executes for real, and the containment holds

Until now `sandbox.py` had only ever been asserted at the argv level. Run for real via `bwrap_run` over a scratch repo copy under `/var/tmp`:

| Check | Result |
| --- | --- |
| `bwrap_run(["/bin/true"], repo)` | exit 0, no stderr |
| Mount set inside | exactly `bin dev etc lib lib64 proc repo sbin tmp usr` |
| Working dir and repo | `/repo`, the copy's own file readable |
| Writes | land in the copy and are visible to the host afterwards |
| `$HOME` | gone — `cat ~/.claude/CLAUDE.md` returns `No such file or directory` |
| Network under `--unshare-net` | none — `getent hosts github.com` returns rc 2 |
| `SandboxRefused` | fires on `~/Documents/vault`, naming the offending root |

The `$HOME` result is the one worth reading twice: it is ENOENT rather than a permission error, because home is not mounted at all. There is nothing to deny access to.

### bwrap does nest inside a conductor child's sandbox

`RULES.md` (Tool notes, "verified RUN-26") said bwrap cannot exec inside a task's sandbox and told authors not to design tests around nested sandboxing. That followed from the DRYRUN.md misreading above, and a landed test file in this repo already contradicted it: `test_sandbox_escape.py` probes bwrap for real (`_bwrap_probe_reason` runs a trivial `bwrap_argv` and reports the failure text unless it exits 0) and skips its live half when the probe fails. The conductor child that wrote it reported all five live checks running and `conftest.py`'s live-skip counter at 0 — from inside its own sandbox.

That is a report, so it was re-checked directly rather than taken on trust: from a sandboxed Claude Code Bash call with its own user and network namespace (`/proc/self/ns/user`, `/proc/self/ns/net` both distinct from the host's), both `bwrap --unshare-all --ro-bind / / /bin/true` and a full hand-written `bwrap_argv`-shaped invocation — every `--unshare-*` flag this module passes, `--proc`, `--dev`, `--tmpfs`, the ro-binds, the merged-`/usr` symlinks, the repo `--bind`, `--clearenv` — exit 0 and read the bound repo from `/repo`. bwrap nests. `sandbox.py`, `candidate.py`, `test_sandbox_escape.py` and `RULES.md` are corrected in the same change as this note; the `PROGRESS.md` entries that repeat the old claim are left as written, being a dated log of what was believed at the time.

The practical consequence: `HarnessCandidate` and `plan.py` are not restricted to an unsandboxed parent. A conductor task can run a bench cell. What still keeps live `claude -p` out of the test suite is cost, not capability.

## Measuring a whole setup

What a collaborator runs once to learn what a Claude Code setup (CLAUDE.md, rules, hooks, settings, plugins and their skills) is worth to them: the same tasks with the setup and with nothing, same model.

1. **Build the task set.** There are two sources, and they measure different things.
   - **The shared HAI OS tasks (the default).** Every commit of hai-os and its sidecars that changed a test file, up to a fixed date, is a task: the commit's parent is the start state, the commit is the golden patch, and the commit message's subject and first paragraph are the prompt. Every box with the same repos pulled builds the same tasks, so results from different people compare task by task: `EvolveJarvis/.venv/bin/python machine/bench/taskset.py --from-commits --out taskset.json`. Name repos after `--from-commits` to scan others, and pass `--until` to move the cut-off (`COMMITS_UNTIL` in `taskset.py`; keep it the same as whoever you compare with). These prompts read easier than a real request: a commit message explains the change, and its first paragraph can name the fix. The comparison with and without a setup stays fair, since both get the same prompt, but the absolute pass rate reads high. A repo with a path dependency on a sibling (hai-texting, hai-senses and hai-research name `../EvolveJarvis`) grades against today's sibling checkout, so a commit older than the sibling's last dependency change fails `uv sync --locked` on its own golden patch and is skipped as ungradeable; hai-context, hai-hands, hai-surface and hai-voice have no such dependency.
   - **Your own past turns (a personal benchmark).** The tasks are turns you really gave Claude Code in git repos that still exist and carry an executable `.conductor-check` (the pass/fail gate): `EvolveJarvis/.venv/bin/python machine/bench/taskset.py ~/.claude/projects --out taskset.json`. Several turns of one session often end at the same commit, so only the earliest turn per (repo, golden commit) is kept and the others are counted as `same_golden`. The file holds hashes, never prompt text, but is still never committed. These prompts are your real requests, so this is the harder and truer test; nobody else can rerun it.

   Both print how many tasks were kept and why the rest were rejected. Neither keeps a task without a grader: a repo with no `.conductor-check` contributes none, and step 4 drops any task whose golden patch fails or whose start state already passes before a model is paid for.

2. **Install the profile.** `bash hai-memoryfield/claude/install-profile.sh ~/.claude-hai` (a separate profile; it never touches `~/.claude`). Log in once with `claude-hai` so there is a login to copy, or have `ANTHROPIC_API_KEY` set.
3. **Write the plan** (copy `plan.example.toml`): `[variants.bare]` first, then `[variants.profile]` with `config_dir = "~/.claude-hai"`, the same `model` in both, `repeats = 3`, `self_comparison = true` (the default; it adds a `bare-selfcheck` twin). Set `max_tasks` to start small.
4. **Check the grader on your box first, free.** `plan.py plan.toml --checks-only` grades each task's start state and golden patch, runs no model, and prints, per repo, how many tasks can count, how many are trivial and on how many the golden patch fails. Each of these rows is a full gate run, minutes per task in hai-os. A repo where most golden patches fail is a grader problem on that box: read a `(golden)` row's `gate_tail` before paying for a model run. It holds the last 2000 characters of whatever failed the grade, the gate or the golden tests. The rows are kept, so the real run does not grade them again.
5. **Run it.** `EvolveJarvis/.venv/bin/python machine/bench/plan.py plan.toml`. It resumes: a killed run skips finished cells. Read `report.md` (path set in `[plan]`): gate pass rate per lane, spread of cost, turns, wall clock and diff size, and a verdict that names a winner only if the gap beats the twin's noise floor.
6. **Find what the setup unlocks (optional, avoids wasted spend).** A task the bare lane already passes cannot show a gain, and one even the strongest model fails cannot either, so first run a calibration plan: `[variants.bare]` (the cheap configuration, no setup), a ceiling variant (for example the strongest model alone), `repeats = 3`, `self_comparison = false`. Run it with `plan.py`, then select the tasks in between: `EvolveJarvis/.venv/bin/python machine/bench/frontier.py calibration.toml --cheap bare --ceiling opus --out frontier.json`. It keeps tasks the cheap lane passes in at most `--max-pass` of its runs (default 0.34) and the ceiling passed at least once, and prints every dropped task with its reason (trivial, start state not checked, grader fails the golden patch, saturated, ceiling failed, or not run on both). A task is trivial when its untouched start state already passes the grader: a candidate that changes nothing would score as solved, so the task can never show what a setup unlocks. A task is ungradeable when the golden patch itself fails the grader: every candidate would fail it whatever it did. `plan.py` checks both itself, once per task before its cells, with no model call, and stores the results as rows named `(start)` and `(golden)`; a task that is trivial or ungradeable gets no model cell at all, so it costs nothing. Point the real plan's `taskset` at `frontier.json` and run it as in step 5. `report.md` then has a "Per task" table (the start state's pass or fail, passes out of runs per variant, and which tasks flipped against the first variant), an "Unlocked" count, and the cost per solved task. Trivial tasks are marked and left out of the flips and the "Unlocked" count.

### How a run is graded

A run is graded on the end state of the repo copy. Where the golden commit (the commit the original session ended in) changed test files, the grade is fail-to-pass, as in SWE-bench: those test files are checked out onto the candidate's end state and must pass, and the repo's `.conductor-check` gate must pass too, so a fix that breaks something else does not count. The copy's parent holds a link to each of the source repo's siblings, because a sidecar's gate builds a path dependency next to it (`../EvolveJarvis`). The tests run with the copy's `.venv/bin/python` (which the gate's `uv sync` builds), else the source repo's, else the bench's own interpreter, with the copy's `src/` first on `PYTHONPATH`: the source's venv holds the source installed editable, which would otherwise test the source's code instead of the candidate's.

The copy is a directory named after its source repo, because hai-os's own tests find the composition root by name. At grading time, after the candidate has run, the source's gitignored state is linked into the copy: for hai-os that is the sidecar repos nested inside it and the local `SOUL.md`. Venvs and caches are not linked. The copy is deleted when its row is written; each one is a whole clone, about 400 MB for a sidecar.

"The gate must pass" means pass-to-pass, as in SWE-bench. A gate replayed at a past commit fails some tests whatever the code, because they read today's box (the live `~/.claude/CLAUDE.md`, a sidecar at today's HEAD, a home path in a config). The `(golden)` check therefore records the tests its gate fails, in the row's `gate_failing` field, and those tests never fail the start check or a candidate. Any other test the gate fails is a regression. Lint is baselined the same way, because past commits often carry lint debt and a sidecar gate stops at ruff before pytest runs. Each ruff finding is named by its file, its rule and its occurrence (`ruff a.py E501 #2`), so one more finding of a rule in a file is a regression. In those repos the gate's own tests never run, so pass-to-pass there covers lint only. A golden test the gate also fails on the golden patch is not fail-to-pass either, and is left out of that run. A gate that fails without naming a pytest test or a ruff finding (a lockfile, a dirty tree) fails the grade. hai-surface's gate runs its browser legs (cockpit, window, integration, avatar) at once, and under that load a leg can fail with no test named, a page timer stalled behind another leg's browser. Each leg its closing line names as failed, other than `python`, is therefore run again on its own, one after another. A leg that passes alone was load and is dropped. A leg that fails alone fails the grade, even when every test the python leg failed is in the baseline. A gate run or golden-test run still going after `CHECK_TIMEOUT` (an hour) is killed with every process it started and fails the grade, its row's tail ending in `killed:`; a deadlocked check would otherwise stall the whole run. In a repo whose gate builds no venv (hai-os), the golden tests of a start check or a candidate run before the gate, and a failure there skips the gate. Their row's `gate_failing` is then null, meaning the gate never ran. A gate alone is not a grade: the start state of a past turn normally already passes the whole suite, so a candidate that did nothing would be marked solved. Only when the golden commit changed no test file does the grade fall back to the gate alone. Each row records which one applied in its `grader` field (`fail-to-pass` or `gate-only`); a gate-only task is the weaker measurement, because nothing proves its start state fails.

### The coding lane as a variant

A variant can run the HAI coding lane (`background/coder.py` `orchestrate`: a planner, tiered tasks, a judge, a clean-up) instead of `claude -p`, so one plan compares, per task, a model with the setup against the same model without it:

```toml
[variants.qwen-bare]
lane = { planner = "openrouter-selfhost", coder = "openrouter-selfhost", setup = false }

[variants.qwen-setup]
lane = { planner = "openrouter-selfhost", coder = "openrouter-selfhost", setup = true }
baseline = "qwen-bare"
```

`planner` and `coder` are tier names from `background/tiers.toml` (an unknown or blocked name is refused when the plan loads; leave one out for the catalogue's default). A `bench_only` tier, such as `any-shared` (the first model a friend lends through his sharing door, D.141), is accepted here though the everyday lane never offers it. A lane variant cannot also set `model`, `claude_md`, `skills`, `settings` or `config_dir`. `baseline` names the variant the "flipped" column and the "Unlocked" table compare this one with (default: the first variant).

A variant can also run one agent on one tier with no lane around it: `agent = "any-local"` is bare omp on the model hai-context answers with, given the turn's prompt and nothing else (no planner, judge, clean-up, skills, memory hits or ENGINEERING rules). Its environment matches the lane's: the repo's locked dependencies are installed into `.venv` before it runs (`coder.prepare_repo`), because without them the agent cannot import the code it tests. It is the control for what the lane adds over the plain agent on the same model. It goes through `coder.run_tier`, so it is fenced, watched by the run monitor and recorded in `coder.RUNS` like a lane step; its cost is the ledger's growth during the cell, and `turns` is 1. An `agent` variant cannot also set `lane` or any `claude -p` key.

`setup = false` removes, for that one run only: every skill, the memoryfield's hits (the lane behaves as if the memory were unavailable), and the ENGINEERING rules in the prompts. It is meant for the bench alone: it patches the lane's module in this process and restores it afterwards. The lane is given the same information a `claude` variant gets, the turn's prompt and nothing about the gate; the repo's `.conductor-check` still scores every variant the same way. Its usage ledger, track-record pages and skill drafts go into the cell's own directory, never the owner's; only `coder.RUNS`, which records real spend, is the real one, and the skills' no-skill control run is switched off (the `setup = false` variant is the control).

`plans = "<file>.json"` replays plans written earlier instead of asking a planner: the file maps each turn's prompt, exactly as the bench hands it over, to a planner's reply, and the lane parses that reply as it would a planner's. It answers whether a plan one model wrote is good enough for another model to code from (on 2026-11-16, Qwen3-Coder-Next's night plans coded by Qwen3.6). A turn whose prompt the file lacks fails its cell rather than falling back to a planner.

A lane cell's cost is how much hai-context's ledger grew during the cell (`/v1/cloud/ledger`, read with `HAI_TOKEN`). The omp steps' own estimate overstated it: $1.94 against $1.23 in the ledger over the four cells of a live two-task run (2026-10-22). If the ledger does not answer, the cell falls back to that estimate and says so on stderr. Cells run one at a time, so anything else spending through hai-context during a cell, such as a dream tick, is counted in it. The judge and the clean-up run on the catalogue's Claude tiers (haiku and sonnet in that run). The ledger does not see those, so their own list-price figure is added to the cell's cost; on a Claude subscription that money is not actually billed. Each row's `candidate_tail` keeps the last 2000 characters of the lane's reason for stopping. The cell's sessions are deleted with the copy, so this tail is the only record of why it stopped. `turns` counts agent steps (planning, attempts, clean-up), not model turns. A lane cell is not wrapped in the bench's sandbox (omp and the claude tiers fence themselves) and is given no claude login. An omp tier needs `HAI_TOKEN` in the environment, so launch the plan from a unit that reads it itself and it never appears on a command line:

```sh
systemd-run --user --wait --pipe --quiet -p WorkingDirectory=$PWD /bin/sh -c 'HAI_TOKEN="$(cat ~/.config/hai/tokens/gateway)" exec EvolveJarvis/.venv/bin/python machine/bench/plan.py <plan.toml>'
```

**How a cell is isolated.** Each cell copies the profile into a temp dir (symlinks dereferenced, because `install-profile.sh` links rules and hooks into its checkout and a link's target is not mounted in bwrap), mounts that copy read-write at the profile's own path (so absolute paths recorded by plugin manifests resolve) and sets `CLAUDE_CONFIG_DIR` to it. The real profile is never written; sessions and state die with the copy. The bare lane gets an empty dir. In both, the only login is `.credentials.json` copied (0600) from the profile, else `$CLAUDE_CONFIG_DIR`, else `~/.claude`, deleted after the cell; absent that, `ANTHROPIC_API_KEY` is passed by name. `~/.claude` is not mounted (`$HOME` is a tmpfs), and a `config_dir` over it is refused. Shipped hooks resolve `${CLAUDE_CONFIG_DIR:-$HOME/.claude}` to the copy. Checked 2026-10-22 in the stream-json `init` row: bare showed 3 harness-builtin plugins (`cc-plugin-*`), no MCP servers, 19 skills; profile showed those plus the 9 profile plugins, `plugin:context7:context7` MCP (needs-auth), 75 skills, and asked about its CLAUDE.md it quoted the profile's rule while bare answered NONE. (`init` carries no CLAUDE.md field; its `memory_paths` shows which config dir was live.)

**Cost and time.** Cells = tasks x lanes x repeats; with the twin that is 3 lanes, so 10 tasks x 3 x 3 = 90 cells. Caps per cell: `--max-budget-usd 2.0` and a 900 s timeout, so the hard ceiling is 90 x $2 = $180 and 22 h; typical cells are far below (a trivial haiku task cost $0.003 bare and $0.013 with the profile, 5 s vs 21 s: the profile's plugins and hooks add startup tokens and time on every cell). A lane cell is far slower than a `claude -p` cell: with Qwen3.8 planning and executing on hai-texting tasks it took 19 to 36 minutes and $0.20 to $0.73 per cell (five cells on 2026-10-22, four of them under the old 8192-token Qwen cap). Run a 2-task, `repeats = 1` plan first to see your own per-cell numbers, then scale. Cells run serially.

**What it shows and does not.** It shows whether, on tasks like your own past turns, this whole setup changes the gate pass rate, cost, turns and diff size for this model, beyond what one configuration varies against itself. It does not show: effect of memory or context the setup would build over weeks (each cell starts cold, with no session history); anything the sandbox removes (no `$HOME`, no localhost services, no MCP that needs a login: context7 reports `needs-auth`); quality the gate cannot see (style, review); other models; or significance below about 3 repeats. Tasks are replays of old turns, not new work.
