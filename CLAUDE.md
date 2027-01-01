# pronis

Composition root of Pronis: this repo, the sidecars inside it (one git repo each) and the `EvolveJarvis` engine fork. Each area's own `CLAUDE.md` loads when you read a file there.

@machine/alignment/ENGINEERING.md

## Before any task

- `WHERE.md` says what each directory owns and where each kind of knowledge goes; `SYSTEM.md` names the processes, ports and contracts; `RULES.md` the fixed values and hard stops.
- How a part works today starts at its subject's hub in `docs/` (`messaging.md`, `talk-and-models.md`, `memory-and-learning.md`, `agents-and-coding.md`, `your-day.md`, `the-box.md`), which links the page that answers it; load only that page.
- Search the memoryfield (`hai-memory` MCP) before asking where something lives or building it: it holds a page per skill, repo and installed tool, and the facts agents learned here. A repo's own scripts are not in it: `grep -rl <word> '--include=*.py' '--include=*.sh'` over `machine/`, `background/` and each sidecar's `scripts/`, then read the docstring.
- In a repo carrying `.codegraph/` (pronis, surface, context), `codegraph_explore` before Read or grep.
- A session started here has no Playwright or mcp-image MCP (they load only in surface): a browser check drives headless Chrome over CDP.
- `DECISIONS.md` runs to thousands of lines: grep it for the D-number or the keyword, never read it whole, and read the entry before proposing a shape it already weighed.
- Python under `machine/`, `background/`, `memory/` runs on `engine/.venv/bin/python`: stdlib, openjarvis and pytest only.
- `~/Documents/GitHub/nexus` is the archived v0.3 prototype: read-only source material.
- A task the owner asks for in his own life (a mail draft, a calendar event, a message) goes through a Pronis engine tool; with no tool for it, say so and plan the tool, never improvise it by hand (a hand-built `.eml` in Thunderbird, 2026-11-10).
- The owner asks about a line in the cockpit's Activity panel: run `machine/scripts/activity.py` before asking him (`docs/notifications.md`).
- The live sidecars are the plain-named folders in `pronis/` (`surface`, `context`, ...); the `~/Documents/GitHub/hai-*` clones beside `pronis` are stale and run nothing.

## Memory

- Something durable learned here goes somewhere the same turn: an instruction into the `CLAUDE.md` that governs it, a tradeoff into `DECISIONS.md`, a fact (a measured number, a seam that differs from its docs) into a memoryfield page only when it holds on any box; a fact about this box or the owner stays in Claude memory, and how a part works today goes in its docs (`docs/memory.md`, "What belongs on a page").
- A page is written only through `memory_write`, which commits and pushes it to every instance; it never holds an instruction, and `memoryfield/` is never hand-edited.
- Scripts that can serve again get committed in the repo they serve, never left in a scratchpad, each saying in its own docstring (or the repo's docs when a person runs it) what it does, how to run it, why it exists and what running it taught; never a memoryfield page, which would be a second copy that goes stale.
- With the anneal MCP connected: `recall` before an architectural decision, `record` as you go, one wrap per session.
- Agreed-but-unbuilt work goes in the plan doc of the area it serves (e.g. `texting/docs/MESSAGING.md`), never in anneal or the scratchpad.
- The composition's anneal store is written only through `PRONIS_ANNEAL_MCP_COMMAND` on `pronis-gateway.service`; never open either anneal store from a second process.
- Every major system gets a clear document shown in the interface, as dreaming and coding already have; a change to what a panel or page shows updates that document in the same change.
- Before a context ends, re-read this section and act on each line for what the context learned; the `rules/anneal-end.md` nudge says so, and a silent ending gets no nudge.

## Git

- A new repo, addon, package, unit or command takes a plain name, never a product prefix (owner, 2026-12-02).
- Only a bug fix lands on `main` directly: one `fix:` commit with a pathspec, even when a peer session's hunks ride along, never a hunk of unfinished work or an open PR's change (read `git diff -- <files>` first); never stash on this checkout. Anything else goes on a branch in its own worktree (`engine/.venv/bin/python machine/scripts/worktree.py add <topic>`, which links the sidecars, and `remove <topic>` after; never a branch switch in this live checkout, never git inside a linked sidecar) with a draft PR, squash-merged by the owner (`CONTRIBUTING.md`, "How a change lands"); the `pre-push` hook refuses the rest.
- A pull request description is short: only what the diff cannot show, verification in one line, open choices settled with the person opening it before it opens or soon after, a question truly for the reviewer in a comment and anything outside the change in its own issue (`CONTRIBUTING.md`, "How a change lands").
- `git_sync` fetches once a day (`pronis-git-sync.timer`, D.179), pulls code only on a box set to update automatically (otherwise the setup card's Update / `pronis update` takes it, apart from Run setup's install.sh, D.192), restarts what changed, and pushes only the memoryfield's `pages/` (its rules, hooks and skills land like code: a short rule change is one `fix:` commit on its `main`, never a pull request): a `fix:` commit reaches `main` when you push it, everything else through its pull request; verify before pushing, and restart the unit your change needs yourself.
- `EvolveJarvis` works on branch `main` (its `evolve` until the move to GitHub) and commits code and tests only, never a real name in a file other than the owner's; commit authors sign as they like (D.177).
- A catalogue pin bump deploys every commit between the old and new pin: check `git log <oldpin>..<newpin>` for others' commits first, and `git branch -f main` an addon commit made on a detached HEAD before pinning it, or the next git_sync tick moves it off.
- A dependency bump in EvolveJarvis relocks (`uv lock`) every sidecar that path-depends on openjarvis in the same change, or their gates go red at `uv sync --locked`.
- The coding lane (`background/coder.py`, `docs/coding-lane.md`) runs in the background and lands on `hai-coder/<run>`, a branch that is the lane's own.

## Checks

- A check of a chat feature (Messages, `@jarvis`, the Morning Chats part) reads statuses, counts, ids and hashes only, never a message's text, a room's name or a model's summary of them; the owner looks at the content himself.

- `./.conductor-check` is each repo's gate: quote its closing line. It fails any uncommitted change, so run the suite first, commit, then run the gate once.
- Run the gate only while no sandboxed agent works in the checkout: its stub dotfiles show up untracked and fail the gate as a dirty tree (surface's gate drops empty read-only ones; the other gates do not).
- Its pronis install tests need `~/.cargo/bin` on PATH; without it 17 fail on "cargo is not installed".
- A plugin module is proven only by importing it with EvolveJarvis's interpreter and the serving unit's PYTHONPATH; `load_plugins` logs an ImportError and carries on, so the tool silently never registers.
- A fake in `tests/support/` is its author's guess until the real binary has answered once.
- A check over a parsed table or list asserts it is non-empty before asserting anything about it.
- A check that reads the box's state is tested against a box unlike this one (another disk layout, a missing service), with log lines copied from the real producer, its start-up lines included.
- A file, folder or tmux option that stands for another process's state is tested appearing, changing, surviving a page reload and going away when that process dies by itself.
- A module imported under two names is two objects: a test patches both.
- After an edit run `python3 background/run_tests.py`: with no arguments where there is a map of the tests (the `test-map` job, or `affected.py record`; it runs the tests the change can affect and says how many it left out), else with the touched test files, since without a map it runs them all (`docs/coding-lane.md`, "Running the tests a change can affect"); the gate before a commit still runs them all.
- Test file basenames are unique repo-wide: pytest collects from the root.
- A live chat you send to the engine authenticates as `tokens/evals`, never `surface`: only `surface` (the cockpit) writes long-term memory. A live check of a cockpit path calls the deployed function in-process as `evals`, never through the cockpit socket, which saves the owner's pick and mode.
- A loopback test through the door forges only `test-harness@hai.invalid`, and a subagent brief names it and forbids every real guest login.
- A context restart waits for 5 minutes with no new `guest_usage` row (`transcripts.sqlite3`) and an idle `/v1/guests/queue`; a "guest app check" line is an open app, not a chat, and the door log names no login per chat.
- A pronis-gateway or surface restart first checks for an open Talk exchange and a running lane run (a live process whose cwd is under `~/.local/state/pronis/coder/runs/*/repo`; a run killed midway leaves its worktree without `result.json` forever), and `machine/sync/git_sync.py --restart-only --dry-run` names nothing it "would cut off"; an EvolveJarvis or research commit restarts the gateway on git_sync's next daily pass, so the check comes before that pass.
- Whether to restart a service is asked in the chat, never with an AskUserQuestion prompt; a watcher then waits for the restart, which the owner often does himself.
- The desktop guest app runs its tools in its own engine and uses the door's `/v1/chat/completions` for the model only; a door test of a guest tool goes through `/agent/`.
- Launching, stopping, downloading (a store download was loaded the moment it landed, evicting the running model, 2026-12-11) or stressing a model on a model box (the Tiiny) waits until neither the owner nor a peer's job is using it; afterwards, every model that ran is running again (a near-full load evicts the small ones silently; `tiiny_bench.put_back`).
- A long job on a model box is sized first (calls × seconds per call on an idle box) and runs only in a window the owner picks; its calls evict the box's single cache between everyone else's.

## Other boxes

- Another person runs this engine on their own box: anything a change needs there (a config key, a rebuilt extension, a migration, a system package a tracked script now calls) ships as setup in the same change, never as a manual step for the owner; a box that missed an earlier change heals on the next sync tick or an install rerun, never by someone checking it.
- A box pulls with its own installed `git_sync`, straight to `main`, without running setup: a change that removes what an earlier release's setup migrated (old names, readers, links) merges only once every box has run that setup, confirmed per box (the rename's F7b, 2026-12-12).
- A removed name, header or field also breaks readers no box setup updates: the owner's other repos (grep `~/Documents/GitHub/*`), config files keyed by a repo name, and guest apps already released (grep the release's commit); F7b broke the meeting worker, the leak check's rules and the guest app's model name.
- A box pulls each repository by itself, so a change across two of them works while the other half is still old, or both halves read one flag or pin.
- A file another repository loads by its path imports only the standard library, and an import alias left after a rename does not reach that reader: grep the file name in every sidecar.
- No invisible changes: a change the person would notice on their box (a folder renamed or moved, a file deleted, a setting changed) is named where they look first (the setup card, install.sh's output) and runs from a step they start; the daily sync only brings code, builds and restarts. People trust a box whose changes they saw coming and can trace (owner, 2026-12-02).
- Anything that acts on its own (powers off, sends, deletes, spends) ships off by default on every box; the owner's own choice goes in his box's config, never in a code default that reaches other boxes (a 20:00 shutdown default powered off his other box and armed a friend's, 2026-11-10).
- "Idle" or "away" is read from the person at the desktop (input, a stream, a playing video), never from the terminals alone (`surface/src/surface/desk_idle.py`).
- The owner is not the only user: a feature built for an account or device he lacks (omp-cloud, for a ChatGPT plan) is kept, documented for whoever has it, and never judged by whether he can use it.
- A system package needs sudo, so setup names it: in the companion's install line, or as an `install.sh` warning with the pacman and apt commands, like xvfb and pasta.
- A third party's logo ships only where its owner's published brand policy allows it; otherwise the app is named in words (Thunderbird, Claude Code).
- A build or sync step another box needs goes in `git_sync.restart_stale`; a config key, in `machine/install/engine_config.py`'s `keys()` table.
