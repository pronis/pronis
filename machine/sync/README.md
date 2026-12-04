# machine/sync — keeping the two boxes level

Syncthing used to carry the `.git` directories between the boxes. That is what made a ref arrive before its objects, what let an index be swapped out from under a running command, and what put `.sync-conflict` files inside `.git`. Git is the right transport for git. This directory is what replaces it, and Syncthing keeps only the per-box state that has no history.

## What runs

`git_sync.py` walks the composition root and every sidecar checkout inside it, and on the branch each one already has checked out:

1. fetches from the box's remote: `forgejo`, or `origin` once the box has moved to GitHub (see "Moving to GitHub"; before `cutover = true` a checkout with only `origin` is somebody else's and is skipped);
2. fast-forwards to the remote, unless a git operation is in progress or an incoming commit touches a file with an uncommitted edit here;
3. merges the remote in when both sides committed, but only when `git merge-tree` shows the merge applies cleanly;
4. pushes commits that exist here and not there.

Before that, it clones each repository in `CLONED` that has no directory beside the composition root yet, from the same server as hai-os. Today that is `hai-memoryfield`: the shared learned pages (DECISIONS D.52) and the owner's Claude Code skills as a plugin marketplace (D.56). A box set up before the repository existed gains it on the next tick rather than by hand. It clones only into a path that does not exist, and a server without the repository is a quiet report line rather than a notice. Both directory spellings count as present (`hai-memoryfield` or `memoryfield`), and `repos()` lists a checkout once even when a compatibility symlink (`hai-surface -> surface`) names it a second time. A unit file with an `Alias=` line in `[Install]` is also linked under that name, by `boot/install.sh` and by the sync when it enables a new unit, so the old unit name keeps working beside the new one.

It never resolves a conflict, rebases, resets, stashes, or forces a push. A conflict is the only case that needs a person: an incoming commit that touches a file edited here, or a divergence whose merge would not apply cleanly. The repository is left exactly as it was and a critical notice goes out at once. A clean merge of a divergence sends one low-urgency notice, so you know your boxes had diverged. Conditions that usually clear by themselves (the server asleep, a rejected push, a failed fetch, an index another process holds) are notified only if they last more than an hour, then every few hours while they persist (DECISIONS D.86).

The merge is a merge commit rather than a rebase, so local commits keep the hashes that commit messages and notes may already cite.

Two details worth knowing before changing it. It only ever touches the current branch, because `EvolveJarvis` keeps `main` tracking the OpenJarvis upstream while the box works on `evolve`, and a sync that assumed `main` would fight that. And it probes the server once before the loop and exits when nothing answers: the server is a laptop that sleeps, and without the probe nine fetches each wait out their own timeout while the next tick queues up behind them.

### Moving to GitHub

`machine/sync/remotes.toml` holds one tracked flag, `cutover`, shipped as `false`. The move happens only when a person starts it: `machine/install/install.sh` runs `git_sync.py --move` first thing on a box that still has a `forgejo` remote, then starts over from the moved checkout. On a box whose own `remotes.toml` already says `cutover = true` (the last commit Forgejo carries says so), the cockpit's setup card offers the move: its button runs `install.sh` in a terminal tab, which asks for the GitHub login first when a private checkout needs one. Before moving anything it checks that git can read the GitHub copy of every private checkout still on Forgejo; when one stays unreadable (no terminal to log in on, as when an agent runs the install, or an account the organisation has not let in), it names them, prints the login steps and exits with nothing moved, since a half-moved box would leave its private checkouts on a Forgejo about to stop. A timer pass never moves anything; once the GitHub copy of hai-os says `cutover = true` (read from a shallow throwaway repository under `~/.cache/hai/cutover-check.git`, so a box never moves onto a history that predates the cutover), it only raises a notice saying the move is ready. The GitHub URL comes from `companions.py` (`PUBLIC_BASE`, `public_name`), the one map of local directory names to GitHub names; the private addons live under the same organisation.

The move needs nothing from Forgejo, which may already be gone, and loses nothing:

1. **Backup first.** Each repository is bundled whole (`git bundle create --all`, verified) into `~/.local/state/hai/before-github/<repo>-<id>.bundle`, with the uncommitted and untracked files as a snapshot commit built in a throwaway index (the worktree and the real index are not touched) and the old HEAD, both under `refs/hai/before-github/`. Restore by hand with `git clone --mirror <bundle>` or `git fetch <bundle> 'refs/*:refs/restored/*'`.
2. **hai-os first, then the rest:** the GitHub history of hai-os carries `cutover = true`, which is what makes every other checkout sync with `origin` afterwards.
3. **The branch moves with `git reset --keep`** onto the GitHub branch of the same name; the engine's `evolve` is `main` on GitHub, so the engine's checkout then works on `main`, like a fresh clone, and its old local `main` (the OpenJarvis upstream's copy) is kept as `before-github/main`. An uncommitted edit in a file that is the same in both histories survives; one in a file that differs makes git refuse, the box stays exactly as it was (backup kept) and a notice names the local changes. Never `reset --hard`, never a stash.
4. **Commits that never reached Forgejo** (past the box's last-fetched `forgejo/<branch>`) are cherry-picked onto the GitHub branch, and the old branch is kept as `before-github/<branch>`. When one does not apply cleanly, or a merge is among them, none is carried: they stay on `before-github/<branch>` and a notice says so.
5. Other local branches are left as they are, on the old history. A checkout at an addon pin (detached) only has its remote renamed; `addons.py` moves it to the catalogue's pin. When git cannot read its GitHub copy (a private addon on a box with no GitHub login), it stays on `forgejo` and the move waits, like any checkout whose fetch fails.

The terminal names each checkout as its move starts, since fetching a large history takes minutes. A move started while a sync pass holds the lock waits for it, since install.sh goes on as if moved once the move returns.

After the move the remote is `origin` and the sync works as before.

The move also gives every checkout its GitHub folder name (`machine/install/rename_folders.py`, D.180): `hai-os` becomes `pronis`, `hai-surface` becomes `surface`, `EvolveJarvis` becomes `engine`. Only `install.sh` renames, in the run that moves the box or a later one the setup card starts, and the card's "move to GitHub" step names the folders first; the daily pass never renames a folder, so the person sees the change before it happens. The old name stays as a link to the new folder, so venvs, unit links, `~/.claude` links and open shells keep working through it, and the restarts that follow still find each checkout by its old path. Claude Code keys a project by its real path, so the step also links the old project memory under the new path's name and copies the project's entry in `~/.claude.json`. It is idempotent.

### Companions heal

After the restart check, each tick looks at the companion apps the box ticked (`companions.py read`). A ticked app that is missing, or any installed one older than its pin, is installed or updated with `companions.sh --update --only ID`. The tick only decides: it starts a detached `systemd-run --user` unit (`hai-companions-heal`) that does the downloads, so a pass is never held for minutes. The worker holds `companions.lock`; a tick that finds the lock held (the Marketplace's run, a run by hand, an earlier worker) does nothing and looks again next tick, and the Marketplace's own run waits, never fails, behind a worker. An app that needs sudo (its row has a `command`) is never attempted.

A failing app is tried at most once an hour, kept in `~/.local/state/hai/companions-heal.json` (per box, written atomically; a corrupt file stops the heal and the sync line says so). The sync line reports each outcome once: `companions: installed obsidian` (or `updated`), or `companions: obsidian install failed, <reason>; next try in an hour`. An addon whose clone or install step failed is retried every tick by `addon_sync`, but an install hook needs the environment `install.sh` gives it, so a failed hook is retried by the next install run and named in its summary rather than by the tick. Only on a box running `hai.target`.

A pass and `machine/install/install.sh` never fetch at the same time. Two fetches into one checkout fail with `cannot lock ref`, so both take `.git/hai-git-sync.lock` in the composition root. A pass that finds the lock held skips its tick and catches up on the next one. The installer waits up to five minutes for a running pass, then holds the lock for its repositories step only.

Every pass first points `~/.local/share/hai/root` at the checkout it runs from. That link is the one path units and configs can name wherever the checkout sits. The unit's `ExecStartPre` makes the same link from the unit file's own resolved path, so the link also appears on a box whose `git_sync.py` is too old to make it or fails before reaching that step. `machine/boot/install.sh` makes it too. Each swaps the link in by rename, so it is never missing while a unit starts, and each moves a real directory found there aside (`root.stale.<pid>`) rather than failing on it. The unit's step leaves a link that is already right untouched, because the link's own time is what the heal below reads.

A box that pulled the link and the units naming it in one pass had those units restarted onto a missing path by the old code. Each pass therefore starts again every failed `hai-*` unit that failed before the link was made, except a oneshot, which its timer runs. A unit that fails with the link in place stays failed for a person to read. The heal reads systemd's unix timestamps, which need systemd 251 or newer; on an older box, and on a box that only runs `git pull` with no timer, rerunning `machine/install/install.sh` makes the link and the units start on the next boot or `systemctl --user start hai.target`.

### The engine's constitution

Each tick also recomposes the engine's personas (`machine/alignment/compose.py`, into `~/.openjarvis/personas/`) when `compose.py` or a file under `machine/alignment/proposals/` is newer than the owner persona's `SOUL.md`. Before this, only `install.sh` and a SOUL save in the cockpit composed them, so a pull that changed `SOUL.shared.md` never reached another box's prompts. The engine reads the persona files on each turn, so nothing restarts. A box that has never been composed is left to `install.sh`.

## Restarting what changed

A pull only changes files. A running service keeps executing the code it started with. So after the pulls, every tick restarts each running unit whose code changed after the unit started. A unit's settings file counts too: an `EnvironmentFile=` its tracked unit names (hai-surface's `~/.config/hai/surface.env`), edited after the unit started, restarts it on the next tick, since systemd reads that file only at start. The same happens when the server is asleep, because a local commit makes a unit just as stale as a pull does. `install.sh` runs the same step with `--restart-only`. Talk's `git_sync` tool runs a whole pass with `--from-chat`, in a transient unit of its own (`systemd-run --user --wait`), and that pass leaves hai-surface, hai-gateway and hai-context to the next tick: the chat that asked runs through them, and restarting the engine would cut off the reply that carries the report.

Two restart passes never run at once (a tick, the cockpit's restart button, `install.sh --restart-only`): each takes `~/.local/state/hai/restart.lock`, and the second waits, then finds less to restart. Without it both ran `uv sync` into the engine's venv and the loser reported the gateway left on its old code.

The check is stateless. `systemctl` gives the time the unit last became active, and the reflog gives what was checked out at that moment (`HEAD@{@<time>}`). A diff from there to `HEAD`, limited to the paths the unit executes, answers the question. Those paths are listed in `RUNS` in `git_sync.py`, together with each unit's own file under `machine/boot/units/`. Changes to docs and tests never count. The window's own checks live in `window/` beside its code, so `hai-window` lists its runtime files one by one rather than the folder.

Eleven things can hold a restart back. The ones about work in flight are listed per unit in `UNIT_HOLDERS` in `git_sync.py`, and every unit in `RUNS` must appear there, even with nothing, so a new unit needs a decision on what a restart of it would cut off:

- A unit that is not running stays stopped. It uses `try-restart`, never `start`.
- A changed `uv.lock` first runs `uv sync --locked --inexact` in that checkout. If the sync fails, the unit stays on its old code, which is still consistent, and a notice goes out.
- The engine's compiled Rust extension is rebuilt (`maturin develop --uv --release`) whenever `EvolveJarvis/.venv/.hai-rust-build` does not name the checked-out `rust/` tree, so a box catches up even when the Rust change arrived before this check existed. A failed build blocks the restart the same way.
- When a coding run (`omp` or `claude`) is live inside the unit's cgroup, the restart waits for a later tick, because restarting would kill that run.
- hai-context also waits while a guest is chatting: a chat queued or running on `/v1/guests/queue` (the surface token), or a `guest_usage` row under 5 minutes old in the transcripts database (opened read-only). A stop would otherwise cancel a guest's answer in flight. When the queue cannot be read (hai-context down), only the usage row counts.
- hai-context also waits while any model call that is not a guest's is in flight on the same queue: the owner's (`owner_requests`), a scheduled job's (`background`) or one to the cloud (`cloud_in_flight`), so a chat, coding or research step is never answered with a 500.
- hai-surface and hai-context wait while a run in the run ledger is live: its newest row in a ledger under `~/.local/state/hai` (`LEDGERS`, restated from hai-surface's `runs.SOURCES`) says `running` and its pid still runs the argv the row recorded. A research run and a coding goal live in hai-surface and call hai-context between steps, so each holds both even while no model call is in flight (2026-11-14, a research run killed 14 minutes in); a bridge install holds hai-surface, and a scheduled job, which runs in its own unit, holds hai-context. A row without an argv predates the field and holds nothing.
- hai-surface, hai-gateway and hai-context also wait while an `@jarvis` turn is waiting or running: a `new` or `running` row in hai-surface's `hits.db` (`$XDG_STATE_HOME/hai/jarvis/`, opened read-only) seen under 15 minutes ago. The turn runs in hai-surface, streams from the engine and calls the model through hai-context, so a restart of any of them cuts the answer off. The 15-minute bound stops a row left `running` by a crash from holding the units on old code.
- hai-gateway waits while one of the engine's managed agents is mid-tick: a `running` row in `managed_agents`, in the store `[agent_manager] db_path` names in the engine's config (default `agents.db` in the engine home, opened read-only), updated under 10 minutes ago, the engine's own bound for a tick that died.
- hai-surface, hai-gateway and hai-context also wait while a cockpit Talk turn is running: a `running` row in `~/.local/state/hai/talk/turns.jsonl`, which hai-surface writes for this check alone (the ledger already shows each turn off the engine's stream). The turn runs in hai-surface, streams from the engine and calls hai-context between tool runs; a restart of hai-surface between two model calls left the reply nowhere (2026-11-14).
- hai-surface also waits while a Morning page text is being written: one of the `.<part>.generating` files in `~/.local/state/hai/brief/` is locked (`brief._generating`). A chat reading keeps nothing until it ends, so a restart half way through read every chat again on the next press.
- When a process in the unit has a playback stream that is not paused, the restart waits for a later tick. The avatar window (`hai-window`) plays the music and the voice itself, so restarting it would cut them off mid-track.

A deferred restart is retried every tick (once a day by default; the cockpit's Jobs panel can pick a shorter period per box), and its line names every holder. A restart still held after an hour sends one notice (the `held` reason, under `GRACE_S`), repeated every 6 hours while it lasts and cleared once the unit restarts. A turn waiting for the owner's approval does not hold a restart: while the engine's approval store (`approvals.db` in its home) has a `pending` row not yet expired, neither a Talk turn nor a managed agent holds anything. The store does not say which turn waits, so one pending approval releases them all. The header's "Restart what changed" button runs `--restart-only --force`: the owner asked, so it restarts held units too, and its line in the `hai-stack-refresh` journal names what it cut off.

A new unit, or a new path an existing unit runs, needs a line in `RUNS`.

## Installing it on a box

`machine/install/install.sh` does this for you on any box whose checkouts have a `forgejo` remote (or, after the move to GitHub, an `origin`): step 5 enables the timer, and re-running the script is safe. By hand, from the checkout (here `~/Documents/GitHub/hai-os`; any location works):

```sh
ln -sf ~/Documents/GitHub/hai-os/machine/boot/units/hai-git-sync.service \
       ~/.config/systemd/user/
ln -sf ~/Documents/GitHub/hai-os/machine/boot/units/hai-git-sync.timer \
       ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now hai-git-sync.timer
```

Once a day (`OnCalendar=daily`, `Persistent=true` so a box that was off catches up when it wakes, spread by up to 30 minutes), on a calendar schedule rather than the `OnUnitActiveSec=` the other timers here use — those are started with `hai.target` at boot and so have something to anchor to, while this one is standalone and would end up with no next elapse at all.

This section describes the Forgejo remote, which every box keeps until the cutover lands. After the move to GitHub the remote is `origin`, pointing at `github.com/pronis/<repo>`, and the box authenticates to GitHub instead: `gh auth login` then `gh auth setup-git`, or a fine-grained token (resource owner `pronis`, Contents: read, plus write on a box that pushes) stored with `git config --global credential.helper store`. The private addons (texting, money, prospects, memoryfield) are private repositories in the `pronis` organisation, readable by its members (the `contributors` team can also push to memoryfield, so a friend's pages reach every box), so cloning them needs that login; `install.sh` prints this guidance and carries on without the addon when GitHub refuses. After the cutover the `github.com/pronis` repositories are the only history and nothing is rewritten any more. A push from the owner's box first passes a leak check (`machine/scripts/publish_public.py --check-push`, run by the hook script `machine/scripts/pre-push-check.sh`), which `install.sh` links as every checkout's `pre-push` hook on a box that has `~/.config/hai/publish` (a hook of the person's own is left in place and named); a push to Forgejo is not checked, since the publish rewrites that history. On every box the same hook is linked into the hai-os checkout, where it also refuses a push onto `main` that carries a commit not titled `fix:`: anything else reaches `main` as a squash-merged pull request (`CONTRIBUTING.md`).

Until then, the box needs to be able to authenticate to Forgejo without a person present, which means answering the password prompt once, by hand, while someone is there to answer it. Nothing has to be cloned — the checkouts already exist, and a fetch in one of them prompts just as well:

```sh
git config --global credential.helper store
cd ~/.local/share/hai/root
git fetch forgejo
chmod 600 ~/.git-credentials
```

Give your username and an access token — **Settings → Applications** in the web interface — rather than your password, and give each box its own token so one can be revoked without taking the other down. The token needs write access as well as read: step 3 above pushes, and a read-only token fetches perfectly well and then fails every push. The helper writes the token in plain text, which is what the `chmod` is for.

## Checking on it

```sh
machine/sync/git_sync.py --dry-run     # what it would do, right now
systemctl --user list-timers hai-git-sync.timer
journalctl --user -u hai-git-sync.service -n 20
```

One line per repository per run. `level at <sha>` is the boring case and the one you should see most.

## What Syncthing still carries

Syncthing used to carry this whole tree, `.git` included. Two boxes each writing their own object store into the same folder is how purged history came back, so the tree left Syncthing when the repositories moved to Forgejo. `hai-os.stignore` in this directory is the canonical ignore list: git carries the code, Syncthing carries the handful of files git does not — the memoryfield and aw-sync's ActivityWatch copies (D.93) under `.hai-shared/`, `local.env`, and the owner's own `USER.md` / `SOUL.md` / `SEEDING.md`.

Syncthing never syncs `.stignore` itself, so each box installs its own copy:

```sh
cd ~/.local/share/hai/root && cp machine/sync/hai-os.stignore .stignore
syncthing cli config folders hai-os paused set false
```

On a box running `hai.target`, `git_sync.py` does the copy itself whenever the two differ (`shared_stale`), so a change to the list reaches both boxes.

Both boxes must hold the same copy. A box still running the old ignore list keeps offering `.git` to a box that now refuses it, which shows up as a folder that never reaches "Up to Date".

A file that is tracked by git _and_ carried by Syncthing gets deleted twice over: git removing it on one box (a checkout, an untrack) records a deletion that Syncthing then replays on the other. `SOUL.md` was lost that way on 2026-09-18 and restored from `29810e8^`. Nothing in the ignore list above is tracked by git, which is what keeps the two from fighting; keep it that way when adding to it.
