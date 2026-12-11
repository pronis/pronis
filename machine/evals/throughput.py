"""How fast does the backend actually serve a coding-agent-sized prompt?

This measures speed, not correctness, so it is not one of `tasks.py`'s
pass/fail probes and `run.py` does not call it — a tokens-per-second figure
has no threshold this repo has agreed on, and folding it into an exit code
that counts failing tasks would invent one. It is its own script:

    python machine/evals/throughput.py --base-url http://127.0.0.1:18703

Both numbers come from llama.cpp's own per-request counters (the `timings`
object llama-server puts beside `choices`), never from a wall clock this
script keeps, because only the server can separate the prompt-evaluation
pass from generation. An endpoint that does not return `timings` is
reported as unmeasurable rather than approximated.

The recorded baseline is DECISIONS.md B.18: on a 24,235-token prompt the
CPU build managed 38.19 tok/s prompt evaluation and 3.47 tok/s generation,
and the Vulkan build of the same pinned llama.cpp managed 1068.56 and
29.11. `--prompt-tokens` defaults to that size so a later run is comparable
to those two.

stdlib only (RULES.md: hai-os python is stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from endpoint import ChatEndpoint, EndpointError, backend_key, chat_json

#: One block of the filler below, as Nemotron 3 Nano's tokenizer counts it
#: (measured against `POST :18703/tokenize`, 2026-09-08: 772 chars, 184
#: tokens standalone, 183 per block once repeated because the join merges).
#: A different model's tokenizer will land a little off the target, which is
#: why the report prints the size the server actually saw.
_CHUNK_TOKENS = 183

#: DECISIONS.md B.18's prompt size, so the default run is the recorded one.
DEFAULT_PROMPT_TOKENS = 24235

#: Enough generated tokens for the rate to mean something at the CPU build's
#: 3.47 tok/s without turning a slow run into a ten-minute one.
DEFAULT_MAX_TOKENS = 64

#: Source text rather than prose: what fills a coding agent's window is code,
#: and a tokenizer spends its budget differently on the two.
FILLER = '''
def _resolve(node, scope, seen):
    """Walk one binding chain and return the concrete target, or None."""
    if node.name in seen:
        raise CycleError(node.name)
    seen = seen | {node.name}
    binding = scope.get(node.name)
    if binding is None:
        return scope.parent and _resolve(node, scope.parent, seen)
    if binding.kind == "alias":
        return _resolve(binding.target, scope, seen)
    return binding


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self._bindings: dict[str, Binding] = {}

    def get(self, name):
        return self._bindings.get(name)

    def bind(self, name, binding):
        if name in self._bindings:
            raise Redefinition(name)
        self._bindings[name] = binding
'''

QUESTION = "\n\nName the two top-level definitions in the code above. One line."


@dataclass(frozen=True)
class Throughput:
    """One request's timings, as the server reported them."""

    prompt_tokens: int
    prompt_seconds: float
    prompt_per_second: float
    generated_tokens: int
    generated_seconds: float
    generated_per_second: float
    cached_tokens: int
    wall_seconds: float


def build_prompt(target_tokens: int = DEFAULT_PROMPT_TOKENS, nonce: str | None = None) -> str:
    """Repeat the filler until it is about `target_tokens` long, behind a
    unique first line.

    The nonce leads deliberately: llama-server picks a slot by longest common
    prefix and skips the tokens it already has cached, so a second run of a
    byte-identical prompt reports a prompt-evaluation speed nobody paid for.
    """
    repeats = max(1, round((target_tokens - 1) / _CHUNK_TOKENS))
    return f"# session {nonce or uuid.uuid4().hex}\n" + FILLER * repeats


def read_timings(payload: Mapping[str, object], wall_seconds: float) -> Throughput:
    """Pull llama.cpp's counters out of one response body."""
    timings = payload.get("timings")
    if not isinstance(timings, Mapping) or "prompt_per_second" not in timings:
        raise EndpointError(
            "no llama.cpp `timings` in the response, so prompt evaluation and "
            f"generation cannot be told apart: got keys {sorted(payload)}"
        )
    return Throughput(
        prompt_tokens=int(timings.get("prompt_n", 0)),
        prompt_seconds=float(timings.get("prompt_ms", 0.0)) / 1000,
        prompt_per_second=float(timings["prompt_per_second"]),
        generated_tokens=int(timings.get("predicted_n", 0)),
        generated_seconds=float(timings.get("predicted_ms", 0.0)) / 1000,
        generated_per_second=float(timings.get("predicted_per_second", 0.0)),
        cached_tokens=int(timings.get("cache_n", 0)),
        wall_seconds=wall_seconds,
    )


def measure(
    endpoint: ChatEndpoint,
    prompt_tokens: int = DEFAULT_PROMPT_TOKENS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> Throughput:
    """Send one prompt of the requested size and report what it cost."""
    messages = [{"role": "user", "content": build_prompt(prompt_tokens) + QUESTION}]
    started = time.monotonic()
    payload = chat_json(endpoint, messages, max_tokens=max_tokens)
    return read_timings(payload, time.monotonic() - started)


def format_report(result: Throughput) -> str:
    return "\n".join(
        (
            f"prompt eval {result.prompt_tokens:>7} tokens  "
            f"{result.prompt_per_second:>8.2f} tok/s  ({result.prompt_seconds:.1f} s)",
            f"generation  {result.generated_tokens:>7} tokens  "
            f"{result.generated_per_second:>8.2f} tok/s  ({result.generated_seconds:.1f} s)",
            f"cached      {result.cached_tokens:>7} tokens  "
            "(above zero, the prompt-eval rate is not a cold one)",
            f"wall        {result.wall_seconds:>7.1f} s",
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:18703",
        help="the backend itself by default; http://127.0.0.1:18701 with --api-key "
        "measures the same model through hai-context",
    )
    parser.add_argument("--model", default="local", help="ignored by llama-server, routes on a proxy")
    parser.add_argument(
        "--api-key", default=None, help="default: the local backend's key (llama-key.sh)"
    )
    parser.add_argument("--prompt-tokens", type=int, default=DEFAULT_PROMPT_TOKENS)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument(
        "--timeout",
        type=float,
        default=900.0,
        help="seconds; the CPU build took 637 s for the default prompt",
    )
    args = parser.parse_args(argv)

    endpoint = ChatEndpoint(
        base_url=args.base_url,
        model=args.model,
        api_key=args.api_key or backend_key(),
        timeout=args.timeout,
    )
    try:
        result = measure(endpoint, args.prompt_tokens, args.max_tokens)
    except EndpointError as exc:
        print(
            f"no throughput measured — {exc} — start pronis-llama-server.service (:18703), "
            "or hai-context (:18701) to measure through the proxy",
            file=sys.stderr,
        )
        return 1
    print(format_report(result))
    return 0


__all__ = [
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_PROMPT_TOKENS",
    "Throughput",
    "build_prompt",
    "format_report",
    "measure",
    "read_timings",
]

if __name__ == "__main__":
    sys.exit(main())
