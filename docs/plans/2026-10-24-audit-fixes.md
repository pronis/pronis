# Audit fixes, second pass: host-side checks, lost runs, leaks

A read-only audit of hai-os itself on 2026-10-24 (four auditors, every finding
re-read by the lead session; the sidecars and EvolveJarvis were not in scope)
found what the 2026-10-21 pass (`2026-10-21-audit-fixes.md`) left: the coding
lane's sandbox stops at the agent, while host-side git and the bench graders
still run over code an agent wrote; a stray fence leaks owner-only sections;
and several background paths lose work or alerts. The owner asked on
2026-10-24 for every finding to be fixed, with three choices made:

- `haictl down` stops the whole `hai.target`, Messages included.
- The engine's `code` tool keeps any git repo but runs in a worktree; a
  directory that is not a git repo is refused.
- Bench grading runs in `machine/bench/sandbox.py` with egress limited to the
  Python package index and no tokens in its environment.

## Rules for every chunk

- A test on the real path that fails before the fix, with exact expected
  values; then break the fix once in a temp copy and see that test fail.
- One defect per commit on `main`, with a pathspec (`git commit -- <files>`); a
  peer session works in this checkout. The body says why, what was rejected and
  what was verified. `git_sync` publishes every commit within minutes.
- Chunks run at once on disjoint files. Each runs only its own tests
  (`EvolveJarvis/.venv/bin/python -m pytest <files>`, unsandboxed); a failure in
  a file the chunk never touched is another chunk in flight, not a defect.
  The lead session runs `./.conductor-check` once after the last chunk.
- Never `pkill -f`, never stash, never `git reset --hard`; nothing opens a
  window, tab or sound on the desktop.

## Chunks

**A. Coding lane boundary** (`background/coder.py`, `plugin.py`, `run_monitor.py`, tests)
- Host git runs `core.fsmonitor`/hooks the agent planted (`coder.py` `git()`):
  pass `-c core.fsmonitor=false -c core.hooksPath=/dev/null`; a worktree's
  `.git` pointer is re-checked before host git runs over it.
- The `code` tool edits any directory in place (`plugin.py` `execute`): refuse a
  non-git directory, run the levels in a worktree as `run_goal` does.
- `stop()` signals only the pid (`run_monitor.py`): own session, `os.killpg`.
- `_learned` lets a `KeyError` out, so no notice (`plugin.py`): catch it and the
  `TypeError` of a non-dict answer; `learn.py` killed as a group on timeout.
- `coder.main`'s `--no-judge` branches are identical: collapse.

**B. Bench and eval grading** (`machine/bench/run.py`, `machine/evals/orchestra.py`, tests)
- The candidate's gate and the golden tests run on the host with the full
  environment (`run.py` `_check`, `_golden_tests_pass`): run them through
  `sandbox.py` with the egress allowlist set to PyPI hosts and no tokens.
- The grading git (`_git`, `_diff_stat`) takes the same flags as chunk A.
- `orchestra.grade` runs agent code with `os.environ`: same sandbox, and
  `--noconftest` would hide the hidden suite's own settings, so the copy's
  `conftest.py` is removed before grading instead.
- A score that raises writes no row, and a resume pays again (`run.py` `bench`):
  write a `resolved: false` row carrying the error.

**C. Job runner and notices** (`background/runner.py`, `background/jobs.toml`,
`machine/boot/units/hai-scheduler.service`, `machine/notify.py`, `background/backfill_runs.py`, tests)
- `_launch` waits forever on a hung job and the oneshot unit has no timeout:
  a per-job `timeout` in `jobs.toml` (default 1 h) kills the process group;
  `TimeoutStartSec=2h` on the unit.
- `last_run` stamps are written once per pass and share one temp name: stamp
  each job after it runs, read-modify-write under `flock`, unique temp file.
- `anneal-sync` is gated on hai-senses' `queue.db` (`change`): drop the gate.
- `notices.json` is written in place with no lock and read as `{}` when torn:
  temp file plus `os.replace`, `flock` around the read-modify-write.
- `backfill_runs.py` is a spent one-shot (2026-09-18): delete it.

**D. Constitution, proposals, haictl, git_sync** (`machine/alignment/compose.py`,
`machine/proposals.py`, `machine/boot/haictl.py`, `machine/sync/git_sync.py`, tests)
- An unclosed code fence makes every later owner-tagged section visible to
  `unknown` (`compose.py` `select`): raise `ComposeError`.
- Approving a branch proposal merges into whatever is checked out
  (`proposals.approve`): refuse unless HEAD is `change["base"]`.
- `haictl`: `surface_tmux_at_risk` is exported but undefined, and the docstring
  promises a guard that does not exist: remove both. `STOP_ORDER` gains
  `hai-aw-sync`, `hai-tuwunel`, `hai-cinny`, `hai-cinny-other`.
- `git_sync.texting()` lets `TimeoutExpired`/`OSError` abort the whole tick:
  return a failed result instead.
- A merge refused over a peer's staged file reads as a critical conflict: a
  distinct, non-critical report for git's "local changes would be overwritten".

**E. Prospects and the dream tick** (`background/prospect_news.py`,
`prospect_event.py`, `prospect_sources.py`, `dream_tick.py`, tests)
- News titles and event history break out of the `<<< >>>` fence: escape `>>>`
  as `prospect_event_pick.score` does.
- `article()` fetches private and loopback hosts: refuse them before fetching
  (hai-research's `_check_public` is the reference; hai-os python cannot
  import that venv, so the check is restated or the subprocess calls
  `hai_research.fetch` instead of trafilatura directly).
- An event the model did not score is lost, because `last_hash` is saved
  anyway: save it only when every candidate from that source was scored.
- `IncompleteRead` (an `HTTPException`) escapes every fetch's except tuple.
- A `CostCeilingReached` tick still advances `last_tick_at`, so reflection skips
  that window's failures: advance only when the tick did not stop on budget.

**F. omp gate budget** (`machine/policy/omp_hook.js`, its tests)
- Resume, decide, the pane calls and the last poll add up to about 39 s against
  omp's 30 s handler ceiling, after which omp runs the tool ungated: one start
  time, every call and the wait capped at the time left under 25 s.

## Done

Each chunk's tests seen failing before and passing after; `./.conductor-check`
passes once all chunks are in; `hai-gateway` restarted (chunk A runs in it)
and the units reloaded (chunk C); a status section below lists the commits.

## Status (2026-10-24)

All six chunks landed on `main`, each chunk's tests seen failing before and
passing after:

- A: `9a5a09f`, `dcc57b5`, `d2bdf41`, `d6253ee`, `1293f09`; doc `3a55837`.
- B: `ef8157b`, `03d5765`, `7926df5`, `20e9316`.
- C: `99e9f46`, `2eb2d78`, `e6ecc21`, `7e67df5`, `f2c5399`; `103b839` gives
  `meeting-inbox` a 3 h timeout (it ran 1226 s at most in `runs.jsonl`, and a
  backlog runs longer) and the unit `TimeoutStartSec=6h` instead of 2 h.
- D: `75d8e4e`, `cc71c48`, `56d1bc9`, `c904c79`, `019f455`, `41cb21a`.
- E: `fb90a0b`, `e2ce743`, `2eb4249`, `1b002dc`, `eb6aadd`; `6511bcd` defangs
  the event listing in `prospect_event_pick` too.
- F: `3a7ea7a`.

The first full gate after the chunks ran 1395 passed, 2 failed: both in
`test_anneal_sync.py`, because anneal-memory 1.0.1 (installed the same day)
refuses to overwrite an export file. `1a57458` fixes the test helper; the
job itself exports into a fresh temp directory and was unaffected. Units
reloaded (`hai-scheduler` shows `TimeoutStartUSec=6h`) and `hai-gateway`
restarted with no plugin import error in its journal.

## Open

- **Bench of hai-os tasks cannot pass its own gate in the sandbox.**
  `.conductor-check` names the engine interpreter by an absolute home path,
  which the sandbox's throwaway HOME hides. Owner's call: bind that path
  read-only, or grade hai-os another way. `bench-slice` is disabled meanwhile.
- **Egress allowlist is nominal.** `sandbox.py` takes an allowlist but nothing
  filters by host; a sandboxed grade has the open network. What holds is the
  restricted mounts and a token-free environment. Files inside a mounted
  sibling (other than `.env*`) stay readable.
- **Git clean filters.** A candidate that writes `filter.<x>.clean` into its
  copy's `.git/config` plus a `.gitattributes` still runs code on the host's
  `git add` in bench grading. The coding lane avoids it while the agent cannot
  write the main checkout's `.git`.
- **Sidecars, same defects:** hai-context `memory/sections.py` leaks past an
  unclosed fence; hai-research `_check_public` admits 100.64.0.0/10; hai-surface
  `jobs.py` Stop signals only the pid.
- **Smaller:** `notify.notice` holds its lock while sending (up to about 13 s);
  `omp_hook.js`'s closing pane call is uncapped (worst case about 27 s, under
  omp's 30 s); the non-watched `subprocess.run` fallback in `run_claude` and
  `run_step` kills only the child; the `code` tool files no proposal;
  `git_sync`'s clash pre-check still reports a peer's present edit as critical;
  uv's Python download from GitHub fails inside the bench sandbox.
