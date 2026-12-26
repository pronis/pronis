# Shared memory as an addon, on by default

Started 2026-12-26. Shape settled by the owner on 2026-12-26 (see "Settled" below); it becomes a `DECISIONS.md` entry that amends D.152 ("memory is core") in chunk 6. Each chunk is ticked here as it lands.

## Why

The owner, 2026-12-26: the memoryfield should be an addon, probably together with the anneal memory system, optional but on by default. The reason that matters most for other people: the memoryfield's learned pages are pushed to every box that shares its repository (D.52, D.185), and today a person who does not want what their agent learns to reach other boxes has no switch for it. Anneal is already half optional (a companion app the Marketplace installs), but core assumes it is there: the gateway starts it, the dream wraps it, and the memory backend routes episodes to it.

## What "memoryfield" means today

The word covers three things, and only some of them fit an addon:

1. **The box's own page index** (`PRONIS_MEMORYFIELD_ROOT`, `.hai-shared/memoryfield`): pages the box generates about itself (a page per skill, repo and script, `skill_seed.py`, `code_seed.py`), embedded through `pronis-llama-embed`, searched by Talk before it sends an agent (D.206) and by the coding lane when it picks a skill. It never leaves the box. This is the memory slot's core tier and, we propose, stays core.
2. **The shared pages** (`PRONIS_MEMORYFIELD_SHARED_ROOT`, the `memoryfield` checkout, a private repository): pages agents learn (`memory_write`, `remember`) that cross boxes through git_sync (`PUSHED`, `CLONED`), the evening review of a page from another box (PR #12) and the proposals cards. This is the part with a reason to switch off.
3. **The coding agents' kit** (`memoryfield/claude/`, `memoryfield/plugins/`): the rules, hooks and skills Claude Code loads (D.25, D.56). It travels in the same repository but serves the coding agent, not the engine.

Anneal is one thing: the episodic tier of the `composite` memory backend (`context/src/context/memory/anneal_backend.py`), the store the gateway opens (`PRONIS_ANNEAL_MCP_COMMAND` in `pronis-gateway.service`, its `ExecStartPre` init), the hourly wrap and the dream's wrap (`background/dream_tick.py`, `dream_wrap.py`), `anneal-sync` between a client laptop and its server, the doctor row and Claude Code's MCP entry (`machine/install/claude_mcp.py`).

## Shape

- **One addon, `memory`, named "Shared memory" on its card, on by default (`default = true`, `adopts_all = true`, `from_core = true`)**, so every box that has it keeps it and is told once that it is now an addon. It carries part 2 (the shared pages and their sync) and anneal. Its `path` points into a core repo (as the morning brief does), so no repository moves: we propose `context/addons/memory` for the manifest, since both backends live in context.
- **Part 1 stays core.** Without the addon, the engine still has the sqlite document tier and the box's own page index, so Talk's lookup and the lane's skill choice keep working; only learned pages and episodes stop.
- **Part 3 is left out of this plan.** The coding agents' kit is distributed with the memoryfield today, but a box that switches shared memory off still wants its Claude Code rules. Moving the kit to its own repository is its own question (it also touches the open question of how contributors receive the `pull-requests` skill).
- **What switching off means, said on the card:** nothing is deleted. Learned pages already written and the anneal store stay on disk; the engine stops writing and reading them, git_sync stops pushing the box's pages, and switching back on picks them up again.

## Chunks

Each chunk lands with its tests and is checked on this box before the next starts.

1. **The backend runs with tiers missing.** `composite` builds from the tiers the enabled set provides: sqlite and the local page index always, anneal and the shared pages only while the addon is on. Files: `context/src/context/memory/composite.py`, `plugin.py`, `memoryfield.py` (the shared root becomes optional), `machine/install/engine_config.py` (the memory keys come from the addon's contributions). Done: with the addon off, a Talk turn, a `memory_write` and a `remember` each answer without an error and say plainly that learned memory is off; with it on, nothing changes (the existing memory tests pass untouched).
2. **The manifest and catalogue row.** `addon.toml` with `[engine]` (the anneal and shared-memoryfield plugins), `[units]` if the anneal serve moves out of the gateway unit, `[jobs]` (the hourly anneal wrap, `anneal-sync`), `[[doctor]]` (the anneal row), `[install]` (the store's init, today the gateway's `ExecStartPre`), `requires.apps = ["anneal"]`. Files: `machine/addons/catalogue.toml`, the new manifest, `background/jobs.toml` (the jobs move out), `machine/boot/units/pronis-gateway.service`. Done: `addons.py contributions` lists it on a fresh box; `test_seams.py`'s zero-addon tests pass with the jobs gone from core.
3. **git_sync follows the switch.** `PUSHED` and `CLONED` read the enabled set: with the addon off, the box neither pushes nor clones the shared pages. Files: `machine/sync/git_sync.py`, `machine/install/setup_state.py` (the "shared memoryfield" step only while on). Done: a dry run with the addon off names no memoryfield push; on, the same as today.
4. **The dream and the proposals follow the switch.** The dream skips its anneal wrap and says why; the cockpit's proposals and the evening review show no shared-page cards. Files: `background/dream_tick.py`, `dream_wrap.py`, `surface/src/surface/proposals.py`, `surface/cockpit/proposals.js`. Done: a dream run with the addon off ends green with a line saying memory is off.
5. **Claude Code's entry.** `claude_mcp.py` points the anneal MCP entry only while the addon is on; it never removes an entry the person added. Done: the install's dry run shows no change on a box with the addon on.
6. **Docs and decision.** `docs/memory.md` and the memory hub say what is core and what is the addon; `docs/marketplace.md` names it; the blueprint's memory slot lists the addon; a `DECISIONS.md` entry amends D.152. Done: the library's tests pass, and the `?` page of the memory panel describes both states.

## How it breaks (each a test or a named skip)

- A box on the previous release pulls the addon's catalogue row before the code that reads it: `adopts_all` keeps it on, and core's memory keys stay until chunk 1's code is there (the row and the code land in one pull request).
- A box whose `~/.config/pronis/addons` file predates the row: adoption adds `memory` to it (the existing `adopts_all` path, tested in `test_addons.py`).
- A public box, where the private `memoryfield` repository cannot be cloned (it is in `companions.UNPUBLISHED`): to check what git_sync's `CLONED` does there today before chunk 3; the addon may need its shared pages to come from a repository the person names.
- A running dream or Talk turn while the addon is switched off: the switch goes through `apply.sh`, which asks before restarting the gateway; a turn cut off retries (the restart rule in `ENGINEERING.md`).
- A second box sharing the pages, with the addon off on one box only: the other keeps pushing; the one that is off simply stops pulling and pushing.

## Settled (owner, 2026-12-26)

1. **One addon** for the shared pages and anneal. Choosing which parts of an addon to switch on is a later, general feature of the addon system, tracked in its own issue, not something this addon builds for itself.
2. **The card is named "Shared memory".**
3. **Off stops anneal too.** With the addon off (or never on), the gateway does not start the anneal store, the dream does not wrap it, and Claude Code gets no anneal entry from the install. A person who wants anneal off in Claude Code alone can already remove its MCP entry; the addon switch covers the engine's own uses as well.
