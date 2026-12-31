# Get to know this computer: a new box's first steps

The owner's ask (2026-12-26): when someone starts using Pronis, one notice invites them to let the agent they picked look at their computer, following steps written in advance; the welcome tour points at it. Reviewed 2026-12-28: a new Pronis install is not necessarily a new computer, so Pronis first adapts to how the person already uses theirs before offering to adapt the computer to Pronis. The review was accepted in full; the Marketplace changes that rode along moved to their own pair of pull requests (pronis#149 with surface#87).

Owner decisions:

- The agent first learns how the computer is used and what the person wants, then takes a read-only inventory (storage, applications, synchronisation, services, scheduled jobs), then assesses the backups and recovery that already exist.
- It presents findings and recommendations, and "nothing needs changing" is a possible one.
- A recovery point is made before any change that could disrupt something, and it is not the long-term backup. Each change is approved on its own and verified. Only then does it set up or improve the long-term backup and maintenance.
- The first look includes the models (2026-12-31): the agent offers **Judge my models** during the inventory, the person presses the button, and the verdict joins the findings.
- Backup & Recovery stays off by default (experimental, restic needs a sudo install `install.sh` only prints). It comes up at the end, as one option.
- No claim that Pronis carries "close to none" risk. The page says what the model sees (file and folder names, installed apps, service names, possibly contents), especially with a cloud agent, and what the person can do: a local agent, or excluding folders.
- With consent the agent can save what it found as a plain Markdown file the person approves, saying where it suggests putting it. Never automatic.
- One notice, quiet (an Activity line, no popup), sent at each cockpit start until the person acts on it (double-click, a click that dims it, or mark-all-read), once per start and never twice in the feed; the marker means "acted", not "offered". Its double-click opens the agent picked in the Terminal panel with one line typed in, unsent.

## Three kinds of documentation, this change as the first example

- A user page, `docs/how-to/get-to-know-this-computer.md`: what the person gets and what the agent sees. Listed in the library under How-to.
- An agent procedure, `docs/how-to/get-to-know-this-computer.agent.md`: the steps an agent follows, for a model reading them cold. The `.agent.md` suffix is the convention (none existed: a grep for agent-facing pages found none). It is a file in the folder, not a library entry, since a person reads the user page.
- A contributor design: this plan plus the entry in `DECISIONS.md`.

## What exists (read 2026-12-26)

- A composition notice with nowhere to lead gets "Double-click to ask about it" (`surface/cockpit/stream.js`, `askAbout`, `openRow`): a new tab with the Terminal panel's agent, in the Pronis folder, the text typed in and never sent, at most 700 characters (Claude Code folds a longer paste).
- `tour.state` (`surface/src/surface/handlers/speech.py`) is asked by every cockpit on connect and owns the per-box marker `~/.config/pronis/tour-done` (`PRONIS_TOUR_FILE`).
- `gw._announce(summary, body, key=, quiet=)` sends a notice from inside surface as if it came on the bus.
- The welcome tour (`surface/cockpit/tour-steps.js`) visits Setup, then Coding (where Activity is), then Cockpit, then the Marketplace's tabs.

## Usage list

- A person on a fresh box, or on a computer they have used for years with Pronis newly installed, opens the cockpit and finds one line in Activity.
- They double-click it with Claude Code picked, or with omp-door on a small local model: the agent reads the procedure and works step by step, changing nothing until they say yes.
- They stop after the inventory: nothing was changed.
- A box that already took the tour (the owner's) gets the notice on its next cockpit start, until it acts on it.
- Two cockpits open at once: one notice, not two.
- A reboot, a crash or 400 newer events before the line was acted on: the feed is a ring in memory, so the next start sends the line again (test); a restored feed that still holds it gets no second copy (test).

## How it breaks (each a test or a named skip)

- Old page with new surface or the reverse: the notice shows the generic "look into this" text, or does not appear (skip: still useful).
- A box with no Pronis checkout folder where the terminal opens: the typed line names the page by its path in the docs folder; the user page is also in the library.
- The marker cannot be written (read-only config): the notice is sent once per start, never on every connect (test). A notice that fails to store is retried at the next start (test).
- The agent has no subagents or a small local model: the procedure is short steps, each judged on its own.

## Chunks

1. Pronis docs: both pages, the how-to index, `docs/notifications.md`, `docs/surface.md` (tour), this plan, `DECISIONS.md` D.217. Surface `speech.py`, `stream.js`, `tour-steps.js`, `library.py`, tests and selftest. Done: both gates green, the notice and tour step seen in the selftest.
