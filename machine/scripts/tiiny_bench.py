"""Load each Tiiny chat model in turn and measure it for coding work, through context.
Usage: engine/.venv/bin/python machine/scripts/tiiny_bench.py MODEL [MODEL ...]
       [--box tiiny] [--samples 3] [--out FILE]   (unsandboxed, on the Tiiny's box)

For each model: start it (`load`, which times it until it answers through context), then send
three requests through context's box lane (`box/<box>/<model>` on :18701, as the `evals`
principal, so no long-term memory is written) the way the system uses the box: a fixed prose prompt
for tokens per second (llama.cpp's own `timings`), a small coding task (`--samples` answers, each graded by its own tests
and by the spec's fixed cases), and one tool call. The model is stopped afterwards. At the end every model
that ran before is launched again (a model near 94% of the NPU evicts the small ones), and the
main chat model must answer, so the box is left as it was found. Every request goes
with thinking off, as the box lane sends by default. Never restart context during a run: it cuts
the request in flight, which then scores as a 500. The key is read in this process and never
printed (tiiny_probe.Box scrubs it).
"""

import argparse
import json
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tiiny_probe

CONTEXT = pronis_env("PRONIS_CONTEXT_URL", "http://127.0.0.1:18701")
TOKEN_FILE = Path(pronis_env("PRONIS_TOKENS_DIR", str(pronis_home("config") / "tokens"))).expanduser() / "evals"
LOAD_SECONDS = 900.0
RELAUNCH_S = 120.0  # how long a model may stay off before put_back launches it again
PROSE = "Explain in about 300 words how TCP congestion control works."
CODING = (
    "Write one Python file containing a function `parse_duration(text: str) -> int` that turns "
    "durations like '1h30m', '45s', '2h', '1h2m3s' into seconds and raises ValueError on empty "
    "or malformed input (like '', 'h', '5x', '1m1h'), followed by pytest tests for it in the same "
    "file. Answer with the file in one ```python block and nothing else."
)
# The spec's own cases, run against every answer: a model's own tests only show it agrees with itself.
REFERENCE = {"1h30m": 5400, "45s": 45, "2h": 7200, "1h2m3s": 3723, "10m": 600, "0s": 0}
REJECTED = ["", "h", "5x", "1m1h", "1h1h", "abc"]
CHECK = """import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("answer", sys.argv[1])
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
cases = json.loads(sys.argv[2]); wrong = []
for text, seconds in cases["good"].items():
    try:
        got = module.parse_duration(text)
    except Exception as exc:
        got = type(exc).__name__
    if got != seconds:
        wrong.append([text, repr(got)])
for text in cases["bad"]:
    try:
        got = module.parse_duration(text)
    except ValueError:
        continue
    except Exception as exc:
        got = type(exc).__name__
    wrong.append([text, repr(got)])
print(json.dumps(wrong))
"""
TOOLS = [{
    "type": "function",
    "function": {
        "name": "run_tests",
        "description": "Run the project's test suite at a path and return the failures.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "verbose": {"type": "boolean"}},
            "required": ["path"],
        },
    },
}]
TOOL_PROMPT = "Run the tests under src/parser with verbose output, please."


def chat(model: str, body: dict, timeout: float = 600.0) -> tuple[dict, float]:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    request = urllib.request.Request(
        CONTEXT + "/v1/chat/completions", method="POST",
        data=json.dumps({"model": model, "stream": False, **body}).encode(),
        headers={"content-type": "application/json", "authorization": f"Bearer {token}"},
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        payload = {"error": exc.read().decode("utf-8", "replace")[:500], "status": exc.code}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        payload = {"error": str(exc)}
    return payload, round(time.monotonic() - started, 1)


def message(payload: dict) -> dict:
    choices = payload.get("choices") or [{}]
    return choices[0].get("message") or {}


def speed(model: str) -> dict:
    payload, seconds = chat(model, {"messages": [{"role": "user", "content": PROSE}],
                                    "max_tokens": 600})
    timings = payload.get("timings") or {}
    usage = payload.get("usage") or {}
    return {"seconds": seconds, "completion_tokens": usage.get("completion_tokens"),
            "generated_per_s": round(timings["predicted_per_second"], 1)
            if "predicted_per_second" in timings else None,
            "prompt_per_s": round(timings["prompt_per_second"], 1)
            if "prompt_per_second" in timings else None,
            "error": payload.get("error")}


def coding(model: str) -> dict:
    payload, seconds = chat(model, {"messages": [{"role": "user", "content": CODING}],
                                    "max_tokens": 2000})
    text = message(payload).get("content") or ""
    blocks = re.findall(r"```(?:python)?\n(.*?)```", text, re.DOTALL)
    if not blocks and "```python\n" in text:  # fence left open, or a ``` inside a docstring
        blocks = [text.split("```python\n", 1)[1]]
    result = {"seconds": seconds, "tokens": (payload.get("usage") or {}).get("completion_tokens"),
              "error": payload.get("error"), "code_found": bool(blocks)}
    if not blocks:
        result["answer_head"] = text[:300]
        return result
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test_duration.py"
        path.write_text(max(blocks, key=len))
        try:
            run = subprocess.run([sys.executable, "-I", "-m", "pytest", "-q", "-p",
                                  "no:cacheprovider", str(path)], cwd=tmp, capture_output=True,
                                 text=True, timeout=60, check=False)
            lines = run.stdout.strip().splitlines() or [""]
            result.update(pytest_rc=run.returncode, pytest=lines[-1],
                          failed=[x for x in lines if x.startswith("FAILED")][:5])
        except subprocess.TimeoutExpired:
            result.update(pytest_rc=None, pytest="timed out after 60 s")
        result["own_tests"] = len(re.findall(r"^\s*def test_", path.read_text(), re.MULTILINE))
        result["reference"] = reference(tmp, path)
        result["code"] = path.read_text()
    return result


def reference(tmp: str, path: Path) -> dict:
    """Run the spec's cases against the answer's parse_duration, in a child so a hang or crash stays there."""
    cases = json.dumps({"good": REFERENCE, "bad": REJECTED})
    try:
        run = subprocess.run([sys.executable, "-I", "-c", CHECK, str(path), cases], cwd=tmp,
                             capture_output=True, text=True, timeout=30, check=False)
    except subprocess.TimeoutExpired:
        return {"passed": 0, "of": len(REFERENCE) + len(REJECTED), "error": "timed out"}
    try:
        wrong = json.loads(run.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"passed": 0, "of": len(REFERENCE) + len(REJECTED), "error": run.stderr[-300:]}
    total = len(REFERENCE) + len(REJECTED)
    return {"passed": total - len(wrong), "of": total, "wrong": wrong}


def tool_call(model: str) -> dict:
    payload, seconds = chat(model, {"messages": [{"role": "user", "content": TOOL_PROMPT}],
                                    "tools": TOOLS, "max_tokens": 300})
    calls = message(payload).get("tool_calls") or []
    first = calls[0].get("function", {}) if calls else {}
    try:
        args = json.loads(first.get("arguments") or "null")
    except ValueError:
        args = "unparseable: " + str(first.get("arguments"))[:200]
    return {"seconds": seconds, "called": first.get("name"), "arguments": args,
            "content_head": (message(payload).get("content") or "")[:200],
            "error": payload.get("error")}


def stop(box: tiiny_probe.Box, model: str) -> dict:
    quoted = urllib.parse.quote(model, safe="")
    return tiiny_probe.shown(box.call("POST", f"/api/v1/models/{quoted}/stop", {}))


def running(box: tiiny_probe.Box) -> list[dict]:
    payload = tiiny_probe._json(box.call("GET", "/api/v1/models/running"))
    rows = (payload.get("instances") or {}).get("running") or []
    return [r for r in rows if isinstance(r, dict) and r.get("model_id")]


def put_back(box: tiiny_probe.Box, found: list[dict], box_name: str = "tiiny") -> dict:
    """Relaunch every model that ran before the bench (a big load evicts the small ones), wait
    until all run, then check the main chat model answers."""
    missing = [r["model_id"] for r in found if r["model_id"] not in
               {x["model_id"] for x in running(box)}]
    def launch(models: list[str]) -> None:
        for model in models:
            quoted = urllib.parse.quote(model, safe="")
            box.call("POST", f"/api/v1/models/{quoted}/launch", {"model_id": model})

    launch(missing)
    started = launched = time.monotonic()
    while time.monotonic() - started < LOAD_SECONDS:
        now = {x["model_id"] for x in running(box)}
        if all(r["model_id"] in now for r in found):
            break
        if time.monotonic() - launched >= RELAUNCH_S:  # a launch sent while a big model loads is dropped
            launch([r["model_id"] for r in found if r["model_id"] not in now])
            launched = time.monotonic()
        time.sleep(3)
    now = {x["model_id"] for x in running(box)}
    report = {"relaunched": missing, "not_back": [r["model_id"] for r in found
                                                  if r["model_id"] not in now],
              "seconds": round(time.monotonic() - started, 1)}
    for row in found:
        if "main" in (row.get("capabilities") or []):
            while True:  # listed running is not yet answering: a relaunched 27B needed another minute
                payload, _ = chat(f"box/{box_name}/{row['model_id']}", {"max_tokens": 8,
                                  "messages": [{"role": "user", "content": "Say hi."}]})  # fmt: skip
                if "choices" in payload or time.monotonic() - started >= LOAD_SECONDS:
                    break
                time.sleep(10)
            report["main_answers"] = "choices" in payload
    return report


def load(box: tiiny_probe.Box, box_name: str, model: str) -> dict:
    """Start `model` on the box, then time it until it answers through context. The start
    is the box's own API (context's load is the cockpit's alone); every answer, the probes
    included, waits its turn in context's queue for the box and the rest after each one
    (D.127), so `seconds_to_answer` includes that waiting."""
    quoted = urllib.parse.quote(model, safe="")
    tried = {}
    for verb, body in (("launch", {"model_id": model}), ("start", {})):
        answer = box.call("POST", f"/api/v1/models/{quoted}/{verb}", body)
        tried[verb] = tiiny_probe.shown(answer)
        if answer["status"] not in (404, 405):
            break
    started = time.monotonic()
    probe = {"max_tokens": 1, "messages": [{"role": "user", "content": "Say hi."}]}
    while time.monotonic() - started < LOAD_SECONDS:
        if "choices" in chat(f"box/{box_name}/{model}", probe, timeout=120)[0]:
            return {"verbs": tried, "loaded": True,
                    "seconds_to_answer": round(time.monotonic() - started, 1)}
        time.sleep(2)
    return {"verbs": tried, "loaded": False, "gave_up_after": LOAD_SECONDS}


def bench(box: tiiny_probe.Box, box_name: str, model: str, samples: int = 1) -> dict:
    started = time.monotonic()
    loaded = load(box, box_name, model)
    report = {"model": model, "load": loaded}
    if not loaded.get("loaded"):
        report["running"] = tiiny_probe.shown(box.call("GET", "/api/v1/models/running"))
        report["stop"] = stop(box, model)
        return report
    lane = f"box/{box_name}/{model}"
    report["speed"] = speed(lane)
    report["coding"] = [coding(lane) for _ in range(samples)]
    report["tool_call"] = tool_call(lane)
    report["stop"] = stop(box, model)
    report["minutes"] = round((time.monotonic() - started) / 60, 1)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("models", nargs="+")
    parser.add_argument("--box", default="tiiny")
    parser.add_argument("--samples", type=int, default=3, help="coding answers per model")
    parser.add_argument("--out", type=Path, help="also write the reports here")
    args = parser.parse_args(argv)
    tiiny_probe.LOAD_SECONDS = LOAD_SECONDS
    url, host = tiiny_probe.read_box(args.box)
    key = tiiny_probe.key_path(args.box).read_text(encoding="utf-8").strip()
    box = tiiny_probe.Box(url, key, host)
    found = running(box)
    if not found:
        raise SystemExit("nothing runs on the box: locked, or the key is wrong; nothing to put back")
    print(json.dumps({"found_running": [r["model_id"] for r in found]}), flush=True)
    try:
        reports = [bench(box, args.box, model, args.samples) for model in args.models]
    finally:
        print(json.dumps({"put_back": put_back(box, found, args.box)}), flush=True)
    if args.out:
        args.out.write_text(json.dumps(reports, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
