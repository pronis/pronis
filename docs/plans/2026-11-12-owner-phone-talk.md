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

- Approvals from the phone: the owner's call. Today only the cockpit approves, which is the main protection against someone who has taken over his chats (DECISIONS, @jarvis). Until he decides, the Talk page says that an approval waits in the cockpit.
- Voice, pictures and documents on the Talk page: not in this first version.

## Progress
- Chunk 1 done (2026-11-12): hai-surface 80328f2 (merge of e9e5a88), the `phone` principal and the `TALK` rule; hai-os 0fd47b9, install.sh and setup_state mint `tokens/phone`. Not live until the token exists and hai-surface and hai-context restart after it.
- Chunk 2 built, not committed yet: hai-context `/talk` in `guests.py`, `surface_url`, `websockets` 17.4 in the lock, `tests/test_guest_talk.py` (8 tests; full suite 1044 passed). Still to check: the refusal under real uvicorn (TestClient only so far).
- Chunk 3 built, not committed yet: EvolveJarvis `lib/talk.ts`, `pages/TalkPage.tsx`, sidebar and route behind `VITE_OWNER_TALK`, `android-owner.json` in the owner build; vitest 457 passed, tsc clean; the guest bundle has no Talk code, the owner bundle has it; the headless phone check against a fake socket drew the thread, streamed a reply and sent the chat frame.
