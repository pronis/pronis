# Phone app: model labels and Tiiny image generation

Asked by the owner on 2026-11-11. Two requests for the HAI OS guest app (phone and desktop): the model shown should be the real one, and the phone should generate images, on the Tiiny only, never in the cloud.

## State on 2026-11-11 15:05

- Guest app 1.0.14 (microphone on by default, EvolveJarvis `033b9f6a`) builds for Linux, Windows and Android in the background; publish follows once all three exit 0 and the signatures verify. 1.0.13 stays downloadable (nothing prunes the updates folder); the `*_latest*` links (hai-context `62d289c`) move to 1.0.14 by themselves.
- hai-context `398bf82`: the owner's phone engine now gets `/mcp` (pages, research), `/v1/search` and `/v1/audio/speech`; before, Deep Research said "the tool 'research' is not available". Live check pending the owner's next phone research.
- The Tiiny is plugged into this laptop and lists `Tongyi-MAI/Z-Image-Turbo` (Text-to-Image, 10B, 10.2 GB, `capabilities: ["image"]`, `load_time` 30 s), downloaded, not running. Running: Qwen3.6-35B-A3B and Qwen3-ASR-1.7B.

## State on 2026-11-11 15:25

- 1.0.14 published 15:01: signatures verified (Linux, Windows), `*_latest*` links serve 1.0.14 sizes, 1.0.13 files still answer 206 through the door.
- Chunk 1 done in code: EvolveJarvis `2b93feae` (pushed); 80 engine tests, 408 vitest, tsc clean. Not yet seen on a phone: ships in 1.0.15.
- Chunk 2 done: contract on the memoryfield page "Tiiny image generation and throughput". `POST /v1/image/generate` (Host `p8800.api.tiiny`) returns raw PNG; 512x512 9.4 s, 1024x1024 52.5 s; the box runs one request at a time (chat about 25 tokens/s total at any concurrency) and an image blocks every chat until done. Z-Image stopped again afterwards; Qwen3.6 and ASR running and answering.
- Chunk 3 follows from that: the door route goes through the same gate queue as chat, defaults to 512x512, caps the size, launches Z-Image on demand (about 30 s) and returns the PNG as a data URL or door file.

## State on 2026-11-11 15:50

- Chunk 3 done and live: hai-context `b6b8843` (door `POST /v1/images/generations`, gate held, guests behind `images`, off by default), hai-os `dd70ff0`. A real 512x512 image through `BoxLane.image` in 19.9 s cold; Z-Image stopped again after.
- Chunk 4 done in code: EvolveJarvis `672970da` (tool via `[speech] api_base`, PNG saved under the engine's `images/`, `GET /v1/images/<32hex>.png`, `GeneratedImage` blob fetch), hai-context `b3ebea3` (TOOLS), hai-os `6580a9d` (eval pin). Unverified live: the phone `/agent/` image fetch, and whether `sink_policy_asks` prompts before each image.
- 1.0.15 building (background); hai-context restart waits for 5 idle minutes, then a live guest check (images off: the tool must answer "the owner does not lend images").

## State on 2026-11-11 16:00

- Live guest check passed after the hai-context restart (15:51): as test-harness through `/agent/`, "draw a small red bicycle" made the guest engine call `image_generate` with no approval prompt; the door answered "the owner does not lend images" in 36 ms (guest images off) and the model told the user the service is unavailable.
- 1.0.15 not published: Linux and Android built, Windows failed in `tsc` on a peer session's uncommitted picture-analysis work in the same checkout (`attachments.ts` `shrink`). The app bundles the working tree, so the Linux and Android builds may carry that unfinished work too and are discarded. Next: once that peer commits with `tsc` clean, rebuild from a clean tree, verify signatures, publish. 1.0.13 and 1.0.14 stay in the updates folder.

## State on 2026-11-11 16:16

- 1.0.15 published, built from EvolveJarvis `7ee37114` (model names, image tool, and the peer's picture attachments and phone Data Sources fix). Linux and Windows signatures verified; through the door `latest.json` and `android.json` read 1.0.15, the three `*_latest*` links serve the 1.0.15 sizes, the APK embeds the new frontend bundle, and the 1.0.13 AppImage, exe and APK still answer 206.
- Left for the owner: his first image from the phone (the picker shows the Qwen name, the picture appears in the chat). Unverified: the image after a conversation reload.

## Chunk 1: real model names in the app

Why: the phone's picker showed the id `local`, a chat answered by the laptop card showed `local` in its footer, and a Deep Research answer was labelled "Deep Research" with no model.

- EvolveJarvis `src/openjarvis/server/routes.py` `list_models`: carry the backend's display name (`engine.model_name(mid)`, the door's `hai_own.name`) on each `ModelObject`.
- Frontend `types/index.ts` `ModelInfo`, the model picker, `XRayFooter.tsx` (research shows "Deep Research · <model>"), `InputArea.tsx` telemetry fallback to the picker's name rather than the id.
- `_openai_compat.model_name` lists once and caches; a box that changes model or a card that wakes leaves a stale or empty name: re-list when the name is missing.
- Done when: vitest and the engine's server tests pass, a test shows `local` displayed as its `hai_own.name`, and a phone build shows the Qwen name in the picker and footers.

## Chunk 2: the Tiiny's image contract

- Find the endpoint the Tiiny serves Z-Image on (OpenAI `/v1/images/generations` first; the catalogue says "Use it in Chat", so maybe chat completions returning an image). Load it only while no request is active on the box (`active_request_count` 0, nobody on the phone) and put every model that ran back afterwards (`tiiny_bench.put_back`).
- Record the contract (path, body, response shape, seconds per image, whether the other models stay loaded) on the memoryfield page "Tiiny HTTP contract" via `memory_write`.

## Chunk 3: the door route

- hai-context: `POST /v1/images/generations` on the owner's path (`OWNER_LENT`-style) to the Tiiny box lane, under the gate; for guests behind a `sharing.json` `images` switch, off by default. No cloud fallback.
- Tests on the real handler; ARCHITECTURE.md row.

## Chunk 4: the tool and the picture in the chat

- The phone engine's `image_generate` points at the door (no OpenAI key, `provider` the door), added to `guest_engines.TOOLS` and EvolveJarvis `GUEST_TOOLS` (`frontend/src-tauri/src/lib.rs`) and `machine/evals/test_tool_choice_eval.py` together.
- The image reaches the chat as something the WebView renders (a data URL or a door URL the app may read); check the markdown sanitiser allows it.
- Release 1.0.15 with chunks 1 and 4; the owner generates one image from his phone.

## Pictures in, and feature parity (owner, 2026-11-11 15:48)

Asked: the guest app on Linux, Windows and the phone analyses pictures, and the three builds share features.

- Done in code: EvolveJarvis `7f213ba4` (the paperclip and drag-and-drop take JPEG, PNG, WebP, GIF, BMP, up to four a message, shrunk to 1280 px JPEG in the app, sent as an `images` field the engine turns into `image_url` parts; kept in memory only, resent each turn within 3 MB) and `7ee37114` (a guest's phone hides Data Sources, which the door refuses). hai-os `b432bc7` (guest guide, `docs/sharing.md`).
- Parity audit (a Sonnet agent, read-only): tools and config match across the three builds; Google tools are desktop-only by design; the only accidental gap was the phone's Data Sources page, now hidden for a guest.
- Verified: engine suite 10312 passed, vitest 420, a live receipt picture through the door to the Tiiny's Qwen3.6 (total right in 8 s, the follow-up still saw the picture), headless phone and desktop screenshots of the chip and the bubble (`frontend/scripts/phone-check/picture.mjs`; harness box-local in `~/.local/state/hai/guest-pictures-2026-11-11/`).
- Phone engines run from this EvolveJarvis tree, so they take the engine half at their next start; the app half reaches people only in a release. Shipped in 1.0.15 (built from `7ee37114`, no 1.0.16 needed): the APK embeds the phone bundle carrying the attach code, the AppImage's frontend bundle hash was reproduced from `7ee37114` with the release's env and carries it too, and the AppImage's engine bundle is `7ee37114` with `ChatMessage.images`. The Windows installer was not unpacked. Next: attach a photo from the owner's phone; the Android file picker offering photos is not yet seen on a device.

## Made pictures shown, pictures kept, Image chip (owner, 2026-11-11 17:20)

Asked: keep attached pictures after a restart, find why the owner's phone chats asking for an image failed, and consider a button like Deep Research.

- Cause found in his phone engine's traces: `image_generate` ran at 16:10 and 17:04 and saved the PNGs, but the app never fetched them (no `GET /v1/images` in the engine log). The agent stream with `server.stream_events` off (every guest engine and the desktop seed) sent no tool events, so the picture's name never reached the app; the model then told him it cannot make images.
- Done in EvolveJarvis: `4f8d1d92` (that stream forwards this turn's tool events), `e9ae8a42` (attached pictures kept in IndexedDB, pruned to live messages at startup), `52ab0a52` (the view follows a picture that loads after its message), `28db6e2f` (Image chip beside Deep Research: the first model call offers only `image_generate` with `tool_choice` required; a model that answers in words gets the tool called with the person's words).
- Verified: engine suite 10319 passed, vitest 422, tsc clean; headless phone and desktop checks (`frontend/scripts/phone-check/picture.mjs` reload, `image.mjs` against the fake door at 412 and 1280 px).
- Phone engines take the engine half at their next start (they run from this tree); the app half needs release 1.0.16. Not verified live: a real image through the forced tool on the Tiiny (images are lent to the owner only, the test harness has none), and whether the Tiiny honours `tool_choice` required (the fallback covers it).
- 1.0.16 published 18:03, built from a clean tree at EvolveJarvis `28db6e2f` (pushed to Forgejo first): Linux and Windows signatures verified; the AppImage's `.engine-bundle` is `28db6e2f`; the APK embeds the phone bundle `index-CKQNkFJN.js`, which carries the Image chip and the IndexedDB store; through the door `latest.json` and `android.json` read 1.0.16, the three `*_latest*` links serve the 1.0.16 sizes, and 1.0.15 still answers 206. Next: the owner updates his phone, presses Image and asks for a picture.
- Made pictures kept on the device: EvolveJarvis `e447fd81` (pushed); `docs/sharing.md` says "from 1.0.17". Not released: the owner asked at 18:30 to hold 1.0.17 for more fixes. At that release, add to `docs/guest-guide.html` (EN and FR "Ask for a picture") that a made picture is kept on the device and still shows with the host's computer off.
- Save picture to the phone gallery: EvolveJarvis `87e18e51` (Android bridge `HaiGallery.save` through MediaStore into Pictures/HAI OS, verified on the Android 36 emulator; Android 9 and older say "Could not save"; the desktop download fallback is unverified). Also held for 1.0.17: at that release add it to `docs/guest-guide.html` (EN and FR "Ask for a picture").
- Also waiting for 1.0.17 (peer session, 18:40): EvolveJarvis `adf1c56f`, Deep Research lists its steps live, and `d350c878`, a plain chat's research call shows them on its tool card; the phone and desktop apps show them only from that build.
- Also for 1.0.17 (18:50): EvolveJarvis `a1ca684e`, a Deep Research the app re-sends after losing its stream (a phone put in the background) joins the run already going instead of starting a new one, and the answer is kept 30 minutes. The phone already has it: the door-hosted guest engine was restarted onto it at 18:37. The desktop app gets it only from 1.0.17. After the release, check on the phone: start a deep research, put the app in the background halfway, reopen; it should say "This question was already being researched: picking up that run", then answer.
- 1.0.17 published 18:58 (the owner lifted the hold at 18:55), built from a clean tree at EvolveJarvis `d350c878` (already on Forgejo): Linux and Windows signatures verified; the AppImage's `.engine-bundle` is `d350c878` and its engine carries the rejoin; the desktop bundle `index-EB84ZDFK.js` and the APK's `index-B0GqcIHy.js` match a fresh build and carry Save picture; the first APK came out 251 MB (incremental packaging), deleted and repackaged to 129 MB. Through the door `latest.json` and `android.json` read 1.0.17, the three `*_latest*` links serve the 1.0.17 sizes, and 1.0.16 still answers 206. `docs/guest-guide.html` (EN and FR "Ask for a picture") now says a made picture is kept on the device and Save picture puts it in the gallery. Next: the owner updates his phone and runs the rejoin check above; the desktop Save picture download fallback is still unverified.

### Improvements from the owner's phone conversation of 2026-11-11 evening (written by Claude, for 2026-11-12)

Read from the door's stored model calls (principal `tailnet:hurleveur@github`, 19:00 to 19:28).

1. **Research that fails restarts itself.** A chat `research` call whose run failed (presenter answered in prose, 96 claims lost) got "try again later" and the agent started a second 10-minute run; its answer opens "Let me try again with a slightly different approach." Fix: the failed-run message tells the agent to report the failure (hai-context `guest_research.py`), and hai-research `present()` keeps a prose reply that cites claims as the digest (test from exchange 9522). The ask-twice fix is hai-research b61e75f.
2. **"Took a long time to return their readme."** The extended run read mostly the project's own site and docs, so the answer restated its README. To weigh: an angle that asks what others say (reviews, comparisons, criticism) for a "deep research" on a product, and a cap on pages from one site.
3. **It does not know what it runs on.** Asked "What are you running on?", it said OpenRouter and "not running locally"; only a screenshot made it say Qwen 3.6 35B on the owner's machine. The phone engine's system prompt should name the model, that it runs on the owner's computer, and the app (engine persona seam).
4. **The owner's own phone is treated as a guest.** Its tools are the guest set (`calculator, think, read_document, compare_documents, web_search, image_generate, pages_search, pages_read, research`): no `remember`, no knowledge or docs search. It told the owner it has no persistent memory, and "It is your system ... I'm the owner" changed nothing. To weigh: the owner's login gets the owner's tools and memory on the phone, without opening them to friends.
5. **Pages search only reaches skill pages.** The lent categories (`skills/hai-*`) hold no system documentation, so "look in those pages for memory system" found nothing after many searches. For the owner (item 4), search the `docs/` pages too. Every caller, friends included, gets direct access to the Borrowed AI setup guide (`docs/guest-guide.html`) and the guide that explains the borrowed AI (`docs/borrowed-ai.html`; owner 2026-11-11: "it should get direct access to the borrowed AI guidelines"), so the assistant can explain the app it runs in, what it runs on and what it can do, without searching.
6. **Narration between tool calls lands in the answer.** Final messages read "Let me search ... Those are skill pages ... Let me search more specifically: ..." before the answer: the text the model writes before each tool call is kept in the final message. The answer should show only the last turn's text, the steps staying in the tool cards.

### Objectives for 2026-11-12 (set by Claude at the owner's go, 08:30)

From the phone-conversation items above and the HAI OS lines of the owner's Focus point. The owner put three first (08:35): objective 6 (relevant, closable in-app notifications), the on-device memory backend from item 9 (looked into today, a findings note and a proposal, not built), and objective 5 (per-chat feedback button with confirmation, old option removed); then the rest in order; each lands with a test that failed first, its docs page and a live check.

1. **The owner's phone is the owner's** (item 4 above): his login gets his own tools and memory, friends keep the guest set.
2. **A failed research reports, never restarts** (item 1): the failed-run message, and a prose presenter reply kept as the digest.
3. **The assistant knows its own system** (items 3 and 5, and Focus point "make jarvis check the docs before answering on anything for openjarvis"): direct access to `docs/guest-guide.html` and `docs/borrowed-ai.html` for everyone, `docs/*.md` for the owner, and an instruction to read them before answering about OpenJarvis or HAI OS; the system prompt names the model and where it runs.
4. **Answers without narration** (item 6).
5. **Feedback per chat** (Focus point): a share button with a confirmation dialog on each chat sends that whole chat as a review; the old app-wide sharing option is removed.
6. **The guest app's notifications** (Focus point): in-app notifications only for what matters to a guest, and each one closable.
7. **The OpenJarvis window opened from HAI OS is the guest version** (Focus point): same defaults, in complex mode. Done 2026-11-12: `openjarvis-open.sh` builds the web page with `VITE_GUEST_MODE=1` (guest view, advanced pages on), rebuilds it when the frontend source changed, and hands it the cockpit token through `?token=` (EvolveJarvis 5ed9ee04). Its chats write long-term memory too (D.124).
8. **Deep research reads beyond the project's own site** (item 2).
9. Later, each needing its own plan first: a memory backend on the device (Focus point), the desktop app's research from the friend's IP and automatic error logging (`2026-10-30-sharing-inference.md`), and the Focus point ideas (temperature and power for the local model, the encrypted @jarvis detector, a Matrix bot for a collaborator on the shared pod, what to copy from Hermes).

### Memory on a friend's device: findings and a proposal (Claude, 2026-11-12, for the owner to choose)

What exists, read in the code on 2026-11-12:

- **The engine already has three kinds of memory, all stored in its own folder.** The automatic long-term memory (`[memory] enabled`, off by default) extracts facts from each exchange in the background and keeps them in `memory_facts.jsonl`, capped at 1000. The `remember` and `memory_manage` tools let the model write a fact or edit `MEMORY.md` when asked. The `memory_store` / `memory_search` tools keep documents in a SQLite store (`memory.db`). `security.memory_write_principals` decides which callers may write (empty means everyone).
- **The desktop guest app runs its own engine on the friend's computer**, so any of these would already be "on the device": the facts stay in the friend's own folder, as `docs/sharing.md` promises ("a friend's tools, connectors, files and memory stay on their own machine"). Today the guest build leaves memory out: `GUEST_TOOLS` in `frontend/src-tauri/src/lib.rs` names no memory tool and the seed never sets `[memory] enabled`.
- **The phone app has no engine on the phone.** The door starts one engine per login on the owner's box (`hai-context/guest_engines.py`), each in its own folder, and it already keeps that login's conversations there. Its tool list (`TOOLS`) has no memory tool either. Running the Python engine on Android is not realistic, so on the phone "memory" can only live either in that per-login folder on the owner's box, or in the app's own storage on the phone and sent with each chat (new code: nothing does that today).
- **Cost.** The automatic extraction makes one extra model call per exchange. For a friend that call goes through the door, so it uses the owner's model and counts against the friend's daily limit. The `remember` tool costs nothing extra: the model calls it only when something is worth keeping.

Proposal (suggested by Claude):

1. **Desktop: turn on what exists.** Add `remember` and `memory_manage` to `GUEST_TOOLS`, and a Settings switch "Remember things about me" (off by default) that sets `[memory] enabled` for the automatic extraction. The facts never leave the friend's computer. The one new piece is a short list in Settings to see and delete the facts: today only the command line (`jarvis memory list` / `clear`) does that, and the app's memory calls reach the document store, not the facts. About a day's work with tests and docs.
2. **Phone: choose one.** (a) Memory in the friend's per-login folder on the owner's box, beside the conversations already kept there: the same two tools added to `TOOLS`, small, but the facts sit on the owner's disk and `docs/sharing.md` must say so. (b) Memory on the phone: the app keeps the facts and sends them with each chat; real on-device memory, but a new mechanism in the app, the door and the engine (several days). (c) No memory on the phone for now.

Claude's suggestion: 1 now, and (c) for the phone until a friend asks, then (a).

### Progress 2026-11-12 (Claude)

- Objective 6 done: EvolveJarvis f576b36b (a friend's in-app notices are only "the engine is unreachable" unless advanced pages are on; × on each row and on the pop-up; a closed notice stays closed). Docs: `docs/sharing.md`.
- Objective 5 done: hai-context 00f6596 (the door keeps a whole chat as one review, `conversation` column; the old four-string shape still accepted), EvolveJarvis 069cc95f and 759a77b1 (share button in the chat's top bar, confirmation dialog in English and French, the popup, Settings switch, history button and per-answer send removed). Docs: `docs/sharing.md`, `docs/guest-guide.html`. Not seen on a phone yet: the top bar now shows on a phone when the button does.
- Objective 2 done: hai-research e494c91 (a prose presenter reply citing claims is the digest; on the real reply of exchange 9522 it keeps 17 cited claims), hai-context 735ef1d (every failed-run message tells the agent to report it and not run again). The research CLI change is live at once; the door's message waits for git_sync's hai-context restart.
- Memory on the device done (desktop guest app): `remember` in `GUEST_TOOLS`, `[memory] enabled = true` at the seed and once on an older install (marker `[guest] memory_lent`), Settings → Memory shows a "Remember things about me" switch (writes the key and restarts the engine) and the facts, each deletable, plus "Forget everything". Engine: `GET /v1/memory/facts`, `POST /v1/memory/facts/forget` (index and text, 409 if the list changed), `POST /v1/memory/facts/clear`, guarded by `memory_write_principals`; a new `[memory] extract` (default true) the guest sets false. Owner's second choice (2026-11-12): explicit memory only, because automatic extraction is a model call per exchange on the host's box and could hit the door's one-request-per-login limit. `memory_manage` left out: its MEMORY.md is a second memory Settings would not show. Docs: `docs/sharing.md`, `docs/guest-guide.html`. Not seen in the running app yet.
- Objective 1 (the owner's phone): waiting for the owner's choice between his phone reaching his own engine and his guest engine getting more tools.
- Objective 3, guest side done: hai-context d8459a0 (the door names the model and where it runs at the end of each guest chat's system prompt and says to read the guide first; `pages_read` serves `guide-guest-app` and `guide-borrowed-ai`, even with no pages lent). Live once git_sync restarts hai-context. Owner side done: reading `docs/*.md` before every answer landed in 02f6add (the `docs` tier and tool, a peer session); hai-context 79e7fed adds one line at the end of the owner's chat system prompt naming the model that answers and where (this computer by its GGUF name, an AI box, another of his computers, a friend's lent box, or a cloud service, which says the chat leaves his computers and is paid for). Docs: `docs/talk.md`. Live once git_sync restarts hai-context.
- New from the owner (2026-11-12): **the app makes documents in the chat** when the need calls for it, on every platform (desktop and phone), as an extra tool, tested sufficiently. Not started; comes after objectives 3, 4, 7 and 8.
- Objective 4 done: EvolveJarvis f272c6db (the app starts the answer over at each `tool_call_start`, `answerAfter` in `lib/sse.ts`, so only the last turn's text is the answer and is saved; the engine cuts its tail against that turn only). Docs: `docs/sharing.md`. Live in the owner's engine once git_sync restarts hai-gateway; a friend sees it from build 1.0.18.
- Objective 7 verified: the bundle the engine serves (`server/static`, built 08:41) carries `VITE_GUEST_MODE=1`, and `openjarvis-open.sh` rebuilds it whenever the frontend source changes. Not looked at in a window.
- Objective 8 done: hai-research 364b13d (an extended run's angles ask, for a product, what others say: reviews, comparisons, criticism; every web pass moves a site's pages past its second behind every other site's, `HAI_RESEARCH_PER_SITE`, nothing dropped). Docs: hai-research `README.md`.
- Objective 3 live check (09:40): the door serves `guide-guest-app` through `pages_read` as test-harness; this box lends no model, so the guest chat line waits for the home laptop's door; the owner's line seen live at 10:04 (exchange 9873, a test chat as `evals` through his engine): "Where you run: your model is NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL, running on the owner's own computer, this one." The same chat called `document_write` on his engine (`[tools] enabled` gained it in 267bd91), and `/v1/documents/{name}` served a valid Word, PDF and Markdown file.
- For guest build 1.0.18: EvolveJarvis f576b36b, 069cc95f, 759a77b1, 3a45b0eb, a8231309, f272c6db, 943dd5f0, 1394d2f7, 3d39133c, 5cbf0ebe (on `evolve`).
- Owner's choices (2026-11-12, 09:50): memory, option 1 on by default (desktop app: `remember` and `memory_manage` in `GUEST_TOOLS`, `[memory] enabled = true` in the guest seed with a Settings switch to turn it off, and a Settings list to see and delete the facts; the facts stay on the friend's computer). The phone gets no memory for now. Objective 1: the owner's phone app will be routed to his main engine. No session took it up; on 2026-11-12 at 15:10 the owner asked for it as his own build of the app that joins the cockpit's Talk, planned in `docs/plans/2026-11-12-owner-phone-talk.md`.

## Documents in the chat (owner, 2026-11-12; plan by Claude)

The owner asked that the app make a document in the chat when the need calls for it, on every platform (desktop guest app, phone app), as an extra tool, tested sufficiently. Format (owner's choice, 2026-11-12): the person can save it as Word, PDF or Markdown.

Shape, modelled on `image_generate` (a tool whose result the chat shows from `tool_call_end` metadata, served by the engine under `/v1/images/{name}`):

- The model writes Markdown (what a small model writes best). The engine keeps that source (`<config>/documents/<32 hex>.md`, a title beside it) and renders Word and PDF from it on request, so the source stays the one copy.
- The chat shows a document card: title, the rendered preview, and three buttons, "Save as Word", "Save as PDF", "Save as Markdown".
- The desktop app runs the tool in its own engine; the phone's engine is the per-login engine on the owner's box behind the door's `/agent/*`, which already proxies every path, so `/v1/documents/...` reaches it with no door change.

### Chunk D1: the renderer (EvolveJarvis)

- Files: `src/openjarvis/documents/render.py` (new), its test, `pyproject.toml` (a `documents` extra: `python-docx`, `fpdf2`; `fpdf2` also in `desktop`), `uv.lock`, a bundled Unicode font (DejaVu Sans regular and bold, with its licence) as package data.
- Markdown parsed with `markdown_it` (already installed); headings 1-3, paragraphs, bold, italic, bullet and numbered lists (one level of nesting), tables, horizontal rules, inline code. Anything else becomes plain text, never an error.
- Done-check: tests render one sample with French and German accents, a table and lists to all three formats; the Word file read back with python-docx and the PDF with pdfplumber hold every heading, cell and accent; a broken input (unclosed table, 200 KB of text) still renders.

### Chunk D2: the tool and the route (EvolveJarvis)

- Files: `src/openjarvis/tools/document_tool.py` (`document_write(title, markdown)`), `src/openjarvis/server/routes.py` (`GET /v1/documents/{name}?format=md|docx|pdf`, name regex like `IMAGE_NAME`, `Content-Disposition` with a file name made from the title), tests.
- The tool's description tells the model to use it only when the person asks for a document, letter, report, CV, form or anything to save, print or send, never for an ordinary answer; it returns "The document is made and shown to the user" and metadata `{document, title}`.
- Limits: 200 KB of Markdown; a name that is not 32 hex is a 404; the route sits behind the same auth as `/v1/images`.
- Done-check: tool and route tests, including a path-traversal name and each format's content type.

### Chunk D3: the desktop app (EvolveJarvis frontend)

- Files: `frontend/src-tauri/src/lib.rs` (`document_write` in `GUEST_TOOLS`), hai-context `guest_engines.TOOLS` and hai-os `machine/evals/test_tool_choice_eval.py` together (CLAUDE.md: change all three), a `DocumentCard` component beside `GeneratedImage.tsx`, wired where `tool_call_end` metadata is read.
- Saving: the same route as a picture's Save (a browser download in the desktop webview), checked in the real desktop app; if the webview drops downloads, a small Tauri command with the save dialog (`plugin-dialog` is installed).
- Done-check: vitest for the card (preview, three buttons, a failed fetch), Rust list test, `tsc`; a tool-choice eval case each way ("write me a cover letter I can send" calls it, "what is 17 times 23" does not), run on the guest's model.

### Chunk D4: the phone (EvolveJarvis Android, hai-context, hai-os install)

- Files: `frontend/src-tauri-android/.../MainActivity.kt` (a `save` for any file into Downloads/HAI OS through `MediaStore.Downloads`, beside `HaiGallery`), the card's save path, `machine/install/install.sh` `extras_for` and `machine/sync/git_sync.py` `EXTRAS` (`--extra documents`, so the owner's engine, which serves the phone's engines, has python-docx and fpdf2).
- Done-check: `frontend/scripts/phone-check/` gains a document check like `image.mjs`; a document made from the phone app through the door as `test-harness@hai.invalid`, saved in all three formats on the device or the emulator.

### Chunk D5: docs

- `docs/guest-guide.html` (EN and FR: asking for a document, saving it), `docs/sharing.md` (the tool, where the file is kept: on the friend's computer for the desktop app, in the per-login folder on the owner's box for the phone).

Order: D1, D2, then D3 and D4 (disjoint files), then D5.

Progress (2026-11-12): D1 done (EvolveJarvis 943dd5f0: `openjarvis.documents.render`, DejaVu fonts bundled; limits: emoji print as `?` in the PDF, bold-italic is bold, PDF table cells plain). D2 done (1394d2f7: the tool, `GET /v1/documents/{name}?format=`, capability entry). D3 lists done (1394d2f7 `GUEST_TOOLS` plus `lend_tool_once` with `[guest] documents_lent`; hai-os eval pin and two cases); the card done in 3d39133c (`DocumentCard`, one save helper `lib/save-file.ts` that the picture save uses too; the desktop saves through a dialog, Tauri command `save_file_as`, because the WebKitGTK webview has no download handler). D4 done: hai-context `guest_engines.TOOLS`; `install.sh` and `git_sync.EXTRAS` sync `--extra documents` on the owner's engine; 5cbf0ebe the Android bridge `HaiFiles` into Download/HAI OS and `scripts/phone-check/document.mjs` (passed at 412 and 1280 px against the fake door; Kotlin compiled; not yet run on a phone, which needs the 1.0.18 APK). D5 done: `docs/guest-guide.html` (EN and FR) and `docs/sharing.md`. Still to see live: the save dialog in a running desktop window, and a save on a phone. Each chunk lands with its tests run and committed before the next; desktop and phone builds 1.0.18 carry it.

1.0.18 published 11:16 (2026-11-12). Desktop builds from EvolveJarvis `ded508ef` (AppImage `.engine-bundle` `ded508ef`), APK from `283f7f04` (its later commits touch only the desktop shell and test scripts). Linux and Windows signatures verified; through the door `latest.json` and `android.json` read 1.0.18, the three `*_latest*` links serve the 1.0.18 sizes, and 1.0.17 still answers 206. Testing the installed apps found three defects, each fixed before release: the desktop app showed no document card, because WebKitGTK cuts a streamed reply mid-line and `lib/sse.ts` forgot the event name between reads (`283f7f04`, with a test that fails without it; the headless-Chrome checks never saw it, Chrome delivers whole frames); the save dialog opened inside the AppImage's own `usr/` folder (`f360b2e1`, now Downloads); and on a desktop without `~/.config/user-dirs.dirs` it still did (`ffba641b`, now the home folder). Seen working: in the real AppImage on a private X server (Xvfb, pasta, a throwaway home, `fakemodel.py` as the model) the card renders with its table and Save as Word, PDF and Markdown write a Word 2007+ file, a one-page PDF and UTF-8 Markdown through the GTK dialog, which opens in Downloads (home without user-dirs); on the Android 36 emulator the installed APK (door requests answered by the fake door through DevTools, `android-document.mjs`) saves all three into Download/HAI OS with "Saved to Downloads", and a second save numbers the name instead of overwriting. Not tested: Windows beyond building and signing, and a real phone. Incident during testing: the first desktop run used pasta's default `-t auto`, which took port 8000 from hai-gateway for a few minutes until a peer session stopped it; the harness now always passes `-t none -u none` (EvolveJarvis `frontend/scripts/phone-check/README.md`). Next: the owner updates his phone and desktop app and asks for a document.
