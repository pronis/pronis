# Lighter session start: memory to memoryfield, CLAUDE.md to its sub-repos

A hai-os session opened at 72k tokens on 2026-11-18 (measured from the session transcript's first usage row, laptop). About 9k of that is hai-os's own: the Claude memory index `MEMORY.md` (17.7 KB, 167 lines over 210 files), the root `CLAUDE.md` (7.8 KB) and `ENGINEERING.md` (3.1 KB). `pack-up.md` also loaded every session; that was fixed in hai-memoryfield `3c7d9b0`.

The root `CLAUDE.md` already says where a fact belongs: a measured number or a seam goes into a memoryfield page, which is searched on demand, and an instruction goes into the `CLAUDE.md` that governs it. Most of the Claude memory index is component facts that predate or ignored that rule. This plan moves them.

## Constraints

- A memoryfield page reaches every instance, a friend's box included: no real name, hostname, home path, account id or box-personal fact (the owner's headphones, his family's WhatsApp, the Galaxy Book's hardware) goes into one. Those stay in Claude memory.
- Pages are written only through `memory_write`, never by hand in `hai-memoryfield/`. Each page holds facts, never an instruction; an instruction found in a memory goes to the governing `CLAUDE.md`.
- Search before writing: a fact already on a page is merged with `replaces`, never written twice.
- A Claude memory file is deleted, and its `MEMORY.md` line removed, only after its page (or `CLAUDE.md` line) is read back and found to hold the fact.
- General tooling gotchas (git, uv, shell, sandbox, Claude Code) and box-local environment facts stay in Claude memory.
- `hai-surface/CLAUDE.md` is not cut in this plan's memory chunks; it is chunk 4.

## Chunks

1. **Root `CLAUDE.md` to sub-repos.** Files: `CLAUDE.md`, `hai-context/CLAUDE.md`, `machine/CLAUDE.md`, new `hai-texting/CLAUDE.md`. Only a line triggered by reading a file in a sub-repo moves; a line triggered by an action (restarting hai-context, running the gate, briefing a door test) stays at the root, since a sub-repo `CLAUDE.md` loads only when one of its files is read. Moved: the failed lane cell to machine, the `texting_synced` dependency rule to a new `hai-texting/CLAUDE.md`; the root's `keys()` line shortened, since `machine/CLAUDE.md` states it. Done: each moved line appears exactly once across the files, each repo committed.
2. **Triage.** Output: a TSV beside the Claude memory (`memory/.triage.tsv`, untracked, since file names can name people) classing each of the 210 memory files as `keep`, `drop-dup <CLAUDE.md>` (already stated there), `claude-md <path>` (an instruction) or `page <category>`. Done: every file has one row, a hand-checked sample of 20 agrees.
3. **Migration, one sub-chunk per category** (surface, guest app, context, engine, model boxes, desktop facts that are not personal). Each writes or merges pages, then deletes the moved files and their index lines. Done: pages read back, `MEMORY.md` lines gone, `memory_search` finds a sample fact by plain words.
4. **`hai-surface/CLAUDE.md` (41.8 KB).** Same split: facts to pages, instructions kept. Done: the file is under 15 KB and every removed line is on a page or was a duplicate.

## State

- 2026-11-18: plan written; `pack-up.md` exclusion landed (`3c7d9b0`). Chunk 1 done (root 7.8 to 7.3 KB). Chunk 2 done: the triage pass read descriptions only, so its 27 `drop-dup` rows were re-checked against the bodies by hand; 21 held only what a `CLAUDE.md` states and were archived to `memory/.dropped/`, plus the 2 `claude-md` rows (fixed in code since). Found on the way: `EvolveJarvis/CLAUDE.md` said the fork had no remote; fixed (`dd1a2b80`). Index 17.7 to 15.6 KB. Chunk 3 runs in three sequential batches (surface; guest app, Tiiny, llama; engine, context, omp and the rest), briefed in the session scratchpad; each writes `memory/.migrated-<batch>.tsv`, then the orchestrator reads pages back and archives the moved files.
- 2026-11-18 22:20: chunk 3 done. Batches A, B and C made 17 + 16 + 31 pages from 101 memory files (merging where several files shared a topic); page bodies were grepped for names, hostnames, box names, home paths and tailnet addresses, clean. Moved files sit in `memory/.dropped/` with `MEMORY.md` snapshots; `memory/.archive_migrated.py` removes a link from a grouped index line without the others. Index 17.7 to 7.2 KB (167 to 77 lines), 84 memory files left (tooling gotchas and box-local facts). `memory_search` finds a migrated fact by plain words. Chunk 4 next.
- 2026-11-18 22:35: chunk 4 done, hai-surface `23def65`: `CLAUDE.md` 41.8 to 13.8 KB; 18 pages (one holds the full text of rules the kept file shortens), four facts into hai-surface `docs/ARCHITECTURE.md` and hai-os `docs/` (`08b0f6b`). A script check found every backticked identifier of the old file in the new file, a page or a doc, except the private vault path. The plan is complete; not yet measured: a fresh session's starting tokens.
