# Writing an addon

This page is for someone who wants to add a feature to Pronis without touching its core. It covers what an addon is, what the manifest may say, which rules keep core clean, how to test an addon, and how a supported one gets into the catalogue. If you only want to switch addons on and off, read [The Marketplace](marketplace.md) instead.

## Core and addons

Core is what every box runs: the engine, the context proxy, the surface shell, the background runner, the doctor, the policy and the memory. An addon is everything else: a feature a box can do without. It is usually its own repository with a file called `addon.toml` at its root, and sometimes a folder inside a core repository (the morning brief lives in `surface/addons/morning`).

An addon never patches core files, and core never names an addon. The addon declares what it brings in its manifest, and core reads those declarations through one module.

A box keeps its own list of enabled addons in `~/.config/pronis/addons`. The catalogue (`machine/addons/catalogue.toml`) lists the supported addons a box can be offered. A fresh install takes the catalogue rows marked `default = true` and nothing else; [Your first Pronis box](tutorials/first-box.md) shows what that gives you.

## The manifest

Core validates every table and key below. An unknown key, at the top level or inside a table, is an error that names the file and the key. Every path is relative to the addon directory, must exist, and must stay inside it.

Top-level keys:

- `id` (required): matches `[a-z][a-z-]*` and equals the catalogue key.
- `core_api` (required): an integer that must equal core's API number, currently 1. Core raises that number when a seam changes in a way that breaks addons, and refuses an addon built for another number.
- `name` (required): a non-empty string, shown on the addon's card.
- `description` (optional): one sentence of at most 200 characters, shown under the name.
- `slots` (required): a non-empty list of blueprint slot ids, the places in the system the addon fills. The ids are `core`, `router`, `context`, `memory`, `knowledge`, `senses`, `connectors`, `hands`, `surface`, `voice`, `security`, `alignment`, `background`, `knowhow`, `owner` and `machine` (the Marketplace's Blueprint tab explains each; its data is [`blueprint.json`](blueprint.json)).
- `tier` (required): `supported` (maintained by the Pronis team) or `community`.
- `image` (optional): the screenshot in the addon's Marketplace details (the card shows the catalogue's `art`). A png, webp or jpg inside the repository, at most 150 KB; SVG is refused because it can carry script. The cockpit serves it whether the addon is on or not.
- `provides` (optional): a list of capability names such as `matrix-client`. Two enabled addons may never provide the same capability, which is how alternatives for one slot option exclude each other. `addons.py switch FROM TO` swaps them in one write.
- `requires` (optional): a table with `addons` (ids that must be enabled first) and `apps` (companion app ids installed with the addon). Switching the addon on ticks each one that is not ticked, and the Marketplace installs it, so the card says how much that downloads (Voice: 1.7 GB). An app the addon brings is also a row in `machine/install/companions.py` with `"addon": "<id>"`, which is how the card says "Comes with" it before the addon is cloned. A required addon that is not enabled still refuses the enable.

Tables:

- `[[panels]]`: cockpit surfaces. Each has `id` and `category` (both required), `title`, `html`, `js` and `css` (optional), and `place`: `grid` (the default, a panel in the cockpit grid) or `page` (no grid panel; the html goes into the page body and the script wires it, as the Messages dialog does, so a page panel needs `js`). `category` is the heading the add-panel picker lists the panel under: one of the cockpit's own (`Your day`, `Ask the box`, `Coding agents`, `Trust and spend`, `Memory and input`, `Background`, `System`), or a new name, which becomes its own heading after them. `title` is the panel's heading when it has no `html` of its own (the id otherwise). A grid panel without `js` is drawn by the cockpit from what its Python answers: an `@panel` function in a `[surface] handlers` module returns an a2ui tree, buttons included (surface's `cockpit/LAYOUT.md`, "The Panel class"), so a panel can be one `addon.toml` and one Python file. `cockpit/panelcheck.py <addon folder>` in surface checks such a panel headless before it is enabled.
- `[[pages]]`: the addon's own pages in the cockpit's library, so its documentation reaches a box only while the addon is on. Each has `id` (`[a-z][a-z-]*`, never a core page's id), `title`, `blurb` and `file` (a Markdown file in the addon, such as `docs/pages/<page>.md`), all required; `tab` (`documentation`, the default, or `how-to`); `hub`, the id of the core hub page it belongs under (`messaging`, `talk-and-models`, ...), which then lists it in a "From your addons" part drawn under the hub and never written into its file; and `panels`, the cockpit panels whose `?` opens it. The library shows these pages read-only: they change in the addon's repository. Core's own pages never link to an addon's page, because a box without the addon has no file there; they name it in words. A person without the addon reads its `docs` page from its Marketplace card instead.
- `[jobs]`: `file`, a jobs file in the schema of `background/jobs.toml`. Its job ids must not collide with another job unless an override says so.
- `[engine]`: `plugins` (dotted module names the engine loads), `pythonpath` (directories that must exist, added to the gateway's `PYTHONPATH`) `tools` (tool names added to the engine's enabled list) and `restart` (true when core engine code reads the addon's switch only as the engine starts, so the Marketplace offers the restart; an addon with `tools` gets that anyway).
- `[units]`: `files`, paths ending in `.service`, `.socket` or `.timer`. They are linked into the user's systemd and pulled in by `pronis.target` while the addon is on.
- `[setup]`: `steps`, a path to a Python file that adds steps to the setup card.
- `[install]`: `script`, a shell script that `install.sh` runs for each enabled addon, with `UV` and `PYTHON_PIN` in its environment. It must be safe to run twice. See [the installer's README](../machine/install/README.md).
- `[sync]`: `script`, a Python script that `git_sync` runs after every pull while the addon is on, to keep the addon's running parts in line with what the pull brought.
- `[surface]`: `handlers` (a required, non-empty list of dotted module names whose message handlers surface registers; a kind that collides with a core handler is refused) and `pythonpath` (directories that must exist, default the addon directory itself).
- `[senses]`: `checks` (a required, non-empty list of dotted module names, each with a `checks()` function that returns the addon's checks) and `pythonpath` (directories that must exist, default the addon directory itself). While the addon is on, the checks run beside the core ones and have rows in the [Desktop senses](desktop-senses.md) panel. How to write one is in the README of the senses repository.
- `[[doctor]]`: a row in the doctor while the addon is on. `name` and `url` are required (`url` is an HTTP health probe), `note` is optional. `when_file` (a bare file name under `~/.config/pronis/`) and `when_words` go together: the row appears only while that file reads one of the words.
- `[[overrides]]`: `kind` (`panel` or `job`) and `id`. While the addon is on, it replaces that core panel or job; turning it off restores core's. Only one addon may override a given id.

Here is a complete manifest that validates: an addon called `weather` that adds a panel, a job, a health row and a card picture:

```toml
id = "weather"
core_api = 1
name = "Weather"
description = "Shows the forecast for your day on the cockpit and refreshes it every hour."
slots = ["background", "surface"]
tier = "community"
image = "docs/card.png"
provides = ["weather-forecast"]

[requires]
addons = []
apps = []

[[panels]]
id = "weather"
category = "Your day"
html = "cockpit/weather.html"
js = "cockpit/weather.js"
css = "cockpit/weather.css"

[jobs]
file = "jobs.toml"

[engine]
plugins = ["weather.plugin"]
pythonpath = ["src"]
tools = ["weather"]
restart = false   # true when core engine code reads this addon's switch only as the engine starts

[units]
files = ["units/pronis-weather.service"]

[setup]
steps = "setup.py"

[install]
script = "scripts/addon-install.sh"

[sync]
script = "scripts/addon-sync.py"

[surface]
handlers = ["weather.handlers"]
pythonpath = ["src"]

[senses]
checks = ["weather.checks"]
pythonpath = ["src"]

[[doctor]]
name = "weather :18720"
url = "http://127.0.0.1:18720/healthz"
note = "the forecast cache"

[[overrides]]
kind = "panel"
id = "calendar"
```

The files it names (`cockpit/weather.*`, `jobs.toml`, `units/pronis-weather.service`, `setup.py`, the two scripts, `src/` and the picture) must exist. Leave out every table you do not need: only `id`, `core_api`, `name`, `slots` and `tier` are required.

## The guards that keep core clean

Four tests fail when the separation slips.

1. Core never imports an addon. A test scans the core repositories for imports of any addon's engine plugin package, so a shortcut from core into an addon fails the build.
2. Every manifest in the catalogue validates, and the catalogue itself is not empty.
3. Core boots with zero addons: with no addon enabled, every generated file and list is exactly what core produced before addons existed.
4. Enabling then disabling an addon returns the contributions byte for byte to what they were, including for each real catalogue addon.

Two more rules come with them. An addon reaches core only through the seams above, never by editing a core file. What an addon writes to a store that crosses boxes (the memoryfield, `.hai-shared/`) goes under its own id, so a box without the addon ignores that data and never fails on it.

## Testing an addon

Put the addon's own tests in its repository and run them with its own gate. To check the manifest against core, point `addons.py` at a throwaway home and a repos folder holding your checkout, then enable it:

```sh
HOME=$(mktemp -d) PRONIS_REPOS=/path/to/folder-with-your-checkout \
  PRONIS_ADDONS_CATALOGUE=/path/to/your-catalogue.toml \
  machine/addons/addons.py enable weather
```

`PRONIS_ADDONS_CATALOGUE` replaces the catalogue file, so a draft addon can be tried without a row in the real one. A refusal prints `{"error": ...}` and exits 2. An invalid manifest exits 1 and names the file and key. `machine/addons/addons.py contributions` lists an enabled addon whose manifest is invalid under `broken`, with that error, and still loads every other addon; it then shows exactly what the addon adds, and `disable` followed by `contributions` must read as before. Finally, run the `machine/addons` tests from the pronis checkout.

## Adding a catalogue row

A supported addon needs a row in `machine/addons/catalogue.toml`. The required keys are `repo` (a repository name on the box's own git server, or a full URL), `commit` (the full hash a fresh install checks out), `dir` (the checkout folder beside the others) and `default` (whether a fresh install turns it on). Optional keys are `name` and `description` (shown before the addon is downloaded), `from_core` (the feature used to live in core), `path` (the manifest sits in a subfolder of a core repository; such a row carries no `commit`), `suggests_apps` (companion ids shown on the card as "Goes well with": apps worth having beside the addon, offered and never installed by switching it on; kept in the catalogue so that a suggestion needs no new pin of the addon), `commands` (regular expressions matched anywhere in a coding agent's shell command: a command that matches shows the addon's `name` as its category on the approval card), `art` (the card's illustration, a png, webp or jpg of at most 150 KB in `machine/addons/art/`, shown before the addon is downloaded; `art/make_art.py` draws one with the local picture model) and the adoption keys `adopts`, `adopts_apps`, `adopts_config`, `adopts_unless_off` and `adopts_all`, which keep a feature on for boxes that were already using it when it left core.

For an addon inside the composition itself, use `repo = "pronis"`, `dir = "pronis"`, `commit = ""` and a relative `path` such as `machine/example`. With a `path`, this directory means the composition root itself, as it does in the system map. It is never cloned inside itself. Put its tests under `machine/` so the composition gate runs them.

A new row is off by default unless there is a reason, because a fresh install should run only the core plus the addons nearly everyone wants. The owner creates repositories on the box's git server, so ask before assuming one exists. A community addon cannot yet be installed from an arbitrary git URL; that is revisited at release.

### A box-local addon (not in the shared catalogue)

A box can carry a private addon that no other box should see. The shared `catalogue.toml` reaches every box that runs Pronis, so a private addon's row goes instead in `~/.config/pronis/catalogue.local.toml`, a file with the same `[addons.<id>]` rows and the same validation. Core reads it after the shared catalogue and adds its rows, so the addon can be enabled and switched like any other on that box.

### A box-local panel

To add a panel to one box's cockpit, `machine/addons/new.py <id> --title "Disk space" --category System` starts such an addon in one step: a folder `<id>` beside the other repos with an `addon.toml` and an `@panel` Python file, committed in its own git repository (no remote, so the daily sync leaves it alone), and its row in `catalogue.local.toml` with no pin. Edit the Python file, check it with surface's `cockpit/panelcheck.py <folder>`, enable it in the Addons panel and restart Pronis surface, which imports a panel's Python when it starts. Talk does all of this for you through its `panel_new` tool (the Talk page, "A new panel in your cockpit"), and a coding agent through the `cockpit-panel` skill. A `code` run Talk starts in such a folder changes the panel the same way: checked, and merged only when the check passes.

The file is the owner's per-box configuration: it is never committed and never reaches another box. A row whose id is already in the shared catalogue is refused, so a private addon cannot shadow a supported one, and an absent file changes nothing. A draft addon tried through `PRONIS_ADDONS_CATALOGUE` still replaces the whole catalogue, and the local file is not read then.

For the commands (`enable`, `disable`, `switch`, `dismiss`, `contributions`, `clone`, `apply`, `sync`) and the state files, see `machine/addons/README.md`.

## Technical details

**Core and addons.** Core reads an addon's declarations through one module, `machine/addons/addons.py`.

**The manifest.** `load_manifest` in `machine/addons/addons.py` validates every table and key. `core_api` must equal `CORE_API` in `addons.py`. The slot ids are `SLOTS` in `addons.py`. The cockpit serves the card picture from `/addons/<id>/<file>`.

**The guards that keep core clean.** The four tests are in `machine/addons/`. `test_guards.py` scans the core repositories for imports of any addon's engine plugin package. The catalogue check is `test_guard2_every_catalogue_entry_validates` in `test_addons.py`. The zero-addon check is the `test_zero_addons_*` tests in `test_seams.py`. The enable-then-disable check is `test_guard4_*` in `test_addons.py`.
