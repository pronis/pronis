# machine/doctor — what every part of the composition actually says

Two scripts, both stdlib-only, both runnable on a box with nothing started.

- `hai-doctor` — asks every part of the composition and prints its answer **verbatim**: the HTTP status line and the first bytes of the body, the exact `OSError`, the stat of a file. Never a summary; a summary is exactly where the one detail that names the fault goes missing. Writes a JSON twin to `machine/doctor/last.json` by default (gitignored — it is a run artifact); `PRONIS_DOCTOR_JSON` overrides the path, and `--json` wins over both — the same convention as `PRONIS_TOKEN_FILE`, and how a test driving `install.sh` (which invokes `hai-doctor` with no flag) keeps its run out of the live file.
- `hai-smoke` — a fresh venv in a temp dir, the networked sidecars installed from their own repos, everything started, then `hai-doctor` asked whether they answer. Nothing it creates outlives the run.

`pronis status` (D4) answers a different question and stays: _is the unit up_. This answers _what did the part say_, including for parts systemd never holds.

## Statuses, and why the last two differ

|            |                                                              |
| ---------- | ------------------------------------------------------------ |
| `up`       | answered the way its own supervision config expects          |
| `impaired` | there, and answered wrongly — wedged, empty, mispermissioned |
| `absent`   | nothing there at all: not started, not built, not minted     |
| `missing`  | an optional program never installed here: a note, no fault   |

`impaired` is the state a boolean health check loses. A `503` from a llama-server still loading its weights, a token file that exists but is world-readable, a unit `active` whose port never opened: each is a live process you can fix, not a missing one you must install.

## `wired` — the honest capability flag

Every row in `last.json` carries `wired`. It is `false` for a part nothing in the composition calls yet — voice (a per-call CLI and an idle batch job, no daemon), texting (parsers, no listener), research (a library that reaches the model through the context proxy), and the anneal MCP store. An unwired part that is absent is its correct state, so it never fails the exit code. It is still printed: a piece that has not been built yet stays visible (PRD R12) rather than dropping out of the picture.

Exit code: `0` when every **wired** part is up. `--require context,senses` narrows the judgement to exactly the named parts (substring match) — that is how `hai-smoke` asserts its own scope green without demanding a model server it never started. A red run prints the first red line again at the bottom.

## The port table is D4's

`load_port_table()` reads `machine/boot/units/*.service`: each unit's `ExecStartPost=… wait-healthy.sh <url> <timeout> <mode>` is the URL that unit already blocks its own start on, and `${LLAMA_PORT}` resolves from that unit's own `Environment=` lines. The table in `doctor.py` is the fallback used verbatim when `machine/boot/units/` is absent — one port table, D4's, not two that drift. The two model rows (`model endpoint`, `embed endpoint`) name no unit: they probe the public socket ports (:18703, :18706), which start the model on demand, because each unit's own health URL is a backend port that is closed whenever the model idles off. The `model endpoint` row therefore waits up to 60 seconds, since its own probe can start a cold load (7 seconds measured on 2026-11-14, up to 40 in D.63); every other http row waits 5.

Besides `install.sh`, the chat agent's `system_status` tool (`machine/system/status.py`) runs the doctor on every ask, so the report it reads is fresh (D.108).

`hai-doctor --recheck` asks again only the parts the last report has not up, writes their rows back with a `checked_at` time, and prints nothing. The cockpit's server (`machine/boot/cockpit_server.py`) runs it each time the page reads a report holding a red part, at most every 10 seconds, so a part that came back loses its chip without anyone running the doctor. It never asks the parts that were up, because the embedder and model probes wake the graphics card.

## The local tokens

Read in-process from `~/.config/pronis/tokens/doctor` (`PRONIS_TOKEN_DIR` overrides the directory, `PRONIS_TOKEN_FILE` the pre-migration single file, same convention as every sidecar) and sent as `Authorization: Bearer` to `127.0.0.1` only, for the three ports that authenticate. It is never printed, never written to the JSON twin, and never passed on a command line (Spec 2 rule 5) — the token row reports size and mode, and flags anything looser than `0600` as `impaired`. `~/Documents/vault` is probed with `os.access`, an entry count, and `require="AGENTS.md"` — a directory that is readable but does not carry that file (the wrong path, or an empty stand-in) is `impaired`, never a false `up`.

## voice / texting / research: import and call, not just "the directory exists"

A readable directory proves the checkout is there, not that the package still imports or that its logic still does what it says. These three are `kind: "import"`: `probe_import` puts the sidecar's `src/` on `sys.path` (dropping any stale copy from `sys.modules` first, so a path that changed since the last import — a test's broken fixture, a reinstalled checkout — is never masked by a cached one), imports the module, and calls one cheap, pure, already-existing function against it — no hardware, no network, no model, no vault write:

- `voice` — `voice.frames()`, the stdlib-only PCM chunking `audio.py` exists for.
- `texting` — `texting.resolve()`, the handle → display-name lookup.
- `research` — `research.wiki.grade()`, the mechanical evidence-grade rule (`quoted` / `paraphrased` / `inferred`) `wiki.py`'s own docstring calls out as "never a judgement" — deterministic on its three arguments, no fetch.

A broken import, a raised exception, or a call that returns the wrong answer is `impaired`; the sidecar not checked out at all is still `absent`, the same skip shape as before.

`anneal mcp` is `kind: "command"`: `probe_command` runs `anneal-memory --version` and reads the exit status (`RULES.md` still forbids touching the store — `--version` never opens it). A present-but-broken binary is `impaired` instead of the old "present, not invoked" `up`.

`agent launchers` is `kind: "command"` too, but the command is hai-surface's own check, run by its interpreter: `python -m surface.terminals.records --check`. For every launcher that takes a task (Claude Code, omp and their variants, the tabs Talk's `code` tool can open), it looks the program up on the PATH a cockpit tab gets and runs it with `--version`, and prints one line, problems first, each naming the tabs it breaks. A program that is not installed is `missing` (exit 3 from the check): its button is still in the Terminal panel and fails on click, but nobody has to install every launcher, so it is an amber note in the cockpit and never fails the exit code. A program that is installed and fails to start is `impaired`, and outranks a missing one. Only the program is checked, not its own setup (an omp profile, a login). omp is a bun script whose start took 3 to 6 seconds cold, so the row's timeout is 15 seconds and the programs run at once.

Verified 2026-09-07, `machine/doctor/doctor.py` run directly (not `hai-smoke` — that loads a 639 MB model and starts five services), sandboxed, no HAI services running on this box (the five HTTP rows are correctly `absent` — connection refused — not the point of this excerpt):

```
voice               up       — voice.frames(8 samples, size 4) -> 2 frames
texting             up       — texting.resolve('alice', {'alice': 'Alice A.'}) -> 'Alice A.'
research            up       — research.wiki.grade(url, quote, text-with-quote) -> 'quoted'
anneal mcp          up       — ~/.local/bin/anneal-memory --version -> exit 0 anneal-memory 0.9.9
vault               up       — ~/Documents/vault: readable directory, 39 entries
```

## `senses queue` — growth without a reader, not a size

The perception queue (`~/.local/state/hai-senses/queue.db`, `$PRONIS_SENSES_QUEUE` if the sidecar was pointed elsewhere) is the one part with a bound of its own. It is `kind: "queue"`: `probe_queue` opens the file read-only over its own connection — it must never block or disturb the ingest door writing to it — and reports the unacked depth, the bytes on disk including the `-wal`, and how long the head of the queue has waited.

The condition is `impaired` only when both halves hold: at least `QUEUE_DEPTH_LIMIT` (1000) unacked events **and** a head older than `QUEUE_STALL_S` (3600 s). That is the shape of a queue growing with nothing reading it, which is what T12 records the composition running in for a day. Size alone would have been the wrong control — the queue is allowed to be big. Depth alone reds a burst a healthy consumer is already draining (32 rows per 1 s poll clears 1000 in about half a minute); an old head alone reds one poison row retrying while the rest of the queue drains fine.

A missing db is `absent`, the same shape as any other missing path: the door creates the file when it starts, so on a box where senses is up and this file is not, something is wrong — and on a box where senses was never started, the `senses :18702` row is already red beside it.

## Running it

```sh
machine/doctor/hai-doctor                          # the whole composition
machine/doctor/hai-doctor --require context,senses # judge those two only
machine/doctor/hai-smoke                           # install from repos, boot, assert
machine/doctor/hai-smoke --systemd                 # boot via D4's units — review day only
```

The board opens with a count line (`hai-doctor  19 parts: 17 up, 1 impaired, 1 absent`), then one row per part: a status glyph (`●` up, `◐` impaired, `○` absent), the name, the status, and the probe's answer. A long answer wraps under its own column, every word kept, with the continuation dimmed so the first line of each row stays the one the eye reads. The home directory prints as `~`; the JSON twin keeps the full path. Colour only when stdout is a terminal and `NO_COLOR` is unset; a row that cannot fail the run (turned off, or unwired and not up) is dimmed instead of red. The run transcripts below are older captures in the previous one-line format.

`--systemd` is not the default on purpose: `systemctl --user` talks to the owner's live session bus, which an unattended task must never touch.

## A real run, verbatim

`hai-smoke`, 2026-09-06, this box, sandboxed, llama.cpp already built and the EvolveJarvis venv already synced, nothing else running (26s). Its `voice`, `texting`, `research`, `anneal mcp` and `vault` lines are the pre-`b48edba` existence checks, kept as run: those five rows are the import/`--version`/ `require` probes above since the next day.

```
hai-smoke: venv in /tmp/claude-1000/hai-smoke.TyqvPk
hai-smoke: installing hai-context
hai-smoke: installing hai-surface
hai-smoke: installing hai-senses
hai-smoke: completion on ~/Documents/models/Qwen3-0.6B-Q8_0.gguf crossed the proxy (0 -> 1 POSTs logged)
hai-smoke: skip hai-hands — MCP server over stdio-per-client, no daemon
hai-smoke: skip hai-voice — per-call CLI plus an idle-triggered batch job, no daemon
hai-smoke: skip hai-texting — parsers only, no listener
hai-smoke: skip hai-research — library reached through the context proxy, no port of its own
hai-smoke: skip pronis/background — pronis-scheduler.service is a oneshot the .timer fires, not a daemon
hai-smoke: skip pronis/memory — in-process library consumed by background/dream_tick.py, no daemon
hai-smoke: doctor
openjarvis server   up       — GET http://127.0.0.1:8000/health -> 200 {"status":"ok"}
model endpoint      up       — GET http://127.0.0.1:18703/health -> 200 {"status":"ok"}
surface :18700      up       — GET http://127.0.0.1:18700/ -> 426 Failed to open a WebSocket connection: invalid Connection header: close. You cannot access a WebSocket server directly with a browser. You need a WebSocket clie…
context :18701      up       — GET http://127.0.0.1:18701/healthz -> 200 ok
senses :18702       up       — GET http://127.0.0.1:18702/healthz -> 200 {"ok": true, "pending": 0}
voice               up       — ~/Documents/GitHub/pronis/voice/src/voice: readable directory, 11 entries
texting             up       — ~/Documents/GitHub/pronis/texting/src: readable directory, 1 entries
research            up       — ~/Documents/GitHub/pronis/research/src/research: readable directory, 22 entries
local tokens        up       — /tmp/claude-1000/hai-smoke.TyqvPk/tokens: 7 principals (cockpit, doctor, evals, gateway, scheduler, senses, surface)
anneal mcp          up       — ~/.local/bin/anneal-memory: executable, present (not invoked)
vault               up       — ~/Documents/vault: readable directory, 38 entries

json twin: /tmp/claude-1000/hai-smoke.TyqvPk/doctor.json
hai-smoke: OK — context,senses,surface,model endpoint,openjarvis server all up
```

All five parts that carry a long-running HTTP daemon come up from their own repos in this one run: the three sidecars (pip-installed into the smoke venv, as before) plus `llama-server` and `jarvis serve`, now started directly from their own already-built binary/venv — `llama.cpp/build/bin/llama-server` and `engine/.venv/bin/jarvis`, same paths D4's units exec — and waited on with the same `wait-healthy.sh` D4 already owns. `jarvis serve` is pointed at a throwaway `OPENJARVIS_HOME` and a config that names the context proxy as its `[engine.llamacpp]` host, and forced onto that engine with `-e llamacpp`: `recommend_engine()` picks by GPU vendor and returns `ollama` on this box, not the llamacpp-via-context-proxy contract SYSTEM.md documents, so left to its own default the gateway would start against the wrong engine. Either binary missing (not built yet — `machine/TIINY.md`'s recipe, or `uv sync --locked` in EvolveJarvis) is a named skip, not a failure, mirroring the `ConditionPathExists` skip-clean shape `pronis-llama-server.service` itself uses.

The `crossed the proxy` line is the one assertion a green board cannot fake. A completion that answers proves nothing about the hop — measured 2026-09-06, with `llama-server` on `:8080` the engine reached it directly and returned a valid completion while `hai-context` logged only `GET /v1/models`, so the context window, the ledger, KV slots and escalation were all skipped and every health check stayed green. `hai-smoke` therefore counts the `POST /v1/chat/completions` lines in the proxy's own access log around the request and fails when the count does not move; the backend port that keeps it true is `machine/contracts/test_engine_reaches_the_proxy.py`'s subject. Pointing `LLAMA_PORT` back at `8080` reproduces the bypass: `hai-smoke: FAIL — the completion never crossed hai-context (:18701)`.

The remaining six components have no long-running daemon at all — `hai-hands` (stdio-per-client MCP), `hai-voice` (per-call CLI plus an idle batch job), `hai-texting` and `hai-research` (libraries, no listener), and `pronis/background` / `pronis/memory` (a oneshot behind a timer, and an in-process library) — so `hai-smoke` names each one with its reason instead of starting anything, the same honesty `hai-doctor`'s `wired: false` already carries for these rows.

**On a real box**, after `machine/boot/install.sh` and `systemctl --user start pronis.target`, `hai-doctor` with no arguments must exit `0`. Nothing inside a sandboxed task can prove that (own network namespace, no session bus, RULES.md) — it is a review-day step, same as D4's first boot.

## Tested

`test_doctor.py` drives every probe against injected fakes: each of `up`, `impaired` and `absent` for HTTP (including the WS-only endpoint whose `426` is _up_), the token file (missing, empty, world-readable, good), a path (missing, unreadable, readable, missing a required entry), a command (missing, not executable, a nonzero exit, a real invocation) and an import (missing directory, an import that raises, a call that raises or returns the wrong answer, and — against real `voice`/`texting`/`research` fixtures — the genuine pass); the bearer sent only to the parts that authenticate; D4's port table read, its `${VAR}` resolved, and the fallback used when the units directory is gone; the exit code with and without `--require`; and that neither the printed table nor the JSON twin ever contains the token. The queue probe is driven against a temporary db carrying hai-senses' own schema, never the live store: depth with a stalled head is `impaired`, and each half on its own — a deep burst a reader is working through, a single old unacked row — stays `up`.
