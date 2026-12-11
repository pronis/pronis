"""The planner's `after` field and `orchestrate` running independent tasks together.

Same seams as test_coder.py: a fake `claude` runner, a real throwaway git repo. The
overlap tests hold the fake agents on a `threading.Barrier` that only opens when the
tasks really run at the same time, so a sequential run fails them by timeout."""

from __future__ import annotations

import dataclasses
import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402
from test_coder import catalogue, fake_claude, repo  # noqa: E402

WAIT_S = 10


def task(token: str, tier: str = "haiku", **extra) -> dict:
    return {"title": token, "tier": tier, "instruction": f"make {token}", **extra}


def plan_of(*tasks: dict) -> str:
    return json.dumps({"tasks": list(tasks)})


def after_of(*tasks: dict) -> list[list[int]]:
    return [t.after for t in coder.parse_plan(plan_of(*tasks), catalogue())]


# --- parse_plan ----------------------------------------------------------------


def test_no_after_anywhere_is_a_chain() -> None:
    assert after_of(task("a"), task("b"), task("c")) == [[], [1], [2]]


def test_after_is_read_and_a_missing_key_waits_for_the_previous_task() -> None:
    got = after_of(task("a"), task("b", after=[]), task("c", after=[2, 1]), task("d"))
    assert got == [[], [], [1, 2], [3]]


@pytest.mark.parametrize("bad", [
    [4],  # past the plan
    [0],  # task numbers start at 1
    [2],  # a task waiting for itself (it is task 2 below)
    ["1"],  # not a number
    [True],  # a bool is not a task number
    [1, 1],  # a repeat
    "1",  # not a list
])
def test_an_invalid_after_makes_the_whole_plan_a_chain(bad) -> None:
    got = after_of(task("a", after=[]), task("b", after=bad), task("c", after=[]))
    assert got == [[], [1], [2]]


def test_a_cycle_makes_the_plan_a_chain() -> None:
    # 1 waits for 2 and 2 (no key) waits for 1.
    assert after_of(task("a", after=[2]), task("b"), task("c", after=[])) == [[], [1], [2]]


# --- orchestrate ---------------------------------------------------------------


class Fleet:
    """Fake agents that record where and when they ran. `act` is the executor's work."""

    def __init__(self, work, together: tuple[str, ...] = ()) -> None:
        self.work, self.cwds, self.inflight, self.peak = work, {}, 0, 0
        self.lock = threading.Lock()
        self.together = together
        self.barrier = threading.Barrier(len(together), timeout=WAIT_S) if together else None
        self.calls: dict[str, int] = {}

    def __call__(self, model: str, prompt: str, cwd: Path) -> str:
        if "the clean-up" in prompt:
            return "nothing to tidy"
        token = next(t for t in ["ZZA", "ZZB", "ZZC", "ZZD"] if f"make {t}" in prompt)
        with self.lock:
            self.calls[token] = self.calls.get(token, 0) + 1
            first = self.calls[token] == 1
            self.cwds.setdefault(token, []).append(cwd)
            self.inflight += 1
            self.peak = max(self.peak, self.inflight)
        try:
            if token in self.together and first:
                self.barrier.wait()  # opens only when the other task is running too
            self.work(token, cwd)
        finally:
            with self.lock:
                self.inflight -= 1
        return f"done {token.lower()}"


def run(tmp_path: Path, plan: str, fleet: Fleet, cat: coder.Catalogue, judge=None):
    root = repo(tmp_path)
    kwargs = {"judge": judge} if judge else {}
    runner = fake_claude(json.loads(plan), act=fleet, **kwargs)
    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=cat, runner=runner)
    return root, result


def write_file(token: str, cwd: Path) -> None:
    (cwd / f"{token}.txt").write_text(token)


def test_independent_tasks_run_together_and_a_dependent_one_waits_for_both(tmp_path: Path) -> None:
    seen = {}

    def work(token, cwd):
        if token == "ZZC":
            seen["files"] = sorted(p.name for p in cwd.glob("*.txt"))
        write_file(token, cwd)

    fleet = Fleet(work, together=("ZZA", "ZZB"))
    plan = plan_of(task("ZZA", "haiku", after=[]), task("ZZB", "sonnet", after=[]),
                   task("ZZC", "haiku", after=[1, 2]))
    root, result = run(tmp_path, plan, fleet, catalogue())
    assert result.ok, result.as_dict()
    assert fleet.peak == 2
    # Each of the pair ran in a worktree of its own; the dependent one on the run branch.
    a, b, c = (fleet.cwds[t][0] for t in ("ZZA", "ZZB", "ZZC"))
    assert a != b and root not in (a, b) and c == root
    assert seen["files"] == ["ZZA.txt", "ZZB.txt"]
    # Landed in plan order, commit messages as ever, no worktree left behind.
    assert coder.git(root, "log", "--format=%s").splitlines()[:3] == [
        "task 3: ZZC [haiku]", "task 2: ZZB [sonnet]", "task 1: ZZA [haiku]"]
    assert [t.commit for t in result.tasks] == [
        coder.git(root, "rev-parse", f"HEAD~{n}").strip() for n in (2, 1, 0)]
    assert not (tmp_path / "s" / "tasks" / "1").exists()
    assert coder.git(root, "worktree", "list").count("\n") == 1
    assert coder.git(root, "status", "--porcelain") == ""


def test_tasks_that_start_together_get_their_tests_in_one_writing(tmp_path: Path) -> None:
    root = repo(tmp_path)
    plan = plan_of(task("ZZA", "haiku", after=[]), task("ZZB", "sonnet", after=[]), task("ZZC", "haiku", after=[1, 2]))
    names = ["ZZA.txt", "ZZB.txt", "ZZC.txt"]
    asked: list[list[str]] = []
    fleet = Fleet(write_file, together=("ZZA", "ZZB"))

    def act(model, prompt, cwd):
        if not prompt.startswith("You write the tests"):
            return fleet(model, prompt, cwd)
        asked.append([t for t in ("ZZA", "ZZB", "ZZC") if f"make {t}" in prompt])
        assert cwd == root, "the writer worked in one task's own worktree"
        known = names[:2] if len(asked) == 1 else names
        (cwd / coder.WRITTEN_TESTS).mkdir(parents=True, exist_ok=True)
        (cwd / coder.WRITTEN_RUN).write_text("".join(
            f'case " $* " in *" {n} "*) test -f {name} || {{ echo "task {n}: no {name}"; exit 1; }};; esac\n'
            for n, name in enumerate(known, 1)))
        return "wrote the tests"

    result = coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", runner=fake_claude(json.loads(plan), act=act),
                               catalogue=dataclasses.replace(catalogue(), test_writer="opus"))
    assert result.ok and fleet.peak == 2, result.as_dict()
    assert asked == [["ZZA", "ZZB"], ["ZZC"]]
    assert result.written["tasks"] == [1, 2, 3] and all(w["red"] for w in result.written["writes"])


def test_concurrency_one_runs_independent_tasks_one_at_a_time(tmp_path: Path) -> None:
    fleet = Fleet(write_file)
    plan = plan_of(task("ZZA", "haiku", after=[]), task("ZZB", "sonnet", after=[]))
    root, result = run(tmp_path, plan, fleet, dataclasses.replace(catalogue(), concurrency=1))
    assert result.ok and fleet.peak == 1
    assert set(fleet.cwds["ZZA"] + fleet.cwds["ZZB"]) == {root}


def test_two_tasks_on_one_model_never_run_together(tmp_path: Path) -> None:
    def slow(token, cwd):  # long enough that a wrongly concurrent pair would overlap
        time.sleep(0.3)
        write_file(token, cwd)

    fleet = Fleet(slow)
    plan = plan_of(task("ZZA", "haiku", after=[]), task("ZZB", "haiku", after=[]))
    _, result = run(tmp_path, plan, fleet, catalogue())
    assert result.ok and fleet.peak == 1


def test_a_cherry_pick_conflict_reruns_the_later_task_once_on_the_merged_tree(tmp_path: Path) -> None:
    def work(token, cwd):
        shared = cwd / "shared.txt"
        shared.write_text((shared.read_text() if shared.exists() else "") + token)

    fleet = Fleet(work, together=("ZZA", "ZZB"))
    plan = plan_of(task("ZZA", "haiku", after=[]), task("ZZB", "sonnet", after=[]))
    root, result = run(tmp_path, plan, fleet, catalogue())
    assert result.ok, result.as_dict()
    assert fleet.calls == {"ZZA": 1, "ZZB": 2}
    # The second run was in the run branch, on top of the first task's file.
    assert fleet.cwds["ZZB"][1] == root
    assert (root / "shared.txt").read_text() == "ZZAZZB"
    assert coder.git(root, "log", "--format=%s").splitlines()[:2] == ["task 2: ZZB [sonnet]", "task 1: ZZA [haiku]"]
    assert coder.git(root, "status", "--porcelain") == ""
    assert not (root / ".git" / "CHERRY_PICK_HEAD").exists()


def test_a_failed_task_skips_its_dependents_and_the_rest_still_lands(tmp_path: Path) -> None:
    fleet = Fleet(write_file, together=("ZZA", "ZZC"))
    plan = plan_of(task("ZZA", "opus", after=[]), task("ZZB", "opus", after=[1]),
                   task("ZZC", "haiku", after=[]))

    def judge(prompt, cwd):
        return "VERDICT: fail\nWHY: no." if "make ZZA" in prompt else "VERDICT: pass\nWHY: ok."

    root, result = run(tmp_path, plan, fleet, catalogue(), judge=judge)
    assert [t.status for t in result.tasks] == ["failed", "skipped", "done"]
    assert "task 1 (ZZA)" in result.reason
    assert "ZZB" not in fleet.calls
    assert (root / "ZZC.txt").exists() and not (root / "ZZA.txt").exists()


def test_concurrency_comes_from_the_lane_table_and_must_be_positive(tmp_path: Path) -> None:
    assert coder.load_catalogue().concurrency == 2
    text = coder.TIERS.read_text()
    assert "concurrency = 2" in text
    bad = tmp_path / "tiers.toml"
    bad.write_text(text.replace("concurrency = 2", "concurrency = 0"))
    with pytest.raises(coder.CoderError, match="concurrency"):
        coder.load_catalogue(bad)
