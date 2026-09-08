---
name: hai-self-change
description: Change HAI OS's own code — mechanics unattended, merge with the owner. Use when a
  reflection pass, an eval, or an owner request asks for a change to a HAI OS repo, and when
  reviewing a proposal already parked in the conductor note. Not for changes to a contract
  (Spec 1-5) or to the vault.
tags:
- self-change
- conductor
- gates
allowed-tools:
- filesystem:write
metadata:
  budget: 2500 tokens (hai-research skills.SKILL_TOKEN_BUDGET)
---

# Changing HAI OS from inside HAI OS

Every mechanical step runs unattended. The merge — starting the task — is the
owner's, and the parked line is where the two meet.

## The path

1. **Proposal.** From BG1's reflection pass (`background/dream_tick.py`: a failure
   becomes an episode, W2 refuses it as an instruction, the staged proposal names
   the loaded artefacts and asks) or straight from the owner.
2. **Read before shaping.** `SYSTEM.md` for the component and its decisions cell,
   then that repo's `docs/ARCHITECTURE.md`. The alternatives were weighed already.
3. **Line.** `scripts/propose-change.py` builds one parked conductor line and
   validates it by importing `conductor.parse` from `~/Documents/GitHub/conductor`
   — the queue's own reading of the format, never a second copy of it.
4. **Owner unparks.** `- [/]` → `- [ ]` in `~/Documents/vault/Conductor.md`.
   Nothing here edits that checkbox.
5. **Gate.** The task runs the repo's `.conductor-check` and commits; conductor
   reverts the commit if it fails.
6. **BATCH.md.** The batch's closing task records what landed and what is not
   verified.
7. **SYSTEM.md.** Refresh the map (KN3), then `machine/system/system_map.py index`
   so the system can still answer "how do I change X" about itself.

## Writing the line

`- [/] <repo> | <title> | <prompt>` — one line, `|` only as the separator.

The prompt is read by an agent with no memory of this session, so it names:
the repo and the **files** it may touch, the **gate** (`./.conductor-check`) with
its closing line quoted, and one **observable** a cold reader can re-run
(`pytest tests/test_x.py prints …`). A title carries `needs-owner` when the change
touches approval, taint, egress or credentials.

```
scripts/propose-change.py \
  --repo ~/Documents/GitHub/hai-os/hai-context --title "Cache the embedding call" \
  --file src/hai_context/memory/plugin.py --file tests/test_plugin.py \
  --change "memoise the embedding call so a repeated query does not re-embed" \
  --observable "pytest tests/test_plugin.py prints one more passing test" \
  --dry-run
```

`--patch-row "<file> — opt-in flag, default upstream"` for the engine fork,
`--note <path>` for another queue, no `--dry-run` to append it parked.
`--self-check` round-trips a sample proposal and proves one refusal.

A rejection prints its reason, never a bare failure: `multiline`, `no-gate`,
`no-observable`, `weakens-gate`, `needs-owner`, `no-patches-row`, `writes-vault`,
`pipe-in-field`, `bad-repo`, `missing-field`, `unparseable`.

## Constraints

- No engine change without a `PATCHES.md` row — one commit, opt-in behind a flag,
  default preserving upstream, tests on both sides.
- Never weaken, skip or lower a `.conductor-check`; a task adding tests may raise
  its floor, never lower it.
- Never write the vault. It is read-only from a task's sandbox, and `PROGRESS.md`
  in the worked repo is the trail.
- A change at a trust boundary — approval, taint, egress, credentials — is parked
  with `needs-owner` in its title.
- A contract change (Spec 1-5) is not a repo's to make: report blocked, name the
  decision.
- One line, one repo. A change spanning two repos is two proposals over the
  contract between them.
- Parked is the default. Nothing in this path unparks a line or starts a task.
