"""`myst_update`: recreate the node on a newer image with the same settings, or roll back."""

from __future__ import annotations

import copy
import json
import subprocess
from datetime import datetime, timezone

import pytest

import release_gate
from background import myst_update
from test_release_gate import COMPARE, HOLD, NOW, Model, make_fetch, rel

OLD, NEW = "sha256:old", "sha256:new"
PATH = "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# Shaped like `docker inspect myst` on the owner's box (2026-11-30), trimmed to what is read.
NODE = {
    "Name": "/myst", "Image": OLD, "RestartCount": 0, "State": {"Running": True},
    "Config": {"Image": "mysteriumnetwork/myst:latest-alpine", "Env": [PATH], "Labels": {},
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

    def __init__(self, latest: str = NEW, log: str = LOG, starts: bool = True, version: str = "1.41.0") -> None:
        self.containers = {"myst": copy.deepcopy(NODE)}
        self.version = version
        self.images = {"mysteriumnetwork/myst:1.42.0-alpine": {"Id": latest},
                       OLD: {"Id": OLD, "Config": {"Env": [PATH]}}}
        self.log, self.starts, self.calls = log, starts, []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        verb, rest = cmd[1], cmd[2:]
        ok = subprocess.CompletedProcess(cmd, 0, "", "")
        if verb == "inspect":
            got = self.containers.get(rest[0]) or self.images.get(rest[0])
            return ok if not got else subprocess.CompletedProcess(cmd, 0, json.dumps([got]), "")
        if verb == "exec":
            out = f"Mysterium Node\n  Version: {self.version}\n  Build info: x\n"
            return subprocess.CompletedProcess(cmd, 0 if self.version else 1, out if self.version else "", "")
        if verb == "rename":
            self.containers[rest[1]] = self.containers.pop(rest[0])
            self.containers[rest[1]]["Name"] = "/" + rest[1]
        elif verb == "rm":
            self.containers.pop(rest[-1], None)
        elif verb == "image" and rest[0] == "rm":
            if any(c["Image"] == rest[-1] for c in self.containers.values()):
                return subprocess.CompletedProcess(cmd, 1, "", "image is being used")
            self.images.pop(rest[-1], None)
        elif verb == "run":
            if not self.starts:
                return subprocess.CompletedProcess(cmd, 125, "", "boom")
            self.containers["myst"] = {"Name": "/myst", "Image": NEW, "RestartCount": 0,
                                       "State": {"Running": True}}
        elif verb == "logs":
            return subprocess.CompletedProcess(cmd, 0, "", self.log)
        return ok


RELEASES = [rel("1.42.0", "2026-12-14T07:58:20Z"), rel("1.41.0", "2026-11-01T10:00:00Z")]


@pytest.fixture(autouse=True)
def _name(tmp_path, monkeypatch):
    monkeypatch.delenv("PRONIS_MYST_CONTAINER", raising=False)
    monkeypatch.delenv("PRONIS_MYST_SOAK_HOURS", raising=False)
    monkeypatch.setenv("PRONIS_JOB_MODEL", "haiku")
    monkeypatch.setenv("PRONIS_JOB_REPORT", str(tmp_path / "report.txt"))
    monkeypatch.setattr(release_gate, "pronis_home", lambda kind: tmp_path / "home" / kind)


def go(docker, model=None, releases=RELEASES, now=NOW):
    model = model or Model()
    return myst_update.update(docker, wait_s=0, poll_s=0, fetch=make_fetch(releases), now=lambda: now,
                              run_model=model), model


def chk(docker, releases=RELEASES, now=NOW):
    return myst_update.check(docker, fetch=make_fetch(releases), now=lambda: now)


def pulls(docker):
    return [c for c in docker.calls if c[1] == "pull"]


def test_image_for_keeps_repo_and_flavour():
    f = myst_update.image_for
    assert f("mysteriumnetwork/myst:latest-alpine", "1.42.0") == "mysteriumnetwork/myst:1.42.0-alpine"
    assert f("mysteriumnetwork/myst:1.41.0-alpine", "1.42.0") == "mysteriumnetwork/myst:1.42.0-alpine"
    assert f("mysteriumnetwork/myst:1.41.0", "1.42.0") == "mysteriumnetwork/myst:1.42.0"
    assert f("mysteriumnetwork/myst", "1.42.0") == "mysteriumnetwork/myst:1.42.0"
    assert f("mysteriumnetwork/myst@sha256:abc", "1.42.0") == "mysteriumnetwork/myst:1.42.0"
    assert f("localhost:5000/myst:1.0-alpine", "1.42.0") == "localhost:5000/myst:1.42.0-alpine"


def test_the_soak_is_a_day_unless_the_environment_says_otherwise(monkeypatch):
    assert myst_update.soak_hours() == 24
    monkeypatch.setenv("PRONIS_MYST_SOAK_HOURS", "0.5")
    assert myst_update.soak_hours() == 0.5


def test_a_reviewed_release_is_installed_by_exact_tag_with_every_setting():
    docker = Docker()
    (code, said), model = go(docker)
    assert code == 0 and "updated from 1.41.0" in said and len(model.prompts) == 1
    assert [c[-1] for c in pulls(docker)] == ["mysteriumnetwork/myst:1.42.0-alpine"]
    (run,) = [c for c in docker.calls if c[1] == "run"]
    assert run == ["docker", "run", "-d", "--name", "myst", "--restart", "unless-stopped",
                   "--network", "host", "--cap-add", "CAP_NET_ADMIN",
                   "-v", "myst-data:/var/lib/mysterium-node",
                   "--log-driver", "json-file", "--log-opt", "max-file=2", "--log-opt", "max-size=10m",
                   "mysteriumnetwork/myst:1.42.0-alpine",
                   "--ui.address=0.0.0.0", "service", "--agreed-terms-and-conditions"]
    assert docker.containers["myst-previous"]["Image"] == OLD
    assert "updated" in open(myst_update.pronis_env("PRONIS_JOB_REPORT")).read()


def test_an_update_deletes_the_image_of_the_copy_it_replaces_and_keeps_the_way_back():
    docker = Docker()
    docker.containers["myst-previous"] = {"Name": "/myst-previous", "Image": "sha256:older",
                                          "State": {"Running": False}}
    docker.images["sha256:older"] = {"Id": "sha256:older"}
    (code, _), _ = go(docker)
    assert code == 0 and "sha256:older" not in docker.images
    assert OLD in docker.images and docker.containers["myst-previous"]["Image"] == OLD


def test_the_same_version_on_the_next_run_does_not_ask_the_model_again():
    first, model = go(Docker())
    (code, _), model2 = go(Docker(), model=model)
    assert code == 0 and len(model.prompts) == 1


def test_no_newer_release_calls_no_model_and_changes_nothing():
    docker = Docker(version="1.42.0")
    (code, said), model = go(docker)
    assert code == 0 and "no release newer" in said and not model.prompts
    assert not pulls(docker) and chk(docker)[0] == 3


def test_a_release_still_soaking_is_neither_reviewed_nor_pulled():
    docker = Docker()
    soon = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    (code, said), model = go(docker, now=soon)
    assert code == 0 and "soaking" in said and not model.prompts and not pulls(docker)
    assert chk(docker, now=soon) == (3, said.split(". ", 1)[1])


def test_a_hold_changes_nothing_reports_the_reasons_and_the_check_then_says_nothing_to_do():
    docker = Docker()
    assert chk(docker)[0] == 0
    (code, said), model = go(docker, model=Model(HOLD))
    assert code == 0 and "Touches the wallet." in said and "release_gate.py allow myst 1.42.0" in said
    assert not pulls(docker) and not [c for c in docker.calls if c[1] in ("run", "rename", "stop", "rm")]
    assert open(myst_update.pronis_env("PRONIS_JOB_REPORT")).read() == said
    code, why = chk(docker)
    assert code == 3 and "held" in why and "Touches the wallet." in why


@pytest.mark.parametrize("answer", ["fine, go ahead\nVERDICT: INSTALL", release_gate.GateError("the run died")])
def test_a_garbage_answer_or_a_failing_model_holds(answer):
    docker = Docker()
    (code, said), _ = go(docker, model=Model(answer))
    assert code == 0 and "held back" in said and not pulls(docker)


def test_no_model_set_holds_without_a_call(monkeypatch):
    monkeypatch.delenv("PRONIS_JOB_MODEL")
    docker = Docker()
    (code, said), model = go(docker)
    assert code == 0 and "held back" in said and not model.prompts and not pulls(docker)


def test_allow_turns_a_hold_into_an_install_without_a_model_call():
    go(Docker(), model=Model(HOLD))
    release_gate.allow("myst", "1.42.0")
    docker, model = Docker(), Model()
    (code, said), _ = go(docker, model=model)
    assert code == 0 and "updated" in said and not model.prompts
    assert [c[-1] for c in pulls(docker)] == ["mysteriumnetwork/myst:1.42.0-alpine"]
    assert chk(Docker())[0] == 0  # allowed, so the check still wants the install


def test_a_corrupt_state_file_stops_the_run_and_the_check_with_no_install():
    path = release_gate._state_file("myst")
    path.parent.mkdir(parents=True)
    path.write_text("[oops")
    docker = Docker()
    (code, said), model = go(docker)
    assert code == 1 and "corrupt" in said and not model.prompts and not pulls(docker)
    assert chk(docker)[0] == 1


def test_the_check_wants_a_fresh_candidate_and_pulls_and_asks_nothing():
    docker = Docker()
    code, why = chk(docker)
    assert code == 0 and "1.42.0" in why
    assert not pulls(docker) and not release_gate._state_file("myst").exists()


def test_the_check_fails_when_github_does_not_answer():
    def down(url):
        raise release_gate.GateError("GitHub did not answer")

    assert myst_update.check(Docker(), fetch=down, now=lambda: NOW)[0] == 1


def test_an_unreadable_version_changes_nothing_and_fails():
    docker = Docker(version="")
    (code, said), model = go(docker)
    assert code == 1 and "version" in said and not model.prompts and not pulls(docker)
    assert chk(docker)[0] == 1


def test_a_rollback_holds_the_release_so_it_is_not_retried_every_pass():
    docker = Docker(starts=False)
    (code, said), _ = go(docker)
    assert code == 1 and "put back" in said
    assert release_gate.verdict_of("myst", "1.42.0")["verdict"] == "HOLD"
    assert chk(docker)[0] == 3 and "put back" in open(myst_update.pronis_env("PRONIS_JOB_REPORT")).read()


def test_no_node_is_exit_three_for_the_check_and_quiet_for_the_run():
    docker = Docker()
    docker.containers.clear()
    assert chk(docker)[0] == 3
    assert go(docker)[0] == (0, "No container named myst: no node on this box.")
    assert {c[1] for c in docker.calls} == {"inspect"}


def test_the_same_image_changes_nothing():
    docker = Docker(latest=OLD)
    (code, said), _ = go(docker)
    assert code == 0 and "already" in said
    assert not [c for c in docker.calls if c[1] in ("run", "rename", "stop", "rm")]


@pytest.mark.parametrize("docker", [Docker(log=LOG.replace("Status:Running}\n", "Status:Error}\n", 1)),
                                    Docker(starts=False)])
def test_an_unhealthy_node_is_put_back(docker):
    (code, said), _ = go(docker)
    assert code == 1 and "put back" in said
    assert docker.containers["myst"]["Image"] == OLD
    assert "myst-previous" not in docker.containers
    assert ["docker", "start", "myst"] in docker.calls


@pytest.mark.parametrize(("key", "value"), [("Privileged", True), ("Devices", [{"PathOnHost": "/dev/net/tun"}])])
def test_a_setting_it_cannot_carry_leaves_the_node_alone(key, value):
    docker = Docker()
    docker.containers["myst"]["HostConfig"][key] = value
    (code, said), _ = go(docker)
    assert code == 1 and "left as it is" in said
    assert "myst" in docker.containers and not [c for c in docker.calls if c[1] in ("run", "rename")]
