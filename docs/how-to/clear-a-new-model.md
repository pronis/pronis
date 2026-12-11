# Clear a new model for coding

This guide shows how to find out, from measured results, whether a model you have added may take coding work, and how to tell hai-context. It assumes the box already serves the model (see [Which model may take which work](../models.md#which-model-may-take-which-work)).

## What clearance is

hai-context serves a request that names a kind of work (`code`, `research`, `reasoning`, `human`, `memory`) only with a model cleared for that kind. A model the built-in table does not list may do every kind of work except coding, and it may code only when its name gives a size of at least 24B parameters (`Qwen3.8-27B` does, a 4B model or a name with no size does not; `PRONIS_CODE_MIN_PARAMS_B` moves the line). That default is a guess from size, not a measurement. Clearance is the owner's record of what testing showed, kept in `~/.config/hai/capabilities.json`. You never edit that file by hand: `machine/install/capabilities.py` is the only writer, and the cockpit's Local model panel calls it too.

Nothing clears a model on its own. The fold below prints evidence and a suggested line; you decide, and you apply it with `capabilities.py`.

## Bench the model first

Run the model on the shared tasks as `machine/bench/README.md` describes in "Measuring a whole setup": build the task set, write a plan whose variant names a tier for the model (add the tier to `background/tiers.toml` first, with `bench_only = true`), check the grader with `plan.py plan.toml --checks-only`, then run `plan.py plan.toml`. Every graded row lands in the plan's results file with the tier's name after an `@` in its `model` field.

To bench a model without writing a plan, tick it in the cockpit's Local model panel and queue the bench for a time, or run `machine/bench/clearance_bench.py queue MODEL --at HH:MM` yourself; "Benching a model for clearance from the cockpit" in `machine/bench/README.md` says what it costs and how it runs. It uses the same 12 symptom tasks and the `agent/told` setup as the published rows, run twice to reach the 20 rows the fold needs, starts only when the box is idle, and leaves its rows in `results.jsonl` in its run directory, which you fold with `--results` as below.

A model also builds a record without a bench: each run of the coding lane is written to the ledger under `.hai-shared/usage/`, with the model that answered. Both sources count.

## Fold the results

```sh
EvolveJarvis/.venv/bin/python machine/bench/clearance.py --results path/to/results.jsonl
```

With no flags it reads the published results file and the ledger. Pass `--results` more than once to add your own plans, `--usage DIR` to read another ledger, `--min-runs N` (default 20) for the fewest runs it will judge, and `--min-pass X` (default 0.5) for the pass rate below which it says not to clear.

A row of bench results belongs to a setup: the agent and the way it was run, such as `agent/told` (the omp coding agent, told about its sandbox the way the lane tells its own agents) or `cli/pi:pi` (the Pi agent). A run of the real coding lane, read from the ledger, belongs to the setup `lane`. The same model passes at very different rates under different setups: Qwen3.6 on the Tiiny passed 2 of 12 tasks under `agent/noted` and 8 of 11 under `agent/told`. So the fold keeps the setups apart and does not pool them.

For each model it prints one line for `code` with the passes out of the runs and the rate, then one line per setup marked `[judged]` or `[evidence]`. Only the judged rows decide: the lane's own runs and the runs of `agent/told`, the bench setup closest to what the lane runs (`JUDGED_SETUP` in `clearance.py` names it, and its comment says why). The other setups show what else was tried and never change the verdict. Under the lines it prints one of three things. Below the minimum number of judged runs it says there are not enough to clear, and prints no line. Below the minimum rate it says the model is not cleared and prints the line that removes `code` from what the model is cleared for today. Otherwise it prints the line that keeps or adds `code`. A cloud model is listed and never gets a line, because hai-context's table governs local models.

`--json` prints the same facts as one JSON object and nothing else, which is what the cockpit panel reads: for each model the kinds it is cleared for and which rule decided, the passes and runs per setup, the verdict, and the kinds to set (or `null`).

Read the sample size before the rate: 3 of 4 is not evidence. A bench tier that names a route such as `any-local` is reported under that name, because the result does not say which box answered.

## Apply the line

The suggestion is a list of kinds for one model. Check what the model is cleared for today, then set it:

```sh
EvolveJarvis/.venv/bin/python machine/install/capabilities.py list MODEL
EvolveJarvis/.venv/bin/python machine/install/capabilities.py set MODEL code research reasoning human memory
```

`list` prints the kinds and the rule that decided them: `yours` (this file), `table` (hai-context's built-in row), `size` (an unlisted model whose name gives a size) or `default`. `set` keeps every other entry in the file, refuses a kind it does not know, refuses a file that does not parse rather than overwriting it, and writes atomically. Giving no kinds clears the model for nothing. hai-context reads the file on every request, so no restart is needed.

To undo a clearance, run `capabilities.py reset MODEL`: the entry goes and the table or the size rule applies again.
