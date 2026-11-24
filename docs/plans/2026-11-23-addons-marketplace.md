# HAI OS addons and marketplace

Started 2026-11-23. Decision: D.152. Each chunk is ticked here as it lands.

## Context

The owner wants HAI OS to be ready for release. A fresh install should run only the core. Features not everyone needs become addons, offered from a marketplace that sits next to the companion apps. Addons are mostly separate `hai-*` repos. "Supported" addons are maintained by us, and others can contribute their own. Every addon must still fit the blueprint's slots. The restriction is also meant to keep the code clean: an addon reaches core only through declared seams, never by reaching into core code.

Today there is no seam for this. Every contribution is a hardcoded list in core:

- the repos cloned: `machine/install/install.sh:48` (`REPO_LIST`)
- the units: `machine/boot/units/hai.target` (static `Wants=`)
- the 41 panels: `hai-surface/cockpit/index.html`
- the jobs: `background/jobs.toml`, the only place jobs are declared
- the engine plugins: `machine/install/engine_config.py:63` (`PLUGIN_MODULES`), plus the PYTHONPATH in `machine/boot/units/hai-gateway.service:21`

The only existing optional mechanism is the companions: side apps such as ActivityWatch, Syncthing, voice and anneal. They are listed in `machine/install/companions.py` and installed by `companions.sh`. Plan: `docs/plans/2026-10-22-companions.md`.

## Owner's decisions (2026-11-23)

- **Reach: seams plus overrides.** An addon contributes through declared seams. It may also replace a core panel or job by id. It never patches core files.
- **UI:** the marketplace opens on top of the cockpit as an overlay, the way the library opens, not as a page. It has two tabs: Addons, and Apps (the companions). A peer session (47aec97a) is building the general "open a panel on top of a panel" mechanism. The marketplace uses that mechanism and builds no overlay of its own.
- **Addons:** messages with @jarvis, voice with hey jarvis, events and news (prospects), hai-money, hai-research, hai-hands, morning brief and mail, and some parts of hai-senses. Some of these are on by default and can be switched off.
- **Catalogue:** an index file in hai-os for now, to revisit at release.
- **OpenJarvis desktop app** (`EvolveJarvis/desktop/src-tauri`): offered as a companion app.

## Design

### Words

- **Core:** what every box runs: engine, hai-context, hai-surface shell, background runner, doctor, policy, memory.
- **Addon:** a HAI feature with a `hai-addon.toml` manifest, usually its own repo.
- **App:** a companion, meaning a third-party program HAI OS works with. The existing companions mechanism stays as it is.

### The manifest: `hai-addon.toml` at the root of each addon repo

```toml
id = "prospects"            # [a-z][a-z-]*
name = "Events and news"
slots = ["background", "surface"]   # blueprint slot ids; at least one
tier = "supported"          # supported | community
default = false             # on in a fresh install?
requires = { addons = [], apps = [] }   # apps are companion ids

[[panels]]                  # cockpit surfaces
id = "prospects"; category = "world"; html = "cockpit/prospects.html"; js = "cockpit/prospects.js"; css = "cockpit/prospects.css"
[jobs]  file = "jobs.toml"               # same schema as background/jobs.toml
[engine] plugins = ["hai_prospects.plugin"]; pythonpath = ["src"]; tools = []
[units]  files = ["units/hai-prospects.service"]
[setup]  steps = "setup.py"              # optional setup-card step provider
[[overrides]] kind = "panel"; id = "calendar"    # replaces a core id, see below
```

### The core seam: `machine/addons/` (stdlib only, like `companions.py`)

- `addons.py` provides `catalogue`, `read`, `enable <id>`, `disable <id>`, `plan` and `contributions --json`.
  - The enabled ids are stored in `~/.config/hai/addons`, written atomically, the same pattern as `~/.config/hai/companions`.
  - It validates every manifest against the schema and the blueprint slot ids.
  - It refuses an enable when a required addon or app is missing, or when two addons override the same id.
- `catalogue.toml` holds one entry per supported addon: repo URL, pinned commit, default flag.
- Each hardcoded list reads `contributions` instead:
  - **Clone and install:** `install.sh` uses `REPO_LIST` for core plus the enabled addons' repos, then runs each addon's install hook. The best-effort hai-money special case goes away.
  - **Units:** a generated drop-in, `~/.config/systemd/user/hai.target.d/addons.conf`, adds `Wants=` for the enabled addons. Core `hai.target` lists core only.
  - **Jobs:** `background/runner.py:167 load_jobs` merges files in this order: `jobs.toml`, then each addon's jobs file, then `jobs.local.toml`. A job id that collides with another is an error unless the addon declares it as an override.
  - **Engine:** `engine_config.py` builds `PLUGIN_MODULES` and `[tools] enabled` from core plus the addons. The gateway's PYTHONPATH moves from the hardcoded unit line into a generated `EnvironmentFile`.
  - **Panels:** hai-surface serves addon assets under `/addons/<id>/`. A registry endpoint lists the enabled panels, and the cockpit mounts them. `layout.py` and `test_layout.py` accept addon surfaces, and a layout item for a disabled addon is hidden, not counted as an error. Addon `<section>` blocks leave `index.html`.
  - **Blueprint:** `docs/hai-os-blueprint.html` SLOTS shows, for each slot, the addons that fill it.
- **Overrides:** an override takes effect only while the addon is enabled. Disabling the addon restores core's original. Only one addon may override a given id.

### Boxes that differ (owner, 2026-11-23)

People run different versions of HAI OS. Two boxes should be able to differ without stepping on each other. The core stays common, and everything else can be switched on or off.

- **`core_api`** (an integer, required in every manifest) names the version of the seams the addon was written against. Core refuses an addon whose number differs, so an older addon never half-works on a newer core. A seam change that breaks addons raises the number in core. The D-entry for that change says what changed.
- **`provides`** names a capability, such as `matrix-client`. Alternatives for one blueprint slot option are separate addons that provide the same capability, and only one of them is enabled at a time. `addons.py switch <from> <to>` swaps them in one write. Example: the stock Cinny and a forked Cinny are two addons providing `matrix-client`. Each serves its own build, today through `hai-cinny.service` and `hai-cinny-other.service`.
- **Pins are per box.** Each box keeps its own enabled set and its own checkout of each addon. The catalogue's pin is what a fresh install takes, not a version every box is forced onto.
- **Shared data is namespaced.** What an addon writes to a store that crosses boxes (the memoryfield, `.hai-shared/`) goes under its own id. A box without that addon ignores that data and never fails on it.

### Clean-code guards, written as tests in hai-os so they fail loudly

1. Core never imports an addon. A test scans core repos for imports of addon packages and addon unit names.
2. Every manifest in the catalogue validates. The test enumerates the whole set and asserts it is not empty.
3. Core boots with zero addons. `hai-smoke` runs with an empty `~/.config/hai/addons`: doctor green, cockpit loads, no 404 for any panel.
4. Enabling then disabling an addon returns `contributions` byte for byte to what it was before.

### Addon list (defaults confirmed by the owner 2026-11-23)

| Addon | Repo | Default | What moves |
| --- | --- | --- | --- |
| messages (+ @jarvis) | hai-texting | off | hai-surface `bridges.py`, `matrix_tunnel.py`, `matrix_notify.py`, `jarvis_watch.py` move into hai-texting; the messages dialog; tuwunel, cinny and bridge units; `messages.sh` becomes its setup step |
| voice (+ hey jarvis) | hai-voice | off | the hai-wake unit and voice panels; the companion row stays as its required app |
| prospects (events and news) | new hai-prospects | off | `background/prospect_*.py` and `prospects.py`; the `prospects` panel |
| money | hai-money | off | manifest only; the Docker run becomes a unit |
| research | hai-research | on | manifest; its plugin leaves `PLUGIN_MODULES` |
| hands | hai-hands | on | manifest; its MCP server entry |
| morning brief and mail | in hai-surface (a folder with its manifest) | on | `morning-brief` job and its page |
| senses parts | hai-senses (a folder with its manifest) | off | the ActivityWatch, watchdog and D-Bus notify adapters' units; the machine adapter stays core |

Repos on Forgejo are created by the owner, because push-to-create is off (D.56).

## Chunks (each verified before the next)

0. **Plan doc.** Copy this plan to `hai-os/docs/plans/2026-11-23-addons-marketplace.md`, add a D-entry, and commit. Send the peer overlay session a note saying that the marketplace is a consumer of its mechanism.
1. **Manifest and `addons.py`.** Done 2026-11-23. Schema, validation, state file, catalogue (empty except one test fixture), CLI. Done when `machine/addons/test_addons.py` passes: unknown id refused, override conflict refused, round-trip through the state file, guard 4.
2. **Core seams.** Done 2026-11-23 (guard 1 in `machine/addons/test_guards.py`, guard 3 as `test_zero_addons_*` in `test_seams.py`; `.conductor-check` not run in the worktree). Jobs merge, engine plugins and EnvironmentFile, `hai.target.d` drop-in, `install.sh` clone list. Done when guards 1 and 3 pass, existing contract tests stay green, and `.conductor-check` is green.
3. **Panel seam in hai-surface.** Done 2026-11-23: cockpit half is hai-surface 37a97f2 (`cockpit/addons.js` mounts each enabled panel into `#grid`, so the add-picker, layout and overlay see it like a core panel; headless screenshots showed a fixture panel opened as an overlay and gone after disable). Python half done 2026-11-23: hai-surface `addon_seam.py`, `addon_routes.py` (`/addons/panels.json` token-gated, `/addons/<addon>/<file>` only for declared files), the jobs merge in `dreamfile.py`; hai-os `machine/boot/cockpit_server.py` serves `/addons/`. Cockpit mount and hiding a disabled addon's layout item (3b) build on the overlay API in hai-surface 5a09e4b (`cockpit/overlay.js` header): `data-open-panel="<surface>"` or `window.haiPanels.open(surface)`; `window.haiPanels.register(section)` for a section built after load (needs `data-surface`, an `h2`, class `panel`); `hai:panel-open` / `hai:panel-close` events. Asset route, registry endpoint, cockpit mount, layout tolerance. Also `hai_surface/dreamfile.py`, which restates the jobs merge because hai-surface's venv lacks `background/`: it must add the enabled addons' jobs files the same way `background/trust.py` does, or addon jobs never show in the Background panel. `addons.py enable` only writes the files: the gateway restart and `addons.py apply` are run by the marketplace (chunk 9). Done when the hai-surface unit tests pass and one headless screenshot shows an addon panel mounted and gone after disable.
4. **First extraction: prospects.** It is the smallest addon (jobs plus one panel), so it proves seams 2 and 3 end to end. Done 2026-11-23: events and news moved to the addon repo `hai-prospects` (jobs, panel, the panel's server handlers, docs and profile templates; catalogue row `prospects`, default off). The static panel seam could not carry a panel that makes server calls, so chunk 4 also added a handler seam: the manifest's `[surface] handlers` modules are imported by hai-surface at startup into the same `HANDLERS` table (a collision with a core kind or a kind open to every token is refused, a failing import is skipped), and core's Morning page, today and week read the addon's suggestions through a small provider registry (`suggestions.py`) so they show nothing with the addon off. Core keeps the calendar, the clash check, the links row and the `Prospects/Profile` helpers. Chunk 7's messages reuse the handler seam.
5. **money**, then **research** and **hands** as manifests: default on, and switching off works. Done 2026-11-23: research and hands are on by default and money is off, each with a `hai-addon.toml` and an `[install] script` hook (a new seam: the hooks replace the hardcoded `uv sync`, the pygobject check and the money `npm ci` in `install.sh`); core no longer names `hai_research.plugin`, the research tools, `hai-research/src` or the two repos in `REPO_LIST`.
6. **voice:** move the wake unit and panels. Done 2026-11-23: `hai-wake.service` moved to `hai-voice` (`hai-addon.toml`, catalogue row `voice`, off by default), `adopt()` became per addon with a new `adopts_apps` key (companion app installed adopts it), hai-voice stays in the core clone list because Talk's speech and the whisper units use it, and the cockpit hides the hey jarvis choice while the addon is off.
7. **messages:** the largest move, out of hai-surface into hai-texting. Done and landed 2026-11-24 (hai-texting `9682413`, the catalogue pin): hai-texting now carries the manifest, the five units, the Messages dialog and `/matrix` socket (`surface/hai_messages`, a page panel), the install, setup and sync steps and the `bridges-update` job; the catalogue row `messages` (`from_core`, off by default) adopts any box whose `~/.config/hai/messages` reads `own` or `friend`. New seams: panel `place`, `[sync]`, `[[doctor]]`, `adopts_config`, and `apply` repointing links a moved unit leaves dangling. Core reads Messages through hai-surface's `chats.py` registry. git_sync still holds hai-surface's restart while a bridge install runs (it reads the addon's run ledger, a state path), and hai-texting's gate runs the addon's hai-surface tests on the hai-surface checkout beside it. Live on the owner's box at the 00:50 sync: adopted, every unit link repointed into hai-texting with none dangling, the chat server, Cinny, the resume unit and the four bridges active throughout, the doctor's `messages :18707` row up.
8. **morning brief and senses parts.** Done 2026-11-24 (D.157; hai-surface and hai-senses `addons-8`). The morning brief stays in hai-surface (the owner creates repos, so no new one): addon `morning`, default on, manifest, job and mail rating in `hai-surface/addons/morning`; with it off there is no `morning-brief` job, and the Morning page shows no Important group and no error (core reads the picks through a `mail_picks` registry). Catalogue rows gained `path` (the manifest sits in a subfolder of a core repo, found through `addon_dir`, no pin), `adopts_unless_off` (morning: kept unless the box switched the job off) and `adopts_all`. Senses, decided from the code: the ActivityWatch poller, file watchdog and D-Bus notify adapters are addon `senses-sources` (off in a fresh install, adopted on every existing box, units moved to `hai-senses/addons/sources`) because nothing core reads them: the Time spent tile and the AFK gate ask ActivityWatch's own server, and the briefing skips a context file never written; the machine adapter stays core (the status panel reads its file). `haictl` no longer checks the three units and `hai.target` no longer names them (the addon's drop-in does).
9. **Marketplace overlay.** Done 2026-11-23, except the OpenJarvis companion row, which is 9b below (hai-os `ab04e3a`, `5881306` and the marketplace docs commit; hai-surface the socket routes and cockpit panel commits on `addons-9`). Built on the peer's mechanism. Addons tab and Apps tab (companions folded in, plus the OpenJarvis desktop app as a new companion row). It opens from the setup card (the companions row becomes "Marketplace"), from the header's Jump palette (⌘K; a header icon made the header fold one width earlier, so none), and from the panel add-picker. Enabling an addon runs `addons.py enable` and then its install in a terminal tab, the way `companions.sh` does.

   **9b. OpenJarvis desktop companion row.** Done 2026-11-23: EvolveJarvis `300e6ad9` (plain build), release `desktop-hai-v1.0.5-hai.1` on `hai/EvolveJarvis` (AppImage sha256 `4b90d068…`, its binary carries no updater endpoint, guest door or Google client), hai-os companions rows `openjarvis` and `openjarvis-upstream` (offered only through `companions.py add`, installs to its own file). The repo is private, so `companions.sh` sends the login git stores for that server with the download; checked against the live release (sha256 matches; an anonymous request is refused). Not checked: the app opening and attaching to the gateway, which needs a window. Owner decision 2026-11-23: the row installs his fork's build (EvolveJarvis `evolve`), and a box can take the upstream OpenJarvis release instead through code or the CLI; the Apps tab needs no switch for it. The fork has only a guest build today (`scripts/linux/build-installer.sh` requires `OPENJARVIS_GUEST_DOOR`), so this chunk adds a plain build: no guest door, the Tauri updater off (the upstream endpoint in `tauri.conf.json` would otherwise replace the fork with the upstream app), and the app attaches to the gateway already serving on 127.0.0.1:8000. That AppImage is published as a release of `hai/EvolveJarvis` on the box's Forgejo and pinned by sha256 in `machine/install/companions.py`; the upstream variant is a second row pinned to the upstream `desktop-v1.0.5` AppImage and kept out of the picker. Done when both rows install into a throwaway HOME from the pinned files, the sha256 check refuses a changed byte, the fork AppImage answers a version probe without opening a window and the companions tests pass.

   **9c. The visual marketplace (owner, 2026-11-24).** Done and landed 2026-11-24 (hai-os `56564b0`..`1b616bf`, hai-surface `..b8e725b`, one card-picture commit in each addon repo; the pins of hands, money, prospects and voice moved to it, research and texting keep their pins until the next bump because their mains carry other sessions' unpinned work). Live: the cockpit serves every addon's card picture and the companion logo, the + button is in the header, an encoded `..` is refused. The card pictures are drawn tiles (`scripts/addon_card_images.py`), not panel screenshots. The Marketplace becomes a menu on top of the whole cockpit rather than one more panel: three tabs, Addons, Companions and Blueprint. Addons and Companions show each item as a card with an image (a screenshot of the addon's panel, or the companion app's own icon or screenshot), its name, a short plain description and its switch or install button; reviews come later, so the card leaves room for them but builds none. The Blueprint tab shows the blueprint page (`docs/hai-os-blueprint.html`, framed the way the reader frames it today, its Ask an AI kept), and the blueprint leaves the library's document list, since the marketplace is now where it is read. Ways in (owner revised 2026-11-24 09:19: "hai" top left keeps opening the Documentation handbook, unchanged): a new "+" header button just left of the edit button opens it on Addons; and the menu opens by itself once on each box, right after the first install finishes, and once on a box that was installed before the menu existed. The terminal flows (`addons.py`, `companions.sh`) stay as they are. Images: a manifest key `image` (a path in the addon repo, served through the existing `/addons/<id>/<file>` route) and an `image` field on each companion row (files in hai-os). Done when hai-surface's gate and the hai-os tests pass, headless screenshots show each tab at desktop and phone widths, the "+" and first-run ways in each open the Addons tab, the Blueprint tab is reachable inside the menu in a selftest, and the blueprint's ask still reaches the Terminal panel.

   **9d. Real pictures, details and docs (owner, 2026-11-24).** Each addon card shows a real picture: a headless screenshot of what the addon adds (its panel, its page part, its approval card or its answer), rendered with fixture data only, never the owner's, at 640x360 within the manifest's 150 KB; the addons kept in core repos (`morning`, `senses-sources`) get one too. Each companion card shows the app's own icon or screenshot, taken from the project's own repo or site with its licence checked. Pressing a card opens its details inside the Marketplace: the full description, what it adds (panels, jobs, units, tools), what it needs, whether it is on in a fresh install, its tier and state, the switch, and its documentation: a new manifest key names the addon's own doc page, which opens in the cockpit reader. The switch is checked end to end under a throwaway HOME: on runs the install and the contributions grow, off returns them to what they were. Done when the cockpit selftest presses a card, reads its details, opens its doc and flips its switch, and every picture has been looked at. **Done 2026-11-24:** landed in hai-os 9e2cdc7 (pins) and hai-surface 0c51253; switching runs in the background with a status line, a Log link and a Restart gateway control, so the Marketplace never jumps to a terminal; every picture was read, and live the eight card pictures answer 200 and each docs page opens through the real CLI. Not run: the real clone-and-apply and `companions.sh` from the Marketplace (tests use stand-ins).

10. **Fresh-install flow and docs.** Done 2026-11-24. Most of the flow already worked (no state file means the catalogue defaults, `install.sh` clones and runs the hooks of exactly those, the setup card has the Marketplace button and the companion and new-addon steps). The new test `test_a_fresh_install_runs_the_default_on_addons_only_and_the_card_offers_the_marketplace` (`machine/install/test_install.py`) runs the real install on a throwaway home, then the `addons.py sync` git_sync runs, and checks the enabled set is exactly the `default = true` rows, no state file is written, and `setup_state.py` offers every row plus the companions. It failed first and found a defect: on a box with no `addons-seen` file `adopt()` switched on `senses-sources` (`adopts_all`), so a fresh box ran an addon that is off by default. Fixed with `addons.py seen` (marks the catalogue seen), which `install.sh` runs when it writes a fresh engine config. Docs: `SYSTEM.md` (new Core and addons section, trimmed to stay inside its 1500-token budget), `docs/tutorials/first-box.md`, `machine/install/README.md`, `machine/addons/README.md` (the `seen` command) and the new `docs/addons.md` (registered in hai-surface `library.py`, hub `the-box`). The example manifest in `docs/addons.md` was validated by running `load_manifest` on it in a temp dir with its files present; no test checks doc examples. Not verified: a real fresh-account install with network.

Bounded chunks (1, 4, 5, 6, 7) go to Sonnet subagents with full context, and each one is verified here before the next starts.

## Verification end to end

- Fresh account, `install.sh` with no addons: doctor green, cockpit has no messages, voice or prospects, and no engine warnings for missing plugins.
- From the marketplace overlay, enable prospects: the job appears in the Background panel, the panel is in the add-picker, the unit is up. Disable it: all three are gone, and `contributions` matches the state from before.
- An override: a fixture addon replaces a core panel, and disabling it restores the original.
- All four guards and every repo's `.conductor-check` are green.

**Run 2026-11-24:** `machine/addons` and `machine/install/test_install.py` pass (188 passed, 1 skipped): all four guards, the override fixture (`test_override_replaces_the_core_job_and_disable_restores_it`), every real addon's enable-then-disable byte for byte, and the fresh install on a throwaway home (default-on addons only, the card offers the Marketplace). The gates of hai-surface, hai-texting, hai-prospects, hai-voice, hai-money, hai-research, hai-hands and hai-senses are green; hai-os's gate failed on Prettier for this file (fixed in the same commit) and otherwise fails only on the owner's uncommitted `USER.template.md`. Not verified: a fresh account installed with network, doctor on it, the gateway logging no missing plugin, and enabling prospects from the live Marketplace on a real box (its unit, its Background row and add-picker entry are covered by tests with stand-ins, not seen live).

## Open items, settled during the chunks

- Which senses units are core: settled in chunk 8, only the machine adapter.
- Whether morning brief gets its own repo now or later: later, when the owner creates it.
- Community tier: installing from any git URL with a warning is not built now. It is revisited at release, together with the catalogue's location.
