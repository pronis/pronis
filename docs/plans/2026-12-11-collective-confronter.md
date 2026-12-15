# Collective confronter: Pronis reads what members share, checks it against the collective's principles, and keeps open points for meetings (2026-12-11)

Decision: D.205. Status (2026-12-15): chunk 1 is built; its live check waits on chunk 0 (the agent's WebID and rights). Nothing else is built.

## Context

Members of a collective (first: HyperScope, three members including the owner) share folders from their own pods into the common pod. Today nothing reads what arrives: the Solid collective protocol (solid-kit ADR 006, procedures in `solid-css-overlay/mcp-connector/procedures/`) defines a **puller** (code, `sc:agent`, copies shares into `depots/`) and a **confronter** (an LLM on its own WebID, `sc:confronter`, reads each snapshot against `principles/`, writes `confrontations/` + `chantiers/`), but both have only run by hand from claude.ai, and the confronter slot is named "Hermes, or claude.ai by hand".

Decision (owner, 2026-12-11): **Pronis becomes the collective's confronter**, following procedure-confrontation v4, and adds one thing on top: **open points** — small, separate items, each for everyone or for named members, that HyperMeet suggests to a meeting according to who attends and its ordre du jour, and that a meeting resolves; the resolution goes back through the shared folder and closes the point. KISS: no meeting scheduling, no facilitation yet.

Facts that shape it:

- The common pod is live: HyperScope's folder on its pod server holds `config.ttl` (old `hs:` vocabulary, `hs:agent <agents/agent#me>`, `hs:procedures <principles/>`), `membres.ttl`, `inbox/ depots/ confrontations/ chantiers/ briefs/ principles/ guide/`. `principles/` is members-only (401 anonymous). Principles are `principles/cultivate.md` (letters such as U, T). They are read from the pod, never copied into Pronis, never written by an agent.
- Pull as code (item A of the protocol's `mcp-connector/docs/collective-pipeline.md`) shipped on 2026-12-14 (solid-css-overlay #81), for collectives in the new layout only (`collective.ttl`, snapshots in `collective/snapshots/`). HyperScope is still on `config.ttl`, so its pull stays manual until it moves. Text extraction from docx/pdf (B), batches (D) and the webhook trigger (C) are not built. This plan confronts whatever the snapshots folder holds; a member's binary share waits on B.
- The folder names below are the old layout's. In the new one `depots/` is `collective/snapshots/`, `confrontations/` is `collective/confrontations/`, `chantiers/` is `collective/actions/` and `briefs/` is `collective/briefs/`; chunk 1's reader resolves both.
- Model: no qwen3-30b-a3b exists here; the Tiiny's **Qwen3.6-35B-A3B** (`context/src/context/modeltier.py`) is the same class. One request at a time, through context `:18701`.
- Pronis has no live Solid client. `whisperX/scripts/pod_meetings.py` (stdlib DPoP, untested). The protocol's MCP connector (`solid-css-overlay/mcp-connector`) already holds per-person identities. Its `graph_ingest` accepts only the collective's own agent (`sc:agent`), so the confronter cannot load the graph itself.
- The Matrix room bot (`texting/surface/messages/room_bot.py`, `~/.config/pronis/bots.toml`) answers in a shared room, reactive only.
- HyperMeet (`hyperscope/meet.html`, `shared/meet.js`, `data/meet.js`) keeps participants as free-text names; strings in `data/meet.js` `STR`, tests in `checks/meet.html`. Its CLAUDE.md caps model calls at eight named places: this plan adds no model call to HyperMeet.
- Standards: keep the protocol's (Turtle sidecar per confrontation, SKOS `sujets.ttl`, Oxigraph graph; `hs:` pipeline terms). The collective's ODRL+DPV policy chantier proposal (team vault, 2026-11-13) is the later step for machine-readable rules; not in this plan.

## Design

**Roles and rights (pod side, no backoffice code):**

- A WebID for Pronis's confronter, made by the owner in solid-backoffice (You → New agent), declared `sc:confronter` (ADR 006 §8) in HyperScope's `config.ttl`.
- Grants by the admin on the common pod only: Read `depots/`, `principles/`, `membres.ttl`, `chantiers/`, `briefs/`, the collective's meeting-notes folder; Write/Append `confrontations/`, `chantiers/`, `briefs/points/`. Members grant nothing new.
- Access through the connector URL the backoffice makes for that agent ("Make the connector URL", `src/agents-view.ts`): an agent WebID has no credentials of its own, so the protocol's MCP connector logs in for it. The URL is a secret, kept in `~/.config/pronis/collective.toml` and never in a tracked file.

**Open points — the new file kind** (`briefs/points/<id>.md`, one per point, Markdown with front matter like the confrontation reports, so HyperMeet parses it with what it already has):

```
---
id: <newId-style time+random>
title: <one line>
for: all | [nick, nick]          # roster foaf:nick only, checked by code
from: <confrontation .md URL> | <chantier URL>
signal: orange | rouge
principles: [U, T]
status: open
created: 2026-12-11
---
<two to four sentences: what clashes or what opportunity, and the question to settle>
```

Closing appends a block (`status: resolved`, `by: <meeting note URL>`, date) — never a rewrite, matching the procedures' append-only habit.

**Flow:**

1. `confront` job (Pronis, periodic, `background`-style job in the addon's `jobs.toml`): read `config.ttl` (both vocabularies; stop if no agent/Sharing or if this WebID is not `sc:confronter`), roster, `principles/cultivate.md`, `sujets.ttl`; list snapshots in `depots/` without a matching `confrontations/<membre>/<slug>/<ts>.md`; oldest K first.
2. Per snapshot, one model call (Qwen3.6-35B-A3B via context, `x-pronis-kind`), the document whole when it fits the window, previous version's report if one exists. The model answers JSON against fixed lists: `result` ∈ {vert, orange, rouge}; `principles` ⊂ letters parsed from `cultivate.md`; `subjects` picked from `sujets.ttl` labels, a new one only flagged; `tensions` one sentence each; `abstract` 3–5 sentences; `point` {title, for ⊂ roster nicks or "all", question} only when orange/rouge. Code validates every field, retries once, else marks the snapshot for review and moves on.
3. Code (never the model) writes the report `.md` and the Turtle sidecar exactly per procedure v4 annexes A/B, appends new subjects to `sujets.ttl`, appends to `chantiers/<c>/index.md` on 🟩 when a chantier is named, writes `briefs/points/<id>.md` on 🟧/🟥. Loading the sidecar into the graph is the collective agent's step (ADR 006 §8), not the confronter's: no code does it yet, so until the connector does, it is run by hand on the agent's connector.
4. Resolution: a meeting note sent to the collective from HyperMeet carries `resolves: [<point id>…]` in its front matter; the job reads the collective's meeting notes and appends the resolved block to each named point (only for ids that exist and are open).
5. Matrix: the HyperScope room bot gets one read-only tool, `collective_points` (open points, optionally for one nick), so "what's open for me?" works in the room. Unprompted posting is not in this plan.
6. HyperMeet: a **Points** section in `#rough`: lists open points from `<collective>briefs/points/`, those `for: all` or for an attendee first (attendee names mapped to roster nicks via each member profile's `foaf:name`, fallback: manual pick), lets the person tick which go on today's ordre du jour and, after discussion, mark resolved; Save/Send writes `resolves:` into the note's front matter. No model call, no write to `briefs/`.

## Chunks (each verified before the next; plan doc committed as `docs/plans/2026-12-11-collective-confronter.md` in pronis, DECISIONS entry for "Pronis is the confronter")

0. **Identity** (owner, in the backoffice): the agent WebID, its connector URL, `sc:confronter` in `config.ttl`, and the grants above on the common pod. Done: a read of `principles/cultivate.md` through that URL returns the file. Code in chunks 1–2 does not wait for it: it is built against fixtures copied from the pod, and the live dry run waits.
1. **Addon `collective` skeleton + pod access** — new sidecar repo (plain name, no `hai-` prefix), `addon.toml`, config `~/.config/pronis/collective.toml` (collective URL, endpoint slug path, model tier, K). Reads config.ttl / roster / principles / sujets / depots listing. Done: a read-only `--dry-run` against the live HyperScope pod lists pending snapshots; tests use real-shaped Turtle copied from the pod.
   - State 2026-12-11: built in private repo `pronis/collective` (main, gate `OK: ruff pytest`, 24 tests): `python -m collective check` reads `~/.config/pronis/collective.toml` (`collective`, `connector`), both layouts, confronter check, roster, snapshot states pending/sidecar/interrupted/done, through the connector with a stdlib MCP client. Waiting on the owner: agent WebID, its connector URL in that file, `sc:confronter` declared by the admin; then the live check run. Principles, sujets and the model tier are read in chunk 2.
2. **Confront** — prompt (context and limits stated: it reads one document, cannot fetch, answers JSON), validators, writers for report + sidecar + sujets append. Done: `--dry-run` writes the files locally for every pending snapshot; owner reads two reports; then one live write on one snapshot, and the report and sidecar read back from the pod. To settle with the protocol's author first: procedure-confrontation v4 §0 still tells anyone but the collective's agent to stop, while ADR 006 §8 gives the role to `sc:confronter`.
3. **Points + resolution** — point writer, resolution reader/appender. Done: a 🟧 test snapshot yields a point; a meeting note with `resolves:` closes it; a second run changes nothing (idempotent).
4. **Room bot tool** `collective_points` in texting (tool registered like `chat_messages`), added to the HyperScope bot's `tools` in `bots.toml`. Done: asked in the room, answers with the open points' titles (check reads ids/counts only).
5. **HyperMeet Points section** (hyperscope repo): `shared/meet.js` pure functions (parse point, filter by attendees, add `resolves:`), markup + `STR` en/fr/nl in `data/meet.js`, `checks/meet.html` cases, `docs/plans/meet.md` updated. Done: `./.conductor-check --app meet` green; on the phone APK a real point shows, is ticked, resolved, sent; chunk 3's job closes it.
6. **Docs** — addon `?` page named in `surface/src/surface/library.py` under its hub, `docs/pronis.html` entry, setup step for the confronter credential.

## Breaks to test or name

Arrival states: `config.ttl` in `hs:` vs `sc:`, property in both (refuse), no confronter declared (stop quietly); a snapshot without `provenance.ttl` (skip, report); a report already written (never rewrite); a half-written run (rerun finishes, writes nothing twice). Model: Tiiny busy or down (job waits, next tick), broken JSON (retry once, then review), unknown letter or nick (dropped by validator, flagged). Size: document over the window (read in parts per procedure, never truncated). Binary snapshot (skipped until the protocol's B, listed). Beside it: the admin or claude.ai confronting by hand on the same pod (the "report exists" check makes them not collide); two Pronis boxes (job runs on one box only: config key). HyperMeet: a name not in the roster, a point closed by another meeting while the page is open (reread before save).

## Verification

- Unit + e2e tests in the addon against fixtures copied from the live pod; `./.conductor-check` closing line quoted.
- Live: one confrontation on a real HyperScope snapshot end to end (report, sidecar, sujets, point; the graph row once the agent has loaded it), read by the owner.
- Matrix: one question to the room bot, checked by status/ids only.
- HyperMeet: APK on the phone, point shown, resolved, sent, then closed by the next job run.

## Out of scope (named)

Pull as code (built upstream) and docx/pdf text (the protocol's B); webhooks (C); a bot that posts on its own; meeting scheduling or facilitation; ODRL/DPV policies; HyperScope `config.ttl` migration to `sc:`.
