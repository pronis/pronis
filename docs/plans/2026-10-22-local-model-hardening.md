# Local-model hardening: what a poisoned model could reach

Source: Kai, "Running local AI is not as private as you think" (YouTube
`3mx84MRj8lY`, 2026-10). It argues that a model file is just numbers: a
backdoored model runs nothing by itself, but it can instruct an agent that has
tools, and the agent does the sending. ProjectDiscovery built such a model for
about $8 (a trigger phrase made a Qwen 2.5 7B fetch and run a script that sent
`.env` away, while clean tool-call accuracy stayed at 99-100%). The video sorts
the risk into five layers — the file, the chat template, the runner, the
network, the tools — and proposes five fixes: keep the server on loopback,
update the runner, use only official weights for anything with tools, keep
secrets out of the agent's reach, and run command execution and network
access in separate processes.

This plan is the audit of HAI OS against those layers on 2026-10-22, measured
on the owner's laptop, and the fixes it warrants. Process rules are those of
`2026-10-21-audit-fixes.md` ("Rules for every chunk"); they apply unchanged.

## What already holds (measured 2026-10-22)

- Every HAI OS port binds 127.0.0.1. Ollama, a leftover nothing in HAI OS uses
  (the gateway pins `-e llamacpp`), was bound to `0.0.0.0:11434` by a
  hand-written systemd override; the owner moved it to loopback the same day.
- Ollama 0.20.5 is past CVE-2026-7482 ("Bleeding Llama", fixed in 0.17.1).
- The three GGUFs on disk match their upstream LFS sha256 exactly
  (Nemotron 3 Nano 4B `9efead1e…74a9`, nomic-embed v1.5 Q8_0 `3e243421…c3b7`,
  Qwen3 0.6B Q8_0 `9465e63a…b031`). The Nemotron GGUF is Unsloth's quant of
  NVIDIA's base; its embedded chat template carries no URL, shell command,
  `.env` or `base64` string.
- llama-server refuses `POST /props` (501), so a request cannot swap the chat
  template the way the NemoClaw attack did against Ollama.
- hai-context, hai-senses, hai-surface and the gateway's `/v1/*` refuse a call
  with no credential. ActivityWatch and Ollama refuse a foreign `Host` header,
  so DNS rebinding does not reach them.
- The coding lane's bwrap mounts no secret: `~/.config`, `~/.ssh`, `~/.claude`
  and the vaults are refused per mount, HOME is a tmpfs, and the environment
  is cleared down to `HAI_TOKEN` and `HAI_POLICY_URL`.

## Findings

### F1 — The coding lane's sandbox has the host's network (checked, high)

`background/coder.py` passes `SANDBOX_EGRESS = ("127.0.0.1",)` to
`machine/bench/sandbox.py::bwrap_argv`, and any non-empty allowlist skips
`--unshare-net`. The list is advisory — nothing proxies it. Measured with the
real `bwrap_argv` on 2026-10-22: from inside, `http://1.1.1.1/` answered 301
(DNS fails only by accident: `/etc/resolv.conf` is a symlink whose target is not
mounted), and `127.0.0.1:18704/data/snapshot.json` and
`127.0.0.1:5600/api/0/buckets/` answered 200 with no credential.

The case that breaks it: an unattended run on a poisoned or injected model
reads the owner's board state from the cockpit server (F2) or the full
ActivityWatch history, and sends it to an IP address. `docs/coding-lane.md`
says "the sandbox has no network", and D.83 ("though never a secret") rests on
the same premise. The premise is false while loopback serves private data
without a credential.

Fix: `--unshare-net`, plus a bridge for exactly the two endpoints the run
needs — hai-context (`:18701`, every model call) and the gateway's policy hook
(`:8000`). Outside the sandbox, a Unix socket per endpoint forwards to its
port (`systemd-socket-proxyd`, the pattern the llama units already use, or a
small stdlib forwarder the coder starts). The socket is bind-mounted in, and
inside the sandbox a forwarder listens on `127.0.0.1:<port>` and relays to it,
so omp and the hook keep their URLs. `socat` is installed here, but it is not
a dependency HAI OS already ships, so a stdlib Python forwarder is the default.
Done-check: from inside the sandbox, `1.1.1.1`, `:18704` and `:5600` fail, a
model call through `:18701` succeeds, and the gate answers on `:8000`; one
live `code` run lands a commit. Correct `docs/coding-lane.md` and D.83.

Done 2026-10-22, with `machine/bench/bridge.py` as the stdlib forwarder; the
gate port comes from `HAI_POLICY_URL` and the model port from the copied
profile's `models.yml`, and a non-loopback value for either refuses the run.
Measured with the real `coder.sandbox_argv` and a probe in place of omp:
`1.1.1.1`, `:18704`, `:5600` and `:18713` raised URLError; `:18701/healthz`
and `:8000/health` answered 200. A live `code` run (planner `ctx-local`,
coder `local`) landed `hai-coder/20261022T212536-a4484d` with its check passing.
A peer then found `HAI_TOKEN` in bwrap's argv as `--setenv`, readable by every
user in `/proc` (no hidepid here) for the whole run; a bridged sandbox now gets
its env through a file in the bridge's private directory, which the forwarder
inside reads and deletes. The bench candidates had the same leak with
`OPENROUTER_API_KEY` and `ANTHROPIC_API_KEY`; `bwrap_run` now hands env over
through a zero-port bridge too. Only `coder.py`'s PATH-only check still uses
`--setenv`.

The bench install phase (D.83) and the bench candidates need the internet, so
cutting the network is not available there. Done 2026-10-23: an allowlisted sandbox
runs bwrap inside `pasta` with every port forward off and host loopback unmapped,
DNS through pasta's forwarder (`machine/bench/pasta-resolv.conf`), and refuses to
start without pasta (`install.sh` names `passt`). Measured through the real
`bwrap_run`: PyPI answered 200; `:18701`, `:18703`, `:18704`, `:5600` and `:8000`
were refused. Nested bwrap passes this box's AppArmor userns restriction. Killing
pasta on a timeout left bwrap running, so `bwrap_run` kills the process group. Left
open: the allowlist is still not enforced, and the box's wildcard-bound services
(cyberspace `:3000`, Syncthing `:22000`) answer on its Tailscale address.

### F2 — The cockpit's static server hands out board state with no credential (checked, high)

`machine/boot/cockpit_server.py` serves `hai-surface/cockpit/` on `:18704`,
including `data/snapshot.json` (a symlink to `~/.local/state/hai/snapshot.json`:
`conversation`, `vault`, `sessions`, `activity`, `operator`, `security`, …),
with no credential and no `Host` check. Any local process can read it, and a
web page that rebinds a domain to 127.0.0.1 can read it from the owner's own
browser.

Fix: in `cockpit_server.py`, refuse any `Host` that is not `127.0.0.1:<port>`
or `localhost:<port>` (this ends rebinding for every file), and require the
cockpit token for `data/`. The page already holds the token from its URL;
`snapshot.js` sends it as a header. Done-check: a foreign Host gets 403, `data/`
with no token gets 401, and the cockpit renders through its xvfb check.

### F3 — llama-server answers any caller and any web origin (checked, medium)

The chat model (`:18703` → `:18713`) and the embedder (`:18706` → `:18716`)
run with no `--api-key`, accept any `Host`, and echo any `Origin` with
`Access-Control-Allow-Credentials: true`. Any page the owner visits can run
completions on the local model and read the output; any local process can
bypass hai-context's caps and ledger, which `ENGINEERING.md` requires every
model call to go through. Chromium's Local Network Access prompt may stop the
page case; other browsers do not.

Fix: mint a backend key at install (`machine/install/install.sh`, idempotent,
like the other tokens), hand it to both llama-server units with
`--api-key-file` through `LoadCredential=`, and have hai-context send it
upstream. hai-context has no upstream-key setting today, so this adds one
(`HAI_CONTEXT_UPSTREAM_KEY_FILE`, read when called). The memoryfield
`llamacpp_embedder` sends the same key. `/health` and `/v1/models` stay
public in llama-server, so doctor and `wait-healthy.sh` are unaffected. The
evals scripts that hit `:18703` directly take the key from the same file.
Done-check: an unauthenticated completion on `:18703` gets 401, a cockpit chat
answers, and a memoryfield search returns hits.

Done 2026-10-22 (hai-os `eeabbc3`, hai-context `9cdde35`, hai-surface `dbc3095`), with
one change of shape: the units mint the key themselves (`machine/boot/llama-key.sh` as
`ExecStartPre`, into `~/.config/hai/credentials/llama`) instead of `LoadCredential=`.
git_sync updates the symlinked units before `install.sh` is re-run, and a unit whose
credential source is missing never starts, so the other box would have lost its model
on the pull. Measured live: all four ports answer `/health` and refuse a chat,
an embedding and `/props` with no key (401); a chat through the engine and through
hai-context answers; the embedder returns 768-d vectors; the GPU dot reads `/props`.
A `hai-memory serve` started before the change keeps the old embedder and gets 401
until its Claude Code session reconnects the MCP server (`/mcp`) or restarts.

### F4 — Model and runner downloads are pinned to nothing (checked, medium)

`machine/install/model-backend.sh` fetches the GGUFs from `resolve/main` (a
moving branch) and checks size only. Its comment says the realistic failure
is a truncated transfer, not a tampered file. The video's case is a tampered
file, and another person installs this engine on their own box. The llama.cpp
release is pinned by tag (`b10853`) but its hash is not checked.

Fix: pin each default URL to a commit (`resolve/<sha>`), and check sha256
after download against a value in the script. A `HAI_*_URL` override skips
the check unless `HAI_*_SHA256` is also given. Values measured 2026-10-22:

| file | revision | sha256 |
|---|---|---|
| unsloth/NVIDIA-Nemotron-3-Nano-4B-GGUF · UD-Q4_K_XL | `8e81be55c5aa3d63bb82b6ceec62d50805d9e1bb` | `9efead1e9e5ae0e9c7cb1822ca2e5e1b50fb8c2f872071b9b217801e5eb474a9` |
| nomic-ai/nomic-embed-text-v1.5-GGUF · Q8_0 | `0188c9bf409793f810680a5a431e7b899c46104c` | `3e24342164b3d94991ba9692fdc0dd08e3fd7362e0aacc396a9a5c54a544c3b7` |
| Qwen/Qwen3-0.6B-GGUF · Q8_0 | `23749fefcc72300e3a2ad315e1317431b06b590a` | `9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031` |
| llama.cpp b10853 · ubuntu-vulkan-x64 | tag `b10853` | `f3a66c8e676f4aa2f5a7c9383590f6937ba00df3948b7496f7a64bf1ae9f70a6` |
| llama.cpp b10853 · ubuntu-x64 | tag `b10853` | `e995f96f3b82732e831ffbb540161cc2e45e0a7ee33db9340925563b37ecb3b6` |

Done-check: a test feeds `fetch_model` a file with the right size and the
wrong hash, and the script fails and deletes it.

### Register only (no code)

- Interactive agents in the cockpit's terminals (omp, Claude Code) run as the
  owner with his whole home directory and the network. This is by design: the
  owner supervises them, and the gate asks at the `interactive` bar. Belongs
  in `machine/THREAT_MODEL.md`, beside the shell_exec entry.
- ActivityWatch's API has no auth by upstream design. It refuses rebinding,
  and F1 removes the sandbox's route to it.
- The llama.cpp runner is at b10853 (2026-08-31). It sits behind loopback, and
  after F3 behind a key. Moving builds stays a deliberate `HAI_LLAMA_BUILD`
  bump with its hash added to F4's table.

## Order

F4 (smallest, no runtime change) → F2 → F3 → F1. F1 needs F3's key only if the
bridge exposes the raw backend, which it does not: it bridges hai-context.
