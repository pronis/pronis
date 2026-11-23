"""Self-knowledge eval, offline: the cases and the scorers, no model touched."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import self_knowledge_eval as sk

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "install"))
import engine_config  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addons"))
import addons  # noqa: E402


def test_every_expected_tool_is_one_the_engine_is_given(tmp_path):
    # The eval grades a fresh box: core plus the addons on by default (no state file means the defaults).
    defaults = addons.contributions(addons.load_catalogue(), addons.repos_root(), tmp_path / "no-state")
    offered = set(json.loads(engine_config.ENABLED_TOOLS)) | set(defaults["engine"]["tools"]) | {"system_status"}
    expected = {tool for case in sk.CASES for tool in case.expect}
    # Population first: a case table that expects nothing would pass the subset check.
    assert {"knowledge_search", "system_status", "today", "research", "notify"} <= expected
    assert expected <= offered, expected - offered


def test_each_kind_is_present_and_documentation_cases_check_their_answer():
    kinds = {case.kind for case in sk.CASES}
    assert kinds == {"interface", "status", "day", "mail", "owner-tool", "none"}
    assert len({case.name for case in sk.CASES}) == len(sk.CASES)
    for case in sk.CASES:
        if case.kind == "interface":
            assert case.words, case.name
        if case.kind == "day":
            assert case.expect == ("today",) and not case.words, case.name
        if case.kind == "mail":
            assert case.expect == ("mail",), case.name
        if case.kind == "none":
            assert not case.expect, case.name


def test_scorers():
    assert sk.tool_ok(None, ())
    assert not sk.tool_ok("think", ())
    assert sk.tool_ok("system_status", ("system_status",))
    assert not sk.tool_ok(None, ("system_status",))
    assert sk.answer_ok("Turn the Dial to Partner", ("dial",)) is True
    assert sk.answer_ok("nothing here", ("dial",)) is False
    assert sk.answer_ok("anything", ()) is None


def test_the_owners_own_wordings_are_day_cases():
    texts = {case.text for case in sk.CASES if case.kind == "day"}
    assert {"What is my planning today?", "look at my agenda what is my planning today?"} <= texts


def test_the_knowledge_copy_is_gone_when_the_run_ends(tmp_path):
    # Each run left a 316 MB copy in /tmp: 17 of them filled the tmpfs (2026-11-12).
    import sqlite3
    import subprocess

    live = tmp_path / "home/.openjarvis/knowledge.db"
    live.parent.mkdir(parents=True)
    with sqlite3.connect(live) as db:
        db.execute("create table knowledge_chunks (source text)")
        db.execute("insert into knowledge_chunks values ('hai-os-docs')")
    temp = tmp_path / "tmp"
    temp.mkdir()
    env = {"HOME": str(tmp_path / "home"), "TMPDIR": str(temp), "PATH": "/usr/bin:/bin"}
    code = "import self_knowledge_eval as sk; p = sk.knowledge_copy(); assert p.is_file(); print(p)"
    run = subprocess.run([sys.executable, "-c", code], cwd=Path(sk.__file__).parent, env=env,
                         capture_output=True, text=True, check=True)
    copy = Path(run.stdout.strip())
    assert copy.is_relative_to(temp), copy
    assert not copy.parent.exists()
    assert list(temp.iterdir()) == []
