# HAI OS — Tiiny arrival runbook

The Tiiny AI Pocket Lab is bought, arriving August 2026: 80GB unified LPDDR5X
RAM, 12-core ARM, ~190 TOPS NPU, no discrete GPU (`machine/PROFILE.md`
"llmfit plan"), ships with the vendor's own PowerInfer engine (MIT). In this
system it is the box that holds the *big* local model — a third machine
beside this laptop (small resident model) and the other box (kept in step),
per the Blueprint's hardware default: "several machines, inference where the
GPU is... and the Tiiny AI Pocket Lab... as the box that holds the big
model." Docs only — nothing here has been executed, the box has not arrived;
every command is written for a cold reader to run when it does.

**Model, decided 2026-09-04 (`RULES.md`)**: the default local model everywhere
else — installed and tested against for every lane — is **Nemotron 3 Nano**
(4B edge variant; Nano Omni where vision+voice are needed), not Gemma 26B and
not the ≤2GB plumbing GGUF. That default is unrelated to Tiiny: Tiiny's job
is the escalation-tier *big* model, currently named **Qwen3.8 27B**
(`PROFILE.md`, `D1`/`D2` task text) everywhere it has been planned so far.
Whether it stays Qwen3.8 27B or moves to **Nemotron 3 Super** (the cloud-tier
sibling of the Nano default, per the Blueprint's field-survey note) is
**the owner's open call — not decided here.** Everything below is written
against "the 27B model, whichever one the owner pins"; swap the model name,
not the shape.

## 1. Network placement

Tiiny is a separate physical box: put it on the same LAN as this laptop and
the other box, or reachable over Tailscale if it needs to work when the LAN
doesn't (`syncthings.md`'s pattern — decide when the box is in hand, don't
assume one over the other). Give it a stable address (DHCP reservation or a
Tailscale name) so every config below survives a reboot.

This matters beyond convenience: `hai-context`'s egress fence treats anything
that isn't `127.0.0.1` / `::1` / `localhost` / `0.0.0.0` as **non-local, the
same as the public internet** (`hai-context/src/hai_context/egress.py`,
`is_local()` / `LOCAL_HOSTS`; README "Privacy mode" — "a LAN address is
somebody else's machine and counts as egress here"). Whatever address Tiiny
gets, that hostname/IP has to be named explicitly wherever the proxy is asked
to reach it — see §3.

**Verify:**
```sh
ssh <tiiny-address> true          # reachable, key-based
curl -sf http://<tiiny-address>:22 -o /dev/null; echo $?   # or ping — anything that confirms L3 reachability
```

## 2. Inference endpoint: llama-server, not PowerInfer

Tiiny ships with PowerInfer as its own packaged engine. The Blueprint's field
survey already scoped this: *"Tiiny AI is a packaged local system (PowerInfer)
to watch as a product, not a core"* (`Work/Plans/HAI OS Blueprint.md`, "the
field, honestly"). HAI OS's B lane (`hai-context`) is built and tested
against **llama-server's** specific contract, not PowerInfer's: OpenAI-
compatible `/v1/chat/completions`, `/tokenize` (`TokenCounter`), and
`POST /slots/{id}?action=save|restore` (`SlotClient`, Context B5, already
wired into the proxy's compaction/restore path). Running Tiiny's vendor
server here would mean re-verifying that whole contract from scratch for no
proven benefit — build the same `llama-server` this box already runs, on
Tiiny, so the B lane needs zero code changes to talk to it.

**Build** (mirrors Context B5's recipe — user-local, no sudo, CPU-only since
Tiiny has no discrete GPU and vanilla llama.cpp has no backend for the NPU;
`GGML_NATIVE=ON` autodetects ARM NEON):
```sh
git clone https://github.com/ggml-org/llama.cpp ~/Documents/GitHub/llama.cpp
cd ~/Documents/GitHub/llama.cpp
cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON
cmake --build build --config Release -j"$(nproc)" --target llama-server llama-cli
```

**Verify:**
```sh
~/Documents/GitHub/llama.cpp/build/bin/llama-server --version
```

The ~190 TOPS NPU is real headroom vanilla llama.cpp cannot use
(`PROFILE.md`: "the device's ~190 TOPS NPU is not modeled, so this is a
floor, not a ceiling") — if PowerInfer's own kernels turn out to matter for
throughput, that is a later, separate decision (does PowerInfer's server
speak the same `/tokenize` + `/slots` contract, or does the B lane need a
second adapter) — not assumed here.

## 3. Pulling the model

Model directory convention, matching the existing test GGUF
(`~/Documents/models/Qwen3-0.6B-Q8_0.gguf`, per `RULES.md`):
```sh
mkdir -p ~/Documents/models
huggingface-cli download <org>/<Qwen3.8-27B-or-Nemotron-3-Super repo> \
  <quant>.gguf --local-dir ~/Documents/models
```
(`llama-server -hf <repo>:<quant>` also pulls-on-launch in recent llama.cpp
builds — either is fine; the download-first form makes the model's presence
independently verifiable before the first serve attempt.) The exact repo id
and quantization are the owner's call once the model name above is pinned —
`llmfit recommend --json` (already installed, `D1`) against Tiiny's real
detected hardware, not the simulated profile `PROFILE.md` used, is the way
to pick a quant that actually fits the 80GB unified RAM with headroom for
the KV cache.

**Serve it** (same flags B5 already runs, `-c` sized for the model's real
context, not the 8192 the R10 benchmark tests against — see §5):
```sh
~/Documents/GitHub/llama.cpp/build/bin/llama-server \
  -m ~/Documents/models/<the-27b-gguf> \
  --host 0.0.0.0 --port 8080 \
  -c 32768 -np 1 --slots --slot-save-path ~/.local/share/hai/tiiny-slots \
  -t "$(nproc)"
```
`--host 0.0.0.0` (not `127.0.0.1`) because this box is meant to be reached
from elsewhere on the network — llama-server itself has no auth, so treat
reachability as the only boundary until something in front of it adds one
(see the open item in §4).

**Verify:**
```sh
curl -sf http://<tiiny-address>:8080/health
curl -sf http://<tiiny-address>:8080/v1/models
curl -sf http://<tiiny-address>:8080/tokenize -d '{"content":"hello"}'
```

## 4. Registering Tiiny in the context proxy — what the B lane actually supports today

The task shape wanted here is a three-tier chain: **small local resident
(this box) → Tiiny's big model → cloud, as a logged exception.** Read
literally against the code, `hai-context`'s `Config` has exactly **two**
upstream slots, not three:

- `HAI_CONTEXT_UPSTREAM` (default `http://127.0.0.1:8080`) — the one target
  every ordinary request goes to. There is no per-request choice between "the
  small resident" and anything else; whatever this variable points at *is*
  the local model.
- `CloudConfig` — reached only via the `X-HAI-Escalate: <purpose>` header and
  a fixed table of pinned models (`hai_context.cloud.DEFAULT_ROUTES`). It is
  built **only when an API key is present** (`CloudUpstream.__init__`,
  `cloud_config.configured` — `app.py`'s `create_app`); an empty key means no
  cloud upstream exists at all, refusal or otherwise.

Neither slot is "a second local upstream that sits behind the resident and
in front of the cloud." Two ways to wire Tiiny into what exists **today,
without a code change**, each with a real tradeoff — pick one for the
verification in §5, and treat the true three-tier chain as the open item
below, not something to invent silently:

**(A) Point the one local slot at Tiiny.** Simplest, zero code:
```sh
HAI_TOKEN_FILE=~/.config/hai/token \
HAI_CONTEXT_UPSTREAM=http://<tiiny-address>:8080 \
HAI_CONTEXT_LOCAL_ONLY_EXEMPT=<tiiny-address> \
HAI_CONTEXT_DB=~/.local/share/hai/context/transcripts.sqlite3 \
  uv run hai-context
```
`HAI_CONTEXT_LOCAL_ONLY_EXEMPT` is required the moment privacy mode
(`HAI_CONTEXT_LOCAL_ONLY=1`) is ever set on this box — without it, boot fails
loud naming `HAI_CONTEXT_UPSTREAM=http://<tiiny-address>:8080` as the refused
line (`egress.py Privacy.refuse`, exercised in `app.py`'s `create_app`).
**Tradeoff**: this *replaces* the small resident model for every request —
there is no fallback to a faster local model for cheap turns, which is the
opposite of the escalation shape the task describes.

**(B) Reuse the cloud lane's transport, pointed at Tiiny instead of
OpenRouter.** `CloudConfig.base_url` and `HAI_CLOUD_MODEL_<PURPOSE>` are
already generic OpenAI-compatible knobs — nothing in `cloud.py` requires the
far end to be OpenRouter:
```sh
HAI_CLOUD_BASE_URL=http://<tiiny-address>:8080/v1 \
HAI_CLOUD_MODEL_REASON=<the-27b-model-name> \
OPENROUTER_API_KEY=unused-llama-server-ignores-this \
  uv run hai-context
```
The dummy `OPENROUTER_API_KEY` is required only because `CloudConfig.configured`
gates on a non-empty key (`cloud.py`) — llama-server itself has no auth and
ignores the header. This is a workaround, not a clean fit: the escalation
ledger, budget caps and egress descriptor (B7/B8) were built for a metered
cloud call, and will log Tiiny as if it were one (cost estimated from
`DEFAULT_ROUTES` pricing that means nothing for a box you own). It keeps the
small resident on the ordinary path and reaches Tiiny only via
`X-HAI-Escalate`, which is the shape the task wants — at the cost of every
Tiiny call showing up in the cloud ledger.

**Open item, not decided here**: a genuine three-tier chain (resident on
this box → Tiiny → real cloud, all three live at once, distinct from each
other in the ledger) needs a small extension to `hai-context` — a second,
non-cloud escalation route that doesn't gate on an API key and isn't
ledgered as spend. That is new code for the B lane to pick up later, not a
docs task; name it to the owner rather than building it into this runbook.

## 5. First verification: the R10 benchmark against the real 27B model

This week's R10 run (`hai-context/scripts/r10_benchmark.py`) used the 0.6B
CPU test GGUF — it proves the plumbing (proxy → llama-server → `/tokenize` →
policy eviction → `/slots`), not the thesis. The thesis — a small *assembled*
context still fits an 8k window and a real task still succeeds *on the
actual escalation model* — is only proven once this runs against Tiiny's
27B model, on Tiiny itself.

The script starts `llama-server` as a subprocess in the same process it
drives (a sandboxed call's own network namespace can't reach a server
started outside it — `RULES.md`), so it has to run **on Tiiny**, not
remotely from this laptop:
```sh
# on Tiiny, from a checkout of hai-context
LLAMA_SERVER_BIN=~/Documents/GitHub/llama.cpp/build/bin/llama-server \
HAI_R10_MODEL=~/Documents/models/<the-27b-gguf> \
HAI_R10_LLAMA_PORT=18801 \
LLAMA_CTX_SIZE=32768 \
  python3 scripts/r10_benchmark.py
```
Passing means: the golden session's assembled context (identity + pinned
task + retrieved tool schemas + working set, after policy eviction) fits
`WINDOW = 8192` tokens per the *real* tokenizer, and the deliberately
oversized session is caught and reported with the same per-section
breakdown — the script's own definition of "not dead code" (README,
"R10 benchmark"). `WINDOW` is a module constant in the script, not read from
`HAI_CONTEXT_WINDOW`; if Tiiny's real deployment is meant to target a wider
window than 8192, that's an edit to the script's own constant, decided
against a real number, not assumed here.

**Then the scripted representative tasks** — `machine/evals` (Blueprint slot
12 item 3: sycophancy flip, pushback probe, user-fact recall), run against
the same live `llama-server`:
```sh
python3 ~/Documents/GitHub/hai-os/machine/evals/run.py \
  --base-url http://127.0.0.1:18801 --model <the-27b-model-name>
```
Exit code 0 (all three PASS) is what "the scripted representative tasks
succeed" means concretely — the same harness `machine/evals/README.md`
already documents as runnable against any OpenAI-compatible endpoint.

**Both together are the pass bar for this whole runbook.** Re-running R10 on
the plumbing GGUF again proves nothing new; only these two, against the
27B model, on Tiiny's own hardware, close the adversarial review's §1 gap.

## Sources read

- `RULES.md` (this repo) — the 2026-09-04 model decision, sandbox/network-
  namespace rule, GPU/CPU-only constraint.
- `machine/PROFILE.md`, `machine/scripts/profile_hardware.py` — Tiiny's
  simulated hardware profile and the `llmfit` plan against it.
- `Work/Plans/HAI OS Blueprint.md` — Tiiny's role and arrival date ("the
  field, honestly"; "Default — hardware"), the Nemotron/Gemma model-family
  note.
- `~/Documents/GitHub/hai-os/hai-context` — `README.md` (proxy, cloud lane, privacy
  mode, R10 benchmark, KV-slot control sections), `src/hai_context/config.py`,
  `cloud.py`, `egress.py`, `app.py`, `scripts/r10_benchmark.py`.
- `machine/evals/README.md`, `run.py` — the representative-task harness.
- `docs/how-to/back-up-and-restore.md` (D3) — the runbook shape this one follows:
  real paths, exact commands, gaps named as gaps rather than papered over.
