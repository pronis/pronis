"""Contract: the SearXNG container answers JSON on loopback and keeps no trace of a query.

SearXNG (`machine/install/install.sh`, D.100) is the one search backend of the
owner's engine, hai-research and, through the guest door, the people the owner
shares with. A search query is as private as a prompt, so the container runs with
`--log-driver none` and a settings file that turns the metrics and autocomplete
off. This test is the property, run against the live container: it sends a unique
probe query, requires JSON results back, then looks for the probe in every place
SearXNG or Docker could have written it: the container log, the journal, the
tracked settings directory, the box's own searxng config directory and the
container's writable paths.

It skips when Docker or the container is absent (the other box may have neither):
a skip says so; it never passes on nothing.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("searxng", "hai-searxng")  # the plain name first; the old one until R7 (D.195)
PORT = int(os.environ.get("PRONIS_SEARXNG_PORT", "18711"))
URL = f"http://127.0.0.1:{PORT}"
# Where a file that held a query could sit on the host: the tracked settings and the
# box's own directory (the secret's env file lives there).
HOST_DIRS = (ROOT / "machine" / "install" / "searxng", Path.home() / ".config" / "pronis" / "searxng")
# Writable paths inside the image: logs, the cache the favicons use, temp files.
CONTAINER_DIRS = ("/var/log", "/var/cache/searxng", "/etc/searxng", "/tmp", "/run", "/home")


def _docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60)


def running_name(ask=_docker) -> str | None:
    """The running SearXNG container: the plain name first, the old one second, none when neither runs."""
    for name in NAMES:
        state = ask("inspect", "-f", "{{.State.Running}}", name)
        if state.returncode == 0 and state.stdout.strip() == "true":
            return name
    return None


@pytest.fixture(scope="module")
def container() -> str:
    if not shutil.which("docker"):
        pytest.skip("docker is not installed on this box, so SearXNG does not run here")
    name = running_name()
    if name is None:
        pytest.skip(f"no running container {' or '.join(NAMES)}: run machine/install/install.sh")
    return name


def _search(q: str) -> dict:
    with urllib.request.urlopen(f"{URL}/search?format=json&q={urllib.parse.quote(q)}", timeout=60) as r:
        assert r.status == 200
        return json.load(r)


def _journal_since(stamp: str) -> list[str]:
    """Every journal this user can read, from `stamp` on; at least one must answer."""
    out = []
    for scope in (["--user"], []):
        got = subprocess.run(
            ["journalctl", *scope, "--no-pager", "--since", stamp],
            capture_output=True, text=True, timeout=60,
        )
        if got.returncode == 0:
            out.append(got.stdout)
    assert out, "journalctl answered for neither the user nor the system journal"
    return out


def test_a_loopback_query_returns_json_and_no_log_holds_it(container) -> None:
    assert _search("wikipedia")["results"], "a plain query returned no results"

    probe = f"haiprobe{uuid.uuid4().hex}"
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 2))
    answer = _search(probe)
    assert answer["query"] == probe and "results" in answer
    time.sleep(2)  # a buffered writer would have flushed by now

    leaks: list[str] = []
    logs = _docker("logs", container)
    # `--log-driver none` makes `docker logs` refuse; any other answer must not hold the probe.
    if probe in logs.stdout + logs.stderr:
        leaks.append("docker logs")
    for i, text in enumerate(_journal_since(stamp)):
        if probe in text:
            leaks.append(f"journal #{i}")
    for directory in HOST_DIRS:
        for path in (p for p in directory.rglob("*") if p.is_file()):
            if probe.encode() in path.read_bytes():
                leaks.append(str(path))
    inside = _docker(
        "exec", "-e", f"PROBE={probe}", container, "sh", "-c",
        f'grep -rlsF -- "$PROBE" {" ".join(CONTAINER_DIRS)} 2>/dev/null; true',
    )
    assert inside.returncode == 0, inside.stderr
    leaks += [f"in container: {p}" for p in inside.stdout.split()]
    assert not leaks, f"the probe query was written to: {leaks}"


def test_the_container_logs_nothing_and_listens_on_loopback_only(container) -> None:
    info = json.loads(_docker("inspect", container).stdout)[0]
    assert info["HostConfig"]["LogConfig"]["Type"] == "none"
    bindings = info["HostConfig"]["PortBindings"]
    assert bindings, "the container publishes no port"
    assert [b["HostIp"] for hosts in bindings.values() for b in hosts] == ["127.0.0.1"]


@pytest.mark.parametrize("running, expected", [
    ({"searxng"}, "searxng"), ({"hai-searxng"}, "hai-searxng"), ({"searxng", "hai-searxng"}, "searxng"), (set(), None),
])
def test_the_reader_finds_the_container_under_the_new_name_the_old_one_or_neither(running, expected) -> None:
    def ask(*args: str) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(args, 0 if args[-1] in running else 1, stdout="true\n" if args[-1] in running else "")
    assert running_name(ask) == expected
