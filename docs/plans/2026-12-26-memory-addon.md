# Shared memory as an addon, on by default

Started 2026-12-26. Shape settled by the owner on 2026-12-26 (see "Settled" below); recorded as D.215, which amends D.152 ("memory is core").

> **Changed on 2026-12-27.** The owner asked for anneal and dreaming to be off by default in the same change. They moved out of this addon into a second one, Dreaming (`background/dreaming/`), since one switch cannot be on for the pages and off for anneal. Where this plan says the addon carries anneal, read Dreaming; D.215 records the shape as built.

## Why

The owner, 2026-12-26: the memoryfield should be an addon, probably together with the anneal memory system, optional but on by default. The reason that matters most for other people: the memoryfield's learned pages are pushed to every box that shares its repository (D.52, D.185), and today a person who does not want what their agent learns to reach other boxes has no switch for it. Anneal is already half optional (a companion app the Marketplace installs), but core assumes it is there: the gateway starts it, the dream wraps it, and the memory backend routes episodes to it.

## What "memoryfield" means today

The word covers three things, and only some of them fit an addon:

1. **The box's own page index** (`PRONIS_MEMORYFIELD_ROOT`, `.hai-shared/memoryfield`): pages the box generates about itself (a page per skill, repo and script, `skill_seed.py`, `code_seed.py`), embedded through `pronis-llama-embed`, searched by Talk before it sends an agent (D.206) and by the coding lane when it picks a skill. It never leaves the box. This is the memory slot's core tier and, we propose, stays core.
2. **The shared pages** (`PRONIS_MEMORYFIELD_SHARED_ROOT`, the `memoryfield` checkout, a private repository): pages agents learn (`memory_write`, `remember`) that cross boxes through git_sync (`PUSHED`, `CLONED`), the evening review of a page from another box (PR #12) and the proposals cards. This is the part with a reason to switch off.
3. **The coding agents' kit** (`memoryfield/claude/`, `memoryfield/plugins/`): the rules, hooks and skills Claude Code loads (D.25, D.56). It travels in the same repository but serves the coding agent, not the engine.

Anneal is one thing: the episodic tier of the `composite` memory backend (`context/src/context/memory/anneal_backend.py`), the store the gateway opens (`PRONIS_ANNEAL_MCP_COMMAND` in `pronis-gateway.service`, its `ExecStartPre` init), the hourly wrap and the dream's wrap (`background/dream_tick.py`, `dream_wrap.py`), `anneal-sync` between a client laptop and its server, the doctor row and Claude Code's MCP entry (`machine/install/claude_mcp.py`).

## Shape

- **One addon, `memory`, named "Shared memory" on its card, on by default (`default`, `adopts_all`, `from_core`)**, so every box that has it keeps it and is told once that it is now an addon. It carries part 2 (the shared pages and their sync) and anneal. Its manifest is `memory/addon.toml` in this repository, beside the memory policy; the backends stay in context and ask its switch.
- **Part 1 stays core.** Without the addon the engine still has its document tier and the box's own page index, so Talk's lookup and the coding lane's skill choice keep working, and a learned page is written there.
- **Part 3 is left out.** A box that switches Shared memory off still wants its Claude Code rules, and they live in the same repository, so it is still cloned and pulled. Moving the kit to its own repository is its own question.
- **Switching off deletes nothing.** Pages and the anneal store stay on disk; a page learned while it was off is never sent afterwards (the folder it is in may still sync between the owner's own boxes).

## Chunks

All built 2026-12-27, tests in each; the decision is D.215.

1. **The switch.** `addons.switched_off` here and `pronis.addon_off` in context, the same rule over the same two files, each tested over the same states.
2. **The tiers.** context's `MemoryField` hides the shared pages and writes learned ones locally while off; `plugin.py` registers anneal last and only while on, so an anneal that is missing no longer takes the other tiers down with it.
3. **The manifest.** The catalogue row, `memory/addon.toml`, the hourly wrap's job moved to `memory/jobs.toml`, the gateway unit starting without the anneal binary, the installer not putting anneal back.
4. **The sync and the screens.** git_sync keeps the box's pages, a skill share is refused with the reason, and the doctor, the setup card and the Memory panel's figures say it is off.
5. **Docs and decision.** The addon's page, `docs/memory.md`, `docs/dreaming.md`, `docs/marketplace.md`, the blueprint's memory slot.

Dropped while building: a change to `claude_mcp.py` (it only repoints an entry the person already has, and never adds one) and moving `anneal-sync` (it carries the owner's Claude Code store, not the engine's).

## How it breaks (each a test or a named skip)

- A box pulls one repository's half first: until its sync has told it of the addon, both halves read "on", as before. Tested on both sides.
- A box whose enabled set predates the row: adoption adds `memory` before the box is marked as told. Tested on the real row.
- An older context beside this repository, with the switch already off: context would still commit pages and push them itself. The two pull requests merge in one sitting, context first, and the setup card says so on a box whose context is older. A session or engine running since before the update must be restarted once; the addon's page says so.
- A public box without the memoryfield checkout: learned pages already stay on the box, and the switch only stops anneal. Existing tests.
- A session open while the switch is flipped: the next write or read obeys. Tested; anneal waits for the engine's next restart, and the page says so.
- The addon off before anneal was ever installed: the gateway still starts. Tested.
- A second box sharing the pages, off on one only: the other is untouched. Follows from nothing being deleted; not tested across two boxes.

## Settled (owner, 2026-12-26)

1. **One addon** for the shared pages and anneal. Choosing which parts of an addon to switch on is a later, general feature of the addon system, tracked in issue #134, not something this addon builds for itself.
2. **The card is named "Shared memory".**
3. **Off stops anneal too.** With the addon off (or never on), the gateway does not start the anneal store, the dream does not wrap it, and the install does not add anneal back. A person who wants anneal off in Claude Code alone can already remove its MCP entry; the addon switch covers the engine's own uses as well.
