# Week review on the Home page

Asked 2026-11-15 (Sunday evening). Built the same evening (hai-surface `9276000`, merged `c37af4d`); the owner checks it on the running page.

## The ask

On a weekend day, the Today panel of the Home page writes a weekend direction (rest first: `brief.today_line`, `HAI_WEEKEND_DAYS`). The owner wants a second text beside it: an analysis of the week just ended, written from the five weekday journal notes (the day resumes written into them, and the rest of what each note holds), read directly as they are. A button on the Home page swaps between the usual direction and the week analysis. The analysis has its own background job.

## Seams found

- `hai-surface/src/hai_surface/brief.py`: `read(token, part, ...)` writes the dated parts (dawn, dusk) through `chat(...)`, caches them per day (`_store`, `_put`, `cached`) and writes them into the journal note (`_to_note`, `_from_note`). `_yesterday` already reads one journal note via `day.journal_dir()` and `day.journal_text()`; the week review reads five the same way.
- `docs/morning.md`: the Today row of the panel table describes the weekend behaviour; the week review and its button go there in the same change.
- Background jobs: `docs/background.md` and `docs/plans/2026-11-15-background-jobs-everywhere.md` for how a job is registered and shows in the Background panel.

## Proposed shape (to confirm)

1. A `week` part in `brief.py`: reads Monday to Friday's notes of the week just ended with `day.journal_text`, one prompt, local model only (journals are private: `local_only=True`), cached under the Saturday date like the other parts.
2. A `week-review` background job that calls it once, early Saturday, so the page never waits on a model.
3. The Today panel shows a toggle (direction / week) when a week text exists; the choice is per viewer, not saved server-side.
4. `docs/morning.md` updated; a test that a week with notes on three of five days still writes and names the missing days.

## Decided while building (suggested by Claude, the owner can change them)

- The Week button shows every morning, not only on weekend days: it always shows the last week that is over.
- The analysis is not written into a journal note; it lives in the brief cache only.

## Next step

The owner opens the Home page, presses Week and reads the look back at 9 to 13 November; the `week-review` row in the Background panel shows its first run.
