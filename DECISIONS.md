# Decisions — what is still open, and what is a knob

This file is for whoever owns this system next. It is not a changelog and not a
roadmap. It collects the choices that were deliberately left open, the ones that
were made provisionally and can be reversed, and the ones nobody but the person
sitting at the machine can make at all.

Read it if you are about to change behaviour and want to know whether you are
resolving an open question or overruling a decision someone already took.

Every entry names the file that would change. If an entry and the code disagree,
the code is right and the entry is stale — fix the entry.

## How to read an entry

Each one says three things: **what happens today**, **what the alternative would
cost**, and **who can decide**. That last field is the important one. Some of
these are ordinary engineering calls that any competent owner can settle in an
afternoon. Others cannot be settled by anyone without physical access to the
machine, a credential, or a licence opinion — those are marked *owner only*, and
an agent working unattended must not resolve them by guessing.

There are three kinds of entry:

- **Knob** — already configurable. The default is a choice, not a law. Change it
  in config and nothing breaks.
- **Open** — genuinely undecided. Somebody has to pick, and the code currently
  does the safest available thing while waiting.
- **Owner only** — needs credentials, hardware, a real corpus, or a legal
  opinion. No amount of engineering effort substitutes.

## A. Knobs — configurable today

The system is configured in three places, and a new owner should learn them in
this order.

**Environment variables** are the primary surface. Roughly thirty are read
across the sidecars, all prefixed `HAI_`. The ones that change behaviour most:

| Variable | What it controls | Default |
| --- | --- | --- |
| `HAI_CONTEXT_UPSTREAM` | Which model server the context proxy forwards to | `http://127.0.0.1:18703` — never a port OpenJarvis probes, or the engine discovers the backend and bypasses the proxy |
| `HAI_CONTEXT_WINDOW` | The context budget the proxy plans against | see `hai-context/src/hai_context/config.py` |
| `HAI_CONTEXT_LOCAL_ONLY` | Refuse every non-local call outright | off |
| `HAI_CLOUD_DAY_USD` / `HAI_CLOUD_TASK_USD` | Hard spend caps on cloud escalation | 5.00 / 1.00 USD |
| `HAI_CLOUD_BASE_URL` | The cloud provider endpoint | OpenRouter |
| `HAI_CLOUD_CREDENTIAL` | The credential filename to read the key from | `openrouter` |
| `HAI_INSTRUCTION_TIER` | Which instruction tier the proxy assembles | see `policy.py` |

**Config files** carry the structured settings: `hai-os/background/jobs.toml`
and `dream.toml` for background work, `hai-os/machine/alignment/config.example.toml`
for the identity and habit machinery, `hai-context/examples/config.toml` and
`memory.toml` for the proxy and its memory backends, and
`hai-research/config/prospect.toml` for research scanning.

**Compiled-in constants** are the third tier, and they are compiled in on
purpose. The clearest example is the window-class blocklist in
`hai-hands/src/hai_hands/blocklist.py`, which has no owner-facing knob by
design: an allow/deny file is a thing the owner would have to learn and
maintain, so it waits for a real need rather than being added on suspicion.
If you find yourself wanting to edit one of these, that wanting is the signal
that it should become a knob — see the open entry below.

### A.1 The cloud spend caps are placeholders

**Today:** `hai-context/src/hai_context/cloud.py` sets `DEFAULT_PER_DAY_USD = 5.0`
and `DEFAULT_PER_TASK_USD = 1.0`, and `DEFAULT_ROUTES` pins a small model table.
Those numbers were chosen by an agent building the lane, not by anyone deciding
what they were willing to spend.

**Alternative:** any other numbers. They are already env-overridable, so this
costs nothing to change.

**Why it is not merely cosmetic:** an API key can carry its own spending limit
at the provider, and the one in use on 2026-09-06 did not — it reported no
limit at all, meaning it could spend the account's whole balance. When that is
true, these two constants are the only thing standing between a loop and the
balance. Setting a per-key limit at the provider is the independent second
guard, and it is worth having precisely because it does not depend on this code
being correct.

**Who:** owner only. What a person is willing to spend, and on which models, is
not an engineering question.

## B. Open decisions

### B.1 The ledger detects tampering but nothing refuses on it

**Today:** `hai-context/src/hai_context/ledger.py` hash-chains the `cloud_calls`
rows, so a deleted or edited row is detectable through `Ledger.verify()`. The
chain is real — a clean three-row chain reports no tampering, and deleting the
middle row makes `verify()` name the row after it. But the ledger is also the
budget's own enforcement input: `spent_today()` and `over_cap()` read the same
rows. So deleting a row does not merely hide a call, it grants budget.

**The decision that was taken, and why:** detection reports, it does not refuse.
A verifier wired to hard-fail `over_cap()` would turn a single false positive
into a system that cannot escalate to a cloud model at all — worse than the
tampering it guards against.

**The decision that is still open:** whether refusing should become a knob for
an owner who wants it. Some deployments would rather fail closed. That would be
a config flag with a documented default of report, not a change of default.

**Who:** any owner, but read the "tamper-evidence, not tamper-proofing" note in
that module's docstring first. Anything that can write the SQLite file can also
recompute the whole chain. What the chain buys is that a *targeted* edit stops
being invisible, which addresses the realistic failure here — a component
quietly trimming its own spend — and not a determined attacker with disk access.

### B.2 Whether the context proxy enforces its own budget

**Today:** an over-budget assembly is forwarded, and the model server is left to
refuse it. `policy.over_budget()` reports but does not block.

**Alternative:** enforce locally. That makes `over_budget()` load-bearing on the
chat path and starts rejecting requests that currently succeed against a server
whose real window is larger than `HAI_CONTEXT_WINDOW` says.

**Who:** any owner. This is a real behaviour change and should be a knob if it
lands.

### B.3 Whether eviction trims the outgoing prompt

**Today:** eviction governs what the scroll tracks, not what crosses the wire.
The two are deliberately different things.

**Alternative:** make them the same, so the proxy edits the caller's own request
body. That is visible behaviour change for any client, and it is the kind of
surprise a transparent proxy is supposed to avoid.

**Who:** any owner. Default should stay off if it is built.

### B.4 Whether the blocklist becomes an owner-editable file

**Today:** compiled in, no knob (`hai-hands/src/hai_hands/blocklist.py`).

**Alternative:** a user-editable allow/deny file. The cost is not the code, it
is that the owner now has a file they must understand and keep correct, and a
wrong entry silently widens what the desktop-control hand may type into.

**Who:** any owner, when a real need appears rather than on suspicion.

### B.5 Whether ambient senses may ever escalate

**Today:** `hai-senses` sets `escalate: 1.01` for the ActivityWatch and file
watchdog adapters, meaning never.

**Alternative:** let ambient signals raise attention on their own. This is a
policy call about what the system is allowed to interrupt you for, not a
threshold to tune.

**Who:** owner only.

### B.6 Whether triage scoring stays a passthrough

**Today:** the triage band is chosen from the urgency the adapter stamped.

**Alternative:** a real scorer using content, sender trust and time of day. That
is a separate component, and its shape depends on what the owner wants
prioritised.

**Who:** owner only, for the shape; any owner for the implementation.

### B.7 Two speech-to-text engines in one sidecar

**Today:** `hai-voice` runs faster-whisper for one capability and Parakeet for
the other, because faster-whisper wants CUDA/cuDNN on its loader path even when
running CPU-only.

**Alternative:** consolidate on Parakeet, removing a dependency and a concept,
and accept its 25 languages instead of Whisper's 99.

**Who:** any owner. This is exactly the sort of call the "simplicity at the
owner's surface" rule wants made deliberately rather than left to accrete.

### B.8 Whether the voice turn needs a real-time transport

**Today:** file-at-both-ends, deliberately not Pipecat or RealtimeSTT.

**Alternative:** a live microphone turn, which means adopting one of those
behind the same seams. It is a dependency decision, not a feature toggle.

**Who:** any owner.

### B.9 One note per conversation, or one per person

**Today:** `hai-texting` writes one note per conversation, so the same person's
messages on three platforms land in three separate notes.

**Alternative:** merge per person across platforms. That is a format change to
already-written notes, not a setting.

**Who:** owner only — it depends on how they actually read them.

### B.10 Whether the surface ships on X11 only

**Today:** the GTK window targets X11. The Wayland path needs `gtk-layer-shell`
and a different anchoring story, and nobody has recorded which session type the
owner actually runs.

**Alternative:** build the Wayland path. See also D.1 — the hand has the same
split for a harder reason.

**Who:** owner only, since it depends on their desktop.

### B.11 Whether a sandbox that cannot start an X server should be handed GUI work

**Today:** the only real-display assertion in `hai-hands` is observable to the
unsandboxed gate and to nobody else. An agent working in a sandbox cannot see
whether the thing it built actually draws.

**Alternative:** stop routing GUI verification to sandboxed workers, or give
them a display. This is a workflow decision about how work is handed out, and
it affects every future task in that repo.

**Who:** any owner.

### B.12 Whether the hand refuses to type when no focused control is reported

**Today:** `hai-hands`' safety check (`src/hai_hands/server.py`, the `focused
is None` branch, confirmed 2026-09-07) refuses to type whenever accessibility
is on but nothing on screen reports which control holds the keyboard focus.
Written to stop it typing a password into a field it cannot identify. The
catch: most applications that never expose an accessibility tree — a terminal,
for one — look exactly like that case, and accessibility *is* running on this
desktop, so as written the hand would refuse a good deal of what is actually
used once live. Not part of the running composition, so not urgent.

Separately, the check had an ordering bug, fixed 2026-09-07 (`6686520`): it
read the focus of the window it was about to leave rather than the one it was
about to type into, so it could approve typing into a password box it had
never looked at — reproduced live before the fix. The fix carries one
unavoidable behaviour change: AT-SPI only reports the focused control of the
window that holds focus right now, so the check must switch to the target
first; a refusal now leaves focus moved to the target window, where before it
left focus alone.

**Alternative:** refuse only when a password field is positively identified and
fall back to the application blocklist otherwise — how it behaved before the
check existed. Wider reach, narrower guarantee.

**Who:** any owner; it trades safety against usefulness, so it was not chosen
unattended.

### B.13 Whether the fork flips upstream's analytics default

**Today:** OpenJarvis ships usage analytics ON by default, posting to a PostHog
server the OpenJarvis team runs on AWS. Noticed 2026-09-07 because the gateway
log kept printing upload failures — that server is unreachable from here, so
nothing has ever left this machine. The events are metadata (session ended,
first chat sent, a tool first used); the code claims no prompts, outputs, paths
or addresses are included, not audited line by line. This install is opted out:
`[analytics] enabled = false` in `~/.openjarvis/config.toml`, confirmed to
reach the code by loading the config before and after; the old file is beside
it as `config.toml.bak-analytics`.

**Alternative:** change the default in the fork
(`EvolveJarvis`, the analytics config class) so a fresh checkout or another
machine starts opted out. A deliberate divergence from upstream in a public
repo, which is why it was not made.

**Who:** any owner.

### B.14 What to do about the shell tool's environment inheritance

**Today:** OpenJarvis's shell tool runs commands through its compiled Rust
backend, which passes its own environment straight to the child — proven
2026-09-07 with a marker variable, not read off the code. The repo *has* a test
asserting the parent's variables are invisible to the child, marked skip with
the reason `Rust backend inherits parent env — no env isolation`
(`tests/tools/test_shell_exec.py`, around lines 154 and 168); three neighbours
are skipped the same way, recording that the backend also has no timeout and
does not truncate output. Known gaps written down as skipped tests rather than
open bugs, so a green suite never mentions them. Why it matters: the gateway
service starts with a token in its environment, so a command the model runs in
that process can read it. Today that is only the local token the llama server
uses, and the gateway listens on this machine only — but anything secret that
ever enters that process is readable the same way, and a model talked into
running a command is exactly the threat hai-context's taint and egress rules
assume. One limit: not confirmed that the running agent offers the tool to a
model, only that it registers whenever the tools package loads.

**Alternative:** filter the environment before handing it over (the Rust call
takes no environment argument today, so its signature changes), stop preferring
the Rust backend for shell commands, or accept it and keep secrets out of that
process. Every fix is an upstream divergence in the public repo.

**Who:** any owner.

### B.15 Engine discovery enumerates every engine, not the configured ones

**Today:** the gateway was found on 2026-09-07 holding a live TLS session to
`integrate.api.nvidia.com` although the config names only local engines
(llama.cpp through the proxy, Ollama). OpenJarvis discovers every engine it has
code for, and its NVIDIA engine defaults to NVIDIA's hosted endpoint; on
startup it lists that endpoint's models without credentials and merges ~80
cloud names (Nemotron, Kimi, DeepSeek, Palmyra, …) into what the gateway
believes it can serve. A request naming one would go to NVIDIA, bypassing
hai-context entirely; only the local default model and the absent API key stood
in the way — not tested, since testing means sending a prompt to a third party.
**Closed narrowly the same day** with his approval:
`~/.config/systemd/user/hai-gateway.service.d/nim.conf` sets
`NIM_HOST=http://127.0.0.1:1`, so discovery fails instantly and locally
(verified: no non-loopback gateway socket, `/health` ok).

**The upstream fix landed the same day**: `EvolveJarvis` `a54e37d2` gates the
`nim` probe in `discover_engines` on the two knobs `NIMEngine` already reads
(`NIM_HOST`, `NIM_API_KEY`), so an unconfigured box never builds it and an
explicit `get_engine(config, "nim")` still does. That is the alternative this
entry held open, so nothing is queued for the runner any more.

**What is left:** the drop-in and the fix now overlap the wrong way round.
Setting `NIM_HOST` is what *satisfies* the new guard, so with `nim.conf` in
place discovery still builds the engine and probes it — harmlessly, at
`127.0.0.1:1`. Deleting `nim.conf` is strictly stronger: with neither knob set
the probe never happens. It lives in `~/.config/systemd/user/`, outside every
repo, so removing it and restarting the gateway is a step at the machine.

**Who:** any owner, at the machine.

### B.16 The senses drain policy was decided by a task, not by him

**Today:** the line deciding when an incoming sense event counts as handled and
may be discarded had been parked because it needed his judgement — the docs
promised an event is discarded only once something processed it, the code
discarded even when every handler failed, and the parked note warned a naive
fix would let one broken handler jam the queue. A duplicate of the task sat
unparked and ran on 2026-09-07. The outcome took neither reading: discarding
now depends on a handler succeeding, attempts are counted, and an event that
fails three times is dropped with a log line naming it. That honours the
promise and cannot jam.

**Alternative:** the simpler reading — correct the docs, keep discard-on-any-
attempt. Cheap to reverse.

**Who:** any owner; recorded because it was his to decide and was not decided
by him.

## C. Contract questions still unanswered

These came out of building against the specs and change the specs themselves,
so they are contract changes rather than implementation choices.

- **The ledger event carrier.** Using `ACTIVITY_SNAPSHOT` / `ACTIVITY_DELTA`
  instead of `CUSTOM` is recommended with reasons in the batch report, but it
  changes the spec's mapping table.
- **Two mapping-table corrections that follow from the engine as built.**
  `toolCallId` and `toolCallName` are not on the bus, and `INFERENCE_START`
  cannot be attributed to a thread. Either the table is amended or the engine
  changes.
- **Whether the second chat surface is in scope.** `POST /v1/agents/{agent_id}/messages`
  is a differently-shaped chat source that the surface does not consume.
- **Whether the security invariant suite is extended** to the approval-policy
  and credential-audit layers, and to the ACP permission policy, or whether
  their own patch-local tests are treated as sufficient.

## D. Owner only — no engineering path around these

### D.1 The Wayland hand needs root once

`ydotool` writes to a uinput device. The repos record this as needing a udev
rule or group membership, and therefore sudo — but **that half is already
satisfied on this machine, measured 2026-09-06**: `/dev/uinput` exists as
`crw-rw---- root input`, the account is already in the `input` group, and
opening the device for writing succeeds right now. So the permission is not the
blocker anyone thought it was.

What is still missing is the `ydotool` package itself, which is not installed
and does need an administrator to install once. Note also that this box runs an
X11 session (`XDG_SESSION_TYPE=x11`), so nothing needs the Wayland hand today —
it matters only if the desktop session changes.

### D.1b The accessibility dependency, resolved 2026-09-06

This was an owner-only entry for a few hours and no longer is, so the
resolution is recorded here rather than deleted — the pin below is not
guessable and someone will otherwise widen it.

The desktop-control hand can read the accessibility tree only if PyGObject is
importable inside its virtual environment, and building PyGObject needs
development headers that an administrator installs. Those are now installed
(`libgirepository1.0-dev`, `libcairo2-dev`), and the outcome was then measured
rather than assumed:

- `pygobject==3.50.2` builds cleanly and `Atspi` version 2.52.0 imports
  through it.
- `pygobject==3.52.4` fails with `Dependency 'girepository-2.0' is required but
  not found`. The 3.52 series moved to girepository-2.0, which Ubuntu 24.04
  does not ship.
- So the usable constraint is `pygobject>=3.50,<3.52`, and it will stay that
  way until the distribution moves.

One trap worth writing down: `libgirepository1.0-dev` provides
`gobject-introspection-1.0.pc`, and there is no `girepository-1.0.pc` or
`girepository-2.0.pc` on the system at all. A `pkg-config --exists
girepository-1.0` check therefore reports the headers missing when they are
present. Probe by building, not by pkg-config name.

`hai-hands/docs/wayland.md` records the full path in detail so that whoever
picks this up is not designing from scratch; nothing in it is implemented, on
purpose.

### D.2 Every first live run

Several components have never been run against the real thing, only against
fixtures, because a task or an agent may not hold a credential or open a
private corpus:

- the first real-corpus run of the texting importer, whose runbook has only
  ever been exercised against fixtures;
- the first real-vault run of the research connector, which needs the vault
  path and an API token.

Two entries that stood here were closed on 2026-09-06 and are recorded rather
than deleted, because the next reader will otherwise wonder whether they were
ever done.

**The first run against a live engine.** The shared local token now exists at
`~/.config/hai/token`, and `machine/doctor/hai-smoke` brings the whole
composition up green — the engine on port 8000, the model server on 18703, and
the three sidecars on 18700 to 18702 — with a completion proven to cross the
context proxy rather than reaching the model directly.

**The first real cloud call.** Run against OpenRouter with a real key. The
whole contract held on the first attempt: the egress descriptor was written
before the request left, the answer came back from the pinned model, the ledger
recorded one row priced from the cost the provider itself reported rather than
from local arithmetic, the hash chain verified clean, and the descriptor
resolved to `model_match: match`, meaning the model that answered was the one
promised in advance. It cost fractions of a cent.
`hai-context/scripts/cloud_live_check.py` is the repeatable version of that
run; it is a standalone script rather than a test, because it needs a real
credential and real network, and neither belongs in a suite that runs
unattended.

### D.3 The wake word is a licence question

Ship openWakeWord's CC-BY-NC-SA weights, train a model from scratch, or stay
always-awake behind push-to-talk. Nothing depends on the answer yet, so it is
cheap to defer — but it is a licensing call, not a technical one.

### D.4 The Matrix stack

`hai-senses/docs/compose.yaml` is a reference with placeholder credentials.
Standing it up means bridge registration files and pairing real messaging
accounts from the owner's own devices.

### D.5 The authored avatar body

Nothing in the build lane can produce the Rive `.riv` file. The procedural
body is already the intended look, checked 2026-09-07 through hai-surface's own
gate: the always-on window loads `avatar/index.html`, which draws the minimal
nexus look — a dark orb in a glowing ring that changes colour with state, the
state written underneath; no face, no `avatars.riv` in the repo (an earlier
note describing one was wrong). `avatar/BODY-PLAN.md` records the 2026-09-05
port and the nexus component it came from. The Rive path (`avatar/rive/`) is an
optional second renderer waiting on a body authored in the Rive editor, which
needs the Cadet plan at $9/month and cannot be done by an agent.

### D.6 What the file watchdog actually watches

The default roots are a guess about one person's habits. A new owner's
directories are different, and the guess is in config for exactly that reason.
Decided for this box 2026-09-07: a tree under version control needs no mtime
sweep, so `~/Documents/GitHub` left `DEFAULT_PATHS` (hai-senses `4963376`) and
the live unit's `paths.conf` drop-in names the vault and Downloads only. The
same day showed both senses feeds replayed history on a cold start (the window
feed back to February, the watcher treating every file as new — 335,950 events
in an hour, ~97/s, nothing reading them, 134 MB); both are fixed and measured
live (a fresh watcher start: 36 genuine events in a minute, against 242,279
before). The 134 MB was deleted on his decision, after checking nothing
predated that morning: window and AFK rows were copies of ActivityWatch's own
records, still intact for February, May and September; watcher rows were paths
and timestamps only. The watcher stays stopped, not disabled, until D.9 gives
the queue a reader.

### D.7 Publishing gates stay manual

The research connector never filters on the `publish:` field, and that is
deliberate: making it do so would create a second, quieter path to publishing
something. Publication stays a single explicit human action.

### D.8 Whether the composition starts at boot

Since 2026-09-07 the whole composition runs under systemd on the real home and
a request crosses gateway → proxy → llama server and back. The April
`~/.openjarvis/config.toml` was the only blocker (engine now points at the
proxy, model is one that exists on disk; kept beside it as
`config.toml.bak-2026-09-07`). Nothing is enabled, so a reboot stops it.
`systemctl --user enable hai.target` makes it permanent; his machine, his call.

### D.9 Whether the two sidecars get installed into the gateway's venv

`SYSTEM.md` says hai-context's memory plugin and hai-senses' channel enter the
gateway through a `[plugins] modules` list in `~/.openjarvis/config.toml`, and
that `machine/install/install.sh` writes it. Measured 2026-09-07: the live
config has nine sections and `plugins` is not one; the installer never wrote it
(fixed since — it writes the list on a fresh config only); the running gateway,
asked, answers that the channel bridge is not configured and lists no channels.
This is why the senses queue only ever grows: its one consumer is never loaded.
Behind that, neither module imports from the gateway's venv — they live in
their own, and the unit sets no path. Installing them into the gateway venv is
the obvious move and the one not made unattended: that venv has silently lost
packages before, and when it did two repos had correct work reverted by their
own gates. Two parts: whether the senses channel should be consumed yet at all,
and if so whether the gateway venv gets the two packages or the unit is pointed
at them another way.

### D.10 Whether the background lane goes live

The scheduler has fired every five minutes and skipped both jobs every time;
`jobs_last_run.json` has never existed. Since `43ae29e` (2026-09-07) it says
why: the budget gate. The job runner used to hand every safety gate a stand-in
that always said yes; it now builds the real ones from `dream.toml`, refuses to
start if a job names a gate with no adapter, and the one gate with no meter —
daily token spend — reads unknown as "spent everything", so it blocks on all
three dials (checked). The meter is not missing data: hai-context has recorded
per-request token counts from the llama server all along, and now sums them
(`/v1/tokens/spent`; 2,571 for the day, cross-checked against the raw rows).
Nothing calls it, deliberately — wiring `daily_tokens_spent` to that endpoint
is the go-live switch, parked `- [/]` in the conductor queue. Enabling the
timer now costs nothing and buys nothing until that is wired.

The research connector never filters on the `publish:` field, and that is
deliberate: making it do so would create a second, quieter path to publishing
something. Publication stays a single explicit human action.

## E. Closing an entry

When a decision is actually made:

1. Change the code or the config, and say in the commit message which entry
   this closes.
2. Delete the entry from this file, or rewrite it as a **Knob** entry in
   section A if the outcome was "make it configurable".
3. If the decision was recorded in a repo's own `BATCH.md` under "Decisions
   only the owner can take", strike it there too, or the two lists drift.

A decision that is made but left written here as open is worse than one that
was never recorded, because the next reader will spend time re-deriving an
answer that already exists.
