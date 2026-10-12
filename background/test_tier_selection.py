"""Model selection in the coding lane (D.83): the record fold, the planner's view of it,
choose_tier's three rules, the owner's pin, and the proposal a kept branch becomes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "machine"))

import coder  # noqa: E402
import tier_selection as ts  # noqa: E402
from test_coder import catalogue as base_catalogue, fake_claude, repo  # noqa: E402

ORDER = ("haiku", "sonnet", "opus")
SEL = ts.Selection(order=ORDER, floor={"interface": "sonnet"}, min_runs=2, min_pass=0.5, prefer_pass=0.8)


def row(tier: str, ok: bool, klass: str = "py", cost: float = 0.1, **extra) -> dict:
    return {"at": "2026-10-01T00:00:00", "class": klass, "tier": tier, "check": "pass" if ok else "fail",
            "verdict": "keep" if ok else "reject", "cost_usd": cost, **extra}


def task(tier: str = "haiku", kind: str = "build", klass: str = "py") -> coder.TaskRecord:
    return coder.TaskRecord("t", tier, "edit a.py", klass=klass, kind=kind)


def records(*rows: dict) -> dict:
    return ts.fold_tiers(list(rows))


def test_the_fold_counts_runs_passes_and_mean_cost_per_class_and_tier() -> None:
    rows = [row("haiku", True, cost=0.2), row("haiku", False, cost=0.4), row("haiku", True, control=True),
            row("sonnet", True, klass="ui")]
    assert rows
    got = ts.fold_tiers(rows)
    assert got[("py", "haiku")]["runs"] == 3 and got[("py", "haiku")]["passes"] == 2
    assert got[("py", "haiku")]["mean_cost_usd"] == pytest.approx((0.2 + 0.4 + 0.1) / 3)
    assert got[("ui", "sonnet")]["runs"] == 1


def test_the_fold_reads_the_ledger_directory(tmp_path: Path) -> None:
    (tmp_path / "box.jsonl").write_text("\n".join(json.dumps(r) for r in [row("haiku", True)] * 2) + "\n")
    assert ts.load_records(tmp_path)[("py", "haiku")]["runs"] == 2


def test_the_planner_sees_each_tiers_record_per_class() -> None:
    lines = ts.record_lines("haiku", records(row("haiku", True, cost=0.2), row("haiku", False, cost=0.2)))
    assert lines == ["py: 2 runs, 1 kept, $0.20 mean"]
    assert ts.record_lines("opus", records(row("haiku", True))) == []


def test_a_tier_under_the_kinds_floor_is_raised_to_it() -> None:
    tier, why = ts.choose_tier(task("haiku", "interface"), base_catalogue(), {}, SEL)
    assert tier == "sonnet" and "floor" in why
    assert ts.choose_tier(task("haiku", "build"), base_catalogue(), {}, SEL)[0] == "haiku"
    assert ts.choose_tier(task("opus", "interface"), base_catalogue(), {}, SEL)[0] == "opus"


def test_a_tier_that_keeps_failing_the_class_is_skipped_upward() -> None:
    bad = records(row("haiku", False), row("haiku", False), row("haiku", True))
    tier, why = ts.choose_tier(task("haiku"), base_catalogue(), bad, SEL)
    assert tier == "sonnet" and "haiku" in why
    # Skipping repeats, and a record shorter than min_runs proves nothing.
    both = records(*[row(t, False) for t in ("haiku", "sonnet") for _ in range(2)])
    assert ts.choose_tier(task("haiku"), base_catalogue(), both, SEL)[0] == "opus"
    assert ts.choose_tier(task("haiku"), base_catalogue(), records(row("haiku", False)), SEL)[0] == "haiku"
    # Another class's record does not count.
    assert ts.choose_tier(task("haiku", klass="ui"), base_catalogue(), bad, SEL)[0] == "haiku"


def test_a_cheaper_proven_tier_is_taken_instead() -> None:
    proven = records(*[row("haiku", True) for _ in range(4)], row("sonnet", True), row("sonnet", True))
    tier, why = ts.choose_tier(task("opus"), base_catalogue(), proven, SEL)
    assert tier == "haiku" and "cheaper" in why
    # Not below the floor, and not on a pass rate under prefer_pass.
    assert ts.choose_tier(task("opus", "interface"), base_catalogue(), proven, SEL)[0] == "sonnet"
    middling = records(row("haiku", True), row("haiku", True), row("haiku", False))
    assert ts.choose_tier(task("opus"), base_catalogue(), middling, SEL)[0] == "opus"


def test_a_blocked_tier_is_never_chosen() -> None:
    cat = base_catalogue()
    cat.tiers["sonnet"] = coder.Tier("sonnet", "claude", "sonnet", "x", blocked="no quota")
    assert ts.choose_tier(task("haiku", "interface"), cat, {}, SEL)[0] == "opus"


def test_selection_is_loaded_from_the_shipped_catalogue() -> None:
    sel = coder.load_catalogue().selection
    assert sel.order and sel.floor == {"interface": "sonnet"} and (sel.min_runs, sel.min_pass, sel.prefer_pass) == (2, 0.5, 0.8)


def test_the_ladder_climb_skips_a_rung_that_fails_the_class() -> None:
    bad = records(row("sonnet", False), row("sonnet", False))
    assert ts.attempts_after_skips(["haiku", "haiku", "sonnet", "opus"], "haiku", "py", bad, SEL) == [
        "haiku", "haiku", "opus"]


def orchestrated(tmp_path: Path, tier: str, kind: str, cat: coder.Catalogue, rows=()):
    (coder.USAGE).mkdir(parents=True, exist_ok=True)
    (coder.USAGE / "box.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "t", "tier": tier, "class": "py", "kind": kind, "instruction": "write a.txt"}]}

    def act(model, prompt, cwd):
        (cwd / ("tidy.txt" if "the clean-up" in prompt else "a.txt")).write_text(model)
        return "done"

    runner = fake_claude(plan, act=act)
    return coder.orchestrate("g", cwd=root, session_dir=tmp_path / "s", catalogue=cat, runner=runner), runner


def selecting(**kw) -> coder.Catalogue:
    import dataclasses
    return dataclasses.replace(base_catalogue(), selection=SEL, **kw)


def test_the_plan_is_corrected_and_the_reason_stored(tmp_path: Path) -> None:
    result, runner = orchestrated(tmp_path, "haiku", "interface", selecting())
    assert result.tasks[0].tier == "sonnet" and "floor" in result.tasks[0].tier_reason
    assert result.tasks[0].kind == "interface"
    assert json.loads((tmp_path / "s" / "plan.json").read_text())[0]["tier_reason"]
    planner = next(p for p in runner.prompts if "You are the planner" in p)
    assert '"kind": "build"' in planner and "`adopt`" in planner and "`interface`" in planner


def test_the_planners_prompt_carries_the_record(tmp_path: Path) -> None:
    _, runner = orchestrated(tmp_path, "haiku", "build", selecting(),
                             rows=[row("haiku", True, cost=0.2), row("haiku", False, cost=0.2)])
    planner = next(p for p in runner.prompts if "You are the planner" in p)
    assert "py: 2 runs, 1 kept, $0.20 mean" in planner


def test_the_owners_pin_bypasses_selection(tmp_path: Path) -> None:
    pinned = selecting().pin(coder="haiku")
    result, _ = orchestrated(tmp_path, "opus", "interface", pinned)
    assert result.tasks[0].tier == "haiku" and result.tasks[0].tier_reason == "pinned by the owner"


def test_an_unknown_kind_is_sent_back() -> None:
    with pytest.raises(coder.CoderError, match="kind"):
        coder.parse_plan('{"tasks": [{"title": "t", "tier": "haiku", "kind": "wish", "instruction": "x"}]}',
                         base_catalogue())


def goal_run(tmp_path: Path, act):
    root = repo(tmp_path)
    plan = {"tasks": [{"title": "one", "tier": "haiku", "instruction": "write a.txt"}]}
    return root, coder.run_goal("write a.txt\nmore", root, runs=tmp_path / "runs", catalogue=base_catalogue(),
                                runner=fake_claude(plan, act=act), check=[sys.executable, "-c", "pass"])


def test_a_changed_branch_becomes_a_pending_proposal(tmp_path: Path) -> None:
    import proposals
    root, out = goal_run(tmp_path, lambda m, p, cwd: (cwd / "a.txt").write_text(m) or "ok")
    assert out["branch"] and "proposal_error" not in out, out.get("proposal_error")
    prop = proposals.load(out["proposal"])
    assert prop["state"] == "pending" and prop["kind"] == "code" and prop["title"] == "write a.txt"
    assert prop["change"] == {"type": "branch", "repo": str(root), "branch": out["branch"],
                              "base": coder.git(root, "rev-parse", "--abbrev-ref", "HEAD").strip()}
    assert prop["evidence"] == {"result": str(Path(out["run_dir"]) / "result.json")}
    assert json.loads((Path(out["run_dir"]) / "result.json").read_text())["proposal"] == out["proposal"]
    assert str(prop["id"]).startswith("code-") and str(coder.REPO) not in str(proposals.proposals_dir())


def test_an_empty_run_files_no_proposal_and_a_failing_write_never_fails_the_run(tmp_path: Path, monkeypatch) -> None:
    _, out = goal_run(tmp_path, lambda m, p, cwd: "nothing")
    assert out["branch"] is None and "proposal" not in out
    import proposals
    monkeypatch.setattr(proposals, "add", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    (tmp_path / "again").mkdir()
    _, out = goal_run(tmp_path / "again", lambda m, p, cwd: (cwd / "a.txt").write_text(m) or "ok")
    assert out["ok"] and "disk full" in out["proposal_error"] and "proposal" not in out
