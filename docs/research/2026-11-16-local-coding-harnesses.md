# Local coding harnesses for Qwen3.6-35B-A3B: claims checked and headless recipes

Researched 2026-11-16. Every number below was read on the primary page named in Sources; nothing was installed or run. Package metadata comes from the npm registry and npm downloads API on 2026-11-16 (downloads are the week 2026-11-09 to 2026-11-15).

## Verdict per claim

| # | Claim | Verdict | What the primary source says |
| --- | --- | --- | --- |
| 1a | 1,360-run benchmark: Pi 76.9, Qwen Code 75.0, Claude Code 66.2, OpenCode 63.8, Aider 62.5 | confirmed | neuralnoise post: Pi 123/160 (76.9%), Qwen Code 120/160 (75.0%), Claude Code 106/160 (66.2%), OpenCode 102/160 (63.8%), Aider 100/160 (62.5%), a Q4 sweep of "17 model-quants x 5 harnesses x 16 tasks = 1360 runs". Author calls it WIP and wants "a careful re-run before I'd trust the rankings to two decimal places". 16 tasks, 7 languages. |
| 1b | Qwen3.6-35B-A3B + Qwen Code 15/16; Qwen3.6-27B + Pi 16/16 | confirmed | 35B-A3B UD-Q4_K_XL + Qwen Code 15/16 (~108 s/task); 27B UD-Q4_K_XL + Pi 16/16 (~207 s/task). |
| 1c | The github.com/neurocat-ai/local-coding-agent-benchmark repo is the benchmark | wrong | That repo is a different study: 12 runs on ERP tasks, A100 80 GB, Qwen Code / OpenHands / Codex. It does not hold the 1,360-run numbers. The post links no repo I could confirm. |
| 1d | Settings of those runs | partly | Stated: 131072 context, llama-server `--flash-attn on --cache-type-k q8_0 --cache-type-v q8_0 --jinja -np 1`, and for the 35B-A3B `--chat-template-kwargs '{"enable_thinking":false}'` (thinking OFF). Pi `models.json` example had `contextWindow 131072`, `maxTokens 16384`. Temperature and other sampling: not stated anywhere I could read. Thinking for the other models: not stated. |
| 1e | Plain Pi beat Oh My Pi 20/30 vs 17/30 (composio) | partly | Numbers confirmed: Pi 20/30 (66.7%), OMP 17/30 (56.7%). But the model was DeepSeek V4 Flash through a hosted API (not local), tasks were 30 Composio MCP tool-use tasks, 900 s limit, "Pi ran on high reasoning instead of max", 24 of 30 Pi trials used the official DeepSeek API vs OpenRouter. No OMP settings stated. Weak evidence for a local Qwen. |
| 2a | little-coder 45.56% Aider Polyglot with Qwen3.5-9B vs 19.11% vanilla Aider | confirmed | README: 45.56% mean of two runs (v0.0.2, paper) vs 19.11% matched-model Aider (43 of 225). Note: that run was the older pre-Pi Python version. v0.0.5 reached 78.67% with Qwen3.6-35B-A3B on llama.cpp, also the older version. |
| 2b | Terminal-Bench 2.0: 9.2% (9B), 24.6% (35B-A3B) | confirmed | README: 35B-A3B v0.1.13 "24.6 % +- 3.2" (89 tasks x 5 trials), rank 120; 9B v0.1.24 "9.2 % +- 2.4", rank 142. Self-reported; the tbench.ai leaderboard page I fetched rendered empty, so not independently checked. |
| 2c | Mechanisms: write guard, read-before-edit, thinking cap 2048, JIT skills, tool-call repair, quality monitor, test-feedback retry, context watchdog | partly | Present: write guard, read-before-edit (read-guard-edit), thinking cap (but default budget is 4096 per profile, 3000 for terminal_bench overrides, not 2048; 2000 only for the gaia override), skill injection, output-parser repair, quality monitor, context watchdog (compacts at 80% by default). "Test-feedback retry" is not named in the README; the package has no extension of that name. |
| 3a | Villani Code 196/445 on Terminal-Bench 2.0 with Qwen3.6-27B | confirmed | pi-villani README: "196/445 lower-bound score", 44.0%, 89 tasks x 5. Self-reported, unverified by the benchmark team (per a third-party listing). |
| 3b | 38/60 vs Claude Code 26/60 at 9B | confirmed | README: Villani + Qwen3.5 9B 38/60 (63.3%), Claude Code + same model 26/60 (43.3%); won 6, tied 6, lost 0 tasks. |
| 4 | pi-gemma-agent "verified-step" prompt | partly | The repo exists. FINDINGS.md has no literal "verified-step" prompt; the prompt is `setup/method.md` (decompose, read first, replicate structure, one step then verify, test and iterate, do not pile up complexity). Results are for Gemma 4 12B via vLLM, not Qwen: Pi 2 rungs on the OpenAI-completions channel, 5 on the Anthropic Messages channel, 9 with read-first + `--thinking high` + structural feedback. Applied with `pi --append-system-prompt`. |
| 5 | Anthropic "Memento" on Pi | confirmed | Anthropic post (self-replicating-ai): "a harness we built on top of the open-source" Pi, "forked off of the Pi coding agent". Periodically starts a fresh instance with the previous workspace and a short notebook of strategies tried, failures and performance. 1.5 h per iteration, 6 h total. Authors say it is "not a universally strong harness". It is a long-horizon research harness, not a ready tool. |
| 6 | Qwen's recommended sampling and thinking for coding | confirmed (see below) | Model card numbers below. The card gives no explicit "thinking on for agentic coding" recommendation. |
| 7 | CMU "Better Harnesses, Smaller Models" paper | confirmed | arXiv:2607.08938, "Better Harnesses, Smaller Models: Building 90% Cheaper Agents via Automated Harness Adaptation", Chenyang Yang, Xinran Zhao, Tongshuang Wu, Christian Kastner, submitted 9 July 2026. Affiliation not shown on the abstract page (Kastner and Wu are CMU). It is about business tasks with an automated harness optimizer (best SLM agent 89.7% of frontier at 4% of cost), not coding-agent harness choice. Do not confuse with arXiv:2609.20804 (harness design for coding agents, other authors). |

### Qwen3.6-35B-A3B model card sampling (claim 6)

- Thinking, general: temperature 1.0, top_p 0.95, top_k 20, min_p 0.0, presence_penalty 1.5, repetition_penalty 1.0.
- Thinking, precise coding (e.g. WebDev): temperature 0.6, top_p 0.95, top_k 20, min_p 0.0, presence_penalty 0.0, repetition_penalty 1.0.
- Non-thinking (instruct): temperature 0.7, top_p 0.80, top_k 20, min_p 0.0, presence_penalty 1.5, repetition_penalty 1.0.
- Output length: 32,768 tokens for most queries; 81,920 for hard math and competition programming.
- Disable thinking: `"chat_template_kwargs": {"enable_thinking": false}`. `/think` and `/nothink` are not supported.
- `"chat_template_kwargs": {"preserve_thinking": true}` keeps thinking from earlier turns; the card says it "is particularly beneficial for agent scenarios".
- Little-coder's own profiles run temperature 0.3 (0.2 on terminal_bench) with `max_tokens 4096`, below Qwen's 0.6 for coding. Its 24.6% is therefore not at Qwen's recommended settings.
- Implication for the Tiiny: the 1,360-run benchmark ran the 35B-A3B with thinking OFF and still got 15/16 with Qwen Code. At ~24 tok/s generation, thinking on is expensive; thinking off with the non-thinking sampling set is the measured-good baseline, thinking on with temperature 0.6 is Qwen's coding setting and untested here.

## How to run each harness headless

All four read a custom OpenAI-compatible base URL and a bearer token. Placeholders: `BASE` (ends in `/v1`), `TOKEN`, `MODEL_ID`. Per the house rule, the token should come from an env var read by the tool, never be pasted on a command line.

### Pi (original), package `@earendil-works/pi-coding-agent`, command `pi`

- Package: `@earendil-works/pi-coding-agent` 1.5.2, published 2026-11-10 by GitHub Actions trusted publisher (OIDC); maintainers mitsuhiko, badlogic, rwachtler; 6,307,903 downloads last week; bin `pi`. The old scope `@mariozechner/pi-coding-agent` is deprecated ("please use @earendil-works/pi-coding-agent instead going forward"), last version 0.73.1 (2026-05-07). Install per docs: `npm install -g --ignore-scripts @earendil-works/pi-coding-agent`.
- Config: `~/.pi/agent/models.json` (directory override `PI_CODING_AGENT_DIR`). Docs: "Use `models.json` when an endpoint speaks an API Pi already supports." Example:

```json
{
  "providers": {
    "tiiny": {
      "baseUrl": "BASE",
      "api": "openai-completions",
      "apiKey": "$TIINY_TOKEN",
      "models": [
        {
          "id": "MODEL_ID",
          "reasoning": true,
          "contextWindow": 131072,
          "maxTokens": 16384,
          "compat": { "thinkingFormat": "qwen-chat-template" },
          "samplingParams": {
            "temperature": 0.7,
            "top_p": 0.8,
            "top_k": 20,
            "presence_penalty": 1.5
          },
          "samplingParamsByThinkingLevel": {
            "high": {
              "temperature": 0.6,
              "top_p": 0.95,
              "top_k": 20,
              "presence_penalty": 0.0
            }
          }
        }
      ]
    }
  }
}
```

- `apiKey` accepts "a literal key, `$NAME` environment interpolation, or `!command` output". `contextWindow` default 128000, `maxTokens` default 16384. `compat.thinkingFormat: "qwen-chat-template"` "uses chat_template_kwargs.enable_thinking and preserve_thinking"; `"chat-template"` sends configurable `chatTemplateKwargs`. `samplingParams` are "merged into every request body" for openai-completions; `samplingParamsByThinkingLevel` keys are `off|minimal|low|medium|high|xhigh|max`. With `--thinking off`, the "off" sampling and enable_thinking=false should apply (verify on the wire once; I did not run it).
- Command: `TIINY_TOKEN=... pi --offline --print --provider tiiny --model MODEL_ID --thinking off --no-session --append-system-prompt ./extra.md "PROMPT"`
- Docs: "`-p`, `--print` Run the supplied prompts, write the final assistant text to stdout, then exit"; `--mode json` "write JSONL events to stdout, then exit" (`pi --mode json "..." > events.jsonl`; first record is a session header, strict LF-delimited JSONL, diagnostics on stderr). `--append-system-prompt <text|path>` "Appends text or an existing file to the system prompt and is repeatable".
- Session log: JSONL under `~/.pi/agent/sessions/` grouped by working directory; `--session-dir <dir>` / `PI_CODING_AGENT_SESSION_DIR` / `sessionDir` setting; `--no-session` keeps it in memory. Drop `--no-session` to keep a log, or use `--mode json` for the event stream.
- Network beyond the model: `--offline` "Disables automatic network activity, including model catalog refreshes. Equivalent to `PI_OFFLINE=1`." `PI_SKIP_VERSION_CHECK` "Disable the `pi.dev` latest-version request". `PI_TELEMETRY=0` (or setting `enableInstallTelemetry: false`) turns off "anonymous install/update reporting and selected provider attribution headers"; the setting "Does not control update checks", so set both.
- Default tools: read, bash, edit, write. Project-local config is trust-gated (`-na/--no-approve` ignores it).

### little-coder, package `little-coder`, command `little-coder` (Pi plus extensions)

- Package: `little-coder` 1.20.0, published 2026-09-18, single maintainer itayinbar, `_npmUser` the same (no trusted publisher / provenance), 1,014 downloads last week, bin `little-coder`. Depends on `@earendil-works/pi-coding-agent ^0.83.0`, `playwright ^1.59.1`, `@sinclair/typebox`. Installing it pulls Playwright (browser tool). Requires Node 22.19+. Do not use the `curl | bash` installer for a supply-chain check; use npm and read the tarball.
- Config: `$LITTLE_CODER_MODELS_FILE`, else `$XDG_CONFIG_HOME/little-coder/models.json`, else `~/.config/little-coder/models.json`. Format is the same shape as Pi's: top-level `"default"` and `"providers"`; "each top-level provider key in your override file fully replaces the same key in the shipped models.json". Shipped defaults are `contextWindow 32768`, `maxTokens 4096` and baseUrl `http://127.0.0.1:8888/v1`, so override both for 131072.

```json
{
  "default": "tiiny/MODEL_ID",
  "providers": {
    "tiiny": {
      "api": "openai-completions",
      "baseUrl": "BASE",
      "apiKey": "TIINY_TOKEN",
      "models": [
        {
          "id": "MODEL_ID",
          "name": "Qwen3.6-35B-A3B (Tiiny)",
          "reasoning": true,
          "input": ["text"],
          "contextWindow": 131072,
          "maxTokens": 4096,
          "cost": { "input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0 }
        }
      ]
    }
  }
}
```

(In the shipped models.json `apiKey` is the NAME of an env var, e.g. `"LLAMACPP_API_KEY"`; it is Pi's `$NAME`/literal semantics, so confirm with `little-coder --list-models` before trusting it.)

- Per-model sampling, thinking cap and token limits are NOT in models.json but in `.pi/settings.json` under `little_coder.model_profiles["<provider>/<id>"]`: `max_tokens`, `thinking_budget`, `temperature`, `skill_token_budget`, `knowledge_token_budget`, `max_retries`, `benchmark_overrides`. Shipped profile for 35B-A3B: max_tokens 4096, thinking_budget 4096, temperature 0.3. `LITTLE_CODER_THINKING_BUDGET` env is used when the profile has none. Where a user-level override of that file is read I could not confirm from the README; it ships inside the package (`.pi/settings.json`). `enable_thinking` handling and any chat_template_kwargs plumbing: not documented; the thinking-budget extension caps thinking tokens mid-flight and "retries with thinking off".
- Command: `LLAMACPP_API_KEY=noop LITTLE_CODER_PERMISSION_MODE=accept-all PI_OFFLINE=1 little-coder -p --model tiiny/MODEL_ID "PROMPT"` (README documents `-p` and `--model`; `--mode json` is not documented but the launcher uses `--mode json -p` for child sessions; `--list-models` verifies). It passes unknown flags through to Pi, but the launcher filters some; test `--append-system-prompt` once. Note: `LITTLE_CODER_UPDATE_PROMPT_TIMEOUT=0` makes the launcher wait forever for the update prompt per README ("0 or off makes it wait forever"), which would hang headless; do not set it. Without it the prompt auto-continues after 10 s. The launcher has a `--no-update-check` flag in code (used on its own relaunch); I saw it in `bin/little-coder.mjs`, not in the README.
- Permissions: default `LITTLE_CODER_PERMISSION_MODE=auto` blocks shell commands not on a safe-prefix whitelist; `accept-all` skips the gate (the benchmark runner uses it).
- Session log: README does not say; it inherits Pi, so `~/.pi/agent/sessions/` (not verified for little-coder). Telemetry: not mentioned in the README; the pi base telemetry/version-check switches apply (`PI_TELEMETRY=0`, `PI_SKIP_VERSION_CHECK`, which little-coder defaults to 1). The launcher itself checks npm for a new version every 12 hours (cached); only an explicit disable flag is not documented.

### Villani, package `@mmprotest/pi-villani` (Pi extension; the agent is a separate downloaded runtime)

- Package: `@mmprotest/pi-villani` 0.1.5, published 2026-06-29, single maintainer mmprotest, no trusted publisher, 9 downloads last week. Depends on adm-zip, tar, `@earendil-works/pi-ai`.
- It is not a standalone CLI. Install: `pi install npm:@mmprotest/pi-villani`; use: `/villani <task>`. README: "The page doesn't describe a headless mode" (nothing about headless, base URL, env or telemetry). Whether `pi -p "/villani <task>"` runs extension commands is unverified; I would not assume it.
- Network at runtime (read from the package's `dist/runtime.js`): on first use it downloads `https://github.com/mmprotest/villani-code/releases/download/pi-villani-runtime-v0.1.5/<asset>.tar.gz` plus `checksums.txt` from the same release into `~/.cache/pi-villani/runtime` and runs that binary. The checksum comes from the same release, so it detects corruption, not tampering. `VILLANI_COMMAND` points it at your own runtime and skips the download. `VILLANI_USE_PI_MODEL=false` with `VILLANI_MODEL` bypasses Pi's model; otherwise a local proxy on 127.0.0.1 forwards Pi's selected model, so the Pi `models.json` above carries the base URL and token. `VILLANI_PI_DEBUG=1` enables debug logs.
- Verdict: weakest candidate to run unattended. Adoption is tiny, the benchmark figure is self-reported, the runtime is a downloaded binary, and there is no documented headless path. Skip unless the Villani Code repo itself documents a CLI (I could not find that repo's docs; the search returned nothing).

### Qwen Code, package `@qwen-code/qwen-code`, command `qwen`

- Package: `@qwen-code/qwen-code` 0.27.4, published 2026-11-15 via GitHub Actions trusted publisher (OIDC); 8 maintainers (dragonzhang1024, yiliang114, natsueme, koalazf99, ranpox, pomelo-nwu, tanzhenxin, mingholy); 176,982 downloads last week; bin `qwen`; repo QwenLM/qwen-code.
- Config: `~/.qwen/settings.json`. Docs example shape (from the Coding Plan section, adapted):

```json
{
  "modelProviders": {
    "openai": [
      {
        "id": "MODEL_ID",
        "name": "Qwen3.6-35B-A3B (Tiiny)",
        "baseUrl": "BASE",
        "envKey": "TIINY_TOKEN",
        "generationConfig": {
          "contextWindowSize": 131072,
          "timeout": 600000,
          "extra_body": {
            "chat_template_kwargs": { "enable_thinking": false }
          },
          "samplingParams": {
            "temperature": 0.7,
            "top_p": 0.8,
            "top_k": 20,
            "presence_penalty": 1.5,
            "max_tokens": 16384
          }
        }
      }
    ]
  },
  "security": { "auth": { "selectedType": "openai" } },
  "model": { "name": "MODEL_ID" },
  "privacy": { "usageStatisticsEnabled": false },
  "general": { "enableAutoUpdate": false }
}
```

Docs: `extra_body` "allows you to add custom parameters to the request body ... supported for OpenAI-compatible providers"; `contextWindowSize` for a model defined in `modelProviders` goes "in that provider entry's `generationConfig` instead of the top-level `model.generationConfig`"; `samplingParams` example shows `temperature`, `top_p`, `max_tokens`; `timeout` default 120000 ms (a 55 tok/s prompt on a big context can exceed that, so raise it). The key is read from the env var named by `envKey` (or an `env` block in settings.json). Whether `top_k` and `presence_penalty` pass through `samplingParams` is not shown in the docs I read; `extra_body` is the safe carrier for them.

- Command: `TIINY_TOKEN=... qwen -p "PROMPT" --model MODEL_ID --approval-mode yolo --output-format stream-json --append-system-prompt "EXTRA" --max-session-turns 60 --max-wall-time 30m`. Docs: "Use the `--prompt` (or `-p`) flag to run in headless mode"; `--output-format` `text|json|stream-json`; `--append-system-prompt` "Append extra instructions to the main session system prompt for this run"; `--yolo/-y` "Auto-approve all actions"; `--approval-mode` `plan|default|auto-edit|auto|yolo`; `--max-session-turns`, `--max-wall-time` ("90", "30s", "5m", "1h"), `--max-tool-calls`.
- Session log: "Session data is project-scoped JSONL under `~/.qwen/projects/<sanitized-cwd>/chats`" (needs `general.chatRecording`, default on). Resume with `--continue` / `--resume <id>`.
- Network beyond the model: usage statistics go to "an Alibaba Cloud RUM collection endpoint" for every auth method, including your own API key; opt out with `privacy.usageStatisticsEnabled: false` or env `QWEN_USAGE_STATISTICS_ENABLED=false` (env wins). OpenTelemetry export is separate and off unless `QWEN_TELEMETRY_ENABLED` / `--telemetry`. `general.enableAutoUpdate: false` stops update checks and installs. Optional OpenAI request logging: `model.enableOpenAILogging`, `model.openAILoggingDir` (useful to see the exact wire body once).

## Reading across the evidence

- Only the Qwen Code and Pi rows are directly comparable to the person's setup: same model family, llama.cpp, 131072 context, thinking off. 15/16 (Qwen Code) vs 16/16 (Pi on the 27B) is a one-task difference on a 16-task set; the post itself calls the ranking provisional. No evidence here shows either harness beating the other on the 35B-A3B.
- Pi-vs-OMP (20/30 vs 17/30) used a cloud DeepSeek model and different reasoning levels; it does not show OMP loses on a local Qwen.
- little-coder and Villani numbers are self-reported on Terminal-Bench (24.6% and 44.0% for a larger model); neither was verified against the leaderboard, and little-coder's best number was with an older harness version.
- Not tested anywhere: any harness on the Tiiny at 24 tok/s / 55 tok/s prompt. At 55 tok/s prompt processing a 131k context refill is about 40 minutes, so prompt-cache behaviour and compaction matter more than harness extras; Pi's docs mention `--ctx-checkpoints 32 --checkpoint-min-step 0` for Qwen3.5-style hybrid models that cannot rewind a partial cache (relevant to llama.cpp serving, not claimed for the Tiiny).

## Sources

- https://neuralnoise.com/2026/harness-bench-wip/ (claim 1a, 1b, 1d)
- https://github.com/neurocat-ai/local-coding-agent-benchmark (claim 1c, a different study)
- https://composio.dev/content/pi-vs-omp (claim 1e)
- https://github.com/itayinbarr/little-coder and https://cdn.jsdelivr.net/npm/little-coder@1.20.0/README.md (claim 2; also `.pi/settings.json`, `models.json`, `bin/little-coder.mjs`, `.pi/extensions/thinking-budget/index.ts` in the same tarball)
- https://cdn.jsdelivr.net/npm/@mmprotest/pi-villani@0.1.5/README.md and the npm tarball https://registry.npmjs.org/@mmprotest/pi-villani/-/pi-villani-0.1.5.tgz (claim 3, runtime download)
- https://github.com/Romiltec/pi-gemma-agent (docs/FINDINGS.md, setup/method.md) (claim 4)
- https://www.anthropic.com/research/self-replicating-ai (claim 5)
- https://huggingface.co/Qwen/Qwen3.6-35B-A3B (claim 6)
- https://arxiv.org/abs/2607.08938 (claim 7); not to be confused with https://arxiv.org/abs/2609.20804
- https://cdn.jsdelivr.net/npm/@earendil-works/pi-coding-agent@1.5.2/docs/cli.md, models.md, models-configuration.md, environment-variables.md, settings.md, sessions.md, json.md (Pi docs, same path under /docs/)
- https://pi.dev/changelog/2026/5/7/pi-has-a-new-home (scope move to @earendil-works)
- https://cdn.jsdelivr.net/gh/QwenLM/qwen-code@main/docs/users/features/headless.md, users/configuration/settings.md, users/configuration/auth.md, users/support/tos-privacy.md, developers/development/telemetry.md (Qwen Code docs)
- https://registry.npmjs.org/<package> and https://api.npmjs.org/downloads/point/last-week/<package> (publisher, version, date, downloads)
- https://www.tbench.ai/leaderboard/terminal-bench/2.0 (fetched empty; Terminal-Bench figures not independently checked)
