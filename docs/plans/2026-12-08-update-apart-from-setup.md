# Updating the code is apart from running setup

Owner decision, 2026-12-08, revising D.188: "install.sh running is a separate thing from updating the code". Under D.188 the setup card's only way to take a waiting update was **Run setup**, the whole of `install.sh`, which checks every step and ends on a silent restart that takes minutes; a merged pull request should not cost a full install.

## Behaviour

- **Update** (a button on the card's `updates` row, and `pronis update`) runs `git_sync.py --update` in a cockpit terminal tab (launcher key `update` in hai-surface `terminals.toml`): it fast-forwards every code checkout that is behind and has nothing of its own, as the nightly pass does with "Update automatically" ticked, then runs `restart_stale` (builds such as `npm ci`, config re-renders, and restarts of only the units whose code changed). It ends on a printed `pronis update: done` line. It never runs `install.sh`.
- **Run setup** runs `install.sh` and nothing else: it clones a missing repository on a fresh box, but no longer pulls a checkout that already exists (the self-pull at its top and step 2's fast-forward go). A behind checkout is named with "Update takes it".
- **Setup changed.** When the code on disk changed setup since `install.sh` last finished (a commit in the root touching `machine/install/` since the root HEAD that `install.sh` stamps at its end in `~/.local/state/hai/setup-head`), the card shows a blocking `setup` step: "this update changed setup: Run setup". No stamp (a box set up before this change) counts as up to date.
- **Restarts around a setup change.** An Update or nightly pass that brings a setup change into the root pulls it but leaves the restarts to Run setup (install.sh's last step restarts them), and says so: services restarted onto code whose setup has not run are what crash-looped on 2026-12-07.
- The card tracks the Update tab the way it tracks the install tab (running note, button off, done re-checks, a tab closed before its end named in amber).

## Chunks

1. **Sync** (`machine/sync/git_sync.py`: `--update`, `setup_changed()`, restarts held after a setup change; `test_git_sync.py`). Done-check: `--update` fast-forwards a behind checkout with auto_update off; a pulled root commit under `machine/install/` holds the restarts and says so.
2. **Installer and CLI** (`install.sh`: drop the self-pull and step 2's fast-forward, keep clones, stamp `setup-head` at the end; `haictl.py`: `pronis update` runs `git_sync.py --update`; `test_install.py`, `test_haictl.py`). Done-check: install on a behind checkout leaves it behind and names it; the stamp is written; `pronis update` execs git_sync.
3. **Setup step** (`setup_state.py`: `updates` detail says Update; new `setup` step from the stamp; `test_setup_state.py`). Done-check: a stamp behind a `machine/install/` commit is a blocking short step; no stamp is ok.
4. **Card** (hai-surface `cockpit/setup.js`, `terminals.toml` `[terminals.update]`, `cockpit/selftest.py`). Done-check: the updates row has an Update button that starts the `update` tab; the running and cut states work for it; full cockpit check green; screenshot looked at.
5. **Docs**: `docs/tutorials/first-box.md`, `docs/notifications.md` (setup card), `machine/sync/README.md`, `CLAUDE.md` (Git line), DECISIONS D.190 superseding D.188's "Run setup takes them".

pronis and hai-surface land together: the card's Update button starts a launcher the surface half adds and a command the pronis half adds.
