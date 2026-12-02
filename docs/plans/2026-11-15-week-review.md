# Week review on the Home page

Asked 2026-11-15 (Sunday evening). Built the same evening (hai-surface `9276000`, merged `c37af4d`); the owner checks it on the running page.

## The ask

On a weekend day, the Today panel of the Home page writes a weekend direction (rest first: `brief.today_line`, `HAI_WEEKEND_DAYS`). The owner wants a second text beside it: an analysis of the week just ended, written from the five weekday journal notes (the day resumes written into them, and the rest of what each note holds), read directly as they are. A button on the Home page swaps between the usual direction and the week analysis. The analysis has its own background job.

## Seams found

- `hai-surface/src/hai_surface/brief.py`: `read(token, part, ...)` writes the dated parts (dawn, dusk) through `chat(...)`, caches them per day (`_store`, `_put`, `cached`) and writes them into the journal note (`_to_note`, `_from_note`). `_yesterday` already reads one journal note via `day.journal_dir()` and `day.journal_text()`; the week review reads five the same way.
- `docs/morning.md`: the Today row of the panel table describes the weekend behaviour; the week review and its button go there in the same change.
- Background jobs: `docs/background.md` and `docs/plans/2026-11-15-background-jobs-everywhere.md` for how a job is registered and shows in the Background panel.

## Shape built

1. `hai-surface/src/hai_surface/week.py`: reads each workday's note of the last week that is over, whole minus front matter, one call per day then one for the week (`stages.Pipeline`), on the Morning picker's model through `brief.chat`; kept in the brief cache as `week-<Monday>`.
2. The `week-review` job (`scripts/week_review.py`, `background/jobs.toml`) writes it from 06:00; later runs that week ask the model nothing.
3. The Today panel's Week button swaps the direction for it and back (`cockpit/morning.js`); the choice lasts for the page load only.
4. `docs/morning.md` "The week, looking back"; `tests/test_week.py`; the cockpit selftest's morning leg presses the button.

## Decided while building (suggested by Claude, the owner can change them)

- The Week button shows every morning, not only on weekend days: it always shows the last week that is over.
- The analysis is not written into a journal note; it lives in the brief cache only. Reversed 2026-12-02: see below.

## Asked 2026-12-01, not built yet

- The `week-review` job failed every run from 2026-11-21 (no `surface.env` in `hai-scheduler.service`, so no journal folder); fixed in hai-os `94f485f`. The first automatic run after the fix is due the morning of Saturday 2026-12-05 (the week of 30 November).
- Built 2026-12-02 (hai-surface `ac6d7d76`), looked at by the owner in his window the same day ("looks clean"): The Today panel shows the morning direction and the evening reflection at once: the owner wants the morning on the left and the evening on the right.
- Built with it: The Week button is hard to find from the Home page: it belongs in that layout, clearly for the past. A past day's Week shows that day's own week.
- Built 2026-12-02 (hai-surface `week.py` `_note`): the week review is written into the Daily Journal beside the day notes, reversing "not written into a journal note" above (the owner, 2026-12-01: kept only in the cache, it is invisible from Obsidian). Suggested by Claude: one note per week, `YYYY-Www.md` (ISO week, the Periodic Notes naming), with the day notes' front matter and links to its five days; the cache stays the page's source.
- Built 2026-12-02 (hai-surface `past-chats`, hai-texting `past-history`): the chat analysis runs for a past day, Needs you beside the morning (as that morning would have read it), How you chatted beside the evening (that day's own chats); `history` pages back to the day. A **Today** button brings the page home from a past day.

## Next step

The owner opens the Home page, presses Week and reads the look back at 9 to 13 November; the `week-review` row in the Background panel shows its first run.
