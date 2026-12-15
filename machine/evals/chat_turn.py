"""Send one live chat turn to the engine as the `evals` principal and print what streams back.

    engine/.venv/bin/python machine/evals/chat_turn.py "your message"

The proof a tool works from chat (CLAUDE.md: a live chat authenticates as
`tokens/evals`, never `surface`, so it writes no long-term memory). The token is
read in-process and never printed. Tool calls and non-chat frames are printed
as they arrive, the reply text at the end.

A turn that calls `research_private` parks an approval card and waits up to 600 s: only
the cockpit can approve it (`always_ask_approvers`), `evals` and `surface` get a 403.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home

BASE = "http://127.0.0.1:8000"


def _open(path: str, token: str, body: dict | None = None):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "Accept": "text/event-stream"},
    )
    return urllib.request.urlopen(request, timeout=900)


def main(message: str) -> None:
    token = (pronis_home("config") / "tokens/evals").read_text().strip()
    info = json.load(_open("/v1/info", token))
    model = info.get("model") or "own-local"
    print("model:", model, flush=True)
    body = {"model": model, "stream": True, "messages": [{"role": "user", "content": message}]}
    text: list[str] = []
    with _open("/v1/chat/completions", token, body) as response:
        for raw in response:
            line = raw.decode().strip()
            if line.startswith("event:"):
                print(line, flush=True)
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                payload = json.loads(data)
            except ValueError:
                continue
            if "choices" not in payload:
                print("frame:", json.dumps(payload)[:400], flush=True)
            for choice in payload.get("choices", []):
                delta = choice.get("delta", {})
                text.append(delta.get("content") or "")
                if delta.get("tool_calls"):
                    print("tool_calls:", json.dumps(delta["tool_calls"])[:400], flush=True)
    print("REPLY:", "".join(text))


if __name__ == "__main__":
    main(sys.argv[1])
