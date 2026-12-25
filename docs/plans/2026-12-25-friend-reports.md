# Friend reports of 2026-12-24: what is left after the first fixes

Five reports came in from friends on 2026-12-24 (`guest-reviews.sqlite3`). The first pass shipped what needed no decision: Activity counts repeated reports, the model knows it may be on the host's website, the image tool states its limits, and a lent research answer is shorter and states its tokens. The owner settled the rest on 2026-12-25; this plan carries it out. All code is in EvolveJarvis (`engine/`) unless a chunk says otherwise.

## Chunk 1: the site and the app stop heating the phone (report 2)

During any answer the chat page did work no one sees:

- a 100 ms timer wrote `streamState.elapsedMs`, which no component shows, and every write re-rendered the whole chat (`ChatArea` and `InputArea` subscribe to all of `streamState`);
- each re-render parsed every message's markdown again, with `rehype-highlight` guessing the language of every unlabelled code block;
- every 80 ms of streamed text parsed and re-saved the whole conversation store in `localStorage` (`store.ts` `updateLastAssistant`).

A research run waits minutes, so the phone parsed the whole chat ten times a second for minutes.

Fix: remove the dead timer and field; subscribe to the stream fields each component reads; memoize a bubble's markdown on its text, and guess languages only once the text stops streaming; keep the streaming text in memory and write the store at most twice a second, flushed before any other store action and when the page is hidden or closed.

Done when: a test shows older bubbles' markdown is not re-rendered by a streamed token; a test shows N streamed updates write `localStorage` once and that the text survives a following action; the frontend suite and `check.sh` pass; a headless Chrome profile of a streamed answer shows the scripting time drop.

Landed 2026-12-25 as engine `1276ea18`, measured by `frontend/check-stream-cost.cjs` (`fa5e6788`): at full CPU speed, with 40 earlier answers, the page went from 998 ms of script per second during a silent research wait to 2 ms, and from about twelve minutes to show a ten-second stream to 75 ms behind it. `check.sh` had been failing on main; `fa5e6788` repairs its three stale checks. The browser site was rebuilt the same day; the desktop and phone apps carry it from their next release.

## Chunk 2: a reply that claims a search must have searched (report 5)

The model answered "couldn't find anything credible" about a current event without calling `web_search`. Owner (2026-12-25) chose the code check over a classifier before every turn. A final answer that made no tool call this turn, while `web_search` is offered, and that claims a search or its absence ("I couldn't find", "no reports", "my search"), runs `web_search` with the person's message and answers again from the results, once per turn. A prompt line also tells the model its knowledge ends at a past date and to search before answering on news, prices and current events. The check must hold on the paths friends use: the door's streamed `/v1/chat/completions` on the website and phone, and the desktop app's own engine.

Done when: a test on the real chat path fails before the fix; the engine suite passes.

Landed 2026-12-25 as engine `03e88d5d` and `ee725e9f`; the door's streamed chat reaches it through `stream_bridge`, which calls `agent.run()`. It reaches friends once `pronis-gateway` and the guest engines restart.

## Chunk 3: closing the desktop app mid-answer (report 6)

The answer runs in the app's own engine, so closing the app ends it. Owner (2026-12-25) chose a warning. Closing the window while an answer is in progress asks first, saying the answer will stop. A message cut off this way is marked interrupted on the next launch, with a "Run again" control, instead of being sent again silently. An error from the app's own engine no longer says "the owner's computer may be restarting".

Done when: Rust and frontend tests cover the close prompt and the interrupted state; the frontend suite and `cargo test` pass.

Landed 2026-12-25 as engine `5cbb1618`, in the frontend alone (the close request is caught in the window, so no Rust change was needed beyond the `core:window:allow-destroy` capability). The frontend suite passes; the real window's close was not driven in a test and is checked once the next desktop release is installed.

## Chunk 4: the remaining link approval for friends (report 1, D.102)

Asked of the owner on 2026-12-25: whether a link the friend did not type keeps asking only when the conversation holds private data (mail, Drive, files) and nothing else. Not started until he answers.
