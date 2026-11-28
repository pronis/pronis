# Pronis rename

The owner renamed the system's outer name from HAI OS to **Pronis** (Personal Reasoning Orchestrator: Notices, Interprets, Serves) on 2026-11-27, and the wake word from "hey jarvis" to "hey pronis". This pass changes what a person sees or hears; code identifiers wait for the public release (which needs a website first).

## Scope

Change:

- Text a person reads: UI strings, notification app names, documentation pages (`docs/*.md`, `docs/HAI-OS.html`, READMEs), the tour, addon descriptions, install messages.
- Text a model reads about itself: prompts that name the system (e.g. `SOUL.shared` "What you are running on").
- The wake word default, "hey jarvis" to "hey pronis", everywhere it is a default, a label or a check's spoken phrase.

Leave as is:

- Code identifiers, repo names (`hai-*`), systemd unit names, ports, paths, env vars, config keys, file names (`docs/HAI-OS.html` keeps its name).
- Code comments and docstrings (they go with the identifier rename at release).
- History: `DECISIONS.md`, `REPORT.md`, `PROGRESS.md`, `BATCH.md`, changelogs, dated plans under `docs/plans/`, measured results quoted with their date.
- Any string code matches on: a window title (`HAI OS avatar`, matched by xdotool, KWin and ActivityWatch), a vault path (`Work/Plans/HAI OS/...`), an `app_name` compared elsewhere. Listed in the chunk's report instead.
- `hai-memoryfield/` (written only through `memory_write`).
- `@jarvis` (the chat trigger) and the engine name OpenJarvis: open question for the owner. The model itself answers as Pronis, with OpenJarvis named only as its engine (the owner, 2026-11-28).

## Chunks

Each chunk runs its repo's suite unsandboxed, commits on its branch with a pathspec, then runs `./.conductor-check` and quotes the closing line.

| # | Repo | What | Done-check |
| --- | --- | --- | --- |
| 1 | hai-surface | Header name and hover (Personal Reasoning Orchestrator: Notices, Interprets, Serves) on hover and keyboard focus, header fit re-measured | cockpit leg incl. keyboard-focus check; screenshots 1400/800 px. Done: cdbc89f |
| 2 | hai-voice | Wake default "hey pronis" in code, unit, addon description, README, `docs/voice.md`, checks' spoken phrase and near-misses; "HAI OS" prose | `scripts/live_wake_check.py --phrase "hey pronis"`: recall and false wakes reported against the jarvis baseline (91%, 0/120); suite; gate |
| 3 | hai-os root | Docs, `docs/HAI-OS.html`, README, SOUL.shared, catalogue and install text, tour, notification text | suite; gate (needs `~/.cargo/bin` on PATH) |
| 4 | small sidecars | hai-context, hai-hands, hai-money, hai-prospects, hai-research, hai-senses, hai-texting: user-facing strings and docs | each repo's suite and gate |
| 5 | EvolveJarvis | Guest app wake default and settings label, its UI strings; branch `evolve`, code and tests only | frontend tests; the guest app reaches users only with its next release |
| 6 | hai-surface | Wake label and defaults (`gateway.py`, `handlers/models.py`, `cockpit/*.js`, `index.html`), remaining UI strings and `docs/` | suite; gate |

## Status (2026-11-27)

- Chunk 1 done (hai-surface cdbc89f, gate OK). Chunk 3 done (hai-os 3503738, dff383c); its gate reds were two upstream OpenJarvis changes, fixed in 30988b6. Chunk 5 committed (EvolveJarvis a920dde0) but its wake keyword is blocked, below.
- Wake word blocked: "hey pronis" fires on 11% of synthetic utterances on the gigaspeech keyword spotter, against 91% for "hey jarvis" (0 false wakes either way). A sweep of 21 respellings on the same Kokoro audio peaked at 57% ("hey prawn is"), 59% with "hey prawn is" and "hey prawnis" spotted together, all with 0 false wakes. The wake word therefore stays "hey jarvis" everywhere: hai-voice 037ed67 renames only its prose, EvolveJarvis a642c649 puts the guest app's spotter line and labels back. The owner kept "hey jarvis" (2026-11-27), and with it the `@jarvis` trigger.
- Chunk 4 done (hai-context b3c5da4, hai-hands 08a478c, hai-money fc8aa17, hai-prospects 8335ac3, hai-research 64d3901, hai-senses df05e6d, hai-texting 8c6aedf). Three of their gates were red on stale lockfiles after EvolveJarvis raised its dependency floors: relocked in hai-research c18b013 and hai-texting 15b6720; hai-senses 5e1d370 also swapped `aioresponses` (broken on aiohttp 3.11+) for a loopback fake homeserver. hai-context's gate was red on one Stop test that failed on a clean checkout too: a race in the test since 90dc832, not a leak, fixed in hai-context 7297858.
- Chunk 6 done (hai-surface 8edc309, 68a8355). Another box's engine kept the old constitution after a pull until install.sh reran: git_sync now recomposes the personas (hai-os 5f3fe6c).

A commit to hai-surface, hai-context, EvolveJarvis or hai-research restarts its unit through git_sync, which waits while a Talk turn, a run or an `@jarvis` turn is live.
