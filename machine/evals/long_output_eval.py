"""A long French grant draft on the lent model: outline first, then each section.

`long_output.steps` is the step `chat_completions` runs when a request states a
written length above `[agent] long_output_tokens`. This sends one such request
(about eight pages, a made-up NGO project) to one OpenAI-compatible endpoint
through it, and prints the time, the number of calls, the words per section and
whether every outline heading appears in the text in order. Exit code is the
number of failed checks.

    EvolveJarvis/.venv/bin/python machine/evals/long_output_eval.py

The local backend's key is read in-process (`endpoint.backend_key`); it is
never an argument and never printed. Never point this at the guest door with a
real guest's login: every call counts against that guest's daily tally.
"""

from __future__ import annotations

import argparse
import sys
import time

from endpoint import ChatEndpoint, EndpointError, backend_key, chat_json
from long_input_eval import ANSWER_CAP
from openjarvis.server import long_output

REQUEST = (
    "Rédige un dossier de demande de subvention d'environ 8 pages pour le projet "
    "« Jardins Solidaires » de l'association Terre Commune : transformer des "
    "terrains vagues de Charleroi en jardins partagés avec 120 familles, une "
    "formation au maraîchage et un point de vente de quartier. Budget demandé : "
    "85 000 euros sur deux ans. Reste concret, sans formules creuses."
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:18703")
    parser.add_argument("--model", default="own-local")
    parser.add_argument("--section-tokens", type=int, default=1200)
    parser.add_argument("--max-sections", type=int, default=8)
    args = parser.parse_args(argv)

    endpoint = ChatEndpoint(args.base_url, args.model, backend_key(), timeout=900.0)
    calls: list[tuple[int, int]] = []  # (prompt tokens, max_tokens) per call

    def ask(system: str, user: str, max_tokens: int) -> str:
        body = chat_json(
            endpoint,
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=min(max_tokens, ANSWER_CAP),
            temperature=0.2,
        )
        calls.append((int(body.get("usage", {}).get("prompt_tokens", 0)), max_tokens))
        reply = body["choices"][0]["message"]
        # An answer left in reasoning_content would otherwise read as empty.
        return reply.get("content") or reply.get("reasoning_content") or ""

    stated = long_output.stated_tokens(REQUEST)
    print(f"request states ~{stated} tokens; trigger: {long_output.wants(REQUEST, 3000)}")
    started = time.monotonic()
    pieces: list[str] = []
    try:
        for kind, value in long_output.steps(
            REQUEST,
            ask,
            stated=stated or 0,
            section_tokens=args.section_tokens,
            max_sections=args.max_sections,
        ):
            print(f"[{time.monotonic() - started:5.0f}s] {value if kind == 'status' else '  section ready'}")
            if kind == "text":
                pieces.append(value)
    except (EndpointError, RuntimeError) as exc:
        print(f"FAIL error: {str(exc)[:300]}")
        return 1
    seconds = time.monotonic() - started

    text = "".join(pieces)
    headings = [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]
    at, in_order = -1, True
    for h in headings:
        i = text.find(f"## {h}", at + 1)
        in_order, at = in_order and i > at, i
    bodies = [b.split("\n\n", 1)[-1] for b in pieces]
    words = [len(b.split()) for b in bodies]
    window = 32768 - ANSWER_CAP
    checks = {
        "outline has 3+ sections": len(headings) >= 3,
        "every heading in the text, in order": bool(headings) and in_order,
        "every section 100+ words": bool(words) and min(words) >= 100,
        "every call under the window": all(p < window for p, _ in calls),
    }
    print(f"{seconds:.0f}s, {len(calls)} calls, {len(headings)} sections, {sum(words)} words")
    print("words per section:", words)
    print("headings:", headings)
    for name, ok in checks.items():
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
    return sum(not ok for ok in checks.values())


if __name__ == "__main__":
    sys.exit(main())
