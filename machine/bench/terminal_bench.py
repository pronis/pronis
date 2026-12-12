"""Terminal-Bench 2.0 dry run on the model box: prove the setup before the one real run.

Terminal-Bench is a public agent benchmark (89 tasks, each in its own Docker container, run by
Harbor) on which Qwen published Qwen3.6-35B-A3B at 51.5 with the Terminus-2 agent. Before a
multi-day run counts, two things must hold: every task grades on this machine (the `oracle`
agent replays each task's reference solution, so it should pass all of them, with no model), and
Terminus-2 reaches the box's model through hai-context with Qwen's published settings. Verbs:

    terminal_bench.py queue --at HH:MM [--until HH:MM] [--smoke 5] [--tasks NAME ...] [--model ID]
    terminal_bench.py run DIR          (what the queued unit executes)

`queue` writes `<state>/hai/bench/tb-<stamp>/meta.json` and schedules the transient user unit
`tiiny-tb-<stamp>` (`git_sync.bench_running` holds service restarts while it runs). `run`:

1. `oracle` on every task, two at a time, no model; stopped if the disk runs low.
2. Waits until the box is unused, declares it busy until `--until`, loads the model, and sends
   one chat with the run's settings (`probe` in status.json: did thinking come back).
3. Terminus-2 on `--smoke` tasks the oracle passed (a fixed seed picks them), one at a time,
   each with Qwen's 3-hour limit, stopped at `--until` whatever is left.
4. In a `finally`, clears the declaration and puts the box's models back.

With `--tasks`, step 1 is skipped and step 3 runs on exactly those tasks. `--model` runs another
box model (default Qwen4-35B-A3B-Uncensored) with the same settings, so two models meet the same tasks.
Any Harbor job stops when the disk or the free memory runs low.

Everything lands in the run directory: `status.json`, Harbor's `jobs/`, `harbor-*.log`.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "machine/scripts")]

import clearance_bench as cb  # noqa: E402
import tiiny_bench  # noqa: E402

DATASET = "terminal-bench/terminal-bench-2"
BOX_MODEL = "orcarouter/Qwen4-35B-A3B-Uncensored"
UNIT_PREFIX = "tiiny-tb-"
SEED = 20261126
MIN_FREE_GB = 12.0
# Each task container may take its task.toml memory_mb (up to 8 GB, mcmc-sampling-stan) on a
# machine that also runs the desktop; below this the job stops rather than swap the box to death.
MIN_FREE_RAM_GB = 1.5
TASK_IMAGES = "alexgshaw/"  # where Terminal-Bench 2.0 pulls each task's image from
TASK_LIMIT_S = 3 * 3600  # Qwen's Terminal-Bench footnote: a 3-hour limit per task
# One model call, counted by the client from when it is sent: the box rests as long as it last
# worked before starting it (`rest_ratio`), then answers for up to its own 10 minutes.
CALL_TIMEOUT_S = 3600
# Qwen's Terminal-Bench footnote, as mirrors of the model card give it: thinking on (the model's
# default), temperature 1.0, top_p 0.95, top_k 20, max_tokens 80K. top_k and the thinking switch
# are not OpenAI fields, so they ride in the body as llama.cpp-style servers read them.
SETTINGS = {"temperature": 1.0, "top_p": 0.95, "max_tokens": 80_000,
            "extra_body": {"top_k": 20, "chat_template_kwargs": {"enable_thinking": True}}}


def passed_tasks(result: dict) -> tuple[list[str], list[str]]:
    """Task names that scored 1.0 and those that did not, from a Harbor job's result.json.
    Trial ids are `<task>__<suffix>`."""
    passed, other = set(), set()
    for evaluation in (result.get("stats") or {}).get("evals", {}).values():
        for reward, trials in (evaluation.get("reward_stats") or {}).get("reward", {}).items():
            for trial in trials:
                (passed if float(reward) == 1.0 else other).add(trial.rsplit("__", 1)[0])
        for trials in (evaluation.get("exception_stats") or {}).values():
            other.update(t.rsplit("__", 1)[0] for t in trials)
    return sorted(passed - other), sorted(other)


def pick(tasks: list[str], n: int, seed: int = SEED) -> list[str]:
    """A fixed sample, so a rerun of the dry run runs the same tasks."""
    return sorted(random.Random(seed).sample(sorted(tasks), min(n, len(tasks))))


def filters(tasks: list[str]) -> list[str]:
    """`-i` names a task with its org (`terminal-bench/fix-git`); a trial id has none."""
    return [arg for task in tasks for arg in ("-i", f"{DATASET.partition('/')[0]}/{task}")]


def finished_images(images: list[str], jobs: Path) -> list[str]:
    """The task images of trials that wrote their result; a running or queued task keeps its own.
    Image names spell the task with dots where trial names have dashes (install-windows-3.11)."""
    done = {trial.parent.name.split("__")[0] for trial in jobs.glob("*/result.json")}
    return [image for image in images if image.startswith(TASK_IMAGES)
            and image[len(TASK_IMAGES):].split(":")[0].replace(".", "-") in done]


def drop_finished_images(jobs: Path) -> None:
    """Free the disk the next task needs; docker refuses an image a container still uses."""
    listed = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"],
                            capture_output=True, text=True, check=False).stdout.split()
    if images := finished_images(listed, jobs):
        subprocess.run(["docker", "rmi", *images], capture_output=True, check=False)


def free_ram_gb() -> float:
    """MemAvailable from /proc/meminfo: what can be taken without swapping."""
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1e6
    return float("inf")


def harbor(directory: Path, name: str, args: list[str], *, deadline: float | None,
           env: dict | None = None) -> dict:
    """One Harbor job, stopped when the disk or the memory runs low or the deadline passes."""
    meta = cb.read_json(directory / "meta.json") or {}
    argv = [meta.get("harbor") or "harbor", "run", "-d", DATASET, "-o", str(directory / "jobs"),
            "--job-name", name, *args]
    started, why = time.monotonic(), None
    with (directory / f"harbor-{name}.log").open("ab") as log:
        proc = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, env=env or os.environ.copy())
        while proc.poll() is None:
            free = shutil.disk_usage("/").free / 1e9
            if free < MIN_FREE_GB:
                drop_finished_images(directory / "jobs" / name)
                free = shutil.disk_usage("/").free / 1e9
            if free < MIN_FREE_GB:
                why = f"disk: {free:.1f} GB free"
            elif (ram := free_ram_gb()) < MIN_FREE_RAM_GB:
                why = f"ram: {ram:.1f} GB available"
            elif deadline is not None and time.time() > deadline:
                why = "deadline"
            if why:
                proc.send_signal(signal.SIGINT)  # Harbor writes its result on an interrupt
                try:
                    proc.wait(timeout=300)
                except subprocess.TimeoutExpired:
                    proc.kill()
                break
            time.sleep(30)
    result = cb.read_json(directory / "jobs" / name / "result.json") or {}
    passed, other = passed_tasks(result)
    return {"exit": proc.returncode, "stopped": why, "minutes": round((time.monotonic() - started) / 60, 1),
            "passed": passed, "not_passed": other}


def window(handle, model: str) -> int | None:
    """The context the box gives the model, from its own listing of running models."""
    payload = cb.tiiny_probe._json(handle.call("GET", "/v1/models"))
    for row in payload.get("data") or []:
        if isinstance(row, dict) and row.get("id") == model and isinstance(row.get("context_window"), int):
            return row["context_window"]
    return None


def probe(model: str = BOX_MODEL) -> dict:
    """One chat with the run's settings: does the box answer, and does thinking come back."""
    body = {k: v for k, v in SETTINGS.items() if k != "extra_body"} | SETTINGS["extra_body"]
    body.update(max_tokens=2000, messages=[{"role": "user", "content": "What is 17 * 23? Answer with the number."}])
    payload, seconds = tiiny_bench.chat(f"box/tiiny/{model}", body, timeout=900)
    message = tiiny_bench.message(payload)
    return {"seconds": seconds, "error": payload.get("error"), "usage": payload.get("usage"),
            "finish_reason": ((payload.get("choices") or [{}])[0]).get("finish_reason"),
            "thinking_chars": len(message.get("reasoning_content") or ""),
            "answer": (message.get("content") or "")[-40:]}


def agent_config(directory: Path, context: int | None, model: str = BOX_MODEL) -> Path:
    """The agent alone: the dataset and its tasks go on the command line, since a config's
    `datasets` list appends to `-d` and would run the whole set again."""
    config = {"agents": [{
        "name": "terminus-2",
        "model_name": f"openai/box/tiiny/{model}",
        "override_timeout_sec": TASK_LIMIT_S,
        "kwargs": {"api_base": cb.CONTEXT + "/v1", "temperature": SETTINGS["temperature"],
                   "llm_call_kwargs": {"top_p": SETTINGS["top_p"], "max_tokens": SETTINGS["max_tokens"],
                                       "extra_body": SETTINGS["extra_body"], "timeout": CALL_TIMEOUT_S},
                   "model_info": {"max_input_tokens": context or 131_072,
                                  "max_output_tokens": SETTINGS["max_tokens"],
                                  "input_cost_per_token": 0, "output_cost_per_token": 0}},
    }]}
    path = directory / "terminus.json"
    cb.write_json(path, config)
    return path


def run(directory: Path) -> int:
    meta = cb.read_json(directory / "meta.json")
    if meta is None:
        raise cb.BenchError(f"{directory} holds no meta.json")
    status = {"state": "running", "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "oracle": None, "box": None, "probe": None, "smoke": None, "put_back": None, "finished_at": None}
    save = lambda: cb.write_json(directory / "status.json", status)  # noqa: E731
    save()
    deadline, found, declared, handle = meta["until_epoch"], None, False, None
    model = meta.get("model") or BOX_MODEL
    try:
        if meta.get("tasks"):  # graded by an earlier oracle pass
            status["oracle"], passing = "skipped: tasks named", meta["tasks"]
        else:
            status["oracle"] = harbor(directory, "oracle", ["-a", "oracle", "-n", "2"], deadline=deadline)
            passing = status["oracle"]["passed"]
        save()
        if not passing:
            status["state"] = "oracle passed nothing"
            return 3
        reason = cb.wait_until_idle("tiiny")
        if reason:
            status["state"] = f"box: {reason}"
            return 3
        handle = cb.open_box("tiiny")
        found = tiiny_bench.running(handle)
        box: dict[str, object] = {"was_running": [r["model_id"] for r in found]}
        status["box"] = box
        busy = cb.declare("tiiny", deadline - time.time(), models=[model, *box["was_running"]])
        box["busy"], declared = busy, bool(busy.get("declared"))
        if model not in box["was_running"]:
            box["load"] = tiiny_bench.load(handle, "tiiny", model)
        context = box["context_window"] = window(handle, model)
        save()
        status["probe"] = probe(model)
        save()
        if status["probe"]["error"]:
            status["state"] = "probe failed"
            return 4
        tasks = meta.get("tasks") or pick(passing, meta["smoke"])
        config = agent_config(directory, context, model)
        env = {**os.environ, "OPENAI_API_KEY": cb.read_token("evals")}
        status["smoke"] = {"tasks": tasks, **harbor(directory, "terminus", ["-c", str(config), "-n", "1", *filters(tasks)],
                                                    deadline=deadline, env=env)}
        status["state"] = "finished"
        return 0
    finally:
        if declared:
            cb.declare("tiiny", None)
        if found is not None:
            status["put_back"] = restore(handle, found, model)
        if status["state"] == "running":
            status["state"] = "interrupted"
        status["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        save()


def restore(handle, found: list[dict], model: str = BOX_MODEL) -> dict:
    """Stop the bench's own model when it was not running before, then relaunch what was, as
    clearance_bench does: left loaded, it competes with them (2026-11-26: two never came back)."""
    report: dict[str, object] = {}
    if model not in {r["model_id"] for r in found}:
        try:
            report["stopped"] = tiiny_bench.stop(handle, model).get("status")
        except Exception as exc:  # noqa: BLE001 - put_back still runs and reports what is running
            report["stopped"] = f"{type(exc).__name__}: {exc}"
    try:
        report.update(tiiny_bench.put_back(handle, found, "tiiny"))
    except Exception as exc:  # noqa: BLE001 - recorded: the box state is the owner's to check
        report["error"] = f"{type(exc).__name__}: {exc}"
    return report


def queue(at: str, until: str, smoke: int, *, tasks: list[str] | None = None,
          model: str = BOX_MODEL, now: datetime | None = None) -> dict:
    now = now or datetime.now().astimezone()
    start, end = cb.parse_at(at, now), cb.parse_at(until, now)
    if end <= start:
        end = cb.parse_at(until, start)
    binary = shutil.which("harbor") or shutil.which("harbor", path=str(Path("~/.local/bin").expanduser()))
    if not binary:
        raise cb.BenchError("harbor is not installed: uv tool install harbor")
    stamp = now.strftime("%Y%m%d-%H%M%S")
    directory = cb.state_dir() / f"tb-{stamp}"
    directory.mkdir(parents=True, exist_ok=False)
    unit = UNIT_PREFIX + stamp
    cb.write_json(directory / "meta.json", {
        "stamp": stamp, "unit": unit, "dataset": DATASET, "model": model, "smoke": smoke, "tasks": tasks or [],
        "start": start.isoformat(timespec="seconds"), "until": end.isoformat(timespec="seconds"),
        "until_epoch": end.timestamp(), "harbor": binary, "settings": SETTINGS})
    argv = ["systemd-run", "--user", f"--unit={unit}", f"--on-calendar={start.strftime('%Y-%m-%d %H:%M:%S')}",
            "--collect", "--property=TimeoutStopSec=600", "--description=Terminal-Bench dry run",
            f"--setenv=PATH={os.environ.get('PATH', '')}",
            sys.executable, str(Path(__file__).resolve()), "run", str(directory)]
    done = subprocess.run(argv, capture_output=True, text=True)
    if done.returncode != 0:
        raise cb.BenchError(f"systemd-run failed ({done.returncode}): {done.stderr.strip()}")
    return {"unit": unit, "dir": str(directory), "start": start.isoformat(timespec="seconds"),
            "until": end.isoformat(timespec="seconds")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    q = sub.add_parser("queue")
    q.add_argument("--at", required=True)
    q.add_argument("--until", default="12:00")
    q.add_argument("--smoke", type=int, default=5)
    q.add_argument("--tasks", nargs="+", help="run Terminus-2 on these tasks only, without the oracle pass")
    q.add_argument("--model", default=BOX_MODEL, help="the box model Terminus-2 runs on, Qwen's settings kept")
    sub.add_parser("run").add_argument("dir", type=Path)
    args = ap.parse_args(argv)
    if args.verb == "run":
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so `finally` puts the box back
        return run(args.dir)
    print(json.dumps(queue(args.at, args.until, args.smoke, tasks=args.tasks, model=args.model)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
