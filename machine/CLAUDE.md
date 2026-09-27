# machine

Install, boot and policy for the box. The composition's own rules are in
`../CLAUDE.md`.

## Notifications on the bus

- Two packaged files claim `org.freedesktop.Notifications` here (dunst's and plasma's); only the per-user `~/.local/share/dbus-1/services/` claim, written by `boot/install.sh`, outranks both.
- That claim never beats a running plasmashell, which takes the name unreplaceably whenever the tray's `org.kde.plasma.notifications` applet is loaded; keep it out of the tray's `extraItems`/`shownItems` (DECISIONS D.19).
- A D-Bus activated daemon respawns on the next call, so handing HAI OS the name needs `mask`, never `stop`.
- A KDE 5 global shortcut for a command is a khotkeys entry in `~/.config/khotkeysrc` plus `reread_configuration` on `/modules/khotkeys`; a `[services][x.desktop]` block in `kglobalshortcutsrc` and an `X-KDE-Shortcuts=` line register nothing on their own.

## Policy hooks

- A Claude Code `PermissionRequest` hook runs while its own dialog is on screen and is killed the moment the dialog is answered; printing no decision leaves the dialog in charge, and it never fires under `bypassPermissions`.
- `AskUserQuestion` and `ExitPlanMode` arrive at that same hook; an allow/deny closes them unanswered, so they only notify (`TERMINAL_ONLY` in `policy/claude_permission_hook.py`).

## The installer

- `install.sh`'s dial write is its only write outside `$HOME`, and `$ROOT` is the script's own checkout whatever the environment says; it goes through `$HAI_DREAM_TOML` so a test box can point it elsewhere.
- `setup_state.py` restates `install.sh`'s `REPO_LIST` and `PRINCIPALS`; `test_setup_state.py` reads both back out of the script, so the two never drift apart silently.
- A new engine-config key goes in `install/engine_config.py`'s `keys()` table, never as a grep in `install.sh`; the notes, the setup grade and the cockpit's tick all read that table.
- `--trust` accepts exactly the positions `background/trust.py`'s `Dial` defines, `experimental` included.

## Checks

- `install/test_model_backend.py` pulls 610 MB into `/tmp` (a 7.6 GB tmpfs); a full gate run on a box with stale `pytest-of-*` GGUFs there fills it and earlyoom kills `llama-server`.
