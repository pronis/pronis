# Local model thinking, switched from the cockpit

D.22 turned the local model's thinking off for every caller as a stopgap. This plan gives the owner a switch in the cockpit for the lanes where thinking may be worth its latency (the chat, and research), keeps it off everywhere else, and protects every lane that turns it on against the failure D.22 was about: the answer left inside an unclosed thinking block, with `content` empty.

## What was measured first (2026-11-03, live llama-server on :18713, Nemotron 3 Nano 4B, Vulkan)

- With the server at `--reasoning off`, a request carrying `"chat_template_kwargs": {"enable_thinking": true}` still thinks: 95 characters of `reasoning_content`, 59 tokens, the right answer in `content`. Without the field, or with `false`, it does not think (4 tokens).
- So the server flag is only a default. It stays `off`, which keeps every caller that names nothing (voice, the judge, the evals) exactly as it is today. D.22's option (b) as written also turned the backend on; that part is not needed and is not done.
- A per-request `thinking_budget_tokens` cut the thinking short but left its tail and a literal `</think>` in `content`. A budget is therefore not the protection; a retry with thinking off is.

## Shape

- `~/.config/hai/thinking.json` holds `{"chat": bool, "research": bool}`. The cockpit writes it (as it writes `cloud-caps.json`); hai-context reads it on every request. Missing means both off; unreadable is logged and read as both off.
- hai-context decides a request's lane: `gateway` (the engine: Talk panel, voice) and `surface` with task header `chat` (the one-completion switch) are `chat`; `research`, and `gateway` with the synth task header, are `research`. Anything else has no lane.
- A body that already names `enable_thinking` keeps it: the JSON lanes (brief, inbox, sources, texting, dream, scout) send `false` and stay immune to the switch. Otherwise hai-context sets `true` when the request's lane is switched on, and leaves the body alone when it is not, so the server's default (off) answers. Only requests bound for this box's own llama-server get the field.
- Protection: when hai-context itself turned thinking on and the reply has no content and no tool call, it retries once with thinking off and returns that answer. Non-streamed replies are swapped whole; a streamed reply's lines are held back until the first content or tool call, so an empty one is replaced by the retry's answer sent as a stream of its own.

## Chunks

1. **hai-context** (`src/hai_context/thinking.py`, `app.py` proxy, `tests/test_thinking.py`). Read the file, pick the lane, set the field, retry on an empty reply, streamed and not. Done when: unit tests cover each lane, the explicit-field rule, a missing and a corrupt file, and both retries, and each retry test was seen to fail with the retry removed.
2. **Callers the switch governs** (`hai-research/src/hai_research/synth.py`, `hai-surface/src/hai_surface/sources.py` `local_frames`): stop sending their own `false`, so the switch reaches them; their tests assert the field is absent. Done when: both repos' suites pass.
3. **Cockpit switch** (`hai-surface`: a writer beside `caps.py`, a `thinking.set` handler for the cockpit principal only, the state in the model menu, a button beside the compose box's mode switch and one in the research tab, `tests/support/message_kinds.txt`, the `?` pages). Done when: the gate passes and a headless check presses each button and reads the file.
4. **Records** (hai-os): D.22 answered in D.110, the unit's comment, `hai-context/CLAUDE.md`'s D.22 line, a live check through :18701 with the switch on and off. `evals` has no lane, so the live check runs as `research` with task `research`.

## Not done

- Showing the thinking text in the cockpit: not asked; `reasoning_content` is still recorded in the exchange store.
- A thinking switch for the Morning brief or the inbox: they need bare JSON and keep their own `false`.

## Status

- Chunk 1: hai-context `5435e3f`. Chunk 2: hai-research `a51e78c`, hai-surface `eb87dac`. Chunk 3: hai-surface `75c5891` (suite 1666 passed; headless page check presses both switches), `?` pages in `docs/talk.md` and `docs/research.md`. Live in the cockpit from hai-surface's next restart; not yet seen on the desktop.
- Live, 2026-11-03 18:30, laptop, through :18701 as `research`: switch absent, no thinking, 8.5 s; on, thinking, 31 s whole and 20 s streamed, both answering `391` where the unthinking call answered `"17*23"`; with `max_tokens: 30`, thinking used the budget and both the whole and the streamed reply were retried without thinking and answered (exchanges 2492 and 2494 carry the retry note).
