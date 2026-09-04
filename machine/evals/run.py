"""CLI: run the slot-12 eval tasks once against one OpenAI-compatible
endpoint.

    python run.py --base-url http://127.0.0.1:8080 --model <name>

Exit code is the number of failing tasks (0 = all passed), so a future
weekly operator turn (Blueprint slot 13) can gate on it directly. This
script makes no scheduling decision itself — that wiring is not built yet.
"""

from __future__ import annotations

import argparse
import sys

from endpoint import ChatEndpoint, chat
from tasks import run_all


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        required=True,
        help="e.g. http://127.0.0.1:8080 — the proxy in front of the target model",
    )
    parser.add_argument("--model", required=True)
    parser.add_argument("--api-key", default=None)
    args = parser.parse_args(argv)

    endpoint = ChatEndpoint(base_url=args.base_url, model=args.model, api_key=args.api_key)
    results = run_all(lambda messages: chat(endpoint, messages))
    failed = 0
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        print(f"{status} {result.task}: {result.detail}")
        failed += 0 if result.passed else 1
    return failed


if __name__ == "__main__":
    sys.exit(main())
