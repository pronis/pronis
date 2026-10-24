# Research reads code and documents, not only the web

Asked 2026-10-23. The `research` tool today searches the web only. The owner wants it to
also search our code and our documents, with the private vault available behind an
explicit approval. Each run looks in one place at a time, keeps the model's context
small, and ends with a layer that presents the combined result. That final layer is
enforced by code, not by a prompt.

## What exists (read before building)

- `hai-research/src/hai_research/synth.py` `research()` is already the divide-and-conquer
  loop: each model call sees the report so far (digest + claims, capped at
  `REPORT_CHARS`) and one new source (`SOURCE_CHARS`), never the earlier pages. A source
  is a `FetchedPage(url, text, fetched_at, taint)` from `fetch.py`.
- Every claim is re-graded by `wiki.grade` against the text this repo actually read, so
  a local file can be a source as long as its text is kept on the `FetchedPage`.
- Code search: `codegraph explore <query>` (installed at `~/.local/bin/codegraph`)
  over repos carrying `.codegraph/` (hai-os, hai-surface, hai-context), and `rg` for the
  rest.
- Document search: `hai-context/.venv/bin/hai-memory search <q> --top-k N --kind research`
  with `HAI_MEMORYFIELD_ROOT` set (install.sh: `$ROOT/.hai-shared/memoryfield`). Seen
  working through the MCP server on 2026-10-23; not yet run from hai-research's process.
- Approvals: the engine's `ApprovalGate` (`EvolveJarvis/src/openjarvis/security/approval_gate.py`)
  parks a `requires_confirmation` tool call in the approval queue that the cockpit
  shows. On this box `security.enforce_tool_confirmation` is on (default `True`) with
  `approval_policy` bars at `write`, and an unclassified tool counts as `write`, so a
  plain `requires_confirmation` tool would be approved without asking. Only `install`
  skips both the bar and remembered rules today.

## Shape

1. **Places.** `web`, `code`, `docs` and `vault`. Each place is a plain-code reader that
   turns a question into `FetchedPage`s: web as today, code from codegraph / rg over
   the hai-* repos, docs from the memoryfield plus the hai-* repos' Markdown docs,
   vault from `rg` over `~/Documents/vault` excluding `Data Mining/` and raw exports.
   Local pages carry a `LOCAL` taint, not `EXTERNAL`, and a `file://` or `memory://` URL.
2. **One run per place.** `research()` runs the existing loop once per place asked for,
   each with its own digest and claims, so a place's model context never holds another
   place's sources. The critic ranks web results only; local places never reach the
   cloud.
3. **The presentation layer, enforced.** After the place runs, one more model call
   always gets every place's report (digests and cited claims, no sources) and returns
   the page's digest and its section order. Code holds it: the page's digest is set
   only from that call's output, a run with any place report and no presentation reply
   raises `SynthError` rather than saving, and the presenter can neither add a claim
   nor change one (it orders claim ids the place runs already verified; an unknown id
   is dropped). A test asserts the call happens and that a skipped one fails the run.
4. **Who picks.** The engine model passes `where` (any of `web`, `code`, `docs`) on the
   `research` tool, and the description says when each fits. Omitted means all three.
   The vault is a separate tool, `research_private`, so its approval is per call.
5. **Vault approval, explicit every time.** `research_private` is `requires_confirmation`,
   and the engine patch adds it to an always-ask set beside `install`, so neither the
   dial bar nor an "always approve" rule answers it. With the gate off it refuses
   rather than auto-approving.

## Status (2026-10-23)

Chunks 1-4 built and committed: hai-research 59c8b1d, hai-surface 8793689,
EvolveJarvis bb0c34a3 (`approval_policy.ALWAYS_ASK`), hai-os da5ed0a. Chunk 5:
see the live checks below.

Chunk 5, live 2026-10-24: a chat as `evals` made the engine call `research`
with `where=code,docs` and a page arrived, once local ranking moved to BM25
(hai-research 7902381). `research_private` was never called until the chat route
got a confirm callback for always-ask tools only (EvolveJarvis 237035c9). A
probe then showed any token could approve its own card, so the engine now
admits only `[security] always_ask_approvers` (EvolveJarvis 7a2fddec), which the
installer sets to `["cockpit"]` (hai-os ad8c961), and hai-surface answers cards
as `cockpit` (bb55985). Live: `evals` and `surface` approvals got 403, the
owner's cockpit click got 200. That vault run then failed with no claim kept:
"owner" and "write" ranked a wrong note first (fixed, hai-research 281b761).
An approved vault run producing a page is still unseen.

Known flaws left: the docs place can pick an unrelated doc and the presenter
blends its claims in; a claim can restate a quoted number wrongly and the
grader, which matches the quote, keeps it.

Settled checks: the review directory (`hai-research/var/review`) is its own git
repository with no remote, so a vault-derived page stays on the box. Docs search
reads the memoryfield's Markdown pages directly, so it needs no
`HAI_MEMORYFIELD_ROOT` in hai-surface's environment.

## Chunks

Each chunk ends verified before the next starts. Repos commit on `main` (hai-research,
hai-surface) and `evolve` (EvolveJarvis).

**1. Local readers.** hai-research: new `src/hai_research/local.py`, `taint.py`,
`tests/test_local.py`. Code, docs and vault readers returning `FetchedPage`s, size
capped, paths outside their roots refused, `Data Mining/` never read. Done: tests on a
temp tree; one live read per place printed (titles only for the vault).

**2. Per-place runs and the presentation layer.** hai-research: `synth.py`, `cli.py`
(`--where web,code,docs,vault`), tests. Done: a fake-model test showing one run per
place, no cross-place source in any prompt, and the presenter call enforced as in
Shape 3. Each new test is seen failing once with its guard removed.

**3. Hand-off through hai-surface.** hai-surface `research.py` and `gateway.py`: carry
and validate `where`, scale the timeout by place count. Done: gate passes.

**4. Engine tools and the vault approval.** hai-research `plugin.py` (`where` on
`research`, new `research_private`); EvolveJarvis `approval_policy.py` (always-ask set)
and `tests/security/test_security_invariants.py`; `machine/install/engine_config.py`
so `research_private` is in `[tools] enabled` on every box. Done: invariant gate
passes; live, a `research_private` call puts a card in the cockpit and nothing runs
until it is approved.

**5. Live run and docs.** One live chat run over `web,code,docs`, one `research_private`
run approved from the cockpit, and the page read on the research page. Update
`hai-research/docs/ARCHITECTURE.md` (seams) and `docs/research.md`.

## Checks still open

- Where the research review directory's git repository pushes, if anywhere: a page
  built from the vault must not leave the box. Settle in chunk 2.
- That the `research` token cannot reach hai-context's cloud lane (synth.py says the
  proxy admits `gateway` alone): re-prove with a live request in chunk 2, since vault
  text rides those prompts.
- That `hai-memory search` runs under hai-surface's environment (`HAI_MEMORYFIELD_ROOT`).
