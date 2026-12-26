# Lexicon

Pronis uses a few ordinary words in its own sense, and a few words of its own. This page defines each one. In the library, every place one of these words appears carries its definition: rest the pointer on it, tab to it, or tap it.

Each entry is a bullet: the word in bold, its other forms in brackets, a dash, one sentence saying what it means, and a link to the page that explains it. This page is the one source: the hover text and the lexicon section of the handbook (`pronis.html`) are read from it, and a test fails when they disagree or when a word no page uses is left in.

## Where Pronis runs

- **box** (boxes) — One computer running Pronis, with everything it keeps on it. [The box](the-box.md)
- **composition** — The root repository and everything that makes the separate programs one system: the installer, the boot, the doctor, the contract tests and the rules. [Architecture](ARCHITECTURE.md)
- **engine** (engines) — The assistant's own program, the part that thinks, remembers, calls tools and answers; it is a fork of OpenJarvis. [Architecture](ARCHITECTURE.md)
- **sidecar** (sidecars) — A separate program, with its own repository, that owns one job and talks to the rest through a fixed contract. [Architecture](ARCHITECTURE.md)
- **cockpit** — The page of panels you work in, the window onto the box. [The surface](surface.md)
- **orb** — The small desktop window with the animated face that stands for the assistant. [The surface](surface.md)
- **launcher** (launchers) — A named, fixed program the cockpit's terminal starts for you, such as the Claude Code agent. [The terminal](terminal.md)

## Extending it

- **addon** (addons) — A part you switch on or off in the Marketplace; its panels, jobs and pages exist on the box only while it is on. [Writing an addon](addons.md)
- **Marketplace** — The cockpit panel where you switch addons on and off and install companion apps. [The Marketplace](marketplace.md)
- **companion** (companions) — A program Pronis installs and wires up but did not write, such as a coding agent or a model runner. [The Marketplace](marketplace.md)
- **blueprint** (blueprints) — The map of the whole system as a page you can open: the parts, the slots they fill and where to change each one. [The Marketplace](marketplace.md)

## Models and what they may spend

- **tier** (tiers) — A named model setting, local or cloud, that a job or a role is told to use; changing the tier changes the model without touching the job. [Models](models.md)
- **lane** (lanes) — A route for one kind of work, with its own steps and its own record, such as the coding lane that plans, builds on a local model, judges and records. [The coding lane](coding-lane.md)
- **trust dial** — The four-position setting (watch, assist, partner, unsafe) that decides how much the assistant may spend, run or do without asking. [Trust](trust.md)
- **approval card** (approval cards) — A card in the cockpit that stops a risky action and asks you before it goes on. [Trust](trust.md)
- **ledger** (ledgers) — The record of every model call, sent or refused, kept by the local proxy every call passes through. [Trust](trust.md)
- **run ledger** — The cockpit panel listing the work the machine did recently, one row per run, with its time and cost. [The run ledger](run-ledger.md)

## Memory

- **memoryfield** (memoryfields) — The set of pages the assistant and its agents write for themselves, such as what each skill does or what was measured, searched only when needed and shared between boxes. [Memory](memory.md)
- **anneal** — The episodic memory that compresses what happened, hour by hour, into one continuity note. [Memory](memory.md)
- **knowledge store** — The database of text someone else wrote, such as documentation and imported messages, searched for matching excerpts only. [Memory](memory.md)
- **dreaming** — Quiet work the box does while you are away, such as the briefing, the reflection and the memory harvest; it leaves notes and proposals, never decisions. [Dreaming](dreaming.md)
- **texting** — Your history of messages from chat apps, which stays on the box and is never sent to a cloud model. [Messaging](messaging.md)

## Your day

- **Talk** — The panel where you hold a conversation with the assistant by typing or speaking. [Talk](talk.md)
- **Morning** — The page that opens your day: its objective, mail, calendar and chats that need you. [Morning](morning.md)
- **Inbox** — The panel gathering the chat conversations that wait for a reply from you, with drafts. [Inbox](inbox.md)
- **senses** — What the assistant can notice about the computer and the desktop, such as alerts on disk or heat and the files and windows in use. [Desktop senses](desktop-senses.md)

## Sharing

- **door** (doors) — A narrow listener that checks every request from outside before it reaches the model, such as the one friends use over Tailscale. [Sharing](sharing.md)
- **guest** (guests) — A friend you invited to use a model on your box, through the guest app or the door. [Sharing](sharing.md)
- **lend** (lent, lending, lends) — To let invited friends use the model loaded on your box. [Sharing](sharing.md)
- **tailnet** (tailnets) — The private Tailscale network of your own machines and the friends you invited, the only place the door is reachable. [Sharing](sharing.md)
