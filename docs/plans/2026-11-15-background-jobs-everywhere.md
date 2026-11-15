# Every scheduled job in the Background panel

Owner's ask (2026-11-15): git sync runs on its own systemd timer and never shows in the Background panel. Every regular job on the box should show there; a person (and an agent) should be able to add a job that runs a command or a prompt regularly; and a check should catch a job that runs on the box but is missing from the panel.

## Shape

Three kinds of row in the Background panel, all read from `background/jobs.toml` with `jobs.local.toml` merged over it:

1. **Script job** (what exists): `repo` + `entrypoint`, run by `background/runner.py` on `hai-scheduler.timer`'s pass.
2. **Timer job**: `timer = "hai-git-sync.timer"`. systemd runs it, the runner skips it. The panel shows the timer's last and next fire and the service's last result, Run now starts the service, Stop stops it. git sync stays on systemd, not on the runner: it restarts units (the scheduler among them) and needs its own cadence; inside a runner pass it would kill the pass it runs in.
3. **Custom job**, defined wholly in this box's `jobs.local.toml`:
   - `command = "..."`: run by `/bin/sh -c` in `folder` (default the home folder);
   - `prompt = "..."` + `model` (a tier): run by `background/prompt_job.py` through `coder.run_tier`, so caps and the run ledger apply; read-only unless `edits = true`; the answer goes to an Activity notice and to `~/.local/state/hai/jobs/answers/<id>.md`. Gates, `start`, `min_interval`, `enabled`, priority work as for script jobs.

Adding:

- **Panel**: an "Add a job" form (name, what it does, command or prompt, model, folder, from, every, gates). Edit and Remove on custom rows. Sent as `jobs.add` / `jobs.remove`, cockpit principal only: whoever can add a job chooses what the box executes, so an agent's surface token may not.
- **CLI** for agents and terminals: `hai-surface/.venv/bin/python -m hai_surface.jobs add ...`, the same validation (`jobs.add`).
- No engine tool: a model adding a command job would be a prompt injection's way to persist. Revisit with an always-ask card if wanted.

The check:

- **Live**: `jobs.read` lists `unlisted`: every user timer whose unit file is under `~/.config/systemd/user` (installed by the owner or HAI OS, not by the distribution) and that no job names, minus `hai-scheduler.timer` (the panel's own driver, shown as the header line). The panel shows them under "Not in this list" with an Add button that writes a timer entry to `jobs.local.toml`.
- **Repo**: a test enumerates `machine/boot/units/*.timer` and fails on any timer no `jobs.toml` entry names.

## Chunks

1. **hai-os runner** — `background/trust.py` (`load_jobs_table` keeps overlay-only `command`/`prompt`/`timer` entries), `background/runner.py` (`Job.argv`, custom jobs, timer jobs skipped), `background/prompt_job.py`, `background/jobs.toml` (git-sync, tiiny-login entries), `background/test_runner.py`, timer property test. Done: suite green, `runner.py` pass on this box lists the new jobs.
2. **hai-surface backend** — `src/hai_surface/jobs.py` (`read` returns timer rows, custom rows, `unlisted`, scheduler line; `add`, `remove`, timer start/stop; CLI), `handlers/library.py` (`jobs.add`, `jobs.remove`, cockpit only), `tests/test_jobs.py`. Done: tests green, a live `jobs.read` on this box shows git-sync with real times and loci-deploy unlisted.
3. **Panel** — `cockpit/jobs.js`, its CSS, the selftest fake and a leg that adds a command job, sees the timer section and the unlisted row. Done: cockpit gate green, a screenshot of the panel on the running cockpit.
4. **Docs** — `docs/background.md` as the panel's `?` page, `docs/dreaming.md` points to it, DECISIONS entry. This box's own `jobs.local.toml`: loci-deploy and forgejo-backup added through the panel's Add.

## Not in scope

- An on/off switch on timer rows: `install.sh` re-enables HAI OS timers, so a switch would be undone; box-local timers are switched with `systemctl --user`.
- Long-running services (pod-meetings, aw-sync): not periodic jobs; the status page covers services.
- crontab and Claude Code scheduled tasks: none on this box.

## State (2026-11-15, 12:40): done

Committed: hai-surface 62aa35a and f787784 (timer status wraps rather than cutting "next in"), hai-os 6378544. hai-surface suite 2131 passed; the cockpit gate fails only the terminal "+ form" leg, which fails identically at clean HEAD. A headless render of this box's live `jobs.read` view shows the runner line with Add a job and the four timer rows with real times; `unlisted` is empty. CLI page in the memoryfield (`scripts/hai-surface`).

## State (2026-11-15, 12:30)

Chunks 1–4 are written, uncommitted, in hai-os and hai-surface. Verified: hai-os `background/` suite 685 passed (plus `test_prompt_job.py`, 3); hai-surface `test_jobs`, `test_gateway`, `test_library`, `test_dreamfile` 400 passed; a live `prompt_job.py` run on `ctx-any-local` answered from the named file; `python -m hai_surface.jobs list` on this box shows git-sync, tiiny-login, website (loci-deploy.timer) and forgejo-backup, with `unlisted` empty. The cockpit gate passed every jobs leg and failed later on the terminal "+ form" leg; a run at clean HEAD (worktree) decides whether that failure predates this change. Left: commit both repos, restart hai-surface, screenshot the live Background panel.

## Follow-up (2026-11-15, evening): git sync controlled from the panel, box timers as panel jobs (D.138)

Owner's ask: git sync fully controllable from the panel, and the website and Forgejo backup working like the other jobs there. He picked "timer + panel settings" over moving git sync into the runner.

- **hai-surface** `jobs.py`: a timer job whose shipped entry names `every` takes `{job, enabled?, every?}` on `jobs.save`; written to `jobs.local.toml`, applied as `~/.config/systemd/user/<timer>.d/50-hai-panel.conf` (off: a never-met `ConditionPathExists=`; period: `OnCalendar=` override from `TIMER_EVERY`), then daemon-reload and enable+restart or stop. `jobs.read` adds `enabled`/`every` on timer rows and `timer_every`. `cockpit/jobs.js`: switch and period picker on such a row. Tests in `tests/test_jobs.py`, a cockpit selftest leg.
- **hai-os** `background/jobs.toml`: `every = "15m"` on git-sync. `docs/background.md`, D.138.
- **This box**: `website` and `forgejo-backup` rewritten in `jobs.local.toml` as command jobs (website from 13:00 every 20h with the DNS/keyring wait and a notify-send on failure; backup every 1d); their five unit files moved to `~/.local/state/hai/retired-units/` after `disable --now`. loci `CLAUDE.md` and the Tailscale how-to updated.
