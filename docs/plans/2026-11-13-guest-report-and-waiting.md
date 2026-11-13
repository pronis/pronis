# Guest app: report a chat, see the line, start without false alarms

Asked by the owner on 2026-11-13 after using 1.0.18. Ships as guest app 1.0.19 once every chunk is verified (a release is part of the ask).

## What the owner reported

1. The 1.0.18 share button (top bar of the open chat, `ShareChatButton` in `EvolveJarvis/frontend/src/components/ReviewConsent.tsx`) looks like "share with others", not "report a problem", and offers no box to say what went wrong.
2. It should sit with the Copy and Regenerate actions under an answer (`components/Chat/MessageBubble.tsx`) and be a thumbs-down.
3. At start the app says the speech backend and other things are unreachable while they are only loading; it should say they are loading.
4. The app takes a while to open; it may be waiting for the model before it starts.
5. A friend should see that the model is busy before sending, not only after.
6. The wait display ("Waiting for the shared model — 2 ahead", English only, a small phase line) should be clearer.

## Contract between the chunks

- `POST /reviews` (door, `hai-context/src/hai_context/guests.py`, validation in `reviews.py`): the chat form `{conversation, model, app_version}` may also carry `note` (string, at most 2000 characters, may be empty) and `flagged` (integer index into `conversation` of the answer the friend marked, or absent). Old bodies stay valid. Both are stored and returned by `GET /v1/guests/reviews`; erased with the row within 24 hours like the rest.
- `GET /queue?model=<id>` (door, guests only, same identity check as `/reviews`): `{"busy": bool, "owner_requests": int, "friend_answered": bool, "friends_waiting": int}` for the lane that model is served from. Counts only, never a login or what anyone asked.
- While a friend's streamed request waits, the door keeps sending `: queued <n>` and adds before it `: queue-detail {"owner_requests": int, "friend_answered": bool, "friends_ahead": int}`. Engines before 1.0.19 ignore the new comment.
- The engine (`src/openjarvis/engine/_openai_compat.py`, `server/routes.py` `queue_message`) passes the detail on: the `status` SSE event gains `data.queue = {ahead, owner_requests, friend_answered, friends_ahead}` beside its `message`.

## Chunks

1. **Door (hai-context).** `note` + `flagged` on reviews, `GET /queue`, the `queue-detail` comment. Files: `reviews.py`, `guests.py`, `gate.py` (a counts-only view if `snapshot` is not enough), tests beside them. Done: hai-context suite green, a test per new field and route, an old 1.0.18 body still accepted, a guest without identity refused on `/queue`. Restart of hai-context waits for an idle door (CLAUDE.md, Checks).
2. **Report button (EvolveJarvis frontend).** Thumbs-down in the answer's action row beside Copy and Regenerate, shown in the guest build only, on finished answers. Opens a dialog: a text box "What went wrong?" (optional), the existing honest-limits text, "Send to {owner}". Sends the whole chat plus `note` and `flagged`. The top-bar share button goes. EN and FR. Files: `MessageBubble.tsx`, `ReviewConsent.tsx`, `lib/reviews.ts`, `ChatArea.tsx`, their tests. Done: vitest + `tsc -b --noEmit` green; a test that the dialog sends the note and index; screenshot of the action row and dialog in a headless build.
3. **Busy before sending, clearer wait (EvolveJarvis engine + frontend).** Engine passes `queue` detail on the status event. Frontend: while waiting, the answer bubble shows a clear card ("In line: 2 ahead of you — {owner} is using the model / 1 friend before you"), EN and FR, instead of the bare phase text; above the message box of a guest build, a line polls `GET /queue` every 10 s while the chat is idle and says the model is busy and why. Files: `_openai_compat.py`, `routes.py`, `frontend/src/lib/sse.ts`, `InputArea.tsx`, a new small component, tests. Done: engine tests for the detail passthrough (break the parser once to see red), vitest + tsc green, screenshots of both states.
4. **Start without false alarms, start faster (EvolveJarvis frontend + desktop shell).** Sources probed before the engine first answers show "starting…" and raise no "is offline" notification until a grace window passes (`lib/sources.ts`, `lib/notifications.ts`, `SettingsPage.tsx` speech line). Then measure the desktop guest app's start (AppImage, cold) and find what it waits for; fix if it waits on the model before showing the window. Done: tests for the starting state, a measured start time before and after with where it was measured.
4b. **Pictures reach a model that can see them (door, with chunk 1).** Found in the chat the owner sent from his family's app (review of 2026-11-13 12:00): a photo went to the card's text-only Nemotron 4B, which answered "I see no image" and later "I have no tool to analyse images". `guests.py` sends a request to a lent box only when its model name is not one the card lists (around line 1114), and nothing refuses an image for a text-only model. Fix: a request carrying an image (`boxes.image_count`) goes to a lent box when one is lent to this guest, whatever name it asked; with none, the door answers 4xx `no_vision` ("this model cannot read pictures") unless the owner's setting says the card reads images (default off). Chunk 3 maps `no_vision` to a clear EN/FR message in the app.
5. **Release 1.0.19** after chunks 1–4: rebuild, sign, publish through the door as 1.0.18 was (`docs/plans/2026-11-11-phone-images-and-labels.md` records the steps), update `docs/sharing.md` and `docs/guest-guide.html` (EN and FR).

## State

- 2026-11-13 12:45: chunk 1 + 4b in hai-context `555edfd` (setting `card_reads_images` in `sharing.json`, `no_vision` is 400), not yet live (hai-context restart waits for an idle door). Chunk 2 EvolveJarvis `7c2b70b7` + `dd7079e7` (note box first). Chunk 3 `f7aa4edf`. Chunk 4 running. Added: the `.deb` updates itself (EvolveJarvis `7efdc57e`, manifest key `linux-x86_64-deb`; hai-context `2fb895a` stable link `OpenJarvis_latest_amd64.deb`); the live 1.0.18 `latest.json` got its `.deb` entry by hand, both Linux signatures verified with the updater key.
- 2026-11-13: plan written; chunk 1 started. Separately, a subagent diagnoses the picture chat the owner sent from his family's app.
