# machine/boot — nothing owned starting the composition (PRD R12)

Nine processes had no owner: nothing started them, ordered them, restarted a
crashed one, or made a degraded one visible instead of silently absent. This
directory is systemd `--user` units for all of them (no sudo — RULES.md), plus
`haictl.py status`, which reads real `systemctl --user` state and each
service's own health path so a wedged process (state `active`, port dead)
shows up the same as a stopped one.

## Prerequisites

- `~/.config/hai/token` must exist and be non-empty before `hai-context`,
  `hai-surface` or `hai-senses` will start — each reads it at startup and
  refuses loud if it's missing (`read_token` in each sidecar's `config.py`).
  Minting it is a one-time step, not part of this task:
  `mkdir -p ~/.config/hai && umask 077 && openssl rand -hex 32 > ~/.config/hai/token`.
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
systemctl --user enable --now hai.target
machine/boot/haictl.py status
```

`install.sh` never enables or starts anything itself — that's the line where
this stops being "commit as evidence" and starts touching the owner's running
session.

## The services, real entrypoints only

| Unit | Runs | Port | Health |
|---|---|---|---|
| `hai-llama-server.service` | `llama-server` (llama.cpp, built per `TIINY.md`) | `:8080` | `GET /health` |
| `hai-context.service` | `hai-context` (context proxy) | `:18701` | `GET /healthz` |
| `hai-gateway.service` | `jarvis serve` (EvolveJarvis) | `:8000` | `GET /health` |
| `hai-surface.service` | `hai-surface` (AG-UI gateway) | `:18700` | plain reachability (WS-only, no health path) |
| `hai-senses.service` | `hai-senses` (ingest door) | `:18702` | `GET /healthz` (unauthenticated probe still gets a response, which is all a status check needs) |
| `hai-senses-activitywatch.service` | `python -m adapters.activitywatch` | — | systemd state only |
| `hai-senses-watchdog.service` | `python -m adapters.watchdog` | — | systemd state only |
| `hai-senses-dbus-notify.service` | `python adapters/dbus_notify.py` | — | systemd state only |
| `hai-scheduler.service` + `.timer` | `background/runner.py` (BG3's job manifest) every 5 min | — | exit code of the last run |
| `hai.target` | wants everything above | — | `haictl.py status` |

Ordering: `hai-context` and `hai-gateway` both `Wants=`/`After=` `hai-llama-server`
(the one confirmed local model backend); `hai-surface` the same against
`hai-gateway`; the three senses adapters `Requires=`/`After=` `hai-senses`
and are `PartOf=` it (stop when it stops). Every long-running unit is
`Restart=on-failure`; `ExecStartPost` runs `wait-healthy.sh` against the
service's own port so a process that starts but never opens it fails the
unit — combined with the restart policy, that is the health check, not just
a log line.

**Not decided here**: whether `jarvis serve`'s own model backend should point
at `hai-context`'s proxy (`:18701`) instead of `llama-server` directly
(`:8080`) is the same open wiring item `TIINY.md` §4 already named for the
cloud tier — `ServerConfig`'s engine backend defaults to `:8080` today, so
that is the dependency encoded here; making the context proxy sit *in front*
of every request is a config change for whoever picks the routing, not a
boot-layer decision.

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
