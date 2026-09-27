"""The fold: when a skill is trusted, and what it writes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402
import track_record as tr  # noqa: E402

RULES = coder.SkillRules()


def row(skill="s", ok=True, *, source="published", control=False, klass="ui", model="m", runner="omp",
        at="2026-09-27T10:00:00+00:00", reason="") -> dict:
    return {"at": at, "host": "box", "skill": skill, "skill_source": source, "control": control,
            "class": klass, "model": model, "runner": runner, "check": "pass" if ok else "fail",
            "verdict": "keep" if ok else "reject", "reason": reason}


def at(n: int) -> str:
    return f"2026-09-27T10:{n:02d}:00+00:00"


def state(records, skill="s") -> str:
    [ctx] = records[skill].contexts
    return ctx.state


def test_one_pass_trusts_a_published_or_curated_skill_but_not_a_drafted_one() -> None:
    assert state(tr.fold([row(source="published")], RULES, set())) == "trusted"
    assert state(tr.fold([row(source="curated")], RULES, set())) == "trusted"
    assert state(tr.fold([row(source="drafted")], RULES, set())) == "trial"


def test_a_drafted_skill_is_ready_after_three_passes_and_trusted_once_approved() -> None:
    rows = [row(source="drafted", at=at(n)) for n in range(3)]
    assert state(tr.fold(rows[:2], RULES, {"s"})) == "trial"
    assert state(tr.fold(rows, RULES, {"s"})) == "ready"
    assert state(tr.fold(rows, RULES, set())) == "trusted"


def test_a_failed_last_run_drops_a_skill_back_to_trial() -> None:
    rows = [row(at=at(0)), row(ok=False, at=at(1), reason="broke the layout")]
    records = tr.fold(rows, RULES, set())
    assert state(records) == "trial"
    assert "broke the layout" in records["s"].contexts[0].line("s")


def test_each_context_keeps_its_own_record_unless_the_rules_pool_it() -> None:
    rows = [row(model="qwen"), row(model="deepseek", ok=False, at=at(1))]
    split = tr.fold(rows, RULES, set())
    assert sorted(c.state for c in split["s"].contexts) == ["trial", "trusted"]
    pooled = tr.fold(rows, coder.SkillRules(context=("class",)), set())
    assert [c.runs for c in pooled["s"].contexts] == [2]


def test_a_control_is_never_a_run_and_a_skill_that_does_not_beat_it_is_named() -> None:
    rows = [row(at=at(0)), row(control=True, at=at(1))]
    [ctx] = tr.fold(rows, RULES, set())["s"].contexts
    assert (ctx.runs, ctx.controls, ctx.control_passes) == (1, 1, 1)
    assert ctx.adds_nothing and "adds nothing" in ctx.line("s")
    [beaten] = tr.fold([row(at=at(0)), row(control=True, ok=False, at=at(1))], RULES, set())["s"].contexts
    assert not beaten.adds_nothing


def test_a_staged_skill_nobody_ran_is_still_listed() -> None:
    records = tr.fold([], RULES, {"new-draft"})
    assert records["new-draft"].staged and records["new-draft"].state == "trial"


def test_torn_and_foreign_ledger_lines_are_skipped(tmp_path: Path) -> None:
    (tmp_path / "a.jsonl").write_text(json.dumps(row(at=at(1))) + "\n{torn\n" + json.dumps({"x": 1}) + "\n")
    (tmp_path / "b.jsonl").write_text(json.dumps(row(at=at(0))) + "\n")
    rows = tr.load_rows(tmp_path)
    # Every box's file is read, and the rows come back in time order.
    assert [r["at"] for r in rows] == [at(0), at(1)]


def test_two_folds_of_the_same_rows_write_the_same_page_once(tmp_path: Path) -> None:
    rows = [row(at=at(0))]
    first = tr.write_pages(tr.fold(rows, RULES, set()), tmp_path)
    assert len(first) == 1
    text = first[0].read_text()
    assert 'generated_by: "track_record"' in text and 'written_at: "2026-09-27T10:00:00+00:00"' in text
    # Another box folding the same ledger writes nothing: the file is already the one it would write.
    assert tr.write_pages(tr.fold(rows, RULES, set()), tmp_path) == []
    # A new row replaces the page under a new id; the old one goes.
    second = tr.write_pages(tr.fold(rows + [row(at=at(1))], RULES, set()), tmp_path)
    assert [p.name for p in (tmp_path / tr.CATEGORY).iterdir()] == [second[0].name]


def test_a_page_the_fold_did_not_write_is_never_deleted(tmp_path: Path) -> None:
    mine = tmp_path / "track-record-by-hand.md"
    mine.write_text("---\ntitle: \"mine\"\n---\n\nnotes\n")
    tr.write_pages(tr.fold([row()], RULES, set()), tmp_path)
    assert mine.exists()


def test_a_page_says_what_its_standing_means_and_how_to_approve_a_ready_skill(tmp_path: Path) -> None:
    [path] = tr.write_pages(tr.fold([row(source="drafted", at=at(n)) for n in range(3)], RULES, {"s"}), tmp_path)
    text = path.read_text()
    assert path.parent == tmp_path / "coding-lane" / "skill-trials"
    assert 'category: "coding-lane/skill-trials"' in text
    assert "ready: it passed the 3 run(s)" in text
    assert "move `~/.agents/skills/staged/s` to `~/.agents/skills/s`" in text
    assert "| Class | Model | Runner | Runs | Kept |" in text and "| ui | m | omp | 3 | 3 |" in text


def test_a_page_filed_before_the_category_is_replaced_not_left_beside_it(tmp_path: Path) -> None:
    flat = tmp_path / "track-record-s-00000000.md"
    flat.write_text('---\ngenerated_by: "track_record"\n---\n\nold\n')
    [path] = tr.write_pages(tr.fold([row()], RULES, set()), tmp_path)
    assert not flat.exists() and path.exists()


def test_the_summary_carries_what_the_skills_tab_shows(tmp_path: Path) -> None:
    path = tmp_path / "skills.json"
    tr.write_summary(tr.fold([row(source="drafted")] * 3, RULES, {"s"}), path)
    [entry] = json.loads(path.read_text())
    assert entry["skill"] == "s" and entry["state"] == "ready" and entry["staged"]
    assert entry["lines"] and entry["source"] == "drafted"


def test_main_folds_the_ledger_into_the_pages_and_the_summary(capsys) -> None:
    # conftest points every one of these at a temp path.
    coder.USAGE.mkdir(parents=True)
    (coder.USAGE / "box.jsonl").write_text(json.dumps(row()) + "\n")
    assert tr.main() == 0
    assert [p.name.startswith("skill-trial-s-") for p in coder.PAGES.rglob("*.md")] == [True]
    assert json.loads(coder.SKILLS_SUMMARY.read_text())[0]["state"] == "trusted"
