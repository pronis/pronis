"""What a lane's agent waited for the model box, read off hai-context's own record of calls."""

import json
import sqlite3
from datetime import UTC, datetime

import pytest

import box_wait

BOX = "http://192.0.2.7/v1/chat/completions#Q/m"
T0 = 1_797_000_000.0


def at(offset: float | None) -> str | None:
    return None if offset is None else datetime.fromtimestamp(T0 + offset, UTC).isoformat()


@pytest.fixture
def box(tmp_path, monkeypatch):
    """Files a live box has: its boxes, its sharing rules and hai-context's calls."""
    (tmp_path / "boxes.json").write_text(json.dumps({"boxes": {"tiiny": {"url": "http://192.0.2.7"}}}))
    (tmp_path / "sharing.json").write_text(json.dumps({"background_wait": "absolute"}))
    monkeypatch.setenv("PRONIS_BOXES_FILE", str(tmp_path / "boxes.json"))
    monkeypatch.setenv("PRONIS_SHARING_FILE", str(tmp_path / "sharing.json"))
    monkeypatch.setenv("PRONIS_CONTEXT_DB", str(tmp_path / "t.sqlite3"))
    db = sqlite3.connect(tmp_path / "t.sqlite3")
    db.execute("create table exchanges (id integer primary key, started_at text, finished_at text, upstream text, principal text)")

    def calls(*rows):
        db.executemany("insert into exchanges (started_at, finished_at, upstream, principal) values (?,?,?,?)",
                       [(at(a), at(b), up, who) for a, b, up, who in rows])
        db.commit()

    calls.home = tmp_path
    return calls


def waited(since=0, until=1000, model="hai/box/tiiny/Q/m"):
    return box_wait.box_wait_s(model, T0 + since, T0 + until)


def test_a_scan_of_many_calls_counts_once_with_the_hold_after_it(box):
    # 100-150 and 200-260 are one job to the gate, which holds 120 s after each call.
    box((100, 150, BOX, "redteam"), (200, 260, BOX, "redteam"))
    assert waited() == 280.0  # 100 to 260 + 120


def test_only_the_part_inside_the_attempt_counts(box):
    box((-500, 60, BOX, "surface"), (950, 5000, BOX, "surface"))
    assert waited() == 180.0 + 50.0


def test_the_lanes_own_calls_and_other_background_jobs_are_not_waiting(box):
    box((100, 500, BOX, "omp"), (100, 500, BOX, "evals"), (100, 500, BOX, "scheduler"))
    assert waited() == 0.0


def test_another_boxs_calls_and_the_cloud_do_not_count(box):
    box((100, 200, "http://192.0.2.70/v1/chat/completions#Q/m", "surface"), (100, 200, "https://openrouter.ai/x", "surface"))
    assert waited() == 0.0


def test_a_call_a_restart_left_open_counts_its_start_only(box):
    box((100, None, BOX, "surface"))
    assert waited() == 120.0


def test_without_the_absolute_rule_there_is_no_hold(box):
    (box.home / "sharing.json").write_text("{}")
    box((100, 150, BOX, "redteam"), (200, 260, BOX, "redteam"))
    assert waited() == 110.0


def test_a_model_that_is_on_no_box_never_waits(box):
    box((100, 200, BOX, "surface"))
    assert waited(model="hai/deepseek/deepseek-v4.1-flash") == 0.0
    assert waited(model="hai/box/gone/Q/m") == 0.0


def test_a_record_that_cannot_be_read_gives_nothing_back_and_says_so(box, capsys):
    (box.home / "t.sqlite3").write_bytes(b"not a database, long enough to be refused as one" * 20)
    assert waited() == 0.0
    assert "box wait" in capsys.readouterr().err
