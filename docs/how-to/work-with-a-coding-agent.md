# How to work on Pronis with a coding agent

This composition ships the configuration a coding agent needs: instructions layered per area, and the box's own memoryfield offered over MCP so the agent can search what is already installed instead of guessing. It is written for Claude Code; only the file names are specific to it.

You need a checkout of `pronis` with its sidecars beside it, and the agent started from the composition root.

## 1. Let the instruction files load

`CLAUDE.md` at the root holds what is true everywhere: the venv the Python runs on, the memory tiers, the engine's gates, and the rules for commits and tests. It is loaded at the start of every session.

Each area carries its own file (`surface/`, `context/`, `voice/`, `research/`, `machine/`, `background/`), and Claude Code loads one only when it reads a file in that directory. A session touching the cockpit never pays for the voice rules, which keeps the root file short enough to read.

The root file imports `machine/alignment/ENGINEERING.md`, the rules every coding agent here works under. Its general sections hold for any software, and the sections ending in "in this system" only for work on Pronis. The coding lane hands its agents the general ones, and adds the others when the repository it works in is Pronis, a sidecar or an addon. To build something separate by the same rules, give it its own folder and put `@~/.local/share/pronis/root/machine/alignment/ENGINEERING.md` in its `CLAUDE.md`: Claude Code asks once to allow the import, since the file is outside that folder, and then an agent started there gets these rules without the rest of this repository's instructions. `WHERE.md` says which directory owns what.

Nothing to run. To confirm what loaded, `/context` lists the memory files in play.

## 1b. Accept the plugins

`.claude/settings.json` names the plugins this repository is worked with: `dev` (the writing-code process, commits, handoffs) from the `kit` marketplace in `memoryfield/`, `ponytail` (the smallest change that works), `caveman` (terse replies) and `context7` (current library docs). The first session after you trust the folder adds the marketplaces; `/plugin` shows the plugins and installs any that are not yet there.

To turn one off for yourself only, set it to `false` under `enabledPlugins` in `.claude/settings.local.json`, which is never committed.

## 2. Approve the memoryfield server

`.mcp.json` at the root declares one server, `hai-memory`, which hands the memoryfield to the agent as three tools: `memory_search`, `memory_read` and `memory_write`. A project-scoped server is not trusted automatically: the first session in this directory asks you to approve it, and `claude mcp list` shows it as `✔ Connected` once you have.

Both paths in the file are written from `${HOME}`, which Claude Code expands, so the same file works on every box with nothing to export:

| what | path |
| --- | --- |
| the `hai-memory` entry point, installed by `uv sync` in `context` | `${HOME}/.local/share/pronis/root/context/.venv/bin/pronis-memory` |
| the pages directory, synced across boxes, passed as `PRONIS_MEMORYFIELD_ROOT` | `${HOME}/.local/share/pronis/root/.hai-shared/memoryfield` |
| the shared learned pages, a git checkout of `memoryfield`, passed as `PRONIS_MEMORYFIELD_SHARED_ROOT` | `${HOME}/.local/share/pronis/root/memoryfield` |

`~/.local/share/pronis/root` is a link to the composition root wherever it is checked out, made by `install.sh` and by every sync pass. Every systemd unit names the same link (`%h/.local/share/pronis/root`).

The disposable vector index is a separate, per-box setting that the code itself defaults (`PRONIS_MEMORYFIELD_INDEX_ROOT`, unset by default, falling back to `~/.local/state/pronis/memoryfield`) rather than a path in this file. It must never sync, so nothing here names it.

The command has no `PRONIS_MEMORY_BIN` override in front of it. An override cannot sit alongside `${HOME}`, because Claude Code does not expand a variable nested in a `:-` default: `${X:-${HOME}/y}` reaches the spawn as `${X}/y}` and the server never connects. `claude mcp list` is where to look when the server does not connect.

## 3. Fill the field on a new box

Pages sync across both boxes, so a fresh box may already see the other one's pages once Syncthing has caught up. Nothing describes _this_ box (its own repos, its own installed tools) until it seeds its own. One command writes them all:

```sh
context/.venv/bin/pronis-memory seed
```

It writes a page per Claude Code skill, per repository (nested ones included), per installed tool and per script, and takes a few seconds. It needs the embedding model running (`systemctl --user start pronis-llama-embed.service`), because a page is indexed by meaning rather than by its words. With the embedder down, seeding fails rather than writing unsearchable pages.

Re-run it when you install a skill, clone a repo or add a tool. Pages you or the agent wrote by hand carry no `generated_by` marker and are never overwritten.

`context/README.md` documents the tier and both commands as reference.

## 4. Leave the continuity to anneal

The agent's cross-session memory is anneal, not the memoryfield: episodes recorded as the work happens, compressed into one continuity file per wrap at the end of a session. The two are separate on purpose: the memoryfield answers _what is on this box_, anneal answers _what happened and what we decided_.

This composition runs its own anneal store under `~/.local/state/pronis/anneal`, named to the engine by `PRONIS_ANNEAL_MCP_COMMAND` on `pronis-gateway.service`. If you also run anneal for yourself, keep the two stores apart. Never point a second process at either file while a server holds it: two servers on one SQLite file unlink each other's write-ahead log, and both keep reporting success.

## 5. Write the right thing in the right place

Three destinations. Mixing them is how each one rots:

- **An instruction** (how work here must be done) goes in the `CLAUDE.md` of the area it governs. One rule per bullet, no reasoning.
- **A fact about this box** (a measured number, a seam that differs from its documentation) goes in the memoryfield, through `memory_write`.
- **A decision** (a call that was weighed, with what it rejected) goes in `DECISIONS.md`, and the reasoning goes there rather than in an instruction file.

## Technical details

**2. Approve the memoryfield server.** The pages directory is synced across boxes (D.35). The shared learned pages are a git checkout of `memoryfield` (D.52). An earlier version of the command carried a `PRONIS_MEMORY_BIN` override with one author's home as its default.

**3. Fill the field on a new box.** Pages sync across both boxes (D.35).
