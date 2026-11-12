# The owner's phone app joins Talk (2026-11-12)

The owner asked (2026-11-12, 15:10) for a special version of the phone app for himself: its chat is the cockpit's Talk, reached directly, and the code for it gets into the app only when the APK is built with a certain argument. A friend's build never carries it.

Today his phone uses the same app as his friends. The door (hai-context :18710) knows his login (`own.py`, `OwnerDoor`), so he has no cap and priority, but `/agent` still sends him to a small per-login guest engine with the guest tools, no memory, no Talk history and no approvals.

## Shape (plan by Claude)

The phone app speaks the cockpit's own socket protocol. The cockpit's Talk is hai-surface's AG-UI WebSocket on :18700 (`gateway.py`): one live thread (`SurfaceState`), its replies made by the main engine as `surface`, with tools and long-term memory, and saved talks in `talks.py`. The phone joins that same thread, so a question asked on the phone shows in the cockpit and the reverse.

- **hai-surface**: a new principal `phone`. It may send only `chat`, `chat.stop`, `resync`, `talk.list`, `talk.new` and `talk.open`; everything else stays the cockpit's. `approval` stays cockpit-only (see Open, below).
- **hai-context, the door**: a WebSocket route `/talk`, for the owner's login only (`OwnerDoor.is_owner`) and only from the app's WebView origin (`guest_engines.APP_ORIGINS`). The door opens its own socket to hai-surface with the `phone` token, which it reads in-process from its own token store, and relays frames both ways. A frame from the phone whose `type` is not in the list above is dropped at the door too. The APK holds no secret: the phone's credential is its Tailscale identity.
- **EvolveJarvis app**: the owner build is the phone build plus `VITE_OWNER_TALK=1`. A Talk page reached from the sidebar shows the live thread (its messages and tool calls drawn with the app's existing `MessageBubble`), a composer, Stop, and the list of talks (new, open). The code sits behind `import.meta.env.VITE_OWNER_TALK === '1'` and a dynamic import, so Vite drops it from every other build. The guest chat and its code are unchanged.
- **Build**: `VITE_OWNER_TALK=1` on the existing Android build. Its updater reads `android-owner.json` instead of `android.json`, so a friend's release never replaces his build.

Rejected:

- Loading the cockpit's page itself in the APK: it is a desktop dashboard (GridStack panels, terminals, a WebKitGTK token script), and the door would have to serve the cockpit and its token to the phone.
- Routing the app's normal chat to the main engine's `/v1/chat/completions` as another principal: it would be a second thread beside Talk, not Talk, and long-term memory is written only for `surface`.
- A token baked into the APK: extractable from the file, and it would work from any device.

Side effects the owner should know:

- Opening an old talk or starting a new one from the phone switches the cockpit's live thread too: there is one live thread.
- `tokens/phone` is a file under `~/.config/hai/tokens/`, readable by every process of his user, like `tokens/cockpit`. That is no new exposure, but an agent that reads it could chat in Talk as the phone.
- Every file in `tokens/` is also a principal of hai-context's :18701 proxy; `phone` gets no escalation rights there (only `gateway` may escalate).

## Chunks

1. **hai-surface `phone` principal.** Files: `src/hai_surface/config.py` (`PHONE`), `src/hai_surface/handlers/__init__.py` (a rule `TALK`: cockpit, phone, or `owner()`), `handlers/chat.py` (the six kinds), `gateway.py` (`talk_listing` admits `phone`), tests, `docs/` page on principals. hai-os: `machine/install/install.sh` and `machine/install/setup_state.py` `PRINCIPALS` gain `phone`. Constraints: work in a git worktree, merge `--no-ff` (git_sync restarts hai-surface on the commit). Done: a test enumerating `HANDLERS` shows `phone` allowed exactly those six kinds and refused every other; the hai-surface gate passes.
2. **hai-context `/talk` door route.** Files: `src/hai_context/guests.py` (the route, beside `/agent`), `config.py` (`HAI_SURFACE_URL`, default `ws://127.0.0.1:18700/`), `pyproject.toml` and `uv.lock` (`websockets`, which uvicorn needs to serve a WebSocket and the door needs to reach hai-surface; git_sync's lock step heals other boxes), tests with a fake surface socket and a fake tailnet whose owner is `test-harness@hai.invalid`, README. Constraints: refuse before accepting (no login, a guest's login, a foreign origin); the token never leaves the process; frames capped in size. Done: tests show each refusal, the relay both ways, and a dropped `approval` frame; the gate passes; a hai-context restart waits for the 5-minute guest rule.
3. **EvolveJarvis owner Talk page.** Files: `frontend/src/lib/talk.ts` (socket client and AG-UI reducer), `frontend/src/pages/TalkPage.tsx`, the sidebar entry and route behind the flag, `vite-env.d.ts`, tests, `androidUpdate.ts` (owner manifest). Constraints: no change to the guest chat path; nothing personal. Done: vitest for the reducer over a recorded snapshot and stream shape; the phone check drives the page against a fake door socket; a guest build's bundle has no trace of the Talk code (grep for a marker string finds 0), the owner build's has it.
4. **Owner APK.** Build with `VITE_REMOTE_AGENT=1 VITE_OWNER_TALK=1`, publish `android-owner.json` and the APK to the updates folder, install on the emulator against a fake door socket. Done: the emulator shows the Talk page drawing a fake thread and sending a chat frame. The real check is on the owner's phone: he installs it from the door.

Each chunk is verified before the next. Chunks 2 and 3 share one contract: the frames on `/talk` are exactly hai-surface's socket frames.

## Open

- Approvals from the phone: decided by the owner on 2026-11-12 (yes), built the same day (D.128, Progress below).
- Voice, pictures and documents on the Talk page: not in this first version.

## Progress
- Chunk 1 done (2026-11-12): hai-surface 80328f2 (merge of e9e5a88), the `phone` principal and the `TALK` rule; hai-os 0fd47b9, install.sh and setup_state mint `tokens/phone`. Not live until the token exists and hai-surface and hai-context restart after it.
- Chunk 2 done (2026-11-12): hai-context b5147a2, `/talk` in `guests.py`. Under real uvicorn (`scripts/check_talk_door.py`) no login, a guest and a foreign origin get HTTP 403, the owner gets the snapshot, and an approval frame never reaches hai-surface. hai-os 3b5a025 records the socket in `machine/contracts`. git_sync restarted hai-context at 15:45 with it.
- Chunk 3 done (2026-11-12): EvolveJarvis 1c7b172c, plus a fix found in review: a chat carries the last 40 lines, as the cockpit does (sent whole, a long thread would pass the door's 256 KiB cap and close the socket). The drawer asks for a fresh talk list each time it opens.
- Token and live check (2026-11-12): `tokens/phone` exists (0600), and both services started after it. On the live hai-surface, the `phone` principal got the state snapshot and a `talk.list` answer; its `approval` frame was refused (log: refused 'approval' from principal 'phone'). The real owner path through the door (his Tailscale login) is untested: tests forge only the harness login.
- Chunk 4 done (2026-11-12): owner APK 1.0.19 published as `HAI-OS-owner_1.0.19.apk` with `android-owner.json` in the door's updates folder (EvolveJarvis `guest-updates.py android ... owner`, 72658400; friends' `android.json` stays 1.0.18). On the emulator (`android-talk.mjs`, EvolveJarvis bbcc5827), the menu shows Talk; the page asked for `wss://<door>/talk`; status Live; 2 messages became 4 after a chat; the approval line showed; the drawer listed 3 talks. Next: the owner installs it on his phone and opens Talk; then his decision on approvals from the phone.
- A friend's release does not rebuild the owner APK: each release should also run the build with `VITE_OWNER_TALK=1` and `guest-updates.py android <v> <door> <apk> <out> owner`.
- Owner-only updates (2026-11-12): the door served every file in the updates folder to any listed guest, so the owner APK 1.0.19 was reachable by friends on the guest list (tailnet only, never the internet). It was pulled from the folder at 16:09. hai-context 9b8bad9: a file with `-owner` in its name now answers a guest with a 404 and is served only to the owner (test red with the guard removed).
- Approvals from the phone (2026-11-12, D.128): hai-surface 7d2a24b (merge of 53a4181) puts `approval` under `TALK` and turns a phone's `always` into a one-off answer. hai-context 0b6452a relays `approval` on `/talk`. EvolveJarvis 42bd33dd shows each pending card with Approve and Deny on the Talk page. Checks: the hai-surface gate passed (1988 tests); in a headless browser and in owner APK 1.0.20 on the emulator (`talk.mjs`, `android-talk.mjs`), the card showed, Approve sent `{type: approval, id, decision: approve}` to the fake, and the card cleared. Live at 16:16: as the `phone` principal, an approval for a made-up id reached the engine (404, `approval.failed`), not refused. Owner APK 1.0.20 is published on the owner channel; the owner login gets 206 on `android-owner.json` and the APK, and the link was mailed. The real-phone check is the owner's.

## Next: an approval reaches the owner's phone (agreed 2026-11-12, 16:25)

The owner chose: an in-app notification, plus a mail fallback. Today a card shows only while the Talk page is open, and Android suspends a backgrounded app.

1. **App (EvolveJarvis).** When a new approval id appears in `talk.pending` while the app is away, send one system notification ("Approval waiting", then the card's `what` and `who`). Use the helper behind `lib/answer-notify.ts`: split out a `notifyWhenAway(title, body)` that `notifyAnswerReady` also uses. Add a vitest, rebuild the owner APK (1.0.21), and publish it on the owner channel.
2. **Mail fallback (hai-surface).** When an approval stays pending for 60 s and the desk is idle (`desk_idle.Desk`, as `shutdown.py` uses it), hai-surface runs a command the owner configures, once per approval id. Its argv is the title and a short body: tool and agent, never the arguments. The command lives in the owner's own config, not in tracked code, and is off by default on every box. On his box it would be `~/.claude/hooks/notify-mail.sh`. Test with a fake command. Document it on the `docs/talk.md` phone section.
3. **Claude Code questions too (owner, 2026-11-12, 16:27).** When a Claude Code session asks the owner something (AskUserQuestion, a permission prompt, its Notification hook), his phone gets a notification by the same path. First read how Claude Code alerts reach the mail today: `~/.claude/notifications.md`, `~/.claude/hooks/notify-context.sh` and the Notification hooks in `~/.claude/settings.json`. Today a mail goes out only while `/rc` is on or a shutdown is armed. Then extend that same mechanism, rather than building a second one: a Claude Code question while the desk is idle sends one mail, the same idle rule as part 2.
