# machine/boot — nothing owned starting the composition (PRD R12)

Nine processes had no owner: nothing started them, ordered them, restarted a crashed one, or made a degraded one visible instead of silently absent. This directory is systemd `--user` units for all of them (no sudo — RULES.md), plus `pronis_cli.py status`, which reads real `systemctl --user` state and each service's own health path so a wedged process (state `active`, port dead) shows up the same as a stopped one.

## Window registration (experimental, opt-in per account)

By default, including after an unattended update, `pronis.target` still starts the existing supervised window directly. No desktop registration, compositor config edit or new login is required for existing Hyprland, GNOME, Plasma or Cinnamon users. The installer never selects a mode from its own desktop.

To try session-aware startup, save any cockpit work first. Stop Pronis with `pronis down`, then from the checkout root run:

```sh
config=${XDG_CONFIG_HOME:-$HOME/.config}
mkdir -p "$config/pronis"
touch "$config/pronis/session-window"
sh machine/boot/install.sh
python3 -I machine/boot/window_session.py upgrade
pronis up
```

The marker selects `session-units/` on every setup. This affects **all** logins of this user, not just GNOME. Only opt in if every desktop you need has a registration method below; an unregistered desktop will wait, not fall back to a possibly stale display. To switch back, run `pronis down`, stop the GNOME registrar with `systemctl --user stop pronis-window-gnome.service`, remove only the marker above and any Hyprland include you added, then rerun `sh machine/boot/install.sh` and `pronis up`. Log out of other registered desktops before switching. Setup retires old direct window enablement links on opt-in; returning to direct mode restores the normal target dependency, not custom enablement links.

The desktop hook registers a login, **not** a window. The first eligible login holds a private runtime lock through user switching. Logout or death of the hook releases it. The composition's `pronis-window-session.service` selects that registration and requests only `pronis-window.service`. The latter checks the selection again and execs the GTK program in place, keeping the main PID, restart policy and watchdog. `down` disarms the coordinator first. A healthy coordinator waiting for a login is different from a failed window.

- GNOME Wayland: `gnome-session.target` starts `pronis-window-gnome.service`. The helper checks the supplied Wayland socket's same-user peer against the bus owner of `org.gnome.Shell`. It does not need `XDG_SESSION_ID`, a Shell extension, or a running `xdg-desktop-autostart.target`. The launcher uses the explicit local DISPLAY and XAUTHORITY through libxcb and requires the X11 listener to have the same peer PID. This assumes Mutter created the XWayland listener; other arrangements fail closed. Native GNOME X11 is not covered.
- Standalone Hyprland: in a compatible hyprlang configuration, include `source = ~/.local/share/pronis/root/machine/boot/window-session.hyprland.conf` before a new login. The `exec-once` hook checks the supplied instance signature, Wayland display and peer PID against `hyprctl -j instances`. A tty login is not by itself evidence for or against a Hyprland instance. Setup never edits compositor configuration. Neither hook starts GTK.
- Both compositor hooks pin the verified process with a Linux pidfd. The first valid registration owns the window until that process or its registration ends. A shared GNOME user manager may not create a second registration for a simultaneous GNOME login; do not infer multi-login support from a single login test.
- KDE and Cinnamon retain the XDG entry and require a local logind identity. A failed identity probe suspends admission without handing off ownership. No hook searches process environments or guesses a display name.
- Full setup reconciles newly linked helpers for targets already running before sync restarts stale services. A pull alone does not install hooks. A new login may be needed to adopt a changed registration script.

Acceptance needs real logins: test composition-first and login-first, masked and headless startup, two logins and handoff, logout while the user manager lingers, crash/watchdog restart, sync during playback, down concurrent with login, and subsequent up. Check that the actual avatar appears on the intended desktop, not just unit state.

## Prerequisites

- `~/.config/pronis/tokens/` — one token file per principal — must exist before `pronis-context`, `pronis-surface`, `pronis-senses` or `pronis-gateway` will start; each reads it at startup and refuses loud when neither it nor the pre-migration `~/.config/pronis/token` is readable (`read_tokens` in each sidecar's `config.py`; the gateway unit exports `tokens/gateway` as `LLAMACPP_API_KEY`). The units still condition on `~/.config/pronis/token`, which the installer always leaves in place as the gateway's own secret. `machine/install/install.sh` mints them, along with everything else below.
- `~/Documents/GitHub/llama.cpp/build/bin/llama-server` must be built (`machine/install/model-backend.sh`) — its unit's `ConditionPathExists` skips it cleanly, not as a failure, until then.
- Each sidecar (`context`, `surface`, `senses`) needs its own `uv sync`'d `.venv/` already built — the units call the venv's own console script directly, never `uv run` (a per-start dependency resolution has no place in a restart loop).

## Install

```sh
machine/boot/install.sh              # symlinks units into ~/.config/systemd/user, daemon-reload
machine/boot/pronis_cli.py start         # enable --now pronis.target (+ the sync timer, if wired), then status
```

`machine/install/install.sh` (the top-level installer, step 5/6) also writes `~/.local/bin/pronis` (and `~/.local/bin/haictl`, its old name), a two-line wrapper to this file run under EvolveJarvis's venv, so `pronis up|down|restart|status` works from anywhere once `~/.local/bin` is on `PATH`.

`install.sh` never enables or starts anything itself — that's the line where this stops being "commit as evidence" and starts touching the owner's running session. `pronis_cli.py start` (alias `up`) is that line: it runs `systemctl --user enable --now pronis.target`, and `pronis-git-sync.timer` too when the composition root has an `origin` remote (nothing to sync otherwise), prints each command before running it, and finishes by polling health and printing the same table `status` prints — bounded, so a dead service still returns control instead of hanging. `--dry-run` prints the commands and executes nothing (`start`, `stop` and `restart` all take it).

`pronis_cli.py stop` (alias `down`) is the reverse: it stops every unit in `STOP_ORDER`, the reverse of the `After=` chain above (senses adapters and the window first, `llama-server`/`llama-embed` last), and then kills the cockpit's tmux server (`-L cockpit`, and `-L hai` on a box that has not run setup since the rename). The terminals are part of the composition, so `down` takes them down with it rather than leaving a tmux server running behind a stopped surface (owner, 2026-09-22). The kill comes _after_ `pronis-surface.service` is already stopped: the surface rewrites `sessions-<hostname>.json` as sessions come and go, so a server killed while it is still watching would be recorded as legitimately empty and there would be nothing left to restore. The count of sessions being closed is printed first, because whatever an agent is mid-turn on is genuinely lost.

What survives is the _list_: `.hai-shared/terminals/sessions-<hostname>.json` keeps every session name with its agent's own resume id, and `restore_sessions` brings them back when a page next opens the terminal socket. That is a connect-time restore, not a startup one — `pronis up` alone leaves tmux empty until something connects. Verified end to end on 2026-09-22: a `down` killed `hai-claude-1`, and after the next `up` the window's own connect brought it back under the same name running `claude --resume <its id>`. A page with no token has its socket closed before the restore runs, so a headless check of this proves nothing — the window is what exercises it.

What `down` deliberately does _not_ stop is `pronis-git-sync.timer`. That timer is not `PartOf=pronis.target` and is not in `STOP_ORDER`: the checkouts should stay level with GitHub whether or not the composition is running, and a box with the interface down is exactly the box that has been away and is furthest behind. Stopping the sync is its own command — `systemctl --user stop pronis-git-sync.timer`.

This is deliberately _not_ `systemctl stop pronis.target` — that would propagate to every `PartOf=` unit uniformly with no way to order the tmux kill after the surface. The 2026-09-17 incident (memory: `surface-restart-killed-the-terminals`) was a _restart_ silently killing six terminals nobody asked to close; an explicit `down` closing them, announced, is the opposite case.

Only once every unit in `STOP_ORDER` and the terminals' surface are down does `stop` run `systemctl --user stop pronis.target` itself. By then the target reaches nothing the order covers, only the units a box added to it on its own (next section).

`pronis_cli.py restart` (no alias) is `stop` then `start` — never `systemctl restart pronis-surface.service` directly, which is the exact command the 2026-09-17 incident ran.

The first `pronis_cli.py status` after install also prints a one-line suggestion to run `pronis-scientist` (the interview, built in research), gated on `~/.config/pronis/scientist-suggested` so it shows exactly once; the interview stays invocable by hand any time after, marker or not, and is never auto-run or gated on here.

## A unit of your own

To make a user service on your box start with `pronis up` and stop with `pronis down`, tie it to the target with two drop-ins. Both live in your `~/.config/systemd/user`, so no other box gets them. This example ties `pod-meetings.service`:

```sh
mkdir -p ~/.config/systemd/user/pod-meetings.service.d ~/.config/systemd/user/pronis.target.d
printf '[Unit]\nPartOf=pronis.target\n' > ~/.config/systemd/user/pod-meetings.service.d/pronis.conf
printf '[Unit]\nWants=pod-meetings.service\n' > ~/.config/systemd/user/pronis.target.d/local.conf
systemctl --user disable pod-meetings.service   # only if it was enabled to start at login on its own
systemctl --user daemon-reload
```

`PartOf=` makes `down` stop it, because `down` stops the target last. `Wants=` makes `up` start it. Add more units to the same `Wants=` line, separated by spaces. Keep them in `local.conf`, not `addons.conf`: the addons command rewrites `addons.conf` every time it runs. To untie a unit, delete its `pronis.conf`, take it off the `Wants=` line, and run `daemon-reload`.

## The services, real entrypoints only

| Unit | Runs | Port | Health |
| --- | --- | --- | --- |
| `pronis-llama-proxy.socket` + `.service` | `systemd-socket-proxyd`, starts `pronis-llama-server` on the first connection (D.63) | `:18703` | socket state only (a probe would load the model) |
| `pronis-llama-server.service` | `llama-server` (llama.cpp, built per `TIINY.md`), started on demand | `:18713` (internal) | `GET /health` |
| `pronis-llama-embed-proxy.socket` + `.service` | `systemd-socket-proxyd`, starts `pronis-llama-embed` on the first connection and exits after idle (D.67) | `:18706` | `GET /health` (starts the embedder, about 1 s) |
| `pronis-llama-embed.service` | a second `llama-server`, `--embeddings` only, on the embedding GGUF — the memoryfield's embedder (D.42), launched by `llama-embed.sh` on the device `PRONIS_EMBED_DEVICE` picks: `auto` (the integrated GPU when a discrete one exists too, else the only GPU, else the CPU), `integrated`, `discrete` or `cpu`; set it in a drop-in (`Environment=PRONIS_EMBED_DEVICE=cpu`) | `:18716` (internal) | `GET /health` |
| `pronis-context.service` | `context` (context proxy) | `:18701` | `GET /healthz` |
| `pronis-gateway.service` | `jarvis serve` (EvolveJarvis) | `:8000` | `GET /health` |
| `pronis-surface.service` | `surface` (AG-UI gateway) | `:18700` | plain reachability (WS-only, no health path) |
| `pronis-senses.service` | `senses` (ingest door) | `:18702` | `GET /healthz` (unauthenticated probe still gets a response, which is all a status check needs) |
| `pronis-cockpit.service` | `machine/boot/cockpit_server.py` (stdlib `http.server`, query cut from the log) over `surface/cockpit/` (and `avatar/`, a symlink inside it) | `:18704` | `GET /` (the page itself) |
| _messages addon_ | `pronis-tuwunel`, `pronis-cinny` (`:18708`), `pronis-bridge@<net>` (`:18720`–`:18739`) and `pronis-bridges-resume` are the `messages` addon's units (`texting/units/`, D.152): linked by `addons.py apply` only while it is on, `Wants=`-named only for the non-template ones, and described in its `texting/docs/MESSAGING.md`. Tuwunel answers `GET /_matrix/client/versions` on `:18707` | — | — |
| `pronis-senses-machine.service` | `python -m adapters.machine` | — | systemd state only |
| _senses-sources addon_ | `pronis-senses-activitywatch`, `pronis-senses-watchdog` and `pronis-senses-dbus-notify` are the `senses-sources` addon's units, linked while it is on; `down` stops them when linked. | — | systemd state only |
| `pronis-aw-sync.service` | `aw-sync daemon` (ships with ActivityWatch): every 5 min, this box's window and afk buckets out to `.hai-shared/activitywatch/`, the other boxes' in (D.93) | — | systemd state only |
| `pronis-scheduler.service` + `.timer` | `background/runner.py` (BG3's job manifest) every 5 min | — | exit code of the last run |
| `pronis-tiiny-login.service` + `.timer` | `machine/boot/tiiny-login.sh` every minute: runs `tiiny login` (stored login, no password) when the Tiiny reads locked; inert without Tiiny's CLI | — | `journalctl --user -u pronis-tiiny-login` |
| `pronis-night-light.service` | `machine/boot/night_light.py`: suspends Plasma's night light while the current activity is one `~/.config/pronis/night-light.json` lists (`{"off_in_activities": ["vlc"]}`), by holding KWin's `NightLight.inhibit`; does not start without that file | — | `journalctl --user -u pronis-night-light` |
| `pronis.target` | wants everything above | — | `pronis_cli.py status` |

Ordering: `pronis-context` and `pronis-gateway` both `Wants=`/`After=` `pronis-llama-proxy.socket` (which starts the one confirmed local model backend on the first request, D.63); `pronis-surface` the same against `pronis-gateway`, and `pronis-cockpit` the same against `pronis-surface`; the three senses adapters `Requires=`/`After=` `pronis-senses` and are `PartOf=` it (stop when it stops). Every long-running unit is `Restart=on-failure`; `ExecStartPost` runs `wait-healthy.sh` against the service's own port so a process that starts but never opens it fails the unit — combined with the restart policy, that is the health check, not just a log line.

**Decided by the installer, not here**: `jarvis serve` reaches the model through `pronis-context` (`:18701`), not `llama-server` (`:18703`) directly — `machine/install/install.sh` writes that `[engine.llamacpp] host` into `~/.openjarvis/config.toml`, so this unit `Wants=`/`After=` the proxy and carries the token the proxy demands. The routing is a config change, as `TIINY.md` §4 said; the boot layer only follows it.

## Services with no unit, or only part of one — a documented gap, not an oversight

- **Voice.** `voice`'s only daemon is the wake word (`pronis-wake.service`, D.145), which belongs to the voice addon (`voice/addon.toml`, D.152), so `pronis.target` and `pronis status` do not list it. The "live turn" is a one-shot CLI (`python -m voice in.wav out.wav`) and the transcription job is idle-triggered through `background/jobs.toml`.
- **MCP servers.** Both `jarvis mcp serve` and `pronis-hands` speak JSON-RPC over stdio, one process per connecting client — the client spawns them, so there is no shared listener for a systemd unit to keep up.

`pronis_cli.py status` lists both anyway, flagged `--` with the reason, rather than dropping them from the picture — the gap itself is the thing R12 says must stay visible.

## What's tested here vs. what waits for a real box

`test_pronis_cli.py` drives the status script against fakes (`systemctl --user` and each HTTP probe are injected callables) — process-up, process-failed, health-ok, health-unreachable-while-"active", and the no-unit gap rows all covered headlessly. `systemd-analyze verify` — the other headless check this task named — cannot run inside this sandbox: it fails `Failed to setup working directory: Read-only file system` even against a two-line trivial unit with no `WorkingDirectory=` of its own, so this is the sandbox's own namespace restrictions, not a defect surfaced in these units. Lint them for real the moment a shell outside the sandbox is available:

```sh
for u in machine/boot/units/*; do systemd-analyze verify --user "$u"; done
```

**First boot is a review-day step**, same as `TIINY.md`'s: run `install.sh`, enable `pronis.target`, and confirm `pronis_cli.py status` shows every unit `OK` against the real llama-server, sidecars and token — nothing here can prove that from inside a sandboxed task (own network namespace, RULES.md).
