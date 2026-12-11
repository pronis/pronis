"""Bench models for clearance on a model box, queued from the cockpit (fleet plan chunk 8c).

`clearance.py` rates a model on `agent/told`, the omp agent told about its sandbox. This runs
that same setup on the models the owner ticks, so a size-rule claim ("it names 35B, so it codes")
meets a measurement. Four verbs, JSON on stdout:

    clearance_bench.py cost MODEL... [--tasks 20] [--taskset PATH]
    clearance_bench.py queue MODEL... --at <ISO local time | HH:MM> [--tasks 20] [--box tiiny]
    clearance_bench.py list
    clearance_bench.py cancel STAMP
    clearance_bench.py run DIR          (what the queued unit executes)

`queue` writes `<state>/hai/bench/clearance-<stamp>/` (`XDG_STATE_HOME` honoured): `meta.json`, a
`tiers.toml` (the tracked catalogue plus one tier per model it lacks, handed to plan.py through
`PRONIS_TIERS_FILE`), one plan per model and the shared `results.jsonl`, then schedules the transient
user unit `tiiny-clearance-<stamp>` (a timer and its service; `git_sync.bench_running` holds service
restarts while the service runs). `run` waits until the box is unused, declares it busy at
hai-context, loads and benches each model, and in a `finally` clears the declaration and puts the
box's models back. Results: `clearance.py --results <dir>/results.jsonl`.
"""

from __future__ import annotations

import argparse
import json
import os
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "machine" / "scripts")]

import clearance  # noqa: E402
import tiiny_bench  # noqa: E402
import tiiny_probe  # noqa: E402
from plan import read_rows  # noqa: E402

CONTEXT = pronis_env("PRONIS_CONTEXT_URL", "http://127.0.0.1:18701")
#: The taskset the published `agent/told` rows ran on (run G), so a new model's rows compare with them.
TASKSET = ROOT / "docs/research/data/2026-11-local-coding-bench/tasks/taskset-symptoms.json"
SETUP = clearance.JUDGED_SETUP
VARIANT = SETUP.partition("/")[2]  # the plan variant that labels rows `agent/told@<tier>`
UNIT_PREFIX = "tiiny-clearance-"
STAMP = re.compile(r"^\d{8}-\d{6}$")
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
MAX_AHEAD = timedelta(days=7)
POLL_S, QUIET_POLLS, MAX_WAIT_S = 30, 3, 6 * 3600
#: hai-context refuses a busy declaration past 48 hours (`BUSY_MAX_S`) and a label over 40 characters.
BUSY_CAP_S, BUSY_FLOOR_S, BUSY_LABEL = 47 * 3600, 900, "clearance bench"
#: omp compacts by the window it is told; an unlisted model's real window is unknown, so the
#: smaller default errs towards compacting early, never towards overflowing the box.
DEFAULT_WINDOW = 32768


class BenchError(SystemExit):
    """A refusal with its reason; the process exits 2 with the reason on stderr."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"clearance_bench: {reason}")
        self.code = 2


# ---- state ----------------------------------------------------------------------------------


def state_dir() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state").expanduser()
    return base / "hai" / "bench"


def run_dir(stamp: str, base: Path | None = None) -> Path:
    if not STAMP.match(stamp):
        raise BenchError(f"{stamp!r} is not a stamp (YYYYMMDD-HHMMSS)")
    return (base or state_dir()) / f"clearance-{stamp}"


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    os.replace(tmp, path)


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError as exc:
        raise BenchError(f"{path} does not parse: {exc}") from None
    return data if isinstance(data, dict) else None


# ---- cost -----------------------------------------------------------------------------------


def told_seconds(results: Path) -> list[float]:
    """`wall_clock_s` of every judged-setup attempt in `results`: the whole cell, passes, failures
    and limit hits alike, since a run pays for all of them."""
    prefix = f"{SETUP}@"
    return [float(r["wall_clock_s"]) for r in read_rows(results)
            if str(r.get("model", "")).startswith(prefix) and isinstance(r.get("wall_clock_s"), int | float)]


def measured_loads(base: Path) -> list[float]:
    """Load times earlier clearance runs measured (`status.json`), the only source of one."""
    out = []
    for path in sorted(base.glob("clearance-*/status.json")) if base.is_dir() else []:
        status = read_json(path) or {}
        out += [m["load_seconds"] for m in (status.get("models") or {}).values()
                if isinstance(m.get("load_seconds"), int | float)]
    return out


def task_count(taskset: Path) -> int:
    data = json.loads(taskset.read_text(encoding="utf-8"))
    return len(data.get("kept", data if isinstance(data, list) else []))


def cost(models: list[str], tasks: int = 20, *, results: Path = clearance.PUBLISHED,
         taskset: Path = TASKSET, base: Path | None = None) -> dict:
    """What the bench would take, from numbers measured earlier; a number never measured is null and
    named under `absent`, never defaulted. A taskset smaller than `tasks` is repeated until it reaches
    `tasks` runs, since clearance.py counts every graded row and needs `--min-runs` (20) of them."""
    if not models:
        raise BenchError("name at least one model")
    available = task_count(taskset)
    n_tasks = min(tasks, available)
    repeats = -(-tasks // n_tasks) if n_tasks else 1
    seconds = told_seconds(results)
    loads = measured_loads(base or state_dir())
    per_cell = round(statistics.median(seconds), 1) if seconds else None
    load = round(statistics.median(loads), 1) if loads else None
    cells = len(models) * n_tasks * repeats
    total = None if per_cell is None else cells * per_cell + len(models) * (load or 0)
    try:
        shown = results.relative_to(ROOT).as_posix()
    except ValueError:
        shown = results.name
    return {
        "models": models, "tasks": n_tasks, "tasks_requested": tasks, "tasks_available": available,
        "repeats": repeats, "cells": cells, "seconds_per_cell": per_cell, "load_seconds_per_model": load,
        "hours": None if total is None else round(total / 3600, 2),
        "measured_from": f"{shown}: {len(seconds)} rows of {SETUP}",
        "measured": [f"seconds_per_cell: median wall_clock_s of {len(seconds)} {SETUP} rows"] * bool(seconds)
        + [f"load_seconds_per_model: median of {len(loads)} earlier clearance loads"] * bool(loads),
        "absent": [f"seconds_per_cell: no {SETUP} rows in {results.name}"] * (not seconds)
        + ["load_seconds_per_model: no clearance run has timed a load yet, so hours leave it out"] * (not loads)
        + ["start and golden grading of each task, once per model, is not in hours"],
    }


# ---- the box and hai-context ----------------------------------------------------------------


def open_box(name: str) -> tiiny_probe.Box:
    url, host = tiiny_probe.read_box(name)
    return tiiny_probe.Box(url, tiiny_probe.key_path(name).read_text(encoding="utf-8").strip(), host)


def box_models(name: str) -> list[str]:
    """The ids the box's catalogue lists: what the cockpit offers."""
    answer = open_box(name).call("GET", "/api/v1/models/?including_downloading=false")
    rows = tiiny_probe._json(answer).get("data")
    if answer["status"] != 200 or not isinstance(rows, list):
        raise BenchError(f"box {name!r} did not list its models (status {answer['status']}): locked or unplugged")
    return [r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)]


def read_token(name: str) -> str:
    path = Path(pronis_env("PRONIS_TOKENS_DIR", str(pronis_home("config") / "tokens"))).expanduser() / name
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise BenchError(f"cannot read the {name} token: {exc.strerror}") from None


class Refused(Exception):
    """hai-context answered 4xx: waiting will not change it."""


def context_call(method: str, path: str, body: dict | None = None, *, timeout: float = 15) -> dict:
    """One call to hai-context as the `surface` principal. The token is read here, sent, and
    scrubbed from any message; HTTPError text carries no header, but the scrub costs nothing."""
    token = read_token("surface")
    request = urllib.request.Request(
        CONTEXT + path, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"authorization": f"Bearer {token}", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise Refused(f"hai-context answered {exc.code} to {method} {path}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ConnectionError(str(exc).replace(token, "<token>")) from None


def box_idle(snapshot: dict) -> bool:
    """No owner request, nothing running, nobody waiting, no job's declared end, none in the background."""
    return (snapshot.get("owner_requests") == 0 and not snapshot.get("background")
            and snapshot.get("running") is None and not snapshot.get("waiting")
            and "busy_until" not in snapshot)


def wait_until_idle(box: str, *, sleep=time.sleep, clock=time.monotonic) -> str | None:
    """None once `QUIET_POLLS` polls in a row, `POLL_S` apart, see the box idle; else why not."""
    started, quiet = clock(), 0
    while True:
        try:
            snapshot = (context_call("GET", "/v1/guests/queue").get("boxes") or {}).get(box)
        except Refused as exc:
            return f"cannot read the box's queue: {exc}"
        except ConnectionError:
            snapshot = {"owner_requests": 1}  # hai-context down: not provably idle, keep waiting
        if snapshot is None:
            return f"hai-context knows no box {box!r}"
        quiet = quiet + 1 if box_idle(snapshot) else 0
        if quiet >= QUIET_POLLS:
            return None
        if clock() - started >= MAX_WAIT_S:
            return "box busy"
        sleep(POLL_S)


def declare(box: str, seconds: float | None, *, clock=time.time, label: str = BUSY_LABEL,
            models: list[str] | None = None) -> dict:
    """Tell hai-context when the box frees (`seconds` from now), or clear it with None. `models`
    are the box's models the job runs; any other may be removed meanwhile."""
    until = None if seconds is None else clock() + min(max(seconds, BUSY_FLOOR_S), BUSY_CAP_S)
    body = {"box": box, "until": until, "label": label}
    if models is not None and until is not None:
        body["models"] = models
    try:
        context_call("POST", "/v1/guests/busy", body)
    except (Refused, ConnectionError) as exc:
        return {"declared": False, "error": str(exc)}
    return {"declared": until is not None}


# ---- queue ----------------------------------------------------------------------------------


def parse_at(text: str, now: datetime) -> datetime:
    """`HH:MM` is the next such time; anything else is an ISO time, local when it has no zone."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    try:
        if match:
            at = now.replace(hour=int(match[1]), minute=int(match[2]), second=0, microsecond=0)
            at = at if at > now else at + timedelta(days=1)
        else:
            at = datetime.fromisoformat(text.strip())
            at = at.astimezone() if at.tzinfo is None else at
    except ValueError:
        raise BenchError(f"{text!r} is neither HH:MM nor an ISO time") from None
    if at <= now:
        raise BenchError(f"{text!r} is in the past")
    if at > now + MAX_AHEAD:
        raise BenchError(f"{text!r} is more than 7 days ahead")
    return at


def tier_for(model: str, box: str, tiers: dict, window: int) -> tuple[str, str]:
    """`(tier name, block to append or "")`. A tracked tier already naming the model is reused, so
    the rows carry its own window and settings (the published told rows are `tiiny`); else a tier
    named by the model's id, which is the name `clearance.py` reads such a row's model back as."""
    route = f"hai/box/{box}/{model}"
    for name, raw in tiers.items():
        if raw.get("model") == route and raw.get("runner") == "omp" and not raw.get("helper") \
                and not raw.get("omp_model"):
            return name, ""
    alias = clearance._id(model)
    if alias in tiers:
        raise BenchError(f"{model!r} would be tier {alias!r}, a name the catalogue already uses for another model")
    block = (f'\n[tiers."{alias}"]\nrunner = "omp"\nmodel = "{route}"\n'
             f'use_for = "clearance bench of {alias}"\nedit = "replace"\nmax_time_s = 1800\n'
             f"window = {window}\nbench_only = true\n")
    return alias, block


def write_run(directory: Path, models: list[str], box: str, tasks: int, window: int, taskset: Path,
              repeats: int = 1) -> dict[str, str]:
    """Everything `run` needs, in `directory`; returns `{model: tier}`."""
    tracked = (ROOT / "background" / "tiers.toml").read_text(encoding="utf-8")
    tiers = tomllib.loads(tracked).get("tiers") or {}
    text, chosen = tracked, {}
    for model in models:
        tier, block = tier_for(model, box, tiers, window)
        if block:
            text += block
            tiers[tier] = {"model": f"hai/box/{box}/{model}"}
        chosen[model] = tier
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "tiers.toml").write_text(text, encoding="utf-8")
    for model, tier in chosen.items():
        (directory / f"{tier}.toml").write_text(
            f'# Clearance bench of {model}: the published `{VARIANT}` variant on tier {tier!r}.\n'
            f'[plan]\nname = "{directory.name}-{tier}"\ntaskset = "{taskset}"\nresults = "results.jsonl"\n'
            f'report = "report-{tier}.md"\nrepeats = {repeats}\nself_comparison = false\nmax_tasks = {tasks}\n\n'
            f'[variants.{VARIANT}]\nagent = "{tier}"\ncontext = true\n', encoding="utf-8")
    return chosen


def check_plans(directory: Path, tiers: dict[str, str]) -> None:
    """Load every plan as plan.py will, so a bad one fails now and not at 2 a.m."""
    from plan import PlanError, load_plan

    os.environ["PRONIS_TIERS_FILE"] = str(directory / "tiers.toml")
    try:
        for tier in set(tiers.values()):
            load_plan(directory / f"{tier}.toml")
    except PlanError as exc:
        raise BenchError(f"the plan does not load: {exc}") from None


def queue(models: list[str], at: str, tasks: int = 20, box: str = "tiiny", *, window: int = DEFAULT_WINDOW,
          taskset: Path = TASKSET, now: datetime | None = None, base: Path | None = None) -> dict:
    now = now or datetime.now().astimezone()
    start = parse_at(at, now)
    bad = [m for m in models if not MODEL_ID.match(m)]
    if bad or not models or len(set(models)) != len(models):
        raise BenchError(f"model ids must be distinct and made of letters, digits and . _ / -: {bad or models}")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", box):
        raise BenchError(f"{box!r} is not a box name")
    listed = box_models(box)
    unknown = [m for m in models if m not in listed]
    if unknown:
        raise BenchError(f"the box {box!r} lists no model {unknown}; it lists {listed}")
    estimate = cost(models, tasks, taskset=taskset, base=base)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    directory = run_dir(stamp, base)
    chosen = write_run(directory, models, box, estimate["tasks"], window, taskset,
                       estimate.get("repeats", 1))
    try:
        check_plans(directory, chosen)
    finally:
        os.environ.pop("PRONIS_TIERS_FILE", None)
    unit = UNIT_PREFIX + stamp
    write_json(directory / "meta.json", {
        "stamp": stamp, "box": box, "models": chosen, "tasks": estimate["tasks"], "unit": unit,
        "start": start.isoformat(timespec="seconds"), "cost": estimate, "taskset": str(taskset)})
    argv = ["systemd-run", "--user", f"--unit={unit}", f"--on-calendar={start.strftime('%Y-%m-%d %H:%M:%S')}",
            "--collect", "--property=TimeoutStopSec=1200", "--description=clearance bench",
            sys.executable, str(Path(__file__).resolve()), "run", str(directory)]
    done = subprocess.run(argv, capture_output=True, text=True)
    if done.returncode != 0:
        raise BenchError(f"systemd-run failed ({done.returncode}): {done.stderr.strip()}")
    return {"stamp": stamp, "unit": unit, "timer": unit + ".timer", "start": start.isoformat(timespec="seconds"),
            "dir": str(directory), "taskset": taskset.name, "cost": estimate}


def units() -> list[dict]:
    done = subprocess.run(["systemctl", "--user", "list-units", "--all", "--no-legend", "--plain",
                           f"{UNIT_PREFIX}*"], capture_output=True, text=True)
    rows = [line.split(None, 4) for line in done.stdout.splitlines() if line.strip()]
    return [{"unit": r[0], "load": r[1], "active": r[2], "sub": r[3]} for r in rows if len(r) >= 4]


def list_runs(base: Path | None = None) -> dict:
    live = {u["unit"]: u for u in units()}
    runs = []
    for meta_path in sorted((base or state_dir()).glob("clearance-*/meta.json")):
        meta = read_json(meta_path) or {}
        status = read_json(meta_path.parent / "status.json") or {}
        unit = meta.get("unit", "")
        if status.get("state") in ("finished", "skipped", "cancelled", "interrupted"):
            state = status["state"]
        elif live.get(unit + ".service", {}).get("active") == "active":
            state = "running"
        elif live.get(unit + ".timer", {}).get("active") == "active":
            state = "queued"
        else:
            state = "gone"  # neither unit exists and no status: it never started, or was killed
        runs.append({"stamp": meta.get("stamp"), "state": state, "start": meta.get("start"), "box": meta.get("box"),
                     "models": list(meta.get("models") or {}), "tasks": meta.get("tasks"), "dir": str(meta_path.parent),
                     "status": status or None})
    return {"runs": runs, "units": list(live.values())}


def cancel(stamp: str, base: Path | None = None) -> dict:
    directory = run_dir(stamp, base)
    meta = read_json(directory / "meta.json")
    if meta is None:
        raise BenchError(f"no clearance run {stamp}")
    stopped = {}
    for suffix in (".timer", ".service"):
        done = subprocess.run(["systemctl", "--user", "stop", meta["unit"] + suffix], capture_output=True, text=True)
        stopped[meta["unit"] + suffix] = done.returncode == 0
    if (read_json(directory / "status.json") or {}).get("state") not in ("finished", "skipped"):
        write_json(directory / "status.json", {**(read_json(directory / "status.json") or {}), "state": "cancelled"})
    return {"stamp": stamp, "stopped": stopped}


# ---- run ------------------------------------------------------------------------------------


def run(directory: Path, *, sleep=time.sleep) -> int:
    meta = read_json(directory / "meta.json")
    if meta is None:
        raise BenchError(f"{directory} holds no meta.json")
    box, tiers, tasks = meta["box"], meta["models"], meta["tasks"]
    per_cell, load = meta["cost"]["seconds_per_cell"], meta["cost"]["load_seconds_per_model"] or 0
    cells = tasks * (meta["cost"].get("repeats") or 1)
    status = {"stamp": meta["stamp"], "state": "running", "box": box, "skipped": None, "was_running": None,
              "busy": None, "put_back": None, "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "finished_at": None, "models": {m: {"state": "pending", "rows": 0, "minutes": None, "load_seconds": None,
                                                  "error": None} for m in tiers}}
    save = lambda: write_json(directory / "status.json", status)  # noqa: E731
    save()
    found, declared = None, False
    try:
        reason = wait_until_idle(box, sleep=sleep)
        if reason is None:
            handle = open_box(box)
            found = tiiny_bench.running(handle)
            status["was_running"] = [r["model_id"] for r in found]
            if not found:
                reason = "nothing runs on the box: locked, or the key is wrong"
        if reason:
            status["skipped"] = reason
            for entry in status["models"].values():
                entry["state"] = "skipped"
            status["state"] = "skipped"
            return 3
        for index, (model, tier) in enumerate(tiers.items()):
            entry = status["models"][model]
            entry["state"] = "running"
            left = len(tiers) - index
            remaining = None if per_cell is None else left * (cells * per_cell + load)
            status["busy"] = declare(box, remaining, models=[*list(tiers)[index:], *status["was_running"]]) if remaining is not None else {
                "declared": False, "error": "no measured seconds per cell, so no end to declare"}
            declared = declared or bool(status["busy"].get("declared"))
            save()
            started = time.monotonic()
            bench_model(handle, box, model, tier, directory, entry, tasks)
            entry["minutes"] = round((time.monotonic() - started) / 60, 1)
            save()
        status["state"] = "finished"
        return 0
    finally:
        if declared:
            declare(box, None)
        if found is not None:
            try:
                status["put_back"] = tiiny_bench.put_back(handle, found, box)
            except Exception as exc:  # noqa: BLE001 - recorded: the box state is the owner's to check
                status["put_back"] = {"error": f"{type(exc).__name__}: {exc}"}
        if status["state"] == "running":
            status["state"] = "interrupted"
        status["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        save()


def bench_model(handle, box: str, model: str, tier: str, directory: Path, entry: dict, tasks: int) -> None:
    """Load `model` if needed, run its plan, count its rows; leaves the box's model stopped if this loaded it."""
    loaded_here = False
    try:
        # plan.py refuses omp cells without it, and a timer's unit inherits no shell environment.
        # Read before loading, so a missing token never swaps the box's models out for nothing.
        try:
            token = read_token("gateway")
        except BenchError as exc:  # a SystemExit, which the `except Exception` below lets through
            entry.update(state="failed", error=str(exc))
            return
        if model not in {r["model_id"] for r in tiiny_bench.running(handle)}:
            loaded = tiiny_bench.load(handle, box, model)
            entry["load_seconds"] = loaded.get("seconds_to_answer")
            if not loaded.get("loaded"):
                entry.update(state="failed", error="the model did not load")
                return
            loaded_here = True
        # Its own declared end spans every model; each plan.py leaves it alone.
        env = {**os.environ, "PRONIS_TIERS_FILE": str(directory / "tiers.toml"), "PRONIS_BUSY_DECLARED": "1",
               "PRONIS_TOKEN": token}
        with (directory / f"{tier}.log").open("ab") as log:
            code = subprocess.run([sys.executable, str(HERE / "plan.py"), str(directory / f"{tier}.toml")],
                                  cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
        name = f"{directory.name}-{tier}"
        entry["rows"] = sum(1 for r in read_rows(directory / "results.jsonl")
                            if r.get("plan") == name and r.get("variant") == VARIANT)
        entry.update(state="done" if code == 0 else "failed", error=None if code == 0 else f"plan.py exited {code}")
    except Exception as exc:  # noqa: BLE001 - one model failing must not stop the others
        entry.update(state="failed", error=f"{type(exc).__name__}: {exc}")
    finally:
        if loaded_here:
            try:
                tiiny_bench.stop(handle, model)
            except Exception as exc:  # noqa: BLE001 - put_back checks what is running at the end
                entry["error"] = entry["error"] or f"stop failed: {exc}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    for verb in ("cost", "queue"):
        p = sub.add_parser(verb)
        p.add_argument("models", nargs="+")
        p.add_argument("--tasks", type=int, default=20)
        p.add_argument("--taskset", type=Path, default=TASKSET)
        if verb == "queue":
            p.add_argument("--at", required=True)
            p.add_argument("--box", default="tiiny")
            p.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    sub.add_parser("list")
    sub.add_parser("cancel").add_argument("stamp")
    sub.add_parser("run").add_argument("dir", type=Path)
    args = ap.parse_args(argv)
    if args.verb == "run":
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so `finally` puts the box back
        return run(args.dir)
    if args.verb == "cost":
        out = cost(args.models, args.tasks, taskset=args.taskset)
    elif args.verb == "queue":
        out = queue(args.models, args.at, args.tasks, args.box, window=args.window, taskset=args.taskset)
    elif args.verb == "list":
        out = list_runs()
    else:
        out = cancel(args.stamp)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
