# Addons

An addon is a HAI feature that a fresh install does not need. It lives in its own repo and carries a `hai-addon.toml` manifest at its root. The manifest names the blueprint slots the addon fills and declares what it contributes through seams: panels, jobs, engine plugins, units and setup steps. An addon never patches core files. Decision: D.152; plan: `docs/plans/2026-11-23-addons-marketplace.md`.

`catalogue.toml` lists the supported addons (repo, pinned commit, checkout directory, default flag, and optionally the name and description the Marketplace shows before the addon is cloned, the card's `art` from `art/` (served at `/addon-art/<file>`; `art/make_art.py` draws it), its `stability` (`stable`, `beta` or `experimental`, the coloured chip on the card), `from_core`, `adopts`, `adopts_apps` and `adopts_config`). A `repo` with no `/` is a repository name on the box's own git server: `HAI_GIT_BASE` when it is set, otherwise the server the hai-os checkout's `forgejo` remote points at, so a box built from one server takes its addons from the same server. A full git URL is used as written. Apps (the companions in `machine/install/companions.py`) are a separate thing: third-party programs an addon may require.

## Manifest

Unknown keys, at the top level or inside a table, are errors, and the message names the file and the key. Every path is relative, must exist, and must stay inside the addon directory.

| Key | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Matches `[a-z][a-z-]*` and equals the catalogue key. |
| `core_api` | yes | Integer. Must equal `CORE_API` in `addons.py` (currently 1); otherwise the manifest is invalid and the message names both numbers. |
| `name` | yes | Non-empty string shown in the marketplace. |
| `description` | no | One sentence, at most 200 characters, shown under the name in the marketplace. |
| `image` | no | A screenshot for the addon's Marketplace details (the card itself shows the catalogue's `art`): a png, webp or jpg inside the repo, at most 150 KB (a headless screenshot of its own panel works well). The page loads it from `/addons/<id>/<file>` whether the addon is on or not; `addons.py images` lists the files. |
| `docs` | no | A Markdown page for the addon's users, inside the repo (`docs/<page>.md`). The Marketplace's card details show a "Documentation" button that opens it in the reader; `addons.py docs` lists the files of the checked-out addons that declare one. |
| `slots` | yes | Non-empty list from: core, router, context, memory, knowledge, senses, connectors, hands, surface, voice, security, alignment, background, knowhow, owner, machine. |
| `tier` | yes | `supported` or `community`. |
| `provides` | no | List of capability names (same pattern as ids), such as `matrix-client`. Two enabled addons may never provide the same capability. |
| `requires` | no | Table with `addons` (addon ids that must be enabled first) and `apps` (companion ids installed with the addon: enable ticks the missing ones through `companions.py`). |
| `[[panels]]` | no | `id`, `category`, `js` (required), `html` and `css` (optional), all relative paths; `place` (optional): `grid` (default, a panel in the grid) or `page` (no grid panel: the html goes into the page body and the script wires it, as the Messages dialog does). |
| `[jobs]` | no | `file`: a jobs file in the schema of `background/jobs.toml`. |
| `[engine]` | no | `plugins` (dotted module names), `pythonpath` (relative directories), `tools` (strings). |
| `[units]` | no | `files`: relative paths ending `.service`, `.socket` or `.timer`. |
| `[setup]` | no | `steps`: a relative path to the setup-card step provider. |
| `[install]` | no | `script`: a relative path to a shell script `install.sh` runs after the dependency step, with `UV` and `PYTHON_PIN` in its environment, from the install's own shell. It must be idempotent: the hook syncs the addon's dependencies, checks the system packages it needs, or runs its package manager. |
| `[sync]` | no | `script`: a relative path to a Python script `git_sync` runs after every pull when the addon is enabled, as `python script --root <hai-os root> [--dry-run]`. It keeps the addon's own running pieces in line with what the pull brought (a re-rendered config, a pinned binary, a unit's first enablement) and prints one report line per change, nothing when there is none; exit 0 even for a failure it reports. It may import `git_sync` from `<root>/machine/sync` for its helpers. |
| `[[doctor]]` | no | `name`, `url` (an http health probe) and `note`: a row in `hai-doctor` while the addon is enabled. `when_file` (a bare name under `~/.config/hai/`) with `when_words` makes the row appear only while that file reads one of the words, so a choice the owner made decides whether the thing is expected at all; without them the row is always there. |
| `[surface]` | no | `handlers` (required, non-empty list of dotted module names) and `pythonpath` (relative directories that must exist, default `["."]`, the addon directory itself): modules whose `@handles(...)` message handlers hai-surface registers. |
| `[[overrides]]` | no | `kind` (`panel` or `job`) and `id`: replaces a core item while the addon is enabled. One addon per overridden id. |

## CLI

```
machine/addons/addons.py                 # the catalogue rows as JSON
machine/addons/addons.py enable ID
machine/addons/addons.py disable ID
machine/addons/addons.py switch FROM TO  # one atomic swap
machine/addons/addons.py dismiss ID...   # mark addons addressed without changing them; an unknown id exits 2
machine/addons/addons.py contributions   # what the enabled addons add, byte-stable JSON
machine/addons/addons.py seen            # mark the whole catalogue seen (install.sh on a fresh box, so no row is adopted)
machine/addons/addons.py install-scripts  # the enabled addons' install hooks, one path per line (install.sh runs them)
machine/addons/addons.py inputs          # per running unit, the files whose change leaves it on stale addon code (git_sync)
machine/addons/addons.py clone           # clone each enabled addon that has no checkout (install.sh and apply.sh run it)
machine/addons/addons.py apply           # rewrite the generated files, then systemctl --user link/unlink units
```

Exit 2 with `{"error": ...}` means a refusal; exit 1 means corrupt state or an invalid manifest.

Enable and switch first clone the target when its directory under the repos root does not exist (`git clone --origin forgejo`, then a checkout of the catalogue's `commit` when it names one), so the manifest checks run on the fresh clone. A failed clone, a failed pin or a manifest that fails its checks removes what the call created and leaves the state file as it was. An existing directory is never touched: each box keeps its own pin. Enable then refuses an unknown id, a missing or invalid manifest, a required addon that is not enabled (nothing is enabled for you), an override already claimed by another enabled addon, a panel id used by another enabled addon, and a capability another enabled addon already provides. A required app is not a refusal: after every check passes, enable and switch tick the ones `~/.config/hai/companions` lacks through `companions.py`'s own `choose` (the one writer of that file; an id its table lacks is refused), and unticking an app or disabling the addon never uninstalls it. `rows()` gives each addon `missing_apps` (its required apps not installed) and `download` (their `version` sizes, "1.7 GB" style, summed; `null` when nothing is missing or no size is known); hai-surface's `change` queues the install of each missing app. Disable refuses while another enabled addon requires the addon. Switch disables FROM and enables TO in one state write, and only when TO passes every enable check with FROM removed; otherwise nothing changes.

`contributions` lists the enabled addons sorted by id, with their panels (absolute asset paths), jobs files, engine plugins, pythonpath and tools, units, setup steps, install hooks (`install_scripts`), sync scripts (`sync_scripts`), doctor rows (`doctor`), overrides, and `provides` mapping each capability to its addon.

## State

The enabled ids are in `~/.config/hai/addons`, space separated, written atomically. A missing file means a fresh box, where the catalogue's `default = true` addons are on. A present file, even an empty one, is exactly the set it lists. A corrupt id fails loudly and is never read as empty. An enabled addon with no checkout yet (a fresh box's defaults, an adoption, a clone that failed, a pull of core that came before the addon's own) contributes nothing and is listed under `missing` in `contributions`, so it never stops the other addons' jobs and plugins from loading; `sync` clones it and reports a clone that fails. `sync` adopts per addon: for each catalogue row the box has not heard of (not in `addons-seen`) and that is not already on, it switches the addon on when `background/jobs.local.toml` turns on a job in the row's optional `adopts` (job ids that were core before the addon took them), or when a companion app named in the row's optional `adopts_apps` is installed (voice adopts the app `voice`), or when a file under `~/.config/hai/` named in the row's optional `adopts_config` holds one of the listed words (messages adopts on `own` or `friend` in `~/.config/hai/messages`). A job that ran by default never appears in `jobs.local.toml`, so a row may instead say `adopts_unless_off` (job ids: the addon stays unless the box switched every one off there; morning adopts on `morning-brief`) or `adopts_all = true` (every box that has not seen the row keeps it). `apply` also repoints the links a moved unit leaves dangling beyond its own name: the instances of a template (`hai-bridge@signal.service`) and the `hai.target.wants/` entries, whose target file name is one of the addon's units, so they stay enabled with no stop. A box with no state file starts from the catalogue defaults plus the adopted ones; a box that already chose gets the adopted ones added to its choice. A pull that moves a feature into an addon therefore leaves it on where it was in use, and an addon the box has already seen and switched off is never switched back on. `sync` also tells each box once, as a notification, about every catalogue addon it has not heard of (`~/.local/state/hai/addons-seen`): one marked `from_core` says it is now an addon and whether it is still on here ("stays on here" or off until switched on), any other says it can be switched on; a box's first run hears only about the `from_core` ones. A clone that fails is a notice naming the addon. git_sync restarts hai-surface and the gateway when a file `inputs` names for them (the enabled set, `addons.env`, a handler addon's checkout `HEAD`) is newer than the unit's start, since an enable or a fresh clone is no commit in the unit's own repos. A checkout `clone` made sits detached on the catalogue's commit; `sync` moves it to a newer pin, so bumping `commit` in the catalogue is how an addon update reaches boxes. A checkout on a branch (a working clone, or one made before the addon left core) is left to git_sync's pull. A row whose addon stays inside a core repo (the morning brief in hai-surface) names `path`, the subfolder holding its `hai-addon.toml`, carries no pin (`commit = ""`) because the repo follows git_sync's pull, and every reader finds the manifest through `addon_dir`.

A second file, `~/.config/hai/addons-addressed` (space separated, written atomically, kept apart from the enabled set and from `~/.local/state/hai/addons-seen`), lists the addons the owner has addressed: switched on or off by any path, or dismissed with `dismiss`. `rows()` carries `new: true` for a catalogue addon not in it, and a corrupt file fails loudly. The cockpit's setup card lists the new ones in a non-blocking "new addons" step (`setup_state.py`) and the Marketplace marks them, so a box learns of an addon without opening anything; the step disappears once every one is addressed.

`machine/sync/git_sync.py` runs `addons.py sync` on a running box before it restarts any unit: it clones an enabled addon that has no checkout, then rewrites `~/.config/hai/addons.env` and the `hai.target` drop-in and relinks units, but only when one of those files would change. A pull that changes the gateway's core `PYTHONPATH` or the catalogue's defaults therefore never restarts the gateway onto a stale `addons.env`.

`HAI_ADDONS_CATALOGUE` replaces the catalogue path and `HAI_REPOS` the repos root (default: the hai-os root), for tests.

## Seams

Every seam reads `addons.current()` (or `contributions`); none parses a manifest itself. With no addon enabled each one yields exactly what core produced before (`test_seams.py`, `test_zero_addons_*`).

- Jobs: `trust.load_jobs_table` merges `jobs.toml`, each addon's jobs file, then `jobs.local.toml`. An addon job id that is already taken is a `JobManifestError` unless that addon declares a `job` override for it.
- Engine: `engine_config.py` lists core plugins and tools first, then the addons'; `install.sh` asks `engine_config.py plugins|tools` and keeps no copy.
- Gateway: `Environment=PYTHONPATH=` in `hai-gateway.service` stays the core default (systemd expands no variable in `Environment=`). While an addon adds a directory, `~/.config/hai/addons.env` carries the whole `PYTHONPATH` (core, then addons); `EnvironmentFile=` settings override `Environment=` (systemd.exec). No addon, no file.
- Install hooks: `install.sh` runs each enabled addon's `[install] script` after its own `uv sync` loop, so the clone list and the dependency loop name core repos only. A dry run prints the hooks as `would:` lines.
- Surface: `contributions["surface"]` lists, per enabled addon with a `[surface]` table, `{"addon", "pythonpath", "handlers"}`; hai-surface imports those modules after its core handlers, a failing import skips that addon, and a kind that collides with a core handler is refused.
- Units: `~/.config/systemd/user/hai.target.d/addons.conf` holds `Wants=` for the enabled addons' units; `enable`, `disable` and `switch` rewrite it and the env file, `apply` also links the enabled addons' units, disables every unit linked into the folder of an addon that is switched off, and reloads systemd; it never disables a unit linked into an enabled addon's folder, declared or not (such as a bridge instance the messages sync enables). Both files are removed when empty.
