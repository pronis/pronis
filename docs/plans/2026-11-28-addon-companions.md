# Addons bring and suggest companions

Owner, 2026-11-28: Actual Budget should be a companion app, installed automatically with the Bank statements addon, and the addon's card should say it comes with it. Other companions that fit an addon are suggested when that addon is switched on. Asked why Actual ran in Docker: no decision was ever recorded; the 2026-11-18 money plan took Actual's official server image as the default. The owner chose: no Docker, the server from npm (`@actual-app/sync-server`), and the Actual desktop app as the bundled companion.

## Shape

- **Brings** (installed with the addon): a companion row with `"addon": "<id>"` (as Voice already does) plus the addon manifest's `[requires] apps`. The companion row is in hai-os, so the card can say "Comes with Actual Budget" before the addon is cloned.
- **Suggests** (offered, never installed on its own): a catalogue key `suggests_apps = ["obsidian"]` in `machine/addons/catalogue.toml`, beside `art`, so no addon repo needs a pin bump and the card knows it before a clone (same reasoning as `art`, D.152 amendment 2026-11-24).
- Pairs: money brings `actual`, suggests `obsidian`; research suggests `obsidian` (vault search); prospects suggests `obsidian` (clippings); morning suggests `thunderbird` (mail and calendar come from Thunderbird's offline copy, `docs/mail.md`); senses-sources suggests `activitywatch` (its app history). Messages brings `cinny` (owner, 2026-11-29): a row with no release, installed by hai-texting's own `install-cinny` (its pin, sha256 and bundle patch) through `post_cinny`, so there is one installer; whether Tuwunel and the bridges get a line too is asked. Hands: none fits. Voice: already brings `voice`.
- Companions tab: addon-bound rows are now listed too, each with a "Comes with <addon name>" tag (before, the tab hid them; Actual is useful alone).

## Contract between chunks

`addons.py` rows gain two fields, both present on every row, pre-clone included:

- `brings`: `[{"id", "label", "installed"}]`, the companion rows whose `addon` is this addon's id.
- `suggests`: `[{"id", "label", "installed"}]`, the catalogue's `suggests_apps` in order.

Companion `read()` rows gain nothing; the tab looks the addon's name up in the addons rows it already has (`model` / `rows`).

## Chunks

### A. hai-money: Actual without Docker (repo `hai-money`)

Files: `package.json`/`package-lock.json` (add `@actual-app/sync-server` pinned to the same version as `@actual-app/api`, 26.11.0), `bin/run`, `bin/open`, `bin/classify` and any other script calling `docker compose`, `bin/addon-install.sh`, `compose.yml` (deleted), `hai-addon.toml` (`[requires] apps = ["actual"]`), `README.md`, `docs/money.md`, tests under `test/`.

- The server runs as the user from `node_modules/.bin/actual-server`, on 127.0.0.1 and the configured port only, data in `$HAI_MONEY_DATA/actual` (same `server-files/` and `user-files/` layout the image used), started and stopped by the scripts exactly as compose was.
- One-time migration: an existing `actual/` written by the container is root-owned. Before the first npm-server start, if any file there is not owned by the user, copy the folder to `actual.docker-backup-<date>` and fix ownership with Docker (the pinned image is already on such a box: `docker run --rm --user root --entrypoint chown -v <dir>:/data actualbudget/actual-server:26.11.0 -R <uid>:<gid> /data`); without Docker, stop with the exact command to run. Never deletes the old data.
- `bin/open` starts the server and opens the desktop app (`~/.local/bin/Actual.AppImage`) when present, else the browser as today; it prints the server URL to enter on the app's first launch.
- Done: hai-money's tests green; on a scratch data dir, `bin/run` imports a fixture and a second run adds 0, with no Docker call (`PATH` without docker); the migration tested on a fake root-owned tree (a test stub for `docker`) leaves a backup and a user-owned copy.

### B. hai-os: rows, catalogue key, two companion rows (repo `hai-os`)

Files: `machine/install/companions.py` (rows `actual` with `"addon": "money"` and `thunderbird`), `machine/install/companions.sh` (`post_actual`, `post_thunderbird`), `machine/install/companion-images/` (+ `SOURCES.md`), `machine/addons/addons.py` (`suggests_apps` validation, `brings` and `suggests` in `rows()`), `machine/addons/catalogue.toml` (the pairs above, header comment), tests beside each, `machine/addons/README.md`, `docs/marketplace.md`, `docs/addons.md`, `DECISIONS.md` (new D entry).

- `actual`: Actual-linux-x86_64.AppImage v26.11.0 from GitHub releases, sha256 verified by download, dest `.local/bin/Actual.AppImage`, desktop entry like Obsidian's.
- `thunderbird`: Mozilla's pinned release tarball (current ESR or release, en-US, linux-x86_64), sha256 from Mozilla's SHA256SUMS and checked by download, unpacked under `~/.local`, a `~/.local/bin/thunderbird` link and a desktop entry; detect also the distro, snap and flatpak installs. No `current` (Thunderbird updates itself).
- Property test: every `suggests_apps` id in the real catalogue is a companion id; an unknown one is a ManifestError.
- Done: hai-os tests for addons and companions green; `addons.py` CLI rows on this box show `brings`/`suggests`; `companions.py plan` lists the new rows when ticked.

### C. hai-surface: the Marketplace shows it (repo `hai-surface`)

Files: `cockpit/marketplace.js`, its CSS, `cockpit/selftest.py` or the repo's marketplace tests, `docs` page the Marketplace's `?` opens.

- Addon card: a line "Comes with Actual Budget" from `brings`, before and after a clone. Details: facts "Comes with" and "Goes well with" (each suggestion not installed gets a Get button using the Companions tab's existing install path).
- Right after a switch-on press here succeeds, the card shows "Goes well with Obsidian" with **Get Obsidian** and **Not now** for each suggestion not installed; Not now hides it until the page reloads. Nothing installs without the press.
- Companions tab lists addon-bound rows with a "Comes with <addon name>" tag.
- Loads `impeccable` and `frontend-design` first. Done: selftest/gate green, screenshots of card, details and the suggestion strip, light and dark.

Order: A and B in parallel (disjoint repos), then C on B's rows, then the money pin bump in the catalogue and the live checks (migration of the owner's real Actual data with its backup, a real switch-on).

## Status (2026-11-28)

Landed: hai-money ecf1b8d and b3ba577 (a `[sync]` script reruns `npm ci` when `package-lock.json` changes, so a pin bump reaches other boxes), hai-os 978d56c, 6412dc4 and 47b02f3 (money pinned to b3ba577), hai-surface 884e89b. Live on the owner's laptop: Actual Budget installed as a companion; the old Docker data migrated with its backup kept, and the budget opens through the npm server. Open: `bin/classify` still runs actual-ai in Docker, since actual-ai is published only as an image.
