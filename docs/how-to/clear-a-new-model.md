# Clear a new model for coding

This guide shows how to find out, from measured results, whether a model you have added may take coding work, and how to tell hai-context. It assumes the box already serves the model (see [Which model may take which work](../models.md#which-model-may-take-which-work)).

## What clearance is

hai-context serves a request that names a kind of work (`code`, `research`, `reasoning`, `human`, `memory`) only with a model cleared for that kind. A model the built-in table does not list may do every kind of work except coding, and it may code only when its name gives a size of at least 24B parameters (`Qwen3.8-27B` does, a 4B model or a name with no size does not; `HAI_CODE_MIN_PARAMS_B` moves the line). That default is a guess from size, not a measurement. Clearance is the owner's record of what testing showed, kept in `~/.config/hai/capabilities.json`.

Nothing clears a model on its own. The command below prints evidence and a suggested line; you decide, and you write the file.

## Bench the model first

Run the model on the shared tasks as `machine/bench/README.md` describes in "Measuring a whole setup": build the task set, write a plan whose variant names a tier for the model (add the tier to `background/tiers.toml` first, with `bench_only = true`), check the grader with `plan.py plan.toml --checks-only`, then run `plan.py plan.toml`. Every graded row lands in the plan's results file with the tier's name after an `@` in its `model` field.

A model also builds a record without a bench: each run of the coding lane is written to the ledger under `.hai-shared/usage/`, with the model that answered. Both sources count.

## Fold the results

```sh
EvolveJarvis/.venv/bin/python machine/bench/clearance.py --results path/to/results.jsonl
```

With no flags it reads the published results file and the ledger. Pass `--results` more than once to add your own plans, `--usage DIR` to read another ledger, `--min-runs N` (default 20) for the fewest runs it will judge, and `--min-pass X` (default 0.5) for the pass rate below which it says not to clear.

For each model it prints the passes out of the runs and the rate for `code`, then one of three things. Below the minimum number of runs it says there are not enough to clear, and prints no line. Below the minimum rate it says the model is not cleared and prints the line that removes `code` from what the model is cleared for today. Otherwise it prints the line that keeps or adds `code`. A cloud model is listed and never gets a line, because hai-context's table governs local models.

Read the sample size before the rate: 3 of 4 is not evidence. A bench tier that names a route such as `any-local` is reported under that name, because the result does not say which box answered.

## Apply the line

The last output is a whole `capabilities.json` for the models with a recommendation. It replaces the file, so merge it by hand if you already have entries. Save it as `~/.config/hai/capabilities.json`. hai-context reads it on every request, so no restart is needed, and an entry it cannot read is ignored and the built-in table stands.

To undo a clearance, delete the model's entry.
