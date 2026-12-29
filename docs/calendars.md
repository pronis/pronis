# Calendars and the Morning links

The Morning page shows your calendar next to the day's tasks, with a row of links under the clock and a drawer beside it. Everything below belongs to core, except the drawer's **Events** and **News** tabs, the **Sources** and **Instructions** links and the Prospects panel. Those come from the prospects addon (`prospects`) while it is enabled; without it the drawer has the Calendar tab alone.

## Links under the clock

The Today panel carries a row of links under the greeting. **Calendar** opens the Morning drawer (below) on its Calendar tab. **Tasks** opens your task file (`PRONIS_TASKS_FILE`) in Obsidian, when it is a note in the vault; the link reads Tasks whatever the note is called. You can add your own in `~/.config/pronis/surface.env`:

```
PRONIS_MORNING_LINKS=Calendar|https://calendar.example.org;Notes|obsidian://open?vault=private&file=Notes.md
```

Only `http`, `https` and `obsidian` links are drawn. With the prospects addon enabled the row also has **Prospects**, **Sources** and **Instructions**.

## The Morning drawer

On the Morning page a drawer beside the clock holds the **Calendar** tab, and **Events** and **News** tabs when the prospects addon is enabled. The clock and greeting stay visible next to it. Its buttons are stacked under the day picker (in a row under the clock when the panel is narrow); while the drawer is open its tabs take their place, and × closes it and brings them back. The **Calendar** link under the greeting opens the drawer on its tab; the clock's own click still re-runs the morning.

- **Calendar**: the next 14 days from every Thunderbird calendar it can read, with accepted suggestions among them and their clashes. Clicking an event opens its details in the reader (where, the meeting link, the organizer, your answer, the description), as on the Agenda panel; an accepted suggestion's title links to its page instead.

The calendar is read from Thunderbird's own files: the offline copy of the network calendars, and the local ones ("Home"). A calendar Thunderbird has disabled is skipped. A network calendar without an offline copy is not on disk at all; the Calendar tab names it, and right-click → Properties → Offline support in Thunderbird puts it on disk. Any calendar can be added in Thunderbird (New Calendar → On the network, with an iCal or CalDAV address) and is read the same way once it has an offline copy.

### Calendars kept in Pronis itself

A calendar does not have to go through Thunderbird. On the Morning page, the Agenda panel's heading has a **+** at its top right. It opens, above the day's events, a small form for a name and an iCal address (`https://` or `webcal://`) and the list of calendars already added; a second click on the **+** closes it. Google Calendar's "secret address in iCal format" (the calendar's settings, "Integrate calendar") works, as does any other `.ics` feed, a Luma or Meetup one for instance. Each calendar is then listed with its address's host, when it was last fetched and the last error. A **×** removes it: the first click arms it ("remove?"), the second removes.

Pronis fetches the address when it is added and again whenever the last try is older than 30 minutes, in the background, so a page never waits on the network. A secret address is never shown on a page or written to a log or an error; it lives in one place, the list of calendars you added, readable by you only. Its events join Thunderbird's in the Morning page, the Calendar tab and the clash check below, and on a box with no Thunderbird they are the whole calendar. Thunderbird's files stop changing when it is closed, so a calendar that is in both places is read from Pronis's copy as long as that was fetched without error in the last two hours: a call moved or deleted meanwhile does not linger at its old time.

A calendar can also be a CalDAV account, such as GMX. Connect its mailbox on the Morning page, from the mail **+** or the Agenda's **+**, once per account. The server is picked from the address's domain, and only GMX's has been checked against a live server. Pronis logs in with that mailbox's stored password (nothing else is stored) and reads every calendar of the account from 30 days back to about a year ahead. It leaves out the copies the calendar-mirror job (below) wrote there, since Home already shows their source.

Where two calendars carry the same event (same title, ignoring case, spacing and a leading "(?) ", on the same day at the same start), it shows once, with whichever copy has more details.

A suggestion the calendar already holds (same title, same day) is hidden from the Morning page. One whose hours overlap a calendar event stays and says "clashes with <event> HH:MM", on the Morning page and in the Events tab. A suggestion with no end time is taken to last an hour. With no Thunderbird profile and no calendar added in Pronis there is no clash information and no error.

### Copying a calendar into another

A calendar added here by its iCal address can also be copied into a calendar of your mail provider, so it shows in that provider's own calendar app and on every phone that syncs it. For example, a work Google calendar copied into a calendar named "Work" on a GMX account, and a Luma feed copied into your main GMX calendar. A subscription could not do this: some providers refuse to subscribe to a Google secret address themselves, and a subscription could not mark the invitations you have not answered anyway.

To set one up, add the mail account's calendar on Home first (above), so Pronis knows its calendars. Each calendar added by its address then has a **Copy into** choice on its row in the Agenda's calendars box, listing every calendar of the accounts added there ("me@gmx.net · My Calendar"). Pick one to start copying, or "not copied" to stop. Several calendars can be copied, each into a calendar of its own or into the same one.

The `calendar-mirror` background job makes the copy. It is off by default: turn it on in the Background panel of the box whose Home holds the choices (they are kept per box). Every 15 minutes it fetches each chosen calendar the way the agenda does, then writes its events over CalDAV into the target calendar, using the password already stored when the mailbox was connected through the Mail panel's **+**. What arrives there:

- an invitation you have not answered yet has `(?) ` before its title and is marked tentative;
- an event you declined, or one that was cancelled, is left out;
- the past week and everything ahead are copied, older one-off events are not (`PRONIS_CALENDAR_MIRROR_PAST_DAYS`, default 7);
- the guest list and the organizer are never copied as the calendar's own guest fields, because a provider that handles invitations itself (GMX does) could otherwise email every guest of a copied meeting from your personal address. They are written as text at the top of the event's description instead: the meeting link (Google Meet, Teams, Proton), the organizer, and each participant with their answer (accepted, maybe, declined, not answered), followed by the event's own description as plain text, with any formatting Google added removed.

The job writes and deletes only the events it created itself (named `hai-mirror-…`), so events you add to the target calendar by hand stay. A run in which nothing changed writes nothing. When you stop a copy, pick another target or remove the source calendar, the next run deletes the copies it had made there.

What each run did is the line it prints, one part per calendar, in the Background panel's run log: `Work: put 3, unchanged 29, deleted 0, skipped declined 0, pending 20; Luma: put 0, unchanged 65, …`. With nothing chosen the job prints `nothing to copy` and copies nothing. One calendar that fails (its address answers an error, say) does not stop the others; the run is then marked failed and its line names it.

On a phone, a calendar created after the account was added shows only once the account's calendar list is refreshed and the new calendar ticked (in DAVx⁵, or /e/OS's Account Manager: the account's CalDAV tab, "Refresh calendar list").

Limits:

- The job signs in with the mailbox's own address and password, so it suits a provider whose calendar takes the same login as its mail.
- Tested so far with GMX only; other CalDAV providers should work the same way but are unchecked.
- Gmail cannot be a target (Google's CalDAV wants its own sign-in).
- Only a calendar added by its address can be copied: an account's own calendar already lives at its provider.
- Running one pairing from two boxes is harmless (both write the same copies) but wasteful; keep each choice on one box.

## Picking the model for a job

A job that declares a model gets a model picker on its row in the Background panel, listing the model tiers. The prospects addon's two jobs are among those that declare one.

The cloud `ctx-*` tiers (`ctx-flash`, `ctx-coder`, `ctx-reasoner`) do not work for these jobs today: a background job may not drive a cloud model, so every call is refused and the run fails. The local `ctx-local` and `ctx-any-local` and the Claude tiers work.

## Technical details

**The Morning drawer.** Thunderbird's files are `calendar-data/cache.sqlite`, the offline copy of the network calendars, and `local.sqlite`, the local ones ("Home").

**Calendars kept in Pronis itself.** The refresh interval is `PRONIS_CALENDAR_REFRESH_MINUTES` (30 by default). The list is `~/.local/state/pronis/calendars.json` (readable by you only) and each fetched file is kept beside it in `calendars/<id>.ics`; that list is the one place a secret address lives.

**Copying a calendar into another.** GMX refused to subscribe to a Google secret address (on 2026-11-02). The choices are kept per box, in `calendars.json`. Boxes set up before the **Copy into** choice carried `PRONIS_CALENDAR_MIRROR_*` variables in `~/.config/pronis/jobs.local.toml`. A box still carrying them is moved over on its first run: the pairing is written onto the source calendar, so it shows as chosen on Home, and the copies already made are kept as they are. After that the variables are ignored and can be deleted.

**Picking the model for a job.** A job declares its `model` in `background/jobs.toml` (the shipped default; the picker writes a per-machine override to `~/.config/pronis/jobs.local.toml`), and the picker lists the tiers of `background/tiers.toml`. The runner hands the pick to the job as `PRONIS_JOB_MODEL`. A background job talks to context as the `scheduler`, which may not drive a cloud model.
