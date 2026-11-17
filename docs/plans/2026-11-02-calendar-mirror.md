# Calendar mirror and one connect for mail and calendar (2026-11-02)

## Why

The owner wants the Ingram Google calendar visible inside his personal GMX calendar, as a calendar of its own named "Ingram", including the invitations he has not answered yet. GMX's own "integrate external calendar" refused the Google secret iCal address (tried with `https://`, `webcal://` and `@` for `%40`, 2026-11-02), and a plain subscription could not mark pending invitations anyway. So HAI OS copies the events itself, as a background job that runs on whichever box serves HAI OS (today this laptop, later the server box).

He also asked that connecting an account on Home connect its mailbox and its calendar together when the provider has both, instead of the two separate `+` forms (mail panel: IMAP; Calendars line: iCal address).

He then asked for the reverse too: his own GMX events shown on the Ingram calendar as blocks that say only "Busy", so colleagues and booking pages see him as taken, without anything from the GMX "Ingram" copy coming back.

## Decided (2026-11-02, with the owner)

- Source: the Ingram calendar's secret iCal address, added through Home's Calendars `+` (`hai_surface.calendars`). No Google sign-in, no OAuth app.
- Target: a calendar named "Ingram" (a setting) on the GMX account, written over CalDAV with the GMX credentials already stored when the mailbox is connected through Home's mail `+` (the engine's `imap` connector). One password for both.
- Unanswered invitations (the owner's `PARTSTAT=NEEDS-ACTION`): title prefixed `(?) ` and `STATUS:TENTATIVE`. Declined ones are left out.
- Runs as a `jobs.toml` job, off by default; the box that serves turns it on in its Background panel (`jobs.local.toml`, per box), like `bridges-update`.
- Lowest maintenance wins: no new dependency (httpx is in hai-surface's venv).
- Reverse direction (busy blocks) writes through the engine's existing Google Calendar connector (`gcalendar.py`, full `calendar` scope, already has an insert). Its OAuth client is an **Internal** app in Ingram's Google Cloud org: no verification, and no 7-day refresh-token expiry (which an External app in Testing has). Once signed in, the API also replaces the secret iCal address as the forward source, so one Google credential serves both directions. Rejected: a personal Cloud project (weekly re-login, may be blocked by the Workspace); Apps Script in the Ingram account (code outside the repo, needs a GMX `.ics` export address, unverified); Google subscribing to GMX by URL (shows only in his own view; no source says it counts as busy); paid busy-sync services (GMX support unverified, a third party holding both credentials).
- Busy blocks (Claude's defaults, the owner may change): every GMX calendar but the mirror's own; title "Busy", `visibility: private`, `transparency: opaque`, nothing else copied; all-day and free (`TRANSP:TRANSPARENT`) events skipped. Each carries `extendedProperties.private.hai = "busy"`: the forward copy skips it and the job edits or deletes only its own.

## Facts checked

- The Ingram primary calendar holds unanswered invitations as `needsAction` (Calendar API, 2026-11-02: 2 of 3 events in the next three weeks). The secret iCal feed carries them too (checked on the stored feed, 2026-11-02: 276 VEVENTs, the owner's `PARTSTAT` 59 `NEEDS-ACTION` and 57 `ACCEPTED`, both 9 November bookings present as `NEEDS-ACTION`; 396 `ATTENDEE` lines). So the forward copy stays on the iCal address; the Google sign-in serves only the busy blocks.
- GMX CalDAV: base `https://caldav.gmx.net` (or `.com`), user = full address, password = the GMX password or an app password with 2FA (DAVx⁵ "tested with GMX"). Calendar home `/begenda/dav/<address>/calendar/` (GMX help, Thunderbird setup). Checked live 2026-11-02 with the stored IMAP login: `caldav.gmx.com` answers 207, `caldav.gmx.net` 401. The principal's home is `/begenda/dav/<principal uuid>/` (found by PROPFIND on `/begenda/dav/<address>/`), holding `calendar/` (My Calendar), `birthday/`, and scheduling `Inbox/`/`Outbox/` collections: GMX does RFC 6638 scheduling, so the attendee rule below is needed. `MKCALENDAR` is not in `Allow` but works: `hai-ingram/` ("Ingram") was created, 201. A PROPFIND without `Content-Type: application/xml` gets 400.
- A job runs in its repo's own venv (`background/runner.py`, `venv_python`), so a job with `repo` = hai-surface imports `hai_surface` and httpx.

## Hard constraints (every chunk)

- **Never copy `ORGANIZER` or `ATTENDEE` lines into GMX.** A CalDAV server with scheduling (RFC 6638) may email an invitation to every attendee of an event it receives: Ingram's clients would get mail from a GMX address. The copy keeps time, title, location, description, recurrence and conference link only.
- The job writes and deletes only resources it created (a fixed href prefix and its own state file); the owner's own GMX events are never touched.
- The secret iCal address and the GMX password never reach a log, a page, an error text or a command line (`calendars.py`'s existing rule).
- One copy of each mechanism: the iCal fetch and parse stay in `hai_surface/calendars.py`; the credential store stays the engine's `imap` connector file; one CalDAV module serves both the mirror's write and Home's read.

## Chunks

### 1. Probe (Opus, with the owner's accounts connected on Home)

Precondition: GMX mailbox connected through the mail `+` (GMX settings may need "POP3/IMAP access" switched on first), Ingram added through the Calendars `+`.

A read-only check, then one write the owner approved:

- count the stored Ingram `.ics` VEVENTs whose owner `ATTENDEE` has `PARTSTAT=NEEDS-ACTION`; compare with the API's `needsAction` count;
- `PROPFIND` the GMX calendar home with the stored credentials: list calendars;
- `MKCALENDAR` "Ingram" if absent; if refused, the owner creates it in GMX web and the job looks it up by display name.

Done: the three answers written into this file's "Facts checked".

### 2. CalDAV module and the mirror job (Sonnet subagent, worktree)

Files: `hai-surface/src/hai_surface/caldav.py` (new: PROPFIND, MKCALENDAR, PUT with `If-Match`/`If-None-Match`, DELETE, calendar-query REPORT), `hai-surface/src/hai_surface/calendar_mirror.py` (new: the job's entrypoint), tests beside the existing calendar tests, `background/jobs.toml` (entry `calendar-mirror`, `repo` = hai-surface, `enabled = false`, `min_interval = "15m"`, no gates: it costs no tokens and no CPU worth waiting for).

Behaviour: fetch through `calendars.fetch`, group VEVENTs by UID (master and its overrides together, plus the VTIMEZONEs they name), drop declined, mark pending, strip the scheduling properties, PUT each group as `hai-mirror-<sha1(uid)>.ics`, DELETE the job's own resources whose UID left the source. State (`$XDG_STATE_HOME/hai/calendar-mirror.json`: href, etag, content hash) written atomically; a PUT is skipped when the hash is unchanged.

Done: unit tests on a real Google `.ics` shape (fixture scrubbed of names) and a fake CalDAV server that fails on any `ATTENDEE` line; then one live run against GMX showing the 9 November bookings with `(?)`, and a second run writing nothing.

Status: done 2026-11-02 (hai-surface f18fdfd, 9637eb8; D.106). Live on this laptop, the job switched on in `jobs.local.toml`. The first live second run rewrote all 32 events: Google moves `DTSTAMP` and the order of a series' overrides on every fetch; both are now ignored by the change check.

### 2b. Busy blocks on the Ingram calendar (Sonnet subagent, worktree; after 2)

Precondition: the Internal OAuth client exists and the owner signed in to the engine's Google Calendar connector with the Ingram account.

Files: `hai-surface/src/hai_surface/calendar_mirror.py` (a second pass in the same job), the engine's `gcalendar.py` only if it lacks update/delete by the job's marker (extend it there, no second Google client). Reads GMX through `caldav.py` (calendar-query REPORT over every calendar but the mirror's), writes the blocks, deletes the ones whose GMX event is gone. The forward pass switches its source to the API and skips events with the marker.

Prior art (read 2026-11-03): this is the usual "busy block" sync. The common Apps Script (gist AndrewSouthpaw/5ef5798d) runs in the work account, inserts each personal event as "Busy" through the Calendar API with `reminders.useDefault = false` (no pings for blocks), copies only start and end, skips all-day, free (transparent), declined and unanswered events, and deletes blocks whose source is gone. OneCal, Reclaim and CalendarBridge sell the same; OneCal reads any CalDAV server (GMX unlisted). Apps Script does not fit here: it would need the GMX password stored in the work account. Google's appointment schedules can check subscribed calendars for booking pages (eligible Workspace plan), but that needs a public feed GMX does not offer, and colleagues' free/busy would still not see it.

Done: a GMX test event appears as a private "Busy" on the Ingram calendar within one run, a colleague's view shows no title, deleting it on GMX removes the block, and the forward copy on GMX holds no "Busy" duplicate.

### 3. One connect on Home (Sonnet subagent, worktree; after 2)

Files: `hai-surface/cockpit/morning.js`, `hai-surface/cockpit/calendars.js`, `hai-surface/src/hai_surface/handlers/pages.py`, the `sources.connect_mail` path, `hai-surface/src/hai_surface/calendars.py` (a CalDAV-backed calendar kind read through `caldav.py`), `docs/morning.md`, `docs/prospects.md` (Calendars).

Reachable at any hour: from 17:00 the Morning page hides the mail `+` (`morning.js`, `mail-plus` hidden at dusk), so on 2026-11-02 the owner could not connect GMX in the evening. The account connect moves where no phase hides it (the Setup page, or a `+` the evening keeps), and the Mail panel links to it.

Behaviour: the mail `+` for a provider with a known CalDAV home (a table: GMX now) offers "also show this account's calendar"; the Calendars `+` given an address whose mailbox is connected offers the mailbox too. A calendar added there can be marked "copy into …" another connected CalDAV calendar, which is what the mirror job reads as its pairing. Google stays an iCal address.

Done: the cockpit gate passes, including a leg that presses the new option; a screenshot of both forms; the GMX calendar's events on Home's agenda.

Status: merged 2026-11-03 (hai-surface d40d9b1 read and dedup, eae87cd forms). The owner's GMX account was added on this laptop: 32 GMX events in the next 30 days beside Ingram's 4, no mirror copy shown. An event two calendars carry shows once (same title, day and start). The "copy into" pairing stays the job's env setup (ba0b9de), not a form.

### 3b. An agenda event opens its details (Sonnet subagent, worktree; independent)

Asked 2026-11-02: an event on Home's agenda cannot be clicked. A click (or Enter) opens the existing reader (`cockpit/reader.js` `openReader`) with the time, the place or meeting link, the owner's answer (pending, accepted, tentative), the organizer and the description as plain text. Both sources carry the fields: `calendars.parse` (iCal) and `agenda._thunderbird` (its `cal_properties`). Description is untrusted: `textContent` only, links only `http(s)`.

Done: pytest on a Google-shaped VEVENT (HTML description, own `ATTENDEE` with `NEEDS-ACTION`); a cockpit selftest leg that clicks an agenda row and reads the reader; `docs/morning.md` Agenda row; the hai-surface gate's closing line.

Status: merged 2026-11-02 (hai-surface 8283fd4, docs 26d9b19). Thunderbird events carry no organizer or answer (`cal_properties` lacks them).

### 4. Server readiness and record (Opus)

`docs/morning.md` (the `?` page) gains "Copying a calendar into another"; `DECISIONS.md` D.106 records the GMX refusal and the attendee rule; a `scripts/hai-surface` memoryfield page for the job. Setup on the server box is the owner connecting the two accounts on that box's Home and switching the job on there; nothing else ships, since the runner and timer already install.

Done: `./.conductor-check` closing line quoted for hai-surface and hai-os.

### 5. Several copies, chosen on Home (Opus plans, Sonnet subagent builds in a worktree; asked 2026-11-17)

Why: the job copies one calendar per box, set in `jobs.local.toml`. The owner wants his Luma feed ("get", an iCal address Thunderbird alone subscribes to) copied into GMX "My Calendar" beside the Ingram copy, and asked to generalise rather than run a second box. He chose (2026-11-17) the setup place: each calendar on the Agenda's **Calendars** line gets a **Copy into…** choice listing the connected CalDAV calendars, over a list of pairings in a config file. The env setup (chunk 3's `ba0b9de`) goes away.

Files: `hai-surface/src/hai_surface/calendars.py` (a `copy_into` field on an entry: `{"account": <engine imap address>, "calendar": <display name>}`; a cockpit-only setter beside `add`/`remove`; the target list per connected account through `caldav.py`), `hai-surface/src/hai_surface/calendar_mirror.py` (loop over every entry with `copy_into`), `hai-surface/src/hai_surface/handlers/pages.py`, `hai-surface/cockpit/calendars.js`, tests beside the existing calendar and mirror tests, a cockpit selftest leg, `background/jobs.toml` (description), `docs/morning.md` (Agenda row and "Copying a calendar into another"), `docs/prospects.md` (Calendars), the `calendar-mirror` memoryfield page, a D-entry in `DECISIONS.md`.

Constraints:

- **State per pairing.** Today `calendar-mirror-state.json` is one flat map, and a run deletes every `hai-mirror-` name it holds that the source no longer lists, so a second source in the same map would delete the first one's copies. Key the state by source id, then target (`{source_id: {target_url: {name: {etag, hash}}}}`). Changing a calendar's target deletes the old copies first (the job holds their etags), then copies into the new one.
- **Migration keeps the live Ingram copy untouched.** On the box that runs it today, the first run reads the env pairing, writes it as that entry's `copy_into`, and moves the flat state under its key with the etags as they are. Done when that run prints `put 0` for Ingram. A run without the etags would send `If-None-Match: *`, get 412 on every existing copy and stop.
- **No copy into itself.** A target must not be the source, or a calendar Home already reads from the same account (the copy would come back as a duplicate). Refused at the setter and again in the job.
- **One box per pairing.** `calendars.json` is per box. Settled while building: the same pairing on two boxes is harmless, since `_put` retries a 412 once with the current etag and both write identical content only when the source changed; it is documented as wasteful, not refused.
- Unchanged: no `ORGANIZER`/`ATTENDEE` reaches the target, only `hai-mirror-` resources are written or deleted, the iCal address and the password never reach a log, a page or an error text, and the setter is cockpit-only, like `add`.
- Off by default on every box: no pairing means the job copies nothing.

Done: pytest for two sources into two targets, for the migration on a state file shaped like the live one (names and etags scrubbed), for a target change, and for the self-copy refusal; a cockpit gate leg that picks a target in the select and reads the stored pairing back; a screenshot of the Calendars line; a live run on the home box showing Ingram `put 0` and Luma `put` about 65 into GMX My Calendar, then a second run `put 0`; the hai-surface and hai-os `./.conductor-check` closing lines.

Status: built 2026-11-17 (hai-surface 9bdcf0f, D.142): unit tests, cockpit leg and screenshot done. Left: the live run on the home box (it migrates the Ingram pairing; expect `Ingram: put 0`), then the owner adds the Luma feed on Home and picks GMX · My Calendar.
