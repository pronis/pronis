# Vault reads: one approval per talk, and the team vault treated the same way

Asked by the owner on 2026-11-12, evening; he said "go ahead" on 2026-11-13. A cloud turn in a secret talk is forced local (the safer option offered; he did not pick).

Status 2026-11-13: built and tested in EvolveJarvis (`security/talk_scope.py`, the gate's grant, `chat_taint` keyed by talk and seeded secret, `output_taint` on tools, `research` a secret sink, the route taking `x-hai-talk` from memory writers only), hai-research (`local.vaults()` from `~/.config/hai/vaults.toml`, a `vault` parameter, `vault_read.output_taint`) and hai-surface (the talk headers, the saved secret mark, forced local with a talk line). Recorded as D.129; `docs/talk.md` explains it. Deviation: an auto-approved read writes no approval row, only a log line and the tool row in Talk. Builds on `vault_find` and `vault_read` (hai-research `plugin.py`, hai-os f73c632).

## What he asked

1. Once he approves a `vault_read` in a talk, Talk keeps reading notes without a card for the rest of that talk ("so long as it's the same session").
2. The team vault (the sandbox office vault) is searchable and readable the same way as the private one, and just as secret.

## Where things stand (read 2026-11-12)

- `vault_read` is in `ALWAYS_ASK` (`EvolveJarvis/src/openjarvis/security/approval_policy.py`): no remembered rule or dial can answer it, so each call raises a card.
- The approval gate (`security/approval_gate.py`) builds the row's payload from the tool, the arguments and `current_origin()`; nothing in it says which talk asked. The engine has no notion of a talk.
- `security.secret_paths` in the owner's engine config already lists the private vault; any tool call naming a path under a listed root asks.
- The vault tools read one root, `HAI_RESEARCH_VAULT` or `~/Documents/vault` (`hai-research/src/hai_research/local.py` `_vault_root`).

## Proposed shape (suggested by Claude, to confirm)

### Chunk 1: a per-talk grant, held by the engine

- The surface sends its live talk id on each cockpit turn (one header, for example `x-hai-talk`). The engine takes it only from the `surface` principal; from any other principal it is ignored, so @jarvis, trusted callers, guests and evals never carry a grant.
- The chat route puts the talk id on the thread the way `channel_origin` puts a channel, so the gate's payload carries it.
- When the owner approves a `vault_read` row that carries a talk id, the engine remembers that talk as granted, in memory only. An engine restart ends every grant, and so does deleting the talk.
- The gate auto-approves a later `vault_read` whose talk is granted, and writes the outcome row as "granted for this talk", so the trust panel still shows every read.
- Only `vault_read` is grantable. `code`, `research_private` and every other always-ask tool keep their card every time.
- The card says so: "Approving lets Talk read other notes in this talk without asking again."
- Done when tests show: a second read in a granted talk runs with no card; the same read from another talk, from a `jarvis` or `evals` principal, or after a restart asks; and a forged header from a non-surface principal grants nothing (probed with no token and a wrong one).

### Chunk 1b: a talk that read a vault is tainted secret (owner's idea, 2026-11-12)

Today (read 2026-11-12): `taint_tracking` and `sink_policy_asks` are on in the owner's engine config, but a tool's output is labelled only by pattern (`auto_detect_taint`: emails, phone numbers, keys, the owner's sensitive-terms list), so a journal note usually carries no label. `SINK_POLICY` (`security/taint.py`) lists `web_search` and `http_request` but not the `research` tool, whose question goes to the web. The taint lives one turn: the next turn is seeded from the history text by pattern only.

- A successful `vault_read` or `research_private` result is labelled `secret` whole, not by pattern.
- The talk that read it stays `secret` for the rest of the talk: the engine keeps the mark beside the grant (same talk id) and seeds every later turn with it.
- Every tool that sends text off the box takes `secret` as a sink: `research`, `web_search`, `http_request` and any other non-local tool. With `sink_policy_asks` on, that is a card naming the taint, not a refusal.
- `code` keeps its own card, which already shows the exact task text Claude would get.
- To decide with the owner: a later cloud-picked turn in a secret talk. Either it is forced local, as an `@jarvis` talk is (`local_only`), or it asks first.
- Done when tests show: after a vault read, a `research` call in the same turn and in a later turn of that talk asks with `[taint: secret]`; the same call in another talk does not; a refusal from the card leaves nothing sent.

This also closes the main risk of chunk 1: notes read without a card can still not leave the box without one.

### Chunk 2: the team vault

- The vault tools take the list of vaults from the owner's config (a name and a path each), never a path in code; `vault_find` says which vault each note is in, and `vault_read` takes the vault name with the path.
- The team vault's path joins `security.secret_paths` in the owner's config, through `machine/install/engine_config.py` so the setup card offers it.
- The team vault is never written, committed or synced by these tools; it syncs through Solid pods only.
- Done when: names-only counts from both vaults on the live engine, and a read in the team vault raises the card (or rides the talk's grant from chunk 1).

## Risks to weigh before building

- After a grant, anything that steers the model in that talk (a web page it fetched, a pasted text) can make it read other notes without a card. They stay on the local model unless a later turn in the same talk is sent to a cloud model, which then carries them.
- The team vault holds notes written by other people (his collaborators). They reach the model the turn runs on, as private notes do.

## Docs to update with the change

`docs/talk.md` (the vault paragraph and the card), the vault section of `docs/HAI-OS.html` if it names one vault, and a `DECISIONS.md` entry for the per-talk grant.
