# HAI OS anywhere, and omp installed from the cockpit

Status: agreed by the owner 2026-11-11. Each chunk is ticked as it lands; the file is deleted when the plan is done.

## The goal

A second box (hai-vm) opened the omp-hai tab as an empty window: omp was not installed where the cockpit looks, and nothing said so. The owner asked for three things:

- HAI OS works from any checkout location, not only `~/Documents/GitHub/hai-os`.
- The cockpit looks for omp in more of the places it gets installed.
- Clicking an omp launcher on a box without omp offers to install it.

Already landed (2026-11-11): a launcher whose program is missing is refused with "… is not installed on this computer" in the tab (hai-surface `2511466`), and `install.sh` warns when omp is missing (hai-os `0cb8ca0`).

## Decisions behind it

- The root is reached through one stable link, `~/.local/share/hai/root`, pointing at wherever the checkout is (owner's choice, 2026-11-11). Every tracked path names the link. Units stay symlinks into the checkout, so a pull still updates them. Rejected: units rendered from templates (they become copies git_sync must re-render), and a link at the old `~/Documents/GitHub/hai-os` place (keeps the old path as the one everything names).
- The link reaches every box before any path names it. The git_sync pass that pulls a change runs the old git_sync code, which restarts every stale unit straight away: had the units and the link arrived together, every unit on a box would restart onto a path that does not exist yet. So the link lands first (chunk 3) and the sweep (chunk 4) only once the owner's boxes carry it.
- omp is a companion app, not a sidecar: sidecars are the `hai-*` repos, and companions (`machine/install/companions.py`) are the pinned third-party programs the setup card offers. omp's GitHub release ships a single static binary per platform, so the row downloads `omp-linux-x64` into `~/.local/bin/omp` with its sha256 pinned; no bun is needed. Pinned at v18.18.1, the version this box's omp hook tests passed against (2026-11-08).

## Chunks

### 1. omp as a companion, found in more places — done 2026-11-11 (hai-os `6a8b249`; hai-surface `USER_BIN` lands with chunk 2)

- `machine/install/companions.py`: an `omp` row (release `v18.18.1`, `omp-linux-x64`, sha256 `2a75e16550676783b3bc8be0e06513478dd5881efc647954642ab30db8f9be06`, dest `.local/bin/omp`, unpack `file`); detect `which:omp`, `.bun/bin/omp`, `.local/bin/omp`, `.local/share/mise/shims/omp`, `.npm-global/bin/omp`.
- `hai-surface/src/hai_surface/terminals/tmux.py` `USER_BIN`: add `~/.local/share/mise/shims` and `~/.npm-global/bin`.
- `machine/install/install.sh` omp check: the same directories.
- Done when: `companions.py` lists omp with the right detect; a tab test finds a program placed in a fake mise shims directory; install tests green.

### 2. The cockpit offers to install omp — done 2026-11-11 (hai-surface `2e40ae4`; its cockpit leg passed with audio output faked, this box's PipeWire being wedged)

- `hai-surface/src/hai_surface/terminals/tmux.py`: the missing-program refusal names the companion that provides it (`omp` for the omp launchers), and the tab's error frame carries it as `install`.
- `hai-surface/cockpit/terminal.js`: an error frame with `install` shows an "Install omp" button in the tab; a click ticks the companion through the existing `setup.companions` message (keeping the ids already ticked) and the existing flow opens the `companions` tab.
- `docs/terminal.md` describes the button.
- Done when: a unit test sees `install: "omp"` on the refusal frame; a cockpit check clicks the button and sees `setup.companions` sent with omp added; the gate passes.

### 3. The root link, everywhere — done 2026-11-11 (hai-os `3ab8290`; the link exists on this box, made by the unit's `ExecStartPre`)

- `machine/install/install.sh` and `machine/sync/git_sync.py` (at the start of `main`) create or repoint `~/.local/share/hai/root` to their own checkout, atomically (temp link, then rename).
- `machine/boot/units/hai-git-sync.service`: `ExecStartPre` creates the link from the unit file's own resolved path, so a box whose git_sync is stuck on old code still gets it.
- `machine/boot/install.sh`: the location warning goes; it creates the link instead.
- Done when: a test runs `git_sync.ensure_root_link` against a temp home and sees the link point at the root, also over a stale one; the link exists on this box; the gate passes.

### 4. Every tracked path names the link (any time after chunk 3)

- No box needs a manual step. A box that pulls chunks 3 and 4 in one pass has its units restarted onto a missing link by the old git_sync code. On the next tick (at most 15 min), the git-sync unit's `ExecStartPre` makes the link, and the heal step below restarts the failed units. Re-running `install.sh` fixes it at once. For this to work, the git-sync unit's `WorkingDirectory` stays `%h` in the sweep.

- Sweep `%h/Documents/GitHub/hai-os`, `${HOME}/Documents/GitHub/hai-os` and `~/Documents/GitHub/hai-os` to the link in units, `.mcp.json`, `terminals.toml`, hai-surface config defaults, scripts, tests and docs. Paths to other repositories (`llama.cpp`, `nexus`) are not part of it.
- git_sync heals a box that pulled 3 and 4 in one pass: after creating a missing link it reloads systemd and starts the `hai-*` units that failed.
- Done when: a test runs one pass that pulls both chunks with no link present, then the next tick, and sees the units healthy; `git grep "Documents/GitHub/hai-os"` finds only history (DECISIONS, PROGRESS, plans); every repo's gate passes; the running units on this box are restarted onto the link and healthy.
