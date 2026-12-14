# The phone in control of Talk: refusals stop the turn, @jarvis turns stop and show their steps, Claude Code questions ring (2026-12-14)

The owner asked (2026-12-14), after a morning on his phone:

- a phone notification when a Claude Code session asks him a question;
- stopping an AI from the phone must be easy; this morning he could not;
- a refused request must stop and wait for him to say why, never come back reworded or, worse, unchanged;
- the phone must show every step Talk shows in the cockpit, and move between talks freely instead of being stuck on the one being answered.

## What the record shows (statuses, tool names and argument hashes only)

- 09:10–09:38: one @jarvis turn in a WhatsApp room ran web_search on sink-policy cards (taint `chat`). After the first denial at 09:25, the model asked again 7 times: one query (same argument hash) was denied at 09:26, 09:34 and 09:38, another (approved once at 09:24) was denied at 09:30 and 09:36. Cause: the sink-policy refusal (`EvolveJarvis/src/openjarvis/tools/_stubs.py`, `NOT_APPROVED`) tells the model "tell him what you wanted to run, so he can approve it if he asks again" and nothing stops the next call; the ordinary-card refusal only says "do not call it again", a prompt line the local model ignores. No code stops a turn after a denial.
- The same talk's two replies made 30 web_search calls each, though `agent.search_budget` is 3 per turn (`agents/loop_guard.py`): the @jarvis path's agent does not apply the budget, or resets it per step. To find in chunk 1.
- Nothing can stop an @jarvis turn: the phone's Stop sends `chat.stop`, which stops only the cockpit's own live turn (`surface/src/surface/sources.py` `chat_stop`); the cockpit has no stop for an @jarvis turn either.
- The cockpit shows an @jarvis turn's steps as they happen: `talk_listing` marks the talk `answering` with a `steps` count, and `cockpit/talk.js` opens the talk again on each new step and draws dots until the reply. The phone (`EvolveJarvis/frontend/src/lib/talk.ts`, `pages/TalkPage.tsx`) has neither, so an @jarvis talk opened on the phone is a snapshot that does not move until the turn ends. This, not the lack of a local copy, is the "not the same steps" gap.
- The phone keeps no copy of the talks: every open asks the box. A local copy would make switching instant and reading possible offline; it is not what hid the steps. Whether to build it is the owner's call (below).

## Chunks

Each chunk: its own worktree (`git worktree add ~/.cache/worktrees/<topic> -b <topic> origin/main` in the repo it changes), tests red first, the repo's `./.conductor-check` closing line quoted, verified by the orchestrator before the next starts. Chunks 1 and 2 are defect fixes and land as one `fix:` commit each on `main`; chunks 3 and 4 add behaviour and go through a draft pull request.

1. **A denial ends the asking (EvolveJarvis).** Once the owner denies a card (a sink-policy ask or an ordinary confirmation) or lets it expire, no further card is raised in that turn: every later call that would need one returns a refusal without a card, and the agent's next step is the forced no-tools answer the max-turns path already uses, told to say what it wanted to do and ask the owner what to change. The owner's next message starts a fresh turn, so "ok, go" works. Also: find why the @jarvis path ran 30 web_search calls against a budget of 3, and fix it in the shared loop guard. Done: a test of a turn that is denied once and keeps calling (one card raised, a final answer given); a test of 4+ web_search calls in an @jarvis-shaped run (the fourth does not run); `docs/trust.md` and `docs/talk.md` say what a denial does.
2. **Stop an @jarvis turn (surface).** `chat.stop` with a talk id stops the @jarvis turn writing that talk (its engine turn through `/v1/chat/stop`), from the cockpit and from the phone (the door's `/talk` kind allowlist in `context/` and surface's `TALK` rule already carry `chat.stop`; check both). The cockpit's talk view shows Stop on a talk @jarvis is writing. Done: a test that the stop reaches the engine with that turn's id; `docs/talk.md`.
3. **The phone shows what the cockpit shows (EvolveJarvis frontend).** A talk @jarvis is writing is marked answering in the phone's list, shows its steps as they are made (open again on each `steps` change, as `talk.js` does), dots until the reply, and a Stop button that sends chunk 2's frame. Opening any talk works during any answer. Done: vitest over the reducer with real-shaped `talk.list` frames (answering, steps rising, turn ending); one emulator run.
4. **Claude Code questions ring the phone (surface + frontend).** When a Claude Code session in a cockpit terminal asks a question (the notification surface already records, `docs/notifications.md`), surface sends it on the Talk socket as a label (the terminal's name and "asks you a question", never the question's text on the lock screen), and the phone's native listener posts one notification, cleared once the question is answered. Done: a test that the frame carries no text; emulator shows one notification per question.

## Open for the owner

- A local copy of the talks on the phone (instant switching, reading offline), at the cost of the conversations living on the phone too. Not built until he says.

## Progress

- 2026-12-14: plan written from the morning's record.
- 2026-12-14: chunk 1 on EvolveJarvis main (c11dcd61, 53afa346, 1ef8d504; lint fe06d34c), gate `OK: no leaked name; ruff; 11782 passed`. The search budget's cause: @jarvis replies run in `_stream_managed_agent`, a hand-written loop that never built a `LoopGuard`. Takes effect once the gateway restarts. Left out: `native_openhands` and `rlm` still run without the budget; two parallel calls in one round can both raise a card before the first refusal lands.
- 2026-12-14: chunk 2 on main in four repos (EvolveJarvis bc0430f3, texting cda0fbc, surface 25f1e28b, context 7bd2986, a test only). texting names each @jarvis engine turn (`x-pronis-turn`), surface's `chat.stop` takes a `talk`, the engine's managed-agent stream ends on `/v1/chat/stop`; texting also hangs up, so a stop works before the gateway restarts. Gates: surface, texting, context OK in the live checkouts; engine `11786 passed`. Not seen yet: the cockpit button in the owner's window and a real stop from the phone.
