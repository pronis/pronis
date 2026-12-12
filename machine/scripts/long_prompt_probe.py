"""How long a model takes to read a long prompt, and whether it still finds a fact inside it.
Usage: engine/.venv/bin/python machine/scripts/long_prompt_probe.py MODEL TOKENS [TOKENS ...]
       (unsandboxed; MODEL as hai-context routes it, e.g. box/tiiny/orcarouter/Qwen4-35B-A3B-Uncensored)

For each size: a made-up report of about TOKENS tokens, different for every size so no size
reuses another's cached prefix, with one planted sentence (a gate code) at 60% of it, and a
question asking for that code. Sent through hai-context as the `evals` principal (tiiny_bench's
`chat`), non-streamed with a short answer, so the time is the reading. Prints one JSON line per
size: the tokens the server counted, seconds, whether the answer holds the code, any error.
Sets the share of a model's window the guest app sends whole (hai-os W5-7).
"""

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tiiny_bench import chat, message  # noqa: E402

CHARS_PER_TOKEN = 2.85  # this report on Qwen3.6 (2000 asked, 2803 counted); the server count is printed
QUESTION = "What is the access code for the north gate? Answer with the code only."
TIMEOUT_S = 1800.0


def report(tokens: int, code: str) -> str:
    rng = random.Random(tokens)
    lines, size, target = [f"Field report {tokens}."], 0, int(tokens * CHARS_PER_TOKEN)
    while size < target:
        line = (f"Paragraph {len(lines)}: the depot in district {rng.randint(1, 90)} shipped "
                f"{rng.randint(100, 9999)} crates of {rng.choice(['grain', 'tools', 'cloth', 'salt'])}"
                f" on day {rng.randint(1, 365)}, and {rng.randint(2, 40)} drivers were on shift.")
        lines.append(line)
        size += len(line) + 1
    lines.insert(int(len(lines) * 0.6), f"The access code for the north gate is {code}.")
    return "\n".join(lines)


def probe(model: str, tokens: int) -> dict:
    code = f"{tokens % 9973:04d}-KQ"
    body = {"messages": [{"role": "user", "content": f"{report(tokens, code)}\n\n{QUESTION}"}],
            "max_tokens": 30, "temperature": 0}
    payload, seconds = chat(model, body, timeout=TIMEOUT_S)
    said = str(message(payload).get("content") or "")
    return {"asked_tokens": tokens, "prompt_tokens": (payload.get("usage") or {}).get("prompt_tokens"),
            "seconds": seconds, "found": code in said, "answer": said[:60],
            "error": payload.get("error")}


if __name__ == "__main__":
    assert "1234-KQ" in report(2000, "1234-KQ") and report(2000, "x") != report(3000, "x")
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    for size in sys.argv[2:]:
        print(json.dumps(probe(sys.argv[1], int(size))), flush=True)
