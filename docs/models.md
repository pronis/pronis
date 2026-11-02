# Choosing the model

One picker, drawn the same everywhere, and one list behind it. The cockpit has five places
where the owner chooses what answers; they used to build five lists from three sources and
did not agree. They are now `hai-surface/src/hai_surface/choices.py` (the lists) and
`hai-surface/cockpit/model-select.js` (the drawing), and the gateway sends every picker its
own list with the `models.list` event. The choice to add the subscription is D.90, which
supersedes D.80's "no subscription model"; listing the same tiers everywhere is its
2026-10-21 addendum.

Every picker lists the same thing: the tiers of `background/tiers.toml`, with the same
names, in groups always shown in the same order: `local` (the model on this box), `cloud`
(paid per token through OpenRouter), then `subscription` (a Claude tier, flat-rate). A tier a
picker cannot run is still listed, greyed, with the reason on hover. An option's id is
`tier:<name>`; the header adds two power choices, `none` and `on-demand`.

## The five pickers

- **Header, left of the GPU dot.** The model that answers cockpit chat. `no model` (stops
  the local backend) and `load when needed` (idle sleep, ticked when on), then the tiers.
  The local one-completion tier (`ctx-local`) is the engine chat on the loaded GGUF, with
  its tools and memory; any other tier answers with no tools (below). Greyed, with the
  reason on hover: omp agents (they cannot answer without tools), a cloud tier whose model
  no hai-context route serves, and every tier that leaves the box while privacy mode is on. The pick is kept in `~/.local/state/hai/surface/model.json`, so a
  gateway restart keeps it.
- **Header, the small menu before it.** Which GGUF on disk llama-server loads: a power
  choice, not a model, so it is not in the list. Picking one restarts llama-server, so the
  menu is disabled until the gateway answers. Hidden when no GGUF is on disk.
- **Coder, "reasoning" menu.** The tier that plans a coding run: tiers that may not plan
  (an omp agent cannot promise not to write) are greyed. "reasoning: auto" leaves the
  choice to the lane.
- **Coder, "coding" menu.** The one tier every task of the run uses. "coding: auto" leaves
  it to the plan.
- **Background panel, one per job.** The tier a job's model calls run on. Shown only on a
  job that calls a model (`prospect-event`, `prospect-news`, `bridges-update`,
  `work-summary`, `inbox-drafts`) once its `model` is set (the shipped default in `background/jobs.toml`, or this machine's own choice in `background/jobs.local.toml`, which the picker writes); every other
  job shows a muted `no model`. A job's script reads the tier from `HAI_JOB_MODEL`
  (`hai_surface/llm.py`); with none set, `brief.py` and `inbox.py` call hai-context's
  `hai-local` exactly as before.
- **Morning page, beside the write-again arrow.** The model that writes the direction and the
  reflection; applies on the next write. The local tier is the request the brief always
  sent. omp agents are greyed, as in the header, and so are cloud tiers: hai-context lets
  only the gateway drive a cloud model, and the brief does not run as the gateway. Kept in
  `~/.local/state/hai/brief/settings.json`.

## The GPU dot

The dot right of the header's model picker is the NVIDIA card. Faint grey means the card
is asleep and draws nothing. Green means it is awake for the local model, and green
pulsing means the model is generating. Amber means some other program holds the card,
which keeps it awake (about 6 W) for no model work. Hovering the dot says how long the
card has been on, which programs hold it, and who asked the local model: the task a
caller named (`morning`, `research`, a background job's id), the caller's own name when it
named none (`surface`, `gateway`), and `context` for hai-context's own work, such as
counting a request's words before forwarding it. The model unloads 90 seconds after its
last request, so the last asker stays named until the card is released. The desktop bar's
GPU label shows the same names; how a caller names its task is in
[Small questions, then one answer](local-model.md#seeing-who-is-using-the-model).

## Chatting on another tier

Picking a Claude tier in the header sends the chat through `coder.py --ask <tier>`: one
read-only call with no tools and no memory. The turn never passes through the engine, so
nothing of it reaches long-term memory. It runs only with privacy mode confirmed off: an
unreadable ledger refuses the turn, since the turn leaves the box. Every turn adds a row to
`~/.local/state/hai/coder/runs.jsonl` tagged `surface-chat`, which is how the Trust panel
counts them apart from coding runs.

Picking a cloud tier sends the turn up hai-context's escalation lane as the gateway, on the
purpose whose route is that tier's model (`ctx-reasoner` on `reason`, for example). The
coding lane cannot carry it: it calls hai-context as `scheduler`, which may not drive a
cloud model. A cloud tier whose model no route serves stays greyed; to chat on it, point a
route at its model or add a tier for a routed one.

## Your own box on the USB link

A small inference box, a Tiiny Pocket Lab for example, joins your laptop over a USB-C cable
and shows up as a network link of its own. Each time you open the model menu (and when the
cockpit's setup card is read), HAI OS looks for such a box on that link and writes the one it
finds into `~/.config/hai/boxes.json` under the name `tiiny` (a second box becomes `tiiny-2`).
If the box gets another address the next time it is plugged in, the same entry is updated.

The one thing the box cannot tell the laptop is its API key. Until you give it, the setup
card says "A Tiiny is plugged in by USB" and offers a field: open TiinyOS on the box, copy the
key from Settings, API Key, paste it there and press Save key. The key is stored in
`~/.config/hai/credentials/box-<name>`, readable by you alone, and is never shown again by
the card.

With the key saved, the menu shows a group named after the box, directly below **local**:
every chat model installed on the box, the one running there marked ✓. Picking one that is
not running loads it on the box, in place of the chat model it ran, which can take a minute or
two; chat then answers there. The laptop's own model stays loaded meanwhile, so picking it
again in **local** points chat back at once, without reloading it. A model on your box chats
the way a friend's does: as the agent, with your tools and memory on this laptop and only
the model calls going to the box, or as one completion. It counts as local: nothing is
redacted or written to the egress ledger, and privacy mode allows it, because the link is a
cable between your own two machines.

A box that is unplugged, locked (open the TiinyOS app once after it restarts) or has no key
is left out of the menu; the Sharing panel's tick for it says why. The address, the discovery
answer and the box's API are taken from how other programs talk to a Tiiny, not yet from a
real unit; if the card never offers the field, the box did not answer on its discovery port.

## Your other boxes on the tailnet

Every computer of yours that runs HAI OS can use the models of every other one: its own
model, and the models of a box such as a Tiiny plugged into it. Nothing needs setting up.
Each time you open the model menu, HAI OS asks Tailscale which other computers on your
tailnet belong to you (the same login as this one, switched on, and not a tagged server) and
asks each of them, through its sharing door, what it runs. A computer that does not answer,
like your phone, is left out.

Each such computer is a group of its own in the menu, named after it, directly below
**local**: first its own model (by its file name when it is loaded), then the models of any
box plugged into it, the one running there marked ✓. Picking a box model that is not running
loads it there first, which can take a minute or two. Chat then answers there; this laptop's
own model stays loaded, and picking it again in **local** points chat back.

The other computer knows it is you from the login Tailscale puts on the request, so it serves
you whether its sharing is on or off, with no daily limit, and your requests go before any
friend's there, as they do on this computer. It counts as local: nothing is redacted or
written to the egress ledger, and privacy mode allows it, because the link is Tailscale's
encrypted tunnel between two of your own machines. If an entry in your list of friends' boxes
has the same name as one of your computers, your computer is used.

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

## The Local model tile

The **Local model** tile on the system page answers the first question about
the local brain: is there a model on disk to answer with. It reads the
llama-server unit to learn which GGUF file the unit is set to serve, and looks
for that file.

- **No model on disk.** The tile says so and names the model the unit is set to
  serve, with the command that fetches it
  (`machine/install/model-backend.sh --dry-run`). Under "Already in that
  directory" it lists any other model files found beside the missing one, which
  is what a swap would have to choose from.
- **A model on disk.** The first line gives its name, its size in gigabytes and
  its token window. Three rows follow. **backend** reads "installed" when the
  llama-server program is present and "missing" when it is not (the row's
  note names the program); a missing backend adds a hint to run
  `machine/install/model-backend.sh`. **window** is the token window, which is
  raised in `hai-llama-server.service`. **also here** lists the other model
  files in the same directory, or "nothing else"; a swap is made by editing the
  unit.

The header's small menu (above) is the way to switch between GGUF files already
on disk without editing the unit.
