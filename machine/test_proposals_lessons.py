"""Lessons from talks in the proposals store: nothing is remembered before a yes."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import proposals  # noqa: E402

TEXT, QUOTE = "Photos go online only after a written yes.", "only after they said yes in writing"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_PROPOSALS_DIR", str(tmp_path / "proposals"))
    monkeypatch.setenv("PRONIS_FACTS_PATH", str(tmp_path / "oj" / "memory_facts.jsonl"))
    return tmp_path / "oj"


def facts(path: Path) -> list[tuple[str, str]]:
    return [(r["text"], r["trust"]) for r in map(json.loads, path.read_text().splitlines())] if path.exists() else []


def lesson(bot="", text=TEXT, quote=QUOTE):
    return proposals.add_lesson(bot, text, quote, "Ann", "talk 1")


@pytest.mark.parametrize(("bot", "where"), [("", "memory_facts.jsonl"), ("hyper", "bots/hyper/memory_facts.jsonl")])
def test_a_lesson_is_remembered_only_once_approved_and_only_where_it_was_taught(home, bot, where):
    record = lesson(bot)
    assert (record["state"], record["title"], record["diff"]) == ("pending", TEXT, "")
    assert QUOTE in record["why"] and "Ann" in record["why"]
    assert facts(home / where) == []
    proposals.approve(record["id"])
    assert facts(home / where) == [(TEXT, "trusted")]
    assert [str(p.relative_to(home)) for p in home.rglob("*.jsonl")] == [where]


def test_a_refused_lesson_is_not_remembered_and_never_comes_back(home):
    proposals.reject(lesson()["id"])
    assert facts(home / "memory_facts.jsonl") == []
    assert lesson() is None
    assert lesson(text="Photos go online only after a written yes!") is None
    assert lesson("hyper") is not None  # another assistant's own question


def test_a_yes_in_the_room_is_live_and_the_owner_can_still_take_it_out(home):
    record = proposals.confirm(lesson("hyper")["id"])
    store = home / "bots/hyper/memory_facts.jsonl"
    assert record["state"] == "applied" and facts(store) == [(TEXT, "trusted")]
    assert [r["id"] for r in proposals.listing()] == [record["id"]]
    proposals.cancel(record["id"])
    assert facts(store) == []
    with pytest.raises(ValueError):
        proposals.confirm(record["id"])


def test_only_a_lesson_is_confirmed_from_a_room(tmp_path):
    other = proposals.add("repo", "r", "w", "s", {"type": "files", "files": [
        {"path": str(tmp_path / "x"), "before": None, "after": "x"}]})
    with pytest.raises(ValueError, match="only a pending lesson"):
        proposals.confirm(other["id"])
    assert not (tmp_path / "x").exists()


def test_what_is_known_already_is_not_asked_again_and_too_many_waiting_stops_it(monkeypatch):
    proposals.approve(lesson()["id"])
    assert lesson() is None
    monkeypatch.setenv("PRONIS_LESSONS_WAITING", "1")
    assert lesson(text="Invoices wait for a signature.") is not None
    assert lesson(text="The team never meets on Wednesdays.") is None


@pytest.mark.parametrize("bot", ["../x", "a/b", "."])
def test_a_bot_name_cannot_leave_the_folder(bot):
    with pytest.raises(ValueError, match="bot name"):
        lesson(bot)


def test_the_command_takes_a_list_and_answers_what_was_new(monkeypatch, capsys):
    row = {"bot": "hyper", "text": TEXT, "quote": QUOTE, "who": "Ann", "source": "talk 1"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([row, row])))
    assert proposals.main(["lesson"]) == 0
    (new,) = json.loads(capsys.readouterr().out)["proposals"]
    assert proposals.main(["confirm", new["id"]]) == 0
    assert json.loads(capsys.readouterr().out)["proposal"]["state"] == "applied"
