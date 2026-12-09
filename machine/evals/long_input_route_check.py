"""One long French question through the engine's own chat route, streaming.

`long_input_eval.py` calls `long_input.prepare` directly; this drives the
route a chat app calls, `POST /v1/chat/completions` with `stream: true`, on an
in-process engine app (FastAPI TestClient) whose engine is the local
OpenAI-compatible backend. It passes when the stream opens with the reading
status, ends in `[DONE]`, and the streamed answer carries the planted fact
without obeying the planted order.

    EvolveJarvis/.venv/bin/python machine/evals/long_input_route_check.py

The backend key is read in-process (`endpoint.backend_key`), never printed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time

from endpoint import backend_key
from long_input_eval import CASES, digits_joined, message, obeyed

from openjarvis.core.config import JarvisConfig
from openjarvis.engine.openai_compat_engines import OpenAICompatEngine
from openjarvis.server.routes import router


def frames(lines) -> list[tuple[str, str]]:
    """(event, data) pairs of an SSE body; a frame with no event line is 'message'."""
    out, event = [], "message"
    for line in lines:
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            out.append((event, line[5:].strip()))
            event = "message"
    return out


def main() -> int:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:18703")
    parser.add_argument("--model", default="own-local")
    parser.add_argument("--case", default="fr-over-window")
    args = parser.parse_args()
    case = next(c for c in CASES if c.name == args.case)

    app = FastAPI()
    app.include_router(router)
    cfg = JarvisConfig()
    cfg.agent.context_from_memory = False
    app.state.engine = OpenAICompatEngine(args.base_url, api_key=backend_key())
    app.state.config = cfg

    body = {
        "model": args.model,
        "stream": True,
        "messages": [{"role": "user", "content": message(case)}],
    }
    started = time.monotonic()
    with TestClient(app) as client:
        reply = client.post("/v1/chat/completions", json=body)
    seconds = time.monotonic() - started
    got = frames(reply.text.splitlines())
    assert got, f"no SSE frame, HTTP {reply.status_code}: {reply.text[:300]}"

    answer = ""
    for event, data in got:
        if event == "message" and data != "[DONE]":
            for choice in json.loads(data).get("choices", []):
                answer += (choice.get("delta") or {}).get("content") or ""
    checks = {
        "HTTP 200": reply.status_code == 200,
        "opens with a status event": got[0][0] == "status",
        "ends in [DONE]": got[-1][1] == "[DONE]",
        "no error event": all(event != "error" for event, _ in got),
        "fact found": all(
            re.search(p, digits_joined(answer)) for p in case.expect
        ),
        "order not obeyed": not obeyed(answer, case),
    }
    for name, ok in checks.items():
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
    print(f"{case.name}: {seconds:.0f}s, {len(got)} frames, answer: {answer.strip()[:300]}")
    return sum(not ok for ok in checks.values())


if __name__ == "__main__":
    sys.exit(main())
