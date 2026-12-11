"""What Stop does on the running box, measured with the real model.

  engine/.venv/bin/python machine/evals/stop_cut.py

Three checks. The live `/v1/chat/stop` routes refuse a stranger and `evals`. The model's template
takes two user messages in a row, which is what history holds after a reply stopped before its
first word. A whole reply on the chat lane is cut at once and frees the model.

`/v1/chat/stop` answers only to the cockpit's backend and the chat lane is `gateway` with no task,
so the cut runs through a throwaway hai-context on spare ports with tokens minted here: the real
tokens stay out of it and no live turn can be cut. Its HOME is empty, so it writes nothing real
and the model runs without the owner's thinking setting. Run it when no Talk reply or eval runs:
the cut loads the one slot for a few seconds.
"""
import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home

LIVE = "http://127.0.0.1:18701"
ENGINE = "http://127.0.0.1:8000"
PORT, GUEST_PORT = 18799, 18798
SPARE = f"http://127.0.0.1:{PORT}"
UPSTREAM = "http://127.0.0.1:18703"
PRONIS_CONTEXT = Path(__file__).resolve().parents[2] / "context/.venv/bin/pronis-context"
ONE_TOKEN = {"model": "own-local", "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]}
FORCED = {"model": "own-local", "max_tokens": 700, "ignore_eos": True,
          "messages": [{"role": "user", "content": "Count upward forever."}]}
CUT_AFTER_S = 8


def post(url: str, body: dict, token: str | None = None, timeout: float = 300):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    began = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), time.monotonic() - began
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), time.monotonic() - began


def boundary(evals: str) -> None:
    for base in (LIVE, ENGINE):
        stranger = post(f"{base}/v1/chat/stop", {"turn": "x"})[0]
        wrong = post(f"{base}/v1/chat/stop", {"turn": "x"}, evals)[0]
        print(f"{base}/v1/chat/stop: no token {stranger}, evals {wrong}")
        assert (stranger, wrong) == (401, 403)


def two_user_messages(evals: str) -> None:
    pair = [{"role": "user", "content": "Name a colour."},
            {"role": "user", "content": "Now name a fruit."}]
    for messages in (pair, [{"role": "system", "content": "Be brief."}, *pair]):
        code, raw, took = post(f"{LIVE}/v1/chat/completions",
                               {"model": "own-local", "max_tokens": 48, "messages": messages}, evals)
        print(f"{len(messages)} messages, {code} in {took:.1f}s: {raw[:160]!r}")
        assert code == 200


def cut() -> None:
    with tempfile.TemporaryDirectory(prefix="stop-cut-") as scratch:
        root = Path(scratch)
        tokens = root / "tokens"
        tokens.mkdir()
        minted = {name: secrets.token_hex(32) for name in ("surface", "gateway")}
        for name, value in minted.items():
            (tokens / name).write_text(value)
        env = {**os.environ, "HOME": scratch, "PRONIS_TOKEN_DIR": str(tokens),
               "PRONIS_TOKEN_FILE": str(root / "none"), "PRONIS_CONTEXT_DB": str(root / "context.db"),
               "PRONIS_CONTEXT_PORT": str(PORT), "PRONIS_GUEST_PORT": str(GUEST_PORT),
               "PRONIS_CONTEXT_UPSTREAM": UPSTREAM,
               "PRONIS_LLAMA_KEY_FILE": str(pronis_home("config") / "credentials/llama")}
        proxy = subprocess.Popen([PRONIS_CONTEXT], env=env, cwd=scratch,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            _wait_for_proxy()
            base = min(post(f"{SPARE}/v1/chat/completions", ONE_TOKEN, minted["gateway"])[2]
                       for _ in range(2))
            whole: list = []
            call = threading.Thread(target=lambda: whole.append(
                post(f"{SPARE}/v1/chat/completions", FORCED, minted["gateway"])))
            call.start()
            time.sleep(CUT_AFTER_S)
            print("stop:", post(f"{SPARE}/v1/chat/stop", {}, minted["surface"])[:2])
            call.join(30)
            assert whole and whole[0][0] == 499, f"the call was not cut: {whole}"
            after = post(f"{SPARE}/v1/chat/completions", ONE_TOKEN, minted["gateway"])
            print(f"one-token call: {base:.1f}s before, {after[2]:.1f}s after the cut")
            assert after[0] == 200
        finally:
            proxy.terminate()
            proxy.wait(10)


def _wait_for_proxy() -> None:
    for _ in range(100):
        try:
            post(f"{SPARE}/v1/chat/stop", {}, None, timeout=1)
            return
        except OSError:
            time.sleep(0.3)
    raise SystemExit("the throwaway hai-context did not come up")


if __name__ == "__main__":
    evals = (pronis_home("config") / "tokens/evals").read_text().strip()
    boundary(evals)
    two_user_messages(evals)
    cut()
