# Calendars kept in HAI OS

The owner asked for calendars added in HAI OS itself, beside the ones Thunderbird
holds, so the Morning page, its drawer and the prospect clash check work on a box
with no Thunderbird too. Asked 2026-10-14.

## Shape

- A calendar is an iCal address (`http`/`https`, `webcal://` taken as `https`)
  with a name, added and removed from the Morning drawer's Calendar tab. Google's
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

### M. HAI OS calendars — [ ]

Files: hai-surface `src/hai_surface/agenda.py` (or a new `calendars.py` it calls),
`prospects_panel.py` / `gateway.py` for the reads and writes, `cockpit/prospects.js`
(the drawer's Calendar tab), `cockpit/selftest.py`, tests, `docs/` page of the
drawer; hai-os `docs/prospects.md`.

Done: a test on a fixture `.ics` (one plain event, one weekly RRULE with an
EXDATE, one cancelled) fails before the merge; the gate passes; screenshots of
the Calendar tab with the add form looked at; surface restarted; a calendar
added live and seen in the tab, then removed.
