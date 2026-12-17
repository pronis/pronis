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
    return dict(devices=[dict(kind="computer", owner="mine", seen="here"),
                         dict(kind="phone", owner="mine", seen="away")],
                sets=[dict(device=1, kind="papers", loss="unique", method="files", gib=15),
                      dict(device=2, kind="photos", loss="unique", method="export", gib=10)],
                fallback="offline", existing="sync",
                privacy="self", rpo=24, rto=8, target="local", second="rotation",
                absent="checked", kit="tested", contacts="trusted")


def test_closed_plan_excludes_retired_personal_metadata_and_prices():
    from pronis_recovery import policy, desk

    x = family()
    with pytest.raises(TypeError):
        policy.plan(x, **{"hints": ["untrusted"]})
    result = policy.plan(x)
    assert {"handoff-2", "sync", "rotation", "online"} <= result["risks"].keys()
    assert result["copies"] == 2 and result["required"] == [1, 2]
    assert result["losses"]["site"] != policy.plan(x | {"second": "none"})["losses"]["site"]
    assert not {"estimate", "monthly", "private"}.intersection(result)
    for patch in ({"wallets": ["skip"]}, {"budget": 0}, {"note": "untrusted"}, {"devices": []},
                  {"rto": True}, {"sets": [x["sets"][0] | {"name": "untrusted"}]}):
        with pytest.raises(ValueError) as exc:
            policy.plan(family() | patch)
        assert "untrusted" not in str(exc.value)
    with pytest.raises(ValueError):
        desk.request(dict(action="clues", revision="", consent=[]))
    x["devices"][0]["owner"] = "unknown"
    assert policy.plan(x)["blocks"]
    x["devices"][0]["owner"] = "exclude"
    x["sets"][1]["method"] = "files"
    assert policy.plan(x)["blocks"]
    assert policy.plan(family() | {"second": "provider"})["blocks"]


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
        monkeypatch.setattr(routes, "volume", lambda p: ["same", "ext4", 1])
        with pytest.raises(ValueError, match="independent"):
            routes.preview(state)
        monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", p.name])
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
    def marker(p):
        volume = p.relative_to(home).parts[0]
        return [volume, "ext4", volume]
    monkeypatch.setattr(routes, "volume", marker)
    result = bind(home)
    from pronis_recovery import desk, owner
    with desk.locked() as state:
        owner.attest(state, routes.preview(state))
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
        with desk.locked() as state:
            worker.validate_arm(state, "not the proof")
    native_links(home)
    with desk.locked() as state:
        worker.validate_arm(state, result["arm"])
        worker.authorize(state)
    assert not (desk.root() / "runtime").exists()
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


def test_signed_system_update_preserves_route_but_untrusted_binary_stops(home, monkeypatch):
    import os
    import stat
    from types import SimpleNamespace
    from pronis_recovery import desk, routes

    bind(home)
    fake_space(monkeypatch)
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", p.name])
    tool = Path("/usr/bin/restic")
    metadata = SimpleNamespace(st_uid=0, st_mode=stat.S_IFREG | 0o755, st_ctime_ns=1)
    original = Path.stat
    monkeypatch.setattr(Path, "stat", lambda p, *a, **k: metadata if p == tool else original(p, *a, **k))
    lstat = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda p: metadata if p == tool else lstat(p))
    monkeypatch.setattr(os, "access", lambda p, mode: p == tool)
    with desk.locked() as state:
        recipe = routes.preview(state)
        metadata.st_ctime_ns += 1
        assert routes.preview(state) == recipe
        for uid, mode in ((1000, stat.S_IFREG | 0o755), (0, stat.S_IFREG | 0o777), (0, stat.S_IFLNK | 0o755)):
            metadata.st_uid, metadata.st_mode = uid, mode
            with pytest.raises(ValueError):
                routes.binary()


def test_no_schedule_or_healthy_status_from_approval_alone(home):
    from pronis_recovery import desk, worker

    result = agreed()
    assert "not-proven" in result["alerts"]
    with pytest.raises(ValueError):
        worker.validate_arm({"revision": "", "choices": {}}, result["revision"])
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


def test_handler_is_cockpit_only_private_and_never_uses_inference(home, monkeypatch):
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
    monkeypatch.setattr(surface, "llm", SimpleNamespace(complete=complete, pick=lambda: "", local_name=lambda _: ""), raising=False)
    monkeypatch.setitem(sys.modules, "surface", surface)
    monkeypatch.setitem(sys.modules, "surface.handlers", SimpleNamespace(handles=handles, COCKPIT_ONLY="cockpit"))
    monkeypatch.setitem(sys.modules, "surface.config", SimpleNamespace(SURFACE="surface", token_for=lambda *_: None))
    monkeypatch.delitem(sys.modules, "pronis_recovery.handlers", raising=False)
    importlib.import_module("pronis_recovery.handlers")
    principal, fn = registry["backup.request"]
    assert principal == "cockpit"

    channel = SimpleNamespace(close_code=None)

    async def private(connection, name, produce):
        assert (connection == "one" or connection is channel) and name == "backup.read"
        replies.append(produce())

    gw = SimpleNamespace(private=private, config=SimpleNamespace(tokens={}))

    def ask(action, principal="cockpit"):
        asyncio.run(fn(gw, "one", SimpleNamespace(principal=principal), {"action": action}))

    # Compatibility with an older panel must never send a turn to a model.
    from pronis_recovery import desk
    before = desk.request({"action": "status"})
    facts = {"files": ["phone"], "existing": "sync"}
    packet = dict(type="backup.request", action="interview", mode="own-local", facts=facts, revision="")

    def reply(message, principal="cockpit"):
        asyncio.run(fn(gw, channel, SimpleNamespace(principal=principal), message))
        return replies[-1] if replies else {}

    early = list(replies)
    n = len(replies)
    reply(packet | {"requestId": 1}, "gateway")
    assert len(replies) == n
    assert reply(packet).get("error")
    for key in ("path", "session", "tools", "answers", "approve"):
        assert reply(packet | {"requestId": 2, key: "private-marker"}).get("error")
    manual = reply(packet | {"requestId": 3, "mode": "manual"})
    assert manual["turn"]["topic"] == "upload" and not calls
    unavailable = reply(packet | {"requestId": 4})
    assert unavailable["requestId"] == 4 and not calls
    assert unavailable["turn"] == manual["turn"] | {"mode": "unavailable"}
    for duplicate in (3, 4):
        rejected = reply(packet | {"requestId": duplicate})
        assert rejected.get("error") and rejected.get("requestId") == duplicate and not calls
    channel.close_code = 1000
    assert reply(packet | {"requestId": 5}).get("error") and not calls
    channel.close_code = None
    monkeypatch.setattr(surface.llm, "pick", lambda: "box:other")
    assert reply(packet | {"requestId": 5})["turn"]["mode"] == "unavailable" and not calls
    monkeypatch.setattr(surface.llm, "pick", lambda: "")
    monkeypatch.setattr(surface.llm, "complete", complete)
    assert desk.request({"action": "status"})["revision"] == before["revision"]
    replies[:] = early

    ask("status", "gateway")
    assert replies == []
    ask("summary")
    assert "wallet" not in str(replies[-1]) and "answers" not in replies[-1]
    # The closed panel is on a shared screen: these fields and no others.
    assert set(replies[-1]) == {"summary", "needsReview", "stage", "next", "automatic", "lastAutomatic", "checked", "plan"}
    x = replies[-1]["plan"]
    assert set(x) == {"sets", "gib", "copies", "everyHours"} and all(type(v) in (int, float) and v > 0 for v in x.values())
    headlines = (HERE / "panel.js").read_text().split("const HEADLINES = {")[1].split("};")[0]
    import re
    stages = set(re.findall(r'show\("([^"]+)"', (HERE / "pronis_recovery/lifecycle.py").read_text()))
    assert len(stages) > 5 and all(f'"{stage}":' in headlines for stage in stages)
    ask("status")
    # An older panel can still use the same private handler without a request ID.
    assert replies[-1]["approved"] and not calls and "requestId" not in replies[-1]
    ask("advice")
    assert not calls and "disabled" in replies[-1]["error"]
    ask("execute")
    assert replies[-1]["error"]
    from pronis_recovery import setup
    requests = []
    def enter(connection, packet, number):
        requests.append((connection, packet, number))
        return {"busy": "Starting"}
    monkeypatch.setattr(setup, "request", enter)
    start = {"type": "backup.request", "action": "setup", "step": "begin", "revision": replies[1]["revision"]}
    ask("setup")
    assert replies[-1]["error"] and not requests
    asyncio.run(fn(gw, "one", SimpleNamespace(principal="gateway"), start | {"requestId": 10}))
    assert not requests
    asyncio.run(fn(gw, "one", SimpleNamespace(principal="cockpit"), start | {"requestId": 11}))
    assert requests == [("one", start, 11)] and replies[-1] == {"busy": "Starting", "requestId": 11}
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
    assert replies[-1]["launch"] and "answers" not in replies[-1] and "requestId" not in replies[-1]
    assert replies[-1]["setup"] == "requested" and "GTK" not in replies[-1]["launch"]
    args, kw = launched[0]
    assert args == ["/usr/bin/python3", "-I", "-B", str(HERE / "backup.py"), "guide"]
    assert "RESTIC_PASSWORD" not in kw["env"] and "shell" not in kw
    assert kw["stderr"] == kw["stdout"] == assistant.subprocess.DEVNULL
    asyncio.run(fn(gw, "one", SimpleNamespace(principal="cockpit"), {"action": "status", "requestId": 42}))
    assert replies[-1]["requestId"] == 42 and replies[-1]["setup"] == "running"
    assert not replies[-1]["proof"] and not replies[-1]["scheduled"]
    assert str(home) not in str(replies[-1]) and "BACKUP_PALETTE" not in str(replies[-1])
    with desk.locked():
        asyncio.run(fn(gw, "one", SimpleNamespace(principal="cockpit"), {"action": "status", "requestId": 43}))
        assert replies[-1]["requestId"] == 43 and "error" in replies[-1] and "answers" not in replies[-1]
    asyncio.run(fn(gw, "one", SimpleNamespace(principal="cockpit"), {"action": "status", "requestId": "private-marker"}))
    assert "private-marker" not in str(replies[-1]) and "error" in replies[-1]
    monkeypatch.setattr(assistant, "child", None)


def test_guide_handoff_only_passes_closed_palette_and_process_state(monkeypatch):
    from types import SimpleNamespace
    from pronis_recovery import assistant

    packet = dict(action="launch", revision=agreed()["revision"])
    child = SimpleNamespace(poll=lambda: None)
    launches = []
    monkeypatch.setattr(assistant, "child", None)
    monkeypatch.setattr(assistant.subprocess, "Popen", lambda args, **kw: launches.append((args, kw)) or child)
    monkeypatch.setenv("DISPLAY", ":synthetic")
    monkeypatch.setenv("GTK_THEME", "private-marker")
    for value in ({"theme": "../other"}, {"mode": "auto"}, {"theme": []}, {"mode": False},
                  {"theme": "default", "mode": "light", "css": "*{}"}, {"approve": True}):
        with pytest.raises(ValueError):
            assistant.launch(packet | value)
    assert not launches
    for theme in ("default", "synthwave", "cyberpunk", "pronis"):
        for mode in ("dark", "light"):
            reply = assistant.launch(packet | dict(theme=theme, mode=mode))
            assert reply["setup"] == "requested" and assistant.setup_state() == "running"
            assert (ROOT / "NAME").read_text().strip() + " · Backup & Recovery" in reply["launch"]
            args, kw = launches[-1]
            assert args[-1] == "guide" and kw["env"]["BACKUP_PALETTE"] == f"{theme}:{mode}"
            assert "GTK_THEME" not in kw["env"]
            assert assistant.launch(packet)["setup"] == "running"
            child.poll = lambda: 0
            assert assistant.setup_state() == "closed"
            child.poll = lambda: None
            monkeypatch.setattr(assistant, "child", None)
    assert len(launches) == 8
    assert assistant.setup_state() == "unknown"
    assistant.launch(packet)
    assert launches[-1][1]["env"]["BACKUP_PALETTE"] == "default:dark"
    child.poll = lambda: 1
    assert assistant.setup_state() == "failed"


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
        monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", p.name])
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


def example_conversation():
    """Use actual turn payloads at the JS boundary. No model or socket."""
    from pronis_recovery import interview

    facts = dict(files=["docs", "phone"], existing="sync")
    turns = []
    for key, value in (("upload", "nextcloud"), ("originals", "yes"), ("received", "no"), ("delay", "wifi"),
                       ("drives", "two"), ("offsite", "yes"), ("loss", "hours"), ("restore", "urgent")):
        turn = interview.turn(facts, "manual")
        assert turn["topic"] == key
        turns.append([facts.copy(), turn, turn["choices"][value]])
        facts[key] = value
    turns.append([facts, interview.turn(facts, "manual"), None])
    return turns


def test_panel_private_flow(home):
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("needs node")
    data = dict(view=agreed(), conversation=example_conversation())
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
    assert not got["jobs_files"] and not got["install_scripts"]
    units = {Path(p).name: Path(p).read_text() for p in got["units"]}
    assert set(units) == {"pronis-backup.timer", "pronis-backup.service", "pronis-backup@.service"}
    assert "Persistent=true" in units["pronis-backup.timer"]
    for name in ("pronis-backup.service", "pronis-backup@.service"):
        assert "%h/.local/share/pronis/root/machine/backup/backup.py" in units[name]
        assert "UMask=0077" in units[name] and "runtime/" not in units[name]
    assert " tick" in units["pronis-backup.service"] and " job %i" in units["pronis-backup@.service"]
    assert "pronis-backup@.service" not in addons.startable(got)
    assert got["surface"][0]["handlers"] == ["pronis_recovery.handlers"]
    assert got["panels"][0]["id"] in got["pages"][0]["panels"]
    panel = got["panels"][0]
    assert "backup-desk" in Path(panel["html"]).read_text() and "backup-desk" in Path(panel["css"]).read_text()
    steps = runpy.run_path(got["setup_steps"][0])["steps"](ROOT)
    assert not steps[0]["blocking"] and not steps[0]["ok"]
    assert "no checked backup yet" in steps[0]["detail"]  # the row says why it stays, not only where to go
    guide = Path(got["pages"][0]["file"]).read_text()
    assert all(t in guide for t in ("restic", "--target", "--verify", "routes.json", "pronis-backup.timer",
                                    "back-up-and-restore.md", "restic ls", "older", "partial", "Pause automation"))
    assert "backup.py " not in guide and "independent timer" not in cat["backup"]["description"]
    assert "machine/backup/recovery.md" in (ROOT / "docs/how-to/back-up-and-restore.md").read_text()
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


def test_nonce_job_stops_with_addon_without_starting_the_timer():
    import configparser
    from pronis_recovery import lifecycle

    template = configparser.ConfigParser(interpolation=None)
    template.read(HERE / "units" / lifecycle.JOB)
    unit = template["Unit"]
    assert {"pronis.target", lifecycle.TIMER} <= set(unit["PartOf"].split())
    assert unit["Requisite"] == lifecycle.TIMER and lifecycle.TIMER in unit["After"].split()
    assert not any(key in unit for key in ("Wants", "Requires", "BindsTo"))


def test_vendor_timeout_policy_only_on_trusted_services(media, home, monkeypatch):
    import stat
    from types import SimpleNamespace
    from pronis_recovery import lifecycle

    rows, _ = timer_fixture(home, monkeypatch)
    timer = rows[lifecycle.TIMER]
    timer["ActiveState"] = "active"
    vendor = Path("/usr/lib/systemd/user/service.d/10-timeout-abort.conf")
    content = [b"# Distribution policy\n\n[Service]\nTimeoutStopFailureMode=abort\n"]
    info = SimpleNamespace(st_uid=0, st_mode=stat.S_IFREG | 0o644, st_size=len(content[0]))
    lstat, read = Path.lstat, Path.read_bytes
    monkeypatch.setattr(Path, "lstat", lambda f: info if f == vendor else lstat(f))
    monkeypatch.setattr(Path, "read_bytes", lambda f: content[0] if f == vendor else read(f))
    service = rows[lifecycle.SERVICE]
    service["DropInPaths"] = str(vendor)
    assert lifecycle.observe()[0] == "active"
    for name in (lifecycle.SERVICE, lifecycle.JOB):
        row = rows[name] | {"DropInPaths": str(vendor)}
        assert lifecycle.loaded(name, row)
        for change in (dict(DropInPaths=str(home / vendor.name)), dict(DropInPaths=str(vendor) + " extra"),
                       dict(NeedDaemonReload="yes"), dict(FragmentPath=str(home / name))):
            assert not lifecycle.loaded(name, row | change)
    assert not lifecycle.loaded(lifecycle.TIMER, timer | {"DropInPaths": str(vendor)})
    for uid, mode in ((1000, stat.S_IFREG | 0o644), (0, stat.S_IFREG | 0o664), (0, stat.S_IFLNK | 0o644)):
        info.st_uid, info.st_mode = uid, mode
        assert not lifecycle.loaded(lifecycle.SERVICE, service)
    info.st_uid, info.st_mode = 0, stat.S_IFREG | 0o644
    content[0] += b"ExecStartPost=/unexpected\n"
    assert lifecycle.observe()[0] == "changed"
    content[0] = b"[Service]\nTimeoutStopFailureMode=kill\n"
    assert not lifecycle.loaded(lifecycle.SERVICE, service)


def test_unattended_notice_is_generic_rate_limited_and_resolves(home, monkeypatch):
    from pronis_recovery import worker

    calls = []
    monkeypatch.setattr(worker.subprocess, "run", lambda argv, **_: calls.append(argv))
    monkeypatch.setattr(worker.time, "time", lambda: 100000)
    worker.notice(["second-copy-failed", "private-marker"])
    worker.notice(["second-copy-failed"])
    assert len(calls) == 1 and "second copy" in calls[0][-1].lower()
    assert "private-marker" not in str(calls)
    monkeypatch.setattr(worker.time, "time", lambda: 100000 + 86400)
    worker.notice(["second-copy-failed"])
    assert len(calls) == 2
    worker.notice([])
    worker.notice(["second-copy-failed"])
    assert len(calls) == 3


def test_notice_prioritizes_specific_failures_over_routine_alerts(home, monkeypatch):
    from pronis_recovery import worker

    calls = []
    monkeypatch.setattr(worker.subprocess, "run", lambda argv, **_: calls.append(argv[-1].lower()))
    for code, words in (
        ("capacity", ("space", "free")),
        ("drift", ("reconnect", "original")),
        ("second-refresh-failed", ("second copy", "refresh", "check")),
        ("second-retry-held", ("second copy", "retries", "stopped", "check")),
        ("primary-integrity-or-restore-failed", ("primary", "restore", "failed")),
        ("retry-held", ("primary", "retries", "stopped", "pause")),
    ):
        worker.notice(["private-marker", "owner-drill-due", "stale", "timer-unseen", code])
        assert all(word in calls[-1] for word in words), (code, calls[-1])
    assert len(set(calls)) == 6 and "private-marker" not in str(calls)


@pytest.mark.parametrize("code, action", [("capacity", "free space"), ("drift", "reconnect")])
def test_tick_notifies_persisted_failure_without_journaling_details(media, home, monkeypatch, capsys, code, action):
    import os
    import runpy
    from pronis_recovery import desk, routes, worker

    timer_fixture(home, monkeypatch)
    calls = []
    monkeypatch.setattr(worker.subprocess, "run", lambda argv, **_: calls.append(argv))
    monkeypatch.setattr(sys, "argv", ["backup.py", "tick"])
    monkeypatch.setattr(sys, "path", sys.path.copy())

    def fail(*args, **kwargs):
        error = routes.CapacityError if code == "capacity" else OSError
        raise error(str(home / "private-marker"))

    monkeypatch.setattr(routes, "preview", fail)
    mask = os.umask(0o077)
    try:
        for _ in range(2):
            with pytest.raises(SystemExit) as error:
                runpy.run_path(str(HERE / "backup.py"), run_name="__main__")
            assert "Recovery check failed" in str(error.value)
            assert "private-marker" not in str(error.value)
    finally:
        os.umask(mask)
    with desk.locked() as state:
        assert state["failure"] == code
    assert capsys.readouterr() == ("", "")
    assert len(calls) == 1 and action in calls[0][-1].lower()
    assert "private-marker" not in str(calls) and str(home) not in str(calls)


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

    native_links(Path.home())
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
    monkeypatch.setattr(Path, "read_text", lambda p: mounts if p.name == "mountinfo" else "E:ID_FS_UUID=A\nE:ID_SERIAL=B")
    source, target = routes.volume(home), routes.volume(alias)
    assert source != target and source[0] == target[0]


def test_no_terminal_setup_or_approval_bypass(home):
    import runpy
    from pronis_recovery import desk

    agreed()
    main = runpy.run_path(str(HERE / "backup.py"))["main"]
    for args in (["setup"], ["ready"], ["review"], ["pause"], ["document"], ["arm", "x"],
                 ["prove", "x"], ["restore", "primary"], ["install-restic", "x"], ["refresh", "x"]):
        assert main(args) is None
    assert not desk.request({"action": "status"})["lifecycle"]["paused"]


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
        worker.validate_arm(state, ticket)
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
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", p.name])
    folders = [home / name for name in ("files", "photos", "usb", "rotation")]
    for path in folders:
        path.mkdir(mode=0o700)
    keys = [desk.root() / (name + ".key") for name in ("primary", "second")]
    file = desk.root() / "routes.json"
    from pronis_recovery import assistant
    guide = assistant.Guide()
    spec = {"sources": {"1": str(folders[0]), "2": str(folders[1])},
            "primary": str(folders[2]), "second": str(folders[3])}
    result = guide.inspect(spec)
    guide.save(spec, result["ticket"])
    assert file.stat().st_mode & 0o777 == 0o600
    assert json.loads(file.read_text())["sources"] == {"1": str(folders[0]), "2": str(folders[1])}
    assert len({k.read_bytes() for k in keys}) == 2
    for k in keys:
        assert k.stat().st_mode & 0o777 == 0o600 and len(k.read_bytes()) >= 40
        assert k.read_text().strip() not in str(result)
    before = [f.read_bytes() for f in [file, *keys]]
    with pytest.raises(ValueError):
        guide.save(spec, result["ticket"])
    assert [f.read_bytes() for f in [file, *keys]] == before
    with pytest.raises(ValueError, match="offline"):
        worker.review()
    with pytest.raises(ValueError):
        guide.confirm_offline(guide.inspect(spec)["ticket"], False)
    with desk.locked() as state:
        owner.attest(state, routes.preview(state))
    assert worker.review()["ticket"]
    import secrets
    keys[0].write_text(secrets.token_hex(32))
    with pytest.raises(ValueError, match="offline"):
        worker.review()


def test_portable_kit_is_private_distinct_and_excludes_sensitive_metadata(home):
    from pronis_recovery import desk, owner

    agreed()
    with desk.locked() as state:
        state.update(client="client-" + "a" * 24, snapshots={"primary": "b" * 64, "second": "c" * 64},
                     proof=dict(captured=1000, checked=1100, full=1100, verified=["primary"], sets={"1": 1, "2": 1}),
                     secondary=dict(captured=900, checked=950, full=950, sets={"1": 2, "2": 1}),
                     deployment=dict(spec={"sources": {"1": "sensitive/path"}}, keys={"primary": "d" * 64}))
        desk.store(state)
    kit = Path(owner.kit()["kit"])
    text = kit.read_text()
    assert kit.parent == desk.root() and kit.stat().st_mode & 0o777 == 0o600
    assert all(v in text for v in ("client-" + "a" * 24, "b" * 64, "c" * 64, "--verify", "--target", "Set 2", "___", "export"))
    assert not any(v in text.lower() for v in ("wallet", "multisig", "sensitive", "d" * 64, str(home)))
    assert all(v in text for v in ("REPO=", "KEY=", "primary.key", "second.key", "ID=", "new empty"))
    assert owner.kit()["kit"] != str(kit) and kit.read_text() == text


def test_mobile_recovery_paths():
    from pronis_recovery import policy

    x = family()
    result = policy.plan(x)
    assert "primary" in result["risks"]["rotation"]
    for kind, term in [("iphone", "iCloud"), ("android-phone", "Android"), ("ipad", "iCloud")]:
        x["devices"][1]["kind"] = kind
        assert term in policy.plan(x)["risks"]["handoff-2"]
        x["sets"][1]["method"] = "files"
        x["devices"][1]["seen"] = "here"
        assert policy.plan(x)["blocks"]
        x["sets"][1]["method"] = "export"


def test_remote_outage_holds_only_secondary_and_retries_between_captures(media, monkeypatch):
    import time
    from pronis_recovery import desk, routes, worker

    present = desk.request({"action": "status"})
    view = desk.request({"action": "plan", "revision": present["revision"], "answers": family() | {"second": "remote"}})
    desk.request(vote(view))
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "nfs4" if p.name == "away" else "ext4", p.name])
    now = int(time.time())
    native_links(Path.home())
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
    kit = Path(owner.kit()["kit"]).read_text()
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

    assert policy.plan(family())["goals"] == {"primaryHours": 24, "offsiteHours": 24}
    for invalid in (False, 0, 8761, "90 days"):
        with pytest.raises(ValueError):
            policy.plan(family() | {"offsiteHours": invalid})
    with pytest.raises(ValueError):
        policy.plan(family() | {"offsiteHours": 2160, "second": "none"})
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
    monkeypatch.setattr(routes, "volume", lambda p: [p.name, "ext4", p.name])
    with desk.locked() as state:
        owner.attest(state, routes.preview(state))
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


def native_links(home):
    from pronis_recovery import lifecycle

    root = home / ".local/share/pronis/root"
    root.parent.mkdir(parents=True, exist_ok=True)
    root.symlink_to(ROOT)
    units = home / ".config/systemd/user"
    units.mkdir(parents=True, exist_ok=True)
    rows = {}
    for unit in (HERE / "units").iterdir():
        path = units / unit.name
        path.symlink_to(unit)
        rows[path.name] = dict(LoadState="loaded", FragmentPath=str(unit), DropInPaths="",
                               NeedDaemonReload="no", ActiveState="inactive", UnitFileState="linked")
    return rows


def timer_fixture(home, monkeypatch):
    import os
    import time
    from pronis_recovery import desk, lifecycle, worker

    now = int(time.time())
    fixed_secondary(monkeypatch, now)
    rows = native_links(home)
    rows["pronis-backup.service"].update(InvocationID="a" * 32, ExecMainPID=str(os.getpid()), Result="success")
    rows["pronis-backup.timer"].update(LastTriggerUSecMonotonic=str(int(time.monotonic() * 1_000_000)),
                                        Triggers="pronis-backup.service")
    monkeypatch.setattr(lifecycle, "show_unit", lambda name: rows[name])
    with desk.locked() as state:
        state.update(schedule=desk.digest(state["deployment"]), away=now, drill=now)
        desk.store(state)
    return rows, now


def test_timer_needs_live_observation_and_a_real_automatic_capture(media, home, monkeypatch):
    from pronis_recovery import desk, lifecycle, worker

    rows, now = timer_fixture(home, monkeypatch)
    timer = rows["pronis-backup.timer"]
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
    rows["pronis-backup.service"]["ExecMainPID"] = "0"
    assert worker.tick()["lifecycle"]["lastAutomatic"] is None
    with desk.locked() as state:
        state["proof"]["captured"] = now - 50000
        desk.store(state)
    import os
    rows["pronis-backup.service"]["ExecMainPID"] = str(os.getpid())
    result = worker.tick()["lifecycle"]
    assert result["lastAutomatic"] == now and result["stage"] == "operational"
    timer["DropInPaths"] = "unexpected.conf"
    assert status()["stage"] == "at risk"
    timer["DropInPaths"] = ""
    rows["pronis-backup.service"]["Result"] = "exit-code"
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
    monkeypatch.setattr(routes, "volume", lambda p: [p.relative_to(home).parts[0], "ext4", p.relative_to(home).parts[0]])
    agreed()
    folders = [home / n for n in ("files", "export", "disk-a", "disk-b")]
    for folder in folders:
        folder.mkdir(mode=0o700)
    for path in folders[:2]:
        (path / "item").write_bytes(b"nonempty")
    return {"sources": {"1": str(folders[0]), "2": str(folders[1])},
            "primary": str(folders[2]), "second": str(folders[3])}


def test_similar_sources_remain_distinguishable_and_plan_retains_loss_goal(home):
    from pronis_recovery import desk

    answers = family()
    answers["sets"].append(answers["sets"][1].copy())
    answers["offsiteHours"] = 72
    desk.request(vote(desk.request(dict(action="plan", revision="", answers=answers))))
    screen = walk()
    screen.start()
    rows = screen.groups["What to protect"]
    assert len({row.title for row in rows}) == 3
    assert "Photos" in rows[-1].title and "offsite copy no more than 3 days old" in screen.body
    assert "Aim to keep the primary copy no more than 1 day old" in screen.body


@pytest.mark.parametrize("settings, primary, other", [
    ({"second": "none", "rpo": 1}, "1 hour", "No offsite copy is planned."),
    ({"rpo": 25, "offsiteHours": 168}, "25 hours", "offsite copy no more than 7 days old"),
    ({"second": "remote", "rpo": 1}, "1 hour", "offsite copy no more than 1 hour old"),
])
def test_plan_copy_age_targets_in_plain_language(settings, primary, other):
    from pronis_recovery import desk

    view = desk.request(dict(action="plan", revision="", answers=family() | settings))
    desk.request(vote(view))
    screen = walk()
    screen.start()
    assert f"Aim to keep the primary copy no more than {primary} old" in screen.body
    assert other in screen.body and "Loss goals" not in screen.body


def test_location_review_keeps_duplicate_and_literal_paths_distinct(home, monkeypatch, tool_metadata):
    from pronis_recovery import assistant

    spec = guided_inputs(home, monkeypatch)
    for key in ("primary", "second"):
        folder = Path(spec[key]) / ("Long" * 32) / "Copies <2026> & notes"
        folder.mkdir(parents=True, mode=0o700)
        spec[key] = str(folder)
    guide = assistant.Guide()
    rows = guide.inspect(spec)["locations"]
    assert rows["1"].title == "Documents" and "Computer" in rows["1"].detail
    assert rows["2"].title == "Photos" and "export" in rows["2"].detail.lower()
    assert rows["primary"].title != rows["second"].title
    for key in ("primary", "second"):
        assert rows[key].path == spec[key] and "GiB free" in rows[key].detail
        assert rows[key].filesystem == "ext4" and "ext4" not in rows[key].detail
    assert not guide.saved()


def test_guide_preflight_is_read_only_until_exact_paths_and_plan_approved(home, monkeypatch, tool_metadata):
    from pronis_recovery import assistant, desk, worker

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    assert list(guide.inputs) == ["1", "2", "primary", "second"]
    assert not guide.saved() and guide.inputs["1"].kind == "folder"
    with pytest.raises(ValueError):
        guide.inspect(spec | {"second": spec["primary"]})
    proposal = guide.inspect(spec)
    primary = proposal["locations"]["primary"]
    assert spec["primary"] == primary.path and "GiB" in primary.detail
    assert primary.filesystem == "ext4"
    file = desk.root() / "routes.json"
    with pytest.raises(ValueError):
        guide.save(spec | {"primary": spec["second"], "second": spec["primary"]}, proposal["ticket"])
    assert not file.exists() and not list(desk.root().glob("*.key"))
    guide.save(spec, proposal["ticket"])
    assert guide.saved() == spec and len(list(desk.root().glob("*.key"))) == 2
    with pytest.raises(ValueError):
        guide.save(spec, proposal["ticket"])
    with pytest.raises(ValueError, match="offline") as error:
        worker.review()
    assert "local setup" in str(error.value) and "Use ready" not in str(error.value)
    resumed = assistant.Guide()
    assert resumed.saved() == spec
    ready = resumed.inspect(spec)
    with pytest.raises(ValueError):
        resumed.confirm_offline(ready["ticket"], False)
    resumed.confirm_offline(ready["ticket"], True)
    assert worker.review()["paths"] == spec
    desk.request({"action": "plan", "revision": guide.revision, "answers": family() | {"rpo": 4}})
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
    monkeypatch.setattr(assistant, "software", lambda: False)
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
    monkeypatch.setattr(assistant, "software", lambda: True)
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
    # The disposable Restic exercise covers the real preflight. Here fake only
    # its result so we can vary the user manager responses independently.
    monkeypatch.setattr(worker, "validate_arm", lambda state, token: None)
    rows[lifecycle.SERVICE]["DropInPaths"] = "foreign"
    with pytest.raises(ValueError):
        guide.activate(ticket, True)
    assert not calls
    rows[lifecycle.SERVICE]["DropInPaths"] = ""
    with pytest.raises(ValueError, match="active"):
        guide.activate(ticket, True)
    assert not calls
    assert not desk.request({"action": "status"})["scheduled"]
    timer.update(ActiveState="active", UnitFileState="enabled")
    guide.activate(ticket, True)
    assert desk.request({"action": "status"})["lifecycle"]["stage"] == "awaiting first run"


def simulated_job(home, monkeypatch):
    from pronis_recovery import lifecycle, worker

    native_links(home)
    monkeypatch.setattr(lifecycle, "show_unit", lambda name: dict(LoadState="loaded", DropInPaths="",
                        NeedDaemonReload="no", FragmentPath=str(lifecycle.UNITS / lifecycle.JOB)))
    calls = []

    def start(unit):
        nonce = unit.split("@")[1].split(".")[0]
        calls.append(nonce)
        worker.job(nonce)
        with pytest.raises(ValueError):
            worker.job(nonce)

    monkeypatch.setattr(lifecycle, "start_job", start)
    return calls


def test_guided_proof_requires_current_mapping_and_checks_restore(home, monkeypatch):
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
    assert all(review["locations"][k].path == v for k, v in spec["sources"].items())
    with pytest.raises(ValueError):
        guide.prove(review["ticket"], False)
    with pytest.raises(ValueError):
        guide.activate("missing", True)
    assert not lifecycle.installed() and not list((home / "disk-a").iterdir())
    calls = simulated_job(home, monkeypatch)
    verified = guide.prove(review["ticket"], True)
    assert len(calls) == 1
    assert verified["proof"]["verified"] == ["primary", "second"]
    assert verified["lifecycle"]["stage"] == "verified"
    kit = guide.kit()
    assert kit.is_file() and "--verify" in kit.read_text() and "multisig" not in kit.read_text()
    assert not desk.request({"action": "status"})["scheduled"]
    assert not (home / ".config/systemd/user/timers.target.wants").exists()


def walk():
    from pronis_recovery.window import Flow

    class Screen(Flow):
        def page(self, title, body, *, step=0, icon=None, back=None):
            self.title, self.body, self.actions, self.choices = title, body, {}, {}
            self.step, self.groups, self.primary, self.labels = step, {}, None, {}
            if back:
                self.actions["back"] = back

        def button(self, name, label, action, primary=False):
            if primary:
                assert self.primary is None
                self.primary = name
            self.actions[name] = action
            self.labels[name] = label

        def row(self, group, item, name=None, callback=None):
            self.groups.setdefault(group, []).append(item)
            self.body += "\n" + "\n".join((item.title, item.detail, item.path))
            if callback:
                self.choices[name] = (item.kind, callback)

        def text(self, value):
            self.body += "\n" + value

        def task(self, label, work, done):
            self.work_label = label
            done(work())

    return Screen()


def test_native_pages_cancel_resume_and_approve_before_writes(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk

    guided_inputs(home, monkeypatch)
    screen = walk()
    screen.start()
    assert "plan" in screen.title.lower() and "sources" not in screen.body
    assert screen.step == 1 and screen.primary == "accept-plan"
    assert list(screen.groups) == ["What to protect", "Where copies go"]
    assert "Documents" in screen.body and "Phone" in screen.body and "26 GiB" in screen.body
    assert not any(token in screen.body for token in ("Set 1", "Device 1", "ext4"))
    assert "does not cancel" in screen.body and "backup" in screen.body
    assert not list(desk.root().glob("*.key"))


def test_mapping_rechecks_paths_before_saving(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk

    spec = guided_inputs(home, monkeypatch)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert screen.work_label == "Checking backup status"
    assert screen.primary == "inspect" and screen.step == 2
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
    assert screen.step == 4 and "primary.key" in screen.body and "second.key" in screen.body
    screen.actions["copy-keys"]()
    assert "key-disk" in screen.choices and screen.primary == "export-keys"
    screen.actions["back"]()
    assert not desk.request({"action": "status"})["proof"] and "prove" not in screen.actions
    second = walk()
    second.start()
    second.actions["accept-plan"]()
    assert "offline" in second.title.lower() and spec["second"] in second.body
    second.actions["verify-keys"]()
    assert second.primary == "prove" and "restore" in second.body.lower()
    assert second.step == 5 and spec["primary"] in second.body and spec["sources"]["1"] in second.body
    second.actions["back"]()
    assert "verify-keys" in second.actions
    assert not list((home / "disk-a").iterdir())


def test_legacy_desktop_review_preserves_paths_and_requires_distinct_consent(media, monkeypatch, desktop_preflight):
    from pronis_recovery import desk

    with desk.locked() as state:
        state["legacy"] = True
        desk.store(state)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    screen.actions["verify-keys"]()
    assert screen.primary == "adopt" and "prove" not in screen.actions
    assert media[1]["primary"] in screen.body and "timer" in screen.body
    screen.actions["back"]()
    with desk.locked() as state:
        assert state["legacy"] and not state.get("proof")
    screen.actions["verify-keys"]()
    screen.actions["adopt"]()
    assert "verify-keys" in screen.actions and "activate" not in screen.actions
    with desk.locked() as state:
        assert not state.get("legacy") and not state.get("proof") and not state.get("schedule")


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
    assert screen.primary == "install" and not screen.choices
    assert "system approval" in screen.body and "network" in screen.body
    screen.actions["back"]()
    screen.actions["accept-plan"]()
    monkeypatch.setattr(assistant, "software", lambda: True)
    screen.actions["retry"]()
    assert screen.choices["1"][0] == "file" and screen.choices["2"][0] == "folder"


def test_native_post_proof_pages_offer_kit_before_separate_automation(media, monkeypatch):
    import time
    from pronis_recovery import desk

    fixed_secondary(monkeypatch, int(time.time()))
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert screen.primary == "kit" and "activate" not in screen.actions
    assert "recovery card is a guide" in screen.body and "Practise restoring" in screen.body
    assert "recovery kit" not in screen.body and "app imports" in screen.body
    assert screen.labels["rotation"] == "Update the second disk…"
    assert "restored and compared" in screen.body and "Oldest data" in screen.body
    assert "not enabled" in screen.body.lower() and "storage" in screen.body.lower()
    screen.actions["kit"]()
    assert "--target" in screen.body and "multisig" not in screen.body
    assert "Saved on this computer" in screen.groups
    assert list(desk.root().glob("recovery-*.md"))
    screen.actions["back"]()
    screen.actions["automation"]()
    assert "install-units" not in screen.actions and screen.primary == "activate"
    assert all(media[1][k] in screen.body for k in ("primary", "second"))
    assert all(value in screen.body for value in media[1]["sources"].values())
    assert "15 minutes" in screen.body and not desk.request({"action": "status"})["scheduled"]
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


def test_wizard_desktop_requirements_and_private_picker_documented():
    help_text = (HERE / "recovery.md").read_text()
    for term in ("Set up backups", "Manage backups", "Resume setup", "Cancel setup", "15 minutes",
                 "private dialog", "Open local setup", "Show password file locations",
                 "GTK 4", "libadwaita", "PyGObject", "Drives", "recent", "500", "high contrast",
                 "returns to the foreground", "Update the second disk", "not a restore result"):
        assert term in help_text


def test_guide_palette_is_closed_and_respects_high_contrast():
    from pronis_recovery import window

    def luminance(rgb):
        def linear(channel):
            value = channel / 255
            return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        return sum(weight * linear(c) for weight, c in zip((.2126, .7152, .0722), bytes.fromhex(rgb)))

    def contrast(x, y):
        low, high = sorted([luminance(x), luminance(y)])
        return (high + .05) / (low + .05)

    for theme in ("default", "synthwave", "cyberpunk", "pronis"):
        for mode in ("light", "dark"):
            key = f"{theme}:{mode}"
            colors = window.palette(key, False)
            assert colors is not None
            bg, card, ink, accent = colors
            if key == "default:light":
                assert bg == "eaf3fb"
            if key == "pronis:dark":
                assert accent == "7fd8c8"
            for ground in (bg, card):
                assert contrast(ground, ink) >= 4.5 and contrast(ground, accent) >= 4.5
            assert window.palette(key, True) is None
    for key in (None, "default", "*:light", "cyberpunk:dark; url(file:///private)"):
        assert window.palette(key, False) is None


def test_guide_rejects_old_adwaita_before_window_creation(monkeypatch):
    from types import SimpleNamespace
    from pronis_recovery import window

    versions = {}
    monkeypatch.setenv("DISPLAY", ":synthetic")
    monkeypatch.setitem(sys.modules, "gi", SimpleNamespace(require_version=versions.__setitem__))
    adw = SimpleNamespace(get_minor_version=lambda: 6)
    monkeypatch.setitem(sys.modules, "gi.repository", SimpleNamespace(Gtk=object(), GLib=object(),
                                                                    Pango=object(), Adw=adw))
    with pytest.raises(ValueError, match="libadwaita 1.7"):
        window.toolkit()
    assert versions == {"Gtk": "4.0", "Adw": "1"}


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


def test_setup_shows_every_copy_warning_even_alongside_routine_alerts(media, monkeypatch):
    import time

    view = fixed_secondary(monkeypatch, int(time.time()))
    view["alerts"].extend(["capacity", "second-clock-invalid", "second-freshness-unknown",
                           "full-check-due", "second-full-check-due"])
    screen = walk()
    screen.start()
    screen.result(view)
    primary, second = screen.groups["Latest checks"]
    assert "Primary copy: full restore check due" in primary.detail
    assert "Second copy: full restore check due" in second.detail
    assert "age unknown" in second.detail and "check the clock" in second.detail
    assert "Due " not in second.detail and "Not enough space" in screen.body
    assert "cockpit" in screen.body and "Status" in screen.body


def test_status_does_not_offer_automation_after_a_metadata_only_check(media, monkeypatch):
    import time
    from pronis_recovery import desk

    fixed_secondary(monkeypatch, int(time.time()))
    with desk.locked() as state:
        state["proof"]["verified"] = []
        state["secondary"]["restored"] = False
        desk.store(state)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert screen.body.count("metadata only") == 2
    assert "A restore succeeded" not in screen.body and "automation" not in screen.actions
    assert "restore test" in screen.body and "retry-proof" in screen.actions


def test_rotation_names_missing_sources_before_copying_partial_generation(media, monkeypatch):
    import time
    from pronis_recovery import desk

    fixed_secondary(monkeypatch, int(time.time()))
    with desk.locked() as state:
        state["proof"].update(verified=[], missing=["2"], sets={"1": 1})
        state["second_origin"] = "c" * 64
        desk.store(state)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert "older primary" in screen.body
    screen.actions["rotation"]()
    assert "Photos" in screen.body and "Not included" in screen.groups
    assert "refresh-copy" in screen.actions
    screen.actions["back"]()
    assert desk.request({"action": "status"})["proof"]["missing"] == ["2"]


def test_graphical_rotation_is_explicit_and_never_credits_offsite(media, monkeypatch, home):
    jobs = simulated_job(home, monkeypatch)
    import time
    from pronis_recovery import desk, worker

    fixed_secondary(monkeypatch, int(time.time()))
    calls = []
    monkeypatch.setattr(worker, "copy_second", lambda *a, **k: calls.append(k["full"]) or "b" * 64)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    screen.actions["rotation"]()
    assert "disk" in screen.body and screen.primary == "refresh-copy"
    assert all(media[1][k] in screen.body for k in ("primary", "second"))
    assert "Data from" in screen.groups and "custody" in screen.body
    screen.actions["back"]()
    assert not calls
    screen.actions["rotation"]()
    screen.actions["refresh-copy"]()
    assert len(jobs) == 1 and calls == [True] and "offsite-unconfirmed" in desk.request({"action": "status"})["alerts"]


def test_mapping_errors_keep_selections_and_do_not_disclose_path(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk

    spec = guided_inputs(home, monkeypatch)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    screen.choices["1"][1](spec["sources"]["1"])
    screen.failed(OSError("private data in a path"))
    assert "private data" not in screen.body
    assert screen.primary == "adjust" and "retry" in screen.actions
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


def test_private_picker_lists_one_level_without_links_and_checks_folder_creation(home):
    from pronis_recovery import picker

    nested = home / "Deep <&>"
    nested.mkdir()
    (nested / "only-inside").touch()
    (home / "data.db").touch()
    (home / ".skip").touch()
    (home / "link").symlink_to(nested)
    assert picker.children(home, "folder") == [(False, nested.name)]
    assert picker.children(home, "file") == [(False, nested.name), (True, "data.db")]
    for value in ("", "  ", ".", "..", "../alias", "a/b", "/absolute", "newline\n"):
        assert not picker.valid_name(value)
    assert picker.valid_name("Copies <&> 1")
    assert picker.create_folder(home, "Copies", home.stat()) == home / "Copies"
    assert (home / "Copies").stat().st_mode & 0o777 == 0o700
    with pytest.raises(FileExistsError):
        picker.create_folder(home, "Copies", home.stat())
    with pytest.raises(ValueError):
        picker.create_folder(home / "link", "Copies", nested.stat())
    assert not (nested / "Copies").exists()


def test_new_folder_never_written_into_replacement_of_displayed_parent(home):
    from pronis_recovery import picker

    target = home / "disk"
    target.mkdir()
    shown = target.stat()
    target.rename(home / "gone")
    target.mkdir()
    with pytest.raises(ValueError):
        picker.create_folder(target, "Copies", shown)
    assert not list(target.iterdir())


def test_cancel_during_picker_close_animation_discards_late_acceptance(home):
    from types import SimpleNamespace
    from pronis_recovery import picker

    dialog = picker.Picker.__new__(picker.Picker)
    dialog.desktop = SimpleNamespace(picker=dialog)
    dialog.selection = None
    closing = []
    dialog.dialog = SimpleNamespace(force_close=lambda: closing.append(True))
    dialog.cancel()
    # GTK can send `closed` after idle callbacks. No field or selection should update.
    assert closing and dialog.desktop.picker is dialog
    assert not dialog.finish(str(home), home, True, [])
    assert dialog.selection is None


def test_native_picker_is_local_only_and_cancellation_does_not_change_selection(home, monkeypatch):
    from types import SimpleNamespace
    from pronis_recovery import window, assistant, picker

    settings = {}
    gtk = SimpleNamespace(Settings=SimpleNamespace(get_default=lambda: SimpleNamespace(
        set_property=lambda key, value: settings.update({key: value}))))
    window.private_settings(gtk)
    assert settings["gtk-recent-files-enabled"] is False
    picked = []
    file = home / "a <b> & c"
    file.touch()
    row = assistant.Location("Database", "SQLite file", "folder-symbolic", "file")
    assert picker.local_choice(str(file), row.kind) == file
    for path in (str(home), "relative", "smb://server/file", file.as_uri(), "\n"):
        with pytest.raises(ValueError):
            picker.local_choice(path, row.kind)
    assert picker.local_choice(str(home), "folder") == home
    link = home / "link"
    link.symlink_to(file)
    with pytest.raises(ValueError):
        picker.local_choice(str(link), row.kind)

    class Picker:
        def __init__(self, desktop, name, item, complete):
            self.name, self.item, self.finish = name, item, complete

        def present(self):
            self.visible = True

    monkeypatch.setattr(window, "Picker", Picker)
    desktop = window.Desktop.__new__(window.Desktop)
    desktop.content = object()
    desktop.browse("1", row, picked.append)
    dialog = getattr(desktop, "picker")
    assert dialog.visible and not picked and dialog.name == "1" and dialog.item.kind == "file"
    dialog.finish(None)
    assert desktop.picker is None and not picked
    dialog.finish(str(file))
    assert not picked
    desktop.browse("1", row, picked.append)
    accept = getattr(desktop, "picker")
    accept.finish(str(file))
    accept.finish(str(file))
    assert picked == [str(file)] and desktop.picker is None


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


@pytest.mark.parametrize("change", ["pause", "plan", "proof", "service"])
def test_revoked_authorization_or_failed_service_refuses_activation(media, home, monkeypatch, change):
    from pronis_recovery import desk, lifecycle

    guide, ticket, rows, _ = pending_timer(home, monkeypatch)
    rows[lifecycle.TIMER]["ActiveState"] = "active"
    if change == "service":
        rows[lifecycle.SERVICE]["Result"] = "exit-code"
    elif change == "proof":
        with desk.locked() as state:
            state["snapshots"]["primary"] = "e" * 64
            desk.store(state)
    else:
        desk.request(dict(action=change, revision=guide.revision, answers=family() | {"rpo": 4}))
    with pytest.raises(ValueError):
        guide.activate(ticket, True)
    assert not desk.request({"action": "status"})["scheduled"]
    if change == "service":
        rows[lifecycle.SERVICE]["Result"] = "success"
        guide.activate(ticket, True)
        assert desk.request({"action": "status"})["scheduled"]


def test_async_catchup_during_final_lock_is_benign_not_a_false_automatic_run(media, home, monkeypatch):
    import runpy
    from pronis_recovery import desk, worker

    pending_timer(home, monkeypatch)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    main = runpy.run_path(str(HERE / "backup.py"))["main"]
    monkeypatch.setattr(worker, "notice", lambda *_: pytest.fail("a concurrent review is not a failed service"))
    with desk.locked():
        assert "Skipped" in main(["tick"])
    status = desk.request({"action": "status"})
    assert not status["scheduled"] and not status["lifecycle"]["lastAutomatic"]


@pytest.mark.parametrize("mask", [0o002, 0o022, 0o077])
def test_ordinary_masks_allow_private_group_and_metadata_not_secrets(home, monkeypatch, mask):
    import os
    from pronis_recovery import capture

    old = os.umask(mask)
    try:
        folder = home / "selected"
        folder.mkdir()
        for name in ("photo", ".DS_Store", ".directory", "Thumbs.db"):
            (folder / name).write_bytes(b"data")
        assert capture.take(folder, home / "ok", "files", 24)["count"] == 1
        for name in (".env", "primary.key", "id_rsa", "wallet.dat"):
            item = folder / name
            item.write_bytes(b"synthetic")
            with pytest.raises(ValueError):
                capture.take(folder, home / "reject", "files", 24)
            item.unlink()
        (folder / "photo").chmod(0o666)
        with pytest.raises(ValueError):
            capture.take(folder, home / "unsafe", "files", 24)
    finally:
        os.umask(old)


def test_unchanged_plan_keeps_schedule_edits_remind_until_pause_or_new_activation(media, home, monkeypatch):
    from pronis_recovery import desk, worker

    timer_fixture(home, monkeypatch)
    before = desk.request({"action": "status"})
    message = dict(action="plan", revision=before["revision"], answers=family())
    assert desk.request(message)["scheduled"]
    assert desk.request(vote(before))["proof"] == before["proof"]
    changed = desk.request(message | {"answers": family() | {"rpo": 4}})
    assert not changed["scheduled"] and not changed["proof"] and not changed["approved"]
    assert "automation-interrupted" in desk.request(vote(changed))["alerts"]
    assert "automation-interrupted" in worker.tick()["alerts"]
    paused = desk.request(dict(action="pause", revision=desk.request({"action": "status"})["revision"]))
    assert "automation-interrupted" not in paused["alerts"] and paused["lifecycle"]["paused"]
    assert "automation-interrupted" not in worker.tick()["alerts"]


def test_accepted_single_destination_with_current_drill_is_not_a_failure(home, monkeypatch):
    import time
    from pronis_recovery import desk, lifecycle, worker

    v = desk.request(dict(action="plan", revision="", answers=family() | {"second": "none"}))
    assert "site" in v["plan"]["risks"]
    desk.request(vote(v))
    now = int(time.time())
    monkeypatch.setattr(lifecycle, "installed", lambda: True)
    monkeypatch.setattr(lifecycle, "observe", lambda **kw: ("active", False))
    with desk.locked() as state:
        state.update(proof=dict(captured=now, full=now, checked=now, verified=["primary"],
                                sets={"1": 1, "2": 1}, exports={"2": now}),
                     schedule="fixture", drill=now, automatic=now, automaticCheck=now)
        native_links(Path.home())
        assert desk.view(state)["alerts"] == []
        assert desk.view(state)["lifecycle"]["stage"] == "operational"


def test_notice_has_safe_next_action_and_distinguishes_stale_and_retry(home, monkeypatch):
    from pronis_recovery import worker

    calls = []
    monkeypatch.setattr(worker.subprocess, "run", lambda argv, **_: calls.append(argv[-1]))
    for code in ("export-stale", "worker-failed", "automation-interrupted"):
        worker.notice([code, "private-marker"])
    assert "refresh" in calls[0].lower() and "retry" in calls[1].lower()
    assert "restart" in calls[2].lower() and "private-marker" not in str(calls)


def test_upgrade_retires_legacy_approval_without_exposing_old_interview(home):
    from pronis_recovery import desk

    with desk.locked() as state:
        state.update(answers={"wallets": ["sensitive"]}, revision="old", schedule="old",
                     snapshots={"primary": "a" * 64}, client="client-" + "c" * 24)
        desk.store(state)
    status = desk.request({"action": "status"})
    assert not status["approved"] and not status["scheduled"] and "sensitive" not in str(status)
    assert "automation-interrupted" in status["alerts"]
    with desk.locked() as state:
        assert state["snapshots"] == {"primary": "a" * 64} and "schedule" not in state
    assert desk.request(dict(action="plan", revision=status["revision"], answers=family()))["plan"]


def test_mount_identity_ignores_device_letters_not_replacement_or_remote_alias(home, monkeypatch):
    from pronis_recovery import routes

    mount = ["1 0 8:1 / / rw - ext4 /dev/sda1 rw"]
    attributes = ["E:ID_FS_UUID=fixture-A\nE:ID_SERIAL=one"]
    monkeypatch.setattr(Path, "read_text", lambda p: mount[0] if p.name == "mountinfo" else attributes[0])
    first = routes.volume(home)
    mount[0] = "1 0 8:9 / / rw - ext4 /dev/sdb1 rw"
    assert routes.volume(home) == first
    attributes[0] = "E:ID_FS_UUID=fixture-B\nE:ID_SERIAL=one"
    assert routes.volume(home) != first and routes.volume(home)[0] == first[0]
    attributes[0] = ""
    with pytest.raises(ValueError):
        routes.volume(home)
    mount[0] = "1 0 0:1 / / rw - nfs4 host:/one rw,addr=192.0.2.1"
    a = routes.volume(home)
    mount[0] = "1 0 0:2 / / rw - nfs4 alias:/two rw,addr=192.0.2.1"
    b = routes.volume(home)
    assert a != b and a[0] == b[0]
    mount[0] = mount[0].replace("192.0.2.1", "192.0.2.2")
    assert routes.volume(home)[0] != b[0]
    mount[0] = mount[0].split(",")[0]
    with pytest.raises(ValueError):
        routes.volume(home)


def test_fat_only_for_encrypted_repository_not_passwords(media, monkeypatch, home):
    from pronis_recovery import desk, routes, assistant, worker

    folder = home / "vault"
    folder.chmod(0o755)
    def marker(p):
        if p.is_relative_to(folder):
            return ["disk", "exfat", "uuid"]
        return [p.name, "ext4", p.name]
    monkeypatch.setattr(routes, "volume", marker)
    with desk.locked() as state:
        recipe = routes.preview(state)
        client = folder / "client"
        client.mkdir(mode=0o755)
        state["repos"] = {"primary": dict(path=str(client), marker=marker(client), id="pinned")}
        monkeypatch.setattr(worker, "identity", lambda *_: "pinned")
        assert worker.open_repo(state, "primary").path == client
        monkeypatch.setattr(worker, "identity", lambda *_: "replacement")
        with pytest.raises(ValueError):
            worker.open_repo(state, "primary")
    folder.chmod(0o700)
    with pytest.raises(ValueError):
        assistant.Guide().copy_keys(str(folder), desk.digest(recipe))
    client.rmdir()
    client.symlink_to(home / "papers")
    with pytest.raises(ValueError):
        worker.open_repo(state, "primary")


def test_native_linked_timer_uses_checkout_refuses_shadow_and_unlinked_tick(media, home, monkeypatch):
    from pronis_recovery import desk, lifecycle, worker

    rows, _ = timer_fixture(home, monkeypatch)
    rows[lifecycle.TIMER].update(ActiveState="active", UnitFileState="linked")
    assert lifecycle.observe()[0] == "active"
    assert not (desk.root() / "runtime").exists()
    assert worker.tick()["scheduled"]
    link = home / ".config/systemd/user" / lifecycle.SERVICE
    link.unlink()
    link.symlink_to(home / "other")
    assert not lifecycle.installed()
    with pytest.raises(ValueError):
        worker.tick()
    assert desk.request({"action": "status"})["lifecycle"]["stage"] == "at risk"


def test_armed_only_with_live_native_timer_no_manager_changes(home, media, monkeypatch):
    from pronis_recovery import desk, lifecycle

    guide, ticket, rows, checks = pending_timer(home, monkeypatch)
    changes = []
    monkeypatch.setattr(lifecycle, "manager", lambda *cmd: changes.append(cmd))
    with pytest.raises(ValueError):
        guide.activate(ticket, True)
    assert not changes and not desk.request({"action": "status"})["scheduled"]
    rows[lifecycle.TIMER]["ActiveState"] = "active"
    guide.activate(ticket, True)
    assert not changes and desk.request({"action": "status"})["scheduled"]


def test_one_shot_job_is_bound_to_desktop_consent_and_no_inline_fallback(home, monkeypatch, desktop_preflight):
    from pronis_recovery import assistant, lifecycle, desk, worker

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    guide.save(spec, guide.inspect(spec)["ticket"])
    guide.confirm_offline(guide.inspect(spec)["ticket"], True)
    ticket = guide.review()["ticket"]
    calls = []
    monkeypatch.setattr(worker, "snapshot", lambda *a, **k: pytest.fail("must not run inline"))
    with pytest.raises(ValueError):
        guide.prove(ticket, True)
    native_links(home)
    monkeypatch.setattr(lifecycle, "show_unit", lambda name: dict(LoadState="loaded", DropInPaths="",
                        NeedDaemonReload="no", FragmentPath=str(lifecycle.UNITS / lifecycle.JOB)))

    def unavailable(unit):
        calls.append(unit)
        raise OSError("private manager unavailable")

    monkeypatch.setattr(lifecycle, "start_job", unavailable)
    with pytest.raises(OSError):
        guide.prove(ticket, True)
    assert len(calls) == 1 and calls[0].startswith("pronis-backup@")
    with pytest.raises(ValueError):
        worker.job(calls[0].split("@")[1].split(".")[0])
    assert not desk.request({"action": "status"})["proof"]


def test_handoff_date_is_explicit_bound_to_bytes_and_expires(media, monkeypatch, home):
    import os
    import time
    from pronis_recovery import desk, assistant, worker

    instant = int(time.time())
    folder = home / "transfer"
    photo = folder / "sample"
    os.utime(photo, (1, 1))
    fixed_secondary(monkeypatch, instant)
    guide = assistant.Guide()
    reviewed = guide.export_review("2")
    with pytest.raises(ValueError):
        guide.handoff("2", False, reviewed)
    guide.handoff("2", True, reviewed)
    with desk.locked() as state:
        result = worker.collect(state, state["deployment"], home / "first", "2")
        assert result["exported"] == instant
        monkeypatch.setattr(time, "time", lambda: instant + 90000)
        with pytest.raises(ValueError, match="export"):
            worker.collect(state, state["deployment"], home / "late", "2")
        monkeypatch.setattr(time, "time", lambda: instant)
        photo.write_bytes(b"not confirmed")
        os.utime(photo, (1, 1))
        with pytest.raises(ValueError, match="export"):
            worker.collect(state, state["deployment"], home / "changed", "2")


def test_partial_generations_preserve_phone_and_rejoin_after_recreation(media, monkeypatch, home):
    import time
    from pronis_recovery import desk, worker, owner

    timer_fixture(home, monkeypatch)
    ids = iter(["d" * 64, "e" * 64, "f" * 64])
    writes = []
    monkeypatch.setattr(worker, "open_repo", lambda *_: home / "vault")
    monkeypatch.setattr(worker, "restic", lambda *a, **k: writes.append(a[2]))
    monkeypatch.setattr(worker, "check_copy", lambda *a, **k: next(ids))
    with desk.locked() as state:
        state["proof"]["captured"] -= 50000
        desk.store(state)
    phone = home / "transfer"
    phone.rename(home / "absent")
    for tag in ("d", "e"):
        (home / "papers/sample").write_text(tag)
        status = worker.tick()
        assert "partial" in status["alerts"] and not status["arm"] and not status["lifecycle"]["fresh"]
        assert status["proof"]["sets"] == {"1": 1} and status["coverage"]["2"]["missing"]
        assert status["coverage"]["2"]["snapshot"] == "a" * 64
        assert status["coverage"]["1"]["snapshot"] == tag * 64
        kit = Path(owner.kit()["kit"]).read_text()
        assert "a" * 64 in kit and "NOT in latest" in kit and "metadata only" in kit
        with desk.locked() as state:
            state["proof"]["captured"] -= 50000
            desk.store(state)
    phone.mkdir()
    (phone / "returned").write_text("replacement")
    import os
    os.utime(phone / "returned", (time.time(), time.time()))
    status = worker.tick()
    assert "partial" not in status["alerts"] and status["coverage"]["2"]["snapshot"] == "f" * 64
    assert writes == ["backup"] * 3 and not status["proof"]["verified"]


def test_pending_verify_reuses_tag_after_interruption_and_bounds_automatic_retries(media, home, monkeypatch):
    import time
    from pronis_recovery import desk, worker

    timer_fixture(home, monkeypatch)
    with desk.locked() as state:
        state["proof"]["captured"] -= 50000
        desk.store(state)
    writes, checks = [], []
    monkeypatch.setattr(worker, "open_repo", lambda *_: home / "vault")

    def operation(repo, role, verb, *args, **kw):
        if verb == "backup":
            writes.append(args[args.index("--tag") + 1])
            if len(writes) == 1:
                raise KeyboardInterrupt
            pytest.fail("another snapshot before verification")
        assert verb == "snapshots" and writes[0] in args
        return json.dumps([{"id": "d" * 64}])

    def fail(repo, name, tag, summaries, *, full):
        checks.append((tag, full))
        raise ValueError("corrupt")

    monkeypatch.setattr(worker, "restic", operation)
    monkeypatch.setattr(worker, "check_copy", fail)
    with pytest.raises(KeyboardInterrupt):
        worker.tick()
    for _ in range(7):
        try:
            worker.tick()
        except ValueError:
            pass
        with desk.locked() as state:
            assert state["snapshots"]["primary"] == "a" * 64
    assert len(writes) == 1 and 1 <= len(checks) <= 3
    assert all(c == (writes[0], True) for c in checks)
    assert "retry-held" in desk.request({"action": "status"})["alerts"]


def test_killed_staging_is_reaped_without_another_tick_or_deleting_lookalikes(home):
    import os
    import subprocess
    from pronis_recovery import desk

    with desk.locked():
        keep = desk.root() / "run-owner"
        keep.mkdir(mode=0o700)
        (keep / "original").write_text("safe")
    script = f"""
import sys, os, signal
sys.path.insert(0, {str(HERE)!r})
from pronis_recovery import desk, worker
with desk.locked(), worker.scratch() as directory:
    (directory / 'database.sqlite').write_bytes(b'private fixture')
    print(directory, flush=True)
    os.kill(os.getpid(), signal.SIGKILL)
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", script], capture_output=True, timeout=8, text=True)
    assert result.returncode == -9, result.stderr
    target = Path(result.stdout.strip())
    assert not target.exists() and (keep / "original").read_text() == "safe"
    with desk.locked():
        assert keep.exists()


def test_none_available_keeps_last_generation_reports_missing_and_rotation_can_refresh(media, monkeypatch, home):
    from pronis_recovery import desk, worker

    timer_fixture(home, monkeypatch)
    with desk.locked() as state:
        state["proof"]["captured"] -= 50000
        desk.store(state)
    (home / "papers").rename(home / "offline")
    (home / "transfer").rename(home / "gone")
    with pytest.raises(ValueError):
        worker.tick()
    status = desk.request({"action": "status"})
    assert all(status["coverage"][i]["missing"] for i in ("1", "2"))
    assert status["coverage"]["2"]["snapshot"] == "a" * 64 and not status["arm"]
    monkeypatch.setattr(worker, "copy_second", lambda *a, **k: "f" * 64)
    assert worker.refresh(status["refresh"])["secondary"]["sets"] == {"1": 1, "2": 1}


def test_manual_confirmation_screen_binds_old_camera_roll_without_conflating_restore(media, home, monkeypatch):
    import time
    from pronis_recovery import desk

    import os
    os.utime(home / "transfer/sample", (1, 1))
    fixed_secondary(monkeypatch, int(time.time()))
    with desk.locked() as state:
        state["proof"].update(verified=[], missing=["2"], sets={"1": 1})
        desk.store(state)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert "Last complete check" not in screen.body and "metadata only" in screen.body
    assert "Photos" in screen.body and "missing" in screen.body.lower() and "handoff-2" in screen.actions
    assert "Set 2" not in screen.body and "Primary copy" in screen.body and "Second copy" in screen.body
    screen.actions["handoff-2"]()
    assert "complete" in screen.body and str(home / "transfer") in screen.body
    assert screen.primary == "confirm-export" and "Photos" in screen.body
    screen.actions["back"]()
    with desk.locked() as state:
        assert not state.get("handoffs")
    screen.actions["handoff-2"]()
    screen.actions["confirm-export"]()
    with desk.locked() as state:
        assert "2" in state["handoffs"] and state["proof"]["missing"] == ["2"]


def test_second_generation_card_keeps_last_phone_snapshot_and_separate_check(media, home, monkeypatch):
    import time
    from pronis_recovery import desk, owner, worker

    instant = int(time.time())
    fixed_secondary(monkeypatch, instant)
    with desk.locked() as state:
        state["proof"].update(sets={"1": 1}, missing=["2"], exports={}, verified=[])
        state["snapshots"]["primary"] = "d" * 64
        desk.store(state)
    monkeypatch.setattr(worker, "copy_second", lambda *a, **k: "e" * 64)
    status = worker.refresh(desk.request({"action": "status"})["refresh"])
    assert "second-partial" in status["alerts"] and not status["arm"]
    assert status["secondary"]["coverage"]["2"]["snapshot"] == "b" * 64
    assert status["secondary"]["ageHours"] == 23
    card = Path(owner.kit()["kit"]).read_text()
    assert "b" * 64 in card and "e" * 64 in card and "NOT in latest second" in card
    assert "older set: restored and compared" in card
    with desk.locked() as state:
        state["secondary"]["coverage"]["2"]["restored"] = False
        desk.store(state)
    assert "older set: metadata only" in Path(owner.kit()["kit"]).read_text()
    assert " ls " in card and "new empty" in card


def without_package():
    import os
    original = os.path.lexists
    return lambda p: str(p) != "/usr/bin/restic" and original(p)


def test_legacy_repo_rebind_requires_offline_access_old_path_real_id_and_new_consent(media, home, monkeypatch, desktop_preflight):
    monkeypatch.setattr("os.path.lexists", without_package())
    from pronis_recovery import desk, routes, assistant, worker

    spec = media[1]
    with desk.locked() as state:
        state.update(legacy=True, client="client-" + "a" * 24, repos={})
        for name in ("primary", "second"):
            repo = Path(spec[name]) / state["client"]
            repo.mkdir(mode=0o700)
            state["repos"][name] = dict(path=str(repo), marker=["legacy"], id=name)
        desk.store(state)
    guide = assistant.Guide()
    ticket = guide.review()["ticket"]
    monkeypatch.setattr(worker, "identity", lambda *_: "replacement")
    with pytest.raises(ValueError):
        guide.adopt(ticket, True)
    monkeypatch.setattr(worker, "identity", lambda p, name: name)
    with pytest.raises(ValueError):
        guide.adopt(ticket, False)
    guide.adopt(ticket, True)
    with desk.locked() as state:
        assert not state.get("legacy") and not state.get("schedule") and not state.get("proof")
        assert worker.open_repo(state, "primary").path.parent == home / "vault"


def test_old_worker_never_sees_new_authorization(home):
    from pronis_recovery import desk

    with desk.locked():
        legacy = desk.root() / "state.json"
        legacy.write_text(json.dumps({"answers": {"wallets": ["skip"]}, "schedule": "obsolete"}))
        legacy.chmod(0o600)
    status = desk.request({"action": "status"})
    assert not status["scheduled"]
    with desk.locked() as state:
        state["schedule"] = "new"
        desk.store(state)
    assert not legacy.exists() or not json.loads(legacy.read_text()).get("schedule")
    assert desk.request({"action": "status"})["scheduled"]


def test_real_split_recovery_and_retry_without_duplicate_snapshot(home, monkeypatch):
    import os
    import time
    from pronis_recovery import desk, owner, worker

    if not Path("/usr/bin/restic").is_file():
        pytest.skip("needs local restic")
    prepared_media(home, monkeypatch)
    native_links(home)
    offline = home / "offline.key"
    owner.create(offline, (desk.root() / "primary.key").read_text())
    deleted = home / "papers/older"
    deleted.write_bytes(b"deleted after first capture")
    initial = worker.prove(worker.review()["ticket"])
    deleted.unlink()
    with desk.locked() as state:
        worker.validate_arm(state, initial["arm"])
        worker.authorize(state)
        older = state["snapshots"]["primary"]
        repo = worker.open_repo(state, "primary")
        state["proof"]["captured"] -= 50000
        desk.store(state)
    (home / "papers/sample").write_bytes(b"new generation")
    os.utime(home / "transfer/sample", (1, 1))
    original = worker.check_copy
    monkeypatch.setattr(worker, "check_copy", lambda *a, **k: (_ for _ in ()).throw(OSError("interrupted")))
    with pytest.raises(OSError):
        worker.tick()
    assert "verification-pending" in desk.request({"action": "status"})["alerts"]
    monkeypatch.setattr(worker, "check_copy", original)
    status = worker.tick()
    assert "partial" in status["alerts"] and not status["arm"]
    assert status["coverage"]["2"]["snapshot"] == older
    assert len(json.loads(worker.restic(repo, "primary", "snapshots", "--json"))) == 2
    card = Path(owner.kit()["kit"]).read_text()
    assert older in card and " ls " in card and "new empty" in card
    latest = status["coverage"]["1"]["snapshot"]
    assert latest in card
    (home / "transfer/sample").write_bytes(b"fresh generation")
    with desk.locked() as state:
        state["proof"]["captured"] -= 50000
        desk.store(state)
    joined = worker.tick()
    assert "partial" not in joined["alerts"] and not joined["proof"]["verified"]
    assert joined["lastRestored"]["primary"] != joined["coverage"]["1"]["snapshot"]

    # Recover independently with only a card, saved password and repository.
    import subprocess
    desk.root().rename(home / "unavailable")
    command = ["/usr/bin/restic", "--no-cache", "-r", str(repo.path), "-p"]
    other = home / "unused.key"
    owner.create(other, "different-synthetic-password")
    assert subprocess.run([*command, str(other), "snapshots"], capture_output=True, timeout=30).returncode
    for label, snap in (("phone", older), ("laptop", latest), ("returned", joined["coverage"]["2"]["snapshot"])):
        out = home / label
        out.mkdir(mode=0o700)
        subprocess.run([*command, str(offline), "restore", snap, "--target", str(out), "--verify"],
                       check=True, capture_output=True, timeout=30)
    assert (home / "phone/1/older").read_bytes() == b"deleted after first capture"
    assert (home / "phone/2/sample").read_bytes() == b"B" * 8192
    assert (home / "laptop/1/sample").read_bytes() == b"new generation"
    assert not (home / "laptop/2").exists() and not deleted.exists()
    assert (home / "returned/2/sample").read_bytes() == b"fresh generation"


def test_remap_changed_scope_preserves_old_map_and_existing_keys(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk, assistant

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    guide.save(spec, guide.inspect(spec)["ticket"])
    keys = [k.read_bytes() for k in sorted(desk.root().glob("*.key"))]
    answers = family()
    answers["sets"][1]["method"] = "manual"
    answers["second"] = "none"
    changed = desk.request(dict(action="plan", revision=guide.revision, answers=answers))
    desk.request(vote(changed))
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert set(screen.choices) == {"1", "primary"}
    adjusted = dict(sources={"1": spec["sources"]["1"]}, primary=spec["primary"])
    screen.guide.save(adjusted, screen.guide.inspect(adjusted)["ticket"])
    assert screen.guide.saved() == adjusted and not desk.request({"action": "status"})["proof"]
    assert any(json.loads(path.read_text()) == spec for path in desk.root().glob("routes*.json"))
    assert keys == [k.read_bytes() for k in sorted(desk.root().glob("*.key"))]


def test_bare_mount_and_wrong_uuid_never_create_client_or_write_restic(media, monkeypatch, home):
    from pronis_recovery import desk, routes, worker

    ticket = worker.review()["ticket"]
    original = routes.volume
    for other in (["papers", "ext4", "papers"], ["vault", "ext4", "replacement"]):
        monkeypatch.setattr(routes, "volume", lambda p: other if p == home / "vault" else original(p))
        with pytest.raises(ValueError):
            worker.prove(ticket)
        assert not list((home / "vault").iterdir())
    monkeypatch.setattr(routes, "volume", original)
    with desk.locked() as state:
        recipe = worker.reviewed(state)
        monkeypatch.setattr(routes, "volume", lambda p: ["wrong", "ext4", "uuid"] if p.parent == home / "vault" else original(p))
        with pytest.raises(ValueError):
            worker.provision(state, recipe)


def test_cleanup_collision_preserves_lookalikes_and_does_not_fail_busy_service(home, monkeypatch):
    import runpy
    from pronis_recovery import desk

    monkeypatch.setattr(sys, "path", sys.path.copy())
    main = runpy.run_path(str(HERE / "backup.py"))["main"]
    with desk.locked():
        assert main(["cleanup"])
        folder = desk.root() / "run-abcdefgh"
        folder.mkdir(mode=0o700)
        stamp = folder.stat()
        receipt = desk.root() / "scratch.json"
        receipt.write_text(json.dumps([folder.name, stamp.st_dev, stamp.st_ino]))
        receipt.chmod(0o600)
        folder.rename(desk.root() / "elsewhere")
        folder.mkdir(mode=0o700)
        (folder / "mine").write_bytes(b"not scratch")
    with pytest.raises(ValueError):
        main(["cleanup"])
    assert (folder / "mine").exists()


def test_interrupted_first_verification_offers_review_not_execution(media):
    from pronis_recovery import desk

    with desk.locked() as state:
        state["pending"] = {"attempts": 1}
        desk.store(state)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert screen.primary == "retry-proof" and "prove" not in screen.actions
    assert "set-aside" in screen.actions and "back" in screen.actions
    screen.actions["back"]()
    with desk.locked() as state:
        assert state["pending"] == {"attempts": 1} and not state.get("proof")


def test_held_attempt_can_be_set_aside_only_after_pause_and_owner_decision(media, home, monkeypatch):
    from pronis_recovery import desk, assistant

    timer_fixture(home, monkeypatch)
    with desk.locked() as state:
        state.update(pending={"attempts": 3, "tag": "interrupted"}, failure="repository-failed")
        desk.store(state)
    screen = walk()
    screen.start()
    screen.actions["accept-plan"]()
    assert "set-aside" not in screen.actions
    desk.request(dict(action="pause", revision=screen.guide.revision))
    screen.resume()
    screen.actions["set-aside"]()
    assert "not delete" in screen.body and screen.primary == "keep-history"
    screen.actions["keep-history"]()
    with desk.locked() as state:
        assert "pending" not in state and not desk.view(state)["arm"]
        assert state["snapshots"]["primary"] == "a" * 64 and not state.get("schedule")


def test_file_index_is_bounded(media, monkeypatch, home):
    from pronis_recovery import capture

    monkeypatch.setattr(capture, "MAX_FILES", 1)
    (home / "papers/other").write_bytes(b"new")
    with pytest.raises(ValueError, match="files"):
        capture.take(home / "papers", home / "stage", "files", 24)


def test_restic_discards_unbounded_diagnostics_and_progress(monkeypatch, home):
    import subprocess
    from types import SimpleNamespace
    from pronis_recovery import worker, routes

    agreed()
    calls = []
    monkeypatch.setattr(routes, "destination", lambda _: ["local"])
    monkeypatch.setattr(routes, "binary", lambda: home / "marker")
    monkeypatch.setattr(worker, "key", lambda _: "opaque")
    monkeypatch.setattr(worker.subprocess, "run", lambda *a, **k: calls.append(k) or SimpleNamespace(returncode=0, stdout=b""))
    worker.restic(worker.Repository(home, ["local"]), "primary", "check")
    assert calls[0].get("stdout") == calls[0].get("stderr") == subprocess.DEVNULL


def test_second_retry_checks_existing_tag_and_never_appends_it_twice(media, monkeypatch, home):
    from pronis_recovery import worker

    monkeypatch.setattr(worker, "open_repo", lambda state, name: home / name)
    calls = []
    def run(repo, name, verb, *args):
        calls.append(verb)
        if verb == "snapshots":
            return json.dumps([dict(id="a" * 64)])
    monkeypatch.setattr(worker, "restic", run)
    monkeypatch.setattr(worker, "restore_copy", lambda *_: None)
    assert worker.copy_second({}, "c" * 64, "approved", {}, full=False) == "a" * 64
    assert "copy" not in calls and "check" in calls


def test_source_recheck_after_enrolment_rejects_shared_root_and_sqlite_alias(media, home, monkeypatch):
    import os
    import sqlite3
    from pronis_recovery import desk, routes, worker

    with desk.locked() as state:
        recipe = routes.preview(state)
        folder = home / "papers"
        folder.chmod(0o777)
        with pytest.raises(ValueError):
            worker.collect(state, recipe, home / "shared", "1")
        folder.chmod(0o700)
        db = folder / "local.db"
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE fixture (id)")
        con.close()
        recipe["spec"]["sources"]["1"] = str(db)
        state["answers"]["sets"][0]["method"] = "sqlite"
        os.link(db, home / "other")
        with pytest.raises(ValueError):
            worker.collect(state, recipe, home / "alias", "1")


def test_remote_verification_budget_does_not_hold_primary(media, home, monkeypatch):
    from pronis_recovery import desk, worker, routes

    timer_fixture(home, monkeypatch)
    with desk.locked() as state:
        state["answers"]["second"] = "remote"
        state["review"] = desk.review_id(state, desk.report(state))
        deployment = state["deployment"]
        state.update(second_origin="stale", second_pending=dict(tag=state["tag"], attempts=3))
        desk.store(state)
    monkeypatch.setattr(routes, "preview", lambda *a, **k: deployment)
    monkeypatch.setattr(worker, "copy_second", lambda *a, **k: pytest.fail("verification budget exhausted"))
    result = worker.tick()
    assert result["scheduled"] and "second-retry-held" in result["alerts"]


def test_late_bare_mount_after_repo_check_cannot_receive_writes(home, monkeypatch):
    from pronis_recovery import routes, worker

    marker = home / "never-executed"
    marker.touch(mode=0o600)
    monkeypatch.setattr(routes, "binary", lambda: marker)
    prepared_media(home, monkeypatch)
    folder = home / "vault" / "existing"
    folder.mkdir(mode=0o700)
    pin = dict(path=str(folder), id="pinned", marker=routes.destination(folder))
    monkeypatch.setattr(worker, "identity", lambda *_: "pinned")
    repo = worker.open_repo({"repos": {"primary": pin}}, "primary")
    folder.rename(home / "disconnected")
    folder.mkdir(mode=0o700)
    monkeypatch.setattr(routes, "volume", lambda _: ["local", "ext4", "underlying"])
    monkeypatch.setattr(worker.subprocess, "run", lambda *a, **k: pytest.fail("wrote after disconnect"))
    with pytest.raises(ValueError):
        worker.restic(repo, "primary", "backup", ".")


def test_restore_outlives_worker_without_recreating_plaintext(home):
    import subprocess
    from pronis_recovery import desk

    # An isolated helper stands in for a slow restore. Use the actual FD set
    # the worker would pass. EOF on the parent pipe means SIGKILL completed.
    helper = """
import fcntl, sys
from pathlib import Path
sys.stdin.buffer.read()
with Path('scratch.json').open('rb') as receipt:
    try:
        fcntl.flock(receipt, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        (Path(sys.argv[1]) / 'late-file').write_bytes(b'fixture')
        print('protected', flush=True)
"""
    script = f"""
import sys, os, signal, subprocess
sys.path.insert(0, {str(HERE)!r})
from pronis_recovery import desk, worker, routes
routes.destination = lambda _: ['local']
routes.binary = lambda: None
worker.key = lambda _: 'unused'
def restore(*args, **kw):
    child = subprocess.Popen([sys.executable, '-I', '-B', '-c', {helper!r}, str(directory)],
                             cwd=desk.root(), stdin=subprocess.PIPE, pass_fds=kw['pass_fds'])
    os.kill(os.getpid(), signal.SIGKILL)
worker.subprocess.run = restore
with desk.locked(), worker.scratch() as directory:
    worker.restic(worker.Repository(desk.root(), ['local']), 'primary', 'restore')
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", script], capture_output=True, timeout=8, text=True)
    assert result.returncode == -9 and "protected" in result.stdout, result.stderr
    assert not list(desk.root().glob("run-*")) and not (desk.root() / "scratch.json").exists()


def test_offline_password_write_cannot_follow_an_unplugged_disk(home, monkeypatch, tool_metadata):
    from pronis_recovery import assistant, routes

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    guide.save(spec, guide.inspect(spec)["ticket"])
    ticket = guide.inspect(spec)["ticket"]
    target = home / "keydisk"
    target.mkdir(mode=0o700)
    volume = routes.volume
    def unplug(path):
        if path.parent == target:
            return ["disk-a", "vfat", "disk-a"]
        return volume(path)
    monkeypatch.setattr(routes, "volume", unplug)
    with pytest.raises(ValueError):
        guide.copy_keys(str(target), ticket)
    assert not list(target.rglob("*.key"))


def test_mapper_alias_uses_backing_disk_not_independent_volume_names(home, monkeypatch):
    from pronis_recovery import routes

    device = ["253:1"]
    backing = [Path("/fixture/partition")]
    def data(path):
        if path.name == "mountinfo":
            return f"1 0 {device[0]} / / rw - ext4 /dev/example rw"
        if path.name == "dev":
            return "8:1"
        if path.name.startswith("b253:"):
            return f"E:ID_FS_UUID={path.name}\nE:DM_UUID={path.name}"
        assert path.name == "b8:1"
        return "E:ID_FS_UUID=fixture\nE:ID_SERIAL=one"
    monkeypatch.setattr(Path, "read_text", data)
    monkeypatch.setattr(Path, "iterdir", lambda _: iter(backing))
    mapped = routes.volume(home)
    device[0] = "8:1"
    assert routes.volume(home)[0] == mapped[0]
    device[0] = "253:2"
    assert routes.volume(home)[0] == mapped[0]
    backing.append(Path("/fixture/additional"))
    with pytest.raises(ValueError):
        routes.volume(home)


def test_directory_budget_precedes_materializing_a_large_folder(media, home, monkeypatch):
    from pronis_recovery import capture

    monkeypatch.setattr(capture, "MAX_FILES", 2)
    source = home / "papers"
    for i in range(3):
        (source / f"folder-{i}").mkdir()
    with pytest.raises(ValueError, match="files"):
        capture.take(source, home / "staged", "files", 24)
    assert not (home / "staged").exists()


def test_changed_data_same_shape_cannot_silently_reuse_original_folder(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk, assistant

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    guide.save(spec, guide.inspect(spec)["ticket"])
    answers = family()
    answers["sets"][0]["kind"] = "projects"
    changed = desk.request(dict(action="plan", revision=guide.revision, answers=answers))
    desk.request(vote(changed))
    revised = assistant.Guide()
    assert revised.saved() is None
    folder = home / "projects"
    folder.mkdir(mode=0o700)
    spec["sources"]["1"] = str(folder)
    revised.save(spec, revised.inspect(spec)["ticket"])
    assert revised.saved() == assistant.Guide().saved() == spec
    assert json.loads((desk.root() / "routes.json").read_bytes())["sources"]["1"] != str(folder)


def test_wrong_replacement_map_refused_before_owner_is_stuck_with_it(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk, assistant, routes

    spec = guided_inputs(home, monkeypatch)
    guide = assistant.Guide()
    guide.save(spec, guide.inspect(spec)["ticket"])
    with desk.locked() as state:
        state["client"] = "client-" + "0" * 24
        parent = Path(spec["primary"])
        state["repos"] = {"primary": dict(path=str(parent / state["client"]), marker=routes.volume(parent))}
        desk.store(state)
    changed = desk.request(dict(action="plan", revision=guide.revision, answers=family() | {"rpo": 4}))
    desk.request(vote(changed))
    wrong = home / "unrelated"
    wrong.mkdir(mode=0o700)
    revised = assistant.Guide()
    with pytest.raises(ValueError, match="original"):
        revised.inspect(spec | {"primary": str(wrong)})
    assert revised.saved() is None and not list(wrong.iterdir())
    revised.save(spec, revised.inspect(spec)["ticket"])
    assert revised.saved() == spec


class SetupClient:
    def __init__(self):
        from types import SimpleNamespace
        from pronis_recovery import desk
        self.connection = SimpleNamespace(close_code=None)
        self.revision = desk.request({"action": "status"})["revision"]
        self.number = 0
        self.turn = None

    def send(self, step, **kw) -> dict:
        from pronis_recovery import setup
        self.number += 1
        packet: dict = dict(type="backup.request", action="setup", revision=self.revision, step=step)
        if step == "begin":
            self.session = self.number
        else:
            packet["session"] = self.session
            if step not in ("poll", "cancel"):
                packet["turn"] = self.turn
        self.packet = packet | kw
        result = setup.request(self.connection, self.packet, self.number)
        if "turn" in result:
            self.turn = result["turn"]
        return result

    def act(self, step) -> dict:
        import time
        result = self.send(step)
        end = time.monotonic() + 4
        while result.get("busy") and time.monotonic() < end:
            time.sleep(.005)
            result = self.send("poll")
        assert "screen" in result, result
        return result["screen"]


def test_integrated_private_plan_turn_bound_to_live_connection(home, desktop_preflight):
    from pronis_recovery import setup
    agreed()
    client, other = SetupClient(), SetupClient()
    screen = client.act("begin")
    assert screen["step"] == 1 and "Documents" in str(screen) and "accept-plan" in str(screen)
    assert str(home) not in str(screen)
    assert "error" in setup.request(client.connection, client.packet, 1)
    other.session, other.turn = client.session, client.turn
    assert "error" in other.send("accept-plan")
    for kw in ({"path": "/tmp"}, {"turn": "bad"}, {"revision": "old"}, {"step2": {}}):
        assert "error" in client.send("accept-plan", **kw)
    assert "error" in client.send("prove")
    assert client.act("accept-plan")["step"] == 2
    assert client.turn != other.turn
    assert "error" in client.send("back", turn=other.turn)
    assert client.act("back")["step"] == 1
    assert client.send("cancel") == {"cancelled": True}
    assert "error" in client.send("accept-plan")


def mapped_client(home, monkeypatch):
    from pronis_recovery import dialog
    spec = guided_inputs(home, monkeypatch)
    paths = {**spec, **spec["sources"]}
    client = SetupClient()
    client.act("begin")
    screen = client.act("accept-plan")
    assert "inspect" not in client.connection.backup_session.actions
    assert "error" in client.send("inspect")
    for key in ("1", "2", "primary", "second"):
        def pick(live, kind, **data):
            assert live() and kind == "pick" and data["name"] == key
            return paths[key]
        monkeypatch.setattr(dialog, "ask", pick)
        screen = client.act("browse-" + key)
        assert str(home) not in str(screen)
    assert all(row["selected"] for row in screen["rows"])
    return client, spec


def test_integrated_picker_only_receives_known_roles_and_preserves_cancel(home, monkeypatch, desktop_preflight):
    from pronis_recovery import dialog, assistant
    client, spec = mapped_client(home, monkeypatch)
    monkeypatch.setattr(dialog, "ask", lambda *a, **kw: None)
    assert all(row["selected"] for row in client.act("browse-1")["rows"])
    screen = client.act("inspect")
    assert screen["step"] == 3 and "GiB free" in str(screen) and str(home) not in str(screen)
    assert not assistant.Guide().saved() and client.act("back")["step"] == 2
    assert "error" in client.send("browse-99")
    client.send("cancel")


def test_integrated_save_needs_exact_local_review_and_live_owner(home, monkeypatch, desktop_preflight):
    from pronis_recovery import dialog, assistant, desk, routes
    client, spec = mapped_client(home, monkeypatch)
    client.act("inspect")
    seen = []
    def confirm(live, kind, **data):
        with desk.locked():  # not held while the user is deciding
            seen.append((kind, data))
        return False
    monkeypatch.setattr(dialog, "ask", confirm)
    assert client.act("save")["step"] == 3
    assert seen[0][0] == "confirm" and seen[0][1]["name"] == "save"
    assert {row["path"] for row in seen[0][1]["rows"]} == {*spec["sources"].values(), spec["primary"], spec["second"]}
    assert not assistant.Guide().saved()
    def changed(*args, **kwargs):
        real = routes.volume
        monkeypatch.setattr(routes, "volume", lambda path: ["changed", "ext4", "changed"] if str(path) == spec["primary"] else real(path))
        return True
    monkeypatch.setattr(dialog, "ask", changed)
    trouble = client.act("save")
    assert "adjust" in str(trouble) and str(home) not in str(trouble) and not assistant.Guide().saved()
    client.act("adjust")
    client.act("inspect")
    def disconnect(*args, **kwargs):
        client.connection.close_code = 1000
        return True
    monkeypatch.setattr(dialog, "ask", disconnect)
    session = client.connection.backup_session
    assert client.send("save")["busy"]
    session.thread.join(2)
    assert not session.thread.is_alive() and not assistant.Guide().saved()
    assert not (desk.root() / "primary.key").exists()


def saved_client(home, monkeypatch):
    from pronis_recovery import dialog
    client, spec = mapped_client(home, monkeypatch)
    client.act("inspect")
    monkeypatch.setattr(dialog, "ask", lambda *a, **kw: True)
    keys = client.act("save")
    assert keys["step"] == 4 and str(home) not in str(keys) and "primary.key" not in str(keys)
    return client, spec


def test_integrated_encrypted_key_disk_needs_separate_copy_and_test(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk, dialog, routes
    client, spec = saved_client(home, monkeypatch)
    target = home / "encrypted-removable"
    target.mkdir(mode=0o700)
    decisions = []
    def respond(live, kind, **data):
        if kind == "pick":
            return str(target)
        decisions.append(data)
        return data["name"] == "export-keys"
    monkeypatch.setattr(dialog, "ask", respond)
    client.act("copy-keys")
    assert "error" in client.send("export-keys")
    client.act("browse-key-disk")
    old = routes.volume
    monkeypatch.setattr(routes, "volume", lambda p: ["other", "ext4", "other"] if p == target else old(p))
    assert "retry" in str(client.act("export-keys")) and not list(target.iterdir())
    monkeypatch.setattr(routes, "volume", old)
    client.act("retry")
    client.act("accept-plan")
    client.act("copy-keys")
    client.act("browse-key-disk")
    result = client.act("export-keys")
    assert "copied" in result["title"] and str(home) not in str(result)
    assert str(target) in str(decisions) and len(list(target.glob("*/*.key"))) == 2
    client.act("back")
    assert client.act("verify-keys")["step"] == 4
    assert "primary.key" in str(decisions[-1])
    with desk.locked() as state:
        assert not state.get("offline")
    client.send("cancel")


def test_integrated_export_does_not_grant_proof_or_automation(home, monkeypatch, desktop_preflight):
    import time
    from pronis_recovery import dialog, desk, assistant
    client, spec = saved_client(home, monkeypatch)
    asked, jobs = [], []
    allow = {"verify-keys", "confirm-export"}
    def respond(live, kind, **data):
        asked.append(data)
        return data["name"] in allow
    def submit(self, action, ticket):
        assert ticket == self.review()["ticket"]
        jobs.append(action)
        return fixed_secondary(monkeypatch, int(time.time()))
    monkeypatch.setattr(assistant.Guide, "submit", submit)
    monkeypatch.setattr(dialog, "ask", respond)
    proof = client.act("verify-keys")
    assert proof["step"] == 5 and "handoff-2" in str(proof) and str(home) not in str(proof)
    assert "error" in client.send("confirm-export")
    client.act("handoff-2")
    client.act("confirm-export")
    assert spec["sources"]["2"] in str(asked[-1])
    with desk.locked() as state:
        assert "2" in state["handoffs"] and not state.get("proof")
    client.act("prove")
    assert not jobs and spec["primary"] in str(asked[-1]) and spec["sources"]["1"] in str(asked[-1])
    allow.add("prove")
    result = client.act("prove")
    assert jobs == ["proof"] and result["step"] == 6 and "restored and compared" in str(result)
    assert "automation" in str(result) and "error" in client.send("activate")
    assert not desk.request({"action": "status"})["scheduled"]
    client.send("cancel")


def test_integrated_export_cannot_attest_another_path_after_review(home, monkeypatch, desktop_preflight):
    from pronis_recovery import desk, routes, dialog
    client, spec = saved_client(home, monkeypatch)
    client.act("verify-keys")
    client.act("handoff-2")
    def switched(*args, **kwargs):
        replacement = home / "substitute"
        replacement.mkdir(mode=0o700)
        (replacement / "other").write_bytes(b"not reviewed")
        spec["sources"]["2"] = str(replacement)
        with desk.locked() as state:
            routes.mapping(state["revision"], state["firstMapping"]).write_text(json.dumps(spec))
        return True
    monkeypatch.setattr(dialog, "ask", switched)
    assert "retry" in str(client.act("confirm-export"))
    with desk.locked() as state:
        assert not state.get("handoffs")
    client.send("cancel")


def test_integrated_private_card_rotation_and_automation_each_need_consent(media, monkeypatch, home):
    import time
    from pronis_recovery import desk, assistant, dialog
    current = fixed_secondary(monkeypatch, int(time.time()))
    client = SetupClient()
    client.act("begin")
    status = client.act("accept-plan")
    assert "kit" in str(status) and str(home) not in str(status)
    decisions, jobs = [], []
    def respond(live, kind, **data):
        decisions.append((kind, data))
        return data["name"] in allow
    allow = set()
    monkeypatch.setattr(dialog, "ask", respond)
    monkeypatch.setattr(assistant.Guide, "activate", lambda self, token, consent: jobs.append((token, consent)))
    monkeypatch.setattr(assistant.Guide, "submit", lambda self, op, token: jobs.append((token, op)) or current)
    client.act("kit")
    assert not list(desk.root().glob("recovery-*.md"))
    allow.add("kit")
    shown = client.act("kit")
    assert decisions[-1][0] == "card" and "--target" in decisions[-1][1]["document"]
    assert "--target" not in str(shown) and str(home) not in str(shown)
    for menu, approve in (("rotation", "refresh-copy"), ("automation", "activate")):
        screen = client.act(menu)
        assert str(home) not in str(screen) and approve in str(screen)
        client.act(approve)
        assert not jobs and media[1]["primary"] in str(decisions[-1])
        client.act("back")
    allow.update(("refresh-copy", "activate"))
    client.act("rotation")
    client.act("refresh-copy")
    client.act("automation")
    client.act("activate")
    assert jobs == [(current["refresh"], "refresh"), (current["arm"], True)]
    client.send("cancel")


def test_integrated_install_legacy_interrupted_have_no_web_only_shortcut(media, monkeypatch):
    from pronis_recovery import assistant, desk, dialog
    monkeypatch.setattr(assistant, "software", lambda: False)
    asked = []
    def decline(live, kind, **data):
        asked.append(data["name"])
        return False
    monkeypatch.setattr(dialog, "ask", decline)
    monkeypatch.setattr(assistant.Guide, "install", lambda *_: pytest.fail("installed"))
    client = SetupClient()
    client.act("begin")
    assert "system approval" in str(client.act("accept-plan"))
    assert "Install Restic" in str(client.act("install"))
    monkeypatch.setattr(assistant, "software", lambda: True)
    with desk.locked() as state:
        state["legacy"] = True
        desk.store(state)
    client.act("retry")
    monkeypatch.setattr(dialog, "ask", lambda *a, **kw: True)
    screen = client.act("verify-keys")
    assert "adopt" in str(screen) and "prove" not in client.connection.backup_session.actions
    monkeypatch.setattr(dialog, "ask", decline)
    client.act("adopt")
    with desk.locked() as state:
        assert state.pop("legacy")
        state["pending"] = {"attempts": 3}
        desk.store(state)
    client.send("cancel")
    client.act("begin")
    assert "Interrupted verification" in str(client.act("accept-plan"))
    assert "not delete" in str(client.act("set-aside"))
    client.act("keep-history")
    assert asked == ["install", "adopt", "keep-history"]
    with desk.locked() as state:
        assert state["pending"] and not state.get("proof")
    client.send("cancel")


def test_integrated_cockpit_with_real_screen_payloads(home, desktop_preflight, monkeypatch):
    import shutil
    import subprocess
    from pronis_recovery import desk
    if not shutil.which("node"):
        pytest.skip("needs node")
    client, spec = mapped_client(home, monkeypatch)
    selected = client.send("poll")["screen"]
    review = client.act("inspect")
    client.send("cancel")
    plan, choose = client.act("begin"), client.act("accept-plan")
    client.send("cancel")
    screens = dict(plan=plan, choose=choose, selected=selected, review=review)
    payload = dict(view=desk.request({"action": "status"}), screens=screens)
    result = subprocess.run(["node", str(HERE / "panel.test.cjs")], input=json.dumps(payload),
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_integrated_busy_duplicate_cancel_and_expiry_cannot_save(home, monkeypatch, desktop_preflight):
    import threading
    from pronis_recovery import dialog, assistant
    client, spec = mapped_client(home, monkeypatch)
    client.act("inspect")
    started, release = threading.Event(), threading.Event()
    def wait(live, kind, **data):
        started.set()
        assert release.wait(2)
        return True
    monkeypatch.setattr(dialog, "ask", wait)
    session = client.connection.backup_session
    assert client.send("save")["busy"] and started.wait(1)
    assert "private dialog" in client.send("poll")["busy"]
    assert "error" in client.send("save") and "error" in client.send("begin")
    client.session = session.number
    assert client.send("cancel")["cancelled"]
    release.set()
    session.thread.join(1)
    assert not assistant.Guide().saved() and "error" in client.send("poll")
    client.act("begin")
    client.connection.backup_session.deadline = 0
    assert "error" in client.send("accept-plan")


def test_integrated_dialog_failures_are_safe_and_recoverable(home, monkeypatch, desktop_preflight):
    from pronis_recovery import dialog
    client, spec = mapped_client(home, monkeypatch)
    def failed(*args, **kwargs):
        raise OSError("private-marker", str(home))
    monkeypatch.setattr(dialog, "ask", failed)
    failure = client.act("browse-1")
    assert "private-marker" not in str(failure) and str(home) not in str(failure)
    assert all(row["selected"] for row in client.act("adjust")["rows"])
    monkeypatch.setattr(dialog, "ask", lambda *a, **k: (_ for _ in ()).throw(dialog.Unavailable()))
    guidance = client.act("browse-1")["body"]
    assert all(word in guidance for word in ("GTK 3", "Cancel setup", "Open local setup", "libadwaita 1.7"))
    client.send("cancel")


def test_integrated_dialog_fixed_transport_and_unavailable_desktop(home, monkeypatch):
    from pronis_recovery import dialog
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with pytest.raises(dialog.Unavailable):
        dialog.ask(lambda: True, "pick", name="1", item={"path": str(home)})
    monkeypatch.setenv("DISPLAY", ":fixture")
    monkeypatch.setenv("RESTIC_PASSWORD", "unused-fixture")
    seen = []
    class Process:
        returncode = 0
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            pass
        def poll(self):
            return self.returncode
        def communicate(self, raw, timeout):
            assert json.loads(raw)["item"]["path"] == str(home)
            return b"null", None
    def launch(args, **kw):
        assert args == ["/usr/bin/python3", "-I", "-B", str(HERE / "pronis_recovery/dialog.py")]
        assert "RESTIC_PASSWORD" not in kw["env"] and kw["stderr"] == dialog.subprocess.DEVNULL
        seen.append(args)
        return Process()
    monkeypatch.setattr(dialog.subprocess, "Popen", launch)
    assert dialog.ask(lambda: True, "pick", name="1", item={"path": str(home)}) is None
    assert seen


def test_integrated_offline_locations_available_without_attestation(home, monkeypatch, desktop_preflight):
    from pronis_recovery import dialog, desk
    client, spec = saved_client(home, monkeypatch)
    seen = []
    monkeypatch.setattr(dialog, "ask", lambda live, kind, **data: seen.append((kind, data)))
    keys = client.act("show-keys")
    assert "primary.key" in str(seen) and str(desk.root()) in str(seen)
    assert "primary.key" not in str(keys) and str(home) not in str(keys)
    with desk.locked() as state:
        assert "offline" not in state
    client.send("cancel")


def test_integrated_schedule_shows_the_checked_spec_not_a_second_read(media, home, monkeypatch):
    import time
    from pronis_recovery import assistant, dialog
    fixed_secondary(monkeypatch, int(time.time()))
    client = SetupClient()
    client.act("begin")
    client.act("accept-plan")
    reads, seen = [], []
    def swapped(self):
        reads.append(True)
        return media[1] if len(reads) == 1 else media[1] | {"primary": str(home / "other")}
    monkeypatch.setattr(assistant.Guide, "saved", swapped)
    monkeypatch.setattr(dialog, "ask", lambda *a, **k: seen.append(k))
    client.act("automation")
    client.act("activate")
    assert media[1]["primary"] in str(seen) and str(home / "other") not in str(seen)
    client.send("cancel")


def test_integrated_busy_start_gives_an_actionable_retry(home):
    from pronis_recovery import desk
    agreed()
    client = SetupClient()
    with desk.locked():
        page = client.act("begin")
        assert "Another check" in page["body"] and "retry" in str(page)
    assert client.act("retry")["step"] == 1
    client.send("cancel")


def setup_row(monkeypatch, *, restic, hold=0.0, tools=("apt",)):
    """The setup card's row, with the worker's lock held for `hold` seconds by someone else."""
    import runpy
    import threading
    import time

    from pronis_recovery import desk

    provider = runpy.run_path(str(Path(__file__).with_name("setup_steps.py")))
    real = provider["os"].path.lexists
    monkeypatch.setattr(provider["os"].path, "lexists", lambda p: restic if p == "/usr/bin/restic" else real(p))
    monkeypatch.setattr(provider["shutil"], "which", lambda tool: f"/usr/bin/{tool}" if tool in tools else None)
    held = threading.Event()

    def holder():
        with desk.locked():
            held.set()
            time.sleep(hold)

    thread = threading.Thread(target=holder)
    if hold:
        thread.start()
        assert held.wait(5)
    try:
        return provider["steps"](None)[0]
    finally:
        if hold:
            thread.join()


@pytest.mark.parametrize("tools, command", [(("apt",), "sudo apt install restic"),
                                            (("pacman",), "sudo pacman -S restic"),
                                            (("dnf",), "sudo dnf install restic"),
                                            ((), "install restic with your package manager")])
def test_setup_row_names_the_missing_package_and_its_command(monkeypatch, tools, command):
    row = setup_row(monkeypatch, restic=False, tools=tools)
    assert not row["ok"] and row["missing"] == ["restic"] and row["fix"] == command
    assert command in row["detail"] and len(row["detail"]) <= 140  # the card cuts a longer line


def test_setup_row_waits_for_the_panel_reading_at_the_same_moment(monkeypatch):
    # A page load asks for both: the one without the lock showed the wrong line.
    row = setup_row(monkeypatch, restic=True, hold=0.4)
    assert "no checked backup yet" in row["detail"] and row["fix"] is None


def test_setup_row_stays_quiet_while_a_backup_holds_the_lock(monkeypatch):
    assert setup_row(monkeypatch, restic=True, hold=4)["ok"]

def test_interview_only_offers_relevant_questions_and_never_uses_untrusted_text(home):
    from pronis_recovery import interview

    facts = {"files": ["docs", "phone"], "existing": "sync"}
    before = list(home.iterdir())
    manual = interview.turn(facts, "manual")
    assert manual["topic"] == "upload" and manual["mode"] == "manual"
    assert interview.turn(facts, "own-local") == manual | {"mode": "unavailable"}
    for bad in ({"files": []}, {"files": ["docs"] * 2}, {"files": ["phone", "private"]}, {"path": "private"},
                {"kit": "tested"}, {"existing": []}, {"drives": "private"}, {"offsite": "yes"},
                {"files": ["docs"], "upload": "nextcloud"}, {"budget": "buy"}):
        with pytest.raises(ValueError):
            interview.turn(facts | bad, "own-local")
    for mode in (None, True, "any-local", "tier:cloud"):
        with pytest.raises(ValueError):
            interview.turn(facts, mode)
    assert list(home.iterdir()) == before


def test_interview_distinct_proposals_and_non_negotiable_gaps(home):
    from pronis_recovery import interview

    def propose(facts):
        result = interview.turn(facts, "manual")
        assert result["topic"] == "proposal" and result["assumptions"]
        text = " ".join(result["notes"])
        assert "restore" in text and not any(mark in text for mark in ("€", "$", "£"))
        return result, text

    base = dict(files=["phone", "docs"], existing="sync", upload="nextcloud", originals="partial",
                received="no", drives="two", offsite="yes", loss="hours", restore="urgent")
    cloud, text = propose(base | {"delay": "unknown"})
    assert cloud["focus"] == "received" and cloud["drive"] == "two"
    assert all(s in text for s in ("Nextcloud", "not a backup", "configuration", "database", "versioned",
                                   "missing", "offsite", "few hours", "test the restore"))
    rotation, other = propose(base | {"received": "yes", "originals": "yes"})
    assert rotation["focus"] == "rotate" and rotation["title"] != cloud["title"]
    assert "Nextcloud" in other and "not a backup" in other
    local = dict(base, upload="phone", host="none", upkeep="yes", budget="buy", originals="yes")
    del local["received"]
    hub, text = propose(local | {"offsite": "no"})
    assert hub["focus"] == "hub" and "provision" in text and "patch" in text and "power" in text
    assert "Nextcloud" in text and "manual" in text
    direct, text = propose(local | {"budget": "reuse", "offsite": "no", "restore": "wait"})
    assert direct["mode"] == "manual" and direct["focus"] == "direct" and direct["drive"] == "one"
    assert "no server" in text and "site loss" in text
    nas, text = propose(local | {"budget": "reuse", "host": "nas", "offsite": "no"})
    assert nas["focus"] == "hub" and "NAS" in str(nas["assumptions"])
    empty, text = propose(dict(files=["docs"], existing="none", host="pc", upkeep="no",
                               drives="zero", loss="day", restore="wait"))
    assert empty["drive"] == "zero" and "separate drive" in text and "phone" not in text
    assert "Nextcloud" not in text and "not protected" in text

def test_offline_handbook_identifies_bytes_dates_and_custody_without_keys(media, monkeypatch, home):
    import time
    from pronis_recovery import desk, owner

    instant = int(time.time())
    fixed_secondary(monkeypatch, instant)
    with desk.locked() as state:
        state["proof"].update(checked=instant - 20, full=instant - 20, captured=instant - 50)
        desk.store(state)
    path = Path(owner.kit()["kit"])
    book = path.read_text()
    assert path.stat().st_mode & 0o077 == 0
    assert f"Restore compared: {owner._utc(instant - 20)}" in book
    assert f"Set 2 · primary export as of {owner._utc(instant - 23 * 3600)}" in book
    assert all(text in book for text in ("offline", "separate encrypted", "key file", "not the phone",
                                          "configuration and database", "sync off", "--verify"))
    assert str(home) not in book
    for name in ("primary", "second"):
        assert (desk.root() / (name + ".key")).read_text().strip() not in book
    with desk.locked() as state:
        state["proof"].update(verified=[])
        desk.store(state)
    primary = Path(owner.kit()["kit"]).read_text().split("## Primary")[1].split("## Second")[0]
    assert "metadata only" in primary and "Restore compared:" not in primary


def test_planner_probes_transfer_gap_before_proposing_and_never_erases_it():
    from pronis_recovery import interview

    facts = dict(files=["phone"], existing="sync", upload="nextcloud", originals="yes",
                 received="no", drives="one", loss="hours", restore="urgent")
    follow = interview.turn(facts, "manual")
    assert follow["topic"] == "delay" and "uploads" in follow["title"]
    answered = facts | {"delay": "wifi"}
    finish = interview.turn(answered, "manual")
    assert finish["topic"] == "proposal" and finish["mode"] == "manual"
    assert "Wi-Fi" in str(finish["notes"]) and "missing" in str(finish["notes"])
    with pytest.raises(ValueError):
        interview.turn(answered | {"received": "yes"}, "manual")
    assert interview.turn(facts | {"received": "yes"}, "manual")["topic"] == "proposal"


def test_planning_has_no_context_transport_or_persistent_side_effects(home, monkeypatch):
    """Run the real private handler with no inference modules, under socket and write guards."""
    import asyncio
    import importlib
    import socket
    import subprocess
    from types import ModuleType, SimpleNamespace
    from pronis_recovery import desk

    attempts = []

    def forbidden(*args, **kwargs):
        attempts.append(True)
        raise AssertionError("Planning attempted I/O")

    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.invalid:8080")
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setitem(sys.modules, "surface", ModuleType("surface"))
    monkeypatch.setitem(sys.modules, "surface.handlers", SimpleNamespace(
        COCKPIT_ONLY="cockpit", handles=lambda *a, **kw: lambda fn: fn))
    for key in ("surface.llm", "surface.config", "httpx", "context"):
        monkeypatch.setitem(sys.modules, key, None)
    monkeypatch.delitem(sys.modules, "pronis_recovery.handlers", raising=False)
    handler = importlib.import_module("pronis_recovery.handlers")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(desk, "request", forbidden)
    monkeypatch.setattr(desk, "store", forbidden)
    connection = SimpleNamespace(close_code=None)
    replies = []

    async def private(channel, name, produce):
        assert channel is connection and name == "backup.read"
        replies.append(produce())

    before = list(home.rglob("*"))
    packet = dict(type="backup.request", action="interview", revision="", facts=dict(files=["phone"], existing="sync"))
    for n, mode in enumerate(("manual", "own-local", "box:other"), 1):
        asyncio.run(handler.on_backup(SimpleNamespace(private=private), connection, SimpleNamespace(principal="cockpit"),
                                      packet | {"mode": mode, "requestId": n}))
    assert replies[0]["turn"]["topic"] == "upload"
    assert replies[1]["turn"]["mode"] == "unavailable" and "error" in replies[2]
    assert "disabled" in handler.respond(None, {"action": "advice"})["error"]
    assert not attempts and list(home.rglob("*")) == before
    assert vars(connection) == {"close_code": None, "backup_interview_number": 3}

@pytest.mark.parametrize("installed", ["gtk3-only", "old-adwaita"])
def test_separate_guide_falls_back_to_gtk3_in_clean_process(home, monkeypatch, installed):
    from types import SimpleNamespace
    from pronis_recovery import window

    def require_version(name, version):
        if installed == "gtk3-only" and (name, version) == ("Gtk", "4.0"):
            raise ValueError("GTK 4 missing")

    monkeypatch.setenv("DISPLAY", ":synthetic")
    monkeypatch.setitem(sys.modules, "gi", SimpleNamespace(require_version=require_version))
    monkeypatch.setitem(sys.modules, "gi.repository", SimpleNamespace(Gtk=object(), GLib=object(),
                        Pango=object(), Adw=SimpleNamespace(get_minor_version=lambda: 6)))
    replacements = []

    def replace(binary, args):
        replacements.append((binary, args))
        raise SystemExit

    monkeypatch.setattr(window.os, "execv", replace)
    with pytest.raises(SystemExit):
        window.run()
    entry = HERE / "pronis_recovery/desktop3.py"
    assert replacements == [("/usr/bin/python3", ["/usr/bin/python3", "-I", "-B", str(entry)])]
    assert entry.is_file() and not list(home.iterdir())


def test_gtk3_card_and_exact_paths_are_selectable_and_cancel_keeps_choice(home):
    from unittest.mock import Mock
    from pronis_recovery import assistant, desktop3

    ui = desktop3.Desktop.__new__(desktop3.Desktop)
    ui.Gtk, ui.Pango, ui.content, ui.window = Mock(), Mock(), Mock(), Mock()
    ui.page, ui.button, ui.page_id, ui.missing, ui.primary = Mock(), Mock(), 1, set(), None
    labels = {}
    ui.Gtk.Label.side_effect = lambda label, **kw: labels.setdefault(label, Mock())
    card = home / "Card <&>.md"
    card.write_text("Snapshot: abc123\nrestic restore --verify")
    ui.show_kit(card)
    labels[card.read_text()].set_selectable.assert_called_with(True)
    labels[str(card)].set_selectable.assert_called_with(True)
    ui.text("Instructions")
    labels["Instructions"].set_selectable.assert_not_called()

    prior = str(home / "Prior <&>")
    selected = Mock()
    ui.row("Files", assistant.Location("Documents", "Folder", "folder", path=prior), "1", selected)
    browse = ui.button.call_args.args[2]
    dialog = ui.Gtk.FileChooserDialog.return_value
    dialog.run.return_value = ui.Gtk.ResponseType.CANCEL
    browse()
    selected.assert_not_called()
    labels[prior].set_text.assert_not_called()
    labels[prior].set_selectable.assert_called_with(True)
    dialog.run.return_value = ui.Gtk.ResponseType.ACCEPT
    dialog.get_filename.return_value = str(home)
    browse()
    selected.assert_called_once_with(str(home))
    labels[prior].set_text.assert_called_once_with(str(home))
