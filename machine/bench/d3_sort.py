"""Run vllm-sr/d3.1-nano as a sorter over the routing battery's sorter turns (pronis D.200).

Writes rows in routing_battery.py's results.jsonl shape (arm "d3.1-nano", set "sorter") so
`routing_battery.py fold` ranks it beside the other sorters. Meant to run inside bwrap with no
network and no home folder; the model code is trusted only that far.

    python d3_sort.py MODEL_DIR CASES_JSON OUT_JSONL
"""

import json
import sys
import time
from datetime import datetime
from pathlib import Path

KINDS = {
    "code": "Writing, reading or fixing code",
    "research": "Finding and gathering information",
    "reasoning": "Thinking a problem through: maths, logic, planning, a trade-off",
    "human": "Conversation, advice, writing a message, everyday questions",
    "memory": "The person's own notes, tasks, calendar, facts or past conversations",
}
QUESTIONS = {
    "kind": {"type": "choice", "instructions": "What kind of work does this message ask for?",
             "criteria": KINDS},
    "heavy": {"type": "noul", "instructions": "Is this heavy work?",
              "criteria": {"true": "Several steps, long input or output, careful thought",
                           "false": "One short step"}},
}


def read_answer(answers: dict) -> tuple[str | None, str | None]:
    """d3 answers a choice as {"choice": ...} and a noul as {"noul": P(true)} (d3_format.py); true here is heavy."""
    kind = (answers.get("kind") or {}).get("choice")
    p = (answers.get("heavy") or {}).get("noul")
    weight = None if not isinstance(p, int | float) else ("heavy" if p >= 0.5 else "light")
    return (kind if kind in KINDS else None), weight


assert read_answer({"kind": {"type": "choice", "choice": "code"}, "heavy": {"type": "noul", "noul": 0.8}}) == ("code", "heavy")
assert read_answer({"kind": {"choice": "nope"}, "heavy": {"noul": 0.2}}) == (None, "light")
assert read_answer({}) == (None, None)


def main(model_dir: str, cases_path: str, out_path: str) -> int:
    from transformers import AutoModel

    model = AutoModel.from_pretrained(model_dir, trust_remote_code=True)
    import torch
    if torch.cuda.is_available():
        model = model.to("cuda")
    print("device", next(model.parameters()).device, flush=True)
    cases = json.loads(Path(cases_path).read_text(encoding="utf-8"))["sorter"]
    out = Path(out_path)
    done = set()
    if out.exists():
        done = {json.loads(line)["id"] for line in out.read_text().splitlines()
                if line.strip() and json.loads(line)["arm"] == "d3.1-nano" and not json.loads(line).get("errored")}
    with out.open("a", encoding="utf-8") as fh:
        for case in cases:
            if case["id"] in done:
                continue
            start = time.monotonic()
            error, got, raw = None, (None, None), None
            for _ in range(2):
                try:
                    raw = model.system_one(state=case["text"], questions=QUESTIONS)["answers"]
                    got, error = read_answer(raw), None
                    break
                except Exception as exc:  # noqa: BLE001 - a model fault is recorded, the run goes on
                    error = f"{type(exc).__name__}: {exc}"[:300]
            seconds = round(time.monotonic() - start, 3)
            row = {"arm": "d3.1-nano", "id": case["id"], "kind": case["kind"], "weight": case["weight"],
                   "lang": case.get("lang"), "seconds": seconds, "set": "sorter", "predicted": list(got),
                   "kind_ok": got[0] == case["kind"], "weight_ok": got[1] == case["weight"],
                   "answered_by": "d3.1-nano", "usd": None, "error": error, "errored": error is not None,
                   "raw": raw,
                   "at": datetime.now().astimezone().isoformat(timespec="seconds")}
            fh.write(json.dumps(row) + "\n")
            fh.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
