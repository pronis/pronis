"""Does the local model keep the right things from a talk? Scores surface's `lessons.find`.

Each case is one message, the answer before it, and what a good run keeps: `keep` lists words that
must each appear in some lesson (none: nothing may be kept), `never` words that must appear in none.
Run it after changing the prompt in `surface/src/surface/lessons.py` or the local model, from the
pronis checkout, on the model that is loaded:

    PYTHONPATH=surface/src surface/.venv/bin/python machine/evals/lessons_eval.py [--runs 3]
        [--cases my-own.json] [--baseline] [--parallel 3] [--model any-local]

`--baseline` scores the engine's own extractor prompt on the same cases, which reads the message
alone. `--cases` takes a file of your own talks in the same shape; keep that file out of the
repository. What running it taught is in docs/memory.md, "Lessons from talks".
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
CASES = Path(__file__).with_name("fixtures") / "lessons.json"
CONTEXT = "http://127.0.0.1:18701"


def asker(model: str):
    token = (Path.home() / ".config/pronis/tokens/evals").read_text().strip()

    def ask(system: str, user: str) -> str:
        got = httpx.post(f"{CONTEXT}/v1/chat/completions", timeout=300.0,
                         headers={"Authorization": f"Bearer {token}", "x-pronis-task": "evals"},
                         json={"model": model, "max_tokens": 600, "temperature": 0.2,
                               "chat_template_kwargs": {"enable_thinking": False},
                               "messages": [{"role": "system", "content": system},
                                            {"role": "user", "content": user}]})
        got.raise_for_status()
        return str(got.json()["choices"][0]["message"].get("content") or "")
    return ask


def baseline(ask):
    source = (ROOT / "engine/src/openjarvis/memory/extractor.py").read_text()
    block = re.search(r"_DEFAULT_SYSTEM_PROMPT = (\(.*?\n\))", source, re.DOTALL)
    system = eval(block[1])  # noqa: S307 - a literal of our own engine's source

    def run(case: dict) -> list[str]:
        found = re.search(r"\[.*\]", ask(system, f"User: {case['message']}"), re.DOTALL)
        try:
            return [str(x) for x in json.loads(found[0])] if found else []
        except ValueError:
            return []
    return run


def score(case: dict, kept: list[str]) -> str:
    """"" when right, else what is wrong."""
    text = " | ".join(kept).casefold()
    if not case.get("keep"):
        return "kept something" if kept else ""
    missing = [w for w in case["keep"] if not re.search(w, text, re.IGNORECASE)]
    wrong = [w for w in case.get("never", []) if re.search(w, text, re.IGNORECASE)]
    return "; ".join([*(["missed " + ", ".join(missing)] if missing else []),
                      *(["holds " + ", ".join(wrong)] if wrong else [])])


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--runs", type=int, default=1)
    args.add_argument("--cases", type=Path, default=CASES)
    args.add_argument("--baseline", action="store_true")
    args.add_argument("--parallel", type=int, default=3, help="calls at once; the server queues the rest")
    args.add_argument("--model", default="any-local")
    opt = args.parse_args(argv)
    from surface import lessons
    ask = asker(opt.model)
    run = baseline(ask) if opt.baseline else (
        lambda c: [k.text for k in lessons.find(ask, c["message"], c.get("earlier", ""), c.get("who", ""))])
    cases, right, false_kept, started = json.loads(opt.cases.read_text()), 0, 0, time.time()
    with ThreadPoolExecutor(opt.parallel) as pool:
        for case, kept in pool.map(lambda c: (c, run(c)), [c for c in cases for _ in range(opt.runs)]):
            wrong = score(case, kept)
            right += not wrong
            false_kept += bool(kept and not case.get("keep"))
            print(f"{'ok  ' if not wrong else 'FAIL'} {case['name']}{': ' + wrong if wrong else ''}")
            for k in kept:
                print(f"       {k}", flush=True)
    total = len(cases) * opt.runs
    print(f"{right}/{total} right, {false_kept} kept something from a message with nothing to keep,"
          f" {(time.time() - started) / total:.1f} s each")
    return 0 if right == total else 1


if __name__ == "__main__":
    sys.exit(main())
