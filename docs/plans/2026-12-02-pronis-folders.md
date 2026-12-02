# Folder and directory names say Pronis

Status: planned 2026-12-02, building chunk by chunk (D.180).

## Why

The project is Pronis (D.178 for the name, D.179 for the github.com/pronis repos), but every box still keeps it in `~/Documents/GitHub/hai-os` with sidecars named `hai-surface`, `hai-context`, …, and a new box writes its settings to `~/.config/hai`. A fresh `git clone` of `pronis/pronis` already makes a folder named `pronis`, so the names on disk now disagree with the repos.

Owner decisions, 2026-12-02:

- **Folders follow the GitHub names.** `hai-os` becomes `pronis`, each sidecar takes its GitHub name (`hai-surface` becomes `surface`, `EvolveJarvis` becomes `engine`, `hai-memoryfield` becomes `memoryfield`, …). A box that has not renamed yet is renamed by an install step, never by hand.
- **Unit names, Python package names and catalogue ids stay** (`hai-gateway.service`, `hai_surface`, the addon ids): they are identities, not what a person browses.
- **New boxes get `pronis` directories** (`~/.config/pronis`, `~/.local/share/pronis`, `~/.local/state/pronis`, `~/.cache/pronis`). An existing box keeps its `hai` directories for now.

## What holds a folder's name today (measured 2026-12-02 on the owner's first box)

- Code and docs across the 14 repos: about 2,500 lines name a checkout folder (`hai-os` 699, `hai-surface` 838, `EvolveJarvis` 580, `hai-memoryfield` 127; the rest are smaller sidecars), and about 680 lines name a `~/.config|.local|.cache/hai` path. Most are paths; some are the repo's identity, which stays.
- Outside the repos: 39 unit files in `~/.config/systemd/user` are symlinks to the physical checkout path; 52 links in `~/.claude` point into `hai-os/hai-memoryfield` (rules, skills, hooks, statusline), and `~/.claude` is shared with the second box over Syncthing, so a link that is right on one box is broken on the other while only one has renamed.
- The services reach the checkout through `~/.local/share/hai/root` (D.122), which already makes the root folder's name free for them.
- Cockpit tab working folders and job repos are stored as physical paths (`terminals.toml`, the job manifest); Claude Code keeps a project's memory under a directory named after its path (`~/.claude/projects/-home-…-hai-os`).
- Each sidecar's `pyproject.toml` path-depends on `../EvolveJarvis`, pinned in its `uv.lock`.

## Chunks

Each chunk: its files, its constraints, its done-check. Run in order; each verified before the next.

- **P0, inventory.** Classify every reference found above into: a path to a checkout folder (changes), a repo identity (stays), prose naming the folder (changes with it), a `hai` directory path (P4). Output: a table per repo appended to this plan. Done: every match of the measured patterns is in one class, and the counts add up.
- **P1, one resolver for a checkout's folder.** `machine/install/companions.py` already maps each repo to its GitHub name (`public_name`, `repo_name`); extend it with the folder of a repository on this box: its GitHub name when that folder exists, else the old one. install.sh gets the same through `companions.py`, never a second table. Every place that builds a path to a sidecar goes through it; tests run on a box laid out both ways. Done: the hai-os suite and every sidecar's gate pass on a test box with old names and on one with new names.
- **P2, the rename step.** `machine/install/rename_folders.py`, run by install.sh and by `git_sync.restart_stale` (a box that missed it heals on its next pass), idempotent. It renames each sidecar, then the root folder, and repoints what holds the old path: the root link, every unit symlink, `terminals.toml` and job repo paths, the Claude Code project directory (copied to the new path's name, the old one kept), and the `~/.claude` links (made to point through a per-box link such as `~/.local/share/hai/memoryfield`, so the shared `~/.claude` is right on both boxes whichever has renamed). It refuses while any process has its working directory inside a folder it would rename, and names those processes; the setup card shows the step until it is done. Rehearsed on a copy of a box (as the M4 rehearsal did) before this box. Done: the rehearsal box and this box run every unit from the new folders, the cockpit's tabs open there, and a second run changes nothing.
- **P3, the engine path dependency.** Each sidecar's `../EvolveJarvis` becomes `../engine`, relocked in the same change (`uv lock` in every sidecar that path-depends on it). Until every box has renamed, P2 leaves an `EvolveJarvis` symlink to `engine` so a sidecar pulled before its box renamed still syncs; this chunk removes it. Done: every sidecar's `uv sync --locked` passes with the link gone.
- **P4, new boxes get `pronis` directories.** One resolver per language for each base directory: `~/.config/pronis` when `~/.config/hai` does not exist, else `~/.config/hai` (same for share, state, cache). Units are rendered by install.sh with the box's directory instead of naming `%h/.config/hai`. Done: a fresh-box install test creates only `pronis` directories and every service starts; an existing box's paths are unchanged.
- **P5, docs and the other boxes.** `WHERE.md`, `SYSTEM.md`, every `CLAUDE.md` and docs page that names a folder; the memoryfield pages; this box's Claude memory. The second box and the collaborators' boxes rename through the setup card. Done: each box's setup card shows the step done.

## Progress

- 2026-12-02: plan written; references measured (above).
