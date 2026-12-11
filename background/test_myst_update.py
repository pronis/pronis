"""`myst_update`: recreate the node on a newer image with the same settings, or roll back."""

from __future__ import annotations

import copy
import json
import subprocess

import pytest

from background import myst_update

OLD, NEW = "sha256:old", "sha256:new"
PATH = "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# Shaped like `docker inspect myst` on the owner's box (2026-11-30), trimmed to what is read.
NODE = {
    "Name": "/myst", "Image": OLD, "RestartCount": 0, "State": {"Running": True},
    "Config": {"Image": "mysteriumnetwork/myst:1.39.9-alpine", "Env": [PATH], "Labels": {},
               "Cmd": ["--ui.address=0.0.0.0", "service", "--agreed-terms-and-conditions"]},
    "HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}, "NetworkMode": "host",
                   "CapAdd": ["CAP_NET_ADMIN"], "Privileged": False, "Devices": [],
                   "PortBindings": {},
                   "LogConfig": {"Type": "json-file", "Config": {"max-file": "2", "max-size": "10m"}}},
    "Mounts": [{"Type": "volume", "Name": "myst-data", "Source": "/var/lib/docker/volumes/myst-data/_data",
                "Destination": "/var/lib/mysterium-node", "RW": True}],
}
LOG = ("\x1b[90m2026-11-30T09:25:49\x1b[0m DBG > Published topic=\"Service status\" "
       "event={ID:x ProviderID:0x… Type:dvpn Status:Running}\n"
       "DBG > Published topic=\"Service status\" event={ID:y Type:scraping Status:Running}\n")


class Docker:
    """A fake `docker` holding containers by name and images by reference."""

    def __init__(self, latest: str = NEW, log: str = LOG, starts: bool = True) -> None:
        self.containers = {"myst": copy.deepcopy(NODE)}
        self.images = {"mysteriumnetwork/myst:latest-alpine": {"Id": latest},
                       OLD: {"Id": OLD, "Config": {"Env": [PATH]}}}
        self.log, self.starts, self.calls = log, starts, []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        verb, rest = cmd[1], cmd[2:]
        ok = subprocess.CompletedProcess(cmd, 0, "", "")
        if verb == "inspect":
            got = self.containers.get(rest[0]) or self.images.get(rest[0])
            return ok if not got else subprocess.CompletedProcess(cmd, 0, json.dumps([got]), "")
        if verb == "rename":
            self.containers[rest[1]] = self.containers.pop(rest[0])
            self.containers[rest[1]]["Name"] = "/" + rest[1]
        elif verb == "rm":
            self.containers.pop(rest[-1], None)
        elif verb == "run":
            if not self.starts:
                return subprocess.CompletedProcess(cmd, 125, "", "boom")
            self.containers["myst"] = {"Name": "/myst", "Image": NEW, "RestartCount": 0,
                                       "State": {"Running": True}}
        elif verb == "logs":
            return subprocess.CompletedProcess(cmd, 0, "", self.log)
        return ok


@pytest.fixture(autouse=True)
def _name(monkeypatch):
    monkeypatch.delenv("PRONIS_MYST_CONTAINER", raising=False)


def test_target_keeps_the_flavour():
    assert myst_update.target("mysteriumnetwork/myst:1.39.9-alpine") == "mysteriumnetwork/myst:latest-alpine"
    assert myst_update.target("mysteriumnetwork/myst:1.39.9") == "mysteriumnetwork/myst:latest"
    assert myst_update.target("mysteriumnetwork/myst") == "mysteriumnetwork/myst:latest"
    assert myst_update.target("localhost:5000/myst:1.0-alpine") == "localhost:5000/myst:latest-alpine"


def test_a_newer_image_recreates_the_node_with_every_setting():
    docker = Docker()
    code, said = myst_update.update(docker, wait_s=0, poll_s=0)
    assert code == 0 and "updated" in said
    (run,) = [c for c in docker.calls if c[1] == "run"]
    assert run == ["docker", "run", "-d", "--name", "myst", "--restart", "unless-stopped",
                   "--network", "host", "--cap-add", "CAP_NET_ADMIN",
                   "-v", "myst-data:/var/lib/mysterium-node",
                   "--log-driver", "json-file", "--log-opt", "max-file=2", "--log-opt", "max-size=10m",
                   "mysteriumnetwork/myst:latest-alpine",
                   "--ui.address=0.0.0.0", "service", "--agreed-terms-and-conditions"]
    assert docker.containers["myst-previous"]["Image"] == OLD


def test_the_same_image_changes_nothing():
    docker = Docker(latest=OLD)
    code, said = myst_update.update(docker, wait_s=0, poll_s=0)
    assert code == 0 and "already" in said
    assert not [c for c in docker.calls if c[1] in ("run", "rename", "stop", "rm")]


@pytest.mark.parametrize("docker", [Docker(log=LOG.replace("Status:Running}\n", "Status:Error}\n", 1)),
                                    Docker(starts=False)])
def test_an_unhealthy_node_is_put_back(docker):
    code, said = myst_update.update(docker, wait_s=0, poll_s=0)
    assert code == 1 and "put back" in said
    assert docker.containers["myst"]["Image"] == OLD
    assert "myst-previous" not in docker.containers
    assert ["docker", "start", "myst"] in docker.calls


@pytest.mark.parametrize(("key", "value"), [("Privileged", True), ("Devices", [{"PathOnHost": "/dev/net/tun"}])])
def test_a_setting_it_cannot_carry_leaves_the_node_alone(key, value):
    docker = Docker()
    docker.containers["myst"]["HostConfig"][key] = value
    code, said = myst_update.update(docker, wait_s=0, poll_s=0)
    assert code == 1 and "left as it is" in said
    assert "myst" in docker.containers and not [c for c in docker.calls if c[1] in ("run", "rename")]


def test_no_container_is_no_node():
    docker = Docker()
    docker.containers.clear()
    assert myst_update.update(docker) == (0, "No container named myst: no node on this box.")
