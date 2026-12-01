<h1 align="center">Pronis</h1>

<p align="center"><strong>A personal AI layer that runs on your own computer.</strong><br>It remembers what you tell it there, and takes on the everyday work around reading, replying, remembering and planning your day.</p>

<p align="center">
  <a href="LICENSE"><img alt="Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-2fd4c2"></a>
  <img alt="Linux" src="https://img.shields.io/badge/runs%20on-Linux-2fd4c2">
  <img alt="Local model by default" src="https://img.shields.io/badge/model-local%20by%20default-34d399">
  <img alt="Status: early" src="https://img.shields.io/badge/status-early-f59e0b">
</p>

<p align="center"><img src="docs/img/cockpit.png" alt="The Pronis cockpit: today's clock and day line, the morning greeting and objective, and the mail and agenda panels" width="900"></p>

Your chats, mail, notes, research and coding agents meet in one place. Research runs in the background, and nothing interrupts you unless you chose it. A small language model on your own disk answers by default; a cloud model is a backup you can allow when a job needs more power, and you can leave it switched off.

You see it through a **cockpit**, a page of panels in a window on your desktop or in your browser, and an **avatar** you can talk to. Every panel has a `?` button that opens a page saying what the panel shows and what is happening behind it.

Pronis stands for _Personal Reasoning Orchestrator: Notices, Interprets, Serves._

<table align="center">
  <tr>
    <td align="center"><img src="docs/img/avatar-idle.png" width="150" alt="The avatar at rest"><br><sub>idle</sub></td>
    <td align="center"><img src="docs/img/avatar-listening.png" width="150" alt="The avatar listening"><br><sub>listening</sub></td>
    <td align="center"><img src="docs/img/avatar-thinking.png" width="150" alt="The avatar thinking"><br><sub>thinking</sub></td>
    <td align="center"><img src="docs/img/avatar-speaking.png" width="150" alt="The avatar speaking"><br><sub>speaking</sub></td>
  </tr>
</table>

## What it does

| You already… | What gets in the way | What Pronis does |
| --- | --- | --- |
| Remember things | Past conversations are hard to find again | Keeps past conversations, facts about you and notes its agents wrote, and brings them into answers. |
| Look things up | Too much to read | Turns a question into a page of cited claims, from the web or from your own notes. |
| Start and end the day | The day starts in someone else's inbox | Builds a morning page (agenda, mail that matters, one objective) and an evening one (reflection, journal). |
| Write code | An agent left alone is hard to check | Runs coding agents in a terminal inside the cockpit while you watch, or on their own, every run recorded. |
| Use more than one box | A good graphics card sits idle for others | Lends your loaded model to friends over Tailscale, with a daily limit per friend, and uses theirs. |

While you are away, a job called **dreaming** looks back over the day and leaves notes and proposals for you to review.

## Private by design

- **The default model is local.** A small model (Nemotron 3 Nano 4B, about 3 GB) runs on your own disk. The installer downloads that model from its [Hugging Face page](https://huggingface.co/unsloth/NVIDIA-Nemotron-3-Nano-4B-GGUF) under NVIDIA's own Open Model License, not Apache-2.0. Unless you allow a cloud model, your chats are read only by models on your own computers.
- **The cloud is optional and capped.** Every model call passes through one local proxy that checks your spending caps before anything leaves, redacts what looks like a secret or personal data, and writes every attempt to a ledger. With no key set up there is no cloud route at all.
- **One dial sets how far it may go.** The trust dial runs from _watch_ to _unsafe_; a fresh install starts on _assist_ (agents may read but not write without asking; $0.25 per task, $2 per day, $20 per month of cloud). _Unsafe_ stays locked until you unlock it from a terminal on that computer.
- **Some actions always ask.** Installing software, writing a mail draft, acting on a web page or starting coding work puts a card in the cockpit, whatever the dial says. No answer in time counts as no.

## How it fits together

<p align="center"><img src="docs/img/architecture.svg" alt="The cockpit talks to the engine, which reaches every model through the context proxy, with sidecars and addons around it" width="680"></p>

Pronis is one **engine** and several **sidecars**. The engine is [OpenJarvis](https://github.com/open-jarvis/OpenJarvis), an open-source local-first agent framework, forked here with Pronis's changes. Each sidecar is a separate service that owns one job and talks to the engine through one fixed contract:

| Repository | Role |
| --- | --- |
| **pronis** (this one) | Composition root: installer, boot, doctor, policy, background jobs, alignment, the docs. |
| [engine](https://github.com/pronis/engine) | The OpenJarvis fork: agents, tools, memory, the chat server. |
| [context](https://github.com/pronis/context) | The context proxy every model call passes through: caps, redaction, ledger, routing. |
| [surface](https://github.com/pronis/surface) | The cockpit, the avatar and the desktop window. |
| [senses](https://github.com/pronis/senses) | What reaches the engine from outside: the ingest daemon marks it untrusted at the door and scores it before it can interrupt you. |
| [voice](https://github.com/pronis/voice) | Speech in and out: a live voice turn you can interrupt, and transcripts of voice notes. |
| [research](https://github.com/pronis/research) | The research lane: questions in, pages of cited claims out. |
| [hands](https://github.com/pronis/hands) | Desktop control: screenshots, mouse and keyboard, each input behind an approval card; terminals and password windows stay off limits. |

The engine, the surface, the context proxy, the background runner and the memory are the **core**. Everything else is an **addon**, switched on or off in the cockpit's Marketplace.

### The Marketplace

<p align="center"><img src="docs/img/marketplace.png" alt="The Marketplace: addon cards for desktop control, messages, bank statements, the morning brief, events and news, research, desktop senses and voice, each with a switch, the ones not yet published marked in development" width="900"></p>

Each addon is a card with a switch: turning it on clones and installs what it needs, links its services and adds its panels, jobs and tools. A card says what the addon does, what it brings along and how stable it is; desktop control carries its warning on the card for as long as it is on. The Companions tab installs the apps Pronis works with (Obsidian, Tailscale, Syncthing and others). Not every addon in the catalogue is open source: Messages, Bank statements and the senses' desktop sources are kept separately.

### The Blueprint

<p align="center"><img src="docs/img/blueprint.png" alt="The Blueprint: a robot figure whose parts (router, context manager, security, memory, voice, hands and others) are each labelled with what fills that slot, beside a 'Build your own AI system' summary" width="900"></p>

The Blueprint draws an AI system as a robot taken apart: each part is a job (the router, the context manager, memory, voice, the hands…) and each label is what fills it. It opens on what this box runs, and you can compare it with Pronis's defaults, OpenJarvis as shipped or a minimal local build. Click a part to see the alternatives weighed for that slot, with the decision behind the default. **Ask an AI** hands the build you picked to any AI chat as a Markdown file, and **Share** saves the whole page as one file that opens offline.

## Install

Pronis runs on a Linux desktop: KDE Plasma on Wayland and Hyprland are both used daily; Windows works through WSL2. It needs Python 3.12 (the installer fetches [uv](https://github.com/astral-sh/uv) if it is missing) and, once, the cairo and gobject-introspection headers from your package manager.

```sh
git clone https://github.com/pronis/pronis.git && cd pronis
machine/install/install.sh --dry-run   # print every action, execute none
machine/install/install.sh             # clone the sidecars, sync deps, mint tokens, link units
machine/install/model-backend.sh       # build llama.cpp and fetch the local model (~3.1 GB)
systemctl --user enable --now hai.target
```

Nothing is written outside your home directory. The installer ends with `hai-doctor`, which says what every part reports about itself; red lines before the first start are expected.

The full walk-through, from a fresh account to a box answering a question you typed, is [`docs/tutorials/first-box.md`](docs/tutorials/first-box.md). The task-shaped guides (find out what is broken, back up and restore, build a box) are in [`docs/how-to/`](docs/how-to/README.md).

### Or let your coding agent do it

If you use a coding agent (Claude Code, Codex, omp, Cursor or another one that can run commands), paste this to it from an empty folder. It installs the whole system, reads the doctor, and fixes what is broken on your machine, asking you before anything that needs `sudo`, a password or a key.

```text
Set up Pronis on this computer, from nothing to a working box, and fix whatever breaks along the way.

Source: https://github.com/pronis/pronis (the entry point; its installer clones the other repos from https://github.com/pronis).

1. Clone it: git clone https://github.com/pronis/pronis.git && cd pronis
2. Read README.md, then docs/tutorials/first-box.md end to end. That tutorial is the procedure; follow it step by step. SYSTEM.md names every process, port and contract; docs/how-to/find-out-what-is-broken.md is the troubleshooting guide.
3. Check the prerequisites the tutorial lists (Linux, Python 3.12, the cairo and gobject-introspection headers, cargo). For any system package, print the exact apt/pacman/dnf command and ask me to run it: never run sudo yourself.
4. Run machine/install/install.sh --dry-run and show me a short summary of what it will do. Then run machine/install/install.sh.
5. Ask me before machine/install/model-backend.sh: it builds llama.cpp and downloads a ~3.1 GB local model.
6. Start it: systemctl --user enable --now hai.target. Then run machine/doctor/hai-doctor.
7. Every line that is not "up": read the doctor's verbatim error, the unit's journal (journalctl --user -u <unit> -n 100) and the code it points to, find the root cause, and fix it. Re-run hai-doctor after each fix. A yellow "missing" line is an optional program and is fine.
8. When everything is up, open the cockpit at the address the tutorial gives and send one chat message to confirm it answers.

Rules while you work:
- Never paste, print or move a secret (API keys, tokens under ~/.config/hai/tokens). If a step needs a key, tell me where to put it and let me do it.
- Never add a cloud model key unless I ask; the local model is the default.
- Fix bugs in the repo checkout as small, focused changes with a test where the repo has tests (run them with that repo's .venv). Keep a list of every change you made and why.
- If the bug is in Pronis itself rather than my machine, write it up for me as an issue for the matching repo at https://github.com/pronis (what you ran, what happened, the error, your fix), and I will file it.
- Stop and ask me when something is a choice (which addons, which model, sharing with friends), not a bug.

At the end, give me: what is installed, what hai-doctor says, every change you made, and anything left for me to do.
```

## Learn more

- **[The handbook](docs/HAI-OS.html)**: what Pronis is, for a newcomer. The cockpit opens the same page when you click its name.
- **[`SYSTEM.md`](SYSTEM.md)**: every component on one page, with its port, its contract and where its decisions live.
- **[`DECISIONS.md`](DECISIONS.md)**: what was decided, what was turned down and why. Search it before proposing a change.
- **[`COLLABORATING.md`](COLLABORATING.md)**: how the project thinks about change, so a proposal fits on the first try.
- **[`machine/THREAT_MODEL.md`](machine/THREAT_MODEL.md)**: the threat model, read against the system as it runs.
- **[`SECURITY.md`](SECURITY.md)**: how to report a vulnerability privately.
- **[`docs/borrowed-ai.html`](docs/borrowed-ai.html)**: lending your model to friends, for non-technical readers.

## Status

Pronis is one person's daily system, opened up early. It changes fast, its interfaces are not frozen, and the installer is tested on a handful of machines. Issues and pull requests are welcome; read [`COLLABORATING.md`](COLLABORATING.md) first.

## Licence

Apache 2.0, see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). The engine keeps OpenJarvis's licence and notices; it is an unofficial fork, not endorsed by the OpenJarvis authors.
