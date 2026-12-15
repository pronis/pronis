# A box takes code updates when its person says so

Owner decision, 2026-12-07, after pronis/pronis#11 stopped boxes pushing code. A box no longer pulls code by itself either: the setup card says an update is waiting and what it holds, and **Run setup** takes it, so an update always comes with the setup it may need. Someone who would rather not press the button ticks "Update automatically" once.

Why: a person sees what changed before it lands, and an update can no longer arrive without the setup step that goes with it (on 2026-12-07 a box took a rename by the daily pull, was taken down before its setup ran, and came back with three units crash-looping).

## Behaviour

- **The sync (`machine/sync/git_sync.py`)** still fetches every repository and still pulls and pushes the memoryfield's pages. A code checkout that is behind and has no commits of its own is fast-forwarded only when `auto_update = true` in `~/.config/hai/sync.toml` (absent means false); otherwise its line reads `N update(s) waiting`. Heals and restarts of the code already on disk run every pass as before.
- **`install.sh`** first pulls its own checkout (under git_sync's lock) and, when that changed it, starts again on the new copy with the same arguments (sh reads a script as it runs; a pull that rewrites it mid-run would execute a mix). `HAI_INSTALL_UPDATED=1` stops the second run from pulling again; `--dry-run` only says it would. Step 2 already pulls every other checkout.
- **The setup card (`machine/install/setup_state.py`, hai-surface `cockpit/setup.js`)** has an `updates` step, short while any code checkout with no commits of its own is behind its fetched remote. Its detail names the count and the newest commit titles; the chip's hover lists each repository's titles. It is not blocking, so it draws the card amber. Run setup applies it. Under the chips, a tick "Update automatically from now on" writes `auto_update = true` (hai-surface `setup.auto_update`, cockpit only), and unticking writes false.
- **`pronis update`** runs `install.sh`, the same as the button.

## Chunks

1. **Sync** (`machine/sync/git_sync.py`, `test_git_sync.py`, `machine/sync/README.md`). Done-check: tests for a behind checkout left alone by default, fast-forwarded with the setting on, the memoryfield pulled either way.
2. **Installer and CLI** (`machine/install/install.sh`, `machine/boot/haictl.py`, their tests). Done-check: a box whose server holds a new `install.sh` pulls it and the run restarts on it once, with its arguments; `pronis update` runs `install.sh`.
3. **Setup step** (`machine/install/setup_state.py`, `test_setup_state.py`). Done-check: a behind clone is a short `updates` step naming the commit title; a clone with its own commits is not counted; the memoryfield is not counted.
4. **Card** (hai-surface: `cockpit/setup.js`, the `setup.auto_update` handler, its test, `docs/`'s setup page). Done-check: the card shows the updates chip with titles on a box with a waiting update; the tick writes the file; a headless screenshot of the card.
5. **Docs**: `docs/tutorials/first-box.md`, `docs/background.md` (the switch line), `CLAUDE.md` (Git), DECISIONS D.188.

pronis and hai-surface land together: the card reads the new step, and an old card simply shows it as another chip, so either half alone breaks nothing.
