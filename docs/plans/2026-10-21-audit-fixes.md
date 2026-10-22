# Audit fixes: agent authority, spend, and lost writes

A read-only audit of hai-os and every `hai-*` sidecar on 2026-10-21 (seven
auditors, the serious findings re-read against the code) found that the coding
agents can go around the owner's approvals, that the spend caps can be overrun,
and that several writes can lose the owner's data without saying so. The owner
agreed the fixes below on 2026-10-21. Code duplication found by the same audit
is not here: it went to `2026-10-21-duplication-audit.md` as known pairs.

Each finding carries the case that breaks it. "Checked" means the lead session
read the code and saw the defect; "reported" means one auditor read it and the
chunk's first step is to confirm it before fixing.

## Rules for every chunk

- A test on the real path that fails before the fix, with exact expected values;
  then break the fix once in a copy and see that test fail.
- One defect per commit, on the repo's checked-out branch (EvolveJarvis:
  `evolve`), with a pathspec; the body says why, what was rejected, and what was
  verified. `git_sync` publishes every commit within minutes.
- The repo's `./.conductor-check` passes, run once after the commit; quote its
  closing line. Tests run unsandboxed; hai-os install tests need `~/.cargo/bin`
  on PATH.
- The unit serving the change is restarted (`hai-context`, `hai-surface`,
  `hai-gateway`) and the change is seen on the running system.
- Window and cockpit checks only through their xvfb launchers; nothing opens a
  window, tab or sound on the desktop. Never `pkill -f`.
- A step a person must run, or a setting another box needs, ships in
  `machine/install/install.sh` or `git_sync`, never as a manual note.

## Chunks

Waves run in order. Inside a wave the chunks touch different repos and can run
at once; inside one repo, chunks run one after the other (shared index, one
gate).

### Wave 1

**1. Agents get their own token, and approvals are the cockpit's alone.**
Owner: the lead session (security, crosses three repos).
Files: `machine/install/install.sh` (`PRINCIPALS`), `machine/install/setup_state.py`,
`machine/policy/omp_hook.js`, `hai-surface/terminals.toml` (`token_env`),
`hai-surface/src/hai_surface/terminal.py` (child env), `hai-surface/src/hai_surface/gateway.py`,
`EvolveJarvis/src/openjarvis/server/approval_routes.py`.
- Checked: the `omp-hai` launcher hands its agent the `surface` token as
  `HAI_TOKEN` (`terminals.toml:126`), and that agent has a bash tool. The
  cockpit's `approval` message has no principal check (`gateway.py:613`), and
  the engine's `_refuse_own_relay` returns early for anything but a relayed
  prompt (`approval_routes.py:192`). So an agent can approve its own parked tool
  call, `always` included, with one `curl`.
- Checked: `terminal.serve` is never told the caller (`gateway.py:497`); any
  token holder can `add_custom` a command and `launch` it, or `input` keys into
  the owner's Claude tabs and answer their dialogs.
- Fix: a new `omp` principal minted by `install.sh` and read by the hook from its
  file, as `claude-code` already is; agent panes stop carrying `surface`. In the
  gateway, one `COCKPIT_ONLY` set of message kinds checked once at the top of
  `_on_client_message` (`approval`, `jobs.save`, `note`, `transcript(s)`,
  `library.read`, `layout.save`, `voice.toggle`, plus every kind already
  checked by hand), replacing the scattered checks. `terminal.serve` takes the
  principal and refuses `add_custom`, `remove_custom`, `attach` and `input` to
  all but `cockpit`. The engine's self-answer guard covers policy rows too
  (caller equals `payload.agent`).
- Done when: one parametrised test over every message kind and both
  principals; an omp-hai pane's environment holds no `surface` token (read from
  `/proc/<pid>/environ` of a live pane); a `surface`-token approve of a parked
  row is refused by both the cockpit and the engine.

**2. hai-context: the caps hold, and every call is priced.** Owner: Sonnet.
Files: `hai-context/src/hai_context/{app,ledger,cloud}.py`, `tests/`.
- Reported: caps are check-then-send. `over_cap` sums settled rows and the row
  is written after the call (`app.py:674`, `838`), so ten calls at $4.90 of $5
  all pass. Fix: an in-process reserved total, added before the send, removed in
  a `finally`, counted inside `over_cap`.
- Reported: a pass-through stream cut before its usage chunk is recorded at
  $0 (`app.py:913-923`). Fix: when `reported is None`, record
  `max(reserve, estimate from tokens seen)` marked `estimate`.
- Checked: `complete()` sends no `max_tokens` (`cloud.py:253`) while the
  preflight reserves `RESERVED_COMPLETION_TOKENS` (1024). Fix: send it.
- Reported: the cap day is UTC (`ledger.py:704`) while the token meter is the
  local day (`app.py:289`); the cap resets at 01:00 or 02:00 in Brussels. Fix:
  record the local day, the meter's definition.
- Reported: cloud calls have no read timeout (`app.py:355`); add one to the
  escalate and pass-through sends.
- Done when: a concurrent test with N calls near the cap overruns before and
  holds after; a cut-stream test records a non-zero estimate; the ledger's day
  matches the meter's at 00:30 local.

**3. hai-context: memory writes are gated and land.** Owner: Sonnet, after 2.
Files: `hai-context/src/hai_context/memory/{mcp_server,memoryfield}.py`,
`hai-context/src/hai_context/toolschemas.py`.
- Checked: the `code/` approval gate tests the raw category
  (`mcp_server.py:222`), the writer lowercases it later (`_category`), so
  `Code/x` is written with no approval. Fix: gate on `_category(...)`.
- Reported: two agents writing at once collide on git's index lock or a rebase;
  `_commit` only logs, the page stays untracked and `write()` says "wrote"
  (`memoryfield.py:461-589`). Fix: one `flock` around write and commit, the page
  written by temp file and `os.replace`, and "written, not published" returned
  when the commit fails.
- Checked: once any tool has been called, every other tool loses its
  parameters (`toolschemas.py:76-96`), so a first `edit` after a `read` is made
  blind: the residue D.37 left. Fix: a tool keeps its full schema until it has
  been called itself. Grep DECISIONS.md for D.37 first and add the rule there.
- Done when: `Code/x`, `CODE/x` and `./code/x` all land as pending proposals;
  two concurrent writes both reach a commit; a request whose history holds a
  `read` call sends `edit` with its `parameters`.

**4. hai-research: pages keep their claims, fetching has limits, dead code goes.**
Owner: Sonnet. Files: `hai-research/src/hai_research/{synth,wiki,fetch}.py`,
the five dead modules and their tests.
- Checked: `research()` builds a fresh `Page` and `ingest` saves it over the old
  file; claims already seen are skipped as duplicates, so a re-asked question
  leaves a page with none (`synth.py:549`, `wiki.py:420`). The existing test
  `tests/test_pipeline.py:190-214` asserts the empty page and must change. Fix:
  start from `wiki.load(slug)` when the page exists.
- Checked: `fetch_page` reads the whole body and accepts any scheme
  (`fetch.py:50-55`): `file://` and loopback ports are fetched. Fix: http/https
  only, `read(2_000_000)`, refuse loopback, link-local and private addresses,
  redirects included.
- Reported, from whole-tree greps: `codemode.py`, `_codemode_child.py`,
  `dispatch.py`, `kb.py`, `vault.py` have no importer outside their tests.
  Re-grep the whole hai-os tree (strings and config included), then delete them,
  their tests, and the `SYSTEM.md` line claiming `research:` rows.
- Done when: a second run of a question leaves the first run's claims on disk;
  a `file://` and a `127.0.0.1` URL are refused by test.

**5. hai-senses: other people's notification text is not kept.** Owner: Sonnet.
Files: `hai-senses/src/hai_senses/queue.py` and its serve loop.
- Checked: `purge_acked()` (`queue.py:149`) has no caller; acked rows with
  message bodies stay forever. Fix: call it from the drain or serve loop with a
  retention a little above the dedupe window.
- Done when: a test shows an acked row gone after the window, and the live
  `events` table shrinks after the unit restarts.

### Wave 2 (after chunk 1 lands: same repos)

**6. hai-os background: agent code stays sandboxed, broken jobs stop paying.**
Owner: Sonnet. Files: `background/{coder,runner,trust,observe,learn}.py`,
`hai-research/src/hai_research/vetter.py`, `scripts/`.
- Checked: `run_check` runs the check over agent-written code with plain
  `subprocess.run`, full environment and network (`coder.py:1478`). Fix: run it
  through the same `machine/bench/sandbox.py` bwrap as the agent, in its own
  process group, killed whole on timeout.
- Checked: a job that fails is never stamped (`runner.py:668-674`), so its
  `min_interval` never throttles it and a broken paid job pays every tick. Fix:
  stamp `last_run` on failure too.
- Checked: `read_overrides` turns an unparseable `dream.toml` into `{}`
  (`trust.py:254`), so the presets apply, possibly above the owner's lowered
  caps. Fix: on a parse error use the lowest preset and log.
- Reported: `observe.py:784` reads the cloud ledger by the local date; after
  chunk 2 both sides use the local day, so confirm and drop any conversion.
- Reported: drafted skills are installed live behind a regex vetter that misses
  `bash <(curl …)`, `eval "$(curl …)"` and a two-line download-then-run
  (`learn.py:92-136`, `vetter.py`). Fix: drafts are staged, never installed;
  installing is the owner's step in the evening review.
- Reported: `scripts/relocate-sidecars.sh`, `scripts/unshare-old-sidecar-folders.sh`
  and `scripts/rebatch-hai-week.py` are one-shot migrations already run.
  Re-grep, then delete; DECISIONS.md keeps the history.
- Done when: an agent-written test that reads `~/.config/hai/tokens` fails
  inside the check; a failing job runs once per interval; a broken overlay
  yields the lowest caps.

**7. hai-surface: terminal state per box, and large pastes.** Owner: Sonnet,
after chunk 1. Files: `hai-surface/src/hai_surface/{terminal,gateway,talks}.py`.
- Reported: `.hai-shared/terminals/sessions.json` is shared by both boxes,
  written in place with no lock, and read as `{}` on any parse error
  (`terminal.py:851-988`): a half-synced file drops every tab record, and box B
  can restore box A's live tabs and resume the same Claude conversation. Fix:
  one file per hostname, written by temp file and `os.replace`, an unreadable
  file is an error, and restore reads only this host's file.
- Reported: the websocket keeps the library's 1 MiB `max_size` while the paste
  limit is 10 MiB, so a normal screenshot closes the socket. Fix:
  `max_size=16*2**20` on `serve`.
- Reported: one unparseable talk file makes `talks.listing()` raise and the
  whole Talk list vanish (`talks.py:82`). Fix: skip and log a bad file.
- Done when: tests for a corrupt record file, a 2 MB paste frame and a bad talk
  file; the cockpit lists talks and restores this box's tabs after a restart.

## Status (2026-10-21)

All seven chunks landed on 2026-10-21, each repo's gate passing after its last
commit. The commits are listed by repo below.

- **Chunk 1.** EvolveJarvis `eafed05d`, hai-os `8095ff7` and `ff63a90`,
  hai-surface `7494b1c`, hai-context `d4effb4`. The coding agents now hold an
  `omp` token of their own. On the cockpit socket, a token other than the
  cockpit's may send only `resync`, `notify` and `research.run`, and is
  refused `/terminal`. The engine refuses any answer from the principal that
  raised the row. This was checked on the running system: the engine's
  `HAI_TOKEN` is the `omp` token, and the live socket refuses an `omp`
  approval and closes `/terminal` with 1008.
  - A box still on the one shared token keeps its whole cockpit, since nobody
    there can be told apart.
  - The engine's refusal of an `omp` approval is covered by tests only; no live
    row was raised to try it.
- **Chunks 2 to 5.** hai-context `08eab99` to `f5863e7`, then `56a46a2`,
  `2fcff76` and `e881e11`. hai-research `315b936`, `20db68e` and `cb36c96`.
  hai-senses `714f997` and `f6bd0d1`.
- **Chunk 6.** hai-os `f478202`, `4497665`, `bcb8d5e`, `a1d7deb` and
  `d1c932b`. The `observe.py` day was already local, so nothing changed there.
- **Chunk 7.** hai-surface `d30be93`, `86f2f5a`, `6a85c0c`, `f501fe7` and
  `2964bc0`, plus hai-os `97d8c2b`. `caps.py` got the same lowest-caps
  fallback as `trust.py`.

Open, for the owner:

- Resolved 2026-10-22: the check over agent-written code runs in bwrap, which
  could not see a worktree's git directory, so a check that runs git failed
  closed in the coder lane. The main repo's `.git` is now mounted read-only
  into the check. No repo here keeps a credential in its local git config
  (checked on hai-os, the four sidecars and EvolveJarvis); a credential added
  to one later would be readable by the check.
- `fetch._check_public` resolves the host, and then `urlopen` resolves it a
  second time (a `shortcut:` comment). Connecting to the checked address
  would close that gap.
- The omp-hai pane itself is not sandboxed, so its agent can still read the
  other token files on disk, or send keys to its own tmux pane. The fix that
  lasts is to sandbox the pane.
- The `sessions.sync-conflict-*.json` copies in `.hai-shared/terminals/` are
  stale and can be removed.
- `hai-research/dispatch.py` is imported only by a seam test. Delete it
  together with that test, or keep both (to decide).

## Left out on purpose

- hai-hands' input-guard gaps (the cockpit window missing from the terminal
  blocklist, chained keys): nothing calls hai-hands yet (`doctor.py:146`,
  `wired=False`). Due before it is wired.
- hai-texting's export pipeline bugs (empty quote passes `verify_quotes`,
  `resolve_media` path escape, forged sender lines): no caller was found for
  the pipeline. To decide: delete it, or wire it and fix those first.
- EvolveJarvis beyond chunk 1: auditing a fork needs its diff against upstream,
  a separate job.
