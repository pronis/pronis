# Cutover from Forgejo to GitHub

Status: planned 2026-12-01, building; the cutover itself runs later, on the owner's go.

## Why

Until now the private repos lived on the owner's Forgejo and `machine/scripts/publish_public.py` rewrote their whole history into public copies on github.com/pronis at every publish (about 8 minutes per large repo). The owner decided on 2026-12-01 to live off the rewritten history instead: after the cutover the github.com/pronis repos are the only history, every box pulls from them, and nothing is rewritten again. Forgejo is then archived and switched off.

Owner decisions, 2026-12-01:

- The proprietary addons (texting, money, prospects, memoryfield) are private repos under the `pronis` org; every org member may read them. Who is a member is the owner's business.
- The code no longer assumes Forgejo anywhere. `forgejo-notify` is dropped.
- Boxes now run a production version: `git_sync` runs once a day, not every 15 minutes.
- install.sh guides a person through the GitHub login that private addons need.
- Forgejo is archived as one `git bundle` per repo, then stopped.
- The cutover waits until the owner says go (he adds the last collaborator to the org first).

## How a box moves over

A box carries the old history and a `forgejo` remote. At the cutover, `git_sync` on each box:

1. sees that `machine/sync/remotes.toml` (tracked) says `cutover = true`, and that the GitHub copy of hai-os says so too (so a box never moves onto a GitHub history that predates the cutover);
2. renames the `forgejo` remote to `origin` with the GitHub URL that file names for each repo;
3. moves the branch onto the new history with `git reset --keep origin/<branch>`, only when the box has no commit the old remote lacks; a box with unpushed commits, or with local changes `--keep` refuses, is left alone and raises a notice saying what to do.

The new history is the filter-repo output of the old one, so a box with nothing unpushed loses nothing by moving.

## Chunks

1. **Dormant switch in git_sync, daily timer.** Files: `machine/sync/git_sync.py`, `machine/sync/test_git_sync.py`, new `machine/sync/remotes.toml`, `machine/boot/units/hai-git-sync.{timer,service}`, `machine/sync/README.md`. The remote is `origin`, falling back to `forgejo` until a box has moved. The repo-to-URL map is the one `machine/install/companions.py` already holds (`PUBLIC_BASE`, `PUBLIC_NAMES`, `repo_name`): extended, never a second copy. Timer `OnCalendar=daily`, `Persistent=true`. Done: tests for move, unpushed-commit refusal, `--keep` refusal, GitHub copy without the flag, and the daily timer; the move never runs while `cutover = false`.
2. **Remote name everywhere else.** Files: `machine/install/install.sh`, `machine/install/companions.{py,sh}`, `machine/addons/addons.py`, `machine/boot/haictl.py`, `machine/install/setup_state.py`, their tests; `hai-context/src/hai_context/memory/memoryfield.py` (the login for memoryfield commits). Clone with `--origin origin` from GitHub; private repos (`UNPUBLISHED`) are cloned only with a working login, and install.sh walks the person through `gh auth login` (or a token in git's credential store) when a private addon is enabled and the clone is refused. Done: each module's suite green, a fresh-install test clones from a GitHub-shaped base.
3. **Forgejo-only features dropped.** `background/forgejo_notify.py`, its test, its `jobs.toml` entry, `machine/scripts/forgejo_add_collaborator.py`; the cockpit's Forgejo activity link (`hai-surface/cockpit/index.html`, `tailnet.js`, `src/hai_surface/tailnet.py`, tests). Done: no runtime reference to Forgejo left (`git grep -i forgejo` returns only history and docs explaining the move). Lands in the cutover commit, not before: until then Forgejo is live and the scratchpad PR watcher (spore-021) reads its token through `forgejo_add_collaborator.token()`; after it, collaborator PRs arrive on GitHub.
4. **Docs.** `WHERE.md`, `COLLABORATING.md`, `docs/tutorials/first-box.md`, `docs/how-to/share-hai-os-over-tailscale.md`, `docs/surface.md`, `docs/notifications.md`, install and sync READMEs, `CLAUDE.md` (the "git_sync pushes every commit within minutes" line), and a `DECISIONS.md` entry. Done: each page describes GitHub and the daily sync.
5. **The rewritten trees still run.** Gates of hai-os and hai-surface run on the rewritten copies in `~/.cache/hai/publish`; any code that read a value the rules replaced reads it from `~/.config/hai` instead. Done: both gates green on the copies.
6. **Pushes are checked instead of rewritten.** `publish_public.py` gains a pre-push check: the rules run over the outgoing commits and a hit refuses the push. install.sh installs it as the `pre-push` hook on a box that has `~/.config/hai/publish`. Done: a test where a commit containing a rule's value is refused.
7. **Cutover (owner's go).** Commit `cutover = true`, rebuild every repo in `repos.toml` once more, force-push each with `--force-with-lease` (rulesets disabled, then restored), move this box's checkouts, bundle Forgejo (`git bundle create --all`, `git bundle verify`), stop `forgejo.service`, keep its data folder for a few weeks. Before the first direct push, this box's git identity becomes the GitHub noreply address the mailmap maps to (the pre-push check refuses the private address). Done: every box's next daily tick lands on GitHub; checked on this box and on one friend's box.

Chunks 1–4 and 6 change code that ships to every box through Forgejo before the cutover, so each must be a no-op until `cutover = true`.

## Owner's requirements for the move, 2026-12-01 evening (to plan properly on 2026-12-02)

- The move of a box is a script that `install.sh` runs (and `git_sync` on its tick), replacing "a box with unpushed commits is left alone": it moves the box over and carries its local branches and unpushed commits onto the new history, rather than refusing.
- Before it changes anything, it backs the box up: every repo's refs, local branches and stashes (`git bundle create --all`) and its uncommitted changes, kept on the box where the person can find them and restore by hand.
- Forgejo stays on until every box has taken that update and moved to GitHub; only then is it bundled and stopped.
- To decide tomorrow: how the owner learns that each box has moved (a friend's, collab2's, the other laptop); how a local commit maps onto the rewritten history (filter-repo's `commit-map` from the last rebuild, cherry-picked onto the mapped parent, the rules run over it so nothing private lands on GitHub); and whether Forgejo refuses pushes after the cutover so a box not yet moved cannot add commits there that GitHub never gets.

## Open

- Writing to the shared memoryfield from a friend's box needs write access to `pronis/memoryfield`; org members have read only. The owner's call.
- Tuwunel's sign-in through Forgejo (D.73) was taken off the critical path by D.75; chunk 7 checks the live Matrix server does not still use it before Forgejo stops.
- `docs/plans/2026-12-01-signed-public-commits.md` assumes the rewrite at every publish; after the cutover commits are made directly on the public history and can be signed as usual.

## Progress

- 2026-12-01: chunk 1 (hai-os 2a1d782, fix 0978f33), chunk 6 (d08d18d), chunk 5 (hai-os 4adf629, hai-surface f07d04f, hai-research 535a790, hai-prospects 1f2fcea, hai-senses 8bff3ba, pins 37ae478) committed. This box's `~/.config/hai/vaults.toml` has `private` and `denied`; `~/.config/hai/home-door` holds the door. Chunk 2 (hai-os 6c0b61e, hai-context 82e13ac) and chunk 4 (cc26cc9) committed. Left for the cutover commit: chunk 3 and chunk 7. The last collaborator is in the org (owner, 2026-12-01); the owner hands the cutover to a session when he says go. Before chunk 7: the owner's other box needs `private` in its `vaults.toml` (its dream, observe and doctor defaults point at `~/Documents/vault` otherwise; denial is covered by the Obsidian registry); Matrix sign-in (D.73/D.75) checked against Forgejo; the box-local Forgejo backup job in `jobs.local.toml` removed with Forgejo.
- 2026-12-01 evening, checked before the go: on this box the live `hai-tuwunel.service` runs `~/.config/hai/tuwunel/tuwunel.toml`, which has no `identity_provider` section and the unit sets no environment, so its Matrix sign-in does not use Forgejo (Forgejo sign-in exists only in `hai-texting/docs/compose.yaml` and the SSO probe, kept as evidence). The backup job is `forgejo-backup` in `background/jobs.local.toml`; it is removed with `python -m hai_surface.jobs remove forgejo-backup`, the user unit `forgejo.service` is stopped and disabled, and `~/.local/state/forgejo-backups` (seven dumps, 2.8 GB) keeps the newest dump as the archive, the other six deleted at the cutover (owner approved, 2026-12-01). The other box was not reachable over SSH (port 22 timed out), so its Tuwunel config and `vaults.toml` are checked from a session on that box.
