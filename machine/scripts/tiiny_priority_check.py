"""Check live that the owner goes first on a lent box, and that the laptop's model still answers.
Usage: engine/.venv/bin/python machine/scripts/tiiny_priority_check.py GUEST_URL
       [--box tiiny] [--box-model Qwen4-35B-A3B-Uncensored] [--laptop-model NAME]   (unsandboxed)

GUEST_URL is the door as a guest reaches it: a loopback proxy adding a guest's identity header
in front of the door (the door trusts that header only on loopback), or the tailnet URL from a
guest's machine. Two rounds, each the owner's request plus one guest's (the door runs one
request per login at a time):
- the owner's own request to the box (hai-context's box lane on :18701, as `evals`), a prose answer
  long enough to still be running when the guest asks;
- round 1: a guest asks for the box's model `--guest-delay` seconds later (5) and must wait for
  the owner's request to end (the box's gate admits a guest only while no owner request is in
  flight; within about a second of the owner's request the gate has not seen it yet);
- round 2: a guest asks for the laptop's model and must answer meanwhile (a separate gate).
Prints each request's start, end and status, then PASS or FAIL per property.
"""

import argparse
import json
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

CONTEXT = pronis_env("PRONIS_CONTEXT_URL", "http://127.0.0.1:18701")
TOKEN_FILE = Path(pronis_env("PRONIS_TOKENS_DIR", str(pronis_home("config") / "tokens"))).expanduser() / "evals"
LONG = "Explain in about 400 words how a refrigerator works."
SHORT = "Réponds en une phrase : quelle est la capitale de la Belgique ?"


def post(url: str, body: dict, token: str | None, timeout: float = 600.0) -> dict:
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, method="POST", data=json.dumps(body).encode(),
                                     headers=headers)
    started = time.monotonic()
    payload: dict
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read())
            status = response.status
    except urllib.error.HTTPError as exc:
        payload, status = {"error": exc.read().decode("utf-8", "replace")[:300]}, exc.code
    except (urllib.error.URLError, OSError, ValueError) as exc:
        payload, status = {"error": str(exc)}, None
    choices = payload.get("choices") or [{}]
    text = (choices[0].get("message") or {}).get("content") or ""
    return {"start": started, "end": time.monotonic(), "status": status,
            "text": text[:120], "error": payload.get("error")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("guest_url")
    parser.add_argument("--box", default="tiiny")
    parser.add_argument("--box-model", default="Qwen4-35B-A3B-Uncensored")
    parser.add_argument("--box-id", default="orcarouter/Qwen4-35B-A3B-Uncensored",
                        help="the model's id on the box, for the owner's box lane")
    parser.add_argument("--guest-delay", type=float, default=5.0,
                        help="seconds after the owner's request the guests ask")
    parser.add_argument("--laptop-model", default="NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL")
    args = parser.parse_args(argv)
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    owner_job = {"model": f"box/{args.box}/{args.box_id}", "stream": False, "max_tokens": 700,
                 "messages": [{"role": "user", "content": LONG}]}

    def round_of(guest_model: str) -> tuple[dict, dict]:
        """The owner's long box request, and one guest request `--guest-delay` s later. One
        guest request per round: the door runs one request per login at a time."""
        results: dict[str, dict] = {}

        def run(name: str, url: str, body: dict, auth: str | None, delay: float) -> None:
            time.sleep(delay)
            results[name] = post(url, body, auth)

        guest_job = {"model": guest_model, "stream": False, "max_tokens": 60,
                     "messages": [{"role": "user", "content": SHORT}]}
        threads = [
            threading.Thread(target=run, args=("owner", CONTEXT + "/v1/chat/completions",
                                               owner_job, token, 0.0)),
            threading.Thread(target=run, args=("guest", args.guest_url + "/v1/chat/completions",
                                               guest_job, None, args.guest_delay)),
        ]
        zero = time.monotonic()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        for name, r in results.items():
            print(json.dumps({"round": guest_model, "request": name,
                              "start_s": round(r["start"] - zero, 1),
                              "end_s": round(r["end"] - zero, 1), "status": r["status"],
                              "text": r["text"], "error": r["error"]}, ensure_ascii=False))
        return results["owner"], results["guest"]

    owner_a, box = round_of(args.box_model)
    owner_b, laptop = round_of(args.laptop_model)
    checks = {
        "all answered": all(r["status"] == 200 and r["text"]
                            for r in (owner_a, box, owner_b, laptop)),
        "guest on the box ended after the owner's request": box["end"] >= owner_a["end"],
        "guest on the laptop ended before the owner's request": laptop["end"] < owner_b["end"],
    }
    for name, ok in checks.items():
        print(("PASS " if ok else "FAIL ") + name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
