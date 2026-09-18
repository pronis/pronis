# HAI OS build week — shared rules for conductor tasks

Every task in the Conductor.md "HAI OS week" block reads this first. These rules
override older repo notes for the week (including "don't worry about committing" —
conductor tasks commit as evidence, always).

## Repos, branches, worktrees

- **EvolveJarvis** (engine fork): work in `~/Documents/GitHub/hai-os/EvolveJarvis` on branch
  `evolve`, which is the branch checked out there. Sequential lane — one engine task
  at a time. There is no worktree: the `~/Documents/GitHub/.wt/evolve` worktree was
  dropped 2026-09-04 when the repo went off GitHub and became a Syncthing folder —
  its per-checkout state lived inside the synced `.git` while its working directory
  sat outside every synced folder, which cannot be coherent across the two boxes.
  The directory is still on disk at `~/Documents/GitHub/.wt` — 2.7 GB, no longer
  registered by `git worktree list`, and stale source rather than a stale path: it
  has no `security/secret_proxy.py` and an `engine/_discovery.py` from before the
  NIM cloud-endpoint guard. hai-senses and hai-research resolved `openjarvis` from
  it until 2026-09-08, so both were validated against that older tree. Nothing
  depends on it now; deleting it is the owner's call.
  `main` still tracks upstream and is a strict ancestor of `evolve`; fast-forward it
  without switching branches — `git fetch upstream && git update-ref refs/heads/main
  upstream/main`. Never check out `main` and leave it checked out.
  Its own `CLAUDE.md` carries the test gate; `PATCHES.md` is the ledger: every edit
  to an upstream file is its own commit with a ledger row, opt-in behind a flag,
  default preserving upstream behavior, tests proving both sides. The ledger is
  untracked there — see the public-repo rule below.
- **Sidecars — one repo each**, at `~/Documents/GitHub/hai-os/`: `hai-surface`,
  `hai-context`, `hai-senses`, `hai-voice`, `hai-texting`, `hai-research`,
  `hai-hands`. Commit directly on `main` — no branches, no worktrees. Never touch
  a repo your task does not name; that is what makes parallel tasks safe.
- **hai-os** (this repo) is the composition root: these rules, `machine/` (contract
  tests, hardware profiles, evals, runbooks, policy, review dir), `background/`, the
  installer, one-command boot, `SYSTEM.md`, the week report. Commit on `main`.
  `~/Documents/GitHub/nexus` is the archived v0.3 prototype — read-only source
  material; nothing new lands there, and its `AGENTS.md` startup order (ports
  18789/3001/3002, `core/src.gateway`) describes the old architecture, not this one.
- **texting privacy rule**: parsers are built and tested on synthetic fixtures
  only. No task ever opens, greps, or samples a real export or anything under the
  vault's `Data Mining/` — the first real-corpus run is the owner's, from the runbook.
- **No pushes from a task.** Commit locally. Conductor itself pushes a repo when
  its batch gate (or the week report) passes — so never leave a commit you would
  not want on the remote; merging `evolve` into the fork's `main` waits for
  the owner's review day.

## Contracts

- The specs are frozen contracts: `~/Documents/vault/Work/Plans/HAI OS Fabric
  Specs.md` (Spec 1 surface, Spec 2 senses, Spec 3 connectors) and the Fabric section
  of `HAI OS Blueprint.md` (same dir). Exactly one task (surface A1) may edit exactly
  one paragraph of Spec 1 ("Open before building"). Any other spec change you think
  you need: stop, report blocked with the reason. Lanes integrate over the contracts
  at runtime, not over imports across lane dirs.
- Ports for new services: surface gateway WS `:18700`, context proxy `:18701`, senses
  ingest `:18702`, cockpit static root `:18704`. The v0.3 prototype's `18789/3001/3002`
  stay untouched.
- The memoryfield's embedder is a second `llama-server` on `18706`, `--embeddings`
  only, serving its own GGUF (`hai-llama-embed.service`, DECISIONS D.42) — the chat
  model must not carry `--embeddings`, which restricts the instance to that use.
- The local model backend (`llama-server`) listens on `18703`, and no HAI process
  may take a port OpenJarvis's engine registry probes by default (`8080` is `mlx`'s,
  `30000` `sglang`'s, `11434` `ollama`'s, …): discovery finds the backend there,
  `MultiEngine` gives it the model, and inference bypasses `hai-context` silently
  (`machine/contracts/test_engine_reaches_the_proxy.py`).

## Checks — nothing is done without one

- Every repo carries an executable `.conductor-check` at its root; conductor runs it
  after each task's commit and reverts the commit when it fails. Run it yourself
  before committing — `./.conductor-check` — and quote its closing line.
- EvolveJarvis: `.conductor-check` = the published-name scan (see `.leak-words` below)
  + ruff on src/ and tests/ + the CLAUDE.md pytest gate with a pass-count floor. Read the current `FLOOR=` out of `.conductor-check`
  rather than trusting a number quoted here — it was `8073` when this line was
  written and is `8449` as of 2026-09-04. Adding tests raises the count; a task
  that adds tests may raise `FLOOR` in the same commit, never lower it.
- Sidecars (hai-*): `.conductor-check` expects `pyproject.toml` with a committed
  `uv.lock`, `.venv/` ignored, tests under `tests/`; it runs `uv sync --locked`,
  `ruff check .`, `pytest tests`. The first task in a repo creates that layout and
  commits the lock; a missing lock fails the gate.
- hai-os: python under `machine/`, `background/`, `memory/` is run by EvolveJarvis's
  venv (`~/Documents/GitHub/hai-os/EvolveJarvis/.venv/bin/python -m pytest`), so
  it may depend on stdlib, openjarvis, pytest and pytest-asyncio only. Tests drive
  fakes in-process — a sandboxed child cannot reach a server started outside its
  own call (own network namespace), so never test against a separately-launched
  server.
- Browser checks: headless only, throwaway profile, killed in the same call. GUI
  windows only under `xvfb-run`. Nothing may open a window, tab, or notification on
  the real desktop.
- The GPU works (driver 580, RTX 4050, 6 GB) but nothing may depend on it:
  everything must pass CPU-only. Using it is fine where the same artefact still
  runs without one — since 2026-09-08 `hai-llama-server.service` serves from
  llama.cpp's prebuilt **Vulkan** build, which carries the CPU backends too and
  offloads only where a Vulkan device exists (upstream ships no Linux CUDA
  build, and a source build needs `nvcc`, which needs an admin).
- Allowed downloads, all user-local, no sudo: llama.cpp source; one
  test GGUF ≤ 2 GB (Qwen3 0.6B instruct or similar) into `~/Documents/models/`;
  the decided default model below, once, into the same directory;
  llama.cpp's prebuilt Vulkan release asset (33 MB) beside the CPU one;
  faster-whisper distil/small and Kokoro weights for the voice lane; the opencode
  release binary; python/npm deps a lane's tests need. Anything bigger or stranger:
  blocked, report.
- **Default local model (decided 2026-09-04): Nemotron 3 Nano** — the 4B edge
  variant as the runs-anywhere default, Nano Omni where vision+voice are needed;
  NOT Gemma 26B (most machines cannot run it) and NOT Qwen 27B. Test everything
  against it at the model-testing phase (D2, AL1). The ≤2 GB test GGUF above is
  plumbing only. Installed 2026-09-08 as
  `~/Documents/models/NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf` (arch
  `nemotron_h`, 2.9 GB) and served by `hai-llama-server.service` under the alias
  `hai-local` — the name every caller routes by, since the path differs per box —
  at `n_ctx` 32768 — that window is a floor, not a preference: omp's smallest prompt is
  ~10,500 tokens. No nomic-embed fallback for generation — `nomic-embed-text` is
  the embedding model, a separate role.
- GUI verification: `xvfb-run` + xprop/xdotool for native windows, headless chromium
  for pages. The real display is never touched.

## Standing principles

- **Reuse before building.** Before writing a mechanism, check the Blueprint's
  Alternatives for that slot and the specs — the field already did the R&D.
  Building fresh what a named existing tool provides is a wrong answer, not
  extra credit.
- **Context economy.** Everything you write that an AI will later load —
  configs, skills, docs, generated instructions — is as small and clear as it
  can be: clarity only, no reasoning, no filler. Reasoning goes in commit
  messages and ADRs.
- **Simplicity is judged at the owner's surface.** A feature that adds a knob,
  a file, or a concept the owner must learn is wrong unless it removes one.
  The bar is one command, one config file, one status page; power lives
  behind that surface, never on it.
- **One escalation contract.** Escalation appears in three lanes — R4 owns the
  verdict (can / learn-first / escalate, mechanical), E7's router hook only
  consumes that verdict, B7's cloud upstream is transport only. No lane
  invents its own escalation decision logic; if the verdict shape must change,
  report blocked instead of forking it.

## Hard stops — report blocked instead of improvising

- A credential, login, QR pairing, or live API key is needed → blocked. Never copy a
  secret out of any file.
- The check fails and a retry with a real fix fails again → stop, report exactly
  what you did and what failed. No third blind attempt.
- The task needs a decision the spec does not answer → blocked, name the decision.
- sudo → never; report instead.
- The owner's anneal-memory store → never touch it. The composition's own
  (`~/.local/state/hai/anneal`, named by `HAI_ANNEAL_MCP_COMMAND`) is hai's to write.

## Progress trail

- End every task by appending one line to `PROGRESS.md` at the root of the repo
  you worked in (create with a `# Progress` heading if missing, then append-only):
  `- <YYYY-MM-DD> <lane> | <task title> | <done/blocked> | <one-sentence result> | <commit hash>`
  (The vault is read-only from a task's sandbox — verified RUN-26; conductor's own
  activity log covers the vault trail. Where an older task line says "vault line",
  this is what it means.)
- **The engine fork is the repo that can leave this machine**, so nothing describing
  HAI OS itself — lanes, batches, roadmap, threat model — belongs in it. It is not
  published today: `github.com/Hurleveur/EvolveJarvis` is gone (404, checked
  2026-09-08) and the only remote is `upstream` (`open-jarvis/OpenJarvis`). What
  keeps the rule alive is the patch path — `PATCHES.md` exists so work can go back
  upstream, and a patch carries whatever the file around it says. Commit only code
  and tests there. Since 2026-09-01 `PATCHES.md` and
  `PROGRESS.md` are in its `.gitignore`: append to both as usual, never commit them,
  never `git add -f` them. Being ignored, they do not dirty the tree and do not fail
  the gate; they stay on disk for the next task and the batch report to read.
  Do not create `BATCH.md` or `THREAT_MODEL.md` there; those live in this repo.
- **No real name goes into the engine fork** — not a client, not a person. A fixture,
  a docstring, a test id or a guild name that carries one is a leak. Use the
  placeholders already there: `alex`, `sam`, `Testing Guild`. The same
  goes for file names: the invariant suite is `tests/security/test_security_invariants.py`.
- **The gate now catches that**: EvolveJarvis's `.conductor-check` greps every tracked
  file against `.leak-words`, a gitignored plain list at that repo's root. It is not
  committed, so a fresh checkout has none and the gate fails loudly saying so — write
  the list before running it. Adding a name is one line, on each box.
- Never write outside the repo you were given. Reading other repos is fine.

## Tool notes (verified RUN-26)

- snap `uv` cannot run inside a task's sandbox; use the standalone
  `~/.local/bin/uv` (installed 2026-08-31). In EvolveJarvis the built venv is also
  usable directly: `.venv/bin/pytest ...` from the worktree (same args as the gate).
- `bwrap` **does** run inside a task's sandbox — nested sandboxing is fine to
  design tests around (`machine/bench/test_sandbox_escape.py` does, live). The
  earlier "cannot exec" note came from reading `bwrap --unshare-all true`'s
  `execvp: No such file or directory` as a permission denial; it is ENOENT,
  because bwrap always makes a fresh mount namespace and that command binds
  nothing into it. Bind a filesystem and it exits 0. See
  `machine/bench/README.md` for the measurement.
- **`machine/system/run_all_gates.py` is only meaningful unsandboxed** (verified
  2026-09-08). Sandboxed it reports four false failures against a tree where all
  nine gates pass: `~/.cache/uv` is read-only, so every `uv sync --locked` dies
  with `Could not acquire lock`, and the `/dev/null` bind-mounts over denied
  dotfiles surface as `?? .bash_profile ?? .bashrc ?? .claude/agents`, which the
  per-repo char-device filter does not catch when git reports the directory
  rather than its files. A backgrounded call is sandboxed even when the
  foreground one was not, so a long run that times out into the background comes
  back with those failures. Read a red result from it against a single
  unsandboxed `./.conductor-check` before believing it.
