# Choosing the model

One picker, drawn the same everywhere, and one list behind it. The cockpit has five places
where the owner chooses what answers; they used to build five lists from three sources and
did not agree. They are now `hai-surface/src/hai_surface/choices.py` (the lists) and
`hai-surface/cockpit/model-select.js` (the drawing), and the gateway sends every picker its
own list with the `models.list` event. The choice to add the subscription is D.90, which
supersedes D.80's "no subscription model".

An option's id says what picking it does: `local:<path>` loads a GGUF into llama-server,
`cloud:<purpose>` escalates the next chat turn through hai-context, `tier:<name>` runs a tier
of `background/tiers.toml`, and the header's `none` and `on-demand` are power choices.
Options sit in groups: `subscription` (a Claude tier, flat-rate), `local` (the model on this
box) and `cloud` (paid per token through OpenRouter).

## The five pickers

- **Header, left of the GPU dot.** The model that answers cockpit chat. Lists, in order: `no
  model` (stops the local backend), `load when needed` (idle sleep, ticked when on), the
  local models by name (a tick marks the one on-demand applies to), the cloud routes (one
  greyed row, `cloud · off (privacy mode)` or `off (no key)`, when they cannot be used) and
  the subscription tiers. The pick is kept in `~/.local/state/hai/surface/model.json`, so a
  gateway restart keeps it. A local GGUF restarts llama-server, so the menu is disabled
  until the gateway answers.
- **Coder, "reasoning" menu.** The tier that plans a coding run: only tiers that may plan
  (an omp agent cannot promise not to write). "reasoning: auto" leaves the choice to the lane.
- **Coder, "coding" menu.** The one tier every task of the run uses. "coding: auto" leaves
  it to the plan.
- **Background panel, one per job.** The tier a job's model calls run on. Shown only on a
  job that calls a model (`prospect-event`, `prospect-news`, `bridges-update`,
  `work-summary`, `inbox-drafts`) once its `model` is in `background/jobs.toml`; every other
  job shows a muted `no model`. A job's script reads the tier from `HAI_JOB_MODEL`
  (`hai_surface/llm.py`); with none set, `brief.py` and `inbox.py` call hai-context's
  `hai-local` exactly as before.
- **Morning page, beside the write-again arrow.** The model that writes the direction and the
  reflection; applies on the next write. Offers the local model and the tiers that answer
  with no tools. It offers no cloud route: hai-context lets only the gateway escalate for any
  purpose, and the page's brief runs as the surface. Kept in `~/.local/state/hai/brief/settings.json`.

## Chatting on the subscription

Picking a Claude tier in the header sends the chat through `coder.py --ask <tier>`: one
read-only call with no tools and no memory, like a `cloud:` turn. The turn never passes through the engine, so nothing of it reaches long-term memory. It runs only with privacy mode confirmed off: an unreadable ledger refuses the turn,
since the turn leaves the box. Every turn adds a row to `~/.local/state/hai/coder/runs.jsonl`
tagged `surface-chat`, which is how the Trust panel counts them apart from coding runs.

## The Trust panel's subscription lines

- **`subscription chat N turns today · 5h x% · 7d y%`.** Turns answered on the subscription
  today, and how much of Claude's five-hour and seven-day windows is used. Hovering shows
  the list-price equivalent of the day and month. It is not money: the subscription is flat
  and no cap refuses it. The two shares come from Claude's own report after each call; they
  are the account's (your interactive Claude Code counts), unknown until the first call
  since the box started, and a window that has reset is dropped, never shown stale.
  `usage unknown` says so.
- **`subscription limit [  ] %`.** Optional, off when empty. Once a window is at or over
  this percent the chat refuses a subscription turn and says which window, its percent
  and when it resets. Stored as `operator.subscription.limit_percent` in
  `dream.local.toml`, the owner's overlay, never in the tracked `dream.toml`. Only the
  cockpit may change it. The share is known only after a call, so the first turn past the
  limit is the last one allowed, not a prediction.
