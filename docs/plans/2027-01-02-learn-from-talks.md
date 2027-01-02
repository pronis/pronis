# Pronis learns from a talk, in every app

Agreed with the owner on 2027-01-02. Replaces the first version on the `learn-from-talks` branches (lessons as review proposals, and a job that read finished talks).

## What it does

The assistant forgets every talk when it ends. When a person corrects an answer, or says something that should last, Pronis asks there and then whether to remember it. The same mechanism, in the engine, serves every app.

1. **"Remember X"** is saved at once and the app says so. Code checks it was saved.
2. **A correction** is asked about in the same place: "Shall I remember this for next time: …?" A button, a 👍 reaction on that question, or "yes" as the next message saves it. "No", 👎 or the No button drops it for good.
3. **Saved by a yes or by being asked for**: never shown in the evening review. It can be read and deleted in the library (or the app's Settings → Memory).
4. **Nobody answered**: it waits, is never used in an answer, and is shown in the owner's evening review with Keep and No.
5. **Separate memories.** The owner's: cockpit Talk, his phone app, his own `@jarvis` calls in a chat with himself alone. Each room bot: its own. Each chat with other people where the owner calls `@jarvis`: that chat's own, and the owner's private facts never go into an answer there. Each friend: their own engine's.
6. **Who may confirm in a room**: the people in the bot's `teachers`. A lesson that names somebody, or says who is responsible for something, is confirmed only by the bot's `owner` or by the one person it is about. Anything else waits for the review.

No job reads finished talks: on 45 real messages it gave 4 lessons, 1 or 2 of them useful.

## The contract between the repositories

**A waiting lesson is a fact with `trust: "pending"`** in the same `memory_facts.jsonl`, with the person's words in a new field `quote`. An engine that does not know the tier never recalls it (`trusted_for_recall` fails closed). Every reader that lists facts for a model takes only `""`, `auto` and `trusted`.

Engine routes (JSON, under `/v1/memory`):

| Route | Who | Does |
| --- | --- | --- |
| `POST /lessons/find` `{message, earlier, who}` | any caller with a token | `{"lessons": [{"text", "quote", "asked"}]}`; stores nothing. `asked`: the message itself asks to remember |
| `POST /lessons` `{message, earlier}` | memory writers | finds and stores in this engine's facts: asked ones `trusted`, others `pending`; `{"lessons": [{"text", "quote", "state": "kept" or "waiting"}]}`. `[]` when `[memory] enabled` or `[memory] lessons` is off |
| `POST /lessons/settle` `{text, keep}` | memory writers | keep: `trusted`; else removed; `{"settled": bool}`, false when no waiting fact has that text |
| `GET /facts` | as today | each fact also has `trust` and `quote` |

`[memory] lessons` is a new boolean, false in the engine's own default.

**Stores of a room** live beside the engine's: `bots/<name>/memory_facts.jsonl` as the branch has it, and `chats/<hash>/memory_facts.jsonl` with a `name.txt` holding the chat's name for the library. Only `surface.facts` writes them: `facts.of(name)` for a bot, `facts.of_chat(key, name)` for a chat, then `facts.propose(text, quote) -> bool`, `facts.learn(text, quote) -> bool`, `facts.settle(text, keep) -> bool`, `facts.newest(chars)`, all under the store's lock.

**A half-updated box**: an engine without the routes answers 404, and then surface and texting learn nothing and answer as before. Texting beside an older surface does the same.

## Rules in code, never left to the model

- A lesson must quote words of the person's own message; what only the assistant said, or what the model made up, is dropped.
- The same lesson twice is one: equal once case, spaces and punctuation are dropped. Two that differ in one name, number, day or "not" are two lessons.
- A waiting question is answered only by: a reaction or button on it; or a bare yes or no that is the very next message of a person who may confirm it, when the answer before the question did not itself ask something. Any other message, and each new answer, closes the question for words (the 👍 still works) and leaves the lesson waiting for the review. "ok" and "sure" count only there too.
- A fact text the injection scanner flags is stored `untrusted`, as `remember` does.
- At most 40 wait in one store (`PRONIS_LESSONS_WAITING`); past it a new one is not stored and nobody is asked.
- Learning never delays, changes or costs an answer: it runs beside or after it, and its failure is one log line.

## Chunks

1. **Engine, Python, and the door** (`engine/src`, `context/src`): the tier, the field, the finder (moved from `surface/src/surface/lessons.py`), the routes, the setting; `remember` promotes a waiting twin. The owner's phone app runs its own confined engine: a fact-store backend `door` there reads and writes the main engine's facts through the door (`/as/<key>/…`), for the owner's own engine only, never for a friend's. Done when a fact taught on a phone engine is in the main store and the reverse, and a friend's key gets 403 or 404 on that route, each a test.
2. **The app** (`engine/frontend`, its desktop shell): a card under the answer with Remember and No, "Saved for next time" for an asked one; Settings → Memory lists waiting ones with Keep and No, on the desktop and on the phone; the config the desktop app writes turns `lessons` on, with a switch. Done when driven in a browser against a stand-in engine, at phone and desktop widths.
3. **Cockpit** (`surface`): `facts` as in the contract; the card in Talk, kept over a page reload; bare yes and no; waiting lessons of every store in the evening review with Keep and No; the library lists bot and chat stores. The branch's `lessons.py`, `talk_lessons.py` and the lesson kind in `proposals.py` go.
4. **Rooms** (`texting`): `bot_lessons` on the contract; the question is a message of its own in the thread, so a 👍 on it means only that; reactions read on Matrix (`m.reaction`) and Belfry (kind 7); `owner` and the who-may-confirm rule; the same for the owner's `@jarvis` calls with `learn` in `jarvis.toml`.
5. **Composition** (`pronis`): the setting in `engine_config`, the lesson kind out of `machine/proposals.py`, the `talk-lessons` job out, the eval pointed at the engine's finder, docs and `DECISIONS.md` D.225.
6. Each repository's gate, a review agent per pull request and one on all five merged, the live check, then the merge: engine, context, surface, texting, pronis. Then an app release.

## How it breaks, each a test

A store with a pending fact read by the previous release; a yes to something else; a yes from somebody who may not confirm; a 👍 on the answer instead of the question; the same 👍 delivered twice, or after a restart; a reaction on a question already settled; the model down or slow; a lesson about one person confirmed by another; a correction that differs from a kept one by a name; two people correcting at once; a chat with others asked about a private fact; a talk thrown away while its question waits; memory switched off.
