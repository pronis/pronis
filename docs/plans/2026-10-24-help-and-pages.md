# Help pages, the two HTML pages, and the end-of-context memory nudge

Asked on 2026-10-24. The cockpit's `?` pages drifted behind the panels they
explain (the terminal's coloured folders, the Activity rows a job writes, the
past-sessions list, the jobs panel), the nudge at the end of a context only says
"record in anneal", the two HTML pages under `docs/` point at nothing in the
running system, and the cockpit's top-left `hai` opens nothing.

Chunks run in order; each is verified before the next starts. A chunk's files are
disjoint from the others' unless named.

## 1. Audit (read-only, three Sonnet agents in parallel)

- **A. Panel pages vs their panels.** For every `library.py` entry with `panels=`,
  compare the `docs/*.md` page with what the panel's code shows today
  (`hai-surface/cockpit/*.js`, `src/hai_surface/*.py`, `background/`), using the
  commits since the page's last change. Output: a table — page, panel, what the
  panel does that the page does not say (or says wrongly), the code line that
  proves it. Priority: terminal, history, activity, jobs/operator.
- **B. Coverage.** Every `data-surface` section with an `<h2>` on a cockpit page
  that no manifest entry names (so it has no `?`); every `docs/*.md` that is not
  in the manifest. Output: two lists, with the page each orphan surface belongs on.
- **C. `docs/HAI-OS.html` against the running system.** Each claim in the Home,
  This System, What Runs Today, Security and Rulebook sections checked against
  `SYSTEM.md`, `RULES.md`, `README.md`, `docs/*.md` and the commits since
  2026-10-20. Output: stale claims with the true source; systems that exist and
  the page never mentions.
- Done: three reports in this session; nothing edited.

## 2. Quick doc fixes (one Sonnet agent, from A and B)

- Files: `docs/*.md` named in A, `hai-surface/src/hai_surface/library.py`
  (`panels=` for every orphan surface B found; a new entry only when no existing
  page covers the surface), `hai-surface/cockpit/selftest.py` `LIBRARY_INDEX`
  if a new entry is graded for heading overlap.
- Constraint: edit in place, the page's own voice (written for a person arriving
  cold, concept first), one paragraph per gap, no rewriting what is right.
- Done check: `hai-surface` pytest green; every surface with an `<h2>` has a `?`
  (the test in chunk 3 passes).

## 3. The drift guard (this session)

- `hai-surface/tests/test_library.py`: a test that enumerates every surface with a
  heading in `cockpit/layout-default.json` and the pages' markup and fails on the
  one no manifest entry names. Seen to fail before chunk 2 lands, green after.
- `hai-memoryfield/claude/rules/anneal-end.md` → a memory nudge: re-read the
  Memory section of the `CLAUDE.md` files in context and put each thing learned
  where they say (CLAUDE.md rule, DECISIONS.md, memoryfield page, Claude memory,
  anneal, the `?` page and the HTML page of what changed), then the anneal wrap.
  `hooks/test-context-rules.sh` and `claude/CLAUDE.md` line 45 follow the heading.
- `machine/alignment/ENGINEERING.md` (Plan and verify): what a person sees is
  documented in the same change — the panel's `?` page, and `docs/HAI-OS.html`
  for a new system.
- `CLAUDE.md` (Memory): the same rule from the composition's side; a context's
  end re-reads this section.
- `hai-surface/CLAUDE.md`: every widget carries a `?` whose page tells a person
  what is happening in it, in their words; a widget without one is not done.
- Done check: `bash ~/.claude/hooks/test-context-rules.sh` → `context-rules OK`;
  `hai-memoryfield/claude/test-install-profile.sh` green.

## 4. The blueprint points at this system (this session)

- `docs/hai-os-blueprint.html`: a `This box` preset, first and the default, that
  selects the options this composition runs; each slot gets `doc:` ids of the
  library entries that explain it, and the inspector shows an "Open the details"
  link per id. Framed in the cockpit (`window.parent !== window`), the link posts
  `{hai: "doc", id}` to the parent; standalone it is a relative link to the
  `.md` file, which Forgejo and GitHub render. No doc text is copied into the page.
- `hai-surface/cockpit/reader.js` `renderDocPage` / `app.js`: a `message` listener
  that accepts only the reader frame's `contentWindow` as source and opens the
  library entry by id through the existing `hai:library` event. The frame stays
  `sandbox="allow-scripts"`.
- Done check: `cockpit/selftest.py` leg — open the blueprint from the library,
  click a details link inside the frame, assert the reader shows the doc
  (`library.read` frame with that id reaches the fake gateway).

## 5. `docs/HAI-OS.html` brought to today (this session + a Sonnet agent for C's fixes)

- Home: a "Read" block beside the how-to buttons — the how-to guides and the
  documentation pages, each a link that opens the library entry in the cockpit
  (same bridge as chunk 4) and the `.md` file standalone.
- C's stale claims corrected, missing systems added where the page already has
  the section; the six-part alignment system is not built and stays out.
- The theme toggle (auto / day / night, since d7fd3ca) verified working inside the
  cockpit's sandboxed frame (localStorage throws there; the code catches it) and
  reported, not rebuilt.
- Cockpit `hai` (`#link`, top left): a click opens the handbook entry; its title
  says so beside the link state. `selftest.py` presses it once.
- Done check: both pages render in headless Chromium with zero console errors,
  day and night; the cockpit leg green.

## 6. Avatar help and the surface rule (this session)

- The avatar click already opens the same library (`app.js` `openLibrary`,
  `reader.js` `renderLibrary`) the `?` buttons open an entry of; nothing to merge.
  Reported with the lines.

## Verification and landing

- `hai-surface`: `./.conductor-check` closing line quoted. `hai-os`: pytest over
  `tests/` for anything touched. Each chunk its own commit with a pathspec; the
  push follows (`git_sync` pushes anyway).
