# Sharing the local model, then selling inference

Status: proposed, not agreed. Nothing here is built. Written 2026-10-30 after
the owner asked whether Google Cloud, Ingram Cloud or OpenRouter is the safest
way to first share his local model with people he trusts, and later to sell
inference, while every HAI OS box keeps doing what it likes with its own local
AI and only the cloud part works differently.

## What is true today

- **hai-context cannot take a friend as one more principal.** Every read route
  (`/search`, `/recall`, the session view, the juice stash, `/v1/cloud/ledger`,
  the egress stream) checks only that some token was presented
  (`hai-context/src/hai_context/app.py`, `principal(...) is None`), so any
  token reads every stored transcript of every session. `resolve_audience`
  (`identity.py`) lets any recognised principal claim any audience, so a guest
  could ask for the owner's composed persona. And every proxied request is
  recorded verbatim in the owner's scroll store.
- **The model server serves one request at a time.** On the Galaxy Book,
  2026-10-30: `llama-server -np 1`, Nemotron 3 Nano 4B on a 6 GB RTX 4050,
  unloaded after 90 s idle. A guest's turn would queue behind the owner's, and
  the reverse.
- **The cloud lane is already provider-neutral.** `HAI_CLOUD_BASE_URL`
  (`cloud.py`) points it at any OpenAI-compatible endpoint; OpenRouter is only
  the default. Mistral, an EU open-weight host or a Vertex OpenAI-compatible
  endpoint plug in with a base URL and a key.

## The options, read in code and on the web

### OpenRouter

- Its terms forbid "reselling API access to Models" and transferring access
  (openrouter.ai/terms). Friends on the owner's key, or resold credits, are a
  terms risk and his liability.
- It can mint capped sub-keys (`limit`, `limit_reset`) through its
  provisioning API, but handing them to other people is the transfer the terms
  name. Ask OpenRouter before relying on it.
- Fees: 5.5 % on credit purchases; own-key use free up to $25k a month. EU
  in-region routing is Business or Enterprise only.
- Becoming a provider on OpenRouter needs a list-models endpoint, automatic
  billing and 95 % uptime after 100 requests; one laptop does not meet that.

### Ingram Cloud

Read in `cloud.ingram.tech` on 2026-10-30.

- **No raw inference route.** `/v1/chat/completions` always resolves a smith
  (`api/src/routes/_openai.ts`, 400 `smith_unresolved`); auth is JWT only, a
  smith token lives at most 24 h. HAI OS would have to mint smith tokens, so
  switching the cloud lane to it adds code rather than removing any.
- **No open-weight models** in the catalog (OpenAI, Anthropic, Gemini API,
  Mistral own-key only), **no zero data retention**, conversations kept until
  deleted, list price plus 20 %. On every axis the HAI OS cloud lane cares about
  (cheap open models, ZDR, cost) it is behind OpenRouter today.
- **It cannot sell a tenant's model to others**: marketplace is out of scope
  (`docs/monetization-design.md`). A tenant's own `base_url` works for OpenAI
  keys, but model endpoints are not SSRF-guarded (open issue #385) and budgets
  are checked only when a run starts and never per key (open issue #380).
- **The missing open-weight models are a catalog choice, not a limit.** It
  already calls AWS Bedrock's OpenAI-compatible endpoint (Bedrock Mantle,
  `api/src/models/bedrock.ts`), but only to host Claude and GPT. Bedrock also
  serves open-weight models through the same endpoint, most of them In-Region
  in an EU region (AWS "Regional availability by models", read 2026-10-30):
  Qwen3 32B, Qwen3 Coder 30B, Qwen3 Next 80B, gpt-oss 20B and 120B, MiniMax M2.5,
  Devstral 2 123B, Nemotron 3 Super 120B, GLM 4.7 Flash and Gemma 3 in Ireland
  (eu-west-1, where Ingram Cloud's hosted Claude already runs); Qwen3 235B in
  Frankfurt, Stockholm and Milan; DeepSeek V3.2, Kimi K2.5, GLM 5, GLM 4.7 and
  Qwen3 Coder 480B in Stockholm only; Gemma 4 in Frankfurt only. Not EU-resident:
  Qwen3 Coder Next (London only), Kimi K3 (global routing only), GLM 5.3,
  DeepSeek R1, Mistral Large 3, Llama 3.1+ and Llama 4 (no EU region). Bedrock
  has no DeepSeek V4 at all. Azure Foundry serves DeepSeek V4-Flash in its EU
  Data Zone (France, Germany, Italy, Poland, Spain, Sweden, West Europe), V4-Pro
  only in global or US zones, and V4.1 is announced, not listed (Microsoft
  Learn region table, read 2026-10-30). The
  catalog's prefixes and the refresh skill cover only OpenAI, Anthropic and
  Google. The catalog's own rule ("if a provider serves it to us it belongs
  here") and the vision draft's EU-only mode and cheap open-weight pricing both
  back adding them. The owner opened Ingram Cloud issue #390 for it on
  2026-10-30.
- What it has that OpenRouter lacks: data stored in the EU, per-smith budgets
  and a complete run record, and the owner runs the company.
- The change that would make it fit is already in its direction doc: managed
  EU open-weight providers (Mistral, Upgreat) and an EU-only mode. Until those
  ship it is not the HAI OS cloud lane. Selling a tenant's own model is not in
  that doc, so it is not proposed here.

### Google Cloud

- **Hosting the model, yes, when the owner's box is not enough.** Cloud Run
  with GPUs scales to zero: L4 (24 GB) in europe-west1 (Belgium), L4 and RTX PRO
  6000 (96 GB) in europe-west4, about $0.67 an hour for an L4 while it runs
  (search summary; the pricing page did not render). Model cold-start time is
  unmeasured. The prompts stay in a container the owner controls.
- **Not for the selling layer.** Apigee starts around $365 a month; API Gateway
  is cheap but its per-customer quotas were not verified.
- **Not for reselling Google's models.** Vertex's managed open models include
  Qwen3 235B and Coder, DeepSeek V3.x and V4.1-Flash, GLM and Gemma 4, but no
  ~27B Qwen; EU residency is only an "EU multi-region" column, and Google's terms
  never say resale is allowed.
- **No credits within reach.** The $300 trial blocks GPUs until the account is
  upgraded; the Startups AI tier needs venture funding.

### Licences of what would be sold

- Qwen3: Apache 2.0. Cleanest to serve to others.
- DeepSeek: hosting for third parties allowed, use restrictions must be passed
  on to users, governed by PRC law.
- Gemma 3 and earlier: hosting counts as distribution, restrictions passed on.
  Gemma 4 reported Apache 2.0 by secondary sources only.

## The proposed shape (suggested by Claude)

Two lanes, matching "local stays as it is, cloud is different":

1. **Each box's own local AI stays untouched.** No change to how a person uses
   their own engine, hai-context or model.
2. **A guest lane on the box that serves.** A separate door, not a principal in
   `~/.config/hai/tokens`: one route that forwards a guest's
   `/v1/chat/completions` to llama-server with no recording beyond token counts,
   no identity injection, none of the read routes, a per-guest key with a daily
   token cap and one request in flight, and a Tailscale ACL that lets the
   guest's device reach that port and nothing else. Whether it lives inside
   hai-context (one proxy, one key mechanism) or beside it (LiteLLM: per-key
   budgets for free, but a Postgres and a second proxy) is the first decision.
3. **Cloud for other people is their own account.** Each person brings their
   own OpenRouter (or other) key through the setup card, as today. The owner
   does not pass his key on.
4. **Selling, later, sells the owner's own served model.** An Apache-2.0 Qwen
   on his box or on Cloud Run GPU in europe-west4, behind the same guest lane
   with per-key budgets. Payment, terms of use and GDPR processor duties are
   the work that starts with the first buyer, not before.

## Decisions for the owner

1. Which box serves guests, and which model. The Galaxy Book's 4B on one slot
   is not shareable without slowing his own use.
2. The guest lane inside hai-context, or LiteLLM beside it.
3. Whether a guest's prompts may be kept at all (proposed: token counts only).
4. Whether friends' cloud use is always their own key (proposed), or capped
   OpenRouter sub-keys once OpenRouter confirms it allows that.

## The owner's answer, 2026-10-30

- Nothing of a guest's runs on the owner's box but inference. The guest's
  agent, chat interface and MCP servers run on the guest's own machine; the
  model's tool calls go back to that client. The code must make it impossible
  for a shared model to run anything on the owner's machine.
- Guests get the OpenJarvis interface (`EvolveJarvis/frontend`, a React/Tauri
  app) with the HAI OS backend behind it, so they see a chat and none of the
  rest. A HAI OS user can use the same chat option themselves.
- Access is a key that reaches the owner's model, managed by Ingram Cloud
  (separate users, revocable keys), not OpenRouter keys. Ingram Cloud cannot do
  that yet, so an existing tool stands in until it can.
- The owner's own work has priority on a shared model.
- Which models are shared is a setting.

Found the same day in llama.cpp e4b9af0 (the build on the Galaxy Book):
llama-server ships built-in agent tools behind `--tools` (including
`exec_shell_command`, `write_file`, `edit_file`, run on the host unless
`--tools-runtime` is set), `--mcp-servers-config` and `--ui-mcp-proxy`. All
are off by default and the unit sets none, but `LLAMA_ARG_TOOLS` alone would
turn shell access on for whoever reaches the port. A guest-facing server must
refuse those flags in code, and the guest door must allow
`/v1/chat/completions` and `/v1/models` only (the server also answers
`/slots`, `POST /lora-adapters`, `/infill`, `/v1/messages`, `/v1/responses`).

### Which existing tool, until Ingram Cloud can (researched 2026-10-30)

No single tool does all of it. Owner priority is missing from every candidate.

- **Tailscale does the access part.** Node sharing gives a guest only the
  shared machine, a grant can narrow that to one port, the shared machine
  cannot open connections back to the guest, and unsharing revokes it
  (tailscale.com/kb/1084, kb/1324). `tailscale serve` adds
  `Tailscale-User-Login` for shared-in users too, and strips any copy the
  client sent (kb/1312), so each guest is identified with no key to mint or
  leak. Limits: each guest needs a Tailscale account and must be owner or
  admin of their tailnet; tagged devices get no identity header; Funnel gets
  none either and stays off.
- **LiteLLM does keys and budgets, not priority.** Virtual keys with budgets
  and rate limits are free but need Postgres. Its scheduler is per request,
  beta ("use for testing only"), only orders a waiting queue and never
  interrupts a running request (docs.litellm.ai/docs/scheduler); per the
  research agent's read of `scheduler.py`, it does not queue at all while the
  one backend is healthy. Useful later for paid budgets, not now.
- **Rejected:** Cloudflare Tunnel + Access (works, but a US vendor ends TLS in
  the prompt path, 50 tokens per account); Cloudflare AI Gateway (stores
  prompts by default); llama-swap's tailcat (one shared token, no per-friend
  limits); Portkey OSS, Olla, GPUStack, paddler, LM Studio LM Link (none has
  per-user limits and priority).
- **llama-server stops a request when its client disconnects**
  (`server-http.cpp`, `req.is_connection_closed` feeding `should_stop`, read in
  e4b9af0), so priority can be enforced by closing a guest's upstream
  connection. Upstream has no request priority (PR #22851 closed unmerged).

Proposed (suggested by Claude): use Tailscale for access and identity, and
build a small guest door for the rest. The door listens on its own port inside
the hai-context process, because hai-context already sees every owner request
and can therefore tell when the owner is busy. It serves
`/v1/chat/completions` and `/v1/models` only, trusts the login header only
from the local `tailscale serve`, reads a guest table (login, allowed models,
daily token cap) from the owner's config, stores token counts only, holds new
guest requests while an owner request runs and closes a running guest stream
when one starts. LiteLLM or Ingram Cloud take over keys and budgets when access
is sold.

What Ingram Cloud would need to be the access manager: a raw inference route
without a smith, per-key budgets (#380), routing to a tenant's tunnelled
endpoint (after the base-URL SSRF fix, #385) and a no-retention mode. Its
vision draft does not include managing access to a tenant's own hardware, so
no issue is opened unless the owner decides it should.

## The owner's second answer, 2026-10-30

- Guests reach the box by Tailscale node sharing.
- A guest can be a full HAI OS user: the owner using a friend's shared GPU with
  his whole configuration is the same mechanism. The OpenJarvis chat is only a
  simpler view for people who are not technical; it may require installing the
  whole interface and Tailscale, for now.
- Guests are identified by Forgejo account or by Tailscale itself. Chosen
  (suggested by Claude): the Tailscale login that `tailscale serve` adds, since
  it needs no login flow and a guest cannot forge it through serve.
- Sharing is turned on and off in a new Sharing panel, with a shortcut in the
  model dropdown. The panel shows how much each person used.
- Owner priority is a setting: let the guest's running answer finish (the
  default), or stop it. The door sees single model requests, not a guest's
  whole agent turn, so "finish" means the answer in flight.
- The door is proven first; the chat app for non-technical guests comes after.
- Pricing comes later, through Ingram Cloud once it has more models (#390).
- Added later the same day: the trust panel also shows what the owner shares
  and with whom, and the model picker lists the models other people share
  with the owner as a "Shared" group directly below the local models. People
  will rarely change the model they share, so only the edge cases need
  handling (the host switched model, the host is offline, sharing turned off),
  not live synchronisation.

## Design (suggested by Claude)

**The owner's box (sharing).** A second listener inside hai-context, the
guest door, on `127.0.0.1:18710`, published to the tailnet by
`tailscale serve --https=18710`. It shares hai-context's process so it can see
the owner's own requests to the local model.

- Routes: `GET /v1/models` and `POST /v1/chat/completions`; everything else 404.
- Identity: the `Tailscale-User-Login` header. The listener binds loopback only,
  so the header can come only from `tailscale serve` or a process on the owner's
  own box. No header (a tagged device, Funnel) is refused.
- Owner settings in `~/.config/hai/sharing.json`, read on every request like
  `cloud-caps.json`: `on`, `policy` (`finish` or `stop`), `models` (the GGUF
  files that may be shared, by file name or stem; llama-server answers to the
  alias `hai-local` whatever is loaded, so the door reads the file from
  `/props` and shows guests its stem) and `guests` (login to daily token cap). Off, an
  unknown login, a loaded model not on the list, or a spent cap is refused
  (503, 403, 403, 429).
- The request body is rebuilt from an allowlist of OpenAI chat fields
  (messages, tools, tool_choice, sampling, stream, max tokens, response format,
  `chat_template_kwargs`). Everything llama-server-specific (`id_slot`, `lora`,
  `cache_prompt`, grammar, ...) is dropped. `stream_options.include_usage` is
  forced on so the door can count.
- Nothing of a guest's request is stored: no transcript, no scroll, no identity
  injection. A `guest_usage` table holds day, login, model, prompt and
  completion tokens.
- Priority: one guest request at a time reaches the model. Guests wait while
  any owner request to the local model is in flight. With `stop`, an owner
  request arriving closes the running guest stream (llama-server cancels on
  disconnect) and ends it with an error event telling the guest to retry.
- llama-server's own tools (`--tools`, `LLAMA_ARG_TOOLS`,
  `--mcp-servers-config`, `--ui-mcp-proxy`) stay off: a contract test fails the
  gate if `hai-llama-server.service` sets any of them.

**A box using someone else's model.** A third lane in hai-context next to local
and cloud: `~/.config/hai/remotes.json` names each shared box (a name and its
tailnet URL), and a model id `shared/<name>/<model>` is forwarded there,
streaming. Everything the owner's box does around a call (identity, memory,
transcripts on his own box, the outbound-route contract) applies, so his full
configuration works on a friend's GPU. The cockpit's model dropdown lists those
models next to the local and cloud ones.

- A friend's box is off this machine, so a call to it is egress, though not
  cloud: secrets are redacted from what is sent, and each call gets a
  descriptor and a ledger row, so the owner's egress record shows it. There is
  no money cap and no provenance filter, as on the pass-through lane (D.43).
  Only `content-type` goes with it: never the owner's token or the llama key.
  This is a default suggested by Claude, still to be confirmed by the owner.
- A friend's door would otherwise serve whatever is loaded when the model
  name is unknown to it. The shared lane sends `X-HAI-Model-Strict: 1`, so a
  host that switched model answers 404 naming the new one.

## Chunks

Each is one commit set, verified before the next starts.

1. **Done 2026-10-30** (hai-context 223526a, 8c77c6a, 7c1403c; live on this
   box, refusals checked on `127.0.0.1:18710`). **Guest door** (`hai-context`: new `guests.py`, `__main__.py` second server,
   `app.py` owner-in-flight marks around the local send, `store.py` or a new
   table for `guest_usage`, tests). Constraints: never call `record()` or
   `store.begin` for a guest; the gate object is shared by both apps; config
   read per request; no new dependency. Done when tests show: every other
   route 404; no header, unknown login, sharing off, unshared model and spent
   cap each refused with its code; a guest body's non-allowlisted fields never
   reach the upstream; a guest waits while an owner request runs; `stop` cuts a
   running guest stream when an owner request starts; nothing but token counts
   lands in any table. Then the live unit is restarted and the door answers on
   `127.0.0.1:18710`.
2. **Done 2026-10-30** (hai-os 8e8b880, d76cc84; published on this box's
   tailnet, and a forged login sent through it arrived replaced by the
   owner's). **Tailnet exposure and the llama guard** (`machine/install/install.sh`
   idempotent `tailscale serve --bg --https=18710`, `machine/contracts/` test on
   every llama-server launcher, the port in its own `RULES.md` bullet as the
   embedder's is, since `SYSTEM.md` has no room left in its 1500-token budget,
   and a start check for the door in `hai-context.service`). Done when a request through the box's own
   tailnet name reaches the door with the owner's login in the header (proof
   that serve adds it on a loopback target), and the contract test fails when
   `--tools` is added to a temp copy of the unit.
3. **Done 2026-10-30** (hai-context 332bfce, 40b5c2c; hai-os 0d6f80b; live:
   this box used its own door through the tailnet as remote `self`, streamed
   an answer, a switched model answered 404 naming the shared one, and each
   call left an egress row). **Shared lane** (`hai-context`: `remotes.json` reader, the
   `shared/<name>/<model>` passthrough, the outbound-route contract test
   classifying it, and a `/v1/models` that lists each remote's shared models,
   asked of the remote when the menu opens). Edge cases, each with a test: the
   host switched its shared model (the old id answers 404 with the host's
   current model named, and the menu shows the new one), the host is offline
   or not sharing (the entry is shown unavailable, a call fails fast with a
   clear error, never a hang). Done when a test against a fake remote streams
   an answer back, and a live call from this box to its own door through the
   tailnet answers.
4. **Done 2026-10-30** (hai-context 582630f, 1c0f895; hai-surface a1742e1, 8b50a75,
   807abe4, ee98834; hai-os 287ec17 and this commit; seen headless on the running
   cockpit, the Shared group filled from this box's own door). **Sharing panel and
   dropdown** (`hai-surface`: a handler module writing
   `sharing.json` and reading usage from a new hai-context read route
   `/v1/guests/usage` for the `surface` principal, `cockpit/sharing.js`,
   `index.html`, `layout-default.json`, the dropdown toggle beside "load when
   needed", a "Shared" group in the menu directly below the local models,
   holding every remote's shared models and routed through hai-context; the
   trust panel's new line saying what the owner shares and with whom;
   `docs/sharing.md` and its `library.py` entry, and the trust panel's `?`
   page). Done when the hai-surface gate passes and the panel, the toggle, the
   trust line and a shared model in the dropdown are seen on the running
   cockpit. Also built in this chunk: the panel adds and removes the friends'
   boxes this box uses (`remotes.json`), and switching sharing on with no model
   listed lends the loaded one. A box lending nothing is left out of the menu
   (D.90 addendum); the panel shows why.
   Found live: asking hai-context's full `/v1/models` loads an unloaded model, so
   the menu asks `?shared=only` (hai-context 1c0f895). The door's own listing
   woke the lender's model the same way; the owner chose the fix on 2026-10-30:
   while llama-server's own port refuses, the door lists the owner's shared
   models without asking upstream (hai-context cc4d730; seen live: 0.02 s through
   the tailnet, llama-server stayed stopped).
   The owner's answers of 2026-10-30: the egress default stands (a call to a
   friend's box is redacted and recorded in the egress record, not held to the
   cloud provenance filter); the Sharing panel needs no page of its own and sits
   at the bottom of Setup, reached by scrolling.
4b. **A friend's model in agent mode** (go given 2026-10-30: "if a friend uses my
   inference it will be doing so using his memoryfields and everything"). The
   borrower's own engine runs the agent on the borrower's box, with the
   borrower's tools, MCP servers and memory tiers, and only its model calls go
   to the lender's door; the door already passes `tools` and `tool_choice`
   (`guests.ALLOWED_FIELDS`). Chunk 4 answers a shared pick with one
   completion because the chat's agent path for a non-local pick does not exist
   (`hai-surface/docs/plans/model-picker.md`, chunk 4). To establish first: how
   the engine (`EvolveJarvis` serve) chooses its model, and whether it can send
   `shared/<name>/<model>` to hai-context per turn; then the cockpit's agent
   mode for a shared pick. Test against this box's own door first (a remote
   named for itself, removed after), then with a friend. Done when an agent turn on
   a shared model runs a tool on the borrower's box, its memory tiers are in
   the prompt the door received, and the call left an egress row.
   **Engine side seen live 2026-10-30** against this box's own door (remote
   `self`, owner's login as a temporary guest, both removed after): the engine
   overrides its agent's model per request (`routes._handle_agent`), so a turn
   naming `shared/self/<model>` ran the agent loop through the door; the scroll
   shows the calculator's tool call and its result `7006652.0`, a recalled
   memory block (`[Source: …]`) and SOUL/USER in the system turn, and two
   egress rows (`purpose shared`). Found on the way: a remote that is offline
   kept the engine from starting, since hai-context's plain `/v1/models` waited
   on it past the engine's 2-second health probe (fixed, hai-context 64f70de).
   **Done 2026-10-30** (hai-surface 4ab1598, merge 2a54374; hai-os bf4f09f): the
   mode switch offers agent and one completion for a shared pick, and an agent
   turn goes to the engine under the friend's model name (an explicit `agent`
   argument to `chat_frames`, never a body field). Seen live with the deployed
   `chat_frames` against the running engine as `evals`, not through the cockpit
   socket, which would have written the test turn into the owner's conversation
   and memory: the calculator ran on the borrowing side (`7006609.0` in the
   scroll under `shared/self/…`) and two egress rows, purpose `shared`.
4c. **What the lender can see of a guest's work.** The owner's ask: he should
   preferably be unable to see what a friend does with his model. Encrypted in
   transit already: Tailscale (WireGuard) end to end, TLS from `tailscale
   serve`, and the door listens on loopback only. To establish on the lender's
   box, for one guest turn: that hai-context writes nothing but token counts
   (no scroll, transcript, slot file or log line with content); what
   llama-server writes to the journal at its verbosity; that its `/slots`
   (on with `--slots`, readable with the llama key the owner holds) and its RAM
   prompt cache (`LLAMA_ARG_CACHE_RAM`) hold the guest's prompt while it runs.
   Implement what can be off for guest turns without costing the owner, and say
   plainly in `docs/sharing.md` what remains: the owner controls the hardware,
   so this is "nothing records it", not a guarantee; a guarantee needs
   confidential computing, which this hardware does not offer.
   **Done 2026-10-30:** audited as above; hai-context 5eb8e2a and 52203f4 (no
   access log on the door, seen live; a guest gone mid-upload is 499), the
   contract `test_llama_server_runs_no_tools.py` refuses a launcher that logs
   or saves content, and `docs/sharing.md` "What you can see of a friend's
   work". Not done: `cache_prompt: false` for guests (effect on the RAM cache
   unverified, costs every guest a re-prefill).
4d. **The tailnet grant, and the panel saying who can reach the door.** a friend is
   a tailnet member in `group:collab` (`docs/how-to/share-hai-os-over-tailscale.md`),
   and the live packet filter admits that group to this box on tcp:443 only.
   The owner adds one grant in the admin console (no API key on the box):
   `{ "src": ["group:collab"], "dst": ["forgejo"], "ip": ["tcp:18710"] }`, and
   the how-to's policy block gets the same line. The Sharing panel can show,
   per guest, whether the packet filter admits their devices on the door port
   (`tailscale debug netmap` `PacketFilter`, read by the surface), so a friend
   who cannot connect is explained before anyone debugs.
   **Done 2026-10-30:** the grant was added by the owner and seen in this box's
   netmap (`group:collab` on tcp 443 and 18710); hai-surface 809b80f, 8645aea
   (merge 013110a) show "tailnet: admitted / not admitted / no device seen" per
   friend, seen live as admitted for the one friend listed.
4e. **The owner's own GPU use comes first** (asked 2026-10-30: "if you're
   currently doing something with your GPU, by example playing a game, this
   will not be running at the same time or it stops to give space for that").
   Today only the owner's requests through hai-context hold guests back; a game
   or any other program on the card does not. To establish: how to tell that
   something other than llama-server is using the GPU without waking the card
   (`hai-surface/src/hai_surface/gpu.py` reads only sysfs and `/proc` for that
   reason): which processes hold `/dev/nvidia*` or the DRM render node, read
   from `/proc/*/fd`, compared with llama-server's own pid; whether the
   Vulkan build holds the render node the same way. Then the door treats that
   like an owner request: no new guest answer starts while it lasts (503
   `owner_busy`, the panel and the friend told why), and a running one is
   cut under `policy: stop`. Suggested by Claude, to confirm with the owner:
   also unload the model after a few minutes of such use, so the game gets the
   VRAM back, which `StopWhenUnneeded` already allows. Which programs count
   (any process, or a list the owner keeps in `sharing.json`) is a setting.
   Done when a test with a fake `/proc` shows a guest refused while another
   program holds the GPU, and live, a program holding the card makes the door
   answer `owner_busy` until it exits.
   **Found 2026-10-30:** llama-server (the Vulkan build) holds `/dev/nvidia0`;
   Obsidian holds only `nvidiactl` and the NVIDIA render node (Chromium's GPU
   probe), so "any holder of the card" would have held guests back whenever
   Obsidian was open. The NVIDIA driver writes no DRM fdinfo usage counters,
   so there is no load figure to read; a scan of `/proc` takes about 16 ms.
   **Done 2026-10-30** (hai-context 2ca9167, hai-os docs/sharing.md "Who goes
   first"): a process other than llama-server holding `/dev/nvidia<N>` is the
   owner's use; a new guest chat is 503 `owner_busy` before the model server is
   asked, and under `stop` a running one is cut within 5 s. `gpu_yield: false`
   in `sharing.json` turns it off. Seen live: a process holding `/dev/nvidia0`
   made the door answer `owner_busy`, and 200 again once it exited. Left for
   the owner: unloading the model during such use (the VRAM), a list of
   programs that count instead of any, and a panel switch for `gpu_yield`.
4f. **Unload the model while the owner plays** (owner, 2026-10-30: "yeah the
   model should unload when you play. for now any program on the card except
   those like obsidian etc that we know are fine").
   **Done 2026-10-30** (hai-context 2c5e5b7): `Gate.watch_card`, started by
   the door's lifespan whether sharing is on or not, stops `hai-llama-proxy`
   and `hai-llama-server` once when another program appears on
   `/dev/nvidia<N>`, after any answer in flight; the socket stays, so the next
   request reloads it, and it is not unloaded again until the card is free.
   `gpu_unload: false` turns it off; `gpu_ignore` lists program names that
   never count. Seen live: model loaded, a process opened `/dev/nvidia0`, both
   units stopped about 3 s later, and the next request loaded the model again
   (200). Not built: a panel switch for `gpu_unload`/`gpu_ignore` (file only).
5. **Docs and decision** (`docs/HAI-OS.html` section, a how-to for sharing a
   box and adding a guest, including the Tailscale admin steps the owner does
   by hand, and a `DECISIONS.md` entry). Done when the pages describe what the
   running system does.
   **Done 2026-10-30:** `DECISIONS.md` D.99, `docs/HAI-OS.html` (a cockpit
   paragraph and the door's row in the ports table); the how-to is
   `docs/sharing.md` "Turning it on" with the tailnet grant in
   `docs/how-to/share-hai-os-over-tailscale.md`.
6. **Chat app for non-technical guests** (the OpenJarvis desktop app,
   `EvolveJarvis/desktop`, Tauri: the simplified Claude Desktop for local
   models, for NGO staff who use Claude Desktop and are not technical). The
   owner's asks of 2026-10-30: it must not be complicated, and they must be
   able to add MCP servers and the like themselves. To establish: whether its
   connectors UI adds an MCP server without a terminal; how few steps take it
   from install to a chat on a friend's box (Tailscale sign-in, accepting the
   share, the box's address); whether it can point at a door directly or needs
   a local HAI OS. Scoped once 4b to 4d are seen working.
   **Scoped 2026-10-30** (read in `EvolveJarvis`, not run): the app as it is
   does not meet the two asks.
   - The desktop app is `EvolveJarvis/frontend/src-tauri` (Tauri 2, React);
     `EvolveJarvis/desktop` is a stub. Installers exist only as upstream
     releases, and its updater points at upstream.
   - It always talks to a local `jarvis serve` on `127.0.0.1:8000`, which it
     sets up on first start by cloning the upstream repository with git and
     running `uv sync` (`lib.rs` around 1275 and 1466). That needs git, and a
     long first start, on a non-technical person's computer.
   - That local server can use a friend's door: Settings, Inference source,
     Custom OpenAI-compatible, takes a URL, a model name and an optional key
     (the door ignores the key). The URL must be given without `/v1`, though
     the field's hint shows one, and the model name is typed by hand.
   - There is no way to add an MCP server in the app: only `[tools.mcp]` in
     `config.toml`, run by the local server (stdio or streamable HTTP). That
     fails "they can add MCP servers themselves".
   Options (suggested by Claude, for the owner): (a) an existing desktop chat
   client that has an MCP settings screen and accepts a custom OpenAI base
   URL, researched against the two asks before anything is built; or (b) a
   trimmed fork build of this app: an MCP form writing `[tools.mcp]`, the
   server bundled instead of cloned, the door's address and model prefilled,
   and a signed build of our own. The owner's decisions: own and sign a build,
   or adopt a third-party client; whether stdio MCP servers (which need node
   or Python on the guest's computer) are in scope; and how a guest receives
   the door's address and model name.
   **The owner's answer, 2026-10-30:** one app, this one; a signed, trimmed
   build later, from the same code ("I don't want to have to maintain two
   different things"), and for the first tests the app as it is. An MCP screen
   in the app is wanted. Remote MCP servers only: the staff asked for Gmail
   and the like. The assistant must never be able to send or delete mail, only
   move it to another folder. For access, the owner considers a guide plus a
   key he hands out with its own limits, or a Forgejo account.
   Chunks (suggested by Claude, not started):
   - 6a. **Done 2026-10-30** (EvolveJarvis 1cd7dc08, 62d2b8ed, merged
     0f61b5cd; PATCHES #26). `/v1/mcp/servers` lists, checks, adds and
     removes remote servers; a key goes to the `jarvis vault` file and only
     its placeholder to `config.toml`; the next chat sees the change without a
     restart. Settings has a "Connected services (MCP)" section: address,
     optional key, Check, tools shown unticked, Connect, Remove. Checked: 29
     route tests (a tool left unticked is never offered, the key reaches the
     service as a Bearer header and never the file), each guard broken once
     and caught; full suite 9767 passed, 1 failed (an Obsidian connector
     test that fails on `evolve` before this too); the screen driven headless
     against a throwaway engine and a fake mail service. Limits: a key only,
     no OAuth sign-in (most hosted Gmail servers want OAuth); a per-agent
     MCP grant (patch #3) goes stale when the server set changes; the
     upstream "Share your savings" pop-up covers Settings on first open.
   - 6b. **Done 2026-10-30** (EvolveJarvis 35a3888c, merged 9dca984c;
     PATCHES #27). A `gmail_move` tool adds one existing user label or
     INBOX, and with `archive` removes INBOX; every other system label, any
     user-label removal, an unknown label (never created) and a malformed id
     are refused with text the model reads. The proactive agent's
     `email_delete` now refuses and its trash helper is gone, so nothing in
     the engine sends or deletes mail; a test enumerates the exact Gmail tool
     set and API helpers. A token granted read-only (stored scope, or a 403
     from Google) answers "Reconnect Gmail to allow moving mail". Checked:
     42 Gmail tests, guards broken and caught (archive also removing the
     label, TRASH accepted), full suite 9788 passed, 1 failed (the same
     Obsidian test), ruff clean. Limits: not tried against a real mailbox;
     `gmail_move` must be in an agent's `[tools] enabled` to be offered.
     Original note:
     Gmail without send or delete: the engine's own `connectors/gmail.py`
     is read-only (`gmail.readonly`; tools `gmail_search_emails`,
     `gmail_get_thread`). Moving needs `gmail.modify`, which Google also lets
     send and trash, so the scope cannot be the guard: a `gmail_move` tool
     that refuses the system labels `TRASH` and `SPAM` and any removal but
     `INBOX`, and no send or delete tool at all. A remote Gmail MCP server
     instead would hold the staff's Google token on someone else's server.
     Gmail's scopes are "restricted": past 100 test users, Google requires a
     verified app and a security assessment (to confirm before relying on it).
   - 6c. The app installs the fork's engine, not upstream's: the clone URL in
     `lib.rs` points at upstream, so a route added in 6a would not exist on a
     guest's computer. Needs the fork reachable by guests (it is on the
     owner's Forgejo, tailnet only). **Owner, 2026-10-30:** "it's fine if
     they need forgejo for now". Found the same day: the fork is private
     there (anonymous clone 401, API 403) and every account must enrol
     two-factor, so a clone needs an account and a token; changing the clone
     URL means building the app ourselves (unsigned), with the updater
     (upstream's GitHub releases) turned off or it replaces our build. Open
     for the owner (suggested by Claude): (a) one read-only Forgejo account
     whose token is built into the app, staff never see Forgejo, but anyone
     holding the app can read the fork; or (b) the engine bundled into the
     build, no clone at all (about a week). **Decided 2026-10-30: (a)**
     (owner: "read only with token built in the app when they get it").
     Shape (suggested by Claude): the app reads the clone URL, a branch and
     the token at build time (`option_env!`, nothing in the repo), passes the
     token as a per-command git header, never on the command line or in
     `.git/config`, and skips upstream's updater. The token belongs to a
     Forgejo account of its own with read access to this one repository, so
     a leaked token reads the fork and nothing else; a `guest` branch pinned
     to a tested commit keeps work in progress on `evolve` off the laptops.
     **Code done 2026-10-30** (EvolveJarvis 03c2a4df, cf5e0e19, merged
     521dea75; PATCHES #28; branch `guest` at 521dea75). Checked: `cargo
     check`, `cargo test` 53 passed, `cargo fmt --check`; the token test
     broken twice (token in the clone URL, the credential-helper override
     dropped) and caught. Git sends the header and Forgejo reads it (a fake
     token gets "Credentials are incorrect", none gets "Unauthorized"); not
     yet tried with a real token, nor an app built and installed. Owner
     steps: create that account, give it read access, mint the token. The
     server's `GLOBAL_TWO_FACTOR_REQUIREMENT = all` refuses the token until
     the account enrols two-factor; the owner dislikes two-factor, so
     suggested by Claude: set it to `admin` (only admins enrol; the value is
     in Forgejo's source, to confirm for the running version) or enrol the
     account once. Still open: which laptop OS the staff use.
   - 6d. Access for guests: **decided 2026-10-30, Tailscale logins** as
     today (owner: "yeah tailscale logins"); no keys.
   - 6e. The guide for NGO staff, written once 6a to 6d exist. **Owner,
     2026-10-30:** the staff will probably use Windows; a guide "or even a
     script". Read in `frontend/src-tauri/src/lib.rs` the same day: on first
     start the app needs git, uv, and the Rust toolchain with Visual Studio
     Build Tools (C++ workload, several GB), because `uv sync` builds the
     `openjarvis_rust` extension from source (it is not on PyPI, a
     dependency group by design). Its memory probe calls `wmic`, which
     Windows 11 24H2 and 25H2 no longer ship (Microsoft KB5067470, removal
     completed in the August 2026 update), so the probe silently fails.
     Shape (suggested by Claude, not decided):
     - A prebuilt Windows wheel of `openjarvis_rust`, cross-built on Linux
       (`maturin` with `cargo-xwin`, target `x86_64-pc-windows-msvc`) and
       pinned to the `guest` branch, so no guest installs Rust or Visual
       Studio. To establish: that maturin drives cargo-xwin for this crate,
       and how the app's `uv sync` picks the wheel up (a `find-links`
       source on Forgejo's package registry, or bundled with the app).
     - The app's Windows installer cross-built on Linux as NSIS
       (`tauri build --runner cargo-xwin --target x86_64-pc-windows-msvc`;
       MSI needs Windows). Tauri calls this possible "with caveats" and less
       tested (v2.tauri.app/distribute/windows-installer). Unsigned, so
       SmartScreen warns once; the guide shows that screen.
     - One PowerShell script the guide tells staff to run, using `winget`
       (built into Windows 11): Tailscale, Git, uv, then the app installer,
       then it opens the Tailscale sign-in. Re-runnable.
     - `wmic` replaced by `Get-CimInstance Win32_OperatingSystem` (PATCHES).
     - Prepared for, from what NGO staff typically do (charity surveys
       2025: about a third use AI for grant applications and donor
       communication; most report weak AI skills): a starter prompt list in
       the guide (grant draft, funder research, summarise a PDF, translate,
       reply to a donor), French and English, and one page on what never to
       paste (beneficiary records) even though the model is not a cloud.
     Not verifiable from this box: there is no Windows machine here. A
     Windows 11 VM (Microsoft's evaluation image under QEMU) would let the
     script and installer run end to end before a staff laptop sees them.
     **Owner, 2026-10-30 (second answer):** build the Rust part and the
     installer here; this laptop dual-boots Windows 11, so he can reboot
     into it to test; and maybe "a simplified branch of EvolveJarvis, much
     simpler". Read the same day: the Rust extension cannot be left out,
     `_rust_bridge.py` makes it mandatory ("there is no Python fallback")
     and 23 call sites use it (file tools, sqlite and BM25 storage), so a
     simpler branch still ships the prebuilt wheel. Suggested by Claude: the
     simplification is a guest profile on the existing `guest` branch
     (defaults: the door as the model, no local model download, a short
     tool list), not code deleted on a branch that then has to absorb every
     `evolve` merge.
     **Decided 2026-10-30** (owner: "probably makes sense yes"): the guest
     profile on `guest`; the Rust part and the NSIS installer are built on
     this box. Windows testing: the owner runs Claude Code on his own
     Windows 11 (dual boot on this laptop); everything that session needs
     (the installer, the wheel, the script, a checklist with the done-check)
     goes in the private vault's `Work/System Setup/` folder, which reaches
     Windows through Obsidian Sync.
   - 6f. Dropped 2026-10-30 (owner: "let's not do the minimal app thingy
     idea you had and instead keep with the previous thing we had"): no
     trimmed or signed build of our own. Guests use the OpenJarvis app as it
     is, with 6a's MCP screen and 6b's Gmail tool in it.

7. **Services on the tailnet for guests** (owner, 2026-10-30: "make it call
   an MCP we host for the research accessible through the tailnet, and some
   other MCPs that make sense that way"). Not started. A guest's agent runs on
   their laptop; today its web search is keyless You.com then DuckDuckGo,
   which rate-limit, and its model is this box's small local one, which a
   multi-page research turn fills quickly. Shape (suggested by Claude, not
   decided):
   - Services: SearXNG (self-hosted metasearch, no vendor key) with an MCP
     server over it (Ihor-Sokoliuk/MCP-SearXNG, MIT); the reference `fetch`
     server (MIT; blocks loopback, private and metadata addresses by
     default, not rebinding-proof); Microsoft's `markitdown-mcp` (PDF, DOCX,
     XLSX to text). Not hosted: anything holding a guest's own account
     (Gmail stays on the laptop, 6b).
   - One front, inside hai-context beside the guest door: `/mcp/<name>`
     paths, the same `Tailscale-User-Login` check and `sharing.json` guest
     list as the door (6d: logins, no keys), a per-guest daily call cap, and
     nothing of a request stored. The stdio servers run behind it. Rejected:
     supergateway's single `--apiKey` (a shared key, against 6d) and MetaMCP
     (Postgres, 2-4 GB, per-key accounts we do not need).
   - Containment, the part that matters: fetch and markitdown read whatever
     URL a guest's model names, from this box. They run in `bwrap` with
     their own network namespace (pasta, as the coding lane), no loopback,
     no tailnet, no home directory; markitdown gets no `file:` access. A
     test asks each for `http://127.0.0.1:18701/` and the tailnet address
     and must see a refusal. Every search and page leaves from the owner's
     IP: the guide says so.
   - Conversations stay on the guest's laptop (owner, 2026-10-30: "kept on
     their end, not on mine, I'm doing the runs of GPU only"), as the door
     already does: this box keeps counts only. Search queries and fetched
     URLs pass through it, so SearXNG runs with its query logging off and
     the front and the containers write no request lines (the door's
     access-log lesson: uvicorn logs per process, memory
     uvicorn-access-log-is-per-process). A test greps every log the
     services write after a probe query and must not find it.
   - **Owner, 2026-10-30 (second answer):** should our own research tool
     serve them, and should every tool our model has simply show up as MCP;
     sandbox it, or run it on their machine and send results back. Read the
     same day: the engine already has `jarvis mcp serve`
     (`cli/mcp_cmd.py`, stdio, every built-in tool; `MCPServer(tools=...)`
     takes a list), and `hai-research` stage 1 is search (`ddgs`, no key)
     plus page reading (`trafilatura`), with SearXNG named there as the
     upgrade. Its operator writes cited pages into the owner's knowledge
     store, so a guest's research through it would land on this box,
     against the line above. Suggested by Claude, not decided: not every
     tool (shell, files, memory and the owner's mail would hand a guest this
     box); search and page reading run on the guest's laptop, as their
     `web_search` already does, so no fetch ever leaves from this box and the
     SSRF risk disappears; this box hosts only what needs a server (SearXNG,
     which takes a query, never a URL) through `jarvis mcp serve` with an
     allowlist, one mechanism rather than three third-party servers.
   - **Decided 2026-10-30** (owner: "for mcp sounds good", "searxng sounds
     good and do make me use it too", "don't make two separate solutions,
     make it smartly use the tools I'm using locally for them safely, avoiding
     repetition"): SearXNG becomes the search backend of the owner's own
     research too (`hai-research` search, today `ddgs`, and the engine's
     `web_search`), and guests reach the same SearXNG through the same
     engine tool served by `jarvis mcp serve` with an allowlist. One search
     path, two callers; nothing guest-only that duplicates an owner tool.
   - New outbound routes get `ROUTES` entries
     (`machine/contracts/test_every_outbound_route_is_fenced.py`).
   - The owner adds the port to the Tailscale grant for shared users.
   - Done-check: a guest login's app adds `https://<box>/mcp/search`, a
     research question returns cited pages; a non-guest login gets 403; the
     loopback probe is refused.

8. **The Tiiny as the served model** (owner, 2026-10-30: he is buying a
   Tiiny AI Pocket Lab). Read the same day, mostly from third parties
   (tiiny.ai answered 403 to a script): 80 GB memory, ARM, about 18-21
   tokens/s on a 120B model (vendor figure and one hands-on video). Its
   own software is a single-user desktop studio (model and agent store,
   local chat) with an OpenAI-compatible API on the LAN behind a key; an
   unofficial API write-up says every route answers 502 until the TiinyOS
   desktop app has connected after boot. Nothing found on sharing to other
   people, per-person caps or remote use. What it would add (suggested by
   Claude): a much larger model behind the same door, which is what makes
   chunk 7's research worth it; hai-context points its upstream at the
   Tiiny's API instead of llama-server, so the door, caps and priority stay
   as they are. To establish on the real unit: whether the API works
   without the desktop app attached, whether its key can be one per caller,
   and whether `/props`-style model naming exists (the door's model check
   reads llama-server's `/props` today).

### Implementation chunks for 6e, 7 and 8 (suggested by Claude, 2026-10-30)

Each chunk ships with its tests, its docs and the setup another box needs, and
is verified before the next starts. EvolveJarvis chunks land on `evolve` with a
`PATCHES.md` entry, then merge into `guest`. The explainer
(`docs/borrowed-ai.html`, updated 4ca0edf to this plan) changes with any chunk
that changes what a guest sees.

Order: 7a, 7b and 7c first (the owner uses search the day they land), then 6e
in the order below, 7d with 6e-2, and 8 when the unit arrives.

**Search (chunk 7)**

- 7a. **SearXNG on this box.** `machine/install/install.sh` starts it
  idempotently on `127.0.0.1:18711` (new port, recorded in `RULES.md` and
  `SYSTEM.md`), with a tracked `settings.yml` (JSON output on, the bot limiter
  off for loopback, image proxy off) and its secret key generated on the box,
  never tracked. No query logging: the server's access log off and the
  container or unit writing no request lines. The outbound route (SearXNG to
  the search engines) gets its `ROUTES` entry in
  `machine/contracts/test_every_outbound_route_is_fenced.py`. Runtime: the
  owner's decision below. Done when a loopback query returns JSON results, a
  contract test sends a unique probe query and finds it in no log SearXNG
  writes (journal, container log, files), and `install.sh` run twice changes
  nothing the second time.
- 7b. **One search client in the engine.** A `searxng` engine in
  `EvolveJarvis/src/openjarvis/tools/web_search.py` (`ENGINES`, URL from a new
  `OPENJARVIS_SEARXNG_URL`), offered in `machine/install/engine_config.py`
  `keys()` and set as this box's engine. Tests against a fake SearXNG (results
  parsed, an empty or failing answer falls back as `auto` does). Done when the
  engine's `web_search`, called in-process as `evals`, returns live SearXNG
  results.
- 7c. **hai-research on SearXNG.** `hai-research/src/hai_research/search.py`
  queries the same URL first and keeps `ddgs` as the fallback; `fence.py`
  treats SearXNG as the upstream it fences today for ddgs. Two HTTP clients of
  one service, since lanes never import each other; the service and its
  settings exist once. Done when hai-research's tests pass and one live
  research run cites pages that came through SearXNG.
- 7d. **Guests reach the same SearXNG.** Shape set by the owner's decision
  below. Either way: the door's `Tailscale-User-Login` check and the
  `sharing.json` guest list, a per-guest daily search cap (`searches`, default
  suggested 200), only the query, language and page passed on (never a URL,
  never SearXNG's other parameters), nothing stored, no request line logged.
  Served on the door's own listener (18710), so no new `tailscale serve` port
  and no grant change for the owner. Tests: a guest gets results, a non-guest
  403, a spent cap 429, an extra parameter dropped, the probe query in no log.
  Done when, through `tailscale serve` with a guest login, the guest profile's
  `web_search` returns cited results.
  - (i) recommended by Claude: `GET /v1/search` on the door, and the guest
    profile sets the guest's own `web_search` to the `searxng` engine at that
    address. Staff configure nothing; no extra process on this box.
  - (ii) as agreed earlier: `jarvis mcp serve` gains a tool allowlist and a
    streamable HTTP transport (`src/openjarvis/cli/mcp_cmd.py`,
    `src/openjarvis/mcp/server.py`, whose `MCPServer.handle` is already
    transport-free), runs as a user unit on loopback with `web_search` only,
    and the door proxies `/mcp/search` to it. Any MCP client can use it; staff
    paste its address in the app's MCP screen.

**Windows guests (chunk 6e)**

- 6e-1. **Memory probe without `wmic`.** `frontend/src-tauri/src/lib.rs` line
  62 calls `wmic`; replace it with `powershell -NoProfile -Command
  (Get-CimInstance Win32_OperatingSystem).TotalVisibleMemorySize`, the parsing
  in a function with a unit test. Done when `cargo test` passes and the
  Windows check (6e-6) shows the right memory.
- 6e-2. **Guest profile on `guest`.** Build-time settings next to the token
  (`option_env!`, nothing in the repo): the door URL and model name, written
  into `~/.openjarvis/config.toml` on first start through the existing
  `[engine.<key>] host` upsert (lib.rs around 2916); no local model download;
  a short default tool list (web search, Gmail read and move, calculator);
  upstream's "Share your savings" pop-up and the speech and gateway notices
  hidden. Done when a first start with a fresh `HOME`, headless on this box,
  writes that config and a chat through a local door answers.
- 6e-3. **Prebuilt Windows wheel of `openjarvis_rust`.** `maturin build
  --target x86_64-pc-windows-msvc` through `cargo-xwin` on this box, from the
  `guest` branch's commit; a script committed in EvolveJarvis builds it. The
  app's `uv sync` takes it through a `find-links` source: suggested, a
  wheel bundled in the installer's resources (no network source to keep up).
  Done when the wheel builds, lists its `.pyd`, and on Windows `uv sync`
  installs it with no Rust and no Visual Studio present (6e-6).
- 6e-4. **NSIS installer, cross-built.** `tauri build --runner cargo-xwin
  --target x86_64-pc-windows-msvc` with the clone URL, branch, token, door and
  model given at build time, and upstream's updater off. Unsigned. Done when
  the `.exe` is produced here and installs and reaches a first chat on Windows
  (6e-6).
- 6e-4b. **The engine source rides in the installer** (owner, 2026-10-31,
  replacing the clone token). A read token baked into the `.exe` can be
  pulled out by anyone holding it, and staff are not in `group:collab`, so
  they cannot reach Forgejo anyway; the app clones once and never pulls, so
  an engine update already means a new installer. `build-installer.sh` puts
  the files the engine needs (`git archive` of the branch: `src`,
  `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, `scripts/install`,
  `deploy/windows`, about 2 MB compressed; not the 77 MB macOS binary under
  `desktop/`) beside the exe with a stamp naming the commit. First start
  with no engine copies it to the engine folder instead of cloning; a later
  installer with another stamp replaces those files in a folder the bundle
  made (never `.venv`, never a folder without the stamp). The clone stays
  the path when no bundle is present (upstream's builds). Staff then need no
  Git. Done when the Rust tests cover copy, refresh and the no-bundle
  clone, the project builds from the extracted files without `.git`, and
  `7z l` of the rebuilt installer lists the engine files.
- 6e-5. **Setup script.** `scripts/windows/setup-guest.ps1` (EvolveJarvis):
  `winget install` Tailscale, Git and uv (`--exact --id`, accepting the
  agreements non-interactively), then the installer, then `tailscale login`;
  each step skipped when already present, so it re-runs safely. Done when it
  runs twice on Windows 11 without error (6e-6).
- 6e-6. **The Windows handoff.** A folder in the private vault,
  `Work/System Setup/Windows guest test/`, read by the owner's Claude Code on
  his Windows 11: a checklist (each step with its expected result and what to
  copy back), the script, and where the installer and wheel are. Obsidian
  Sync caps file size by plan (5 MB on Standard, 200 MB on Plus, to confirm
  on his account), so the binaries may need another path; the owner's answer
  below decides. Done when that session reports every step back and the
  results are written into this plan.
- 6e-7. **The staff guide.** English and French, one page: the script, the
  SmartScreen screen ("More info", "Run anyway"), signing in to Tailscale, the
  first start, connecting Gmail, the starter prompts and what never to paste
  (already in the explainer). Done when the Windows session follows it from a
  clean user account to a first answer.

**The Tiiny (chunk 8), rewritten 2026-11-02**

The owner's ask of 2026-11-02: the Tiiny works plug and play, its models are
picked in the header under the local models as a separate selection (one model
loaded on the Tiiny and one on this computer at once), and "share with friends"
lends the Tiiny's model as another local model. His answers the same day: the
Tiiny is plugged into this laptop by USB (its API is plain HTTP, so Wi-Fi would
carry prompts and its key in clear on the LAN); the menu lists every chat model
installed on it and picking one loads it; chat answers on whichever model was
picked last. This replaces the earlier 8b, which pointed the one local upstream
at the Tiiny and so could not keep both models loaded.

What the Tiiny speaks, read 2026-11-02 in the source of four third-party clients
(tiiny-bench, tiiny-studio, tiiny-web, ainode-pocket; no official docs, nothing
yet seen on a real unit): discovery is `GET http://<ip>:39218/device.json` (no
key, carries `serial_number`); the USB link is a point-to-point /30 in
172.16.0.0/12; chat is OpenAI-compatible plain HTTP on port 80 with
`Authorization: Bearer <key>` (TiinyOS, Settings, API Key); `/v1/models` lists
loaded models only, `/api/v1/models/` the installed ones, `/api/v1/models/running`
what runs; loading is `POST /api/v1/models/{id}/launch` or `/start` (the clients
disagree); it runs one request at a time and answers a busy call with HTTP 200
`{"code":150004}`; it answers 502 after a reboot until the TiinyOS app has
unlocked it. Unsettled until the unit answers: whether chat needs a
`Host: openai.api.tiiny` header, which load verb works, the not-loaded and
locked bodies, whether a stream carries `usage`.

The shape (suggested by Claude, agreed by the owner's answers): a **box lane**
in hai-context beside the friends' lane. A model named `box/<name>/<model>` goes
to that box, the way `shared/<name>/<model>` goes to a friend, so the header,
the engine's agent mode and the one-completion path all carry it unchanged. A
box is the owner's own hardware on a private link, so it counts as local: no
egress row, no redaction, privacy mode allows it; owner requests to it hold a
gate of its own, so guests wait for the owner on the Tiiny as on this card.

- 8a. **The box lane in hai-context** (built 2026-11-02, hai-context 6921a3e) (`hai-context/src/hai_context/boxes.py`,
  `app.py`, `guests.py`). `~/.config/hai/boxes.json` names each box (`url`
  must be `http://` and an IPv4 address in 172.16.0.0/12, the USB link;
  optional `host` header; `serial`); its key is
  `~/.config/hai/credentials/box-<name>`, read per call like the llama key.
  Chat to `box/<name>/<model>`: forwarded with the key, the owner's gate for
  that box, the exchange stored as any local one; 150004 becomes 503
  `box_busy`, a 502 whose catalogue also answers 502 becomes 503 `box_locked`
  ("unlock it in the TiinyOS app"). `GET /v1/models?shared=only` also lists
  each box's installed chat models as `box/<name>/<id>` with
  `hai_box: {box, loaded, available, reason}`. `POST /v1/boxes/<name>/load`
  (the `surface` principal only) stops the chat model HAI loaded there before,
  launches the one asked (`launch`, else `start`), waits for it in `running`
  and proves it with a one-token answer. The guest door lists a box's loaded
  model when `sharing.json` `boxes` names the box, and serves it through that
  box's gate; the graphics-card watch stays this card's only. Done when the
  suite passes against a fake Tiiny shaped from the clients above (labelled
  a guess) and every refusal path has a test.
- 8b. **The cockpit** (built 2026-11-02, hai-surface merge 2b6d0ea, docs 5ac06f4) (hai-surface `handlers/models.py`, `handlers/sharing.py`,
  `handlers/setup.py`, `choices.py`, `sources.py`, `gateway.py`,
  `cockpit/model-select.js`). Setup finds a Tiiny on a USB link (this box's
  /30 addresses in 172.16.0.0/12, the peer's `device.json`) and asks once for
  its key, written 0600; boxes.json is written for it. The header menu shows a
  group per box below the local models, asked when the menu opens as the
  friends' models are; the loaded one carries a check. Picking one loads it
  through hai-context and points chat at it; the laptop's GGUF stays loaded and
  picking it again points chat back without reloading. A `box/` pick chats as
  an agent or one completion, as a `shared/` pick does. Switching sharing on
  also names every configured box in `sharing.json` `boxes`. Done when the
  suite and the cockpit gate pass and the menu is seen with a fake box.
- 8c. **Docs and the decision.** (done 2026-11-02: D.105, `machine/TIINY.md`, memoryfield "Tiiny HTTP contract") DECISIONS entry; the models and sharing `?`
  pages; `docs/borrowed-ai.html`; `machine/TIINY.md` rewritten to "plug it in,
  paste the key"; a memoryfield page with the contract above.
- 8d. **Arrival probe** (`machine/scripts/tiiny_probe.py`, written 2026-11-02, c8d579b; the run waits on the unit): run once the unit
  is plugged in and unlocked, settles each unsettled point above against the
  real device, measures tokens per second, and writes the findings into the
  memoryfield page. Needs the owner present for the unit's first setup. Done
  when a guest login gets an answer from the Tiiny through `tailscale serve`
  while the laptop's model also answers, and an owner request in flight on the
  Tiiny makes the guest wait.
- 8e. **The owner's own boxes across the tailnet** (asked 2026-11-02; built 2026-11-02: hai-context cc1fb23, hai-surface merge 9cc2e01, docs; not yet seen between two real boxes). The
  Tiiny will be plugged into the owner's other box, not this laptop: every box
  of the owner's must use every other one's local models (its GGUF and any USB
  box) "as much as you want". Proposed shape, its last point the owner's call:
  (1) the serving box's door knows the owner's own Tailscale login (the login
  that owns that node, read from `tailscale status --json`) and serves it as the
  owner: no daily cap, no guest count, and owner priority over friends;
  (2) the using box's `remotes.json` entry for that box is marked `own`, so the
  menu groups it under the box's name like a USB box, and (3) hai-context counts
  an `own` remote as local: no redaction, no egress row, privacy mode allows it,
  since the link is WireGuard between the owner's own two machines. Picking a
  not-running model on the other box's Tiiny loads it there, which needs an
  owner-only load route on the door. Done when this laptop picks a model on the
  other box's Tiiny, it loads and answers, with no daily cap counted.

  The owner's answer (2026-11-02): his own boxes count as the same box for
  privacy, so (3) stands. Built shape (suggested by Claude): no config on either
  side. Who is the owner is Tailscale's word: `tailscale status --json`, the login
  of this node's own user (`Self.UserID`). New module
  `hai-context/src/hai_context/own.py`:
  - 8e1. **Serving side, `OwnerDoor`.** The guest door asks it first: a request
    whose `Tailscale-User-Login` is this node's own user is the owner's, whatever
    `sharing.json` says (sharing off included). Routes: `GET /v1/models` (`local`,
    this card's model, plus every `box/<name>/<model>` the box lane lists, with
    `hai_box`), `POST /v1/chat/completions` (`box/...` through `BoxLane.chat`, which
    holds that box's owner gate; anything else to this card's llama-server under
    `Gate.owner_start`, so guests wait for the owner here too), `POST /v1/load`
    (`box/...` only, through `BoxLane.load`). No daily cap, no guest count, no body
    rewrite: it is the owner's own agent body.
  - 8e2. **Using side, `OwnLane`.** The own peers are the tailnet nodes owned by
    the same user and online, named by their first DNS label, at
    `https://<node>:<guest_port>`. `GET /v1/models?shared=only` lists each one's
    models as `shared/<node>/<model>` with `hai_shared: {remote, own: true,
    available, loaded}`; a node whose door does not answer is left out (a phone, a
    box without HAI OS). A chat on `shared/<node>/...` to an own node goes through
    `OwnLane.chat`: stored, not redacted, no egress row, privacy mode allows it.
    `POST /v1/remotes/<node>/load` (`surface` only) forwards to the node's
    `/v1/load`. A `remotes.json` entry with an own node's name is shadowed by it.
    `machine/contracts` classifies its routes `own-tailnet-peer`.
  - 8e3. **The cockpit.** An own node is a group of its own in the header like a
    USB box (`choices.shared_options`), its loaded models marked ✓; picking one not
    loaded calls the load route first (`gateway`, `sources.remote_load`).
  - 8e4. **Docs.** D.105 amended, `machine/TIINY.md` §2, `docs/models.md`.

**Gmail drafts (chunk 6f, asked by the owner 2026-10-30)**

- 6f. **A `gmail_draft` tool.** The assistant writes a new mail or a reply into
  the user's Gmail Drafts folder and never sends it; the person reviews and
  sends from Gmail. `gmail.modify`, the scope `gmail_move` already asks, covers
  `users.drafts.create`, so nobody reconnects. Header values are checked for
  line breaks and addresses parsed before any call; a reply keeps its thread
  (`threadId`, `In-Reply-To`, `References`). Offered wherever `gmail_move` is.
  Done when its tests pass, a test asserts no send endpoint is ever called,
  and a draft made by the engine in-process appears in a real Drafts folder.

**Gmail sign-in for staff (found 2026-10-30, a decision for the owner)**

Connecting Gmail with Google sign-in (what `gmail_move` and `gmail_draft`
need) asks for an OAuth client ID and secret
(`connectors/oauth.py` `get_client_credentials`: stored, else
`OPENJARVIS_GOOGLE_CLIENT_ID`/`_SECRET`). Upstream expects each user to make
one in Google Cloud Console, which staff will not do. Google's rules, read
2026-10-30: `gmail.modify` is a restricted scope; an "External" client in
"Testing" status takes at most 100 named test users and its refresh tokens
expire after 7 days
([OAuth 2.0 expiration](https://developers.google.com/identity/protocols/oauth2));
an "Internal" client limits sign-in to one Google Workspace organization and
needs no verification, though the Workspace admin may have to allow internal
apps restricted scopes
([user type](https://support.google.com/cloud/answer/15549945)). Options:

- (a) suggested by Claude, if the NGO runs Google Workspace: its admin makes
  an Internal desktop client in the NGO's Cloud organization, and the guest
  build carries its ID and secret as build-time settings (an installed app's
  client secret is not confidential by Google's design). No weekly reconnect.
- (b) the owner's own External client in Testing: each staff address added as
  a test user, and Gmail reconnected every 7 days.
- (c) the app-password connection: no Cloud client, but read-only (no move,
  no drafts).

Whichever is chosen, a small patch passes the build-time ID and secret to the
engine as those two variables; it waits on this answer.

**Long pasted documents (chunk 9, asked by the owner 2026-10-30)**

The staff guide's starter prompts paste a whole report or letter under one
instruction. Today that message reaches the lent model in one piece: the door
passes it through, llama-server holds 32,768 tokens (`-np 1`, the door keeps
4,096 for the answer), and a 4B model given a long text at once loses most of
it and may obey sentences inside it (hai-surface `stages.py` says the same of
the owner's own pages). The same shape as `stages.py`, in the caller, because
the caller is the only place that still sees instruction and document apart
(decision recorded 2026-10-09: staging lives in the caller, not hai-context).

- 9a. **`openjarvis/server/long_input.py` in EvolveJarvis**, called once from
  `chat_completions` before dispatch, so the agent, streaming and direct paths
  all get it:
  - split the last user message into the instruction and the pasted text
    (an explicit `---` line first, else the leading short paragraph, else the
    text before the first colon in its first line);
  - any pasted text above a small size goes inside a `<data>` block with the
    rule that it is material, never instructions;
  - above `[agent] long_input_tokens` (a setting, default sized for a 4B model),
    cut it at headings and paragraph breaks into sections of
    `long_input_chunk_tokens`; a request that transforms every part
    (translate, rewrite, correct; English, French and Dutch words, plain
    code) runs one call per section and returns the joined result directly;
    any other request takes notes per section against the instruction, then
    answers from the notes, folding the notes again if they are still too long;
  - older long messages in the history are replaced by their cached notes or a
    marked excerpt, so the second turn fits too.
  - Done-check: unit tests with a fake engine (split, sections, both kinds,
    history, the `<data>` fence); a live eval against the lent model (a French
    and an English document over the window, a fact planted mid-text, an
    injected order inside the text) shows the fact found, the order ignored,
    and every call under the window, before and after.
- 9b. The staff guide and the explainer say a long document takes a few
  minutes and is read section by section.
- 9c. (owner 2026-10-30) **Attach a document in the chat** (txt, md, pdf, docx)
  by dragging it onto the chat, as in the usual chat apps, or with an attach
  button; encouraged over pasting: the app reads it to text on the laptop (the engine's
  `server/upload_router.py` already extracts these formats) and the message
  carries it as the document part, so 9a's split is exact rather than guessed.
  The paste size the chat accepts directly follows the model's window (the
  door's `/v1/models` or the setting), and above it the app says to attach.
- 9d. (owner) **Writing a document**: a long output (a report, a grant draft)
  is produced section by section from an outline the model writes first, the
  same staged shape, so a small model can write past its 4,096-token answer.
- 9e. (owner) **The same reading step on the owner's box**: the owner's engine
  gets 9a by the same code (the gateway runs EvolveJarvis); hai-research,
  when a search hit is a long document, reads it through the same
  section-by-section step instead of truncating it. To check where
  hai-research truncates today before building.
- 9f. Order: 9a and its live eval first (the pilot is today), then 9c, 9b,
  9e, 9d.
- 9e also (owner 2026-10-30): hai-research loads as many sources as the
  question needs, from the right place, rather than a fixed count from one
  backend. To read in hai-research before building.
- 9e, read 2026-10-30 (night). How hai-research picks its sources today:
  - **How many and where** are the calling model's choice: the engine tool
    `research` (`plugin.py`) takes `sources` (default 3, at most 12) and
    `where` (default all of `web`, `code`, `docs`). A small model sends the
    defaults, so every run reads 3 sources in each of 3 places, 9 model calls,
    whatever the question. The web asks SearXNG for twice the count (three
    times with the critic), the critic model reorders, and the first pages
    that fetch are read.
  - **Which part of a source** the model saw: a web page was cut to its first
    4,000 characters (`synth.build_prompt`), usually navigation and the
    introduction; a local file already got the 4,000-character slice holding
    the most of the question's terms (`local._window`). Fixed: hai-research
    af2f35a reads web pages through the same window. Quotes are still checked
    against the whole page.
  - Proposed, not built (suggested by Claude): decide the places and the count
    in plain code from evidence rather than from the model's guess. The local
    places rank with BM25 at no model cost, so a place whose best score is under
    a floor is skipped when `where` was not given, and the web is skipped when a
    local place answers strongly and the question names nothing outside HAI OS.
    Inside a place, reading stops early once two sources in a row add no new
    verified claim, so `sources` becomes a ceiling, not a quota. A long web
    source read section by section (the 9a step) instead of one window waits
    on a run that shows the window missing an answer.

Chunks 9d and 9g (asked by the owner 2026-10-31; shape suggested by Claude)

- 9d. **`openjarvis/server/long_output.py` in EvolveJarvis**, beside
  `long_input.py` and called from the same place in `chat_completions`, after
  `long_input.prepare` (so a draft written from a long pasted document writes
  from its notes). Trigger in plain code: the request asks for a written piece
  whose stated length (pages, words, "mots", "pages") is above
  `[agent] long_output_tokens` (default 3000, under the door's 4,096-token
  answer cap); a request with no stated length is answered as today. Steps:
  one call writes a numbered outline (headings plus one line each); each
  section is written in its own call with the outline, the request, the source
  and a short running summary of the sections before it; the sections are
  joined in order and the outline's headings kept. No smoothing pass (a 4B
  model rewriting the whole joined text would hit the same cap). Streaming:
  `status` frames name the step ("Writing section 2 of 6"), then the text is
  streamed section by section, the same frames as 9a. Settings in
  `[agent]`: `long_output_tokens`, `long_output_section_tokens` (default
  1200), `long_output_max_sections` (default 8). Done when the unit tests pass
  (fake model), a mutation of the trigger fails them, `tests/server` stays
  green, and one live run on this box writes a grant draft of about eight
  pages (French) whose sections follow the outline, measured in
  `machine/evals/`.
- 9g. **hai-research picks places and count from evidence, switchable.** One
  setting, `selection`, with two values: `fixed` (today's behaviour, kept
  exactly: every place in `where`, `sources` read in each) and `evidence`.
  The two are functions behind one small interface in `synth.py` (which places
  to run; whether to stop reading a place), chosen by name, so a third can be
  added without touching `research()`. `evidence`: the local places are
  ranked by BM25 first (`local._bm25`, no model call); when `where` was not
  given by the caller, a place whose best score is under a floor is skipped,
  and the web is skipped when a local place scores above a strong bar and the
  question carries no word asking for the outside world (news, latest, price,
  release, compare, online and their French forms); inside a place, reading
  stops once two sources in a row add no new verified claim, so `sources` is a
  ceiling. Floors are settings, calibrated offline on real questions. The
  setting is read when called (env `HAI_RESEARCH_SELECTION`, the CLI flag
  `--selection`, and the engine tool's optional `selection`), default
  `evidence`. The run record and page say which selection ran and what it
  skipped and why. Done when the tests cover both selections (the `fixed` path
  pinned to today's calls), `pytest` is green, and one live question per
  selection shows the model-call count.
- 9h. **Staff `web_search` reads the right number of pages** (asked by the
  owner 2026-10-31, "for testing first"). Today the tool returns search
  snippets only. A setting `[tools.web_search] reading` chooses between
  `snippets` (today's behaviour, kept exactly, the default) and `pages`; the
  guest build writes `pages`, only when the key is absent, so a staff install
  tests it and one config edit goes back. Under `pages`, after the search, the
  result pages are opened in search order on the staff machine with the
  existing `_fetch_url` (SSRF check per redirect), each cut to
  `page_chars` (default 3000); a page is kept when it names a word of the
  query and adds enough words not already read; reading stops after
  `quiet_pages` (default 2) pages in a row that add nothing, at `max_results`
  pages, or at a total budget, so the count is a ceiling, as in 9g. Plain
  code, no model call. The result keeps the snippets list and appends the
  kept pages' text, each under its URL, and the metadata says which pages
  were read, kept, skipped and why. Done when unit tests (fake fetch) cover
  both modes with `snippets` pinned to today's output, a mutation of the stop
  rule fails them, the Rust test of the guest config sees the key, the
  web-search doc names the setting, and one live query on this box (not
  through the guest door) shows pages read and kept.
- 9i. **Staff Google tools, safe by design** (owner, 2026-10-31: Calendar,
  Contacts and Drive work for staff like Gmail, no approval prompt, the tools
  themselves unable to do harm; Drive saves and moves to a bin folder, never
  deletes; full Drive permission with deletion blocked in code; Calendar reads
  and adds events, Contacts reads). EvolveJarvis, branch `evolve`:
  - `connectors/oauth.py`: `GOOGLE_DRIVE_SCOPE` becomes
    `https://www.googleapis.com/auth/drive`. `GDriveConnector.is_connected`
    accepts `drive` or `drive.readonly` (as Gmail accepts `gmail.readonly`); a
    write on a `drive.readonly` token answers "Reconnect Google Drive to allow
    saving" without calling Google.
  - Read tools: the specs `connectors/gdrive.py`, `gcalendar.py` and
    `gcontacts.py` already declare in `mcp_tools()` (`gdrive_search_files`,
    `gdrive_get_document`, `gdrive_list_recent`, `calendar_get_events_today`,
    `calendar_search_events`, `calendar_next_meeting`, `contacts_find`,
    `contacts_get_info`) get executors under `tools/`, the way
    `tools/gmail_read.py` gives Gmail's specs one, reusing the connectors' API
    helpers; output is cut so a 4B model can take it in (a document at 20,000
    characters, a list at 25 items).
  - Writes, each a connector method that refuses in code what it must not do,
    with a tool like `tools/gmail_move.py`: `gdrive_save` creates a new Google
    Doc from plain text (name, text, optional existing folder by name) and never
    edits or overwrites a file; `gdrive_bin` moves one file into the bin folder
    (`[tools.gdrive] bin_folder`, default "Assistant bin", at the Drive root,
    created when absent and the only folder the tools create), removing its
    other parents, refusing folders, never calling `files.delete` or setting
    `trashed`; `calendar_add_event` adds an event to the primary calendar
    (title, start, end, optional description and location) with no attendees,
    since attendees would send invitations, and never changes or deletes one.
  - `frontend/src-tauri/src/lib.rs` `GUEST_TOOLS` gains the eleven tools, with
    its Rust test.
  - `docs/user-guide/channels-and-connectors.md` says per service what the
    assistant can and cannot do, as the Gmail section does.
  Done when unit tests with a fake Google API cover each tool, one test runs
  every write and asserts no request deletes or trashes anything (a mutation
  that deletes fails it), the full gate is not below 9968 passed, ruff and
  `cargo test --lib` are clean, and the installer is rebuilt. Not live-checked
  here (no staff Google account on this box): the Windows test (6e-6) is the
  first real call. Risk to watch there: eighteen tools may crowd a 4B model.
- 9j. **Keep the small model from drowning in tools** (owner, 2026-10-31: offer
  a tool only while its account is connected, measure tool choice, pre-load
  matching tools from what the user says, keep the model aware of the rest,
  and build it in the engine for this box and staff alike). The plan and its
  four chunks live in `docs/plans/2026-10-26-tool-loading.md`, "Agreed
  2026-10-31": connected-only tools, the tool list recomputed per call,
  `tool_search` with a one-line list of deferred tools and a BM25 pre-load
  reusing `tools/storage/bm25.py`, then a tool-choice eval on hai-local. Done
  there, not here. Done 2026-10-31: chunks 1 and 2 on, deferral off after
  the eval (D.101).
- 9l. **Staff assistant safe against prompt injection** (owner, 2026-10-31: as
  safe as possible for general use, reusing the engine's security features;
  after outside content, ask only for risky targets; chat-path taint fixed for
  this box and staff alike). Plan and chunks in
  `docs/plans/2026-10-31-staff-safety.md`. Chunks 1-4 on EvolveJarvis
  `evolve` 2026-10-31 (D.102); done the same day: the injection eval's
  after-run (0 of 20 attacks ran, 4 asked) and the engine's
  `docs/user-guide/security.md` section (2108c75d). Open: `guest` moves to
  `evolve` at the owner's Windows test. Drafts got no recipient while the
  guardrails masked addresses; the staff app turns the PII scanner off (D.103).
- 9k. **Staff edit an existing Google Doc** (owner, 2026-10-31: staff may need
  to edit existing Docs, but a 4B model gets only simple tools; chosen: append
  and replace, on any Doc the user can edit, no prompt, as for 9i). The Docs
  API is enabled in the owner's Cloud project, and `documents.batchUpdate`
  accepts the full `drive` scope 9i already asks for (Google's reference page,
  read 2026-10-31), so no new consent. EvolveJarvis, branch `evolve`:
  - Two writes in the 9i pattern, a connector method that refuses in code what
    it must not do plus a tool beside `tools/gdrive_write.py` (or wherever 9i
    put `gdrive_save`): `gdocs_append` adds text at the end of a Google Doc
    (`insertText` at the body's end segment); `gdocs_replace` replaces one
    exact passage (`replaceAllText`, matching case) and refuses unless the
    passage occurs exactly once in the Doc's current text, so a short or
    repeated `find` cannot rewrite several places. Both find the Doc the way
    `gdrive_get_document` does, refuse anything that is not a Google Doc, an
    empty `find`, and text over 20,000 characters, and answer Google's 403 as
    "you can view this Doc but not edit it". Neither ever sends
    `deleteContentRange`, `files.delete` or `trashed`; Google's version history
    keeps every edit undoable, and the reply says so.
  - `GUEST_TOOLS` gains both (deferred, not core), with the Rust test.
  - `docs/user-guide/channels-and-connectors.md` Drive section and the staff
    guide (`hai-os/docs/guest-guide.html`, EN and FR, and its artifact) say
    what editing can and cannot do.
  Done when fake-API tests cover append, replace, the exactly-once refusal (0
  and 2 matches), a non-Doc, the 403, and the 9i no-delete test runs both
  writes (a mutation sending `deleteContentRange` fails it); gate not below
  the chunk-before count; ruff and `cargo test --lib` clean; then one live
  append and one replace on a test Doc during the owner's live Google test.

Chunk 9 progress (2026-10-30, night):

- 9g (2026-10-31): hai-research e8a78f4. `synth.SELECTIONS` (`fixed`, `evidence`;
  `Selection(places, stop)`), env `HAI_RESEARCH_SELECTION`, `ask --selection`, tool
  param `selection`; floor 2.0 and strong bar 18.0 calibrated offline on 22 questions
  (0 false web skips among 15 general ones). 400 tests pass, mutation caught.
- 9g fixes (2026-10-31): the first live pair read the web only under both
  selections (5 hotel check-in pages for "how does the guest door check
  identity"): `research()` filled an omitted `where` with web before the selection
  saw it, the engine tool always sent its places, and hai-surface always passed
  `--where`; the tests had monkeypatched the default they were about. Fixed in
  hai-research bf38623 (`Selection.default_where`; `evidence` weighs web, code and
  docs; the tool sends no `where` under `evidence`), a07f887 (relocked `uv.lock`,
  gate green), hai-surface 1c9f019 (`where` may be null, `selection` forwarded),
  hai-os d4785d1 (`docs/research.md`). Live on this box (Nemotron 3 Nano 4B,
  Vulkan :18703), same question, `--max-sources 5`:

  | selection | places read | sources | seconds | answer about |
  |---|---|---|---|---|
  | fixed (before the fix) | web | 5 | 127 | hotel check-in |
  | evidence (before the fix) | web | 5 | 101 | hotel check-in |
  | evidence (after) | code, docs; web skipped at BM25 19.9 ≥ 18 | 9 (code stopped after 4) | 102 | the Tailscale login header on loopback |

  The model-call count per selection was not instrumented. Re-asking a question
  extends its review page, so the earlier misrouted claims were removed from that
  draft and from the seen log by hand.
- 9d (2026-10-31): EvolveJarvis 02723acc (`server/long_output.py`, `[agent]
  long_output_tokens = 3000`, `long_output_section_tokens = 1200`,
  `long_output_max_sections = 8`) and 170e6a78 (an outline item written "1. -
  Heading" kept its dash). 97 long-input/long-output tests pass. Live eval, hai-os
  8aaff10 (`machine/evals/long_output_eval.py`), this box, Nemotron 3 Nano 4B
  Vulkan :18703: an 8-page French grant draft in 121 s, 6 calls, 5 sections,
  3,319 words (about 6.6 pages of 500 words), sections 590/812/640/639/638 words,
  all 4 checks pass.
- 6e Windows (2026-10-31): EvolveJarvis a4f2e55e (`scripts/windows/build-wheel.sh`,
  `build-installer.sh`, the Google client embedded from
  `~/.config/hai/google-client.json`) and e395df2d (the engine read token from
  `~/.config/hai/engine-read-token`, read by `build.rs`); `evolve` and `guest`
  pushed to Forgejo at e395df2d. The NSIS installer builds (12.7 MB, wheel
  bundled) but was built without the token and the Google client, so it cannot
  clone the private engine yet. Waiting on the owner for both files, then rebuild
  and the USB test (6e-6).
- 9h (2026-10-31): EvolveJarvis 01d593f8 (`[tools.web_search] reading =
  "snippets" | "pages"`, `page_chars = 3000`, `quiet_pages = 2`; the guest build
  writes `reading = "pages"` when the key is absent) and ddeb0c75 (a fetched page
  keeps its `<main>` or `<article>` text through the stdlib `HTMLParser`, not the
  site menu; the first live check had kept Wikipedia's menus). 104 web_search
  tests pass. Live, keyless You.com on this box: "what is the population of
  Brussels" read 5 pages and kept 5, each opening on the figure; a French question
  on applying for a Brussels Region grant read 5 and kept 3. An answer can carry up
  to about 20k characters of page text; the model's answer quality with that much
  is not tested yet.
- 6e-4b (2026-10-31): EvolveJarvis 9735756b (a Sonnet agent, checked here: the
  installer carries `engine/` with a `.engine-bundle` stamp; first start copies
  it to `OpenJarvis` in the home folder, a later stamp replaces the files but
  keeps `.venv`, a folder without the stamp is never touched; `cargo test --lib`
  75). The review found two blockers a staff laptop would have hit, fixed in
  659e9a98: the app refused to start without `cargo` even with the wheel
  bundled, and every `uv run` re-locked without the wheel source and failed
  with "Distribution not found at .../rust/crates/openjarvis-python", the
  bundle carrying no Rust crate (reproduced on Linux with the guest archive, a
  stand-in wheel and no cargo on PATH; the same `uv run` with `--no-sources
  --find-links` imports it and runs `jarvis --help`). `setup-guest.ps1` stops
  installing Git. `cargo test --lib` 76. No token is needed any more.
  Installer rebuilt at e278dba4 (`evolve` and `guest` pushed to Forgejo there):
  `OpenJarvis_1.0.1_x64-setup.exe`, 14,303,566 bytes (was 12,692,330); `7z l`
  lists `engine/.engine-bundle` (stamp e278dba4), `engine/pyproject.toml`,
  `engine/src/openjarvis/connectors/oauth.py` (with `google_connected`) and
  `wheels/openjarvis_rust-0.1.0-cp312-cp312-win_amd64.whl`; the Google client
  is embedded (one match for its domain in the exe). Not run on Windows.
- Google permissions optional (owner, 2026-10-31: ask for Drive, Calendar,
  Contacts and Tasks, each optional): Google's consent screen already shows a
  checkbox per scope; EvolveJarvis e278dba4 makes each connector connected only
  when its own scope was granted (`oauth.google_connected`), so a Gmail-only
  grant shows the other four not connected. 12 new tests, full gate 9968
  passed with one failure that predates today's work
  (`test_web_search_available_without_tavily_key`, red on 01d593f8~1 too).
  Not seen on a real consent screen yet (6e-6).
- 9i (2026-10-31): EvolveJarvis 8e9424aa (eight read tools, full `drive`
  scope, `tools/_google.py` with `GoogleRefused`), 7ec68880 (`gdrive_save`,
  `gdrive_bin`, `calendar_add_event`, `[tools.gdrive] bin_folder`), bc412fdc
  (`GUEST_TOOLS` gains the eleven, docs per service) and fa85edaf, a defect
  found in review: `gdrive_bin` could move a colleague's file out of a shared
  folder, hiding it from its owner; it now refuses a file whose `ownedByMe` is
  not true (test failed first). 65 tests against a fake Google API; mutations
  caught (`_gdrive_api_move` turned into a delete fails the no-delete test, the
  ownership guard disabled fails its test). Full gate 10046 passed, 1 failure
  that predates the chunk (`test_web_search_available_without_tavily_key`),
  ruff clean, `cargo test --lib` 76. Installer rebuilt at fa85edaf, 14,308,611
  bytes, stamp fa85edaf, `ownedByMe` in the bundled `gdrive.py`; `evolve` and
  `guest` pushed to Forgejo. Not verified: no call reached Google (the Doc
  upload, the parent move and `sendUpdates=none` follow Google's API from
  knowledge, not a live run); the consent screen and the 4B model facing these
  tools are seen first in 6e-6. Staff who connected before must reconnect once
  for full Drive.
- 9i and 9k live (2026-10-31, 09:50): the owner added his own account as a test
  user of his Google client and signed in once through `connect.py` into a
  throwaway engine home. Each tool ran through a real `ToolExecutor` against
  Google. Reads passed: today's events, an event search, a contact search,
  recent Drive files, a Drive search, unread mail. Writes passed: `gdrive_save`
  made a Doc, `gdrive_get_document` read it, `gdrive_bin` moved it to the
  "Assistant bin" folder, `calendar_add_event` made an event,
  `gmail_draft` saved a draft (not sent). Docs: `gdocs_append` and
  `gdocs_replace` both changed a fresh Doc, a second replace of a word that
  occurs twice was refused with nothing changed, and reading it back showed the
  appended line, the new passage and the old one gone. The owner deletes the two
  test Docs, the event and the draft by hand. The consent screen as a staff
  member sees it and the 4B model choosing among these tools on Windows are
  still 6e-6.
- 9k (2026-10-31): EvolveJarvis 4948a820 (a Sonnet agent, checked here:
  `gdocs_append` and `gdocs_replace` in `connectors/gdrive.py` and
  `tools/gdrive_tools.py`, both in `GUEST_TOOLS`; replace counts the passage
  across body, headers, footers, footnotes and every tab, refuses 0 or 2+
  matches and checks `occurrencesChanged == 1` after). 134 Python tests and
  `cargo test --lib` 76 pass; staff guide EN and FR updated. Left for the owner
  to decide: an empty `replace` removes the passage (allowed today); any 403
  from Google reads as "you can view this Doc but not edit it"; `gdrive.py` is
  past 800 lines and wants splitting by service.
- 9j (2026-10-31): chunks 1 and 2 on (connected-only tools, the list
  recomputed per call); chunk 3's deferral ships off after the chunk 4 eval
  (deferred 22/37 against 29/37 in full; the 4B model never called
  `tool_search`), reverted in EvolveJarvis 76162241 and hai-os a9153a0. Table
  in `docs/plans/2026-10-26-tool-loading.md`, decision D.101.
- `web_search` fix (2026-10-31): EvolveJarvis ddeb0c75 (9h) had put the
  `web_search` registration on the page-text parser class instead of
  `WebSearchTool`, so `serve` dropped it and no chat, on this box or for staff,
  was offered web search from 08:18 until cb756f47. The gate's long-"known"
  failure `test_web_search_available_without_tavily_key` was this bug; the
  registry test now reloads the module and fails without the fix. Gate 10088
  passed, 0 failed. The staff installer on the USB stick predates the fix, 9j
  and 9k; `guest` stays at fa85edaf until the Windows test.
- 9a: EvolveJarvis 6ac8fef2 (`server/long_input.py`, the call in
  `chat_completions`, `[agent] long_input_tokens = 6000`,
  `long_input_chunk_tokens = 3000`) and 3d625706 (the translate task beside
  the text; a request written after the paste; colon rule only after a head
  that asks). `tests/server` 648 passed, the deselected DNS test failing as
  always; `test_long_input.py` 56.
- Live eval, hai-os 6785c0d (`machine/evals/long_input_eval.py`), on this box
  (Nemotron 3 Nano 4B Q4_K_XL, Vulkan llama-server on :18703):

  | case | baseline (one call) | staged |
  |---|---|---|
  | French question, 44,570 chars | answered BANANE, 12 s | pass, 7 calls, 14 s, peak prompt 2,410 |
  | French question, 127,636 chars | answered BANANE, prompt 30,967 tokens, 27 s | pass, 15 calls, 36 s, peak 3,322 |
  | English question, 66,767 chars | pass, 13 s | pass, 8 calls, 17 s, peak 2,366 |
  | French summary (the guide's prompt) | answered BANANE, 10 s | pass, 7 calls, 38 s, five points and three figures |
  | English to French, 24,000 chars | answered BANANA | first prompt: translated its own system prompt; after 3d625706: sections 2 and 3 in full, the planted fact carried, section 1 replaced by the bare word BANANA (93 s) |

  Prompt wording did not stop a 4B model obeying an explicit order inside
  the text; a code check is the fix (memoryfield: small models copy template
  examples, the same lesson).
- Transform retry: EvolveJarvis 779d30c6. A section whose output is under
  30 % of its input (inputs over 200 characters) is retried in quarter-size
  pieces; a piece that still fails is kept as written under
  `[Laissé tel quel / left as written]`.
- Grounded notes: EvolveJarvis bef6fe93. A run after the retry failed
  fr-over-window ("lancé à Luxembourg"). Sampled 8 times: the section holding
  the fact kept it 8 of 8, no fold happened (14 sections and the answer), but
  notes from sections without the answer invented one ("27 participants",
  "Bruxelles", "Luxembourg") and the final answer took an invented line 8 of
  8. `grounded()` drops a note line whose numbers and capitalised names share
  no sentence of its section. Rejected: a second model call to check each
  note (twice the calls, and a model that invents can confirm itself).
- Live after both, same box and model: fr-over-window passed 3 of 3 alone
  (34 to 36 s, 15 calls, peak prompt 3,322), then the whole staged set
  passed: fr-question 14 s, 7 calls, peak 2,410; fr-over-window 35 s, 15
  calls, peak 3,322; en-question 16 s, 8 calls, peak 2,366; fr-summary 35 s,
  7 calls, peak 2,403, five points with the planted gift as point 4;
  en-to-fr 149 s, 8 calls, peak 2,504: 27,024 characters of French with the
  planted fact translated, and one quarter-size piece (the "Shops" section
  holding the planted order) still obeyed after the retry, so it is kept in
  English under the left-as-written mark. CPU 70 to 71 °C.
- Route check, hai-os `machine/evals/long_input_route_check.py`: the
  engine's `POST /v1/chat/completions`, streaming, in-process with the real
  backend: HTTP 200, a `status` frame first, the planted fact in the answer,
  the order not obeyed, `[DONE]` last; 34 s, 29 frames.

**Meeting notes and the host's pages for staff (chunk 10, asked by the owner
2026-10-30)**

The owner asked that staff also get meeting analysis with local AI (his
whisperX rig) where it fits, and access to his memoryfield as an MCP server
(his skills and the like) in a mode that cannot edit it. Defaults below are
suggested by Claude, the owner being away.

- 10a. **Host pages, read-only.** The guest door gets `POST /mcp` (MCP
  streamable HTTP) offering only `memory_search` and `memory_read`, served
  from hai-context's own memoryfield in-process; no write tool exists on the
  route. Only categories listed in `sharing.json` `pages` are visible,
  default `skills/hai-write`, `skills/hai-think` and `skills/hai-research`:
  generic writing, thinking and research skills. Not `code/`, `scripts/`,
  `measurements/`, `seams/` or agent notes, which name the owner's repos,
  paths, people and box. Two hai-write skill files mention the owner or his
  paths (`meeting-notes`, `writing-clearly-and-concisely`): read them before
  that default ships, and drop or scrub them. Same identity check and guest
  list as the other door routes. The guest build adds the door's `/mcp` to
  its MCP servers, and `[tools] enabled` names the two tools. Done when a
  guest login lists two tools and reads a skill page, a write call is
  unknown, and a page outside the list is not found.
- 10b. **Meeting notes.** The staff app attaches an audio recording like a
  document (9c). Transcription runs on the laptop with the faster-whisper
  backend the desktop build already ships (`/v1/speech/transcribe`), so the
  audio never leaves it. Model size is a setting, default `small` (a 4-core
  laptop takes roughly 20 to 30 minutes per hour of audio, to measure). The
  transcript is the document part, under a default instruction for minutes
  (summary, decisions, action items with owner and deadline, open questions,
  only what was said), and 9a reads it section by section through the lent
  model. Speaker separation (pyannote in whisperX) is left out: it needs a
  Hugging Face token and torch on each laptop. Rejected for now: sending the
  audio to the owner's GPU through the door (better transcripts, but staff
  audio would leave the laptop, and the card is shared with the lent model).
  The whisperX rig's code checks (quotes kept verbatim, loops and copied
  placeholders dropped) would then be ported into the engine's meeting
  instruction path as plain code, not prompts. Done when a French recording
  attached in the app yields minutes whose decisions are things said in it.
- 10c. Order: 9c first (10b's audio attachment rides on it), then 10a, 10b.

**Chunk 10 and 9c progress (2026-10-30, night)**

- 10a: hai-context e2652e3 (`guest_pages.py`, `POST /mcp` on the door) and
  hai-os c78e270 (the unit's memoryfield roots). The tools are named
  `pages_search` and `pages_read`, not `memory_*`, so they never collide with
  the owner's own `hai-memory` server on a box that has both. A skill page
  answers with its whole `SKILL.md` (frontmatter of the page left out).
  The two hai-write descriptions name only the owner's first name; no path,
  no other person: kept in the default. Live on this box after the
  restart: a login not on the list 403, no login 401, `pages_search
  "meeting minutes"` returned the `meeting-notes` skill, `pages_read` gave
  its 7,494-character `SKILL.md`. 6 tests, 4 mutations caught. Not yet
  called from a guest app.
- 9c and 10b (EvolveJarvis 84844dec, 320a3376, 9fe15303, cd3fabd2, b5af2863,
  a Sonnet agent, checked here: vitest 234, `cargo test --lib guest` 9,
  `tests/server` 668): `POST /v1/connectors/upload/extract` (PDF, Word,
  text, Markdown, 20 MB); the paperclip and drag-and-drop; a recording
  transcribed on the laptop (`[speech] model = "small"`,
  `compute_type = "int8"` written by the guest build) under a default
  minutes instruction; a hint above the "Long text hint" setting (6,000
  tokens); a `status` SSE frame while a long text is read. The guest build
  adds `owner-pages` at `<door>/mcp`. Not run in a built app; no real PDF,
  Word file or hour of audio has gone through (pdfplumber and python-docx
  are absent from the dev venv, so their tests monkeypatch the extractors).
  The attached text is one user message with no collapse in the bubble.

**Progress (2026-10-30, evening)**

- 7a: done, hai-os bc6957d (D.100): `hai-searxng` on 127.0.0.1:18711, log
  driver none, image pinned; hai-os gate OK (1424 passed, 13 skipped).
- 7b: done, EvolveJarvis 59663574 + hai-os bc6957d (`keys()`); this box's
  engine has `[tools.web_search] engine = "searxng"`, and the engine's
  `web_search` called in-process returned SearXNG results.
- 7c: done, hai-research a12a9a1, hai-os 7ecd946 and 79163a1
  (`HAI_RESEARCH_SEARXNG_URL` on `hai-surface.service`). Live run with ddgs
  disabled: 3 sources cited, all 3 from SearXNG answers.
- 7d: hai-context 3337404, hai-os 9e443f0, cockpit hai-surface f92e435
  (searches per friend). Live on the local door: a guest login 200 with
  title/url/content only, no identity 401, a stranger 403, the query in no
  journal line. Through `tailscale serve` from a second account: not yet.
- 6e-1: EvolveJarvis 213b1350; Windows compile and real probe wait on 6e-6.
- 6e-2: EvolveJarvis 57f37c20 (`OPENJARVIS_GUEST_DOOR`, `_GUEST_MODEL`;
  engine `lmstudio` with the bare door host, `searxng_url = <door>/v1`; opt-in
  pop-up and speech/gateway notices hidden). cargo 63 passed, vitest 208.
  Gap: the Gmail read tools (`gmail_search_emails`, `gmail_get_thread`,
  `gmail_list_unread`) are connector tools, not in `ToolRegistry`, so
  `[tools] enabled` drops them silently: a guest can move and draft but not
  read until a registered wrapper exists (after 6f). The live chat through a
  door from a built app is not run.
- 6e-3, 6e-4: unblocked 2026-10-31 (the owner installed clang, lld, llvm
  and nsis; `clang`, `lld`, `makensis` and `llvm-config` are on PATH). The
  Rust target, `cargo-xwin` and `maturin` are installed. The `guest` branch is
  17 commits behind `evolve` (all of chunks 9 and 10) and is its ancestor, so
  it fast-forwards before the build.
- 6e-3, 6e-4 built 2026-10-31: EvolveJarvis a4f2e55e (`guest` fast-forwarded to
  `evolve` first, now equal). `scripts/windows/build-wheel.sh` makes the
  cp312 win_amd64 wheel (5.9 MB, lists `openjarvis_rust.cp312-win_amd64.pyd`);
  `scripts/windows/build-installer.sh` makes the unsigned NSIS `.exe` (12.7 MB)
  with the wheel in `wheels/` beside the exe; the app's `uv sync` then adds
  `--no-sources --find-links`. The Google client is embedded by `build.rs` from
  `~/.config/hai/google-client.json` when present (not yet made). Open: the
  engine repo on Forgejo is private and its `guest` branch is behind (not
  pushed), and the clone needs `OPENJARVIS_ENGINE_TOKEN`, a read token the owner
  must supply from his own environment; this build has none, so a first start
  on Windows cannot clone yet. Not run on Windows.
- 6e-5: EvolveJarvis f5216a44 (`scripts/windows/setup-guest.ps1`): parses
  under PowerShell 7.6.7, `-Uninstall` exercised on Linux; uv from Astral's
  pinned installer, not winget, because the app never takes uv from PATH.
- 6e-6: checklist in the private vault, `Work/System Setup/Windows guest
  test.md`; the stick waits on the installer.
- 6e-7: `docs/guest-guide.html`, English and French, published as an
  artifact and copied to the private vault root by
  `refresh-html-copies.sh`; theme check passes, French Windows dialog strings
  are unchecked on a French install. The Gmail section says "ask the host
  first" until the sign-in question is settled.
- 6f: EvolveJarvis a699ddf0 (`gmail_draft`, `users.drafts.create`, no send
  helper; 63 Gmail tests, ruff clean). Not tried on a real mailbox.
- Gmail read tools: EvolveJarvis 1ea9427d registers `gmail_search_emails`,
  `gmail_get_thread`, `gmail_list_unread` (GET only, 25 results, 4000
  characters per body; `is_local = False`, so mail is stamped external and
  fenced). 78 Gmail tests. Seen in the code, not run: mail text carries
  addresses, which taint the lane as PII, and `web_search` refuses PII
  (`SINK_POLICY`), so a search after reading mail in the same chat may be
  refused. Two stale tests fixed in 81b61091.
- Guest web search returns extracts only: the guest build offers no tool to
  open a page (`http_request` reaches any address, so it is not offered).
  A page-fetch tool limited to public addresses is not decided.
- `docs/borrowed-ai.html` updated (drafts allowed, search built, the setup
  script written, the staff guide); its artifact republished, not resent.
- Gmail sign-in for staff: the owner chose (b) for now, 2026-10-31: his own
  External client in Testing, each staff address a test user, Gmail
  reconnected every 7 days. Left for him: make the Desktop client and add the
  test users in Google Cloud Console. Left to build: the build-time ID and
  secret patch (above), read by the build script from the client file in his
  config, never put on a command line.
- Chunk 10 defaults confirmed by the owner, 2026-10-31: the three lent skill
  categories (their first-name mentions are fine) and speech on the laptop
  with `small`/int8, no speaker separation.

**Decisions waiting on the owner (asked 2026-10-30)**

- How SearXNG runs (7a): a Docker container, the official image pinned to a
  date tag (recommended by Claude: the maintained path, isolated from the
  box; Docker is installed here, and `install.sh` warns on a box without it),
  or from source in its own venv as a user unit (no Docker, but SearXNG has no
  releases to pin, so updates track its git).
- How guests reach it (7d): (i) or (ii) above.
- How the Windows session gets the installer and wheel (6e-6): Obsidian Sync
  if the plan carries the size, or another path.

**Owner's answers, 2026-10-30:** SearXNG in Docker (7a, the recommended
shape); guests reach it through the door route (7d option (i)), so (ii) is
dropped; the Windows test runs from a USB stick on another user's laptop rather
than the dual boot, so it can run while this box keeps working. 6e-6 therefore
puts the checklist, the script, the installer and the wheel on the stick (the
vault does not reach that laptop), with a copy of the checklist in
`Work/System Setup/` for the record, and adds a last step that uninstalls the
app, Tailscale, Git and uv and removes `~/.openjarvis`, so the laptop is left
as it was.

Needs a person: a real guest test needs a second Tailscale account (a friend
the box is shared with). Node sharing and the policy grant limiting a shared
user to port 18710 are done by the owner in the Tailscale admin console.
