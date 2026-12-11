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
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ChatEndpoint:
    """Where and how to reach one OpenAI-compatible chat endpoint."""

    base_url: str
    model: str
    api_key: str | None = None
    timeout: float = 30.0


def backend_key() -> str | None:
    """The key the local llama-server asks of every caller (machine/boot/llama-key.sh),
    read in-process so it is never an argument; None where none is minted."""
    path = Path(pronis_env("PRONIS_LLAMA_KEY_FILE", str(pronis_home("config") / "credentials/llama")))
    try:
        return path.expanduser().read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


class EndpointError(RuntimeError):
    """The endpoint was reached but did not return a usable completion, or
    could not be reached at all."""


def completions_url(endpoint: ChatEndpoint) -> str:
    return endpoint.base_url.rstrip("/") + "/v1/chat/completions"


def chat_json(endpoint: ChatEndpoint, messages: list[dict[str, str]], **options: object) -> dict:
    """POST one chat-completions call, return the whole decoded body.

    `chat` keeps only the reply text; `throughput.py` needs the sibling
    fields llama-server sets beside it (`timings`, `usage`), and one request
    function serving both is what keeps a second HTTP client out of this
    package. `options` go into the request body as sent — `max_tokens=64`.
    """
    body = json.dumps({"model": endpoint.model, "messages": messages, **options}).encode()
    headers = {"Content-Type": "application/json"}
    if endpoint.api_key:
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    url = completions_url(endpoint)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=endpoint.timeout) as response:  # noqa: S310
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        # llama-server puts the reason a call was rejected (a prompt over
        # n_ctx, most often) in the body, and str(HTTPError) is only the
        # status line.
        raise EndpointError(f"{url}: {exc}: {exc.read().decode(errors='replace')[:500]}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise EndpointError(f"{url}: {exc}") from exc


def chat(endpoint: ChatEndpoint, messages: list[dict[str, str]]) -> str:
    """POST one chat-completions call, return the first choice's content."""
    payload = chat_json(endpoint, messages)
    try:
        return payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise EndpointError(f"{completions_url(endpoint)}: no usable choice in {payload!r}") from exc


__all__ = ["ChatEndpoint", "EndpointError", "chat", "chat_json", "completions_url"]
