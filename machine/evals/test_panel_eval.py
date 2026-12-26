"""panel_eval's code checks, on answers shaped like what an @panel function returns."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_eval as pe


def panel(*children, data=None):
    return {"data": data or {}, "tree": {"component": "panel", "children": list(children)}}


def test_flatten_resolves_paths_and_expands_lists():
    answer = panel({"component": "stat", "props": {"label": "Count", "value": {"path": "/n"}}},
                   {"component": "list", "props": {"each": "/rows"}, "children": [
                       {"component": "listItem", "children": [{"component": "text", "props": {"text": {"path": "s"}}}]}]},
                   data={"n": 3, "rows": [{"s": "a"}, {"s": "b"}]})
    nodes = pe.flatten(answer)
    assert ("stat", {"label": "Count", "value": 3}) in nodes
    assert [p["text"] for c, p in nodes if c == "text"] == ["a", "b"]


def test_the_disk_check_wants_the_real_number_and_the_right_badge():
    free = round(shutil.disk_usage("/").free / 1e9, 1)
    want = "low" if free < 10 else "ok"
    good = panel({"component": "stat", "props": {"value": {"path": "/f"}}}, {"component": "badge", "props": {"text": want}},
                 data={"f": free})
    assert pe.check_disk([good], None)[0]
    wrong = panel({"component": "stat", "props": {"value": free + 50}}, {"component": "badge", "props": {"text": want}})
    assert not pe.check_disk([wrong], None)[0]


def counter(n):
    return panel({"component": "stat", "props": {"value": n}},
                 {"component": "button", "props": {"label": "Add", "action": "add"}},
                 {"component": "button", "props": {"label": "Reset", "action": "reset", "confirm": True}})


def test_the_counter_check_presses_and_reads_it_after_a_restart():
    kept = {"n": 0}

    def probe(actions):
        out = [counter(kept["n"])]
        for _ in actions:
            kept["n"] += 1
            out.append(counter(kept["n"]))
        return out

    assert pe.check_counter([counter(0)], probe)[0]
    forgets = lambda actions: [counter(0)] + [counter(i + 1) for i in range(len(actions))]
    assert not pe.check_counter([counter(0)], forgets)[0]


def test_a_counter_without_a_confirm_button_fails():
    bare = panel({"component": "button", "props": {"label": "Add", "action": "add"}})
    assert pe.check_counter([bare], None) == (False, "1 plain and 0 confirm buttons")


def test_every_buildable_case_has_a_check_and_every_case_a_question():
    # A change case starts from a written panel and has no question of its own for Talk.
    assert pe.CASES and all(c.ask or c.start for c in pe.CASES)
    assert {c.name for c in pe.CASES if not c.talk_only} == set(pe.CHECKS)


def test_the_cpus_change_needs_the_new_stat_and_keeps_the_old_ones():
    up_h = float(Path("/proc/uptime").read_text().split()[0]) / 3600
    stats = [{"component": "stat", "props": {"label": "Uptime", "value": round(up_h, 1)}},
             {"component": "stat", "props": {"label": "Load", "value": round(os.getloadavg()[0], 2)}}]
    before = {"tree": {"component": "panel", "children": stats}}
    after = {"tree": {"component": "panel", "children": [
        *stats, {"component": "stat", "props": {"label": "CPUs", "value": os.cpu_count()}}]}}
    assert not pe.check_cpus([before], None)[0]
    assert pe.check_cpus([after], None)[0]
    assert not pe.check_cpus([{"tree": {"component": "panel", "children": after["tree"]["children"][2:]}}], None)[0]
