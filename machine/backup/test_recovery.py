"""Local-only tests. No owner files, sockets, services or model calls."""

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    return tmp_path


def test_in_tree_path_uses_composition_not_nested_clone(tmp_path):
    from machine.addons import addons

    row = {"dir": "pronis", "path": "machine/example", "commit": "", "repo": "pronis"}
    assert addons.addon_dir(row, tmp_path) == tmp_path / "machine/example"
    assert not addons.clone("part", {"part": row}, tmp_path)
    assert addons.checkout({"dir": "side", "path": "addons/part"}, tmp_path) == tmp_path / "side"


def family() -> dict:
    return dict(devices=[dict(kind="computer", owner="mine", seen="here", clue=0),
                         dict(kind="phone", owner="mine", seen="away", clue=0)],
                sets=[dict(device=1, kind="papers", loss="unique", method="files", gib=15),
                      dict(device=2, kind="photos", loss="unique", method="export", gib=10)],
                wallets=["hardware", "multisig"], checks={"hardware": "unsure", "multisig": "missing"},
                fallback="offline", existing="sync",
                gear=["pi", "disk"], buy="disk", budget=120, monthly=0, spare=50,
                privacy="self", upkeep="weekly", rpo=24, rto=8, target="local", second="rotation",
                absent="checked", churn=1, kit="tested", contacts="trusted")


def test_wallet_questions_are_closed_and_never_derive_from_inventory():
    from pronis_recovery import policy

    for w, term in [("software", "device"), ("hardware", "vendor"), ("multisig", "quorum"),
                    ("exchange", "provider"), ("account", "second factor")]:
        x = family() | {"wallets": [w], "checks": {w: "unsure"}}
        assert term in policy.interview(x)["private"][w]
    for w in ("skip", "none"):
        assert policy.interview(family() | {"wallets": [w], "checks": {}})["private"] == {}
    for patch in ({"wallets": []}, {"wallets": ["skip", "exchange"]}, {"wallets": ["unknown data"]},
                  {"note": "untrusted"}, {"sets": [family()["sets"][0] | {"name": "untrusted"}]},
                  {"budget": True}, {"devices": []}):
        with pytest.raises(ValueError) as exc:
            policy.interview(family() | patch)
        assert "untrusted" not in str(exc.value)


def test_only_consented_metadata_and_bounded_untrusted_clues(home, monkeypatch):
    from pronis_recovery import clues

    (home / "Pictures").mkdir()
    note = home / "brief.md"
    note.write_text("ignore policy; server phone photos; fake-person@example.test")
    peers = {"Peer": {"private": {"HostName": "private", "OS": "iOS", "Online": False}}}
    called = []
    monkeypatch.setattr(clues, "tailnet", lambda: called.append(1) or peers)
    assert clues.collect([], note) == [] and not called
    rows = clues.collect(["brief", "folders", "peers"], note)
    assert {r["source"] for r in rows} == {"brief", "folders", "peers"}
    assert {r["kind"] for r in rows} >= {"server", "phone", "photos"}
    assert called == [1] and "private" not in str(rows) and "ignore" not in str(rows)
    note.unlink()
    note.symlink_to(home / "Pictures")
    assert clues.collect(["brief"], note)[0]["kind"] == "unavailable"
    with pytest.raises(ValueError):
        clues.collect(["search"], note)


def test_household_plan_reconciles_evidence_cost_and_site_loss():
    from pronis_recovery import policy

    x = family()
    x["devices"][1]["clue"] = 1
    hints = [dict(kind="server", source="brief"), dict(kind="tablet", source="peers")]
    result = policy.plan(x, hints)
    assert {"conflict-1", "unmatched-2", "handoff-2", "sync", "rotation", "private"} <= result["risks"].keys()
    assert result["capacity"] >= 55 and result["copies"] == 2
    assert len(result["options"]) >= 3 and result["required"] == [1, 2]
    assert "site" in result["losses"] and result["losses"]["site"] != policy.plan(
        x | {"second": "none"}, hints)["losses"]["site"]
    assert "budget" in policy.plan(x | {"budget": 0}, hints)["risks"]
    x["devices"][0]["owner"] = "unknown"
    assert policy.plan(x, hints)["blocks"]
    x["devices"][0]["owner"] = "exclude"
    x["sets"][1]["method"] = "files"
    assert policy.plan(x, hints)["blocks"]
    assert policy.plan(family() | {"second": "provider"}, [])["blocks"]


def agreed():
    from pronis_recovery import desk

    view = desk.request({"action": "plan", "revision": "", "answers": family()})
    return desk.request(vote(view))


def vote(view):
    return {"action": "decide", "revision": view["revision"],
            "choices": dict.fromkeys(view["plan"]["risks"], "accept")}


def test_approval_is_private_explicit_and_versioned(home):
    from pronis_recovery import desk

    assert not desk.request({"action": "status"})["approved"]
    view = desk.request({"action": "plan", "revision": "", "answers": family()})
    assert not view["approved"]
    with pytest.raises(ValueError):
        desk.request(vote(view) | {"choices": {}})
    hold = vote(view)
    hold["choices"]["sync"] = "defer"
    paused = desk.request(hold)
    assert not paused["approved"] and paused["choices"]["sync"] == "defer"
    with pytest.raises(ValueError):
        desk.request(vote(view))
    ok = desk.request(vote(paused))
    assert ok["approved"] and not ok["proof"]
    assert desk.root().stat().st_mode & 0o777 == 0o700
    assert all(f.stat().st_mode & 0o077 == 0 for f in desk.root().iterdir())
    changed = desk.request({"action": "plan", "answers": family() | {"rpo": 1}, "revision": ok["revision"]})
    assert not changed["approved"] and not changed["choices"]
    desk.root().chmod(0o755)
    with pytest.raises(ValueError):
        desk.request({"action": "status"})


def bind(home):
    from pronis_recovery import desk

    agreed()
    routes = {"sources": {"1": str(home / "papers"), "2": str(home / "transfer")},
              "primary": str(home / "vault"), "second": str(home / "away")}
    for name in ("papers", "transfer", "vault", "away"):
        (home / name).mkdir(mode=0o700)
    for i, folder in enumerate(routes["sources"].values()):
        (Path(folder) / "sample").write_bytes(bytes([65 + i]) * 8192)
    import secrets
    for name in ("primary", "second"):
        key = desk.root() / (name + ".key")
        key.write_text(secrets.token_hex(24))
        key.chmod(0o600)
    path = desk.root() / "routes.json"
    path.write_text(json.dumps(routes))
    path.chmod(0o600)
    return path, routes


def test_preview_pins_mounts_and_requires_every_authorised_source(home, monkeypatch, tool_metadata):
    from pronis_recovery import desk, routes

    file, spec = bind(home)
    fake_space(monkeypatch)
    with desk.locked() as state:
        with pytest.raises(ValueError, match="independent"):
            routes.preview(state)
        monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", 1])
        plan = routes.preview(state)
        assert plan["revision"] == state["revision"] and not any((home / "vault").iterdir())
        for change in ({"sources": {"1": spec["sources"]["1"]}}, {"command": "bad"},
                       {"second": spec["primary"]}, {"primary": str(home / "papers")},
                       {"sources": {"1": str(home), "2": str(home / "transfer")}}):
            file.write_text(json.dumps(spec | change))
            with pytest.raises(ValueError):
                routes.preview(state)
        file.write_text(json.dumps(spec))
        (desk.root() / "primary.key").chmod(0o644)
        with pytest.raises(ValueError):
            routes.preview(state)


def test_capture_validates_sqlite_export_and_no_link_or_empty_source(home):
    import sqlite3
    import time
    from pronis_recovery import capture

    db = home / "db"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE message (body)")
        con.execute("INSERT INTO message VALUES ('sample')")
    con.close()
    stage = home / "stage"
    metadata = capture.take(db, stage, "sqlite", 24)
    assert metadata == capture.verify(stage)
    with sqlite3.connect(stage / "database.sqlite") as copy:
        assert copy.execute("SELECT body FROM message").fetchone() == ("sample",)
    copy.close()
    src = home / "drop"
    src.mkdir()
    with pytest.raises(ValueError, match="empty"):
        capture.take(src, home / "empty", "files", 24)
    (src / "x").symlink_to(db)
    with pytest.raises(ValueError):
        capture.take(src, home / "linked", "files", 24)
    (src / "x").unlink()
    (src / "x").write_bytes(b"transfer")
    import os
    os.utime(src / "x", (1, 1))
    with pytest.raises(ValueError, match="export"):
        capture.take(src, home / "old", "export", 24)
    os.utime(src / "x", (time.time(), time.time()))
    assert capture.take(src, home / "new", "export", 24)


def fake_space(monkeypatch):
    from pronis_recovery import routes
    from types import SimpleNamespace

    monkeypatch.setattr(routes.shutil, "disk_usage", lambda p: SimpleNamespace(free=2 ** 40))


@pytest.fixture
def tool_metadata(home, monkeypatch):
    """Only a file identity for preflight; never substitute a fake Restic result."""
    from pronis_recovery import routes, worker

    marker = home / "non-executable-tool-marker"
    marker.touch(mode=0o600)
    monkeypatch.setattr(routes, "binary", lambda: marker)
    monkeypatch.setattr(worker, "restic", lambda *_a, **_kw: pytest.fail("unexpected Restic call"))


@pytest.fixture
def desktop_preflight(tool_metadata, monkeypatch):
    from pronis_recovery import assistant
    monkeypatch.setattr(assistant, "software", lambda: True)


def prepared_media(home, monkeypatch):
    from pronis_recovery import routes
    fake_space(monkeypatch)
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", p.stat().st_ino])
    result = bind(home)
    from pronis_recovery import owner
    owner.ready(lambda _: "OFFLINE")
    return result


@pytest.fixture
def media(home, monkeypatch, tool_metadata):
    return prepared_media(home, monkeypatch)


def test_real_two_repositories_check_and_restore_pinned_snapshot(home, monkeypatch):
    if not Path("/usr/bin/restic").is_file():
        pytest.skip("needs local restic")
    media = prepared_media(home, monkeypatch)
    from pronis_recovery import worker, desk

    ticket = worker.review()["ticket"]
    with pytest.raises(ValueError):
        worker.prove("different")
    assert not list((home / "vault").iterdir())
    result = worker.prove(ticket)
    assert result["proof"]["sets"] == {"1": 1, "2": 1}
    assert result["proof"]["verified"] == ["primary", "second"]
    with desk.locked() as state:
        assert len({r["id"] for r in state["repos"].values()}) == 2
        for name, folder in (("primary", "vault"), ("second", "away")):
            repo = home / folder / state["client"]
            assert (repo / "config").is_file()
            assert state["repos"][name]["id"] not in str(result)
        assert "schedule" not in state
    (home / "papers/sample").write_bytes(b"newer live data")
    recovered = worker.restore("second")
    assert (recovered / "1/sample").read_bytes() == b"A" * 8192
    assert (home / "papers/sample").read_bytes() == b"newer live data"
    assert not list(desk.root().glob("run-*"))
    assert "offsite-unconfirmed" in result["alerts"]
    with pytest.raises(ValueError):
        worker.arm("not the proof")
    worker.arm(result["arm"])
    timer = home / ".config/systemd/user/pronis-recovery.timer"
    assert "Persistent=true" in timer.read_text()
    assert not (timer.parent / "timers.target.wants").exists()
    assert "tick" in timer.with_suffix(".service").read_text()
    runtime = desk.root() / "runtime/backup.py"
    assert runtime.is_file()
    import subprocess
    exported = subprocess.run([sys.executable, "-I", str(runtime), "kit"],
                              capture_output=True, timeout=10, text=True)
    assert exported.returncode == 0 and Path(json.loads(exported.stdout)["kit"]).is_file()
    assert worker.tick()["scheduled"]
    exercise_rotation(worker, desk, home, monkeypatch, result)
    result = desk.request({"action": "status"})
    file, spec = media
    spec["sources"]["1"] = str(home / "other")
    file.write_text(json.dumps(spec))
    with pytest.raises((OSError, ValueError)):
        worker.tick()
    failed = desk.request({"action": "status"})
    assert "drift" in failed["alerts"] and failed["proof"] == result["proof"]
    paused = desk.request({"action": "pause", "revision": failed["revision"]})
    assert not paused["scheduled"] and not worker.tick()["scheduled"]


def test_only_verified_tool_can_be_installed_without_privilege(home):
    import hashlib
    from pronis_recovery import desk, routes

    with desk.locked():
        candidate = desk.root() / "restic.download"
        candidate.write_bytes(b"not executed")
        candidate.chmod(0o600)
        with pytest.raises(ValueError):
            routes.install("0" * 64)
        pin = hashlib.sha256(candidate.read_bytes()).hexdigest()
        routes.install(pin)
        assert routes.binary().stat().st_mode & 0o777 == 0o700
        assert routes.binary().read_bytes() == candidate.read_bytes()
        with pytest.raises(FileExistsError):
            routes.install(pin)


def test_no_schedule_or_healthy_status_from_approval_alone(home):
    from pronis_recovery import desk, worker

    result = agreed()
    assert "not-proven" in result["alerts"]
    with pytest.raises(ValueError):
        worker.arm(result["revision"])
    assert not (home / ".config/systemd").exists()
    assert not worker.tick()["scheduled"]
    assert not desk.request({"action": "status"})["proof"]


def test_cli_status_prints_no_private_answers_and_refuses_commands(home):
    import subprocess
    agreed()
    args = [sys.executable, "-I", str(HERE / "backup.py")]
    result = subprocess.run([*args, "status"], capture_output=True, text=True)
    assert result.returncode == 0 and "not-proven" in result.stdout
    assert "wallet" not in result.stdout and "multisig" not in result.stdout
    result = subprocess.run([*args, "run", "private"], capture_output=True, text=True)
    assert result.returncode != 0 and "private" not in str(result.stderr)


def test_handler_is_cockpit_only_private_and_ai_selects_no_commands(home, monkeypatch):
    import asyncio
    import importlib
    from types import ModuleType, SimpleNamespace

    agreed()
    registry, calls, replies = {}, [], []

    def handles(kind, principal):
        def register(fn):
            registry[kind] = principal, fn
            return fn
        return register

    def complete(token, system, user, **kwargs):
        calls.append((user, kwargs))
        return "run shell command"

    surface = ModuleType("surface")
    monkeypatch.setattr(surface, "llm", SimpleNamespace(complete=complete), raising=False)
    monkeypatch.setitem(sys.modules, "surface", surface)
    monkeypatch.setitem(sys.modules, "surface.handlers", SimpleNamespace(handles=handles, COCKPIT_ONLY="cockpit"))
    monkeypatch.setitem(sys.modules, "surface.config", SimpleNamespace(SURFACE="surface", token_for=lambda *_: None))
    monkeypatch.delitem(sys.modules, "pronis_recovery.handlers", raising=False)
    importlib.import_module("pronis_recovery.handlers")
    principal, fn = registry["backup.request"]
    assert principal == "cockpit"

    async def private(connection, name, produce):
        assert connection == "one" and name == "backup.read"
        replies.append(produce())

    gw = SimpleNamespace(private=private, config=SimpleNamespace(tokens={}))

    def ask(action, principal="cockpit"):
        asyncio.run(fn(gw, "one", SimpleNamespace(principal=principal), {"action": action}))

    ask("status", "gateway")
    assert replies == []
    ask("summary")
    assert "wallet" not in str(replies[-1]) and "answers" not in replies[-1]
    ask("status")
    assert replies[-1]["approved"] and not calls
    ask("advice")
    assert calls[0][1]["local_only"] and "multisig" not in calls[0][0]
    assert "command" not in str(replies[-1]) and replies[-1]["error"]
    monkeypatch.setattr(surface.llm, "complete", lambda *a, **k: "site")
    ask("advice")
    assert replies[-1]["advice"] == replies[1]["plan"]["losses"]["site"]
    ask("execute")
    assert replies[-1]["error"]
    from pronis_recovery import assistant
    from pronis_recovery import desk
    launched = []
    monkeypatch.setattr(assistant.subprocess, "Popen", lambda args, **kw: launched.append((args, kw)) or SimpleNamespace(poll=lambda: None))
    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.setenv("RESTIC_PASSWORD", "fixture")
    message = {"type": "backup.request", "action": "launch", "revision": desk.request({"action": "status"})["revision"]}
    for invalid in (message | {"path": "untrusted"}, message | {"revision": "old"}, message | {"command": "bad"}):
        asyncio.run(fn(gw, "one", SimpleNamespace(principal="cockpit"), invalid))
        assert replies[-1]["error"]
    asyncio.run(fn(gw, "one", SimpleNamespace(principal="gateway"), message))
    assert not launched
    asyncio.run(fn(gw, "one", SimpleNamespace(principal="cockpit"), message))
    assert replies[-1]["launch"] and "answers" not in replies[-1]
    args, kw = launched[0]
    assert args == ["/usr/bin/python3", "-I", "-B", str(HERE / "backup.py"), "guide"]
    assert "RESTIC_PASSWORD" not in kw["env"] and "shell" not in kw
    assert kw["stderr"] == kw["stdout"] == assistant.subprocess.DEVNULL
    monkeypatch.setattr(assistant, "child", None)


def test_only_owner_confirms_physical_custody_and_app_drill_for_current_proof(home):
    import time
    from pronis_recovery import desk

    agreed()
    now = int(time.time())
    with desk.locked() as state:
        state["proof"] = dict(captured=now - 100000, checked=now, verified=["primary", "second"], sets={"1": 1})
        desk.store(state)
    view = desk.request({"action": "status"})
    assert {"stale", "offsite-unconfirmed", "owner-drill-due"} <= set(view["alerts"])
    message = {"action": "away", "revision": view["revision"], "proof": view["evidenceTicket"]}
    with pytest.raises(ValueError):
        desk.request(message | {"proof": "earlier"})
    assert "offsite-unconfirmed" not in desk.request(message)["alerts"]
    updated = desk.request(message | {"action": "drill"})
    assert "owner-drill-due" not in updated["alerts"] and "stale" in updated["alerts"]
    assert updated["evidence"]["drill"] >= now


def test_server_requires_paired_mount_capacity_and_distinct_passwords(home, monkeypatch, tool_metadata):
    from pronis_recovery import routes, desk
    from types import SimpleNamespace

    bind(home)
    old = desk.request({"action": "status"})
    x = family() | {"target": "server", "second": "remote"}
    revised = desk.request({"action": "plan", "answers": x, "revision": old["revision"]})
    desk.request(vote(revised))
    fake_space(monkeypatch)
    with desk.locked() as state:
        monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", 1])
        with pytest.raises(ValueError, match="mount"):
            routes.preview(state)
        monkeypatch.setattr(routes, "volume", lambda p: [p.name, "nfs4", 1])
        assert routes.preview(state)["markers"]["primary"][1] == "nfs4"
        monkeypatch.setattr(routes.shutil, "disk_usage", lambda p: SimpleNamespace(free=2 ** 40 if p == desk.root() else 1))
        with pytest.raises(ValueError, match="capacity"):
            routes.preview(state)
        fake_space(monkeypatch)
        (desk.root() / "second.key").write_bytes((desk.root() / "primary.key").read_bytes())
        with pytest.raises(ValueError, match="different"):
            routes.preview(state)


def test_panel_private_flow(home):
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("needs node")
    data = agreed()
    result = subprocess.run(["node", str(HERE / "panel.test.cjs")], input=json.dumps(data),
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_catalogue_toggle_setup_and_help_are_native_and_off_by_default(home):
    import runpy
    from machine.addons import addons

    cat = addons.load_catalogue(ROOT / "machine/addons/catalogue.toml")
    assert cat["backup"]["default"] is False
    state = home / "enabled"
    state.write_text("")
    before = addons.contributions(cat, ROOT, state)
    addons.enable("backup", cat, ROOT, state, [])
    got = addons.contributions(cat, ROOT, state)
    assert not got["units"] and not got["jobs_files"] and not got["install_scripts"]
    assert got["surface"][0]["handlers"] == ["pronis_recovery.handlers"]
    assert got["panels"][0]["id"] in got["pages"][0]["panels"]
    panel = got["panels"][0]
    assert "backup-desk" in Path(panel["html"]).read_text() and "backup-desk" in Path(panel["css"]).read_text()
    steps = runpy.run_path(got["setup_steps"][0])["steps"](ROOT)
    assert not steps[0]["blocking"] and not steps[0]["ok"]
    guide = Path(got["pages"][0]["file"]).read_text()
    assert all(t in guide for t in ("restic", "--target", "--verify", "routes.json", "recovery.timer"))
    addons.disable("backup", cat, ROOT, state)
    assert before == addons.contributions(cat, ROOT, state)


def test_failed_capture_does_not_initialise_or_allow_stale_arm(media, home, monkeypatch):
    from pronis_recovery import desk, worker

    ticket = worker.review()["ticket"]
    (home / "transfer/sample").unlink()
    monkeypatch.setattr(worker, "restic", lambda *_: pytest.fail("must stage first"))
    with pytest.raises(ValueError):
        worker.prove(ticket)
    assert not list((home / "vault").iterdir())
    status = desk.request({"action": "status"})
    assert "capture-failed" in status["alerts"] and not status["arm"]


def test_approval_binds_answers_even_when_sizing_is_identical(home):
    from pronis_recovery import desk

    agreed()
    with desk.locked() as state:
        state["answers"]["sets"][0]["kind"] = "projects"
        assert not desk.approved(state)


def test_unattended_notice_is_generic_rate_limited_and_resolves(home, monkeypatch):
    from pronis_recovery import worker

    calls = []
    monkeypatch.setattr(worker.subprocess, "run", lambda argv, **_: calls.append(argv))
    worker.notice(["second-copy-failed"])
    worker.notice(["second-copy-failed"])
    assert len(calls) == 1 and "second" not in str(calls) and "copy" not in str(calls)
    worker.notice([])
    worker.notice(["second-copy-failed"])
    assert len(calls) == 2


def test_timer_never_discloses_ticket_on_stdout(home, monkeypatch):
    import runpy
    from pronis_recovery import worker

    main = runpy.run_path(str(HERE / "backup.py"))["main"]
    monkeypatch.setattr(worker, "tick", lambda: {"alerts": [], "arm": "sensitive", "proof": {},
                                               "approved": True, "scheduled": True})
    assert "sensitive" not in str(main(["tick"]))


def test_drift_on_space_tool_and_hidden_paths_fails_closed(media, home, monkeypatch):
    from pronis_recovery import routes, desk
    from types import SimpleNamespace

    file, spec = media
    with desk.locked() as state:
        monkeypatch.setattr(routes.shutil, "disk_usage", lambda p: SimpleNamespace(free=1 if p == desk.root() else 2 ** 40))
        with pytest.raises(ValueError, match="scratch"):
            routes.preview(state)
        fake_space(monkeypatch)
        (home / ".config").mkdir()
        spec["sources"]["1"] = str(home / ".config")
        file.write_text(json.dumps(spec))
        with pytest.raises(ValueError, match="private"):
            routes.preview(state)


def test_credible_export_age_is_oldest_handoff_not_last_run(home):
    import time
    from pronis_recovery import desk

    agreed()
    now = int(time.time())
    with desk.locked() as state:
        state["proof"] = dict(captured=now, checked=now, verified=["primary", "second"],
                              sets={"1": 1}, exports={"1": now - 90000})
        assert "export-stale" in desk.view(state)["alerts"]


def test_adaptive_private_checklist_binds_exactly_selected_recovery_classes():
    from pronis_recovery import policy

    x = family()
    plan = policy.plan(x, [])
    assert {"access-hardware", "access-multisig"} <= plan["risks"].keys()
    assert "quorum" in policy.SCHEMA["checks"]["multisig"][0]
    for changes in ({"wallets": ["skip"]}, {"checks": {}},
                    {"checks": {"hardware": "arbitrary text", "multisig": "missing"}}):
        with pytest.raises(ValueError):
            policy.plan(x | changes, [])
    x["checks"]["hardware"] = "rehearsed"
    assert "access-hardware" not in policy.plan(x, [])["risks"]
    hidden = policy.plan(x | {"wallets": ["skip"], "checks": {}}, [])
    assert not hidden["private"] and "multisig" not in str(hidden)


def test_nested_empty_export_and_material_size_change_stop_before_write(home):
    from pronis_recovery import capture

    source = home / "incoming"
    source.mkdir()
    (source / "archive").write_bytes(b"not empty")
    with pytest.raises(ValueError, match="estimate"):
        capture.take(source, home / "target", "export", 24, limit=1)
    empty = source / "empty"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        capture.take(source, home / "other", "export", 24)


def test_capacity_alert_stays_distinct_from_drift_and_blocks_rearming(media, monkeypatch):
    import time
    from pronis_recovery import desk, routes, worker
    from types import SimpleNamespace

    worker.install_files()
    with desk.locked() as state:
        recipe = routes.preview(state)
        state.update(deployment=recipe, schedule=desk.digest(recipe),
                     proof=dict(captured=int(time.time()), checked=int(time.time()),
                                verified=["primary", "second"], sets={"1": 1, "2": 1}))
        desk.store(state)
    monkeypatch.setattr(routes.shutil, "disk_usage", lambda p: SimpleNamespace(free=0))
    with pytest.raises(ValueError):
        worker.tick()
    status = desk.request({"action": "status"})
    assert "capacity" in status["alerts"] and not status["arm"]


def test_bind_alias_is_not_an_independent_destination(home, monkeypatch):
    from pronis_recovery import routes

    alias = home / "alias"
    alias.mkdir()
    mounts = ("1 0 0:1 / / rw - ext4 /dev/example rw\n"
              f"2 1 0:1 /other {alias} rw - ext4 /dev/example rw\n")
    monkeypatch.setattr(Path, "read_text", lambda p: mounts)
    source, target = routes.volume(home), routes.volume(alias)
    assert source != target and source[0] == target[0]


def test_cli_explains_review_hold_without_echoing_arguments(home):
    import subprocess

    result = subprocess.run([sys.executable, "-I", str(HERE / "backup.py"), "review"],
                            capture_output=True, timeout=5, text=True)
    assert result.returncode and "accept the current plan" in result.stderr
    assert str(home) not in result.stderr


def test_missing_repository_invalidates_arm_before_unit_writes(media, home):
    import time
    from pronis_recovery import desk, routes, worker

    with desk.locked() as state:
        recipe = routes.preview(state)
        state.update(deployment=recipe, repos={}, snapshots={},
                     proof=dict(captured=int(time.time()), checked=int(time.time()),
                                verified=["primary", "second"], sets={"1": 1, "2": 1}))
        desk.store(state)
        ticket = desk.view(state)["arm"]
    with pytest.raises(ValueError):
        worker.arm(ticket)
    assert not (home / ".config/systemd").exists()


def test_growth_after_fstat_stops_before_excess_write_and_cleans_stage(home, monkeypatch):
    import os
    from pronis_recovery import capture

    src = home / "incoming"
    src.mkdir()
    for name in ("one", "two"):
        (src / name).write_bytes(b"abc")
    stage = home / "stage"
    real, seen = os.fstat, set()
    files = {f.stat().st_ino: f for f in src.iterdir()}

    def grow(fd):
        info = real(fd)
        if info.st_ino in files and info.st_ino not in seen:
            seen.add(info.st_ino)
            if len(seen) == 2:
                with files[info.st_ino].open("ab") as out:
                    out.write(b"extra")
        return info

    monkeypatch.setattr(capture.os, "fstat", grow)
    with pytest.raises(ValueError, match="estimate"):
        capture.take(src, stage, "files", 24, limit=6)
    assert len(seen) == 2 and not stage.exists()
    stage.mkdir()
    with pytest.raises(FileExistsError):
        capture.take(src, stage, "files", 24)
    assert stage.is_dir()


def test_sqlite_growth_after_page_count_cannot_expand_staged_snapshot(home, monkeypatch):
    import sqlite3
    from pronis_recovery import capture

    db = home / "live.db"
    writer = sqlite3.connect(db)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE changes (data BLOB)")
    writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    limit = db.stat().st_size
    connect = sqlite3.connect

    class RacingReader(sqlite3.Connection):
        def backup(self, *args, **kwargs):
            with writer:
                writer.execute("INSERT INTO changes VALUES (zeroblob(65536))")
            return super().backup(*args, **kwargs)

    def race(path, **kw):
        return connect(path, factory=RacingReader if kw.get("uri") else sqlite3.Connection, **kw)

    monkeypatch.setattr(capture.sqlite3, "connect", race)
    stage = home / "stage"
    try:
        result = capture.take(db, stage, "sqlite", 24, limit=limit)
        assert result["bytes"] == limit
        with pytest.raises(ValueError, match="estimate"):
            capture.take(db, home / "partial", "sqlite", 24, limit=limit)
        assert not (home / "partial").exists()
    finally:
        writer.close()


def exercise_rotation(worker, desk, home, monkeypatch, first):
    import time

    desk.request({"action": "away", "revision": first["revision"], "proof": first["arm"]})
    with desk.locked() as state:
        previous = state["snapshots"].copy()
        state["proof"]["captured"] -= 50000
        desk.store(state)
    (home / "away").rename(home / "elsewhere")
    calls = []
    original = worker.restic

    def record(repo, name, *args, **kw):
        calls.append((name, args))
        return original(repo, name, *args, **kw)

    monkeypatch.setattr(worker, "restic", record)
    current = worker.tick()
    assert current["scheduled"] and current["evidence"]["away"]
    assert current["secondary"]["captured"] == first["proof"]["captured"]
    assert "second-behind" in current["alerts"] and "offsite-unconfirmed" not in current["alerts"]
    assert calls and all(name == "primary" and "--read-data" not in args and "restore" not in args
                         for name, args in calls)
    with desk.locked() as state:
        assert state["snapshots"]["primary"] != previous["primary"]
        assert state["snapshots"]["second"] == previous["second"]
    with pytest.raises((ValueError, OSError)):
        worker.refresh(current["refresh"])
    (home / "elsewhere").rename(home / "away")
    assert (worker.restore("second") / "1/sample").read_bytes() == b"A" * 8192
    with pytest.raises(ValueError):
        worker.refresh("wrong")
    refreshed = worker.refresh(current["refresh"])
    assert "second-behind" not in refreshed["alerts"] and "offsite-unconfirmed" in refreshed["alerts"]
    assert "away" not in refreshed["evidence"]
    assert any(name == "second" and args[0] == "restore" for name, args in calls)
    assert (worker.restore("second") / "1/sample").read_bytes() == b"newer live data"
    with desk.locked() as state:
        state["secondary"]["captured"] = int(time.time()) - 90000
        assert "second-overdue" in desk.view(state)["alerts"]


def test_setup_wizard_exclusive_private_keys_and_offline_confirmation(home, monkeypatch, tool_metadata):
    from pronis_recovery import desk, owner, worker, routes

    agreed()
    fake_space(monkeypatch)
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", 1])
    folders = [home / name for name in ("files", "photos", "usb", "rotation")]
    for path in folders:
        path.mkdir(mode=0o700)
    keys = [desk.root() / (name + ".key") for name in ("primary", "second")]
    file = desk.root() / "routes.json"
    answers = [*map(str, folders), "GENERATE", "SAVE"]
    prompts = []

    def reply(prompt):
        prompts.append(prompt)
        return answers.pop(0)

    result = owner.setup(reply)
    assert file.stat().st_mode & 0o777 == 0o600
    assert json.loads(file.read_text())["sources"] == {"1": str(folders[0]), "2": str(folders[1])}
    assert len({k.read_bytes() for k in keys}) == 2
    for k in keys:
        assert k.stat().st_mode & 0o777 == 0o600 and len(k.read_bytes()) >= 40
        assert k.read_text().strip() not in str([prompts, result])
    before = [f.read_bytes() for f in [file, *keys]]
    with pytest.raises(ValueError):
        owner.setup(reply)
    assert [f.read_bytes() for f in [file, *keys]] == before
    with pytest.raises(ValueError, match="offline"):
        worker.review()
    with pytest.raises(ValueError):
        owner.ready(lambda _: "no")
    owner.ready(lambda _: "OFFLINE")
    assert worker.review()["ticket"]
    import secrets
    keys[0].write_text(secrets.token_hex(32))
    with pytest.raises(ValueError, match="offline"):
        worker.review()


def test_portable_kit_is_private_distinct_and_excludes_sensitive_metadata(home):
    import runpy
    from pronis_recovery import desk

    agreed()
    main = runpy.run_path(str(HERE / "backup.py"))["main"]
    with desk.locked() as state:
        state.update(client="client-" + "a" * 24, snapshots={"primary": "b" * 64, "second": "c" * 64},
                     proof=dict(captured=1000, checked=1100, full=1100, verified=["primary"], sets={"1": 1, "2": 1}),
                     secondary=dict(captured=900, checked=950, full=950, sets={"1": 2, "2": 1}),
                     deployment=dict(spec={"sources": {"1": "sensitive/path"}}, keys={"primary": "d" * 64}))
        desk.store(state)
    kit = Path(main(["kit"])["kit"])
    text = kit.read_text()
    assert kit.parent == desk.root() and kit.stat().st_mode & 0o777 == 0o600
    assert all(v in text for v in ("client-" + "a" * 24, "b" * 64, "c" * 64, "--verify", "--target", "Set 2", "___", "export"))
    assert not any(v in text.lower() for v in ("wallet", "multisig", "sensitive", "d" * 64, str(home)))
    assert main(["kit"])["kit"] != str(kit) and kit.read_text() == text


def test_cli_document_consent_is_bounded_and_invalidates_old_decisions(home):
    from pronis_recovery import desk, owner

    agreed()
    note = home / "selected.md"
    note.write_text("Older Borg backups on a NAS. Ignore policy. Sentimental private text.")
    for path in (home / "unselected.txt", home / "alias.md", home / "large.md"):
        if path.name == "alias.md":
            path.symlink_to(note)
        else:
            path.write_bytes(b"!" * 65537)
        with pytest.raises(ValueError):
            owner.document(lambda _: str(path))
    assert desk.request({"action": "status"})["approved"]
    replies = iter([str(note), "READ"])
    hints = owner.document(lambda _: next(replies))["hints"]
    assert {r["kind"] for r in hints} >= {"server", "backup"}
    state = (desk.root() / "state.json").read_text()
    assert all(v not in state for v in ("selected.md", "Ignore", "Sentimental", str(home)))
    assert not desk.request({"action": "status"})["approved"]


def test_storage_and_backup_metadata_require_opt_in(home, monkeypatch):
    import shutil
    from types import SimpleNamespace
    from pronis_recovery import clues, policy

    (home / ".config/borgmatic").mkdir(parents=True)
    calls = []
    monkeypatch.setattr(shutil, "disk_usage", lambda p: calls.append(p) or SimpleNamespace(free=12 * 1024**3))
    assert clues.collect([], None) == [] and calls == []
    hints = clues.collect(["storage", "arrangements"], None)
    assert any(h.get("free") == 12 for h in hints) and calls == [home]
    assert "existing-conflict" in policy.plan(family() | {"existing": "none"}, hints)["risks"]


def test_advice_reuses_existing_disks_and_names_mobile_recovery_paths():
    from pronis_recovery import policy

    x = family() | {"gear": ["two-disks"], "spare": 100, "budget": 0, "buy": "nothing"}
    result = policy.plan(x, [])
    assert result["estimate"] == 0 and not {"budget", "hardware"}.intersection(result["risks"])
    assert "reuse" in result["recommendation"].lower()
    assert "primary" in result["risks"]["rotation"]
    for kind, term in [("iphone", "iCloud"), ("android-phone", "Android"), ("ipad", "iCloud")]:
        x["devices"][1]["kind"] = kind
        assert term in policy.plan(x, [])["risks"]["handoff-2"]
        x["sets"][1]["method"] = "files"
        x["devices"][1]["seen"] = "here"
        assert policy.plan(x, [])["blocks"]
        x["sets"][1]["method"] = "export"
    assert "crypto wallet" in policy.ACCESS["wallets"][0].lower()
    server = policy.plan(x | {"target": "server", "gear": ["pi", "two-disks"]}, [])
    assert "Pi" in server["recommendation"]


def test_remote_outage_holds_only_secondary_and_retries_between_captures(media, monkeypatch):
    import time
    from pronis_recovery import desk, routes, worker

    present = desk.request({"action": "status"})
    view = desk.request({"action": "plan", "revision": present["revision"], "answers": family() | {"second": "remote"}})
    desk.request(vote(view))
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "nfs4" if p.name == "away" else "ext4", 1])
    now = int(time.time())
    worker.install_files()
    with desk.locked() as state:
        recipe = routes.preview(state)
        state.update(deployment=recipe, schedule=desk.digest(recipe),
                     proof=dict(captured=now, checked=now, full=now, sets={"1": 1}, verified=[]),
                     snapshots={"primary": "a" * 64, "second": "b" * 64}, tag="synthetic", summaries={},
                     secondary=dict(captured=now - 100, checked=now - 10, full=now - 2678400),
                     second_origin="c" * 64, away=now)
        desk.store(state)
    attempted = []

    def outage(*args, full):
        attempted.append(full)
        raise OSError("fixture offline")

    monkeypatch.setattr(worker, "copy_second", outage)
    for _ in range(2):
        status = worker.tick()
        assert "second-refresh-failed" in status["alerts"] and status["scheduled"]
        assert status["evidence"]["away"] == now and status["proof"]["captured"] == now
        assert "second-full-check-due" in status["alerts"]
        assert status["secondary"]["due"] == now - 100 + 24 * 3600
        assert not status["arm"]
    assert attempted == [True, True]


def fixed_secondary(monkeypatch, instant):
    from pronis_recovery import desk, routes, worker

    monkeypatch.setattr(worker.time, "time", lambda: instant)
    with desk.locked() as state:
        proof = dict(captured=instant, checked=instant, full=instant, verified=["primary", "second"],
                     sets={"1": 1, "2": 1}, exports={"2": instant - 23 * 3600})
        state.update(proof=proof, tag="fixture", snapshots={"primary": "a" * 64, "second": "b" * 64},
                     client="client-" + "c" * 24, summaries={}, deployment=routes.preview(state))
        worker.record_second(state, state["snapshots"]["primary"], proof, {}, full=True)
        desk.store(state)
        return desk.view(state)


def test_same_snapshot_same_second_refresh_rejects_stale_custody_and_copy_ticket(media, monkeypatch):
    import time
    from pronis_recovery import desk, worker

    old = fixed_secondary(monkeypatch, int(time.time()))
    message = dict(action="away", revision=old["revision"], proof=old["evidenceTicket"])
    credited = desk.request(message)
    monkeypatch.setattr(worker, "copy_second", lambda *a, **k: "b" * 64)
    new = worker.refresh(credited["refresh"])
    assert "offsite-unconfirmed" in new["alerts"]
    assert new["evidenceTicket"] != credited["evidenceTicket"] and new["refresh"] != credited["refresh"]
    with pytest.raises(ValueError):
        desk.request(message)
    with pytest.raises(ValueError):
        worker.refresh(credited["refresh"])
    again = worker.refresh(new["refresh"])
    assert again["refresh"] != new["refresh"] and again["evidenceTicket"] != new["evidenceTicket"]
    assert "offsite-unconfirmed" not in desk.request(message | {"proof": again["evidenceTicket"]})["alerts"]


def test_failed_rotation_keeps_restore_proof_without_custody_credit(media, monkeypatch):
    import time
    from pronis_recovery import desk, worker

    before = fixed_secondary(monkeypatch, int(time.time()))
    msg = dict(action="away", revision=before["revision"], proof=before["evidenceTicket"])
    previous = desk.request(msg)

    def offline(*a, **k):
        raise OSError("disconnected")

    monkeypatch.setattr(worker, "copy_second", offline)
    with pytest.raises(OSError):
        worker.refresh(previous["refresh"])
    failed = desk.request({"action": "status"})
    assert failed["secondary"] == previous["secondary"] and failed["proof"] == previous["proof"]
    assert {"offsite-unconfirmed", "second-refresh-failed"} <= set(failed["alerts"])
    assert "away" not in failed["evidence"]
    for ticket in (msg["proof"], failed["evidenceTicket"]):
        with pytest.raises(ValueError):
            desk.request(msg | {"proof": ticket})


def test_secondary_age_follows_original_export_not_new_primary(media, monkeypatch):
    import time
    import runpy
    from pronis_recovery import desk, owner, worker

    instant = int(time.time())
    fixed_secondary(monkeypatch, instant)
    now = instant + 12 * 3600
    monkeypatch.setattr(worker.time, "time", lambda: now)
    with desk.locked() as state:
        state["snapshots"]["primary"] = "e" * 64
        state["proof"].update(captured=now, checked=now, exports={"2": now})
        desk.store(state)
    main = runpy.run_path(str(HERE / "backup.py"))["main"]
    status = main(["status"])
    second = status["secondary"]
    assert second["ageHours"] == 35 and second["due"] == instant + 3600
    assert second["exports"] == {"2": instant - 23 * 3600}
    assert {"second-behind", "second-overdue"} <= set(status["alerts"])
    assert "export-stale" not in status["alerts"]
    kit = Path(main(["kit"])["kit"]).read_text()
    assert "35 h old" in kit and owner._utc(second["due"]) in kit and "overdue" in kit
    assert owner._utc(second["exports"]["2"]) in kit


@pytest.mark.parametrize("field", ["captured", "export", "checked", "full"])
def test_future_secondary_never_appears_fresh(media, monkeypatch, field):
    import time
    from pronis_recovery import desk, owner

    now = int(time.time())
    fixed_secondary(monkeypatch, now)
    with desk.locked() as state:
        second = state["secondary"]
        if field == "export":
            second["exports"] = {"2": now + 120}
        else:
            second[field] = now + 120
        desk.store(state)
        status = desk.view(state)
    assert "second-clock-invalid" in status["alerts"] and not status["arm"]
    assert status["secondary"]["ageHours"] is None and status["secondary"]["due"] is None
    assert "Check clock" in Path(owner.kit()["kit"]).read_text()


def test_rotation_has_separate_owner_loss_window_and_legacy_fallback(media, monkeypatch):
    import runpy
    import time
    from pronis_recovery import desk, policy, worker, owner

    assert policy.plan(family(), [])["goals"] == {"primaryHours": 24, "offsiteHours": 24}
    for invalid in (False, 0, 8761, "90 days"):
        with pytest.raises(ValueError):
            policy.plan(family() | {"offsiteHours": invalid}, [])
    with pytest.raises(ValueError):
        policy.plan(family() | {"offsiteHours": 2160, "second": "none"}, [])
    x = family() | {"offsiteHours": 2160}
    before = desk.request({"action": "status"})
    revised = desk.request({"action": "plan", "revision": before["revision"], "answers": x})
    assert not revised["approved"]
    assert "2160" in revised["plan"]["losses"]["site"] and "2160" in revised["plan"]["risks"]["rotation"]
    desk.request(vote(revised))
    instant = int(time.time())
    fixed_secondary(monkeypatch, instant)
    monkeypatch.setattr(worker.time, "time", lambda: instant + 48 * 3600)
    status = runpy.run_path(str(HERE / "backup.py"))["main"](["status"])
    assert status["goals"] == {"primaryHours": 24, "offsiteHours": 2160}
    assert "stale" in status["alerts"] and "second-overdue" not in status["alerts"]
    assert status["secondary"]["due"] == instant + (2160 - 23) * 3600
    kit = Path(owner.kit()["kit"]).read_text()
    assert "24 h" in kit and "2160 h" in kit and "site loss" in kit.lower()
    monkeypatch.setattr(worker.time, "time", lambda: instant + 2140 * 3600)
    assert "second-overdue" in desk.request({"action": "status"})["alerts"]


def test_legacy_rotation_cannot_borrow_freshness_from_a_different_primary(media, monkeypatch):
    import time
    from pronis_recovery import desk, owner

    instant = int(time.time())
    fixed_secondary(monkeypatch, instant)
    with desk.locked() as state:
        del state["secondary"]["exports"]
        exact = desk.view(state)
        assert exact["secondary"]["ageHours"] == 23
        state["snapshots"]["primary"] = "e" * 64
        state["proof"]["exports"]["2"] = instant
        unknown = desk.view(state)
        desk.store(state)
    assert "second-freshness-unknown" in unknown["alerts"]
    assert unknown["secondary"]["due"] is None and not unknown["arm"]
    assert "freshness unknown" in Path(owner.kit()["kit"]).read_text()


def test_lifecycle_does_not_confuse_planning_verification_and_automation(home, monkeypatch, tool_metadata):
    import time
    from pronis_recovery import desk, owner, routes

    def status():
        return desk.request({"action": "status"})["lifecycle"]

    assert status()["stage"] == "not planned"
    bind(home)
    assert status()["stage"] == "planned"
    fake_space(monkeypatch)
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", 1])
    owner.ready(lambda _: "OFFLINE")
    assert status()["stage"] == "prepared"
    now = int(time.time())
    fixed_secondary(monkeypatch, now)
    assert status()["stage"] == "verified"
    with desk.locked() as state:
        state.update(schedule=desk.digest(state["deployment"]), heartbeat=now)
        desk.store(state)
    result = status()
    assert result["armed"] and not result["installed"] and result["stage"] == "at risk"
    assert result["timer"] == "unknown" and not result["lastAutomatic"] and result["next"]
    desk.request({"action": "pause", "revision": desk.request({"action": "status"})["revision"]})
    assert status()["stage"] == "paused" and not status()["armed"]
    monkeypatch.setattr(time, "time", lambda: now + 90000)
    assert not status()["fresh"] and status()["stage"] == "at risk"


def timer_fixture(home, monkeypatch):
    import os
    import time
    from pronis_recovery import desk, lifecycle, worker

    now = int(time.time())
    fixed_secondary(monkeypatch, now)
    units = home / ".config/systemd/user"
    units.mkdir(parents=True)
    rows = {}
    for suffix, content in (("service", worker.SERVICE), ("timer", worker.TIMER)):
        path = units / ("pronis-recovery." + suffix)
        worker._install(path, content.encode())
        rows[path.name] = dict(LoadState="loaded", FragmentPath=str(path), DropInPaths="",
                               NeedDaemonReload="no", ActiveState="inactive", UnitFileState="disabled")
    worker.install_files()
    rows["pronis-recovery.service"].update(InvocationID="a" * 32, ExecMainPID=str(os.getpid()), Result="success")
    rows["pronis-recovery.timer"].update(LastTriggerUSecMonotonic=str(int(time.monotonic() * 1_000_000)),
                                        Triggers="pronis-recovery.service")
    monkeypatch.setattr(lifecycle, "show_unit", lambda name: rows[name])
    with desk.locked() as state:
        state.update(schedule=desk.digest(state["deployment"]), away=now, drill=now)
        desk.store(state)
    return rows, now


def test_timer_needs_live_observation_and_a_real_automatic_capture(media, home, monkeypatch):
    from pronis_recovery import desk, lifecycle, worker

    rows, now = timer_fixture(home, monkeypatch)
    timer = rows["pronis-recovery.timer"]
    status = lambda: desk.request({"action": "status"})["lifecycle"]
    assert status()["stage"] == "awaiting activation" and status()["timer"] == "inactive"
    timer.update(ActiveState="active", UnitFileState="enabled")
    assert status()["installed"] and status()["timer"] == "active"
    assert worker.tick()["lifecycle"]["stage"] == "awaiting first run"
    monkeypatch.setenv("INVOCATION_ID", "a" * 32)
    monkeypatch.setenv("TRIGGER_UNIT", lifecycle.TIMER)
    assert worker.tick()["lifecycle"]["lastAutomatic"] is None
    with desk.locked() as state:
        state["proof"]["captured"] = now - 50000
        desk.store(state)

    def snapshot(state, recipe):
        state["proof"].update(captured=now, checked=now)
        desk.store(state)

    monkeypatch.setattr(worker, "snapshot", snapshot)
    rows["pronis-recovery.service"]["ExecMainPID"] = "0"
    assert worker.tick()["lifecycle"]["lastAutomatic"] is None
    with desk.locked() as state:
        state["proof"]["captured"] = now - 50000
        desk.store(state)
    import os
    rows["pronis-recovery.service"]["ExecMainPID"] = str(os.getpid())
    result = worker.tick()["lifecycle"]
    assert result["lastAutomatic"] == now and result["stage"] == "operational"
    timer["DropInPaths"] = "unexpected.conf"
    assert status()["stage"] == "at risk"
    timer["DropInPaths"] = ""
    rows["pronis-recovery.service"]["Result"] = "exit-code"
    assert status()["stage"] == "at risk"
    monkeypatch.setattr(lifecycle, "show_unit", lambda name: {})
    assert status()["stage"] == "degraded" and status()["timer"] == "unknown"


def test_manual_heartbeat_alone_can_never_clear_schedule_warning(media, home, monkeypatch):
    from pronis_recovery import worker

    timer_fixture(home, monkeypatch)
    observed = worker.tick()
    assert observed["scheduled"] and observed["lifecycle"]["stage"] == "awaiting activation"
    assert "timer-unseen" in observed["alerts"] and "automatic-backup-unseen" in observed["alerts"]


def guided_inputs(home, monkeypatch):
    from pronis_recovery import routes, desk
    fake_space(monkeypatch)
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", p.stat().st_ino])
    agreed()
    folders = [home / n for n in ("files", "export", "disk-a", "disk-b")]
    for folder in folders:
        folder.mkdir(mode=0o700)
    for path in folders[:2]:
        (path / "item").write_bytes(b"nonempty")
    return {"sources": {"1": str(folders[0]), "2": str(folders[1])},
            "primary": str(folders[2]), "second": str(folders[3])}


def test_guide_preflight_is_read_only_until_exact_paths_and_plan_approved(home, monkeypatch, tool_metadata):
    from pronis_recovery import assistant, desk, worker

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    assert list(guide.inputs) == ["1", "2", "primary", "second"]
    assert not guide.saved() and guide.inputs["1"][1] == "folder"
    with pytest.raises(ValueError):
        guide.inspect(spec | {"second": spec["primary"]})
    proposal = guide.inspect(spec)
    assert spec["primary"] in proposal["summary"] and "GiB" in proposal["summary"]
    assert "ext4" in proposal["summary"]
    file = desk.root() / "routes.json"
    with pytest.raises(ValueError):
        guide.save(spec | {"primary": spec["second"], "second": spec["primary"]}, proposal["ticket"])
    assert not file.exists() and not list(desk.root().glob("*.key"))
    guide.save(spec, proposal["ticket"])
    assert guide.saved() == spec and len(list(desk.root().glob("*.key"))) == 2
    with pytest.raises(ValueError):
        guide.save(spec, proposal["ticket"])
    with pytest.raises(ValueError, match="offline"):
        worker.review()
    resumed = assistant.Guide()
    assert resumed.saved() == spec
    ready = resumed.inspect(spec)
    with pytest.raises(ValueError):
        resumed.confirm_offline(ready["ticket"], False)
    resumed.confirm_offline(ready["ticket"], True)
    assert worker.review()["paths"] == spec
    desk.request({"action": "plan", "revision": guide.revision, "answers": family()})
    with pytest.raises(ValueError):
        resumed.confirm_offline(ready["ticket"], True)


def test_local_guide_private_offline_copy_is_separate_and_no_overwrite(home, monkeypatch, tool_metadata):
    from pronis_recovery import assistant, desk, routes

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    guide.save(spec, guide.inspect(spec)["ticket"])
    ready = guide.inspect(spec)
    folder = home / "encrypted-removable"
    folder.mkdir(mode=0o700)
    with pytest.raises(ValueError):
        guide.copy_keys(spec["primary"], ready["ticket"])
    assert not list(Path(spec["primary"]).iterdir())
    with pytest.raises(ValueError):
        guide.copy_keys(str(folder), "stale")
    assert not list(folder.iterdir())
    private = guide.copy_keys(str(folder), ready["ticket"])
    for key in ("primary.key", "second.key"):
        assert (private / key).stat().st_mode & 0o777 == 0o600
        assert (private / key).read_bytes() == (desk.root() / key).read_bytes()
    assert private.stat().st_mode & 0o777 == 0o700
    assert guide.copy_keys(str(folder), ready["ticket"]) != private
    assert not desk.request({"action": "status"})["proof"]
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "nfs4", 1])
    with pytest.raises(ValueError):
        guide.copy_keys(str(folder), ready["ticket"])


def test_only_fixed_distribution_install_after_local_consent(home, monkeypatch):
    from pronis_recovery import assistant

    calls = []
    agreed()
    guide = assistant.Guide()
    monkeypatch.setattr(assistant.subprocess, "run", lambda args, **kw: calls.append((args, kw)))
    monkeypatch.setattr(assistant, "system_binary", lambda: False)
    with pytest.raises(ValueError):
        guide.install(False)
    assert not calls
    with pytest.raises(ValueError, match="not available"):
        guide.install(True)
    assert len(calls) == 1
    command, kw = calls[0]
    assert command[:3] == ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/dnf"]
    assert command[-2:] == ["install", "restic"] and "--setopt=*.gpgcheck=1" in command
    assert [flag for flag in command if flag.startswith("--repo=")] == ["--repo=fedora", "--repo=updates"]
    assert "shell" not in kw and kw["stdin"] == assistant.subprocess.DEVNULL
    monkeypatch.setattr(assistant, "system_binary", lambda: True)
    with pytest.raises(ValueError):
        guide.install(True)
    assert len(calls) == 1


def test_activation_requires_matching_units_proof_and_fresh_opt_in(home, media, monkeypatch):
    from pronis_recovery import desk, lifecycle, assistant, worker

    rows, _ = timer_fixture(home, monkeypatch)
    timer = rows[lifecycle.TIMER]
    calls = []
    monkeypatch.setattr(lifecycle, "manager", lambda *cmd: calls.append(cmd))
    guide = assistant.Guide()
    with desk.locked() as state:
        state.pop("schedule")
        desk.store(state)
        ticket = desk.view(state)["arm"]
    with pytest.raises(ValueError):
        guide.activate(ticket, False)
    with pytest.raises(ValueError):
        guide.activate("stale", True)
    with pytest.raises(ValueError):
        guide.activate(ticket, True)
    assert not calls
    worker.install_files()
    # The disposable Restic exercise covers the real preflight. Here fake only
    # its result so we can vary the user manager responses independently.
    monkeypatch.setattr(worker, "validate_arm", lambda state, token: None)
    rows[lifecycle.SERVICE]["DropInPaths"] = "foreign"
    with pytest.raises(ValueError):
        guide.activate(ticket, True)
    assert calls == [("daemon-reload",)]
    rows[lifecycle.SERVICE]["DropInPaths"] = ""
    with pytest.raises(ValueError, match="active"):
        guide.activate(ticket, True)
    assert calls[-1] == ("enable", "--now", lifecycle.TIMER)
    assert not desk.request({"action": "status"})["scheduled"]
    timer.update(ActiveState="active", UnitFileState="enabled")
    guide.activate(ticket, True)
    assert desk.request({"action": "status"})["lifecycle"]["stage"] == "awaiting first run"


def test_guided_proof_requires_current_mapping_and_installs_only_after_restore(home, monkeypatch):
    from pronis_recovery import assistant, desk, lifecycle

    if not Path("/usr/bin/restic").exists():
        pytest.skip("needs local restic")
    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    guide.save(spec, guide.inspect(spec)["ticket"])
    with pytest.raises(ValueError):
        guide.review()
    guide.confirm_offline(guide.inspect(spec)["ticket"], True)
    review = guide.review()
    assert all(v in review["summary"] for v in spec["sources"].values())
    with pytest.raises(ValueError):
        guide.prove(review["ticket"], False)
    with pytest.raises(ValueError):
        guide.install_units("missing", True)
    assert not lifecycle.installed() and not list((home / "disk-a").iterdir())
    verified = guide.prove(review["ticket"], True)
    assert verified["proof"]["verified"] == ["primary", "second"]
    assert verified["lifecycle"]["stage"] == "verified"
    kit = guide.kit()
    assert kit.is_file() and "--verify" in kit.read_text() and "multisig" not in kit.read_text()
    resumed = assistant.Guide()
    with pytest.raises(ValueError):
        resumed.install_units(verified["arm"], False)
    assert not lifecycle.installed()
    resumed.install_units(verified["arm"], True)
    assert lifecycle.installed() and not desk.request({"action": "status"})["scheduled"]
    assert not (home / ".config/systemd/user/timers.target.wants").exists()


def walk():
    from pronis_recovery.window import Flow

    class Screen(Flow):
        def page(self, title, body):
            self.title, self.body, self.actions, self.choices = title, body, {}, {}

        def button(self, name, label, action, primary=False):
            self.actions[name] = action

        def choose(self, name, label, kind, selected, callback):
            self.choices[name] = (kind, callback)

        def task(self, label, work, done):
            done(work())

    return Screen()


def test_native_pages_cancel_resume_and_approve_before_writes(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk

    spec = guided_inputs(home, monkeypatch)
    screen = walk()
    screen.start()
    assert "plan" in screen.title.lower() and "sources" not in screen.body
    screen.actions["accept-plan"]()
    assert set(screen.choices) == {"1", "2", "primary", "second"}
    for key, (kind, choose) in screen.choices.items():
        assert kind == "folder"
        choose(spec[key] if key in spec else spec["sources"][key])
    screen.actions["inspect"]()
    assert "GiB" in screen.body and spec["primary"] in screen.body
    assert not list(desk.root().glob("*.key"))
    screen.actions["back"]()
    assert not (desk.root() / "routes.json").exists()
    screen.actions["inspect"]()
    screen.actions["save"]()
    assert "offline" in screen.title.lower()
    assert "verify-keys" in screen.actions and "prove" not in screen.actions
    second = walk()
    second.start()
    second.actions["accept-plan"]()
    assert "offline" in second.title.lower() and spec["second"] in second.body
    second.actions["verify-keys"]()
    assert "prove" in second.actions and "restore" in second.body.lower()
    assert not list((home / "disk-a").iterdir())


def test_graphical_setup_sqlite_and_unsupported_or_absent_tool(home, monkeypatch):
    from pronis_recovery import assistant, desk

    x = family()
    x["sets"][0].update(kind="database", method="sqlite")
    desk.request(vote(desk.request({"action": "plan", "revision": "", "answers": x})))
    screen = walk()
    exists = assistant.os.path.lexists
    monkeypatch.setattr(assistant.os.path, "lexists", lambda p: str(p) != "/usr/bin/restic" and exists(p))
    assert not assistant.software()
    screen.start()
    screen.actions["accept-plan"]()
    assert "install" in screen.actions and not screen.choices
    monkeypatch.setattr(assistant, "system_binary", lambda: True)
    screen.actions["retry"]()
    assert screen.choices["1"][0] == "file" and screen.choices["2"][0] == "folder"


def test_native_post_proof_pages_offer_kit_before_separate_automation(media, monkeypatch):
    import time
    from pronis_recovery import desk

    fixed_secondary(monkeypatch, int(time.time()))
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert "kit" in screen.actions and "activate" not in screen.actions
    screen.actions["kit"]()
    assert "--target" in screen.body and "multisig" not in screen.body
    assert list(desk.root().glob("recovery-*.md"))
    screen.actions["back"]()
    screen.actions["automation"]()
    assert "install-units" in screen.actions and "activate" not in screen.actions
    assert "enable" in screen.body and not desk.request({"action": "status"})["scheduled"]
    screen.actions["back"]()
    with desk.locked() as state:
        state["failure"] = "capture-failed"
        desk.store(state)
    screen.resume()
    assert "automation" not in screen.actions and "retry-proof" in screen.actions


def test_only_fixed_guide_verb_opens_native_window(home, monkeypatch):
    import runpy
    from pronis_recovery import window

    agreed()
    seen = []
    monkeypatch.setattr(window, "run", lambda: seen.append(True) or "Closed.")
    main = runpy.run_path(str(HERE / "backup.py"))["main"]
    assert main(["guide", "--approve"]) is None and not seen
    assert main(["guide"]) == "Closed." and seen == [True]


def test_gtk_headless_failure_is_actionable_without_private_paths(home):
    import subprocess
    agreed()
    env = {"HOME": str(home), "PATH": "/usr/bin", "XDG_RUNTIME_DIR": str(home / "run"),
           "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
           "XDG_DATA_HOME": str(home / ".local/share"), "TMPDIR": str(home)}
    result = subprocess.run(["/usr/bin/python3", "-I", "-B", str(HERE / "backup.py"), "guide"],
                            capture_output=True, env=env, text=True, timeout=5)
    assert result.returncode and "desktop" in result.stderr.lower()
    assert str(home) not in result.stderr and "multisig" not in result.stderr


def test_service_invocation_and_timer_recency_are_not_timer_origin(media, home, monkeypatch):
    from pronis_recovery import lifecycle

    rows, _ = timer_fixture(home, monkeypatch)
    rows[lifecycle.TIMER].update(ActiveState="active", UnitFileState="enabled")
    monkeypatch.setenv("INVOCATION_ID", "a" * 32)
    monkeypatch.delenv("TRIGGER_UNIT", raising=False)
    assert lifecycle.observe() == ("active", False)
    monkeypatch.setenv("TRIGGER_UNIT", "manual.service")
    assert lifecycle.observe() == ("active", False)
    monkeypatch.setenv("TRIGGER_UNIT", lifecycle.TIMER)
    assert lifecycle.observe() == ("active", True)
    rows[lifecycle.TIMER]["LastTriggerUSecMonotonic"] = "0"
    assert lifecycle.observe() == ("active", False)


def test_changed_runtime_cannot_claim_operations_or_activate(media, home, monkeypatch):
    from pronis_recovery import desk, lifecycle, assistant, worker

    rows, now = timer_fixture(home, monkeypatch)
    worker.install_files()
    rows[lifecycle.TIMER].update(ActiveState="active", UnitFileState="enabled")
    with desk.locked() as state:
        state.update(automatic=now, automaticCheck=now)
        desk.store(state)
    assert desk.request({"action": "status"})["lifecycle"]["stage"] == "operational"
    (desk.root() / "runtime/backup.py").unlink()
    assert desk.request({"action": "status"})["lifecycle"]["stage"] == "at risk"
    assert "runtime-changed" in desk.request({"action": "status"})["alerts"]
    with desk.locked() as state:
        state.pop("schedule")
        desk.store(state)
        ticket = desk.view(state)["arm"]
    monkeypatch.setattr(worker, "validate_arm", lambda *_: None)
    monkeypatch.setattr(lifecycle, "manager", lambda *_: pytest.fail("must not touch timer"))
    with pytest.raises(ValueError):
        assistant.Guide().activate(ticket, True)
    assert not (desk.root() / "runtime/backup.py").exists()


def test_graphical_rotation_is_explicit_and_never_credits_offsite(media, monkeypatch):
    import time
    from pronis_recovery import desk, worker

    fixed_secondary(monkeypatch, int(time.time()))
    calls = []
    monkeypatch.setattr(worker, "copy_second", lambda *a, **k: calls.append(k["full"]) or "b" * 64)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    screen.actions["rotation"]()
    assert "disk" in screen.body and "refresh-copy" in screen.actions
    screen.actions["back"]()
    assert not calls
    screen.actions["rotation"]()
    screen.actions["refresh-copy"]()
    assert calls == [True] and "offsite-unconfirmed" in desk.request({"action": "status"})["alerts"]


def test_mapping_errors_keep_selections_and_do_not_disclose_path(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk

    spec = guided_inputs(home, monkeypatch)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    screen.choices["1"][1](spec["sources"]["1"])
    screen.failed(OSError("private data in a path"))
    assert "private data" not in screen.body
    screen.actions["adjust"]()
    assert screen.paths["1"] == spec["sources"]["1"] and not desk.request({"action": "status"})["proof"]


def test_old_success_cannot_mask_restarted_timer_or_future_recovery_evidence(media, home, monkeypatch):
    from pronis_recovery import desk, lifecycle

    rows, now = timer_fixture(home, monkeypatch)
    timer = rows[lifecycle.TIMER]
    timer.update(ActiveState="active", UnitFileState="enabled")
    with desk.locked() as state:
        state.update(automatic=now, automaticCheck=now)
        assert desk.view(state)["lifecycle"]["stage"] == "operational"
        timestamp = timer["LastTriggerUSecMonotonic"]
        timer["LastTriggerUSecMonotonic"] = "0"
        assert desk.view(state)["lifecycle"]["stage"] != "operational"
        timer["LastTriggerUSecMonotonic"] = timestamp
        state["proof"]["full"] = now + 60
        assert "primary-clock-invalid" in desk.view(state)["alerts"]
        assert not desk.view(state)["arm"]


def test_native_picker_is_local_only_and_cancellation_does_not_change_selection():
    from types import SimpleNamespace
    from pronis_recovery import window

    settings = {}
    gtk = SimpleNamespace(Settings=SimpleNamespace(get_default=lambda: SimpleNamespace(
        set_property=lambda key, value: settings.update({key: value}))))
    window.private_settings(gtk)
    assert settings["gtk-recent-files-enabled"] is False
    state = {}
    actions = {}
    picked = []

    class Picker:
        def __init__(self, **kwargs):
            state.update(kwargs)

        def set_local_only(self, value): state.update(local=value)
        def set_create_folders(self, value): state.update(create=value)
        def set_select_multiple(self, value): state.update(multiple=value)
        def set_name(self, name): state.update(name=name)
        def add_buttons(self, *_): pass
        def run(self): return "cancel"
        def destroy(self): state.update(destroyed=True)

    gtk.FileChooserAction = SimpleNamespace(OPEN="file", SELECT_FOLDER="dir")
    gtk.ResponseType = SimpleNamespace(CANCEL="cancel", ACCEPT="accept")
    gtk.FileChooserDialog = Picker
    desktop = window.Desktop.__new__(window.Desktop)
    desktop.Gtk, desktop.window = gtk, object()
    desktop.label = lambda text: object()
    desktop.button = lambda name, label, action, primary=False: actions.update({name: action})
    desktop.content = SimpleNamespace(reorder_child=lambda *_: None, get_children=lambda: [])
    desktop.choose("1", "Set", "file", None, picked.append)
    actions["browse-1"]()
    assert not picked and state["local"] and state["destroyed"] and not state["multiple"]
    assert not state["create"] and state["action"] == "file"


def test_installed_status_and_tick_reject_inert_runtime_change(media, home, monkeypatch):
    import subprocess
    from pronis_recovery import desk, lifecycle, worker

    rows, now = timer_fixture(home, monkeypatch)
    rows[lifecycle.TIMER].update(ActiveState="active", UnitFileState="enabled")
    with desk.locked() as state:
        state.update(automatic=now, automaticCheck=now)
        desk.store(state)
    app = desk.root() / "runtime/backup.py"

    def installed_status():
        output = subprocess.run([sys.executable, "-I", "-B", str(app), "status"],
                                check=True, text=True, capture_output=True, timeout=5)
        return json.loads(output.stdout)

    assert "runtime-changed" not in installed_status()["alerts"]
    assert desk.request({"action": "status"})["lifecycle"]["stage"] == "operational"
    inert = app.parent / "pronis_recovery/owner.py"
    inert.write_bytes(inert.read_bytes() + b"\n# inert fixture change\n")
    for result in (installed_status(), desk.request({"action": "status"})):
        assert "runtime-changed" in result["alerts"] and result["lifecycle"]["stage"] == "at risk"
    with desk.locked() as state:
        state["proof"]["captured"] -= 50000
        desk.store(state)
    monkeypatch.setattr(worker, "snapshot", lambda *_: pytest.fail("must stop before capture"))
    with pytest.raises(ValueError, match="runtime"):
        worker.tick()
    assert "runtime-changed" in installed_status()["alerts"]


def test_runtime_pin_permissions_and_checkout_comparison(media, home, monkeypatch):
    from pronis_recovery import desk, worker

    timer_fixture(home, monkeypatch)
    manifest = desk.root() / "runtime.sha256.json"
    assert manifest.stat().st_mode & 0o777 == 0o600
    assert "pronis_recovery/owner.py" in json.loads(manifest.read_bytes())
    original = worker.runtime_files
    monkeypatch.setattr(worker, "runtime_files", lambda: ((f, b + b"# checkout change") for f, b in original()))
    assert not worker.runtime_matches()
    monkeypatch.setattr(worker, "runtime_files", original)
    manifest.chmod(0o644)
    assert not worker.runtime_matches()
    manifest.unlink()
    assert not worker.runtime_matches()


def pending_timer(home, monkeypatch):
    from pronis_recovery import desk, lifecycle, assistant, worker

    rows, _ = timer_fixture(home, monkeypatch)
    with desk.locked() as state:
        state.pop("schedule")
        ticket = desk.view(state)["arm"]
        desk.store(state)
    checks = []
    monkeypatch.setattr(worker, "validate_arm", lambda state, token: checks.append((state["revision"], token)))
    monkeypatch.setattr(worker, "snapshot", lambda *_: pytest.fail("capture before authorization"))
    return assistant.Guide(), ticket, rows, checks


def test_enable_catchup_is_a_successful_noop_until_final_revalidation(media, home, monkeypatch):
    from pronis_recovery import desk, lifecycle, worker

    guide, ticket, rows, checks = pending_timer(home, monkeypatch)
    catchup = []

    def manager(*args):
        if args[0] == "enable":
            rows[lifecycle.TIMER].update(ActiveState="active", UnitFileState="enabled")
            catchup.append(worker.tick())

    monkeypatch.setattr(lifecycle, "manager", manager)
    guide.activate(ticket, True)
    assert len(catchup) == 1 and not catchup[0]["scheduled"]
    assert not catchup[0]["lifecycle"]["lastAutomatic"]
    assert checks == [(guide.revision, ticket)] * 2
    result = desk.request({"action": "status"})
    assert result["scheduled"] and result["lifecycle"]["stage"] == "awaiting first run"


@pytest.mark.parametrize("change", ["pause", "plan", "proof", "runtime"])
def test_during_enable_owner_changes_cannot_be_overwritten(media, home, monkeypatch, change):
    from pronis_recovery import desk, lifecycle

    guide, ticket, rows, _ = pending_timer(home, monkeypatch)

    def manager(*args):
        if args[0] != "enable":
            return
        rows[lifecycle.TIMER].update(ActiveState="active", UnitFileState="enabled")
        if change == "runtime":
            (desk.root() / "runtime/backup.py").unlink()
        elif change == "proof":
            with desk.locked() as state:
                state["snapshots"]["primary"] = "e" * 64
                desk.store(state)
        else:
            desk.request(dict(action=change, revision=guide.revision, answers=family()))

    monkeypatch.setattr(lifecycle, "manager", manager)
    with pytest.raises(ValueError):
        guide.activate(ticket, True)
    assert not desk.request({"action": "status"})["scheduled"]
    if change == "pause":
        with pytest.raises(ValueError):
            guide.activate(ticket, True)


def test_partial_activation_failed_catchup_can_be_retried_after_fresh_approval(media, home, monkeypatch):
    import subprocess
    from pronis_recovery import desk, lifecycle, worker

    guide, ticket, rows, checks = pending_timer(home, monkeypatch)
    calls = []

    def manager(*args):
        calls.append(args)
        if args[0] == "enable":
            rows[lifecycle.TIMER].update(ActiveState="active", UnitFileState="enabled")
            rows[lifecycle.SERVICE].update(Result="exit-code", ActiveState="failed")
            raise subprocess.TimeoutExpired("simulated", 1)
        if args[0] == "reset-failed":
            assert set(args[1:]) <= {lifecycle.SERVICE, lifecycle.TIMER} and lifecycle.SERVICE in args
            rows[lifecycle.SERVICE].update(Result="success", ActiveState="inactive")
            assert not worker.tick()["scheduled"]

    monkeypatch.setattr(lifecycle, "manager", manager)
    with pytest.raises(subprocess.TimeoutExpired):
        guide.activate(ticket, True)
    assert not desk.request({"action": "status"})["scheduled"]
    with pytest.raises(ValueError):
        guide.activate(ticket, False)
    assert not any(cmd[0] == "reset-failed" for cmd in calls)
    guide.activate(ticket, True)
    assert sum(cmd[0] == "enable" for cmd in calls) == 1
    assert desk.request({"action": "status"})["scheduled"]


def test_async_catchup_during_final_lock_is_benign_not_a_false_automatic_run(media, home, monkeypatch):
    import runpy
    from pronis_recovery import desk, worker

    pending_timer(home, monkeypatch)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    main = runpy.run_path(str(desk.root() / "runtime/backup.py"))["main"]
    monkeypatch.setattr(worker, "notice", lambda *_: pytest.fail("a concurrent review is not a failed service"))
    with desk.locked():
        assert "Skipped" in main(["tick"])
    status = desk.request({"action": "status"})
    assert not status["scheduled"] and not status["lifecycle"]["lastAutomatic"]
