# FOSDEM 2027 talk and going public

Pronis gets a FOSDEM 2027 devroom talk (30–31 January, Brussels) and its repositories go public before then; the owner decided on 2026-11-30 that it will be public by FOSDEM. Main track closed 16 November; open devrooms are AI Plumbers (30 Nov AoE), Decentralized Internet and Privacy (2 Dec 23:59 CET) and Local-First (3 Dec, "midnight CET"), all through https://pretalx.fosdem.org/fosdem-2027/cfp.

## Chunks

1. **Jarvis knows the date, and why it answered FOSDEM wrong.** Files: `hai-texting/surface/hai_messages/jarvis_turn.py` and whatever builds the chat turn's system prompt in EvolveJarvis. Constraint: the date and time come from code on every turn, never from the model; one copy of the mechanism. Done: a test on the real turn path fails before the fix and passes after; the root cause of the two wrong answers (2026-11-29 "deadline 16 Nov is tomorrow", "Feb 6–7") is written in the commit and, if it changes a decision, `DECISIONS.md`. Open (2026-11-30 evening): the replay of the FOSDEM call (exchange 47230, with and without date marks) has not run. Sent as `evals`, the model name routed to the laptop's own llama-server on :18703, which dropped the connection, while the original call came as `gateway` and went to the Tiiny. It reruns once the bench chain on the Tiiny (runT pass 2, then runU and runV) is finished, sent so that it reaches the Tiiny.
2. **OpenJarvis licence compliance.** Research only first: what Apache-2.0 section 4 requires of a modified, redistributed fork, measured against `EvolveJarvis/NOTICE` and `PATCHES.md`. Done: a short finding with sources, and the smallest list of changes it warrants (possibly none).
3. **Public-readiness audit.** Read-only: is the marketplace / paid-addon side split from the core so the core can go public without it; what in tracked files must not go public (names, hostnames, tailnet names, home paths, keys); which pages to show devroom organisers before the repos open. Done: a list of findings with file paths, nothing changed.
4. **AI Plumbers submission.** Title, abstract, bio drafted from `docs/HAI-OS.html` and the README; the owner submits it himself.

5. **Going public (from the chunk 2 and 3 findings, 2026-11-30).** Done when each line holds:
   - `EvolveJarvis/NOTICE` no longer claims every change is in `PATCHES.md`; it points at `PATCHES.md` plus `git diff upstream/main...evolve`. The EvolveJarvis README says it is an unofficial fork and drops the upstream logo, badges and X link.
   - No tracked file names the tailnet (`docs/tutorials/first-box.md`, `docs/how-to/share-hai-os-over-tailscale.md`, `machine/install/test_install.py`, `hai-memoryfield/README.md`). The `HOME_DOOR` default in `machine/install/install.sh` (owner's door hardcoded) moves into the box's config, with friend boxes still finding their home door.
   - No home path (`machine/doctor/README.md`, `machine/install/README.md`, memoryfield pages) and no friend's name (hai-texting docs, `DECISIONS.md`) in what is published.
   - `install.sh` clones hai-voice and hai-texting only when their addon is enabled, as the catalogue says.
   - Each published repo gets a fresh squashed history (owner's call per repo; EvolveJarvis keeps upstream history).
   - Owner decides which addons stay private (hai-money and hai-prospects have no LICENSE yet) and whether NOTICE keeps his name.

6. **Jarvis answer checks (from the 2026-11-30 pattern scan of 75 answers).** Built 2026-11-30: EvolveJarvis d63f3c7e, hai-texting b9f1d8e 6e79fe4, docs 6b728bb; check 3 flags 5 of 134 tool-less stored answers, each a real unbacked claim (tuned on that same sample). Not yet seen on a live turn. Files: EvolveJarvis, where a Talk/Jarvis turn drops its tools ("late" turns) and where the final answer is produced. Done, each with a test on the real turn path that fails before the fix:
   - a turn without tools is told so in its prompt (about 25% of turn starts had none);
   - an answer containing raw tool-call markup (`<tool_call>`, `<function=`) is never sent: the turn retries once, then fails visibly;
   - an answer claiming an action or check ("initiated", "launched", "I checked") with no matching successful tool call in that turn gets the claim flagged, not posted as done.

Chunks 1–3 run as parallel subagents; 4 runs in the main session. Each result is checked before anything is committed.

7. **Public release on GitHub, history kept (owner, 2026-12-01).** Scope: hai-os, EvolveJarvis, hai-context, hai-surface, hai-research, hai-hands, hai-voice, hai-senses (without its proprietary sources, D.175); not hai-texting, hai-money, hai-prospects; memoryfield ships as an empty starter. Repos drop the `hai-` prefix on GitHub only; local directories, packages and units keep their names for now. The owner keeps his name in LICENSE and NOTICE. History is kept, scrubbed: a committed publish script clones each private repo fresh, rewrites every commit with `git filter-repo` (replace-text and replace-message rules for paths, hostnames, tailnet, addresses, names; proprietary paths dropped; author emails mapped), and pushes the result to GitHub. The private repos on Forgejo are never rewritten, so other boxes' git_sync keeps working; filter-repo is deterministic, so each later publish fast-forwards the public repo. Done when: a full-history scan of each published repo (every blob and message) finds no personal identifier and no secret, and a fresh clone installs.
   - 7a. Full-history audit of the eight repos, read-only: secrets, personal identifiers, deleted files, author emails; output is the filter-repo rule set.
   - 7b. Desktop control (hai-hands) prints a warning when switched on; the trust dial's unsafe position (`Dial.EXPERIMENTAL`) is refused until the owner runs a terminal command that unlocks it.
   - 7c. Publish script, rules applied, post-rewrite scan clean, push.
