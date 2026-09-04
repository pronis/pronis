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
proxy is in front of the target model — the ≤2GB B5 plumbing GGUF for a
smoke test, Nemotron 3 Nano once RULES.md's default model is served
locally (RULES.md, decided 2026-09-04). Nothing here starts that server;
point `--base-url` at one already running.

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
