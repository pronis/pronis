# Companion apps: the setup card offers the apps HAI OS works with

Started 2026-10-22. Owner's ask: the setup card should also offer the side apps
that HAI OS works with and that the owner has installed by hand, each one ticked
or not, the way engine keys and bridges are ticked today. Apps that need sudo are
written out as commands, never run. ActivityWatch is pinned to 0.14.1.

## Decided (owner, 2026-10-22)

- The apps: ActivityWatch (with `aw-awatcher` and `aw-sync`), Sunshine, Syncthing,
  Tailscale, Obsidian.
- An app that needs sudo is shown as the command to run; nothing runs it.
- ActivityWatch is pinned to v0.14.1 so every box runs the same `aw-sync`: on
  2026-10-22 the two boxes wrote different folder layouts under
  `.hai-shared/activitywatch` because they ran different versions (D.93).
- Unticking stops HAI OS offering or wiring the app; it never uninstalls it.
  Suggested by Claude as the reversible default; the owner did not answer this one.

## What exists (read 2026-10-22)

- `machine/install/setup_state.py` builds the card's steps; a step may carry
  `options` (engine keys, Messages answers) and a `fix` command.
- `machine/install/messages_choice.py` stores a choice in `~/.config/hai/<name>`
  and validates it; `hai-surface/src/hai_surface/setup.py` relays the card's
  choice to it over a subprocess, checking the value again because it comes off
  the socket. The card then starts a terminal tab (`window.startTerminal`).
- `machine/install/model-backend.sh` is the precedent for an optional install:
  separate from `install.sh`, `--dry-run` prints the cost first, idempotent, and
  the card shows it as the step's `fix`.

Found on this box:

| App | Where | Version | Needs sudo |
|---|---|---|---|
| ActivityWatch | `~/activitywatch` (release zip) | 0.14.1 | no |
| aw-awatcher | `~/activitywatch/aw-awatcher/` (added by hand) | 0.4.0 | no |
| Syncthing | `~/.local/bin/syncthing` + `syncthing.service` user unit | 2.1.7 | no |
| Obsidian | `/opt/obsidian` (AppRun) | to read | yes as installed; the AppImage needs none |
| Sunshine | `/usr/bin/sunshine` (deb) | 2026.516.143833 | yes |
| Tailscale | `/usr/bin/tailscale` | 1.104.2 | yes |

## Chunks

Each chunk ends with its own check passing and a commit; the next starts only after.

1. **Catalogue and choice** — `machine/install/companions.py`. One table: id,
   label, what HAI OS uses it for, how to detect it is installed, and either a
   pinned release (URL, sha256, install dir) or the sudo command to print. Stores
   the ticked ids in `~/.config/hai/companions`; CLI `read` / `choose a,b`, one
   JSON object out, exit 2 on an unknown id (as `messages_choice.py`).
   Check: `machine/install/test_companions.py` — every row has exactly one of
   release or command, unknown ids refused, a round-trip through the file.
2. **Installer** — `machine/install/companions.sh`. For each ticked app not yet
   installed: download the pinned release, check its sha256, unpack under
   `$HOME`; for ActivityWatch also add `aw-awatcher` and write aw-qt's
   `autostart_modules`. For a sudo app, print its command. `--dry-run` prints
   sizes and does nothing; a re-run leaves an installed app alone.
   Check: `test_companions_sh.py` against a local file server and a fake
   release. A wrong checksum must stop the install.
3. **Card step** — `_companions` in `setup_state.py`: non-blocking; options with
   installed or not and the version; `chosen`; `fix` is `companions.sh`.
   Check: `test_setup_state.py` gains the step.
4. **Cockpit** — `setup.choose_companions` in hai-surface (ids checked against
   `[a-z][a-z-]*`), its socket route, and ticks on the card in `cockpit/app.js`
   following the bridges list; saving starts `companions.sh` in a terminal tab.
   Check: hai-surface's unit test for the route, plus one screenshot of the
   card from its headless check.
5. **Docs** — a D-entry in `DECISIONS.md`, `machine/install/README.md`, and a
   `scripts/hai-os` memoryfield page for `companions.sh`.

## Open

- Pins for Syncthing, Obsidian and aw-awatcher: take the versions running here,
  with sha256 from each project's own release, in chunk 2.
- Sunshine needs the `uinput` udev rule even as an AppImage, so it stays a
  printed command.
- Whether `install.sh` should run `companions.sh` for the stored choice on a
  re-run. Not in scope: model-backend.sh is not run by it either.
