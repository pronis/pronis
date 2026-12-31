# machine/install — one command from a fresh account to a Pronis box

```sh
machine/install/install.sh --dry-run   # print every action, execute none
machine/install/install.sh             # do it
```

Nothing outside `$HOME`, and no sudo past one set of system headers (step 1). Six steps, in this order:

1. **tools** — `git`, `python3`, `uv`; a missing `uv` is installed user-locally from astral.sh (the official standalone installer, `~/.local/bin`). The three pkg-config modules pygobject builds against (`cairo`, `cairo-gobject`, `gobject-introspection-1.0`) are checked by the hands addon's install hook in step 3, not here: `hands` depends on pygobject, which has no wheel, so its sync compiles it and pycairo from source. Missing, the hook stops and prints the install line for Fedora, Debian/Ubuntu and Arch (`sudo apt install libcairo2-dev libgirepository1.0-dev pkg-config python3-dev` on Ubuntu) — the one thing an admin has to do.
2. **repositories** — clone or update EvolveJarvis (branch `main`) and the five sidecars into the composition root, the checkout the script runs from, wherever it is (`PRONIS_REPOS` moves that root, `PRONIS_GIT_BASE` the server they come from; unset, it is the server the checkout itself was cloned from, its `origin` remote). On the public organisation `https://github.com/pronis` the composition is `pronis` and `EvolveJarvis` is `engine`, and the private repositories (texting, money, prospects, the memoryfield) are cloned under their plain names too, but only with a GitHub login, and a refused clone prints the steps (`gh auth login` then `gh auth setup-git`, or a fine-grained token with `git config --global credential.helper store`; `companions.py login-help`), leaves that repository out and lets the install go on, so re-running after the login picks it up. The checkouts take their GitHub names (`companions.py repo_name`; `rename_folders.py` renames an older folder, leaving a link). The remote is `origin`, the one `machine/sync/git_sync.py` syncs through. A checkout with no remote at all is a Syncthing copy — reported and left alone, never re-cloned over. With a remote present the step ends by asking the server whether it accepts a push (`push --dry-run`, which sends nothing), so a read-only access token is named here rather than fifteen minutes later in the sync timer's journal. A server that does not answer is normal and never fails the run. A sync remote also makes step 5 enable `pronis-git-sync.timer` — the one unit this script starts on its own, because nothing else pulls it up (the service is deliberately not `PartOf=pronis.target`) and a box built from someone else's server is behind on commits from the moment it exists. `--messages off|own|friend` records the Messages answer in `~/.config/pronis/messages` (`--bridges a,b` names the bridges, shape-checked) and, unless `off`, enables the `messages` addon, whose `[install] script` (`texting/bin/addon-install.sh`) then installs the Matrix server, Cinny and the bridges on an `own` box. It then runs `machine/addons/addons.py clone`, which clones each enabled addon (research and hands by default, money when the owner turned it on) that has no checkout.
3. **dependencies** — `uv sync --locked --python 3.12` in each core repo: the committed `uv.lock` decides every version, and 3.12 is inside every repo's `requires-python` (`PRONIS_PYTHON` overrides). EvolveJarvis alone gets `--extra server`, without which `jarvis serve` exits `Server dependencies not installed.` and `pronis-gateway.service` crash-loops. Every repo but voice also gets `--extra dev`, where it keeps pytest: a sync removes whatever the named extras leave out, so without it a re-run strips the test tools. Each enabled addon's `[install] script` runs after `addons.py apply` has linked the addon's units (step 5b), and a failing step is told, not fatal: research and hands sync themselves there, money runs `npm ci` and warns when npm or Docker is missing. Nothing of money runs on its own.
4. **tokens** — `~/.config/pronis/tokens/<principal>`, one file per caller (`gateway`, `surface`, `senses`, `scheduler`, `doctor`, `evals`, `cockpit`), 64 hex bytes each, mode `0600`, minted once under `umask 077` and never rotated by a re-run. Every sidecar reads that directory by default and resolves the _name_ of whoever calls it, which is what lets context refuse the cloud escalation lane to anything but `gateway`. `pronis-gateway.service` exports that one as `LLAMACPP_API_KEY` so the engine can authenticate against the proxy it is pointed at. `~/.config/pronis/token` stays as the pre-migration path: on a box that already had it, its secret _becomes_ `tokens/gateway`, so nothing that still reads the single file loses access; on a fresh box it is written from the minted gateway token. A sidecar with no `tokens/` directory at all falls back to it and authenticates it as `gateway`.
5. **units + engine config** — `machine/boot/install.sh` (D4's twelve units, symlinked, `daemon-reload`), then OpenJarvis's config file with the `[engine.llamacpp] host` of context (`:18701`), from B6's example. An existing config is **never overwritten**: for every key it lacks, the lines to add are printed instead (`engine_config.py notes`), and the cockpit's setup card can add the ones the owner ticks (see below).

   **Which config file** is not a constant. OpenJarvis resolves it `$OPENJARVIS_HOME > $XDG_DATA_HOME/openjarvis > ~/.openjarvis`, so a box that exports `XDG_DATA_HOME` reads `~/.local/share/openjarvis/config.toml` and never looks at `~/.openjarvis`. Which branch _your_ box takes is a question for the engine, not for this page — ask it with the `get_config_path()` one-liner in the failure table below. The installer does not reimplement that precedence: it asks the engine's own venv for `get_config_path()` and falls back to the three-way rule only when no venv exists yet. Writing the wrong one of the three is what produces `Requested engine 'llamacpp' is unavailable` with every file apparently in place.

6. **doctor** — D5, run last, output printed verbatim. Red lines on a first install are expected: nothing is started yet, and starting it (`systemctl --user enable --now pronis.target`) is the owner's call, not the installer's. The doctor's exit code is reported, never inherited.

One file is written between steps 5 and 6 without being a step of its own: `~/.omp/profiles/door/agent/models.yml`, a link to `surface/omp-door-models.yml`, so a fix to the template reaches every box on its next pull; a copy found in its place is kept beside it as `models.yml.bak` (D.109). An earlier run made the folder under another name: `rename_runtime.py` moves it and leaves a link. It is the profile `background/coder.py` and the cockpit's gated terminal both spawn omp with, and omp routes a turn by the model name it carries — `hai-local`, the alias `pronis-llama-server.service` serves the local model under, so no box's own paths appear in it (D.40).

After the units are linked (step 5), `rename_runtime.py --box` (`rename_box.py`) gives the box's own files their pronis names, and the setup card names it while anything waits: every `HAI_X=` key in `~/.config/pronis/*.env`, `~/.config/environment.d/*hai*.conf` and the `Environment=` lines of unit drop-ins becomes `PRONIS_X=` (a key present under both names keeps the new one's value; no value is printed); the drop-in folders `hai-<x>.<kind>.d`, `hai.target.d` and `hai.target.wants` move to their pronis names once that unit's new link exists, merged when both exist (a differing file is kept in both, and said), with the old name left as a link until R7 and one `daemon-reload`; and `sharing.json`'s lent page categories (`skills/hai-dev`) lose their prefix. A path in `~/.openjarvis/config.toml` through an old checkout folder name takes the new one only when the new path exists, so the other box, which shares that file, reads it after its own setup. Each step is idempotent and written whole (temp file, then rename), so a run stopped halfway is finished by the next.

## The model backend is a seventh step you run yourself

`install.sh` stops at a box that boots. It does not put a model on it, and `pronis-llama-server.service` starts only if a `llama-server` binary exists at the path its `ConditionPathExists` names — so on a fresh box that unit skips _silently_, and every other part comes up green with nothing behind the proxy.

```sh
machine/install/model-backend.sh --dry-run   # print the sizes, download nothing
machine/install/model-backend.sh             # ~3.1 GB
machine/install/model-backend.sh --update    # llama.cpp only, on a box that has it
```

It installs llama.cpp's pinned upstream prebuilt Vulkan build (31.6 MB), the default model `RULES.md` names — Nemotron 3 Nano 4B, unsloth's dynamic Q4_K_XL, 2.9 GB — and the memoryfield's embedding GGUF (nomic-embed-text-v1.5 Q8_0, 139 MB, D.42), reading every destination path out of the unit that names it rather than repeating them here. The embedding model is the same binary served a second time with `--embeddings` on `:18706`, so it costs a download and no new runtime; without it `pronis-memory` answers every search with `memoryfield unavailable`. A checkout with no `pronis-llama-embed.service` skips that step instead of failing. Not folded into `install.sh` on purpose: the local model is a decision, and an installer that quietly spends 2.9 GB of a tethered connection is wrong even when the bytes are right. Point `PRONIS_MODEL_URL` and the unit at the ≤2 GB Qwen3 0.6B GGUF instead to get the plumbing model the R10 benchmark is sized against — it loads in a second, and cannot run a coding agent.

`--dry-run` prints the exact size before anything is spent, and a transfer that comes up short of the length the server stated fails loudly rather than leaving a truncated model to be served.

Prebuilt rather than built from source because `cmake` is not on every box and installing it needs an admin, and because the release ships per-microarch ggml backends it dispatches between at runtime — the gap to a `-DGGML_NATIVE=ON` build is small. `PRONIS_LLAMA_BUILD` moves builds; `PRONIS_MODEL_URL` moves models; `PRONIS_LLAMA_ASSET` takes the plain x64 tarball where the extra 17 MB matters.

A box that already has llama.cpp keeps the build it has until somebody runs the script again: an update is a download, so `install.sh` only names it at its end (`--outdated` is the one line it prints). The new build is unpacked beside the old one, started once with `--version`, and only then swapped in. The old one stays in `build-vulkan/bin.previous`, and deleting `bin` and giving that folder its name undoes the update. A build at the pin or newer is left alone. `--update` stops after the program; without it the script also fetches the two default models when they are missing.

The Vulkan asset rather than the plain one, and CUDA only on request (`--cuda`): upstream ships Linux CUDA builds now, but with NVIDIA's libraries they are a 640 MB download, need driver 580 and glibc 2.38 or later and serve NVIDIA cards only. `--cuda` is for a model larger than the graphics card (`docs/models.md`), and a box that took it stays on it at the next update; it lands in the same `build-vulkan/bin`, the path the units name. Vulkan is the default on every card, and the asset is a superset of the CPU one: it carries the same per-microarch CPU backends, `llama-server` does not link `libvulkan` (only `libggml-vulkan.so` does, and ggml loads backends at runtime), so one binary offloads where there is a Vulkan device and serves from the CPU where there is not. `RULES.md`'s rule is that nothing may _depend_ on the GPU, and this does not. Measured here on an RTX 4050: a 24,235-token prompt evaluates at 1069 tokens/second against the CPU build's 38, and generation runs at 29 against 3.5 — which is the difference between a coding agent that answers in half a minute and one that takes eleven.

## Addons — which ones a fresh box gets

`install.sh` clones the core repositories itself and leaves everything else to `machine/addons/addons.py`. The enabled addons are the ids in `~/.config/pronis/addons`; when that file does not exist, which is the case on a fresh box, they are the catalogue rows (`machine/addons/catalogue.toml`) marked `default = true`. The installer never writes that file, so a box that has chosen nothing keeps following the catalogue's defaults, and a choice made in the Marketplace is stored there later.

In order, the script runs `addons.py clone` (downloads each enabled addon that has no checkout, at the catalogue's pinned commit, and leaves an existing checkout alone because each box keeps its own pin), then `addons.py apply` (writes the gateway's extra `PYTHONPATH`, the `pronis.target` drop-in and the unit links for what the addons bring), then, in step 5b, runs each enabled addon's `[install] script` through `addons.py install-scripts`, with `UV` and `PYTHON_PIN` in its environment. A hook that fails is reported, does not stop the install, runs again on the next run and is named in the closing summary (`install: not everything finished`). On a box with no engine config yet, the installer also runs `addons.py seen`, which marks every catalogue row as already seen so the first sync does not adopt a row that exists for boxes that were using the feature before it became an addon; a fresh box gets the defaults and nothing else. `machine/install/test_install.py` runs this on a throwaway home and checks that exactly the default-on addons end up enabled and that the setup card still offers the Marketplace. Writing an addon: `docs/addons.md`.

## Companion apps — `companions.sh`

```sh
machine/install/companions.py choose activitywatch,syncthing   # what the setup card's ticks store
machine/install/companions.sh --dry-run   # what would be downloaded, change nothing
machine/install/companions.sh             # install what is ticked and missing
machine/install/companions.sh --update    # also reinstall every app on the box older than its pin
```

The side apps Pronis works with, each optional: ActivityWatch 0.14.1 with aw-awatcher (aw-sync ships inside it, D.93), anneal-memory 4.0.5 (the pinned wheel, put on the PATH by `uv tool install --force`, over a pipx link or an older copy: the one binary `pronis-gateway.service`, `anneal_sync` and Claude Code's MCP entry run, and also put into levain's own venv when one is there, since levain's hooks fall back to that copy; it carries a `current` probe on `--version`, so a box on another version is updated, and `claude_mcp.py` points Claude Code's `anneal-memory` MCP entry at it from `install.sh`, printing a line when it changes it; `doctor` warns when `--version` differs from the pin), Syncthing, Obsidian as an AppImage, Zed (the release tarball unpacked to `~/.local/zed.app` as Zed's own installer lays it out, linked from `~/.local/bin/zed`, with a menu entry and the Pronis tasks of `zed_tasks.py`; no `current` probe, since Zed updates itself), the OpenJarvis desktop app (the fork's plain AppImage, a release of the engine repository, found through `PRONIS_GIT_BASE` or the checkout's `origin` remote; no guest door, updater off, it attaches to the gateway serving on `127.0.0.1:8000`), and Sunshine, Tailscale and Polybar, which need root and so are printed as commands for you to run. Polybar is the owner's bar as it is set up: `polybar/` holds its `config.ini` and scripts, and the script links them into `~/.config/polybar` (never over a file already there) and adds the autostart entry, so a tweak to the bar is a change in this repo; its printed commands also make Intel's platform energy counter readable, which the power-draw module needs on mains. An X11 bar: it runs under XWayland on Plasma, not on a Wayland-only compositor such as Hyprland. Rows with `"section": "ai"` (Claude Code, omp, the OpenJarvis rows, anneal-memory and the GLiNER models) are the AI apps the Companions tab lists apart; `companions.py read` carries `section` and `addon` on every row (null when absent), and keeps the voice row, since the sync tick's heal reads its ticked rows from there. The three GLiNER PII ticks are models, not apps: local models that find personal data in chat text, for masking texting history, each pinned to a Hugging Face revision (all Apache-2.0) and put in its own folder under `~/.local/share/pronis/models/`. `knowledgator/gliner-pii-large-v1.0` (1.77 GB with its tokenizer) is the recommended one, best of the three on the bake-off in `texting/docs/PII.md`; `knowledgator/gliner-pii-base-v1.0` (0.68 GB) is the small, faster choice; `urchade/gliner_multi_pii-v1` (1.16 GB) was the first one offered and fetches the `microsoft/mdeberta-v3-base` tokenizer on first use. Masking will use the first ticked one in that order. Nothing in Pronis loads them yet; loading needs the `gliner` package (and `tiktoken` for the two Knowledgator models). Voice (a row with `"addon": "voice"`: it belongs to the Voice addon, whose switch installs it, so the Companions tab does not list it) is the speech engines (the "hey jarvis" wake word, Talk's microphone and spoken replies): no download of its own, its `post_voice` step syncs voice's `.venv-live` from its lock (1.7 GB, CPU builds of torch) and starts `pronis-wake.service`; `install.sh` keeps that environment current only on a box that has it or ticked it. The upstream OpenJarvis release is a second row, `openjarvis-upstream`, kept out of the setup card: `machine/install/companions.py add openjarvis-upstream` ticks it in place of the fork's (naming one of the two unticks the other). It installs to `~/.local/bin/OpenJarvis-upstream.AppImage`, beside the fork's `~/.local/bin/OpenJarvis.AppImage`, and the copy already there stays until you delete it. The fork's AppImage comes from a private repo, so `companions.sh` sends the login git already stores for that server (`git credential fill`) with the download. `companions.py` holds the one table of pins; every download is checked against its sha256 before anything unpacks, an app already on the box is left alone, and unticking never uninstalls. The cockpit's setup card asks once and starts this script in a terminal tab when you save. Not run by `install.sh`, for the same reason as the model backend: a download is a decision (D.94). An app installed before its pin moved is not touched either, so a row can carry a `current` probe (ActivityWatch: an aw-sync whose `daemon --help` lacks `--mode` is 0.13, whose folder layout the other boxes never read). At its end `install.sh` lists every app on the box that probe finds older than its pin, ticked or not, and asks whether to install the updates; answering no, or running without a terminal, prints the `companions.sh --update` command for later.

`companions.sh` takes an exclusive lock (`companions.lock` in `~/.local/state/pronis/`, `PRONIS_COMPANIONS_LOCK` to move it) on a real run and waits for whoever holds it, so the Marketplace's run, the sync tick's heal and a run by hand never install at once; `PRONIS_COMPANIONS_LOCK_HELD=1` says the parent already holds it, and `--dry-run` takes none. `install.sh` runs `companions.sh --update` when a ticked app is older than its pin, without asking, and a companion install that failed is named in the closing summary and tried again on the next run. Between runs the sync tick does the same (`machine/sync/README.md`, "Companions heal").

## Is this box installed? — `setup_state.py`

```sh
machine/install/setup_state.py     # one JSON object: {"done": …, "steps": [...]}
```

The same six steps, graded off disk: the checkouts, their venvs, the per-principal tokens, the units, every key of the engine config in `engine_config.py`'s table, and the model backend. Nothing is started and nothing is probed, so it answers with the whole composition down — which is the box that needs telling. `done` ignores the model backend, because a re-run never installs one. A first, blocking step names every folder still under its old name (D.180), so the card turns red and its button runs this script, which gives each folder its GitHub name with a link left at the old one.

It restates this script's `REPO_LIST` and `PRINCIPALS` rather than parsing the shell, and `test_setup_state.py` reads both back out of `install.sh` so a drift fails there instead of turning the cockpit's banner into a confident lie. The cockpit is its one caller today: `surface` spawns it (`src/surface/setup.py`) and the header banner offers the button that re-runs the installer in a terminal tab.

## Adding what an existing engine config lacks — `engine_config.py`

A box installed before a key existed keeps running without it, because the installer never edits a config it did not just create: the file may carry the owner's own edits. The sandboxed approval bar (2026-09-27) is the usual case. Without it, every call a confined coder run makes is put to the owner.

`engine_config.py` is the one table of those keys: which table each belongs in, the lines that supply it and what its absence costs. The approval bars come from the dial `dream.toml` has lit (`background/trust.py`). Three callers read the table: this script's notes, `setup_state.py`'s grade, and the cockpit.

```sh
machine/install/engine_config.py missing            # the absent keys, as JSON
machine/install/engine_config.py notes              # what install.sh prints
machine/install/engine_config.py apply sandboxed --restart
```

On the cockpit, the setup card lists each absent key with a tick box, and **Add ticked** runs `apply` for exactly the ticked ones, from the cockpit's own socket only. An apply:

- copies the config to `config.toml.bak-<timestamp>` first;
- replaces a setting the table already has, adds the rest after its table's last setting, or appends the table whole, with a comment naming the date and the cost it fixes; every other line and comment is kept;
- re-parses the result and refuses to write a file in which a ticked key is still missing, and refuses a key that is unknown or already set;
- with `--restart`, queues `systemctl --user try-restart pronis-gateway.service`, since the engine reads its config once. A stopped gateway stays stopped.

`test_engine_config.py` runs it against the shapes old boxes carry: one written before the sandboxed bar, one whose `[security]` exists only through a subtable, and one pointed at the engine's default host.

## The interfaces, and what starts them

Three ways in. Two of them start with the target; one cannot start here at all.

| Interface | Where | Started by |
| --- | --- | --- |
| cockpit page | `http://127.0.0.1:18704/` | `pronis-cockpit.service`, part of `pronis.target` |
| avatar page | `http://127.0.0.1:18704/avatar/index.html` | the same server (`cockpit/avatar` is a symlink to `../avatar`) |
| `jarvis` CLI | `EvolveJarvis/.venv/bin/jarvis` | nothing — run by hand |
| native always-on window | `surface/window/window.py` | nothing — run by hand; X11 or Hyprland |

`pronis-cockpit.service` is stdlib `http.server` (`machine/boot/cockpit_server.py`) over `surface/cockpit/` — the page has no build step and no dependency, so a directory and a port is the whole requirement. `18704` continues the Pronis range and is deliberately not a port OpenJarvis's engine registry probes (`RULES.md`); the surface README's older `python3 -m http.server 8080` instruction would put the page on `mlx`'s probe port, which is the exact mistake that once routed inference around `context`.

**The page needs the token once.** A browser cannot set a header on a WebSocket, so the cockpit sends the shared token as the socket's first frame and reads it from `localStorage`. To seed it, open the page once through a user-only file, so the token never sits on a command line (every local process can read one, and crash reports copy it):

```sh
f="$XDG_RUNTIME_DIR/pronis-cockpit-seed.html"
(umask 077; printf '<script>location.replace("http://127.0.0.1:18704/?token=%s")</script>' "$(cat ~/.config/pronis/tokens/cockpit)" > "$f")
xdg-open "$f"
```

`app.js` stores it and strips `token=` from the URL, so a reload and a bookmark carry no secret. Without it the socket closes 1008 and the page shows `unauthorized — bad or missing token`. `?gw=` overrides the gateway (`ws://127.0.0.1:18700`) and `?doctor=` the doctor report.

The doctor report is the one thing this static root cannot serve: `machine/doctor/last.json` lives in the composition root, outside the served directory, and reaching it would mean a symlink from the sidecar back into pronis — the path coupling `RULES.md` keeps sidecars free of. So `doctor/last.json` 404s and the impaired strip shows only what arrives over the socket. `doctor` on the command line is the full board.

**The `jarvis` CLI needs the token exported**, and nothing exports it for you: `pronis-gateway.service` sets `LLAMACPP_API_KEY` for itself only. From a plain shell `jarvis ask` reports `Default engine 'llamacpp' is unavailable; using 'vllm'` and then `No model available on engine.` The working form is

```sh
env LLAMACPP_API_KEY="$(cat ~/.config/pronis/token)" EvolveJarvis/.venv/bin/jarvis ask "…"
```

**The native window places itself two different ways.** `window/window.py` is GTK3 + WebKit2 either way. On X11 it takes always-on-top from `_NET_WM_STATE_ABOVE` and the corner from `gtk_window_move`. On Hyprland — so on Omarchy — neither exists, and `window/hypr.py` asks the compositor for the equivalent over `hyprctl`: float, pin, and a move dispatch onto the top-right of the monitor's work area. It detects the session itself (`HYPRLAND_INSTANCE_SIGNATURE`); there is no flag to set.

On any _other_ Wayland compositor the window still opens and works — it just lands wherever that compositor puts it, since a Wayland client cannot position itself. `gtk-layer-shell` is the portable answer there and is a package to install (`extra/gtk-layer-shell`), which the hyprctl route is not — it needs nothing an Omarchy install does not already have. The cockpit and avatar pages in a browser remain a complete surface in that case.

## The surface, deliberately

One command, one secret file, one status page. `--dry-run` and `--help` are the only flags; everything else is an environment override a normal install never touches.

## What is tested, and how

`test_install.py` drives the script against a fake `$HOME` and fake checkouts, with `uv` and `systemctl` stubbed on `PATH` — the two commands that would otherwise reach the network or the owner's live session bus. Everything else is real: the token mint, `machine/boot/install.sh`, the engine config, `doctor`.

- the dry run prints every action and leaves the fake home **empty**
- a real run mints `0600`, installs all twelve units, writes the engine config, and never echoes the secret it just minted
- a second run says `unchanged` for the token and the config, and the token bytes are identical
- an existing engine config is not overwritten
- a checkout with no `pyproject.toml` stops the sync instead of resolving fresh
- exactly one `uv sync` carries `--extra server`, and it is EvolveJarvis's
- each repo's sync names `--extra dev` exactly when its `pyproject.toml` keeps pytest in that extra

The fixtures scrub `XDG_DATA_HOME`, `OPENJARVIS_HOME` and `XDG_CONFIG_HOME` along with `HOME`. Without that the suite inherits the real box's XDG vars and writes its fake engine config, and symlinks its fake units, into the owner's actual home — which happened once before the scrub was added.

`test_model_backend.py` covers the seventh step with `curl` and `tar` stubbed: both destination paths come from the unit rather than the test, a dry run downloads nothing, a run over an already-installed backend changes nothing, and a model shorter than the length the server stated fails loudly.

A real run against the **owner's** `$HOME` cannot happen from a task sandbox (writes are confined to this repo), so the fake-home run below is the real-run transcript: same script, same steps, only `uv` and `systemctl` faked.

## Transcript — dry run, this box, 2026-09-08

```
install: DRY RUN — nothing below is executed
install: checkouts in ~/Documents/GitHub/pronis, python 3.12, config in ~/.config/pronis, trust dial: assistant

== 1/6  tools
   git      git version 2.55.0
   python3  Python 3.14.7
   uv       uv 0.11.32 (x86_64-unknown-linux-gnu) at ~/.local/share/../bin/uv

== 2/6  repositories
   EvolveJarvis has no remote (Syncthing checkout) — left as is
   … (the five sidecars, same line)

== 3/6  dependencies (uv sync --locked, python 3.12)
   --locked: the committed uv.lock decides every version, never the resolver
   would: cd …/pronis/engine && …/uv sync --locked --python 3.12 --extra server --extra dev
   would: cd …/pronis/context   && …/uv sync --locked --python 3.12 --extra dev
   … (one per remaining sidecar, each with --extra dev but voice)

== 4/6  shared local token
   one secret file, mode 0600, minted once and never rotated by a re-run
   ~/.config/pronis/token exists and is non-empty — unchanged
   every sidecar reads this path by default (PRONIS_TOKEN_FILE overrides it);
   the gateway unit exports it as LLAMACPP_API_KEY so the engine can pass it on

== 5/6  systemd --user units + engine config
   would: sh ~/Documents/GitHub/pronis/machine/boot/install.sh
   engine config: ~/.local/share/openjarvis/config.toml
   ~/.local/share/openjarvis/config.toml already points the engine at http://127.0.0.1:18701 — unchanged
   ~/.local/share/openjarvis/config.toml already has a [plugins] section — unchanged
   ~/.local/share/openjarvis/config.toml already has a [channel] section — unchanged
   ~/.local/share/openjarvis/config.toml already has a [security.approval_policy] section — unchanged

== 6/6  doctor
   would: ~/Documents/GitHub/pronis/machine/doctor/doctor

install: dry run complete — nothing was written
```

Three facts that transcript records: the checkouts are Syncthing copies with no remote; that run's shell exported `XDG_DATA_HOME`, so step 5 resolved the `~/.local/share/openjarvis` branch; and every section is already in place, so a re-run writes nothing.

The owner's own login shell does **not** export `XDG_DATA_HOME` (checked 2026-09-08), and the engine there resolves `~/.openjarvis/config.toml` — the only file that exists on this box. Two environments, two branches of the same rule: never read a resolved path out of someone else's transcript.

## Transcript — real run, fake box, 2026-09-08 (`rc=0`)

```
== 4/6  shared local token
   + mkdir -p /tmp/…/home/.config/pronis
   + umask 077 && python3 -c '…' > /tmp/…/home/.config/pronis/token
   + chmod 600 /tmp/…/home/.config/pronis/token

== 5/6  systemd --user units + engine config
   + sh …/machine/boot/install.sh
installed 12 units into /tmp/…/home/.config/systemd/user
   engine config: /tmp/…/home/.openjarvis/config.toml
   + cat > /tmp/…/home/.openjarvis/config.toml <<'TOML'
[engine.llamacpp]
host = "http://127.0.0.1:18701"
TOML

== 6/6  doctor
cockpit :18704      up       — GET http://127.0.0.1:18704/ -> 200 <!doctype html> …
…
shared local token  up       — /tmp/…/home/.config/pronis/token: 64 bytes, mode 0600
…
first red line: vault  absent — /tmp/…/home/Documents/vault: no such path
   (doctor found red lines — expected until the target is started)

install: done
  start:   systemctl --user enable --now pronis.target
  status:  …/machine/doctor/doctor

  no model backend on this box yet — pronis-llama-server will skip.
  size first:  …/machine/install/model-backend.sh --dry-run
  then:        …/machine/install/model-backend.sh
```

That fake box has no `XDG_DATA_HOME`, so the same installer wrote `~/.openjarvis/config.toml` — the other branch of step 5, in the same run shape.

Second run, same box (`rc=0`):

```
   /tmp/…/home/.config/pronis/token exists and is non-empty — unchanged
   /tmp/…/home/.openjarvis/config.toml already points the engine at http://127.0.0.1:18701 — unchanged
   /tmp/…/home/.openjarvis/config.toml already has a [plugins] section — unchanged
```

## When it comes up wrong

Four failures worth recognising by their exact text.

| What you see | What it is |
| --- | --- |
| `Server dependencies not installed.` in `pronis-gateway.service`, crash-looping | EvolveJarvis was synced without `--extra server`. Re-run step 3, or `uv sync --locked --extra server` in `EvolveJarvis/`. |
| `Requested engine 'llamacpp' is unavailable` | The `[engine.llamacpp] host` went into a config file OpenJarvis does not read. Ask it which one it reads: `EvolveJarvis/.venv/bin/python -c 'from openjarvis.core.paths import get_config_path; print(get_config_path())'`. |
| `research impaired — No module named 'openjarvis'` from `doctor` | The doctor ran under a python without the engine venv. It re-execs itself under `EvolveJarvis/.venv/bin/python` when it can find one — this means it could not. |
| `No model available on engine.` from `jarvis ask`, preceded by `Default engine 'llamacpp' is unavailable; using 'vllm'` | `LLAMACPP_API_KEY` is not exported in your shell. See the interfaces section above. |

A part that is silently missing rather than failing is usually a `ConditionPathExists`: a unit whose condition is unmet is _skipped_, and `systemctl --user status` reports it as inactive with no error. `pronis-llama-server` with no model backend and `pronis-cockpit` with no token file both do that. `pronis_cli.py status` and `doctor` name them; the journal does not.

## Which kinds of work a model may take — `capabilities.py`

context reads the owner's `~/.config/pronis/capabilities.json` on every request to decide which kinds of work (`code`, `research`, `reasoning`, `human`, `memory`) a model may take. `capabilities.py` is the only writer of that file, and the cockpit's Local model panel goes through it.

```sh
machine/install/capabilities.py list [MODEL ...]       # kinds and the rule that decided them
machine/install/capabilities.py set MODEL [KIND ...]   # no kinds clears the model for nothing
machine/install/capabilities.py reset MODEL            # the table or the size rule applies again
```

An unknown kind is refused (exit 2) and a file that does not parse is refused (exit 1); in both the file is left as it was. A write goes to a temp file in the same folder and is renamed into place. `test_capabilities.py` runs it against a file in `tmp_path`. See [Clear a new model for coding](../../docs/how-to/clear-a-new-model.md).
