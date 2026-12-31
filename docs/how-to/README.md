# How-to guides

Each of these answers one question of the form _how do I …_ and assumes you already have a box. If you do not, start with [the tutorial](../tutorials/first-box.md).

For _what is this made of_, read [`SYSTEM.md`](../../SYSTEM.md). For _how does this repo work_, read its `docs/ARCHITECTURE.md`. Those are reference, not guides: they explain the system and do not walk you through a task.

The cockpit's library shows these groups on its How-to tab, in the order a newcomer needs them.

## Start here

- [**Run Pronis in a virtual machine**](run-in-a-vm.md) — a headless Linux guest on any host (what changes on a Mac, Apple silicon included), the packages a server image lacks, linger and a git author, masking the avatar window, the SSH tunnel that puts the cockpit in the host's browser, and what a green doctor does not prove.

## Connect your accounts

- [**Connect your Google account**](connect-google.md) — one sign-in for Gmail, Drive, Calendar, Contacts and Tasks: using the owner's Google app on a box or making your own in the Cloud console, the test-user list, and Google's 7-day limit for an app in Testing.
- **Connect your messaging apps** comes with the Messages addon: once it is on, its guide is listed on the Messaging and mail page.

## Keep it running

- [**Get to know this computer**](get-to-know-this-computer.md) — what the first-steps notice starts with your agent: it asks how you use the computer, looks without changing anything, offers to have your AI models judged for this computer, checks the backups you already have, tells you what it found (nothing may need changing), makes a recovery point before any change, applies only what you approve, and offers a lasting backup last; what the agent sees of your files and how to limit it. The agent follows [its own procedure page](get-to-know-this-computer.agent.md).
- [**Find out what is broken**](find-out-what-is-broken.md) — `pronis status` and `doctor`, what `impaired` means that `absent` does not, the four failures worth recognising by their exact text, and how to prove a completion really crossed the proxy.
- [**Back up, restore, export, delete**](back-up-and-restore.md) — restic to a second machine, a verify step that is more than "the command exited 0", a restore drill, and an export/delete story per store rather than one blanket "back up `~`".

## Share it

- [**Share Pronis over Tailscale**](share-over-tailscale.md) — the access policy that lets guests and members reach the model-sharing door and nothing else, how to add or remove a guest, and how to check nothing is published to the internet.
- [**Open your assistant to friends in a browser**](web-access.md) — a domain and a router forward to this computer, a Web application client in your existing Google project, the Sharing panel and Run setup, the two lists a friend must be on, and the four errors you will meet.
- [**Pool several laptops into one model**](pool-laptops.md) — when splitting a model across laptops pays (one too big for any of them) and when a mixture-of-experts model from RAM is the better answer, keeping the unauthenticated worker reachable only from your own devices, and the two drop-ins that switch it on and off.

## Build on it

- [**Start a new project with Pronis**](start-a-new-project.md) — addon or standalone, the folder, bringing in the engineering rules, who writes the code, and a token of its own so the program can call the local models.
- [**Work on Pronis with a coding agent**](work-with-a-coding-agent.md) — the instruction files and when each one loads, the `hai-memory` MCP server and the two paths it takes from the environment, filling the memoryfield on a new box, and which of the three destinations a thing you learned belongs in.
- [**Read and edit code with an editor**](read-and-edit-code-with-an-editor.md) — choosing the editor files open in, opening a tab's folder and the files its output names, starting a Claude Code or oh-my-pi tab from Zed that the cockpit shows too, and the Neovim launcher.
- [**Give a panel text from the local model**](give-a-panel-text-from-the-local-model.md) — one gather function and one short question per source, a final prompt that reads only their notes, and keeping those notes so a rerun asks only what changed.
- [**Clear a new model for coding**](clear-a-new-model.md) — what clearance is, benching a model, folding the measured pass rate per model with its sample size, and the `capabilities.json` line you apply yourself.

## Elsewhere, because the code they drive lives there

- [**Build a box from a fresh account**](../../machine/install/README.md) — the six installer steps, the model backend as a separate seventh, the three interfaces and what starts each.
- [**Start, stop and inspect the running system**](../../machine/boot/README.md) — the systemd user units under `pronis.target`, their ordering, and the two services that deliberately have no unit.
- [**Import your own texting history**](../../texting/RUNBOOK.md) — the first real-corpus run. Yours to run, never an agent's: nothing in `texting`'s tests or tooling may touch a real export (`RULES.md`, the texting privacy rule).
- [**Bring up the second box**](../../machine/TIINY.md) — network placement, the `llama-server` build, the larger model, and how a second machine registers with the first.
- [**Change one component**](../../SYSTEM.md#how-to-change-one-of-them) — four steps, at the bottom of the map.
