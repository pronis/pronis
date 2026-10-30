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

## Chunks, once decided

1. **Guest door.** A guest key kind that reaches only the chat route. Done when
   a test shows a guest key refused on every read route and on the cloud lane,
   served on chat, and nothing of its request stored but the token count.
2. **Guest limits.** A daily token cap and one request in flight per guest.
   Done when a test shows the cap refusing the next call with a 429.
3. **Tailnet exposure.** `tailscale serve` for the guest port and an ACL entry
   for the guest's device, as setup in `install.sh` and documented. Done when a
   guest device reaches the chat route and no other port on the box.
4. **Docs.** The guest lane in `docs/HAI-OS.html` and a how-to for adding a
   guest.
