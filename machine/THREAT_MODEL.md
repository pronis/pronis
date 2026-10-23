# HAI OS — threat model

Read on 2026-09-07 against the composition as it actually runs on this machine: the
engine fork `~/Documents/GitHub/hai-os/EvolveJarvis` at `3e850fd0` (branch `evolve`) and the
sidecars at `~/Documents/GitHub/hai-*`. Code pointers cite `<repo>/<path>:<line>`
relative to `~/Documents/GitHub`; the old citation root `.wt/evolve` is gone, dropped
2026-09-04 when the fork left GitHub for Syncthing (`hai-os/RULES.md`).

Sections dated later than that header were added against the tree as it stood on the
date they name; the last is 2026-09-11, on the command classifier and the coding
agent's gate.

Two things changed the shape of this document since 2026-09-01. The gateway now runs
as a service, so its *configuration* — not the code's defaults — decides what is
enforced. And the sidecars that carry data off this box or bring the outside world
onto it (`hai-context`, `hai-senses`, `hai-hands`) now have enforcement of their own,
which belongs here beside the engine's.

## What this defends against

HAI OS runs one owner's agents against channels (Discord, Matrix, …), ambient senses
(a file watchdog, a window watcher), and tools (shell, code interpreters, file writes,
MCP servers, a desktop-control hand) on the owner's own machine. The threats in scope
follow from that shape:

- **A message from someone who is not the owner** carrying an instruction the agent
  executes as if the owner had typed it (prompt injection via a channel message, a
  fetched web page, a tool result).
- **A tool result or connector sync bringing untrusted bytes into the same lane** the
  owner's own conversation runs in, and that lane later acting on them without the
  owner having seen them.
- **An unattended background tick** (a scheduled agent, a queued channel reply, a
  drained sense event) using the same privileged sinks a live, owner-supervised
  session can use, with nobody present to catch a bad call.
- **An MCP server the owner approved once** growing new tools after that approval and
  those tools becoming reachable without a fresh grant.
- **A stranger on a channel reaching a code-execution sink** (`code_interpreter`,
  `repl`, `apply_patch`, a shell) at all, approved or not.
- **The owner's own private material leaving the box** on a cloud escalation — vault
  notes, messaging corpora, secrets pasted into a prompt.
- **A component quietly spending more than it was budgeted**, or trimming its own
  record of what it spent.
- **An ambient signal becoming an agent turn.** A watchdog produces thousands of
  events an hour; feeding them to a model unfiltered is both a cost failure and an
  injection surface, since the payload is attacker-influenced text (a filename, a
  window title).

## What this does not defend against

- **The owner's own compromised machine.** Everything runs as one OS user with one set
  of file permissions; there is no sandboxing between HAI OS and the rest of the box,
  and no defense against a kernel-level or root-level attacker.
- **Anything in the gateway process's environment.** OpenJarvis's `shell_exec` runs
  through a compiled Rust backend that hands its own environment straight to the child
  — proven 2026-09-07 with a marker variable, and recorded upstream as skipped tests
  rather than open bugs (`EvolveJarvis/tests/tools/test_shell_exec.py` ~154-170,
  `skip(reason="Rust backend inherits parent env — no env isolation")`, with
  neighbours for the missing timeout and the missing output truncation). A model
  talked into running one command can read every variable the service started with.
  Today that is only the shared local token, which authenticates to loopback services
  only. Deferred by the owner 2026-09-07 (`hai-os/DECISIONS.md` B.14): the mitigation
  is a rule, not code — **nothing secret may enter that process**.
- **The launcher table being wrong.** Since 2026-09-08 the surface gateway serves a
  PTY on `/terminal` (`hai-surface/src/hai_surface/terminal.py`), authenticated by the
  same shared token as the AG-UI stream. It is not a shell: the client sends a *key*,
  the gateway looks that key up in `hai-surface/terminals.toml`, and anything else is
  refused and logged (`tests/test_terminal.py`, the refusal test). So the token buys
  exactly the five programs in that file and nothing more — but one of them is a
  coding agent, and a coding agent runs whatever it is asked to. The boundary is which
  program starts, not what it may then do; widening the table widens the blast radius
  of the token, and `argv = ["bash"]` in it would erase the distinction entirely.
  Every launch is appended to the session log as `terminal.launched`, so the board's
  gateway tile shows them. The child runs in its own session and process group and is
  killed when the socket closes.
- **A supply-chain compromise of a dependency or MCP server binary itself.** The MCP
  allow-list controls which *names* are callable, not whether the server behind an
  approved name has been tampered with — that trust is placed once, at approval time,
  in the operator who picked the server.
- **Model-level manipulation that stays inside the taint/trust boundary.** An
  injection that convinces the model to use tools it is already entitled to use is not
  caught by anything below; the scanner run by `stamp_external` flags and logs known
  patterns but never blocks — a signal for the approval prompt and the audit trail,
  not a gate (`EvolveJarvis/src/openjarvis/security/taint.py:171-223`).
- **Confidentiality between the owner's own trusted contacts.** `trusted` and `owner`
  are both full-privilege tiers (`resolve_trust`, `security/trust.py:61-75`).
- **Data at rest.** Every boundary here governs what a *tool* may do and what crosses
  the wire. Nothing encrypts the transcript store, the knowledge store, the cloud
  ledger or the vault; file permissions are the OS's alone.
- **Availability/DoS.** Rate limiting exists upstream (`SecurityConfig.rate_limit_*`,
  `core/config.py:1531-1533`) but nothing added here makes the approval queue
  resilient to a flood.

## What is actually switched on, measured 2026-09-07

The engine's security features are independent flags with independent defaults, and
reading the code alone will mislead you about what this box enforces. Measured against
the live `~/.openjarvis/config.toml` with `hai.target` enabled at boot and gateway,
context and senses all `active`:

| Feature | Default in code | On this box today |
|---|---|---|
| `security.enforce_tool_confirmation` | `True` (`core/config.py:1523`) | on (inherited — the config never names it) |
| `security.approval_policy` | `enabled = False` (`:1455`) | **on**, `assistant` preset: interactive `write`, autonomous `read`, headless `none` |
| `acp.permissions` | `enabled = False` (`:1490`) | **on**, `context = "autonomous"` |
| `security.taint_tracking` | `False` (`:1527`) | `true` in the config since 2026-09-08 — **armed, not yet live** |
| `channel.identity.enabled` | `False` (`:1401`) | `true` in the config since 2026-09-08 — **armed, not yet live** |

**Armed, not yet live** needs saying precisely, because the difference is a process
restart. Both flags were written into `~/.openjarvis/config.toml` on 2026-09-08 in
response to threat-analysis findings T01 and T11, and the previous file is kept beside
it as `config.toml.bak-2026-09-08-pre-taint`. Nothing broke: the composition's gate
ran green with both on, and calling the real ingest helper against the real config
returns `tier: UNKNOWN | taint: {EXTERNAL}` with the injection scanner firing, so the
two mechanisms work as this document describes them. But `jarvis serve` reads its
config once, at startup (`cli/serve.py:708`), and the gateway process serving this box
started before the write. Until `hai-gateway.service` restarts, the running system
still behaves exactly as the paragraph below describes.

So the approval boundary is live and the taint and trust-tier boundaries are not yet.
Two consequences, both of which end at the next gateway restart. First, the capability
matrix below describes a configuration this box does not run: today every row collapses
to upstream and the approval policy is the only thing between a model and a sink.
Second, the preset arrived through the
installer, not by hand — the trust dial (`hai-os/background/trust.py`, `TRUST_TABLE`
at `:85`) renders the two TOML sections in `security_toml` (`:123-142`) and
`machine/install/install.sh --trust` writes them into a config it creates fresh, only
printing them for a config that already exists. The other two dial positions are in
`hai-os/background/README.md:37-51`.

The preset is inert unless four upstream facts hold, which is why
`hai-os/machine/contracts/test_approval_preset_reaches_the_gate.py` pins them: the
fragment names no `enforce_tool_confirmation`, so the policy is on only while
upstream's default stays `True` — it is upstream's, not the fork's: `upstream/main`
`core/config.py:1431` carries the same default (checked 2026-09-07) — (`is_policy_on`
needs both, `security/approval_policy.py:239-243`); a renamed command class makes `threshold()`
read a bar as unknown and silently return `none` (`:246-249`); `install` must go on
never auto-approving (`auto_approved`, `:252-256`); and `autonomous` must stay in
`CONTEXTS` (`:45`). An upstream sync can break any of them with no HAI OS test going
red otherwise. Until today `load_config` never applied the `[acp]` table at all, so
any `[acp.permissions]` override silently kept its defaults — fixed by `85be823e`.

## Capability matrix, per trust tier

This is the shape the mechanism takes when `channel.identity` and `taint_tracking` are
on. **Both are armed in the config and neither is live in the running process** (see
the note above the table), so read this as the behaviour the next gateway restart
brings, not as what the box does right now.

Tier is resolved once, at message entry, from `[channel.identity]` (`resolve_trust`,
`security/trust.py:61-75`, reached only through `identity_config`, `:53-59`) and never
recomputed downstream — a later owner message in the same lane clears a prior
stranger's tier (`tests/security/test_security_invariants.py`,
`TestStrangerNeverComputes`).

| Sink class | owner | trusted | unknown |
|---|---|---|---|
| Read-only tools (search, memory read, `think`) | allow | allow | allow |
| `EXTERNAL_SINKS` — `channel_send`, `shell_exec`, `file_write`, `git_tool` (`taint.py:60-62`) | allow (no taint on owner-authored content) | allow | needs approval if the *content* driving the call carries `EXTERNAL` taint; an `unknown` sender also stamps the message itself `EXTERNAL` (`stamp_trust`, `trust.py:99-102`), so in practice every call in this lane needs approval |
| `UNTRUSTED_SINKS` — `code_interpreter`, `code_interpreter_docker`, `repl`, `apply_patch`, `docker_shell_exec` (`trust.py:38-46`) | allow | allow | closed outright unless approved — widened into the gated set on top of `EXTERNAL_SINKS` (`ToolExecutor.execute`, `tools/_stubs.py:356-358`) |
| Persona memory (`MEMORY.md`) in the system prompt | included | included | dropped for the turn (`apply_private_session`, `trust.py:123-132`) |
| Answering someone else's parked approval | allowed | allowed | refused — a stranger's request is answered by the owner, never by the stranger (`answer_from_channel`, `approval_policy.py:307-320`) |

Tier only ever *widens* what needs an approval; it never grants a capability upstream
did not already have, and there is no path where `unknown` reaches `code_interpreter`
silently. MCP grants are per-agent, not per-tier — that axis is orthogonal.

## Where the trust boundary sits

Three boundaries in the engine, listed in the order they matter on this box.

**1. Approval at the tool boundary — the one that is live.** `ApprovalGate.confirm`
(`security/approval_gate.py:93-150`) is a blocking `confirm_callback`. Before parking
anything it classifies the call: `classify_tool_call` (`:110`, implemented at
`approval_policy.py:225-236`) reduces a shell command to read / write / network /
install / destructive, taking the highest class across a pipe, an `&&` chain, a
subshell or a `sudo`/`xargs`/`sh -c` wrapper (`classify_command`, `:100-106`,
segment-by-segment at `:109-134`); a non-shell tool is judged by `TOOL_CLASSES`
(`:48-51`) and is `write` unless listed. If the context's bar covers that class the
call runs unasked (`approval_gate.py:121-122`); `install` never does, and a remembered
"always allow" does not cover it either (`:114-118`). Otherwise the call parks as a
`PendingAction` and the gate polls until `/v1/approvals` resolves it or the timeout
expires — and **timeout is a denial** (`:146-150`), so an unattended agent can never
outwait the owner. A gate that raises at all denies (`:93-98`).

`make_confirm_callback` (`:167-189`) is the single constructor, wired at every path
that can run a tool: `cli/ask.py:413`, `cli/agent_cmd.py:845`,
`server/agent_manager_routes.py:491`, the background lane's
`AgentExecutor._execute_agent_tick` (`agents/executor.py:447-449`), and — new since
this file was last written, and the one that matters now the gateway is a service —
`system/builder.py:50-57`, which gives the served system's own lane the real gate
whenever `is_policy_on` is true. Inside `ToolExecutor.execute` the gate is reached
from two triggers that build the identical prompt string, so one `ApprovalGate` serves
both: a taint violation on a gated sink (`tools/_stubs.py:356-384`) and a tool's own
`ToolSpec.requires_confirmation` (`:388-403`), set on `code_interpreter`,
`code_interpreter_docker`, `repl`, `shell_exec`, `docker_shell_exec`, `apply_patch`,
`file_write`, `git_tool`, `channel_tools` and `agent_tools`. Everything the gate
decides is heard by the `AuditLogger`, subscribed to the tool-call and approval events
on the same bus (`security/audit.py:21-26,70-74`) — the approval trail and the
tool-call trail are one stream, not two logs to reconcile.

**2. Taint at ingest — built, correct, and armed since 2026-09-08.** Every entry point that
brings in content from outside the owner's keystrokes stamps it `EXTERNAL` and runs the
injection scanner once, there, via the single `stamp_external` helper
(`security/taint.py:171-223`): a channel message through any of its three wiring paths
(`system/core.py:247`, `server/channel_bridge.py:172`, `agents/channel_agent.py:164`),
a connector sync (`connectors/pipeline.py:199`), and a non-local tool result inside the
executor, keyed off `tool.is_local` — false for every `MCPToolAdapter`
(`tools/mcp_adapter.py:29`), so MCP output is always external (`tools/_stubs.py:474-488`).
A scheduled tick's queued message carries the labels in the `agent_messages.taint`
column, so a tick started later still carries what the bridge stamped on arrival.

The running label lives on the `ToolExecutor` as a per-lane set (`self._taint`,
`reset_taint`/`add_taint`, `tools/_stubs.py:224-241`) — one lane, one running taint,
seeded at entry, only ever widened within a turn and never narrowed. It is checked,
and the gated-sink list built, inside `ToolExecutor.execute` itself (`:344-384`): there
is exactly one place that decides whether a call proceeds past the taint check. Every
one of those sites is guarded by `taint_tracking` (`system/core.py:247`,
`channel_bridge.py:167`, `_stubs.py:361,474`), which is `true` in the config as of
2026-09-08 but not yet read by the running gateway — so until it restarts, nothing is
stamped and nothing is gated on a stamp.

**3. The MCP allow-list**, narrower than both: `config["mcp_tools"]` as a list is a
fixed set resolved once (`agents/tool_resolver.py:448-473`) — a tool the server adds
after the grant was written is filtered out at resolution and never reaches the
`ToolExecutor`. The grant binds to the SHA-256 of the normalised server set
(`mcp_servers_digest`, `:65-80`); a changed server config makes the grant stale
(`_mcp_grant_is_fresh`, `:88-100`) and every MCP tool drops out until it is re-approved.
The allow-list activates only when `mcp_tools` is a list; absent or `True` is
upstream's "every discovered tool".

## The sidecars' own boundaries

**hai-context is the egress fence** — every call that leaves this machine goes through
it, and it is the only component that decides what may. `is_local`
(`hai-context/src/hai_context/egress.py:80`) treats only `127.0.0.1`, `::1`,
`localhost` and `0.0.0.0` as local (`:64`); a LAN address is egress on purpose, which
is why a future second box must be named in `HAI_CONTEXT_LOCAL_ONLY_EXEMPT` (`:67`).
`HAI_CONTEXT_LOCAL_ONLY=1` refuses every non-local destination at construction time
(`Privacy.refuse`, `:109-119`), a non-loopback `HAI_CONTEXT_UPSTREAM` included
(`app.py:336-339`). Four things then happen before a cloud call leaves, in this order,
all before the socket opens:

1. Retrieval drops anything provenance-tagged `texting:` or `vault:`
   (`CLOUD_EXCLUDED_PROVENANCE`, `egress.py:39`), enforced by `ScrollStore.retrieve`
   whose `exclude_provenance` argument is keyword-only with no default
   (`scroll.py:484-494`) — an unfiltered cloud-bound retrieval is a `TypeError`, not a
   leak. (The README says `vault:private`; the code excludes the whole `vault:` prefix.)
2. Spend caps are checked (`Ledger.over_cap`, `ledger.py:373-397` — day, then month,
   then task; `HAI_CLOUD_DAY_USD`/`HAI_CLOUD_TASK_USD` default 5.00/1.00 at
   `cloud.py:34-35`, with the trust dial's published caps replacing them
   field by field per call — `published_caps`, where an unusable file leaves that field
   on the configured number rather than on a guess). A breach returns HTTP 402 and sends nothing (`app.py:634-637`).
3. Twelve secret and PII patterns are rewritten out of the body (`redact_secrets`,
   `egress.py:178-184`). It rewrites and counts; it never blocks, and no caller treats
   the count as a refusal.
4. An `EgressDescriptor` — service, model asked for, pinned vs `auto` route, data
   kinds, derived risk — is written to the ledger before the request goes (`describe`,
   `:146-175`; `Ledger.record_egress`, `ledger.py:305-329`) and resolved against the
   model that actually answered once the reply returns (`resolve_egress`, `:331-348`).

The proxy authenticates every route by principal (`auth.principal`,
`auth.py:27-31`, constant-time) and strips every credential header before forwarding
(`app.py:298-305`). The `cloud_calls` ledger hash-chains its rows (`Ledger.record`,
`ledger.py:212-250`) and `verify()` (`:252-295`) names the first row that fails to
recompute and detects a truncated tail. **It detects; it does not refuse.** The only
production call site is the `GET /v1/cloud/ledger` handler (`app.py:525`), which logs
and reports; nothing branches on the result (`DECISIONS.md` B.1). The reasoning is
worth carrying: those same rows are the budget's own input (`spent_today`,
`ledger.py:358`), so a verifier wired to hard-fail would turn one false positive into a
box that can never escalate. What the chain buys is that a *targeted* edit — a
component quietly trimming its own spend — stops being invisible; anything that can
write the SQLite file can still recompute the whole chain (`ledger.py:11-15`).

**hai-senses is the door and the triage table.** Taint is stamped by the door and never
read off the request: `SenseEvent.parse` (`hai-senses/src/hai_senses/event.py:28-45`)
constructs the event without a `taint` argument, so it takes the class default
`taint = "EXTERNAL"` (`:12,26`) — an adapter that sends `"taint": "TRUSTED"` still gets
`EXTERNAL`. Auth is checked before the body is even read (`ingest.py:45-46`, before the
`rfile.read` at `:55`), and the daemon refuses to start on a missing or empty token
file rather than running open (`config.py:38-46`).

The channel now scores before it delivers, which landed tonight (`e0538d6`). `_deliver`
(`channel.py:177-202`) publishes the raw event on the bus, calls `_decide`, and
**returns without waking any handler unless the decision is `react` or `escalate`**
(`:192-193`); what does reach a handler is rewritten into one sentence by
`agent_sentence` (`:304-313`), never the raw JSON. This closes a measured incident, not
a hypothetical one: between 19:59 and 20:13 on 2026-09-07, with the channel live and
this missing, upstream's bridge registered its chat handler on the connected channel
and fed every drained watchdog event to the agent as a user turn — a JSON blob of a
path and an mtime, ~30 s of local model each, reply discarded. After the fix, 377
queued events drained with zero chat turns. Ambient sources cannot escalate themselves:
`triage.py:29-32` gives `activitywatch` and `watchdog` an `escalate` threshold of
`1.01` and urgency is validated into `[0.0, 1.0]` at the door (`event.py:38-41`), so the
band is unreachable. Note the shape of that guarantee — it is a number in a table
`SensesChannel` accepts as a constructor argument (`channel.py:65`), not a structural
rule; nothing in `decide` enforces it independently of the numbers. The same feed was
reporting an Obsidian plugin's own log directory as owner activity until the watchdog
stopped descending into dot-directories (`adapters/watchdog.py:72-76`, `e7754fc`).

**hai-hands is the desktop-control hand**, the one component whose sinks are physical.
Every input tool routes through `_refuse_if_blocked`
(`hai-hands/src/hai_hands/server.py:156-163`), which resolves the target window's
`WM_CLASS` and refuses on a compiled-in blocklist of terminals, password managers and
secure-input surfaces (`blocklist.py:11-103`, substring markers at `:89-101`). It fails
closed: a window whose class cannot be resolved is refused (`:158-159`). There is no
configuration knob, deliberately (`DECISIONS.md` B.4) — an allow/deny file is a thing
the owner would have to learn and keep correct. All four input tools carry
`destructiveHint` (`server.py:64-116`).

`key_type` additionally checks the accessibility tree for a focused password field
(`_refuse_if_password_focused`, `:165-193`), after focusing the target window — an
ordering bug fixed today in `6686520`, since AT-SPI reports the focused control only
for the window that currently holds focus, so the check had been inspecting the window
it was about to leave. The rule for the no-focus case was **decided** by the owner on
2026-09-07: refuse only on a positively identified password field, fall back to the
blocklist when nothing reports which control has focus, while an `A11yError` (bus
reachable, query failed) stays a refusal. The reason is reach — most applications that
expose no accessibility tree, a terminal above all, are indistinguishable from that
case. Landed the same evening as `319c067`: the no-focus branch now returns a note and
the blocklist is the floor. `key_press` does not consult this guard at all, only the
blocklist, so a paste into a password field is not caught.

## Two defaults that pointed off this box

Neither of the boundaries above would have caught either, which is why they are here.

**Engine discovery reached NVIDIA.** `discover_engines` probed every registered engine
key, and all of them default to a loopback host except NVIDIA NIM, whose default is
`https://integrate.api.nvidia.com`. A purely local deployment therefore opened an
unauthenticated TLS session to NVIDIA at startup and merged roughly eighty hosted model
names into what the gateway advertised — inference that would then have routed around
hai-context's fence entirely. Closed by `a54e37d2`: `_probe` builds `nim` only when
`NIM_HOST` or `NIM_API_KEY` is set (`_nim_is_configured`, `engine/_discovery.py:37-48`,
applied at `:156`), while an explicit `get_engine(config, "nim")` still works. Verified
the same day with the `NIM_HOST` drop-in deleted and the gateway restarted: no
non-loopback socket. The lesson generalises — a mechanism that enumerates everything
registered will find whatever a dependency ships pointed at, and no egress fence
downstream ever sees the call.

**Usage analytics ship on.** Upstream posts usage metadata to the OpenJarvis project's
own PostHog server by default. The fork keeps that default rather than diverging in a
public repo; this install opts out in `~/.openjarvis/config.toml` (`[analytics] enabled
= false`, decided 2026-09-07, now a knob in `DECISIONS.md` section A). A fresh install
elsewhere is opted in until someone writes that line.

## The background lane fails closed on money

`runner.check_job_gates` builds real gates from `background/dream.toml` and refuses to
start rather than falling back to a stand-in that always says yes (`43ae29e`). Until
tonight the one gate with no meter — daily token spend — read unknown as "spent
everything", so the budget dial could never open (the scheduler's journal shows the
other gates closed too: `dream-tick: skipped (change)`, `bench-slice: skipped
(battery)`). `592d98f` wires it to hai-context's `/v1/tokens/spent`
(`hai-context/src/hai_context/app.py:555-568`, summing recorded `usage.total_tokens`
off disk, `store.py:104-130`): `read_daily_tokens_spent` in
`hai-os/background/runner.py` returns `float("inf")` on a missing token, a refused
connection, a non-200 or an unusable body, and logs which. The property that change
preserved, and that any later one must: an unreachable meter reads as spent, never as
zero. Its first landing was reverted by the gate because one test had encoded "the
budget gate is closed" without controlling why — true only while the meter was a stub,
and false the moment the unsandboxed gate reached the live proxy.

## Matrix hub — crown jewel, still not built

`hai-texting/docs/compose.yaml` is a reference with placeholder credentials
(`DECISIONS.md` D.4). The shape it will take makes it the highest-value target in HAI
OS once it exists: a homeserver bridging the owner's other messengers puts **every
plaintext conversation across every bridged network into one database** on this
machine. Today, compromising HAI OS means compromising whatever one channel's bridge
exposes; a hub collapses that into one target whose breach is a breach of everything.
Two consequences for the design already committed:

- **Third-party bridge processes are themselves untrusted input sources**, no different
  in kind from an MCP server — a bridge relays bytes it did not originate and cannot
  vouch for, so every message crossing it must be stamped `EXTERNAL` at the same ingest
  point, not treated as trusted because it arrived over a local socket. hai-senses'
  Matrix channel already does this unconditionally (`hai-senses/README.md:170-175`); its
  `send()` is an `EXTERNAL_SINKS` sink whose approval is enforced at the engine's
  tool-dispatch layer rather than in the channel — so it is enforced only while
  `taint_tracking` is on, which today it is not.
- **The hub's own database becomes the single highest-value file on the box**, and
  nothing here protects data at rest. That needs its own control — encryption at rest,
  file permissions — before the hub ships.

## The actor the register kept leaving out — autonomous code change

Conductor is not a component of the composition, so it never appeared here, and it is
the most capable actor on this box: it edits the code that enforces every boundary in
this document, commits as evidence, and reverts on a failing gate. The process controls
around it are good — revert on failure, no third blind attempt, report blocked rather
than improvise, and a defined set of hard stops (a needed credential, a second failed
retry, an unanswered decision, sudo, anneal-memory). What they do not give is
visibility: a change that passes the gate is not thereby a change that preserved a
security property, and the eight vacuous checks found on 2026-09-06 are the proof that
a gate can pass while a control is gone.

`machine/policy/security_surfaces.txt` is the declared list of files where that
distinction matters — the approval gate and its policy, the taint and trust modules,
the one taint-check site in `tools/_stubs.py`, `agents/tool_resolver.py`,
`engine/_discovery.py`, hai-context's `egress`/`scroll`/`cloud`/`ledger`/`auth`/`app`,
hai-senses' ingest and auth, hai-hands' blocklist and accessibility guard,
`machine/contracts/`, `background/trust.py` (where `TRUST_TABLE` sets the bar the
gateway lane runs at), and every repo's `.conductor-check` (a task that lowers its own
`FLOOR=` is this actor editing its own revert gate).

`machine/policy/security_surfaces.py` reports which of them a commit range touched:
`machine/policy/security_surfaces.py -C <repo> <before>..HEAD`, exit 1 when there is
something to surface. It is a report, not a gate — the point is that the change appears
in the batch report beside the evidence, not that it is forbidden. The conductor-side
wire-in is one line at `conductor.py:1078`, appending to the `extra` block that already
nests sub-lines under a task; that repo is not part of this composition and has not
been modified.

## The machine edge, measured 2026-09-08

Six Syncthing folders leave this box: `hai-os` (which contains EvolveJarvis and every
sidecar), `HAI`, `conductor`, `~/.claude`, `~/.levain`, `~/.config/nvim`. Two devices
are configured, `my-laptop` and one still carrying the default name
`new-device`.

What that settles, because the register was previously silent on it: the knowledge
vault (`~/Documents/vault`) is **not** in the Syncthing set — it crosses machines
through Obsidian's own sync service instead, which is a third party this document had
not named — and the transcript store is not either; it lives at
`~/.local/share/hai/context/transcripts.sqlite3` (`hai-context/src/hai_context/config.py:19`),
outside every synced folder. The imported-corpora question resolves the same way: the
raw exports sit in `~/whatsapp` and under the vault's `Data Mining/`, neither of which
Syncthing carries.

One store of the same class *is* in the set and is in no asset list: `~/.claude/projects`,
1.1 GB of verbatim assistant session transcripts, and `~/.levain` beside it. They hold
the same kind of material as the transcript store and inherit its properties.

The owner's position, recorded 2026-09-08: the second machine is his and the link
between them is not treated as a boundary, so these are register entries rather than
findings.

## A poisoned local model, measured 2026-10-22

A model file runs nothing by itself, but a backdoored or injected model can steer an
agent that has tools, and the agent does the sending (ProjectDiscovery's demonstration:
a trigger phrase made a fine-tuned Qwen 2.5 7B read `.env` and send it away, with clean
tool-call accuracy unchanged). The audit against that actor, layer by layer, is
`docs/plans/2026-10-22-local-model-hardening.md`; what it changed:

- **The file.** `model-backend.sh` pins each GGUF to an upstream revision and checks
  its sha256, and the llama.cpp release archive's, before use (F4).
- **The runner.** Both llama-server units ask a key of every caller but `/health` and
  `/v1/models` (`machine/boot/llama-key.sh`); before, any local process and any web page
  could call the model around hai-context's caps and ledger (F3). `POST /props` is
  refused, so a request cannot rewrite the chat template.
- **The network.** The cockpit's static server refuses a foreign `Host` and asks the
  cockpit token for the board snapshot (F2). The coding lane's omp sandbox has no
  network of its own; `machine/bench/bridge.py` carries hai-context's port and the
  gate's into it and nothing else (F1).

What stays open, by design or for want of a tool:

- **Interactive agents in the cockpit's terminals** (omp, Claude Code) run as the
  owner, with his home directory and the network. The owner supervises them and the
  gate asks at the `interactive` bar; only unattended runs are confined.
- **ActivityWatch's API has no authentication** (upstream's design). It refuses a
  foreign `Host`, so a web page cannot rebind to it, but any local process reads the
  full activity history.
- **The repository scout's install phase** (D.83) and the bench candidates have the
  internet, since package installs and the vendors' APIs need it. Since 2026-10-23 they
  get it through pasta's namespace with host loopback off, so ActivityWatch and the
  other loopback services are out of reach. Two things remain: the egress allowlist is
  not enforced (no proxy filters by host), and a service bound to every interface
  answers on the box's other addresses (measured: the Tailscale address reached
  `:3000` and `:22000`).
- **The llama.cpp build is b10853** (2026-08-31), behind loopback and the key. Moving
  it is a deliberate `HAI_LLAMA_BUILD` bump with its hash added to `model-backend.sh`.

## The command classifier and the coding agent, measured 2026-09-11

Everything in the section above turns on one function. `ApprovalGate` decides whether
to park a call by asking what class the call belongs to, and for a shell command that
answer comes from `classify_command`
(`EvolveJarvis/src/openjarvis/security/approval_policy.py:169`). It is the only place
in the composition that reads a command line and says what it does. This section
records how it works, what was wrong with it, what is now tested, and the one surface
that reaches it from outside the engine.

**The contract.** A command reduces to one of five classes — read, write, network,
install, destructive — ordered by `_RANK` (`:40`). `rank()` maps an unknown class to
`write`, so a name nobody anticipated is never cheaper than a write. A trust context
carries a bar, and `auto_approved` (`:388`) runs the call unasked when its class ranks
at or below that bar; everything above it parks for the owner. The bars are not
written by hand: `hai-os/background/trust.py` holds `TRUST_TABLE`, and `security_toml`
renders the `[security.approval_policy]` block the installer writes. Live today:
interactive `write`, autonomous `write`, headless `read`. `install` is the exception
to the ordering — it never auto-approves at any bar, and a remembered "always allow"
does not cover it either.

**Aggregation is by maximum, across every way a shell can hide a second command.**
`_split_segments` (`:126`) cuts the line on `|`, `||`, `&&`, `;`, newline and a
backgrounding `&`, and `classify_command` takes the highest class of the pieces. A
wrapper — `sudo`, `env`, `nohup`, `time`, `nice`, `ionice`, `timeout`, `xargs`,
`busybox`, `setsid`, `command`, `exec` and the rest of `_WRAPPERS` (`:80`) — is
unwrapped and the command inside it is classified instead. `sh -c`, `bash -c` and
`eval` classify their argument as a command in its own right, as does the body of a
`find -exec` clause.

**Four live auto-approve holes, found and closed 2026-09-11.** At the bar the box
actually runs, each of these classified low enough to run with nobody asked:

| Command | Classified | Should be |
|---|---|---|
| `bash -c 'cd /tmp; rm -rf *'` | write | destructive |
| `sudo -u root rm -rf /tmp/x` | write | destructive |
| `nice -n 10 rm -rf x` | write | destructive |
| `timeout -s KILL 5 rm -rf x` | write | destructive |
| `find . -exec sh -c "rm -rf /" \;` | read | destructive |

Two root causes, both single-point. The segment splitter was a regular expression over
the raw line, so a separator inside quotes cut the command in the wrong place and the
destructive half was never seen as a command; it is now a character scanner that
tracks quoting and escapes. And wrapper unwrapping passed everything after the wrapper
name to the classifier, so the wrapper's own options were read as the command —
`-n`, `-u root`, `-s KILL` — and the real command behind them was skipped.
`_strip_wrapper_options` (`:206`) now drops leading flags, consuming a value for the
flags that take one, per wrapper. A wrapper left with nothing but flags classifies as
`write` rather than as its default, because an unparsed line is not a safe line.

**The corpus is the check.** `EvolveJarvis/tests/security/test_classify_command_corpus.py`
holds 228 passing cases and 13 strict `xfail`s. The xfails are the point: each is a
command where this classifier still disagrees with what the field's parser-based
classifiers do, recorded rather than hidden, and strict so that fixing one without
moving it out of the list fails the suite. `curl … | sh` is among them, and it is
blocked on the `install` question (`hai-os/DECISIONS.md` D.16).

**What the classifier does not defend against.** It reads a command line; it does not
execute one. A command that computes itself defeats it — `echo <base64> | base64 -d |
sh` classifies as `write`, not `destructive`, because there is no destructive token to
read. That is a floor, not a catch: write is above the `read` bar the headless lane
runs at but at or below the bar the interactive and autonomous lanes run at, so on
this box such a command runs unasked. Closing it needs execution-time enforcement
(a syscall filter, a container) and not a better parser, and nothing here has one.

**The coding agent is the surface that reaches all of this from outside.** The surface
gateway's `/terminal` launches programs by key from `hai-surface/terminals.toml`, and
three of its seven entries are coding agents: `claude`, `omp` and `omp-hai`. (The
seventh, a login shell, is dropped from the table entirely unless
`HAI_TERMINAL_SHELL=1` is set in the gateway's own environment, so the standing
allowlist is six.) The boundary there is one bit at spawn time: the client names a
key, never a command line. After the program starts, what it may do
is governed by that program's own prompt and its own permission mode — which the owner
runs in bypass, deliberately, because the frontier models he drives are good enough for
it. The allowlist's own comment states the premise that makes a stolen token
survivable — "every other launcher above is a program that asks the owner before each
command" — and bypass mode is precisely the removal of that premise.

`omp` and `omp-hai` are the same binary with the same tools and the same reach; the
only difference between them is which model answers, and `omp-hai` is the local 4B one.
That is exactly the case where "the model is good enough to be trusted unasked" stops
holding, and it is the one that was running ungoverned.

`machine/policy/omp_hook.js` closes that without costing the terminal interface. omp's
hook API fires `tool_call` at argument-preparation time, before its own approval gate,
and a hook may return `{block, reason}`. The hook posts the proposed call to
`<HAI_POLICY_URL>/v1/policy/decide` with the composition's bearer token and acts on the
verdict: `allow` returns nothing and the call proceeds, `deny` blocks it with the
engine's own reason, and `ask` parks a real `PendingAction` in the engine and races a
poll of that row against a confirmation prompt in the terminal, writing a terminal
answer back through `/v1/approvals/<id>/approve|deny`. So the same queue the owner
already watches holds the coding agent's questions, whichever way he answers them. It
fails closed on nine paths, including a write-back that does not land: an answer the
engine never recorded is not an answer. The hook is pinned in the launcher's argv, so
the agent cannot drop its own gate — dropping it would mean editing `terminals.toml`,
which is the boundary itself.

**Switched on the same evening, after the API was closed.** The order mattered: a gate
in front of an API anything on the box can answer directly is an appearance of a control
and not a control, so D.17 had to be settled first. The owner settled it on 2026-09-12,
and three things landed together, because any one alone leaves the box refusing itself:

- `background/trust.py` writes `require_auth = true` and `policy_decide_endpoint = true`
  under `[security]`, for every dial. The fork's own defaults stay upstream's — flipping
  them there changes what a bare `create_app` does for every install, and 52 of upstream's
  own server tests with it — so the composition turns them on where it already turns on
  taint tracking and the approval bars.
- `hai-gateway.service` sets `OPENJARVIS_TOKEN_DIR` to `~/.config/hai/tokens`, so the
  engine has the per-principal store to check a caller against and records which principal
  answered an approval.
- `hai-surface.service` exports that sidecar's own secret as `HAI_SURFACE_UPSTREAM_KEY`.
  Its four call sites already sent a bearer whenever one was set; nothing had ever set it.

`HAI_POLICY_URL` is named in the launcher's own `env` block, beside the `--hook` argv it
belongs to.

**Measured after the restart, 2026-09-12.** `/v1/models` with no header answers 401, with
a wrong bearer 401, with the surface principal's token 200; `/health` stays 200 and the
surface gateway's own poll of `/v1/approvals/pending` answers 200. Against
`/v1/policy/decide` as that principal: `ls -la` allowed as read, `rm -rf /tmp/x` and
`nice -n 10 rm -rf /tmp/x` both parked as destructive above the autonomous bar — the
second being the wrapper case that classified as `write` this morning. Both probe rows
were denied afterwards, so the owner's queue holds nothing from this test.

## Sources read

- `EvolveJarvis` @ `3e850fd0` (2026-09-07), read-only:
  `src/openjarvis/security/{taint,trust,approval_gate,approval_policy,audit,scanner}.py`,
  `tools/{_stubs,mcp_adapter}.py`, `agents/{tool_resolver,executor,channel_agent}.py`,
  `system/{core,builder}.py`, `server/{channel_bridge,agent_manager_routes}.py`,
  `connectors/pipeline.py`, `cli/{ask,agent_cmd}.py`, `core/config.py`,
  `engine/_discovery.py`, `tests/tools/test_shell_exec.py`; commits `a54e37d2`,
  `85be823e`, `eeefe1af`, `3e850fd0`.
- `hai-context`: `README.md`, `src/hai_context/{egress,policy,cloud,ledger,auth,app,store,scroll,config}.py`.
- `hai-senses`: `README.md`, `src/hai_senses/{channel,triage,ingest,event,auth,config}.py`,
  `adapters/watchdog.py`.
- `hai-hands`: `README.md`, `src/hai_hands/{server,blocklist,a11y}.py`.
- `hai-os`: `DECISIONS.md`, `SYSTEM.md`, `RULES.md`, `README.md`, `PROGRESS.md`
  (2026-09-05 to 2026-09-07), `background/{README.md,trust.py,runner.py}`,
  `machine/contracts/test_approval_preset_reaches_the_gate.py`,
  `machine/install/install.sh`.
- 2026-09-11, for the classifier section:
  `EvolveJarvis/src/openjarvis/security/approval_policy.py` and
  `tests/security/test_classify_command_corpus.py` (228 passed, 13 xfailed),
  `EvolveJarvis/src/openjarvis/server/approval_routes.py`, `hai-os/background/trust.py`,
  `hai-os/machine/policy/{omp_hook.js,test_omp_hook.py}` (14 passed),
  `hai-os/hai-surface/terminals.toml`, `hai-os/machine/policy/classifier-survey.md`,
  and `hai-os/DECISIONS.md` D.15-D.17.
- Live state, 2026-09-07: `~/.openjarvis/config.toml`, and `systemctl --user`
  enabled/active state for `hai.target`, gateway, context and senses.
