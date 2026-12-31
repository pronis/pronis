# RULES.md — fixed values and hard stops

What is fixed across Pronis: repos, contracts, ports, gates, and where work stops to ask. The reasoning for each is in `DECISIONS.md` and the commit that set it.

## Hard stops — report blocked instead of improvising

- A credential, login, QR pairing or live API key is needed. Never copy a secret out of any file.
- The gate fails, and a retry with a real fix fails again: stop and report exactly what you did and what failed.
- The task needs a decision the spec does not answer: name the decision.
- sudo: never; report instead.
- The owner's own anneal store: never touch it. The composition's (`~/.local/state/pronis/anneal`, named by `PRONIS_ANNEAL_MCP_COMMAND`) is Pronis's to write.

## Repos

- **EvolveJarvis** (the engine fork) works on branch `main` (the public `pronis/engine`; it was `evolve` until the move to GitHub), one engine change at a time, with no worktree. Upstream OpenJarvis is the `upstream` remote, merged in from `upstream/main`.
- Every edit to an upstream file there is its own commit with a `PATCHES.md` row. It is opt-in behind a flag whose default preserves upstream behaviour, with tests proving both sides. `PATCHES.md` and `PROGRESS.md` are gitignored there: append, never commit, never `git add -f`.
- The fork is the repo that can leave this machine: it gets code and tests only, nothing describing Pronis (lanes, roadmap, threat model), and no real name in a file; use `alex`, `sam`, `Testing Guild`. Commit authors sign as they like (D.177). Its `.conductor-check` greps every tracked file against `.leak-words`, a gitignored list written on each box.
- **Sidecars** (`surface`, `context`, `senses`, `voice`, `texting`, `research`, `hands`) are one repo each under `pronis/`, committed on `main`.
- **Texting privacy**: parsers are built and tested on synthetic fixtures only; nothing opens, greps or samples a real export or the vault's `Data Mining/`.

## Contracts

- The specs are frozen: `~/Documents/vault/Work/Plans/HAI OS Fabric Specs.md` (Spec 1 surface, 2 senses, 3 connectors) and the Fabric section of `HAI OS Blueprint.md` beside it. If you think a spec needs a change, stop and report blocked with the reason. Lanes integrate over the contracts at runtime, never over imports across lane directories.
- Ports for new services: surface gateway WS `:18700`, context proxy `:18701`, senses ingest `:18702`, cockpit static root `:18704`, the Matrix server `:18707` (opt-in, D.76; loopback client API, federation via `tailscale serve --https=8448`; its Cinny web client sits on 18708, static and loopback; each bridge's appservice listener takes one port of 18720 to 18739 on loopback, fixed per network in `texting/src/texting/bridges.toml`). The browser site (opt-in, D.209): context's web listener `18717` (`PRONIS_WEB_PORT`), the guest door's confined listener `18719` (`PRONIS_CONFINED_PORT`), oauth2-proxy `18718`, Caddy's loopback file server `18740` and its public TLS port `18443` (the router forwards 443 there; a user unit cannot bind 443). The v0.3 prototype's `18789/3001/3002` stay untouched.
- The guest door, for the people the owner shares the local model with, is a second loopback listener of `context` on `18710` (`PRONIS_GUEST_PORT`). It serves `/v1/models`, `/v1/chat/completions` and `/v1/search` (the host's SearXNG, query passed on and never kept) only; settings are in `~/.config/pronis/sharing.json`. It reaches the tailnet only through `tailscale serve --https=18710` (`machine/install/install.sh`), never funnel; the internet reaches its handlers only through the web listener, behind Google sign-in (D.209). Programs the door runs for a guest (engines, lent research) are sandboxed and reach it only through context's confined listener on `18719`, which serves `/as/<key>` alone and ignores any login header, never the tailnet-trusted `18710`; no `llama-server` behind it runs tools or MCP (`machine/contracts/test_llama_server_runs_no_tools.py`).
- Web search is SearXNG in Docker (`searxng`, D.100), bound to `127.0.0.1:18711` and nowhere else, started by `machine/install/install.sh` from the tracked `machine/install/searxng/settings.yml`. It runs `--log-driver none`, and no process logs a query (`machine/contracts/test_searxng_keeps_no_query_log.py`); its key is generated on the box, never tracked.
- The memoryfield's embedder is a second `llama-server` behind `18706` (socket-activated, D.67; it listens on `18716`), `--embeddings` only, serving its own GGUF (`pronis-llama-embed.service`, D.42); the chat model never carries `--embeddings`.
- The local model backend (`llama-server`) listens on `18703`, and no Pronis process takes a port OpenJarvis's engine registry probes by default (`8080` mlx, `30000` sglang, `11434` ollama, …): discovery would find the backend there and inference would bypass `context` silently (`machine/contracts/test_engine_reaches_the_proxy.py`).
- One escalation contract: R4 owns the verdict (can / learn-first / escalate), E7's router hook only consumes it, B7's cloud upstream is transport only. No lane invents its own escalation logic; a verdict shape that must change is reported blocked.

## Gates

- Every repo carries an executable `.conductor-check` at its root; run `./.conductor-check` before committing and quote its closing line. It re-runs itself at nice 19 and best-effort IO 7, so the owner's window never queues behind a gate.
- EvolveJarvis's gate is the leak-word scan, ruff on `src/` and `tests/`, and pytest with a pass-count floor: read `FLOOR=` out of the file. A change that adds tests may raise `FLOOR`, never lower it.
- A sidecar's gate expects `pyproject.toml` with a committed `uv.lock`, `.venv/` ignored and tests under `tests/`; it runs `uv sync --locked`, `ruff check .`, `pytest tests`.
- pronis tests drive fakes in-process: a sandboxed call cannot reach a server started outside it, so never test against a separately launched server.
- `machine/system/run_all_gates.py` is meaningful only unsandboxed (`~/.cache/uv` is read-only inside, and bind-mounted dotfiles read as untracked). A backgrounded call is sandboxed even when the foreground one was not. Confirm a red result with one unsandboxed `./.conductor-check`.
- Inside the sandbox use the standalone `~/.local/bin/uv`, never snap `uv`. `bwrap` runs there when it binds a filesystem.

## The box

- Browser checks run headless with a throwaway profile, killed in the same call; native windows only under `xvfb-run` (xprop/xdotool). Nothing opens a window, tab or notification on the real desktop.
- The GPU (RTX 4050, 6 GB) may be used, never depended on: everything passes CPU-only. `pronis-llama-server.service` runs llama.cpp's prebuilt Vulkan build, or its CUDA build where the owner of the box chose it; both carry the CPU backends too.
- The default local model is Nemotron 3 Nano 4B (`~/Documents/models/NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf`), served as `hai-local` (callers name it `own-local`, the name every caller routes by; `hai-local` is read until R7) — at `n_ctx` 32768, a floor because omp's smallest prompt is about 10,500 tokens. `nomic-embed-text` is the embedding model, never a generation fallback.
- Allowed downloads are user-local, no sudo: llama.cpp source and its prebuilt assets that `model-backend.sh` pins; one test GGUF of 2 GB or less and the default model into `~/Documents/models/`; faster-whisper distil/small and Kokoro weights; the opencode release binary; the oauth2-proxy release binary, the Go toolchain and xcaddy (with the Go modules of Caddy and its two modules) that build Caddy, pinned with their sha256 or commit in `machine/install/web.sh`; the DB-IP Lite country file and Spamhaus DROP lists that `machine/install/web_lists.py` refreshes; the python/npm deps a lane's tests need. Anything bigger or stranger: report blocked.

## Owner-facing surface

- Simplicity is judged at the owner's surface: a feature that adds a knob, a file or a concept the owner must learn is wrong unless it removes one. One command, one config file, one status page; power lives behind that surface.
- Everything an AI will later load (configs, skills, docs, instructions) is as small and clear as it can be, with no reasoning and no filler. Reasoning goes in commits and `DECISIONS.md`.

## Progress trail

- A task ends with one line appended to `PROGRESS.md` at the root of the repo it worked in: `- <YYYY-MM-DD> <lane> | <task title> | <done/blocked> | <one-sentence result> | <commit hash>`.
