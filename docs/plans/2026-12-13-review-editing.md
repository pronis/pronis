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
