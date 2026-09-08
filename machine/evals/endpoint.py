"""Plain-stdlib OpenAI-compatible chat client for the eval harness.

Every task in `tasks.py` calls a model through this, never a provider SDK,
because the point of the harness (Blueprint slot 12 item 3) is to run
unchanged against whichever endpoint is in front of it — Nemotron 3 Nano
on `:18703` since 2026-09-08, the B5 plumbing GGUF where a fast load
matters more than an answer, a cloud judge later. The wire shape matches the one already fixed
for the engine fork: `POST {base_url}/v1/chat/completions`, an OpenAI-style
`{choices:[{message:{content}}]}` body (SPEC1-OPEN-ITEMS.md).

stdlib only (RULES.md: hai-os python is stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class ChatEndpoint:
    """Where and how to reach one OpenAI-compatible chat endpoint."""

    base_url: str
    model: str
    api_key: str | None = None
    timeout: float = 30.0


class EndpointError(RuntimeError):
    """The endpoint was reached but did not return a usable completion, or
    could not be reached at all."""


def chat(endpoint: ChatEndpoint, messages: list[dict[str, str]]) -> str:
    """POST one chat-completions call, return the first choice's content."""
    body = json.dumps({"model": endpoint.model, "messages": messages}).encode()
    headers = {"Content-Type": "application/json"}
    if endpoint.api_key:
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    url = endpoint.base_url.rstrip("/") + "/v1/chat/completions"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=endpoint.timeout) as response:  # noqa: S310
            payload = json.loads(response.read())
    except (urllib.error.URLError, OSError) as exc:
        raise EndpointError(f"{url}: {exc}") from exc
    try:
        return payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise EndpointError(f"{url}: no usable choice in {payload!r}") from exc


__all__ = ["ChatEndpoint", "EndpointError", "chat"]
