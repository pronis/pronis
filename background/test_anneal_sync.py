"""What the anneal sync must keep true: an episode crosses once however often
the job runs, nothing is imported into a store a server holds open, an
unreachable server changes nothing, and continuity only ever travels down.

Two throwaway stores and a fake ssh that maps the "remote" to a directory; the
holder check is monkeypatched. Nothing touches `~/.levain` or a network.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

import anneal_sync

FAKE_SSH = """#!/bin/sh
# Last argument is the remote command, as with ssh; run it with the remote's HOME.
[ -n "$FAKE_SSH_DOWN" ] && exit 255
for a; do cmd=$a; done
HOME="$FAKE_REMOTE_HOME" exec sh -c "$cmd"
"""


def cli(db: Path, *args: str) -> str:
    return subprocess.run(
        [anneal_sync.find_cli(), "--db", str(db), *args],
        capture_output=True, text=True, check=True, timeout=60,
    ).stdout


def episode_ids(db: Path) -> list[str]:
    out = db.parent / "dump.json"
    cli(db, "export", "-o", str(out))
    return [e["id"] for e in json.loads(out.read_text())["episodes"]]


@pytest.fixture
def boxes(tmp_path, monkeypatch):
    client, server = tmp_path / "client", tmp_path / "server"
    for d in (client, server):
        d.mkdir()
        cli(d / "memory.db", "init")
    cli(client / "memory.db", "record", "written offline on the client")
    ssh = tmp_path / "fake-ssh"
    ssh.write_text(FAKE_SSH)
    ssh.chmod(ssh.stat().st_mode | stat.S_IXUSR)
    remote_home = tmp_path / "remote-home"
    inbox = remote_home / ".local/state/anneal-sync/inbox"
    monkeypatch.setenv("FAKE_REMOTE_HOME", str(remote_home))
    monkeypatch.delenv("FAKE_SSH_DOWN", raising=False)
    monkeypatch.setenv("ANNEAL_SYNC_SSH", str(ssh))
    monkeypatch.setenv("ANNEAL_SYNC_STORE", str(client / "memory.db"))
    monkeypatch.setenv("ANNEAL_SYNC_INBOX", str(inbox))
    monkeypatch.setenv("ANNEAL_SYNC_STATE", str(tmp_path / "state"))
    # The server's continuity lives at the remote's ~/.levain/.levain.
    remote_levain = remote_home / ".levain/.levain"
    remote_levain.mkdir(parents=True)
    (remote_levain / "memory.continuity.md").write_text("server continuity\n")
    return client, server, inbox, remote_levain


def as_client(monkeypatch):
    monkeypatch.setenv("ANNEAL_SYNC_HOSTNAME", "omarchy")


def as_server(monkeypatch, server: Path):
    monkeypatch.setenv("ANNEAL_SYNC_HOSTNAME", anneal_sync.SERVER_HOST)
    monkeypatch.setenv("ANNEAL_SYNC_STORE", str(server / "memory.db"))


def test_push_then_import_twice_leaves_one_copy(boxes, monkeypatch):
    client, server, inbox, _ = boxes
    sent = episode_ids(client / "memory.db")
    assert len(sent) == 1
    for _ in range(2):
        as_client(monkeypatch)
        assert anneal_sync.main(["push"]) == 0
        as_server(monkeypatch, server)
        monkeypatch.setattr(anneal_sync, "holders", lambda db: [])
        assert anneal_sync.main(["import"]) == 0
    assert episode_ids(server / "memory.db") == sent
    # The same export arriving again (a retry after a lost ack) is still one copy.
    done = sorted((inbox / "done").iterdir())
    assert done
    (inbox / "again.json").write_text(done[0].read_text())
    assert anneal_sync.main(["import"]) == 0
    assert episode_ids(server / "memory.db") == sent


def test_import_with_a_holder_leaves_the_file(boxes, monkeypatch):
    client, server, inbox, _ = boxes
    as_client(monkeypatch)
    anneal_sync.main(["push"])
    waiting = sorted(inbox.glob("*.json"))
    assert len(waiting) == 1
    as_server(monkeypatch, server)
    monkeypatch.setattr(anneal_sync, "holders", lambda db: [4242])
    assert anneal_sync.main(["import"]) == 0
    assert sorted(inbox.glob("*.json")) == waiting
    assert episode_ids(server / "memory.db") == []


def test_unreachable_server_changes_nothing(boxes, monkeypatch, tmp_path):
    client, _, inbox, _ = boxes
    as_client(monkeypatch)
    monkeypatch.setenv("FAKE_SSH_DOWN", "1")
    before = (client / "memory.db").read_bytes()
    assert anneal_sync.main(["push"]) == 0
    assert not inbox.exists()
    assert not (client / "memory.continuity.md").exists()
    assert (client / "memory.db").read_bytes() == before
    assert not (tmp_path / "state").exists()  # not marked as sent, so it retries


def test_continuity_goes_down_never_up(boxes, monkeypatch):
    client, _, _, remote_levain = boxes
    (client / "memory.continuity.md").write_text("client scribble\n")
    as_client(monkeypatch)
    assert anneal_sync.main(["push"]) == 0
    assert (client / "memory.continuity.md").read_text() == "server continuity\n"
    # Server file untouched, and no client temp file left behind.
    assert (remote_levain / "memory.continuity.md").read_text() == "server continuity\n"
    assert not list(client.glob("*.tmp*"))


def test_each_half_refuses_the_wrong_host(boxes, monkeypatch, capsys):
    client, server, inbox, _ = boxes
    monkeypatch.setenv("ANNEAL_SYNC_HOSTNAME", anneal_sync.SERVER_HOST)
    assert anneal_sync.main(["push"]) == 0
    assert not inbox.exists()
    as_client(monkeypatch)
    assert anneal_sync.main(["import"]) == 0
    assert "refus" in capsys.readouterr().out


def test_holder_scan_sees_an_open_file(tmp_path):
    db = tmp_path / "memory.db"
    db.write_text("x")
    assert anneal_sync.holders(db) == []
    with open(db) as _held:
        assert os.getpid() in anneal_sync.holders(db)
