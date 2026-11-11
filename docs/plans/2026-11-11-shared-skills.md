# Learned skills: look first, then share through hai-kit

Decided by the owner on 2026-11-11, in two answers:

- When the learning chain is asked for a capability this setup already has, it stops and names what exists, instead of drafting a skill. The memoryfield holds a page per skill, tool and script, and the `hai-kit` marketplace lists every shared skill, so both are searched before anything is drafted. The case that showed the gap: the chain drafted `html-to-markdown-python` (markdownify) while hai-research already ships the `web-to-markdown` skill and fetches pages through trafilatura in `hai_research.fetch`.
- A learned skill is shared through the marketplace that already shares the owner's skills: `hai-memoryfield/plugins/`, named `hai-kit`. A new package, `hai-learned`, holds the learned skills the owner chose to share. A person using Claude Code gets them with `claude plugin install hai-learned@hai-kit`. On another HAI OS box, each newly shared skill appears as a pending card in that person's own evening review, and nothing is installed until they press Approve. A per-box setting turns that offering off. Packing a skill into a memoryfield page was rejected, because it would be a second sharing path beside the marketplace.

## Chunks

Each chunk is verified before the next one starts.

### 1. Look before drafting (`background/learn.py`)

- Before the skill run, search the memoryfield for the need (`hai-memory search`, the same CLI that `machine/proposals.py` calls) and match the need against the skill names and descriptions under `hai-memoryfield/plugins/*/skills/*/SKILL.md`.
- On a match, the run ends with `{"stage": "exists", "found": [{"title", "where"}]}`. Neither the skill run nor the repository run starts, and the notice names what was found.
- Every threshold is a setting with a safe default, never a constant.
- Done when: a test with a fake memoryfield hit and a fake hai-kit skill ends the run without calling `hai-research`, a test with no hit drafts as before, and both are seen to fail once.
- **Landed 2026-11-11, one change from the plan:** the look is the memoryfield search alone (`coder._memory_search`, query "skill for: <need>"), with no separate scan of the `hai-kit` SKILL.md files. Every installed `hai-kit` skill already has a memoryfield page, and a word match on descriptions is weaker than the embedder that ranks those pages. The bar is 0.72 (`HAI_LEARN_EXISTS_SCORE`), set from 13 needs measured on the owner's laptop; `--draft-anyway` skips the look.
- **Gap found, carried into chunk 2:** `hai-memory seed` reads `~/.claude/skills` and the installed plugins, never `~/.agents/skills`, and it runs only from `install.sh`. A drafted skill the owner approved is therefore invisible to the look, and a second request for the same need drafts it again. Chunk 2 adds `~/.agents/skills` to the seed and reseeds after an approve.

### 2. Approve and share (`machine/proposals.py`, `hai-surface/cockpit/proposals.js`)

- A new verb, `approve-share`, is offered only on a pending `skill` proposal.
  - It installs the skill like `approve` does.
  - It copies the skill to `hai-memoryfield/plugins/hai-learned/skills/<name>`, creating the package's `.claude-plugin/plugin.json` the first time.
  - It runs `refresh.py` and commits only those paths in hai-memoryfield; git_sync pushes the commit.
- The `.hai-drafted` mark travels with the skill, so a receiving box's coding lane also holds it to the drafted threshold.
- Refuse to share a skill whose text contains a hostname, username or home path. The rule against personal data in a tracked file applies: the marketplace reaches other people.
- The cockpit shows the button "Approve and share" beside Approve on a pending skill card.
- Done when: the unit tests cover the copy, the commit and the refusal; the cockpit check presses the button; and a real share is pushed and seen in `marketplace.json`.
- **Landed 2026-11-11** (hai-os 066f22f, hai-surface 68491ba, hai-context bc5eb61): unit tests and the cockpit check pass, each mutation-checked. Changed from the plan: `refresh.py` is not run, because it rebuilds the marketplace from the local user's enabled plugins and would overwrite the owner's list from anyone else's box; only the `hai-learned` entry is added. A box whose hai-memoryfield has `hai.push false` refuses to share. An approved skill now reseeds the memoryfield (detached `hai-memory seed`, which reads `~/.agents/skills` since bc5eb61). Found on the way and fixed: the cockpit ran proposals.py with no `HAI_MEMORYFIELD_ROOT`, so every Approve or Cancel of a page card failed.
- **Still open:** a real share pushed and seen in `marketplace.json`. It needs a real pending skill and the owner's choice to publish it.

### 3. Offered on other boxes (`hai-os` git_sync, `machine/install/engine_config.py`)

- After git_sync pulls hai-memoryfield, it looks at each `plugins/hai-learned/skills/<name>`. A skill that is not yet in this box's `~/.agents/skills`, and has no proposal for this host yet, becomes a pending `skill` proposal on this box. Its files come from the package, and it is marked as shared by the box that made it.
- A setting in `keys()` named "Offer skills others shared" defaults to on. Offering installs nothing, so it is not an action taken on the owner's behalf.
- Done when: a test with a fake memoryfield checkout makes exactly one proposal per new skill, a second pass makes none, and with the setting off it makes none.
- **Landed 2026-11-11 (hai-os ba5ff95, hai-surface 949907a), changed from the plan:** the offer is `machine/proposals.py offer-shared`, run by a background job, `offer-shared-skills` (on, no gates, at most hourly), not a git_sync step, and the per-box switch is that job's toggle in the Background panel rather than an engine-config key: the engine never reads such a key, and the panel already writes a per-machine `enabled` to `jobs.local.toml`. `background/runner.py` gained `args` for it. An offered skill is matched by host, so a rejected offer is never made again and the box that shared a skill is not offered it back. Its card has no Approve and share (`offered` set; `approve_share` refuses it too). Tests: one offer per skill the box lacks, none on a second pass, none after a reject, another host's offer not counted, the job on and running the verb; each mutation-checked.

### 4. Documentation

- `docs/learning.md`: the "look first" stop, the share button, and how a shared skill reaches another box.
- `docs/morning.md`: the "Approve and share" button, and the shared card on a receiving box.
- `hai-memoryfield/README.md`: the `hai-learned` package.
- A `DECISIONS.md` entry for both answers.
- **Landed 2026-11-11:** `docs/learning.md` (Sharing a skill with other boxes), `docs/morning.md`, `hai-memoryfield/README.md`, D.117.

## Left as it is

`skill-20261012T075214-72b9caf0` (`html-to-markdown-python`) and `skill-20261012T084200-96379e1a` (`authorized-osint-recon`) were installed on my-laptop before a1d7deb, when a drafted skill still went live without review. They are the owner's to keep or cancel in the evening review on that box. The first one duplicates `web-to-markdown`.
