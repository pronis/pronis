# Calendars kept in HAI OS

The owner asked for calendars added in HAI OS itself, beside the ones Thunderbird
holds, so the Morning page, its drawer and the prospect clash check work on a box
with no Thunderbird too. Asked 2026-10-14.

## Shape

- A calendar is an iCal address (`http`/`https`, `webcal://` taken as `https`)
  with a name, added and removed from the Morning page's Agenda panel, under its
  Calendar heading (a "+" opening an inline form; each calendar listed with its
  last fetch, error and a remove armed in two clicks), as the owner asked on
  2026-10-14. The drawer's Calendar tab only shows the 14 days. Google's
  "secret address in iCal format", a Luma or Meetup feed, any `.ics` works.
- The list is `~/.local/state/hai/calendars.json` (`XDG_STATE_HOME` respected),
  mode 0600. An address can carry a token: it is never sent to a page, logged or
  shown; the page sees the name, the host, when it was last fetched and its error.
- Each fetch keeps the raw file as `calendars/<id>.ics` beside it (keep the
  source) and is re-fetched when older than 30 minutes
  (`HAI_CALENDAR_REFRESH_MINUTES`), off the page's read path: a read never waits
  on the network, it uses the last file.
- `agenda.days` merges their events with Thunderbird's, so the Today panel, the
  drawer and the clash check all see them. No Thunderbird profile: these alone.
- Writes are cockpit-only, like `prospects_panel.change`.

## Chunks

### N. The day's work summary as a background job — [x]

The owner asked (2026-10-14) for the evening Work list's commit summaries to be
a background job, its frequency and start time set from the Background panel.
hai-surface c126679 put a 17:00 / hourly gate inside `brief.work`; this replaces
it.

- `background/runner.py` gains an optional per-job `start = "HH:MM"`: before
  that local time the job is skipped with its own reason, like `min_interval`.
  The Background panel (`hai-surface/src/hai_surface/jobs.py`, the cockpit's
  Background panel) shows and edits it beside `min_interval`.
- `[jobs.work-summary]` in `background/jobs.toml`: repo hai-surface (so its
  `.venv` runs it), an entrypoint calling `brief.work`, `start = "17:00"`,
  `min_interval = "1h"`, `model = "ctx-local"` only if the runner's model pick
  can reach it, enabled.
- The page's `work.read` answers from `brief.work_cached` and never calls the
  model; the hour gate and `HAI_WORK_*` settings come out of `brief.py` and its
  README paragraph.

Done: runner test for `start` that fails before; gate passes in both repos;
the job run once by hand and its summaries seen in the cache; panel screenshot
with the start field looked at; surface restarted.
Landed: hai-os 532cbb3, hai-surface 7ac6fdd and c8cea62 (the day's cache now
takes an flock, since the job is a second process writing it).

### M. HAI OS calendars — [ ]

Files: hai-surface `src/hai_surface/agenda.py` (or a new `calendars.py` it calls),
`prospects_panel.py` / `gateway.py` for the reads and writes, `cockpit/morning.js`
(the Agenda panel's Calendar heading), `cockpit/selftest.py`, tests, `docs/` page of the
drawer; hai-os `docs/prospects.md`.

Done: a test on a fixture `.ics` (one plain event, one weekly RRULE with an
EXDATE, one cancelled) fails before the merge; the gate passes; screenshots of
the Agenda panel with the add form looked at; surface restarted; a calendar
added live and seen in the tab, then removed.
