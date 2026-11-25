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

## Second pass: onboarding and technical details

The owner approved two follow-ups on 2026-11-25, after reading what a newcomer meets first.

### Onboarding

- `README.md` opens on what HAI OS does for the person using it, then the way in, in order: `docs/HAI-OS.html` (what it is), `docs/tutorials/first-box.md` (a running box), and a note that installing from the owner's Forgejo needs an invite onto the tailnet. The engineering links (`SYSTEM.md`, `DECISIONS.md`, `RULES.md`, the gate, `BATCH.md`) move below that, under their present headings.
- `docs/tutorials/first-box.md`: the "Provenance" warning that steps 1, 3, 5, 7 and 8 were never executed end to end moves to the top, as a short notice under the opening paragraph, with the dated detail kept in "Provenance"; a short glossary (composition, engine, sidecar, cockpit, box, addon, tailnet, gate) goes before step 1; a new section "Your first five minutes in the cockpit" after step 8 says what the cockpit shows on first open and where the `?` pages are, every claim taken from `docs/surface.md`, `docs/marketplace.md` and `docs/talk.md`.
- The library's pointer at "Start here" is dropped (suggested by Claude, then checked): the library already opens on its first tab, How-to, whose first group is "Start here".

### Technical details

Each `?` page keeps, in its body, what a person needs to use the thing: what it does, how to use it, the settings a person changes, the commands a person runs, the limits and failures a person meets. What a person never acts on moves to a final `## Technical details` section on the same page: source paths and function names, internal endpoints and ports nobody types, environment variables nobody sets, D-numbers, and dated history ("since 2026-11-10", "used to"). Nothing is deleted.

Constraints, beyond those of the first pass:

- Every fact stays on the page: the first pass's `factdiff.py` must report every token kept.
- `## Technical details` is the page's last section. Inside it, moved material is grouped by the section it came from, under a bold label or a `###` whose text appears nowhere else on the page. A section that is wholly technical moves there whole as a `###`, keeping its exact heading text, so links into it still resolve.
- The body still reads as full sentences after a fact leaves it; a sentence that only pointed at a file or a D-number goes whole.
- A page with nothing to move is left unchanged.
- How-to guides keep their commands and paths in their steps, because the reader runs them; only dated history and D-numbers move. The engineering references (`WHERE.md`, `SYSTEM.md`, `RULES.md`, `COLLABORATING.md`, `docs/ARCHITECTURE.md`) are out of scope: technical detail is their content.
- `docs/terminal.md` and `docs/surface.md` carry a peer session's uncommitted hunks: a chunk's result for them lands through `git merge-file` against HEAD, never by copying over the working file.

| Chunk | Files |
| --- | --- |
| O | `README.md`, `docs/tutorials/first-box.md` |
| T1 | `docs/talk.md`, `docs/models.md`, `docs/local-model.md`, `docs/run-ledger.md` |
| T2 | `docs/coding-lane.md`, `docs/background.md`, `docs/records.md`, `docs/learning.md`, `docs/dreaming.md` |
| T3 | `docs/sharing.md`, `docs/trust.md`, `docs/identity.md` |
| T4 | `docs/morning.md`, `docs/calendars.md`, `docs/inbox.md`, `docs/mail.md`, `docs/research.md` |
| T5 | `docs/notifications.md`, `docs/terminal.md`, `docs/windows.md`, `docs/surface.md` |
| T6 | `docs/messages.md`, `docs/jarvis-mentions.md`, `docs/memory.md`, `docs/addons.md`, `docs/marketplace.md`, the six hubs (`the-box.md`, `messaging.md`, `talk-and-models.md`, `memory-and-learning.md`, `agents-and-coding.md`, `your-day.md`) |
| T7 | `docs/how-to/*.md` except `README.md` |

Done-check per chunk: `factdiff.py` (every token kept), the diff read in full, `npx -y prettier@3.9.10 --check`, then `machine/system/test_doc_links.py`, `test_system_docs.py` and `test_system_map.py`; the cockpit's reader shown on one long page to check the new section folds and sits last in "On this page".

Status (2026-11-25): every chunk has landed except `docs/coding-lane.md` from T2. Shortening its "4. Execute" section lets that section outrank the terminal's "What each launcher starts" for "How does omp work in this interface?" (5.92 against 5.84), and `test_system_docs.py` pins the terminal section as the first answer. The moved version waits on the local branch `worktree-agent-ae319cce2eff9482e` until the owner picks how the docs search should hold that answer.
