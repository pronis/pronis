"""The one writer of capabilities.json, run against a file in tmp_path through
PRONIS_CAPABILITIES_FILE; the real ~/.config is never touched."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import capabilities  # noqa: E402


@pytest.fixture
def cap(tmp_path, monkeypatch):
    path = tmp_path / "conf" / "capabilities.json"
    monkeypatch.setenv("PRONIS_CAPABILITIES_FILE", str(path))
    return path


def run(capsys, *argv):
    code = capabilities.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_set_list_reset_round_trip(cap, capsys):
    code, out, _ = run(capsys, "list", "Qwen/Qwen3.8-27B", "nemotron-3-nano-4b")
    rows = json.loads(out)
    assert code == 0 and [r["source"] for r in rows] == ["size", "table"]
    assert rows[0]["kinds"] == ["code", "research", "reasoning", "human", "memory"]
    assert [r["params_b"] for r in rows] == [27.0, 4.0]
    assert json.loads(run(capsys, "list", "mystery-model")[1])[0]["params_b"] is None

    code, out, _ = run(capsys, "set", "box/tiiny/Nemotron-3-Nano-4B", "memory", "code")
    assert code == 0 and json.loads(out)["source"] == "yours"
    assert json.loads(cap.read_text()) == {"models": {"nemotron-3-nano-4b": ["code", "memory"]}}

    _, out, _ = run(capsys, "list", "nemotron-3-nano-4b")
    assert json.loads(out) == [{"id": "nemotron-3-nano-4b", "kinds": ["code", "memory"], "source": "yours", "params_b": 4.0}]
    _, out, _ = run(capsys, "list")
    assert [r["id"] for r in json.loads(out)] == ["nemotron-3-nano-4b"]

    code, out, _ = run(capsys, "reset", "nemotron-3-nano-4b")
    assert code == 0 and json.loads(out)["source"] == "table"
    assert json.loads(cap.read_text()) == {"models": {}}


def test_set_keeps_other_entries_and_top_level_keys(cap, capsys):
    cap.parent.mkdir()
    cap.write_text(json.dumps({"note": "mine", "models": {"other": ["human"]}}))
    assert run(capsys, "set", "new-model", "human")[0] == 0
    assert json.loads(cap.read_text()) == {"note": "mine", "models": {"other": ["human"], "new-model": ["human"]}}


def test_set_with_no_kinds_clears_for_nothing_and_says_so(cap, capsys):
    code, out, err = run(capsys, "set", "m")
    assert code == 0 and json.loads(out)["kinds"] == [] and "cleared for nothing" in err
    assert json.loads(cap.read_text()) == {"models": {"m": []}}


def test_an_unknown_kind_is_refused_and_the_file_is_untouched(cap, capsys):
    cap.parent.mkdir()
    cap.write_text('{"models": {"a": ["human"]}}')
    before = cap.read_bytes()
    code, _, err = run(capsys, "set", "a", "human", "coding")
    assert code == 2 and "unknown kind coding" in err
    assert cap.read_bytes() == before


def test_a_corrupt_file_is_refused_never_read_as_empty(cap, capsys):
    cap.parent.mkdir()
    cap.write_text("{not json")
    for argv in (("set", "a", "human"), ("reset", "a"), ("list",)):
        code, _, err = run(capsys, *argv)
        assert code == 1 and "unreadable" in err
    assert cap.read_text() == "{not json"


def test_a_failing_write_leaves_the_old_file_and_no_temp(cap, capsys, monkeypatch):
    cap.parent.mkdir()
    cap.write_text('{"models": {"a": ["human"]}}')
    before = cap.read_bytes()

    def boom(*_):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    code, _, err = run(capsys, "set", "a", "memory")
    assert code == 1 and "disk gone" in err
    assert cap.read_bytes() == before
    assert [p.name for p in cap.parent.iterdir()] == [cap.name]


def test_reset_and_set_replace_an_entry_written_in_another_spelling(cap, capsys):
    """The owner may have typed `Org/Ornith-1.0-35B`; context matches it, so must we."""
    cap.parent.mkdir(exist_ok=True)
    cap.write_text(json.dumps({"models": {"Org/Ornith-1.0-35B": ["human"]}}))
    assert run(capsys, "set", "ornith-1.0-35b", "code")[0] == 0
    assert json.loads(cap.read_text())["models"] == {"ornith-1.0-35b": ["code"]}
    cap.parent.mkdir(exist_ok=True)
    cap.write_text(json.dumps({"models": {"Org/Ornith-1.0-35B": ["human"]}}))
    assert run(capsys, "reset", "ornith-1.0-35b")[0] == 0
    assert json.loads(cap.read_text())["models"] == {}
