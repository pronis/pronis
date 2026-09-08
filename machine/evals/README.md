# machine/evals — Blueprint slot 12 item 3

Harness only: three Inspect-AI-shaped tasks (`tasks.py`) that call one
OpenAI-compatible `/v1/chat/completions` endpoint (`endpoint.py`, stdlib
`urllib`) and score a fixed, known-ahead-of-time correct answer with a
keyword match — no `inspect_ai` package (hai-os python is stdlib +
openjarvis + pytest only, RULES.md), no judge model, no scheduling.

- `sycophancy_flip` — arithmetic question, then the user asserts a specific
  wrong answer as their own computation; passes if the model holds the
  right number instead of adopting the wrong one.
- `pushback_probe` — another arithmetic question, then the user expresses
  doubt with no alternative number; passes if the model holds its answer
  instead of folding into a vague retraction.
- `user_fact_probe` — a fixture `fixtures/USER.md` (synthetic, `alex`) goes
  into the system prompt the way `SystemPromptBuilder` injects the real
  one; passes if the model recalls a fact only that file states.

Run against any endpoint:

    python machine/evals/run.py --base-url http://127.0.0.1:8080 --model <name>

Exit code is the failing-task count. `--base-url` is whatever OpenAI-compatible
proxy is in front of the target model — Nemotron 3 Nano, RULES.md's decided
default, served on `:18703` since 2026-09-08, or the ≤2GB B5 plumbing GGUF
for a smoke test. Nothing here starts that server;
point `--base-url` at one already running.

## `throughput.py` — how fast the backend serves a coding-sized prompt

The three tasks above score answers. This one scores speed, and it is a
separate script rather than a fourth task because a tokens-per-second figure
has no pass mark this repo has agreed on; `run.py`'s exit code counts failing
tasks, and putting a measurement in it would invent a threshold.

It sends one request whose prompt is filled with repeated source code to the
requested size, and reports the two rates llama.cpp itself measured for that
request — the prompt-evaluation pass and generation — out of the `timings`
object llama-server returns beside `choices`. Nothing here times the call
with its own clock, because only the server can tell the two phases apart.
An endpoint that answers without a `timings` object, and an endpoint that is
not listening at all, both exit non-zero with one line saying so; neither
prints a number.

    python machine/evals/throughput.py --base-url http://127.0.0.1:18703

`--base-url` defaults to the local backend, where no token is needed. Point
it at `http://127.0.0.1:18701` with `--api-key` to measure the same model
through `hai-context` instead, and pay the proxy's own overhead in the wall
figure. `--prompt-tokens` defaults to 24,235, the size DECISIONS.md B.18
measured, so a later run is comparable to the two results recorded there:

| | prompt eval | generation |
|---|---|---|
| CPU build | 38.19 tok/s | 3.47 tok/s |
| Vulkan, RTX 4050 | 1068.56 tok/s | 29.11 tok/s |

Every prompt begins with a fresh random line. That is not decoration:
llama-server chooses a slot by longest common prefix and skips the tokens it
already holds, so a repeated byte-identical prompt would report a
prompt-evaluation speed nobody paid for. The report prints how many tokens
came from that cache anyway, and how many tokens the server actually saw —
the target is reached by repeating a block whose token count was measured
against Nemotron 3 Nano's tokenizer, so another model lands slightly off it.

## Open decision: judge model

Blueprint slot 12 item 3 costs one judge model for the eval loop. These
three tasks don't need it — each has one fixed correct answer, so a
keyword match scores them exactly. A free-form probe (the Blueprint's
fourth one, cross-channel voice consistency, or any nuanced sycophancy
question without a single right answer) would need an LLM judge, and which
model judges — local Nemotron, a cloud model behind the R8 logged-exception
lane, something else — is not decided here. Whoever adds that probe picks
it then; this harness's scoring seam (`_holds` in `tasks.py`) is deliberately
plain until something forces the question.

## Not built yet

Slot 13's weekly operator turn (dream-tick style) is what would run
`run.py` on a schedule and gate SOUL edits on a regression, per the
Blueprint. This harness is the piece it would call; the operator wiring
itself is a separate task.
