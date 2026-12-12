"""Ask a real Tiiny each question the box lane could only guess at, and report what it answered.

Usage: engine/.venv/bin/python machine/scripts/tiiny_probe.py [--box tiiny] [--load MODEL]
       [--out FILE]   (run unsandboxed, on the box the Tiiny is plugged into)

hai-context's box lane (`context/src/context/boxes.py`, D.105) was built against a
contract read from third-party clients' source; every line marked `tiiny:` there is a guess
until a unit answers. Run this once the Tiiny is plugged in, unlocked in the TiinyOS app and its
key saved in the cockpit's setup card (machine/TIINY.md). It reads the box's address from
`~/.config/pronis/boxes.json` and its key from `~/.config/pronis/credentials/box-<name>` in this
process, sends the key to that box alone and scrubs it from every body it prints. It only ever
talks to an address on the USB link. The findings go onto the memoryfield page "Tiiny HTTP
contract", and each one that differs from boxes.py becomes a fix there with its test.

`--load MODEL` also starts an installed model that is not running, to learn the load verb and
time; it can stop nothing, so a model that does not fit beside what runs fails to start.
"""

import argparse
import ipaddress
import json
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USB_NET = ipaddress.ip_network("172.16.0.0/12")
DEVICE_PORT = 39218
# One of the clients sends this on every chat; whether the box needs it is the first question.
TIINY_HOST = "openai.api.tiiny"
TIMEOUT = 30.0
LOAD_SECONDS = 300.0
BODY_SHOWN = 600


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None  # a redirect would carry the key to wherever it points


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def boxes_path() -> Path:
    return Path(pronis_env("PRONIS_BOXES_FILE", str(pronis_home("config") / "boxes.json"))).expanduser()


def key_path(name: str) -> Path:
    base = Path(pronis_env("PRONIS_BOX_KEY_DIR", str(pronis_home("config") / "credentials"))).expanduser()
    return base / f"box-{name}"


def read_box(name: str) -> tuple[str, str]:
    """(url, host) for the box `name`, refusing any address off the USB link."""
    entry = json.loads(boxes_path().read_text())["boxes"][name]
    parts = urllib.parse.urlsplit(entry["url"])
    if parts.scheme != "http" or ipaddress.ip_address(parts.hostname or "") not in USB_NET:
        raise SystemExit(f"{name}: {entry['url']} is not plain HTTP on the USB link; refusing")
    return f"http://{parts.netloc}", str(entry.get("host") or "")


class Box:
    def __init__(self, url: str, key: str, host: str = "") -> None:
        self.url, self._key, self.host = url, key, host

    def call(self, method: str, path: str, body: dict | None = None, *, host: str | None = None,
             keyed: bool = True, base: str | None = None, timeout: float = TIMEOUT) -> dict:
        """One exchange as {status, seconds, body}; status None when nothing answered."""
        headers = {"content-type": "application/json"} if body is not None else {}
        if keyed:
            headers["authorization"] = f"Bearer {self._key}"
        if (host if host is not None else self.host):
            headers["host"] = host if host is not None else self.host
        request = urllib.request.Request((base or self.url) + path, method=method, headers=headers,
                                         data=None if body is None else json.dumps(body).encode())
        started = time.monotonic()
        try:
            with _OPENER.open(request, timeout=timeout) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        except (urllib.error.URLError, OSError) as exc:
            return {"status": None, "seconds": round(time.monotonic() - started, 2),
                    "error": self.scrub(str(exc))}
        return {"status": status, "seconds": round(time.monotonic() - started, 2),
                "body": self.scrub(raw.decode("utf-8", "replace"))}

    def scrub(self, text: str) -> str:
        return text.replace(self._key, "<key>") if self._key else text


def shown(answer: dict) -> dict:
    return {**answer, "body": answer["body"][:BODY_SHOWN]} if "body" in answer else answer


def _json(answer: dict) -> dict:
    """The body as a JSON object, or {} when it is not one."""
    try:
        payload = json.loads(answer.get("body") or "")
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _chat(model: str, tokens: int, **extra) -> dict:
    return {"model": model, "max_tokens": tokens, "stream": False,
            "messages": [{"role": "user", "content": "Write a short paragraph about rivers."}],
            **extra}


def answered(answer: dict) -> bool:
    return answer["status"] == 200 and "choices" in _json(answer)


def probe(box: Box, load: str = "") -> dict:
    report: dict = {}
    device_base = f"http://{urllib.parse.urlsplit(box.url).hostname}:{DEVICE_PORT}"
    report["device"] = shown(box.call("GET", "/device.json", keyed=False, base=device_base))
    catalogue = box.call("GET", "/api/v1/models/?including_downloading=false")
    report["catalogue"] = shown(catalogue)
    if catalogue["status"] != 200:
        report["stopped"] = ("the catalogue did not answer 200; a 502 is a locked box (open the "
                             "TiinyOS app, rerun), a 401 a wrong key")
        return report
    report["running"] = shown(box.call("GET", "/api/v1/models/running"))
    listed = box.call("GET", "/v1/models")
    report["v1_models"] = shown(listed)
    rows = _json(listed).get("data")
    running = [r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)
               and r.get("supports_chat") is not False] if isinstance(rows, list) else []
    rows = _json(catalogue).get("data")
    installed = [r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)] \
        if isinstance(rows, list) else []
    report["models"] = {"installed": installed, "running_chat": running}

    if load:
        report["load"] = load_model(box, load)
        running = [load] if report["load"].get("loaded") else running
    if not running:
        report["stopped"] = "no chat model is running; start one in TiinyOS or pass --load"
        return report
    model = running[0]

    without = box.call("POST", "/v1/chat/completions", _chat(model, 1), host="")
    with_host = box.call("POST", "/v1/chat/completions", _chat(model, 1), host=TIINY_HOST)
    report["host_header"] = {"without": shown(without), "with": shown(with_host),
                             "needed": answered(with_host) and not answered(without)}

    idle = next((m for m in installed if m not in running), "")
    report["not_running"] = shown(box.call("POST", "/v1/chat/completions", _chat(idle, 1))) \
        if idle else "skipped: every installed model is running"

    report["stream"] = stream_usage(box, model)

    answers: list[dict] = []
    both = [threading.Thread(target=lambda: answers.append(
        box.call("POST", "/v1/chat/completions", _chat(model, 64))))
        for _ in range(2)]
    for t in both:
        t.start()
    for t in both:
        t.join()
    report["two_at_once"] = {"answers": [shown(a) for a in answers],
                             "codes": [_json(a).get("code") for a in answers]}

    started = time.monotonic()
    timed = box.call("POST", "/v1/chat/completions", _chat(model, 200))
    elapsed = time.monotonic() - started
    usage = _json(timed).get("usage")
    tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
    report["speed"] = {"model": model, "seconds": timed["seconds"], "usage": usage,
                       "tokens_per_second": round(tokens / elapsed, 1)
                       if isinstance(tokens, int) else None}
    return report


def stream_usage(box: Box, model: str) -> dict:
    """Whether a stream's chunks carry `usage`, asked for as the OpenAI API does."""
    answer = box.call("POST", "/v1/chat/completions",
                      _chat(model, 16, stream=True, stream_options={"include_usage": True}))
    chunks = []
    for line in (answer.get("body") or "").splitlines():
        if line.startswith("data:") and line[5:].strip() not in ("", "[DONE]"):
            try:
                chunks.append(json.loads(line[5:]))
            except ValueError:
                pass
    with_usage = [c for c in chunks if isinstance(c, dict) and c.get("usage")]
    return {"status": answer["status"], "chunks": len(chunks),
            "usage": with_usage[-1]["usage"] if with_usage else None,
            "last_chunk": chunks[-1] if chunks else answer.get("body", "")[:BODY_SHOWN]}


def load_model(box: Box, model: str) -> dict:
    """Start `model` by the verb the box knows, then time it until it answers."""
    quoted = urllib.parse.quote(model, safe="")
    tried = {}
    for verb, body in (("launch", {"model_id": model}), ("start", {})):
        answer = box.call("POST", f"/api/v1/models/{quoted}/{verb}", body)
        tried[verb] = shown(answer)
        if answer["status"] not in (404, 405):
            break
    started = time.monotonic()
    while time.monotonic() - started < LOAD_SECONDS:
        if answered(box.call("POST", "/v1/chat/completions", _chat(model, 1), timeout=10)):
            return {"verbs": tried, "loaded": True,
                    "seconds_to_answer": round(time.monotonic() - started, 1)}
        time.sleep(2)
    return {"verbs": tried, "loaded": False, "gave_up_after": LOAD_SECONDS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--box", default="tiiny")
    parser.add_argument("--load", default="", help="an installed model to start and time")
    parser.add_argument("--out", type=Path, help="also write the report here")
    args = parser.parse_args(argv)
    url, host = read_box(args.box)
    key = key_path(args.box).read_text(encoding="utf-8").strip()
    if not key:
        raise SystemExit(f"{args.box} has no key; paste it in the cockpit's setup card")
    report = json.dumps(probe(Box(url, key, host), args.load), indent=2, ensure_ascii=False)
    print(report)
    if args.out:
        args.out.write_text(report + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
