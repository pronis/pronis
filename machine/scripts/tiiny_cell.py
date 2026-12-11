"""Run one bench plan on one Tiiny model, then put the box back as it was.

Usage: engine/.venv/bin/python machine/scripts/tiiny_cell.py MODEL PLAN_TOML

The plan's lane tiers are `any-local`, which answers on whichever chat model the box runs,
so MODEL must be the only chat model loaded: a model that fits beside the owner's
(Qwen3.8-27B beside Qwen3.6) would otherwise leave any-local on the owner's (2026-11-15).
Steps: record what runs, load MODEL, stop every other chat model, check any-local answers
on MODEL, time one prose answer, run `machine/bench/plan.py`, then stop MODEL if it was not
running before and relaunch everything that was (`tiiny_bench.put_back`). The bench token
is the gateway's, read in-process. Each step prints one JSON line.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tiiny_bench  # noqa: E402
import tiiny_probe  # noqa: E402

#: What a running row's `capabilities` says when it chats (hai-context `boxes.CHAT_TYPES`).
CHAT = {"main", "chat", "llm", "text"}


def say(**fields) -> None:
    print(json.dumps(fields), flush=True)


def chats(row: dict) -> bool:
    return any(isinstance(k, str) and k.lower() in CHAT for k in row.get("capabilities") or [])


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    model, plan = argv[0], Path(argv[1]).resolve()
    tiiny_probe.LOAD_SECONDS = tiiny_bench.LOAD_SECONDS
    url, host = tiiny_probe.read_box("tiiny")
    box = tiiny_probe.Box(url, tiiny_probe.key_path("tiiny").read_text().strip(), host)
    found = tiiny_bench.running(box)
    if not found:
        say(error="nothing runs on the box; nothing to put back")
        return 3
    (plan.parent / "found.json").write_text(json.dumps(found, indent=2))
    say(found_running=[r["model_id"] for r in found])
    rc = 1
    try:
        if model not in {r["model_id"] for r in found}:
            loaded = tiiny_bench.load(box, "tiiny", model)
            say(load=loaded)
            if not loaded.get("loaded"):
                return 4
        for row in tiiny_bench.running(box):
            if row["model_id"] != model and chats(row):
                say(stop=row["model_id"], result=tiiny_bench.stop(box, row["model_id"]))
        say(running_now=[r["model_id"] for r in tiiny_bench.running(box)])
        payload, secs = tiiny_bench.chat("any-local", {"max_tokens": 8,
                                         "messages": [{"role": "user", "content": "Say hi."}]})
        answered_on = str(payload.get("model"))
        say(any_local_model=answered_on, answered="choices" in payload, s=secs)
        if model.split("/")[-1] not in answered_on:
            say(error=f"any-local answered on {answered_on}, not {model}")
            return 5
        say(speed=tiiny_bench.speed("any-local"))
        env = dict(os.environ, PRONIS_TOKEN=(pronis_home("config") / "tokens/gateway").read_text().strip())
        rc = subprocess.call([str(ROOT / "engine/.venv/bin/python"),
                              str(ROOT / "machine/bench/plan.py"), str(plan)], cwd=ROOT, env=env)
        say(plan_exit=rc)
        return rc
    finally:
        if model not in {r["model_id"] for r in found}:
            say(stop=model, result=tiiny_bench.stop(box, model))
        say(put_back=tiiny_bench.put_back(box, found, "tiiny"))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
