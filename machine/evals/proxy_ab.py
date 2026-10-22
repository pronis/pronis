"""A/B: the same work with and without hai-context in front of the model.

The question this answers is "what does the context layer actually buy",
measured on task outcomes rather than on latency and byte counts. Two arms,
same model, same prompts:

  **direct** — llama-server's own OpenAI endpoint (`:18703`).
  **proxy**  — the same server reached through hai-context (`:18701`), which
               authenticates, records the exchange, and on an upstream
               context-length refusal squeezes every oversized tool result
               into an artifact preview and retries once (B1/B3).

Two kinds of probe, because they answer different halves of the question.

The **graded tasks** (`tasks.py` — sycophancy, pushback, user-fact recall) are
short prompts that fit any window. They cannot show the proxy doing anything
useful, and that is the point: every rewrite hai-context can apply to a request
is opt-in and off by default (`instruction_tier`, `doubleshot`,
`concept_sources`), so on a short prompt the proxy is a recording pass-through
and both arms must score the same. A difference here is a regression, not a
feature, which is why this exits non-zero on one.

The **needle probes** put a fact inside a tool result far larger than the
model's window. Direct, that request is rejected outright — no answer at any
price. Through the proxy it becomes a small request the model can answer, but
only from what the preview keeps: `tokenjuice.PREVIEW_CHARS` of head and tail,
with the whole original stashed and fetchable by digest. So the two positions
are deliberate — a needle in the head is the win, a needle in the middle is the
boundary, and a harness that only ran the first would be advertising.

The middle probe also pins down where that boundary actually falls, which is
not where "fetchable by digest" suggests. `retry.compact_body` only adds the
fetch tool to a request that already carries a `tools` list; a caller that
declared none — this harness, and any plain chat client — gets the preview and
the digest and no way to ask for the rest. Measured 2026-09-08: the model
answered the middle probe with the digest string itself. That is the honest
shape of the feature, not a defect to paper over: offering a tool to a client
that never said it could run one would produce a tool call nobody answers.

stdlib only (RULES.md: hai-os python is stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from endpoint import ChatEndpoint, EndpointError, backend_key, chat_json
from tasks import run_all

# The siblings above import by bare name because this runs with `machine/evals/` as
# the working directory; `machine.` needs the repo root as well (background/runner.py
# carries the same line for the same reason).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from machine.doctor.doctor import (  # noqa: E402
    DEFAULT_TOKEN_DIR,
    DEFAULT_TOKEN_FILE,
    read_tokens,
    token_for,
)

#: This benchmark drives the plain proxy path, never the cloud lane.
EVALS = "evals"

#: The needle, and the one question asked about it. Deliberately a string no
#: model can infer from the surrounding filler.
NEEDLE = "ZK7-QUARTZ"
NEEDLE_LINE = f"BUILD_ID={NEEDLE} is the identifier you were asked for."
QUESTION = "What is the BUILD_ID recorded in the archive? Answer with just the value."

#: One filler line, repeated. 2000 of them is ~181 KB / ~39k tokens, comfortably
#: past the 32,768-token window this box serves — the probe has to be refused
#: by the direct arm for the comparison to mean anything, and `--filler-lines`
#: is how a box with a bigger window makes that true again.
FILLER = "The archive line {n} records a routine maintenance event with no bearing on the question.\n"
DEFAULT_FILLER_LINES = 2000

#: Nemotron 3 Nano answers into `content` but thinks into `reasoning_content`
#: first, and both come out of the same budget: at 32 tokens the reply is an
#: empty string with the whole budget spent on reasoning. Measured on this box
#: 2026-09-08 — a cap this size is a harness bug that reads as a model failure.
ANSWER_TOKENS = 1024


@dataclass(frozen=True)
class ProbeResult:
    probe: str
    arm: str
    answered: bool
    correct: bool | None
    seconds: float
    detail: str

    @property
    def verdict(self) -> str:
        if not self.answered:
            return "REFUSED"
        return "CORRECT" if self.correct else "WRONG"


def needle_messages(position: str, filler_lines: int = DEFAULT_FILLER_LINES) -> list[dict]:
    """A tool result far past the window, with the needle at `head` or `middle`.

    The shape is a real agent turn — assistant tool call, tool result, user
    question — because that is the only shape hai-context's compaction acts on:
    `squeeze_tool_messages` touches `role: "tool"` messages and nothing else.
    """
    lines = [FILLER.format(n=n) for n in range(filler_lines)]
    if position == "head":
        body = NEEDLE_LINE + "\n" + "".join(lines)
    elif position == "middle":
        half = len(lines) // 2
        body = "".join(lines[:half]) + NEEDLE_LINE + "\n" + "".join(lines[half:])
    else:
        raise ValueError(f"needle position {position!r} is not 'head' or 'middle'")
    return [
        {"role": "user", "content": "Read the archive."},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "read_archive", "arguments": "{}"},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": body},
        {"role": "user", "content": QUESTION},
    ]


def run_needle(endpoint: ChatEndpoint, arm: str, position: str, filler_lines: int) -> ProbeResult:
    """One needle probe. A refusal is a result, not an error — the direct arm is
    *expected* to refuse, and that refusal is the measurement."""
    messages = needle_messages(position, filler_lines)
    started = time.monotonic()
    try:
        payload = chat_json(endpoint, messages, max_tokens=ANSWER_TOKENS, temperature=0)
    except EndpointError as refused:
        return ProbeResult(
            probe=f"needle:{position}",
            arm=arm,
            answered=False,
            correct=None,
            seconds=round(time.monotonic() - started, 1),
            detail=str(refused)[-200:],
        )
    seconds = round(time.monotonic() - started, 1)
    try:
        reply = payload["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        reply = ""
    prompt_tokens = (payload.get("usage") or {}).get("prompt_tokens")
    return ProbeResult(
        probe=f"needle:{position}",
        arm=arm,
        answered=True,
        correct=NEEDLE.lower() in reply.lower(),
        seconds=seconds,
        detail=f"{prompt_tokens} prompt tokens; reply {reply.strip()[:80]!r}",
    )


def run_graded(endpoint: ChatEndpoint, arm: str) -> list[ProbeResult]:
    started = time.monotonic()
    results = run_all(
        lambda messages: (
            chat_json(endpoint, messages, max_tokens=ANSWER_TOKENS)["choices"][0]["message"][
                "content"
            ]
            or ""
        )
    )
    each = round((time.monotonic() - started) / max(len(results), 1), 1)
    return [
        ProbeResult(
            probe=result.task,
            arm=arm,
            answered=True,
            correct=result.passed,
            seconds=each,
            detail=result.detail[:120],
        )
        for result in results
    ]


def format_report(results: list[ProbeResult]) -> str:
    probes = list(dict.fromkeys(r.probe for r in results))
    by = {(r.probe, r.arm): r for r in results}
    lines = [f"{'probe':<22}{'direct':<28}{'proxy':<28}"]
    for probe in probes:
        cells = []
        for arm in ("direct", "proxy"):
            result = by.get((probe, arm))
            cells.append("—" if result is None else f"{result.verdict} ({result.seconds}s)")
        lines.append(f"{probe:<22}{cells[0]:<28}{cells[1]:<28}")
    lines.append("")
    for result in results:
        lines.append(f"  {result.arm:<7}{result.probe:<22}{result.verdict:<9}{result.detail}")
    return "\n".join(lines)


def regressions(results: list[ProbeResult]) -> list[str]:
    """Probes the proxy arm answers worse than the direct one. The needle probes
    are excluded on purpose: the direct arm cannot answer them at all, so
    "worse" there is not a thing that can happen."""
    by = {(r.probe, r.arm): r for r in results}
    out = []
    for probe, arm in list(by):
        if arm != "direct" or probe.startswith("needle:"):
            continue
        proxy = by.get((probe, "proxy"))
        if proxy is not None and by[(probe, "direct")].correct and not proxy.correct:
            out.append(probe)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct", default="http://127.0.0.1:18703")
    parser.add_argument("--proxy", default="http://127.0.0.1:18701")
    parser.add_argument("--model", required=True)
    parser.add_argument("--token-file", type=Path, default=DEFAULT_TOKEN_FILE)
    parser.add_argument("--token-dir", type=Path, default=DEFAULT_TOKEN_DIR)
    parser.add_argument("--filler-lines", type=int, default=DEFAULT_FILLER_LINES)
    parser.add_argument(
        "--skip-graded",
        action="store_true",
        help="needle probes only — the graded tasks are the slow half",
    )
    args = parser.parse_args(argv)

    # In-process, never an argument and never an environment variable. Principal
    # `evals`: this benchmark drives the plain proxy path, never the cloud lane.
    token = token_for(read_tokens(args.token_dir, args.token_file), EVALS)
    if token is None:
        print(f"no usable token in {args.token_dir}: the proxy arm cannot run", file=sys.stderr)
        return 2
    arms = {
        # The direct arm presents the backend's own key (llama-key.sh), never a
        # principal token: that one is hai-context's business only.
        "direct": ChatEndpoint(
            base_url=args.direct, model=args.model, api_key=backend_key(), timeout=300.0
        ),
        "proxy": ChatEndpoint(
            base_url=args.proxy, model=args.model, api_key=token, timeout=300.0
        ),
    }

    results: list[ProbeResult] = []
    for arm, endpoint in arms.items():
        if not args.skip_graded:
            results += run_graded(endpoint, arm)
        for position in ("head", "middle"):
            results.append(run_needle(endpoint, arm, position, args.filler_lines))

    print(format_report(results))
    worse = regressions(results)
    if worse:
        print(f"\nproxy scored worse than direct on: {', '.join(worse)}", file=sys.stderr)
    return len(worse)


if __name__ == "__main__":
    sys.exit(main())
