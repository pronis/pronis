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

Superseded on 2026-12-02 by the M chunks below and `machine/sync/README.md` ("Moving to GitHub"): the move is started by a person through `install.sh`, backs up first and carries unpushed commits. The original design: a box carries the old history and a `forgejo` remote. At the cutover, `git_sync` on each box:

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
- Decided 2026-12-02: the Forgejo repos turn read-only (archived) at the switch, so nothing lands there that GitHub never gets; they still serve pulls until Forgejo stops at 19:00 that day, once a collaborator's box has moved. The paid Desktop senses addon (`hai-senses/addons/sources` and its three adapters), which the public hai-senses leaves out, moves to its own private repo first, or a moved box would lose it.

### Move chunks, 2026-12-02

- **M1, git_sync's move keeps everything.** `machine/sync/git_sync.py`, its test. Before changing a repo: `git bundle create --all` into `~/.local/state/hai/before-github/`, with the uncommitted and untracked files as a snapshot commit (a throwaway index, the worktree untouched) and the old HEAD under `refs/hai/before-github/`. Commits not on the box's last-fetched `forgejo/<branch>` are cherry-picked onto the GitHub branch; on a conflict the move stays done, they stay on branch `before-github/<branch>` and a notice says so. Other local branches are left as they are. A checkout at an addon pin (detached) only has its remote renamed. The move no longer fetches from Forgejo and runs when Forgejo is down; whether it is due is read once per pass from the GitHub copy of `remotes.toml`. Done: tests for each case on throwaway repos, the suite green.
- **M2, install.sh moves the box.** Step 2 runs `git_sync.py --move` before its clone loop. Done: an install test.
- **M3, Desktop senses gets its own private repo.** New repo `hai-senses-sources` (Forgejo `hai/`, GitHub `pronis/`, private), holding the addon folder and its three adapters and tests; the catalogue row names it with a pin; hai-senses drops them; a box that has the addon on gets the new checkout and its unit links repointed by `addons.py` before hai-senses moves. Done: hai-senses and addons suites green, the three units running from the new checkout on this box.
- **M4, rehearsal on real data.** Throwaway copies: bare mirrors of the Forgejo repos as `forgejo`, the rebuilt copies in `~/.cache/hai/publish` as GitHub, a box made of clones with a dirty file, an unpushed commit, a second branch and an addon at its pin. Run the move; check every byte is in the bundle or carried over, and the moved trees' gates pass.
- **M5, switch (owner's go, given 2026-12-02).** Chunk 3 and `cutover = true` in one commit; rebuild and force-push every repo (ruleset off, then back on); archive the Forgejo repos; move this box with install.sh and check its units; the owner sends a collaborator, a friend and Collab1 the update line (text he approves).
- **M6, 19:00.** Once a collaborator's box has moved: bundle Forgejo, stop `forgejo.service`, remove the `forgejo-backup` job, keep the newest dump and delete the other six.

- **U, updates are offered, not applied (owner, 2026-12-02).** The daily pass stops pulling by itself: it fetches, and when a repository has new commits the cockpit offers the update the way it offers an app update, with a preview of what changes (the commits and the files, per repository), and installs it on a press. Pushing the box's own commits stays automatic. The git-sync row in the Background panel gets a tick box, "Install updates by themselves", off by default, that brings back today's automatic pull. To plan after M6; until then a moved box syncs daily as before.

How the owner learns a box has moved: its person says so (`git remote -v` shows GitHub), and a moved box's git_sync notice names each repo it moved.

- Earlier open question, now answered above: how the owner learns that each box has moved (a friend's, collab2's, the other laptop); how a local commit maps onto the rewritten history (filter-repo's `commit-map` from the last rebuild, cherry-picked onto the mapped parent, the rules run over it so nothing private lands on GitHub); and whether Forgejo refuses pushes after the cutover so a box not yet moved cannot add commits there that GitHub never gets.

## Open

- Writing to the shared memoryfield from a friend's box needs write access to `pronis/memoryfield`; org members have read only. The owner's call.
- Tuwunel's sign-in through Forgejo (D.73) was taken off the critical path by D.75; chunk 7 checks the live Matrix server does not still use it before Forgejo stops.
- `docs/plans/2026-12-01-signed-public-commits.md` assumes the rewrite at every publish; after the cutover commits are made directly on the public history and can be signed as usual.

## Progress

- 2026-12-01: chunk 1 (hai-os 2a1d782, fix 0978f33), chunk 6 (d08d18d), chunk 5 (hai-os 4adf629, hai-surface f07d04f, hai-research 535a790, hai-prospects 1f2fcea, hai-senses 8bff3ba, pins 37ae478) committed. This box's `~/.config/hai/vaults.toml` has `private` and `denied`; `~/.config/hai/home-door` holds the door. Chunk 2 (hai-os 6c0b61e, hai-context 82e13ac) and chunk 4 (cc26cc9) committed. Left for the cutover commit: chunk 3 and chunk 7. The last collaborator is in the org (owner, 2026-12-01); the owner hands the cutover to a session when he says go. Before chunk 7: the owner's other box needs `private` in its `vaults.toml` (its dream, observe and doctor defaults point at `~/Documents/vault` otherwise; denial is covered by the Obsidian registry); Matrix sign-in (D.73/D.75) checked against Forgejo; the box-local Forgejo backup job in `jobs.local.toml` removed with Forgejo.
- 2026-12-01 evening, checked before the go: on this box the live `hai-tuwunel.service` runs `~/.config/hai/tuwunel/tuwunel.toml`, which has no `identity_provider` section and the unit sets no environment, so its Matrix sign-in does not use Forgejo (Forgejo sign-in exists only in `hai-texting/docs/compose.yaml` and the SSO probe, kept as evidence). The backup job is `forgejo-backup` in `background/jobs.local.toml`; it is removed with `python -m hai_surface.jobs remove forgejo-backup`, the user unit `forgejo.service` is stopped and disabled, and `~/.local/state/forgejo-backups` (seven dumps, 2.8 GB) keeps the newest dump as the archive, the other six deleted at the cutover (owner approved, 2026-12-01). The other box was not reachable over SSH (port 22 timed out), so its Tuwunel config and `vaults.toml` are checked from a session on that box.
- 2026-12-02 morning: M1 and M2 (1be384f), M3 (hai-senses 8dea00e, hai-os 3bde84e; new repo `hai-senses-sources` at d52d27c on Forgejo `hai/` and GitHub `pronis/senses-sources`, both private; this box's three units relinked to it, still running). Found and fixed before the rehearsal: the engine's `evolve` is `main` on GitHub, so the move would have failed for EvolveJarvis (9e94db7); the pre-push leak check was never installed as a hook (31f0141, now linked by install.sh and checking only pushes to GitHub). a friend's Forgejo commits merged into hai-os (95ac23f) and hai-context (b36e3c8), everything pushed to Forgejo. Before the switch the owner's other box needs `~/.config/hai/publish` (else its pushes go to GitHub unchecked) and its git identity set to the GitHub noreply address.
- 2026-12-02, M5: the M4 rehearsal passed (every repo moved, a carried commit, a dirty file, an untracked file and a second branch kept, the engine on `main`, every bundle verified). Forgejo's `hai` repos archived at 10:36 with no open pull request or issue. The cutover commit (0fa52b8, chunk 3 with `cutover = true`) and a steadier git-sync lock test (96d8f42); hai-surface's Forgejo links removed (603a751) and a racy desktop-open test fixed (1e1056d); hai-os suite 2219 passed, hai-surface gate green. Every repo rebuilt with no leftover match and force-pushed with a lease (rulesets off for the push, back on after); this box moved with `git_sync.py --move`, every checkout level with GitHub and the leak check linked as each checkout's pre-push hook. On the box that publishes, the move reports its own already-published local commits as "could not be carried over cleanly", because the rebuild put them on GitHub already; the trees differ only by the scrubbed text. Left for M5: restart the units whose code changed, and the owner's message to the people whose boxes still have to move.
