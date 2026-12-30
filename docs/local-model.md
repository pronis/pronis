# Small questions, then one answer

How Pronis gets good text out of a small local model. The morning's direction and the evening's reflection are written this way, and so should anything else on the box that asks the local model to read several sources at once.

## The problem

The model that runs on this box is small (a 4B model at the time of writing). Handed everything at once (an inbox, a task list, last night's journal and the day's commits in one prompt), it keeps a few things, usually the first and the last, and drops the rest. It also copies the tone of whatever it read: a journal line that says "I should" comes back as an order.

The same model given **one source and one narrow question** answers well: "which of these unread mails needs the owner today?" over fourteen mail lines is a question it gets right.

## The shape

So a text is written in steps, called _stages_:

1. **One stage per source.** Each stage gathers one thing (the mail, the tasks, yesterday's journal) and asks the model one short question about it, in two or three sentences. The answer is a short note.
2. **A stage that needs no model.** Some material is already short or already summarised (a calendar, a count of unread mail per inbox, the per-repository work summaries). That stage asks nothing: its material is handed on as it is.
3. **One last call brings the notes together.** It reads only the stages' notes, never the raw sources, and writes the text you see.

A stage whose source is empty is skipped, so a morning with no mail costs one call less.

Every stage's note is kept for the day, keyed on its question and its material. When you ask for the text again (↻), only the stages whose source changed are asked again, plus the last call. The first morning direction of a day takes a minute or two; a rewrite takes about twenty seconds.

## What each part is good at

The split helps people as well as the model:

- **Each stage prompt stays simple.** A prompt asking one question can be read and corrected by a person in a few seconds; a prompt asking ten things cannot.
- **A wrong text can be traced.** The stages' notes are stored, so when the direction misses something you can see whether a stage dropped it or the last call did.
- **Cheaper reruns.** Unchanged sources are not read again.

The split does not fix everything. The last call is still a small model, so the text varies from one run to the next and sometimes embellishes ("the day ran smoothly"). The stages make what it reads small and clean; they do not make it a larger model.

## Why the context manager does not do this

context is the proxy every model call goes through: it keeps the transcripts, the spending caps and the ledger, and manages what stays in the window. It receives a request that is already assembled, so it cannot tell where the mail ends and the tasks begin, or what question each deserves. Only the code that gathers the sources knows that, so the stages live there. Each stage's call still passes through context like any other.

## Seeing who is using the model

The NVIDIA card wakes whenever the local model loads, and the bar's GPU label then names who asked, for example `GPU llama-server: morning`. Any other program holding the card, such as a browser, is named alone. `GPU crashed, reboot` in red means the NVIDIA driver stopped answering and nothing can use the card until the computer restarts. Hovering the cockpit's GPU dot shows the same names.

A caller says what it is with the `x-pronis-task` header, which context records on each exchange beside the token that sent it. A new caller should send a task, so the label never reads only `surface`.

- `llm.complete` sends its `parent` (`morning`, `inbox`).
- The research lane sends `research-` and the run's id. Each run is then its own task for context's per-task cloud cap. A research call outside a run sends `research`.
- A scheduler job sends its own id.
- A caller that sends no task is shown by its token's name (`surface`, `gateway`).
- `context` means context's own work, such as counting a request's tokens before forwarding it. That count is often what wakes the model.

A call made inside a scheduled job also sends `x-pronis-priority: background`. It then waits for the model behind your own requests and, unless the Sharing panel's "background jobs give way to" says otherwise, behind friends'.

## Where it lives

The morning and evening texts are written this way. Their steps are listed in [The Morning page](morning.md#small-questions-first-then-the-note).

To give another panel text from the local model, see [How to give a panel text from the local model](how-to/give-a-panel-text-from-the-local-model.md).

## Technical details

**Why the context manager does not do this.** context listens on `:18701`.

**Seeing who is using the model.** `surface/src/surface/gpu.py` finds the names for both the bar's label and the cockpit's GPU dot. A call made inside a scheduled job also sends `x-pronis-priority: background`, and waits behind friends' requests as the Sharing panel's setting says (D.121).

**Where it lives.** `surface/src/surface/stages.py` holds the shape: a `Pipeline` is a list of `Stage`s and a final prompt. `brief.PIPELINES` in the same package declares the morning and evening texts, and is the example to copy.

### Which callers send which kind

context serves a request that carries `x-pronis-kind` (code, research, reasoning, human or memory) only from a model cleared for that kind (D.150). The laptop's Nemotron 4B is cleared for human and memory.

- The coding lane sends `code` on its `ctx` and `omp` calls.
- Talk sends nothing new (a chat is `human`).
- A scheduler job names its kind with an optional `kind = "<kind>"` in `background/jobs.toml` (or the owner's `jobs.local.toml`). The runner hands it to the job as `PRONIS_RUNNER_KIND` and `dream_ports.ask_model` sends it. An unknown kind is refused when the manifest loads. A job with no `kind` sends none and behaves as before. Marked today: `dream-wrap` is `memory` (it escalates to the cloud `wrap` purpose, which context serves before any kind check, so the mark is a label there); `work-summary`, `week-review` and `chat-review`, texts written for you to read, are `human`, and so is the "Morning brief, mail" addon's `morning-brief` (its mail rating, the dawn text and the chat parts). The `human` jobs call the model through surface's `llm.py`, which sends the same mark.

  Briefings wait for a model cleared for human work. context picks `any-local` only among models cleared for the kind (the inference box first, then this box's card); when none is reachable it answers 422 `model_not_cleared`. A job that gets it ends with exit status 75 (`NOT_CLEARED_EXIT` in `background/runner.py`, `llm.exit_status` in surface), and the runner treats that like a job waiting behind your own work, not a failure: no retry is counted, its clock is not stamped, and the Background panel reads `skipped (waiting for a model cleared for human work)`. It is asked again on every pass (about 5 minutes) and runs as soon as a cleared model answers; work it had already cached is kept. A job that waited keeps its run even if the change gate (`gates = ["change"]`) said yes on the pass that waited and says no now: `jobs_waiting.json` beside the manifest names it, and the next pass skips only that gate, until it runs; once the model is back and the job fails plainly instead, for at most `owed_retry_days` from its first such failure (`dream.toml`, 1 by default, 365 at most), so a job that keeps failing does not pay a model call every interval for ever. After `busy_notice_days` (3 by default, "notice after held" in the panel) of waiting, one Activity notice says so. It never falls back to a cloud model. The wait holds only where no reachable model is cleared for human work. On a stock box Nemotron 4B is cleared for `human` and `memory` by default (`modeltier.py`), so there a briefing runs on it when the inference box is away; a box whose `capabilities.json` clears it for code and memory only, or none (the clearance panel in the cockpit's Local model panel changes it), is the one where briefings wait for the inference box. A model the job's own setting names outright (the Background panel's pick) that is not cleared for human work never clears by waiting: the job exits 76 (`NOT_CLEARED_NAMED_EXIT`), shows `FAILED`, and the Activity notice names the model and says to pick another or clear it. A cloud tier you pick for a job goes through the coding lane's `--ask`, not context, so it is never checked for clearance. `dream-wrap` cannot be refused this way: it escalates to the cloud `wrap` purpose, which context serves before any kind check, so the `memory` mark there is a label only. Jobs from an addon's own `jobs.toml` name their kind there.
