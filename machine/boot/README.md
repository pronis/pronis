# machine/boot — nothing owned starting the composition (PRD R12)

Nine processes had no owner: nothing started them, ordered them, restarted a
crashed one, or made a degraded one visible instead of silently absent. This
directory is systemd `--user` units for all of them (no sudo — RULES.md), plus
`haictl.py status`, which reads real `systemctl --user` state and each
service's own health path so a wedged process (state `active`, port dead)
shows up the same as a stopped one.

## Prerequisites

- `~/.config/hai/tokens/` — one token file per principal — must exist before
  `hai-context`, `hai-surface`, `hai-senses` or `hai-gateway` will start; each
  reads it at startup and refuses loud when neither it nor the pre-migration
  `~/.config/hai/token` is readable (`read_tokens` in each sidecar's
  `config.py`; the gateway unit exports `tokens/gateway` as `LLAMACPP_API_KEY`).
  The units still condition on `~/.config/hai/token`, which the installer always
  leaves in place as the gateway's own secret.
  `machine/install/install.sh` mints them, along with everything else below.
- `~/Documents/GitHub/llama.cpp/build/bin/llama-server` must be built (B5's
  recipe, `machine/TIINY.md`) — its unit's `ConditionPathExists` skips it
  cleanly, not as a failure, until then.
- Each sidecar (`hai-context`, `hai-surface`, `hai-senses`) needs its own
  `uv sync`'d `.venv/` already built — the units call the venv's own console
  script directly, never `uv run` (a per-start dependency resolution has no
  place in a restart loop).

## Install

```sh
machine/boot/install.sh              # symlinks units into ~/.config/systemd/user, daemon-reload
machine/boot/haictl.py start         # enable --now hai.target (+ the sync timer, if wired), then status
```

`install.sh` never enables or starts anything itself — that's the line where
this stops being "commit as evidence" and starts touching the owner's running
session. `haictl.py start` is that line: it runs `systemctl --user enable
--now hai.target`, and `hai-git-sync.timer` too when the composition root has
a `forgejo` remote (nothing to sync otherwise), prints each command before
running it, and finishes by polling health and printing the same table
`status` prints — bounded, so a dead service still returns control instead of
hanging. `--dry-run` prints the commands and executes nothing.

The first `haictl.py status` after install also prints a one-line suggestion
to run `hai-scientist` (the interview, built in hai-research), gated on
`~/.config/hai/scientist-suggested` so it shows exactly once; the interview
stays invocable by hand any time after, marker or not, and is never
auto-run or gated on here.

## The services, real entrypoints only

| Unit | Runs | Port | Health |
|---|---|---|---|
| `hai-llama-server.service` | `llama-server` (llama.cpp, built per `TIINY.md`) | `:18703` | `GET /health` |
| `hai-llama-embed.service` | a second `llama-server`, `--embeddings` only, on the embedding GGUF — the memoryfield's embedder (D.42) | `:18706` | `GET /health` |
| `hai-context.service` | `hai-context` (context proxy) | `:18701` | `GET /healthz` |
| `hai-gateway.service` | `jarvis serve` (EvolveJarvis) | `:8000` | `GET /health` |
| `hai-surface.service` | `hai-surface` (AG-UI gateway) | `:18700` | plain reachability (WS-only, no health path) |
| `hai-senses.service` | `hai-senses` (ingest door) | `:18702` | `GET /healthz` (unauthenticated probe still gets a response, which is all a status check needs) |
| `hai-cockpit.service` | `python3 -m http.server` over `hai-surface/cockpit/` (and `avatar/`, a symlink inside it) | `:18704` | `GET /` (the page itself) |
| `hai-senses-activitywatch.service` | `python -m adapters.activitywatch` | — | systemd state only |
| `hai-senses-watchdog.service` | `python -m adapters.watchdog` | — | systemd state only |
| `hai-senses-dbus-notify.service` | `python adapters/dbus_notify.py` | — | systemd state only |
| `hai-scheduler.service` + `.timer` | `background/runner.py` (BG3's job manifest) every 5 min | — | exit code of the last run |
| `hai.target` | wants everything above | — | `haictl.py status` |

Ordering: `hai-context` and `hai-gateway` both `Wants=`/`After=` `hai-llama-server`
(the one confirmed local model backend); `hai-surface` the same against
`hai-gateway`, and `hai-cockpit` the same against `hai-surface`; the three
senses adapters `Requires=`/`After=` `hai-senses`
and are `PartOf=` it (stop when it stops). Every long-running unit is
`Restart=on-failure`; `ExecStartPost` runs `wait-healthy.sh` against the
service's own port so a process that starts but never opens it fails the
unit — combined with the restart policy, that is the health check, not just
a log line.

**Decided by the installer, not here**: `jarvis serve` reaches the model
through `hai-context` (`:18701`), not `llama-server` (`:18703`) directly —
`machine/install/install.sh` writes that `[engine.llamacpp] host` into
`~/.openjarvis/config.toml`, so this unit `Wants=`/`After=` the proxy and
carries the token the proxy demands. The routing is a config change, as
`TIINY.md` §4 said; the boot layer only follows it.

## Two services with no unit — a documented gap, not an oversight

- **Voice.** `hai-voice` has no daemon. The "live turn" is a one-shot CLI
  (`python -m hai_voice in.wav out.wav`) and the transcription job is
  idle-triggered through `background/jobs.toml` (already BG3's job, not
  boot's). There is nothing here that stays up long enough for `systemctl`
  to hold, restart or health-check — writing a fake wrapper loop just to
  have a unit would be inventing a process that doesn't exist.
- **MCP servers.** Both `jarvis mcp serve` and `hai-hands` speak JSON-RPC
  over stdio, one process per connecting client — the client spawns them,
  so there is no shared listener for a systemd unit to keep up.

`haictl.py status` lists both anyway, flagged `--` with the reason, rather
than dropping them from the picture — the gap itself is the thing R12 says
must stay visible.

## What's tested here vs. what waits for a real box

`test_haictl.py` drives the status script against fakes (`systemctl --user`
and each HTTP probe are injected callables) — process-up, process-failed,
health-ok, health-unreachable-while-"active", and the no-unit gap rows all
covered headlessly. `systemd-analyze verify` — the other headless check this
task named — cannot run inside this sandbox: it fails
`Failed to setup working directory: Read-only file system` even against a
two-line trivial unit with no `WorkingDirectory=` of its own, so this is the
sandbox's own namespace restrictions, not a defect surfaced in these units.
Lint them for real the moment a shell outside the sandbox is available:

```sh
for u in machine/boot/units/*; do systemd-analyze verify --user "$u"; done
```

**First boot is a review-day step**, same as `TIINY.md`'s: run `install.sh`,
enable `hai.target`, and confirm `haictl.py status` shows every unit `OK`
against the real llama-server, sidecars and token — nothing here can prove
that from inside a sandboxed task (own network namespace, RULES.md).
