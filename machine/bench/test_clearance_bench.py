"""clearance_bench: cost from measured rows, the queue's unit and plans, and a run that always puts the box back.

Nothing here reaches hai-context, the Tiiny or systemd: `systemd-run` is a recording stub on PATH,
the box and hai-context are monkeypatched, and the plan subprocess is faked.
"""

import json
import time
import os
import stat
import sys
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clearance_bench as cb  # noqa: E402

SECRET = "s3cret-surface-token-value"
GATEWAY = "s3cret-gateway-token-value"
NOW = datetime(2026, 11, 22, 12, 0, 0).astimezone()
RUNNING = [{"model_id": "Chat-Main-4B", "capabilities": ["main"]}]
IDLE = {"owner_requests": 0, "background": False, "running": None, "waiting": []}


def _row(model: str, wall: float, **extra) -> str:
    return json.dumps({"model": model, "wall_clock_s": wall, "task_type": "code", "resolved": True, **extra})


@pytest.fixture
def results(tmp_path) -> Path:
    path = tmp_path / "results.jsonl"
    rows = [_row(f"{cb.SETUP}@tiiny+context", w) for w in (100, 200, 900)]
    rows += [_row("agent/noted@tiiny", 5000), _row("(golden)", 1)]  # other setups and controls never count
    path.write_text("\n".join(rows) + "\n")
    return path


@pytest.fixture
def taskset(tmp_path) -> Path:
    path = tmp_path / "taskset.json"
    path.write_text(json.dumps({"kept": [{"turn_id": f"t{i}", "repo": "hai-context"} for i in range(5)]}))
    return path


@pytest.fixture
def state(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("PRONIS_TOKENS_DIR", str(tmp_path / "tokens"))
    (tmp_path / "tokens").mkdir(exist_ok=True)
    (tmp_path / "tokens" / "surface").write_text(SECRET + "\n")
    return tmp_path / "state" / "hai" / "bench"


@pytest.fixture
def fake_systemd(tmp_path, monkeypatch) -> Path:
    bin_dir, log = tmp_path / "bin", tmp_path / "argv.log"
    bin_dir.mkdir()
    stub = bin_dir / "systemd-run"
    stub.write_text(f'#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done > {log}\n')
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return log


def test_cost_is_the_median_of_the_judged_setup_only(results, taskset, state):
    out = cb.cost(["A-30B", "B-30B"], 20, results=results, taskset=taskset, base=state)
    assert cb.told_seconds(results) == [100, 200, 900]  # population: three judged rows, not five
    assert out["seconds_per_cell"] == 200.0
    assert out["tasks"] == 5 and out["tasks_requested"] == 20  # the taskset holds five
    # clearance.py needs 20 graded rows: five tasks run four times reach them
    assert out["repeats"] == 4 and out["cells"] == 2 * 5 * 4
    assert out["hours"] == round(40 * 200 / 3600, 2)
    assert "3 rows" in out["measured_from"] and "results.jsonl" in out["measured_from"]
    assert out["load_seconds_per_model"] is None
    assert any("load_seconds_per_model" in a for a in out["absent"])


def test_cost_with_no_rows_says_so_and_invents_nothing(tmp_path, taskset, state):
    empty = tmp_path / "none.jsonl"
    empty.write_text("")
    out = cb.cost(["A-30B"], 3, results=empty, taskset=taskset, base=state)
    assert out["seconds_per_cell"] is None and out["hours"] is None
    assert any("seconds_per_cell" in a for a in out["absent"])


def test_cost_adds_a_load_time_an_earlier_run_measured(results, taskset, state):
    old = state / "clearance-20261101-000000"
    old.mkdir(parents=True)
    (old / "status.json").write_text(json.dumps({"models": {"x": {"load_seconds": 60.0}, "y": {"load_seconds": None}}}))
    out = cb.cost(["A-30B"], 2, results=results, taskset=taskset, base=state)
    assert out["load_seconds_per_model"] == 60.0
    assert out["hours"] == round((2 * 200 + 60) / 3600, 2)


def test_the_published_results_have_told_rows():
    assert len(cb.told_seconds(cb.clearance.PUBLISHED)) > 0
    assert cb.task_count(cb.TASKSET) > 0


@pytest.mark.parametrize("at", ["2026-11-22T11:00:00", "2026-12-01T00:00:00", "garbage"])
def test_queue_refuses_a_past_or_too_far_or_unreadable_time(at):
    with pytest.raises(cb.BenchError):
        cb.parse_at(at, NOW)


def test_hh_mm_is_the_next_such_time():
    assert cb.parse_at("13:30", NOW) == NOW.replace(hour=13, minute=30)
    assert cb.parse_at("09:00", NOW) == NOW.replace(hour=9, minute=0) + timedelta(days=1)


def test_queue_schedules_one_unit_without_a_shell_and_writes_the_plans(results, taskset, state, fake_systemd, monkeypatch):
    monkeypatch.setattr(cb, "box_models", lambda box: ["Ornith-1.0-35B", "orcarouter/Qwen4-35B-A3B-Uncensored", "Tiny-4B"])
    monkeypatch.setattr(cb.clearance, "PUBLISHED", results)
    monkeypatch.setattr(cb, "cost", lambda models, tasks, **kw: {"tasks": 4, "seconds_per_cell": 200.0, "load_seconds_per_model": None})
    out = cb.queue(["Ornith-1.0-35B", "orcarouter/Qwen4-35B-A3B-Uncensored"], "2026-11-23T02:00:00", 4, taskset=taskset, now=NOW, base=state)
    argv = fake_systemd.read_text().split("\n")[:-1]
    assert argv[0] == "--user" and f"--unit=tiiny-clearance-{out['stamp']}" in argv
    assert out["unit"].startswith("tiiny-") and out["timer"] == out["unit"] + ".timer"
    assert "--on-calendar=2026-11-23 02:00:00" in argv
    assert argv[-3:] == [str(Path(cb.__file__).resolve()), "run", out["dir"]]  # a plain argv: no sh -c
    assert not any(a in ("sh", "-c", "bash") for a in argv)
    directory = Path(out["dir"])
    assert directory == state / f"clearance-{out['stamp']}"
    meta = json.loads((directory / "meta.json").read_text())
    assert meta["models"] == {"Ornith-1.0-35B": "ornith-1.0-35b", "orcarouter/Qwen4-35B-A3B-Uncensored": "tiiny"}  # tiiny reused
    new = (directory / "ornith-1.0-35b.toml").read_text()
    assert 'agent = "ornith-1.0-35b"' in new and "context = true" in new and "max_tasks = 4" in new
    assert "repeats = 1" in new and f'taskset = "{taskset}"' in new
    assert 'model = "hai/box/tiiny/Ornith-1.0-35B"' in (directory / "tiers.toml").read_text()
    assert SECRET not in "".join(p.read_text() for p in directory.iterdir() if p.is_file())


def test_queue_refuses_a_model_the_box_does_not_list_and_a_bad_id(taskset, state, fake_systemd, monkeypatch):
    monkeypatch.setattr(cb, "box_models", lambda box: ["Known-30B"])
    for models in (["Nope-30B"], ["x; rm -rf /"], ["Known-30B", "Known-30B"]):
        with pytest.raises(cb.BenchError):
            cb.queue(models, "2026-11-23T02:00:00", taskset=taskset, now=NOW, base=state)
    assert not fake_systemd.exists() and not state.exists()


def test_list_names_each_runs_state(state, monkeypatch):
    for stamp, status in (("20261122-100000", {"state": "finished"}), ("20261122-110000", None), ("20261122-120000", None)):
        d = state / f"clearance-{stamp}"
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"stamp": stamp, "unit": cb.UNIT_PREFIX + stamp, "models": {"m": "m"}}))
        if status:
            (d / "status.json").write_text(json.dumps(status))
    live = [{"unit": cb.UNIT_PREFIX + "20261122-110000.timer", "active": "active"}]
    monkeypatch.setattr(cb, "units", lambda: live)
    states = {r["stamp"]: r["state"] for r in cb.list_runs(state)["runs"]}
    assert states == {"20261122-100000": "finished", "20261122-110000": "queued", "20261122-120000": "gone"}


class Fakes:
    """The box, hai-context and the plan subprocess, recording what `run` did."""

    def __init__(self, monkeypatch, snapshots, plan_code=0):
        self.calls, self.snapshots, self.declared, self.tokens = [], list(snapshots), [], []
        self.plan_code = plan_code
        monkeypatch.setattr(cb, "context_call", self.context)
        monkeypatch.setattr(cb, "open_box", lambda name: "box")
        monkeypatch.setattr(cb.tiiny_bench, "running", lambda box: list(RUNNING))
        monkeypatch.setattr(cb.tiiny_bench, "load", self.load)
        monkeypatch.setattr(cb.tiiny_bench, "stop", lambda box, model: self.calls.append(("stop", model)))
        monkeypatch.setattr(cb.tiiny_bench, "put_back", lambda box, found, name: self.calls.append(("put_back", [r["model_id"] for r in found])) or {"relaunched": []})
        monkeypatch.setattr(cb.subprocess, "run", self.plan)

    def context(self, method, path, body=None):
        if path == "/v1/guests/queue":
            return {"boxes": {"tiiny": self.snapshots.pop(0) if len(self.snapshots) > 1 else self.snapshots[0]}}
        self.declared.append(body)
        return {}

    def load(self, box, name, model):
        self.calls.append(("load", model))
        return {"loaded": True, "seconds_to_answer": 42.0}

    def plan(self, argv, **kw):
        plan = Path(argv[2])
        self.calls.append(("plan", plan.stem))
        self.tokens.append(kw["env"].get("PRONIS_TOKEN"))
        with (plan.parent / "results.jsonl").open("a") as out:
            out.write(json.dumps({"plan": f"{plan.parent.name}-{plan.stem}", "variant": cb.VARIANT}) + "\n")
        return type("Done", (), {"returncode": self.plan_code})()


@pytest.fixture
def prepared(tmp_path, monkeypatch) -> Path:
    directory = tmp_path / "state" / "clearance-20261122-130000"
    directory.mkdir(parents=True)
    monkeypatch.setenv("PRONIS_TOKENS_DIR", str(tmp_path / "tokens"))
    (tmp_path / "tokens").mkdir(exist_ok=True)
    (tmp_path / "tokens" / "gateway").write_text(GATEWAY + "\n")
    cost = {"seconds_per_cell": 100.0, "load_seconds_per_model": None, "repeats": 3}
    (directory / "meta.json").write_text(json.dumps({
        "stamp": "20261122-130000", "box": "tiiny", "tasks": 2, "cost": cost,
        "models": {"A-30B": "a-30b", "B-30B": "b-30b"}}))
    return directory


def test_run_waits_while_busy_then_declares_benches_and_puts_back(prepared, monkeypatch):
    fakes = Fakes(monkeypatch, [{**IDLE, "owner_requests": 1}, IDLE])
    sleeps = []
    assert cb.run(prepared, sleep=sleeps.append) == 0
    assert len(sleeps) == 3  # one busy poll, then two quiet ones before the third passes
    assert [c for c in fakes.calls if c[0] != "stop"] == [
        ("load", "A-30B"), ("plan", "a-30b"), ("load", "B-30B"), ("plan", "b-30b"), ("put_back", ["Chat-Main-4B"])]
    assert [d["until"] is None for d in fakes.declared] == [False, False, True]
    assert all(d["box"] == "tiiny" and d["label"] == "clearance bench" for d in fakes.declared)
    # what it still benches, and what it puts back: any other model of the box may be removed meanwhile
    assert [d.get("models") for d in fakes.declared] == [
        ["A-30B", "B-30B", "Chat-Main-4B"], ["B-30B", "Chat-Main-4B"], None]
    # two models left x 2 tasks x 3 repeats x 100 s: the declared end counts the repeats
    assert fakes.declared[0]["until"] - time.time() == pytest.approx(1200, abs=60)
    status = json.loads((prepared / "status.json").read_text())
    assert status["state"] == "finished" and status["skipped"] is None
    assert {m: (e["state"], e["rows"], e["load_seconds"]) for m, e in status["models"].items()} == {
        "A-30B": ("done", 1, 42.0), "B-30B": ("done", 1, 42.0)}
    assert status["put_back"] == {"relaunched": []}


def test_run_clears_the_declaration_and_puts_back_even_when_plan_fails(prepared, monkeypatch):
    fakes = Fakes(monkeypatch, [IDLE], plan_code=1)
    assert cb.run(prepared, sleep=lambda s: None) == 0
    assert fakes.declared[-1]["until"] is None
    assert fakes.calls[-1] == ("put_back", ["Chat-Main-4B"])
    status = json.loads((prepared / "status.json").read_text())
    assert [e["state"] for e in status["models"].values()] == ["failed", "failed"]
    assert status["models"]["A-30B"]["error"] == "plan.py exited 1"


def test_run_hands_plan_py_the_gateway_token_read_from_its_file(prepared, monkeypatch):
    # a timer's unit has no PRONIS_TOKEN in its environment; plan.py refuses omp cells without it
    fakes = Fakes(monkeypatch, [IDLE])
    assert cb.run(prepared, sleep=lambda s: None) == 0
    assert fakes.tokens == [GATEWAY, GATEWAY]


def test_run_without_a_gateway_token_loads_no_model(prepared, monkeypatch, tmp_path):
    (tmp_path / "tokens" / "gateway").unlink()
    fakes = Fakes(monkeypatch, [IDLE])
    assert cb.run(prepared, sleep=lambda s: None) == 0
    assert not [c for c in fakes.calls if c[0] in ("load", "plan")]
    status = json.loads((prepared / "status.json").read_text())
    assert {e["error"] for e in status["models"].values()} == {"clearance_bench: cannot read the gateway token: No such file or directory"}


def test_run_puts_back_when_stopped_mid_run(prepared, monkeypatch):
    fakes = Fakes(monkeypatch, [IDLE])

    def killed(argv, **kw):
        raise KeyboardInterrupt  # not an Exception: only `finally` sees it, as with SIGTERM's SystemExit

    monkeypatch.setattr(cb.subprocess, "run", killed)
    with pytest.raises(KeyboardInterrupt):
        cb.run(prepared, sleep=lambda s: None)
    assert fakes.declared[-1]["until"] is None and fakes.calls[-1][0] == "put_back"
    assert json.loads((prepared / "status.json").read_text())["state"] == "interrupted"


def test_run_gives_up_on_a_box_that_stays_busy_and_touches_nothing(prepared, monkeypatch):
    fakes = Fakes(monkeypatch, [{**IDLE, "waiting": ["someone"]}])
    monkeypatch.setattr(cb, "MAX_WAIT_S", 0)
    assert cb.run(prepared, sleep=lambda s: None) == 3
    assert fakes.calls == [] and fakes.declared == []
    status = json.loads((prepared / "status.json").read_text())
    assert status["skipped"] == "box busy" and status["state"] == "skipped"
    assert {e["state"] for e in status["models"].values()} == {"skipped"}


def test_a_declared_job_on_the_box_counts_as_busy():
    assert cb.box_idle(IDLE)
    assert not cb.box_idle({**IDLE, "busy_until": 1.0})
    assert not cb.box_idle({**IDLE, "background": True})


def test_the_token_is_sent_and_never_written_or_echoed(prepared, state, monkeypatch, capsys):
    sent = []

    def urlopen(request, timeout):
        sent.append(request.get_header("Authorization"))
        raise urllib.error.URLError(f"refused for {SECRET}")  # a reason that carries the token

    monkeypatch.setattr(cb.urllib.request, "urlopen", urlopen)
    with pytest.raises(ConnectionError) as err:
        cb.context_call("GET", "/v1/guests/queue")
    assert sent == [f"Bearer {SECRET}"]
    assert SECRET not in str(err.value)
    monkeypatch.setattr(cb, "MAX_WAIT_S", 0)
    assert cb.run(prepared, sleep=lambda s: None) == 3
    out = capsys.readouterr()
    files = "".join(p.read_text() for p in prepared.iterdir() if p.is_file())
    assert SECRET not in out.out + out.err + files


def test_a_catalogue_override_adds_a_tier_without_editing_the_tracked_one(tmp_path, monkeypatch):
    sys.path.insert(0, str(cb.ROOT / "background"))
    import coder

    extra = (cb.ROOT / "background/tiers.toml").read_text() + (
        '\n[tiers."x-30b"]\nrunner = "omp"\nmodel = "hai/box/tiiny/X-30B"\nedit = "replace"\n'
        "max_time_s = 1800\nwindow = 32768\nbench_only = true\n")
    path = tmp_path / "tiers.toml"
    path.write_text(extra)
    monkeypatch.delenv("PRONIS_TIERS_FILE", raising=False)
    assert "x-30b" not in coder.load_catalogue().tiers
    monkeypatch.setenv("PRONIS_TIERS_FILE", str(path))
    assert coder.load_catalogue().tier("x-30b").model == "hai/box/tiiny/X-30B"
