"""`status.summary()` against real git repos and fake readers' files.

Every path the module reads is redirected: HOME, the repo root, the notice
state, the doctor's report, the boxes directory; systemctl-backed readers are
replaced, so nothing here touches the real box.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import status  # noqa: E402

RUN_DOCTOR = status._run_doctor
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def commit(repo: Path, name: str) -> None:
    (repo / name).write_text(name)
    git(repo, "add", name)
    git(repo, "commit", "-m", name)


def make_clone(root: Path, name: str) -> tuple[Path, Path]:
    """A sidecar `root/name` cloned from a bare upstream; also returns a second clone to push from."""
    bare = root.parent / f"{name}.git"
    git(root.parent, "init", "--bare", "-b", "main", str(bare))
    seed = root.parent / f"{name}-seed"
    git(root.parent, "clone", str(bare), str(seed))
    commit(seed, "first")
    git(seed, "push", "origin", "HEAD:main")
    git(root.parent, "clone", "-o", "origin", str(bare), str(root / name))
    return root / name, seed


@pytest.fixture
def box(tmp_path, monkeypatch):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = tmp_path / "root"
    root.mkdir()
    boxes = tmp_path / "boxes"
    boxes.mkdir()
    monkeypatch.setattr(status, "ROOT", root)
    monkeypatch.setattr(status.notify, "STATE_FILE", tmp_path / "notices.json")
    monkeypatch.setattr(status.doctor, "DEFAULT_JSON", tmp_path / "last.json")
    monkeypatch.setattr(status.observe, "BOXES", boxes)
    monkeypatch.setattr(status, "_last_sync", lambda: "The last git sync run ended just now.")
    monkeypatch.setattr(status, "_stale_lines", lambda: [])
    monkeypatch.setattr(status, "_run_doctor", lambda path: None)
    # Never the live tab row or card: each test that wants them hands its own.
    monkeypatch.setattr(status, "_surface", lambda *args: None)
    monkeypatch.setattr(status.setup_state, "read", lambda: {"steps": [
        {"id": "x", "label": "checkouts", "ok": True, "fix": None}]})
    return tmp_path


def write_doctor(box: Path, statuses: list[str]) -> None:
    stamp = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S%z")
    (box / "last.json").write_text(json.dumps({"generated_at": stamp, "parts": [
        {"name": f"part{i}", "status": s} for i, s in enumerate(statuses)]}))


def test_repo_waiting_unpushed_and_level(box):
    root = box / "root"
    a, seed = make_clone(root, "a")
    b, _ = make_clone(root, "b")
    make_clone(root, "c")
    commit(seed, "two")
    commit(seed, "three")
    git(seed, "push", "origin", "HEAD:main")
    git(a, "fetch", "origin")
    commit(b, "local")
    out = status.summary()
    assert "a has 2 new commits waiting to arrive." in out
    assert "b has 1 commit not pushed yet." in out
    assert "The other 1 repositories are level with the server." in out


def test_all_level_collapses_to_one_line(box):
    root = box / "root"
    for n in "abc":
        make_clone(root, n)
    write_doctor(box, ["up"])
    out = status.summary()
    assert out.startswith("Nothing is wrong.")
    assert "All 3 repositories are level with the server." in out


def test_no_upstream_and_detached(box):
    root = box / "root"
    a, _ = make_clone(root, "a")
    git(a, "checkout", "-b", "lonely")
    b, _ = make_clone(root, "b")
    git(b, "checkout", "--detach")
    out = status.summary()
    assert "a has no copy of its branch on the server" in out
    assert "b is on a detached HEAD" in out


def test_stale_units_and_never_ran(box, monkeypatch):
    monkeypatch.setattr(status, "_stale_lines", lambda: [
        "pronis-gateway: would restart — pronis changed since it started"])
    monkeypatch.setattr(status, "_last_sync", lambda: "The git sync has never run.")
    out = status.summary()
    assert "pronis-gateway" in out and "Restart what changed" in out
    assert "never run" in out


def test_notices_as_sentences(box):
    (box / "notices.json").write_text(json.dumps({
        "git_sync:pronis:conflict": {}, "git_sync:_server:asleep": {}, "other:key": {}}))
    out = status.summary()
    assert "pronis has a conflict that needs a person." in out
    assert "The server is not answering" in out
    assert "other:key" not in out


def test_doctor_impaired_named_and_missing_file(box):
    assert "The doctor has not run" in status.summary()
    write_doctor(box, ["up", "impaired", "absent"])
    out = status.summary()
    assert "part1 is impaired." in out and "part2 is absent." in out
    assert "3 hours ago" in out
    write_doctor(box, ["up", "up"])
    assert "all 2 parts up" in status.summary()


def test_a_part_the_owner_turned_off_is_not_reported_down(box):
    """Jarvis answered "say hi" (2026-11-13) by telling the owner to re-enable the
    laptop model he had switched off on purpose: the summary listed it as absent."""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")
    (box / "last.json").write_text(json.dumps({"generated_at": stamp, "parts": [
        {"name": "model endpoint", "status": "absent", "off": True},
        {"name": "embeddings", "status": "up"}]}))
    out = status.summary()
    assert "model endpoint is absent." not in out
    assert "model endpoint is turned off on this box on purpose" in out
    assert "not a fault" in out
    assert "all 2 parts up" not in out


def test_an_optional_program_never_installed_is_a_note_not_down(box):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")
    (box / "last.json").write_text(json.dumps({"generated_at": stamp, "parts": [
        {"name": "agent launchers", "status": "missing"}, {"name": "embeddings", "status": "up"}]}))
    out = status.summary()
    assert "agent launchers is missing: optional programs never installed on this box, not a fault." in out
    assert "all 2 parts up" not in out


def test_an_engine_warning_is_advice_not_an_uninstalled_program(box):
    """The engine's own doctor rows: its warnings are our `missing` status, which is
    not a program never installed, so the model must not be told it is."""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")
    (box / "last.json").write_text(json.dumps({"generated_at": stamp, "parts": [
        {"name": "engine: Security profile", "status": "missing"}, {"name": "embeddings", "status": "up"}]}))
    out = status.summary()
    assert "engine: Security profile is advice from the engine's own doctor, not a fault." in out
    assert "engine: Security profile is missing" not in out


def fake_doctor(box: Path, body: str) -> Path:
    script = box / "doctor"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)
    return script


def test_each_ask_runs_the_doctor_first(box, monkeypatch):
    """The report on disk was 8 days old live (2026-11-03): nothing ran the doctor after install."""
    write_doctor(box, ["up", "up"])
    fresh = json.dumps({"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "parts": [{"name": "context", "status": "impaired"}]})
    # The launcher is handed the report path as `--json <path>`.
    monkeypatch.setattr(status, "DOCTOR", fake_doctor(box, f"[ \"$1\" = --json ] && printf '%s' '{fresh}' > \"$2\""))
    monkeypatch.setattr(status, "_run_doctor", RUN_DOCTOR)
    out = status.summary()
    assert "context is impaired." in out
    assert "The doctor checked just now." in out


def test_a_doctor_that_fails_leaves_the_last_report_and_its_age(box, monkeypatch):
    write_doctor(box, ["up", "up"])
    monkeypatch.setattr(status, "DOCTOR", fake_doctor(box, "exit 1"))
    monkeypatch.setattr(status, "_run_doctor", RUN_DOCTOR)
    assert "all 2 parts up, 3 hours ago" in status.summary()
    monkeypatch.setattr(status, "DOCTOR", box / "missing")
    assert "all 2 parts up, 3 hours ago" in status.summary()


def test_the_detail_is_one_call_away_and_named_only_when_a_part_is_down(box):
    write_doctor(box, ["up", "up"])
    assert "`part`" not in status.summary()
    write_doctor(box, ["up", "absent"])
    assert "`part` set to its name" in status.summary()


def test_part_detail_gives_the_doctors_own_line(box):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")
    (box / "last.json").write_text(json.dumps({"generated_at": stamp, "parts": [
        {"name": "embed endpoint", "status": "absent", "output": "GET :18716 -> refused", "note": "idles off"},
        {"name": "context :18701", "status": "up", "output": "200 ok", "note": ""}]}))
    out = status.part_detail("Embed")
    assert out == "embed endpoint: absent. GET :18716 -> refused Note: idles off"
    guess = status.part_detail("the gpu")
    assert "no part named 'the gpu'" in guess and "embed endpoint, context :18701" in guess
    assert guess.startswith("1 thing to look at.")
    assert len(guess) <= status.LIMIT


def test_part_detail_finds_a_thing_named_inside_a_parts_line(box):
    """Live 2026-11-12: Talk asked for part 'omp', read "No part is named 'omp'" and told
    the owner omp is not part of the system, while the agent launchers row named omp."""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z")
    (box / "last.json").write_text(json.dumps({"generated_at": stamp, "parts": [
        {"name": "agent launchers", "status": "up",
         "output": "claude 2.1 (claude, claude-shared); omp omp/18.18.1 (omp, omp-door, omp-cloud)", "note": ""},
        {"name": "context :18701", "status": "up", "output": "200 ok", "note": ""}]}))
    for asked in ("omp", "the omp tab", "OMP-cloud"):
        assert status.part_detail(asked).startswith("agent launchers: up."), asked
    guess = status.part_detail("the gpu")
    assert "does not mean" in guess and "`docs`" in guess


def test_setup_step_with_fix(box, monkeypatch):
    steps = [{"id": "t", "label": "tokens", "ok": False, "fix": "run install.sh"},
             {"id": "u", "label": "units", "ok": True, "fix": None}]
    assert steps
    monkeypatch.setattr(status.setup_state, "read", lambda: {"steps": steps})
    assert "Setup step 'tokens' is not done. To fix: run install.sh." in status.summary()


def snapshot(boxes: Path, host: str, age_h: float) -> None:
    when = datetime.now(timezone.utc) - timedelta(hours=age_h)
    (boxes / f"{host}.json").write_text(json.dumps({
        "host": host, "generated": when.isoformat(timespec="seconds"), "context": {}, "activity": {}}))


def test_other_boxes_only_when_another_exists(box):
    boxes = box / "boxes"
    me = os.uname().nodename
    snapshot(boxes, me, 0.1)
    assert len(list(boxes.glob("*.json"))) == 1
    out = status.summary().lower()
    assert "box" not in out and me.lower() not in out
    snapshot(boxes, "laptop2", 5)
    out = status.summary()
    assert "The box laptop2 last reported 5 hours ago." in out


def test_everything_failing_stays_under_limit(box, monkeypatch):
    root = box / "root"
    for i in range(12):
        r, seed = make_clone(root, f"repo-with-a-long-name-{i}")
        for j in range(2):
            commit(seed, f"c{j}")
        git(seed, "push", "origin", "HEAD:main")
        git(r, "fetch", "origin")
    monkeypatch.setattr(status, "_stale_lines", lambda: [
        f"pronis-unit-{i}: would restart — pronis changed" for i in range(30)])
    (box / "notices.json").write_text(json.dumps(
        {f"git_sync:repo-{i}:conflict": {} for i in range(30)}))
    write_doctor(box, ["impaired"] * 40)
    steps = [{"id": str(i), "label": f"step number {i}", "ok": False, "fix": "x" * 300}
             for i in range(20)]
    monkeypatch.setattr(status.setup_state, "read", lambda: {"steps": steps})
    for i in range(10):
        snapshot(box / "boxes", f"other{i}", i)
    out = status.summary()
    assert 0 < len(out) <= status.LIMIT
    assert "and " in out and " more." in out


def test_reader_failures_become_sentences(box, monkeypatch):
    def boom():
        raise OSError("gone")
    monkeypatch.setattr(status.setup_state, "read", boom)
    (box / "notices.json").write_text("{not json")
    (box / "last.json").write_text("{not json")
    out = status.summary()
    assert "Setup progress could not be read" in out
    assert "recorded sync problems could not be read" in out
    assert "doctor's report could not be read" in out


TABS = [
    {"name": "hai-claude-2", "key": "claude", "title": "Claude Code — the agent this is built with",
     "task": "✳ Soft shutdown option", "state": "waiting", "since": str((1_000_000 - 720) * 10**9)},
    {"name": "hai-omp-1", "key": "omp", "title": "omp", "task": "", "state": "working",
     "since": str((1_000_000 - 30) * 10**9)},
    {"name": "hai-claude-4", "key": "claude", "title": "Claude Code — the agent this is built with",
     "task": "⠐ Fix the tab row", "state": "done", "since": ""},
]


def now_box(box, monkeypatch, gpu, tabs=TABS, shutdown=None):
    monkeypatch.setattr(status.time, "time", lambda: 1_000_000.0)
    context = box / "context"
    context.mkdir(exist_ok=True)
    monkeypatch.setenv("PRONIS_CONTEXT_DIR", str(context))
    (context / "machine.json").write_text(json.dumps({
        "cpu_temp_c": 85, "cpu_pct": 99, "ram_pct": 72, "on_mains": True, "battery_pct": 89,
        "battery": "Charging", "gpu_awake": gpu["card"] == "active", "written_at": 1_000_000 - 3}))
    answers = {"surface.gpu": gpu, "surface.terminals.records": tabs,
               "surface.shutdown": shutdown or {"armed": False, "at": None}}
    monkeypatch.setattr(status, "_surface", lambda module, flag: answers[module])


def test_the_summary_says_what_the_machine_and_the_agent_tabs_are_doing(box, monkeypatch):
    """Owner, 2026-11-12: Claude Code sessions with their title and whether they wait, the
    PC's temperature, whether the GPU is busy and for how long, without overwhelming the agent."""
    write_doctor(box, ["up"])
    now_box(box, monkeypatch, {"card": "active", "busy": True, "holders": [
        {"name": "llama-server (local model)", "kind": "model", "for_s": 750},
        {"name": "obsidian", "kind": "other", "for_s": 4 * 3600}]})
    out = status.summary()
    assert "The CPU is at 85 °C and 99% busy, memory 72% used." in out
    assert ("The GPU is on, held by llama-server (local model) for 12 minutes and obsidian for "
            "4 hours; the local model is generating now.") in out
    assert ("3 agent tabs are open: 1 waiting for the owner (Claude Code: Soft shutdown option), "
            "1 working, 1 done.") in out
    # Titles of every tab are one call away, not in every answer.
    assert "Fix the tab row" not in out and "`part` set to `tabs`" in out


def test_a_sleeping_card_and_no_tab_are_one_short_line_each(box, monkeypatch):
    write_doctor(box, ["up"])
    now_box(box, monkeypatch, {"card": "suspended", "busy": False, "holders": []}, tabs=[])
    out = status.summary()
    assert "The GPU is asleep." in out and "No agent tab is open." in out
    assert "`tabs`" not in out
    now_box(box, monkeypatch, {"card": "suspended", "busy": False, "holders": []}, tabs=TABS[1:])
    assert "2 agent tabs are open: none waiting for the owner, 1 working, 1 done." in status.summary()


def test_readings_that_cannot_be_had_say_so(box, monkeypatch):
    write_doctor(box, ["up"])
    monkeypatch.setenv("PRONIS_CONTEXT_DIR", str(box / "nowhere"))
    out = status.summary()
    assert "The machine's readings (temperature, load) are not available." in out
    assert "The GPU could not be read." in out and "The agent tabs could not be read." in out


def test_part_tabs_lists_every_tab_with_its_title_state_and_how_long(box, monkeypatch):
    write_doctor(box, ["up"])
    now_box(box, monkeypatch, {"card": "suspended", "busy": False, "holders": []})
    assert status.part_detail("tabs").splitlines() == [
        "3 agent tabs are open: 1 waiting for the owner (Claude Code: Soft shutdown option), 1 working, 1 done.",
        "Claude Code (hai-claude-2), waiting for the owner for 12 minutes: Soft shutdown option.",
        "omp (hai-omp-1), working for under a minute.",
        "Claude Code (hai-claude-4), done: Fix the tab row.",
    ]


def test_the_summary_names_what_holds_an_armed_shutdown(box, monkeypatch):
    """Owner, 2026-11-14: the 20:00 shutdown waited 2.5 h on a tab parked on a permission
    prompt; the local model must be able to say what keeps the box up."""
    write_doctor(box, ["up"])
    asleep = {"card": "suspended", "busy": False, "holders": []}
    now_box(box, monkeypatch, asleep, shutdown={
        "armed": True, "at": "20:00", "minutes": 5.0,
        "held": ["hai-claude-2", "desktop"], "held_for_s": 2.5 * 3600})
    assert TABS[0]["name"] == "hai-claude-2" and TABS[0]["state"] == "waiting"
    assert ("A shutdown is armed but held for 2 hours by Claude Code (hai-claude-2, waiting for"
            " the owner) and someone using the desktop; the box powers off once they have been"
            " quiet for 5 minutes.") in status.summary()
    now_box(box, monkeypatch, asleep, shutdown={
        "armed": True, "at": None, "minutes": 5.0, "held": [], "held_for_s": 3})
    assert "A shutdown is armed and nothing holds it" in status.summary()
    # Unarmed: told only "none armed", the local model answered "nothing holds it" while
    # two tabs worked (2026-11-14), so the line names what would hold it if it came now.
    now_box(box, monkeypatch, asleep, shutdown={"armed": False, "at": "20:00"})
    assert ("No shutdown is armed now; the daily shutdown time is 20:00. If it came now, agent tabs"
            " working or waiting now would hold it: Claude Code (hai-claude-2, waiting for the owner)"
            " and omp (hai-omp-1, working); someone using the desktop or work left running would"
            " hold it too.") in status.summary()
    # A shell's dot says working while a command runs, which holds no shutdown by itself.
    shell = {"name": "shell-1", "key": "shell", "title": "shell", "task": "", "state": "working",
             "plain": True}
    now_box(box, monkeypatch, asleep, tabs=[TABS[2], shell], shutdown={"armed": False, "at": "20:00"})
    assert "If it came now, no agent tab is working or waiting now, so none would hold it;" in status.summary()
    # An agent started by hand in a shell tab does hold it.
    now_box(box, monkeypatch, asleep, tabs=[{**shell, "plain": False}], shutdown={"armed": False, "at": "20:00"})
    assert "would hold it: shell (shell-1, working)" in status.summary()
    now_box(box, monkeypatch, asleep, shutdown={"armed": False, "at": None})
    assert "No shutdown is armed now and no daily shutdown time is set." in status.summary()
