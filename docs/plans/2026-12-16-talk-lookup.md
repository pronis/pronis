# Talk looks things up before it sends an agent

Owner, 2026-12-16. Built on the branches `talk-lookup` (pronis) and `script-pages` (context), which merge together.

## Why

Talk's model had no way to search the memoryfield, the notes agents keep for themselves. A review of its 65 `code` calls from 2026-11-12 to 2026-12-14 found no job that rebuilt existing code. The waste was elsewhere: about 8 calls named a wrong folder, about 7 sent an agent for something a chat tool does directly, and about 5 asked again for an answer already given. The counts come from reading the approval cards by hand.

## What changes

1. **`docs` also searches the memoryfield.** One query returns the best documentation sections, then the best notes. Each result is labelled "documentation" or "agent's note" with its date, and the reply says documentation wins when they disagree. `page` also opens one note whole, by the id a result showed. Skill pages are left out, and so are notes under the memoryfield's own similarity floor. It stays one tool, because the model already has about 50. Only the owner's own turns see notes; anyone else gets documentation alone.
2. **A wrong folder is answered with the right one.** When `cwd` does not exist, the refusal names the repositories whose name appears in the task or in the path given. A folder that exists is never refused because the task mentions another repository.
3. **A repeated question returns its earlier answer.** This covers the `ask` runner only. When the same task (case and spacing ignored, at least 40 characters) in the same folder was answered in the last 24 hours, `precheck` refuses, gives that answer with its age, and says that `again: true` runs it afresh. No approval card is shown for the repeat. `act`, `lane` and terminal tabs do work rather than answer, so they are never skipped.
4. **An `ask` run starts with the matching notes.** Up to three notes go in the wrapper text around the task, marked as reference data and not instructions. `act` gets none, because it has full access and a note can come from another person's box. A terminal tab gets none, because the text that starts it must be exactly the text the owner approved.
5. **The `code` description names the tools to use instead**, for what chat already does: `recent_commits`, `mail`, `myst_status`, `vault_find`, `docs`. This is a prompt line, not a check: guessing it in code from the task's words would refuse real jobs.
6. **Script pages are generated from docstrings (context).** `code_seed` reads each script's own docstring (Python) or opening comment (shell) in `machine/scripts`, `machine/evals`, `background/` and each sidecar's `scripts/`, and in `~/.claude/scripts` where its hand-kept table has no entry. `git_sync` seeds again after a pull that changed one of those scripts. The 33 hand-written pages in `memoryfield/pages/scripts` are deleted once the generated ones are found by search.

## How it can break, each a test or a named skip

- The embedder or `pronis-memory` is down, slow or missing: `docs` still answers from documentation and says the notes could not be read; `precheck` and `ask` carry on without notes. Every call has a timeout.
- No note matches: the reply says so, and says that does not mean none exists.
- A short or vague task ("look into it") repeated: never treated as a repeat.
- A repeated question whose first run failed, was cut off or is older than 24 hours: it runs.
- A note id that is a path (`../`), absent, or a skill page: refused.
- A request from someone other than the owner: no notes, no stored answers.
- A script with no docstring, a syntax error, or not UTF-8: skipped or described as undocumented, and the seed goes on.
- A box on the previous release: pages are generated at the next pull or install; nothing is deleted on it but what the memoryfield itself removes.
- Seeding beside a running gateway or a second seed.

## Order

Context and pronis are built, reviewed and merged together. Then the seed runs on this box, a search shows generated pages, and only then are the 33 pages deleted.
