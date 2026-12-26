# Can a local model add a cockpit panel? First runs of `panel_eval.py`, 2026-12-25

The question: given a sentence from the owner ("I want a panel with…"), can the local model on the Tiiny (`hai/any-local`, Qwen4-35B-A3B that day) build a working cockpit panel through the coding lane, with the `cockpit-panel` skill? Measured with `machine/evals/panel_eval.py --arm lane` on the Galaxy Book, the Tiiny idle (each run waited for five minutes with no exchange), four cases, one run each. A sample of four per arm is small: these numbers show which failures exist, not a rate.

## Results

| Run | Skill | uptime | commits | counter | disk | Passed |
|---|---|---|---|---|---|---|
| Before the lane fix (morning) | none found | fail | fail | fail | fail | 0/4 |
| After the fix | `cockpit-panel` | pass (137 s) | fail (1229 s) | pass (344 s) | pass (284 s) | 3/4 |
| Control | none (`--no-skill`) | pass (958 s) | fail (936 s) | fail (973 s) | fail (960 s) | 1/4 |

A pass means the panel passed `panelcheck` inside the lane's confined check (opened, every button pressed, reloaded), was merged, and the case's own check in code saw the right values: both labelled stats for uptime; `[0, 1, 2, 2]` across two presses and a restart for the counter (the count survives in the panel's state folder); 76 GB free and an `ok` badge for disk.

## What the morning run taught, fixed in pronis 765f54c6

All four failed before a panel was written well, for reasons in the lane, not the model (read in the omp transcripts under `~/.local/state/pronis/coder/step-*/`):

- The level told the agent to run `panelcheck.py` at a host path that does not exist in its sandbox, and to commit, which it cannot (`.git` is read-only there). The agents spent about 35 tool calls hunting for both.
- Two scaffolds that were never edited were merged: the untouched scaffold passes `panelcheck`, and the host-side check left a `.pyc` that the merge committed.
- No skill was given: none was installed, so `default_skill()` found nothing.

The fix: the lane runs the check itself, confined, after the agent stops, and runs the agent again with the check's output up to `[lane] check_tries` times; a module still equal to the scaffold is refused; `panel_new` refuses to start without the skill.

## The one failure with the skill: `commits` is a harness limit, not the model

The panel was right in substance (`git -C <repo> log -5 --format=%s` through `subprocess`), and `panelcheck` failed it with git's exit status 128 on every try. Reproduced by hand inside the same confinement: `fatal: not a git repository: …/pronis/.git/worktrees/panels`. The eval ran from a git worktree, whose git data lives in the main checkout's `.git/worktrees/`, which the confined check does not mount. In the real cockpit the same panel works. The agent spent its three reruns trying `safe.directory` and `GIT_DIR`, which cannot help.

This points at a real limit of the confined check: it mounts the composition (surface, the root and what the root links to), so a panel that reads anything outside it (another repository, a folder in the home directory) fails the check although it would work once enabled.

## The control without the skill

Without the skill, three of four fail and each run takes about 16 minutes against 2 to 6 with it. Two of the three failures never edited the scaffold (refused as unwritten); the reviewer's notes say the agent spent the run looking for a skill. Caveat: the level text still names the `cockpit-panel` skill, so the control measures a level that points at a missing skill, not a level written for no skill. In use this state cannot occur: `panel_new` refuses to start without the skill.

## Changing a panel it built

The `cpus` case starts from an uptime panel already written and merged, then asks a `code` run in that panel's folder to "add a third stat labelled CPUs: the number of processors, from os.cpu_count()". It ran once, in the evening with the skill, on the same box and model with the Tiiny idle for 30 minutes. It passed in 348 s: the lane's confined check passed, the merge into the panel's `main` held only `uptime_load.py`, and the case's check in code saw both old stats still labelled and a CPUs stat showing 20. One run shows the change works end to end, not how often it does.

The lane's judge answered `unclear` ("the session log does not include the actual file content or diff"). The merge does not depend on that verdict: panelcheck and the file rule decide it. The level judge was then shown only the agent's handover and its session counts (`coder.JUDGE_PROMPT`), never the diff, so on a panel it could rarely say more than `unclear`. Since 2026-12-26 it also reads the step's diff (`coder.level_diff`), as the owner chose; this case has not been run again since.

## Reproduce

```
PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/evals)" engine/.venv/bin/python machine/evals/panel_eval.py --arm lane --skill <path to cockpit-panel/SKILL.md> --out lane.json
PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/evals)" engine/.venv/bin/python machine/evals/panel_eval.py --arm lane --no-skill --out control.json
PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/evals)" engine/.venv/bin/python machine/evals/panel_eval.py --arm lane --only cpus --skill <path to cockpit-panel/SKILL.md> --out change.json
```

Run it from the main checkout, not a worktree, until the `commits` case's repository is reachable from the check; and only on an idle Tiiny: the four cases take about 35 minutes with the skill and about 65 without.
