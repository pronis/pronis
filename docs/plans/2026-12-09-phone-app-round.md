# The phone app: a round of fixes, the Pronis name, self-update, approvable notifications (2026-12-09)

The owner asked (2026-12-09), about his own phone build (plan `2026-11-12-owner-phone-talk.md`, D.128) and the app in general:

- edit a message already sent in a chat;
- the owner's app opens on Talk, on the last talk, by default;
- a notification when an answer arrives while he is not looking at it;
- no error when he leaves the app in the background after asking and the answer comes;
- rename the app to Pronis;
- update itself the way the Belfry app does, instead of opening a browser to download the APK and then tapping the APK;
- the notification for the `code` ask, and for the new web-search ask (a `web_search`/`research` card raised by the sink policy, D.160/D.173), carries an **Approve** button and the full context of what is asked.

Releasing on GitHub waits (owner); nothing here publishes a release.

Already done the same day, outside this plan: approval cards wait 30 minutes on the owner's box (`approval_timeout_seconds = 1800` in his `~/.openjarvis/config.toml`, documented in `docs/trust.md`), and a sink-policy refusal the owner was asked about now says he was asked and did not approve (EvolveJarvis b9b861d9).

## Where the code is

- The app: `engine/frontend` (React + Vite, Tauri; Android in `src-tauri-android`). Owner Talk: `src/pages/TalkPage.tsx`, `src/lib/talk.ts`, `src/lib/talkLive.ts`; notifications `src/lib/notifications.ts`; updater `src/lib/androidUpdate.ts` and `src/components/Desktop/UpdateChecker.tsx`.
- Talk's server side: hai-surface's socket (`surface/src/surface/gateway.py`, `handlers/chat.py`), relayed for the phone by hai-context's door `/talk` route (`context/`). Approvals from the phone: D.128.
- The approval card's content: EvolveJarvis `security/approval_gate.py` (payload), the `code` tool's card (`docs/trust.md`, "Starting coding work always asks").
- User docs: `docs/talk.md`, `docs/sharing.md` (installer names, updates folder), `docs/trust.md`, the app's own guide (`src/lib/guestGuide.ts`).

## Chunks

Each chunk is its own branch in its own worktree (`git worktree add ~/.cache/worktrees/<topic> -b <topic> origin/main`, per repo), a draft pull request, never merged by the agent; the owner squash-merges. Each is verified before the next starts.

1. **Background answer without error.** Reproduce first: the Talk socket closing while the app is backgrounded (Android suspends the WebView) and the answer arriving meanwhile. The fix reconnects on resume and replays the thread (the socket already replays its feed on reconnect, `replay: true` in hai-surface), so the answer shows and no error is drawn for a close the app caused itself. Done: a vitest over `talkLive`/`talk.ts` for close-then-resume showing the reply and no error line; one emulator run backgrounding the app mid-answer.
2. **Opens on Talk, last talk.** In the owner build only (`VITE_OWNER_TALK === '1'`), the start route is Talk and the talk shown is the live one (the last talk). A guest build is unchanged. Done: a test of the start route per build flag; the guest bundle still has no Talk code (the existing marker check).
3. **Notification when an answer arrives unseen.** When a reply finishes while the app is in the background or another page is shown, a local notification with the talk's name; tapping it opens that talk. Reuse `notifications.ts`; no second mechanism. Done: a unit test of "seen vs not seen"; the emulator shows one notification per reply, none while Talk is on screen.
4. **Edit a sent message.** Talk: editing the owner's last message re-sends it as the new turn (find whether hai-surface's `chat` kind or the engine's managed agent already supports replacing the last user turn; if not, the smallest server change, in the repo that owns the thread). Guest chat: same behaviour on its local history. State in the PR which turns can be edited (proposed: the last user message only). Done: tests for both chats; the edited text is what the model receives.
5. **Approvable notifications with the full context.** The phone notification for a waiting card (the `code` ask and the sink-policy `web_search`/`research` ask, then any card) shows what is asked in full: the tool, the task or query, the folder, why it asks (the taint labels in words: "the turn read your chat / a private note"), and who asks. It carries **Approve** and **Deny** actions that send the same one-off `approval` frame the Talk page sends (D.128: `always` forced false), so no new authority. Open question for the owner, to raise in the PR and not decide alone: the lock screen shows the content or only "Pronis needs your approval" until unlocked (Android `VISIBILITY_PRIVATE`); the default proposed is private. Done: a test that the notification action sends exactly the Talk page's approval frame; the emulator approving a fake card from the notification shade.
6. **Self-update like Belfry.** Read how the Belfry app installs its own update (source or docs on the web, `opensourcevillage.org`), and do the same: download the APK from the door inside the app, verify it (the size and a sha256 in `android.json`/`android-owner.json`, added by the publishing step), and hand it to Android's package installer (`REQUEST_INSTALL_PACKAGES`), so one tap updates. The APK is still fetched only from the door. Done: a unit test of the manifest check (hash mismatch refused); an emulator update from version N to N+1 against a local fake door.
7. **Rename to Pronis.** The app's display name, launcher label, window title, about text and installer names become Pronis (`Pronis_latest_amd64.AppImage`, `Pronis_latest.apk`, ...), with the old `OpenJarvis_latest_*` and `HAI-OS_latest.apk` names still served by the door until the rename plan's R7 (`2026-12-04-pronis-rename.md`), so a friend's link keeps working. **The Android `applicationId` and the Tauri `identifier` stay as they are** unless the owner decides otherwise: changing them makes Android treat it as a different app, so every friend would have to uninstall and reinstall and lose the app's data. Raise this as a question in the PR. Done: a grep of the built bundle and APK shows the new name and no user-visible old one; the door serves both installer names.

## Constraints for every chunk

- `machine/alignment/ENGINEERING.md` and each repo's `CLAUDE.md`. Nothing personal in a tracked file. A guest build never carries owner code.
- Tests and gates run unsandboxed; each repo's `./.conductor-check` closes the chunk, its closing line quoted in the PR.
- Docs in the same change: `docs/talk.md` (Talk on the phone), `docs/sharing.md` (installer names, update), `docs/trust.md` (approving from a notification), the app guide.
- No release, no tag, no upload to GitHub. Building an APK for the emulator is fine; publishing to the owner's door updates folder waits for him.

## Progress

- 2026-12-09: plan written; chunks handed to one Opus agent, in order.
- 2026-12-09, chunk 1: pronis/engine#13. Two causes fixed, each with a test that fails before: a background agent's failed run drawn as Talk's error, and a late watch tick after a freeze read as door silence. The owner's exact error was not reproduced: headless (150 s freeze) and the emulator (330 s in the background) recover on the baseline too.
- 2026-12-09, chunk 2: pronis/engine#12. The owner build moves `/` to `/talk` once at start; the guest bundle has no Talk marker. `frontend/check.sh` fails on origin/main too ("no api-offline notification"), unrelated.
- 2026-12-09, chunk 4: pronis/engine#11 and pronis/context#12 (the door change has to merge first). Talk edits the last question through surface's `chat.regenerate`; the engine's own chat already edits any message. Which messages may be edited is asked in the pull request.
- 2026-12-09, chunk 3: pronis/engine#14 (stacked on #12). "Answer ready" once an answer asked from the phone ends away from Talk: an in-app notice on another page, an Android notification (talk name only) in the background, nothing on Talk. Emulator: 0 on screen, 1 in the background.
- 2026-12-09, chunk 5: pronis/engine#15 (stacked on #14). The background listener draws the approval with who, why and the arguments, with Approve and Deny sending the page's exact frame. Emulator: both pressed in the shade, frames matched, cards gone. Lock screen kept private; asked in the pull request.
- 2026-12-09, chunk 6: pronis/engine#17. One-tap update through PackageInstaller with size and SHA-256 from the manifest; also fixes Settings' Check now doing nothing on the phone. Emulator: 1.0.902 to 1.0.903 against a fake door; a zeroed checksum refused. The app guide explains it. pronis/engine#16 fixes a flaky imap_draft test the gate hit.
- 2026-12-09, chunk 7: pronis/engine#18 (stacked on #17) and pronis/context#13. APK files and the door's stable links take the Pronis name, the old links kept for good, since some were already sent; visible strings and save folders renamed. applicationId, the Tauri identifier and the desktop productName kept; asked in the pull request.
- 2026-12-15: every engine pull request above merged on 2026-12-09, but the door change (pronis/context#12) did not, so until it lands the app's edit of the last question is dropped at the door without an error. pronis/context#13 adds the new installer names. Later phone work: pronis/engine#20 (follow, stop and a saved copy of talks) and pronis/engine#21 (one ring per waiting Claude Code question), merged on 2026-12-14.
