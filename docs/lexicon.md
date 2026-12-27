# Lexicon

Pronis uses a few ordinary words in its own sense, and a few words of its own. This page defines each one. In the library, every place one of these words appears carries its definition: rest the pointer on it, tab to it, or tap it.

Each entry is a bullet: the word in bold, its other forms in brackets, a dash, one sentence saying what it means, and a link to the page that explains it. A word whose everyday sense is the common one in prose (box, door, guest) carries `mark: no` in the brackets: it is defined here and in the handbook but is not underlined in other pages. Elsewhere the library underlines a word at its first use under each heading only. This page is the one source: the hover text and the lexicon section of the handbook (`pronis.html`) are read from it, and a test fails when they disagree or when a word no page uses is left in. After adding or changing an entry, run `engine/.venv/bin/python machine/system/lexicon.py --write` to refresh the handbook.

## Where Pronis runs

- **box** (boxes; mark: no) — One computer running Pronis, with everything it keeps on it. [The box](the-box.md)
- **composition** — The root repository together with the sidecars and the EvolveJarvis engine fork it joins into one system, with the installer, boot, doctor and contract tests that do the joining.
- **engine** (engines; mark: no) — The assistant's own program, the part that thinks, remembers, calls tools and answers; it is EvolveJarvis, a fork of OpenJarvis.
- **sidecar** (sidecars) — A separate program, with its own repository, that owns one job and talks to the rest through a fixed contract.
- **cockpit** — The page of panels you work in, the window onto the box. [The surface](surface.md)
- **orb** — The small always-on window on your desktop that holds the avatar and from which the cockpit opens. [The surface](surface.md)
- **launcher** (launchers) — A named, fixed program the cockpit's terminal starts for you, such as the Claude Code agent. [The terminal](terminal.md)

## Extending it

- **addon** (addons) — A part you switch on or off in the Marketplace; its panels, jobs, units, engine plugins and surface handlers exist on the box only while it is on. [Writing an addon](addons.md)
- **Marketplace** — The menu that opens over the cockpit, where you switch addons on and off, install companion apps and open the blueprint. [The Marketplace](marketplace.md)
- **companion** (companions) — A program installed next to Pronis, such as a desktop client or the speech engines, which the Marketplace or the setup card installs. [The Marketplace](marketplace.md)
- **blueprint** (blueprints) — The one-page map of the system in the Marketplace: every part as a slot, what fills it and what to read before changing it. [The Marketplace](marketplace.md)

## Models and what they may spend

- **tier** (tiers) — A named model setting that a job or a role is told to use: a local model, a cloud model paid per token, or the flat-rate Claude subscription; changing the tier changes the model without touching the job. [Models](models.md)
- **lane** (lanes) — A route for one kind of work, with its own steps and its own record, such as the coding lane that plans, builds on a local model, judges and records. [The coding lane](coding-lane.md)
- **trust dial** — The four-position setting (observer, assistant, partner, experimental) that decides how much the assistant may spend, run or do without asking. [Trust](trust.md)
- **approval card** (approval cards) — A card in the cockpit that stops a risky action and asks you before it goes on. [Trust](trust.md)
- **ledger** (ledgers) — The record of every cloud model call, whether it was sent, refused or failed, with the model, the reason, the tokens and the cost. [Trust](trust.md)
- **run ledger** — The cockpit panel listing the work the machine did recently, one row per run, with its time and cost. [The run ledger](run-ledger.md)

## Memory

- **memoryfield** (memoryfields) — The repository of pages the assistant and its agents write for themselves, such as what each skill does or a number they measured, read only when searched; it also holds the kit of rules, hooks and skills. [Memory](memory.md)
- **anneal** — The episodic memory, part of the Dreaming addon, off by default: a store of what happened, as episodes, that an hourly job compresses into one continuity note. [Memory](memory.md)
- **knowledge store** — The database of text someone else wrote, such as documentation and imported messages, searched for matching excerpts only. [Memory](memory.md)
- **dreaming** — Quiet jobs meant to run while you are away, such as the briefing, the reflection and the memory harvest; they leave notes and proposals, never decisions, and the dream-tick and dream-wrap jobs come with the Dreaming addon, off by default. [Dreaming](dreaming.md)
- **texting** — The sidecar for all your messaging: imported chat exports and the live Matrix chat hub. [Messaging](messaging.md)

## Your day

- **Talk** — The panel where you hold a conversation with the assistant by typing or speaking. [Talk](talk.md)
- **Morning** — The first page of the cockpit: a start to the day with the time, the night's mail, today's calendar and your objective, and from the evening an end to the day. [Morning](morning.md)
- **Inbox** — The panel that collects the messages from the apps and people you chose until you deal with them, with a reply drafted for each. [Inbox](inbox.md)
- **senses** (mark: no) — What the box notices about the computer it runs on, such as a filling disk, low memory, heat, a bad network or crashing programs, and tells you about when it matters. [Desktop senses](desktop-senses.md)

## Sharing

- **door** (doors; mark: no) — A narrow listener on one port that answers only a few kinds of request, such as the guest door friends use over Tailscale, which checks each request against your list before it reaches the model, or the web door that serves the guest assistant in a browser. [Sharing](sharing.md)
- **guest** (guests; mark: no) — A friend you invited to use a model on your box, through the guest app or the door. [Sharing](sharing.md)
- **lend** (lent, lending, lends; mark: no) — To let invited friends use the model loaded on your box. [Sharing](sharing.md)
- **tailnet** (tailnets) — A private Tailscale network. A friend normally stays on their own tailnet and you share your machine with them; inviting them into yours is the second way. The guest door is reached over it, while the web door is public on port 443. [Sharing](sharing.md)
