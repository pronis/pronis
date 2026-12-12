"""How long one streamed reply may run on the Tiiny before the box cuts it.

  engine/.venv/bin/python machine/bench/reply_cap.py [--tokens 16000] [--whole]

A non-streamed reply longer than 600 seconds comes back as a 504 "Upstream model server
timed out." from the box itself (Terminal-Bench dry run, 2026-11-26); hai-context sets no
read timeout of its own. This asks for one long streamed reply through hai-context as
`evals` and reports when each token arrived, so it shows whether streaming gets past the
cut. It waits until the box is idle, declares it busy, loads the model if it is not
running and puts back what ran before. It prints counts and times only, never the text.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "machine/scripts")]

import clearance_bench as cb  # noqa: E402
import tiiny_bench  # noqa: E402

MODEL = "orcarouter/Qwen4-35B-A3B-Uncensored"
PROMPT = "Count upward from 1, one number per line, and never stop."


def summarise(events: list[tuple[float, dict]]) -> dict:
    """Arrival times of the content-bearing chunks, the finish reason and any error event."""
    times = [t for t, event in events
             if any((c.get("delta") or {}).get("content") or (c.get("delta") or {}).get("reasoning_content")
                    for c in event.get("choices") or [])]
    finish = next((c.get("finish_reason") for _, e in reversed(events) for c in e.get("choices") or []
                   if c.get("finish_reason")), None)
    error = next((e["error"] for _, e in events if "error" in e), None)
    return {"chunks": len(times), "first_s": times[0] if times else None,
            "last_s": times[-1] if times else None, "finish_reason": finish, "error": error}


def whole(tokens: int, timeout: float) -> dict:
    """The same reply asked for in one piece, as Terminus-2 asks: status, length and time only."""
    request, token = _request(tokens, stream=False)
    started, out = time.monotonic(), {}
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            reply = json.loads(response.read())
        out = {"status": 200, "completion_tokens": (reply.get("usage") or {}).get("completion_tokens"),
               "finish_reason": next((c.get("finish_reason") for c in reply.get("choices") or []), None)}
    except urllib.error.HTTPError as exc:
        out = {"status": exc.code, "error": exc.read()[:200].decode("utf-8", "replace")}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        out = {"status": None, "error": str(exc).replace(token, "<token>")}
    return out | {"closed_s": round(time.monotonic() - started, 1)}


def _request(tokens: int, stream: bool) -> tuple[urllib.request.Request, str]:
    token = tiiny_bench.TOKEN_FILE.read_text(encoding="utf-8").strip()
    body = {"model": f"box/tiiny/{MODEL}", "stream": stream, "max_tokens": tokens, "ignore_eos": True,
            "temperature": 0, "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": PROMPT}]}
    return urllib.request.Request(
        cb.CONTEXT + "/v1/chat/completions", method="POST", data=json.dumps(body).encode(),
        headers={"content-type": "application/json", "authorization": f"Bearer {token}"}), token


def stream(tokens: int, timeout: float) -> dict:
    request, token = _request(tokens, stream=True)
    started, events, ended = time.monotonic(), [], None
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                try:
                    events.append((round(time.monotonic() - started, 1), json.loads(line[5:])))
                except ValueError:
                    continue
    except urllib.error.HTTPError as exc:
        ended = f"HTTP {exc.code}: {exc.read()[:200].decode('utf-8', 'replace')}"
    except (urllib.error.URLError, OSError) as exc:
        ended = str(exc).replace(token, "<token>")
    return summarise(events) | {"closed_s": round(time.monotonic() - started, 1), "ended": ended}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="How long one streamed reply may run on the Tiiny.")
    parser.add_argument("--tokens", type=int, default=16000, help="reply length asked for")
    parser.add_argument("--whole", action="store_true",
                        help="ask for the reply in one piece, as Terminus-2 does, instead of streamed")
    args = parser.parse_args(argv)
    if why := cb.wait_until_idle("tiiny"):
        print(json.dumps({"skipped": why}))
        return 1
    handle, found = cb.open_box("tiiny"), None
    result: dict = {}
    try:
        found = tiiny_bench.running(handle)
        was = [row["model_id"] for row in found]
        cb.declare("tiiny", 1800, models=[MODEL, *was])
        if MODEL not in was:
            result["load"] = tiiny_bench.load(handle, "tiiny", MODEL)
        result["whole" if args.whole else "stream"] = (whole if args.whole else stream)(args.tokens, timeout=1800)
    finally:
        cb.declare("tiiny", None)
        if found is not None:
            result["put_back"] = tiiny_bench.put_back(handle, found)
    print(json.dumps(result, indent=1, default=str))
    return 0


def demo() -> None:
    events = [(1.0, {"choices": [{"delta": {"role": "assistant"}}]}),
              (2.0, {"choices": [{"delta": {"content": "1"}}]}),
              (700.0, {"choices": [{"delta": {"content": "2"}, "finish_reason": "length"}]})]
    assert summarise(events) == {"chunks": 2, "first_s": 2.0, "last_s": 700.0,
                                 "finish_reason": "length", "error": None}
    assert summarise([(600.0, {"error": {"message": "timed out"}})])["error"] == {"message": "timed out"}


if __name__ == "__main__":
    demo()
    raise SystemExit(main())
