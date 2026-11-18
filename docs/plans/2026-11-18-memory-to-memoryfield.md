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

1. **Root `CLAUDE.md` to sub-repos.** Files: `CLAUDE.md`, `hai-context/CLAUDE.md`, `machine/CLAUDE.md`, new `hai-texting/CLAUDE.md`. Move the hai-context restart wait, the door test-harness login and the guest-app `/agent/` door test to hai-context; the cargo install-test note and the failed lane cell to machine; the `texting_synced` dependency rule to hai-texting. Drop the root's `keys()` half, which `machine/CLAUDE.md` already states. Done: each moved line appears exactly once across the files, the root is smaller, each repo committed.
2. **Triage.** Output: a TSV beside the Claude memory (`memory/.triage.tsv`, untracked, since file names can name people) classing each of the 210 memory files as `keep`, `drop-dup <CLAUDE.md>` (already stated there), `claude-md <path>` (an instruction) or `page <category>`. Done: every file has one row, a hand-checked sample of 20 agrees.
3. **Migration, one sub-chunk per category** (surface, guest app, context, engine, model boxes, desktop facts that are not personal). Each writes or merges pages, then deletes the moved files and their index lines. Done: pages read back, `MEMORY.md` lines gone, `memory_search` finds a sample fact by plain words.
4. **`hai-surface/CLAUDE.md` (41.8 KB).** Same split: facts to pages, instructions kept. Done: the file is under 15 KB and every removed line is on a page or was a duplicate.

## State

- 2026-11-18: plan written; `pack-up.md` exclusion landed (`3c7d9b0`).
