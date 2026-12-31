# machine/sync — keeping the two boxes level

Syncthing used to carry the `.git` directories between the boxes. That is what made a ref arrive before its objects, what let an index be swapped out from under a running command, and what put `.sync-conflict` files inside `.git`. Git is the right transport for git. This directory is what replaces it, and Syncthing keeps only the per-box state that has no history.

## What runs

`git_sync.py` walks the composition root and every sidecar checkout inside it, and on the branch each one already has checked out:

1. fetches from the box's remote, `origin`;
2. fast-forwards the memoryfield to the remote, unless a git operation is in progress or an incoming commit touches a file with an uncommitted edit here. A code checkout is fast-forwarded only on a box whose person ticked "Update automatically" on the setup card (`auto_update = true` in `~/.config/pronis/sync.toml`, absent means off); otherwise its line reads "N update(s) waiting for Update", the setup card lists the waiting commit titles, and its **Update** button (`git_sync.py --update`, or `pronis update` in a terminal) pulls them and restarts what changed, without running `install.sh` (D.192);
3. never pushes a code repository: code reaches `main` through a pull request, or a `fix:` commit its person pushes (`CONTRIBUTING.md`); one other job, texting's `bridges-update`, pushes the bridge pins it has checked (DECISIONS D.185). A checkout with commits of its own is left as it is, with a notice to open a pull request with them, and the incoming commits wait; once the server holds everything those commits changed (the pull request was merged, under other hashes), the branch moves onto the server's with `git reset --keep`;
4. for the memoryfield alone, which carries the pages agents write to every box: merges the remote in when both sides committed, but only when `git merge-tree` shows the merge applies cleanly, and pushes commits that exist here and not there. Only `pages/` leaves a box by itself. The rules, hooks, skills and plugins beside it run on every box, so a change to them goes through a pull request, like code: while one waits here, the sync pushes the pages alone, in a commit of its own on the server's tip, and says to open the pull request. Once the server holds the rest, the checkout moves onto the server's branch. `memory_write` in context holds its own push back while such a change waits, so the page goes up with the next pass instead.

Before that, it clones each repository in `CLONED` that has no directory beside the composition root yet, from the same server as pronis. Today that is `memoryfield` (GitHub's `pronis/memoryfield`; another git server is asked for the same name): the shared learned pages (DECISIONS D.52) and the owner's Claude Code skills as a plugin marketplace (D.56). A box set up before the repository existed gains it on the next tick rather than by hand. It clones only into a path that does not exist, and a server without the repository is a quiet report line rather than a notice. `RUNS`, `EXTRAS` and `ENVIRONMENTS` name each checkout by its plain folder (`engine`, `context`, `surface`, `voice`, ...), a link resolving to the same repository. `repos()` lists a checkout once even when a symlink names it a second time. A unit file with an `Alias=` line in `[Install]` is also linked under that name, by `boot/install.sh` and by the sync when it enables a new unit.

After those, it keeps your own repositories level too, when you ask for it ([Your own repositories](#your-own-repositories)).

It never resolves a conflict, rebases, stashes, or forces a push, and it resets only in the case of step 3, where the server already holds every local change. A conflict is the only case that needs a person: an incoming commit that touches a file edited here, or a divergence whose merge would not apply cleanly. A tracked file that `.gitignore` names is build output committed by mistake (a build rewrites it), so its edit is not a conflict: HEAD's copy goes back and the pull goes through. The repository is left exactly as it was and a critical notice goes out at once. A clean merge of a divergence sends one low-urgency notice, so you know your boxes had diverged. Conditions that usually clear by themselves (the server asleep, a rejected push, a failed fetch, an index another process holds) are notified only if they last more than an hour, then every few hours while they persist (DECISIONS D.86).

The root goes first, and the sidecars run against its code. When the root is still behind its remote after its own step (an edit of yours in the way, a diverged history, a local commit held back for a pull request), the pass says `<root>: cannot take its waiting commits (<why>); the sidecars are not pulled this pass, so none runs ahead of it` and leaves the other checkouts alone, except the memoryfield, whose pages are a separate sync. A root with nothing to pull, one whose edits do not touch what comes in, or one waiting for Update changes nothing here. The line is not a second notice: the root's own conflict or held-back notice already says it.

The merge is a merge commit rather than a rebase, so local commits keep the hashes that commit messages and notes may already cite.

Two details worth knowing before changing it. It only ever touches the current branch, because a checkout can sit on a feature branch or at an addon pin, and a sync that assumed `main` would fight that. And it probes the server once before the loop and exits when nothing answers: the server can be unreachable (a laptop offline), and without the probe nine fetches each wait out their own timeout while the next tick queues up behind them.

### Folder names and GitHub

Every box syncs with `origin`, the GitHub copy of each repository. The URL comes from `companions.py` (`PUBLIC_BASE`, `public_name`), the one map of local directory names to GitHub names; the private addons live under the same organisation. A checkout with no `origin` (a box cloned from the discontinued Forgejo server, whose `forgejo` remote nothing reads any more) is skipped as "no sync remote".

`machine/sync/remotes.toml` is read by nothing in this checkout. It stays, shipped as `cutover = true`, for boxes running older code that never moved off Forgejo: they read it from the GitHub copy of `main` to learn the move is due.

Every checkout has its GitHub folder name (`machine/install/rename_folders.py`, D.180): the composition becomes `pronis`, each sidecar its plain name (`surface`, `context`, ...), `EvolveJarvis` becomes `engine`. Only `install.sh` renames, in the run the setup card starts, and the card's "folder names" step names the folders first; the daily pass never renames a folder, so the person sees the change before it happens. The old name stays as a link to the new folder, so venvs, unit links, `~/.claude` links and open shells keep working through it, and the restarts that follow still find each checkout by its old path. Claude Code keys a project by its real path, so the step also links the old project memory under the new path's name and copies the project's entry in `~/.claude.json`. It is idempotent.

### Companions heal

After the restart check, each tick looks at the companion apps the box ticked (`companions.py read`). A ticked app that is missing, or any installed one older than its pin, is installed or updated with `companions.sh --update --only ID`. The tick only decides: it starts a detached `systemd-run --user` unit (`pronis-companions-heal`) that does the downloads, so a pass is never held for minutes. The worker holds `companions.lock`; a tick that finds the lock held (the Marketplace's run, a run by hand, an earlier worker) does nothing and looks again next tick, and the Marketplace's own run waits, never fails, behind a worker. An app that needs sudo (its row has a `command`) is never attempted.

A failing app is tried at most once an hour, kept in `~/.local/state/pronis/companions-heal.json` (per box, written atomically; a corrupt file stops the heal and the sync line says so). The sync line reports each outcome once: `companions: installed obsidian` (or `updated`), or `companions: obsidian install failed, <reason>; next try in an hour`. An addon whose clone or install step failed is retried every tick by `addon_sync`, but an install hook needs the environment `install.sh` gives it, so a failed hook is retried by the next install run and named in its summary rather than by the tick. Only on a box running `pronis.target`.

A pass and `machine/install/install.sh` never fetch at the same time. Two fetches into one checkout fail with `cannot lock ref`, so both take `.git/git-sync.lock` (and the pre-rename `hai-git-sync.lock`, which a pass still running old code holds) in the composition root. A pass that finds the lock held skips its tick and catches up on the next one; an `--update` run, which a person started, waits for the lock instead. The installer waits up to five minutes for a running pass, then holds the lock for its repositories step only.

Every pass first points `~/.local/share/pronis/root` at the checkout it runs from. That link is the one path units and configs can name wherever the checkout sits. The unit's `ExecStartPre` makes the same link from the unit file's own resolved path, so the link also appears on a box whose `git_sync.py` is too old to make it or fails before reaching that step. `machine/boot/install.sh` makes it too. Each swaps the link in by rename, so it is never missing while a unit starts, and each moves a real directory found there aside (`root.stale.<pid>`) rather than failing on it. The unit's step leaves a link that is already right untouched, because the link's own time is what the heal below reads.

A box that pulled the link and the units naming it in one pass had those units restarted onto a missing path by the old code. Each pass therefore starts again every failed `pronis-*` unit that failed before the link was made, except a oneshot, which its timer runs. A unit that fails with the link in place stays failed for a person to read. The heal reads systemd's unix timestamps, which need systemd 251 or newer; on an older box, and on a box that only runs `git pull` with no timer, rerunning `machine/install/install.sh` makes the link and the units start on the next boot or `systemctl --user start pronis.target`.

### The engine's constitution

Each tick also recomposes the engine's personas (`machine/alignment/compose.py`, into `~/.openjarvis/personas/`) when `compose.py` or a file under `machine/alignment/proposals/` is newer than the owner persona's `SOUL.md`. Before this, only `install.sh` and a SOUL save in the cockpit composed them, so a pull that changed `SOUL.shared.md` never reached another box's prompts. The engine reads the persona files on each turn, so nothing restarts. A box that has never been composed is left to `install.sh`.

## Restarting what changed

A pull only changes files. A running service keeps executing the code it started with. So after the pulls, every tick restarts each running unit whose code changed after the unit started. A unit's settings file counts too: an `EnvironmentFile=` its tracked unit names (surface's `~/.config/pronis/surface.env`), edited after the unit started, restarts it on the next tick, since systemd reads that file only at start. The same happens when the server is asleep, because a local commit makes a unit just as stale as a pull does. `install.sh` runs the same step with `--restart-only`. A pass that finds root commits changing setup since `install.sh` last finished (`setup_changed`: anything under `machine/install/` or `machine/boot/install.sh` other than tests, notes and the tools the cockpit runs live (`setup_state.py`, `capabilities.py`), counted from the commit `install.sh` stamps in `~/.local/state/pronis/setup-head` at its end) restarts nothing. On a box that takes updates (ticked, or Update pressed) it starts `install.sh` by itself (`setup_run.py`), once per root commit, as an `install.sh` tab in the cockpit that the cockpit lists without switching to it, or, with the cockpit down, in the transient unit `pronis-setup` (`journalctl --user -u pronis-setup`); the Activity panel says when it started, with the titles of what the update brings (the root's commits since setup last finished), and when it is done (or did not finish) (`~/.local/state/pronis/setup-attempt`), so a run that failed is not retried every tick; the card's `setup` step says "setup is running by itself", then asks for Run setup if that run ended without finishing (D.193). Any other box says "this update changed setup (…): Run setup to finish it", shown on the card as a blocking `setup` step. Either way `install.sh`'s own `--restart-only` step does the restarts once setup has run, and like every pass it skips a unit with work in it (a model call, a Talk turn, a coding run): that unit waits for a later tick or the cockpit's restart button. Services restarted onto code whose setup had not run crash-looped on 2026-12-07 (D.192). A box with no stamp yet (set up before it existed) is never held. Talk's `git_sync` tool runs a whole pass with `--from-chat`, in a transient unit of its own (`systemd-run --user --wait`), and that pass leaves surface, pronis-gateway and context to the next tick: the chat that asked runs through them, and restarting the engine would cut off the reply that carries the report.

Two restart passes never run at once (a tick, the cockpit's restart button, `install.sh --restart-only`): each takes `~/.local/state/pronis/restart.lock`, and the second waits, then finds less to restart. Without it both ran `uv sync` into the engine's venv and the loser reported the gateway left on its old code.

The check is stateless. `systemctl` gives the time the unit last became active, and the reflog gives what was checked out at that moment (`HEAD@{@<time>}`). A diff from there to `HEAD`, limited to the paths the unit executes, answers the question. Those paths are listed in `RUNS` in `git_sync.py`, together with each unit's own file under `machine/boot/units/`. Changes to docs and tests never count. The window's own checks live in `window/` beside its code, so `pronis-window` lists its runtime files one by one rather than the folder.

Eleven things can hold a restart back. The ones about work in flight are listed per unit in `UNIT_HOLDERS` in `git_sync.py`, and every unit in `RUNS` must appear there, even with nothing, so a new unit needs a decision on what a restart of it would cut off:

- A unit that is not running stays stopped. It uses `try-restart`, never `start`.
- A changed `uv.lock` first runs `uv sync --locked --inexact` in that checkout. If the sync fails, the unit stays on its old code, which is still consistent, and a notice goes out.
- A console script a checkout's `pyproject.toml` declares but its venv lacks is put back first, running or not (`scripts_stale`: `uv sync --locked --inexact --reinstall-package`), and a unit of that checkout that gave up (`is-failed`) is started again. An exact sync of a renamed package deleted the old-name scripts the units exec (2026-12-06), and with the surface down the cockpit could not even say "run setup".
- A sidecar that copies the engine (`openjarvis = { path = "../engine" }`: texting, research, senses where its extra is installed) gets that copy reinstalled when the engine's `src/` tree differs from the one stamped in its venv (`engine_copies_stale`, `.pronis-engine-src`). uv keeps a path dependency whose version did not move, so without it the copy stayed on the engine the sidecar was first set up with until its own `uv.lock` changed. A unit running from that sidecar is restarted after; one a holder keeps busy defers the reinstall to the next tick.
- The engine's compiled Rust extension is rebuilt (`maturin develop --uv --release`) whenever `engine/.venv/.rust-build` (`.hai-rust-build` from before the rename is read until it exists) does not name the checked-out `rust/` tree, so a box catches up even when the Rust change arrived before this check existed. A failed build blocks the restart the same way.
- When a coding run (`omp` or `claude`) is live inside the unit's cgroup, the restart waits for a later tick, because restarting would kill that run.
- context also waits while a guest is chatting: a chat queued or running on `/v1/guests/queue` (the surface token), or a `guest_usage` row under 5 minutes old in the transcripts database (opened read-only). A stop would otherwise cancel a guest's answer in flight. When the queue cannot be read (context down), only the usage row counts.
- context also waits while any model call that is not a guest's is in flight on the same queue: the owner's (`owner_requests`), a scheduled job's (`background`) or one to the cloud (`cloud_in_flight`), so a chat, coding or research step is never answered with a 500.
- surface and context wait while a run in the run ledger is live: its newest row in a ledger under `~/.local/state/pronis` (`LEDGERS`, restated from surface's `runs.SOURCES`) says `running` and its pid still runs the argv the row recorded. A research run and a coding goal live in surface and call context between steps, so each holds both even while no model call is in flight (2026-11-14, a research run killed 14 minutes in); a bridge install holds surface, and a scheduled job, which runs in its own unit, holds context. A row without an argv predates the field and holds nothing.
- surface, pronis-gateway and context also wait while an `@jarvis` turn is waiting or running: a `new` or `running` row in surface's `hits.db` (`$XDG_STATE_HOME/pronis/jarvis/`, opened read-only) seen under 15 minutes ago. The turn runs in surface, streams from the engine and calls the model through context, so a restart of any of them cuts the answer off. The 15-minute bound stops a row left `running` by a crash from holding the units on old code.
- pronis-gateway waits while one of the engine's managed agents is mid-tick: a `running` row in `managed_agents`, in the store `[agent_manager] db_path` names in the engine's config (default `agents.db` in the engine home, opened read-only), updated under 10 minutes ago, the engine's own bound for a tick that died.
- surface, pronis-gateway and context also wait while a cockpit Talk turn is running: a `running` row in `~/.local/state/pronis/talk/turns.jsonl`, which surface writes for this check alone (the ledger already shows each turn off the engine's stream). The turn runs in surface, streams from the engine and calls context between tool runs; a restart of surface between two model calls left the reply nowhere (2026-11-14).
- surface also waits while a Morning page text is being written: one of the `.<part>.generating` files in `~/.local/state/pronis/brief/` is locked (`brief._generating`). A chat reading keeps nothing until it ends, so a restart half way through read every chat again on the next press.
- When a process in the unit has a playback stream that is not paused, the restart waits for a later tick. The avatar window (`pronis-window`) plays the music and the voice itself, so restarting it would cut them off mid-track.

A deferred restart is retried every tick (once a day by default; the cockpit's Jobs panel can pick a shorter period per box), and its line names every holder. A restart still held after an hour sends one notice (the `held` reason, under `GRACE_S`), repeated every 6 hours while it lasts and cleared once the unit restarts. A turn waiting for the owner's approval does not hold a restart: while the engine's approval store (`approvals.db` in its home) has a `pending` row not yet expired, neither a Talk turn nor a managed agent holds anything. The store does not say which turn waits, so one pending approval releases them all. The header's "Restart what changed" button runs `--restart-only --force`: the owner asked, so it restarts held units too, and its line in the `pronis-stack-refresh` journal names what it cut off.

A new unit, or a new path an existing unit runs, needs a line in `RUNS`.

## Installing it on a box

`machine/install/install.sh` does this for you on any box whose checkouts have an `origin`: step 5 enables the timer, and re-running the script is safe. By hand, from the checkout (here `~/Documents/GitHub/pronis`; any location works):

```sh
ln -sf ~/Documents/GitHub/pronis/machine/boot/units/pronis-git-sync.service \
       ~/.config/systemd/user/
ln -sf ~/Documents/GitHub/pronis/machine/boot/units/pronis-git-sync.timer \
       ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pronis-git-sync.timer
```

Once a day (`OnCalendar=daily`, `Persistent=true` so a box that was off catches up when it wakes, spread by up to 30 minutes), on a calendar schedule rather than the `OnUnitActiveSec=` the other timers here use — those are started with `pronis.target` at boot and so have something to anchor to, while this one is standalone and would end up with no next elapse at all.

The remote is `origin`, pointing at `github.com/pronis/<repo>`, and the box authenticates to GitHub: `gh auth login` then `gh auth setup-git`, or a fine-grained token (resource owner `pronis`, Contents: read, plus write on a box that pushes) stored with `git config --global credential.helper store`. The private addons (texting, money, prospects, memoryfield) are private repositories in the `pronis` organisation, readable by its members (the `contributors` team can also push to memoryfield, so a friend's pages reach every box), so cloning them needs that login; `install.sh` prints this guidance and carries on without the addon when GitHub refuses. The `github.com/pronis` repositories are the only history. A push from the owner's box first passes a leak check (`machine/scripts/publish_public.py --check-push`, run by the hook script `machine/scripts/pre-push-check.sh`), which `install.sh` links as every checkout's `pre-push` hook on a box that has `~/.config/pronis/publish` (a hook of the person's own is left in place and named); a push to another server is not checked. A refusal names each file and line that carries a value and the rules file and line it matches, never the value itself; the value is replaced, then every listed commit is rewritten, since the older copies would still be pushed. On every box the same hook is linked into the pronis checkout, where it also refuses a push onto `main` that carries a commit not titled `fix:`: anything else reaches `main` as a squash-merged pull request (`CONTRIBUTING.md`).

The box needs to authenticate to GitHub without a person present, which means answering the password prompt once, by hand, while someone is there to answer it. Nothing has to be cloned — the checkouts already exist, and a fetch in one of them prompts just as well:

```sh
git config --global credential.helper store
cd ~/.local/share/pronis/root
git fetch origin
chmod 600 ~/.git-credentials
```

Give your username and a fine-grained access token (GitHub's **Settings, Developer settings**) rather than your password, and give each box its own token so one can be revoked without taking the other down. The token needs write access as well as read: step 3 above pushes, and a read-only token fetches perfectly well and then fails every push. The helper writes the token in plain text, which is what the `chmod` is for.

## Checking on it

```sh
machine/sync/git_sync.py --dry-run     # what it would do, right now
systemctl --user list-timers pronis-git-sync.timer
journalctl --user -u pronis-git-sync.service -n 20
```

One line per repository per run. `level at <sha>` is the boring case and the one you should see most.

## What Syncthing still carries

Syncthing used to carry this whole tree, `.git` included. Two boxes each writing their own object store into the same folder is how purged history came back, so the tree left Syncthing when the repositories moved to git. `pronis.stignore` in this directory is the canonical ignore list: git carries the code, Syncthing carries the handful of files git does not — the memoryfield and aw-sync's ActivityWatch copies (D.93) under `.hai-shared/`, `local.env`, and the owner's own `USER.md` / `SOUL.md` / `SEEDING.md`.

Syncthing never syncs `.stignore` itself, so each box installs its own copy:

```sh
cd ~/.local/share/pronis/root && cp machine/sync/pronis.stignore .stignore
syncthing cli config folders hai-os paused set false
```

On a box running `pronis.target`, `git_sync.py` does the copy itself whenever the two differ (`shared_stale`), so a change to the list reaches both boxes.

Both boxes must hold the same copy. A box still running the old ignore list keeps offering `.git` to a box that now refuses it, which shows up as a folder that never reaches "Up to Date".

A file that is tracked by git _and_ carried by Syncthing gets deleted twice over: git removing it on one box (a checkout, an untrack) records a deletion that Syncthing then replays on the other. `SOUL.md` was lost that way on 2026-09-18 and restored from `29810e8^`. Nothing in the ignore list above is tracked by git, which is what keeps the two from fighting; keep it that way when adding to it.

## Your own repositories

Off until you write `.pronis-shared/projects.toml` in the pronis checkout. Syncthing carries that folder, so one file sets every computer that shares it:

```toml
folder = "~/Documents/GitHub"
repos = ["my-site", "my-app"]   # the ones in it to sync, by folder name
```

At the end of each pass (not of an Update you press) every repository named in `repos` is fetched from `origin`, and the branch it is on is fast-forwarded. One you did not name is never touched, and a name this computer has no repository for is passed over. When both sides have commits but the files are identical (a commit reworded, rebased or squashed elsewhere), the branch moves onto the server's and no file changes. Nothing else is done: no push (a push can deploy a site), merge, rebase, hook or restart, and no other branch moves. A local file in the way of an incoming one stays, even one `.gitignore` names, and the update waits. It runs whether or not "Update automatically" is ticked, which is about Pronis's own code. A symlink, a worktree and Pronis itself are left out, and a repository you never cloned is not cloned.

One notice goes out when a repository has needed you for more than an hour, and again only when what it needs changes or after it has been level: commits of its current branch that exist only here, commits on both sides, a local file or an uncommitted edit in the way, or a git lock that keeps an update waiting. Repositories that cannot be fetched share one notice. Commits the server holds on another branch or in a pull request, merged or not, are not counted as only here. Commits on a branch you are not on, on a detached HEAD, or in a repository with no `origin` are not looked for. Each pass prints a line per repository (`journalctl --user -u pronis-git-sync`), and `git_sync.py --dry-run` says what it would take.

What each computer holds is written to `.pronis-shared/projects/<computer>.json` (branch, commit, how many commits are only there), as of that computer's last pass, which is how the Morning page says that work is still on the other computer. To stop, delete `projects.toml`; each computer then removes its own file, as it does while `projects.toml` cannot be read or its folder is not there.
