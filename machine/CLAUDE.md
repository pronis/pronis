# machine

Install, boot and policy for the box. The composition's own rules are in `../CLAUDE.md`.

## The engine config

- Registering a tool does not offer it: `[tools] enabled` is what the agent is handed, and with no such section `cli/serve.py` falls back to `{think, calculator, web_search}`.
- That list replaces the engine's defaults rather than extending them, so name the defaults again in it.
- `require_auth = true` without `OPENJARVIS_TOKEN_DIR` on `pronis-gateway.service` makes every `/v1/*` path 401, the engine's own callers included.
- The engine routes chat by model name, so a request must carry a name its `MultiEngine` owns; `/v1/info` answers with the running backend, `/v1/models` leaves it out.
- A heading whose whole text is a comma list of tags (`### Code`, `### Owner`) marks the block under it in SOUL.md and USER.md; untagged reaches every kind and everyone (D.84).
- `alignment/compose.py` writes `~/.openjarvis/personas/<audience>/` (the engine's `persona_name` seam) and `<audience>/<kind>/` for the loopless lanes; `install.sh` runs it, and git_sync after a pull that changes its inputs.
- Sidecar auth is per principal: `auth.principal()` names the caller from `~/.config/pronis/tokens/<principal>`; a box with only the legacy `~/.config/pronis/token` authenticates it as `gateway`.

## Agent config

- A `.mcp.json` command is spawned verbatim and a relative one resolves against the session's cwd; ship `${HOME}/…` paths and never nest a variable in a `:-` default (`${X:-${HOME}/y}` spawns as `${X}/y}`); `system/test_agent_config.py` is the check.
- Never parse a prose bullet of `RULES.md`/`SYSTEM.md` one physical line at a time: they wrap, and the parse silently returns part of the list (`system/system_map.py` `ports_bullet`).

## Notifications on the bus

- Two packaged files claim `org.freedesktop.Notifications` here (dunst's and plasma's); only the per-user `~/.local/share/dbus-1/services/` claim, written by `boot/install.sh`, outranks both.
- That claim never beats a running plasmashell, which takes the name unreplaceably whenever the tray's `org.kde.plasma.notifications` applet is loaded; keep it out of the tray's `extraItems`/`shownItems` (DECISIONS D.19).
- A D-Bus activated daemon respawns on the next call, so handing Pronis the name needs `mask`, never `stop`.
- A KDE 5 global shortcut for a command is a khotkeys entry in `~/.config/khotkeysrc` plus `reread_configuration` on `/modules/khotkeys`; a `[services][x.desktop]` block in `kglobalshortcutsrc` and an `X-KDE-Shortcuts=` line register nothing on their own.

## Policy hooks

- A Claude Code `PermissionRequest` hook runs while its own dialog is on screen and is killed the moment the dialog is answered; printing no decision leaves the dialog in charge, and under `bypassPermissions` it fires for no ordinary tool but still for `AskUserQuestion` (measured 2026-11-24).
- `AskUserQuestion` and `ExitPlanMode` arrive at that same hook; an allow/deny closes them unanswered, so they only notify (`TERMINAL_ONLY` in `policy/claude_permission_hook.py`).

## The installer

- `install.sh`'s dial write is its only write outside `$HOME`, and `$ROOT` is the script's own checkout whatever the environment says; it goes through `$PRONIS_DREAM_TOML` so a test box can point it elsewhere.
- `setup_state.py` restates `install.sh`'s `REPO_LIST` and `PRINCIPALS`; `test_setup_state.py` reads both back out of the script, so the two never drift apart silently.
- A new engine-config key goes in `install/engine_config.py`'s `keys()` table, never as a grep in `install.sh`; the notes, the setup grade and the cockpit's tick all read that table.
- `--trust` accepts exactly the positions `background/trust.py`'s `Dial` defines, `experimental` included.

## Units

- A user unit whose first act is a network call waits for `nmcli -t -g STATE general` to print `connected` (as the messages addon's `hai-bridge@.service`) or retries; it cannot order after the system's `network-online.target`.
- Never `nm-online` for that: it passes at `CONNECTED_LOCAL`, which tailscale0 reaches before Wi-Fi.

## Checks

- A failed lane cell is read for its environment first: skipped tests, an unreachable upstream or gateway, a judge's stray plugin, or another job's or a guest's calls on the model box, losing the cell's KV cache or a quarter of its clock to the box's gate (`cells.py` `cache_hit_calls`, `other_calls`, `other_held_s`; `void_cells.py` moves them) make it a void cell, not a model result; its why is read in the tool results it got (`bench/cells.py` over hai-context's exchanges), never its call list alone.

- A test that fakes a big download writes a sparse file (`truncate -s`), never `head -c … /dev/zero`: `/tmp` is a 7.6 GB tmpfs, and parallel workers writing real GGUF-sized files filled it.
