"""What the anneal sync must keep true: an episode crosses once however often
the job runs, nothing is imported into a store a server holds open, an unchanged
store never rewrites the synced file, and each half refuses the other box.

Two throwaway stores and one directory standing in for the synced
`~/.levain/sync`; the holder check is monkeypatched. Nothing touches
`~/.levain` or a network.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

import anneal_sync


def cli(db: Path, *args: str) -> str:
    return subprocess.run(
        [anneal_sync.find_cli(), "--db", str(db), *args],
        capture_output=True, text=True, check=True, timeout=60,
    ).stdout


def episode_ids(db: Path) -> list[str]:
    out = db.parent / "dump.json"
    out.unlink(missing_ok=True)  # anneal-memory 1.0.1 export refuses to overwrite
    cli(db, "export", "-o", str(out))
    return sorted(e["id"] for e in json.loads(out.read_text())["episodes"])


@pytest.fixture
def boxes(tmp_path, monkeypatch):
    client, server = tmp_path / "client", tmp_path / "server"
    for d in (client, server):
        d.mkdir()
        cli(d / "memory.db", "init")
    cli(client / "memory.db", "record", "written offline on the client")
    sync = tmp_path / "sync"
    monkeypatch.setenv("ANNEAL_SYNC_DIR", str(sync))
    monkeypatch.setenv("ANNEAL_SYNC_SERVER_HOST", "the-server")
    return client, server, sync


def as_client(monkeypatch, client: Path):
    monkeypatch.setenv("ANNEAL_SYNC_HOSTNAME", "omarchy")
    monkeypatch.setenv("ANNEAL_SYNC_STORE", str(client / "memory.db"))
    monkeypatch.setenv("ANNEAL_SYNC_STATE", str(client / "state"))


def as_server(monkeypatch, server: Path, held: list[int] | None = None):
    monkeypatch.setenv("ANNEAL_SYNC_HOSTNAME", "the-server")
    monkeypatch.setenv("ANNEAL_SYNC_STORE", str(server / "memory.db"))
    monkeypatch.setenv("ANNEAL_SYNC_STATE", str(server / "state"))
    monkeypatch.setattr(anneal_sync, "holders", lambda db: list(held or []))


def test_push_then_import_twice_leaves_one_copy(boxes, monkeypatch):
    client, server, _ = boxes
    sent = episode_ids(client / "memory.db")
    assert len(sent) == 1
    for _ in range(2):
        as_client(monkeypatch, client)
        assert anneal_sync.main(["push"]) == 0
        as_server(monkeypatch, server)
        assert anneal_sync.main(["import"]) == 0
    assert episode_ids(server / "memory.db") == sent


def test_a_new_episode_reaches_the_server(boxes, monkeypatch):
    client, server, _ = boxes
    as_client(monkeypatch, client)
    anneal_sync.main(["push"])
    as_server(monkeypatch, server)
    anneal_sync.main(["import"])
    cli(client / "memory.db", "record", "a second thought, later")
    as_client(monkeypatch, client)
    anneal_sync.main(["push"])
    as_server(monkeypatch, server)
    anneal_sync.main(["import"])
    assert len(episode_ids(server / "memory.db")) == 2
    assert episode_ids(server / "memory.db") == episode_ids(client / "memory.db")


def test_import_with_a_holder_waits_then_lands(boxes, monkeypatch):
    client, server, _ = boxes
    as_client(monkeypatch, client)
    anneal_sync.main(["push"])
    as_server(monkeypatch, server, held=[4242])
    assert anneal_sync.main(["import"]) == 0
    assert episode_ids(server / "memory.db") == []
    as_server(monkeypatch, server)
    assert anneal_sync.main(["import"]) == 0
    assert len(episode_ids(server / "memory.db")) == 1


def test_an_unchanged_store_leaves_the_synced_file_alone(boxes, monkeypatch):
    client, _, sync = boxes
    as_client(monkeypatch, client)
    anneal_sync.main(["push"])
    out = sync / "omarchy.json"
    first = out.stat().st_mtime_ns, out.read_bytes()
    anneal_sync.main(["push"])
    assert (out.stat().st_mtime_ns, out.read_bytes()) == first
    assert sorted(p.name for p in sync.iterdir()) == ["omarchy.json"]


def test_each_half_refuses_the_wrong_host(boxes, monkeypatch, capsys):
    client, server, sync = boxes
    as_server(monkeypatch, server)
    monkeypatch.setenv("ANNEAL_SYNC_STORE", str(client / "memory.db"))
    assert anneal_sync.main(["push"]) == 0
    assert not sync.exists()
    assert "refusing to push" in capsys.readouterr().out
    as_client(monkeypatch, client)
    assert anneal_sync.main(["import"]) == 0
    assert "refusing to import" in capsys.readouterr().out


def test_no_server_set_does_nothing(boxes, monkeypatch, tmp_path, capsys):
    client, _, sync = boxes
    monkeypatch.delenv("ANNEAL_SYNC_SERVER_HOST")
    monkeypatch.setattr(anneal_sync, "OVERLAY", tmp_path / "absent.toml")
    as_client(monkeypatch, client)
    assert anneal_sync.main([]) == 0
    assert not sync.exists()
    assert "no server set" in capsys.readouterr().out


def test_the_overlay_names_the_server(monkeypatch, tmp_path):
    monkeypatch.delenv("ANNEAL_SYNC_SERVER_HOST", raising=False)
    overlay = tmp_path / "dream.local.toml"
    overlay.write_text('[operator.gates]\nafk = true\n\n[anneal_sync]\nserver_host = "box-a"\n')
    monkeypatch.setattr(anneal_sync, "OVERLAY", overlay)
    assert anneal_sync.server_host() == "box-a"


def test_holder_scan_sees_an_open_file(tmp_path):
    db = tmp_path / "memory.db"
    db.write_text("x")
    assert anneal_sync.holders(db) == []
    with open(db) as _held:
        assert os.getpid() in anneal_sync.holders(db)


def _fake_cli(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


def test_find_cli_takes_the_pinned_binary_before_the_path(tmp_path, monkeypatch):
    home, other = tmp_path / "home", tmp_path / "other"
    pinned = _fake_cli(home / ".local/bin/anneal-memory")
    _fake_cli(other / "anneal-memory")
    monkeypatch.delenv("ANNEAL_SYNC_CLI", raising=False)
    monkeypatch.setattr(anneal_sync, "_home", lambda: home)
    monkeypatch.setenv("PATH", str(other))
    assert anneal_sync.find_cli() == str(pinned)


def test_find_cli_never_falls_back_to_the_levain_venv(tmp_path, monkeypatch):
    home = tmp_path / "home"
    _fake_cli(home / ".local/share/pipx/venvs/levain/bin/anneal-memory")
    monkeypatch.delenv("ANNEAL_SYNC_CLI", raising=False)
    monkeypatch.setattr(anneal_sync, "_home", lambda: home)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    with pytest.raises(FileNotFoundError):
        anneal_sync.find_cli()


def test_the_server_publishes_its_continuity_for_the_other_box_even_while_its_store_is_held(boxes, monkeypatch):
    # anneal 4.x re-projects a synced continuity file from the client's own store, so the
    # server's file reaches the client as its own name in the sync folder instead.
    _, server, sync = boxes
    as_server(monkeypatch, server, held=[4242])
    (server / "memory.continuity.md").write_text("# Memory\n- the server's wrap\n")
    assert anneal_sync.main([]) == 0
    published = sync / "the-server.continuity.md"
    assert published.read_text() == "# Memory\n- the server's wrap\n"
    assert not list(sync.glob(".*tmp"))


def test_an_unchanged_continuity_is_not_rewritten_and_a_client_never_publishes(boxes, monkeypatch):
    client, server, sync = boxes
    as_server(monkeypatch, server)
    (server / "memory.continuity.md").write_text("# Memory\n- one\n")
    anneal_sync.main([])
    published = sync / "the-server.continuity.md"
    os.utime(published, (1, 1))
    anneal_sync.main([])
    assert published.stat().st_mtime == 1
    as_client(monkeypatch, client)
    (client / "memory.continuity.md").write_text("# Memory\n- the client's own projection\n")
    anneal_sync.main([])
    assert not (sync / "omarchy.continuity.md").exists()
