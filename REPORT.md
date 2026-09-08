# HAI OS build week — review-day brief

Assembled 2026-09-04 from each repo's `PROGRESS.md`, `BATCH.md` and `git log`,
plus the engine ledger found on disk. Nothing here was re-run: this is a reading
of what the lane tasks recorded, and every gate line below is quoted from the
task that ran it, not from a fresh run. Where a claim could not be checked from a
task sandbox it is marked as such rather than repeated as fact.

## Where every lane stands

| Lane | Repo | HEAD | Gate as last recorded | Open on review day |
|---|---|---|---|---|
| Engine | `EvolveJarvis` (`evolve`) | `9a58a09d` | `FAIL: failures above` — 8443 passed of floor 8449, all 7 failures sandbox-environmental | unsandboxed run; `evolve` → `main` |
| Surface | `hai-surface` | `65aaf86` | green — 63 pytest + 5 browser checks, `window/check.sh` SKIPs | the native avatar window; the authored `.riv` |
| Context | `hai-context` | `b8cce6f` | green — 168 passed | over-budget enforce vs report; cloud spend caps |
| Senses | `hai-senses` | `35bbf33` | green — 132 passed, 1 skipped | Matrix stack go/no-go |
| Voice | `hai-voice` | `a3dffed` | green — 43 passed | wake-word licence; one STT engine or two |
| Texting | `hai-texting` | `708a3fa` | green at `6b1a1b1` — 39 passed; **two later commits ungated** | first real-corpus run; L1–L4 parked |
| Research | `hai-research` | `549ed69` | green — 160 passed | installing the seed library for real |
| Hands | `hai-hands` | `5a75f27` | green — 57 passed, 4 skipped (Xvfb) | Wayland needs sudo |
| Composition | `hai-os` | `87ec7a3` | green — `OK: pytest machine background memory`, 273 passed | first real boot |

Eight of the nine gates are recorded green. The engine's is not, and by RULES.md
it cannot be: only an unsandboxed run decides it.

## The decision list

Ordered by what blocks the most work below it.

1. **Run the engine gate unsandboxed, then merge `evolve` into `main`.** 26
   commits, 14 patches, floor 8449. Every sandboxed run has closed `FAIL` on the
   same three environmental classes (`/sys/class/powercap`, an npm install on a
   read-only fs, a live-network `test_web_search`); no task can produce the
   deciding number. RULES.md reserves the merge for you regardless of the count.
2. **The public-fork rules are stale, and several lanes were shaped by them.**
   `9a58a09d` records EvolveJarvis deleted from GitHub 2026-09-04 — no `origin`,
   only `upstream`, synced over Syncthing. RULES.md still calls it "a PUBLIC
   repo" and forbids HAI OS names, real names and a committed ledger there;
   `hai-texting` left a real first name in its fixtures on the same reasoning,
   and none of the eight private repos has a remote at all. Either the rule
   applies (and the fixtures need the placeholder set) or it lapses — it should
   not stay half-true in the file every task reads first.
3. **The engine ledger is stranded.** `PATCHES.md` and `PROGRESS.md` are
   gitignored by design, so when the `.wt/evolve` worktree was dropped they
   stayed behind: they exist only at `~/Documents/GitHub/.wt/evolve/`, last
   written 2026-09-02, and the live checkout has neither. The next engine task
   will find no ledger and start a new one, and patch #15 will not know #1–#14
   happened. Copying the two files into `~/Documents/GitHub/hai-os/EvolveJarvis/` is the
   whole fix, but where the ledger lives now that the repo is private is your
   call.
4. **The native avatar window — does it ship on X11 only?** Built (`c1f0c0b`,
   GTK3 + WebKit2, undecorated, keep-above, anchored to the work area) and
   verified once by hand under `xvfb-run`. It has no standing check: an X server
   cannot start in a task sandbox (`/tmp` is read-only, and `-nolock` is
   root-only), so `window/check.sh` SKIPs rather than failing every later task.
   Its anchoring math has 6 unit tests that do run. The Wayland path
   (`gtk-layer-shell`) is documented and unbuilt, and nobody has said which
   session you actually run the surface in. How it feels on the real display is
   yours; that it exists and holds its properties is evidenced once, not
   continuously.
5. **First real boot.** `machine/boot/install.sh`, `systemctl --user start
   hai.target`, then `hai-doctor`. Nine systemd user units exist and have never
   been started — `systemd-analyze verify` cannot run in a sandbox and
   `systemctl --user` would touch your live session bus. D4, D5 and D6 stay
   theory until this happens.
6. **Which model backs everything.** RULES.md pins Nemotron 3 Nano as the
   default; Tiiny's own model (Qwen3.8 27B vs Nemotron 3 Super) is still open.
   Until one is pulled, `machine/evals/run.py` has nothing to score and the
   D2/AL1 model-testing phase cannot start.
7. **What is parked.** `hai-texting` L1–L4 (distillation operator, graphify MCP,
   sqlite-vec ANN, assembly-stage self-portrait) and the vault blueprint field
   update are `- [/]` in `Conductor.md` and did not run. L1's methodology landed
   as `DISTILLATION.md` (`708a3fa`); the operator itself did not.
8. **Trust-boundary calls, one per lane.** Whether BG1's tick consults P1's hooks
   policy before its shell-shaped actions; whether ambient senses may ever
   escalate; whether the security invariant suite extends to patches #10/#11 and
   to `acp/policy.py` now that it gates two live external agents.

## Engine — EvolveJarvis, branch `evolve`

**Shipped.** 26 commits over `main` (`72033b8e`), 14 ledger patches, in three
batches. Security P0: the approval gate made real (#2), per-agent MCP allow-lists
bound to a server-config digest (#3), taint at ingest (#4), sender trust tiers
(#5), the approval policy and its one broker (#10), the connector-credential
audit (#11), plus `tests/security/test_security_invariants.py` stating what #2–#5
guarantee together. Wiring: agent SSE lifecycle events (#12), `[plugins] modules`
(#13) — the hook every sidecar's in-process registration now depends on — the
router made real (#6), `jarvis mcp serve` (#7), the ACP client (#8), the ACP
permission policy and `jarvis acp` (#14), and streaming speech backends with a
playback stop (#9). Every flag is default-off: turning one on for HAI OS is a
config change, not a code change.

**Two real external agents were driven end to end.** `omp acp` (oh-my-pi 17.3.5)
against a local llama.cpp endpoint, full `initialize` → `session/new` →
`session/prompt`; and Claude Code through `@zed-industries/claude-code-acp`
0.16.2, including a `session/request_permission` round-trip answered
deny-then-allow. The second found a real defect: the adapter sends no
`toolCall.kind`, so a kindless `rm` was auto-approvable as a plain write at the
interactive bar. `classify_request` now takes the stricter of the kind class and
the `rawInput.command` class.

**Blocked.** dsh (E11) never reached its own ACP surface — two of
`@deepseek-ai/dsh-acp-demo`'s dependencies 404 on `registry.npmjs.org`, confirmed
with plain `curl`, not a sandbox artifact. Its tests exercise the fake stdio
agent and document the blocker rather than inventing a dialect. Nothing to build
until upstream publishes.

**Review day decides.** The unsandboxed pass count against floor 8449; the merge
to `main`; whether the invariant suite extends to #10/#11 and `acp/policy.py`;
where the ledger lives (decision 3 above). `THREAT_MODEL.md` still cites only
#2–#5 and does not describe the ACP hand as a trust boundary.

## Surface — hai-surface

**Shipped.** The AG-UI gateway on `:18700` (`b9ab968`): OpenJarvis bus and chat
translated to AG-UI, token-gated WebSocket, `STATE_SNAPSHOT` +
`MESSAGES_SNAPSHOT` on every connect and every resync — never a replay.
Approvals behind a `poll`/`bus` source flag (`e7621d8`), `poll` the default
because the engine's `ws_bridge` forwards a fixed whitelist and approvals are not
in it; answers leave as `POST /v1/approvals/{id}/approve|deny`, never as an
AG-UI event. The cockpit page (`2ee210d`) — activity, ledger, impaired strip,
approval cards — one static page, no build step, no dependency. The code-built
layered avatar body (`0b5a892`) and one shared `avatar/state.js` driving both it
and the Rive body (`071fd31`). A senses feed rendered from Spec 2's wire shape
alone (`511b143`). The native window (`c1f0c0b`). A2UI generative panels through
a client-side catalog (`a39a868`). R8 accountability: an append-only SQLite
session log and a cockpit replay scrubber (`fa924e4`).

**Gate.** 63 pytest, five browser checks through `chrome-headless-shell`, and
`integration/check.sh` — the one check that runs the shipped sidecar rather than
a piece of it: real `hai_surface.__main__.run` against a fake OpenJarvis, with
the cockpit, face and an A2UI panel driven over CDP, an Approve click
round-tripping to the fake approvals endpoint, and a 100 KB screenshot proving
the page painted. `65aaf86` moved `uv`'s cache so a task can run the gate.

**Blocked / unproven.** The native window has no standing check (decision 4).
Everything upstream of the gateway is a fake — no task in the lane ever spoke to
a running OpenJarvis. The Rive body is an MIT placeholder; the authored `.riv`
is yours to export. No load, no soak, no multi-client run against the overflow
path.

**Review day decides.** The authored Rive body. X11-only or Wayland. The first
run against a live OpenJarvis (needs the shared token and a running engine).
Whether `bus` becomes the approvals default once the engine's bridge forwards
approval events — the flag is already there.

## Context — hai-context

**Shipped.** The context proxy on `:18701` (`f03cc23`), OpenAI-compatible and
token-gated; the scroll (`9843d70`) keeping turns verbatim in FTS5 with eviction
by span; the policy layer (`b1de572`) with pinned blocks, section budgets and a
visible compaction marker; TokenJuice stashing (`48a1a12`) and its wiring into
recording (`b552825`); llama.cpp KV-slot save/restore plus the R10 benchmark
(`dd91635`); the cloud escalation lane, fenced and ledgered (`9f68d07`); the
egress descriptor and `local_only` privacy mode (`869dcc1`); three field-survey
mechanisms beside the pre-prune (`bb2b303`); anneal-memory registered in
`MemoryRegistry` under its own key (`15f5026`).

**Gate.** 168 passed. The batch's own integration script drives one long scripted
session through every slot in one process and closes `INTEGRATION PASSED`.

**One correction the lane made about itself, worth keeping.** B5's PROGRESS line
claimed the R10 benchmark proved "the loud-failure path fires". It does not.
`policy.over_budget()` is called from exactly one place, the session *view*
endpoint; the oversized request is forwarded upstream and returns 200. The only
thing that refuses an over-window assembly on the chat path is B9's retry, and it
is upstream-driven: the model server says no, the proxy retries once compacted,
then answers 422 with the per-section breakdown. **Nothing in this repo refuses to
send an over-window assembly.**

**Blocked / unproven.** No real anneal server, no real OpenJarvis registry, no
real cloud call has ever left — `openrouter.ai` is answered in-process by a fake
with a fake key, so pricing, `usage` shape and the model-id strings in
`DEFAULT_ROUTES` are unconfirmed. KV-slot mapping is correct only at `-np 1`. The
service has never run as a real listener under systemd.

**Review day decides.** Whether an over-budget assembly is refused locally or
stays reported-only. Whether the proxy trims the outgoing prompt to match what it
evicted — that changes the caller's body, a visible behaviour change for any
core. The first live anneal / OpenJarvis / OpenRouter run, each needing a
credential or a real store. The pinned model table and the daily and per-task USD
caps, which are placeholders a task chose.

## Senses — hai-senses

**Shipped.** The ingest door on `:18702` (`1a2cd9e`) — token checked before the
body is read, `EXTERNAL` taint as a constant, SQLite queue with lease/ack and
60 s dedup. Adapters for ActivityWatch (`08be00e`, one edge-triggered `degraded`
event instead of a guessed gap), watchdog (`159dc91`, path and mtime only, never
content) and D-Bus notifications (`7b60e15`). The `senses` channel on the
OpenJarvis bus with the R9 triage table (`7c63506`), zero upstream edits. The
dream-tick gates (`7528140`): a zero-token `stat` on the queue db, and an AFK
check that answers `None` rather than guessing. A per-source change gate in front
of triage (`8e1c69f`). The runtime-context contract (`1bf95fa`) — five budgeted
current-state files read in priority order. The real Matrix channel on matrix-nio
(`b12cff3`), registered as `matrix-nio` because upstream auto-registers its own
send-only `matrix` stub and a duplicate key would crash the import.

**Gate.** `OK: ruff pytest`, 132 passed, 1 skipped, plus a cross-slot integration
test: one synthetic event from each adapter through the guarded door, the queue,
the change gate and the triage table, landing with a band, a score and a
one-sentence reason.

**Blocked / unproven.** The D-Bus end-to-end test skips wherever `AF_UNIX` is
blocked, which every conductor sandbox is; its assertion was re-checked by
reading the code path instead. The AFK gate has never seen a live ActivityWatch
(different network namespace). Matrix has never seen a real homeserver — login,
bridge registration and pairing need credentials.

**Review day decides.** Matrix stack go/no-go: `docs/compose.yaml` (Tuwunel +
mautrix-whatsapp/-signal) is a reference with placeholder credentials, and
standing it up needs your devices. Which paths the watchdog actually watches —
the defaults are a guess about your habits. **Whether ambient senses may ever
escalate**: the table sets `escalate: 1.01` for ActivityWatch and watchdog, i.e.
never, which is a policy call and not a threshold to tune. Whether triage scores
stay equal to adapter urgency.

## Voice — hai-voice

**Shipped.** The slot 10 voice turn (`9dfc977`): WAV → wake word → VAD → STT →
gateway → streaming TTS → WAV, with barge-in in the turn loop. Silero,
faster-whisper and Kokoro sit behind `interfaces.py` seams and are lazily
imported, so the package, its tests and the gate all run with none of them
installed. Batch transcription (`2a1ed82`): `scripts/transcribe_queue.py` plus a
Parakeet TDT 0.6B v3 ONNX INT8 adapter behind the `FileTranscriber` seam, with
the `> *transcript: …*` line written back into a texting note doubling as the
resume marker — which is what makes the job killable.

**Gate.** `OK: ruff pytest`, 43 passed. Barge-in was proven against real audio,
not only scripted VAD events: on a two-burst fixture the reply truncates at the
sample the second burst starts.

**Blocked / unproven.** **No real model has ever run in this repo** —
faster-whisper, Kokoro, Silero and Parakeet are all stand-ins. The weights are
downloadable but a task sandbox has neither the network allowance nor the
minutes, and the gate must stay seconds. `--min-confidence 0.65` is a guess with
nothing in the tests able to calibrate it. No audio hardware has been touched;
WAV is the transport at both ends by design. The gateway has never answered.
`.m4a`/`.aac` notes cannot be decoded and are reported failed so they retry.

**Review day decides.** **Wake word is a licence call, not a technical one** —
openWakeWord's pre-trained weights are CC-BY-NC-SA; ship them, train "hey jarvis"
from scratch, or stay always-awake behind push-to-talk. The first real run, which
is what sets `--min-confidence`. **Two STT engines in one sidecar**: V1 uses
faster-whisper (which wants CUDA/cuDNN on the loader path even CPU-only), V2 uses
Parakeet; consolidating on Parakeet removes a dependency and a concept at the
cost of 25 languages instead of 99. Whether a live mic turn ever needs a
real-time transport, which means adopting Pipecat or RealtimeSTT behind the same
seams.

## Texting — hai-texting

**Shipped.** `FORMAT.md` (`c2ba819`), the vault renderer (`c1483ba`, stdlib only,
no engine import), six per-platform export adapters recognised by content
signature (`d1d6046`), vault ingest through the fork's `IngestionPipeline` into
`knowledge_chunks` under `texting:<platform>` with per-chunk EXTERNAL taint
(`3dea6f1`), and the Spec 4 rule-2 cloud-bound retrieval fence plus the owner
runbook (`0bb22e6`). After the batch report, an incremental-ingest fix
(`5d7ef77`) and `DISTILLATION.md` (`708a3fa`).

**The ingest fix is worth reading.** `ingest_vault` drove the fork's pipeline,
which dedupes by `doc_id` alone — a second, larger export of a conversation grows
its note but keeps the same `doc_id`, so the pipeline skipped it whole and the KB
kept stale chunks. Ingest now keeps a per-conversation content signature, drops
the stale chunks of every changed note before building the pipeline, and
re-ingests only those.

**Two commits landed after the batch gate with no PROGRESS line and no recorded
re-run.** `BATCH.md` says 39 passed; `tests/` now defines 41 test functions, the
two the ingest fix added. The lane is very likely green — nothing suggests
otherwise — but nobody has said so on the record, so treat "39 passed" as the
last verified number and re-run the gate before relying on it.

**Blocked by design.** No real export has ever been parsed. Schemas were read
from each exporter's source and every fixture written by hand; the first
real-corpus run is yours alone, from `RUNBOOK.md`. WhatsApp reactions need the
current Android `message_add_on` schema and the adapter cannot tell an older
backup from "no reactions". Nothing has been run at multi-gigabyte scale.
Embeddings are wired but never exercised.

**Review day decides.** The first real-corpus run. **The fence excludes
`obsidian` wholesale**, so the whole private vault — not just texting — is
unreachable from any cloud-bound assembly; that is the safe reading of Spec 4
rule-2 and may be broader than intended. One note per conversation rather than
per person, so the same person's DMs across three platforms render as three
notes. **`tests/fixtures/` uses a real first name** — harmless while the repo has
no remote, and tied to decision 2 above. Whether ingest defaults to embeddings.
And L1–L4 are parked, so the distillation operator itself does not exist.

## Research — hai-research

**Shipped.** Stage 1 search and read, polite and EXTERNAL-tainted (`b0a33e7`).
Stage 2's LLM-Wiki operator with graded claims, supersession and KB tiers
(`7dab5f3`). Stage 3 end to end plus the A2UI presentation sink (`ad8072e`).
Stage 4's mechanical capability verdict, learn-first staging and fresh-agent
dispatch (`406f364`). The vetter's two gates before staging (`ba0ce03`). Code
Mode — one brokered program instead of N tool round-trips (`a910985`). SKILL.md
frontmatter extras (`940d5f0`). The seed library and its install (`789353c`).
Vault indexing and the MCP transport contract (`5518caf`). The git-backed review
directory with a since-query and restore (`5dc1947`).

**Gate.** `OK: ruff pytest`, 160 passed, ruff clean, no test skipped. The
integration proof runs one question through R1 → R2 → R3 with every claim graded:
supported claims come back `QUOTED`/`PARAPHRASED` with the source URL each was
fetched from, the unsupported one lands under `## Open questions` as `UNVERIFIED:`
and never as a claim, and model confidence rides on the result while being absent
from the file on disk.

**The escalation contract lives here.** `verdict.decide` returns `can` /
`learn_first` / `escalate` from observables only; the engine's router hook and the
context lane's cloud upstream consume it, and neither re-derives one.

**Blocked / unproven.** No live web, no real model, no real vault, no real MCP
plugin — everything runs on in-process fakes. `seed/install.sh` has only ever run
`--dry-run`; it is the one writer outside the repo (`~/.agents/skills`). `triggers`
is parsed and never executed. Two curated skills (`diagnose-crash`, `omarchy`) do
not convert — they are symlinks into an absent `/usr/share/omarchy`, 25 of 27.

**Review day decides.** When the seed library is installed for real, and whether
`~/.agents/skills` is the root — it overlaps your existing curated set. Whether
the two skipped skills matter. The first real-vault run, which needs the Obsidian
Local REST API bearer token. That `publish:` stays a metadata field the index
never filters on — changing that would make the connector a second silent publish
switch.

## Hands — hai-hands

**Shipped.** The Spec 3b desktop-control MCP server (`e1208a5`): six tools over
stdio JSON-RPC, xdotool for keys and buttons, core-X `XWarpPointer` for the
pointer, the window-class blocklist enforced inside the server, `EXTERNAL` taint
on screenshots. Every input tool carries `destructiveHint=True` read off the real
wire, which is what the approval gate consumes. Refusals arrive as tool results
with `isError: true`, never as JSON-RPC errors, so a caller can tell "refused"
from "broken". The blocklist fails closed — an unresolvable WM_CLASS is refused
like a blocked one — and a click is judged by the window under the pointer, not
the focused one.

**Gate.** `OK: ruff pytest`, 57 passed, 4 skipped.

**Blocked.** The four skips are the Xvfb end-to-end run — spawn a window, drive
it, assert the effect. An X server writes its lock file and socket under `/tmp`,
both read-only in a task sandbox; `-nolock` is root-only and this build cannot
move either path. The suite does run for the unsandboxed gate, and `e1208a5`
stands in history, so it passed when it landed and no source file has changed
since — that is evidence, not a re-run. The skip message says only "could not
start an Xvfb" and swallows the server's own error, so a future reader cannot
tell a missing Xvfb from an unwritable `/tmp`.

**Review day decides.** **Wayland needs sudo** — `ydotool` wants a uinput device
and therefore a udev rule or group membership, so the Wayland hand is blocked on
that call; X11 alone covers the current desktop. Whether the blocklist stays a
fixed compiled-in list with no owner-facing knob. Whether a sandbox that cannot
start an X server should keep being handed GUI verification — today the only
real-display assertion in the repo is observable to the unsandboxed gate and to
nobody else.

## Composition root — hai-os

**Shipped.** Contract tests on four EvolveJarvis seams (`fe6fbd8`), settled
answers for Spec 1's three open items (`602094a`), the hardware profile
(`8fa25e7`), `THREAT_MODEL.md` (`cc3b814`). Then the memory, background and
machine batch: the provenance gate on instruction-grade memory (`fe77129` — only
an owner decision with a recorded `decision_ref` may become a preference,
constraint or principle; every other cell is refused after staging a 30-day
proposal), the dream operator (`61525ee`), the R7/R9 trust dial (`65399e2`), the
job manifest and runner (`3c34db9`), the layered `hooks.json` evaluator
(`0c15491`), the eval harness (`60b28f9`), the SOUL/USER constitution proposals
and the seeding mechanism plus habit diary (`c051dc4`, `37ba91e`), the
backup-restore and Tiiny runbooks (`6977a96`, `73ecc58`), nine systemd user units
and `haictl status` (`64e7e7c`), `hai-doctor` and `hai-smoke` (`feb4583`), the
one-command installer (`7bfd914`), `SYSTEM.md` with its lint and KnowledgeStore
index (`f82b2a4`), and the self-change skill (`153560c`).

**Gate.** `OK: pytest machine background memory`, 273 passed, with every task
observable re-run at HEAD in `87ec7a3`. `hai-smoke` boots the three sidecars for
real in one call — `OK — context,senses,surface all up`, 11 s — and its first run
found a real defect (hai-context died on a read-only `~/.local/share/hai`).

**One gap named rather than papered over.** P1's `hooks_policy` is not consulted
by BG1's tick. The tick imports `memory_policy` and `trust`; there is no seam
where a hook verdict is read. Driven by hand over the tick's own output the
evaluator decides correctly — the conductor append is `allow (layer=project)`, a
vault write is `deny (layer=project)` — so wiring it is a one-seam change, but it
changes what an unattended tick may do without asking (decision 8).

**Blocked / unproven.** No systemd unit has ever been started. `install.sh` has
never run against your real `$HOME`. `hai-doctor`'s five networked probes answer
`Connection refused` from a sandbox, which says nothing about the box. The eval
harness has never seen a real model. The SOUL, USER and SEEDING drafts are
proposals — nothing was installed into `~/.openjarvis` — and no habit diary has
real entries. `background/runner.py` has never run a real job.

**Review day decides.** Decisions 1, 5, 6 and 8 above, plus: whether `install.sh`
may overwrite `~/.openjarvis/config.toml` when one already exists naming another
host (today it refuses and prints two lines to paste), and whether the eval
harness needs a judge model rather than the fixed keyword match its README names
as the open decision.

## What this report could not do

The vault is read-only from a task sandbox — the same limit RULES.md records from
RUN-26, re-confirmed here (`Read-only file system` on a write probe under
`~/Documents/vault`). The closing line the task asked for therefore went to
this repo's `PROGRESS.md`, which is what RULES.md defines a "vault line" to mean.
No note in the vault was modified. There is also no HAI OS week note in the vault
to append to: the week's trail is `Conductor.md`, the nine `PROGRESS.md` files and
the six `BATCH.md` files this report reads.
