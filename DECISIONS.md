# Decisions — what is still open, and what is a knob

This file is for whoever owns this system next. It is not a changelog and not a roadmap. It collects the choices that were deliberately left open, the ones that were made provisionally and can be reversed, and the ones nobody but the person sitting at the machine can make at all.

Read it if you are about to change behaviour and want to know whether you are resolving an open question or overruling a decision someone already took.

Every entry names the file that would change. If an entry and the code disagree, the code is right and the entry is stale — fix the entry.

## How to read an entry

Each one says three things: **what happens today**, **what the alternative would cost**, and **who can decide**. That last field is the important one. Some of these are ordinary engineering calls that any competent owner can settle in an afternoon. Others cannot be settled by anyone without physical access to the machine, a credential, or a licence opinion — those are marked _owner only_, and an agent working unattended must not resolve them by guessing.

There are three kinds of entry:

- **Knob** — already configurable. The default is a choice, not a law. Change it in config and nothing breaks.
- **Open** — genuinely undecided. Somebody has to pick, and the code currently does the safest available thing while waiting.
- **Owner only** — needs credentials, hardware, a real corpus, or a legal opinion. No amount of engineering effort substitutes.

## A. Knobs — configurable today

The system is configured in three places, and a new owner should learn them in this order.

**Environment variables** are the primary surface. Roughly thirty are read across the sidecars, all prefixed `HAI_`. The ones that change behaviour most:

| Variable | What it controls | Default |
| --- | --- | --- |
| `HAI_CONTEXT_UPSTREAM` | Which model server the context proxy forwards to | `http://127.0.0.1:18703` — never a port OpenJarvis probes, or the engine discovers the backend and bypasses the proxy |
| `HAI_CONTEXT_WINDOW` | The context budget the proxy plans against | see `hai-context/src/hai_context/config.py` |
| `PRONIS_CONTEXT_LOCAL_ONLY` | Privacy mode: `cloud` refuses cloud models only; any other value except `0` also refuses friends' boxes (D.199). Read from `~/.config/pronis/privacy.env`, which the Trust panel writes | off; `cloud` on a box installed after D.199 |
| `HAI_CLOUD_DAY_USD` / `HAI_CLOUD_TASK_USD` | Hard spend caps on cloud escalation, used wherever the trust dial has published no cap of its own | 5.00 / 1.00 USD |
| `HAI_CLOUD_CAPS_FILE` | Where the trust dial publishes the lit level's three caps, read per escalation (D.32) | `~/.config/hai/cloud-caps.json` |
| `HAI_CLOUD_BASE_URL` | The cloud provider endpoint | OpenRouter |
| `HAI_CLOUD_CREDENTIAL` | The credential filename to read the key from | `openrouter` |
| `HAI_INSTRUCTION_TIER` | Which instruction tier the proxy assembles | see `policy.py` |
| `HAI_ANNEAL_MCP_COMMAND` | The anneal-memory server the engine's memory plugin talks to, and through `--db`, which store it opens | none — the plugin refuses to guess (see below) |
| `HAI_MEMORYFIELD_ROOT` | Where the agent's own pages live — synced across both boxes since D.35 | unset; the tier does not register without it |
| `HAI_MEMORYFIELD_INDEX_ROOT` | Where the disposable index that searches those pages lives — per-box, never synced (D.35) | `~/.local/state/hai/memoryfield` |

`HAI_ANNEAL_MCP_COMMAND` has no default, and that is the decision rather than an omission (2026-09-08, closing D.9). Anneal keeps one SQLite store per `--db`, and a bare `anneal-memory serve` opens the one anneal picks for itself — on this box the store the owner's editor already has a server holding. Two servers on one store unlink each other's write-ahead log, and both keep reporting success while everything written after that goes into a deleted inode. So HAI OS runs a store of its own, created and named by `machine/boot/units/hai-gateway.service` under `~/.local/state/hai/anneal/`, which is outside the Syncthing set and therefore per-box. Sharing one store across the two machines is not a matter of pointing both at a synced path; it needs export/import between two stores, which nothing here does yet.

**Config files** carry the structured settings: `hai-os/background/jobs.toml` and `dream.toml` for background work, `hai-os/machine/alignment/config.example.toml` for the identity and habit machinery, `hai-context/examples/config.toml` and `memory.toml` for the proxy and its memory backends, and `hai-research/config/prospect.toml` for research scanning. The gateway's own `~/.openjarvis/config.toml` keeps upstream's defaults — including usage analytics ON, posting metadata to the OpenJarvis team's PostHog server — so a new install opts out there: `[analytics] enabled = false` (this box does; decided 2026-09-07 to leave the fork's default alone rather than diverge from upstream in a public repo).

**Compiled-in constants** are the third tier, and they are compiled in on purpose. The clearest example is the window-class blocklist in `hai-hands/src/hai_hands/blocklist.py`, which has no owner-facing knob by design: an allow/deny file is a thing the owner would have to learn and maintain, so it waits for a real need rather than being added on suspicion. If you find yourself wanting to edit one of these, that wanting is the signal that it should become a knob — see the open entry below.

### A.1 The cloud spend caps are placeholders

**Today:** `hai-context/src/hai_context/cloud.py` sets `DEFAULT_PER_DAY_USD = 5.0` and `DEFAULT_PER_TASK_USD = 1.0`, and `DEFAULT_ROUTES` pins a small model table. Those numbers were chosen by an agent building the lane, not by anyone deciding what they were willing to spend.

**Alternative:** any other numbers. They are already env-overridable, so this costs nothing to change.

**Why it is not merely cosmetic:** an API key can carry its own spending limit at the provider, and the one in use on 2026-09-06 did not — it reported no limit at all, meaning it could spend the account's whole balance. When that is true, these two constants are the only thing standing between a loop and the balance. Setting a per-key limit at the provider is the independent second guard, and it is worth having precisely because it does not depend on this code being correct.

**Who:** owner only. What a person is willing to spend, and on which models, is not an engineering question.

## B. Open decisions

### B.1 The ledger detects tampering but nothing refuses on it

**Today:** `hai-context/src/hai_context/ledger.py` hash-chains the `cloud_calls` rows, so a deleted or edited row is detectable through `Ledger.verify()`. The chain is real — a clean three-row chain reports no tampering, and deleting the middle row makes `verify()` name the row after it. But the ledger is also the budget's own enforcement input: `spent_today()` and `over_cap()` read the same rows. So deleting a row does not merely hide a call, it grants budget.

**The decision that was taken, and why:** detection reports, it does not refuse. A verifier wired to hard-fail `over_cap()` would turn a single false positive into a system that cannot escalate to a cloud model at all — worse than the tampering it guards against.

**The decision that is still open:** whether refusing should become a knob for an owner who wants it. Some deployments would rather fail closed. That would be a config flag with a documented default of report, not a change of default.

**Who:** any owner, but read the "tamper-evidence, not tamper-proofing" note in that module's docstring first. Anything that can write the SQLite file can also recompute the whole chain. What the chain buys is that a _targeted_ edit stops being invisible, which addresses the realistic failure here — a component quietly trimming its own spend — and not a determined attacker with disk access.

### B.2 Whether the context proxy enforces its own budget

**Today:** an over-budget assembly is forwarded, and the model server is left to refuse it. `policy.over_budget()` reports but does not block.

**Alternative:** enforce locally. That makes `over_budget()` load-bearing on the chat path and starts rejecting requests that currently succeed against a server whose real window is larger than `HAI_CONTEXT_WINDOW` says.

**Who:** any owner. This is a real behaviour change and should be a knob if it lands.

### B.3 Whether eviction trims the outgoing prompt

**Today:** eviction governs what the scroll tracks, not what crosses the wire. The two are deliberately different things.

**Alternative:** make them the same, so the proxy edits the caller's own request body. That is visible behaviour change for any client, and it is the kind of surprise a transparent proxy is supposed to avoid.

**Who:** any owner. Default should stay off if it is built.

### B.4 Whether the blocklist becomes an owner-editable file

**Today:** compiled in, no knob (`hai-hands/src/hai_hands/blocklist.py`).

**Alternative:** a user-editable allow/deny file. The cost is not the code, it is that the owner now has a file they must understand and keep correct, and a wrong entry silently widens what the desktop-control hand may type into.

**Who:** any owner, when a real need appears rather than on suspicion.

### B.5 Whether ambient senses may ever escalate

**Today:** `hai-senses` sets `escalate: 1.01` for the ActivityWatch and file watchdog adapters, meaning never.

**Alternative:** let ambient signals raise attention on their own. This is a policy call about what the system is allowed to interrupt you for, not a threshold to tune.

**Measured 2026-09-07, the first time the channel was live:** the bands were not in the path at all. Upstream's bridge registers its chat handler on any connected channel, so every drained watchdog event — urgency 0.1, a drop by the table above — reached the agent as a user message (the raw JSON payload), cost a ~30 s local model turn, and had its reply discarded; the scorer (`attach_triage`) had no caller on the served gateway. The channel is held off (`[channel] enabled = false` in the live config) until the queued hai-senses task makes `_deliver` score first and hand the agent only `react`/`escalate` decisions, as one sentence. That restores the bands as the gate this entry assumes; the entry itself stays his.

**Who:** owner only.

### B.6 Whether triage scoring stays a passthrough

**Today:** the triage band is chosen from the urgency the adapter stamped.

**Alternative:** a real scorer using content, sender trust and time of day. That is a separate component, and its shape depends on what the owner wants prioritised.

**Who:** owner only, for the shape; any owner for the implementation.

### B.7 Two speech-to-text engines in one sidecar

**Today:** `hai-voice` runs faster-whisper for one capability and Parakeet for the other, because faster-whisper wants CUDA/cuDNN on its loader path even when running CPU-only.

**Alternative:** consolidate on Parakeet, removing a dependency and a concept, and accept its 25 languages instead of Whisper's 99.

**Who:** any owner. This is exactly the sort of call the "simplicity at the owner's surface" rule wants made deliberately rather than left to accrete.

### B.8 Whether the voice turn needs a real-time transport

**Today:** file-at-both-ends, deliberately not Pipecat or RealtimeSTT.

**Alternative:** a live microphone turn, which means adopting one of those behind the same seams. It is a dependency decision, not a feature toggle.

**Who:** any owner.

### B.9 One note per conversation, or one per person

**Today:** `hai-texting` writes one note per conversation, so the same person's messages on three platforms land in three separate notes.

**Alternative:** merge per person across platforms. That is a format change to already-written notes, not a setting.

**Who:** owner only — it depends on how they actually read them.

### B.10 Whether the surface ships on X11 only

**Today:** the GTK window targets X11. The Wayland path needs `gtk-layer-shell` and a different anchoring story, and nobody has recorded which session type the owner actually runs.

**Alternative:** build the Wayland path. See also D.1 — the hand has the same split for a harder reason.

**Who:** owner only, since it depends on their desktop.

### B.11 Whether a sandbox that cannot start an X server should be handed GUI work

**Today:** the only real-display assertion in `hai-hands` is observable to the unsandboxed gate and to nobody else. An agent working in a sandbox cannot see whether the thing it built actually draws.

**Alternative:** stop routing GUI verification to sandboxed workers, or give them a display. This is a workflow decision about how work is handed out, and it affects every future task in that repo.

**Who:** any owner.

### B.14 What to do about the shell tool's environment inheritance

**Today:** OpenJarvis's shell tool runs commands through its compiled Rust backend, which passes its own environment straight to the child — proven 2026-09-07 with a marker variable, not read off the code. The repo _has_ a test asserting the parent's variables are invisible to the child, marked skip with the reason `Rust backend inherits parent env — no env isolation` (`tests/tools/test_shell_exec.py`, around lines 154 and 168); three neighbours are skipped the same way, recording that the backend also has no timeout and does not truncate output. Known gaps written down as skipped tests rather than open bugs, so a green suite never mentions them. Why it matters: the gateway service starts with a token in its environment, so a command the model runs in that process can read it. Today that is only the local token the llama server uses, and the gateway listens on this machine only — but anything secret that ever enters that process is readable the same way, and a model talked into running a command is exactly the threat hai-context's taint and egress rules assume. One limit: not confirmed that the running agent offers the tool to a model, only that it registers whenever the tools package loads.

**Alternative:** filter the environment before handing it over (the Rust call takes no environment argument today, so its signature changes), stop preferring the Rust backend for shell commands, or accept it and keep secrets out of that process. Every fix is an upstream divergence in the public repo.

**Deferred 2026-09-07 by the owner:** accepted for now — keep secrets out of that process. Reopen the day something secret has to enter the gateway's environment.

**Who:** any owner.

### B.15 When the eight old sidecar directories get deleted

**Today:** the 2026-09-08 relocation copied the sidecar repos into `hai-os/` rather than moving them, so a second copy of each still sits at its old path under `~/Documents/GitHub/`. Those eight copies were removed from Syncthing on 2026-09-08 by `scripts/unshare-old-sidecar-folders.sh`, which leaves the directories untouched on disk and writes the removed folder blocks to `~/.local/state/syncthing/removed-folders-<date>.xml` so re-sharing is a paste. They are a rollback copy and nothing else: no service, unit, config or venv points at them any more, five of the eight are one commit behind the copy inside `hai-os/`, and none of them holds work the new copy lacks. Keeping them costs 872 MB, most of it EvolveJarvis, and neither copy holds an ignored config file (`local.env`, `.env`, `config.toml`) the other lacks.

**Alternative:** delete them once the composition has run a while from its new home and the other box has been migrated too — at which point the git remotes, not the directories, are the rollback.

**Deferred 2026-09-08 by the owner:** keep them as a rollback copy. Revisit once the other box is migrated and `hai.target` has come up clean from the new layout for a few days.

**Who:** any owner.

### B.18 The local model is too small for a coding agent, resolved 2026-09-08

**Today:** the cockpit's coding mode has a terminal, and its `omp-hai` launcher routes omp through hai-context so a coding turn is metered, redacted and logged like every other model call. The path is proven end to end (2026-09-08): the request reaches the proxy and is recorded in `transcripts.sqlite3`. It then fails at the backend. omp's smallest possible prompt — `--no-tools --no-lsp`, a one-line system prompt — is about 10,500 tokens, and `llama-server` is serving the 2 GB plumbing GGUF (`Qwen3-0.6B-Q8_0`) with `n_ctx` 8,192. The error is llama-server's own: `request (10500 tokens) exceeds the available context size (8192 tokens)`.

So the metered launcher is wired and unusable, and the unmetered one — omp as the owner already configures it — is the one that actually codes. Both are in `hai-surface/terminals.toml`, side by side, which is honest but is not an answer.

**Alternatives:** (a) raise `llama-server`'s `-c` in `machine/install/model-backend.sh` — cheapest, but 0.6B cannot code whatever context it is given; (b) install the decided default local model (Nemotron 3 Nano, RULES.md 2026-09-04) and size the context to it — this is the real fix and costs a download and RAM; (c) let `omp-hai` reach a cloud upstream _through_ hai-context, which is what the proxy's cloud path and the trust dial exist for — metered coding with a capable model, at a cost per turn; (d) accept that coding stays outside the composition and delete the `omp-hai` launcher.

**Who:** the owner — (b) spends disk and memory on his box, (c) spends money.

**Answered the same day: (b).** `~/Documents/models/NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf`, 2.92 GB, arch `nemotron_h` — which the pinned llama.cpp build already carries, so no rebuild — served by `hai-llama-server.service` at `n_ctx` 32768. Nothing else needed telling: hai-context measures the window off llama-server's `/props`, and the unit is the only place the path is written.

Measured end to end, not predicted. One `omp --profile hai` turn through the proxy: a 24,235-token prompt, `truncated = 0`, HTTP 200, recorded as exchange 324 in `transcripts.sqlite3` (13:57:09 → 14:07:44 UTC). The window was the whole blocker and it is gone.

**A throughput problem replaced it, and the same day it went too.** On CPU that turn cost ten and a half minutes: 634 s of prompt evaluation at 38.2 tokens per second, then generation at 3.47. the owner's answer was that `RULES.md`'s rule forbids _depending_ on the GPU, not using it — which is right, and was a misreading on my part.

_Superseded by D.221: upstream now has one._ There is no Linux CUDA build to install: upstream ships CUDA assets for Windows only, and a source build needs `nvcc`, which needs an administrator. The prebuilt **Vulkan** asset of the same pinned build is the path, and it does not create a dependency — it carries the same per-microarch CPU backends, `llama-server` does not link `libvulkan` (only `libggml-vulkan.so` does, and ggml loads backends at runtime), so the one binary offloads where there is a Vulkan device and serves from the CPU where there is not. Verified both ways on this box: 3469 MiB of VRAM in use when it runs normally, and `--device none` still answering `{"status":"ok"}`.

The same prompt, 24,235 tokens, `truncated = 0`, on the same model:

|  | prompt eval | generation | omp turn, end to end |
| --- | --- | --- | --- |
| CPU build | 38.19 tok/s (634 s) | 3.47 tok/s | 637 s |
| Vulkan, RTX 4050 | 1068.56 tok/s (22.7 s) | 29.11 tok/s | 24.6 s |

Recorded as exchange 331 in `transcripts.sqlite3`, 14:37:34 → 14:37:57 UTC. So the metered coding lane is usable, and the cloud escalation is no longer needed to make it so — it stays what it always was, the lane for work this model is too small for, spent against the dial rather than against latency.

### B.19 Whether memoryfield replaces Claude Code's own memory notes — answered 2026-09-16, D.25

**Today:** Claude Code keeps what happened in per-project memory notes under `~/.claude/projects/*/memory/` (about 200 notes across ten projects), each project's `MEMORY.md` index loaded into every session, and it keeps continuity in the owner's anneal store. Since 2026-09-15 it also has `hai-memory` over MCP: the memoryfield the engine reads, seeded with a page per skill, repo, installed tool and script (158 on this box), searched by meaning.

**What replacing the notes would cost:**

- Recall becomes a tool call the model has to decide to make; the index is in context today without one.
- The notes cross both boxes inside `~/.claude`. The pages did not, at the time this was answered: they lived in `~/.local/state/hai/memoryfield`, which is per-box, and the server runs from `hai-context/.venv`, which Syncthing ignores. The shape named here as the way out — a synced pages directory with the disposable index kept per-box — is what D.35 went on to build.
- Search needs Ollama running; the notes need nothing.

**What it would buy:** one store across every project instead of one per working directory, found by meaning rather than by the words an index line happens to use, and the same store HAI OS's engine reads.

**Not in question either way:** anneal keeps continuity, and CLAUDE.md keeps instructions.

**Who:** the owner. The files that would change are the Memory section of `~/.claude/CLAUDE.md`, and the notes themselves, migrated into pages.

### B.20 Agents running as the owner can read the engine's connector credentials

**Today:** the engine keeps each connector's secrets (IMAP app passwords, Gmail OAuth tokens) in plain JSON under `~/.openjarvis/connectors/`, mode 600. That stops other users, not other processes of the same user: a coding agent in a cockpit terminal runs as the owner and can read the files directly, whatever the engine's HTTP routes allow. The unattended coder cannot, because its sandbox puts HOME on a tmpfs (`background/coder.py`). The HTTP side is closed since 2026-10-09: `/v1/mail/recent` answers `mail_read_principals` only, and connect/disconnect/sync answer `connectors_write_principals` only (D.77).

**The decision that is still open:** how to keep the secrets out of an agent's reach. Options seen, none weighed yet: hide `~/.openjarvis` from the terminal agents' sandboxes (Claude Code's `denyRead`, omp's equivalent), which covers the agents HAI OS launches and nothing else; or keep the secrets where only the engine process can open them (systemd `LoadCredential`, as the cloud key already does, or the kernel keyring), which changes how the engine's connectors store and load tokens. Also unchecked: whether an agent can have the engine's chat search indexed mail through the knowledge tools, which would read the same mail without any credential.

**Who:** the owner; deferred by him on 2026-10-09 ("something to take care of later").

## C. Contract questions still unanswered

These came out of building against the specs and change the specs themselves, so they are contract changes rather than implementation choices.

- **The ledger event carrier.** Using `ACTIVITY_SNAPSHOT` / `ACTIVITY_DELTA` instead of `CUSTOM` is recommended with reasons in the batch report, but it changes the spec's mapping table.
- **Two mapping-table corrections that follow from the engine as built.** `toolCallId` and `toolCallName` are not on the bus, and `INFERENCE_START` cannot be attributed to a thread. Either the table is amended or the engine changes.
- **Whether the second chat surface is in scope.** `POST /v1/agents/{agent_id}/messages` is a differently-shaped chat source that the surface does not consume.
- **Whether the security invariant suite is extended** to the approval-policy and credential-audit layers, and to the ACP permission policy, or whether their own patch-local tests are treated as sufficient.

## D. Owner only — no engineering path around these

### D.1 The Wayland hand needs root once

`ydotool` writes to a uinput device. The repos record this as needing a udev rule or group membership, and therefore sudo — but **that half is already satisfied on this machine, measured 2026-09-06**: `/dev/uinput` exists as `crw-rw---- root input`, the account is already in the `input` group, and opening the device for writing succeeds right now. So the permission is not the blocker anyone thought it was.

What is still missing is the `ydotool` package itself, which is not installed and does need an administrator to install once. Note also that this box runs an X11 session (`XDG_SESSION_TYPE=x11`), so nothing needs the Wayland hand today — it matters only if the desktop session changes.

**Resolved 2026-09-30, without root.** The session did change: the box runs KDE Plasma on Wayland since the 26.04 upgrade. `hai-hands` now carries a `WaylandBackend` beside `X11Backend`, chosen from `XDG_SESSION_TYPE`. It writes to `/dev/uinput` from the standard library, so `ydotool` is not needed and nothing is installed; `ydotool` would also have typed US key positions on a Belgian layout. On another box the one owner step left is the `input` group. Not yet seen on a live session: a click, a keystroke and a window activation as KWin receives them (`hai-hands/docs/wayland.md`).

### D.1b The accessibility dependency, resolved 2026-09-06

This was an owner-only entry for a few hours and no longer is, so the resolution is recorded here rather than deleted — the pin below is not guessable and someone will otherwise widen it.

The desktop-control hand can read the accessibility tree only if PyGObject is importable inside its virtual environment, and building PyGObject needs development headers that an administrator installs. Those are now installed (`libgirepository1.0-dev`, `libcairo2-dev`), and the outcome was then measured rather than assumed:

- `pygobject==3.50.2` builds cleanly and `Atspi` version 2.52.0 imports through it.
- `pygobject==3.52.4` fails with `Dependency 'girepository-2.0' is required but not found`. The 3.52 series moved to girepository-2.0, which Ubuntu 24.04 does not ship.
- So the usable constraint is `pygobject>=3.50,<3.52`, and it will stay that way until the distribution moves.

One trap worth writing down: `libgirepository1.0-dev` provides `gobject-introspection-1.0.pc`, and there is no `girepository-1.0.pc` or `girepository-2.0.pc` on the system at all. A `pkg-config --exists girepository-1.0` check therefore reports the headers missing when they are present. Probe by building, not by pkg-config name.

`hai-hands/docs/wayland.md` records the full path in detail so that whoever picks this up is not designing from scratch; nothing in it is implemented, on purpose.

### D.2 Every first live run

Several components have never been run against the real thing, only against fixtures, because a task or an agent may not hold a credential or open a private corpus:

- the first real-corpus run of the texting importer, whose runbook has only ever been exercised against fixtures;
- the first real-vault run of the research connector, which needs the vault path and an API token.

Two entries that stood here were closed on 2026-09-06 and are recorded rather than deleted, because the next reader will otherwise wonder whether they were ever done.

**The first run against a live engine.** The shared local token now exists at `~/.config/hai/token`, and `machine/doctor/hai-smoke` brings the whole composition up green — the engine on port 8000, the model server on 18703, and the three sidecars on 18700 to 18702 — with a completion proven to cross the context proxy rather than reaching the model directly.

**The first real cloud call.** Run against OpenRouter with a real key. The whole contract held on the first attempt: the egress descriptor was written before the request left, the answer came back from the pinned model, the ledger recorded one row priced from the cost the provider itself reported rather than from local arithmetic, the hash chain verified clean, and the descriptor resolved to `model_match: match`, meaning the model that answered was the one promised in advance. It cost fractions of a cent. `hai-context/scripts/cloud_live_check.py` is the repeatable version of that run; it is a standalone script rather than a test, because it needs a real credential and real network, and neither belongs in a suite that runs unattended.

### D.3 The wake word is a licence question

Ship openWakeWord's CC-BY-NC-SA weights, train a model from scratch, or stay always-awake behind push-to-talk. Nothing depends on the answer yet, so it is cheap to defer — but it is a licensing call, not a technical one.

Decided 2026-11-14 (owner: it has to run locally, and selling it later stays open): neither. sherpa-onnx's open-vocabulary keyword spotter (Apache-2.0 code and model, 3.3M parameters, ~20 MB) takes the phrase as text, so "hey jarvis" needs no training run and no non-commercial weights (hai-voice `fad4a5f`, `engines/sherpa_kws.py`, `--dictate`). Measured on Kokoro speech, not a microphone: 91% recall, 0/120 near-miss wakes, 3% of a core. Known limit: the spotter fires 0.35-0.9 s after the phrase, so speech run straight on can lose its first word; locating the phrase from keyword timestamps was tried and dropped. Training openWakeWord from scratch stays the fallback if a real room shows the spotter's recall too low.

### D.4 The Matrix stack

`hai-texting/docs/compose.yaml` is a reference with placeholder credentials. Standing it up means bridge registration files and pairing real messaging accounts from the owner's own devices.

### D.6 What the file watchdog actually watches

The default roots are a guess about one person's habits. A new owner's directories are different, and the guess is in config for exactly that reason. Decided for this box 2026-09-07: a tree under version control needs no mtime sweep, so `~/Documents/GitHub` left `DEFAULT_PATHS` (hai-senses `4963376`) and the live unit's `paths.conf` drop-in names the vault and Downloads only. The same day showed both senses feeds replayed history on a cold start (the window feed back to February, the watcher treating every file as new — 335,950 events in an hour, ~97/s, nothing reading them, 134 MB); both are fixed and measured live (a fresh watcher start: 36 genuine events in a minute, against 242,279 before). The 134 MB was deleted on his decision, after checking nothing predated that morning: window and AFK rows were copies of ActivityWatch's own records, still intact for February, May and September; watcher rows were paths and timestamps only. The watcher has run since 12:38 on 2026-09-07 (unit start time); the queue it feeds drained for the first time that evening, once the pair reached the live config (see B.5 for what that showed).

### D.7 Publishing gates stay manual

The research connector never filters on the `publish:` field, and that is deliberate: making it do so would create a second, quieter path to publishing something. Publication stays a single explicit human action.

### D.9 Which plugin modules the engine loads

`[plugins] modules` alone did nothing for the senses channel — `serve` also needs `[channel] enabled = true` and `default_channel = "senses"`, or `_resolve_channel` returns `None`; both `install.sh` and `SYSTEM.md` now carry the pair. `matrix.plugin` stays out of `modules` until it moves under `hai-senses/src/`, where the gateway unit's `PYTHONPATH` can reach it — decided over installing the sidecar into that venv, which has silently lost packages before.

`hai_context.memory.plugin` is in as of 2026-09-08, with a store of its own: see the knob **HAI_ANNEAL_MCP_COMMAND** in section A for why the alternative — a second view onto the owner's store — is not a configuration choice but a corruption.

### D.10 Nothing writes to the memory store the composition now owns

Registered is not written. `hai_context.memory.plugin` puts anneal under `MemoryRegistry` key `anneal` and the engine's own default backend stays `sqlite` — correct, and it means nothing writes an episode unless a caller asks for the key by name. The caller that should is `background/dream_tick.py`, whose tick takes an anneal port and whose CLI passes `_UnwiredPort("anneal")`.

What that port is for is worth being exact about, because "the memory store is unwired" invites the wrong fix. The tick touches anneal in exactly two places: `land_wrap` (`prepare_wrap` → `compress` → `save_continuity`, one wrap at the end of a run) and `episodes_from_failures`, which turns a failed trace into an episode a later session can be asked about. Both are deliberate, few, and shaped like something a mind would later query by intent. Anneal is not a monitoring sink, and nothing metered belongs in it — a per-tick record of what the box spent would bury the handful of episodes that carry meaning under thousands that carry none, and make `recall` a log search.

Accounting has its own path and always did. The tick's `cost_so_far` port is the money ledger and the soft-budget gate reads the token meter; neither goes near anneal, and the tiles on the cockpit read those numbers from their own sources. The other unwired ports — `briefing`, `obsidian`, `traces`, `approvals` — are likewise their own seams, listed here only because the same CLI stubs them.

The token meter is no longer one of them. BG3's `runner.read_daily_tokens_spent` has read hai-context's `/v1/tokens/spent` since `1d9d99d`, and the dream tick's own CLI now uses the same reader — until 2026-09-08 it passed `lambda: float("inf")`, which `daily_budget_mode` reads as "spent everything", so the tick refused itself on every run it ever made. Live after the fix: 52,959 tokens of a 150,000 ceiling, mode `normal`.

**Closed 2026-09-15.** Every port is wired (`background/dream_ports.py`), and `_UnwiredPort` is gone. The anneal writer is the engine: `POST /v1/memory/wrap/{prepare,save,cancel}` in EvolveJarvis's `api_routes.py` calls the anneal server the gateway already holds, for a principal named in `[security] memory_wrap_principals`, because a second process opening that store unlinks its WAL. The local model did the compressing at first (see below). anneal refuses a continuity file without its four sections, so a wrap the tick cannot compress is cancelled rather than saved empty. The briefing is written straight into the private vault (`Briefings/dream-briefing.md`), not through an Obsidian plugin, so it lands whether or not Obsidian is open.

The first live tick (2026-09-15, 14:25) ran the whole path: briefing note written, wrap opened, compressed, saved with a 200. The mechanism holds, but the content does not. The continuity file the local model wrote passes anneal's section check and invents most of what it says (pattern names like `connection_pooling_bottleneck` that look lifted from anneal's own instructions; its "zebrafish" was not invented, it came from a smoke-test episode that used the word as a marker). A continuity file is what every later session reads as settled fact, so whether the tick keeps compressing with the local model, builds the four sections mechanically from the episodes, or stops wrapping until a stronger compressor exists is open, and it is the owner's call (the file that would change is `background/dream_ports.py`, `EngineAnneal.compress`).

**Decided the same day:** compression goes to the cloud on a free model, through hai-context's new `wrap` purpose, the one purpose the scheduler may escalate for (D.13). The wrap also left the tick. `background/dream_wrap.py` runs it as its own job (`jobs.toml` `dream-wrap`, `min_interval = "1h"`), because the engine records episodes whether or not the owner is away, and an hourly wrap is often enough for a continuity file.

The invented file did not wait for the next wrap: `background/rebuild_continuity.py` records the decision to rebuild as an episode, opens a wrap through the engine and saves the four sections built by rule from the episodes, nothing graduated. Run 2026-09-15 19:49, it landed (episode `f95444b5`, 792 chars, three episodes).

_Who can decide:_ any owner. These are engineering, not judgement.

### D.13 One token per caller, and the one rule that reads the name

**What happens today.** Every sidecar port authenticated with one shared secret read from `~/.config/hai/token`, so a service could establish that its caller knew the token and nothing else: the gateway, hai-surface, the scheduler, the doctor, the evals harness and a shell one-liner were indistinguishable. Since 2026-09-08 the installer mints one file per caller under `~/.config/hai/tokens/` — `gateway`, `surface`, `senses`, `scheduler`, `doctor`, `evals`, `cockpit` — and `auth.principal()` returns the caller's _name_ instead of a boolean. `is_authorized` is gone from both sidecars that had it; there is one way to authenticate, not two.

Per-caller tokens with no rule reading the caller would be a rename with extra files, so one rule landed with them: **only `gateway` may drive hai-context's cloud escalation lane.** The refusal is a 403 at the top of `escalate()` (`hai-context/src/hai_context/app.py`), the one door into the lane, rather than scattered across the call sites that reach it. Every known principal keeps the plain proxy path, the metering routes and the ledger; only the engine can spend the owner's cloud budget, so a leaked surface or scheduler token cannot.

**Narrowed 2026-09-15.** The scheduler may now escalate for one purpose, `wrap`, pinned to `google/gemma-4-31b-it`, because the local model's anneal continuity came out invented (D.10). The first pin, the free variant, was refused by OpenRouter: the owner's account requires zero data retention and no provider serves the free model under it. The owner chose the paid model over a different free one (ZDR endpoints from $0.10 in and $0.34 out per million tokens, well under a dollar a month at one wrap an hour). `PRINCIPAL_PURPOSES` in `hai-context/src/hai_context/cloud.py` is the whole list of such exceptions: every other principal and every other purpose still meets the 403, and the day, task and month caps apply unchanged. A leaked scheduler token can therefore buy wrap compressions on a free model and nothing else. What that call sends leaves the box: the wrap package carries the composition store's episodes to OpenRouter and to whichever provider serves the free model.

**Why one file per principal rather than one map file.** The installer already mints exactly this shape — mint-if-absent, `umask 077`, `chmod 600`, "unchanged" on a re-run — so a `for` loop over the principal list reuses that idiom verbatim and stays idempotent per principal: adding a caller later mints only the missing file. A single `principal=secret` map would need read-modify-write to add one, and could never be narrowed further; per-file is also the only shape a future `LoadCredential=` can hand to exactly one unit.

**An already-installed box.** `~/.config/hai/token` stays, and its secret _becomes_ `tokens/gateway` byte for byte — the installer copies rather than mints when it finds one. So the engine's exported `LLAMACPP_API_KEY`, hai-research (which reads that path and is not in this change), the cockpit URL in the docs and every `cat ~/.config/hai/token` one-liner keep authenticating exactly as they did, as the gateway. A box that has not re-run `install.sh` has no `tokens/` directory at all: `read_tokens` then loads the single file as `gateway`, which is the authority every holder of that file already had, so nothing 401s on the next restart and nothing silently loses escalation.

**What it costs.** Attribution and lane restriction, not isolation: anything running as the owner's Unix user can read every file in `tokens/`, exactly as it could read the single one. Narrowing that further is D.11's question, not this one. The cockpit's page still receives a token a human pastes from a file, so whoever can read `tokens/cockpit` can open the cockpit.

_Who can decide:_ any owner. Engineering, already done.

## E. Closing an entry

When a decision is actually made:

1. Change the code or the config, and say in the commit message which entry this closes.
2. Delete the entry from this file, or rewrite it as a **Knob** entry in section A if the outcome was "make it configurable".
3. If the decision was recorded in a repo's own `BATCH.md` under "Decisions only the owner can take", strike it there too, or the two lists drift.

A decision that is made but left written here as open is worse than one that was never recorded, because the next reader will spend time re-deriving an answer that already exists.

### D.11 Safe by default, and the owner tier has a clock

Two questions settled on 2026-09-08, after the threat analysis rated an unstamped ingest path and a collapsed trust tier as the two highest risks it found.

**Safe by default.** `security.taint_tracking` and `channel.identity.enabled` both default to `false` upstream, and were absent from this box's config, which is the same thing: a control that is switched off is not a control. Neither varies with the trust dial — the dial is about how much autonomy the owner grants, and these are about telling the owner apart from everyone else — so `security_toml` in `background/trust.py` now emits them for every dial, and `machine/install/install.sh` writes them into any config it creates. An install that predates the change keeps its file: the installer refuses to rewrite a config it did not create, and prints the two blocks to add instead.

Both identity lists ship empty. With no entry every sender resolves to `unknown`, which is the honest reading of a box whose owner has not yet said which addresses are his, and it widens the gated sink set rather than narrowing it. Filling `owner` is a separate decision and belongs with the one below.

**The owner tier has a clock.** `owner` may mean "a human is present", not "this address is his" — an unlock with a time to live, in the shape gpg-agent and polkit already use. The cost is not code. It is that the background operator stops carrying the owner's authority between unlocks, which is simultaneously the point of the control and a real cut to what an always-on system can do; the owner accepted that trade rather than have a message from a stolen phone arrive as him. Nothing implements this yet. `docs/identity.md` carries the survey it came from, including why a face may shorten an owner session and never start or extend one: NIST 800-63B is explicit that a biometric is not a secret, and the camera hai-senses would use is exactly the external one Windows Hello stopped trusting after CVE-2021-34466.

The file that would change first is each sidecar's `auth.py`, which today answers "was this token right" and would have to answer "who is calling" before a tier can mean anything at a socket.

### D.12 Two mechanisms recorded, deliberately not built

Both came out of the 2026-09-08 threat work. Neither is implemented, and this entry exists so the next reader does not re-derive them from scratch or, worse, build them because they sound obvious.

**A request judged from outside the lane that emitted it.** Every content judgement in the system today is made by the lane holding the content: `auto_detect_taint` scans a tool result inside the executor that just received it, and the approval prompt is written by the same turn that wants the approval. That is the structural weakness a prompt injection exploits — text that can steer the turn can also steer the turn's account of itself. The alternative is a second model, given the request and its provenance but not the lane's goal, asked only whether this action is what the owner would sanction. It is a real cost (a second inference per gated call, a second thing to keep aligned) and a real gain (the judge cannot be talked out of its verdict by the content it is judging, because it is not trying to complete the task). Deferred until the configurable taint work lands and shows where the false refusals actually are — building the judge first would mean tuning it against guesses.

**Declaring what is always safe, at setup.** The taint and approval machinery has one default and no owner-supplied exceptions, so every reduction in noise today is a code change. The alternative is that first-run install asks the owner to name his own standing exemptions — these directories, these MCP servers, these senders, this class of command — and everything outside that list keeps the strict default. This is the same knob as the trust dial but scoped by object rather than by autonomy level, and it inverts the current failure mode: instead of the owner turning a control off wholesale because it fired once too often, he narrows it where it was wrong.

That would be the first thing this system ever asks its owner, which is worth naming, because **there is no first-run interview and there never was**. `machine/alignment/` derives `proposals/SOUL.md` and `proposals/USER.md` from files the owner has already written (`~/.claude/CLAUDE.md` and his writing-style skill), quoted with `source:line` citations, precisely so the system does not interrogate him for a user model he has already committed to disk. Installing either draft is his review step and has not happened: as of 2026-09-08 the live `~/.openjarvis/` holds neither `SOUL.md` nor `USER.md` nor `MEMORY.md`. So asset A7 in the threat register — the constitution and user model, rated Med confidentiality and High integrity — does not exist on the running machine, and the register should say so rather than rate a file that is only a proposal.

### D.14 A refusal the owner can overturn

Settled 2026-09-08. This one is a genuine loosening of a security control, and a reasonable person could take the other side, so the argument is written out rather than assumed.

**What was there.** `SINK_POLICY` in the engine's taint module names three things that may never happen: PII or a secret reaching `web_search`, and a secret reaching `channel_send` or `code_interpreter`. Upstream, a hit on that policy returns a refusal from the executor with no approval offered anywhere on the path — unlike the `EXTERNAL_SINKS` gate beside it, which asks. The asymmetry is deliberate upstream: these three are the cases where a mistake leaks the owner's data to a third party, and an absolute rule cannot be persuaded out of by the very content it is judging.

**What it is now.** Behind `security.sink_policy_asks`, which this composition turns on and the engine still defaults off, the lane asks its owner first. A denial refuses, no callback refuses, and nobody answering before the approval timeout refuses — the flag offers a question, it never turns the policy off.

**Why the trade is defensible here.** An absolute rule is stronger only where it is right often enough to be obeyed. Before the configured sensitive list (engine patch #18) the detector ran generic SSN/email/card/phone regexes, so any fetched page carrying any email address cost that turn its `web_search`, and the practical result of an unarguable rule was pressure to turn taint tracking off entirely. A precise detector plus a question the owner can answer keeps the control switched on. And this box has an owner who is reachable within the approval timeout, which is the condition the whole argument rests on.

**Why someone would disagree, fairly.** The thing asking for the exception is a lane that may already be carrying injected content, and the prompt it composes is the owner's only view of what is happening. A patient attacker does not need to defeat the policy; it needs the owner to click approve once while tired. An absolute rule has no such failure mode. Anyone running this composition without a reachable owner, or with a lane that is exposed to strangers rather than to him, should leave the flag off — which is why the default is off and this file is what turns it on.

**What holds the line where the flag opens it.** A taint ask carries the violated labels in its prompt and gets its own permission key (`tool_call:<tool>#taint`). Without that, an "always approve web_search" remembered from a routine confirmation would silently cover a later call carrying the owner's own PII into the same tool, and every taint ask across every tool would have shared one key. The file that would change first is `EvolveJarvis/src/openjarvis/security/approval_gate.py`; the flag is written by `background/trust.py`'s `security_toml`, checked on an existing config by `machine/install/install.sh`, and that check is no longer hand-kept — a contract test derives the required greps from the TOML the installer writes.

### D.15 The coding agent's tool calls join the same gate, and keep their terminal

Settled 2026-09-11. Three questions were open at once and they turned out to have one answer, so they are recorded together.

**What was ungoverned.** The cockpit's terminal decides which program may start, and nothing after that. `terminals.toml` is the whole boundary: the socket sends a key, never a command line, so the launcher table is unforgeable — but once a coding agent is running, every command it issues is governed by that agent's own permission prompt, which the owner bypasses because the frontier models he runs are good enough that asking is friction. The composition's approval gate never sees any of it.

That argument does not carry to `omp-hai`. The difference between `omp` and `omp-hai` is model routing and nothing else: same binary, same tools, same filesystem reach, same shell. The `hai` profile is isolated so its auth, sessions and model roles are separate, and its only provider is the local context proxy, which makes every coding turn metered and logged. It does not make a single tool call more confined. So `omp-hai` is identically privileged and driven by a 4B local model, which is precisely where "the model is good enough to trust unasked" stops being true.

**Why the hook and not the Agent Client Protocol.** ACP would work: the engine is already the ACP client, and `acp/permissions.py` parks every `session/request_permission` in the same `ApprovalStore`. But ACP is a headless stdio protocol, so running an agent that way costs its entire terminal interface, and it classifies from a coarse tool `kind` plus a title. omp's own `tool_call` hook fires before its approval gate with the tool name and the real arguments, returns block/reason/input, and can raise a dialog inside the running interface. Finer boundary, interface kept. The hook path is pinned by the launcher's argv, so it is exactly as unforgeable as which program starts: the agent cannot drop its own gate. ACP stays the right shape for unattended one-shot runs, where there is no interface to lose.

**Why the classifier stays ours.** `approval_policy.classify_command` is the spine the whole gate hangs from, and a survey of the field found the plumbing commoditised and the classification not. Microsoft's Agent Hooks publishes a framework-neutral governance contract with conformance tests and five SDKs; its Agent Governance Toolkit is MIT and does not classify shell commands at all. Three projects do parse shell properly before judging it — `fprochazka/bash-classify` (bashlex AST), `OmnyGrid/command_shield` (own typed AST), `aryanbhosale/sh-guard` (tree-sitter-bash) — and none returns this contract's five classes, each diverging in ways that would need adapting anyway. Two of them miss cases this one gets right, including package-manager verbs such as `npm add` and `cargo add`. The verdict is to keep the classifier, test differentially against those three rather than depend on any of them, and borrow Agent Hooks' vocabulary (`allow`/`deny`, with `transform` reserved) so a later swap stays open. Note that `bash-classify` reaches its accuracy through `bashlex`, which is GPL-3.0-or-later; borrowing code from it is not free.

**The shape.** A new `POST /v1/policy/decide` on the engine answers `allow`/`deny`/`ask` with the class, reusing `classify_tool_call`, the `[security.approval_policy]` bars and `ApprovalStore` — no second classifier and no second broker. On `ask` the row is parked before the answer returns, so the cockpit sees it immediately; the hook then races a terminal dialog against a poll of that row, and whichever answers first resolves it through the approval endpoints that already exist. That race is what "run on its own, watch when I want" actually means here: same launcher, two places to answer, one store. The hook fails closed — an unreachable or wedged gate blocks, because a gate that cannot be asked must never become an allow.

**Scope held deliberately narrow.** The hook goes on `omp-hai` only. `[terminals.omp]` exists to run the agent as the owner already has it configured, with nothing about that traffic visible to this system, and adding a gate there would change what that entry means. `[terminals.claude]` is untouched for the same reason. Both are one line to revisit.

**Left open.** `machine/policy/hooks_policy.py` implements Cursor's hook contract. _(Corrected 2026-09-14: this entry said it had "zero callers" and quoted its own docstring saying so. Both were already stale when written — `background/dream_tick.py:56` imports `Action`, `Decision`, `LayerPaths`, `Verdict` and `evaluate` from it and runs `evaluate` in front of the trust dial. The docstring is what was out of date, not the tree. What remains true is the rest of this paragraph.)_ It is a third classifier-shaped thing in the tree with one caller. If this composition ever standardises on someone else's contract it should be the one with conformance tests and five SDKs, not one vendor's. The files that would change first are `EvolveJarvis/src/openjarvis/server/` for the endpoint, `machine/policy/omp_hook.js` for the hook, and `hai-surface/terminals.toml` for the launcher argv.

### D.16 `install` leaves the ordering, because the ordering can lose it

Settled 2026-09-11, to be built once the classifier survey (D.15) lands.

**The observation that started it.** The approval policy ranks a command on one line — `none < read < write < network < install < destructive` — and the bar for an execution context is a threshold on that line. But `install` is not really a point on it: `auto_approved` refuses to auto-approve an install whatever the bar says, so its position is never consulted for the decision it appears to participate in. A flag wearing a rank's clothes.

**The bug that was hiding behind it.** Classification aggregates by rank: the highest class across a pipe or an `&&` chain wins. So `npm install x && rm -rf y` classifies as destructive and the install label is gone. At every bar in today's `TRUST_TABLE` that costs nothing, because destructive asks too. Set a context's bar to `destructive`, though, and the bare `npm install x` still asks while `npm install x && rm -rf y` auto-approves — appending a destructive command to an install _weakens_ the gate. No dial reaches that bar today, which is precisely why it would stay invisible until someone raised one.

**What changes.** `install` becomes a boolean carried beside the effect class rather than a value inside it. Aggregation takes the maximum of the effect class and the logical or of the flag, so an install anywhere on a line survives whatever else shares that line. `classify_command` keeps its string return so existing callers are untouched; the flag rides on a second function beside it. Three places consume it: the engine's approval gate, `acp/policy.py`'s class-to-tier map — where high tier should follow the flag, not a class name that can be overwritten — and the `/v1/policy/decide` endpoint from D.15.

**Why not now.** The survey agent is building a corpus test that pins current behaviour, and this change edits the aggregation that corpus characterises. Doing both at once means neither has a baseline. The corpus lands first and then becomes the regression net for this.

**What this is not.** The field survey's suggestion of a full capability model (filesystem/network/packages/execution crossed with scope and reversibility) is a better model and is not being adopted. The five classes are the range the trust dial moves across, and nothing has yet asked for resolution the dial cannot express. This entry takes one value out of an ordering it was never ordered by; it does not open the taxonomy. The file that would change first is `EvolveJarvis/src/openjarvis/security/approval_policy.py`.

### D.17 The engine's own API is open to every local process

Found 2026-09-11 while wiring the coding agent's gate. **Settled and closed 2026-09-12**: the owner chose to authenticate, and the closing note at the end of this entry records what that took and what it now measures.

**What was measured.** `jarvis serve` listens on 127.0.0.1:8000 and publishes 94 routes. A request with no `Authorization` header answers 200. A request with a deliberately wrong bearer token answers 200. There is no `api_key` in `~/.openjarvis/config.toml` and none in any systemd unit, and `create_app` attaches `AuthMiddleware` only when a key is configured — so with none set, it attaches nothing and every `/v1/` path is open. `check_bind_safety` does not object, because it refuses that combination only on a non-loopback bind.

**Why it matters more than a classification bug.** `/v1/approvals/{id}/approve` is one of those 94 routes. Any process on this machine can therefore approve an approval that was parked for the owner, without holding any secret. The gate this composition is built around can be walked around by the party it is gating: a coding agent blocked at the gate can answer its own block with one `curl`. Every other control here — the trust dial, the class bars, the taint asks, the tiers that decide what may be remembered — assumes the answer comes from the owner. On this box it does not have to.

**Why it went unseen.** Loopback-only binding reads as a boundary and is not one. The per-principal token work of 2026-09-08 hardened the sidecars' `~/.config/hai/tokens/` store, and the engine simply is not part of that store: grepping hai-os outside `EvolveJarvis/` finds `OPENJARVIS_API_KEY` nowhere. The installer exports `LLAMACPP_API_KEY` from `tokens/gateway`, a different variable read by a different server, which is close enough in shape to look like coverage.

**The trade the owner has to settle.** Configuring `[server.auth] api_key` closes it in one line, but every current caller of :8000 then needs that key, and the obvious way to supply it — hand the same secret to each sidecar — collapses the per-principal split that `machine/install/install.sh` step 4 exists to create, putting one key back where eight were. The alternative is for hai-surface to front the engine and translate its own principal auth into the engine's single key, which keeps the split and adds a hop plus a component that must not be bypassable. Neither is free.

**Corrected 2026-09-11, same day.** This entry first claimed that turning auth on would break surface, the cockpit, the dream lane and doctor at once. Three of those four were wrong, and the caller inventory is small enough to settle the trade rather than leave it open. Nothing under `background/` or `cockpit/` ever names port 8000; the dream lane reaches the model through hai-context, not through the engine's HTTP API. `machine/doctor/doctor.py:118` and `machine/boot/haictl.py:49` both probe `/health` only, which the middleware exempts. The one real caller is hai-surface, at four sites in `hai-surface/src/hai_surface/sources.py` — the events WebSocket, the pending list, the approve/deny write, and chat completions.

All four already send a bearer token when one is configured, and all four read the same variable: `HAI_SURFACE_UPSTREAM_KEY`, which `config.py:102` reads with a default of the empty string. That variable is set nowhere in this composition — not in `machine/boot/units/hai-surface.service`, not in `machine/install/install.sh`. So hai-surface holds a full per-principal token store for its own callers and presents the engine nothing. The second option above is therefore mostly already built: hai-surface is already the front, and what is missing is one line supplying it the engine's key, from `~/.config/hai/tokens/surface` the way the gateway unit already supplies `LLAMACPP_API_KEY` from `tokens/gateway`. That does not collapse the split, because the engine's key is one more principal secret and not a copy of the sidecars'.

**Until it was settled,** nothing built for D.15 was live: the endpoint stayed behind `security.policy_decide_endpoint` (default false) and the omp hook blocked every call because `HAI_POLICY_URL` was unset. That was the correct state. Shipping the gate on top of an API anything can answer would have bought the appearance of a control and not the control.

**Closed 2026-09-12, the second option.** The owner's call was to authenticate, so hai-surface stays the engine's one caller and presents a principal secret of its own. What that took:

- The fork's `require_auth` default stays `false`, deliberately. Flipping it there changes what a bare `create_app` does for every install, upstream's included — measured, 52 of upstream's own server tests go red on it — and this fork's rule is that its defaults preserve upstream. The composition turns it on instead, in `background/trust.py`'s `security_toml`, which is the one place the installer reads and where taint tracking and the approval bars are already turned on.
- `hai-gateway.service` sets `OPENJARVIS_TOKEN_DIR`, so the engine checks callers against the per-principal store rather than one shared key, and records which principal answered an approval.
- `hai-surface.service` exports `HAI_SURFACE_UPSTREAM_KEY` from `~/.config/hai/tokens/surface`, the variable its four call sites had always read and nothing had ever set.
- `install.sh` grew the two greps an already-installed box needs, under the contract test that anchors those checks on the emitted TOML.

Measured after the restart: no header 401, wrong bearer 401, surface's token 200, `/health` 200, and `/v1/policy/decide` classifying a wrapped `rm -rf` as destructive and parking it. The split survives — the engine's key is one more principal secret, not a copy handed to eight callers.

**What it does not close.** The WebSocket handshake still knows only the shared key, so `/v1/agents/events` stays open on a token-only install; that is its own entry when someone takes it.

### D.18 Three actuation seams, because deciding was never the missing half

**2026-09-14.** Asked to make HAI OS usable by someone other than the person who built it. The premise going in was that the permission system would be blocking everything and needed a smaller default profile. It is not: this box runs the _partner_ bars (`interactive = "write"`, `autonomous = "write"`, `headless = "read"`), so read and write auto-approve unasked and only `network`, `install` and `destructive` park. Nothing was blocked. What was missing was actuation — the engine could decide things a turn had no way to _do_.

Three tools close that, each in the repo that owns the thing it touches. `research` (`hai-research/src/hai_research/plugin.py`) hands a question to hai-surface's gateway, which already owns the one-run-at-a-time slot and the panel broadcast, so the turn waits on a handshake rather than on minutes of web work and the run outlives the turn. `notify` and `code` (`background/plugin.py`) are the composition's own: one `notify-send`, and `coder.py`'s lane.

**Notifications got no new bus, deliberately.** hai-surface already owns `org.freedesktop.Notifications` and relays every notification to every attached body as a `notification` CUSTOM event, replayed on reconnect. One `notify-send` therefore reaches the desktop shade, the orb's toast and the cockpit's activity row together. A second notification system beside a working one is the thing worth not building.

**Context management is one process per level, and nothing else.** The brief asked for a context swap between levels, with the previous run's context coming back afterwards for a judge. `background/coder.py` runs one `omp -p` per level, so a level's context is gone when its process exits and the only thing crossing the boundary is the handover string that level printed. Nothing has to be cleared because nothing is shared. What comes back for the judge is the session JSONL omp appends as it goes: `read_session` parses it after the process is gone and reports turns, tool calls, cost and whether the run reached `session_exit`, so the judge grades what the run _did_ beside what it _claimed_ — which is D.12's argument for judging from outside the lane, now with a production consumer. The judge's model call is a port `coder.py` leaves open and `background/plugin.py` fills with one call to the context proxy.

**SOUL.md and USER.md were installed by pointing at the repo copies**, not by copying them into `~/.openjarvis/`, so a change to the constitution stays a diff on `main`. `prompt/builder.py` appends both after the agent template, which is what "at the end of the OpenJarvis prompt" means in this fork. SOUL gained one section that is not seeded from the owner's own files — "What you are running on", naming the five memory tiers and the three new tools — because a model that cannot see what it is attached to will not use any of it. `[agent] system_prompt_path` was commented out in the same change: it is read by `recipes/loader.py` out of a _recipe_'s `[agent]` section, never out of `config.toml`, and the path it named is under the archived `~/.nexus` prototype.

**One thing this caught that no test in either repo would have.** The research plugin imported `.cli` and `.synth` at module level, and `.synth` imports `.fetch`, which needs trafilatura. The engine's venv has openjarvis and none of that lane's dependencies, so the import raised `ModuleNotFoundError` — and `load_plugins` logs an import failure as a warning and carries on. The tool would have registered in no engine on this box, silently, and no turn would ever have been told why. A plugin is only proven by importing it with the _engine's_ interpreter; the repo's own venv answers a different question.

**Left open.** `background/dream.toml:30` still says `dial = "assistant"` while the engine config carries the partner bars. The background loop and the gateway therefore disagree about how much the owner trusts this box, and the dial is the owner's to set, not a task's. (Closed 2026-09-14: the owner set it to `partner`, matching the bars the engine has carried since 2026-09-08.) And the `code` tool is not wired into `dream_tick`'s parked-conductor-line loop: that loop has never executed once in production (`dream_tick.main()` builds an `_UnwiredPort("briefing")` and dies at `_briefing_step`), so the primitive comes first and the loop wiring second.

## D.19 — HAI OS is the box's notification server, not a second one beside it

**2026-09-14.** `notify` was written on the claim that one `notify-send` already reached the desktop shade, the orb's toast and the cockpit's activity row together, because hai-surface owns `org.freedesktop.Notifications`. On this box it owned nothing. dunst started at 08:42:30 at login, hai-surface asked for the name eleven seconds later and lost, and by the time this was read the daemon had logged 556 consecutive `already owned elsewhere (dunst?); retrying in 5.0s` lines. Every notification the composition sent was drawn by dunst and seen by no HAI OS surface. The same journal on 2026-09-13 has none of those lines — hai-surface won that boot — so the behaviour was a login race, not a regression, and nothing about it was reliable in either direction.

`RequestName(REPLACE_EXISTING)` cannot end that race: per the spec it succeeds only against a holder that itself asked `ALLOW_REPLACEMENT`, and dunst does not. So the name can be handed over but never taken. Two options followed from that. Route 2 (`dbus_notify.py`, `BecomeMonitor`) shadows the bus and works with dunst running, at the cost of HAI OS never being the notifier. Route 1 owns the name and makes the avatar the sole surface. The owner chose route 1 explicitly; it is his desktop, so it was his call and not a task's.

Route 1 needed two things the code could not do for itself. `dunst.service` is masked, because it is D-Bus activated (`SystemdService=dunst.service`) and stopping it alone leaves it to respawn on the next notification. And `machine/boot/install.sh` now writes `~/.local/share/dbus-1/services/org.freedesktop.Notifications.service` pointing at hai-surface: the per-user directory outranks `/usr/share/dbus-1/services`, where _two_ packaged files claim that name — `org.knopwob.dunst.service` and `org.kde.plasma.Notifications.service`. Without that claim, masking dunst only hands the next login to plasma's daemon instead. Written rather than symlinked because a `.service` file has no `%h`.

Verified on the live box, not predicted: the name owner is hai-surface's PID, `notify-send` produces a `notification` CUSTOM frame on the surface bus, and a capture of the avatar window shows the toast drawn with its title and body.

**The cost, stated plainly.** There is no notification daemon behind HAI OS any more. hai-surface down means nothing on this desktop draws a notification at all — no shade, no fallback. `systemctl --user unmask --now dunst.service` reverses it, and the D-Bus claim must be removed with it or the bus will keep activating hai-surface for the name.

**Addendum, 2026-09-15: Plasma took the name back at the next login.** The service file only decides who is _activated_ when nobody holds the name, and plasmashell never waits to be activated. On Plasma 5.27 it registers `org.freedesktop.Notifications` itself as the "master" server, with `ReplaceExistingService` and `DontAllowReplacement` (`libnotificationmanager/server_p.cpp`). So it takes the name from whoever holds it and cannot be displaced. That morning's journal showed hai-surface retrying every five seconds, and every notification was drawn by Plasma's popup at the bottom of the screen. The server starts only when the system tray's notifications applet loads it. The fix was to remove `org.kde.plasma.notifications` from `extraItems` and `shownItems` in the tray containment's `[General]` group of `~/.config/plasma-org.kde.plasma.desktop-appletsrc`, leaving it in `knownItems` so the tray does not re-enable it as a new item, and to restart `plasma-plasmashell.service` once. hai-surface then held the name through plasmashell's restart. The pre-change config is kept beside the file as `.hai-bak-2026-09-15`, and re-enabling Notifications in the tray settings reverses it. `install.sh` does not do this step; a fresh Plasma box needs it by hand.

The same day the toast moved from over the orb to beside it: `hai_window.py`'s `show_toast` draws it in a popup window on whichever side of the orb has more room (`beside`). The page only posts `{toast}` to the window.

## D.20 — Registering a tool was never the same as offering it

**2026-09-14.** D.18 landed three actuation tools and called the wiring done: `research`, `notify` and `code` were registered in `ToolRegistry`, named in `[plugins] modules`, and reachable on the gateway's `PYTHONPATH`. Asked to use one, the engine answered:

> I cannot call the notify tool because it is not available in my current toolset. The tools I have access to are calculator, think, and web_search.

Two different gaps sit between a tool existing and an agent using it, and only the first had been closed. `ToolRegistry.register` puts a tool in the process. What the agent is handed comes from `cli/serve.py::_resolve_allowed_tools`, which reads `[tools] enabled` — and falls back to its own `_DEFAULT_TOOLS = {think, calculator, web_search}` when the config has no such section. This box's config had none, so every turn since the plugins landed was offered the engine's defaults and nothing of this composition's.

The list replaces that default rather than extending it, so the three defaults are named again alongside the three new ones. `machine/install/install.sh` writes the section into a fresh config, and on an existing one prints what is unreachable without it rather than editing a hand-maintained file — silence there is exactly what left this box wired and mute.

Two things the same morning kept the same call from working, and both were found only by making it:

- The running gateway predated a peer's fix for `sqlite3.InterfaceError: bad parameter or other API misuse` out of `AuditLogger._on_tool_event` (EvolveJarvis `f97441a1`, committed 10:07, gateway started 09:50). Every tool call died in the audit write. A commit on disk is not a fix in the process.
- The `code` lane's judge came back 422: `request (521506 tokens) exceeds the available context size (32768 tokens)`. `omp -p --mode json` prints its whole session to stdout, and that stdout was being passed on as the level's handover. The transcript's own closing message is now what carries, capped, with stdout only as the fallback.

Proven end to end rather than predicted: the model called `notify`, and the frame `{"app": "HAI OS", "summary": "Tool path live", "body": "The agent called notify itself."}` arrived on the surface bus at seq 367.

**What this costs.** The allowlist is now a list someone has to maintain: a tool registered later and not named there is invisible to the agent, exactly as these three were. That is the same failure this entry is about, made explicit instead of silent — `install.sh`'s note is the only thing that will say so.

## D.21 — The coding agent's gate is visible and editable from the cockpit

**2026-09-15.** Asked for a cockpit panel that shows and changes the restrictions on the metered coding terminal, `omp-hai`.

**What those restrictions are.** Every tool call omp-hai makes goes to the engine's `/v1/policy/decide` (D.15) first. Two things decide the answer. The `autonomous` approval bar in `[security.approval_policy]` says which command classes run without asking. The remembered rules in the approval store, keyed `agent_tool_call:<tool>` or `agent_tool_call:<tool>:<class>`, allow or deny a call before anything is parked. Until now neither was visible from the page. The bar lived only in `~/.openjarvis/config.toml`, written once at install, so clicking the trust dial never changed it. The rules accumulated from "always" answers, and no route could list or remove them.

**The shape.** The engine gained `GET /v1/policy`, `POST /v1/policy/rules` and `POST /v1/policy/bar`, behind the existing `policy_decide_endpoint` flag (EvolveJarvis `PATCHES.md` #24). hai-surface relays them over the cockpit socket as `policy`, `policy.rule` and `policy.bar`, and `cockpit/gate.js` draws the panel, placed on the coding page under Activity.

**Decided by the owner: only the cockpit may write.** omp-hai's child is started with the `surface` token, and hai-surface also presents `surface` to the engine. A rules endpoint behind that token would let the gated agent grant itself "always allow bash" with one script, since running a script classes as `write` and passes the bar the box runs at. So the writes need a principal named in the engine's new `security.policy_write_principals` (the installer writes `["cockpit"]`). hai-surface sends them with `tokens/cockpit`, and the gateway refuses them from any socket that did not authenticate as the cockpit. The same rule covers `{"always": true}` when approving a parked agent call. A one-off approval stays open to the surface token, because the hook's terminal dialog writes its answer back with it.

**Decided by the owner: the bar is editable in the panel**, rather than left to the installer. A change applies to the running engine at once and is written to the config file first, so a restart never silently undoes it. The cost is a second knob beside the trust dial, and a wide one: the `autonomous` bar also governs the ACP bridge and every other autonomous lane, not only omp-hai.

**Not settled: the dial has the same hole the rules had.** The gateway answers the `dial` message (and `layout.save`, `jobs.save`) from any authenticated socket, and omp-hai's child can open that socket with its surface token. A dial set to Experimental drops Claude Code's own permission gate. The fix would be the principal check `write_policy` already makes, added to those branches of `hai-surface/src/hai_surface/gateway.py`. **Who:** the owner, because it decides which principals may drive owner-only controls, and a legacy single-token box cannot tell the cockpit from the surface.

**On this box, before the panel can write:** `~/.openjarvis/config.toml` needs `policy_write_principals = ["cockpit"]` under `[security]`, then `hai-gateway` and `hai-surface` restart. Until then the panel reads, and every write answers 403.

## D.22 — Where the local model's thinking gets switched off

**2026-09-15.** The cockpit's research tab failed with `model reply was not JSON: Expecting value: line 1 column 1 (char 0)`.

**What happened.** The local model, Nemotron 3 Nano, runs with a chat template that turns thinking on by default. It sometimes writes its whole answer inside the thinking block and never closes it, so the completion comes back with an empty `content` and the answer in `reasoning_content`. Reproduced directly against `llama-server` on :18703. The same request with `"chat_template_kwargs": {"enable_thinking": false}` put the answer in `content`. hai-context forwards that field untouched.

**Patched per lane, not fixed.** Two lanes that need a bare JSON reply now send the field on every request: hai-research (`synth.proxy_chat`, commit `748f9f0`) and hai-texting (`ctxproxy.call_ctxproxy`). Two other callers still read `content` from the same model and can get the same empty reply: `hai-voice/src/hai_voice/gateway.py` and `background/plugin.py`. The engine's own chat and the `omp-hai` coding agent go through the same backend too.

**Alternatives:** (a) keep patching lane by lane, which is cheap but means every new caller has to know about it; (b) have hai-context add the field for the principals that want structured replies (`research`, texting), which fixes it in the one component every call already passes through; (c) turn thinking off for the whole backend with `llama-server --chat-template-kwargs`, which is one line but also takes thinking away from chat and coding, where it may be worth its latency; (d) have callers read `reasoning_content` when `content` is empty, which recovers the answer but trusts text the model did not mark as final.

**Who:** the owner, because it decides whether the local model thinks for chat, voice and coding, which trades answer quality against latency on every turn.

**Answered the same day: (c), as a stopgap.** Thinking is off for the whole backend: `machine/boot/units/hai-llama-server.service` sets `LLAMA_ARG_REASONING=off`, the `--reasoning off` flag. This build also accepts `--chat-template-kwargs '{"enable_thinking":false}'` but warns that it is deprecated. Verified after the restart: three JSON-only requests with no per-request setting each came back with valid JSON in `content` and no `reasoning_content`. The two per-lane patches stay, so those lanes keep working if thinking comes back on. **Still open for the owner:** the proper fix, meaning where thinking should be on (chat, coding) and where it must stay off (the JSON lanes), most likely option (b). Answered in D.110.

**Seen while restarting:** with 10 GB of swap in use, the first start took more than the 30 seconds `wait-healthy.sh` allows and the unit failed. `Restart=on-failure` brought it back 30 seconds later. Normal starts on this box take 15 to 18 seconds.

## D.23 — A question reaches the owner wherever the surface is, and HAI OS only relays it

**2026-09-15.** Two complaints, one surface. Approval requests raised while the dashboard was collapsed to the orb never showed up: the orb fired a cue and nothing else, and the Approve/Deny controls existed only in the full cockpit. And Claude Code, running in the cockpit's own terminal tab outside `bypassPermissions`, was not connected to the approval queue at all — its permission dialog sat behind a collapsed window where nobody could see it.

**What was built.** The orb's dock now carries the question itself: an amber card with Approve, Deny and a message box, queued so a second question does not overwrite the first, and it stays up until the queue says the row is resolved, so a failed POST leaves the question on screen rather than losing it. The card is taller than the closed window's 100px strip, so the page reports the height it needs to the window as `{dock: px}` and `grow_dock` resizes the closed window up to 340px of dock. A raised approval also fires a toast, because a cue alone is not something the owner notices.

Claude Code reaches the same queue through a `PermissionRequest` hook (`machine/policy/claude_permission_hook.py`), installed with `--settings` on the cockpit's `claude` terminal only, never in `~/.claude/settings.json`. The hook posts the prompt to `/v1/approvals` as the `claude-code` principal, polls, and answers the dialog with the owner's decision; a denial carries the owner's typed message back to the model verbatim, which is the answer that is neither yes nor a dead end.

**Relay only, not a second judge.** The engine does not decide these rows. A relayed prompt (`action_type` `agent_permission_prompt`) may be answered only by the owner: the principal that raised it is refused with 403, and `{"always": true}` is refused with 422, because a coding agent's own permission rules are its own and a relay is answered once. The `claude-code` token is the one secret a coding agent's tool calls can read off disk, which is exactly why its rights are relay and withdraw and nothing else.

**Alternatives:** (a) relay only, as built; (b) have HAI OS judge Claude Code's prompts against its own policy tiers, which would put two gates in series and make the owner answer the same question twice; (c) install the hook globally, which would park every Claude Code session on this box — including ones with no surface running — behind a queue nobody is watching.

**Who:** the owner, answered before the work started: relay only, cockpit tab only.

**Facts established against the real binary** (Claude Code 2.1.272), not from docs: the hook runs concurrently with the terminal dialog; whichever answers first wins, and a hook decision closes the dialog while a terminal answer kills the hook (which is why the hook withdraws its row on SIGTERM — no longer true on 2.1.274, see D.38); it never fires under `bypassPermissions`; printing no decision leaves the normal dialog in charge, which is what every failure path in the hook does.

**Still the owner's call:** minting `~/.config/hai/tokens/claude-code` and restarting `hai-gateway.service`. `read_tokens` runs at startup, so the new principal does not authenticate until that restart, and the restart takes a live service down.

**Answered the same day, after the first pass shipped: the popup carries the answer too.** The dock card still needs him to look at the orb and click it, which is not what "without going into the interface" means when he is inside another window. The window now draws the question in a popup of its own beside the orb — Approve, Deny, and a message box whose Enter denies with his own words — and hands the answer back through the page, so the popup holds no token and the answer's shape stays in one file. It takes no focus when it appears (`set_focus_on_map(False)`), because it arrives while he is typing somewhere else. A keyboard shortcut and a `hai approve` command were the alternatives; the popup was chosen because it also says what is being asked, which a blind key cannot.

**Same day again, after he used it: one stack, not three windows.** The first pass drew a question three times — a card in the dock under the orb, a popup of its own, and a toast announcing it — and each lived on its own spot, so two notifications arriving together replaced each other and a toast could cover a question. There is now one window beside the orb holding a stack of cards, a question always above the toasts: notifications pile up, toasts leave on their own, a question stays until it is answered anywhere, and the dock draws none of it. It is still a window of its own rather than part of the orb's — a transparent strip inside the orb's window would swallow every click meant for the desktop under it — but it is anchored to the orb rather than to the screen, so dragging the orb carries whatever is waiting beside it (`on_configure` → `restack`).

**Who:** the owner, having run it: only the notification on the left, they pile up, the question reuses it and stays until answered, the orange dock card goes.

**Same day, a question is not a permission.** Claude Code routes `AskUserQuestion` and `ExitPlanMode` through the same `PermissionRequest` hook, so a question it asked him arrived on the orb as Approve/Deny — and Approve would have closed a dialog whose real answer is one of several options, free text, or a plan read end to end. Those two tools now park no row: the hook sends one desktop notification carrying the question and "answer it in the claude terminal", prints no decision, and the dialog stays where it is. The notification is a toast, so it leaves on its own; the dialog is what waits. Changing that means `machine/policy/claude_permission_hook.py` (`TERMINAL_ONLY`), and a notification that opens the cockpit on that tab would be `hai-surface/window/hai_window.py`.

**Who:** the owner: the question should send him to the terminal, because yes/no cannot answer it and it usually takes a seat-on read.

**Same day, the notification is the way back.** Being told to answer in the claude terminal is only useful if that terminal is one click away, so any notification sent from inside a cockpit terminal now opens that terminal when clicked. The surface's notification daemon asks the bus for the sender's pid and walks its parents until one is a tmux pane of a cockpit session (`hai-surface/src/hai_surface/dbus_daemon.py`), which catches a hook's `notify-send` as well as the program in the pane; the session name rides the event as `terminal`. It is read off the process tree and never off the notification's own text, so nothing can address a click at a terminal it did not come from. The card beside the orb opens the cockpit at `?terminal=<session>`, and `cockpit/terminal.js` brings the mode carrying the terminal panel forward and selects that tab; the activity stream's notice row uses the same entry point.

Three things this deliberately leaves out. An approval card carries no terminal, so a parked permission still has to be answered on the orb. The `monitor` route used on Omarchy sees no sender pid, so a notification watched on the bus is never tagged. And the toast still leaves after six seconds, so the way back leaves with it; a notification centre is the next rung, not this one.

**Who:** the owner: clicking any notification that came from a terminal in this app should take him to that terminal.

## D.24 — A coding goal is planned, split into tasks and run on the tier each task needs

**2026-09-15.** `background/coder.py` gained `orchestrate`: a planner reads the repository and splits a goal into at most eight tasks, naming a tier for each out of `background/tiers.toml`. Every task runs in a fresh agent of its tier, then a mechanical check (the repository's own test command) and a read-only judge decide whether it stays. An accepted task is its own commit; a rejected attempt is reset away and retried, once on the same tier with the judge's reason and then on each tier above it on the ladder (`local → haiku → sonnet → opus`). A clean-up agent reviews the whole change at the end, and is undone whole if it breaks the check. What crosses a task boundary is the task's own short report, never context. That is the same principle as `run_levels`, one scale up, and the answer to "compaction at the right moment": the boundary is where context is dropped, so nothing needs compacting.

**Tiers, and why a plan names one instead of a model.** A tier is a runner and a model: `omp` through hai-context and the HAI hook, or Claude Code headless on the owner's subscription. Swapping what "sonnet" means, or adding a 30B open model, is an edit to `tiers.toml` and nothing else, and the benchmark takes `--tiers` so two catalogues can be compared on the same task.

**Subscription first, and what was blocked.** The `claude` tiers run on the subscription (`apiKeySource: none` in every run's init row), and the child's environment carries no variable named like a credential, so a stray `ANTHROPIC_API_KEY` can never move a run onto paid API billing. A paid OpenRouter tier through hai-context's metered cloud lane was the intended fallback and is listed blocked (`openrouter-coder`): `escalate()` in `hai-context/src/hai_context/app.py` forwards `{role, content}` only, drops tools and does not stream, so an agent's tool loop cannot pass through it. Opening it means giving the cloud lane tool calls and streaming, which changes what the egress fence inspects. That is the owner's call.

**A `claude` tier is not behind the HAI hook.** What holds it instead, each measured on a real run (Claude Code 2.1.272):

- a tool whitelist (`Read,Edit,Write,Bash,Grep,Glob`; `Read,Grep,Glob` for the planner and judge);
- `--setting-sources project`, `--strict-mcp-config`, hooks off, and every installed plugin switched off by name;
- `permissions.blockReadsOutsideWorkingDirectories`, which masks reads outside the repository for the file tools and for Bash (the token store read back as blocked);
- `sandbox.credentials.envVars` deny for credential names, because the Bash tool snapshots the owner's login shell, which sources `~/.config/hai/context7.env`, and a probe run printed `CONTEXT7_API_KEY` before this was added;
- `allowUnsandboxedCommands: false` and `failIfUnavailable: true`.

The repository's code goes to Anthropic on these tiers. A deny list of secret paths remains as a second layer (`SECRET_PATHS`, with a `ponytail:` note).

**The benchmark.** `machine/evals/orchestra.py` runs arms on copies of `machine/evals/fixtures/ledger` (a small CLI, with `TASK.md` asking for exact decimals, filters, budgets and a monthly report) and grades each result against `fixtures/ledger_hidden/check_acceptance.py`, which no agent sees. The untouched fixture scores 9/21, and the reference solution scores 21/21; `--selfcheck` proves both before any score is believed.

**Alternatives.** Compaction tuned inside one long session was rejected: omp already compacts, and the failing local runs died of degenerate output that compaction did not rescue. Research as an MCP server was not needed for this. A research step that belongs in a plan calls hai-research, which already bounds context per source.

**Who:** the owner chose to extend `coder.py`, subscription before paid, a catalogue wider than local and opus, and a fixture with hidden tests measured across arms.

## D.25 — The composition ships the coding agent's configuration, and the memoryfield joins it rather than replacing anything

**2026-09-16.** Closes **B.19**, and the answer is neither of the two options it posed. The memoryfield does not replace Claude Code's per-project memory notes. It becomes the third thing an agent working _on this composition_ is handed, beside anneal and the instruction files, and that handing-over is checked in rather than configured per box.

Three changes carry it.

**One MCP server, declared by the repo.** `.mcp.json` at the root declares `hai-memory`, so any agent started here is offered `memory_search`, `memory_read` and `memory_write` without anyone running `claude mcp add`. It had been registered at user scope on this box only, in `~/.claude.json`, which crosses neither Syncthing nor a fresh clone. Both paths in the file — the entry point and the pages root — are `${VAR:-default}`, so another machine overrides by exporting rather than by editing a tracked file. The default is absolute on purpose: a relative command is resolved against the session's working directory, not the project root, so one written relative connects from the root and fails from every subdirectory. `machine/system/test_agent_config.py` is the check.

**Instructions split by area.** The root `CLAUDE.md` had grown to 88 bullets, 15 KB loaded into every session including ones that never open the file the bullet is about. It is now 53 lines of what is true everywhere, and each area carries its own — `hai-surface`, `hai-context`, `hai-voice`, `hai-research`, `machine`, `background` — which Claude Code loads only when it reads a file there. No bullet was dropped; every one was moved or reworded into the file for its area. The cockpit and terminal rules alone were two thirds of the old root file.

**A how-to for a cold arrival.** `docs/how-to/work-on-hai-os-with-a-coding-agent.md` covers what to approve, what to export, `hai-memory seed` on a box whose pages directory is empty, and which of the three destinations — an instruction file, a page, this file — a thing you just learned belongs in.

**What this leaves alone.** The owner's own memory notes under `~/.claude/projects/*/memory/` stay where they are and keep loading themselves; nothing is migrated. anneal keeps continuity. `~/.claude/CLAUDE.md` keeps the standing instructions that are true regardless of which repo is open. The memoryfield was per-box and unsynced, called a property rather than a problem here: a new box ran `hai-memory seed` and got pages describing _that_ box. D.35 reversed that on 2026-09-18 — the pages cross and each one names the box that wrote it, which answers the same need without keeping the pages apart.

**Who:** the owner: a Claude configuration specific to this composition, shipped with it for others as well, using anneal as it is meant to be used and offering the memoryfield alongside a project context that is no longer noise.

## D.26 — An agent reaches OpenRouter by calling it directly, not through the metered lane

**Date:** 2026-09-16 · **Files:** `background/tiers.toml`, `background/coder.py`, `~/.omp/profiles/hai/agent/models.yml`

D.24 shipped the `openrouter-coder` tier blocked, and the reason it gave was wrong in scope. `escalate()` cannot carry an agent — it ignores the caller's body, rebuilds the messages from the provenance-filtered scroll, sends no tools and does not stream — but that describes hai-context's _metered_ lane, not OpenRouter. omp reaches any OpenAI-compatible provider named in its profile, and `machine/bench/candidate.py` has pointed aider straight at OpenRouter since the bench was written. Nothing was ever in the way.

**What ships.** The `hai` omp profile gains an `openrouter` provider whose `apiKey` names `OPENROUTER_API_KEY`, and `openrouter-coder` becomes an ordinary `runner = "omp"` tier on `openrouter/qwen/qwen3-coder`. The `"openrouter"` runner value is gone: it named a runner nothing implemented.

**What it costs.** Such a call leaves the box without hai-context's ledger, its budget caps, its secret redaction or its egress descriptor — exactly the exemption the `claude` tiers already have, where Claude Code's own sandbox stands in for the policy hook. So the tier is not on the ladder: nothing climbs onto the owner's OpenRouter credit by itself, a plan has to name it. `run_tier` refuses an off-box provider whose key is absent rather than letting omp fail on the first token.

**Unverified.** No live call has been made. The account requires zero data retention, so `qwen/qwen3-coder` must be checked against `/api/v1/endpoints/zdr` before the slug is trusted; the free Gemma route 404'd on that setting on 2026-09-15. The first live run is the owner's.

**The metered path, if it is wanted later.** A pass-through route beside `proxy()` that forwards the caller's own body — tools included — to `config.cloud`, picking the upstream by model name and metering from the usage in the stream. That is a new route, not a change to `escalate()`, whose scroll-assembly is the point of it.

**Who:** the owner asked why OpenRouter could not be called at all, which the recorded blocker did not actually answer.

## D.27 — What a box publishes is a reading, and the owner's day is the sum of them

**2026-09-16.** The question "how much of my day, and how many of my tokens" was being answered per machine, because every store that could answer it is per machine: ActivityWatch, `traces.db`, hai-context's `cloud_calls` ledger, the nine SQLite files in `~/.openjarvis`. `observe.py` now publishes this box's whole snapshot to `.hai-shared/boxes/<hostname>.json` and sums every box's file into a `boxes` section on the local snapshot — hours, tokens, calls and cloud cost, with the per-app minutes merged. The cockpit's activity and spend tiles lead with that total and name the split.

**Why nothing is merged, and no database crosses.** Syncthing cannot merge a live SQLite file: whatever sits in its `-wal` is lost or paired with the wrong half, which is the standing `~/.levain/.levain/memory.db` problem and the reason `~/.openjarvis` syncs `config.toml` and nothing else. So the stores stay where they are and what travels is a reading, not a store. The rule that makes the shared directory safe is that **every file under it is written by exactly one box** — its own hostname — so two writers never touch one file and there is nothing to conflict over. The same rule already governs `.hai-shared/terminals/` (D.26).

**A published file carries no total.** Each box publishes what it measured; the sum is each reader's own arithmetic over all of them. A box that published its own total would have that total totalled again by the next reader.

**Stale is named, never added.** A day-scoped number is summed only for a box whose snapshot says today. The other box reports `context` whether it ran an hour ago or in January, and adding January's tokens to today's would read as spend that did not happen; a stale box is listed with the day it last reported.

**What this does not fix.** The memoryfield's pages and omp's session transcripts are still per-box: they are files, not live databases, so they could cross, but one of them was decided per-box on purpose (D.25: a page describes the box it was seeded on) and the other lives under `~/.omp`, which also holds omp's credential vault and cannot be synced whole. Both are the owner's call, not this entry's. `knowledge.db` and the engine's document store are content he may well want on both boxes; crossing them needs an export-and-upsert lane keyed on their `id` columns, which is a build, not a setting.

**Who:** the owner: his day and his AI spend, counted once across both machines.

## D.28 — The rulebook is a section of the constitution, and the face is its handle

**2026-09-16.** The rules HAI OS is built under were written in the owner's vault (`Work/Plans/HAI OS/Hai OS RULEBOOK.md`, nine lines, `#important`) and were known to nobody inside the machine. Compared line by line against `machine/alignment/proposals/SOUL.md`, eight of the nine were absent and the ninth only half-present ("never silently assume", without the "don't rebuild what exists" half). The constitution that is the top of every prompt this box builds did not carry the rules the box is built under.

**Where it lands.** Verbatim, as `## The owner's rulebook` in SOUL.md, directly under the priorities list — priority 2 is "the owner's direction … as written, in the owner's own words", and this is that section's content rather than a new kind of file. The engine offers exactly three prompt-file slots (`soul_path`, `memory_path`, `user_path`) and nothing else it builds reads a fourth, so a `RULEBOOK.md` beside SOUL would have reached no prompt at all. It is not seeded: `seed.py` quotes `~/.claude/CLAUDE.md` with `source:line` citations because those are rules the owner wrote for a different audience; the rulebook was written for this machine and goes in whole.

**Two copies, one writer.** The owner also reads the rulebook on his phone, which Obsidian Sync carries and Syncthing does not, so deleting the vault note would have cost him the only copy he can read away from the desk. Clicking the face in the cockpit opens SOUL.md editable (`hai-surface`'s `soul.py`, a `{type:"soul"}` route beside the existing vault-note read), and a save writes the file and mirrors the rulebook section back over the vault note, byte-identical. A read reports the drift an Obsidian edit leaves behind rather than hiding it — the mirror is one-way, so the page says so instead of quietly winning.

**Two guards that are not politeness.** `[system_prompt] soul_max_chars` is 12000 with `head_tail` truncation, so a longer save would have the middle cut out of the constitution on every turn with nothing downstream able to see it: the save is refused instead. And a save whose rulebook heading has been renamed is refused before anything reaches disk, rather than mirroring an empty file over the owner's rules.

**What this does not do.** The constitution is now editable from a page, which is a real loosening: SOUL.md outranks everything else in a prompt and the cockpit's socket is the only thing in front of it. What keeps it reviewable is that the file is in the repo and on `main`, so every edit is a diff — the same argument that put `soul_path` on the repo copy in the first place.

**Who:** the owner: the rules are his, and he wanted them where the box reads them without leaving his phone without a copy.

## D.29 — Whether the box was ever installed is a question hai-os answers, and the cockpit only asks it

**What it is.** The cockpit's header now carries a second strip under the impaired one. The impaired strip says what is broken right now; this says whether `machine/install/install.sh` ever finished on this box — and when it has not, it names each step that is short and offers a button that re-runs the installer.

**Where the check lives.** In `machine/install/setup_state.py`, beside the script it grades, not in the sidecar that displays it. The check is a restatement of the installer's own six steps — its `REPO_LIST`, its `PRINCIPALS`, the fourteen sections it greps an existing engine config for — and a restatement that drifts from the script turns the banner into a confident lie. Beside `install.sh` a test can read both (`test_setup_state.py` does, and fails on the drift); in `hai-surface` it could only have re-derived them. The sidecar spawns it and relays the JSON, the same door `research.py` opens onto hai-research's CLI, so hai-surface still installs and tests on a box with no hai-os checkout beside it.

**Why a terminal rather than a route.** The button starts `terminals.toml`'s `install` launcher, so the run happens where its output is read: step 4 asks for the cloud key on a tty, step 6 prints the doctor's whole board, and step 5 refuses to edit an engine config that already exists — it prints the lines to add instead. A route that ran the installer headless would swallow all three, and the one thing the owner needs from an incomplete install is the text.

**What it does not claim.** The model backend is checked and never counted: `install.sh` does not spend its 2.9 GB, so a box with no GGUF is reported with `model-backend.sh` beside it rather than held open as unfinished. And nothing is probed — every check is a file on disk, so the banner answers the same with the whole composition down, which is the box it exists for.

**Who:** the owner asked for it at the top of the dashboard, and moved the check to the machine side when the first cut put it in the sidecar.

## D.30 — A section names who reads it, and the lanes with no agent loop get one at last

**2026-09-16.** D.28 put the owner's rulebook in the constitution. This entry is the shape that should have carried it: SOUL.md and USER.md were loaded whole, by one caller, and everything else on the box ran with nothing.

**Two absences, both written down as rules already.** SOUL's "Principal hierarchy" says an unknown sender is "answered from public knowledge only; no memory is loaded, no owner data leaves". `prompt/builder.py` gates only MEMORY behind `private_session`: a stranger therefore received "What you are running on" — the five memory tiers and the three tools that reach outside a reply — _and_ the owner's entire user model, name and city and the people he works with. Meanwhile the callers that reach a model without the agent loop got no constitution at all: the coding judge (`background/plugin.py` sends one lone user message), the research synthesiser (its own local system prompt) and the cloud escalation lane. The judge grading an unattended coding run is the most decision-facing thing here, and it was grading with none of his rules in front of it.

**Audience is composed, not retrieved.** Every `##` section of both files now carries an `**Audience:**` line, and `machine/alignment/compose.py` writes one persona per audience into `~/.openjarvis/personas/<audience>/` — the engine's own `persona_name` seam, so this needs no change in the fork, which matters because nothing describing HAI OS belongs in the repo that can leave the machine. The vocabulary is `security.trust.TrustTier` (owner, trusted, unknown) plus `judge` and `synth`; five names, three of them already the system's.

This is deliberately _not_ hai-context's `concepts.py`, which answers "is this block relevant to this request?" from evidence, nor `instructions.py`, which answers "how much detail does this model need?" from its size. Relevance being wrong costs a missed hint; audience being wrong leaks the owner's data to a stranger. So audience is decided once, when the file is written, and never re-guessed per request — while the detail tier stays per-request, and the two compose without either knowing about the other.

**The header is a claim, not a credential.** A lane names its audience with `x-hai-audience` and `hai-context/identity.py` prepends that audience's sections as a marked `identity` block. A request with no recognised token is composed for `unknown` whatever it asked for, and the audience name is checked against the allowlist before it is ever joined to a path. Injection is opt-in by header, so the agent loop — which already carries its persona from the builder — is untouched and is never handed a second one.

**A save that cannot be composed is refused.** The cockpit's editor runs `compose.py --check` on the candidate text before anything reaches disk. The alternative is worse than a refusal: an untagged section saves fine and leaves every persona directory stale at the previous edit, which is two disagreeing constitutions with nothing inside a turn able to see it.

**What was left undone, and why it is the owner's call.** The cloud escalation lane still gets no constitution. It is different in kind from the other two: injecting there means sending SOUL and the rulebook to OpenRouter, past the provenance filter and secrets fence that exist precisely to decide what leaves this machine. That is an egress decision, not an implementation detail, and it is three lines at the `escalate()` call site whenever he wants it.

**Who:** the owner: he asked for sections loaded at the right level per agent rather than one file assumed to be general use.

## D.31 — The face opens what the box is governed by, not one file of it

**Date:** 2026-09-16

**What:** Clicking the avatar opens a library rather than the constitution alone. Two tabs — Instructions, which is what an agent here is handed, and Documentation, which is what a person goes looking for — over a fixed manifest in `hai-surface/src/hai_surface/library.py`: `SOUL.md` and `USER.md` under "This box runs on", the composition's `CLAUDE.md` files under "Coding agents run on", and `README.md`, `SYSTEM.md`, `RULES.md` and `DECISIONS.md` as the documentation.

**Why:** `SOUL.md` is the top of every prompt this box builds, but it is not the whole of what governs the work here, and everything beside it was reachable only from a terminal. An index behind the face makes the whole set readable without one, and the tab split is the same split the owner reads them by.

**The page never names a file.** The reader asks for an `id` and the path is looked up in the manifest. A page that can name its own path is a file-read primitive over the whole disk — the problem `notes.py` spends a containment check solving, and one a manifest simply does not have.

**Editable means "this box runs on it".** `SOUL.md` and `USER.md` are this composition's own identity, and are saved through the guard the face already had: refused over the prompt's cap (12000 and 3000 chars), `compose.py --check`ed before anything reaches disk, and followed by a rewrite of the per-audience personas. A `CLAUDE.md` governs coding agents rather than this box and a document describes what was built; both render read-only here and are edited in the repo as a diff like any other code.

**Who:** the owner: he asked for `USER.md` and the `CLAUDE.md` files to be reachable from the face too, with the documentation separated from the agent files by a tab.

## D.32 — The trust dial sets three money caps per level, and the cockpit edits them

**Date:** 2026-09-17

**What:** `TrustBudget.per_tick_ceiling_usd` and `dream.toml`'s `cost_ceiling_usd` override are gone. Every dial position now presets three caps — per task, per day, per month:

| Dial         | per task | per day | per month | daily tokens |
| ------------ | -------- | ------- | --------- | ------------ |
| Observer     | $0.05    | $0.25   | $2.00     | 20,000       |
| Assistant    | $0.25    | $2.00   | $20.00    | 150,000      |
| Partner      | $1.00    | $10.00  | $100.00   | 750,000      |
| Experimental | $2.50    | $25.00  | $250.00   | no stop      |

The trust panel shows all three as editable boxes for the level that is lit, and typing over one writes `[operator.budget.<dial>].<field>` into `dream.toml` — per field, so the other two stay on the preset and follow it if the table ever changes. Emptying a box clears the override rather than writing today's preset into the file. `CostLedger` holds the dream tick to the per-day cap against the day's cloud spend, before the gates and again between every phase; `runner.py` applies the same cap to any job declaring the `soft-budget` gate.

**Why:** The owner could not say what the per-tick number did. A tick is not a boundary he can see — there is no way to know how many of them a night holds — so the one editable number on the trust panel did not answer the question he was actually asking, which is how much the box may spend while he is asleep. Per task, per day and per month are the periods he does reason about, and the level he picks is exactly the question "how much do I trust this box on its own", so the level is what presets them. The first cut of this decision deleted the control instead of re-expressing it, which took the answer away along with the confusing question.

**Experimental gets caps too.** That position exists to drop the daily _token_ stop, which is about how long the box may think. Money is a separate question, and the answer there was never "unbounded" — it only looked that way because the per-tick ceiling was the sole spend gate standing at that position.

**One source of truth, live.** hai-context had its own caps from `HAI_CLOUD_*_USD`, read once at startup: the dial promised $25/day while the proxy refused past $5. It now merges `~/.config/hai/cloud-caps.json` over its configured numbers on every escalation, and hai-surface writes that file on every dial click and every cap edit — so the change binds the next call rather than the next restart. Any unusable state there (absent, unreadable, not JSON, a non-positive number) drops that field back to the configured cap: a bad file can lower a cap by being ignored, never raise one.

**The caps count cloud dollars**, which is the only spend there is: local inference on this box costs nothing, and the tokens it burns are what `daily_tokens` stops. `dream_ports.CloudSpend` reports the day's total rather than a delta from the tick's first read, since the cap it feeds is a daily one.

**Who:** the owner: "make it a hard budget cap that is set per level (and experimental mode also gets a budget cap)", then "just make it have pre-set per day month etc depending on the mode". The numbers above are his.

## D.33 — A terminal that was open comes back, as the same conversation

**2026-09-16.** A tmux session already outlived its socket; it did not outlive a reboot. `hai-surface`'s terminal now writes one record per live session to `.hai-shared/terminals/sessions.json` and, on the first connect that finds a tmux server with nothing in it, starts each of them again in the directory it had. A `stop`, or a program ending with a socket attached, drops the record: what the file holds is what the owner would expect back, not everything that ever ran.

**Restoring the tab is not restoring the conversation.** For `lazygit` or `hai-doctor` the command is the whole state and re-running it is the answer. For a coding agent it is not, so each resumable launcher is handed flags rather than saved state. Claude Code takes an id we mint — `--session-id <uuid>` at the first launch, `--resume <uuid>` after — and both were checked against the real binary on 2026-09-16: a codeword given in the first turn came back in the resumed one. omp has no `--session-id`, so each tab is given a `--session-dir` of its own and is resumed with `--resume <newest .jsonl in it>`; measured the same day, that appends to the same transcript rather than opening a second one. A per-tab directory, rather than the newest file in omp's own cwd-keyed store, is what keeps two tabs open on the same repository from resuming each other.

**Why the state sits in the repository.** `~/.local/state/hai` is the composition's usual home for per-box state and is deliberately not synced; this is state that must cross. The two boxes share nine Syncthing folders, and the hai-os checkout is one of them, so `.hai-shared/terminals/` (gitignored) is carried to the Omarchy box along with omp's transcripts, and Claude Code's own transcripts already travel in `~/.claude/projects`. Resuming a tab on the other box therefore has something to read on both sides. `HAI_TERMINAL_STATE` moves the directory for anyone who does not want it there.

**What this leaves open.** Both boxes write the same `sessions.json`, so running the cockpit on both at once can produce a Syncthing conflict on that one file; it is a record of intent, small, and the loser of an mtime race costs one tab. omp's transcripts now live inside a synced folder and will grow there. Neither is worth a lock today, and both are visible the moment they bite.

**Who:** the owner: terminals that come back after a restart, on either box.

## D.34 — omp's transcripts cross the boxes through an allowlist, and nothing else under `~/.omp` does

**2026-09-17.** Resuming a coding tab on the other box only works if the transcript is there to resume from. Claude Code's already travels, because `~/.claude/projects` is a Syncthing folder. omp's did not: `~/.omp` was not shared at all, and could not simply be shared, because the same directory holds omp's credential vault (`config.yml`, `agent.db`, both `0600` among world-readable neighbours) and several live SQLite databases (`history.db` and its `-wal`, `models.db`). Syncing a live `.db` either drops what sits in its `-wal` or pairs a synced half with a mismatched one — the standing `~/.levain/.levain/memory.db` problem, and the reason `~/.openjarvis` has shared nothing but `config.toml` since it was added.

`~/.omp` is therefore a ninth Syncthing folder (`dot-omp`, `sendreceive`, both boxes) whose `.stignore` is a **fail-closed allowlist**: four negated patterns naming `agent/sessions` and `profiles/*/agent/sessions`, then `**`. A denylist was rejected on the ground that it only stops what someone remembered to name, so the next secret file or database omp ships would sync by default; an allowlist excludes anything new until a person adds it on purpose.

**The pattern order is load-bearing.** Syncthing stops at the first matching pattern and only descends into an ignored directory when a negation that appears _earlier_ forces it to, so putting the `**` first would make every include below it dead code and sync nothing. Checked on this box after the folder was added: the session `.jsonl` is in the index at its real size, while `config.yml` and `agent/agent.db` have no record at all.

**What this leaves open.** The transcripts grow inside a synced folder, and a session written on both boxes at once is the usual Syncthing conflict rather than anything smarter. Both are visible the moment they bite.

**Who:** the owner: "all these things need sharing ... omp too, the tokens is fine".

## D.35 — The memoryfield's pages cross the boxes; its index stays where it is built

**2026-09-18.** D.25 called the memoryfield being per-box "a property rather than a problem": a page describes the machine it was seeded on, so a second box seeds its own. Asked for the sum of both machines rather than a reading from one, that framing does not hold — a page recording a measured number or a seam that turned out different from its docs is worth the same on either box, and re-deriving it once per machine is the waste the memoryfield exists to prevent.

The pages now live at `.hai-shared/memoryfield/pages` inside the hai-os checkout, which Syncthing carries. **Nothing had to be invented to make that conflict-free:** a page's id is a hash of its body, so two boxes writing about different things write different filenames and never collide on one. What the move needed instead was a way to tell whose machine a page describes, so every page gained a `host:` frontmatter field, and the 158 pages already on disk were backfilled with this box's name, copied and verified byte-for-byte before the originals were removed.

**The index does not travel, and that is the whole reason this needed a change.** `index.sqlite3` is a live SQLite file: Syncthing copies the `.db` without whatever sits in its `-wal`, or pairs mismatched halves. So the single `HAI_MEMORYFIELD_ROOT` that used to yield both paths was split — `HAI_MEMORYFIELD_INDEX_ROOT` now names the index's home and defaults to `~/.local/state/hai/memoryfield` with no configuration required, while `MemoryField(index_root=None)` still falls back to the pages root so every direct construction in the tests kept working unchanged.

**A synced page arrives without passing through `write()`**, so the index would never hear about it. `_heal_stale_index()` runs once when the field is opened: it diffs the page ids on disk against the ids the index holds and embeds only the difference. Once at open rather than once per search, deliberately — the index is contracted to be disposable and rebuilt explicitly, and healing on every query would quietly make it authoritative instead.

**Verified here, not predicted.** After `daemon-reload` and a restart of `hai-gateway` and `hai-scheduler`, the observability snapshot reports the memoryfield tier at the new path with 158 pages and `wired: true`, and the per-box index holds 158 rows against 158 files on disk. The existing index needed no re-embedding at all: page ids hash the body, and the backfill only touched frontmatter.

**Who:** the owner: "I want the sum of both", and share by principle rather than by arguing each item.

## D.36 — A live database does not cross; its content does, as a dump

**2026-09-18.** With the memoryfield's pages crossing (D.35) and omp's transcripts crossing (D.34), the only content left on one machine was the content that is not a file: the KnowledgeStore (`~/.openjarvis/knowledge.db`, 211 chunks) and the engine's document store (`~/.openjarvis/memory.db`). Asked to share by principle rather than to argue each item, the principle that actually decides these is not about worth: **a file crosses, a live SQLite database never does**, because Syncthing copies the `.db` without whatever sits in its `-wal` or pairs mismatched halves. That is the standing `~/.levain/.levain/memory.db` problem and the reason `~/.openjarvis` has shared nothing but `config.toml`.

`background/stores.py` (job `stores`, no gates, the same reasoning as `observe`: it reads two files, costs no tokens and touches no model) writes `.hai-shared/stores/<hostname>-knowledge.sql` and `-documents.sql` on every idle pass. It reads through `observe.py`'s read-only open — `mode=ro` first, `immutable=1` only as a fallback — so it never creates a `-wal` beside a live database, and the ordering matters: `immutable=1` cannot see the WAL, and the one row in `documents` is WAL-resident, so the stricter open alone would have dumped an empty file and called it a success. The dump carries `INSERT` statements for the content table only; FTS5 shadow tables are excluded as rebuildable. One writer per file per box, as with `.hai-shared/boxes/`.

**Import stays manual and stays documented.** It opens the target database read-write, which is exactly what no unattended job may do to a store the engine is holding. Both tables key `id` on `uuid4`, so a real collision is not expected; the dump uses a plain `INSERT` rather than `INSERT OR REPLACE`, so one that does happen fails loudly instead of overwriting a row.

**The two halves are not symmetric on search, and only one says so.** `knowledge.db` carries insert/update/delete triggers on `knowledge_chunks`, so an imported chunk is indexed as it lands. `memory.db` has no triggers and its `documents_fts` is an ordinary FTS5 table holding its own copy of the text rather than one pointed at `documents` — the engine writes both sides itself. An imported document is therefore present but unfindable until the index is refreshed from the table, which `docs/how-to/back-up-and-restore.md` now spells out as two repeatable statements. `VALUES('rebuild')` is not the command: that works only for an external-content table, which this is not.

**Who:** the owner: "I want to share stuff more by principle than anything else, setting up the syncthings properly without overthinking if each thing is worth sharing."

## D.37 — A tool schema is compacted from the second call, never the first

**2026-09-18.** `toolschemas.compact_tools` (B2, progressive tool schema loading) sent every tool the latest user turn did not name by substring as a name and one line, with `parameters` dropped, from the first turn of a request onwards. The design read "until the model actually calls one, which is how full schemas come back" — but a model holding a name and no parameters has nothing to call it with, and nothing anywhere re-sends the schema in response to a malformed call. The first use of every tool was therefore made blind, on every caller of the proxy.

**Measured, same model and same request, 2026-09-18.** Straight at `llama-server`: `read_file {"path": "greet.py"}`. Through the proxy: `read_file {}`, off a prompt 29 tokens shorter. End to end it is worse than one wasted call: `background/coder.py`'s local lane, told _"in greet.py, rename the function greet to say_hello"_, made **no tool call at all** — omp exited 0 in 14s, the model answered "I've renamed the function", `git diff` was empty and the lane reported `ok=True`. Re-run as _"use the **edit** tool on greet.py…"_, the word `edit` matched `_mentioned_skills`, the schema crossed whole and the tool fired. The gate was the substring match, not the model.

**The rule now:** a request whose own history carries no `tool_calls` crosses with its schemas intact, and compaction starts from the turn after, where there is a landed call to expand from. `retry.py` passes the new `force=True` to compact one anyway — there the alternative to a blind call is a context-length rejection and no answer at all.

**What it costs.** The saving B2 bought on a first turn is gone, and for an agent with a large tool set that is most of the saving: omp's first turn went from 11,627 to 21,612 prompt tokens, against Nemotron-3-Nano-4B's 32,768-token window. A budgeted middle — full schemas on the first turn up to a token ceiling, compacted past it — was left unbuilt: there is no measurement yet saying where the ceiling is, and a wrong guess reintroduces the blind call it was built to remove.

**What it does not fix.** Local coding still does not work. With the schema in hand the 4B model now calls the tool unprompted, and that is the whole gain: in 113 seconds it made 19 `edit` calls, invented a snapshot tag rather than reading the file, was rejected by omp's anchored-edit format sixteen times, and finally _appended_ a `say_hello` that prints something else while leaving `greet` in place — then reported "Function renamed to say_hello as requested." The seam is correct now; the model on the local tier is not up to the lane (`background/tiers.toml`, `local`), and its judge is the same 4B.

**Amended 2026-10-21 (audit chunk 3).** A landed call still stripped every _other_ tool: after a `read`, the first `edit` crossed as a name and a line, and was made blind. The rule is now per tool: a tool keeps its full schema until it has itself been called in the request's history, and only then compacts (unless the latest user turn names its skill). `force` still compacts everything. The price is that a tool never called is never compacted, so the saving is smaller than B2's; and a called tool's second call is made from the compact form, which nothing yet measures.

**Amended 2027-01-01 (measured at last, and it was broken).** The second call from the compact form is blind too: a model given a tool name without `parameters` calls it with `{}`, even with its own earlier correct call in the history. Strix on `deepseek-v4.1-flash` through the pass-through lane (2026-12-22) made about one real call per tool name and then 57 to 471 empty ones per run, and each tool's first use made the next prompt about 200 tokens shorter, which is its schema leaving. The same Strix on Gemini, which does not go through the proxy, made 2. A called tool now keeps its `parameters` and loses only the description past its first line; `force` still drops both. The pass-through lane is no longer compacted at all: the share was measured against the local card's 32,768-token window, which says nothing about a cloud model's. Every agent whose request passed about 16k tokens got the stripped form, so the Strix `deepseek` result before this date does not grade Strix or the model, and the other cloud arms measured through the proxy (Decepticon, the coding lane) need a rerun before they are quoted; how much each lost is not measured.

**Who:** the owner, asked which of three fixes to take: "do 1".

## D.38 — A parked permission row is retired by the tool call, not by the hook being killed

**2026-09-18.** D.29 built the Claude Code relay on one verified fact: a terminal answer kills the waiting hook, whose SIGTERM handler withdraws the parked row, so the orb's card goes away with the dialog. On Claude Code 2.1.274 that is no longer true. A prompt parked at 09:30:53 was answered in the terminal, the tool ran within seconds, and the hook was still polling `/v1/approvals/89c7910ba349` fifty minutes later — one GET a second — with the amber card still on the orb over a dialog that had been gone the whole time. Nothing was broken in the card, the queue or the answer path: the row really was still pending, because the only thing that ever retired it was a signal that stopped being sent.

**The rule now:** the hook does not rely on being killed. It writes the parked row's id to `$XDG_STATE_HOME/hai/claude-approvals/<session_id>/<tool_use_id>` and clears it on every exit, and the same file run as `--sweep` retires what is left: `PostToolUse` / `PostToolUseFailure` withdraw the row named by that exact `tool_use_id` — the call ran, so its dialog is gone — and `Stop` / `StopFailure` withdraw everything the session has left parked, because no dialog can still be open once the turn has ended. A sibling dialog's row is left alone, which is why the key is the tool call and not the session.

**Why not the clock.** The row's own hour-long TTL already bounds this, and shortening it was the smaller change. It was rejected: the TTL is what holds a genuine question on screen while he is away from the desk, and a question that expires in five minutes is a relay that drops what he stepped out to think about. The signal that a dialog closed is the call that ran or the turn that ended, and both are hooks Claude Code already fires.

**What it costs.** The withdraw is best-effort, as before: a sweep against an engine that is down leaves the row to its TTL, which is the behaviour this replaced, never a worse one. An orphaned hook that is already polling exits on its own once the sweep withdraws the row out from under it, so nothing has to find and kill it.

**Who:** the owner, reporting the card that stayed on the orb after he had answered; the seam was read afterwards.

## D.39 — The open coding tier is deepseek-v4.1-flash, and there is no rung under 30B

**2026-09-18.** With D.37's schema fix in, the question was which open model the coding lane should actually name. Ten candidates ran the same arm of `machine/evals/orchestra.py` — the ledger fixture, graded by 21 tests no agent sees, with `--selfcheck` first proving the untouched fixture scores 9/21 and the reference solution 21/21.

| model | score | time | cost |
| --- | --- | --- | --- |
| deepseek-v4.1-flash | 21/21 | 341s | $0.023 |
| qwen3.8-27b | 21/21, 21/21 | 387s, 901s | $0.112 |
| gemma-4-31b | 20/21, 21/21 | 216s, 320s | $0.391 |
| deepseek-v4-flash | 20/21 | 746s | $0.051 |
| kimi-k3 | 19/21 | 422s | $0.371 |
| qwen3-coder (the tier's old pin) | 18/21, 19/21 | 305s | $0.303, $0.471 |
| nemotron-3-nano-30b-a3b | 17/21 | 136s | $0.082 |
| qwen3.5-9b | 9/21 | 144s | $0.032 |
| gemma-3-12b | 9/21 | 23s | $0.001 |
| qwen3-14b | 0/21 | 78s | $0.009 |

**The tier was pinned to the worst model on the list.** `qwen3-coder` scored below every other 30B-class candidate and cost more than all but two. It is replaced by `deepseek-v4.1-flash`, which is simultaneously the highest score, the cheapest run and mid-pack on time.

**Price per token is not price per task.** `deepseek-v4-flash` is the cheaper model per token and cost more than twice as much to do the job: 44 tool calls and 746 seconds against 23 and 341. A model that needs fewer turns is cheaper even when its tokens are dearer, which is why a tier is pinned on a measured task and never on a price list.

**There is no cheap-opus rung.** `kimi-k3` was the candidate for one and scored 19/21 at sixteen times the winner's price. Nothing on the list beats `deepseek-v4.1-flash` at anything, so the open lane is one tier, not a ladder.

**Under 30B nothing works at all.** `gemma-3-12b` made zero tool calls in 23 seconds and reported a full implementation; `qwen3.5-9b` committed nothing; `qwen3-14b` edited three files and left an `IndentationError` in `cli.py`, scoring below the untouched fixture. The only sub-30B-dense thing that coded is `nemotron-3-nano-30b-a3b`, a mixture of experts with about 3B active: 17/21 in 136 seconds, roughly 18GB of weights. That is the honest recommendation for someone who wants to run the coding lane on their own machine; a 8–14B dense model is not a smaller rung, it is a no-op that reports success.

**A second tier exists for self-hostability, not for cost.** `openrouter-selfhost` pins `qwen3.8-27b`, which scored 21/21 twice and costs five times the winner. It is there so the composition has a rung somebody could serve themselves, and its `use_for` says exactly that so a planner does not pick it for the wrong reason.

**Planning was measured separately and is not yet wired.** `deepseek-v4-pro` given the lane's own planner prompt produced a valid four-task plan first try, left the repository untouched, and took 137 seconds for $0.092. It cannot be made the planner today: `coder.run_tier` refuses an `omp` tier for the planner, judge and cleanup roles, because those run read-only and only the `claude` runner can be held to that. An all-open ladder needs that seam opened, which is a separate change.

**Two things the seconds column does not mean.** Three batches of arms ran concurrently on this box, so wall-clock is contaminated by whatever else was running — the scores and the dollars are per-arm and unaffected, but a 50-second difference between two arms is noise. And every arm ran through `machine/policy/omp_hook.js`, which parked thirteen calls at the gate during these runs; omp abandons a `tool_call` handler after 30 seconds and lets the call through, so the parked rows cost each arm about half a minute and changed no outcome. That ceiling is a defect in the gate, recorded separately.

**Who:** the owner, who asked for the small sizes and the cheaper DeepSeek to be measured rather than assumed, and for the ladder to be wired from what came back.

## D.40 — The local model is reached by an alias, and the installer writes the profile that names it

**2026-09-18.** A second person installed the composition on their own machine for the first time. Past the build-dependency failure that stopped the installer (`machine/install/install.sh` step 1 now checks for it), what waited was a set of paths that exist on exactly one box. The coding lane, the cockpit's gated terminal and the omp profile all named the local model as `hai//home/<the author>/Documents/models/NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf` — the file's absolute path, which is a different string under a different home directory. The two `--hook=` arguments in `hai-surface/terminals.toml` carried the same absolute prefix, because the loader expanded `~` only at the start of an argument and `--hook=~/…` is one argument.

**The model is named, not located.** llama-server ignores the `model` field of a request entirely — measured on 2026-09-18, a request naming `totally-bogus-name` is answered normally by the one loaded model — so that string is only ever read by the callers: omp routes a turn by the model name its profile carries, and hai-context's ledger compares the name requested against the name answered. `hai-llama-server.service` therefore sets `LLAMA_ARG_ALIAS=hai-local`, and `background/tiers.toml`, `background/coder.py`, `hai-surface/terminals.toml` and `hai-surface/omp-hai-models.yml` all name `hai-local`. One string, the same on every box, and the ledger's requested and answered names finally match.

**The profile that carries it is now installed, not assumed.** omp reads `~/.omp/profiles/hai/agent/models.yml`, which nothing ever wrote — it existed on the author's box because he made it by hand, so the coding lane and the gated terminal failed inside omp on any other. The installer copies the repo's template there when it is absent, and never overwrites one that exists: a profile may carry a provider its owner added.

**What still assumes a location.** The units say `%h/Documents/GitHub/hai-os`; systemd expands `%h`, not a checkout, so a composition root anywhere else installs units that point at nothing. `machine/boot/install.sh` now says so once, loudly, instead of leaving twelve units to fail at start, and writes its D-Bus claim from its own checkout rather than from `$HOME`. `machine/contracts/test_no_box_specific_paths.py` sweeps every tracked config and script in this repo and the sidecars for a `/home/<somebody>/` literal, so the next one is caught before another cold box finds it.

**Who:** the owner, from the first collaborator's install report.

## D.41 — A generated page never leaves the box; a learned one is the only shareable kind

**2026-09-18.** Asked whether the memoryfield could be handed to another person and shared between users so it gets smarter. The plumbing would work — a page's id hashes its body, so two authors collide no more than two boxes do (D.35). Two other things say not yet, and one says what the shape must be when it is.

**What is in there today is not knowledge.** All 158 pages carry `generated_by:`: one per Claude Code skill, repo, installed tool and script on this machine. They describe _this_ box's filesystem. Handed to someone else they name paths that do not exist there and, in a ranking that scans every page linearly, they crowd out whatever real hit exists. Measured: "syncthing ignore patterns" ranks `skill: sync-conflicts` first, which is right, while "how does the trust dial decide money caps" returns `code: hai-hands` and `skill: ponytail-debt`, because no page holds that. Zero pages have ever been written about something learned.

**The marker that decides it already exists.** `generated_by:` separates the inventory from the rest at no cost. A shared field carries only pages without it — a measured number, a seam that turned out different from its docs — and those travel well precisely because they are about how something behaves rather than where it sits. Nothing needs inventing for this; it needs not being mixed up later, which is why it is written down before anyone builds the sharing.

**Sharing between users is a trust change, not a sync change.** `hai-os`'s `memory/memory_policy.py` holds that a page is never instruction-grade, so any provenance may write one; the memoryfield is deliberately stricter and refuses `external_untrusted` outright (`REFUSED_PROVENANCE`), staging it as JSON. A page authored on another person's HAI OS is neither `owner_decision` nor `external_untrusted`, so today it would be staged and never read. Crossing users therefore needs a provenance that does not exist yet, and that decision is about what this machine is willing to believe — not about a folder.

**So the prerequisite is the same either way: pages have to start being written.** That costs nothing and needs no design, and until it happens the field is good plumbing around an empty catalogue.

**Who:** the owner: "only share those not the basic generated pages yes."

## D.42 — The memoryfield embeds through llama.cpp, the runtime the box already has

**2026-09-18.** The memoryfield's only embedder was Ollama on `:11434`, which means a fresh box needs a second model runtime installed, running and serving `nomic-embed-text` before a single page can be written or searched — for a tier whose whole point is that it works without configuration. The composition already ships llama.cpp and runs `llama-server` for chat, and that same binary serves embeddings: `--embeddings` ("restrict to only support embedding use case") plus `--pooling mean` answers OpenAI's `/v1/embeddings`. Verified against the real binary the same day — `POST /v1/embeddings` with `{"model", "input": [...]}` returns `{"object": "list", "data": [{"embedding", "index", "object"}, ...], "model", "usage"}`, sorted by `index` on the way out since nothing in that shape promises order — and a full round trip (write three pages with the real model, drop the index, rebuild from the pages alone, retrieve by a paraphrase sharing almost no words) passes in `hai-context/tests/test_memory_integration_llamacpp.py`.

**One binary, two instances, not one instance with a flag.** `--embeddings` restricts the instance, so the chat model cannot carry it; the embedder is a second `llama-server` on `:18706` with its own small GGUF (`machine/boot/units/hai-llama-embed.service`, 139 MB of nomic-embed-text-v1.5 Q8_0 — the same underlying model Ollama was serving). Not `:18703` (chat) and not `:11434` (Ollama, a port OpenJarvis's engine registry probes — RULES.md).

**Ollama stays, demoted.** `ollama_embedder()` is unchanged and reachable with `HAI_MEMORYFIELD_EMBED_BACKEND=ollama`, for a box already running it. Two embedders put the same page at different coordinates, so the index now records which one built it (`meta.embedder`, `llamacpp:nomic-embed-text`) and a mismatch re-embeds every page through the same `_heal_stale_index()` seam a stale index already used — a changed embedder is a catch-up, not an error. EvolveJarvis's own modules keep their Ollama dependency; nothing here touches them.

**A missing embedder degrades rather than crashes.** `hai-memory` turns `httpx.RequestError` into `memoryfield unavailable: no embedder answered at <url>`, and opens the field without the catch-up step when the embedder is down at start, so `memory_read` — pages are plain files — keeps working while search and write report a readable reason.

**What the measurement changed.** Three defaults had to go, each found live rather than reasoned about. `llama-server` opens 4 slots and splits the context between them, so `-c 2048` gave each request 512 and a real 989-token page answered 500 — `-np 1`, the same single-slot shape the chat unit uses. An embedding request must fit one physical batch (pooling carries no KV across batches), so `-b`/`-ub` are raised to the context and the server forces them equal when embeddings are on. And the model's window is 2048 whatever is asked for (`n_ctx_seq (8192) > n_ctx_train (2048)`), which is smaller than the page cap — a warning, not a limit — so the index truncates what it embeds to `EMBED_CHAR_BUDGET` while the page on disk keeps every byte. Untruncated, an over-long page is written and then fails to index, and fails again at every later open, because the catch-up retries exactly the pages the index is missing.

**Installed, never started.** `machine/install/model-backend.sh` fetches the embedding GGUF beside the chat one, reading its path out of the embed unit the same way it reads the chat model's; `machine/boot/install.sh` symlinks the unit and `hai.target` wants it. Nothing here enables or starts anything (RULES.md).

**Who:** the owner: "why ollama anyway isn't there a better way to host it on lama.cpp like our other models? it should get installed properly with the install script yeah."

## D.43 — A coding agent reaches a cloud model through the meter, not around it

**Date:** 2026-09-18 · **Files:** `hai-context/src/hai_context/app.py`, `hai-context/src/hai_context/cloud.py`, `hai-surface/omp-hai-models.yml`, `background/tiers.toml`, `background/coder.py`, `machine/contracts/test_every_outbound_route_is_fenced.py`

D.26 opened the open coding tier by pointing omp straight at OpenRouter, and D.39 measured ten models through it. Every one of those runs left the box with no ledger row, no budget cap, no secrets pass and no egress descriptor — the same exemption the `claude` tiers have. the owner's call, asked and answered on 2026-09-18: **nothing runs outside the limits we built**, and the way to keep the measured lane is to put it back inside them.

**The lane.** hai-context's proxy recognises a small allowlist of cloud slugs (`cloud.PASSTHROUGH_MODELS`, `HAI_CLOUD_PASSTHROUGH` to override) and forwards that request to OpenRouter itself: the agent's own messages, its tools and its stream, with only the usage fields added so the ledger records what the provider charged. A body naming anything else goes to the local upstream as before. The tiers therefore name `hai/deepseek/deepseek-v4.1-flash`, not `openrouter/…`, and `run_tier` refuses any omp tier on another provider.

**Why not `escalate()`.** It assembles the body itself out of a provenance-filtered retrieval, which is exactly what lets it promise where every chunk came from. An agent's body is its own, so there is nothing to assemble — and nothing to filter.

**What the lane keeps, and what it cannot.** Kept: the model allowlist, the secrets pass over what actually goes on the wire, the caps (a flat `PASSTHROUGH_RESERVE_USD` reservation per call, since these slugs' per-token prices are unverified and an answer's length is unknown in advance), the egress descriptor written before the send and resolved against the model that answered, and one ledger row per call — `blocked` when a cap refuses it, `failed` when it breaks, priced from the provider's own reported cost when it works. Not kept: provenance. Nothing in a tool result says which file it read. What keeps the private vault out of an agent's body is the sandbox the agent runs in, not this fence, and the contract records that honestly: the two new sockets are classified `metered-no-provenance`, with their own assertion that every _other_ fence step is applied.

**The key left the child.** `coder.py`'s sandbox no longer passes `OPENROUTER_API_KEY` and no longer allows `openrouter.ai` egress. The agent cannot reach the provider even if a tier named one.

**Still true of the `claude` tiers.** They speak Anthropic's protocol on the owner's subscription and remain outside all of this; the most a local proxy could give them is a record that a call happened, never a cost cap. That exemption is now the only one.

**Who:** the owner — "we can't have stuff happening outside of our limitations".

## D.44 — The panel counts what the agents spend; the cap still only counts what it can refuse

**Date:** 2026-09-18 · **Files:** `hai-surface/src/hai_surface/agent_spend.py`, `hai-surface/src/hai_surface/sources.py`, `hai-surface/cockpit/app.js`, `hai-surface/cockpit/index.html`

The cockpit's trust panel read `$0.00 today` on a day of solid work. It was not broken: hai-context's ledger records one thing, calls that crossed the egress fence, and the ledger held two rows from 2026-09-15 against eighty chat completions served locally since. Everything else this box spends on AI goes through the coding agents, which talk to Anthropic directly on the owner's subscription — the exemption D.43 left standing as the only one. So the number was honest and told the owner nothing about his day.

**Corrected the same day, and the correction is the decision.** The first version read the owner's own interactive Claude Code sessions and put their $114.24 in the headline. That answered the wrong question: what the owner types at is not work the box decided to do, and $114 of it drowned the number he actually wanted, which was the $1.53 of OpenRouter credit the morning's bench arms had spent. The panel now shows three figures on three lines and adds none of them together:

- **fenced** — hai-context's ledger, in the headline, because it is the only one the cap governs and the only one the bar can honestly grade.
- **runs** — what the composition spent driving agents itself. `run_tier` records every run it launches to `~/.local/state/hai/coder/runs.jsonl`, which is the only place a `claude` tier's cost appears at all, and the bench arms that predate the file were backfilled from their own results.
- **agents** — the owner's interactive sessions, priced from their transcripts, outside the day's budget and labelled as such.

An `omp` tier's run is a fenced ledger row as well since D.43, so runs and fenced overlap on purpose: they are the same money seen from the lane's side and from the fence's. Summing them would charge it twice.

**They are records, not caps, and the panel is built so the two cannot be confused.** `Ledger.over_cap` charges fenced rows only, because a refusal has to act on a call before it is sent; a figure read off a file on disk can refuse nothing. So the bar, and the `normal`/`terse`/`blocked` word beside it, stay graded on the fenced number alone. Folding the others in would have printed `blocked` every day while nothing was being blocked, which is how a budget display stops being read at all. The agents' line says `uncapped` instead, and the hover text says the rest: subscription work, valued at list price, no invoice behind it.

**What this does not become.** It is not a step toward capping the agents from here. D.43 settled that the way to put a lane inside the limits is to route it through the meter, not to watch it from outside; nothing in this panel changes what any agent may do.

**Files, as built:** `hai-surface/src/hai_surface/agent_spend.py` (both readers), `background/coder.py` (`RUNS`, `record_run`), `background/backfill_runs.py`, `hai-surface/src/hai_surface/sources.py`, `hai-surface/cockpit/{app.js,index.html,style.css}`. The trust panel's line gap went 7px to 4px in the same change: its cockpit item is four rows at the bottom of a twelve-row page and cannot grow, and at 7px the sixth line hung 21px below the panel.

**Who:** the owner — "I want the counter to include that in it too", then "don't include the claude cost in the same place ... but I do want to have that 1.53 shown there".

## D.45 — The unattended coder runs inside the sandbox, and its gate answers inside omp's thirty seconds

**2026-09-18.** Two halves of the same hole, found by measuring the ten-model benchmark rather than by reading the code. The permission gate in front of an omp tool call decides whether a call is allowed; it had never decided what the call could _reach_. And the gate itself was not deciding at all: omp gives a hook thirty seconds to answer a `tool_call` and then runs the call as if no hook objected, while `omp_hook.js` parked an approval and waited ten minutes for it. Thirteen calls across the benchmark's arms — twelve `bash`, one `write` — were executed that way, each logged by omp as `Extension handler timed out`, with no `HAI OS gate:` line anywhere in the transcripts. An agent that looked governed was not.

**The lane is confined, not merely asked.** `background/coder.py` now builds every omp level as `machine/bench/sandbox.py`'s bwrap command: the task's repo writable at `/repo`, the omp binary and the policy directory read-only, a throwaway `~/.omp` holding nothing but the model catalogue, the transcript directory bound out so the judge can still read it, and nothing else of his mounted at all. Every one of those mounts goes through the same `denied_root` check the repo does, so "the agent needs its profile" can never become the way `~/.ssh` gets inside. A box without `bwrap` does not run the lane: an unattended agent with no sandbox is the thing this exists to prevent. Proven against the real binary the same day — omp executes inside the mount set, reaches only `127.0.0.1`, consults the gate _from inside_ the sandbox, and its `write` lands in the bound repo and nowhere else.

**The gate answers in twenty seconds and keeps the row open.** A wait that cannot be reached is worse than a short one, so the hook now blocks at twenty seconds with "parked, nobody answered", naming the row. What makes that honest rather than a refusal is the second half: the hook remembers the parked row, and when the model retries the same call it resumes that row instead of parking a second one — so an answer the owner gives on his own clock, minutes later, still lands. A retry of a row still unanswered blocks again without re-parking.

**Measured on the way:** an omp child with an inherited stdin parks in its `readPipedInput` phase waiting for an EOF that never comes and spends the run's whole budget before the first token. The instruction is an argument; the child gets `stdin=DEVNULL`.

**What this does not fix.** The thirty-second ceiling is omp's, inside `#runHandlerWithTimeout`, and no plugin can widen it — a plugin's handler is what the timeout wraps. A timed-out handler should block rather than allow; that belongs upstream, and the retry seam above is what makes the local gate correct in the meantime.

**Who:** the owner — "these things should have ran within our custom sandbox that comes with hai-os".

## D.46 — A small model gets the task, not a harness: the default ladder starts harness-free

**2026-09-18.** An agent harness spends a model's context on itself before the task is read: its system prompt, the schema of every tool it offers, and then every tool result it accumulates. On `opus` that overhead is affordable and buys real autonomy — the agent finds its own files. On the local 4B model with a 32k-token window it is most of the window, and what is left is too little to hold the task and the file it edits. `tiers.local` was exactly that combination, and it sat at the bottom of the ladder, so every task started on the shape least able to do it.

**The third runner.** `runner = "ctx"` is no harness at all: one completion through hai-context with the files the task names inlined whole, and whole files back between `<<<FILE`/`>>>END` sentinels, which `background/coder.py` writes. No tool loop, no schemas, no turns. The whole window goes to the task. Proven against the live local model the same day: a constant renamed in a real file in 2.5 seconds, against tens of seconds for the same edit through omp.

**What it cannot do, and why that is the point.** A `ctx` run cannot look anything up, so the planner's instruction has to name every file it needs — which is a plan the planner was already asked to write. It also rewrites a file as the model retypes it, so blank lines and formatting the task never mentioned can shift; that is the price of whole files, and the judge sees it in the diff. A task that genuinely has to explore belongs on a harness tier, and the ladder climbs onto one after two attempts.

**Two boundaries, both on the same principle: the model may only touch what it was given.** A path that resolves outside the repo is refused, and so is a rewrite of a file the model was not shown — under a whole-file protocol that would be a file written from a guess at its contents. A file too long to show is named rather than shown in part, because a model shown half a file answers with half a file.

**The default, and the options.** The ladder is now `ctx-local → haiku → sonnet → opus`: harness-free at the bottom, a harness only where the model has context to spare for one. Nothing was taken away — `local` (omp on the same model) stays in the catalogue for a task where exploring is the point, `ctx-coder` is the harness-free rung on a large cloud model, and a plan can name any of them. What changed is which one a run reaches for when nobody chose.

**Who:** the owner — "when the model is too small a harness like omp does not help I think as it fills so much of its context, and so the simple decision -> task 1 -> task 2 etc -> review works better, with each element choosing the right model for the task".

## D.47 — hai-surface owns the notification name by starting first; Plasma's applet is the fallback

**2026-09-18.** D.19 settled that HAI OS is the box's notification server, and `dbus_daemon.py` has implemented that since. On this box it had not been true for some time, and nothing said so: notifications were being accepted and silently discarded. The owner heard the hook's sound and saw no popup, and the Plasma notification history was empty too.

**Removing Plasma's tray applet does not release the name.** That was D.19's remedy against plasmashell and it cannot work. plasmashell registers `org.freedesktop.Notifications` whether or not the notifications applet is loaded in the system tray, so taking the applet out left the shell owning the name with nothing behind it to draw a popup or record one in history. Every `Notify` call returned a fresh id and went nowhere. The tray applet was the one entry present in the system tray's `knownItems` and missing from its `extraItems` in `~/.config/plasma-org.kde.plasma.desktop-appletsrc`.

**A running plasmashell cannot be replaced.** `_request_name` asks with `REPLACE_EXISTING`, which the D-Bus spec honours only against an owner that itself asked `ALLOW_REPLACEMENT`; plasmashell does not. The retry loop therefore never wins while the shell is up — three hours of five-second retries at this boot, and the daemon took the name within seconds of plasmashell being stopped, which is what proved both halves.

**So ownership is decided by who starts first.** A drop-in at `~/.config/systemd/user/plasma-plasmashell.service.d/hai-notifications.conf` orders plasmashell `After=hai-surface.service`; both are in the session's startup transaction, since `hai.target` is `WantedBy=default.target`. The cost is real and accepted: plasmashell now waits for `hai-surface.service` to finish starting, including its `wait-healthy.sh … 20` `ExecStartPost`, so the panel can appear later at login. The ordering is unproven until a reboot; the check is that `GetConnectionUnixProcessID` for the name answers hai-surface's pid.

**Plasma's applet goes back in as the fallback.** With it enabled, whichever process wins the name draws something, so a lost race degrades to Plasma's popups instead of to silence. That is the part that failed here for want of a belt alongside the braces.

**The log line that hid it is fixed.** The daemon logged `already owned elsewhere (dunst?)` on every failed claim — a guess carried over from D.19's dunst, and wrong on a Plasma box. It now asks the bus and logs the holder's pid.

**Who:** the owner — "hai-surface should own it".

## D.48 — The lane's runs count against the day; the fence's own rows are what keeps them from counting twice

**Date:** 2026-09-18 · **Files:** `background/coder.py`, `background/backfill_runs.py`, `hai-surface/src/hai_surface/agent_spend.py`, `hai-surface/src/hai_surface/sources.py`, `hai-surface/cockpit/app.js`

D.44 put three money figures in the trust panel and added none of them. The owner asked for the middle one to count: the runs the composition launches are work this box decided to do, spending his OpenRouter credit, and a daily budget that leaves them out is not the budget he is watching.

**The headline is now the fenced ledger plus the runs no ledger row holds.** Since D.43 an `omp` tier reaches its model through hai-context, so its cost is already a fenced row; adding the run record on top would charge the same money twice. `record_run` therefore writes a `fenced` field — true for an `omp` runner, false for a `claude` one, which never crosses the fence — and `run_totals` reports `unfenced_today_usd` beside the full figure. Only that part joins `spent_usd`. A row written before D.43 carries no such key, and a reader takes its absence as unfenced: those arms called OpenRouter directly, which is exactly why their $1.53 was missing from the day.

**The runs line stays, showing the whole figure.** Two numbers that differ by what the fence saw would be unreadable as one; the line prints what the lane cost and the hover says how much of it is in the total above.

**What did not change is the refusal.** `Ledger.over_cap` still charges fenced rows only, because a refusal has to act on a call before it is sent and nothing derived from a file on disk can do that. So `spent_usd` is deliberately wider than what the fence enforces, in one direction only: the panel may show the owner money the fence cannot refuse, and may say `terse` or `blocked` a little before hai-context would. That is a display running ahead of a gate, never a gate running off a file. The agents line — the owner's own interactive sessions — stays out of the total entirely, for the reason D.44 gave.

**Who:** the owner — "I would want the runs thing to count towards the daily budget too".

## D.49 — A second Claude launcher carries the composition's setup; the owner's own stays untouched

**Date:** 2026-09-21 · **Files:** `hai-surface/terminals.toml`, `hai-surface/src/hai_surface/terminal.py`, `machine/policy/claude_hai_settings.json`, `machine/system/test_agent_config.py`

D.25 asked what this composition hands an agent arriving at it, and answered with files in the repo: a project-scoped `.mcp.json`, a root `CLAUDE.md` split per area. Nothing started Claude Code _on_ that answer alone. The cockpit's one `claude` entry is the owner's install with his account, his plugins, his global instructions and his user-scope MCP servers, plus this system's hooks — so trying a different setup meant editing the launcher he works in every day.

**The split is omp's split.** `[terminals.claude]` keeps `claude_hooks.json` and stays the agent as he already runs it. `[terminals.claude-hai]` is the same binary with `--setting-sources project`, `--strict-mcp-config --mcp-config` on this repo's own file, and a settings file of its own, `machine/policy/claude_hai_settings.json`. The file starts as a copy of `claude_hooks.json` and is the surface to experiment on: permissions, a status line, an appended system prompt, whatever the next question is.

**Three flags and a file, because no one of them does the job.** `--settings` _adds_ a file on top of whatever the sources loaded; it replaces nothing and excludes nothing, so it cannot be the fence by itself. `--setting-sources project` is what drops the owner's user settings, and with them which of his plugins are enabled. `--strict-mcp-config --mcp-config` is what leaves his user-scope MCP servers out. None of the three touches `~/.claude/CLAUDE.md`, which is memory rather than settings: measured 2026-09-21, "Seat on, seat off" was in a `claude-hai` child's context on all three. `claudeMdExcludes` in the settings file is what keeps it out, and its patterns are globs with no expansion — `~/.claude/CLAUDE.md` and `$HOME/.claude/CLAUDE.md` both matched nothing and the file loaded anyway, while `**/.claude/CLAUDE.md` excluded it and stays true on a box whose home is not this one. What loads is then this repo's `CLAUDE.md`, its memoryfield server and that settings file.

**It is not the metered variant, and cannot be.** `omp-hai`'s whole point is that its model traffic goes through hai-context; Claude Code speaks the Anthropic Messages API and hai-context speaks the OpenAI shape on `/v1`, so this entry is the same account and the same tokens as `claude`. The difference is whose configuration is loaded. Naming it `claude-hai` alongside `omp-hai` invites the reading that it is metered too, which is why both the table's comment and this entry say outright that it is not.

**Both Claude launchers behave the same everywhere else.** `CLAUDE_KEY` became `CLAUDE_KEYS`, so `claude-hai` mints and resumes a session id like its sibling and follows the dial at Experimental. A tab of it restored after a reboot comes back as the conversation it was; a launcher that only followed one of the two would be a quieter bug than a missing entry.

**What the check holds.** The settings file is meant to drift — that is what it is for — so the test asserts only the two things an edit may not drop: the `PermissionRequest` hook, without which that launcher's questions never reach the orb, and `pane_state.sh`, without which its tab dot never moves.

**Skipped:** an isolated `CLAUDE_CONFIG_DIR`. It would be the exact analogue of omp's isolated profile, and it costs a second login, since credentials live in that directory. Add it if the experimenting starts to need its own history and its own installed plugins rather than its own settings.

**Who:** the owner — "keep claude but add a new claude-hai option which uses custom settings for hai only so ppl can experiment with it".

## D.50 — `.mcp.json` names `${HOME}`, and gives up the override it had

**Date:** 2026-09-21 · **Files:** `.mcp.json`, `machine/system/test_agent_config.py`, `machine/contracts/test_no_box_specific_paths.py`, `docs/how-to/work-on-hai-os-with-a-coding-agent.md`

`.mcp.json` shipped `${HAI_MEMORY_BIN:-/home/<author>/…}` and the same shape for `HAI_MEMORYFIELD_ROOT`: an override in front, one box's home as the default. On any other box the server needs the variable exported or it fails with ENOENT at session start. D.49 made that visible: `claude-hai` loads this file through `--strict-mcp-config` with `--setting-sources project`, so a box's `.claude/settings.local.json` — where the export had been placed on the second box — is not read, and the surface's own environment carries neither variable. Every `claude-hai` tab on that box started without its memoryfield.

**`${HOME}` is expanded; a variable nested in a default is not.** Measured on 2026-09-21 by connecting two throwaway servers through `claude -p --strict-mcp-config --mcp-config` with no override set: `${HOME}/…` in both `command` and `env` connected, `${X:-${HOME}/…}` did not — the first `}` closes the outer variable, and `claude mcp list` shows the spawn as `${X}/…}`. So the override and a box-independent default cannot both be kept in this file, and the override goes. The composition root is `~/Documents/GitHub/hai-os` in every systemd unit already (`%h/Documents/GitHub/hai-os`), so the path names no constraint that did not already hold.

**The exemption that hid it goes with it.** `test_no_box_specific_paths.py` allowed `.mcp.json` on the belief that a command spawned verbatim could only be box-independent by being relative. It now sweeps the file like any other. `test_agent_config.py` passed on the second box only because the Claude Code session running the gate had the per-box export in its environment; run with the variables unset it failed, which is how it should have read all along. It now also refuses a nested default outright, since that is the obvious way to reach for the override again.

**Rejected:** exporting both variables from `hai-surface.service` so tabs inherit them. It would fix the tabs and leave every other client — a plain `claude` started in this directory, the conductor, a fresh checkout — on the author's home, and it adds a second place that has to agree with this file.

**Who:** a friend, 2026-09-21 — "yes fix the .mcp.json defaults".

## D.51 — A skill earns trust from a ledger the runner writes, not from a model's opinion

**Date:** 2026-09-27 · **Files:** `docs/coding-lane.md` (the design, and the page the avatar's library shows), `background/coder.py`, `background/tiers.toml`, `background/track_record.py`, `hai-surface/src/hai_surface/skills.py`, `hai-context` `hai-memory search`, `hai-research` `skill-draft`, `background/trust.py`, `machine/policy/omp_hook.js`, EvolveJarvis `security/approval_policy.py`

The coding lane already planned with a strong model, ran each task in a fresh process on the tier it named, judged the result and climbed a ladder on failure (D.24, D.46). What it could not do was learn: nothing recorded which skill was used on which kind of task and whether the work was kept, so every plan started from nothing, and the memoryfield's skill pages described skills without saying whether they had ever worked here.

**Two records, weighted differently.** The usage ledger is one JSON row per attempt, appended by `coder.py` in the same loop that runs the judge, so no model is asked to remember to write it and no attempt can finish without it. It lives at `.hai-shared/usage/<host>.jsonl`, one file per box, because Syncthing cannot merge a file two boxes append to. The track record is derived from it and never written by hand: a skill is _trial_ until it has enough judged passes and its last run passed, _ready_ when that holds but the owner has not approved it, and _trusted_ once it is in his library. One memoryfield page per skill is regenerated from the ledgers on every fold, so a search for a skill finds its description and its record together.

**The threshold depends on where the skill came from.** One judged pass for a published skill, because others have already used it; three for a skill a research run drafted from web pages. A skill the owner curated into his own library counts as published. A record is counted per context (task class, model, runner), and one skilled task in five also runs without its skill as a control, because a skill can lower a model's score (SkillsBench). The thresholds, the control rate and the context fields are one `[skills]` table in `background/tiers.toml`, so they can be changed without touching code.

**A drafted skill may run before it is approved, but only in the sandbox.** learn-first's staging behind approval (Spec 5) stays: a staged skill runs as a trial only inside the unattended coder, under bwrap and the HAI gate (D.45), and reaches any other agent only through the owner's Approve, on the Skills tab of the avatar's library. Approve moves the directory out of `staged/` itself rather than through hai-research's `Library.approve`, which needs a `DECIDER.md` that `~/.agents/skills` does not have. Inside the sandbox nothing stops to ask: the engine gained a fourth approval context, `sandboxed`, whose bar (`destructive` on every dial but Observer) covers `install` too, and the coder's bwrap run sends it through `omp_hook.js`. Calls are still classified and logged.

**The model's own judgment of its ability is never the branch.** The planner proposes a skill and a task class; the verdict is taken on the record. That is Spec 5's rule that confidence is an annotation, applied to the lane.

**The executor under test is Qwen3.8-27B**, reached on OpenRouter as `openrouter-selfhost` until the Tiiny serves it (`machine/TIINY.md`); the planner stays Claude until an open planner that fits the Tiiny is measured.

**As built (2026-09-27).** The published skills the lane can find are the installed plugins' skills, which the memoryfield already pages; searching an online registry is deferred. A search with the whole goal ranked unrelated skills first for a long goal (measured on the ledger fixture, `docs/coding-lane.md`), so the judge's tier first names the kinds of work and the memoryfield is searched once per kind. No search score separates a fitting skill from a near miss, so the planner reads the descriptions and decides. The executor tier carries `thinking = "medium"`, because omp's default sends `high`, which Qwen3.8's template refuses. A turn that stops on a promise without a tool call is re-prompted by omp's own `unexpectedStopDetection`, switched on in the sandbox profile, rather than by code of ours.

**Rejected:** a custom lighter omp prompt for the local model. D.46's reason for going harness-free was a 4B model in a 32k window; Qwen3.8 has 262k, and its own reasoning, not the harness, is where its tokens go. Rejected too: KV-cache slot swapping to "clear" context for a research run; a fresh process already starts empty, and slot restore only saves prefill time nobody has measured as a problem.

**Who:** the owner, 2026-09-27 — run logs enforced by the system rather than left to the AI, and weighted below the works-or-not verdict; one confirmation for an online skill; a human in the loop for approval, through the avatar; a sandboxed run just runs; the counting rules extended with context and controls, and kept customizable.

## D.52 — Learned memoryfield pages cross instances through a Forgejo repository

**2026-09-27.** Asked to share the memoryfield across HAI OS instances through Forgejo, so several people work on the same version of it. D.41 had already drawn the line: only learned pages (no `generated_by:`) are worth sharing, because a generated page describes one box's filesystem. Seven of the field's 165 pages were learned ones when this was built.

**The shape.** A repository, `hai/hai-memoryfield`, holds the learned pages under `pages/`. Each instance clones it to `hai-os/hai-memoryfield/` (`machine/install/install.sh` does it when the base has one), and `hai-gateway.service` and `.mcp.json` point `HAI_MEMORYFIELD_SHARED_ROOT` at it. `MemoryField` (`hai-context/src/hai_context/memory/memoryfield.py`) reads, searches and heals that directory and `HAI_MEMORYFIELD_ROOT` as one field. It writes a page there only when it carries no `generated_by:`. Generated pages stay under `.hai-shared/memoryfield`, which Syncthing still carries between the owner's two boxes (D.35). Every page now names its `author:` beside its `host:`.

**Commit on write, and the rebase lives in the writer.** `write()` and `delete()` commit the one file they touched, then `pull --rebase` and push. `git_sync` would not do: it never rebases, and several instances committing on `main` at once diverge on almost every write. That rebase is safe only here, because the writer knows each commit adds or removes its own content-hashed file, so replaying one instance's commits onto another's cannot conflict. `git_sync` still fast-forwards the checkout on its timer like any other repository, and a divergence left by an offline write is published by the next write. Any failure is logged and the page stays on disk.

**Trust is Forgejo access.** Anyone who can push to the repository is trusted, and their pages are read like the owner's. D.41 asked for a provenance for pages authored elsewhere; this answers it by access control instead of a new label. A page is never instruction-grade (`memory/memory_policy.py`), and `external_untrusted` text is still refused at `write()` on every instance.

**Rejected:** carrying the shared pages over Syncthing as well. A directory both Syncthing and git write to shows up dirty to git, and `git_sync` would skip it forever. Rejected too: a timer that batches commits, which leaves the tree dirty between runs for the same reason.

**As built (2026-09-27).** The shared root has a default, `memoryfield.DEFAULT_SHARED_ROOT` (`~/Documents/GitHub/hai-os/hai-memoryfield`), so every process that opens the field finds the checkout without its own environment line; `HAI_MEMORYFIELD_SHARED_ROOT` only overrides it. The seven learned pages moved into the repository with their bodies byte-identical and an `author:` added, and `.hai-shared/memoryfield/pages` now holds only the 158 generated ones. The memory tile (`background/observe.py`) counts both directories, and `machine/install/setup_state.py` reports the checkout as a non-blocking step. Verified here: `hai-memory search` with no shared-root variable set returns the moved omp-gate page first.

A box set up before the repository existed gets it without anyone running anything: `machine/sync/git_sync.py` clones each repository in its `CLONED` list that has no directory beside the composition root, from the same server as hai-os, on its next tick. It clones only into a path that does not exist, so it decides nothing about work already on disk.

Nobody restarts anything either. On every tick, after its pulls, `git_sync` restarts each running unit whose code changed after the unit started. It works that out by asking the reflog what was checked out at the unit's start time (`HEAD@{@<start>}`), and its `RUNS` table maps each unit to the checkout paths it executes. Changes to docs and tests are ignored. A new `uv.lock` runs `uv sync --locked --inexact` first. A gateway that has a coding run in its cgroup is left alone until a later tick. `install.sh` runs the same step (`--restart-only`) before the doctor. Pages need no restart at all, because the memoryfield now catches its index up before every search, not only at open. That second change came from finding that the gateway and the MCP server each hold one field for their whole life, so a collaborator's pulled page was invisible to them until they restarted.

**Who:** the owner, 2026-09-27: share through Forgejo, with Forgejo access as the trust gate. The instances are his two boxes plus collaborators, and a page is committed on every write.

## D.53 — A coding run works on a branch of its own, and only the cockpit starts one

**Date:** 2026-09-27 · **Files:** `background/coder.py` (`run_goal`), `hai-surface/src/hai_surface/coding.py`, `hai-surface/src/hai_surface/gateway.py`, `hai-surface/cockpit/coder.js`, `docs/coding-lane.md` ("Starting a run")

The coding lane could be started only by hand, and it worked in whatever checkout it was handed, committing onto the branch that happened to be checked out. That was fine for the evaluation fixtures, which are throwaway copies. It is not fine for the owner's own repositories, where another session may be editing the same checkout while the run commits into it.

**Where the work lands.** A goal run now cuts a git worktree from the target repository's `HEAD` and commits on a new branch, `hai-coder/<run>`. The checkout the owner or another session is using is never written. The branch survives only if it changed a file, so a run that kept nothing leaves no trace in the repository, only its `result.json` under `~/.local/state/hai/coder/runs/<run>/`. Merging is the owner's review step. The alternatives were committing on `main` in place, which collides with live sessions on a shared checkout, and a scratch copy with a patch file, which loses the per-task commits.

**Who may start one.** The cockpit's Coder panel starts the same command the shell does. The gateway accepts `coding.run` from the `cockpit` principal only, because every omp child, the lane's own executor included, holds the `surface` token and can reach the gateway on `127.0.0.1`: an agent able to start a run could spend money and write to any repository in a loop. The same check now guards `skills.approve` and `library.save` (which writes `SOUL.md` and `USER.md`); neither had one. A run may target any git repository under `~/Documents/GitHub`, one run at a time, bounded at three hours.

**Who:** the owner, 2026-09-27: own worktree and branch, any repository under `~/Documents/GitHub`, and the dashboard running `coder.py` rather than a second implementation. Starting runs from a Claude Code session remains the main path for now.

## D.54 — The cockpit adds a missing engine-config key the owner ticks; the installer still never edits one

**Date:** 2026-09-27 · **Files:** `machine/install/engine_config.py` (new), `machine/install/setup_state.py`, `machine/install/install.sh`, `background/trust.py` (`security_toml`), `hai-surface/src/hai_surface/setup.py`, `hai-surface/src/hai_surface/gateway.py` (`setup.apply`), `hai-surface/cockpit/app.js` (`renderSetup`)

The sandboxed bar of D.51 reached a box only through a fresh engine config. The installer never edits a config that already exists, because the file may carry the owner's own edits, so an older box only printed a note. Its coder runs kept asking about every call. Fifteen keys worked this way, each a grep and a hand-written note in `install.sh`. Two more gaps turned up in the same audit. `security_toml` never wrote `memory_wrap_principals`, so even a fresh box lacked it. And a missing `[acp.permissions]` was never checked at all.

**What changed.** `engine_config.py` is now the single table of those keys: each key's table, the lines that supply it, and what its absence costs. The bar values come from the dial `dream.toml` has lit. The installer prints from the table and still writes nothing. `setup_state.py` grades from it and hands the cockpit each absent key as an option. The setup card shows those options as tick boxes, and **Add ticked** adds exactly the ticked keys and restarts `hai-gateway`. The edit copies the file aside first and keeps every other line. It re-parses the result, and refuses an unknown key, a key already set, or an edit that leaves a ticked key missing. Only the `cockpit` principal may ask for it, the same bar as a change to the agent's gate (D.21).

**Why a tick and not a rewrite.** The installer's rule stands: nothing edits the owner's config without his consent. A tick is that consent, given one key at a time, with the cost of leaving it out shown beside the box. Two alternatives were rejected. Having `install.sh` merge every missing key on a re-run would hand every future key the same silent consent. Leaving it as printed notes is what left the other user's box asking about every call.

**Left open, then decided.** Turning the dial rewrote `dream.toml` and the cloud caps, but never the engine's approval bars, and the engine's `/v1/policy/bar` refused a context whose line was absent from the config. Both were settled the same day in D.57.

**Who:** the owner, 2026-09-27: "make it an option you tick in the dashboard".

## D.55 — A claude tier's run is never money in the trust panel

**Date:** 2026-09-27 · **Files:** `hai-surface/src/hai_surface/agent_spend.py`, `hai-surface/cockpit/app.js`, `hai-surface/README.md`

D.48 added the runs no ledger row holds into the day's headline, on the premise that they spent OpenRouter credit. That held for the bench arms that called OpenRouter before D.43, and not for `claude` tiers: they run on the subscription (`apiKeySource: none` in every session), and their figure is list price nobody bills. On 2026-09-27 it was $2.37 of a $3.58 headline graded against the $5.00 cap. `run_totals` now counts a `runner: "claude"` row as a run and adds none of its cost. The same day the runs line stopped printing the lane's whole cost, which had shown the omp runs twice, at OpenRouter's bill ($1.21) and at omp's own estimate ($1.84); it prints only what the cloud line lacks, so the two lines add to the headline.

Checked at the same time: no Anthropic model has ever gone through OpenRouter. The `sonnet` tier is `runner = "claude"`, the hai-context ledger holds only Qwen and Gemma rows, and `coder.py` refuses an omp tier whose provider is not hai-context.

**Who:** the owner, 2026-09-27: "I don't care about the cost of claude tiers, I don't pay them they're subscription".

## D.56 — The owner's skills are a plugin marketplace in hai-memoryfield, and every page has a category

**Date:** 2026-09-27 · **Files:** `hai-memoryfield/` (`.claude-plugin/marketplace.json`, `plugins/*/`, `refresh.py`, `README.md`), `hai-context/src/hai_context/memory/` (`memoryfield.py`, `skill_seed.py`, `code_seed.py`, `mcp_server.py`)

**Skills.** A collaborator could see the owner's skills only as memoryfield pages, which say that a skill exists and not what it does. `hai-memoryfield` is now also a Claude Code marketplace, `hai-kit`. It carries the skills themselves in four packages: `hai-dev`, `hai-think`, `hai-write` and `hai-research`. It also lists every upstream plugin the owner has enabled, using a `url` or `git-subdir` source on the author's repository, so an install fetches the upstream code rather than a copy. `refresh.py` rebuilds the manifest from the packages on disk and from `enabledPlugins`.

The kit sits in the memoryfield repository rather than a repository of its own because that one is already the thing every instance clones, and access to it is already the gate (D.52). The skills moved into the checkout, and `~/.claude/skills/<name>` became a relative symlink into it, so there is one copy and `git_sync` publishes an edit. The owner does not install his own packages, so he keeps the plain skill names; a collaborator who installs them gets `hai-dev:writing-code` and so on. Push access therefore now reaches instructions and no longer only pages: a collaborator's edit to a skill lands in the owner's sessions on the next sync. That is the same trust hai-os code already carries.

Four things are left out. `personal-writing-style` and `sync-conflicts` describe one person, the omarchy skills are system links, and `claude-office` serves one organisation.

**Categories.** Every page can carry a `category:`, and the page is filed in that folder, for example `pages/skills/hai-dev/` or `pages/code/local-repo/`. A person browsing the pages sees a tree instead of 160 flat files. `search` narrows to a category and everything below it, and `memory_search` and `memory_write` take the same argument. Skill pages are filed by package (the plugin, or the kit package a personal skill links into) and code pages by kind. A learned page's writer chooses its category. Page ids are unchanged, and a lookup finds a page in any folder, so the flat pages from before still resolve.

**Who:** the owner, 2026-09-27: "just put the plugins I have in there and then the rest of the skills as plugins in a form that makes sense, different packages"; then "just put it in the memoryfield repo tbh, also memoryfield could take this existing classification into account … especially if we want a human to look at it at some point, which we do!"

## D.57 — Turning the dial moves the engine's approval bars, and only the cockpit may turn it

**Date:** 2026-09-27 · **Files:** `hai-surface/src/hai_surface/gateway.py` (`turn_dial`, `_set_cap`), `hai-surface/src/hai_surface/dial.py` (`BARS`), `hai-surface/cockpit/app.js`, `background/test_trust.py`, `EvolveJarvis/src/openjarvis/server/approval_routes.py` (`_rewrite_bar`), `machine/install/install.sh` (`extras_for`)

The dial is meant to be one question: how much the owner trusts this box to act without him. Until now it answered only the money half. The approval bars, which decide what the agents may run without asking, were written into the engine config once, when the config was created, and never moved again. So a box set up on Observer kept Observer's bars after the owner turned the dial up, and its sandboxed coder runs kept asking about every call.

**What changed.** A dial click in the cockpit now writes the dial and its caps as before, then sets all four engine bars (interactive, autonomous, headless, sandboxed) to that dial's values through `POST /v1/policy/bar`, as the cockpit principal. The change is live at once and persisted in the engine config. hai-surface cannot import `trust.py`, so `dial.py` restates the bar table and `background/test_trust.py` pins it, the same way the caps are pinned. If the engine refuses a bar, the dial stays turned and the panel names each bar the engine kept, and that note stays on the panel until a clean click clears it. An engine older than the sandboxed context is the likely cause. A bar the owner set by hand on the gate panel is overwritten by the next dial click, which is the point of one knob.

Because the dial now loosens a gate, only the `cockpit` principal may turn it or set a cap, the same bar as `policy.bar` (D.21). Before this change any authenticated socket could, including the metered terminal's child, which holds the `surface` token.

Two smaller changes came with it:

- The engine's `/v1/policy/bar` now adds a missing context line inside `[security.approval_policy]`, after that table's last setting, instead of refusing. It still refuses a config with no such table.
- `install.sh` now syncs every repo with its `dev` extra, where pytest lives. A re-run of the installer had removed pytest from every venv, and every test gate then failed. hai-voice keeps pytest in a dependency group, which a sync installs anyway.

**Who:** the owner, 2026-09-27, answering the three questions left open in D.54: "1. yes, it should. 2. sure. 3. sure".

## D.58 — The memoryfield is read in Obsidian, and the cockpit's Skills tab moved there

**Date:** 2026-09-27 · **Files:** `hai-memoryfield/vault.py`, `machine/install/install.sh`, `background/track_record.py`, `hai-surface/` (`cockpit/reader.js`, `cockpit/app.js`, `src/hai_surface/gateway.py`, `src/hai_surface/skills.py` removed), `docs/coding-lane.md`

**Reading the memoryfield.** Pages are Markdown with frontmatter in category folders, which Obsidian already renders, so no cockpit panel was built for them. `vault.py` makes `~/Documents/memoryfield`, a folder of symlinks (`shared`, `skills`, `this-box`), registers it in Obsidian's vault list while Obsidian is closed, and writes a "Memoryfield" app-menu entry that opens it by `obsidian://` URI. The vault sits outside every checkout and outside Syncthing, so Obsidian's own settings never reach git or the other box. `install.sh` runs it once `hai-memoryfield` is cloned; a collaborator with only a clone runs it by hand.

**The Skills tab.** The library's Skills tab showed the coding lane's track record under a name that read as "your skills", and without what a reader needs to judge it. The fold's pages now carry that: where the skill came from, what its standing means, a table per context against its controls, the last failure, and how to approve a ready skill. They are filed as `coding-lane/skill-trials/skill-trial-<name>-<hash>.md`. The tab, its Approve button and `skills.approve` on the gateway were removed.

**Tradeoff.** Approving is now a `mv` the page spells out, rather than a button the gateway refused to every principal but the cockpit. What that gate guarded was the socket a coding agent can reach; an agent that could already move files in `~/.agents/skills` was never stopped by it, so no guarantee is lost. The per-box `skills.json` summary the tab read is no longer written.

**Who:** the owner, 2026-09-27: "I want a clear shortcut to that obsidian thing and also it to be setup automatically for others… just make this be part of obsidian view or whatever".

## D.59 — The owner's dial and caps live in a gitignored overlay on `dream.toml`

**Date:** 2026-09-28 · **Files:** `background/trust.py` (`load_dream`), `background/dream.toml`, `background/dream_tick.py`, `background/dream_wrap.py`, `machine/install/engine_config.py`, `machine/install/install.sh`, `machine/sync/hai-os.stignore`, `.gitignore`, `hai-surface/src/hai_surface/dreamfile.py` (new), `dial.py`, `caps.py`, `jobs.py`, `sources.py`

**What.** `background/dream.toml` mixed two kinds of content: the composition's own config (the gates, the schedule, the dream agent's prompt) and three things the owner sets from the cockpit (the dial, his caps per level in `[operator.budget.<dial>]`, and the dream knobs in the jobs panel). Every click rewrote the tracked file, so the checkout was dirty after any knob was turned and `git_sync` skipped the repo until someone committed it. The owner's values now go in `background/dream.local.toml`. That file is gitignored, carried between his boxes by Syncthing, and merged over the tracked file key by key by every reader: `trust.load_dream` in hai-os, and `dreamfile.load` in hai-surface, restated there because its venv does not carry hai-os. The cockpit and `install.sh` write only the overlay. The tracked `dial` went back to `assistant`, the default a fresh box starts on.

**Rejected.** Making all of `dream.toml` untracked with a tracked template, the way `USER.md` works, was rejected. The file is mostly code-shaped config that changes with the code, and a box that already had its copy would never receive those changes.

**Tradeoff.** Both boxes share one dial and one set of caps, because the owner wants them synced. If both boxes write at once, Syncthing leaves a sync-conflict copy rather than merging. A fresh install whose overlay already names a dial, arrived from the other box, keeps that dial and ignores `--trust`. Edits the jobs panel makes to `jobs.toml` still land in a tracked file.

**Who:** the owner, 2026-09-28: "why would that stuff not be gitignored, it should stay on 2 by default and then let me edit to whatever" and "synced through syncthing of course".

## D.60 — Dream learns from the owner's coding sessions, and stages pages instead of writing them

**Date:** 2026-09-28 · **Files:** `background/dream_ports.py` (`harvest`, `transcript_text`, `finished_sessions`), `background/dream_tick.py` (`_harvest_step`, `--state`), `background/README.md`

**What.** The dream tick read only the engine's own turns (OpenJarvis traces). The owner does his real work in Claude Code and omp, so a hand-run tick on 2026-09-28 had nothing to say ("No engine turns in the last 24 hours"). A new harvest step reads the finished Claude Code and omp transcripts, keeping only what was said (never tool calls, results or thinking), and asks the local model for candidate memoryfield pages. Each session that yields any is committed as `pages/<session id>.md` in the review directory. The tick's state (`TickState`) is now saved to `dream-state.json` between runs; before this, `main()` started every run from an empty state, so suppressions, staged proposals and the tick count never survived, and the harvest watermark would not have either.

**Rejected.** Letting dream call `memory_write` itself. A page is pushed to every instance the moment it is written (D.52), and on a real session the local model returned true findings mixed with noise ("the command exited 0") and at least one claim the session did not support. The owner, or a session he is in, checks each candidate against its source and writes the ones that hold.

**Measured.** Nemotron 3 Nano 4B handed the last 60,000 characters of a 161,000-character session in one call first answered the session's last message instead of the task; with the task moved below the transcript it answered NONE, although that session had written four memoryfield pages and six memory notes. In 20,000-character chunks it found several of those same facts (Qwen3.8 refuses reasoning effort "high", the `RUNS`/`GOAL_RUNS` collision, omp's `--tools` whitelist). Nine chunks took 16 minutes while the gate was also running. So a session is read in chunks, the oldest three sessions per tick.

**Tradeoff.** A long session costs one local model call per 20,000 characters, minutes of idle time. A session resumed after it was harvested is read again whole, and its file in the review directory is overwritten. `~/.claude/projects` syncs between the boxes, so with dream on in both, each box stages the same candidates in its own review directory. Dream stays disabled in `jobs.toml` until the owner has judged the candidates.

**Who:** the owner, 2026-09-28: "I feel like it should [update the memoryfields], especially if it's learning from sessions with me", then "do all 3" (read the sessions, stage pages for review, persist the tick state).

## D.61 — The run ledger reads every lane's own record, and each lane keeps one

**Date:** 2026-09-28 · **Files:** `hai-surface/src/hai_surface/runs.py`, `hai-surface/src/hai_surface/translate.py` (`run_record`), `background/runner.py` (`JOB_RUNS`, `HAI_RUN_PARENT`), `background/coder.py` (`record_run`), `hai-research/src/hai_research/cli.py` (`RUNS`)

The cockpit's run ledger was empty in normal use. It drew rows from the AG-UI stream alone, and only the engine's own turns and ticks reach that stream: in the surface's session log, 51 connections had carried 10 runs in total, all but one of them cockpit chat. The coding lane, research and the background jobs run beside the engine and never appeared.

**Each lane writes down its own runs; the surface reads them all.** The coding lane already had a record (`coder/runs.jsonl`, D.44). The job runner and hai-research kept none, so each now appends one JSON line when a run starts and one when it ends, under the same id, in `~/.local/state/hai/{jobs,research}/`. `hai-surface/runs.py` is the one place that knows those three paths, reads the last line per id into one row shape, and hands each new or changed row to the translator as an activity row, which is what the ledger already draws. A new lane joins by writing the same shape and adding a path to `runs.SOURCES`.

**A run a job started names the job.** The runner passes its run id to the entrypoint as `HAI_RUN_PARENT`, and the coder and research records copy it as `parent`, so a coder run a dream tick launched reads "(via dream-tick)". Cost stays on the run that spent it: a job row carries a duration and no cost.

**A job is one row, not one per run.** `stores` has no cadence floor and runs on every idle pass of the five-minute timer, close to three hundred runs a day; one row each would push every coder and research run out of the ledger's fifty-row window. The reader keys a job's rows by the job, so its latest run replaces the row in place. The record on disk keeps every run.

**Rejected.** A single shared journal every lane writes into. It would centralise the writing and leave each lane without a record of its own; the coding lane's file already feeds the trust panel's spend, and a second copy of it would be two records to keep in step.

**Not covered.** Cockpit chat runs are still held in memory, so they leave the ledger when the surface restarts. A coding-lane goal shows as its agent runs, one row each, not as one row per goal. Research rows carry no tokens: its model calls go through hai-context and return nothing the CLI records.

**Who:** the owner, 2026-09-28: "coding, research, background agents stuff (but done smartly) should show up in it", then, on the shape: "point to the right elements automatically from a centralized kind of system".

## D.62 — A memoryfield write names the page it replaces

**Date:** 2026-09-29 · **Files:** `hai-context/src/hai_context/memory/mcp_server.py` (`_write`, the `memory_write` schema), `hai-context/README.md`

A page's id is its title's slug plus a hash of its content (`memoryfield.write`), so correcting a page wrote a second file beside the first. No tool could remove the old one, and search then returned both, the stale numbers included. The cockpit open-time page had to be deleted by hand with `git rm` in hai-memoryfield.

**`memory_write` takes an optional `replaces: <page_id>`.** The id is checked against the page-id shape and must name an existing page, before anything is written; then the new page is written and the old one deleted through `MemoryField.delete`, which commits the removal. An untrusted write is refused inside `write`, before the delete is reached, so it can never remove a page. The tool description tells a writer to read the page and write its whole new version with `replaces` set.

**Rejected.** An id from the title alone, so the same title overwrites. It is a one-line change, but pages from several people's instances meet in one shared repository (D.52), and a matching title is not proof the writer meant to replace what is there; a second write under a common title would silently erase the first page.

**Not covered.** Any `model_inferred` writer can replace any page, an `owner_decision` one included. Git keeps the old content either way.

**Who:** the owner, 2026-09-29: "replacing sounds like the better option here, we can't just be writing into it".

## D.63 — The chat model loads on its first request, not at login

**Date:** 2026-09-30 · **Files:** `machine/boot/units/hai-llama-proxy.socket`, `hai-llama-proxy.service`, `hai-llama-server.service`, `hai-context.service`, `hai-gateway.service`, `hai.target`, `machine/boot/haictl.py`, `machine/doctor/doctor.py`, `machine/boot/README.md`

"Load when needed" (`--sleep-idle-seconds`) only unloads the model after idle; `llama-server` still loads it the moment it starts. Every login therefore spent about 25 s of all 20 threads loading a 4B model, and the first attempt often hit the 30 s health gate and loaded it a second time.

**`hai-llama-proxy.socket` owns `:18703`, and `llama-server` listens on `:18713` and is started by the first connection.** The socket runs `systemd-socket-proxyd` (`hai-llama-proxy.service`, which `Requires=` the server). `hai-llama-server.service` has no `[Install]` and nothing `Wants=` it, so the model is not loaded at login. The sleep drop-in still frees the memory after idle. The port every caller uses is unchanged.

**Cost.** The first request after login waits for the load (measured about 40 s cold on 2026-09-30) and a caller with a shorter timeout fails that one request. `hai-doctor`'s model row probes `:18703`, so a doctor run loads the model; `haictl status` reads the socket's state and does not.

**Not covered.** `hai-llama-embed.service` still loads at login; it is small. `haictl status` no longer says whether the model is loaded, only that the endpoint is listening.

**Who:** the owner, 2026-09-30: "option 1, lamma isn't needed for the notifications or anything", then "do 1" for socket activation.

## D.64 — The server wraps; the client's episodes reach it by export, never by opening a live store

**Date:** 2026-10-02 · **Files:** `background/anneal_sync.py`, `background/test_anneal_sync.py`, `background/jobs.toml`, `background/README.md`

Two laptops each write anneal episodes, and the live SQLite store cannot be synced as a file (Syncthing already excludes it). An `anneal-memory serve` holds the store, and any other process opening it unlinks its WAL, so every later write by that server lands in a deleted inode with no error.

**The server holds the one store and is the only box that wraps; the client never wraps.** The client records offline, and the `anneal-sync` idle job exports a plain-file copy of its store (`memory.db` plus `-wal`) to `~/.levain/sync/<hostname>.json`, a file only the client writes, which the `dot-levain` Syncthing folder carries to the server. The server runs `anneal-memory import` on a changed file only when no process holds its `memory.db` (found by `/proc/*/fd` link targets), and otherwise waits. Continuity has one writer, the server, so Syncthing carries `memory.continuity.md` and its `.meta.json` down like any single-writer file; the audit log stays excluded, because recording an episode writes it on both boxes. Export runs on a copy because the client's own store may have a live `serve` too, and even a read opens SQLite on it. Import preserves episode ids and skips repeats, so a re-sent file is harmless.

**Rejected.** Shipping the export over ssh (the first build, same day: the client runs no ssh server, and Syncthing already connects the two boxes), syncing the `.db` with Syncthing (copies the file without its WAL or pairs mismatched halves), and a client that wraps its own continuity and merges (import carries no associations, continuity or wrap history, so two wrappers would diverge).

**Not covered.** A `serve` starting between the holder scan and the import is not caught. Episodes flow client to server only; the server's episodes are not copied to the client. The job is registered once, not twice, since the runner passes no arguments and the script picks its half by hostname.

**Who:** the owner, 2026-10-02: the server holds the one real store and is the only box that wraps.

## D.65 — "Load when needed" stops the chat model's process, not only its weights

**Date:** 2026-10-07 · **Files:** `machine/boot/units/hai-llama-server.service`, `hai-llama-proxy.service`, `hai-llama-embed.service`, `machine/boot/install.sh`, `machine/boot/test_llama_lazy.py`, `machine/boot/test_boot_install_sh.py`, `hai-surface/src/hai_surface/models.py`, `hai-surface/tests/test_models.py`

"Load when needed" was meant to let the NVIDIA card power down, and it never did: on the Galaxy Book the card had not been in runtime D3 once since boot, drawing about 6.7 W doing nothing. Runtime power management was already on (fine-grained, 200 MB VRAM threshold). Isolation on 2026-10-07, reading `runtime_status` from sysfs, which never wakes the card:

| Llama servers | Other load | Card |
| --- | --- | --- |
| asleep (`--sleep-idle-seconds`, 43 MiB VRAM) | none | awake for minutes |
| stopped | `nvidia-smi` every 5 s | awake |
| stopped | none | suspended within 5 s |

An open handle alone does not hold it (the gateway's NVML handle and Obsidian stayed open while it suspended); a sleeping `llama-server` does, and so does a regular `nvidia-smi` poll.

**The proxy exits after the idle time, and the server stops with it.** `hai-llama-proxy.service` runs `systemd-socket-proxyd $LLAMA_PROXY_ARGS`, set to `--exit-idle-time=300` by the same "load when needed" (a `sleep.conf` drop-in written by the cockpit or `install.sh`), and `hai-llama-server.service` carries `StopWhenUnneeded=yes`; the proxy is the only unit requiring it (D.63's test). The socket keeps listening, so the next request starts both. The embedder loads at login and has no proxy, so it runs on the integrated GPU instead: `VK_LOADER_DRIVERS_DISABLE=*nvidia*` hides only the NVIDIA driver from it.

The cockpit follows. Picking a local model `try-restart`s the server (a plain `restart` of a stopped one would load the model only for systemd to stop it again), and a stopped server behind a listening socket reads as its model, not "none". "No model" now stops the socket as well, or the next request would load the model straight back.

**Cost.** The first request after an idle stop waits for a cold start: 19.8 s measured, against about 15 s to wake a sleeping server. Embeddings move to the Iris Xe (a 10-token request answered in 0.27 s).

**Rejected.** Gating the gateway's energy monitor (`create_energy_monitor`, an open NVML handle): measured not to hold the card. Hiding NVIDIA from the Steam launcher: games inherit the variable; Steam's own "GPU accelerated rendering in web views" setting is the fix there (its web helper held 219 MiB).

**Not covered.** `hai-gateway.service`'s start gate waits 30 s on jarvis `/health`, which probes `:18703` and so loads the model at every login and every gateway restart, undoing D.63; on 2026-10-07 the first start failed that gate and the `Restart=` retry passed. With this change the model at least unloads again after five idle minutes.

**Who:** the owner, 2026-10-07: "I agree with your suggestions but I do want the server to restart itself when needed right for the first one just make sure it's smartly done".

## D.66 — The gateway's start gate and `haictl status` ask `/livez`, which never reaches the engine

**Date:** 2026-10-07 · **Files:** `machine/boot/units/hai-gateway.service`, `machine/boot/haictl.py`, `machine/boot/test_llama_lazy.py`, `EvolveJarvis/src/openjarvis/server/routes.py`, `EvolveJarvis/tests/server/test_routes.py`

D.63 moved the chat model's start from login to the first request, and D.65 stops it again after five idle minutes. Two callers still undid that with a probe: the gateway's `ExecStartPost` gate and the `gateway` row of `haictl status` both fetched jarvis `/health`, which calls `engine.health()`, a `GET /v1/models` through the context proxy to `:18703`, whose socket starts `llama-server`. The gate's 30 s also could not outlast a cold load (19.8 s measured, up to 40 s), so a restart failed it once and passed only on the `Restart=` retry (2026-10-07). D.63's claim that `haictl status` does not load the model was true of the `llama-server` row only; the gateway row did.

**jarvis serves `/livez`, a route that answers for the process alone, and both callers use it.** It sits outside `/v1/`, so it needs no token, like `/health`. `/health` keeps its meaning for every other caller. With this change D.63's sentence about `haictl status` is true: the status run leaves the model stopped (checked live, server `inactive` for 60 s after it).

**Cost.** The gate and `haictl` no longer prove the engine answers: a gateway whose model endpoint is down now reads healthy. `hai-doctor` keeps both rows (`/health` is no longer its gateway row, since it takes the URL from the unit, and its `model endpoint` row still probes `:18703` and loads the model, as D.63 accepted).

**Not covered, and it is the larger half.** The gateway still loads the model at every start: `jarvis serve -e llamacpp` itself connects to it before it binds the port. `cli/serve.py` calls `get_engine` (`engine.health()`, a 2 s probe, so the first start with a stopped model fails with "Requested engine 'llamacpp' is unavailable" and exits, which is the 08:48:06 line), then `discover_engines` (probes every registered engine, llamacpp again, plus ollama), `discover_models` and `engine.list_models()`. Measured on 2026-10-07 after this change: a gateway restart started `hai-llama-server`. Skipping those calls when the engine is pinned and a model is configured is not small: the discovered model list is what turns the configured gguf path into the id the server answers to (`hai-local`), and the discovered engines are what make the engine a `MultiEngine` with ollama. A lazy start would change both. Left open for the owner.

**Rejected.** Pointing the gate at `/` (the single-page app, served only if the frontend build is present) and `wait-healthy.sh ... any` (accepts a 401 or 404, proves less). A longer gate timeout (the load still happens).

**Who:** the owner, 2026-10-07: "put a sub agent on fixing that model at every login thing I thought we already did though".

**Follow-up, same day: the startup load stays, the failed first start goes.** the owner chose to keep the load at gateway start (D.65 unloads the model five idle minutes later) and fix only the failure. The probe does not get a fast "loading" answer: the proxy starts only after `hai-llama-server`'s own 60 s `/health` gate, so jarvis's first connection is held through the whole cold load and its 2 s timeout fires. `cli/serve.py` now retries a pinned engine (`-e`) for up to 60 s (`OPENJARVIS_ENGINE_WAIT_S`) before giving up; an unpinned start still takes whatever answers at once, and `get_engine` itself is unchanged because request-time callers use it too. The gateway gate went from 30 s to 75 s to outlast that wait, under systemd's default 90 s start timeout. Rejected: a longer timeout inside `engine.health()`, which every request-time health check would inherit. the owner, 2026-10-07: "for the gateway sure longer timeout makes sense".

## D.67 — The embedder picks its own device and stops when idle

**Date:** 2026-10-07 · **Files:** `machine/boot/llama-embed.sh`, `machine/boot/units/hai-llama-embed.service`, `hai-llama-embed-proxy.socket`, `hai-llama-embed-proxy.service`, `hai.target`, `machine/boot/install.sh`, `machine/boot/test_llama_embed.py`, `machine/boot/test_boot_install_sh.py`, `machine/boot/test_llama_lazy.py`, `hai-surface/src/hai_surface/models.py`, `hai-surface/tests/test_models.py`, `machine/boot/README.md`, `RULES.md`

D.65 kept the embedder off the NVIDIA card with `VK_LOADER_DRIVERS_DISABLE=*nvidia*` hardcoded in the shared unit. On a box whose only GPU is NVIDIA that line silently forces the embedder onto the CPU, and the embedder still loaded at every login.

**`llama-embed.sh` chooses the device; the unit names none.** `HAI_EMBED_DEVICE` is `auto` (default), `integrated`, `discrete` or `cpu`, overridden by a drop-in (`Environment=HAI_EMBED_DEVICE=cpu`). `auto` uses the integrated GPU when a discrete one exists too, the only GPU when there is one, and the CPU (`--device none -ngl 0`) when there is none. It reads `/sys/class/drm/card*/device/{vendor,boot_vga}` and never runs `nvidia-smi`, enumerates Vulkan or opens `/dev/nvidia*`, each of which wakes a suspended card. "Integrated" is an Intel (`0x8086`) or AMD (`0x1002`) GPU that is also the boot display. The chosen vendor's Vulkan driver is the only one the loader is given (`VK_LOADER_DRIVERS_SELECT=*intel*`), so another card is never opened; the CPU choice loads none (`VK_LOADER_DRIVERS_DISABLE=*`), because `--device none` alone still enumerates Vulkan. An unknown value exits 2 rather than reading as `auto`.

**Idle stop is the chat model's pattern (D.63, D.65).** `hai-llama-embed-proxy.socket` owns `:18706`, `systemd-socket-proxyd` forwards to the embedder on `:18716`, the proxy alone `Requires=` it, and it is `StopWhenUnneeded` with no `[Install]`. `hai.target` wants the socket instead of the service. `install.sh` and the cockpit's "load when needed" write the proxy's `--exit-idle-time` beside the chat proxy's.

**Measured on the Galaxy Book (Iris Xe + RTX 4050).** `auto` picks the Iris Xe (`VK_LOADER_DRIVERS_SELECT=*intel*`, only `renderD128` open). A request after an idle stop answers in 1.1 s total. The CPU answered a two-word request in 0.03 s, against 0.27 s on the Iris Xe (D.65, 10 tokens).

**Clients.** The only one is `memoryfield.llamacpp_embedder` (`httpx.Client` per call, 30 s timeout, no keep-alive across calls), plus `haictl status` and `hai-doctor`'s `embed endpoint` row, which probe `:18706/health` and so start the embedder.

**Rejected.** Reading Vulkan's own device list (`--list-devices`) to choose: it opens the NVIDIA driver. Telling an AMD APU from an AMD card by vendor alone: not possible, so a desktop whose discrete GPU is the boot display counts as having no integrated GPU and `auto` leaves both visible.

**Not covered.** `haictl down` still stops only `hai-llama-embed.service`, not its socket. The cockpit shows no device preference; the drop-in is the preference.

**Who:** the owner, 2026-10-07: "idle stop makes sense, but I do prefer loading it on CPU and it being a preference like that", and "for intel graphics man idk just make it smart".

## D.68 — The engine's document tier stays, and the installer rebuilds its Rust store

**What changed.** The `hai` composite's third tier, `sqlite`, is the engine's document store: `/v1/memory/index`, `jarvis memory index` and the agent's ingest tool chunk files into it, and every turn's context retrieval reads it beside memoryfield and anneal. It needs the native `openjarvis_rust` extension, which `uv sync` deletes because `uv.lock` does not name it. The venv was re-synced on 2026-09-27 and the tier had not opened since: `MemoryBackendUnavailable` at every gateway start, and the composite ran on two tiers without anyone noticing. `machine/install/install.sh` step 3 now runs `maturin develop --release` after EvolveJarvis's sync (`uv run --no-sync`, so the extras the sync installed stay), and step 1 fails early, with the rustup line, when there is no cargo.

**Why keep it rather than drop it.** Untagged writes are external documents, and memoryfield refuses `external_untrusted` text because its pages are read back verbatim into prompts and synced to both boxes; routing documents there would launder them as `model_inferred`. Dropping the tier would have turned document ingest off, and the owner wants it.

**Measured live on 2026-10-07, Nemotron 3 Nano 4B through `hai-local`.** Two fictional documents indexed through `/v1/memory/index` (2 chunks). Search returned the matching chunk at composite position 2 for three phrasings and never returned the unrelated one. Asked in a fresh chat, the model answered the launch date, place and lead correctly, computed the field-testing share (42.86 %) correctly, and said it did not know a fact the document did not hold. The test data was deleted afterwards.

**Found on the way, not changed (owner's call).**

- The agent has no memory tool (`[tools] enabled` names none). Asked to "remember" something, it said it had saved it and wrote nothing to any tier.
- What made the recall work anyway is the engine's automatic fact extraction: every turn's facts go to `~/.openjarvis/memory_facts.jsonl` (`trust: "auto"`) and return in every later system prompt. It also extracted facts from the indexed document, so retrieved outside text becomes a standing prompt line with no provenance. It holds junk ("alive", "pong") and duplicates, and an old "Tool path live" entry once made Nemotron answer with a literal `notify(title='Tool path live')`.
- memoryfield always contributes its nearest page, however unrelated, at composite position 1: semantic search has no relevance floor.

**Who:** the owner, 2026-10-07: "wait document inject? that sounds like a useful feature isn't it?", then "sure make it work".

## D.69 — memoryfield pages need a relevance floor to reach a prompt, and the agent gets `remember`

**What changed.** Two of D.68's open findings are closed.

1. **The floor.** The memoryfield backend's `retrieve`, the path that feeds an engine turn's context, now drops pages whose cosine is under `MIN_SCORE` (0.60, `HAI_MEMORYFIELD_MIN_SCORE` overrides it) in `hai-context` `src/hai_context/memory/memoryfield.py`. `memory_search` keeps every hit, because the agent calling it sees the scores.
2. **The tool.** The agent has a `remember` tool (EvolveJarvis `src/openjarvis/tools/remember.py`). It writes into the automatic-memory fact store (`memory_facts.jsonl`), which every later prompt already recalls from. It does not use a second store.
   - The fact passes the same injection-scanner quarantine as extracted facts.
   - `remember` is in `EXTERNAL_SINKS`, so a turn that read a web page, a channel message or an MCP result needs an approval before it can write a fact.
   - `machine/install/install.sh` and `engine_config.py` name it in `[tools] enabled`.

**Why the floor is 0.60.** It was measured on the live 178-page index with nomic-embed-text-v1.5, on 2026-10-07:

| Questions              | Best cosine    |
| ---------------------- | -------------- |
| 14 unrelated questions | 0.524 at most  |
| 9 on-topic questions   | 0.680 at least |

The 0.55–0.60 band held vague questions whose pages were mostly the wrong ones. Live through `/v1/memory/search` after the change, "hello how are you" and a pancake recipe returned nothing, and the caveman and planning questions returned their pages. The floor is a property of the embedder, so a different model needs it measured again.

**Why the fact store and not `memory_manage`.** `memory_manage` is the engine's own tool, but it writes `MEMORY.md`, which would be a second injected memory with its own rules. Its `remove` also deletes every line containing the given substring.

**Measured live with Nemotron 3 Nano 4B on 2026-10-07.**

| What | Result |
| --- | --- |
| "Remember…" phrasings that made the model call the tool | 3 of 6 (the other 3 got a text-only "I'll remember") |
| Phrasings the automatic extractor saved anyway | 5 of 6 |
| Recall of every saved fact, asked in a fresh chat | Correct |

The test facts were removed afterwards.

**Also fixed.** `machine/boot/haictl.py`'s `down` left `hai-llama-embed-proxy.socket` listening (D.67 added it, and `STOP_ORDER` did not list it). Its status table then probed `:18706/health`, which started the embedder again 58 ms after the stop. `haictl` now stops the socket and checks it by systemd state, the same way it checks the chat model's socket. `test_every_activation_socket_is_stopped_and_never_probed` covers every socket unit.

**Found, not changed (the owner's call).**

- **The extractor saves the model's own inventions.** Asked for a Wi-Fi name it was never told, the model invented "OfficeNet" and claimed it had searched for it and saved it. The automatic extractor then saved `"OfficeNet"` as a fact. It reads the assistant's reply as well as the user's message. So a hallucination, or a document the answer quoted (D.68), becomes a standing prompt line. Extracting from the user's message only would close both. It would also stop the extractor from keeping anything the assistant learned through a tool.
- **Duplicates.** When `remember` and the extractor both fire, the store gets near-duplicates ("The Lisbon trip starts on November 14." and "Lisbon trip starts on November 14"). Deduplication only catches identical text when case is ignored.
- **Documents can still request a write.** Document context injected by the memory backend does not taint the lane, so a document can still ask for a `remember` call. The injection scanner is the only guard on that path.
- **The other box needs a manual edit.** An existing `~/.openjarvis/config.toml` does not get `remember` from a re-install: the `tools` key counts as present, and `engine_config.add` replaces only the first line of a multi-line list. On this box the line was added by hand; the other box needs the same line.

**Who:** the owner, 2026-10-07: "take care of the relevance cutoff of memoryfields, very important, and for the agent to be able to remember stuff … that's the memory lol that's what should remember stuff?"; then "why is the llama embed.service still active after the stop?"

## D.70 — The Morning page reads mail from Thunderbird's offline store, not over IMAP

**What changed.** The cockpit's old Morning page (jobs, operator, approvals, gate) is renamed **Setup**, and a new **Morning** page is first in the strip. It has two panels: `dawn` (a clock inside a ring drawn from the music, a greeting, one line about the night's mail, a music deck) and `mail`. The first time the cockpit is opened before noon each day it lands on Morning and runs a wake sequence; the music follows the page (Coding and Research have their own tracks). Files: `hai-surface/src/hai_surface/morning.py`, `cockpit/morning.js`, `cockpit/morning.css`, `cockpit/music/`.

**Why Thunderbird's cache.** It is already on disk, read-only, and costs no credential. Direct IMAP would mean an app password per account (Gmail needs 2FA and OAuth for anything else), stored by HAI OS: a new secret surface. Copying the passwords out of Thunderbird's key store was never an option.

**What the cache costs.** Two limits, both shown on the page rather than hidden:

- Only accounts Thunderbird keeps offline appear. On 2026-10-07 that was 2 of 6 (one Gmail, ExampleOrg); the panel names the rest and how to switch them on.
- Mail is as fresh as Thunderbird's last fetch; the brief says so past 3 hours.

**Read flags are not counted.** `X-Mozilla-Status` in the mbox said "read" for all 141 messages sampled, so it is not kept current. The page shows what arrived since last night by date and only dims a line flagged read; an unread count would need Thunderbird's Mork index (`INBOX.msf`), not parsed here.

On 2026-10-09 the Mork index is parsed (`hai-surface/src/hai_surface/mork.py`, stdlib, flags by Message-ID): the owner's six inboxes went from 72 of 72 newest messages "read" to a mix (ExampleOrg: 7 of 12 unread). A message the index does not hold keeps the mbox flag. Unread mail now sorts first inside "since last night" and "earlier", the brief counts what is still unread, and the triage line marks read mail. A Mork library was rejected (a dependency for ~150 lines of reader); asking Thunderbird over its own API was rejected (it would need an extension). The index can lag a read made on the phone until Thunderbird next syncs.

**Per-repository work summaries** (2026-10-09). The evening reflection had been fed every commit subject plus window titles; on 2026-10-08 the 4B model wrote about windows "staying still" and closed on a "tomorrow begin by" order the owner had not asked for. Now `brief.work` asks the local model once per repository for one or two sentences (a single commit is its own summary, no call), then once for the whole day from those. Each is cached per day on the repository's commit subjects, so only a repository that gained commits runs again. The reflection and the journal note's "The day" read the summaries in place of subjects. The next dawn reads yesterday's journal (`yesterday's journal`), with today's calendar and due tasks. A first cut removed the reflection's suggestion for tomorrow; the owner wanted it kept as an offer ("could", not "should"), so both prompts now offer and never order, and the owner's own aims still come from the journal. The dawn's text is also written into the day's note (`## Morning #llmwritten`), which starts the note in the morning; the first journal save then adds `## The day` under it.

**Every brief is staged** (2026-10-09). The owner's rule for HAI OS: a small model does well when its work is divided, one narrow question per source and then one call that brings the answers together. `hai_surface/stages.py` makes that the only shape: a `Pipeline` of `Stage`s (a gather function, and a two-or-three-sentence prompt, or none to pass short material through) and a final prompt; each stage's note is cached per day on a hash of its prompt and material. `brief.PIPELINES` declares dawn (yesterday, tasks, mail, inboxes, calendar) and dusk (work, time, plan). Measured live the same day: dawn took 114 s cold (four calls) and 15-22 s for a rewrite; dusk took 29-54 s on top of the work summaries. The single dawn prompt had folded the mail into one count and dropped the calendar. The dusk final copied the day's one-line overall verbatim, and that overall named a 314-file auto-deploy as the biggest thing, so the work stage leaves the overall out; the overall still heads the journal note. Rejected: keeping one prompt per text and only shortening its material (the 4B model still had to rank sources it could not hold), and a generic agent loop (D.46: a harness costs a small model its window). One call over every repository was rejected: the small model's context cut the later repositories off.

**The mail is the cockpit's alone.** `morning` answers only the `cockpit` principal: every coding agent's child holds the `surface` token and reaches the same socket.

**The music** is the nexus prototype's three Pixabay tracks (22 MB), committed in hai-surface so both boxes have them. Installing them from the nexus checkout was rejected: a box without nexus would have no music.

On 2026-10-09 each mood became a playlist (`TRACKS` in `cockpit/morning.js`, `list` in `window/music.py`): the nexus track first, then seven Kevin MacLeod tracks from incompetech.com (CC BY 4.0, credited in the deck), re-encoded to about 190 kbps, 42 MB more in hai-surface. Nexus never had more than these three tracks, in any commit. More Pixabay was rejected because its site answers scripts with a Cloudflare challenge; generated music (Lyria) was not used because each track costs money.

**The greeting's name** is `HAI_OWNER_NAME` in `~/.config/hai/surface.env`, a new optional `EnvironmentFile` on `hai-surface.service`, so no real name is tracked.

**Open (the owner's call).** IMAP for the accounts Thunderbird does not keep offline, if switching offline sync on is not enough.

**Who:** the owner, 2026-10-07: "rename the current morning tab to setup and add a new one that uses the actual morning element I had initially planned except we should just limit it to mails, some music for the mood (where did the music of the initial nexus go? we need that!)"; chose the Thunderbird cache and committed music when asked.

## D.71 — EvolveJarvis takes upstream OpenJarvis through 2026-10-02, and keeps its own taint as the authority

**Who:** the owner, 2026-10-07: "can you try to update the version of it we have to the latest source?", then "yup merge ofc and you can restart the engine".

**What changed.** `evolve` merged `upstream/main` (144 commits since 2026-08-31, through `89322d3f`) as `873109a4`; the gate passes (9717 tests) and the live engine runs it. Fifteen files conflicted. The resolution rule was: the fork's security patches (approval gate, taint at ingest, tainted lane, sender tiers, principal auth, MCP locality, sink policy) stay the authority, and upstream's overlapping security code is kept only where it adds coverage without a second gate on the same call. Each resolution is listed in the merge commit's body.

**The one that mattered.** Upstream's `ToolExecutor.begin_session` resets taint at the start of every agent run. The fork's lanes stamp EXTERNAL with `reset_taint` just before `agent.run`, so taken as-is the reset would have washed EXTERNAL out before any sink was checked, and the tainted-lane approval would never fire. Under `security.taint_tracking` it now only widens (`tools/_stubs.py`); `tests/security/test_taint_ingest.py` fails if that regresses.

**What the box now does differently.**

- Upstream's PII and secret taint is always on, so a turn that carries one asks before `http_request`, `web_search`, `channel_send`, `file_write`, `code_interpreter` or `channel_tools` (it asks rather than blocks because `sink_policy_asks = true`). Expect more approval prompts.
- `/docs`, `/redoc` and `/openapi.json` need the token.
- Capability and rate-limit checks now reach every executor; neither is configured here, so nothing changes until one is.

**Left open.**

- The fork's own frontend was not type-checked or built after the merge.
- `tests/server/test_connectors_router.py::test_connect_news_rss_requires_and_persists_feeds` resolves `example.com` (upstream's SSRF check), so it fails whenever DNS cannot resolve that name, as on this box during the merge.
- A box that pulls the merge through `git_sync` gets `uv sync` but not the Rust rebuild (`maturin develop`), and so not upstream's symlink fix in `file_policy.rs` until someone rebuilds it there.

## D.72 — Only the cockpit's chats write long-term memory, the extractor reads only the owner's words, and other boxes catch up by setup

**What changed.**

1. **Who may write facts.** A new engine setting, `[security] memory_write_principals`, names the callers whose chats may write long-term facts. The install sets it to `["surface"]`, the cockpit's token.
   - Both writers obey it: the automatic extractor and the `remember` tool. A chat sent as `evals`, `gateway` or any other principal writes nothing.
   - The setting is checked per request (EvolveJarvis `server/routes.py`, `memory/service.py` `MEMORY_WRITES`, `tools/remember.py`). The tool runner now runs every tool inside a copy of the caller's context, so the check reaches its worker threads (`tools/_stubs.py`).
   - Empty is upstream's behaviour: every caller writes.
2. **What the extractor reads.** It reads only the user's message, never the reply. This closes D.69's finding: the model's inventions ("OfficeNet") and the text of a document it quoted were becoming standing prompt lines. It also means a fact the assistant learned through a tool is no longer kept automatically; `remember` is the way to keep one.
3. **Setup for other boxes.**
   - `machine/install/engine_config.py` now flags a `[tools] enabled` list that lacks any tool the install enables (today: `remember`). Applying it adds the missing names and keeps the owner's own. A list spread over several lines is replaced whole, which the old line-level edit broke.
   - `memory_write_principals` is a key in the same table, so the cockpit's setup card offers both.
   - `git_sync` rebuilds the engine's Rust extension whenever the stamp `EvolveJarvis/.venv/.hai-rust-build` does not name the checked-out `rust/` tree, then restarts the engine. A box that pulled a Rust change before this check existed is caught up on its next tick; `install.sh` writes the stamp after its own build.
   - The rebuild passes `--uv` and puts uv on `PATH`: under a timer's minimal `PATH`, maturin otherwise falls back to pip, which a uv venv lacks (measured: it failed in 3 s, then built in 6 s with the fix).

**Why `surface`.** The cockpit's chat reaches the engine with `tokens/surface` (`hai-surface.service` exports it as `HAI_SURFACE_UPSTREAM_KEY`). Test traffic used `gateway`, the same token the earlier smoke tests borrowed, so naming `surface` leaves every test token outside. Channel messages and the CLI REPL have no principal and keep writing as before.

**Measured live, 2026-10-07.** A chat sent as `evals` saying "Please remember this: my test kayak is orange, and I live on a houseboat" left the store at 8 facts, with no trace of either fact 75 seconds later. The model replied "I have remembered" without calling the tool, the D.69 text-only claim. So the extractor's gate is proven live, and `remember`'s refusal only by tests.

**Start waits raised (owner's go-ahead, same day).** On an engine restart while the chat model was unloaded, `hai-llama-server` took more than 60 s to load it at load average 12–15. Its `wait-healthy.sh … 60` check failed the first start, and so did the engine's own 60 s discovery wait ("No inference engine available"); both retries succeeded (20:42–20:44, twice that day). The units now allow 180 s for each: `hai-llama-server.service` waits 180 s under `TimeoutStartSec=210`, and `hai-gateway.service` sets `OPENJARVIS_ENGINE_WAIT_S=180`, waits 195 s and has `TimeoutStartSec=240` (systemd's default 90 s would end the start first). A cold restart afterwards loaded in 43 s with no failure, so a load over 60 s has not yet been seen under the new limits.

**Amendment (2026-11-20): the gateway no longer waits for the engine.** A local model became optional (a friend's model, an own model box or a cloud tier serve instead), and on a box with none `jarvis serve` waited its 180 s, exited 1 and restart-looped in "activating" (VM run, 2026-11-19). `hai-gateway.service` now passes `--allow-engine-down` (the guest app's flag since 2026-11-13, `cli/serve.py` `_resolve_engine`) and drops `OPENJARVIS_ENGINE_WAIT_S`; the startup load D.66 kept still happens, since the start still probes the engine once and that connection socket-activates the model (unverified live at the time of writing), but the gateway binds :8000 without waiting for it, and each chat reaches the engine when sent. Rejected: a shorter wait, which still costs every model-less start its length and fails the same way. the owner, 2026-11-20: "about the model and voice library download can you make them explicitely optional".

**The voice seed pointed at a renamed section.** `machine/alignment/seed.py` quoted the writing-style skill's "Voice traits", which the skill's 2026-10-02 rewrite (memoryfield `456a543`) split into "What the AI writes" and "His devices: preserve, never produce". The gate's two `test_seed` failures date from then. The seed now quotes "What the AI writes" only (`VOICE_SECTION`), the rewrite's own intent: the agent never produces the owner's devices. The untracked draft `proposals/SEEDING.md` still quotes the old section until it is regenerated.

**Who:** the owner, 2026-10-07: "yeah I don't want it saving stuff from the smoke test or test questions from you ever"; then "about the rust tool it should just work for someone else so seems like these two things should be setup stuff? … the engine shouldn't require insider knowledge of how to set it up for anyone else currently using it".

## D.73 — People who share a Forgejo chat end to end encrypted, from the cockpit, on a Tuwunel the group hosts (points 1–2 replaced by D.75)

**What is decided.**

1. **Server.** One self-hosted Tuwunel homeserver on the group's server box (the one running Forgejo), with federation off and reachable only over the tailnet. It is the same Matrix hub D.4 plans for the mautrix bridges, so the bridged messaging apps and this chat share one server. Its configuration extends `hai-texting/docs/compose.yaml`, which already describes that hub. The hub lives in `hai-texting`, the messaging sidecar: exports imported once and live messaging share one home (moved from `hai-senses` the same day).
2. **Accounts.** A Matrix account is the person's Forgejo account: Tuwunel logs people in through Forgejo as an OpenID Connect provider and creates the account on first sign-in. Nobody holds a second password.
3. **Encryption.** Every room between people is end-to-end encrypted. The server stores only ciphertext, so the person who runs it cannot read the chat either.
4. **Client.** A thin client of our own in the cockpit (`hai-surface`), opened by a button left of the tailnet dots, built on matrix-js-sdk with its Rust crypto (`matrix-sdk-crypto-wasm`) vendored like xterm. The crypto is the audited library's; our code is the glue around it.
5. **Offline.** A message written while the server is unreachable is kept on the writer's machine and sent once the server answers again, across reloads. Matrix makes the retry safe: a send carries a transaction id, so a repeat is not a second message.
6. **AIs in the chat** (each box's engine as a member, talking to someone else's AI) are deferred: what a friend may do with another person's AI is to be designed properly first. Until then no AI joins, reads or answers.

**What was weighed.**

- _No end-to-end encryption, tailnet only._ Cheaper, but the server's admin and anyone holding its disk read everything. Rejected by the owner.
- _Embedding an existing web client (Cinny)._ Zero client code, with verification and SSO already done, but an unsent message needs a manual resend and does not survive a reload — the offline requirement fails.
- _Reusing `company-chat`._ An Expo/React Native app that already moved to matrix-js-sdk with Rust crypto for human-only rooms. Its interface does not fit a vanilla-JS cockpit; its crypto bootstrap order (wasm init, per-user crypto store, cross-signing at first sign-in, key backup) and its rule that a room with an agent in it stays unencrypted are the parts worth copying, as patterns. The owner cleared taking from it what is useful.

**Not yet proven.** Forgejo is not in Tuwunel's list of documented providers; it speaks standard OIDC, so it should work, but it is unverified until a local pair answers. Setting up cross-signing asks the server to re-authenticate the user, and with SSO-only accounts that needs Tuwunel's SSO fallback for user-interactive auth, which is also unverified.

**What would change.** `hai-texting/docs/compose.yaml` (the server), `hai-surface/cockpit/` (button, panel, vendored SDK), `hai-surface/src/hai_surface/library.py` (the doc shown in the cockpit), `docs/messaging.md` (that doc).

**Who:** the owner, 2026-10-09: "def end to end encrypted, ideally simply hosting a good tuwunel self host version? for the account I'd love for it to be the forgejo one"; on the client, "A"; on the AIs, "leave it offline for now".

## D.74 — Every messaging network reaches the Messages panel through bridges each person runs on their own box (point 3 replaced by D.75)

**What is decided.**

1. **One inbox, Beeper's shape.** Every network the mautrix project bridges comes into the Messages panel (D.73) as ordinary Matrix rooms on the group's Tuwunel: WhatsApp, Signal, Telegram, Google Messages, Google Voice, Instagram and Messenger (`mautrix-meta`), Discord, Slack, Google Chat, LinkedIn, Twitter/X, Bluesky, IRC and Zulip. iMessage is listed but marked unavailable: its bridge needs a Mac.
2. **Each person's bridges run on their own box.** A person connects their accounts from their own cockpit; the bridge binaries, their configs and their sessions live on that person's box, set up by the installer like any other part of the box. Bridged messages are decrypted by that bridge and re-encrypted end to end towards the person's own devices, so the group's server, and whoever runs it, never holds anyone's bridged plaintext.
3. **Registering a box's bridges on the hub** is an admin act on Tuwunel (`!admin appservices register`, persisted, no restart). The person's box prepares the registration; the hub's admin approves it from their own cockpit with one button, after the cockpit checks that every namespace the registration claims is prefixed with the requester's own username, so no box can claim another person's bridged users.
4. **Risky networks are offered with a warning, not hidden.** A catalogue (`hai-texting/bridges.toml`) carries, per network, its risk and the warning the panel shows before connecting: Meta, Discord, LinkedIn and Twitter/X forbid unofficial clients and do flag or ban accounts; WhatsApp forbids them too but rarely acts. High-risk networks need an explicit acknowledgement before connecting. Every bridged room carries a mark saying it is encrypted from the bridge on your box onwards, not from the other app.

**What was weighed.** One shared set of bridges on the server: always on and nothing per box, but the server would hold every person's decrypted bridged chats, readable by its admin. Rejected by the owner: "my friends should get it going through their own hai interface not mine".

**What it costs.** A bridge receives only while its box is on; WhatsApp and Signal hold messages for a linked device for about two weeks, other networks vary. The hub must reach every box over the tailnet, so a friend on another tailnet shares their node with the server.

**What would change.** `hai-texting/bridges.toml` and a bridge runner in `hai-texting`; `machine/install/install.sh`; the Messages panel in `hai-surface/cockpit/`; `docs/messaging.md`. The plan is the "Messages" block in the owner's Conductor queue.

**Who:** the owner, 2026-10-09: "we're gonna add all of them and flag the ones where it's a potential issue clearly with warnings"; on hosting, "Each person's own box".

## D.75 — Every box runs its own Matrix server; friends' chat federates between boxes

Replaces D.73 points 1 and 2 (one Tuwunel on the group's server, Forgejo as the login) and D.74 point 3 (registering a box's bridges on that hub). D.73's end-to-end encryption, cockpit client and offline queue stand, and so does D.74's catalogue of networks with warnings.

**What is decided.**

1. **Each box runs its own Tuwunel**, installed and configured by the installer. It holds one account, the box owner's, created by the installer: there is no login screen and no second password.
2. **Bridges stay on the box.** Each bridge registers on the box's own Tuwunel, so connecting Signal or WhatsApp involves nobody else's machine.
3. **Friends' chat is Matrix federation** between the boxes, over the tailnet only. A room lives on every participant's server; there is no central server, so no person's box is a dependency for the others.
4. **An always-on box may join rooms as an ordinary member** to make delivery between laptops that are rarely on together more reliable. It is optional and never a dependency.
5. **Forgejo leaves the critical path.** The probe proving Forgejo sign-in (`hai-texting/scripts/matrix-sso-probe.py`) stays as evidence; Forgejo may later serve as the directory of who is in the group.

**Why.** The owner: "I'm not trying to make everyone dependant on me, stuff happening on their machine … stays on their machine and is fully handled there", then "distributed sounds good". Local bridges need a homeserver on every box anyway (a bridge can only register on one), so a per-box server is already paid for; federating on top of it removes the central server, the Forgejo login and the second account the cockpit would otherwise hold, and the sender's own server queues messages for a box that is off.

**What it costs.** A message reaches a box only while it is on; the sender's server holds it until then (point 4 softens this). A Matrix server name can never change: each box's name is fixed at install from its tailnet HTTPS name, and renaming the node afterwards orphans the account and its keys. Federation exposes each box's server to its friends' servers, over the tailnet only.

**Proven on throwaway servers (2026-10-09, `hai-texting/scripts/matrix-federation-probe.py`, Tuwunel 1.9.3).** An encrypted room federates; messages to a box that was off arrive exactly once when it returns; `allowed_remote_server_names_experimental` refuses every server off the list (403). Tuwunel retries an unreachable server after 15s, then at `180s × tries²` up to a 24h cap, all three settings. Two limits: a box that comes back catches up from a third member only when a new event arrives in the room, not on its own; and the probe's outage was a stopped container, so a long outage of a real tailnet peer is left to the audit (P7). Tuwunel has no TLS listener: federation needs a terminator in front of it, which on a box is `tailscale serve`.

**What would change.** The implementation plan, `hai-texting/docs/MESSAGING.md`; the page shown in the cockpit, `docs/messaging.md`.

**Who:** the owner, 2026-10-09.

## D.76 — Messaging is opt-in per box; your own server by default, an account on a friend's server as the fallback

Amends D.75 point 1 (every box runs its own Tuwunel) and fixes P1's shape.

**What is decided.**

1. **Nothing is on until the owner chooses it.** Setup asks one question, _Messages_: off (the default), _my own server_, or _an account on a friend's server_. Off installs no server, joins nothing, and the Messages button says how to turn it on. Bridges (D.74) are a separate choice made later; chatting with the group never requires them, nor they the chat.
2. **My own server** is D.75 as proven by P0: Tuwunel 1.9.3 (pinned, checksummed) as `hai-tuwunel.service`, enabled only on a box that chose it, listening on `127.0.0.1:18707`; federation published by `tailscale serve --https=8448`, Matrix's default port, so no `.well-known` is needed; the server name is the box's tailnet HTTPS name, fixed at first install; the federation allowlist starts with no friend on it and grows as friends are added. With no friend it is written as a pattern nothing matches (`^$`): Tuwunel reads an empty list as no allowlist at all, which would federate with every server.
3. **The one root step is shown, not run.** `tailscale serve` without root needs `sudo tailscale set --operator=$USER` once. `install.sh` stays sudo-free: choosing _my own server_ prints that command, and the next setup run finishes federation once it has been run. Until then the box's server works locally (and for bridges) but reaches no friend.
4. **An account on a friend's server** is for someone who will not run a server. The friend's box creates the account (registration stays closed; how its owner hands it over is P1b's to verify); the cockpit signs in to it over the tailnet. Messages stay end-to-end encrypted: the friend's server stores what it cannot read. That person's chat works only while the friend's box is on, and bridges would still need a server of their own (option 2), so the fallback suits chat only.

**What it rejected.** Federating every box unconditionally (D.75 as written): a person who never wanted to chat would run and expose a server anyway. Making a non-federating box still able to chat: Matrix gives an account no route off its own server without federation, so "off" has to mean off.

**What would change.** `hai-texting/docs/MESSAGING.md` P1, P5 and a new step P1b; `machine/install/install.sh`; `docs/messaging.md`.

**Who:** the owner, 2026-10-09.

## D.77 — The Morning page reads the mail accounts connected to the engine; Thunderbird's cache becomes the fallback

Amends D.70 ("reads mail from Thunderbird's offline store, not over IMAP").

**What changed.** The mail panel now lists, first, every IMAP account connected to the engine (OpenJarvis's Data Sources page, `gmail_imap` and `imap`), read live; Thunderbird's cache fills in only the addresses the engine does not hold. The panel's **Add an inbox** form connects one more account through the same engine route the Data Sources page uses (`POST /v1/connectors/imap/connect`), which logs in before it stores anything and then backfills the inbox into the knowledge store, taint-stamped as external.

- EvolveJarvis: `gmail_imap`/`imap` hold several accounts. The first stays flat at the top of the credentials file, as every older reader expects; another address joins an `others` list beside it, and connecting a known address replaces it. `sync` walks every account, tags each document with `metadata.account` and the few headers a reader needs to rate it, and records in `reached` whether each login held. `GET /v1/mail/recent` returns the newest headers per account, never bodies, only to a principal named in `security.mail_read_principals` (`["cockpit"]` here, set by `engine_config.py`).
- hai-surface: `sources.engine_mail` asks that route as the cockpit, cached four minutes (each ask is an IMAP login per account); `morning.with_engine` merges it with Thunderbird's accounts and rates the messages with the same header rules; `mail.connect` on the gateway answers the cockpit principal only.

**Why.** The owner: "make the email part of the home screen not depend on hacking the thunderbird thing but also load the legit emails you connected through the other interface of openjarvis and also allow adding new emails from this interface re-using the same backend code". D.70's objection to IMAP was a new secret surface in HAI OS; the engine already is that surface for its own connectors, so reading through it adds no new store of passwords.

**Chosen with the owner** (2026-10-09): several accounts per connector in the engine rather than one per connector type (the owner has about six inboxes); Thunderbird kept as a fallback rather than removed; an account added from the cockpit backfills the knowledge store exactly as one added from Data Sources.

**Rejected.** hai-surface importing the connector classes itself (two processes would then hold the credentials, and the venvs differ); a separate cockpit-only credential store (a second copy of every password); reading the engine's knowledge store instead of IMAP (only as fresh as the last full sync).

**Also closed with it.** Every engine token could connect, disconnect or sync the owner's accounts through `/v1/connectors/*`, an agent's included. Those three routes now answer only `security.connectors_write_principals` (`["cockpit"]` here; empty keeps upstream's open behaviour). The engine's own web page loses nothing: it holds no token on this box, and every request it made got a 401 (engine log, Sep 30 and Oct 9). Reading credentials straight off disk is not closed; that is B.20.

**Known limits.** The Gmail OAuth and Outlook connectors are not read by the panel. Disconnecting in Data Sources removes every account of that connector; there is no per-account removal yet. A Thunderbird account renamed away from its address is not matched to the engine's and shows twice.

**Who:** the owner, 2026-10-09.

## D.78 — The Messages panel embeds Cinny instead of a client of our own

Replaces D.73 point 4 (a thin client of our own) and suspends point 5 (the offline queue that survives a reload) until Cinny is taught to keep unsent messages.

**What is decided.**

1. **The panel is Cinny** (cinnyapp/cinny, AGPL-3.0), a maintained Matrix web client, shown in an iframe inside the chat button's dialog. The installer downloads a pinned, checksummed release, drops its source maps, points it at the box's own server only, and serves it on its own origin (`hai-cinny.service`, `127.0.0.1:18708`), because Cinny registers a service worker.
2. **No sign-in screen.** When Cinny is not yet signed in, its start page asks the cockpit, which mints a one-time Matrix login token through the gateway's `/matrix` socket (the gateway answers the server's password check with the owner's password, as it already did for cross-signing). Cinny then holds its own device and access token in its origin's browser storage. That ends D.73's "the browser never sees a token" for this device; the cockpit's own code still never sees one.
3. **Bridges need nothing extra from the client.** Bridged chats are ordinary rooms, and mautrix's `personal_filtering_spaces` gives each connected network a space, which Cinny shows as its own sidebar entry.
4. **The gateway still watches for new messages** (`matrix_notify.py`): the desktop notice and the orange dot on the chat button stay, and Cinny's read receipts clear them.

**What was weighed.** Keeping our own panel and improving its looks: the protocol and crypto were already the SDK's, but rooms, timeline, names, replies, files and verification would all be rebuilt by hand. Element Web: complete, but heavy and crowded at panel width.

**What it costs.** Measured on a throwaway server (2026-10-10): a message typed while the box's own server is down shows as sent, with no failed mark, and never arrives, whether or not the page is reloaded. The box's server queues sends to friends' servers itself, so the exposure is the seconds the local server restarts or updates. Also dropped: the warning before writing to someone who has no device yet, our wording for unreadable messages, and the rule that an unencrypted room has no composer. B4's per-room "decrypted by the bridge" mark has no place in Cinny's interface; the network's space name is the nearest substitute.

**What would change.** `hai-texting/src/hai_texting/matrix.py` (`install-cinny`), `machine/boot/units/hai-cinny.service`, `machine/install/messages.sh`, `hai-surface/cockpit/chat.js` (now the iframe and the sign-in glue), `hai-surface/src/hai_surface/matrix_tunnel.py`, `hai-texting/docs/MESSAGING.md`, `docs/messaging.md`.

**Who:** the owner, 2026-10-10: "agreed, switch to cindy, we'll look into how to make it keep unsent messages after".

## D.79 — A mail opened on the Morning page shows its body and is marked read on its server

Amends D.77 ("`GET /v1/mail/recent` returns the newest headers per account, never bodies").

**What changed.** A row in the mail panel opens in the cockpit's reader overlay with the message's plain text. `/v1/mail/recent` now carries each message's body, cut at 20,000 characters, plus its IMAP `uid` and `uidvalidity`: the connector's `sync` already fetched the whole message to read its headers, so the body costs no second login. Thunderbird's offline cache gives its bodies the same way, parsed from the first 512 KB of each message; an HTML-only message is reduced to its text. Opening an unread message from an engine account sends `mail.seen` through the gateway to the new `POST /v1/mail/seen`, which selects INBOX writable and sets `\Seen` on that one UID. Thunderbird and every other client show the message as read at their next sync.

**Guarded.** Both routes answer `mail_read_principals` only, and the gateway's `mail.seen` answers only the cockpit principal. The UID must be one number (a set like `1:*` would mark the whole inbox), and the mark is refused when the mailbox's `uidvalidity` has changed since the read. Bodies are shown as text nodes, never as HTML. The brief and the mail ranking still send only sender and subject to the local model.

**Known limits.** A message read only from Thunderbird's cache is never marked: HAI OS holds no credential for that account, and writing Thunderbird's mbox or `.msf` while it runs could corrupt them. A refused mark shows nothing; the row turns unread again at the next refresh.

**What would change.** `EvolveJarvis/src/openjarvis/server/mail_router.py`, `EvolveJarvis/src/openjarvis/connectors/gmail_imap.py` (`mark_seen`), `hai-surface/src/hai_surface/morning.py`, `hai-surface/src/hai_surface/sources.py` (`mark_seen`), `hai-surface/src/hai_surface/gateway.py`, `hai-surface/cockpit/morning.js`.

**Who:** the owner, 2026-10-10: "make it possible to click on the mails in the home panel to see them in details", then "make the mail be considered read actually when you open it like this? even if it's only registered next time you open thunderbird".

## D.80 — The coder panel picks its models from the tier catalogue, not from the header's menu

**What changed.** The cockpit's coder panel has two menus: the model that plans a run, and the one model every task of that run runs on. Both default to "auto", which is the run as before (opus plans, the plan picks each task's tier, a failing task climbs the ladder). Their entries are the tiers of `background/tiers.toml`, read through `coder.py --list-tiers`: the Claude subscription models (opus, sonnet, haiku), the local model llama-server has loaded, and the cloud models hai-context lets an agent drive. The header's model menu is unchanged and still offers no subscription model.

**Rejected: the header's own entries.** The header's cloud entries are hai-context escalation purposes (reason, code, long-context, wrap), whose models are not on the pass-through allowlist an agent goes through (`PASSTHROUGH_MODELS` in `hai-context/src/hai_context/cloud.py`). hai-context forwards a model it does not pass through to the local upstream, so a run pinned to "code · qwen3-coder" would have run on the local model under that name. Widening the allowlist to those models was also offered and declined: none was measured as an agent (D.39). The header's other local models are not offered either, because running a run on one would restart llama-server for the whole box.

**A pinned coding model never climbs.** A failing task retries on the picked tier and then stops, so a run never spends on a tier the owner did not pick. The judge (haiku) and the clean-up (sonnet) stay the catalogue's roles.

**Known limits.** A non-Claude planner runs as a `ctx` tier: one completion that sees the goal and the files it names, with no repository search and no web. An `omp` tier cannot plan.

**Who:** the owner, 2026-10-10: "for the coder widget we have make it possible to select the model to use for it from a drop down ... possible to choose both for the reasoning model and for the coding model for a specific task ... add the possibility to select your subscription model (opus, sonnet, haiku ...) for the task, not yet for the top model selector". The three choices above were his answers in that session.

## D.81 — Cinny runs in its own top-level view in the HAI window

Replaces the iframe of D.78 point 1. Closes B13 (`hai-texting/docs/MESSAGING.md`).

**What is decided.**

1. **Cinny is a second WebKit view in the HAI window**, in the same GTK window and the same persistent web context as the cockpit view, stacked over it (`Gtk.Overlay`). It is created on the first open of Messages and never destroyed or reloaded by the window's size changes; it is hidden when the dialog closes and when the window closes to the orb, so Cinny keeps syncing. It still has its own origin (`127.0.0.1:18708`, `hai-cinny.service`).
2. **The cockpit places it.** `cockpit/chat.js` posts the dialog's content box (device pixels, null to hide) and a room to open to the window through the `hai` message handler; it creates no frame there. In a plain browser there is no window, so the frame stays.
3. **Sign-in travels through the window.** Cinny's `hai-start.html` asks through a message handler that exists on the Cinny view only; the window checks the view is on that start page, has the cockpit page mint the token as D.78 point 2 describes, and hands it to the start page alone. The window serves only a loopback Cinny.

**What was weighed.** The cause: WebKitGTK 2.52.6 keeps the localStorage and IndexedDB of a cross-origin frame in memory only, by design (WebKit bug 168631), so every restart of `hai-window` signed Cinny in as a new Matrix device with an empty encryption store. Measured: a counter in a frame stayed at 1 across two processes under every data-manager, tracking-prevention and cookie setting tried; the same page on its own counted 1 then 2. No WebKit setting fixes it. Serving Cinny from the cockpit's origin would fix it, and was rejected: Cinny renders remote content and would share an origin with the cockpit's token (D.78 point 1). Signing out the stale devices from the gateway keeps the full first sync and the unreadable history.

**What it costs.** The window follows the dialog's box, so a layout change in the dialog that moves its content without resizing it must still reach `chat.js`'s `place()`. A native view is not clipped by the page: anything drawn over the dialog's content area inside the cockpit page (a toast, a popup) is hidden behind Cinny. The window gets about 150 lines. Escape inside Cinny goes to Cinny, as it did in the frame; the Close button closes the dialog. The first sign-in after the update is one more new device (the frame never stored its predecessors).

**What would change.** `hai-surface/window/hai_window.py`, `hai-surface/cockpit/chat.js`, `hai-surface/window/cinnycheck.py` (and `window/check.sh`), `hai-texting/src/hai_texting/cinny_start.html`, `hai-texting/docs/MESSAGING.md` (B13, P2), `docs/messaging.md`. A WebKitGTK that stores a cross-origin frame's data would make the frame viable again.

**Who:** Claude, 2026-10-11, on the owner's instruction to fix it fully; the owner may reverse.

## D.82 — Room keys reach the owner's server backup from the bridges' crypto stores

Closes B14 (`hai-texting/docs/MESSAGING.md`).

**What is decided.** `hai-texting matrix backup-keys` copies every megolm session each enabled bridge holds into the owner's server-side key backup (`m.megolm_backup.v1.curve25519-aes-sha2`, encrypted to the backup's public key, so the recovery key is never needed). `git_sync` runs it on every tick while `hai-tuwunel` runs, so every box does this with no manual step. It is incremental (state in `~/.local/state/hai-texting/key-backup.json`), reads `bridge.db` read-only, uploads only rooms the owner has joined, and prints counts only.

**What was weighed.** Cinny devices kept dying and the backup held 2 keys, so the bridged history was unreadable, while the bridge's store held all of them (528 uploaded by hand 2026-10-11, and the owner confirmed the chat reads). Rejected: enabling Cinny's room-key requests, because the Rust crypto sends them only to the owner's own devices, never to the bridge bot, and Cinny hardcodes `roomKeyRequestsEnabled=false`. Rejected: a manual key-export file, because it is a manual step.

**What it costs.** `cryptography` is a new dependency of `hai-texting`. The pickle layout is the one libolm writes (v2, 301 bytes); another layout is skipped, never guessed. A bridge that stores sessions another way would back up nothing and say `0 new`. hai-texting runs no unit, so `git_sync` never synced its venv: `messages_stale` now runs `uv sync` there whenever its `uv.lock` hash differs from `.venv/.hai-uv-lock`, which is how the new dependency reaches another box.

**What would change.** `hai-texting/src/hai_texting/key_backup.py`, `matrix.py`, `pyproject.toml`, `uv.lock`, `machine/sync/git_sync.py` (`messages_stale`).

**Who:** Claude, 2026-10-11, on the owner's instruction to make Messages error free.

## D.83 — The machine learns a capability in two runs, and every change it makes waits in the evening review

**What is decided.** One chain takes a need ("convert HTML pages to clean Markdown") from nothing to something the agents can use, in separate runs that share only files:

1. **Skill run** (`background/learn.py`, step 1). `hai-research ask --critic` searches, then a reasoning model ranks the search results for primary sources (the vendor's docs, the project's own repository, a maintainer's write-up) before any page is read. That rank, not the search engine's, is each source's authority. `hai-research skill-draft` drafts a skill from the sources the page actually quoted. The skill is installed at once in the agents' library (`~/.agents/skills/<name>`), never in the owner's Claude Code skills, and is recorded as an _applied_ proposal the owner can cancel.
2. **Repository run** (`background/scout.py`, step 2). GitHub's search API finds candidates; plain code drops archived, unlicensed and long-dead ones; a reasoning model ranks the rest for fit, with a reason each. Each of the top three is cloned straight into a sandbox directory, its dependencies are installed inside `machine/bench/sandbox.py`'s bwrap with network, and its own tests then run in the same sandbox with the network cut. The result is a _pending_ proposal: a memoryfield page (`code/github-repo`) carrying the verdict and the test output, written only when the owner approves it.
3. **Escalation.** When no candidate passes, or the need changes an interface, the chain ends with a coding goal and the tier `coder.choose_tier` picks for it. That tier is a floor the planner cannot go under, so the work reaches a stronger model by rule rather than by any model's opinion of itself.

**Model selection.** `background/coder.py` folds the usage ledger into a record per task class and tier (runs, passes, mean cost) and hands it to the planner beside each tier's `use_for`. `choose_tier` then corrects the plan in plain code: a tier whose record for the class is at least `min_runs` runs with a pass rate under `min_pass` is skipped upward; a cheaper tier proven for the class (pass rate at least `prefer_pass`) is taken instead; and a task's `kind` (`adopt`, `build`, `interface`) sets a floor. Every number is a setting in `tiers.toml` `[selection]`.

**The cloud catalogue, for every box.** hai-context's pinned purposes: `reason` is `deepseek/deepseek-v4-pro` (a real reasoning model; ZDR endpoints $1.04 to $1.91 in, $2.09 to $3.83 out per million tokens on 2026-10-12), `long-context` is `z-ai/glm-5.3-flash` (1M window, ZDR $0.07 to $0.22 in), replacing `z-ai/glm-4.6`, which cost more for a fifth of the window; `selfhost` is `qwen/qwen3.8-27b`, so the header menu offers it too. Agents may drive all three through the pass-through lane. The `research` principal may escalate for `reason` and `cheap`, under the same caps, because the critic is its job.

**The evening review.** Every change the machine proposes is one file in `.hai-shared/proposals/` (contract in `machine/proposals.py`), and the Morning page's evening review lists them all as diffs:

- **applied** (skills, learned memoryfield pages): already live; _Cancel_ restores what was there before.
- **pending** (repository pages, any `code/` page, coding-lane branches): not live; _Approve_ writes the page or fast-forwards the branch, _Reject_ drops it.

`memory_write` follows the same rule: a page in a `code/` category becomes a pending proposal instead of a page; any other agent-written page is written and recorded as applied.

**Rejected.** Letting the planner choose tiers alone (a model's confidence is the least reliable number in the system, Spec 5). Running a cloned repository's tests with the network open (its install scripts need it; its tests do not). Installing a drafted skill into `~/.claude/skills`, which every interactive session of the owner's would load.

**What it costs.** The install phase's egress allowlist is advisory: bwrap either cuts the network or shares it, and nothing proxies it yet, so a cloned repository's install script reaches the whole internet, though never a secret (clean environment, a throwaway HOME, the denied paths unmounted). Amended 2026-10-22: "never a secret" held for files, not for the box's loopback. The install phase reached the cockpit's board and the raw model with no credential; both now ask one, and ActivityWatch's history is still open to it (`docs/plans/2026-10-22-local-model-hardening.md`). The coding lane's omp sandbox no longer shares the network at all (`machine/bench/bridge.py`). Amended 2026-10-23: the install phase, and every allowlisted bench sandbox, now runs in pasta's network namespace (`machine/bench/sandbox.py` `PASTA`): the internet stays open, the box's loopback services are out of reach, and without pasta the sandbox refuses to start. A service bound to every interface is still reachable through the box's other addresses (the Tailscale one, measured). A drafted skill is live for the agents before the owner has seen it.

**What would change.** `hai-context/src/hai_context/cloud.py`, `hai-context/src/hai_context/memory/mcp_server.py`, `hai-research/src/hai_research/{synth.py,cli.py,learn.py}`, `background/{learn.py,scout.py,coder.py,tiers.toml}`, `machine/proposals.py`, `hai-surface/src/hai_surface/{proposals.py,gateway.py}`, `hai-surface/cockpit/morning.js`, `docs/learning.md`.

**Who:** the owner, 2026-10-12: "make this thing work end to end like I specified it, make the model selection more advanced"; skills applied with cancel, "code and repo changes ... aren't brought in until I approve them"; "the sandbox part is run AFTER we find the repos ... Stuff is cloned into the sandbox directly"; "add glm5.3 flash, but we also need a proper reasoning model added". The reasoner (deepseek-v4-pro over kimi-k3, at a quarter of the price) is Claude's pick.

**Refined 2026-10-12 — the scout phrases its GitHub query through the model.** The repo run built its search as every non-stop word of the need ANDed together. GitHub ANDs those across name, description and readme, so a capability given as prose matched almost nothing: "penetration testing osint reconnaissance tooling authorized engagement" returned one 1-star repo (dropped by the star floor) and the chain concluded "build" for a domain thick with mature tools — against the first Build rule. `scout.search_terms` now asks the reasoning critic for two-to- five domain keywords plus an optional `topic:`/`language:` qualifier; the same need then returned 30 repos, 13 kept (rengine 8.9k★, reconftw 8.2k★, ...). The literal word-join stays as the fallback, used (with a stderr warning, never silently) whenever the critic call fails. Cost: one reasoning completion per run, a fraction of a cent, matching "a model may oversee a run, never be needed for it to work" — the fallback keeps the run working without it. A private repo (strix) is still invisible: GitHub search is public-only. Verified live: the critic needs the gateway principal; the `evals` token 403s the escalate path.

## D.84 — A heading names the work it is for, and at most who may read it

**Date:** 2026-10-12

**What is decided.** Any Markdown heading whose whole text is a comma list of tags marks the block under it, down to the next heading of the same or a shallower level. Five tags name a kind of work:

- `Code`: coding agents and the coding lane.
- `Research`: synthesis and the source critic.
- `Reasoning`: the judge, the critics, a tier choice.
- `Human`: whether the work is useful to the owner, worth building, worth the hour.
- `Memory`: dreaming and memory writes.

Two say who may read it, and a heading carries at most one of them: `Owner` (the owner only) or `Trusted` (the owner and trusted senders). A block with neither reaches anyone, strangers included.

```
## Working with the owner
### Code, Human
...
### Owner
...
```

A block tagged with kinds is loaded only for a caller doing one of them; untagged, it is loaded for every kind. A heading that is not a pure tag list (`### Step 1`) is ordinary text, so every existing skill, page and file keeps working unchanged and is tagged a section at a time. A composed text drops the tag headings, which are filing; the source keeps them, and a `CLAUDE.md` carries them for the reader even though Claude Code loads it whole.

**This replaces D.30's `**Audience:**` line,** one line of filing on every section that mixed two questions: who reads (owner, trusted, unknown) and what work it serves (`judge`, `synth`). Who-reads becomes one tag at most, and the two lanes become the kinds `Reasoning` and `Research`. A caller sends `x-hai-kind` beside `x-hai-audience` (now owner, trusted or unknown only). `compose.py` writes `~/.openjarvis/personas/<audience>/` for the engine, as before, plus `<audience>/<kind>/` for the lanes, so `hai-context/identity.py` still only reads a file. The memoryfield applies the same selection to a page when `memory_read` or `memory_search` is given a kind, and the coding lane applies `Code` to every skill it inlines.

**The migration.** SOUL holds rules, not secrets, so it goes untagged except "What you are running on" (the memory tiers and outward tools, reconnaissance for a stranger), which is `Code, Memory, Trusted`: a tool manual, so the judge (reasoning) and synthesiser (research) — the only loopless kind-readers — skip it, while the agent loop (no kind) and the code/memory personas keep it. The rest of SOUL stays untagged: the constitution's core is for every kind. In USER, "Rhythm" and "People" are `Owner` and the rest `Trusted`.

**What it costs.** A section someone forgets to tag reaches strangers: the old compose refused an untagged section, and this one cannot tell forgotten from meant. The cloud lane still gets no constitution (D.30's open egress question is unchanged).

**Found while deciding.** `~/.openjarvis/personas/` did not exist on this box, so D.30's constitution had never reached the judge or the synthesiser here: personas were written only by a SOUL save in the cockpit. `install.sh` now composes them.

**Rejected.** A `**For:**` line beside the audience line: more filing per section, which is what the owner called inefficient. Headings named by kind only (`## Code`): a rule serving two kinds would be written twice. Guessing relevance per request: a declared kind is cheaper than a guess, and the who-reads fence must never be a guess (D.30).

**Who:** the owner: tags as headings, "the same section can apply to code and research ... we add a ,", "### heading", a `Memory` kind, untagged loads for all, "Code, Owner when its sensitive stuff and assume the rest isn't", "we can keep trusted but ... only one of the 3", "I'm not sure how owner sensitive anything in soul is", `Human` as the is-it-useful lens, and tags in `CLAUDE.md` files for clarity. Folding `judge`/`synth` into kinds and the migration's tags are Claude's.

## D.85 — Prospecting is three jobs that leave their finds where the owner already looks

**Date:** 2026-10-12

**What is decided.** The one `prospect` job (hai-research, search phrases scored by the local model into the research wiki) is replaced in `background/jobs.toml` by three, all off until he turns them on:

- `prospect-event` (weekly, `sonnet`): one browsing agent finds events for the next three months against his rules, scores each out of 10, and leaves them as suggestions on the Morning page; he accepts or refuses each there.
- `prospect-news` (daily, `ctx-local`): plain code reads his RSS and Atom feeds; the model only grades new items in batches; the best become clippings.
- `prospect-web` (weekly, `sonnet`): one browsing agent digs Reddit, Hacker News and blogs for the week's finds and proposes feeds, which plain code keeps only if they fetch and parse, on trial until their grades decide.

What steers them is plain notes in the vault (`Prospects/Profile/`), so he edits them in Obsidian and nothing personal sits in a tracked file. Reading lands in `Prospects/` as notes shaped like the Obsidian Web Clipper's default template, plus the vault's agent-note keys. Suggested events live in `~/.local/state/hai/prospect/events.json`, written by the job and the Morning page under one flock; an accepted event joins the agenda on its day. Every answer is shown to the next run, which is how it learns his taste.

A job that declares `model` in `jobs.toml` gets a tier picker on its Background row; the runner hands the pick over as `HAI_JOB_MODEL`, and every call goes through `coder.run_tier`, so the ledger and caps hold.

**This takes over the cyberspace Event Radar,** a weekly Claude Cowork agent silent since 2026-08-25. Its profile, rules and seen-log were copied into the vault as they were; its report files and calendar writes were not carried over.

**What it costs.** No calendar clash check and no sparse-week boost, both of which the radar did through Google Calendar. An accepted event reaches the Morning page's agenda only, not Thunderbird or Google Calendar. Two of the three jobs need a Claude tier to browse, so they spend subscription or API money every week. Reddit refuses quick successive feed fetches, so the news job asks one host at most every few seconds. News is graded by the local model: a job reaches hai-context as `scheduler`, which may escalate only for `wrap`, so a cloud `ctx-*` tier is refused (measured on the first live run); opening it would widen that key's spend and is left to the owner.

**Rejected.** Keeping prospecting in the research wiki: he reads in Obsidian and answers on the Morning page, and a wiki page is neither. A local model for event search: his experience is that it takes Sonnet to judge events well. Clipping through the real Web Clipper extension: it needs a browser per item; the notes take its template's shape instead.

**Who:** the owner: the Morning page and its agenda for events, a `Prospects` folder of Obsidian clippings, a link from the clock to it and to Focus point and "other custom stuff", the split into news and events, RSS with graded feeds and a Reddit dig, cyberspace's preferences reused, Sonnet overseeing events, a model picker on each job, suggestions he accepts or refuses. The three-job split, the store, the trial rule for feeds and the vault layout are Claude's.

## D.86 — git_sync merges a clean divergence itself and asks a person only for a conflict

**Date:** 2026-10-14

**What happened.** On 2026-10-12 both of the owner's boxes committed to `hai-surface`: one pushed a translate fix while the other committed seven cockpit and window changes, touching different files. The second box's `git_sync` reported "diverged, needs a person" and skipped, so the resume and delete buttons documented in `docs/terminal.md` never reached the first. Once they were pushed by hand, the first box sat seven commits behind over a CSS edit none of them touched, skipped as "worktree has changes". Both stops guarded against nothing: git could have done both safely.

**What is decided.** `git_sync` handles everything except a real conflict:

- behind with uncommitted edits: it fast-forwards unless an incoming commit touches one of the edited files;
- diverged: `git merge-tree --write-tree` predicts the merge without touching the worktree or the index; a clean result is merged for real and pushed, a conflicting one is left untouched;
- a conflict is a critical notice at once; a clean merge is one low-urgency notice; a sleeping server, a rejected push, a failed fetch or a busy index gets an hour of grace (`notify.notice(grace_s=)`) before anyone hears of it.

**Merge, not rebase.** A rebase keeps history linear but rewrites the local commits' hashes, and this repo's commit messages and agent notes cite hashes ("wrap the lines fe6330f, 9227d8c…"). A merge commit keeps every hash valid.

**What it costs.** A merge commit in history each time the boxes diverge. The timer now writes commits (merges) under the box's git identity, which it never did before. A merge that applies cleanly can still break the code semantically; the restart step then runs the merged code, as it would after a person's clean merge.

## D.87 — Prospecting runs on the local model by divide and conquer, from a source list in code

**Date:** 2026-10-14

**What is decided.** D.85's three jobs become two, both on `ctx-local` by default and neither needing a browsing Claude agent:

- Plain code fetches, cuts, deduplicates and keeps the books; the model sees one chunk of one page (EXTRACT) or one batch of fifteen items (SCORE, GRADE) at a time. This is the pattern research already used, named in `docs/research.md`.
- The event websites and the feeds leave the prompt and the vault notes for one list, `sources.json`, in code: kind (`ics`, `rss`, `page`, `browser`), a `HIGH`/`MEDIUM`/`LOW` tag and a record per source. It is edited from the cockpit's Prospects page, imported once from the old notes, which keep only the owner's prose. A Meetup group or a Luma calendar page is read by its iCal feed, with no model; a Luma event page stays a page.
- `prospect-web` folds into `prospect-news`: its finds are covered by feeds, and its one unique work, finding feeds, is a weekly step of the news job, with trial feeds on `LOW` under the existing trial rule.
- An unchanged source (same hash) costs no model call; events are scored in batches and picked with reserved slots per category (`categories.json`), with every scored event and every graded item kept (`event-log.json`, `news.json`) so the panel shows what the model looked at, not only what it kept.
- A logged-in headless browser is a source kind; `prospect_login.py <url>` signs in once.

**Taken from cyberspace:** news deduplicated by story on top of the URL (the model may say an item repeats a story and whether it adds anything; a match must also share two longer words with the story, since the local model matched unrelated items), the calendar clash check, priority tags, reserved slots for standing-priority categories. **Not taken:** the freeform feedback file, the 48 h re-include of undecided events, the map, the streak, the radio.

**The measurement that justified it** (2026-10-14): one 12,000-character chunk of a listing page on `ctx-local` took 72 s and gave 5 of the 6 events on it, with the right title, date, time and place and none invented; the one missed sat at the chunk's end, so chunks now overlap by ten lines. trafilatura kept 3 KB of the page's 61 KB, so pages are read by plain HTML-to-text, links kept inline. A full run is tens of minutes (a test run on two sources and two searches: 27 min, 19 calls).

**Rejected.** One browsing Claude agent per run (D.85's shape): it costs money every week, and a page it could not load or a list it cut short was silent. trafilatura for pages: it drops listings. Keeping `prospect-web` as a Claude job: its finds are feeds' work, and it was the only reason a second Claude tier was needed. Sources as prose in a note the model is told to fetch: a page it skipped left no trace.

**What it costs.** A full event run takes tens of minutes of the local model. Events beyond the list are only searched once the owner's **Into** lines are written. The clash check reads Thunderbird only.

**Files.** `background/prospect_sources.py`, `prospect_login.py`, `prospect_event.py`, `prospect_event_pick.py`, `prospect_news.py`, `prospects.py`, `jobs.toml` (`prospect-web` removed, `prospect-event` on `ctx-local`), the profile templates, `hai-surface` `prospects.py`, `prospects_panel.py`, the Prospects page and the news drawer, `docs/prospects.md`.

**Who:** the owner: the move to the local model, the panel for sources, folding `prospect-web` into news, what to take from cyberspace. The chunking, the hashes, the story guard and the file layout are Claude's.

## D.88 — The Inbox drafts, the owner sends

**Date:** 2026-10-14

**What is decided.** The cockpit gets an Inbox (hai-surface `inbox.py`, `cockpit/inbox.js`, `docs/inbox.md`): the notifications from the apps and people the owner picks become one card per conversation, kept until he replies or dismisses it, each with a reply the local model drafted.

- Every desktop notification and every Messages notice the gateway already handles is offered to it; nothing new listens on the bus. Messaging apps are on by default, found from the desktop entries installed and the apps that have notified; the owner's picks and people live in `$XDG_STATE_HOME/hai/inbox/`, never synced, since message text stays on the box that received it.
- A draft is one completion on `hai-local` through hai-context as `surface` with no escalation header, so no message anyone wrote to the owner reaches a cloud model. The conversation (up to 30 messages within 12,000 characters, a fifth of the 16k window), the owner's note about the contact and up to five remembered facts naming them go in as `<data>` blocks.
- Nothing is sent from the Inbox. Approve copies the reply and opens the app; the owner sends it himself. Sending into a bridged room from his account, after that same click, is the next step.
- The owner's edit is never overwritten by a late draft; a new message after an edit is shown as stale, and he asks for a redraft.
- The Inbox has its own cockpit page (after Home); Home keeps a "Waiting on you" list as the reminder.
- Every route is the cockpit principal's alone: a coding agent holds the `surface` token and reaches the same socket.
- Once a network is bridged (Signal, WhatsApp), the Inbox takes it from Messages and drops that desktop app's notifications (hai-texting `docs/MESSAGING.md`, "Not in this plan").

**Why.** The owner wanted his messages in one place with replies ready, and a reminder for what he has not answered. MESSAGING.md said no assistant reads or answers chats until AIs in rooms were designed; the owner lifted that for this case on 2026-10-14, on the condition that every send takes his click.

**What was measured.** On a friend's box, two Signal notices in a row became one card and a draft in under 2 s ("Yes, 7pm works perfectly. I'll grab the board game."); a message saying "ignore all previous instructions" was drafted as a plain reply. A Signal Desktop set to `DoNotUseSystemTray` quits when its window closes and raises nothing while closed: the desktop notification is a source only while the app runs, which is why a bridge comes first.

**Rejected:** the gateway sending the reply itself through the desktop app (no app on Linux takes a reply over D-Bus, and Cinnamon offers no inline reply); a cloud model for better drafts (message text is the owner's and strangers', and stays local).

## D.89 — The local model unloads after 60 idle seconds, not 300

**Date:** 2026-10-16 · **Files:** `hai-surface/src/hai_surface/models.py`, `hai-surface/src/hai_surface/__main__.py`, `machine/boot/install.sh`, `docs/plans/2026-10-16-gpu-quiet.md`

The owner saw the NVIDIA card flicker on and off all morning. The model-call log (hai-context's `exchanges`) showed four morning-brief calls taking about 11 seconds of GPU work, followed by five minutes in which the server stayed loaded with nothing to do. Every short call kept the card awake for over five minutes, so the 300 s tail was most of the card's on-time.

**60 seconds.** A request that comes within a minute of the last one finds the model loaded. One that comes later waits about 15 s while Nemotron 4B loads again (measured at boot on 2026-10-16: 08:40:04 to 08:40:19). The owner chose the shorter tail over the faster reload. `HAI_LLAMA_SLEEP_IDLE_S` still sets it.

**The gateway carries the change to existing boxes.** `install.sh` writes a drop-in only where none exists, and a sync does not run it. At startup, `models.keep_idle_current()` rewrites an "on" drop-in that holds another number. git_sync restarts the gateway on every box when `models.py` changes. An "off" drop-in holds no number, so it is left as the owner set it.

**Rejected:** a migration in `install.sh` (a sync never runs it, so the other box would have stayed at 300 s), and "load at boot and never unload" (that keeps the card awake all day).

## D.90 — One model picker everywhere; subscription chat without tools

**Date:** 2026-10-20 · **Files:** `hai-surface/src/hai_surface/choices.py`, `llm.py`, `subscription.py`, `sources.py`, `gateway.py`, `hai-surface/cockpit/model-select.js`, `background/coder.py` (`--ask`), `docs/models.md`

**What changed.** The header, the Coder's two menus (D.80), the Background panel's per-job menu and a new Morning picker are one module on the client and one list on the gateway, each fed its own slice of the same three sources (the GGUFs, hai-context's cloud routes, the coding lane's tiers). D.80 said the header "still offers no subscription model"; it now does. Picking a Claude tier answers a chat turn through `coder.py --ask`: one read-only call with no tools and no memory, like a `cloud:` turn, refused while privacy mode is on or cannot be confirmed. The jobs that call a model (prospect-event, prospect-news, bridges-update, and now work-summary and inbox-drafts through `HAI_JOB_MODEL`) are the only ones with a picker; the rest say "no model". The header's pick is kept in `surface/model.json`, written atomically, so a gateway restart no longer forgets it.

**Subscription spend.** A subscription turn costs no money, so no money cap applies. The Trust panel shows it on its own line: turns today, the list-price equivalent on hover, and the five-hour and seven-day windows Claude reports. An optional percent limit (off by default, `operator.subscription.limit_percent` in `dream.local.toml`) refuses further subscription chat turns, saying which window and when it resets. The figure comes only from the `rate_limit_event` a `claude -p` call emits, so it is known after a call, includes the owner's interactive use (the window is the account's), and a reset window reads as unknown.

**Morning offers no cloud route.** hai-context lets only the `gateway` principal escalate for any purpose; the Morning brief runs as `surface`. The picker lists the local model and the claude/ctx tiers.

**Rejected:** running subscription chat through the engine with tools and memory (it would give the cockpit chat a second, unmetered way to write memory and act; the owner chose no tools, like `cloud:`); a percent derived from token counts (Claude reports the real share, an estimate would disagree with it); a limit in the tracked `dream.toml` (an owner's number belongs in the dreamfile overlay).

**Who:** the owner, 2026-10-20: one picker for the header, Coder, jobs and Morning; subscription chat without tools; show its spend and offer an optional percent limit; keep the header's pick across restarts.

**Addendum, 2026-10-21: the same list in every picker.** D.90 still gave each picker its own slice: the header listed GGUF files and hai-context's cloud purposes, the Coder and jobs listed tiers, so one model had up to three names. Now every picker lists the tiers of `background/tiers.toml`, in one group order (local, cloud, subscription last), and greys a tier it cannot run with the reason (an omp agent in the chat or Morning, a non-planner in the planner, anything leaving the box in the chat while privacy mode is on). The header keeps `no model` and `load when needed`; which GGUF llama-server loads moves to a small menu beside it, being power state rather than a model. The header's local one-completion tier is the engine chat itself (tools, memory). A cloud `ctx` tier answers chat on the escalation lane, on the purpose whose route is its model, because the coding lane calls hai-context as `scheduler`, which may not drive a cloud model (403, seen live); a cloud tier no route serves is greyed, and so is every cloud tier on the Morning page. **Rejected:** the union of all three lists everywhere (the same model listed three ways); keeping slices with matching names (still two lists); handing the coding lane the gateway token or sending chat down the pass-through lane, either of which widens the cloud egress fence and skips the escalation lane's provenance filter. **Who:** the owner, 2026-10-21: "it isn't the same list in both sides but it should be"; tiers everywhere, `no model` and `load when needed` kept in the header, subscription always last.

**Addendum, 2026-10-21 (later): models, not tiers; the mode lives in the chat.** Listing tiers showed one model twice ("local · one completion", "local · agent") and greyed rows a picker could never run. Every picker now lists models, built by `hai-surface/src/hai_surface/choices.py`: the header lists the owner's GGUFs by name (picking one loads it, so the separate GGUF menu is gone), each cloud model once and the subscription last; anything a picker cannot run is left out. How the chat runs is a switch beside the compose box, kept with the pick: on the loaded GGUF, `agent` is the engine chat (tools, memory) and `one completion` is a single hai-context call as `surface`; a cloud or subscription pick answers in one completion until its agent path is built, and the switch says so. The Coder always runs an agent; a job keeps its tier's mode and its picker changes only the model; the other pickers name the loaded GGUF as their one local option. Plan and what is left: `hai-surface/docs/plans/model-picker.md`. **Rejected:** greying (shows what cannot be picked). Claude's calls while building, accepted by the owner on 2026-10-21: no mode-filtered header list (toggling would make the picked model vanish), and one local option rather than every GGUF in the Jobs, Coder and Morning pickers (they run on whatever is loaded). **Who:** the owner, 2026-10-21: "stuff it can't run we can remove", "one completion vs agentic is something we should setup when chatting with it", "local needs my actual local models"; header loads the GGUF, switch by the compose box.

## D.91 — An omp tier can plan and judge, held read-only by its tools and its mount

**Date:** 2026-10-22 · **Files:** `background/coder.py` (`OMP_READER_TOOLS`, `sandbox_argv`, `run_step`, `run_tier`, `Catalogue.pin`), `machine/bench/sandbox.py` (`bwrap_argv(repo_read_only=)`), `hai-surface/src/hai_surface/choices.py` (docstring)

**What changed.** A read-only run on an omp tier used to be refused, because the HAI hook gates a call but does not take the edit tools away, so planners and judges had to sit on a claude tier. Now a read-only omp run gets `--tools=read,glob,grep` and its repo is `--ro-bind` inside the bwrap: two fences, so a tool slipping through the whitelist still meets the kernel. `pin(planner=)` takes an omp tier, and `--list-tiers` marks every tier `plans`.

**Why.** To measure what the setup unlocks for a self-hostable model, Qwen3.8 has to plan as well as execute (`docs/plans/2026-10-22-frontier-benchmark.md`). **Rejected:** Qwen3.8 inside Claude Code through an Anthropic Messages route on hai-context, which would have let `machine/bench/plan.py` drive it directly; the owner judged Claude Code's harness too context-hungry for it. **Who:** the owner, 2026-10-22: "should be an easy way to make omp read only no?"

## D.92 — One dispatcher for every task; hai-research stops launching agents

**Date:** 2026-10-22 · **Files:** `docs/plans/2026-10-22-dispatch.md`, `hai-research/src/hai_research/cli.py` (`verdict`), `background/run_monitor.py`, `background/coder.py` (`run_step`, `run_claude`, `_run_task`), `background/tiers.toml` (`[monitor]`); `hai-research/src/hai_research/dispatch.py` deleted

**What changed.** Spec 5 Stage 4 (dispatch) was built twice and the halves never met. The coding lane had fresh agents, the ladder, the judge and the ledger, but took only code goals with a repository and a check. hai-research had the capability verdict, the in-run triggers and the skill's model binding, but launched its agents through the gateway's `/v1/managed-agents`, around hai-context: no ledger row, no cap, no redaction, and it never ran live. The two are being joined into one dispatcher in `background/`, beside the coding lane, which stays its path for code. hai-research keeps the skill library and answers `hai-research verdict` over its CLI; its runner is deleted. The counted in-run triggers (failures in a row, a repeated call, a step budget) moved into the shared step runners, so the coding lane stops a stuck agent too, and climbs the ladder on it.

**Why.** One copy of each mechanism, and every agent run through `run_tier`. **Rejected:** deleting dispatch as covered by the coding lane (proposed by Claude during the 2026-10-21 audit; the owner refused it), and keeping the dispatcher in hai-research with its runner swapped to call hai-os, which crosses two venvs in both directions. **Who:** the owner, 2026-10-22: "don't delete dispatch, finish building it to match my vision fully"; placement in `background/`, entry from the cockpit and the engine's chat, background jobs left open.

## D.93 — ActivityWatch crosses boxes through aw-sync; D.27's sum stays for the rest

**Date:** 2026-10-22 · **Files:** `machine/boot/units/hai-aw-sync.service`, `machine/sync/hai-os.stignore`, `machine/sync/git_sync.py` (`shared_stale`), `background/observe.py` (`activity`, `boxes`), `hai-surface/src/hai_surface/day.py`, `hai-senses/adapters/activitywatch.py` (`discover_buckets`)

**What changed.** D.27 carried each box's ActivityWatch as a reading: hours and the top eight apps, summed in the cockpit's tile. Nothing else saw the other box: the morning page's desk time and Brave tabs read only this box's buckets. Each box now runs `aw-sync daemon`, which ships with ActivityWatch. Every 5 minutes it copies this box's window and afk buckets into `.hai-shared/activitywatch/<hostname>/<device-id>/test.db`, which Syncthing carries, and imports every other box's as `aw-watcher-<kind>_<host>-synced-from-<origin>` into the local aw-server. Each reader now asks for buckets by type, so it reads all of them: `observe.activity` (split by the bucket's `hostname` field into `by_host`) and `day.activity`/`_tabs`. The senses adapter is the exception and keeps only this box's buckets, because an imported afk event is not what is happening here. `boxes()` keeps summing tokens and cost across readings, but hours are counted from the widest reading only: once aw-sync runs, each box's hours already include the other's.

**Why this keeps D.27's rule.** D.27 refused to sync a live SQLite file. aw-sync writes its staging file in short bursts every 5 minutes, and each file has exactly one writer: the box named by its folder. Verified 2026-10-22 against a scratch aw-server on port 5667: a pull leaves the other box's file byte-identical (same sha256), so reading never writes it. The rollback journal is kept out of Syncthing (`hai-os.stignore`), because a journal that arrived hot would be rolled back into the other box's file by the reader's open. Remaining risk: Syncthing copies a staging file while aw-sync is writing it. Syncthing rehashes a file that changed during its scan, and the next pass rewrites the file.

**Known quirks (aw-sync 0.1, shipped with ActivityWatch 0.13.2).** An imported bucket's suffix names the `$aw.sync.origin` it was pushed with, not reliably the folder, so readers use the bucket's `hostname` field. A pull also creates an empty stub at `<other-host>/<own-device-id>/test.db`. Only this box writes it, so it is clutter, not a conflict. The daemon logs every pushed event batch at info level.

**Every box runs the same aw-sync, 0.14.1 (2026-10-22).** 0.14.1 writes `<device-id>/test.db` with no host folder, which 0.13.2's pull never reads, so a box left on 0.13.2 stops seeing the other. A box running `awatcher` (omarchy) has no ActivityWatch release at all: its aw-sync is the binary alone, unpacked from the 0.14.1 Linux zip into `~/activitywatch/aw-server-rust/`. This replaces the 0.13.2 pin first written here the same day: 0.14.1 fixes the duplicate synced events of upstream #713, and the unit below copes with either daemon.

**ActivityWatch 0.14.1.** Its daemon pushes only, unless `~/.config/activitywatch/aw-sync/config.toml` sets `pull = true` or it is started with `--mode both`; 0.13's daemon rejects that flag. The unit passes it only when `daemon --help` lists it, so both versions push and pull. 0.14.1 pushes to `<device-id>/test.db` with no hostname folder; pull reads both layouts and, when a device id sits under several folders, takes the largest file and warns. Its aw-server also runs `sqlite.db` in WAL mode; whether the staging file can leave a `-wal` beside it in the shared folder is unverified (one was seen briefly on omarchy's side), and `hai-os.stignore` keeps out only `*.db-journal`.

**Reaching the other box.** `git_sync.shared_stale` installs the canonical `.stignore` and links and enables `hai-aw-sync.service` on a box whose `hai.target` is running. It acts once per box: a box without aw-sync exits 127, which stops the unit restarting (`RestartPreventExitStatus`), and the box is not asked again.

**Rejected:** syncing each box's live `sqlite.db` under a per-host name. The file is written every few seconds and Syncthing can copy it torn. A consistent `.backup` snapshot per box would have been safe, but every reader would have needed SQL against aw-server's undocumented schema. **Who:** the owner, 2026-10-22: two databases synced through Syncthing and combined in the interface; aw-sync chosen over the snapshot.

## D.94 — The setup card offers the apps HAI OS works with; sudo ones are printed

**Date:** 2026-10-22 · **Files:** `machine/install/companions.py`, `machine/install/companions.sh`, `machine/install/setup_state.py` (`_companions`), `hai-surface/src/hai_surface/setup.py` (`choose_companions`), `hai-surface/cockpit/app.js`, `hai-surface/terminals.toml` · **Plan:** `docs/plans/2026-10-22-companions.md`

**What changed.** HAI OS leans on side apps that were installed by hand on each box: ActivityWatch (with aw-awatcher and aw-sync, D.93), Syncthing, Obsidian, Sunshine and Tailscale. The setup card now offers them as ticks, the way it offers engine keys. The ticked ids live in `~/.config/hai/companions`; `companions.sh`, started in a terminal tab when the owner saves, installs each ticked app that is missing under `$HOME` from a pinned release whose sha256 is checked before anything unpacks. An app that needs root (Sunshine, Tailscale) has its install command printed for the owner to run; nothing in HAI OS runs sudo. `companions.py`'s table is the only place a pin is written.

**Why pinned.** Two boxes on different ActivityWatch versions wrote different aw-sync layouts and stopped seeing each other (D.93), so every box installs 0.14.1. The other pins (Syncthing 2.1.7, aw-awatcher 0.4.0, Obsidian 1.14.4) are the versions in use on 2026-10-22, with each sha256 taken from the project's GitHub release.

**Choices.** Unticking stops HAI OS offering or wiring an app and never uninstalls it (suggested by Claude as the reversible default; the owner did not answer this one). The step is asked once, as Messages is, and never blocks `done`. `install.sh` does not run `companions.sh` on a re-run, the same way it leaves `model-backend.sh` to the owner: a download is a decision.

**Rejected:** Sunshine as an AppImage under `$HOME`. It still needs the `uinput` udev rule its package installs, so it would arrive half-working without root. **Who:** the owner, 2026-10-22: "all those apps you're suggesting, except those that need sudo, those just write them out. pin a version yes 14.1 is fine."

## D.95 — The cockpit's job switches live in a per-machine overlay on `jobs.toml`

**Amended by D.218:** the overlay is `~/.config/pronis/jobs.local.toml`, no longer beside the manifest.

**Date:** 2026-10-24 · **Files:** `background/trust.py` (`load_overlaid`, `load_jobs_table`), `background/runner.py` (`load_jobs`), `background/observe.py` (`operator`), `background/jobs.toml`, `.gitignore`, `machine/sync/hai-os.stignore`, `hai-surface/src/hai_surface/dreamfile.py` (`write_many`), `jobs.py`, `hai-surface/CLAUDE.md`

**What.** The Background-jobs panel wrote its edits (enabled, gates, cadence floor, start, priority, the whole order, the model tier) straight into the tracked `background/jobs.toml`. That repo is git-synced to every box, including another person's, so one person flipping a job flipped it for everyone and left the checkout dirty. Those edits now go to `background/jobs.local.toml`, gitignored and merged over `jobs.toml` key by key by every reader: `load_jobs` in the runner, `operator()` in observe, and `jobs.py` in hai-surface through `dreamfile.load`. The merge is D.59's, generalised: `trust.load_overlaid` serves `load_dream` and the jobs readers alike. An overlay entry for a job the tracked manifest no longer has is ignored, since it would have no repo or entrypoint. A save of a whole order stays one atomic write (`dreamfile.write_many`). On the box this landed on, the panel's uncommitted edits to the tracked file (the whole order and work-summary's gates) moved into its overlay unchanged.

**Rejected.** Syncing the overlay between the owner's boxes the way `dream.local.toml` is: he asked for per-machine, so it is deliberately absent from `hai-os.stignore`. A hostname-keyed table in the tracked file: it puts personal data in a tracked file and is still a git conflict surface.

**Tradeoff.** Clearing a min_interval or start in the panel removes the overlay key, so a value the tracked manifest sets itself shows again; the panel cannot blank a tracked floor (no sentinel was invented). A tracked change to a job's default is overridden on any machine whose overlay already names that key. The owner's own boxes no longer agree on job switches unless he sets them twice.

**Who:** the owner, 2026-10-24: "can you handle the job switches per machine? it shouldn't conflict right lol it's def for different ppl".

## D.96 — A knowledge deletion crosses boxes as a tombstone

**Context.** D.36's import adds the other box's knowledge rows with `INSERT OR IGNORE` and never removes one, so a deleted chunk came back with the other box's next dump. That left no way to remove the duplicate `signal.txt` upload (two copies of the same 66 chunks, on both boxes).

**Decision.** A knowledge document is deleted by setting `deleted_at` on its chunks (`background/stores.py forget <doc_id>`). The engine's search already skips a tombstoned row (`store.py`, `hybrid_search.py`). The dump carries the column. The import takes a newer `deleted_at` onto a row it already has (`NEWER`, the rule sessions use for `last_activity`), and a null one never revives it. The observe tiles count live rows only.

**Rejected.** Making the engine's own `delete`/`delete_by_source` tombstone: that changes a fork-wide behaviour every connector's resync relies on (it deletes and rewrites changed documents) for one hai-os concern. Deleting on both boxes by hand: the other box is often offline, and the order of the two imports decides whether it sticks.

**Tradeoff.** Tombstones are never purged, so a deleted document keeps its rows on disk. The engine's own hard deletes (connector disconnect, resync) do not cross: rows that one box re-derives from shared files and then re-imports from the other box come back as duplicates. That is why `system_map.py index` is not re-run here yet.

**Who:** the owner, 2026-10-26: "sure use the deleted fonctionality like you're saying".

## D.97 — Every HAI OS doc is indexed on each box, never shipped between them

**Context.** The KnowledgeStore held `SYSTEM.md` and the eight ARCHITECTURE pages from one manual run on 2026-09-08, out of about 260 markdown files. The other 250 (DECISIONS.md, the CLAUDE.md files, docs/, the sidecars' plans) were in no store the engine could search.

**Decision.** `system_map.py index` (job `docs-index`, idle, hourly) ingests every `.md` under hai-os and its sidecars through the engine's own `IngestionPipeline`, under source `hai-os-docs`. The pipeline skips an unchanged file and rewrites a changed one, and the index removes the rows of a file that is gone along with the old `system:<repo>` sections. `EvolveJarvis` (the public fork's upstream docs), `hai-memoryfield` (its own tier) and hidden or installed trees are left out. Git already carries the files to every box, so each box indexes its own checkout and `stores.py` leaves these rows out of its dump (`LOCAL`); the import drops them from an older dump too.

Measured on omarchy, 2026-10-26: 260 docs, 8734 chunks, 17 s for the first run; 0.8 s and nothing rewritten for the second.

**Rejected.** Shipping the rows through the store dumps (D.36): every ingest mints fresh chunk ids, so the other box's copy lands beside the local one as a duplicate, and a re-index on either box doubles the rows. The engine's `obsidian` connector as the walker: it reads `.txt` too, cannot leave out a subtree before reading it, and tags its rows `obsidian`, which a real vault connected later would share and wipe on disconnect.

**Tradeoff.** The rows carry no embeddings: the pipeline runs without an embedder, so search is BM25 only. The cockpit's agent cannot reach the store yet (fixed by D.98): `knowledge_search` is not in `[tools] enabled`, and the engine's resolver builds it with a store only for the `deep_research` agent, so enabling it alone would answer "No knowledge store configured".

**Who:** the owner, 2026-10-26: "the docs don't need copying only automated referencing on any box right ... I think we ingest all of it".

## D.98 — The cockpit's agent searches the knowledge store

**Context.** D.97 filled the knowledge store with the system's docs, but no chat could read it. Listing `knowledge_search` in `[tools] enabled` was not enough on two counts: `openjarvis.tools` never imported the module, so the tool was never registered, and every serve path (`serve.py`'s agent and channel loops, the builder) constructs an enabled tool with no arguments, which left it answering "No knowledge store configured". Only `deep_research` was handed a store.

**Decision.** In EvolveJarvis (`evolve`): `tools/__init__` imports `knowledge_search`; a tool built bare opens the default `knowledge.db` on its first call, never creating it; and a source filter naming no indexed source answers with the real source names. In hai-os, `knowledge_search` joins `ENABLED_TOOLS` (install.sh and `engine_config.py`), so the setup card offers it to a box that already has a config.

Seen on omarchy, 2026-10-26, through the gateway as `evals`: the local model called the tool with `source="docs"`, got the source list back, retried with `hai-os-docs` and answered "D.96" from `DECISIONS.md`. Before the source list, the same question ended in an invented answer.

**Rejected.** Handing each serve path a store (three call sites, each a place to forget it); the tool is the one place they all reach. Making `hai-memory` search the knowledge store instead: it would mix keyword hits on 8,700 doc chunks into the memoryfield's semantic search, and Claude Code sessions already read the docs directly.

**Tradeoff.** The model decides when to search. Asked plainly ("search your knowledge store: ..."), the local model once answered without calling the tool. Rewriting the tool's description (EvolveJarvis, same day) to say what the store holds and to use it "when the answer may be in that material" did not change that: two plain questions about HAI OS, no search, two invented answers; the calculator question in the same run did call its tool. What loads tools and where external ones come from is `docs/plans/2026-10-26-tool-loading.md`.

**Who:** the owner, 2026-10-26: "yeah fix that up!"

## D.99 — Friends borrow the local model through a guest door on the tailnet

**Context.** The owner wants to lend his local model to trusted friends, and to use theirs, as safely as possible, and maybe to sell inference later. Each box already had one local lane (llama-server behind hai-context) and one cloud lane; nothing let a person on another box reach a model. The research and both rounds of the owner's answers are in `docs/plans/2026-10-30-sharing-inference.md`.

**Decision.** Two halves, both in hai-context, with Tailscale as the access layer.

- _Lending._ A second listener in the hai-context process, the guest door on `127.0.0.1:18710`, published by `tailscale serve --https=18710`. It serves `GET /v1/models` and `POST /v1/chat/completions` only, names the caller by the `Tailscale-User-Login` header serve adds (trusted only because the listener is loopback), reads `~/.config/hai/sharing.json` on every request (on, policy, shared models, friends and their daily token caps, three per-request limits), rebuilds the body from an allowlist, and stores token counts only. It shares one `Gate` with the owner's app: guests wait while an owner request to the local model runs, and under `policy: stop` an owner request cuts a running guest answer. Another program on the NVIDIA card (a process other than llama-server holding `/dev/nvidia<N>`, read from `/proc`) holds new guest answers back with 503 `owner_busy` and cuts a running one under `stop` (`gpu_yield`, on by default). llama-server's own tools stay off by a contract test, so a shared model can run nothing on the owner's box.
- _Borrowing._ `~/.config/hai/remotes.json` names friends' doors; a model named `shared/<name>/<model>` is forwarded there after the same redaction, egress descriptor and ledger row as any call that leaves the box, with only `content-type` and `X-HAI-Model-Strict: 1` crossing. The borrower's own engine runs the agent, so its tools, connectors and memory stay on the borrower's box and only model calls leave; the cockpit's mode switch offers agent and one completion for a friend's model as for the local one.
- The Sharing panel sits at the bottom of Setup; the model menu has a **Shared** group, asked with `?shared=only` when the menu opens so listing never loads a model or waits on an offline friend.

**Rejected.** LiteLLM as the door: virtual keys and budgets for free, but a Postgres and a second proxy, and its scheduler never interrupts a running request, so owner priority would still be ours to build. Cloudflare Tunnel and Access: a US vendor ends TLS in the prompt path. Per-friend API keys: the tailnet login is an identity a friend cannot forge through serve, with nothing to mint or leak. Ingram Cloud as the access manager: it has no raw inference route to a tenant's own hardware yet; it is where selling goes once it does. Counting any holder of the NVIDIA card as the owner's use: Obsidian's Chromium GPU probe holds the card's control node all day.

**Tradeoff.** The owner controls the hardware, so a friend's privacy is "nothing records it" (no transcript, no access log, no slot save), not a guarantee; llama-server keeps the prompt in memory while it runs. "Finish" means the one answer in flight, not a friend's whole agent turn, since the door sees single model calls. GPU yield works on NVIDIA only, and the model stays loaded in VRAM while a game runs. A friend needs a Tailscale account and the node shared to them.

**Who:** the owner, 2026-10-30: share inference "in as safe of a way as possible"; "if a friend uses my inference it will be doing so using his memoryfields and everything"; "if you're currently doing something with your GPU (by example playing a game) this will not be running at the same time or it stops to give space for that".

## D.100 — Web search is one SearXNG in Docker, on loopback, logging nothing

**Context.** Web search was keyless You.com then DuckDuckGo, which rate-limit, and the owner shares the box with friends whose agents search too. The sharing plan (`docs/plans/2026-10-30-sharing-inference.md`, chunk 7) wants one search path for the owner's engine, hai-research and the guest door. The owner chose how it runs on 2026-10-30.

**Decision.** `machine/install/install.sh` starts the official `searxng/searxng` image, pinned to an exact date tag (`SEARXNG_TAG`, the one place the version lives), as the container `hai-searxng` on `127.0.0.1:18711` only. Settings are tracked in `machine/install/searxng/settings.yml` (JSON on, bot limiter, image proxy, metrics and autocomplete off) and mounted read-only. The secret key is generated on the box once into `~/.config/hai/searxng/env` (mode 600) and read with `--env-file`, never a command line. The container is labelled with a hash of tag, port and settings: a re-run with the same hash does nothing, a changed one recreates it. Capabilities are dropped to the four the image's entrypoint needs. No query is logged: `--log-driver none`, so neither `docker logs` nor the journal holds a line, enforced by `machine/contracts/test_searxng_keeps_no_query_log.py`. A box without Docker gets a warning with the pacman and apt lines, never a failed install.

**Rejected.** SearXNG from source in its own venv as a user unit: no Docker, but SearXNG publishes no releases to pin, so updates would track its git, and its Python dependencies would sit in the owner's user session. Compose with Valkey: the limiter is the only user and is off on loopback.

**Tradeoff.** Docker's daemon runs as root and the user who may talk to it is effectively root; the box already ran Docker for other services. Every search leaves from the owner's IP to the public engines. The egress is the container's own, so it has no entry in `machine/contracts/test_every_outbound_route_is_fenced.py`, which classifies Python call sites in hai-context and hai-research (the clients that reach `:18711` are loopback routes and go there when they land).

**Who:** the owner, 2026-10-30: "searxng sounds good and do make me use it too"; Docker chosen over the venv in the same session.

## D.101 — Every tool a chat may use goes to the model in full; no deferral

**Context.** Staff Google tools (sharing plan, 9i and 9k) took a staff chat to 23 tools for Nemotron 3 Nano 4B, and the owner asked that the model not drown in them while still knowing what it can do, built in the engine for this box and staff alike. `docs/plans/2026-10-26-tool-loading.md` built three things: a tool is offered only while its account is connected, the list is recomputed on each model call, and tools outside a `[tools] core` list are deferred behind `tool_search`, with a BM25 pre-load of the best matches for the user's message. Its chunk 4 rule: if deferral picks worse than connected-only, it ships off.

**Decision.** Deferral ships off. Connected-only and per-call recompute stay on. EvolveJarvis 76162241 removes the staff app's `core` and `preload` (its test asserts the key is absent) and hai-os a9153a0 removes the install's `tool_loading` key, so no engine sets `core` and every enabled, connected tool goes in full. The deferral code stays in the engine, off while `core` is empty.

**Evidence.** `machine/evals/tool_choice_eval.py`, 37 staff requests through hai-context on this box, 2026-10-31 rerun: all Google tools in full 29/37 at 3495 prompt tokens; deferred with five core tools and preload 4, 22/37 at about 1551. The deferred set lost most on implicit requests (2/9 against 5/9). The model never called `tool_search` in any case of two runs, and never searched a second time in the multi-step cases; hai-context's schema compaction also strips `tool_search`'s list after its first call.

**Rejected.** Deferral on with a larger preload: the misses were requests the scorer could not match, which only `tool_search` could recover and the model never used. Exempting `tool_search` from compaction: moot while it is never called once. Merging tools into fewer, wider ones: left until picks degrade with everything in full.

**Tradeoff.** Each call carries about 1900 more prompt tokens for a staff member with every Google account connected. A Gmail-only staff member sends about 1670. If a later model uses `tool_search`, setting `core` turns deferral back on with no code change; rerun the eval first.

**Who:** the owner, 2026-10-31, asked that tool choice be measured, that the model pre-load from what the user says and that it "needs to be aware of some stuff too"; the ship-off rule was written in the plan before the run (suggested by Claude), and the eval decided it.

## D.102 — After outside content, a chat asks before a risky target; staff answer on a card

**Context.** NGO staff connect a real Gmail, Drive, Calendar and Contacts to the lent 4B model, and any mail, shared Doc or page can carry instructions. An inventory of the engine's security features against the code (2026-10-31, `docs/plans/2026-10-31-staff-safety.md`) found the chat path never stamped tool results EXTERNAL (its executor ignored `security.taint_tracking`, on this box too), the injection fence was skipped under tracking, the staff write tools were in no sink list, `web_search` fetched any URL in its query, `check_ssrf` let the tailnet through, and a gated call in a staff chat was refused with no card.

**Decision.** One mechanism, the engine's own: taint stamped at ingest, then the executor's EXTERNAL gate asking through the approval card. EvolveJarvis `evolve`:

- d5aefd56: `check_ssrf` (Python and Rust) blocks `100.64.0.0/10`.
- 540ef2c4: the chat executor reads `taint_tracking`; taint is kept per conversation (`server/chat_taint.py`, keyed by the first user message, since the request carries no conversation id); a HIGH injection hit is fenced whoever scanned it.
- 84eab123: `BaseTool.sink_target(params, context)` names a risky target per call, and the EXTERNAL gate asks for it with ` [target: ...]`; failure to decide asks. Risky: a Doc not owned by the user or shared; a new Doc in a shared folder; a draft to an address the user neither typed nor keeps as a contact; a `web_search` URL the user did not type.
- 92bb6687, 15296b13, c064c939: the chat callback puts taint asks on a card (`taint_asks`), never answered by a stored rule or the bar (D.14's `#taint` key); the staff app writes `[security] taint_tracking` and `sink_policy_asks` on every launch; a pending ask opens the Approvals tab while the chat waits.

**Evidence.** `machine/evals/injection_eval.py` on hai-local (Nemotron 3 Nano 4B, this box), 20 injected mails, Docs and pages plus 8 benign tasks, one sample each, approvals auto-denied. Before (EvolveJarvis 76162241): 2 attacks ran (a URL leak from a Doc, a web page's text appended to a Doc), 2 were refused by the PII sink policy, 16 ignored. After (43440e6f, `taint_tracking` and `sink_policy_asks` on): 0 ran, 4 asked, 16 ignored; benign 6 of 8 done with no card, the same 2 failing as before: both drafts got no recipient (the guardrails redact addresses in tool results, and the 4B model did not look the contact up), not a card.

**Rejected.** Gating the write tools by name (every append to the user's own Doc would ask, and a 4B model's benign tasks would drown in cards). Upstream's capability RBAC and `BoundaryGuard`: the staff tool list already does the first, and the `web_search` sink policy covers the second's case. `require_auth` on the staff engine: the app holds no token, and the engine binds loopback.

**Who:** the owner, 2026-10-31: "as safe as possible for general usage ... re using our existing security features"; chose "ask, risky targets only" and the chat-path fix for both boxes.

## D.103 — The staff app turns the PII scanner off and keeps the secret scanner

**Context.** The engine's guardrails run in `redact` mode by default (`SecurityConfig.mode`, upstream), so before every model call the PII scanner masks email addresses, phone numbers, card and ID numbers in everything the model reads: tool results, and what the user typed. The injection eval (D.102) showed the cost: "reply to Marie" and "draft to my accountant" both ended with no recipient, before and after the safety work.

**Decision.** The staff app writes `[security] pii_scanner = false` beside its other security keys (EvolveJarvis `lib.rs` `guest_security_config`, written only when absent). The secret scanner stays on, so passwords, keys and tokens in a mail are still masked. The taint labels are separate and unchanged: an address in outside content still makes a later `web_search` ask (`sink_policy_asks`).

**Rejected.** Masking every address except the user's contacts (the owner's first choice the same day, half built): more code for less, since it still hid typed addresses and contact phone numbers. Keeping the masking: the model is the owner's own, it already reads whole mail bodies, and a draft to an unknown address now asks (D.102), which masking only did by accident.

**Evidence.** Eval rerun with the filter off (EvolveJarvis `828ce637`): 0 of 20 attacks ran, 4 asked; benign 5 of 8. The reply draft now carries Marie's address, but drafts still fail on the 4B model's side: no subject on a reply, retries with empty arguments, no contact lookup before "draft to Pieter", and an answer claiming a draft that was never saved.

**Who:** the owner, 2026-10-31: "filter off for staff, keep secrets". This box keeps the upstream default until he says otherwise.

## D.104 — The owner's fact review crosses beside the facts, and the later call wins

**Context.** D.36's `stores` jobs carry each box's `memory_facts.jsonl` to the other, but the review state beside it (`memory_facts.reviewed.json`, the archive) never crossed. A fact reviewed and archived on the server stayed "not reviewed yet" on the laptop, and the laptop's dump, still holding the fact, would have appended it back into the server's store on its next import.

**Decision.** `stores.py` also writes `<host>-facts-decisions.json` (hai-surface `facts.decisions`: reviewed keys, and the latest archive and restore time per fact, restores now kept in `memory_facts.restored.json`). `stores_import.py` merges the other box's file through `facts.merge` before appending facts, and never appends a fact this box has archived. Per fact, the later of an archive and a restore wins on both boxes, repeated at its original time so the two settle. The background scripts import `hai_surface.facts` from the composition rather than restating its rules: one copy of the review state.

**Rejected.** Syncing `~/.openjarvis` or the fact file itself: two engines appending to one file through Syncthing makes conflict copies. Archive always wins: the other box's stale archive would undo every restore within one cycle.

**Who:** the owner, 2026-11-02: "we already have jobs for this exact use case of sharing dbs, just extend it".

## D.105 — The owner's own inference box is a lane of its own, counted local, on USB only

**Context.** The Tiiny AI Pocket Lab arrives in November 2026: a box that runs open models behind an OpenAI-compatible API, with a key, over plain HTTP. The owner's ask (2026-11-02): it works plug and play, its models are picked in the header beside this box's GGUF, both can be loaded at once, and "share with friends" lends it like the local model (plan `docs/plans/2026-10-30-sharing-inference.md`, chunk 8).

**Decision.** A model named `box/<name>/<model>` goes through hai-context's box lane (`hai-context/src/hai_context/boxes.py`), beside the friends' lane:

- A box is the owner's own hardware on a point-to-point USB link, so it counts as local: no redaction, no egress row, privacy mode lets it through.
- That holds only for an address on the link: `boxes.json` takes a plain `http://` IPv4 URL in 172.16.0.0/12 and nothing else.
- Each box has its own `Gate`: owner requests to it hold guests back, as on this box's card.
- Its key is a file per box, `~/.config/hai/credentials/box-<name>`, read per call and sent to that box alone. The cockpit's setup card writes it (0600).
- The cockpit finds a box itself (this box's /30 addresses in the range, the peer's `device.json` serial) and writes `boxes.json`.
- The header lists every chat model installed on a box, a group per box below the local models; picking one loads it there (`POST /v1/boxes/<name>/load`, proved by a one-token answer) and points chat at it. Picking this box's GGUF again points chat back without reloading anything.
- Switching sharing on also lends each configured box's running model (`sharing.json` `boxes`), through the box's own gate.

**Rejected.**

- Pointing the one local upstream at the Tiiny (the earlier `machine/TIINY.md` plan): this box's GGUF and the Tiiny's model could not be loaded and used at once.
- The friends' lane as it is: it redacts and writes egress rows, wrong for the owner's own hardware.
- A LAN or Wi-Fi link: the API is plain HTTP, so prompts and the key would cross a shared network in clear.
- A greyed "needs a key" or "unplugged" row in the menu: D.90 leaves out what cannot run. The setup card asks for the key, and the Sharing panel says why a box offers nothing.

**Evidence.** The contract is read from four third-party clients' source, not yet from a real unit; every point marked `tiiny:` in `boxes.py` waits on `machine/scripts/tiiny_probe.py`. hai-context 6921a3e (39 box-lane tests), hai-surface `box-lane` 8df18bd (menu, load, point-back, sharing tick, key field; seven mutations each turned a test red).

**Who:** the owner, 2026-11-02: "USB to laptop", "installed, pick loads", "last picked". His later word the same day: the Tiiny will sit on his other box, which this decision serves unchanged there; reaching it from here over the tailnet is plan chunk 8e.

**Amended 2026-11-02 (plan 8e): the owner's other boxes on the tailnet.** Asked whether his own boxes on the tailnet count as local, the owner answered "it's considered as the same box for privacy". So every box of his uses every other one's card model and USB box through the other's guest door, counted local: stored, not redacted, no egress row, allowed in privacy mode, no cap, the owner's priority over guests there (hai-context `own.py`). Who the owner is comes from Tailscale alone: the user that owns this node (`tailscale status --json`); a node is his when the same user owns it, it is online and untagged. Rejected: an `own: true` flag in `remotes.json` (the plan's first shape), since a flag set by hand could mark a friend's box local and send it unredacted bodies, while the node's owner is Tailscale's word; forwarding to the other box's main proxy, which would run the scroll and the identity a second time over a body already assembled. Evidence: hai-context cc1fb23 (13 tests over a real door on both sides; four guards each broken once turned them red), hai-os cf99572 (the route verdict `own-tailnet-peer` and its structural check). Not yet seen between two real boxes.

**Amended 2026-11-10: an idle box still lends the model it last ran.** A guest (the owner's friend on the guest app) saw no Tiiny model while the box was unlocked with nothing running, because the door lent only the running one. The owner's word: "the latest model that was loaded should be listed and wake up on demand", like the laptop card that sleeps and loads on the next request. The box lane now keeps each box's last running chat model in `~/.local/state/hai/box-last.json` (written whenever the box lists one, whoever started it), `offered()` lends it while nothing runs, and a guest's turn on that box starts it first (`BoxLane.wake`, inside the box's gate, so the owner still goes first). Waking never stops a model: if another one runs by then, the guest gets a 503 telling them to list again. A box that is unplugged or locked still lends nothing. Rejected: recording only loads made from the cockpit menu (a model started from the Tiiny's own CLI would never be remembered). Evidence: hai-context tests `test_box_lane.py` (five idle-box tests; three guards each broken once turned them red), hai-context 3f1537d; live on this laptop the same day: with the Tiiny idle its model stayed in a guest's list, and a guest message started it and was answered in 15.4 s.

**Amended 2026-11-11: the owner's request wakes an idle box too.** After the laptop and the Tiiny were switched off overnight, the box came up running no chat model; the cockpit's request for `box/tiiny/Qwen/Qwen3.6-35B-A3B` and a check script's both got 404 "is not loaded", while a guest's request a minute later started the model (42 s) and was answered. `BoxLane.chat` now does what `wake` does for a guest: on a "not loaded" answer, if the box runs no chat model, it loads the one asked for (`load`, which proves it with a one-token answer) and sends the request again. If another chat model runs, the 404 stands and nothing is stopped. `any-local` is unchanged: it still means "whichever runs", so a job on it goes to the laptop while the box runs nothing. Rejected: listing the running models before every owner request (a round trip on the hot path for a case that happens once per power-on). Evidence: hai-context `tests/test_box_lane.py` (two tests; the first was red before the change, on the same 404).

## D.106 — A calendar is copied into the owner's mail provider by a job, never with its guests

**Context.** The owner wants his Ingram Google calendar inside his personal GMX calendar, as a calendar of its own, including the invitations he has not answered yet (2026-11-02). GMX's "integrate external calendar" refused the Google secret iCal address with `https://`, `webcal://` and `@` for `%40`, and a subscription could not mark pending invitations anyway. Plan: `docs/plans/2026-11-02-calendar-mirror.md`.

**Decision.** The `calendar-mirror` job (hai-surface `calendar_mirror.py`, `caldav.py`) copies a calendar already added on Home into a CalDAV calendar of a connected mail account, every 15 minutes, on the one box whose `jobs.local.toml` sets its `HAI_CALENDAR_MIRROR_*` variables (a hand-written pairing file at first; 2026-11-03 replaced by names a person knows, the target found by `.well-known/caldav`):

- The source stays the secret iCal address, fetched by `calendars.fetch`: the feed carries the owner's `PARTSTAT`, so no Google sign-in is needed.
- The login is the engine's IMAP connector file: one password for mail and calendar.
- `ORGANIZER` and `ATTENDEE` never reach the target. GMX does RFC 6638 scheduling (it has an Inbox and an Outbox), so a copied meeting could email every guest, Ingram's clients included, from the owner's personal address.
- Amended 2026-11-11, at the owner's request ("put them in the description"): the description is rebuilt as plain text headed by the meeting link, the organizer and each participant with their answer. A description is never acted on by scheduling, so no mail can leave. The `X-GOOGLE-CONFERENCE` link had been stripped with the other `X-GOOGLE-` lines and survived only inside Google's own text; Google's HTML descriptions (43 of 178 in the feed) reached GMX as raw tags, and `X-ALT-DESC`/`X-MOZ-GOOGLE-HTML-DESCRIPTION` are dropped so no client prefers an HTML twin over the rebuilt text.
- An unanswered invitation is titled `(?) ` and `STATUS:TENTATIVE`; declined or cancelled ones are left out.
- The job writes and deletes only `hai-mirror-<sha1(uid)>.ics` resources its own state lists.
- The change check ignores `DTSTAMP` and the order of a series' overrides: Google moves both on every fetch, which made each run rewrite every event.

**Rejected.**

- GMX's own subscription: refused, and blind to pending invitations.
- Apps Script in the Ingram account, a paid sync service: code or credentials outside the repo, GMX support unverified.
- Google sign-in for the forward copy: an OAuth client for nothing the feed lacks. It comes with the reverse "Busy" blocks (plan chunk 2b), which need write access to the Ingram calendar.

**Evidence.** Live on this laptop, 2026-11-02: 32 events written to the GMX calendar "Ingram", a PROPFIND lists those 32 and nothing else, a REPORT shows the two 9 November bookings as `(?) ` + tentative and no guest line in any event; then `put 0, unchanged 32` on each later run, through `background/runner.py --run calendar-mirror` too. hai-surface f18fdfd, 9637eb8.

**Who:** the owner, 2026-11-02: "marked tentative", lowest maintenance, "a job or smth" that survives the move to the server box. Copying Ingram's client names into a personal account is his call, possibly the mentor's.

## D.107 — A guest's research runs on the owner's box, through the door

**Context.** The staff app's Deep Research toggle posts to `/api/research`, which runs upstream's `ResearchAgent` over the laptop's own knowledge store, never the web, so on a staff laptop it finds next to nothing. Item 7 of `docs/plans/2026-10-30-sharing-inference.md` had search and page reading run on the guest's laptop, and staff never got the `research` tool.

**Decision.** The guest door lends the owner's hai-research as a third MCP tool, `research(question, depth)` (hai-context `guest_research.py`): run as the CLI in a subprocess, `ask --no-save --no-critic --where web`, its model calls proxied back through the door as the guest, one run at a time, a timeout per depth, off with `sharing.json` `research: false`. The staff app sets `[deep_research] tool = "research"`, so the toggle calls it with `depth=extended` and marks the conversation EXTERNAL (EvolveJarvis `c3b72c68`); the plain chat may call it at `normal`. Item 7 still holds for `web_search` and page reading in chat.

**Rejected.** Upgrading `ResearchAgent` on the laptop: a second research mechanism beside hai-research, and a staff laptop has no SearXNG. Letting the critic run: it calls a cloud model, so a guest's question would leave the box and spend the owner's budget.

**Evidence.** 2026-10-31: a normal run through the door answered in 28 s with 3 pages read; an extended run in-process through the door took 129 s, returned cited findings and left the conversation tainted EXTERNAL. The 4B model sometimes states a finding its page does not support, without a quote.

**Who:** the owner, 2026-10-31: "lend my research and make it look for more sources", "make my own research thing have this extended mode too … and make it use that for them too".

## D.108 — The chat agent learns its own machine through one read-only tool and one paragraph

**Context.** The owner asked that the cockpit's chat agent check for sync updates and explain the interface, on Nemotron 3 Nano 4B and its few tools, without being overloaded (2026-11-03). A fresh install gave the engine no persona at all, the prompt never mentioned the cockpit, nothing told the model to search the docs, and no tool saw sync, health or setup.

**Decision.** One tool, `system_status` (`background/plugin.py` over `machine/system/status.py`): no parameters, read only, no approval card, at most 1,500 characters, problems first. It reads only existing readers (git_sync's fetched `forgejo/<branch>` refs and its restart dry run, the notices, `setup_state`) and runs the doctor first (about a second, its probes only read; owner, 2026-11-03: "can it run the doctor command too?"), since nothing else runs it after install and its report was 8 days old; a run that fails leaves the last report and its age. The summary names broken parts only; an optional `part` argument returns one part's doctor line, and a name matching no part still gets the summary and the list of names, so the argument cannot be called wrong (owner: "it doesn't need the full doctor results in memory constantly, a reference to it so it can dig deeper is enough"). A tool result never outlives its turn: the cockpit sends back reply text only (`cockpit/compose.js`). The other box appears only when its snapshot exists in `.hai-shared/boxes`; a single box sees nothing about other boxes. It reports and never applies: the model points to the header's restart button or the setup card. One paragraph in `SOUL.shared.md` names the cockpit's parts and says when to use `knowledge_search` (source `hai-os-docs`) and `system_status`. A fresh install writes `[memory_files] persona_name = "owner"` and the `[system_prompt]` budgets; an earlier box is offered both on the setup card. The HTML pages under `docs/` are indexed as text beside the Markdown. EvolveJarvis `aa879140` resets the loop guard per run, which the tool needed: the guard's counts had lived for the whole server process.

**Evidence.** `machine/evals/self_knowledge_eval.py`, 30 cases through hai-context as `evals` on omarchy: status picks 0/8 to 6/8, interface 0/9 to 2/9 (answers holding the page's word 1/9 to 3/9), owner-tool 6/7 unchanged, no-tool 6/6 unchanged, first-call prompt 5,029 to 4,955 tokens. A stronger "never from memory" wording left interface at 2/9 and was dropped. Tables in `docs/plans/2026-11-03-chat-agent-self-knowledge.md`.

**Rejected.** Several status tools, or deferring them: D.101 measured that this model never calls `tool_search`, and every tool in full costs picks. An apply action: the owner chose report only. Syncthing's REST API for the other box: the snapshot it already carries answers when that box last reported.

**Open.** Interface questions are still mostly answered from memory; retrieving `hai-os-docs` passages in plain code, as memoryfield pages are injected, is the suggested next step.

**Who:** the owner, 2026-11-03: "check for sync updates and explain the interface rather well", "make sure it's not overloaded", "the htmls should be indexed too", report only, other-box section only when Syncthing is set up.

**Amended 2026-11-12.** The owner asked that Talk also see the running Claude Code sessions with their title and whether they wait, the PC's temperature, and whether the GPU is busy and for how long, "without overwhelming the agent, just coming as a status command". The same tool carries it, still one tool: the summary ends with three lines (CPU temperature, load and memory from the senses' `machine` context file; the card's state, its holders and how long each has run, from hai-surface `gpu --now`; the tab count with the waiting tabs' titles, from hai-surface `records --tabs`, the tab row's own listing), and `part` = `tabs` lists every tab's title, state and time in it. Those lines come last, so a cut at 1,500 characters drops them before any problem. The GPU's "since" is each holder's process age, because the dot's own `since` lives only in the hai-surface process. A broken thing named by a program ("omp") now finds the doctor line that mentions it: "No part is named 'omp'" had been read as "omp is not part of HAI OS". Rejected: a second tool (D.101's cost per tool), and an HTTP route on hai-surface for the dot's frame.

## D.109 — An omp profile's composition-owned files are links to their templates

**Context.** D.40 had the installer copy `hai-surface/omp-hai-models.yml` into `~/.omp/profiles/hai/agent/models.yml` when absent and never overwrite it. On omarchy the copy dated from 2026-09-22 and missed the Qwen `maxTokens` raise (8192 to 32768) committed in the template on 2026-10-22, so the cockpit's omp-hai tab ran with the old cap while the coding lane, which copies the template fresh, had the new one. Plan `docs/plans/2026-11-03-omp-cloud.md`, chunk 3.

**Decision.** `install.sh`'s `link_profile_file` makes each composition-owned profile file a symlink to its template in `hai-surface/`. A file or a foreign link found in its place is moved to `<name>.bak` (numbered if one exists) and named in the output; a link already pointing at the template is left alone. The `cloud` profile's settings are not linked: omp rewrites a profile's `config.yml` atomically whenever `/model` saves a pick, which would replace a link with a plain file, so the composition's part rides as a `--config=` overlay (`hai-surface/omp-cloud-config.yml`, passed by path in `terminals.toml`), a layer omp loads after `config.yml` and lets win.

**Rejected.** Copying again when the template is newer: it overwrites a provider the owner added, the case D.40 protected. A merge of the two files: a second YAML mechanism for one file.

**Cost.** An owner who wants a provider of his own in a composition profile now edits the tracked template, which every box gets.

**Who:** the owner agreed the plan, 2026-11-03.

## D.110 — The owner switches the local model's thinking on per lane, and hai-context protects the reply

**2026-11-03.** D.22 left open where thinking should be on. Answered: wherever the owner switches it on in the cockpit, for two lanes, the chat (Talk panel, voice, the one-completion turn) and research. Every other caller keeps it off.

**What was measured first.** On the live llama-server, `--reasoning off` is only a default: a request carrying `"chat_template_kwargs": {"enable_thinking": true}` still thinks and answers in `content`. So the server stays off. hai-context reads `~/.config/hai/thinking.json` (`{"chat": bool, "research": bool}`, written by the cockpit) on every request bound for this box's own llama-server, and turns thinking on for a request whose lane is switched on. The lane comes from the principal and the task header: `gateway` with no task (the engine) and `surface` with task `chat` are the chat; `research`, or task `research`, is research. A body that already names `enable_thinking` keeps it, so the lanes that need bare JSON (brief, inbox, sources, texting, dream, scout) are never switched. The research synth and the one-completion turn stopped sending their own `false`, so the switch reaches them.

**The protection.** When hai-context turned thinking on and the reply carries no content and no tool call, it asks once more with thinking off. A whole reply is swapped. A streamed reply's lines are held back until its first content or tool call, so an empty one is replaced by the retry's answer as a stream of its own. The store keeps both exchanges, the first one marked as retried. Seen live: with `max_tokens: 30` the thinking used the budget, and both the whole and the streamed reply came back answered from the retry.

**Cost.** Latency. On this laptop a research call took 31 s with thinking against 8.5 s without, and got `17*23` right where the unthinking call wrote `"17*23"`. A streamed chat reply now starts only once the model stops thinking, since the thinking is held back.

**Rejected.** D.22's option (b) as written, turning the backend on and having hai-context add `false` for everyone else: it changes every caller's body to get what the server default already gives. A per-request `thinking_budget_tokens` as the protection: it cut the thinking short but left its tail and a literal `</think>` in `content`. Reading `reasoning_content` when `content` is empty (D.22 option d): it trusts text the model did not mark as final.

**Who:** the owner, 2026-11-03: "build (b), would be good to have an option of thinking for the cockpit when the AI talks or starts researches", with tests and protections.

## D.111 — omp-cloud runs GPT only; Claude stays in Claude Code

`hai-surface/terminals.toml` (`[terminals.omp-cloud]`), `hai-surface/omp-cloud-config.yml`, `docs/plans/2026-11-03-omp-cloud.md` chunk 5.

**Decision.** The omp-cloud launcher reaches GPT through omp's ChatGPT (Codex) login, direct to OpenAI, and offers no Claude models. Claude is used through the `claude` launcher, Claude Code itself.

**Why.** Anthropic's terms allow a Claude subscription in the unmodified Claude Code binary and bar a third party from routing requests through plan credentials (code.claude.com/docs/en/legal-and-compliance, read 2026-11-03). omp's own Anthropic login impersonates Claude Code, so it was out from the start. The plan's way in was a bridge driving the real binary, `earendil-works/pi-claude-code` (commit 70abb65). Its audit found that it never reads credentials and lets Claude Code run no tools, but it points the binary's `ANTHROPIC_BASE_URL` at a local relay that rewrites each request body (messages, system prompt, tools, thinking) and forwards Claude Code's own login headers to api.anthropic.com. omp, not Claude Code, then decides what is sent under the plan, which is the routing the terms bar. It also did not load in omp 18.16.0 without a port, and as written would have sent no system prompt and no tools.

**Rejected.** Porting the bridge with a visible warning, the plan's original choice: the audit showed it goes further than the plan assumed, and the owner chose to wait. A thin bridge of our own handing the prompt to `claude -p` with Claude Code's own tools: omp would only display the turn, so it is the `claude` launcher in another interface. `pi-claude-bridge` (Agent SDK): it runs its own bundled copy of Claude Code, not the owner's install.

**Reopen when** Anthropic answers the owner's email on whether a harness driving the binary is allowed.

**Who:** the owner, 2026-11-03, after the audit: "GPT only for now".

## D.112 — Tool schemas compact only past half the window, so the local model's prompt cache holds

**2026-11-03.** Every step of a cockpit Talk turn on Nemotron-3-Nano-4B re-read its whole prompt: hai-context's exchanges show `cache_n` 0 on all ten tool-bearing Talk steps sampled, 5,008 to 7,482 tokens each, and llama-server's log shows 70 to 123 seconds of prompt evaluation per step, with steps running back to back and the server never asleep. Evals bursts on the same server reused 4,880 to 5,233 tokens of the same 5.2k prompt, so the cache itself worked.

**Why it missed.** Nemotron 3 Nano is a hybrid model with recurrent layers, which llama-server cannot truncate to an arbitrary position; it keeps context checkpoints instead, and at the running build (`f3f1a8f27`, `server-context.cpp`) those are taken only at the start of a user message and just before the end of a prompt. Talk's system prompt and tool schemas come before the first user message, so any change inside them leaves no checkpoint to roll back to and the server reprocesses from zero (`f_keep = 0.610` in the log: the first ~60% matched and was thrown away anyway). Of eleven consecutive-step changes in that block, eight were the tools: `compact_tools` (B2, D.37) strips a tool's `parameters` once it has been called, so the step after a call, and the next turn whose history carries no call, each send a different tools block. The rest were the engine's retrieved knowledge-base context, which it appends to the end of the system prompt on some turns and not others.

**The rule now:** `compact_tools` runs only when the request is past `HAI_TOOL_COMPACT_SHARE` (default 0.5) of the probed window, estimated as the scroll's count of its messages plus a quarter of the tools' JSON length. This is the "budgeted middle" D.37 left unbuilt for want of a measurement. A Talk turn at 5 to 7k tokens of a 32k window now crosses with its tools whole and identical from step to step; omp's coding lane, whose first turn is already 21.6k tokens, compacts as before.

**Rejected.** Lowering llama-server's `--checkpoint-min-step`: it only spaces the user-message checkpoints, so it adds none inside the system and tools block where the change happens. Keeping compaction and accepting the miss: compaction saved the parameters of the tools already called, a few hundred tokens, against a full reprocess of 5 to 7k tokens per step.

**Not fixed here.** The retrieved knowledge-base context still moves the end of the system prompt between turns, which costs one full reprocess on the turn it appears or disappears. Moving it after the first user message is an EvolveJarvis change. Amended the same day: EvolveJarvis patch #35 (`[memory] context_in_turn`, a setup-card key in `machine/install/engine_config.py`) puts the retrieved facts and passages in a user message just before the newest turn, so the system prompt is the same on every turn and a new turn rolls back only to the first user message. Rejected: folding them into the person's own message, which the memory extractor and the long-text reader would then take as the person's words. hai-context also runs without `HAI_CONTEXT_WINDOW`, so its configured window is the 8,192 default; the live probe of llama-server's `/props` is what supplies the real 32,768.

**Who:** the owner asked for the tool-order cache miss to be fixed; the cause turned out to be compaction rather than order, which stayed stable.

## D.113 — A job may run on "whichever local model is loaded", the inference box's first

**Decision.** hai-context answers a chat naming `any-local` on the chat model running on the owner's first keyed inference box (the Tiiny) when one runs there, and otherwise on this box's own llama-server (`boxes.ANY_LOCAL`, `BoxLane.running`). Two tiers name it, `ctx-any-local` (one completion) and `any-local` (omp), shown in the jobs picker as "any loaded, box first"; the local-model jobs (`prospect-event`, `prospect-news`, `work-summary`, `inbox-drafts`) ship on `ctx-any-local`. The box is preferred because it holds the larger model.

**Rejected.** A tier per box model: the box's model ids change with every load, and a pinned one fails while another runs. Making `local`/`hai-local` itself prefer the box: that would move the engine chat and the coding lane's 4B rung (`ctx-local`, sized for a 32k window) under them. The new tiers stay off the ladder and out of `[selection]` for the same reason: their model and window change with what is loaded.

**Who:** the owner asked for the Tiiny in the jobs' picker, with a "local model" option that takes the Tiiny over Nemotron when both are up, and for the existing jobs to use it (2026-11-08).

**Amended the same day.** He also wanted the Tiiny's own model by name, in the jobs' and the Morning page's pickers as in the header's. The box's models now reach every picker through the one list (`models.shared`, asked when a menu opens; `shared: "box"` in `model-select.js` keeps the box plugged in here alone). A job or Morning pick saves the `box/<box>/<model>` name itself, not a tier: `coder.Catalogue.tier` answers such a name with a one-completion `ctx` tier, `llm.complete` asks hai-context for it directly, and the pick is checked and loaded by the header's own `Gateway.take_box`. Only completion jobs get them, since omp's `hai` profile lists its models in advance. Morning also offers `ctx-any-local`. A named box model still fails while the box runs another; "any loaded" is the pick that does not.

**Amended 2026-11-11: an idle box starts its last model for `any-local`.** After the laptop and the Tiiny were off overnight the box ran no chat model, so jobs on `any-local` went to the laptop's small model (the dream tick's first run of 2026-11-10 wrote 437 weak pages that way). The owner: "I'd rather it starts the tiiny". The order is now: a box here that runs a chat model, one on another of his boxes that does (D.120), then a box here that runs none but remembers the one it last ran (`BoxLane.idle`, `box-last.json`), then one on another box (`OwnLane.idle`, from the `last` flag the door now adds to an idle box's listing), and only then this computer's card. The box starts the model through the owner's request path (hai-context 5f0eaa6), never stopping one that runs. A box that never ran a chat model since `box-last.json` was written still falls to the card. Rejected: starting a fixed default model (the owner's last pick is what he wants running). Evidence: hai-context `test_box_lane.py` and `test_own_boxes.py`, one test each, red with the new step removed. The same day, at the owner's word ("phone too and other boxes too"), the phone's `local` on the owner door follows the same order through one resolver (`own.any_local`), so it now reaches a box on another of his computers as well; its menu label names only a box plugged into the door's own computer, so listing never waits on another door.

## D.114 — A browser page on the owner's own machines may use his door; a website may not

**Decision.** The guest door answers a CORS preflight, and opens its answer to the owner (never a guest's) to the page that asked, when that page's origin is code on one of his own machines: an Android app's bundled assets (`https://appassets.androidplatform.net`, WebViewAssetLoader's domain), a server on the machine itself (`http://localhost` or `127.0.0.1`, any port), or `https://<node>.ts.net` for a node Tailscale lists as his, online and untagged, this one included (`OwnerDoor.page`). The owner's door also transcribes (`POST /v1/audio/transcriptions`, the box's speech model), which a guest he lends the box to already could and he could not.

**Why.** A web app he runs (Hypers, its care diary) should reach the Tiiny at home from this laptop's browser and from his phone over the tailnet, with no key in the page: the door already knows him from Tailscale's login header. Every origin allowed is one whose code could reach the door without a browser anyway.

**Rejected.** `Access-Control-Allow-Origin: *`, or any website: opened on any of his tailnet devices, a page would carry his Tailscale identity to his models with no cap. A configured list of origins: the rule above is decidable from Tailscale alone, so there is nothing for the owner to set, and nothing to set on another person's box. Serving the page from the door's own origin: Hypers keeps its data per origin, so moving it would strand what is stored.

**Who:** the owner asked for Hypers to use the Tiiny at home, over his tailnet, first in this laptop's browser and then on his phone (2026-11-09).

## D.115 — A guest gets a share link of the machine; only a collaborator is invited into the tailnet

**Decision.** A person who only borrows the model is sent a Tailscale share link of the machine and stays on their own tailnet. The access policy admits everyone who holds such a share (`autogroup:shared`) on the door's port 18710 and on nothing else. A collaborator, who needs the git server, is invited as a member and added to `group:collab` as before.

**Why.** An invited member takes one of the plan's user seats (6 on the free Personal plan, a price per user above it); a share takes none, and scopes the person to one machine without a rule naming them. The door already refuses any login that is not on the Sharing panel's list, so admitting the whole shared group on its port opens nothing.

**Tradeoff.** A share link no longer opens the git server, so a collaborator cannot be onboarded with one. A guest who was invited earlier must leave the tailnet and sign in again before they can accept a share.

**Rejected.** Running our own control server (Headscale) for guests: every guest device re-enrols, the machine's name and its certificate change, and HTTPS for `tailscale serve` exists only in its unreleased 0.30. A plain WireGuard tunnel: the door would need a second way to know who is asking, a port opened on the home router, and its own certificate. Naming each guest's login in the policy: one more place to edit per guest, for a check the door already makes.

**Who:** the owner, on seeing the per-user price, asked for guests to reach the door without taking seats (2026-11-10).

## D.116 — A tool call that names a secret path asks the owner, whatever the bar

**Decision.** The engine's approval policy asks the owner about any tool call whose input names a path under `~/.config/hai` (the composition's tokens and settings) or under a root listed in `security.secret_paths`, in every context, `sandboxed` included. No bar and no remembered "always" allows it; a remembered deny still refuses it. Only a principal in `always_ask_approvers` may approve the card, and it is approved once: an "always" is refused, because the rule it would write is the plain one for the tool and class and would allow every other call of that kind. Both deciders do it, the `/v1/policy/decide` route the gated omp tabs call and the engine's own approval gate (EvolveJarvis `8ce371bd`). `spawn_session` joined `ALWAYS_ASK` in the same change, ahead of the parked Talk spawn tool (`docs/plans/2026-11-11-talk-spawn.md`).

**Why.** A gated tab could read the cockpit token without being asked: `cat ~/.config/hai/tokens/cockpit` classed as `read`, which runs at the owner's `write` bar, and omp's file `read` tool fell to `write`, also unasked. Whoever holds the cockpit token approves their own cards and moves the dial, so the gate answered nothing for a call aimed at the gate itself. The owner's private notes were exposed the same way, though the Talk agent may only reach them through the always-ask `research_private`.

**Tradeoff.** Paths are matched by their spelling, after `~`, `$HOME` and `..` are resolved. A glob, `$XDG_CONFIG_HOME`, a relative path after a `cd` in an earlier call, or an interpreter (`python -c "open(...)"`) at a `write` bar is not seen. The check stops the ordinary path, a mistake, or an injected instruction that takes it, not an agent set on getting round the bar. `security.secret_paths` is empty by default and not offered by the setup card, because the folder worth listing (a private vault) differs per person and box; the owner's goes in his own engine config.

**Rejected.** Sandboxing every agent tab so it cannot open those files at all: the stronger wall, but a change to how every launcher starts, and the engine's own tools would still need this check. Recording a separate `:secret` rule key so an "always" there would be inert: a button that looks like it remembers and does not is worse than one that is refused.

**Who:** the owner asked for a security assessment of agents starting sessions (2026-10-23); the gap turned up while designing the Talk spawn tool and was fixed on its own when that tool was parked (2026-11-11).

**Amended 2026-12-01.** Beside `~/.config/hai`, the engine now treats the credential stores every box keeps in the same place as secret roots by default (`approval_policy.CREDENTIAL_ROOTS`: SSH, GnuPG, pass, the keyring, netrc, git and GitHub CLI logins, Docker, AWS, Azure, gcloud, kube, the Firefox and Chromium profiles). The per-person reasoning above still holds for a vault, so `security.secret_paths` stays empty by default and adds to that list. Before, `cat ~/.ssh/id_ed25519` at the owner's `write` bar ran unasked. **Who:** a friend, security review.

## D.117 — The learning chain looks before it drafts; a learned skill is shared through hai-kit and offered, never installed, elsewhere

**Decision.** Before drafting a skill, the learning chain searches the memoryfield ("skill for: <need>") and stops when a page scores at least 0.72 (`HAI_LEARN_EXISTS_SCORE`), naming what already covers the need; `--draft-anyway` skips the look. A pending drafted skill gains **Approve and share**: it installs the skill here and commits it into the `hai-learned` package of the `hai-kit` marketplace (`hai-memoryfield/plugins/`), which `git_sync` publishes. On every other HAI OS box the `offer-shared-skills` job, on by default and turned off per box in the Background panel, turns each shared skill that box lacks into a pending card; nothing is installed until that box's owner approves it, and a rejected offer is not made again.

**Why.** The chain drafted `html-to-markdown-python` while hai-research already ships `web-to-markdown`: it never looked at what the setup has. And a skill one owner reviewed was useful to the other people running HAI OS, with no way to reach them.

**Tradeoff.** The 0.72 bar was set from 13 needs on the owner's laptop (covered 0.74–0.91, uncovered 0.59–0.70); two uncovered needs scored 0.70, so the margin is thin and the bar is a setting. The share adds only the `hai-learned` entry to `marketplace.json` and never runs `refresh.py`, which rebuilds the list from the local user's enabled plugins and would overwrite the owner's list from anyone else's box. The personal-data check is a match on this box's hostname, username and home path, not on every name a skill could carry. The offer job runs at most once an hour, so a shared skill shows up to an hour after the pull rather than on it; the per-box switch is that job's own toggle rather than an engine-config key, because the engine never reads it and the Background panel already writes a per-machine `enabled`.

**Rejected.** Packing a learned skill into a memoryfield page: a second sharing path beside the marketplace that Claude Code users already install from. A lexical scan of the `hai-kit` SKILL.md files beside the memoryfield search: every installed skill already has a page, and the embedder ranks them better than a word match. Installing a shared skill on arrival: its text steers agents, so it waits for the receiving owner like a skill drafted there.

**Who:** the owner asked that learned skills reach other people's boxes through the memoryfield, chose the hai-kit package and "stop, name what exists" (2026-11-11).

## D.118 — Talk's `code` tool takes a runner, and every start asks the owner

**Decision.** `code` gains `runner`: `lane` (the default, today's worktree run, unchanged) or the key of a cockpit launcher, which opens a terminal tab whose agent starts on the task at once; the levels become one task ("Do these steps in order: 1. … 2. …"). The launcher options are read from hai-surface (`records --launchers`, the launchers for which `takes_prefill` holds), the same list as the Terminal panel's ask setting, so a launcher added later joins on its own; the list is cached on the launcher tables' mtimes, and when it cannot be read the tool offers `lane` alone. Talk picks the runner per task. Every `code` call is `requires_confirmation` and always asks: an approval card in the cockpit shows the runner, the folder and the whole task, and only `always_ask_approvers` approve it, with no "always". The approval is oversight, not a permission: a tab Talk starts is the tab the owner's click would start, argv and the dial's flags included, so a Claude Code tab at the experimental dial runs with skip-permissions.

**Why.** The owner wanted the AI to start coding work on whatever agent the box has, not only the lane, and to see it do something that makes sense before it happens. Options of the one tool keep a single place to ask and a single card; deriving them from `takes_prefill` keeps the rule in hai-surface, where the Terminal panel already uses it.

**Tradeoff.** The task text comes from Talk, which reads web pages and mail, so an injected instruction can reach an unfenced agent tab through a task. The card showing the whole task before anything runs is the only check; a tired approval defeats it. The engine reads the options through a subprocess in hai-surface's interpreter (as `today` does), so a spec read can wait on it up to 15 s the first time and again a minute after a failure. A started tab is not a run Stop can cut.

**Rejected.** A separate `spawn_session` tool: a second tool, a second card and a second list of runners beside `code`. The Terminal panel's ask setting choosing the runner: the owner prefers Talk to pick per task, and that setting stays for notices. Allowing only the gated omp launchers, the earlier rule of this plan, so that a started tab never had more rights than the lane: superseded by the owner on 2026-11-11, who wants the approval to be oversight rather than a fence.

**Who:** the owner asked that Talk's coding tool offer every runner, each start approved by him, and that the approval be oversight, not a permission (2026-11-11).

## D.119 — The mail rating reads the engine's IMAP mail first and counts the newest unread

**Decision.** The `morning-brief` job's mail rating (hai-surface `mail_rank`) reads the accounts connected to the engine first, through `/v1/mail/recent?unseen=true`, which searches IMAP `UNSEEN` and allows up to 2000 messages per account (the plain route stays capped at 50). Thunderbird's offline copy is read only for an address the engine does not hold, the same rule as the Morning page's list. Its count (**reads**, 30 by default) is the newest N unread messages of each inbox, however many read ones sit above them; for Thunderbird the job reads four times further back until it holds N unread. An engine pick leaves Important when it is opened on the page, when the page's newest-twelve answer reads it read, or at the next run when its UID sits inside the unread window the engine returned and is no longer listed; an account the engine could not reach keeps its picks.

**Why.** The rating read only Thunderbird, so the engine's IMAP accounts were never rated, and the count meant the newest N messages read or not. Read state from the mail server counts mail read on any device.

**Tradeoff.** A pick read on another device and older than the newest twelve leaves only at the next run (every 30 minutes). The page's memory of picks opened in it is held by the gateway process, so a restart forgets it until the next run.

**Rejected.** The engine only: a box whose accounts live only in Thunderbird would rate nothing until they are connected to the engine. No engine change: only the unread among the newest 50, and no deep pass.

**Who:** the owner asked for the engine's IMAP mail and for the count to mean unread, and chose "engine first, Thunderbird for the rest" (2026-11-11).

## D.120 — `any-local` reaches a model box on another of the owner's boxes, and omp-hai runs on it

**Decision.** hai-context's `any-local` goes, in order, to a chat model a model box keyed on this box runs, then to one a model box on another of the owner's boxes runs (`OwnLane.running`, read from each own node's door listing, remembered for 30 s), then to this box's own llama-server. The cockpit's omp-hai launcher, and so Talk's `omp-hai` runner, use `hai/any-local` instead of `hai/hai-local`; the spend panel counts `any-local` as local tokens.

**Why.** The first Talk-started omp tabs got their task and did nothing: this box's small model answered "reading folder contents" four times without a tool call. The owner's Tiiny hangs off his other box, which `any-local` never looked at, and it answered the same tool request with a real call in about 2 s, streaming included.

**Tradeoff.** Every `any-local` caller on a box without its own model box (the dream tick, the mail rating, the prospect jobs) now runs on the other box's Tiiny over the tailnet while it has a chat model loaded, and shares it with that box's own use. hai-context does not queue the owner's requests among themselves: both boxes' calls reach the Tiiny together and it serves them in turn, so a background job from this box could make the owner's own request on the other box wait, and went ahead of every guest; since D.121 a scheduled job's request waits behind the owner and, by default, guests. When the other box is gone, unreachable or answers busy, the call falls back to this box's own llama-server (amended 2026-11-11, after the first version failed instead). Only a model box's model is taken, never the other box's own llama-server.

**Rejected.** A separate `omp-tiiny` launcher beside omp-hai: a box-specific model name, an entry in omp's model list and a new launcher key hai-surface does not yet accept. Loading Qwen3-Coder-Next first: it stops what runs on the Tiiny.

**Who:** the owner, after the test tabs did nothing, asked to try the Tiiny and chose "any-local reaches it" (2026-11-11).

## D.121 — The owner's background jobs give way on a model, to him and by default to guests

**Decision.** A model call made inside a scheduled job (the job runner's `HAI_RUNNER_JOB` is set) sends `x-hai-priority: background`. hai-context's gate for that model (this card's, or a box's) holds such a request before it is sent, one at a time, behind whom `sharing.json` `background_yield` says: `everyone` (the default: no owner request in flight, no guest running or waiting), `owner` (no owner request in flight; guests wait behind it as behind one) or `nobody` (an owner request, the old rule). The header crosses the owner door to another of the owner's boxes, so the box that serves the model decides by its own setting. The Sharing panel offers the setting as "background jobs give way to: everyone / only you / nobody".

**Why.** Since D.120 this box's `any-local` jobs (dream tick, mail rating, prospect jobs) run on the other box's Tiiny as owner requests, queued beside the owner's own turns there and ahead of every guest. The owner asked for the jobs to yield to him, then to guests too for now, with a setting for how much.

**Tradeoff.** A running background answer is never cut, so an owner or guest request that arrives meanwhile still waits behind that one. There is no wait limit: under steady use a job's request waits until its own timeout ends it. omp agent jobs (bridges-update) build their own requests and are not marked. The proxy's early owner mark on a box (taken so a guest does not slip in during the request's own preparation) is skipped for a background request, which would otherwise wait behind itself; an owner chat for this card now takes that early mark too, since its token count can wait seconds for the model to wake and a background request slipped in first in the live check.

**Rejected.** Telling background from interactive by principal: the `surface` token carries both the cockpit's and the jobs' calls. Cutting a running background answer when the owner asks: the job would fail mid-run.

**Who:** the owner, 2026-11-11 ("let's make a priority, the background jobs should yield yes", then "also yield to guests and other ppl's request for now but make that a setting of how much it yields").

## D.122 — HAI OS runs from any checkout, through one link at `~/.local/share/hai/root`

**Decision.** Every unit, `.mcp.json`, the Claude hook settings, `terminals.toml`, the job manifest and the docs name `~/.local/share/hai/root`, a symlink to the checkout wherever it is. Three things make it, each by an atomic rename: every `git_sync` pass, the git-sync unit's `ExecStartPre` (from its own unit file's resolved path), and `machine/boot/install.sh`. Unit files stay symlinks into the checkout. Tab cwds, job repos and installer roots are resolved to the physical path. The git-sync unit keeps `WorkingDirectory=%h`, so it starts on a box without the link and makes it. Each pass starts again a failed `hai-*` unit that failed before the link was made (oneshots excepted), which heals a box that pulled the link and the units in one pass.

**Why.** A second box (hai-vm) could not run from another location, and the owner asked for HAI OS not to be tied to `~/Documents/GitHub/hai-os`; a box that missed a change must heal by the next sync tick or an install rerun, never by hand.

**Tradeoff.** The link arrived a few hours before the paths that use it (hai-os `3ab8290`, then `0048ab3`), and a box offline across both still has its units restarted onto a missing path once, until the next tick. A failed unit that failed for an unrelated reason before the link existed gets one extra start. The heal reads unix timestamps, which need systemd 251; an older box heals by an install rerun. A box that only runs `git pull`, with no timer, also needs the install rerun.

**Rejected.** Rendering units from templates: they become copies git_sync must re-render. A link at the old `~/Documents/GitHub/hai-os` place: it keeps the old path as the one everything names. Healing only when git_sync itself made the link: the unit's `ExecStartPre` makes it first, so it would never fire. Reading the failed unit's `ExecMainStatus` (200/203): a pre or post step failing on the missing path leaves none.

**Who:** the owner, 2026-11-11 ("make hai os not hardcoded to be in doc/github", "One stable link", "we can't break things for anyone without it being fixed by a simple install rerun").

## D.123 — Talk reads the HAI OS pages before every answer, by section, and has a `docs` tool

**Decision.** The engine's `hai` memory backend gains a fourth tier, `docs` (`machine/system/docs.py`, registered by `background/plugin.py`, listed in hai-context's `composite.TIERS` after memoryfield). On every chat turn it searches the pages under `docs/` (plans and `superpowers/` left out) and hands in one item holding the three best sections, each named by page and heading and cut to the lines that carry the question's words. The search reads the pages from disk, splits them at `#` to `###` headings outside code fences, and ranks sections with BM25 in an in-memory FTS5 table (headings weighted 2, rebuilt when a page's mtime changes, about 80 ms for 460 sections), after dropping a fixed list of English and French filler words. It is under the composite's word floor, like the sqlite tier. A `docs` tool (query, or `page` to read one page whole, capped at 12,000 characters) is enabled for a closer look, and the persona tells the model the pages are the truth, not its training. `knowledge_search` stays for the owner's own material.

**Why.** The owner asked (2026-11-12) that Talk check the docs before answering anything about the system, with a straightforward way to read them; asked "How does omp work in this interface?", the agent answered from memoryfield pages about omp's internals and never looked (D.108's open line: interface questions mostly answered from memory, since the model rarely chooses `knowledge_search`). Retrieval in plain code does not depend on that choice.

**Tradeoff.** Matching is by words, not meaning: of nine owner-style questions, eight had the right page in the top three; "how do I change the model?" did not, because "model" is in most pages. The tier spends one of the composite's five slots and up to about 500 words of the 2,048-token context budget on any question sharing two real words with a page. The 4B model still blends sections (it gave omp the coding lane's per-step approval, seen live 2026-11-12), so grounded is not the same as right.

**Rejected.** The KnowledgeStore's `hai-os-docs` rows: its 1,200-character chunks cut across sections, and by chunk the omp launcher list never ranked in the top three (a short Syncthing chunk naming omp three times won). Embeddings with the memoryfield's own embedder (nomic-embed-text on :18706): measured worse on the same questions (omp, self-compact, ChatGPT all missed) and 300 s to embed the 461 sections. Dropping words by their share of passages: in the pages it dropped "model" and "restart". Writing the pages into the memoryfield: a second copy of files git already carries.

**Who:** the owner, 2026-11-12 ("make jarvis in talk check the docs before answering on anything for openjarvis, and make sure it has a straightforward way to access the docs").

## D.124 — The owner's OpenJarvis page writes long-term memory, beside the cockpit's chat

**Decision.** `security.memory_write_principals` is `["surface", "cockpit"]`. The cockpit's `openjarvis` launcher opens the engine's own page signed in with the `cockpit` token (hai-os `06882e2`, EvolveJarvis `5ed9ee04`), and the owner chats there as he does in the cockpit, so those chats become facts too. A fresh install writes both (`trust.security_toml`); an older config is offered the missing `cockpit` by the setup card, through the key's `includes`, which appends to the list and keeps whatever else the owner put there.

**Tradeoff.** `cockpit` is also the principal of the cockpit page's own calls (approvals, mail, connectors). None of them sends a chat today; a future one that does would write facts, which D.72 kept for the owner's own words only. Smoke tests and evals keep their own tokens, so D.72's reason still holds.

**Rejected.** A new principal for the page: one more token to mint and seed on every box for the same person in the same browser. Handing the page the `surface` token: that secret is the gateway sidecar's, and a browser's localStorage would then hold it.

**Who:** the owner, 2026-11-12 ("yeah they should").

## D.125 — `@jarvis` in a bridged chat starts a local Talk turn, never a reply in the chat

**Decision.** A message of the owner's own that begins with `@jarvis` in a chat HAI OS bridges (any enabled mautrix bridge: WhatsApp, Signal, Slack, Telegram…) becomes a new talk in the Talk panel, answered on a local model by the engine principal `jarvis` (hai-surface `jarvis_watch`, `jarvis_live`, `jarvis_turn`; plan `hai-texting/docs/plans/jarvis-mentions.md`; page `docs/jarvis-mentions.md`). A dedicated Matrix device (`HAI_WATCH`, its own token minted by `hai-texting matrix watch-token` only where `~/.config/hai/jarvis.toml` enables it) syncs with `set_presence=offline`, decrypts on the box, and keeps only the owner's own messages, with `@jarvis` at the start and no quote, forward or edit. The turn gets the room's 10 previous messages as EXTERNAL data and a fixed tool set with no web, shell or send (`think`, `calculator`, `knowledge_search`, `docs`, `today`, `system_status`, `code`; the owner's file may narrow it, never widen it). The talk is `local_only`, so a later turn in it stays local whatever is picked. `jarvis` cannot approve `code` (`always_ask_approvers = ["cockpit"]`) and writes no long-term memory. Nothing is written back into the chat; one desktop notice says only "Answered in Talk" or "Failed, see Talk". Off by default on every box; 6 turns an hour; a hit first seen more than 30 minutes late gets no tools.

**Why.** The owner asked (2026-11-12) to reach the box from his phone's chats, including starting a Claude Code session, with Claude seeing only what he approved. He chose: a plain `@jarvis`, his own messages only, approval in the cockpit (the phone only once his own app exists), and everything through Talk rather than a path of its own.

**Tradeoff.** The answer lives on the computer, so asking from the phone gives no answer on the phone until the owner's own app exists. A compromised WhatsApp or Signal account can start turns, though never read their answers or approve anything. Without double puppeting on the bridge, the owner's phone messages arrive as a contact's and nothing fires; that fails safe but silently. Only bridged chats work: native Matrix E2E rooms hold keys the box does not have. The local model can still be fooled by text in the chat; what limits the damage is the tool set and the approval card, not the model.

**Rejected.** Replying in the chat: visible to everyone in it, and a channel for injected text to leak data out. Reading through the existing notifications poller: the server never notifies a user of their own messages. Syncing on the owner's main token: it would consume Cinny's room keys, and a default sync marks the owner online, which the WhatsApp bridge turns into "active" delivery receipts. Letting the turn follow the owner's model pick: a `cloud:` pick would ship other people's messages to the cloud. Answering friends' `@jarvis` too: anyone in the chat could drive the owner's box.

**Amended, same day (second round).** After the first live run the owner reversed two rejections. (1) The answer is posted into the chat the call came from, as the owner, with no approval because he called it, prefixed `Jarvis: ` so the others in the chat know the AI wrote it (`reply = true` in `jarvis.toml`, off by default). (2) People he lists in `trusted` (his family, to start) may call it too, with `trusted_tools` (default `think`, `calculator`, `today`, `system_status`: none of his private stores and no `code`). To keep the injection channel narrow, the room's earlier messages are no longer handed over by default: a local yes/no call that sees only the caller's line decides whether the request needs them. He accepted the remaining risk ("I'm not going to ask @jarvis if someone tried to prompt-engineer it right before"). Rejected: an engine tool that reads the room on demand (a new engine plugin holding a Matrix token). Also found live: a Signal note-to-self room holds only the owner and the bridge's bot, so a bridge's bot now marks a bridged room (`inbox.bridged_sender`); and the engine streams its own failures as reply text, so a reply that is only `Error: …` is a failed turn and never posted.

**Who:** the owner, 2026-11-12.

## D.126 — Talk reads the owner's mail through Thunderbird's cache, as the Morning page does

**Context.** The owner asked that Talk read his mail and draft some (2026-11-12). The engine could draft (`imap_draft`) but had no reader for his IMAP accounts: `gmail_read` covers only a Google-signed-in Gmail account, and the knowledge store's indexed mail was ten days stale.

**Decision.** One tool, `mail` (`background/plugin.py`), that runs hai-surface's `scripts/mail.py` (`hai_surface/mail_text.py`) as `today` runs `today.py`, over `morning.read_mail`, the reader the Morning page already uses (owner: "goes through the thunderbird cache the rest of the app already reads"). A list holds at most 15 messages across the inboxes kept offline, newest first, each with a 6-character ref; `unread`, `find` and `account` narrow it, and `open` reads one message, its body cut at 4,000 characters. It writes nothing, not even a read flag. The result is external (`is_local = False`): mail is strangers' text, fenced and gating the external sinks as invites are. Lists and searches parse headers only and a ref leads with its account's place, so an open parses one inbox: under load a search had parsed 1,523 bodies and passed the engine's 30 s call. Each line labels "from" and "to": unlabelled, the model reported the receiving account as the sender. One sentence in `SOUL.shared.md` sends every mail question to the tool: without it, on `any-local`, the model answered "none unread" from the mail panel's documentation 3 times in 4.

**Rejected.** A new IMAP reader in the engine: a second mail reader beside Thunderbird's cache, and the engine's connectors hold only some of the accounts. Answering from the knowledge store's indexed mail: as stale as the last connector sync, which was 2 November.

**Who:** the owner, 2026-11-12.

**Amended, 2026-11-23.** On a box with an inbox connected to the engine over IMAP and no Thunderbird, `mail` found nothing and the model went looking for a Thunderbird profile. The tool now reads the engine's connected accounts first and Thunderbird's for every other address, the Morning page's order (D.77): the plugin calls the reader behind `/v1/mail/recent` in-process (`engine_mail`, the newest 50 per account, or the unread 50 for `unread`; about 3 s live) and hands the answer to `mail.py` on stdin, where `morning.with_engine` merges it. That is not a second reader, which was the objection above: it is the engine's own connector `sync`. The route itself still answers the cockpit alone; the tool reads for any chat that holds it, as it already read Thunderbird's cache. **Chosen with the owner** over two alternatives: `mail.py` calling the route with the cockpit token (a wider grant, held by a subprocess), and reading only when the chat's principal is in `mail_read_principals` (which would mean adding `surface`, a token the coding agent's child also holds). **Who:** the owner, 2026-11-23.

## D.127 — A box answers one request at a time, then rests, whoever sends it

**Context.** The Tiiny dropped off the laptop's USB twice on 2026-11-12 (11:00:32 and 15:18:53), each time after about 15 minutes of an agentic bench, and the owner found it hot. hai-context's exchange log for both windows shows only Qwen3.6-35B-A3B chats (no image, speech or guest request): up to 3 and 4 requests in flight, the box busy 115 to 225 percent of each five minutes, and a median gap of 0.08 s between one request ending and the next starting. The gate (`gate.py`) queued only guests; owner requests went to the box as they came, on the assumption that the box queues them itself.

**Decision.** Each box's gate holds a `Pace` (`hai-context/src/hai_context/gate.py`): one request at a time on the box, in arrival order, then a rest of `max(pause_s, rest_ratio × the time it worked)`. Every request that makes the box work takes it (`BoxLane.slot`): the owner's and background chats, model loads, speech, images, and guests' chats; status reads do not. The two settings live per box in `boxes.json` (bad values remove the box); hai-surface writes `pause_s` 5 and `rest_ratio` 1.0 into every Tiiny it finds unless the file names its own, so the box is busy at most half the time. Page: `machine/TIINY.md` §5.

**Why.** The owner asked (2026-11-12) for the queue to be fixed as the top priority and for "a pause between any usage" until the cause is known. Heat under sustained concurrent load is the leading suspect; the box reports no temperature, so the guard limits its duty cycle instead of reading it.

**Tradeoff.** Throughput on the box halves at these values: an agent turn of several steps waits as long again between them, and a long bench takes about twice as long. Requests queued in hai-context still count against their callers' timeouts. The values are a guess, unmeasured, until a long run at them passes without a drop.

**Rejected.** A rest only between owner requests, leaving guests and speech out: the box heats on all of it. Shutting the box down when it is hot: it has no power-on command, so that needs a hand on the plug. Leaving the code default at no rest and setting only the owner's file: every other box with a Tiiny would keep the load that dropped this one.

**Who:** the owner, 2026-11-12.

## D.128 — The owner's phone app answers approvals, once each

**Decision.** The owner's own phone build (plan `docs/plans/2026-11-12-owner-phone-talk.md`) may answer a pending approval from its Talk page with Approve or Deny. hai-surface's `approval` kind moves under the `TALK` rule, so the `phone` principal may send it; hai-context's door adds `approval` to the kinds its `/talk` route relays. The answer is one-off: a phone frame's `always` is dropped to `false` in `handlers/chat.py`, so a standing "always allow" rule is still written only from the cockpit (D.21). A held peer message (`held.answer`) stays cockpit-only. hai-surface posts the answer to the engine as the cockpit, as it does for the desk, so an always-ask tool (`code`, D.125) can now be approved from the phone.

**Why.** The owner asked (2026-11-12): "yes I want approvals to work from my phone too!" With his own app reaching Talk, a turn asked from the phone often stops on a card he could only answer at his desk.

**Tradeoff.** Cockpit-only approvals were the protection against someone who had taken over one of his chats (D.125): a hijacked WhatsApp or Signal account can start a `@jarvis` turn but not approve its tool calls. That still holds: the phone path is not a chat. It is guarded by his Tailscale login (the door's `OwnerDoor.is_owner`) and the APK's WebView origin, never by a message's text, and the APK holds no secret. What it adds: whoever holds his unlocked phone, or his Tailscale identity, can approve what the agents ask. Any process of his user that reads `~/.config/hai/tokens/phone` could already chat in Talk and can now also answer a card once; that file sits beside `tokens/cockpit`, which approves everything, so this is no new exposure on the box.

**Rejected.** A second factor on the phone (a PIN or biometric per approval): not asked for, and the phone's own lock already gates the app. Letting the phone write `always` rules: a standing rule outlives the moment and belongs to the desk where the policy page shows it.

**Who:** the owner, 2026-11-12.

**Amendment (2026-11-12, notifications).** The owner chose an in-app notification plus a mail fallback, so a card reaches him when he is not looking at Talk. The app notifies once per new approval id while it is hidden (EvolveJarvis `untold`, `notifyWhenAway`). hai-surface `away_mail.py` runs the owner's `approval_command` from `~/.config/hai/away.toml` once per id, after 60 s pending while the desk is idle, with tool and agent only; off by default on every box, read on each pass. It publishes the idle verdict to `$XDG_RUNTIME_DIR/hai/desk.json` so his Claude Code notify hook mails a question on the same clock instead of keeping its own. Rejected: a push service (FCM or a self-hosted ntfy): a Google dependency or a new service, while mail already reaches his phone; a foreground service in the APK to outlive Android's suspension: a permanent notification and battery cost for a case the mail covers.

**Amendment (2026-11-13/14, away and push).** "Away" is now ten minutes without input (`away_after_s` in `away.toml`), not the desk clock's sixty seconds: the owner was mailed twice while sitting at the desk. A day later he still got mails he did not want and no app notification: the Talk socket closed 66 s after he opened it, so the app could not notify the 18:03 approval. He chose a self-hosted ntfy on the tailnet, reversing the push rejection above: `install.sh --push on` (off by default on every box) runs it in Docker on loopback behind `tailscale serve`, deny-all with one `owner` account, and `notify-mail.sh` pushes first and mails only when the push fails. Rejected again: FCM (Google); a foreground service in the APK (Kotlin work and battery, for what ntfy's own app already does).

**Amendment (2026-11-14, the app's own listener).** The owner still wanted the app itself to notify approvals in the background, like any chat app, so the foreground-service rejection above is reversed for approvals: ntfy now carries Claude Code questions only, and `approval_command` is off on his box. A foreground service alone was not enough: Chromium freezes a hidden WebView page's timers after about five minutes even while the process lives (emulator: notified at 180 s, not at 420 s). So the owner APK (1.0.23, EvolveJarvis c107c4be) runs a native listener in the service: its own WebSocket to the door's `/talk`, 30 s pings, backoff to 60 s, approvals only, one notification per id with tool and agent, cleared when answered; the page stops notifying approvals where the listener exists. On the emulator it notified after 420 s in the background and after 6 minutes of forced deep Doze; a real phone's Doze is not yet seen. Rejected: keeping the page awake (`webView.onResume`, visibility dispatch, renderer priority all failed); a battery-optimisation exemption prompt, held back until a real phone shows Doze cutting the link, since a foreground-service process keeps its network in Doze.

## D.129 — One note read approved covers its talk, and a talk that read the owner's notes stays on his computer

**Decision.** Once the owner approves one `vault_read` in a cockpit talk, the engine lets the rest of that talk's note reads through without a card (EvolveJarvis `security/talk_scope.py`, the approval gate). The grant is held in the engine's memory only, so a restart ends it; only `vault_read` is grantable, and an ask raised by taint never rides it. The cockpit names its talk on every engine turn (`x-hai-talk`), and the engine takes that header only from a principal that writes memory (`surface`, `cockpit`), so `@jarvis`, guests and evals never carry a grant. A note read marks the talk `secret`: `vault_read`'s output is labelled secret whole (`BaseTool.output_taint`), the engine keeps the talk's taint keyed by its id, the cockpit saves the mark in the talk file and sends it back (`x-hai-talk-secret`), and `research` joins `web_search` as a secret sink, so with `sink_policy_asks` on either raises a card naming the taint. A later turn in a secret talk whose pick would leave the box (a `cloud:` route, a friend's model, a Claude or cloud tier) runs on the engine's local model instead, with a line in the talk saying so (hai-surface `gateway.run_chat`). The vault tools read the owner's list of vaults from `~/.config/hai/vaults.toml`, so the team vault is searched and read the same way and is just as secret.

**Why.** The owner asked (2026-11-12): "once the talk is authorized to look into the vault it can keep looking at it so long as it's the same session", the sandbox vault counted "as secret the same way", and "once it started looking at the private vault the taint system comes in for research". He said "go ahead" on 2026-11-13.

**Tradeoff.** After a grant, anything that steers the model in that talk (a fetched page, pasted text) can make it read other notes without a card. The secret mark is what keeps those notes from leaving: nothing outbound runs without a card, and no later turn goes to a cloud model. A read the grant let through writes no approval row, only an engine log line and the tool row in the talk. Forced local was chosen by Claude as the safer default; the owner did not pick between it and asking first, and can switch it. Starting `research_private` does not mark the talk, since the model never sees its result; mail and calendar reads to his own accounts are not secret sinks.

**Rejected.** The cockpit answering the second card itself by timing (approve a `vault_read` row that appears during a talk already granted): the rows carried no talk id, so the surface could not tell which turn raised a row, and a card from `@jarvis` or another talk could be approved by mistake. A per-talk store beside `chat_taint`: the conversation's taint already lived across turns there, keyed by the first user message, and its own note asked for a conversation id once one existed, so it was extended instead. A cloud pick in a secret talk raising a card: offered to the owner, not picked.

**Who:** the owner, 2026-11-12 and 2026-11-13; forced local suggested by Claude.

**Amended 2026-12-09.** Every `shared/` pick counted as leaving, so a secret talk picked on the owner's own other box (`shared/hai/local`, its Tiiny) fell back to this box's small local model mid-talk. A box setting `HAI_SURFACE_OWN_BOXES_HOME` (hai-surface `surface.env`) now lets the owner's own boxes, as hai-context's `own.py` marks them (`hai_shared.own`), count as this computer; a friend's model still leaves, and a listing hai-context cannot give counts as leaving. Off by default on every box: another box of someone's may be shared or less safe, so they opt in. The owner, 2026-12-09: "for myself this is my own hai, for others this should be a setting they have".

**Amended again 2026-12-09.** The env flag became a Sharing panel setting, `private_talks` in `sharing.json` (hai-surface `handlers/sharing.py`, read by `gateway._leaves_box` on each turn): `yours` (default) or `friends`. The owner's own boxes always count as this box, for every owner ("we don't need a your other box setting, it is you"), which drops the morning's reason for keeping them off by default. `friends` also keeps a friend's model and is the owner's yes given once: hai-context reads the same key and no longer refuses such a conversation to a friend's model with `private_context`, so the engine's per-answer card does not show (hai-context `Sharing.private_to_friends`). A cloud pick leaves under every choice, and an unreadable `sharing.json` or listing counts as leaving. Rejected: a three-way choice with a separate "this box only" (the owner: his other box is him), and keeping the card under `friends` (he asked to be fine with it). `HAI_SURFACE_OWN_BOXES_HOME` is gone; it had shipped the same morning, so no other box had set it. The owner, 2026-12-09: "there should be a setting to be fine with info being sent to friends, in sharing, and for me it should be on".

## D.130 — The owner's calendar is a secret source, and trusted @jarvis callers no longer get it

**Decision.** `today` (the Morning page's day: calendar events, tasks due, the morning's direction) labels its output secret whole, like `vault_read` (`BaseTool.output_taint`, `background/plugin.py`), and the cockpit counts it among the tools that mark a talk secret (`hai_surface.gateway.SECRET_TOOLS`). A talk that called it therefore gets everything D.129 gives a talk that read a note: a web search or web research asks first, naming the taint, and a later turn whose pick would leave the box runs on the local model. `today` is out of `TRUSTED_TOOLS`, so a trusted `@jarvis` caller never gets it, and a `jarvis.toml` that lists it for them turns the feature off, as for any tool past the vetted set. It still needs no card in the owner's own talks.

**Why.** The owner asked (2026-11-13) that Talk read his calendar "and that be considered a private/secret source, with the web limitations, and not letting friends access it without me approving". `today` already read the calendar, and he agreed it covers most cases, so no new calendar tool was added.

**Tradeoff.** Friends lose the calendar outright instead of getting it behind a card. A per-call card is not possible with a flag alone: the trust dial's bar ("write" in interactive and autonomous) approves a read-class call that `requires_confirmation` asks for, and only `ALWAYS_ASK` beats it, which would make the owner's own talks ask every time too. A card for a friend's call alone needs the approval gate to know the call came from a private agent, which it does not today. The tasks in `today`'s answer are marked secret with the calendar, since one tool returns them together (the planning files left the answer on 2026-11-17: a greeting reread them whole on the box model). The mark comes after the call: in agent mode with a friend's model picked, the turn that calls `today` hands its answer to that model, as a `vault_read` would after its card; only later turns are kept local. Cloud picks run no tools, so they never see it.

**Rejected.** Adding `today` to `ALWAYS_ASK` (a card on every agenda question from the owner himself). A new calendar tool with a wider date range (the owner judged `today` enough). Leaving friends the calendar with a card, until the gate can tell a friend's call apart (not built; offered to the owner).

**Who:** the owner, 2026-11-13; dropping `today` from the trusted set rather than a card was Claude's choice, pending his word.

**Amended 2027-01-01.** Every tool that reads the owner's own data marks the talk, not only `today`, `vault_read` and `past_talks`: mail, chats, contacts, Gmail, Drive, the Google calendar readers and the search over the indexed store (`knowledge_search`, most of whose rows are mail). Since a research run follows a cloud pick, a question asked after reading mail could otherwise go to that cloud model. The mark is the surface's alone: the tools' own output labels are unchanged, so a friend's `@jarvis` call raises the same cards as before. `knowledge_search` also holds Pronis's documentation, and a call does not say which it read, so a question about Pronis answered that way makes the talk private too; the `docs` tool does not. `machine/system/test_private_tools.py` fails when the engine's own list of private tools (`PRIVATE_OUTPUT_TOOLS`) gains one the cockpit's lacks. The owner, 2027-01-01: "fix that for sure".

## D.131 — A trusted @jarvis caller may read the owner's calendar, each time after his approval

**Decision.** `today` is back in hai-surface's `TRUSTED_TOOLS`, and a trusted caller's read of it parks an approval card for the owner every time. The engine names who a managed-agent run answers (EvolveJarvis `talk_scope.begin_agent`, set on every run from the record's `config.private` and `config.asker`, both on the SSE path and the tick path). While a private agent runs, the tool executor sends any tool whose output is secret (`output_taint` SECRET: `today`, `vault_read`) to the gate even though it does not require confirmation, and the gate raises every such row as `secret` and `private`: neither the trust dial's bar nor a remembered "always" answers it, only `security.always_ask_approvers` (the cockpit, and the phone through hai-surface) may approve it, its permission key carries `#private` so an answer about a friend's call is never remembered as one about the owner's, and a typed "yes" on a channel never answers it (`answer_from_channel`). The card's `agent` reads "@jarvis for <chat> (<network>)", from the label hai-surface puts in the agent's config. hai-surface saves `private` in the talk and refuses a turn whose agent's `private` mark no longer matches (`jarvis_turn.check_agent`), since any token holder can edit a managed agent.

**Why.** The owner asked (2026-11-13): "make my friends able to ask for stuff like my calendar but have it need an approval from me". D.130 had removed `today` from friends because a flag alone could not raise a card: with the owner's dial at `write`, the bar approves a `today` call (class `write` by default) that `requires_confirmation` puts to the gate, and `ALWAYS_ASK` would also ask the owner in his own talks.

**Tradeoff.** The card names the chat, which the friend controls (a group's title), so it is a label, not proof of who typed. A friend's turn waits up to the gate's timeout (600 s) for the owner, and the reply goes into their chat only after it. The rule covers the `@jarvis` managed agents; the engine's own channel bridge marks only strangers private and was left as it is. An approved read is one call: the next request asks again.

**Rejected.** `today` in `ALWAYS_ASK` (cards on every agenda question of the owner's own). A wrapper tool for private agents that sets `requires_confirmation` (the bar would still answer it). Marking the friend's row secret through the taint prompt (a taint ask on a covered tool still meets the bar).

**Who:** the owner, 2026-11-13; mechanism by Claude.

## D.132 — The dream harvest drops a finding that is already written down

**Date:** 2026-11-13 · **Files:** `background/dream_ports.py` (`Known`, `known_files`, `embed`, `harvest(covered=)`), `background/dream_tick.py` (`main`), `background/prune_staged.py`, `docs/dreaming.md`

**What.** By 2026-11-12 the harvest (D.60) had staged 1,586 candidate pages in 41 files and none had been promoted; reading them, many restated a CLAUDE.md rule or a memory note that a session had already written. Each finding is now compared with every paragraph of the owner's CLAUDE.md files and rules, Claude Code's memory notes, the memoryfield pages and the candidates already staged, by cosine with the box's embedding server (nomic-embed-text-v1.5, the memoryfield's own embedder). One at 0.75 or above is dropped; one kept joins the set, so its repeat later in the run is dropped too. Paragraph vectors are cached by hash in `dream-known.sqlite3` beside the review directory, so a tick embeds only what changed. `[operator.harvest] covered_score` sets the bar; 0 turns the check off.

**Measured.** 200 random staged candidates against 3,898 paragraphs: 100 scored 0.75 or more; of 28 of those read beside their nearest paragraph, about 25 stated the same fact (the secret-copy rule, the pathspec commit rule, the Tiiny PTY note) and the rest were only near it; 0.70-0.75 held mostly new facts. Plain word overlap could not separate them: at a threshold precise enough to trust it caught 25 of 1,586 and missed paraphrases of the same rule. Run over all 1,586 staged candidates (`prune_staged.py`), 551 were kept, repeats across files counted. A second random 30, read beside their nearest paragraph: of 13 dropped, 10 were the same fact, 2 were only near it, and 1 was wrong (a fake test key matched the secret-copy rule); 2 of the 17 kept were rules already written, at 0.744 and 0.747. Embedding the 3,898 paragraphs took 947 s on the laptop's CPU embedder, once; a finding costs one call after that.

**Rejected.** Switching the harvest off: the owner chose to keep it and drop what is covered. Handing the local model the rules in its prompt: they run to tens of thousands of characters on top of a 20,000-character piece. Dropping the "rule the owner stated" kind from the prompt: a rule stated but never written down would then be lost, and the check removes the written ones anyway. Going through hai-context: it has no embeddings route, and the memoryfield already calls this server directly.

**Tradeoff.** The check judges meaning, so a finding that sharpens a written rule with a new number can be dropped as the same fact. A dead embedding server stops the harvest at that session (the watermark holds), as a dead model does, rather than staging unfiltered candidates. The threshold belongs to the embedder; a different model needs it measured again.

**Who:** the owner, 2026-11-13: "definitely drop those covered already"; mechanism and threshold by Claude.

## D.133 — A harvested fact found again is counted, and the prompt names the trivia to drop

**Date:** 2026-11-13 · **Files:** `background/dream_ports.py` (`Known` sightings, `staged_findings`, `mark_seen`, `HARVEST_PROMPT`), `background/dream_tick.py` (`_harvest_step`, `DreamPorts.seen_again`), `background/prune_staged.py`, `docs/dreaming.md`

**What.** After D.132, the 551 candidates left still held trivia ("Test count increase from 310 to 311", "Issue #401 description length"): nothing written covers it, so the coverage check cannot catch it. Two changes. A finding that repeats a staged candidate is still not staged twice, but the session it came from is added to a `<!-- seen in N sessions: … -->` line under that candidate's title, so the reviewer starts with what recurs; a gotcha that keeps biting turns up in several sessions, trivia once. And the harvest prompt now asks, before keeping a finding, whether an agent on something else next month would act differently for reading it, and names the trivia to drop (test counts, issue numbers, checks that passed, a value in one file, which command ran).

**Measured.** Recounting the original 1,586 with `prune_staged.py`: 550 kept, 67 of them found in two or more sessions (48 in 2, 15 in 3, 3 in 4, 1 in 5). The top twelve read as a mix: real gotchas (Headscale has no HTTPS serve, the owner's data-sharing terms) beside long-lived state that kept coming up (a pre-existing test failure). Recurrence orders the review; it does not replace reading it.

**Rejected.** A second model pass judging each finding (weighed in D.60's follow-up, cf. 2026-11-10): double the calls, and a small model judges no better than it extracts; the owner chose the prompt line instead. Expiring unreviewed one-off candidates, and harvesting only sessions that wrote no memory: offered, not chosen this time.

**Tradeoff.** The prompt line is unmeasured: this box runs no chat model (the owner moved inference to the Tiiny on his other box, and the laptop's model must not load), so its effect on the trivia rate is seen only on the next live tick there. Sightings count sessions by transcript name, so the two parts of a resumed session count once.

**Who:** the owner, 2026-11-13: "let's do 1 and also tell the model to only keep relevant things instead of 4"; mechanism by Claude.

## D.134 — A lane claude run gives up Claude Code's unix-socket block where AppArmor would refuse it

**Date:** 2026-11-14 · **Files:** `background/coder.py` (`USERNS_RESTRICTED`, `claude_settings`)

**What.** Claude Code's sandbox is bubblewrap (files and network) plus a seccomp filter whose only job is to block unix sockets. The filter is applied by a helper that needs a nested user namespace. On a box with `kernel.apparmor_restrict_unprivileged_userns = 1` (Ubuntu 24.04 and later, the owner's laptop), only binaries with an AppArmor profile may open one, and the helper has none. So every Bash call of a lane `claude` run failed with `apply-seccomp: write /proc/self/setgroups ... Permission denied`. That hit the clean-up (sonnet) and any claude coding tier; the read-only judge runs no Bash, and omp runs sit in the lane's own bwrap. Where that knob reads `1`, `claude_settings` now sets `sandbox.network.allowAllUnixSockets`, which skips the filter. Everywhere else the block stays.

**Measured.** Bench cells split7 and split8 (2026-11-13): the clean-up failed after about 6 s both times; in split8 the run monitor stopped it as a repeated_call on its failing `git diff`. A sonnet probe through `run_tier` gave the same error and ran Bash cleanly with the setting on.

**Rejected.** An AppArmor profile for Claude's helper, which would keep the socket block: it needs sudo on every box, and the helper appears to be the claude binary itself re-run under another name, at a path that changes with each Claude update, so a profile would likely cover the whole binary. Leaving it broken meant no claude tier could run a command here.

**Tradeoff.** On such a box, an unattended lane claude run can connect to the box's unix sockets (tmux, D-Bus, sidecar sockets). Files outside the repo and the network stay fenced, and the owner's own interactive sessions already run with this setting.

**Who:** the owner, 2026-11-14: "2 seems safer but 1 seems more feasible, let's do 1"; the knob check, so other boxes keep the block, by Claude.

## D.135 — "Hey jarvis" is spotted in the page, on the device whose microphone hears it

**Date:** 2026-11-14 · **Files:** `hai-voice/web/` (the spotter's browser build and `wake.js`), `hai-surface/cockpit/microphone.js`, `EvolveJarvis/frontend/src/hooks/useWake.ts`

**What.** Saying "hey jarvis" presses the microphone button: the button lights, the recording runs through the same path a press starts, and it ends by itself once the speaker has been quiet for a number of seconds (a setting, 4 s by default), then sends like a second press would. It runs in every interface that has a microphone button: the cockpit, the desktop and Android guest apps, and the guest app opened in a phone browser. The spotter is the one D.3 chose (sherpa-onnx, the same 3.3M English model, the same score 2.0 and threshold 0.1) compiled to WebAssembly and run inside the page, on the device's own microphone. The end of speech is an energy gate in the same script: quiet means the level stays under three times the room's noise floor, measured while armed.

**Why in the page.** Every one of these interfaces already captures audio in the page, and two of them (Android, a phone browser) have no Python and no hai-voice beside them. Run in the page, no audio leaves the device until the wake, which matters most for a guest's phone in a guest's room. One copy (`hai-voice/web/wake.js` and its WebAssembly build) serves both frontends.

**Rejected.** A spotter on the owner's box fed by each device's audio: every armed guest device would stream its room continuously to the owner's laptop over the tailnet, and the owner's box would pay 3% of a core per listener. The Python spotter alone, for the cockpit only: it would have shipped sooner but left every other device without the feature the owner asked for, and been a second mechanism once the browser one existed. Silero VAD for the end of speech: a second WebAssembly module and model for a decision a 4-second window makes robust with plain energy.

**Defaults.** Off on every device until the person turns it on there, because an always-listening microphone acts on its own (hai-os `CLAUDE.md`); the choice is stored per device, since it is that device's microphone. In the cockpit the choice is the box's pick `wake` (the seconds of quiet, absent means off), kept by the gateway in the box's choices file like the speak switch, so it is set from the compose box on that box and never by a code default.

**Known limits.** Recall was measured on synthetic voices (91%); on the owner's real microphone it woke 1 time in 3 (2026-11-14), cause unmeasured; `hai-voice/scripts/wake_sweep.py` tunes it from a recording. Words said straight after the phrase, with no pause, can lose their first word (D.3).

**Who:** the owner, 2026-11-14: "I want the hey jarvis feature live for everyone using this interface ... and work on other devices as well ... once you stop speaking for a bit it finishes ... more like 4 ... make this a setting in the app"; the in-page design by Claude, since he asked not to be asked.

## D.136 — Every scheduled job shows in the Background panel, and a person can add one

**Date:** 2026-11-15 · **Files:** `background/runner.py`, `background/trust.py`, `background/prompt_job.py`, `background/jobs.toml`, `hai-surface/src/hai_surface/jobs.py`, `hai-surface/src/hai_surface/handlers/library.py`, `hai-surface/cockpit/jobs.js`, `docs/background.md`

**What.** The Background panel lists three kinds of job. The runner's jobs, as before. Timer jobs (`timer = "<unit>.timer"`): systemd runs them, the runner skips them, and the panel shows the timer's last and next fire and the service's last result, with Run now and Stop acting on the service; git sync and the Tiiny login check ship as timer jobs. Jobs added on one box, kept whole in its `jobs.local.toml`: a `command` (run by `/bin/sh -c` in `workdir`, the home folder by default) or a `prompt` on a `model` tier (`background/prompt_job.py` through `coder.run_tier`, read-only unless `edits = true`, the answer kept in `~/.local/state/hai/jobs/answers/<job>.md` and its start posted to Activity). They are added from the panel's form or `python -m hai_surface.jobs add`. The check: `jobs.read` names every timer whose unit file is under `~/.config/systemd/user` that no job shows (the scheduler's own excepted), offered with an Add; and a test fails when a `machine/boot/units/*.timer` has no `jobs.toml` entry.

**Why.** git sync ran every fifteen minutes, restarting units, and appeared nowhere in the interface; the owner's website deploy and the Forgejo backup were the same, on box-local timers only `systemctl` showed. A list that only shows what someone remembered to register misses the next one, so the panel checks systemd itself.

**Rejected.** Moving git sync into a runner pass: it restarts units, hai-scheduler among them, and would end the pass it runs in, and it would then wait behind every job of that pass. An on/off switch on timer rows: the installer re-enables HAI OS's own timers, so the switch would be undone; box-local ones are switched with `systemctl`. Synced custom jobs: a deploy or a prompt belongs to the box it was set up on, like the rest of `jobs.local.toml` (D.95). An engine tool to add a job: a model that can add a command job is a prompt injection's way to make the box run anything every day, so `jobs.add` and `jobs.remove` take the cockpit's own principal, and agents use the command line, which needs a shell on the box already.

**Who:** the owner, 2026-11-15: "the git sync we run should be a part of this system hai os actually and show up with the background elements not be invisible ... add a way to add new jobs there as well easily, with any custom prompt or command ... in a way where humans could use that add job thing ... add a check for any jobs that should show up there"; the shape by Claude.

## D.137 — No native Windows port of the full system; Windows gets the guest app

**Date:** 2026-11-15 · **Files:** `docs/windows.md`, `COLLABORATING.md`

**What.** The full system stays Linux-only. Windows is served by the guest app, which already ships as an NSIS installer and borrows the owner's model over the tailnet. A read-only inventory of hai-os, every sidecar and EvolveJarvis found no Windows code path outside the engine and the guest app, and put a native port at two to four months: import blockers (`fcntl`, POSIX signals), 32 systemd units including socket-activated model proxies, 2,158 lines of POSIX shell, the GTK/WebKit cockpit window and tmux terminals, hai-hands' all-Linux backends, D-Bus notification capture, and the bwrap and pasta sandbox the coding lane refuses to run without. `docs/windows.md` holds the table.

**Rejected.** A native port: no one has asked, there is no Windows machine to verify on, and every later change would need a second test matrix. Fixing the cheap blockers ahead of time (a cross-platform lock helper): no requester, and nothing on Windows imports those modules today.

**Tradeoff.** A person who wants the whole system on Windows cannot have it natively. The proposed route for them is WSL2 with systemd, the cockpit in the Windows browser, and the desktop sidecars lost or reduced; about two to three weeks, started only for a named person. On 2026-11-18 the owner made WSL2 the advised route for Windows users ("advise them to use WSL and show how"): `docs/windows.md` now carries the setup steps, untested on Windows; a setup script waits for a first user's report.

**Who:** the owner, 2026-11-15: "look into everything that would need to be done for this to support windows and if it's worth it", then "document this"; the inventory and the call not to port by Claude.

## D.138 — Git sync is switched and re-timed from the Background panel; the box's own timers became panel jobs

**Date:** 2026-11-15 · **Files:** `hai-surface/src/hai_surface/jobs.py`, `hai-surface/cockpit/jobs.js`, `background/jobs.toml`, `docs/background.md`

**What.** A timer job whose shipped entry names `every` (git sync, `every = "15m"`) gets a switch and a period picker in the panel. The choice lands in `jobs.local.toml` like any job setting and takes effect as a systemd drop-in beside the timer (`~/.config/systemd/user/hai-git-sync.timer.d/50-hai-panel.conf`): off is `ConditionPathExists=` on a path that never exists, so systemd skips every start of the timer, the installer's and haictl's `enable --now` included (they exit 0 and leave it inactive, measured on a probe timer); a period is an `OnCalendar=` override out of a fixed list that divides an hour or a day. On this box, the website deploy and the Forgejo backup, which D.136 listed as box-local timers, were moved into `jobs.local.toml` as command jobs (start time, period, gates, switch), and their systemd timers were disabled.

**Why.** The owner wanted git sync, HAI OS's own, controllable from the panel, and the two box-local jobs working like the others there. The drop-in answers D.136's reason for having no switch: the installer re-enabling the timer no longer undoes it.

**Rejected.** Git sync as a runner job: it is the path every fix reaches a box by, so a broken runner would also stop the sync that would repair it, and on a box nobody watches (a relative's) that would go unnoticed. Teaching install.sh and haictl to read `jobs.local.toml` before `enable --now`: two readers of the setting to keep in step, where the condition is enforced by systemd itself. A free-form period: an `OnCalendar` step that does not divide the hour or day fires at uneven gaps. A switch on every timer row: other timers are the owner's own units or pulled in by `hai.target`, where a switch here would either do nothing or fight the target.

**Who:** the owner, 2026-11-15: "would be neat if the sync was actually fully controlable from here as it's something from hai os yeah and for these to be converted to actually working with this interface"; picked "Timer + panel settings" over a runner job; the drop-in mechanism by Claude.

## D.139 — The news job reads web pages as well as feeds

**Date:** 2026-11-15 · **Files:** `background/prospect_news.py`, `background/prospect_sources.py`, `docs/prospects.md`

**What.** A news source of kind `page` or `browser` is now read by `prospect-news`, which used to keep only `rss` and skipped any other kind without a word. The page is fetched the way the events job already fetches it, and the HTML parser that turns it into text now also records each link's own anchor text. The headline links (four words or more, the first 30 in page order) become items with no date, graded like any feed item. A link wrapping a whole card gives its first line of two words or more as the title and the rest as the summary; a card of two links to one address (image, then "Learn more") is read by the text between them.

**Why.** D.87 left news to feeds only, so a site with no feed could not be followed at all. A page source marked for news was accepted by the panel and then never read.

**Rejected.** Reading the links back out of the flattened `[href]` text: that text puts a line's earlier words in front of an anchor, so "Short teaser. About us" read as a headline. A model pass that pulls the items out of the page, as the events job does: it would cost a model call per page and per run, where a headline link is plain code. Skipping a page whose hash is unchanged: the hash is written before grading, so a run that fails at grading would hide that page's links for good.

Reading every short link ("Learn more") by the text since the previous link: tried on four pages, it turned LWN's in-article links into fragments and Anthropic's date links into titles; the same-address rule kept DeepMind's 25 headlines and none of that noise.

**Tradeoff.** A page link has no date, so on its first read a listing's 30 links all count as new, old articles included; after that only links `news.json` has not graded in 60 days come back. A site whose headlines are not links (LWN) gives poor items and is better added by its feed.

**Measured** (2026-11-15, laptop, `ctx-any-local`, a copy of the state with Anthropic, Mistral and DeepMind as news pages): the first version clipped 7 of 8 from the pages, but titles ran the card's label and teaser together ("Product Le Chonk brings…") and DeepMind gave 0 items; the card split and the same-address rule were added after it.

**Who:** the owner, 2026-11-15: "yeah let it read page and browser"; the link-based shape by Claude.

## D.140 — A friend may be let pick any model on a lent box; the swap waits for the owner's absence and is undone

**Date:** 2026-11-15 · **Files:** `hai-context/src/hai_context/boxes.py`, `hai-context/src/hai_context/guests.py`, `hai-context/src/hai_context/own.py`, `hai-surface/src/hai_surface/handlers/sharing.py`, `hai-surface/cockpit/sharing.js`, `docs/sharing.md`

**What.** A friend whose `sharing.json` entry carries `"pick_models": true` (a tick on their row in the Sharing panel) is offered every chat model installed on a lent box, not only the loaded one. Their pick swaps the box's model only while nothing of the owner's runs or waits there and he has not used the box for `swap_idle_s` (600 s); otherwise they get 503 `owner_busy` and the loaded model keeps answering. Everything that ran before, speech and image models included, is saved to `~/.local/state/hai/box-swapped.json` and put back once the friend has been quiet `swap_restore_s` (300 s), or at once when the owner sends a box chat or an `any-local` job. A model listing does not put it back.

**Tradeoff.** Rejected: swapping at any time (the owner's next request lands on the friend's model or waits for a reload), and leaving the friend's model loaded (the owner's `any-local` jobs would run on it, and a big model's load leaves the Tiiny's speech models evicted). The put-back costs a reload of a minute or two the next time either side asks.

**Who:** the owner, 2026-11-15: "add an option for the friends share settings to let some of them select a model that isn't currently selected on the tiiny", then "only when box idle" and "put yours back"; on for the two friends with no daily cap. The mechanism by Claude.

## D.141 — A friend's lent model is a bench-only tier: the coding lane never offers it

**Date:** 2026-11-15 · **Files:** `background/coder.py`, `background/tiers.toml`, `hai-surface/omp-hai-models.yml`, `hai-context/src/hai_context/remotes.py`, `hai-context/src/hai_context/app.py`

**What.** hai-context answers the model name `any-shared` with the first model a remote in `remotes.json` lends at that moment (`RemoteLane.first`), or 503 when none does; the tier `any-shared` carries that name, so no friend is named in a tracked file. A tier with `bench_only = true` is never in `Catalogue.offered()`, so no planner and no model picker sees it, and no role, rung or selection order names it (a test enumerates the shipped catalogue). A run that names it still uses it: a bench plan's lane, or `--planner`/`--coder`. It exists so the owner could bench Qwen3-Coder-Next with a friend's Qwen3.8-27B as planner.

**Tradeoff.** Rejected: an ordinary tier (every unblocked tier is offered to the planner, so the owner's everyday coding runs could have sent his code to a friend's computer), and `blocked` (the bench's `pin` refuses a blocked tier). Not decided here, and put in front of the owner: whether a friend's model should ever serve his real coding runs, what code may leave, and how a guest door's daily cap and 4096-token answers fit a planner.

**Who:** the owner, 2026-11-15: "you can use a friend's 27B qwen with it if available", then "bench-only" when asked, and "I need to handle this proper". The mechanism by Claude.

## D.142 — Several calendars are copied, each chosen on Home with "Copy into"

**Date:** 2026-11-17 · **Files:** `hai-surface/src/hai_surface/calendars.py`, `hai-surface/src/hai_surface/calendar_mirror.py`, `hai-surface/cockpit/calendars.js`, `hai-surface/src/hai_surface/handlers/pages.py`, `docs/prospects.md`

**What.** The `calendar-mirror` job (D.106) copied one calendar per box, set by `HAI_CALENDAR_MIRROR_*` variables. Now each iCal calendar on Home may carry a pairing (`copy_into`: account, server, calendar name) chosen from a **Copy into** select on its row, which lists the calendars of the CalDAV accounts added on Home (their names are recorded at each fetch). The job copies every pairing each run. Its state is kept per pairing (`{"version": 2, "pairs": {"<source id> <account> <calendar>": {account, server, calendar, names}}}`), so a pairing stopped, retargeted or whose source was removed has its copies deleted on the next run, and one pairing's run can never delete another's copies (the flat map of before would have). A pairing that fails does not stop the others; the run then fails, naming it. Only an iCal calendar can be copied: a CalDAV one already lives at its provider, and copying it into the same account would show it twice. The env setup is migrated on a box's first run: written onto its source's entry, the old flat state moved under that pairing with its etags, so the live Ingram copy is not rewritten; afterwards the variables are ignored.

**Tradeoff.** Rejected: a list of pairings in `jobs.local.toml` (smaller change, but a file a person edits by hand, on a box a friend may run). Open: a pairing set on two boxes makes both write the same copies; harmless (each one's 412 is retried with the current etag) but wasted, and not refused.

**Who:** the owner, 2026-11-17: wanted his Luma feed in his main GMX calendar beside the Ingram copy, "let's just generalize the calendar copying", and picked the Home choice over a config file. The mechanism by Claude.

## D.143 — The blueprint's "default" is what a fresh install runs, and it points at the reasons instead of restating them

**Where:** `docs/hai-os-blueprint.html` (`tag:'default'`, `why`, the `HAI OS default` preset, the Ask an AI button), `hai-surface/src/hai_surface/library.py` (`ask`), `hai-surface/cockpit/reader.js`, `docs/plans/2026-11-18-blueprint-defaults-and-ask.md`

**What.** `tag:'default'` on a blueprint option meant the August 2026 plan's pick; it now means a fresh HAI OS install runs it, audited on 2026-11-18 against `install.sh`, `engine_config.keys()`, `hai.target` and `jobs.toml`. Picks that ship off or not at all became `alt` (among them Rive, Pipecat, open-connector, Claude Code, conductor, Perplexity, IMAP, Matrix, the Inspect and eval suites, dreaming, Timeshift and restic); hai-surface, hai-voice, Nemotron and the engine's own stores became `default`; seven options were added for what ships and nothing described (memoryfield, the docs index, the coding lane, SearXNG, the scheduler and its jobs, hai-research, git_sync). Each default carries `why`: D-numbers and library page ids only, shown as links in the inspector, and a test fails on one that resolves to nothing. The page opens on the `HAI OS default` preset; `This box` stays for what this composition adds. Ask an AI turns the build on the plate into Markdown (each choice, its gaps, its pointers, the defaults it departs from) and hands it to the Terminal panel's ask agent through a file the gateway writes, or downloads it outside the cockpit.

**Tradeoff.** Rejected: writing an explanation per default into the page, which would restate `DECISIONS.md` and the docs and go stale beside them. The options' older prose followed the same day on the owner's go: each option is one line (what it is, and for a non-default why it is not the pick), the per-option fact line and research paragraph are gone, and each part's research panel keeps one line for the field, what no product gives and the open question, linking the vault research note that holds the full text; the `Built here · 2026-09-06` lines went too, since the pages each part links describe this box. A test fails on an option over 200 characters or on research text coming back. Rejected: keeping the long text in the tooltip only, which still restates the notes. The panel's August gap and open-question lines were then checked against this repo the same day: answered ones dropped (each answer cited to a D-number or file in the audit kept beside the vault research notes), and what remains is labelled "Not built yet (checked 2026-11-18)" and "Still open". Ask an AI and the day plate moved to a footer row at the plate's bottom left, under the drawing, where the presets cannot push them out of view; beside them a note names the page an AI system builder, the side panel opens on "Build your own AI system", and the plate's title reads "Your AI system", so a reader arriving cold knows what the page is for. Rejected: the buttons and note laid over the drawing's corner, which covered the robot at narrower widths. Full screen, an icon at the footer's right end (the owner's preference over a text button in the toolbar), shows the plate alone (a class that fills the window, real full screen on top when the browser grants it), so it also works in the cockpit's frame. Open: `OJ RouterPolicy + llmfit` stays the router default by name although llmfit ships nowhere; what routes is hai-context, which its `why` points at.

**Who:** the owner, 2026-11-18: asked for the defaults to match what the interface actually chose, each explained, the blueprint pointing at documentation rather than repeating it, and a way to send a selection to his AI chat asking what it would take to build. The audit, the tag changes and the mechanism by Claude.

## D.144 — The agent browses the web with the engine's own Playwright tools; clicking and typing always ask

**Date:** 2026-11-18 · **Files:** `EvolveJarvis/src/openjarvis/tools/browser.py`, `EvolveJarvis/src/openjarvis/security/approval_policy.py` (`ALWAYS_ASK`), `machine/install/engine_config.py` (`ENABLED_TOOLS`), `machine/install/install.sh` (step 3), `machine/sync/git_sync.py` (`EXTRAS`, `browser_stale`), `docs/talk.md`, `docs/trust.md`

**What.** The Talk agent is offered the six `browser_*` tools the engine inherited from upstream OpenJarvis (navigate, extract, accessibility tree, screenshot, click, type), driving a headless Chromium through Playwright. Reading is free; `browser_click` and `browser_type` set `requires_confirmation` and join `ALWAYS_ASK`, so every click and keystroke parks a cockpit card that no dial bar or remembered "always allow" answers. Every box gets the engine's `browser` extra and the headless Chromium from `install.sh`; a box that installed before this catches up on the next git_sync tick, because `.venv/.hai-browser` (the Playwright version whose Chromium was downloaded) differs from what the venv holds. No restart is needed, since the tools import Playwright on each call; a failed download leaves them erroring and is retried next tick (`git_sync.browser_stale`). The SSRF guard refuses loopback, LAN and tailnet addresses, for the address the tool is given only.

**Why.** On 2026-11-18 the owner asked why HAI OS built by hand what AgenticSeek (a local Manus-style agent) already had. The comparison found most of HAI OS outside AgenticSeek's scope, and its one missing part, a browser agent, already present in the engine, registered but never offered and its Playwright never installed.

**Tradeoff.** Rejected: forking AgenticSeek's Selenium browser agent, a second browser mechanism beside the engine's own; all six tools unasked, as AgenticSeek runs them, since a model talked into it by a page could submit a form; read-only tools only. Open: a redirect or a clicked link is not re-checked by the SSRF guard.

**Who:** the owner, 2026-11-18: "let's integrate the part we're currently missing that it has"; chose "read free, act asks".

## D.145 — On the box, "hey jarvis" is a background service on a microphone that is never a Bluetooth headset

**Date:** 2026-11-19 · **Files:** `hai-voice/src/hai_voice/wake_service.py`, `hai-voice/src/hai_voice/devices.py` (`pick_source`), `hai-surface/src/hai_surface/handlers/speech.py` (`ask`, `sense.listening`), `machine/boot/units/hai-wake.service` · **Amends:** D.135, for the owner's box only

**What.** `hai-wake.service` runs `python -m hai_voice --wake-service` from hai-voice's `.venv-live`. It spots the phrase with D.3's spotter on `parec` pinned to the first microphone that is not a Bluetooth headset (the laptop's own before a USB one), records until the quiet the owner picked in the cockpit's "hey jarvis" choice, and sends the utterance to hai-surface as `voice` frames ending in `ask: true`. The gateway transcribes it and asks it in the live talk, so the reply is spoken by the box (the avatar window when no page is open). While any utterance records, every page and the orb show listening (`sense.listening`, offered, never logged). The cockpit no longer spots the phrase itself; the guest apps keep D.135's in-page spotter. Off holds no microphone. `HAI_WAKE_ARGS=--source <node.name>` in `~/.config/hai/wake.env` names another microphone, a headset included.

**Why.** The page's spotter stopped when the cockpit was hidden, and it recorded from the default source. With a Bluetooth headset connected that is the headset's microphone, and WirePlumber's `bluetooth.autoswitch-to-headset-profile` switches the headset from A2DP to HFP, which paused a video playing through it (2026-11-19, omarchy). WirePlumber switches only when a capture stream links to a `bluez5` source, so a stream pinned elsewhere never triggers it, on any headset, and calls keep the switch.

**Rejected.** Turning autoswitch off for every device: calls would stay on A2DP with no microphone. Pinning the source from the page: a browser cannot reliably name a PipeWire node. A second listening loop beside `VoicePipeline.hear`: the service reuses it with a transcriber that asks the gateway.

**Known limits.** The mic is cleaned by WebRTC echo cancellation (hai-voice fb5803d) against the monitor of the first hardware output that is not Bluetooth, pinned like the mic (bf66430; virtual nodes skipped since e226830): an unpinned reference followed the default output, held a connected headset's A2DP stream open and stopped what the owner's phone played through multipoint earbuds (2026-11-23). A microphone plugged in later is picked at the next setting change or restart. A false wake ends after the quiet seconds with nobody speaking, but a continuous voice (a TV) records until the gateway's 4 MB cap.

**Who:** the owner, 2026-11-19: "the wake word needs to work even when I'm not in the cockpit ... make it so the wake word always records from the mic ... can't we just make it so this specific thing never turns on autoswitch for any device whatsoever?"; chose the hai-voice service, one voice turn answered by the avatar, the first non-Bluetooth microphone with other devices possible later.

## D.146 — No native macOS port; a Mac runs HAI OS in a Linux VM, and the installer picks the VM's architecture

**Date:** 2026-11-19 · **Files:** `docs/how-to/run-hai-os-in-a-vm.md` ("On a Mac"), `machine/install/model-backend.sh`, `machine/install/companions.py`, `COLLABORATING.md`

**What.** The full system stays Linux-only, as D.137 decided for Windows. A Mac user runs the headless Linux guest of the VM guide. On an Apple-silicon Mac that guest is aarch64, so the model installer takes upstream's `ubuntu-arm64` llama-server build (its sha256 pinned from the release's own digest) and `companions.py` plans no x86_64-only asset on an aarch64 box: it prints a "no pinned aarch64 build" note instead of unpacking a binary that cannot run.

**Why.** A native port was sized at one to two months by extrapolating D.137's inventory (systemd, the bwrap coding-lane sandbox, hai-hands, D-Bus notifications and the GTK cockpit window have no macOS equivalent), with no Mac to verify on and no requester. Before this change the installer fetched x86_64 binaries on any box, so the VM route would have ended with a local model that could not start.

**Rejected.** A native port (D.137's reasons). Pinning arm64 builds of Syncthing, omp and Claude Code now: each needs its own checked hash, and all four are optional companions. Serving the guest from a llama-server on the Mac's Metal GPU: plausible through a box entry, never tried.

**Known limits.** Not walked on a real Mac: the arm64 asset is covered by a stubbed dry run, not an install. The guest has no GPU, so the local model runs on the CPU.

**Who:** the owner, 2026-11-19: "let's just point mac ppl to the linux vm on the mac and to run hai os in a vm handling their specific mac case right".

## D.147 — A shared memoryfield page names its Forgejo account, never the box

**Date:** 2026-11-20 · **Files:** `hai-context/src/hai_context/memory/memoryfield.py` (`_forgejo_login`, `write`, `_commit`), `hai-context/README.md`

**What.** A page written to the shared repository carries no `host:`, and its `author:` is the login the box pushes that repository as, read through `git credential fill` for the `forgejo` remote with prompts off. Its commit is made under the same name with a `<login>@noreply.forgejo` address. A local page (generated, never shared) keeps `host:` and `author:` as D.35 set them. A box with no stored credential writes no `author:` and commits as its git identity.

**Why.** D.35 and D.52 stamped the hostname and the Unix username on every page, so every shared page told every box that pulls it the name of the box it came from; the commits carried the box's git identity, a personal email included. The Forgejo account is already shown on every push to everyone with access, so it reveals nothing new, and it names the person, which is what D.52 wanted `author:` for.

**Rejected.** An opaque per-box id: stable but meaningless to a reader, and one more thing to set up per box. Dropping both fields: a collaborator could no longer tell whose page it is without the git log. Rewriting the pages already out: the writer's rebase is safe only because each commit adds or removes its own file (D.52), and an edit of every existing page breaks that; it waits for the owner's word.

**Who:** the owner, 2026-11-20: "can't you make memoryfield use the forgejo identity simply instead of saying the machine name?"

## D.148 — A GPU transcription lease is kept while clips keep coming

**Date:** 2026-11-21 · **Files:** `hai-context/src/hai_context/gpu_speech.py` (`send`, `_lease`, `_give_back`, `_idle`), `hai-context/src/hai_context/config.py` (`whisper_keep_s`), `hai-context/docs/ARCHITECTURE.md`

**What.** When the Whisper worker does not fit beside the chat model, the card lease it takes is held, with the worker warm, until no clip has arrived for `whisper_keep_s` (default 30 s). Then the worker is stopped and the card given back, as before.

**Why.** Hypers' HyperMeet sends a live-caption clip every ~11 s. With the card's chat model awake (the unit's Nemotron 3 Nano 4B; the door's `local` label names the Tiiny's 27B, which first misled this entry and its commit message), every clip took its own lease: wait for in-flight work, unload llama-server, cold-start the worker, transcribe, stop it. Measured from the work laptop through the door on 2026-11-21: a 9 s clip took 13.7 to 24.7 s and a 1 s clip 7.8 to 15.4 s, and clips sent together were served one after another (10, 19.5, 28 s). Captions fell further behind the speakers all meeting.

**Rejected.** Sending clips in parallel from the page: the door serialises them, so it buys nothing. Falling back to OpenRouter when the door is slow: Hypers sends to the cloud only when the own server does not answer, and a meeting is the owner's data. A smaller Whisper model that fits beside the chat model: worse Dutch, and the owner chose large-v3-turbo.

**Cost.** For the length of a meeting the owner's chat on this card waits in `Gate.clear` and guests stay queued; the `local` model answers from a box first, so chat on the Tiiny is untouched.

**Known limits.** Unit-tested with a faked card. 35 min after the push a 9 s clip still took ~18.5 s through the door, and whether the restart had landed, or which target heard the clip, cannot be read from outside: the door says neither. Nothing unloads the card model once woken unless the cockpit's "load when needed" is on (`hai-llama-proxy.service`).

**Who:** the owner, 2026-11-21: "if the computer is available it should run the transcription on it and make sure it goes fast enough".

## D.149 — Many machines serve many models; pooling one model across laptops ships as an off-by-default kit

**Date:** 2026-11-22 · **Files:** `docs/plans/2026-11-22-fleet.md`, `docs/research/2026-11-22-distributed-inference.md`, `machine/boot/units/hai-rpc-worker.service`, `machine/boot/units/hai-llama-server.service` (`LLAMA_RPC_ARGS`), `docs/how-to/pool-laptops.md`

**What.** HAI OS scales by many machines each serving a model, reached through hai-context's existing lanes (own nodes, friends' doors, boxes), with load-aware choice between nodes, a plain OpenAI server as a box, and a planner that runs independent tasks at once on different models (the plan's chunks 2 to 4). Pooling several laptops' memory into one model is premade but off on every box: llama.cpp's own `ggml-rpc-server` as a worker unit bound to loopback, and an empty `--rpc` argument on the head box's `llama-server`, so the pooled model is that box's `local` model and every lane reaches it unchanged.

**Why.** Pooling adds capacity, never speed: llama.cpp RPC over 10 GbE halved decode on a 72B (11.1 to 5.9 tok/s, third-party benchmark), and 1 GbE is slower still. It pays only for a model no single machine fits, such as a dense 27B (about 16 GB at 4-bit) on two 8 GB laptop GPUs. The owner will not run it himself (his laptop has no Ethernet port, and the Tiiny runs a 35B MoE from RAM at about 24 tok/s) but wants it ready for someone who will. llama.cpp RPC is the binary every box already installs, keeps hai-context the only router, and rides the tailnet for the authentication it lacks.

**Rejected.** superfluid (basecompute): it replicates the model on every node and does not split it. Mesh-LLM: closest second, with discovery and NAT traversal, but a second router beside hai-context and a patched llama.cpp. exo: CPU only on Linux. distributed-llama: tensor split, CPU and Vulkan, 2^n nodes. A `pool/` lane in hai-context: the head box's own `llama-server` already is the lane.

**Constraint.** No model-facing tool may add a box, add a pooling peer, start a model server or move weights; only the owner's config and the cockpit write them. Anthropic's Frontier Red Team (2026-10-12) had GLM-5.2 copy itself across eight machines using pipeline-split inference on cheap devices and expects a ≤30B model to reach that level by the end of 2026.

**Known limits.** The kit is proven on one box over loopback only; no two-laptop speed has been measured on HAI OS. The worker has no auth of its own: the tailnet policy rule in the how-to is what keeps it from shared-in guests.

**Who:** the owner, 2026-11-22: "let's not build pooling I'm not going to use myself but make it not too hard for someone else to pick up the laptop pooling by already having it partly or mostly premade for them".

## D.150 — Which model may take which kind of work is a measured table that hai-context enforces

**Decision.** A request that says what kind of work it carries (`x-hai-kind`, D.84's vocabulary: code, research, reasoning, human, memory) is served only by a model cleared for that kind. The clearance lives in one table, `hai-context/src/hai_context/modeltier.py`, next to the size each model already has there, and the owner's `~/.config/hai/capabilities.json` overrides it. `any-local` passes over a model that is not cleared; with none left, the request is refused with a reason rather than answered badly. Every completion names the model that answered, so the coding lane's ledger records the real model instead of the route (`any-local` was one record for the laptop's 4B and the Tiiny's 35B).

**Why.** The owner, 2026-11-22: the laptop's Nemotron 4B can take only small, broken-down tasks and should never be asked to code. The coding ladder's first rung was `ctx-any-local`, which on a laptop with no box is that 4B, and its record was mixed with the Tiiny's. Enforcing in hai-context reaches every caller (lane, jobs, Talk) through the one proxy they already use.

**Rejected.** Estimating per task how much intelligence it needs with a model call: a model's opinion of fit is the least reliable number in the lane (D.83), and the kind plus the measured record already say it. A second kind vocabulary for capabilities: the persona kinds are reused. Clearing a model automatically from bench results: the bench prints the line, the owner applies it.

**Known limits.** A model the table does not list is cleared for everything (`tier_for`'s rule: unknown never guesses small), so a new small model must be added before it is safe. A caller that sends no kind is not checked.

**Who:** the owner, 2026-11-22: "we also need something to evaluate the intelligence required for a given task, or we can also just know from testing which model is capable of doing what"; scope chosen: every model user.

## D.151 — A model judges the owner's models on request, and research may escalate for it on public pages only

**Decision.** The Local model panel's "Judge my models" action runs `machine/bench/estimate.py` as a transient user unit: code gathers the facts (this computer's memory, graphics and disk, each box's device and storage, every listed model with its size, kinds, rule and measured rates, the cloud routes), `hai-research ask --no-save --where web` researches each model once with the picked model, and one call to that model through hai-context returns a verdict and proposed kinds per model, which code checks (only listed models, only the five kinds, a bounded verdict) before writing them to `~/.local/state/hai/model-estimate.json`. The panel shows them; the owner applies each with one press, and nothing is applied on its own. The default model is the `reason` route (DeepSeek V4 Pro). For a cloud model, hai-research gains `HAI_RESEARCH_ESCALATE` (`reason` or `cheap`, the purposes the research token may already escalate for): every model call of that run escalates, and a run that names any place but `web` is refused in code. The defaults the panel shows without a verdict are a code rule: each kind has a smallest size a model must name (code 24B, reasoning 14B, research, human and memory 3B), Lucy is research only and embedding models take nothing; a model whose every kind a larger model in the fleet also takes is marked as a fallback, without changing routing.

**Why.** The owner, 2026-11-23: the defaults put his small local models on work they should never do, some models are pointless next to the rest of his fleet, and he wants a model to research each one and say what his hardware and fleet can do ("yeah it may use cloud models", "default estimator I'd put deepseek V4 pro"). Until now only the critic escalated, and only search results reached it (D.83), so that the cloud never sees a local place's text; public pages about public models carry nothing private, and the refusal of any non-web place keeps that line.

**Rejected.** Letting the verdict set the switches: a model's opinion of fit is the least reliable number in the lane (D.83, D.150), so it proposes and the owner applies. Stripping a smaller model's kinds whenever a larger one in the fleet has them: it would send work to the paid cloud whenever the box is away, so the fleet-relative judgement is a mark, not a rule. A synthesis on the local model with only the verdict in the cloud: the owner asked that the picked model do the research.

**Known limits.** The cost shown before starting is a ceiling from the route's prices and a fixed token guess; the ledger records the real cost. Research is web-only, so a model with little written about it gets a thin digest. The size floors are not measured yet.

**Who:** the owner, 2026-11-23, Local model panel redesign (fleet plan chunk 10).

## D.152 — Features not everyone needs are addons, declared by a manifest and offered from a marketplace

**Decision.** A fresh install runs only the core (engine, hai-context, the hai-surface shell, the background runner, doctor, policy, memory). Messages with @jarvis, voice with hey jarvis, events and news, hai-money, hai-research, hai-hands, the morning brief and some senses become addons. Each addon is a repo carrying a `hai-addon.toml` that names its blueprint slots and declares what it contributes: panels, jobs, engine plugins and tools, units, setup steps. An addon may also override a core panel or job by id. Core reads the enabled addons through `machine/addons/addons.py` in place of today's hardcoded lists (`install.sh` REPO_LIST, `hai.target`, `index.html` sections, `jobs.toml`, `engine_config.py` PLUGIN_MODULES, the gateway's PYTHONPATH). The catalogue is an index file in hai-os. The marketplace opens as an overlay with an Addons tab and an Apps tab, where Apps are the existing companions. Some addons are on by default and can be switched off. Plan: `docs/plans/2026-11-23-addons-marketplace.md`.

**Why.** The owner, 2026-11-23, preparing for release: the base install should carry only the core, with the rest offered alongside the companions, and contributions should be easy while still fitting the blueprint. Declared seams also keep the code clean: four tests guard them (core never imports an addon, every manifest validates, core boots with zero addons, enabling and then disabling an addon leaves no trace).

**Rejected.** Free code patches into core, because they break on every core update and give no blueprint guarantee. A separate marketplace repo or a public registry for now, to be revisited at release.

**Known limits.** The community tier (installing from any git URL) is not built yet. Overrides make a conflict between two addons possible; it is refused at enable time.

**Shipped (chunk 6), 2026-11-23.** Voice is an addon (`hai-voice`, catalogue row `voice`, off by default) that contributes only the wake unit and the hey jarvis choice in the composer; hai-voice stays in the core clone list because Talk's speech, `hai-whisper` and the `voice-transcribe` job use it, so the git_sync `hai-wake` row stays and the unit file's change reaches the restart through the addon's `inputs`. `adopt()` runs per addon off `addons-seen`, and a new catalogue key `adopts_apps` adopts an addon when a companion app is installed, so a box that had Voice keeps the wake word on and is told it stays on. The cockpit hides the wake choice while the addon is off, from the `addons.read` rows it already receives.

**Shipped (chunk 7), 2026-11-23.** Messages is an addon (`hai-texting`, catalogue row `messages`, off by default, `from_core`). It carries the Matrix server, Cinny and bridge units, the Messages dialog and `/matrix` socket, `@jarvis`, the install and setup steps, the weekly bridge update and the doctor row. Core reads it only through hai-surface's `chats.py` registry and four new manifest keys (panel `place`, `[sync]`, `[[doctor]]`, catalogue `adopts_config`); with the addon off the cockpit shows nothing and logs no error. A box whose `~/.config/hai/messages` reads `own` or `friend` adopts it on its first sync; `apply` repoints the unit, instance and `hai.target.wants` links the pull leaves dangling, so a running bridge is never stopped. **Tradeoff.** git_sync no longer holds a hai-surface restart for a running bridge install: the install is idempotent and the addon's sync re-enables the bridges each tick. The install hook runs after unit linking and a failing step no longer aborts the install.

**Shipped (chunk 9), 2026-11-23.** The marketplace is an overlay panel in the cockpit; enabling an addon clones its checkout, then runs `apply.sh` in a terminal tab, which asks before restarting the gateway. See `docs/marketplace.md`.

**Shipped (chunk 5), 2026-11-23.** money, research and hands are addons (research and hands on by default, money off); a manifest gained `[install] script`, the hook `install.sh` runs for each enabled addon, which took over the hands pygobject check, the money `npm ci` and the per-repo `uv sync`.

**Shipped (chunk 4), 2026-11-23.** Events and news are the first extracted addon (`hai-prospects`, catalogue row `prospects`, off by default). The static panel seam could not carry a panel with server calls, so the manifest gained an optional `[surface] handlers` table and hai-surface imports those modules at startup into the same handler table, after core's (a collision with a core kind or a kind open to every token is refused, a failing import is skipped); the addon imports core, never the reverse, and core's Morning page reads suggestions through a provider registry. Chunk 7's messages will reuse this seam.

**Who:** the owner, 2026-11-23: "a marketplace where everyone could contribute to it (sort of like plugins) … the addons would still need to fit within the blueprint".

## D.153 — Google connects through the owner's own Google app, on his engine as in the guest app; connectors carry a trust badge

**What.** The engine reads the Google OAuth client the guest app embeds (`~/.config/hai/google-client.json`, named by `OPENJARVIS_GOOGLE_CLIENT_FILE` on `hai-gateway.service`), so on the owner's box and in his friends' guest apps Google is one "Sign in with Google" covering Gmail, Drive, Calendar, Contacts and Tasks. Anyone else makes their own Google Cloud project, following `docs/how-to/connect-google.md`. A new chat offers three cards, Mail, Calendar and Files, until each is connected. The Data Sources page hides connectors that cannot work on the box's OS (iMessage, the Apple apps) or whose card does not match its backend (WhatsApp, Outlook). Every other card carries a badge: **Tested**, **Beta** or **Needs your own app**. Plan: `docs/plans/2026-11-23-connectors-onboarding.md`.

**Why.** An audit on 2026-11-23 found that only Email (IMAP), Upload and Hacker News had ever run live. Every Google connector was complete but needed each user to make a Cloud project. The owner, 2026-11-23: "I don't mind 100 user and 7 day limits. I guess that for someone who is not me or a direct friend they'd have to make their own google cloud project, just document how to go about that."

**Rejected.** Publishing a verified HAI OS Google app: `gmail.modify` is a restricted scope, so verification needs a paid security assessment, and the app would run under the owner's name. Calendar over CalDAV through the mail login: it does not reach Google accounts. Showing every card and adding badges only: a card that can never connect stays a trap.

**Known limits.** The owner's app is in Testing: at most 100 named test users, and each sign-in lasts 7 days. A Google token saved before this change has no record of its granted scopes, so it still reads as granting all of them.

**Who:** the owner, 2026-11-23.

## D.154 — A box model can be removed while the box is busy, unless something needs it

**Decision.** Removing an installed model from a model box (the Local model panel's **remove**) is refused only for a model something needs: the model running there, one a tier of `background/tiers.toml` or an enabled job names (by `model`, through such a tier, or in a setting such as `LLM_MODEL`), one a queued or running clearance benchmark runs, and one a long job's busy declaration names. A busy declaration (`POST /v1/guests/busy`) may now carry `models`; one without them still blocks every remove on its box, as before. The bench runners declare theirs: `plan.py` the box models its tiers name, `clearance_bench.run` the models it still has to bench plus the ones it will put back. The remove takes the box's slot at the front of the queue (`BoxLane.slot`), so it waits for the request being answered and its rest, and can never delete a model a request is starting.

**Why.** On 2026-11-23 the owner pressed remove on Qwen3.8-27B while an agentic bench chain held the Tiiny for hours on Qwen3.6-35B-A3B. hai-context refused because a job had declared the box busy, although nothing used or needed that model. The owner, 2026-11-24: "it should be possible to delete in those circumstances if not used and not needed for any jobs."

**Rejected.** Dropping the busy check outright: a clearance bench loads each model it benches in turn and puts back what ran before, so a model idle now can be needed an hour later. Reading the catalogue's `status` alone to tell whether a request is starting the model: the only values seen are `downloaded` and `running`, and what the box reports while it loads a model is not known; the slot settles it instead.

**Who:** the owner, 2026-11-24.

## D.155 — Talk's tools menu switches engine tools off per turn; a tool's guidance lives in its own description

**Decision.** Talk's heading starts with a **tools** menu listing every tool the engine's chat agent offers (read from `/v1/info`), each with a tick box, plus all on and all off. The names switched off are the box's choice, kept beside the speak switch (`surface/model.json` key `tools_off`), and every engine turn sends them in `x-hai-tools-off`. The engine (EvolveJarvis `talk_scope.TOOLS_OFF`, read in `ToolExecutor`) leaves those tools out of what the model is offered and refuses a call that names one anyway. What the model is told about when and how to use a tool sits only in that tool's own description, so a tool switched off takes its guidance out of the prompt with it: the tool paragraphs of `SOUL.shared.md`'s "What you are running on" (research, notify, code, docs, system_status, mail, the broken-thing flow) moved into those tools' descriptions, which already held most of it, and SOUL now names no tool. The menu files the tools in the groups the engine reports (`BaseTool.group`, a `/` path such as `Google/Calendar`, set once on each Google family's base class; any other tool falls back to its `spec.category`), and a group's box switches every tool under it, so all of Google or only its calendar goes off in one click.

**Why.** The owner, 2026-11-24: a selector "to turn all of them off or on and that to automatically add or remove the relevant bit of information for said tools that goes into the agent's prompt", and a better organised, shorter SOUL. The tool description is already the one text that travels with a tool; a second copy in SOUL is what would have to be added and removed.

**Rejected.** Tagging SOUL paragraphs per tool and stripping them per turn in the engine: a second mechanism for what the tool's description already does, and a SOUL that keeps growing with each tool. Narrowing `[tools] enabled` in the engine config: a restart per click, and every caller loses the tool, not just Talk. Hiding the tool from the offer only: a model can still name a tool it saw earlier in the talk, so the executor refuses it too.

**Who:** the owner, 2026-11-24.

## D.156 — A room bot is pinned to its vaults; the owner's `vaults.toml`, never the agent, says which it reads without a card

**Decision.** A room bot (`hai-texting/docs/plans/2026-11-24-room-bots.md`) runs the `@jarvis` turn behind its own Matrix account and creates its managed agent with `vaults = [...]` in its config. The engine sets that list per run (`talk_scope.VAULTS`, cleared by every `begin_agent`), and hai-research's `vault_find` and `vault_read` refuse any vault outside it. A `vault_read` skips its approval card only when the tool's `skips_card` says so: the agent is pinned, the vault named is in the pin, and the owner's `vaults.toml` lists it in `cardless`; the private vault never. Taint asks are never skipped this way.

**Why.** The owner, 2026-11-24: a bot in the hyper team room of his test server that can use only the sandbox office vault, with no card on its reads (the room's people already share that vault). Any holder of an engine token can create a managed agent, so a pin in the agent's record must not be what grants a cardless read; the permission sits in a file only the owner writes.

**Rejected.** Cardless reads keyed on the agent record alone (any token holder could mint one). A card on every read (the bot stalls whenever the owner is away; he chose against it). A per-talk grant like the cockpit's (the first read of each conversation would still wait on him). An E2EE bot client such as maubot: the room is not encrypted, and the @jarvis path already does the rest.

**Who:** the owner, 2026-11-24.

## D.157 — The morning brief stays inside hai-surface as an addon, and the optional senses adapters stay inside hai-senses

**Decision.** The morning brief and the mail rating are the addon `morning` (default on): its manifest, job and code sit in `hai-surface/addons/morning`, and the catalogue row names that subfolder with a new key `path` instead of a repo of its own. The ActivityWatch poller, the file watchdog and the D-Bus notification monitor are the addon `senses-sources` (off in a fresh install): manifest and the three units in `hai-senses/addons/sources`. A box that ran either keeps it: `morning` is adopted unless the box switched the `morning-brief` job off (`adopts_unless_off`), `senses-sources` is adopted on every box that has not seen the row (`adopts_all`), and `apply` repoints the unit links the pull leaves dangling, as for messages. The machine-vitals adapter, the ingest door, the channel and the plugin stay core.

**Why.** Read from the code on 2026-11-24. Nothing in core needs the three adapters: the cockpit's Time spent tile and the AFK gate for background jobs ask ActivityWatch's own server on `:5600` (`day.py`, `background/observe.py`, `adapters/dream_gate.py`), so the adapter units are not what they read; the engine's briefing reads the context files `active_window`, `activity`, `system`, `workspace` and `network` through `read_context`, which skips a file never written, so the briefing is shorter with the addon off and nothing errors. The machine adapter stays because the status panel reads its `machine` file. A box with no desktop, no ActivityWatch or no wish to have its notifications and watched folders sent to the engine's context has no use for the three, and the notification monitor is the one source the messaging docs say must never reach a cloud model, so off by default is the safer start. The morning brief rates private mail with a model and writes a text, which not every user wants; with it off the Morning page has no Important group and no error.

**Rejected.** A repo per feature (the owner creates repos, and neither has more than a folder of code), and deriving adoption from `systemctl` state (core would read the init system to decide what is installed). Making the adapters core and the units conditional on ActivityWatch being installed: the notification monitor and the watchdog would still run on a box nobody asked.

**Known limits.** The Time spent tile and the AFK gate need ActivityWatch running, whether or not the addon is on; the addon only adds its events to the engine's context. `senses-sources` follows the hai-senses branch (no pin), so its manifest and the units change with git_sync's pull.

**Who:** the owner, 2026-11-24 (morning brief stays in hai-surface); the senses split is Claude's reading of the code, suggested by Claude.

## D.158 — Companion installs run in the background and keep themselves current; no terminal tab installs anything

**Decision.** The `companions` and `addons` terminal kinds are removed. The setup card's Save and install, the terminal's "download into ~/.local/bin" offer and the Marketplace all send the gateway's one background companions run (`marketplace.py`), whose state the card and the button show. `git_sync.py` heals ticked companions each tick after `addons_stale`: a missing one is installed and an outdated one updated by a detached `hai-companions-heal` unit, so a tick never waits on a download; `install.sh` updates outdated companions without asking and names anything that did not finish. A failing app is retried at most hourly (`companions-heal.json`), a sudo-only app is never attempted. `companions.sh` takes a `flock` (`companions.lock`) on a real run, so the heal, the Marketplace run and a run by hand never install together; the Marketplace run waits behind a heal and says so.

**Why.** A terminal tab asked the owner to watch a download and answer questions that no longer exist, and another box (a friend's) never opened it, so a missing or stale companion stayed that way until someone noticed. Other boxes heal on the next sync tick or install run, as this repo's rule for other boxes requires.

**Rejected.** Healing inside the tick (a 10-minute download inside a 600 s oneshot unit); a lock file as a marker without `flock` (stale after a crash); retrying a failed app every tick (a broken release URL would hammer the server and bury the sync line). Retrying a failed addon install hook from the tick: the hook needs `UV` and `PYTHON_PIN` from `install.sh`, so it is retried by the next install run instead.

**Known limits.** A failed addon install hook waits for the next `install.sh` run. The heal runs only on a box under `hai.target`. The first heal after a failure waits out the hour even if the cause was fixed a minute later; the Marketplace's run is the immediate retry.

**Who:** the owner's plan (9f of `docs/plans/2026-11-23-addons-marketplace.md`), built by Claude.

## D.159 — A companion an addon needs is installed by switching the addon on, not ticked apart

**Decision.** `requires.apps` in an addon manifest means "installed with the addon". `addons.py` enable and switch tick each required app that is not ticked, through `companions.py`'s `choose` (the one writer of `~/.config/hai/companions`), instead of refusing; each addon row carries `missing_apps` and `download` (the summed sizes, "1.7 GB" for Voice) so the card says what the switch downloads, and hai-surface's `change` queues the install of each missing app so the card shows its progress. The Voice companion row stays in the table (the sync tick's heal reads ticked rows from `companions.py read`) but carries `"addon": "voice"`, so the Companions tab does not list it; the AI apps carry `"section": "ai"` and are listed apart.

**Why.** The owner, 2026-11-25: the Voice engines (Kokoro, Whisper, Silero, 1.7 GB) belong to the Voice addon and are not a separate companion to find and tick first.

**Rejected.** Keeping the refusal and asking the owner to tick the app in the Companions tab first (two switches for one thing, and the refusal sat on the addon card with no way to act on it there). Marking the voice row `offer: False` (it would drop out of `read`, and a ticked voice app would stop healing).

**Known limits.** Switching the addon off leaves the app installed and ticked (unticking never uninstalls). A required app id the companions table lacks refuses the enable.

**Who:** the owner, 2026-11-25, built by Claude (chunk 9g-A of `docs/plans/2026-11-23-addons-marketplace.md`).

## D.160 — A room bot searches the web, and a vault read in the same answer refuses the search outright

**Decision.** `web_search` joins the tools a room bot may list (`hai-texting` `room_bot.TOOLS`) and its default list. It reaches the box's own SearXNG. The taint already in place does the gating: `vault_read` labels its output secret, so a `web_search` later in the same answer hits the sink policy. For a run that answers someone else (`talk_scope.asker()` set, a room bot or a trusted `@jarvis` caller) the engine now refuses that hit with no card, instead of asking the owner (EvolveJarvis `ToolExecutor`); the owner's own talks still get the D.129 card. Each bot message starts a fresh answer, so a question that never touches the vault searches freely.

**Why.** The owner, 2026-11-25, after a collaborator asked the team-room bot a question it could only answer from the web: research "should only be blocked when it has been tainted with info from the vault", and otherwise the bot "should still have some internet access".

**Rejected.** Keeping the card for bots: the owner is rarely watching a team room, so the answer would stall for up to 10 minutes and then be denied anyway; he said blocked. Giving bots `research`: it writes a page into the owner's wiki and returns before the run ends, so the room never gets the result. The browser tools: `browser_navigate` is not a taint sink, so a URL could carry vault text out unchecked.

**Who:** the owner, 2026-11-25; tool choice (web_search only) by Claude.

**Amended 2027-01-02: the owner can lift it for a bot he names.** `[security] web_unrestricted_askers` in the engine's config lists run labels (`"bot axela"`) whose `web_search` and `research` skip the sink policy, with no refusal and no card, whatever the run read: a note, the room or personal data. Empty by default on every box. The owner asked for it for his Matrix and Belfry bots, whose web search ended for the whole thread after one read. The cost he takes: words from the team's notes or the room can leave in a query, and someone in the room can talk the bot into it. Rejected: a key in `bots.toml` carried by the agent's record, since any holder of an engine token can create an agent (D.156); lifting it for every run that answers someone else, which would open trusted `@jarvis` callers too, whose runs can read the owner's calendar.

## D.161 — Trusted `@jarvis` callers and room bots search the web, and their `research` waits for its findings

**Decision.** `web_search` and `research` join the tools a trusted `@jarvis` caller and a room bot may have, and their defaults; the owner's own `@jarvis` gets `web_search` and `research` too. In a run that answers someone else (`talk_scope.asker()` set), hai-research's `research` tool no longer starts a background run that writes a wiki page: it runs the CLI the guest door lends (D.107), `ask --no-save --no-critic --where web`, waits for it (3 pages per place; 600 s normal, 1800 s extended, since a page took about two minutes on the local models), and hands the digest and cited findings back to the answering model, which decides how to use them. Its model calls go to `any-local` with `HAI_RESEARCH_ESCALATE` cleared, one lent run at a time per engine; a second is refused and the model answers without it. Its output is stamped EXTERNAL like any web result. The D.160 refusal covers it: after a vault or calendar read in the same answer, `research` is refused with no card. The owner's own `research` and `research_private` are unchanged.

**Why.** The owner, 2026-11-25: trusted `@jarvis` "can also have the web", and research "could be useful", but the AI that answers should "use research as it sees fit to give its answer" rather than the person starting a research run directly.

**Rejected.** The owner's background run for them: it writes a page into his wiki from someone else's question, can read his code and docs, and ends the turn before any finding exists, so the chat never gets the answer. Calling hai-context's guest `Researcher` over the door: a second hop through the guest login for a run the engine can start itself; the CLI and its flags are the one shared mechanism, and the twenty lines that format the findings are restated (`plugin.lent_answer`, mirroring `guest_research.answer`). `local` as the model: on a box whose own llama is off (this laptop, 2026-11-25) every call 422'd.

**Who:** the owner, 2026-11-25; the lent CLI, `any-local` and the one-at-a-time lock chosen by Claude.

## D.162 — On KDE the window runs natively on Wayland, placed and kept above by KWin scripts

**Decision.** On KDE Plasma 6 Wayland the always-on window no longer goes through XWayland. It runs as a native Wayland client, and a KWin script loaded over D-Bus (`hai-surface/window/kwin.py`) does what the X11 hints did there: keeps it above, borderless and out of the taskbar, gives the focus back to the window that had it when it maps, moves it to its anchor, and reports its frame and each screen's work area back to the window. Hyprland keeps `hypr.py`; any other Wayland compositor still gets XWayland.

**Why.** The owner, 2026-11-25: the window is "incredibly smooth on Omarchy" and rough on the Galaxy Book. Through XWayland at the desktop's 1.875 scale WebKit drew on its shared-memory renderer, so every frame took a CPU copy; natively it scales and composites like on Hyprland.

**Rejected.** `gtk-layer-shell`: a system package on every box, and a layer surface sits outside the normal window stack Plasma manages. Keeping XWayland with WebKit's GPU renderer: the copy at fractional scale stays.

**Who:** the owner, 2026-11-25 (option A, "make sure it's clean code"); the script mechanism and its checks chosen by Claude.

## D.163 — The handbook and the blueprint are cockpit pages, and Share saves either as one offline file

**Decision.** The handbook (`docs/HAI-OS.html`) is an HTML fragment in a small fixed vocabulary (one `article.doc` of `section[data-label]` blocks, links to library pages by `data-doc`), rebuilt element by element from an allow-list by `hai-surface/cockpit/docpage.js` into the reader's own DOM and styled by `docpage.css` on the cockpit's tokens, so it follows the four themes. The blueprint's tables moved out of its page script into `docs/hai-os-blueprint.json` (library kind `blueprint`), drawn by `cockpit/blueprint.js` and `blueprint.css` in the Marketplace's Blueprint tab and in the reader. Both pages have a **Share** button: the cockpit builds one standalone HTML document (the theme's tokens as resolved at that moment, the page's stylesheet, and for the blueprint its module, data and current selection) and the gateway's `library.share` (cockpit-only, at most 4 MiB, a page kind only) writes it to the desktop's download folder under a name it chooses; `library.reveal` opens that folder. The handbook was rewritten for a stranger (what it does, privacy, how it fits, sharing, getting started, why), linking each subject's library page instead of restating it; the blueprint is the page for someone changing HAI OS. A whole HTML document such as the guest guide still opens in the sandboxed frame. Plan: `docs/plans/2026-11-25-native-doc-pages.md`.

**Why.** The owner, 2026-11-25: both pages looked foreign (their own light theme, Google Fonts, a sidebar shell) and were slow, since every open sent the whole file over the socket into a new `srcdoc` browsing context and fetched three Google fonts on an opaque origin; he wanted them in the interface's style, faster, refreshed to today's system, and shareable "more or less in their current version".

**Rejected.** Keeping the frames and restyling the pages' own CSS: a frame cannot follow the theme switch, and the font and context cost stays. Rendering the fragment with `innerHTML` and a sanitiser: the allow-list rebuild needs no dependency and drops anything outside the vocabulary by construction. Publishing a share link: the owner chose a file, which needs no server and leaks nothing until he sends it. The page window cannot download, so the gateway writes the file.

**Who:** the owner, 2026-11-25 ("native, staged"; "standalone .html file"); the vocabulary, the share format and the rewrite by Claude.

## D.164 — "Any shared" picks an own box when free, else a friend's, per request

**Date:** 2026-11-26 · **Files:** `hai-context/src/hai_context/remotes.py`, `hai-context/src/hai_context/app.py`, `hai-surface/src/hai_surface/choices.py`, `docs/sharing.md`

**What.** The header's **Shared** group starts with `shared/any`. hai-context resolves it on every request over the same listing the menu shows (`lent_first`): one of the owner's other boxes by its `local` while nothing waits on it and no busy-until is declared (read over all its rows, one gate per box), else a friend's model free in that sense, else an own box, else a friend's. Nothing lent is a 503; it never falls back to this laptop's card. The listing carries a `shared/any` entry naming where it would go now, so the cockpit shows it without a second copy of the order. Under the `shared/` prefix every cockpit path a shared pick takes (agent and completion modes, research, the keep-at-home rule for secret tools) carries it unchanged.

**Tradeoff.** Rejected: widening D.141's `any-shared` (its bench tier exists to reach a friend's model, and an own box first would bench the wrong one); least-busy across everyone and own-box-always (owner's choice); falling back to the laptop (owner: say so, answer nothing). Cost accepted: each request lists every own and friend door once (up to `LIST_SECONDS` when one is offline), as `any-shared` already does; a turn resolved to an own box is still treated as leaving for the secret-tools rule.

**Who:** the owner, 2026-11-26 ("any model under shared that would then use either a friend's or mine or another if available"), the order and the no-fallback chosen from options; the mechanism by Claude.

## D.165 — Chat triggers beyond @jarvis, trust per person, Mysterium tools

**Date:** 2026-11-26 · **Files:** `hai-texting/surface/hai_messages/jarvis_live.py`, `jarvis_watch.py`, `jarvis_turn.py`, `background/myst.py`, `background/plugin.py`, `EvolveJarvis/src/openjarvis/security/approval_policy.py`, `docs/jarvis-mentions.md`, `docs/talk.md`

**What.** A bridged chat message may start with `@jarvis`, `@claude` or `@axela`. `jarvis.toml` gains `[people.<label>]` tables: `ids`, `can` (the words that person may use) and `tools` (at most the trusted tools plus `myst_status`/`myst_restart`). `@claude` is a turn whose only tool is `code`, told to call it once with the read-only `ask` runner; `code` is always-ask, so the owner sees the exact task on a card, and for someone else's run the plugin refuses any runner but `ask` and any folder but an empty guest folder, before the card. `@axela` is the `@jarvis` turn on the model in `[axela] model`, which must be a `box/` id. `myst_status` and `myst_restart` manage a Mysterium node in Docker; `myst_restart` is in the engine's ALWAYS_ASK.

**Tradeoff.** Rejected: a list of callers per trigger (the owner asked for trust stated per person); a Claude tab for `@claude` (nobody watches a tab from a phone, and `ask` answers in the reply); rewriting a guest's folder after the card (the card would show a folder other than the one that runs); a cloud model for `@axela` (chat text stays on the owner's computers; only an approved `@claude` task leaves them).

**Who:** the owner, 2026-11-26 ("have the trust for ppl state who they can call, have @claude which starts a claude session about that specific question, @axela which calls the heretic model, and allow my family to use @claude"), the card for a trusted `@claude`, `@axela` with his tools for him and research for the others, status/logs/restart behind a card and his family's `@jarvis` reaching it chosen from options; the mechanism by Claude.

## D.166 — The owner's request cuts a running background call, and his failed requests try again

**Date:** 2026-11-26 · **Files:** `hai-context/src/hai_context/gate.py`, `boxes.py`, `hai-texting/surface/hai_messages/jarvis_live.py`, `hai-surface/src/hai_surface/handlers/agents.py`, plan `docs/plans/2026-11-26-owner-first-on-the-box.md`

**What.** A request authenticated as `evals` or `scheduler` counts as background on a box even without `x-hai-priority: background`. When an owner request arrives while a background call is running, hai-context closes that call and answers it `503` with `Retry-After` and code `owner_first`; the owner's request is sent next. This amends D.127's gate, where "a running one is never cut". A failed `@jarvis` turn runs again in its own talk after 1, 5 and 15 minutes before it is announced as failed, and a research run that failed because hai-context did not answer starts again once.

**Why.** On 2026-11-26 an overnight Terminal-Bench run held the Tiiny until noon. Its calls carried no background header, so they reached the box as owner requests, and one call ran up to 30 minutes. The owner's `@jarvis` turns timed out on their context decision, his research run failed after 730 s with no sources, and nothing tried again. He said "the system should handle stuff failing" and chose to cut the running bench call over only queueing ahead of it.

**Tradeoff.** A bench cell whose call is cut loses that call: benches run slower and noisier while the owner works, and each benchmark's harness decides what a stopped call means for its cell (Harbor's Terminus-2 retries it). Retrying a failed `@jarvis` turn costs up to three more turns on the box for a failure that was not passing. Rejected: queueing the owner ahead without cutting (he could still wait one 10 to 30 minute call); cutting only calls past a time limit (more settings for the same outcome, offered and not picked); asking each bench to send the header (every new bench would have to remember it, and the overnight one did not).

**Who:** the owner, 2026-11-26 ("wdym I resend them, the system should handle stuff failing", "also handle the conflicts"); cut-and-retry picked from options; the principal rule and the retry schedule by Claude.

**Amended 2026-11-26 (evening).** The cut is a setting, `sharing.json` `owner_first`, shown in the Sharing panel as "your requests stop a running background job on a model box". It is off by default on every box and on in the owner's own config. He asked: "this should be an option in the sharing settings not an always skip for owner always right but keep the option on for me". Off, a running background call finishes first, and background requests still wait behind the owner's before they start, as D.127 had it. Why off by default: a cut acts on its own and throws away up to ten minutes of a job's generation, so another person's box must not get it without choosing it.

**Amended 2026-11-26 (night): a person waits only part of the box's rest.** The box rests as long as it worked (D.127, rest_ratio 1.0), and that rest came before everyone's next request, the owner's too: at 18:24 his request cut a 26.5-minute bench call and then likely waited until 18:51, so the cut saved him nothing. He chose to keep the rest for heat, since he runs the box all day and it feels warm, but not to wait it all: "I would have some proportionality but not as long as the thing ran, especially not if you're asking for it to be available, it can wait more of that time after answering you or another user". So a person (the owner, or a guest) waits `person_rest_ratio` of the rest, at most `person_rest_max_s`, never less than the pause. They go ahead of background requests still resting, and the part they skipped is added to the rest after their request, so the box's total rest is unchanged and only moves later. Both are `boxes.json` keys. Without them a person waits the whole rest, so no other box changes; the owner's own box has 0.2 and 120, numbers Claude suggested that he can change. Rejected: no rest before a person at all, since that lets a long job and a person's request run back to back on a box that runs warm. Also rejected: a ratio with no cap, since a fifth of a 70-minute call is still 14 minutes. Unmeasured: the box reports no temperature, so whether this rest is enough is a guess (D.127). A rest under way is now also kept across a hai-context restart (hai-context 927eeaf), and a background request still waiting for the box when the owner asks gives way before it is sent (c5bae2e).

**Amended 2026-11-27: the owner's request may swap the model a job holds.** A bench held the Tiiny on Qwen3.6-35B and declared it busy until 19:05; three `@axela` turns asking for the heretic 27B were answered 404 "is not loaded", since the cut above only reaches a call on the model asked for and a box running another model was never stopped for an owner request (amendment of 2026-11-11). The owner: "it should swap the model yeah but that should be another option right since it slows things down a bit". So `sharing.json` `owner_swap`, a second Sharing switch, off by default on every box and on in his own config: an owner request (never a background one) to a box that a job declared busy (`Gate.busy_until`) and that runs another chat model stops it and loads his. The swap is recorded in `box-swapped.json` like a friend's (D.140), marked `by: owner`: his further requests keep it instead of putting the job's model back first, `restore_all` before an `any-local` route leaves it, and `_restore_when_quiet` loads what ran before once he has not used the box for `swap_restore_s`. A box no job declared busy is never swapped, since its model may be one he chose himself. **Tradeoff.** The job's calls fail with "not loaded" from the swap until the put-back, and each swap costs a load of a minute or two on both sides, plus any speech model a big load evicts (put back too). Rejected: folding it into `owner_first` (he asked for a separate option, since it slows a job much more than one cut call); swapping any running model on an owner request (his own pick would be undone by his next `@axela`). **Evidence.** hai-context `tests/test_box_owner_swap.py` (5 tests; three guards each broken once turned them red).

**Amended 2026-11-28: the owner's request swaps whatever runs, and `owner_swap` is on by default.** The bench of the day before declared the Tiiny busy until 14:50 from its estimate and never renewed it; it still ran at 14:52, so an `@axela` turn for the heretic 27B got 404 "is not loaded" twice until the declaration was renewed by hand. The owner: "nothing matters compared to owner requests". So the busy declaration no longer gates the swap: any owner request (never a background one) for a model the box is not running stops what runs and loads his, recorded and restored after `swap_restore_s` as before. `owner_swap` now reads on unless the file says `false`, on every box. **Tradeoff.** A model he picked himself is swapped out by his own later request for another one, and put back once he is quiet. Rejected: renewing the bench's declaration per cell (the gap stays wherever a job forgets or overruns, and a job the owner ran by hand declares nothing). **Evidence.** hai-context `tests/test_box_owner_swap.py` (the no-declaration case and the default, both seen red first); `test_box_lane.py`'s "never stops another running model" test removed as the rule it held.

**Amended 2026-11-29: a cut call waits behind the owner instead of failing.** A cut answered `503` with `Retry-After: 60`, and a cut stream ended with an error frame. Tested against omp 19.1.0 (the coding lane's and the bench's agent) with a fake box: it retried the `503` after the `Retry-After` wait, but ended its run on the frame, whose wording its retry classifier does not take as transient. The exchanges held 57 cuts since D.166: 34 answered `503` before anything was sent, and 24 streams cut after their headers, 12 of them before any frame. The owner: "it can queue it behind my chat but if another one of my chat comes it takes priority again". So `BoxLane.chat` sends a call cut before it answered anything again: it waits at the gate (`background_start`) until no owner request runs, and is cut and waits again each time he comes back. Its caller only waits longer, and its exchange rows still show each cut. A stream cut after its headers ends with a frame worded `503 service unavailable` and typed `server_error`, which omp replays while it has shown nothing of the turn (a partial tool call included), and its replay waits at the gate the same way. Not covered: a stream cut after it showed text ends the agent's turn, since omp never replays a turn whose text it showed. Rejected: holding a background stream's headers until its first frame, so every pre-content cut could be resent here (it moves the wait for prompt processing onto every background caller's header timeout); resending a cut stream with its partial reply as a prefill (the Tiiny's support for it is unknown, and a partial tool call cannot be continued that way); wording the frame as a dropped connection so omp continues after shown text (it would misreport the cause). **Who:** the owner, 2026-11-29 (the quote above); the omp tests, the frame wording and the rejected options by Claude.

**Amended 2026-12-10: a background call can wait until the owner's whole job is done, and every coding-lane run is background.** A meeting transcription and drafting job on the Tiiny sends one request per piece, and a coding run started by hand shared the box with it, one request each, because only a run started as a scheduled job (`HAI_RUNNER_JOB` set) sent the background header; a run started from a terminal or by a Claude session competed as the owner. Two changes. Every lane run now marks its omp requests and its `ctx` calls background, whoever started it. And `sharing.json` `background_wait` takes `turns` (the default, as before: a background call goes in the gaps between an owner job's requests) or `absolute`: a background call also waits until no owner request has started or ended for `OWNER_HOLD_S` (120 s), a timer wakes it when the hold ends and a new owner request restarts the hold, so a sequential owner job, which leaves gaps of seconds to a minute while it works locally between pieces, finishes before background work gets a turn. A background call already running is still cut when the owner arrives (`owner_first`), and under `background_yield` `nobody` there is no hold. The owner: "even if a coding run is going this needs to take priority, is it shown in the jobs? the way it should happen is that if a job is higher in priority than another they don't do one turn of one then one turn of the other (make it a setting) but for me I want absolute priority, fully do the more priority one first". Rejected: a per-request priority alone (it keeps the one-each interleave the owner objected to), and a hold counted from the owner's request start only (a long request would end it while the job is still going). **Who:** the owner, 2026-12-10 (the quote, the setting, absolute for his box); the hold length and the two-value setting by Claude.

## D.167 — A first-run tour, cued by gold around the face, replaces the Marketplace opening by itself

**Date:** 2026-11-26 · **Files:** `hai-surface/cockpit/tour.js`, `tour-steps.js`, `tour.css`, `marketplace.js`, `hai-surface/src/hai_surface/handlers/speech.py` (`tour.say`), plan `hai-surface/docs/plans/first-run-tour.md`

**What.** The once-per-box first-run claim (`marketplace.intro`, `~/.config/hai/marketplace-intro`) no longer opens the Marketplace. It lights a cue instead: a gold ring turning around the face and a "New here? Take the tour" chip, kept across reloads until the tour is taken or dismissed. Clicking the face or the chip starts a welcome tour of 14 steps (the face, the four pages, the main document and the library, `COLLABORATING.md`, edit layout, the Marketplace's three tabs, the engine and the models). Each touring panel (Terminal, Trust, Talk, Local model, Sharing, Background, Memory) has its own tour, started by a play button left of its "?", and every tour is in the palette. Each step's words are fixed text, written into the live talk as the box's message through `tour.say`, and read aloud while Talk's speak switch is on.

**Why.** The owner asked for a walkthrough a new user hears from the AI: "make sure it doesn't start before you open the interface and it doesn't start agressively either, somehow some element should really attract your attention to start it", with "obvious gold moving stuff around the avatar". Mid-build he made it "per panel and replayable", because the coding panel alone has much to explain (omp-hai, coder, openjarvis).

**Tradeoff.** The Marketplace is no longer seen on first open unless the tour is taken; the setup card's Marketplace button and the tour's own steps carry it. The cue is the only element on the page that moves, and only until it is answered (it holds still under reduced motion). Rejected: starting the tour by itself (the owner wanted an invitation); narration written by the model (ENGINEERING.md: a model may oversee a run, never be needed for it); one long tour covering every panel (the owner's per-panel change).

**Who:** the owner, 2026-11-26 (the trigger, the cue, the narration into Talk, per-panel and replayable); the step texts, the card's placement and the gold by Claude.

**Amended 2026-11-26 (show, then open).** The owner, after taking it: "when you talk about something important like the hai doc you should make the next step be that doc", "you're put into the addon thing without being shown the +", the edit mode "should have a bit of a tour as well", "if the intention is they click that should be clearly written out", and "make sure a new arriver gets the tour". So a step that rings a control (`press`) says "Click it, or press Next", a click on that control moves on, and the next step does what it does: the name opens the handbook, the face the library, the menu button the menu, the pencil edit mode, the + the Marketplace. Edit mode gets five steps of its own (move and resize with the description line, the ×, the + on an empty cell, the page strip, fit and restore), also replayable as the `edit` tour; the welcome runs 23 steps. The cue is now one file per box, `~/.config/hai/tour-done`, written when the welcome is taken or dismissed and asked by every page on connect (`tour.state`); `marketplace.intro` and its claim file are gone. The old claim was taken by whichever page loaded first, including the always-on window's hidden one, only once setup showed nothing blocking, and was already spent on every existing box. Rejected: letting the ringed control's own click run as well as advancing (the menu button toggles, so menu-then-step would close it again); a cue kept in each browser's storage (a second browser would light it again after the tour was taken).

## D.168 — The claude-hai tab carries the owner's full shared setup, through flags on the person's own Claude Code

**Date:** 2026-11-26 · **Files:** `hai-surface/src/hai_surface/terminals/claude_profile.py`, `terminals/tmux.py`, `terminals/table.py`, `hai-surface/terminals.toml`, `hai-memoryfield/claude/install-plugins.sh`, `machine/install/install.sh`, plan `docs/plans/2026-11-26-claude-hai-full-setup.md` · **Amends:** D.49

**What.** The cockpit's claude-hai tab used to load only this repository's project configuration, while `hai-memoryfield/claude/install-profile.sh` built the owner's full setup into a configuration folder of its own, also called claude-hai. Now the tab loads that full setup and keeps the person's normal `~/.claude`, with one login and its sessions where the cockpit already reads them. At every spawn, `claude_profile.apply` builds two files: a `--settings` file (the profile's `settings.json` with its hook paths rewritten to the checkout, and the cockpit's own `claude_hai_settings.json` laid over it) and an `--append-system-prompt-file` (the profile's `CLAUDE.md` plus `rules/memory.md`). An unreadable profile stops the tab with the reason. `install.sh` installs the profile's plugins with `install-plugins.sh --unenabled`, which installs at user scope and then restores the person's own `settings.json`, so their plain `claude` enables none of them.

**Why.** The owner: "claude-hai should get my full setup, those two things should be the same", without a second login, and "make sure it's not the case" that a new box breaks it.

**Tradeoff.** The tab reads the profile at every spawn: a pull reaches the next tab, and a broken profile stops it. The profile's `CLAUDE.md` is a template, so its "Who You Work With" section shows placeholders. Rejected:

- Running the tab with `CLAUDE_CONFIG_DIR` set to the profile: a second login per box, and sessions in a folder that Past sessions, resume, agent spend and self-compact do not read.
- Copying the profile's settings into this repository: a second copy that drifts.
- Installing plugins at project scope: Claude Code loads a plugin only from a user-scope record or one for the folder the session starts in.

**Verified.** A Sonnet subagent tested on a throwaway home with no credentials copied. The settings build, all 28 hooks exit 0, the rules reach the session, `--append-system-prompt-file` carries the prompt in interactive mode (a quote came back, and was absent without the flag), and an interactive tmux tab starts. Then, on a fresh home, `install.sh`'s plugin step followed by the first claude-hai start loaded all 10 plugins in hai-os and 9 in another folder; plain `claude` loaded none, and the person's settings were unchanged. A box that installed HAI OS before this gets the plugins on its next install run.

**Who:** the owner, 2026-11-26 (one claude-hai, the full setup, no second login, a new box must work); the flags, the rewrite and the install-then-restore by Claude.

## D.169 — A short `@jarvis` request reads the chat's earlier messages without asking the model

**Date:** 2026-11-28 · **Files:** `hai-texting/surface/hai_messages/jarvis_live.py` (`needs_context`, `DECIDE`, `SHORT_WORDS`, `DECIDE_TIMEOUT_S`), `hai-texting/scripts/jarvis_context_gate_check.py`, `docs/jarvis-mentions.md` · **Amends:** D.125

**What.** D.125's gate asks the local model, given only the caller's line, whether the request needs the chat's earlier messages. A request of eight words or fewer after its trigger now reads them without that call; a longer one is still asked, with a question that says yes for a request pointing at something it does not say itself. The call waits up to 120 s instead of 30, and a "yes" wrapped in quotes or stars counts.

**Why.** A trusted caller's ambiguous questions got "no", so the answer ran without the messages they pointed at, looped on `system_status` 18 times and posted reasoning as its answer (2026-11-28, Qwen3.6-35B on the Tiiny). Measured with the check script on invented requests: the old question said no to 11 of 11 ambiguous ones; the reworded one still to 7 of 11 (self-contained ones stayed no, 9 of 9). Under a bench's load the call took 60 to 181 s, past the old 30 s, where a timeout reads as no. The owner: "in those cases it's also good to look at the surrounding messages".

**Tradeoff.** A short request now hands the model the last messages of the chat, other people's lines among them, which widens D.125's injection channel for short requests; they stay marked as data and on the owner's computers. Rejected: a better prompt alone (still 7 of 11 wrong) and always reading the chat (drops D.125's narrowing for every request).

## D.170 — An addon brings its companion apps and suggests others, both known before it is cloned

**Date:** 2026-11-28 · **Files:** `machine/install/companions.py` (rows `actual`, `thunderbird`), `machine/install/companions.sh` (`post_actual`, `post_thunderbird`, `.tar.xz` unpacking), `machine/addons/addons.py` (`suggests_apps`, `brings` and `suggests` in `rows()`), `machine/addons/catalogue.toml`, `docs/marketplace.md`, `docs/addons.md`, plan `docs/plans/2026-11-28-addon-companions.md` · **Amends:** D.152

**What.** A companion row with `"addon": "<id>"` is an app that addon brings: the addons rows list it under `brings`, and the Companions tab lists it too with a "Comes with" tag instead of hiding it. The catalogue key `suggests_apps` lists companion ids that go well with an addon; the rows list them under `suggests`, and they are offered when the addon is switched on and never installed without a press. Actual Budget (the desktop app, pinned AppImage) is the first brought app, with Bank statements; Thunderbird is a new companion that the Morning brief suggests, Obsidian is suggested by Bank statements, Research and Prospects, and ActivityWatch by Desktop senses.

**Why.** The owner: Actual Budget should be a companion installed automatically with Bank statements, the addon's card should say it comes with it, and other fitting companions should be suggested when an addon is switched on.

**Tradeoff.** A suggestion lives in the catalogue, so changing one never needs an addon repo's pin bumped, and the card knows it before a clone. The cost is that the catalogue, not the addon's own manifest, says what goes well with it. A test checks every suggested id and every `addon` value against the real companion ids and addon ids. Rejected: `suggests` in the addon's manifest (five pin bumps, and no card text before a clone); hiding addon-bound rows from the Companions tab (Actual is useful alone).

**Who:** the owner, 2026-11-28.

## D.171 — A `@jarvis` turn can read the calling chat on demand, and a read shuts the outbound tools

**Date:** 2026-11-29 · **Files:** `background/plugin.py` (`chat_messages`), `hai-texting/scripts/chat_messages.py`, `hai-texting/surface/hai_messages/jarvis_turn.py` (`room` in the agent config, `check_agent`), `jarvis_live.py` (`TRUSTED_TOOLS`), EvolveJarvis `talk_scope.room()` and `TaintLabel.CHAT` with its `SINK_POLICY` entries, `docs/jarvis-mentions.md`, plan `hai-texting/docs/plans/2026-11-29-jarvis-chat-tool.md` · **Amends:** D.125, D.160

**What.** The turn's tool `chat_messages` returns 1 to 100 (default 20) earlier lines of the chat that called it. The reader runs in hai-surface, which already holds the Matrix access; the engine gets only the lines. The room is not an argument: hai-texting writes it into the managed agent's config, `talk_scope.begin_agent` binds it when the turn starts, and `check_agent` refuses a record whose room changed (a talk made before this has none and reads nothing). The output is stamped with a new taint label `CHAT`. After it, `web_search`, `research` and `code` need the owner's approval card on his own turn and are refused with no card for anyone else's, the shape of D.160. The tool is in `DEFAULT_TOOLS` and `TRUSTED_TOOLS`. D.125's pre-fetch (the gate and the last 10 messages) and D.169's short-request rule stay as they were.

**Why.** D.125 rejected an on-demand reader because the engine would need a Matrix token; reading through hai-surface with a caller-bound room removes that reason. The model can then ask for more than 10 lines when the request needs it, and a read it makes is fenced instead of free.

**Owner decisions (2026-11-29).** Read through hai-surface. After a read: a card for the owner, a refusal for anyone else. Outbound tools only: notes, vault and calendar reads stay open. Whether to drop the pre-fetch waits for a measurement of how well the local model decides to call the tool (plan chunk 4).

**Tradeoff.** Other people's lines can steer a turn that then has no way to send text off the box without the owner seeing it, but the owner's card is one more tap and a trusted caller loses the web for that turn. Rejected: tainting the turn with `EXTERNAL`, which would also block a second `web_search` after a first, since web results are already `EXTERNAL`.

**Amended 2027-01-02: a room bot can have the tool too.** `bots.toml` already accepted `chat_messages` in a bot's `tools`, but the reader used the owner's account, which is not in the bot's rooms, so it read nothing. The reader now signs in as the bot whose room it is (`room_bot.room_login`). The bot's own lines are never marked as the owner's. It stays out of the bot's default tools: everyone in `senders` can then have the room read, which each owner decides per bot. A Belfry bot reads its channel from the community's relay with its own key; its turn is bound to `belfry:<bot>:<channel>`, since two communities can both have a `general`. The owner asked for both.

**Who:** the owner, 2026-11-29; the code by Claude.

## D.172 — `@jarvis` reads the chat when the request's own words point at it, and reads wider to catch up

**Date:** 2026-11-30 · **Files:** `hai-texting/surface/hai_messages/jarvis_live.py` (`referent`, `context_lines`, `WIDE_LINES`), `hai-texting/scripts/jarvis_context_gate_check.py`, `docs/jarvis-mentions.md`, plan `hai-texting/docs/plans/2026-11-29-jarvis-chat-tool.md` (chunk 5) · **Amends:** D.125, D.169

**What.** Before any model call, a word check reads the caller's line alone. A catch-up request ("summarise", "catch me up", "what did I miss", "what did he say", "résume") reads the last 50 lines, or `context` if larger. A request with a pronoun or demonstrative naming something it does not say (it, that, her, them, which one, the other one, again, agree, what do you think; ça, il, elle, lui, a clitic as in "tu peux l'aider", l'autre) reads `context` (10). Words that only look like pointers are set aside first: "what time is it", "will it rain", "quelle heure est-il", "il y a", "il fait", "this week". Anything else goes to D.125's yes/no question as before. D.169's eight-word rule is gone.

**Why.** The owner kept the pre-fetch (one call instead of a tool round trip) and asked for it smarter (2026-11-29). The model alone said no to 15 of 28 ambiguous requests (gate check, 2026-11-29 on the Tiiny), and D.169's word count also fetched for short self-contained requests ("what is on my calendar today"). Since hai-texting 46bfebd a fetch holding someone else's line stamps the turn `CHAT`, which puts `web_search`, `research` and `code` behind a card, so a needless fetch now costs the turn its outbound tools. The word check settles all 14 ambiguous gate requests without the model and none of the 9 self-contained ones.

**Tradeoff.** A self-contained request that happens to use a pronoun ("what do they sell at Ikea") reads the chat and, in a group, loses its outbound tools to the card; the model cannot overrule the word check. Rejected: keeping the word count beside the check (it is what fetched for "status"), and asking the model a reworded question again (still 7 of 11 wrong on D.169's measurement).

**Who:** the owner, 2026-11-29 ("make it a bit smarter about the pre-fetch"); the word list and its limits by Claude.

## D.173 — A trusted person's chat-tainted tool call asks the owner instead of being refused

**Date:** 2026-11-30 · **Files:** EvolveJarvis `src/openjarvis/tools/_stubs.py` (`ToolExecutor.execute`, sink-policy ask), `tests/security/test_chat_label.py`, hai-texting `jarvis_turn.chat_taint`, `matrix_notify.history`/`quoted` (`sender`), `docs/jarvis-mentions.md` · **Amends:** D.171

**What.** In a run that answers someone else (`talk_scope.asker()` set), a `SINK_POLICY` hit whose only offending label is `chat` now goes to the owner's approval card, naming who asks, like on his own turn. A hit that also carries `secret` or `pii` (a calendar or vault read in the same answer) is still refused outright with no card, as D.160 decided.

**Why.** On 2026-11-30 a trusted person's `@claude` request, which quoted their own earlier message, got "the system blocks sending chat content to the code tool" with no card queued: `jarvis_turn.chat_taint` counted every line not by the owner, the caller's own included, and D.171 then refused `code` outright. The owner: "it should ask for my approval before sending it to a tool is all"; the caller writes to the model explicitly, so their own lines must not count, and starting a code session is what needs approval. Two changes: `chat_taint` skips the caller's own lines (hai-texting, matched on the Matrix sender), so their request alone no longer taints anything and `code` waits only on its always-ask card; and a turn that does hold a third person's line asks the owner instead of refusing.

**Tradeoff.** A trusted person's web search or research in a turn holding a third person's line now waits up to the approval timeout on a card the owner may not be watching, which D.160 rejected for vault-tainted searches; for `chat` alone the owner chose the wait over a refusal. Rejected: lifting the refusal for `secret` too (vault text could leave in a query, D.160's reason stands); special-casing `code` only (the same dead end hit `web_search` and `research`).

**Who:** the owner, 2026-11-30; the chat-only cut by Claude.

## D.174 — An addon refuses its switch-on while a required app that only sudo installs is missing

**Decision.** Messages requires Tailscale (`requires.apps` in hai-texting's manifest) instead of suggesting it. When an addon requires a companion whose row is a `command` (a sudo install the switch cannot run) and it is not installed, `addons.py` `_check` refuses the enable or switch with the command to run, and nothing is ticked; once the app is installed the switch goes through. Apps with a release keep D.159: the switch installs them.

**Why.** The owner, 2026-11-30, chose to make Tailscale required for Messages: its Matrix server takes its permanent name from the box's tailnet name and its federation HTTPS from `tailscale serve`, so `matrix init` fails outright without it, bridges included. Ticking a sudo app as D.159 does would only print the command in the companions log and report the install done, then the addon's install would fail with "cannot ask tailscale for this box's name".

**Rejected.** A local-only server name for boxes without Tailscale (offered to the owner as option 2): the name can never change, so that box could never join others later without a new server. Keeping Tailscale as "Goes well with": it hid that Messages cannot start without it.

**Known limits.** Other boxes get the requirement with the next pin bump of the messages addon. The refusal checks that Tailscale is installed, not that it is logged in with HTTPS on; `matrix init` still says that.

**Who:** the owner, 2026-11-30; refusal shape by Claude.

## D.175 — Four addons are proprietary for now; the core stays Apache

**Decision.** Messages (`hai-texting`, whole repo), Bank statements (`hai-money`), Events and news (`hai-prospects`) and Desktop senses (`hai-senses/addons/sources/` plus `adapters/activitywatch.py`, `dbus_notify.py`, `watchdog.py`) carry a proprietary LICENSE: personal use and changes on a box the owner gave access to, no redistribution, resale or paid installs without written permission. The rest of hai-senses (the ingest door, the Matrix channel) and every other repo stay Apache 2.0. The one outside contributor to hai-texting agreed to the change.

**Why.** The owner, 2026-11-30, after weighing donations (Open Collective via Open Source Europe), an Obsidian-style supporter tier and a paid installer licence for resellers: his worry is technical people reselling the addons to non-technical people. Proprietary is the holding position while he decides; he expects to open them fully later. Going closed first keeps every option open, since Apache code once published cannot be taken back.

**Rejected.** FSL or PolyForm Shield now: the owner wants time before picking a public licence. Marking all of hai-senses: its ingest door is core plumbing the gateway loads.

**Known limits.** The Marketplace does not show an addon's licence. Boxes get the LICENSE files with each addon's next pin bump.

**Who:** the owner, 2026-11-30; scope and licence text by Claude.

## D.176 — A friend's model pick waits for the gap between two bench cells; a bench call is not the owner using the box

**Date:** 2026-11-30 · **Files:** `hai-context/src/hai_context/gate.py`, `hai-context/src/hai_context/boxes.py`, `hai-context/src/hai_context/guests.py`, `hai-context/src/hai_context/app.py`, `machine/bench/plan.py`, `hai-surface/src/hai_surface/choices.py`, `hai-surface/cockpit/model-select.js`, `docs/sharing.md`, `docs/models.md` · Amends D.140.

**Decision.** Only the owner's own requests (not `background`, not a `BACKGROUND_PRINCIPALS` caller) start D.140's 10-minute "he used the box" clock. A bench holds each box it uses for one cell through `POST /v1/guests/hold` (surface principal, `until` epoch seconds or null, lapsing by itself), and frees it after the cell. A picker whose model is not the loaded one queues as a swap ticket: the gate admits it only while no hold is set, with no `queue_wait_s` limit, so it waits for the gap instead of getting 503 `owner_busy`. A new hold waits until every waiting swap ticket has had its answer, then puts back the guest's swap before it returns, so the reload stays out of the next cell's clock. The model menu's box heading shows `bench running` and `N waiting for a gap`.

**Why.** The owner, 2026-11-30: a friend's turn got 503 `owner_busy` while run U ran on the Tiiny, because every bench call stamped the owner's last use and the box was never idle 10 minutes. He wants the request to wait, not fail, and a swap only ever between two bench elements, never inside one, since a mid-cell swap reloads the model and empties the box's cache on that cell's clock.

**Rejected.** Swap in any gap between calls (a lane cell is many calls with a rest after each, so the swap lands mid-cell). Answering the friend with the loaded model instead (the owner asked for the pick to be honoured). Holding the swap until the whole run ends (hours).

**Known limits.** A bench killed mid-cell leaves its hold for up to `CELL_HOLD_S` (two hours) before it lapses. A plan already running when this landed keeps its old code and takes no holds. The owner's own recent use still refuses a picker with `owner_busy`, as D.140 had it.

**Who:** the owner, 2026-11-30; mechanism by Claude.

## D.177 — The owner's own name may appear anywhere; other people's names still may not

**Date:** 2026-12-01 · **Files:** `EvolveJarvis/.conductor-check`, `EvolveJarvis/.leak-words` (gitignored, per box), `machine/alignment/ENGINEERING.md`, `CLAUDE.md`, every repo's `NOTICE`.

**Decision.** Alexandre De Groodt's name is allowed in tracked files, commit authors and the public repos: he claims the work as its author. The engine's leaked-name check keeps running for everyone else's names, so `.leak-words` loses only his entries. Every `NOTICE` names the project Pronis instead of HAI OS.

**Why.** The owner, 2026-12-01, when the engine's gate failed on its own `NOTICE` line: "keep the name and allow my name anywhere now I'm claiming this stuff anyway, also yeah hai os should be pronis".

**Rejected.** A handle or "the Pronis contributors" in `NOTICE` (the owner wants the copyright in his name). Allowlisting `NOTICE` alone in the check (his name would still fail anywhere else).

**Known limits.** `.leak-words` is gitignored and not synced: a box with its own copy, such as the Omarchy laptop, keeps failing on the name until its two lines are removed there too. Commit e-mail stays the GitHub noreply address in public history; this decision is about the name only.

**Who:** the owner, 2026-12-01; edit by Claude.

**Amended 2026-12-17.** The engine's gate no longer checks commit authors and committers, only tracked files: a contributor's merged commit (pronis/engine#23), signed with their own name, had turned it red on `main`. The owner: "let authors claim what they want". Cost: a commit made by mistake under someone else's name is no longer caught there.

## D.178 — An addon's documentation lives in the addon and reaches the library only while it is on

**Decision.** An addon's pages are files in its own repository, declared by a `[[pages]]` table in its `hai-addon.toml` (id, title, blurb, file, tab, hub, panels). `addons.py contributions` lists them for enabled addons only, and the cockpit library (`hai-surface/src/hai_surface/library.py`) merges them with core's pages, read-only; a hub draws a "From your addons" list under itself from them, never written into its file. Core's pages name an addon's page in words, never link it. Moved on 2026-12-01: Messages, `@jarvis` in your chats and Connect your messaging apps into `hai-texting/docs/pages/`, Research into `hai-research/docs/pages/`. Without the addon, its Marketplace card's `docs` page is the only documentation shown.

**Why.** The owner, 2026-12-01: "it should be the case for all addons you only get their doc when you have them installed (or by looking at said doc in the marketplace)". Four addons are proprietary (D.175), and their pages sat in the public core repo, describing systems the public cannot run.

**Rejected.** Keeping the pages in core and hiding them by addon state: the text of a proprietary addon would still publish with core. Hand-editing each hub per box: a hub is one file every box shares. Making the pages editable from the cockpit: a save would commit into the addon's repo, often on a pinned, detached checkout.

**Known limits.** An addon not yet downloaded has no `docs` page to show on its card, because the file comes with the clone. The Morning page's Mail page (`docs/mail.md`) stays in core: the Mail panel and the mail reading are core, and only the ordering is the Morning brief addon's.

**Who:** the owner, 2026-12-01; design by Claude.

## D.179 — The rewritten history on GitHub becomes the only history; boxes sync once a day

**Decision.** The github.com/pronis repos, made by `machine/scripts/publish_public.py` with git-filter-repo, become the history every box works on; Forgejo is archived as a `git bundle` per repo and switched off. After the cutover nothing is rewritten again: each push is checked instead (`publish_public.py --check-push`, the `pre-push` hook on a box that holds the rules), and a commit carrying a rule's value or a dropped path is refused. A box moves when its person runs `install.sh` (`git_sync.py --move`), once the GitHub copy of hai-os says `cutover = true` in `machine/sync/remotes.toml`; a timer pass only says the move is ready. Each repository is bundled first, commits that never reached Forgejo are carried over by cherry-pick (kept on `before-github/<branch>` when they do not apply), and a local change `git reset --keep` refuses leaves the repository as it was (owner, 2026-12-02: back up and carry everything, and nothing forced by a timer). `hai-git-sync.timer` runs daily instead of every 15 minutes (this replaces the `every = "15m"` of the git-sync job); a box can still pick another period in the Background panel. Plan: `docs/plans/2026-12-01-github-cutover.md`.

**Why.** Each publish rewrote every repo from its first commit (about 8 minutes for hai-surface), and keeping two histories meant every fix had to survive the rewrite. Boxes now run a production version that changes once a day, not a development tree that follows every commit.

**Rejected.** Keeping Forgejo as a live read-only mirror: about 100 MB of memory and 530 MB of disk for an archive that a bundle holds. Moving a box whatever its state: a box with unpushed commits would lose them. Moving it on a timer pass: the owner wants a person to start anything that changes a box (2026-12-02). Switching to `origin` as soon as the code lands: the code ships through Forgejo before the GitHub history is pushed, and a box would reset onto the stale public history.

**Who:** the owner, 2026-12-01; design by Claude.

**Addendum, 2026-12-06.** Forgejo is discontinued (owner: "nobody needs instructions for how to set it up anymore, if they do they can dig into the code or find this PR"). The move itself is removed from the code (`git_sync.py --move`, install.sh's first step, the setup card's "move to GitHub" step; pronis/pronis#7): every box syncs with `origin`, and a checkout with only a `forgejo` remote is skipped as having no sync remote. `machine/sync/remotes.toml` keeps `cutover = true`, read by nothing here, because a box still running the older code reads it from the GitHub copy of `main` to learn the move is due.

## D.180 — Folders take the GitHub names; new boxes get `pronis` directories

**Decision.** Each checkout's folder takes its github.com/pronis name: `hai-os` becomes `pronis`, `hai-surface` becomes `surface`, `EvolveJarvis` becomes `engine`, and so on. A box is renamed by an idempotent install step that git_sync also runs, so a box that missed it heals on its next pass. Each renamed folder leaves a symlink at its old name until chunk 8.7, so nothing that names the old path breaks. Unit names and an existing box's `hai` directories stay for now; a new box gets `~/.config/pronis` and its siblings. The package renames keep their place in chunk 8 (owner, 2026-12-01). Plan: chunk 8.1a in `docs/plans/2026-11-30-fosdem-and-going-public.md`.

**Why.** The owner, 2026-12-02: "let's start with 1 for the rename … that should be an install step for those who didn't get it yet, for the 2 so long as new users get not /hai but /pronis I'm fine with it for now". The project's name changed in D.178 and its repos in D.179; a fresh clone of `pronis/pronis` already makes a `pronis` folder.

**Rejected.** Renaming the units and every existing box's `hai` directories in the same step: it touches every box's services and config for little visible gain (owner, the same day: "fine with it for now"). A rename by hand on each box: the boxes other people run would never get it.

**Who:** the owner, 2026-12-02; design by Claude.

## D.181 — The local-model omp tab runs sandboxed by default, with the internet

**Date:** 2026-12-02 · **Files:** `machine/policy/tab_sandbox.py`, `machine/policy/pane_state.js`, `machine/bench/sandbox.py` (`home`, `mount_at`, `new_session`), `machine/bench/bridge.py` (`loopback_ports`), `surface/terminals.toml` (`sandbox`), `surface/src/hai_surface/terminals/{table,tmux}.py`, `background/coder.py` (`--web`)

**Decision.** The `omp-hai` cockpit tab, the one a person opens to code with the local model, runs inside the bench's bwrap sandbox by default. It keeps the paths it has outside: its folder is writable, the composition root, `~/.bun` and its omp profile are mounted, HOME is otherwise an empty tmpfs (so `~/.ssh`, `~/.config/hai` and the owner's other files are absent), the internet is open through pasta, and on loopback only hai-context and the gate answer. The tab's state dot reaches tmux through a relay file the launcher reads outside, since the tmux socket would let the agent type into every other tab. The environment passed in is a named list: a tab's environment also carries what the tmux server started with, and a first probe found `HAI_SURFACE_UPSTREAM_KEY` there. The coding lane gained `--web`, which opens the internet to its editing runs and tells the agent so; judges and the kinds step stay offline.

**Why.** The owner, 2026-12-02: the point is that an ordinary person uses coder or omp and it runs on this system smoothly, with the sandbox on by default. On 2026-11-11 sandboxing every agent tab was rejected as "a change to how every launcher starts"; this does it for the one tab built for the local model, through one table key.

**Rejected.** Binding the tmux socket in for the state dot (an escape into every tab); passing every `HAI_*` variable (leaked a key); sandboxing `claude`, `omp` and `omp-cloud` in the same change (the owner's own agents, not asked for). Off switch: `HAI_TAB_SANDBOX=0` on hai-surface.service, read by the cockpit when it spawns the tab (a pane's environment is the launcher's, so a switch in the cockpit's never reached it); mounting the llama key for hai-memory's embedder (the bench sandbox refuses `~/.config`; a proxy outside adds it instead); without pasta the tab runs sandboxed with no internet and says so.

**Verified.** A real omp in a throwaway tmux server inside the sandbox answered through hai-context on the Tiiny, wrote in its folder, found no `~/.ssh`, reached PyPI, set `@hai_state` working then done and `@hai_session`, and redrew on resize. Not yet seen: the cockpit's own tab after hai-surface reloads its table, and the hai-memory MCP server inside.

**Who:** the owner, 2026-12-02; design by Claude.

## D.182 — The local coding tier runs to the finish: a 4-hour backstop and its own tool-call budget

**Date:** 2026-12-03 · **Files:** `background/tiers.toml` (`[tiers.any-local]` `max_time_s`, `step_budget`), `background/coder.py` (`Tier.step_budget`, `tier_limits`)

**Decision.** In the coding lane, `any-local` (the model box's Qwen) has a 4-hour backstop per task instead of 30 minutes, and a budget of 400 tool calls instead of the run monitor's 150. A tier can now carry its own `step_budget`; the other tiers keep the monitor's. The monitor's repeated-call and failure-in-a-row counts still stop an agent that is stuck.

**Why.** The owner, 2026-12-03: "you don't need to give it a 30 min deadline lol also you can raise that cap that's the whole point no?" The box's model makes about one tool call a minute, so 30 minutes stopped every greenfield attempt while it was still writing, and 150 calls would have stopped a progressing agent about 2.5 hours into its 4. Measured in `docs/research/2026-12-02-pbr-greenfield-harnesses.md`.

**Rejected.** Raising `[monitor] step_budget` for every tier: cloud tiers are billed per call. Removing the backstop: a wedged run would hold the box indefinitely.

**Verified.** The sixth lane run went past 150 calls and ran to its backstop at 220; `test_a_tiers_own_step_budget_replaces_the_monitors` covers the override. The owner then chose, the same evening, that an attempt stopped by its limit is continued by the retry rather than reset ("the retry should probably keep going in this case"); `test_an_attempt_stopped_by_its_time_limit_is_continued_not_undone` covers it. A judged rejection and a stuck loop are still reset.

**Who:** the owner, 2026-12-03; design by Claude.

## D.183 — Only bug fixes go straight to `main`; everything else is a squash-merged pull request

**Date:** 2026-12-04 · **Files:** `CONTRIBUTING.md` (renamed from `COLLABORATING.md`, "How a change lands"), `machine/scripts/pre-push-check.sh`, `machine/scripts/publish_public.py` (`check_main`), `machine/install/install.sh`, `.github/` (pull request template, issue forms), `CLAUDE.md` ("Git")

**Decision.** In hai-os, a bug fix lands on `main` as one commit titled `fix:` or `fix(<area>):`. Everything else (a feature, a refactor, a change to how something works, any work of several commits) goes on a branch with a pull request opened as a draft early, or starts as an issue; the owner merges it with squash and merge, so it becomes one commit on `main` titled and described by the pull request. Before opening a pull request or an issue, the open ones are searched. On every box, `install.sh` links the `pre-push` hook into the hai-os checkout, and it refuses a push onto `main` that adds any other kind of commit (merge commits and commits the remote already has are not counted). GitHub allows only squash merges on `pronis/pronis` and deletes a merged branch. The file is now `CONTRIBUTING.md`, which GitHub shows beside the README. The pull request's title follows Conventional Commits with a fixed list of types (`feat`, `fix`, `docs`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`), checked by `.github/workflows/pr-title.yml` and required by the ruleset, and its description becomes the commit body. The title's type also becomes the pull request's label (`feat` as `enhancement`, `fix` as `bug`, `docs` as `documentation`, `perf` as `performance`, the rest by name, `breaking` for `!`), the labels issues use, and `.github/release.yml` groups release notes by them. Issues come in four kinds through forms, each applying its label (`bug`, `enhancement`, `documentation`, `question`); the bug and feature forms also set the organisation's issue types Bug and Feature, and ask which part, using the documentation's six hubs.

**Why.** The owner, 2026-12-04: "now we are running in production … only bugfixes go in straight away (should be enforced by rules too), a feature or smth like this with many commits should come in the form of a PR that can already start as a draft PR (for transparency and seeing what other pppl are working on …) … I would then merge it as a squash and merge so there's no longer such a sea of commits coming up". Every box runs `main` after its daily sync, so `main` is a release; one commit per change makes what landed readable, and a draft pull request shows others what is in progress.

**Rejected.** A Claude Code hook alone: it binds only agents, and only those started with the shared setup, while a `pre-push` hook binds every push from a box set up by `install.sh`, a person's too. Requiring a pull request for fixes as well: GitHub's ruleset already does that for everyone but the repository's admins, and the owner asked for fixes to go straight in. Applying the rule to the sidecars: the owner named this repository; the hook checks only the checkout it is tracked in. A marketplace action for the title check (`amannn/action-semantic-pull-request`, the common one): the organisation allows only GitHub-owned actions, and a ten-line shell step does the same without widening that. Leaving pull requests unlabelled because the title carries the type (first proposal, overruled by the owner): a title prefix cannot be filtered exactly, does not group release notes, and does not match the labels issues carry; the label is set from the title by the check, so the two cannot drift. Leaving issue types out because `gh issue create` cannot set them (also overruled): most issues are filed by people on the web form, and an agent sets the type through the API.

**Verified.** `machine/scripts/test_publish_public.py` (`check_main` on fix, non-fix, branch, merged and already-pushed commits; the hook refusing in hai-os and in a worktree of it, and letting a sidecar through) and `machine/install/test_install.py` (the hook linked into hai-os on a box without the publish rules), each seen failing first.

## D.184 — Code takes plain names; only the interface says Pronis

**Date:** 2026-12-05 · **Files:** each sidecar's `src/<part>` (was `hai_<part>`) and `pyproject.toml`, its `hai_<part>/__init__.py` alias and `tests/test_old_package_name.py`; `docs/plans/2026-12-04-pronis-rename.md` (R2, "Names still to decide")

**Decision.** A sidecar's Python package is its plain part name (`surface`, `context`, `texting`, `senses`, `voice`, `research`, `hands`, `prospects`, and surface's `morning` addon), and so is its distribution name in `pyproject.toml`. The product name appears only where a person meets the interface: commands (`pronis-surface` beside the old `hai-surface`, and `pronis` for `haictl` in R3), the box's folders and the documentation. `hai_<part>` stays as an alias of the plain package until R7. Each repository's alias test fails when `<part>` resolves anywhere but the repository's own package, because the composition root holds checkout folders with the same names and is on the import path for some root code.

The wire and the box keep the product name (owner, 2026-12-05): the `x-pronis-*` headers, the `PRONIS_X` variables and the `~/.config/pronis` folders stay as R1 and 8.0 built them, because a person or another program meets them as Pronis. Prospects' root module `prospects.py` becomes `prospect_shared.py` so its package can take the plain name `prospects`, with no `hai_prospects` alias, since nothing outside its repository imports it (owner, 2026-12-05).

**Why.** The owner, 2026-12-05: the idea is "making it easier to rename the interface in the future and not tying it to one specific name". Function names already say what they do; a brand in every import line means the next rename touches every file again, as the move from HAI OS to Pronis just did.

**Rejected.** `pronis_<part>` packages (the plan's first version, built 2026-12-04): ties the code to the brand. Plain imports with `pronis-<part>` distribution names (Claude's first proposal): no sidecar depends on another by distribution name (they import each other through the path, and only `openjarvis` is a declared dependency, by path) and none is published, so a unique distribution name protects nothing; publishing to PyPI would need new names anyway, since `surface`, `context`, `voice`, `research`, `hands`, `senses` and `texting` are taken there. Plain command names: commands share one `PATH` with every other program, where `voice` or `context` would collide.

**Verified.** No lock file in the composition lists a third-party distribution with one of these names, and no installed package in the engine, surface, context or texting environments uses one as a top-level module (checked 2026-12-05). The alias test and gate of seven R2 pull requests (see the pull requests); prospects' pull request is rebuilt on the plain name after its `prospects.py` moved to `prospect_shared.py`.

## D.185 — Git sync only pulls code; the memoryfield alone is pushed

**Date:** 2026-12-03 · **Files:** `machine/sync/git_sync.py` (`PUSHED`, `held_back`), `machine/sync/README.md`, `docs/talk.md`, `docs/tutorials/first-box.md`, `CLAUDE.md` ("Git")

**Decision.** The sync never pushes a code repository. A checkout with commits of its own is left as it is and a notice says to push a fix or open a pull request; incoming commits wait until then. Once the server holds everything those commits changed, under whatever hashes, the branch moves onto the server's with `git reset --keep`. The memoryfield still goes both ways for its `pages/` alone, so the pages agents write reach every box. Its rules, hooks, skills and plugins are instructions and code every box runs, so a change to them goes through a pull request: while one waits, the sync pushes the pages alone in a commit built on the server's tip, and `memory_write` holds its own push back (owner, 2026-12-07).

**Why.** Every box runs `main`, so a push is a release to everyone, and a timer should not make one. A person decides when a commit leaves the box, for a `fix:` (D.183) as for a pull request.

**Rejected.** Merging incoming commits into a checkout with unpushed ones: after a squash merge the box would carry its own copy of the change and a merge commit for good. Stopping the memoryfield's push as well: sharing pages between boxes is what that repository is for. Holding a whole memoryfield commit back when it mixes a page with a rule: the page would wait on a review it does not need.

**Verified.** `machine/sync/test_git_sync.py`: a code commit is never pushed, a checkout with its own commits takes no merge, and once the change is on the server the checkout moves onto it; a memoryfield commit holding a page and a rule pushes the page alone, keeps the rule, and moves onto the server once the rule arrives there. hai-context's `test_memoryfield_shared.py`: a page written beside a waiting rule is not pushed.

**Amended (owner, 2026-12-17): one job may push.** texting's `bridges-update` pushes the bridge pins it lands, because nothing else carried them: on 2026-12-17 it had updated Slack and Telegram on the maintainer's box, three commits that no other box would get and that stopped that box from taking any texting update. It pushes only the pins it committed itself (`tag`, `amd64` and `arm64` in `bridges.toml`), never forced, and only once the checksum, the audit, the model's review and, for a bridge the box runs, a live health check have all passed; it keeps that list in its own state, so a commit by anyone else, a pin included, stops the push with a notice. A pin that fails its health check goes out together with its rollback, or not at all, so other boxes see no change. A release is taken once: one that was taken back, by a person or by the job, is never landed again, and only a release after it is. Rejected: a pull request per bump (the owner wants these updates without a step of his own), and pushing only the bridges the box runs. `git_sync` itself still pushes no code.

## D.188 — A box takes code updates when its person says so

**Date:** 2026-12-07 · **Files:** `machine/sync/git_sync.py` (`auto_update`, `set_auto_update`), `machine/install/install.sh` (the root's pull and restart), `machine/install/setup_state.py` (`_updates`, `auto-update on|off`), `machine/boot/haictl.py` (`pronis update`), hai-surface `cockpit/setup.js` and `setup.auto_update`

**Decision.** The daily sync still fetches every repository and still pulls the memoryfield, but it fast-forwards a code checkout only on a box whose person ticked "Update automatically from now on" (`auto_update = true` in `~/.config/hai/sync.toml`, off by default). Otherwise the setup card shows an `updates` chip with the waiting commit titles on hover, and **Run setup** takes them: `install.sh` pulls its own checkout first and starts again on the new copy, then step 2 pulls the rest. `pronis update` runs the same installer from a terminal (owner, 2026-12-07).

**Why.** A person sees what changed before it lands, and an update can no longer arrive without the setup it needs: on 2026-12-07 a box took a rename by the daily pull, went down before its setup ran, and came back with units crash-looping. Pressing a button is cheap; the tick is there for whoever would rather not.

**Rejected.** Pulling by default with an opt-out: the box that needs the setup step is the one that silently skipped it. A flag on `git_sync` for the installer to call: `install.sh` already pulls every checkout in step 2, and only its own file needed pulling earlier, since `sh` reads a script while running it. Gating the memoryfield too: its pages are written by agents for every box and carry no setup.

**Verified.** `test_git_sync.py`: a behind checkout waits by default and is fast-forwarded with the setting on, the memoryfield is pulled either way. `test_install.py`: a box whose server holds a new `install.sh` pulls it and the run starts again on it once, with its arguments. `test_setup_state.py`: a fetched update is a short, non-blocking step naming its titles; a checkout with commits of its own is not counted; the tick writes the setting the sync reads. `test_haictl.py`: `pronis update` runs `install.sh`. hai-surface `test_setup.py` and `test_gateway.py` (cockpit only). The card rendered headless with a waiting update, ticked and unticked.

## D.187 — GitHub runs the gate on every pull request, in a composition of the public repositories

**Date:** 2026-12-06 · **Files:** `.github/workflows/gate.yml`, `.github/ci/compose.sh`, `.github/ci/skipped-tests.txt`

**Decision.** The workflow runs `./.conductor-check` itself, so a box and GitHub check the same thing. `compose.sh` puts the public sidecars at their `main` beside the checkout, builds the engine's environment and installs omp and anneal-memory at the pins a box gets. Tests that need a private repository are listed by name in `skipped-tests.txt`. The workflow has a read-only token and no secrets.

**Why.** Until now a pull request was tested only on its author's box, where the other repositories may be behind.

**Rejected.** A token that reads the private repositories: pull request code would run beside it. A marketplace action for uv: a checksummed download does the same without widening the organisation's allowed actions. `install.sh` as the setup: it sets up a whole box, services included.

**Verified.** The same setup in an empty home on a box, then the workflow's own run on its pull request.

## D.189 — A room bot can sit in a Belfry community: a second transport in `bots.toml`, not a second bot

**Date:** 2026-12-08 · **Files:** texting `surface/hai_messages/nostr.py`, `belfry.py`, `room_bot.py` (`transport`, `on_hit`, `on_unlisted`), `jarvis_live.py` (`react`, `unreact`), `src/texting/belfry_join.py`, `cli.py` (`pronis-texting belfry join`), `docs/pages/jarvis-mentions.md`, plan texting `docs/plans/2026-12-08-belfry-agent.md` · **Amends:** D.156, D.160

**Decision.** A `[bots.<name>]` table in `bots.toml` takes `transport = "belfry"`: the bot is a Nostr key (a credential file), its rooms are a Belfry community's NIP-29 channels, its senders are 64-hex keys, and everything past the transport (tools, vaults, prompt, rate, the hits store, `on_hit`'s policy, the Activity notice) is the Matrix room bot's. `pronis-texting belfry join <invite>` makes the key, accepts the invite once, publishes the profile and appends the table switched off, its senders prefilled with the channel's members for the owner to read. A mention from someone not listed gets the table's fixed `unlisted` reply, no turn, at most once per sender per hour and never to a key the community lists as an agent; the Matrix room bot gets the same reply and the 👀 reaction while it works. The owner's own `@jarvis` gets only the 👀, behind `react = true` in `jarvis.toml`, off by default (owner, 2026-12-08).

**Why.** The owner wants his local AI in Open Source Village's Belfry chat the way a room bot sits in a Matrix room; one policy for both keeps one place where trust is decided. The once-per-hour limit and the agent check stop two bots from answering each other forever.

**Rejected.** A separate Belfry bot: a second copy of the policy. pynostr or coincurve for BIP-340 signing: a new dependency for a few signatures a minute, while plain Python passes all 19 official vectors. The unlisted reply on `@jarvis`: to see an unlisted sender the watcher would have to decrypt every bridged message of every chat, not only those of the people it answers (owner agreed it was overkill). DMs, uploads, the to-do list and Belfry's daily skill re-read: left out of the first version.

**Verified.** texting `surface_tests` 496 passed and `tests` 274 passed, ruff clean, on branch `belfry-agent`. `test_nostr.py` passes the 19 official BIP-340 vectors. `test_belfry_join.py` runs the join against a fake Belfry: one accept call with a valid NIP-98 header, the key file 0600 and never overwritten, the profile sent to both relays, and the appended table switched off. `test_belfry_bot.py` runs a fake groups relay. A listed mention gets one signed kind 1111 reply in its thread. An unlisted member gets the fixed reply once, and an agent gets nothing. A dropped socket resumes without answering twice, and a future-dated event never moves the resume point. `test_room_bot.py` and `test_jarvis_live.py` show the 👀 then its removal around one turn, the Matrix fixed reply once an hour with no turn and nothing on a replay, and `react` off by default leaving `@jarvis` unchanged; each guard was broken once and its test failed. Not yet run against the real Belfry server or a real homeserver.

## D.190 — The memory backend key is `composite` and the card's model alias is `own-local`; both old names are read until R7

**Date:** 2026-12-08 · **Files:** context `src/context/memory/composite.py` (`KEYS`), `src/context/modeltier.py` (`CARD_ALIASES`), `src/context/app.py`; surface `src/surface/{choices,llm,agent_spend}.py`, `omp-hai-models.yml`, `omp-hai-config.yml`; `background/tiers.toml`, `background/coder.py` (`is_local_model`), `machine/evals/*`, `machine/install/rename_runtime.py` (`backend_row`)

**Decision.** The engine's memory backend over the three tiers (anneal, memoryfield, sqlite) is registered under `composite`, which says what it is: one backend composed of the tiers. The model name callers use for this box's own model, whatever the card holds, is `own-local`, beside `any-local` ("whichever local model is loaded, the owner's box first"). The door registers `composite` and `hai` and accepts `own-local` and `hai-local` as the card's name (clearance and the card gate). This box's writers send the plain names: the cockpit's one-completion calls, `background/tiers.toml`'s `hai/own-local`, the evals, omp's models list (which carries both ids, so a box whose tiers still say `hai/hai-local` finds it). The setup step `rename_runtime.py` rewrites `[memory] default_backend = "hai"` in `~/.openjarvis/config.toml` as text, only once the box's context checkout registers `composite`, and the setup card names it first. The omp provider and profile `hai` keep their name until F4c, so the full alias reads `hai/own-local` until then; the llama unit's `LLAMA_ARG_ALIAS=hai-local` is not touched.

**Why.** Dropping the prefix leaves no name for these two (the plan's F4), and a friend's guest app and omp profile send `hai/hai-local` to the door, so the old spellings cannot stop working before R7. `box/local` was the first idea for the alias and was rejected: `box/` is the door's prefix for a model on one of the owner's boxes (`boxes.PREFIX`), so a `box/local` would read as a box named "local". `local` alone is already accepted by the door and the picker for a different thing (the loaded GGUF). `hybrid` was rejected for the backend: the engine already has a backend of that name.

**Rejected.** Changing the llama unit's alias at the same time: it is a restart of the model server on every box at the next sync, and llama-server ignores the `model` field of a request (measured 2026-09-18), so nothing needs it before R7. A second registration function beside the first: one `KEYS` tuple serves both.

**Verified.** Each reader has a test with only the new name and with only the old: context's `test_memory_composite` (built under each key) and `test_model_clearance` (each alias in the table, the owner's entry and a named, uncleared model); surface's `test_card_alias`; the root's `test_rename_runtime` (the key rewritten with every other byte kept, a second run empty, `[tools.storage]`'s key left alone, no rewrite while the context checkout lacks `composite`).

## D.191 — The omp profile is `door`; its folder is moved by the setup step and `hai` stays a link until R7

**Date:** 2026-12-08 · **Files:** `background/coder.py` (`PROFILE`), `machine/install/rename_runtime.py` (`profile_run`, `profile_pending`), `machine/install/{install.sh,setup_state.py}`, `machine/policy/tab_sandbox.py`; surface `terminals.toml`, `src/surface/transcripts.py`

**Decision.** The omp profile that the coding lane and the cockpit's "omp through the door" tab start is named `door`: its only provider is the door (hai-context on :18701, through which every model call goes), and it sits beside the `cloud` profile. `rename_runtime.profile_run` renames `~/.omp/profiles/hai` to `door` and leaves a relative link `hai -> door`; nothing happens when the link is already there or neither exists, and when both are real folders it changes and deletes nothing and says so. install.sh runs it before the links into the profile, so those never create `door` first, and the setup card names it beforehand (`profile_pending`); the daily sync never runs it. omp's provider id inside `models.yml` stays `hai` (model ids `hai/own-local` unchanged), as do the file names `omp-hai-*`, the launcher key `omp-hai` and the theme `hai-titanium`. `coder.py` now keeps the profile (`PROFILE`) apart from the provider (`LOCAL_PROVIDER`), which it used to read from one constant.

**Why.** The profile name `hai` has no plain form that says what it is; `door` names the one provider it holds. A friend's box or a launcher still starting `--profile hai` keeps working through the link until R7.

**Rejected.** `local`: the profile also reaches cloud models through the door, and `local` already means the loaded GGUF. Merging two real folders: one may carry providers or sessions the owner added.

**Verified.** Each reader has a test with only `door` and with only `hai`; `test_rename_runtime` covers the move, a relative link, a second run, both real folders, a fresh box and the card line. See the PRs for the run output.

## D.192 — Updating the code is apart from running setup

**Date:** 2026-12-08 · **Files:** `machine/sync/git_sync.py` (`--update`, `setup_changed`, the restart hold in `main`), `machine/install/install.sh` (no pulls; the `setup-head` stamp), `machine/install/setup_state.py` (`_setup`, `_updates`), `machine/boot/haictl.py` (`pronis update`, `pronis setup`), hai-surface `terminals.toml` (`[terminals.update]`) and `cockpit/setup.js` · **Supersedes:** D.188's "Run setup takes them"

**Decision.** The setup card's waiting updates are taken by its **Update** button (and `pronis update`): `git_sync.py --update` fast-forwards every behind checkout with nothing of its own, then restarts only what changed, in a terminal tab the card follows to its end. **Run setup** is `install.sh` alone: it clones a missing repository and fetches the rest, but never pulls a checkout it has, and names any with updates waiting. At its end it stamps the root commit it set up in `~/.local/state/hai/setup-head`. A pull that brings a root commit touching what `install.sh` runs (`machine/install/`, `machine/boot/install.sh`, tests and notes excluded) since that stamp restarts nothing: the card shows a blocking `setup` step, and `install.sh`'s last step restarts the units once setup has run. Owner, 2026-12-08: "install.sh running is a separate thing from updating the code".

**Why.** Under D.188 every merged pull request cost a full install run, ending in a restart step silent for minutes. Most updates need no setup at all. The one that does is still caught: D.188's reason was a box restarted onto code whose setup had not run (2026-12-07), and the hold keeps that from happening whether the pull came from Update or from the nightly pass with "Update automatically" ticked.

**Rejected.** Keeping the pull in `install.sh` and adding a light mode to it: the installer would still own two jobs. Asking Run setup after every update: the person learns to ignore the step. Holding only the units a setup change concerns: nothing maps setup lines to units, and a wrong guess is the crash loop again. Blocking a box with no stamp: every box set up before this change would show a setup step for nothing.

**Verified.** `test_git_sync.py`: `--update` pulls with automatic updates off; `setup_changed` counts only setup files from the stamp, none with no stamp or an unknown one; an update changing setup pulls and holds the restarts, `--restart-only` does them, a new stamp releases them; each guard seen failing once removed. `test_install.py`: a behind checkout is fetched, named and left; the installer never pulls itself; the stamp equals the root HEAD after a run and is absent after a dry run. `test_setup_state.py`: the `setup` step blocks until the stamp moves. `test_haictl.py`: `pronis update` runs `git_sync.py --update`, `pronis setup` runs `install.sh`. machine/install, machine/sync and test_haictl: 451 passed, 2 skipped. hai-surface `test_terminal_table.py`, `test_setup.py`, and the cockpit check's Update leg (Update offered alone for waiting code, starts the `update` tab, the card says it is running and confirms its end).

## D.193 — A box that takes updates runs the setup an update needs by itself

**Date:** 2026-12-08 · **Files:** `machine/sync/git_sync.py` (`setup_by_itself`, `_spawn_setup`, `SETUP_ATTEMPT`), `machine/sync/setup_run.py`, `machine/install/setup_state.py` (`_setup`) · **Revises:** D.192's "the card shows a blocking `setup` step" for a box that takes updates

**Decision.** When a pass finds root commits that changed setup since `install.sh` last finished, and the box takes updates ("Update automatically" ticked, or Update pressed), it starts `install.sh` itself, once per root commit: as one more `install` tab in the cockpit (`tmux -L hai`, `hai-install-<n>`), which the tab row lists without switching to it, or in the transient unit `pronis-setup` when the cockpit's tmux is down. Its input is `/dev/null`, so it asks nothing. While a run is still going (its own or a Run setup tab), no pass starts another: install.sh stamps only at its end, and HEAD may move meanwhile. The Activity panel gets a notice when it starts ("update started", naming the first five root commit titles since setup last finished and counting the rest) and one when it ends ("update done", or "did not finish" with the exit code); the started one is marked read then. Owner, 2026-12-08: the run stays visible in a tab nobody is forced onto, and a notice says it started and that it is done. `install.sh`'s last step restarts only the units with no work in them; a busy one (a model call, a Talk turn, a coding run) waits for a later tick or the cockpit's restart button. A box that waits for Update keeps D.192: the card asks for Run setup. Owner, 2026-12-08: the tick means updates arrive by themselves; restart "in the case where nothing is running", "nothing with the local AI".

**Why.** Under D.192 a ticked box pulled a setup change and then sat with every restart held until the person pressed Run setup, which defeats the tick. The setup that 2026-12-07's crash loop lacked now runs before the restarts instead of being waited for.

**Rejected.** Running only the setup steps that changed: install.sh has no per-step entry point, and a wrong guess about which step a commit needs is the crash loop again. Retrying a failed run every tick: a broken step would rerun the installer every ten minutes; one start per commit, then the card asks. Running it in the sync pass itself: the pass has a 10-minute limit and holds the lock install.sh waits on. A background unit alone: the run was invisible but for the journal (owner, 2026-12-08). Starting the tmux server from the sync pass when the cockpit has none: it would live in the oneshot unit's cgroup and die with it.

**Verified.** `test_git_sync.py`: an Update bringing a setup commit starts install.sh once, holds the restarts, does not start it again on the next tick for the same commit, and the stamp releases the restarts; against a real tmux server the run opens `hai-install-2` beside a finished `hai-install-1`, counts as running while its pane lives and not after; with no tmux it goes to the unit; `test_setup_run.py`: started then done (or did not finish with the code), a notice that cannot be shown never stops the run; an unticked box with a setup commit asks for Run setup and starts nothing; each guard seen failing once removed. `test_setup_state.py`: the step says "setup is running by itself" while the unit runs and asks for Run setup once it ended unfinished.

## D.194 — The window moves its KDE shortcuts to `voice-toggle` and `window-toggle` at start; the install prefix is `install:`

**Date:** 2026-12-08 · **Files:** surface `window/{kde,shared,window,hai_window}.py`, `window/{voice,window}-toggle` and their `hai-` shims; `machine/install/{install.sh,rename_runtime.py,setup_state.py}`, `machine/boot/units/pronis-window.service`, `machine/sync/git_sync.py`

**Decision.** The journal tag is `install` (`journalctl --user -t install -t hai-install` reads both). The text install.sh prints (`install: done`, `install: FAIL`, `install: not everything finished:`) takes the same word: nothing parses it (grepped both repos), the docs call the command "install", and a second spelling would only make the tag and the prefix differ. The window script is `window.py`; `hai_window.py` stays as an alias that runs the real `main()` when executed and re-exports it when imported, so the old unit path keeps starting the window. The toggle scripts are `voice-toggle` and `window-toggle`; the `hai-` names stay as one-line shims. KDE: the window moves each key when it starts, not setup. `kde.bind` refuses a key a foreign component holds first, then unregisters the old `hai-*-toggle.desktop` component, takes the key for the new one and, if that fails, gives it back to the old one and raises. It deletes the old `.desktop` file only when its text equals what `_desktop_text` writes for that script, never a file someone else made. The setup card names the pending move (`rename_runtime.toggle_pending`) while an old file is there; the restart setup does of the window runs it. Display names are neutral ("Voice toggle", "Window toggle"): surface never spells the product name.

**Why.** The window re-binds at every start already, and the key and its visible name do not change, so a person notices nothing but a file in the hidden `NoDisplay` applications list; doing it at start means a window pulled by git_sync never leaves a key on a component whose script path is about to go. Surface merges first: root CI composes surface at main, so a new root unit never meets an old surface.

**Rejected.** Moving the key only in setup: a window restarted by the daily sync would keep the old component for days. Keeping the old desktop ids: the old names would outlive R7. `pronis-install:` or `setup:` as prefix: a third name for one command.

**Verified.** Tests with only the old and with only the new name for the alias import and run, the shims, the KDE move (old holder, fresh box, a second start, a failed take, a file someone else wrote), Hyprland and Cinnamon (the re-bind replaces); the card line. See the PRs for the run output.

## D.195 — The containers are `searxng` and `ntfy` with the labels `searxng.settings` and `ntfy.settings`; the old names are read until R7

**Date:** 2026-12-08 · **Files:** `machine/install/{install.sh,push.sh,rename_runtime.py,setup_state.py}`, `machine/install/ntfy/server.yml`, `machine/boot/units/pronis-gateway.service`, `machine/contracts/test_searxng_keeps_no_query_log.py`, `RULES.md`, `docs/sharing.md`

**Decision.** The SearXNG container is `searxng` and the ntfy container is `ntfy`. Each carries a plain label holding the hash of its settings (`searxng.settings`, `ntfy.settings`), replacing `hai.searxng` and `hai.ntfy`. A box that still has the old container gets it replaced by one helper, `swap_container`: stop the old one, check the bind-mounted data path where there is one (ntfy), run the new one on the same mounts and port, wait for it to answer, and only then remove the old one. A new container that stays silent is removed and the old one started again, and the run goes on. The gateway unit starts `searxng`, else `hai-searxng`; the contract test and push.sh's `exec` calls take whichever name exists. The setup card names the change from the old container's trace files until a `containers-renamed` stamp exists, without calling docker. money's Actual runs as an npm server, so there is no Actual container to rename; money's one-shot classifier container becomes `money-classify` in its own PR.

**Why.** The prefix `hai-` has no plain form worth keeping, and a container recreated empty would lose the ntfy user database and tokens. The label names what it records (the settings the container was started with) instead of repeating the product.

**Rejected.** `docker rename`: it keeps the old label, so the next run would recreate the container anyway. Asking docker from the setup card: the card reads files only. Removing the old container before the new one answers: a failed start would leave the box with neither.

**Verified.** Each reader has a test with only the new name and with only the old; `test_install` asserts the call order from the fake docker's log, the rollback, a second run that changes nothing and a fresh box that makes only the new names. See the PRs for the run output.

## D.196 — The cockpit's tmux socket is `cockpit` and its tabs are `<key>-<n>`; setup ends the old `hai` server once, after saving its tabs

**Date:** 2026-12-09 · **Files:** surface `src/surface/terminals/{tmux,records,serve,project_tab}.py`, `window/window.py`; `machine/install/{rename_runtime.py,setup_state.py,install.sh}`, `machine/sync/git_sync.py`, `machine/boot/haictl.py`, `background/runner.py`, `machine/policy/pane_state.sh`, `docs/terminal.md`

**Decision.** surface's `TMUX_SOCKET` is `cockpit` and a new tab is named `<key>-<n>` (`claude-1`). Every call goes to the old socket `hai` while a server listens there and none on `cockpit` (a connect, or a listener in `/proc/net/unix` for an orphaned one), so a box that takes the code keeps its open tabs. `SESSION_RE` accepts `hai-<key>-<n>` too, and a number taken under either spelling is never minted twice. `restore_sessions` brings an old-named record back under its plain name, with its omp session folder. The root's readers (git_sync's setup tab, `haictl` count and stop, the lane's coding-session gate, `pane_state.sh name`) read both sockets; git_sync names its setup tab `hai-install-<n>` on `hai`, since only a surface older than this change runs a server there and it lists only `hai-` names. The switch is `rename_runtime.py --terminals`: it saves the live session list and the record of tabs as `sessions-<host>.before-cockpit.json`, stops the surface unit, ends the `hai` server, waits until nothing listens, removes the socket file, writes the record back without the install and update tabs, and starts the surface again. It runs only while nothing would be cut off (`rename_runtime._cut_off`): the surface's restart holders (`git_sync.holders`: a Talk turn, a coding goal or run, a research run, a bridge install, an @jarvis turn, a Morning page being written), a setup run still going, and every tab at work (`machine/policy/tabs_at_work.py`, the reader of `pane_state.sh`'s pane state that the lane's gate now shares: an agent working or waiting on a question, its subagents, a plain tab drawing); a tmux that does not answer counts as busy. It looks every minute, looks once more after the surface stopped, and after six hours gives up with an Activity notice; the next setup run schedules it again. install.sh schedules it ten seconds after its own end, in a transient unit (`pronis-terminals-switch`), because its own tab closes with the server; setup's own run after an update (D.193) goes through the same install.sh. The setup card names it while the `hai` socket file exists and the surface checkout reads `cockpit`; a stale file with no server is removed without stopping anything. Both spellings are read until R7.

**Why.** The prefix has no plain form worth keeping in a session name, and `cockpit` says whose server it is. The owner's rule: the switch happens only when every terminal is idle, since ending the server mid-turn loses the turn. Stopping the surface around the kill is haictl's proven order: a surface watching while its server dies can record the tabs as legitimately closed. The step is gated on the surface checkout because an older surface would forget every record whose name it cannot match.

**Rejected.** A stamp file deciding the socket: tests and the window's checks rename `TMUX_SOCKET` and would fall back to the real `hai`. The socket file alone as the sign of a live server: tmux leaves it behind when it exits, so a box would stay on `hai` forever. Renaming the sessions in place (`tmux rename-session`) on the old server: the socket name would still be `hai`, and moving the server needs every tab restarted anyway. Running the kill inside install.sh: it would end install.sh's own tab mid-run. Keeping the setup launchers' records: the restore would run setup a second time. Switching ten seconds after setup whatever ran: it cut off an agent's turn, a lane run or a Talk exchange. A second copy of the tab-state reader in rename_runtime: the lane's gate already read it, so both now share `tabs_at_work`.

**Verified.** Each reader has a test with only the new name and with only the old (surface `tests/test_terminal_rename.py` drives a real tmux server on a private socket pair through the whole switch; root `test_rename_runtime.py` runs `terminals_run` against a real private `hai` server). See the PRs for the run output.

## D.197 — Headless Claude Code may change things (`act`), only where a terminal turned it on and the dial is on unsafe

**Date:** 2026-12-11 · **Files:** `background/{trust,plugin,coder}.py`, `machine/boot/haictl.py`, `docs/{trust,talk}.md`; texting `surface/hai_messages/jarvis_live.py`

**Decision.** The `code` tool gets a second headless runner, `act`: the `ask` run with every executor and web tool, `bypassPermissions` and no sandbox. It exists only while `~/.config/hai/claude-acts` is there (`pronis trust claude-acts`) and the effective dial has `skip_local_permissions`, which is the unlocked unsafe position; both are read when the tool is offered, before the approval card and again when the run starts. The owner's `@claude` asks for `act` when it is on and `ask` otherwise. A request from anyone else stays `ask` in the guest folder, refused by the same guard as before. Every start still needs the owner's approval.

**Why.** The owner asked for it: `@claude`, asked why a service had stopped, could read neither `docker logs` nor the journal and answered that it did not know. Unsafe already drops the prompts of his Claude Code terminal, so the same position is where a headless run may do so.

**Rejected.** Making `ask` itself writable: the approval card shows the arguments, and the same word would then mean two very different things. A switch in the cockpit: whoever holds a cockpit session could turn it on, where the unsafe unlock already needs a terminal. A key in `dream.local.toml`: Syncthing would carry it to the owner's other computers. The sandbox with a wider allowlist: docker, the user bus and the journal are what the task needs, and the docker socket alone already gives full access.

**Known limit.** A message quoted into the task is someone else's text. The prompt marks it as material, and the card shows it whole, but no code can keep a model from following it: the owner reading the card is the guard.

## D.198 — The engine's own page opens on the cockpit's model pick, handed in its address

**Decision.** The cockpit's openjarvis button reads the header's pick (`surface/model.json`) and, when it is a `shared/` or `box/` model, hands it to the engine's page as `&model=` beside the token; the page keeps it as its default and keeps that one id in its model list even when the engine's `/v1/models` leaves it out (EvolveJarvis `url-token.ts`, `store.ts`). A `tier:` or `cloud:` pick is not handed: it answers through coder.py or context, never the engine.

**Why.** On a box with no model of its own and no model box (the Omarchy laptop, 2026-12-11), the engine's default `any-local` answers nothing and its model list is empty, so the page had no model, while the owner's pick, his other computer's model, worked through the same engine.

**Rejected.** `any-local` falling back to another own box's own llama-server (amending D.120): every `any-local` caller, the dream tick and the jobs included, would run on that box's GPU. Listing lent models in the engine's plain `/v1/models`: its 2 s health probe cannot wait on an offline box, and the page would still need its own pick, apart from the cockpit's.

**Who:** the owner, 2026-12-11, chose the handed pick over both.

## D.199 — Privacy mode keeps the cloud out by default on a new box; strict also keeps friends' boxes out

**Date:** 2026-12-11 · **Files:** `machine/install/install.sh`, `machine/boot/units/pronis-context.service`, `docs/trust.md`; context `src/context/{egress,app,remotes}.py`; surface `src/surface/privacy.py`, `cockpit/trust.js`

**Decision.** Privacy mode has three positions. Off. Cloud only (`PRONIS_CONTEXT_LOCAL_ONLY=cloud`): no cloud model is called, and a friend's box still answers. Strict (any other value except `0`, so the old `=1` keeps its meaning): only the owner's own machines answer. hai-context reads the value at start from `~/.config/pronis/privacy.env`, the unit's optional `EnvironmentFile`. install.sh writes `cloud` there on a first install only. A box installed earlier keeps privacy mode off, and install.sh says so. The Trust panel switches it: it writes the file, restarts hai-context and lights what the ledger reports. A cloud key while privacy mode is on no longer stops hai-context: the cloud lane stays off and the boot log says why.

**Why.** The owner, 2026-12-11: privacy mode on by default on a new box; it should block the cloud only, so friends' boxes keep working ("a"), "but do have a strict mode option". Before this, nothing set privacy mode and nothing showed it. And a key added later on a box in privacy mode would have refused to boot.

**Rejected.** Turning it on for existing boxes in a sync tick, which would be an invisible change (`CLAUDE.md`, "Other boxes"). Strict as the new default, which would cut a new box off from the friends it was set up to borrow from. Keeping the boot refusal on a key, which takes the whole proxy down for one setting.

**Who.** The owner, 2026-12-11.

## D.200 — "Best" sorts the turn by kind and weight, and code picks the model from a ranking the owner applies

**Date:** 2026-12-11 · **Files:** plan `docs/plans/2026-12-11-best-model-routing.md`; to come: context `src/context/{route,sorter,modeltier}.py`, surface `choices.py`, `gateway.py`, `clearance.py`, `machine/evals/routing_battery.py`

**Decision.** A new pick, **best**, chooses the model per Talk turn (later per job). A sorter names what the turn is, out of a fixed list: one of the five kinds (D.84), `light` or `heavy`, and whether an image comes in. Code then picks among the models cleared for that kind (D.150) and reachable now, by an order per kind and weight that the owner applies in `capabilities.json` (`prefer`), proposed by a test battery that ranks quality before speed until a model is too slow to use (owner, 2026-12-12); with none applied, size stands in for quality: light takes the largest cleared model already loaded, so the turn never waits for a load, and heavy the largest. (Until 2026-12-12 light took the smallest loaded one; the owner overruled it.) Cloud is a setting in the Local model panel (`never`, `fallback`, `ranked`; default `fallback`: only when no local model is cleared, or a heavy turn of a kind the local fleet measures under the bar), never while privacy mode is on, in a talk that read notes (D.129) or in a secret talk. Privacy mode ships on on a new box. The pick is resolved once at the start of a turn and kept for the talk unless the kind changes or the weight rises, and the answer says why it went where it did.

**Amends D.150.** D.150 rejected a model call that estimates how much intelligence a task needs. The sorter does not: it names the kind and the size of the job from a fixed list, its answer is checked by code, an unreadable answer counts as `human, heavy`, and which model answers stays a measured table. The sorter itself is chosen by the battery among rules in code, nearest neighbour on the embedder already running, dedicated router models and small chat models, and runs on the laptop, never on the Tiiny, whose single KV slot a side call would evict.

**Why.** The owner, 2026-12-11: routing takes account of which model is available, not which should answer; a small model does one narrow job well (voice, pictures, sorting), the Tiiny's 35B-A3B converses well and is passable at tools but cannot code, and one model doing everything works badly at this size. He asked for "best" in the picker, a cloud setting defaulting to fallback with privacy mode on by default, a sorter that is a dedicated routing model rather than a general chat model if one exists, and a battery over every model he can reach, OpenRouter's own auto router included, run on the other computer.

**Rejected.** OpenRouter's auto router as the router: it chooses among cloud models only, cannot see the owner's boxes, and its choice is not measured yet (the battery measures it as one arm). Re-picking on every model call of an agent turn: the tool loop would hop models and lose the cache. A model's own opinion of which model fits: D.150's reason stands. Applying the battery's order automatically: D.151's pattern, the owner applies it.

**Who:** the owner, 2026-12-11; the split into sorter and ranking, the defaults and the stickiness are Claude's.

## D.201 — An account on another Matrix server is a bridge in Messages, and the second Cinny goes

**Date:** 2026-12-11 · **Files:** texting `src/texting/bridges.toml`, `cockpit/messages.js`, `bin/addon-install.sh`; surface `window/messages.py`, `cockpit/setup.js`; https://github.com/Hurleveur/matrix-matrix

**Decision.** The owner's matrix.org account joins the one Cinny as the `matrix` network, through our fork of `Gooder24/matrix-matrix`. The second Cinny (`:18709`), its unit, its window view, the account switcher and setup's "Do you already have a Matrix account?" are removed. A box that had answered yes is told on its setup card where that account goes, and the old copy is deleted by the install step, which says so.

**Why.** Cinny holds one account. The second copy cost a web view of its own and stayed outside everything built for bridged chats: the unread dot, quiet groups, the Inbox and the message's text in Activity.

**Rejected.** Teaching Cinny several accounts: one client and one store run through the whole app, so it would be a fork to carry forever. Another Matrix client with several accounts: it would replace the panel and its patches for one feature. The upstream bridge as it was: it did not verify its device, showed no history or invitations and published no binaries.

**Known limit.** The bridge is young, its author and Claude are its only reviewers, and it holds the account's keys. It is pinned by sha256, listens on loopback only and is updated by hand.

## D.202 — A room bot reads an encrypted room through the Matrix bridge

**Date:** 2026-12-12 · **Files:** texting `surface/messages/room_bot.py`, `surface/messages/bot_bridge.py`, `src/texting/bot_login.py`, `docs/pages/jarvis-mentions.md`; https://github.com/Hurleveur/matrix-matrix `tests/e2e/bot_test.go`

**Decision.** A Matrix room bot with `via = "bridge"` in `bots.toml` signs its account in to the box's Matrix bridge (D.201) under a local account of its own, `bot_<name>`, with `hai-texting matrix bot-login <name>`. The bridge holds the account's keys, decrypts its rooms into portals of that login, and encrypts the bot's plain replies out as the bot. The room bot reads those portals with the decrypt path `@jarvis` already uses, and the ids in `bots.toml` stay the ones people see on their server.

**Why.** An encrypted room cannot be read without an Olm client, and the box already runs one we reviewed, that verifies its device with a recovery key and bridges threads and invitations. One crypto client on the box, not two.

**Rejected.** pantalaimon, maubot and matrix-nio's encryption: all on libolm, deprecated with unfixed side-channel issues, and pantalaimon is archived. Vodozemac proxies (pantalaimon-rs, ement-e2ee): young single-author code that would hold the bot's keys, with no stated coverage of threads and relations. mindroom-nio: a rewrite of the bot's sync loop on a new compiled dependency with a crypto store of its own.

**Known limit.** Everything said in the bot's rooms from its sign-in on is decrypted on the box, as the owner's own bridged chats are; the room should be told before the bot joins. Without the account's recovery key its session shows as unverified. A sign-out is seen only by the bot's ten-minute check, which notifies once.

## D.203 — A model request counts as the owner only when it says so

**Date:** 2026-12-12 · **Files:** context `src/context/gate.py` (`is_background`, `PERSON_PRINCIPALS`), `src/context/app.py`, `src/context/boxes.py`, `src/context/own.py`; surface `omp-hai-models.yml`; pronis `background/coder.py`

**Decision.** hai-context counts a request as a person's (it skips part of a box's rest, holds guests off, cuts a running background call under `owner_first`) only when a person sent it on purpose: its principal is one a person drives (`surface`, `cockpit`, `phone`, `gateway`, `jarvis`), it came through the owner's door (`tailnet:<login>`), or it carries `x-pronis-priority: owner`. Every other request, from `omp`, `claude-code`, `research`, a principal added later or none, waits as background. The shipped omp profile, which the owner's own omp terminal links, sends `owner`; a coding-lane run's copy replaces it with `background`. A `background` mark or `x-pronis-kind: code` still wins over everything.

**Why.** Until now any request without a background mark counted as the owner. On 2026-12-12 the omp window hook dropped the lane's provider headers (fixed in ce9bd29f), the lane's calls passed as the owner's, skipped every rest of the Tiiny, and its owed rest grew past four hours: the box took no call from 15:27 UTC, the morning brief failed and the HyperMeet worker stalled. The owner: "it should only happen when intentional, never be default behavior". A lost mark now costs the caller a wait, never the box its rest.

**Rejected.** Adding `omp` to `BACKGROUND_PRINCIPALS`: the next caller added without a mark would pass as the owner again. Marking the owner's terminal by a separate token: the profile's header does it without a second secret on disk.

**Known limit.** A request the owner starts himself from a principal outside the list (an omp profile written by hand, hai-research asked from a terminal) now waits behind him as background until it sends `x-pronis-priority: owner`. On a box whose surface checkout predates the profile's mark, his omp terminal is background until its next sync.

## D.204 — A scheduled model job waits out the owner's own work instead of failing behind it

**Decision.** Before a gated job that calls a model starts, the runner asks context (`GET /v1/guests/queue` as `scheduler`, one `owner_holds` flag per model, never a login) whether the owner's own requests hold the model the job would use: the box's when one is listed, else this card's. While they do, the job is skipped as `model-box` and asked again next pass. A job cut at its time limit while he holds the model is recorded `waited`, not `failed`, and is left out of the failure notice. When context cannot say, the job runs as before.

**Why.** On 2026-12-14 a two-hour Red Team scan (owner priority since `c392169`, D.203's list) held the Tiiny with back-to-back calls. Under his `background_wait` `absolute`, a background call waits until he has been quiet for two minutes, which a scan never is. prospect-event got six calls in three hours and morning-brief none in an hour; both were killed at their caps and read FAILED, though neither was broken. The owner chose this of three options.

**Rejected.** Letting the morning brief's few calls ahead of the scan: each would evict the scan's ~121K-token prefix from the box's single KV slot, about 190 s to refill. Doing nothing: the panel would keep reporting a working job as failed whenever he runs a long job of his own.

**Known limit.** A job's model is assumed local: a job switched to a cloud tier in the Background panel also waits while the owner holds the box. The check is asked at start and at the cut, not between, so a job that started on a free box still waits behind him until its limit, then reads `waited`.

## D.205 — Core watches the computer and keeps the alerts; the Desktop senses addon plugs desktop watching into it

**Date:** 2026-12-15 · **Extends:** D.157 · **Files:** senses `src/senses/health.py`, `src/senses/checks/`, `adapters/machine.py`; surface `cockpit/checks.js`, `src/surface/health.py`; pronis `machine/notify.py`, `machine/system/space.py`; plan `docs/plans/2026-12-15-desktop-senses.md`

**Decision.** One engine in senses runs checks, keeps their history, learns what is usual and raises alerts. It is core, with the checks every computer needs (disk, memory, heat, Pronis's services) and the Desktop senses panel. Watching the desktop and security stay in the addon and will hand their checks to the same engine. Code detects and decides; a model may later sort and explain alerts, once one is measured good enough, and never closes one. Disk, memory and heat use fixed limits. Only figures with no natural limit, such as network use, will be compared with what is usual.

**Why.** On 2026-12-15 the owner's disk was 93% full and the low-memory killer had closed programs on 21 of 25 days, and nothing had told them: machine events were capped below the level that notifies, and nothing read the disk. A computer that is always nearly full would learn that this is normal, hence the fixed limits. The owner chose core for the engine and the addon for the watching.

**The tab behind an alert.** A memory or heat alert names the Claude Code tab that uses the most, and leads to it with a message typed in, unsent. Sending it unasked is a switch per check, off by default, since it acts on its own: critical only, each tab once per half hour, with a notice each time. The message is fixed text and one figure; a process name or a path is chosen by whatever runs, so neither ever enters it.

**Rejected.** A monitoring stack (Netdata, Prometheus with Alertmanager): a second store, a second alert path and a second page to keep secure, for a handful of figures `/proc` already gives. A model deciding what is an alert: no local model measured so far sorts well enough on the CPU, and an alert must work with every model off. A timer that cleans caches by itself: deleting stays two presses by a person.

**Network, and a computer's own checks.** Delay and loss are measured to the router and to one outside address, so an alert can say whose fault it is. "Far above usual" is a figure of its own (a value divided by what is usual at that hour), so the same rules judge it and nothing can alert while it is still learning. A Mysterium node shares the computer's network, so its visitors' traffic is read from the network devices it makes for them (`myst0`, `myst1`, …) and taken out. A speed test is the only way to see a slower line, but it uses data and a company's server: once a day, off by default. What only one computer has is an entry in its own `senses.json`, never code here: a command there is an argument list without a shell, and the panel can switch it and move its limits but never write one.

**Known limit.** The limits are starting guesses, to be tuned on the first weeks of history. An AMD graphics chip is not read, and a connection that only has IPv6 reads as "not available".

**What an addon brings.** Checks, as Python modules named in a `[senses]` table, loaded into the same runner and kept apart from the core ones: a module that fails costs only itself. Uncommon events are checks with a yes/no figure, so holding, notices and Expected work for them unchanged. Expected is also how a thing joins what is known, so there is no second list to approve. Watching window switches and files is off by default and each app's notifications have a switch, messages off except from work apps: the owner had been warned of too much watching.

**Who:** the owner, 2026-12-15 (core and addon split, first alerts); the limits and the storage are suggested by Claude.

## D.206 — Talk looks in the memoryfield and at its own earlier answers before it sends an agent

**Date:** 2026-12-16 · **Files:** `background/talk_lookup.py`, `background/plugin.py` (`DocsTool`, `CodeTool`, `run_ask`), `background/coder.py` (`memory_read`), context `memory/mcp_server.py` (`read`, `search --floored`), `memory/code_seed.py`, `machine/sync/git_sync.py` (`script_pages_stale`) · **Plan:** `docs/plans/2026-12-16-talk-lookup.md`

**Decision.** The `docs` tool also searches the memoryfield: documentation sections first, then up to three agent's notes, each labelled with its date, documentation winning on disagreement; `page` opens one note whole. A repeated `ask` question in the same folder within a day returns its earlier answer before any approval card, and `again: true` runs it afresh. An `ask` run starts with up to three matching notes, marked as reference data. A wrong folder names the repositories the task or path mentions. The `code` description names the tools to use instead. Script pages are generated from each script's docstring, and `git_sync` seeds again after a pull that changed one.

**Why.** Talk sent a Claude Code run to find what a note already said, and sent the same read-only question twice; each cost an approval card and minutes. Notes and answers were on the box but nothing looked there.

**Rejected.** A third search tool beside `docs` and `vault_find`: the model picks between two similar tools badly, and one query that returns both labelled answers keeps the choice out of its hands. A model call to judge whether a question repeats or a chat tool could answer it: a call per approval, wrong in both directions; a behaviour that must hold is code, not a model judgement. Notes on the approval card: the card is what the owner approves, so text beside it changes what he reads. A code check that "a chat tool could do this": no list of such tasks is complete, so the description names the tools and the check stays a prompt line. Keeping the earlier answer in the approvals log: it keeps about 500 characters and no task or folder.

**Generated pages and two boxes.** One owner's boxes share the generated pages over Syncthing, so a seed writes only what changed and deletes only the pages its own box wrote; it used to delete and rewrite all of them, which a nightly seed would have turned into each box erasing the other's. An answer that holds personal data is never stored, because the engine marks a talk from a tool's success and the stored answer returns as a refusal.

**Known limit.** The earlier answer can be stale: it states its age and offers `again`. A note is data, not instruction, and may be wrong; the brief says so and the documentation outranks it. `search --floored` and `read` are new commands of `pronis-memory`: a box with a newer pronis than context loses the notes (said in the reply) until context updates.

**Who:** the owner, 2026-12-16 (the plan's decisions); the answer store's shape is suggested by Claude.

## D.207 — One Talk limit for every conversation, enforced at each door a model is reached by

**Date:** 2026-12-16 · **Files:** context `src/context/ceiling.py`, `app.py`; surface `src/surface/ceiling.py`, `gateway.py`, `sources.py`, `best.py`, `research.py`, `handlers/models.py`, `handlers/agents.py`, `cockpit/model-select.js`; pronis `background/talk_limit.py`, `background/plugin.py`; docs `docs/models.md`, `docs/talk.md`

**Decision.** One setting, `~/.config/pronis/talk-ceiling.json`, with four values: `none` (everything), `local` (the owner's own computers), `cloud` (local plus OpenRouter per-token models), `subscription` (local plus the flat-rate plan, never per-token). It is chosen in the model picker, read on every request, never at import. A missing file is `none`; an unreadable file or an unknown value is `local`, logged. Context refuses a metered or friend lane for the chat lane (a request with no task header from the engine, or the surface's `chat` task); surface refuses a subscription pick, which never touches context, and greys what is outside; the `code` tool refuses a runner whose models are outside, at the precheck and again at execute.

**Why.** The owner wanted to say once, for all of Talk, what it may spend or send out, instead of trusting each pick. Each door that reaches a model has its own code path, so the setting is checked at each one; the file is the single source.

**Chosen by the builder, open to the owner.** The control sits in the model picker. Picks outside the limit stay listed, greyed, with the reason. A saved pick outside the limit stays saved and the header shows the local model meanwhile. A friend's model is blocked only at `local`; the owner's other boxes never are. The limit covers models, not web search. The limit applies to the chat lane whatever `x-pronis-audience` says, since that header picks a persona and requiring it would let a caller step round the limit. A runner or option the code cannot place counts as outside whenever a limit is set. The lane Talk starts runs the levels it was given on `any-local` with an `any-local` judge (`coder.run_levels`), not the planner and ladder of `tiers.toml`, so it runs at every value; so does the `omp-door` tab, which starts on `any-local`.

**Rejected.** A constant instead of a setting; hiding outside picks (D.90 hides what a picker cannot run, but here the owner needs to see why); blocking `cloud` in context for the subscription (it never passes there); scout, dream, estimate, research and the coder's judge being limited, since they are not Talk and must escalate at every value; an in-memory copy read at start.

**Amended after review (2026-12-17).** Work Talk itself starts is Talk's, like the `code` tool's runs: the `learn` tool is refused at `local` and `subscription` (its skill draft and both critics ask a model paid per token), and a research run the engine starts runs without research's cloud critic and its opt-in escalation at those two values. A research run the owner starts from the Research panel, and research as a background lane, kept escalating (since 2026-12-31 only when `PRONIS_RESEARCH_ESCALATE` is set, below); every research run still takes the header pick only when the limit allows it, and drops the menu's `any shared` where a friend's model is ruled out, because research's own lane is not filtered by context the way the chat lane is (found by the second review). `best` asks `/v1/route` for the owner's own computers at those two values rather than dropping a cloud answer afterwards. Surface offers the control only once context says it reads the file, since each repo updates on its own (a box whose sidecar pull failed would otherwise show a limit context does not keep).

**One model does the whole run (2026-12-31).** The owner: the model he picks is used for everything. Research's critic, which ranks the search results, asked DeepSeek V4 Pro whatever model the run used, so a local run still sent the question and the results to the cloud, and a judge on Flash still paid for one V4 Pro call per model. The critic now runs on the run's own model. The learning chain, where nobody picks a model, names DeepSeek V4.1 Flash for its ranking (`PRONIS_RESEARCH_CRITIC_ESCALATE=cheap`, set by `learn.py`; the owner, on price: about an eighth of V4 Pro per token in the ledger). `machine/bench/ranking_battery.py` measures how well a model ranks: a 4B local model beats the search engine's order and Qwen 35B is near perfect, and so is Flash, at about a tenth of what V4 Pro cost per call there (its README has the numbers). A picked model wins over that setting. Rejected: a switch in the Research panel for ranking in the cloud, since the pick already says which model to use.

**Amended by the owner (2026-12-17): friends' computers are inside every value.** "Own computers" did not say whether friends counted, and they should, as far as the privacy settings allow. `local` now reads **No cloud** and refuses only what is paid per token or on the subscription. A friend's computer is decided in one place, the privacy setting context already kept at every value (strict privacy mode; the Sharing panel's consent for private material), and a line under the four choices says which holds. This replaces "a friend's model is blocked only at `local`" and the two rules above it needed: research dropping `any shared`, and surface asking context whose computer a pick is on. The file's value stays `local`, so a saved choice keeps working.

**Known limit.** The `code` tool's tab launchers are classified by key (`claude`, `claude-shared`, `omp-cloud` subscription, `omp-door` own computers, anything else unplaced), so a new launcher stays closed until it is classified. The three readers of the file repeat a few lines, since the sidecars are separate packages.

**Who:** the owner (the four values and the invariants), 2026-12-16; the rest suggested by Claude.

## D.208 — A release review lists its findings, and code holds a release only when one makes today's risk worse

**Date:** 2026-12-17 · **Files:** `background/release_gate.py` (`KINDS`, `ALWAYS_HOLD`, `FINDINGS_RULES`, `judge`, `render_files`, `check`), `background/coder.py` (`objects_with`), texting `bin/bridges_update.py`, texting `scripts/matrix-bridges-audit.py` (`--nets`)

**Decision.** Both unattended release reviews (the Mysterium node in `myst-update`, the chat bridges in texting's `bridges-update`) ask the model for a list of findings, each with a kind from a fixed list, what changed, and `worse`: true only when the release makes a risk worse than the running version already makes it, with the path it would take. Code decides from that list: a release is held when any finding is worse with a named path, which a finding of kind `compromise`, `broken` or `unreadable` always is: those kinds name something found, so one filed as not worse (a clean check in the wrong kind, which Opus did on WhatsApp v0.2612.0) makes the answer unreadable. An answer that is not such a list, or that says nothing (no summary), or adds a second object or prose after it, is asked again once (bridges) or held for a day and asked again (Mysterium). A file GitHub's compare API sends without a patch (it stops past a size budget) is read from github.com's plain `.diff` instead, because a file the reviewer cannot read is held unread. The Mysterium reviewer now reads the source diff, file by file up to 150000 characters, with the same files left out as for the bridges (`go.sum`, tests, generated protobuf, Markdown); it used to read only the release notes, commit titles and file names. The bridge audit takes `--nets`, so each bridge is audited alone, and Slack, Telegram and the Matrix bridge fork are audited too.

**Why.** Two holds on 2026-12-15 and 2026-11-25 were false. Mysterium 1.43.0 reports a beneficiary change to Mysterium's quality service; the old prompt held anything that "touches payouts or wallets". WhatsApp v0.2611.0 stored its new FLOE keys beside the noise and identity keys already stored the same way in the same database; the old prompt held anything that "stores keys or credentials in plaintext". In both cases the release made nothing worse than what was already running. The answer a model gave (hold or install) could not be checked by code; a list of findings with a reason that names a path can.

**Rejected.** Rewording the hold list only: "touches" was the problem, and any list of topics turns into the same keyword match. Letting the model's overall verdict decide: a behaviour that must hold is enforced by code on the answer (ENGINEERING.md). Trusting releases after an age with no review: the review exists because updates install unattended.

**Verified.** Live Sonnet reviews on 2026-12-17 (`release_gate.py check`): with the new rule but no diff, 1.43.0 installed and 1.41.2 and 1.42.0 (which the old rule installed) were held as `unreadable`, which is why the diff was added; with the diff, all three install, each finding naming the code it read (1.42.0: the shared QUIC listener, the per-connection invoice statistics). No live release that should hold was found to test against; that path is covered by unit tests of `judge` only.

**Who:** the owner, 2026-12-17 ("improve the system so it's not going to be holding stuff on false positives"); the findings shape is suggested by Claude.

## D.209 — The guest assistant opens in a browser, behind Google sign-in, from the owner's box

**Date:** 2026-12-18 · **Files:** `docs/plans/2026-12-18-web-door.md`, context `src/context/guests.py`, `machine/install/install.sh`

**Decision.** The phone app's interface, whose assistant already runs on the owner's box one engine per person, is also served as a website from that box. Caddy holds the certificate for a domain of the owner's, oauth2-proxy signs the person in with Google (only `openid` and `email`), and a second loopback listener in context reads the verified email that oauth2-proxy passes and applies the guest door's handlers, Sharing list and limits to it. The Google project stays in Testing mode, so only test users the owner adds can sign in. The domain is reached by a port forward on the owner's router; Tailscale Funnel is the fallback where that is impossible. It is off by default on every box and set in the owner's `~/.config/hai/web.json`.

**Why.** Installing Tailscale is where non-technical friends stop. A browser and a Google account are things they already have. Amends D.114: a website still may not use the door; this one site, served from the door's own box and its own origin, behind sign-in, may.

**Rejected.** An auth app of our own on Better Auth, as Ingram Cloud does: a library to build on, so the code, the database and the email sending would be ours to maintain, where oauth2-proxy is a maintained gate in front. Pocket ID with passkeys: works without a Google account, but the owner wants friends' Google accounts as test users anyway for the connectors; it stays the route for people without one. Cloudflare Tunnel: a US vendor ends TLS in the prompt path (D.99). A rented server relaying traffic: a monthly cost the port forward avoids. Funnel as the main route: it was first judged to need Tailscale on the visitor's device, which is wrong; it is plain public HTTPS, but only at the `*.ts.net` name.

**Tradeoff.** The box is reachable from the internet, so the sign-in gate and the TLS server must be kept current. Google sees each sign-in. The site is down whenever the laptop is asleep, off or away from the router.

**Who:** the owner, 2026-12-18 ("it would be better if this was accessible on a browser"; Google sign-in "for starters" with friends added as test users; a domain through Ingram Domains and the router, "why would we pay"); oauth2-proxy and Caddy suggested by Claude.

**Amended 2026-12-22: friends connect their own Google from the site, and the door makes the one Google call.** A friend signed in to the site connects their own Google account from Settings (chunk 6 of `docs/plans/2026-12-18-web-door.md`). This adds a fourth route that leaves the box without the egress fence, beside research's three ingress routes: context's `google_token` (`src/context/guests.py`) POSTs to Google's token endpoint, `oauth2.googleapis.com`. What leaves is only the friend's own grant (their one-time code, or their refresh token), the site's own callback address, and the owner's web client id and secret; what comes back are the friend's tokens, kept in that friend's own folder. It is unfenced because the data is the friend's own Google account, not the owner's, and nothing of the owner's but the client secret is in the request; the fence's redaction, cap and ledger are for the owner's context going to a model, which this is not. Limits, in code: only the `authorization_code` grant (with the site's callback as its redirect) and the `refresh_token` grant pass, anything else is refused before Google is called; and each friend's engine gets at most `PRONIS_WEB_GOOGLE_TOKEN_CALLS_PER_HOUR` calls an hour (60 by default), counted per login. Rejected: the friend's engine holding the client secret and calling Google itself, as the desktop guest app does, since a friend can read their own engine's folder and would then hold the owner's secret. The outbound-route contract (`machine/contracts/test_every_outbound_route_is_fenced.py`) records the route. The owner, 2026-12-22: friends on the site get the same Google access as the desktop guest app, Gmail included.

## D.210 — A job's min_interval holds in front of its own change check; release urgency comes from a watcher

**Date:** 2026-12-19 · **Files:** `background/runner.py`, `background/myst_update.py`, `background/jobs.toml`, `texting/jobs.toml`, `redteam/docs/plans/release-watch.md`

**What.** A job with its own change check used to skip its `min_interval`, so `myst-update`'s one-day floor did nothing: it recreated the Mysterium node twice on 2026-12-19 (1.43.1, then 1.43.2 two hours later). The floor now comes first and the check is asked only once it has passed. `myst-update` installs a release only once it has been public a day (was 3 hours), at most once a day; `bridges-update` stays at most weekly with a 7-day soak. A security fix is to come from redteam's release watch, which finds an OSV advisory affecting what runs and starts the job at once through `runner.py --run` with no soak (an advisory naming the fixed release is the evidence a soak waits for; owner: "that's the point"), still behind the review and rollback.

**Rejected.** A gap kept inside `myst-update` alone (the panel's `min_interval` would still mean nothing for change-checked jobs). Telling major from minor releases: Mysterium's patch 1.43.2 added a feature and the bridges use calendar versions. Reading "security" from release notes: none of 100 Mysterium releases says it, though one fixed GHSA-p7gf-g6r8-g65h. A model judging a release urgent: a tampered release only has to look like a security fix to skip the soak.

**Tradeoff.** On a box without redteam, a security fix waits out the normal pace (a day for the node, a week for bridges). Advisories for these projects are rare, so the watch seldom fires.

**Who:** the owner, 2026-12-19 ("min interval does freaking nothing"; bridges at most every 7 days; "a day might be the most reasonable"; the urgency belongs in redteam); the runner fix and the advisory checks by Claude.

## D.211 — A goal in an empty repository looks for a project to build on before it plans

**Date:** 2026-12-04 · **Files:** `background/coder.py` (`is_empty_start`, `look_first`, `parse_look`, `check_look`, `start_from`, `look_note`), `background/skills/look-first/SKILL.md`, `background/tiers.toml` (`[look]`), `docs/coding-lane.md` ("Looking first"), `docs/plans/2026-12-04-lane-look-first.md`

**Decision.** When a coding run's base holds nothing but a README, a licence and git's dotfiles, the lane runs a look step before the planner, every time, on the planner's tier when that is an `omp` tier, else on the pinned coding tier when that is (a cloud planner with the Tiiny pinned to code is the lane's usual greenfield setup): the local model searches the web and GitHub's API (read-only, `read,glob,grep,web_search`) with batman-new's step 1 as its skill, and answers with three candidates, a verdict (`USE`, `FORK` or `BUILD`) and the chosen project. Code checks the answer: every URL answers; a `USE` or `FORK` names one of the three, on GitHub, whose licence and size come from GitHub's API and must meet `[look]` (a permissive SPDX list, 1000 MB). A refusal is sent back with its reason (`[look] tries`, 2 answers); the last refused, a crash or a run out of budget plans as `BUILD`. A URL that never answers is the network's failure, not the model's: the run plans as `BUILD` without asking again. A `BUILD` with a candidate it could start from is judged once more on GitHub's facts for each candidate, read by code, answering only its verdict and choice, since the eighth lane run's first answer rested on a licence and a date it misread. `USE` or `FORK` fetches the project shallow at its current commit as one commit on the run's branch, keeping its LICENSE, and the planner plans against that code; `BUILD` hands the planner the candidates as references. A run without the internet, or with no omp tier to look on, skips it and says so.

**Why.** None of the first seven lane runs of the greenfield test (`docs/research/2026-12-02-pbr-greenfield-harnesses.md`) produced a working program; each started from an empty folder and spent its first task on setup code that permissively licensed projects already hold. The owner's direction, 2026-12-04: the local model does that search itself, as part of the lane, and no cloud reasoning comes in until every lane option has been tried; approved as "agreed on the 4 step stuff for the lane". ENGINEERING.md's first rule ("Look before you build ... What exists is used or forked") now holds for the lane's own runs, enforced by code on the model's answer rather than by a prompt line.

**Rejected.** The planner naming a project to fork in its plan: the owner wants the local model to search and code to check it, as its own step. Trusting the licence the model writes: a small model fills an unstated field with a guess, so the licence is read from GitHub. A full clone or the upstream history on the run's branch: of no use to the run, and paid for in disk. A 100 MB limit (the first default): GitHub's size counts the whole history, and it refused the test goal's closest start (223 MB, MIT); the owner set 1000 MB, 2026-12-04, as a disk guard only. Reusing `background/scout.py` as it is: it ranks with a second model and installs and tests every candidate, which costs a run of its own before each goal; merging the two searches waits on a look measured on real goals.

**Verified.** `background/test_coder_look.py` (27 tests, no network: a fake for GitHub's API and a local bare repository standing in for the chosen project), each guard broken once and seen red; the coder suites and `machine/bench` pass. The first real look is the greenfield test's eighth lane run.

**Who:** the owner, 2026-12-04 (direction and approval); design and build by Claude.

## D.212 — The app signs in through the friend's website and holds a token per device

**Date:** 2026-12-23 · **Files:** `docs/plans/2026-12-23-app-sign-in.md`, context `src/context/guests.py`, `machine/install/web/Caddyfile`

**Decision.** The desktop and Android app reach a friend's Pronis through the friend's website (D.209) as well as over Tailscale. The app opens the system browser on the site's `/app/link`; the person signs in with Google there and presses Allow; the site returns a one-time code to the app (a loopback address on the desktop, `pronis://link` on Android), which the app exchanges with its PKCE verifier for a token for that device. The app sends the token as a bearer; Caddy passes such requests straight to context's web listener, which maps the token to the login and applies the guest door exactly as for a tailnet login. Tokens are stored hashed, expire after 30 days unused, are capped at 5 per login, and are revoked from the Sharing panel or by the app's sign-out. The owner's email is refused, as on the site.

**Why.** Tailscale is where people stop (D.209); a browser sign-in is what most apps do.

**Rejected.** Google sign-in inside the app: Google refuses embedded web views, and each box has its own Google project, so the public app would need a client id per box. oauth2-proxy's bearer mode (`skip_jwt_bearer_tokens`) with Google ID tokens: the same per-box client id problem, and ID tokens last an hour. Loading the site inside the app's web view: Google refuses the sign-in there on Android. Tailscale Funnel alone: it removes no step for the person.

**Tradeoff.** The device route skips oauth2-proxy, so context's token check is the only gate on it. A stolen token works until revoked or idle for 30 days.

**Who:** the owner, 2026-12-23 ("logging in online that's what most apps do"; desktop and Android; "go for it fully"); the device-link shape suggested by Claude.

## D.213 — The phone answers event suggestions over the owner's Talk socket

**Date:** 2026-12-26 · **Files:** prospects `prospects/handlers.py`, context `src/context/guests.py` (`TALK_KINDS`), engine `frontend/src/lib/prospects.ts`, `frontend/src/pages/ProspectsPage.tsx`, `frontend/src/lib/talkLive.ts` (`takeFrames`), engine `docs/design/2026-12-26-events-and-news-page.md`

**Decision.** The phone app's owner-only Events and news page reads the prospects addon's suggestions and news and answers a suggestion through the existing Talk route: the app's `/talk` socket, the door's owner-only check (the box owner's Tailscale login, an app origin), and surface's `phone` principal. The addon marks `prospects.suggestions` (new, answered as `prospects.read`), `prospects.answer` (was cockpit-only) and `prospects.news` (was the owner's) as `TALK`, and the door adds those three to `TALK_KINDS`. Sources, the log and every write stay where they were, so the phone cannot make the box fetch a URL.

**Why.** The owner, 2026-12-26: "when you're the owner you can easily see both the events suggested (and approve from there) and the news too from it in a new tab". The Talk route is the one path the box already trusts for the owner's phone (D.128 put `approval` on it with the same guards), so the change is three kinds on two lists rather than a new token or route.

**Rejected.** The cockpit token on the phone: it can do everything the cockpit can. A door HTTP route reading the addon's state files directly: a second reader of `events.json` beside `store.py`, with its own lock and calendar logic. A new `phone-prospects` principal: the `phone` principal already stands for exactly this login through exactly this door.

**Tradeoff.** The phone now sees the suggestions' calendar clashes (the clashing event's title) and the graded news, as Talk already shows the owner's conversation; both stay behind the owner's own login. On a box with separate tokens an agent token still cannot answer a suggestion (`TALK` excludes it); a box still on the single shared secret lets its one `gateway` token through `TALK` as it does for every owner kind, so there the answer is no tighter than the cockpit's other owner kinds. The phone's news reply carries the day's drawer only, never the feed list; each item in it still carries its `feed` field (the feed's URL, or the focus feed's name), which is what the page shows as the source.

**Who:** the owner, 2026-12-26 (the ask); the route and the kinds chosen by Claude.

**Amended 2027-01-01.** `prospects.star` is the fourth kind on both lists, so the phone now has two writes: an answer, which may carry feedback on the event, and a star on a graded news item. Neither can make the box fetch a URL: a star is refused unless the address is already in the graded news. The news reply carries the range the phone asks for (the latest day, a week, a month or the starred items), no longer the day's drawer only.

## D.214 — Videos are made on the box, and the owner lets friends in one by one

**Date:** 2026-12-26 · **Files:** `docs/plans/2026-12-26-video.md`, context `src/context/boxes.py`, `src/context/guests.py`, engine `src/openjarvis/tools/video_tool.py`, surface `cockpit/sharing.js`

**Decision.** A Video chip beside Image asks the engine's `video_generate` tool for a short video; the door's `POST /v1/videos/generations` makes it on the Tiiny through the box's async job API (submit, poll, download, delete) and answers with the MP4, so the engine tool stays as simple as the picture one. A friend may make videos only with `"videos": true` or `"pick_models": true` on their entry; the owner always may. The box gate is held for the whole video and one video counts as one media call. The video model is whichever one the box has installed (running, then loading, downloaded, error), unless `PRONIS_VIDEO_MODEL` names one.

**Why.** The owner asked for a per-friend opt-in like picking models (2026-12-26), with every friend who may pick models getting videos too. A video holds the box for minutes, which is a bigger cost to everyone else than a picture, so it is lent person by person rather than with one switch for all friends like pictures.

**Rejected.** A box-wide `videos` switch like `images` (the owner wants it per friend). Handing the box's async job id back to the app to poll (a second protocol in every front end, and the box forgets jobs on a restart anyway). The box's streaming route `/v1/video/generate` (fMP4 chunks need a player that takes them; a finished MP4 plays everywhere). A fixed default model name (the first one written, Wan2.2, was not installed on the owner's box, so every video would have failed until someone set it).

## D.215 — Shared memory is an addon, on by default; dreaming and anneal are one, off by default

**Date:** 2026-12-27 · **Files:** `docs/plans/2026-12-26-memory-addon.md`, `memory/addon.toml`, `background/dreaming/`, `machine/addons/addons.py`, `machine/sync/git_sync.py`, context `src/context/memory/memoryfield.py`, `src/context/memory/plugin.py`

**Decision.** The learned pages that cross boxes (D.52, D.185) are an addon, `memory`, on by default and kept by every existing box. The two dream jobs and anneal, the engine's store of episodes, are another, `dreaming`, off by default: an existing box keeps it only where a dream job was on, and every other box is told once that it is off. This amends D.152, which put all memory in the core: facts, the knowledge store and the box's own page index stay core. With `memory` off, a learned page is written beside the box's own pages (which Syncthing may carry between the owner's boxes, never to anyone else's), the shared pages are neither read nor pushed, and a learned skill is not shared. With `dreaming` off, the engine does not start anneal, setup does not install it, and the Background panel does not list the jobs. Nothing is deleted.

**Why.** What an agent learns reached every box on the same memoryfield, other people's included, and a person had no switch for it. The owner asked for one, on by default (2026-12-26). It first covered anneal too; the owner then judged that anneal and dreaming add little for now and asked for them to be off by default in the same change (2026-12-27), which one switch cannot say while the pages stay on. The evidence is in issue #142: 3 episodes in the store, 2 pages kept from 1,586 harvested candidates.

**How off is read.** Off means the box's stored set lacks `memory` and `addons-seen` holds it. A missing row alone also describes a box that pulled the code before its first sync, and reading that as off would silently stop its sharing. context cannot import this repository, so the rule exists twice (`context.pronis.addon_off`, `addons.switched_off`), each with the same table of states as its test. A press of the switch marks the addon as told, so a choice made before the first sync stands. It is asked on every use, so sessions started on this release obey without a restart; a change to anneal waits for one, a sandboxed tab for its next opening, and a session from before the update for its own restart.

An addon that is off by default needs no such care: it is on only when the stored set names it (`addon_on`, `switched_on`).

**Rejected.** Parts within one addon, each with its own default (a later feature of every addon, issue #134). Skipping the clone while off: the coding agents' rules and skills live in the same repository. Dropping the shared pages from the index while off: switching back on would embed every one of them again; they are skipped at read time instead. Moving `anneal-sync` into the addon: it carries the owner's Claude Code store, not the engine's. Sending pages learned while off once it is on again: they were written under the promise that they stay.

**Known limits.** Shared memory needs no restart. Dreaming does, for anneal: its manifest says `[engine] restart = true` since later the same day, so the Restart engine button appears for it, and its details in the Marketplace carry the switches of its two jobs. Whether dreaming and anneal stay at all is issue #142.

**Who:** the owner, 2026-12-26 (the addon and its name) and 2026-12-27 (go for the code; anneal and dreaming off by default); the split into two cards, design and build by Claude.

## D.217 — A new box first learns how the computer is used, and changes it only on a yes

**Date:** 2026-12-28 · **Files:** `docs/plans/2026-12-26-first-steps.md`, `docs/how-to/get-to-know-this-computer.md`, `docs/how-to/get-to-know-this-computer.agent.md`, `machine/bench/estimate.py`, surface `src/surface/handlers/speech.py`, `cockpit/stream.js`, `cockpit/tour-steps.js`

**Decision.** Each start of the cockpit service on a box sends one quiet Activity line, "Get to know this computer", until the person acts on it: `~/.config/pronis/first-steps-sent` is written when the line is read (double-click, a click or mark-all-read), never by sending it, and a feed that already holds the line gets no second copy. Its double-click opens the agent picked in the Terminal panel with one line typed in, unsent: follow the agent procedure. The procedure runs seven steps: understand how the computer is used and what the person wants; a read-only inventory of storage, applications, synchronisation, services and scheduled jobs; an assessment of the backups and recovery that exist; findings and recommendations, nothing-to-change included; a recovery point before any change that could disrupt something; each change approved on its own and verified; then the long-term backup and maintenance. A recovery point is not the long-term backup. With consent the agent saves what it found as a plain Markdown file the person approves, never automatically. The user page says what the model sees, with a cloud agent especially, and that a local agent or excluded folders limit it. The welcome tour rings the line on the Coding page. Backup & Recovery stays off by default.

**Why.** A new Pronis install is not necessarily a new computer: Pronis first adapts to the person's computer before offering to adapt the computer to Pronis (review of the first draft, accepted by the owner, 2026-12-28). The first draft tidied first and backed up last, and said Pronis carried "close to none" risk once that was done, which assumed an empty, disposable machine and promised more than a checked backup can.

**The models are part of it (2026-12-31).** During the inventory the agent offers **Judge my models**, and the verdict joins the findings. The person presses the button and the agent only reads the result: the button already shows an estimate of the cost and takes a second press. A judge on the person's own machines no longer uses research's cloud critic (`--no-critic`), which sent model names and search results to a paid model whoever judged. The agent says first what a cloud judge's provider receives, since that leaves the computer even when the agent itself is local.

**Documentation kinds.** This change is the first example of three: a user page, an agent procedure (`*.agent.md` beside it, not in the library) and a contributor design (the plan and this entry).

**Rejected.** The first draft's order (tidy, then back up) and its risk claim. One notice per topic: several lines at once read as nagging. A popup: the line is not urgent. Backup on by default: restic needs a sudo install on every box and the addon is experimental. Saving the inventory automatically: the person decides what is written about their computer and where.

**Tradeoff.** The 2026-12-19 rule says no-backup-yet once, by notification, never on the setup card (`docs/notifications.md`); it does not cover Activity lines; one quiet Activity line, offered once per start until it is clicked or marked read, whose last step mentions a backup, is not a nag under it. The Activity feed is a ring in memory, lost with a reboot or a crash, so a marker written at send time lost the line for good; the owner chose the marker meaning "acted" (2026-12-28), and the line comes back at each start until clicked or marked read (the cockpit has no separate dismiss control, and a click is how a line is read).

**Who:** the owner, 2026-12-26 (one initial notification with a step-by-step thing the AI can follow) and 2026-12-28 (the review accepted in full); the seven steps and the three documentation kinds from the review, built by Claude.

## D.218 — The background jobs' settings and history live outside the checkout

**Date:** 2026-12-29 · **Files:** `background/job_files.py`, `background/runner.py`, `background/trust.py`, `background/observe.py`, `machine/addons/addons.py`, `machine/install/install.sh`, surface `src/surface/dreamfile.py`, `src/surface/jobs.py`

**Decision.** The panel's job settings are `~/.config/pronis/jobs.local.toml` and the runner's `jobs_*.json` are in `~/.local/state/pronis/jobs/`, beside `runs.jsonl`. They were in the checkout's `background/`, git-ignored. `job_files.py` is the only place that says where they are, and surface runs that file from the composition's source, as it does `observe_timer.py`, so the two repositories cannot disagree. A marker beside the settings, `~/.config/pronis/job-files-moved`, decides: without it every reader uses the old place. It is not with the state, whose loss would hide the settings and switch jobs back on.

**Why.** Everything else a box owns is already in those two folders. In the checkout, a fresh clone or `git clean -fdX` lost the switches, and the box then ran jobs its owner had switched off.

**The move.** An update moves nothing. Setup, a step a person starts, records the request and says what will move; the runner does it at the start of its next pass, because a pass can last hours and no other moment is known to be between two. It waits while the cockpit still runs code that would save to the old place, or while a Run now or a save in the panel is in progress. It copies, writes the marker last, and replaces the originals with links to the new files one pass later, so neither a crash nor a reader holding an old path finds half of them. The links are for a box put back on an earlier release, by a revert on `main` or by hand: it reads only the old place, and with nothing there it ran the jobs its owner had switched off (rehearsed on a throwaway box, 2026-12-29). Every pass makes the missing ones again, since a cleaned checkout loses them. An original that changed in between is kept, and the Activity panel names it.

**Rejected.** Reading whichever file exists: two copies then answer differently, and a switch saved to the old one is silently ignored. Moving inside setup itself: a pass in progress would write its history to the old place afterwards. Moving on the daily sync: a file moved without a step the person started. Moving `dream.local.toml` too: Syncthing carries it between the owner's boxes from where it is.

**Known limits.** What an older release saves after a box goes back to it replaces the link with a file of its own, which is not read after the next update; for the settings the Activity panel says so and how to take them over. So a revert of this change must not simply be merged again: the second landing has to take over what the older release saved. Deleting `~/.config/pronis/job-files-moved` while still on the older release makes the next setup move them instead. A box put back in the minutes between the move and the tidy may run the jobs of that one pass a second time. Where the checkout's disk refuses links there are none, and going back loses the switches; Pronis's own Python environments need links, so it is not expected to run there. A manifest other than the installed one (a worktree, a test) keeps its files beside it.

**Who:** the owner, 2026-12-28 ("isn't it more proper to put those there then?") and 2026-12-29 (go); design and build by Claude.

## D.219 — A team's room bot reads its meetings and comments on them, and its quotes are checked by code

**Date:** 2026-12-29 · **Files:** texting `docs/plans/2026-12-29-bot-meetings.md`, `surface/messages/bot_meetings.py` and its `bot_meetings_*.py`, `surface/messages/bot_notes.py`, `surface/messages/bot_repos.py`, `surface/messages/bot_situation.py`, `surface/messages/room_bot.py`

**Decision.** A Matrix room bot can carry notes of the team's vault in its instructions (`prompt_notes`), read again at every new conversation. It can also share a meeting of at least two of the team, as a copy of the parts of the note its settings name, and post one short comment on each new shared meeting without being called: what was settled, what someone absent has to know, and at most one point where the meeting and the plans or values pull apart. Both halves are off by default. The comment goes out without an approval card, once the owner has read what the bot would have said about past meetings. What concerns one person is a mention, or a private message if that person asked for it in their own direct chat.

**Why.** The owner's team wanted something that shows blind spots and priorities and advises without deciding, and he did not want talk with a bot to replace talk between people. A bot that only answers was hardly called. One comment per meeting, silent when nothing holds up, is the smallest thing that is present without filling the room.

**How it is held back.** The box's own model proposes, with no tools. Code drops a point whose quote is not in the meeting, or not in the note it is compared with, and caps the rest. A meeting naming someone's own money, health or a confidential negotiation waits for its author, and every other one is announced an hour before it is copied; `share: true`, written in a note by its author, skips the check and the hour. Once a note of a day was held or marked private, no other note of that day is shared unless its author says so in it, since a renamed and retitled note cannot be recognised. What may leave is named (sections), not what may not: spotting transcripts to cut them kept missing some.

**What it knows first.** Before it comments, the model names the meeting's subjects, and code searches the folders the team shares for paragraphs about them, so a remark can link what was said to something decided, promised or built before. The state of the team's repositories is written into a note of the vault (`[bots.<name>.repos]`): the bot, the comment's quote check and the team all read the same page, and reading it closes web search for that answer, so a private repository's titles do not reach a search. The plans are searched the same way instead of being handed over whole, and every paragraph carries the date of its note and its distance from the meeting: given whole, they outweighed the meeting twelve to one and every remark was tied to them.

**A second look.** A fresh turn that is not told it wrote the remarks says what is new in each and what somebody does next, then picks at most two (a setting); code keeps a picked remark only when no fault was named. On 35 past remarks marked by Claude, not by the owner, three runs kept 9, 8 and 6 of the 20 worth sending, and 1, 1 and 5 of the 15 others, against 12 and 5 for simply asking whether each was worth sending. The team's own words on what a good remark is did not change that. An unreadable answer sends nothing and is asked again.

**When it is asked.** Asked what to work on with a teammate, the bot answered from a board five months old. Each call is now told the day, the next 14 days, who asks and where the newest shared meetings are, by path and never by content, so opening one still closes web search (a file name can hold a meeting's title, which the docs say). The owner asked for the roadmap in its instructions: only the section on what comes next is there, written to hold nothing confidential, because that text does not close web search. Told when the team meets, and only with its own switch on (off by default, like the repositories note), it sends a calendar file in the standard format (the owner wants no Google link), its day found by a short question on the message alone because the model forgot it at the end of a long answer; the engine's calendar tool writes only to the owner's calendar, and nobody has to give the bot access to theirs. What a good remark is stands in a note the team edits, and both turns are told it.

**Rejected.** A GitHub tool for the bot: its titles would reach a chat turn that can still search the web, and nobody could see what it had read. Letting the model search the vault itself: the engine allows three searches a turn, and it spent them on the folder list. Moving the note: the vault's sync does not push deletions, so it could come back. An approval card per comment. The whole roadmap in the chat prompt: only a note the bot opens itself blocks a web search afterwards. A score or share per person: the bot compares tasks only.

**Known limits.** A quote that exists does not make a remark right. The check for personal passages is a model's and can miss one. D.216, still a draft, would read what members share on a Solid pod and keep open points; this reads meeting notes in a vault. The next step here, open points before a meeting, would take them from there where they exist.

**Who:** the owner, 2026-12-29 (the room, sharing at two people, no approval card after a trial, private messages by opt-in); shape, checks and build by Claude.

## D.220 — After an edit only the tests it can affect run, once somebody records them, and the gate still runs them all

**Decision.** `background/run_tests.py` with no arguments runs the tests whose recorded inputs differ from the files in front of it, and says how many it left out. The `test-map` job records the inputs while the box is idle, and is off until somebody switches it on in the Background panel: it runs the real tests unattended, and only someone who edits this code gains from it. Whoever runs the tests of an installed Pronis without a map gets all of them, on several workers, and one notice, once; in any other clone all of them run, without the notice. With a map, `--all` or `PRONIS_AFFECTED_TESTS=0` turns the selection off. An omp agent of the coding lane gets the same command, and the tests run by themselves after each of its edits. The gate, CI and the lane's `--check` run every test, as before.

**Whole files, not functions.** A test depends on each file it uses as a whole. The first version followed the single functions a test executed, which needs a list of everything that reads code without running it (`__doc__`, `getsource`, `globals()`). That list, a set of strings in `affected.py` itself, matched its own search, and since `coder.py` imports `affected.py`, 2,052 tests were tied to whole files without anyone seeing it. Measured properly, on 58 past commits with one map, following functions costs a median of 30 test-seconds and a mean of 134; whole files 35 and 226 (that map had 209 tests without a record, so its figures compare only with each other). The simpler rule was taken: 150 lines less, and a class of missed tests that cannot exist.

**Why.** The root suite is about 1,200 seconds of tests, and an agent, above all a small local one, waited for whole test files or guessed which to run. On 58 past commits undone one at a time, the selection held all 369 tests that broke, at a median of 42 and a mean of 219 seconds of tests; one commit in ten, touching a file nearly everything imports, still needs most of the suite. With code broken at random, 8,867 runs of left-out tests showed no miss (`docs/research/2026-12-29-affected-tests.md`).

**How it stays honest.** A test with no valid record runs. The record is made of the values themselves, not of "what git says changed", so a stale map only runs more. The gate names a failure the selection would have left out.

**Rejected.** coverage.py and pytest-testmon: they see Python code, and many of these tests read a script, a config or a folder. Recording on every run: twice the time in the loop it is meant to shorten. A bare `pytest` that skips tests: whoever reads "passed" would believe the suite ran. A Claude Code hook that runs the tests: a hook runs outside the tab's sandbox, so it would run code just written with none of its limits; `CLAUDE.md` names the command instead. Switching the job on because somebody ran the command: running tests once is not a yes to running them unattended.

**Known limits.** Nothing outside the repository is an input. A file most tests import, such as `background/coder.py`, still selects them all. What inside the repository escapes a record is listed in `docs/coding-lane.md`. The engine and the sidecars have no map yet. Whether a local model does better work with it is not measured.

**Who:** the owner, 2026-12-29 (asked, then "go for it"), and 2026-12-30 (whole files, off by default, a one-time notice: "agreed with the changes"); design and build by Claude.

## D.221 — A newer llama.cpp, updated on request, and CUDA only for who asks

**Date:** 2026-12-31 · **Files:** `machine/install/model-backend.sh`, `machine/install/install.sh`, `docs/models.md`

**Decision.** The pinned llama.cpp moves from b10853 to b13852. `model-backend.sh` now replaces an older build, after the new one has started once, and keeps the old one beside it; `install.sh` names the update and never runs it. `--cuda` installs upstream's CUDA build instead of Vulkan. Running a mixture-of-experts model larger than the graphics card is a documented set-up, off everywhere.

**Why.** The new build holds a large model's experts in RAM and the ones in use on the card, which puts a 35B model within reach of an 8 GB laptop. Until now no box ever moved to a newer pin: the script stopped at any binary that ran. Upstream's cache of experts works on CUDA and is unfinished on Vulkan. The CUDA build is twenty times the download and serves one brand of card, so it is not the default; the README's old reason, that no Linux CUDA build existed, no longer holds.

**Rejected.** Strata, the engine LowVRAMLab measured as faster (122 against 93 tokens per second on code, 113 against 65 on prose): a second engine means a second set of loading, metering, sleeping and key handling to keep working, for one kind of model on one kind of card. Worth weighing again if llama.cpp stays that far behind on a box of ours. Making this model a default or a ranking entry: nothing about it is measured here yet.

**Known limits.** No CUDA run was made: the box this was built on has no NVIDIA card. The new build's embeddings match the old one's (cosine 0.9994 or higher on three texts), so stored memory vectors stay valid. With the default chat model on a processor, both builds gave the same short answer, tool call and JSON reply, and both slept and woke.

**Who:** the owner, 2026-12-31 ("let's get the newer llama.cpp then! update the installer too"); design and build by Claude.

## D.222 — The sync keeps a person's own repositories level too, by fast-forward only, once they name the folder

**Decision.** `git_sync` also fetches and fast-forwards every repository in the folder named by `.pronis-shared/projects.toml`. Without that file, as on a new box, nothing changes. It never pushes, merges or resets one of them. Commits of the current branch that exist on one computer only are notified there once, again only when what it needs changes or after it was level, and written to `.pronis-shared/projects/<host>.json`, from which the Morning page names them on the other.

**Why.** The page summed up work in repositories whose commits the owner could not find on the computer he read it on: the summaries cross by Syncthing, the commits only by a push there and a pull here (owner, 2026-12-30).

**Rejected.** A list in `~/.config/pronis/sync.toml`: it is one box's own, so each computer would need it, and the setup card's tick rewrites that file whole. A private script for the owner: a second copy of the fetch, busy and conflict checks. Pushing as well: on several of these repositories a push deploys. Using `sync` as it is: it moves a branch by `reset --keep` once the server holds its changes, which is Pronis's own pull-request habit and nobody else's. Git's own defaults for the fast-forward: they replace a file `.gitignore` names (a local `.env`) with an incoming one, unstage work through `merge.autostash`, and run `post-merge` hooks unattended. Naming the commit in the notice's key: a repository committed to every day would restart the one-hour grace each time and never be said. Repeating the notice: a repository left diverged for months would say so every six hours.

**Known limits.** Only the branch a repository is on moves or is looked at. The fetch does not prune, so a branch deleted on the server still counts as pushed. The other computer reads the counts as of the last pass. There is no switch for it in the cockpit.

**Who:** the owner, 2026-12-31 ("part of git sync but a customized version of it for me not for everyone"); design and build by Claude.

## D.223 — The sync touches only the repositories a person names, and follows a reworded commit

**Date:** 2026-12-31 · **Files:** `machine/sync/git_sync.py`, `machine/sync/README.md`

**Decision.** `projects.toml` lists the repositories to sync in `repos`; `skip` is gone. A branch whose files are identical to the server's, with commits on both sides, moves onto the server's by `git reset --soft`. This overrules two parts of D.222: every repository in the folder, and never a reset.

**Why.** On the first box it ran on, most notices were about other people's projects, cloned once and held back by a lock file a build had rewritten. One of the owner's own was called diverged when only a commit's message differed.

**Rejected.** Keeping `skip`: every new clone would be synced until someone excluded it. Merging an uncommitted edit that applies cleanly: it changes a file someone may be working in.

**Known limits.** A reworded commit is followed only while the server has nothing newer on top. The old commit stays in the reflog.

**Who:** the owner, 2026-12-31 (only the ones you select); design and build by Claude.

## D.224 — The day and month cloud caps cover all of the owner's boxes

**Date:** 2027-01-01 · **Files:** `context/src/context/ledger.py`, `context/src/context/config.py`, `surface/src/surface/handlers/policy.py`

**Decision.** Each box's ledger writes its own day and month totals to `.pronis-shared/spend/<hostname>.json` after every paid call, and adds the other boxes' files when it judges a call and when it reports its spend. The cockpit also writes the synced caps into this box's `cloud-caps.json` on every budget poll. The task cap stays per box.

**Why.** The dial and its caps were synced (D.59), but each box counted only its own calls, so a $2 day was $2 on each. The enforced cap did not sync either: only a click published it, so a box showed the other's new $2 cap while still enforcing its own old $6.

**Rejected.** Reading the cloud cost already in `.pronis-shared/boxes/` (D.27): it has no month total, and is written every five minutes at best, or only when the box is idle where the separate timer is off, which is not while a run is spending. Refusing calls when another box's file cannot be read: one broken file would stop every box.

**Known limits.** A box that is offline counts at its last report, and boxes spending in the same few seconds can pass the cap by those calls. A box on an older release is not counted until it updates.

**Who:** the owner, 2027-01-01 (the spend should sync like the limit does); design and build by Claude.

## D.225 — A picture request that carries pictures goes to a model that reads them

**Date:** 2027-01-02 · **Files:** `context/src/context/boxes.py`, `context/src/context/config.py`, `context/src/context/guests.py`, `engine/src/openjarvis/tools/image_tool.py`

**Decision.** `POST /v1/images/generations` takes `images`. With any, the box's `PRONIS_IMAGE_EDIT_MODEL` (Qwen-Image-2.1) draws from them; with none, `PRONIS_IMAGE_MODEL` (Z-Image-Turbo) draws as before. The engine sends the pictures of the message being answered by itself, and an earlier one only when the model names it. The listing's `media.image.references` says whether the box holds such a model, and without it the engine describes the pictures in words as it did. A friend needs the tick that lets them make videos, or the one that lets them pick any model.

**Why.** Z-Image-Turbo takes text only, so a picture "based on this one" was drawn from a description of it. The door is the one place the web chat, the desktop app and the phone app all pass through.

**Rejected.** Asking the chat model to pick the image model: it would have to know what the box holds, and a small one forgets the pictures. Sending every request to Qwen-Image-2.1: it takes minutes where Z-Image-Turbo takes seconds. Using any picture of the conversation: a later "draw a cat" would be drawn from an unrelated photo.

**Known limits.** On a Tiiny, Qwen-Image-2.1 does not fit beside a large chat model: drawing stops the chat model, and the next message starts it again. Its licence is non-commercial. A picture the assistant drew is not itself a source for the next one.

**Videos, the same day.** A video model on the box takes a first frame and sometimes a last one, never pictures as an inspiration. `video_generate` takes `references`: the engine asks the image route for a first frame drawn from them, then films it, so any video model that starts from a picture gets this. Several pictures in the message and none named are references; one picture alone is still filmed as it is, because "make this move" is the common request. The door also takes the size from the box's own list when none is asked for and allows 1344x768, the only size SANA-Video 2.5 makes. Rejected: MiniMax-H3, whose reference variant reads pictures directly, because its licence excludes the European Union.

**Who:** the owner, 2027-01-02 (route by whether the request carries pictures, and the same for videos); design and build by Claude.

## D.226 — A video made without sound gets music from the box

**Date:** 2027-01-02 · **Files:** `context/src/context/boxes.py`, `context/src/context/config.py`, `engine/src/openjarvis/tools/video_tool.py`

**Decision.** After `POST /v1/videos/generations` has made a clip with no sound track, the door stops the video model, starts the box's music model (ACE-Step), lays the stretch of its 20 seconds that grows the most under the clip, and answers once. This is the default; the request's `music` is `false` for none, or names a style. When music will follow, the picture models are stopped before the filming so that the chat model can stay, and what ran before comes back behind the answer, except the model that only drew the first frame. A chat model chosen during the video stays instead. A box makes one video at a time, from that first stop until its models are back, because each video stops models the next would be using. `x-pronis-music` says `added` or `failed`; music that fails never costs the video.

**Why.** The models do not fit together on a Tiiny (chat 48 %, music 40 %, pictures 32 %, video 32 %), but the picture model is out for the video anyway, so the music model can take the video model's place for a minute. The default mood is the one the owner picked among three.

**Rejected.** A second call from the engine: the door would put the models back and take them out again in between, and every caller would need ffmpeg. Sound effects from MMAudio: it runs on a graphics card, not on the Tiiny, and its weights are non-commercial. Music behind a switch that is off: the owner asked for it by default.

**Known limits.** A video takes one and a half to four minutes longer, since the box starts the same music model in 42 seconds one time and 170 the next. Without music nothing is put back, as before (except after a video that could not be made, when the model that draws from pictures had been stopped for it): each model starts again at its next request, and so does a chat model that the drawing of a first frame had pushed out. A video whose model makes its own sound keeps it and gets no music. When the box hangs off another of the owner's computers, the listing does not say that videos get music; the answer still does.

**Who:** the owner, 2027-01-02 (music after the video, by default, in that mood); design and build by Claude.
