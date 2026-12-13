# Home page reviews: one edit flow, and a job left off on this box

Asked 2026-12-13 (Sunday evening) by the owner, after the Week button showed nothing on the box whose `week-review` job is off although the other box had written `2026-W50.md` (fixed: surface `a32ce001`).

## Chunk A: every written part handles its job being off on this box

- Today: `brief.read(..., job_off=True)` for `dawn` and `dusk` (`brief.WRITTEN_BY`, `handlers/pages.py read_brief`) reads the synced journal note first, then returns `{off: <job>}` instead of asking this box's model unasked; the page shows that state.
- Ask: the week (`week.read`, job `week-review`) and the chat parts (`conduct` / `needs` or however `brief.CHAT_PARTS` names them, jobs in `background/jobs.toml`) behave the same way: what another box or the cache already holds is shown, otherwise the same off state, and only a press writes it.
- Files: `surface/src/surface/{brief,week}.py`, `surface/src/surface/handlers/pages.py`, `surface/cockpit/morning.js`, `surface/tests/`, `docs/morning.md`.
- Done-check: a test per part with its job off (red before), the full surface suite, the cockpit leg.

## Chunk B: edit any review in place, today or a past day

- Ask: the morning direction, the evening reflection and the week review, whichever box wrote them and on any past day, each get the same edit button; editing happens in the text's own place (no second box below it); ✓ saves, ✗ cancels; the save goes into the journal note (its section) and the cache. The ↻ button moves right of the model selector in that row.
- Files: `surface/cockpit/morning.{js,css}`, `surface/cockpit/index.html`, `surface/src/surface/{brief,week,day}.py`, `surface/src/surface/handlers/pages.py`, `surface/cockpit/selftest.py`, `docs/morning.md`.
- Done-check: tests for the save path per part, the cockpit leg pressing edit, ✓ and ✗ on today and on a past day, a screenshot of the row.

Both chunks run in their own worktree and branch; the owner looks at the result in his window before merge.

## State, 2026-12-13 evening

- Chunk A landed on surface `main` (`95c03764`), docs in `a679ee4e`.
- Chunk B is draft PR pronis/surface#36 (branch `review-edit`), green headless; waits for the owner to look at it in his window, then squash-merge. When it merges, `docs/morning.md` gets:
  - after "...asks the model to write it again.": "Beside the text, a ✎ pencil turns it into a box in the same place and size. ✓ saves your words (into the day's note, as the machine's own text), ✗ or Escape puts the old text back, and Enter is only a line break. The pencil is there on the direction, the reflection and the week text, today and on any earlier day, and also when the text was written on your other computer, is missing, or its job is off. The ↻ button sits right of the model picker."
  - the chat paragraph: "Neither text is written to the journal note, kept in the page's browser storage, or open to rewriting." becomes "Neither text is written to the journal note or kept in the page's browser storage."
  - the week paragraph: "only the ↻ button writes it again" becomes "↻ writes it again, and the ✎ pencil edits that week's text in place (✓ rewrites the note's "The week" section and keeps everything else in it; a week with no note gets one)".
