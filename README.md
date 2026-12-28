<h1 align="center">Pronis</h1>

<p align="center"><strong>Your own AI assistant, running on your own computer.</strong><br>Built to make you more capable, not to do your thinking for you. Shared by people who trust each other, friends or a whole community pooling their computers, not rented from a big company.</p>

<p align="center">
  <a href="LICENSE"><img alt="Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-2fd4c2"></a>
  <img alt="Box: Linux" src="https://img.shields.io/badge/box-Linux-2fd4c2">
  <a href="https://github.com/pronis/pronis/releases/latest"><img alt="App: Windows, Linux, Android" src="https://img.shields.io/badge/app-Windows%20%C2%B7%20Linux%20%C2%B7%20Android-2fd4c2"></a>
  <img alt="Local model by default" src="https://img.shields.io/badge/model-local%20by%20default-34d399">
  <img alt="Status: early" src="https://img.shields.io/badge/status-early-f59e0b">
</p>

<p align="center"><img src="docs/img/cockpit.png" alt="The Pronis cockpit: today's clock and day line, the morning greeting and objective, and the mail and agenda panels" width="900"></p>

Pronis is a personal AI assistant you run yourself. It reads your mail, keeps your agenda, researches questions in the background, runs coding agents while you work on something else, and remembers what you told it. A small model on your own disk answers by default. A cloud model is a backup you can allow when a job needs more power, behind spending caps you set.

It is measured, not guessed. On a small box at home, a local 35B model solved 8 to 14 of 17 tasks taken from real past commits when handed the test that says what "fixed" means, and none of 8 from a description alone. So when Pronis codes, a strong model writes the test and the local model makes it pass ([the bench](docs/research/2026-11-local-coding-bench.md), and [the rest of the research](docs/research/)).

It is also a blueprint. Every part of it is a slot you can see, swap and rebuild, so it can become the assistant you would have built yourself.

Pronis stands for _Personal Reasoning Orchestrator: Notices, Interprets, Serves._

<p align="center"><strong><a href="https://github.com/pronis/pronis/releases/latest">Download the app</a></strong> for Windows, Linux or Android · <a href="#your-own-box-linux">install your own box</a> on Linux · <a href="#or-let-your-coding-agent-do-it">let your coding agent do it</a></p>

## Get Pronis

### The app: Windows, Linux, Android

Download it from the [latest release](https://github.com/pronis/pronis/releases/latest): `Pronis_latest_x64-setup.exe` for Windows, `Pronis_latest_amd64.AppImage` or `Pronis_latest_amd64.deb` for Linux, `Pronis_latest.apk` for Android. The first time it opens, it asks which model to use:

- **A friend's Pronis.** Paste the address your friend gives you, with [Tailscale](https://tailscale.com) signed in on the account they added, to use the model their box lends you ([Borrowed AI, explained](https://htmlpreview.github.io/?https://github.com/pronis/pronis/blob/main/docs/borrowed-ai.html)).
- **A model on this computer.** The app comes with [Ollama](https://ollama.com): it downloads a model sized to your computer's memory and runs it there. Nothing leaves the computer.
- **Your own API key**, for any OpenAI-compatible service.

The Android app has no model of its own and connects to a box, a Linux computer running Pronis, yours or a friend's. The app gives you the assistant and its chat; the cockpit, research, mail and coding agents need a box.

### Your own box: Linux

Pronis runs on a Linux desktop: KDE Plasma on Wayland and Hyprland are both used daily; Windows works through WSL2 or a Linux virtual machine ([Pronis and Windows](docs/windows.md)), and a Mac through a Linux virtual machine ([On a Mac](docs/how-to/run-in-a-vm.md#on-a-mac)). It needs Python 3.12 (the installer fetches [uv](https://github.com/astral-sh/uv) if it is missing); desktop control, an addon that is off until you switch it on, also needs the cairo and gobject-introspection headers from your package manager. A graphics card is optional. There is no Docker image: Pronis runs as services in your desktop session, so on Windows or a Mac a Linux virtual machine is the supported route.

```sh
git clone https://github.com/pronis/pronis.git && cd pronis
machine/install/install.sh --dry-run   # print every action, execute none
machine/install/install.sh             # clone the sidecars, sync deps, mint tokens, link units
machine/install/model-backend.sh       # build llama.cpp and fetch the local model (~3.1 GB)
systemctl --user enable --now pronis.target
```

Nothing is written outside your home directory. The installer ends with `doctor`, which says what every part reports about itself; red lines before the first start are expected.

The full walk-through, from a fresh account to a box answering a question you typed, is [`docs/tutorials/first-box.md`](docs/tutorials/first-box.md). The task-shaped guides (find out what is broken, back up and restore, run it in a virtual machine) are in [`docs/how-to/`](docs/how-to/README.md).

### Or let your coding agent do it

If you use a coding agent (Claude Code, Codex, omp, Cursor or another one that can run commands), paste this to it from an empty folder. It installs the whole system, reads the doctor, and fixes what is broken on your machine, asking you before anything that needs `sudo`, a password or a key.

<details>
<summary>The prompt to paste</summary>

```text
Set up Pronis on this computer, from nothing to a working box, and fix whatever breaks along the way.

Source: https://github.com/pronis/pronis (the entry point; its installer clones the other repos from https://github.com/pronis).

First check which operating system this computer runs. Pronis runs on Linux only. On Windows or macOS, install nothing on this computer itself: read the paragraph on Windows and Mac at the top of https://github.com/pronis/pronis/blob/main/docs/tutorials/first-box.md and the page it links for my system (docs/windows.md for WSL2 or a virtual machine on Windows, the "On a Mac" section of docs/how-to/run-in-a-vm.md for a Mac). Tell me the options in a few lines and let me choose, then walk me through setting up that Linux system; anything that needs administrator rights, I do myself. From then on every step below runs inside that Linux system, either with you started there or with each command sent into it (wsl, ssh). Where those pages say a step differs there, their version replaces the tutorial's.

1. Clone it into the Linux home (under WSL2 or in a virtual machine, never into a folder shared with Windows or macOS): git clone https://github.com/pronis/pronis.git && cd pronis
2. Read README.md, then docs/tutorials/first-box.md end to end. That tutorial is the procedure; follow it step by step. SYSTEM.md names every process, port and contract; docs/how-to/find-out-what-is-broken.md is the troubleshooting guide.
3. Check the prerequisites the tutorial lists (Linux, Python 3.12, cargo; the cairo and gobject-introspection headers only if I want desktop control). For any system package, print the exact apt/pacman/dnf command and ask me to run it: never run sudo yourself.
4. Run machine/install/install.sh --dry-run and show me a short summary of what it will do. Then run machine/install/install.sh.
5. Ask me before machine/install/model-backend.sh: it builds llama.cpp and downloads a ~3.1 GB local model.
6. Start it: systemctl --user enable --now pronis.target. Then run machine/doctor/doctor.
7. Every line that is not "up": read the doctor's verbatim error, the unit's journal (journalctl --user -u <unit> -n 100) and the code it points to, find the root cause, and fix it. Re-run doctor after each fix. A yellow "missing" line is an optional program and is fine.
8. When everything is up, open the cockpit at the address the tutorial gives and send one chat message to confirm it answers.

Rules while you work:
- Never paste, print or move a secret (API keys, tokens under ~/.config/pronis/tokens). If a step needs a key, tell me where to put it and let me do it.
- Never add a cloud model key unless I ask; the local model is the default.
- Fix bugs in the repo checkout as small, focused changes with a test where the repo has tests (run them with that repo's .venv). Keep a list of every change you made and why.
- If the bug is in Pronis itself rather than my machine, write it up for me as an issue for the matching repo at https://github.com/pronis (what you ran, what happened, the error, your fix), and I will file it.
- Stop and ask me when something is a choice (which addons, which model, sharing with friends), not a bug.

At the end, give me: what is installed, what doctor says, every change you made, and anything left for me to do.
```

</details>

## Contents

- [Get Pronis](#get-pronis)
- [Why this exists](#why-this-exists)
- [Find your way in](#find-your-way-in)
- [What it does](#what-it-does)
- [How it gets the most out of a small model](#how-it-gets-the-most-out-of-a-small-model)
- [You stay in the driver's seat](#you-stay-in-the-drivers-seat)
- [AI shared within a community](#ai-shared-within-a-community)
- [The Blueprint: build it yourself](#the-blueprint-build-it-yourself)
- [A cockpit you shape](#a-cockpit-you-shape)
- [How it fits together](#how-it-fits-together)
- [Learn more](#learn-more)
- [Status](#status) · [Licence](#licence)

## Why this exists

I work in AI, and I have been working on this for nine months, much of it experimenting. I tried every assistant I could run myself: OpenClaw, OpenJarvis, Odysseus and others. I bought a small AI box to run models at home and tested local models on my laptop beside it.

They disappointed me, at code and even at simple things: research a question, summarise a meeting transcript, sort a folder. You ask, you wait, and you end up saying it to the screen: come on, do something.

The systems around the models made it worse. The ones I tried either hand a small model a big, vague task and hope, or give an agent your accounts and your shell with little standing between it and a mistake. None was built to get the most out of a model running on my own hardware.

I wanted Jarvis, from Iron Man. One assistant that knows me, answers when I talk to it, works on one thing in the background while I work on another, and tells me when I drift from what I said I wanted. One I own, that no company can take away or change under me.

So I built it, on top of [OpenJarvis](https://github.com/open-jarvis/OpenJarvis), an open-source local-first agent framework, which I forked rather than starting over. This is not just another system. It is my passion, with a lot of intent put into it, so the computer finally helps as much as it could.

I am a software engineer with a master's in cybersecurity, and I thought it through part by part: every decision is written down with what it rejected and why ([`DECISIONS.md`](DECISIONS.md)), and the rules every agent works by are on one page ([`ENGINEERING.md`](machine/alignment/ENGINEERING.md)). I built and tested it with friends, on their own computers, and kept it behind closed doors until it was ready.

The goal is not an AI that does the work for you. It is one that makes you more capable, so you can use AI to live better and be yourself. The short version is in [`WHY.md`](WHY.md).

## Find your way in

Pronis can be used two ways: you run your own, or someone you trust who runs one, a friend or a member of your community, lends you theirs.

| You are… | Start here |
| --- | --- |
| **Not technical, and want an AI assistant** that is not a big company's | [Borrowed AI, explained](https://htmlpreview.github.io/?https://github.com/pronis/pronis/blob/main/docs/borrowed-ai.html): a friend who runs Pronis lends you their AI. You get a chat app on your Windows or Linux laptop; your conversations stay on it. The [setup guide](https://htmlpreview.github.io/?https://github.com/pronis/pronis/blob/main/docs/guest-guide.html) walks you through it. The same [app](#the-app-windows-linux-android) also runs on its own, with a model on your laptop, so no technical person is needed. |
| **Someone with a good graphics card** (a gaming PC, a workstation) that sits idle most of the day | [Install](#your-own-box-linux) your own box, then [lend your model to friends](docs/sharing.md) over Tailscale, with a daily limit for each. |
| **A developer who wants their own assistant** | [Install](#your-own-box-linux), or hand the [install prompt](#or-let-your-coding-agent-do-it) to your coding agent. Then [what it does](#what-it-does). |
| **Someone who wants to design their own AI system** | [The Blueprint](#the-blueprint-build-it-yourself), then [`ENGINEERING.md`](machine/alignment/ENGINEERING.md) and [`DECISIONS.md`](DECISIONS.md). |
| **Curious about local models for coding** | [What a local model can code](docs/research/2026-11-local-coding-bench.md): measured on real past commits, with what helped and what did not. |
| **Reviewing its security** | [`machine/THREAT_MODEL.md`](machine/THREAT_MODEL.md) and [`SECURITY.md`](SECURITY.md). |
| **Thinking of contributing** | [`CONTRIBUTING.md`](CONTRIBUTING.md). |

## What it does

| You already… | What gets in the way | What Pronis does |
| --- | --- | --- |
| Remember things | Past conversations are hard to find again | Keeps past conversations, facts about you and notes its agents wrote, and brings them into answers. |
| Look things up | Too much to read | Turns a question into a page of cited claims, from the web or from your own notes. |
| Start and end the day | The day starts in someone else's inbox | Builds a morning page (agenda, mail that matters, one objective) and an evening one (reflection, journal). |
| Write code | An agent left alone is hard to check | Runs coding agents in a terminal inside the cockpit while you watch, or [on their own in the background](docs/coding-lane.md): a strong model plans, a local model does the work, every run recorded. |
| Use more than one computer | A good graphics card sits idle for others | Lends your loaded model to friends over Tailscale, with a daily limit per friend, and uses theirs. |

You can talk to it. The avatar listens, thinks and answers out loud, and you can interrupt it.

<table align="center">
  <tr>
    <td align="center"><img src="docs/img/avatar-idle.png" width="150" alt="The avatar at rest"><br><sub>idle</sub></td>
    <td align="center"><img src="docs/img/avatar-listening.png" width="150" alt="The avatar listening"><br><sub>listening</sub></td>
    <td align="center"><img src="docs/img/avatar-thinking.png" width="150" alt="The avatar thinking"><br><sub>thinking</sub></td>
    <td align="center"><img src="docs/img/avatar-speaking.png" width="150" alt="The avatar speaking"><br><sub>speaking</sub></td>
  </tr>
</table>

While you are away, **dreaming** (an addon, off until you switch it on) looks back over the day and leaves notes and proposals for you to review.

## How it gets the most out of a small model

A small local model fails when it is handed a big, vague job. Pronis is built around that fact:

- **Code does the work; the model judges small steps.** A job a local model carries is cut by code into small steps. Each item is judged once against a fixed list it must pick from, and code checks the answer. Numbers are computed by code, never by the model.
- **Look before you build.** Before building anything, an agent checks whether it already exists, in Pronis's own knowledge, the codebase, then the web, and uses or learns from what it finds. Time goes to what nobody has done yet.
- **Tests first, then the local model.** The coding lane has a strong model write the failing test and the local model make it pass, because that is what [the measurements](docs/research/2026-11-local-coding-bench.md) showed works.
- **Every model is told where it runs.** Its prompt says what it can reach, what it cannot (network, installs) and how to check its work, so it does not spend its whole budget finding a wall.

These rules are on one page, [`ENGINEERING.md`](machine/alignment/ENGINEERING.md), and every coding agent Pronis runs is handed the ones that apply to what it is building.

<p align="center"><img src="docs/img/bench-chart.png" alt="Bench chart: switching coding agent moved a local Qwen3.6-35B-A3B between 8 and 13 of 17 tasks, while showing it the original test took it from 0 of 8 to 15 of 16, and a test written by a cheap cloud model raised it to 7 of 11" width="900"></p>

## You stay in the driver's seat

An assistant that acts for you needs limits you chose. Pronis has them, with a cloud model as much as with a local one.

- **The default model is local.** A small model (Nemotron 3 Nano 4B, about 3 GB) runs on your own disk. The installer downloads it from its [Hugging Face page](https://huggingface.co/unsloth/NVIDIA-Nemotron-3-Nano-4B-GGUF) under NVIDIA's own Open Model License, not Apache-2.0. Unless you allow a cloud model, your chats are read only by models on your own computers.
- **The cloud is optional and capped.** Every model call passes through one local proxy that checks your spending caps before anything leaves, redacts what looks like a secret or personal data, and writes every attempt to a ledger. With no key set up there is no cloud route at all.
- **One dial sets how far it may go.** The trust dial runs from _watch_ to _unsafe_; a fresh install starts on _assist_ (agents may read but not write without asking; $0.25 per task, $2 per day, $20 per month of cloud). _Unsafe_ stays locked until you unlock it from a terminal on that computer.
- **Some actions always ask.** Installing software, writing a mail draft, acting on a web page or starting coding work puts a card in the cockpit, whatever the dial says. No answer in time counts as no.
- **It keeps you on track.** Each morning asks for the day's objective, each evening reflects on the day, and a written constitution ([`SOUL.shared.md`](machine/alignment/proposals/SOUL.shared.md)) puts honesty over agreement: it says when you are wrong and why, and holds a correct answer under pushback. Only your own decision changes how it behaves: what it concludes about you comes back as a proposal you accept or reject ([memory](docs/memory.md)).

## AI shared within a community

A good graphics card can answer for more than one person. Pronis lends the model you have loaded to the people you add on your Tailscale network, friends or members of a community,, and lets you use the models they lend you.

- A request goes straight from one computer to the other, with no company in the middle. Tailscale decides who may connect; your box decides who may use the model, from a list you keep. There is no key or password to hand out.
- The door it opens answers "which model do you have?" and "answer this conversation", and nothing else: no files, memory or terminal. A friend's tools and files stay on their machine, and yours on yours.
- Each friend has a daily token limit you set, and your own work goes first.
- Several laptops can [pool their memory](docs/how-to/pool-laptops.md) to run a model too big for any one of them.

The aim is GPUs combined between people who trust each other, so nobody is at the mercy of one provider. The details are in [Sharing your model with friends](docs/sharing.md); [Borrowed AI, explained](https://htmlpreview.github.io/?https://github.com/pronis/pronis/blob/main/docs/borrowed-ai.html) is the version for people who borrow.

## The Blueprint: build it yourself

<p align="center"><img src="docs/img/blueprint.png" alt="The Blueprint: a robot figure whose parts (router, context manager, security, memory, voice, hands and others) are each labelled with what fills that slot, beside a 'Build your own AI system' summary" width="900"></p>

Every AI assistant is made of the same kinds of part: something that routes requests, something that manages context, memory, security, a voice, hands. The Blueprint draws an AI system as a robot taken apart, with each part labelled by what fills it.

It opens on what your box runs, and you can compare it with Pronis's defaults, OpenJarvis as shipped or a minimal local build. Click a part to see the alternatives weighed for that slot and the decision behind the default. Pick others, and **Ask an AI** hands the build you chose to any AI chat as a Markdown file, asking what it would take to build. **Share** saves the whole page as one file that opens offline in any browser.

You start from a working system and change any part of it. The Blueprint lives in the cockpit's Marketplace ([how it works](docs/marketplace.md)); its data, every slot with its options and reasons, is [`docs/blueprint.json`](docs/blueprint.json).

## A cockpit you shape

You see Pronis through a **cockpit**: a page of panels in a window on your desktop or in your browser, like the one at the top of this page. Every panel has a `?` button that opens a page saying what the panel shows and what is happening behind it. You shape it yourself. Say you are writing a thesis. In edit mode you add a page called Thesis, put the Research panel on the left and Talk beside it, and write the week's goal in a text box across the top. Resting the pointer on a free cell shows a **+** that lists the panels you can add; resting on a name shows that panel in place before you pick it, here the Vault with the notes you changed last.

<p align="center"><img src="docs/img/cockpit-shaping.png" alt="Edit mode on a page called Thesis: the week's goal across the top, the Research panel with a page on sampling bias, Talk with an outline of chapter 3, and the add-panel list open on the free columns, resting on Vault, which shows the recently changed thesis notes in place" width="900"></p>

The **Marketplace** adds what you need. Each addon is a card with a switch: turning it on clones and installs what it needs, links its services and adds its panels, jobs and tools. A card says what the addon does, what it brings along and how stable it is; desktop control carries its warning on the card for as long as it is on. The Companions tab installs the apps Pronis works with (Obsidian, Tailscale, Syncthing and others). Not every addon in the catalogue is open source: Messages, Bank statements and the senses' desktop sources are kept separately.

<p align="center"><img src="docs/img/marketplace.png" alt="The Marketplace: addon cards for desktop control, messages, bank statements, the morning brief, events and news, research, desktop senses and voice, each with a switch, the ones not yet published marked in development" width="900"></p>

A panel can take its text from the local model ([how](docs/how-to/give-a-panel-text-from-the-local-model.md)), and the local model can now build a new panel for you from your own request: ask Talk for "a panel with my free disk space", approve the card, and a coding run writes it as a small addon of your computer alone. Code then opens it in a hidden cockpit, presses its buttons and reloads it; only a panel that passes is kept, and it appears once you turn it on in the Addons panel ([how](docs/talk.md#what-the-model-knows-about-the-box)). Asking Talk to change a panel it built ("add the number of CPUs to it") goes through the same check, and only the passing panel file is merged; in its one test run, the local model added the stat and kept the panel's others. In a first test on a Tiiny box, one run per panel, the local model built three of the four panels asked of it ([results](docs/research/2026-12-25-panel-eval.md)).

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

The engine, the surface, the context proxy, the background runner and the memory are the **core**. Everything else is an **addon**, switched on or off in the Marketplace.

## Learn more

- **[`WHY.md`](WHY.md)**: why Pronis exists, in a few lines.
- **[The handbook](docs/pronis.html)**: what Pronis is, for a newcomer. The cockpit opens the same page when you click its name.
- **[`ENGINEERING.md`](machine/alignment/ENGINEERING.md)**: the rules every agent that builds Pronis works by.
- **[`SYSTEM.md`](SYSTEM.md)**: every component on one page, with its port, its contract and where its decisions live.
- **[`DECISIONS.md`](DECISIONS.md)**: what was decided, what was turned down and why. Search it before proposing a change.
- **[`CONTRIBUTING.md`](CONTRIBUTING.md)**: how the project thinks about change, so a proposal fits on the first try.
- **[`machine/THREAT_MODEL.md`](machine/THREAT_MODEL.md)**: the threat model, read against the system as it runs.
- **[`SECURITY.md`](SECURITY.md)**: how to report a vulnerability privately.

## Status

Pronis is one person's daily system, opened up early. It changes fast, its interfaces are not frozen, and the installer is tested on a handful of machines. Issues and pull requests are welcome; read [`CONTRIBUTING.md`](CONTRIBUTING.md) first.

## Licence

Apache 2.0, see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). The engine keeps OpenJarvis's licence and notices; it is an unofficial fork, not endorsed by the OpenJarvis authors.
