# Plan: cockpit quiet groups, do not disturb, past mornings, gate fixes, hand safety (2026-10-14)

Drained from the Conductor queue and Focus point on 2026-10-14, with the owner's
answers. Each chunk is run by one Sonnet subagent and verified by the lead
session before the next starts. The hai-surface chunks run one after another,
because they share `gateway.py`, `selftest.py` and one gate. The hai-hands chunk
runs beside them, because it is a separate repository. A chunk is ticked when it
lands. This file is deleted once every chunk has landed.

## Decisions taken with the owner

- **Group chats stop popping up.** A Matrix message from a group (any room not
  in the owner's `m.direct`) gets no popup card and no orange line, on the orb or
  in the cockpit. It still gets its Activity line and the Messages dot and count.
- **A group that should still pop up** is one the owner set to "All Messages" in
  Messages (Cinny: room menu, Notifications). Cinny stores that as the push rule
  `global/room/<room_id>` whose first action is `notify` (that is how its own
  `P5` function reads the mode back). WhatsApp's own Favorites list cannot be
  used: mautrix-whatsapp ignores the `FavoritesAction` app-state event
  (`pkg/connector/handlewhatsapp.go`, `case *events.AppState: // Intentionally ignored`)
  and the installed Cinny has no favourite feature.
- **Do not disturb** is a toggle in the cockpit header that stays on until it is
  turned off. While it is on, nothing pops up and nothing takes the orange line.
  Activity and the Messages dot still update. The gateway stores it, so it
  survives a restart and the orb and the cockpit agree.
- **Past mornings** show only what is stored for that date: the cached brief if
  one exists, the journal note, commits, activity, agent runs and the calendar.
  Mail is left out, because it has no history. No model call is made for a past
  day.
- **Mail never pops up.** A notification from a mail app gets only its Activity line, like a quiet group.
- **Stop button**: dropped. fbb39ea and f460586 (2026-10-12) already fixed it.

## Chunks

### H. hai-hands: two safety gaps (repo `hai-os/hai-hands`) — [x] 014a041, 8bf1e58, ad2ab21

1. Block KRunner and Plasma's shell, which run commands typed into a text field.
   Add their Wayland app ids and X11 classes to `BLOCKED_CLASSES` in
   `src/hai_hands/blocklist.py`, under the comment whose reason matches. Read the
   ids from the installed `.desktop` files and the KWin listing code, never by
   driving the desktop. Add one test that checks both ids against the blocked
   check of both backends, seen failing first.
2. Constructing `WaylandBackend` or `X11Backend` raises unless `HAI_HANDS_LIVE=1`
   is set. Set the variable where the hands server is really launched (find the
   MCP registration that spawns it), document it in the README, and add a test
   per backend that construction without it raises, seen failing first.

Done-check: `./.conductor-check` in hai-hands prints `OK`; the real launcher
still starts the server, checked by running the launch command with stdin
closed and seeing it start instead of raising.

### E. hai-surface: the evening reconnect step in the selftest is racy — [x] 2ca0bf8 (gate: window leg flaky, peer's 136c979)

`cockpit/selftest.py` around the evening leg's
`PAGE_SOCKET[0].shutdown(...)` step. `PAGE_SOCKET[0]` is overwritten by every
websocket upgrade and `page_frames` gains an entry per connection, so the step
can shut a socket that is not the live page's and accept another reconnect's
frames. The wait was already widened to 30 s; fix the cause instead: hold the
exact connection that will be shut and wait for a connection opened after it.
Mutation check: with the dusk line in `morning.js` `briefAsk()` removed, the step
must fail.

Done-check: the cockpit leg passes three runs in a row.

### C. hai-surface: quiet group chats, then do not disturb — [x] 6f50694, 1eced76, a9efe70, docs a889df7 (full gate and hai-window restart wait on a peer's uncommitted work)

1. A `quiet` field on a notification. `matrix_notify` decides it per message:
   quiet when the room is not in `m.direct` and has no `global/room/<room_id>`
   rule whose first action is `notify`. Read the room rules once per poll with
   the token it already holds. `gateway.announce_message` puts `quiet` on the
   event, and `translate.py` carries it next to `cinny`. `avatar/state.js` then
   skips `showToast` and `fireCue`, `avatar/link.js` skips the orange line, and
   `cockpit/app.js` keeps the row out of the dock line (`showTopNotice`). Nothing
   else changes: the Activity row and `_matrix_dot` stay as they are.
2. Do not disturb. Gateway state is written atomically to
   `~/.local/state/hai/` (like `shutdown.py`), set by a cockpit-principal-only
   message and sent to pages in the snapshot and as a frame. While it is on,
   every notification is marked `quiet` at the one door they all pass through
   (`translator.bus` or `emit`). The cockpit header gets a button beside
   `#head-music`.
3. Mail never pops up (owner, 2026-10-14: "them being in activity is enough").
   In `translate.py`'s `notification` branch, a notification from a mail app is
   marked `quiet`, beside `is_message`: an `is_mail(app, body)` matched by app
   name or web origin like `is_message`. The default list is `thunderbird`,
   `mail.google.com`, `gmail`, `outlook`, `evolution`, `kmail`, `geary` and
   `proton`. A `HAI_MAIL_APPS` setting replaces it, the same way
   `HAI_MESSAGING_APPS` does. Unit test per app plus one for the setting.

A quiet notification (group, mail, or anything under do not disturb) gets no
popup card, no orange line under the orb, and no orange line at the top of the
cockpit (`showTopNotice`); the owner restated this for mail on 2026-10-14.

Docs: `hai-os/docs/notifications.md`, which is the page the Activity panel's
"?" opens (`library.py` entry `notifications`, `panels=("activity",)`), so the
owner reads it there. It must say, in the "Where a notification appears" table
and the orange-line section: group chats and mail are quiet and why; how to make
a group pop up (Messages, the room's menu, Notifications, All Messages); what do
not disturb does and where its button is; and the `HAI_MAIL_APPS` setting.
Also `hai-os/docs/messaging.md` for the group rule.
Done-check: unit tests for the quiet decision (direct, group, group with an
"All Messages" rule, muted) and the do-not-disturb state. A selftest step sends a
quiet notice and checks that no toast is posted while the Activity row appears,
seen failing first. The gate passes.

### D. hai-surface: the morning screen goes back in time — [x] 257ef85, aa4ef41, a4b4cef, docs 097c113

Previous-day and next-day buttons on the morning page; next is disabled on
today. An optional `date` (YYYY-MM-DD, validated, never in the future) on the
`morning`, `day` and `brief` socket messages, passed to the functions that
already take a time (`day.read(now)`, `brief.read(..., now)`, `agenda.read`,
`facts.review`). `agent_runs` and `commits` gain an end bound. A past day reads
the brief cache (`$XDG_STATE_HOME/hai/brief/<date>.json`) and never generates a
brief. The mail section is hidden on a past day. The journal box shows that
day's note. `morning.js`'s today-only cache stays today-only.

Docs: `hai-os/docs/morning.md`.
Done-check: unit tests with a fixed past date; a selftest step presses previous
and sees the date and that day's cached brief, seen failing first; the gate
passes.

### F. hai-surface: cockpit load time, measured first — [ ]

Add `performance.mark` at DOMContentLoaded, the socket opening in `app.js`, the
`layout.read` answer in `layout.js`'s `storedLayout()` and the end of
`showPage()`, and log the deltas with `console.info`. Read them on the running
`hai-surface.service` with a headless browser and a throwaway profile, never a
window on the desktop. Then cut the largest delay. In order of likelihood:
render the layout cached in localStorage at once and re-render only if the
gateway's copy differs (the gateway stays the source of truth, and `LAYOUT.md`
must say so); `defer` the classic scripts. The commit body records the numbers
before and after.

Done-check: the before and after numbers, measured the same way, and the gate
passes.
