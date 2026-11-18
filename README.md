# hai-os

Composition root of HAI OS — a local-first cognitive AI OS. It runs on your own machine, keeps what it learns about you on that machine, and is built to be changed by the person using it rather than shipped at them.

The system is one engine and seven sidecars. The engine is [OpenJarvis](https://github.com/open-jarvis/OpenJarvis), forked here as EvolveJarvis on branch `evolve`; each sidecar owns one job and speaks one frozen contract — the surface you see, the context window, everything the machine notices, the voice, the messaging corpus, the research stack, the hand on the desktop. This repo owns what no sidecar owns: the rules, the contract tests against the engine, the installer and one-command boot, the doctor, the policy evaluator, the alignment evals, the background operator, and the map.

## Start here

- **[`docs/tutorials/first-box.md`](docs/tutorials/first-box.md)** — from a fresh account to a running box answering a question you typed. Start here if you have not run it yet. Joining someone's tailnet to clone from their Forgejo? Its section [_If the repositories are hosted on someone else's machine_](docs/tutorials/first-box.md#if-the-repositories-are-hosted-on-someone-elses-machine) covers access, first sign-in, tokens, and the failures seen so far.
- **[`docs/how-to/`](docs/how-to/README.md)** — the task-shaped guides: find out what is broken, back up and restore, build a box, import a corpus.

- **[`SYSTEM.md`](SYSTEM.md)** — the map. Every component on one page: its port, its contract, how it enters the engine, and where its decisions live. Start here for _what is this made of_.
- **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)** — this repo in the shape every repo uses: what it owns, its seams, what breaks it. Each sidecar carries its own at `<repo>/docs/ARCHITECTURE.md`; the blank copy is [`docs/ARCHITECTURE.template.md`](docs/ARCHITECTURE.template.md).
- **[`DECISIONS.md`](DECISIONS.md)** — what is still open, what is provisional, and which calls only the person at the machine can make. Read it before changing behaviour, so you know whether you are settling a question or overruling an answer.
- **[`COLLABORATING.md`](COLLABORATING.md)** — the current state of things for anyone building on HAI OS or running their own box, starting with which platforms it runs on ([`docs/windows.md`](docs/windows.md)).

## Running it

- [`machine/install/`](machine/install/README.md) — one command from a fresh account to a running box: repos, deps, per-principal tokens, units, engine config, doctor. `model-backend.sh` builds llama.cpp and serves the local model on `:18703`.
- [`machine/boot/`](machine/boot/README.md) — systemd user units under `hai.target`, and `haictl.py status` for what is actually up.
- [`machine/doctor/`](machine/doctor/README.md) — `hai-doctor` and `hai-smoke`: what every part of the composition says about itself, stdlib only.
- [`docs/how-to/back-up-and-restore.md`](docs/how-to/back-up-and-restore.md) — backup, restore, export, delete.
- [`background/`](background/README.md) — the operator: `jobs.toml` off a timer, `dream.toml` off the engine's own scheduler.

## Understanding it

- [`docs/HAI-OS.html`](docs/HAI-OS.html) and [`docs/hai-os-blueprint.html`](docs/hai-os-blueprint.html) — the long-form pages: what it is for, and the slot-by-slot blueprint with the alternatives weighed for each slot. The blueprint opens on what a fresh HAI OS install runs, each default linked to the decision and page that explain it, and its **Ask an AI** button hands a picked build to an AI chat as a Markdown file.
- [`docs/borrowed-ai.html`](docs/borrowed-ai.html) — lending the model to friends and NGO staff, written for readers who are not technical.
- [`machine/THREAT_MODEL.md`](machine/THREAT_MODEL.md) — read against the composition as it actually runs, with a measured on/off table rather than an intended one.
- [`machine/PROFILE.md`](machine/PROFILE.md) — the hardware this was measured on. [`machine/TIINY.md`](machine/TIINY.md) — the runbook for the box arriving next.

## Working in it

- **[`RULES.md`](RULES.md)** — repos, branches, ports, gates, hard stops. Every task reads this first; it overrides older notes.
- `.conductor-check` at every repo root is the gate. Run it before committing and quote its closing line — conductor reverts a commit whose gate fails.
- [`BATCH.md`](BATCH.md) — one section per batch: what landed, what is unverified, what waits on a person. [`REPORT.md`](REPORT.md) — the review-day brief. `PROGRESS.md` — the append-only trail, one line per task.

`~/Documents/GitHub/nexus` is the archived v0.3 prototype: read-only source material, never extended.
