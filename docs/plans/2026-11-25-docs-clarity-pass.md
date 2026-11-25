# Documentation clarity pass

The owner asked for every live hai-os documentation page to read clearly and concisely, with no AI slop. Scope (his choice, 2026-11-25): `docs/*.md`, `docs/how-to/`, `docs/tutorials/` and the root guides `README.md`, `WHERE.md`, `SYSTEM.md`, `RULES.md`, `COLLABORATING.md`. Out of scope: `DECISIONS.md`, `PROGRESS.md`, `REPORT.md`, `BATCH.md`, `docs/plans/`, `docs/research/` (dated records), the memoryfield (written only through `memory_write`), the sidecars' docs, `docs/ARCHITECTURE.template.md` (a template), and `docs/marketplace.md` (a peer session had it mid-edit).

## Constraints every chunk keeps

- Every fact stays: behaviour, defaults, numbers, commands, paths, file names, D-numbers, link targets, code blocks. Shorter wording, never less information.
- Each page's elements go in reading order (added at the owner's request): what the thing is and why, the common use, options and details, then edge cases, limits and troubleshooting; a how-to's steps in the order they are run; a hub's links in reading order. Whole sections move with their content.
- Headings keep their exact text and level: links point at their anchors, and `machine/system/test_system_docs.py` asserts `docs/terminal.md`'s "The terminal / What each launcher starts".
- `docs/ARCHITECTURE.md` keeps its "What it owns", "Contract" and "How it enters OpenJarvis" sections (`test_system_map.py`).
- One line per paragraph or bullet: prettier 3.9.10 with `proseWrap: never` gates every repo.
- Each page is written for a reader arriving cold: the concept first, full sentences, no names of people.

## Chunks

Each chunk runs as one Sonnet subagent in its own worktree. Done-check per chunk: the diff read in full against the original for lost or changed facts, `npx -y prettier@3.9.10 --check` on its files, then `machine/system/test_doc_links.py`, `test_system_docs.py` and `test_system_map.py` once all chunks have landed.

| Chunk | Files |
| --- | --- |
| A | `docs/talk.md`, `docs/models.md`, `docs/talk-and-models.md` |
| B | `docs/coding-lane.md`, `docs/agents-and-coding.md`, `docs/run-ledger.md`, `docs/background.md`, `docs/local-model.md`, `docs/how-to/work-on-hai-os-with-a-coding-agent.md`, `docs/how-to/give-a-panel-text-from-the-local-model.md`, `docs/how-to/clear-a-new-model.md` |
| C | `docs/sharing.md`, `docs/how-to/share-hai-os-over-tailscale.md` |
| D | `docs/morning.md`, `docs/your-day.md`, `docs/calendars.md`, `docs/inbox.md`, `docs/mail.md`, `docs/how-to/connect-google.md` |
| E | `docs/identity.md`, `docs/trust.md`, `docs/memory.md`, `docs/memory-and-learning.md`, `docs/learning.md`, `docs/dreaming.md` |
| F | `docs/notifications.md`, `docs/terminal.md`, `docs/windows.md`, `docs/the-box.md` |
| G | `docs/messages.md`, `docs/jarvis-mentions.md`, `docs/messaging.md`, `docs/how-to/how-to-connect-your-messaging-apps.md`, `docs/records.md`, `docs/research.md` |
| H | `docs/surface.md`, `docs/addons.md`, `docs/tutorials/first-box.md`, `docs/how-to/run-hai-os-in-a-vm.md`, `docs/how-to/back-up-and-restore.md`, `docs/how-to/find-out-what-is-broken.md`, `docs/how-to/pool-laptops.md`, `docs/how-to/README.md` |
| I | `README.md`, `WHERE.md`, `SYSTEM.md`, `RULES.md`, `COLLABORATING.md`, `docs/ARCHITECTURE.md` |
