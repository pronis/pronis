# Mail rating: open changes

The Important list's rating (`hai-surface/addons/morning/hai_morning/mail_rank.py`, user docs in `docs/mail.md`). Changes agreed as worth making later, not built yet.

## Age decay as a per-user setting

Status: potential change, not scheduled (owner, 2026-11-29).

A pick's place is its score less `DECAY_PER_DAY` (0.2) points per day of age. How much recency should count differs between people: someone who clears mail daily wants the newest first, someone who misses mail for weeks wants an old obligation to stay on top. Today it is a constant for every box.

- Make the decay a setting with today's 0.2 as the safe default, read when `_rank` runs (engineering rule: a choice someone else could make differently is a setting), shown where the morning-brief job's other settings are.
- Consider exempting mail that names an obligation (`OBLIGATION`: convocation, mandatory, summons) from decay, or decaying it slower.
- Measured case: on 2026-11-29 two Actiris convocations from 16 Nov, scored 9, ranked 9th and 10th of 10, behind 7s from the day before (9 − 0.2 × 13 = 6.4 against 6.8).
- Done-check: a test where a changed setting reorders the same picks; the owner's own value set in his config, never as the code default.
