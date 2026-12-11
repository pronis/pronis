"""Job `myst-update`: keep the Mysterium node's Docker container on the newest image.

A container never updates itself: it runs the image it was created from until someone pulls a
newer one and recreates it. This job pulls the floating tag of the node's flavour
(`latest-alpine` for an `-alpine` image, `latest` otherwise); when the pulled image differs from
the one running, it recreates the container with the same settings, waits for the node's
services to report Running, and puts the old container back if they do not. The old container
is kept stopped as `<name>-previous` until the next update replaces it.

Only the settings this job knows how to carry over are accepted: restart policy, network mode,
added capabilities, named volumes and bind mounts, published ports, log options, extra
environment and the command. A container with anything else (devices, privileged mode, a
compose project) is left alone and the run fails with the reason, so nothing is recreated
with a setting silently dropped.

Off by default on every box (`background/jobs.toml`); the owner turns it on in the Background
panel. The container's name is `PRONIS_MYST_CONTAINER` (default `myst`), as for `myst.py`.
Exit 0: up to date, updated, or no node on this box. Exit 1: refused or rolled back.
"""

from __future__ import annotations

import json
from openjarvis.core.pronis import env as pronis_env
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

Run = Callable[[list[str]], "subprocess.CompletedProcess[str]"]

#: How long the new container gets to report its services Running before it is rolled back.
HEALTH_S = 180
_SERVICE = re.compile(r"Type:(\S+)\s+Status:([^\s}]+)")


def _real_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)


def container() -> str:
    return pronis_env("PRONIS_MYST_CONTAINER", "").strip() or "myst"


def target(image: str) -> str:
    """The floating tag of the same image and flavour: `repo:1.40.0-alpine` → `repo:latest-alpine`."""
    repo, _, tag = image.rpartition(":") if ":" in image.rsplit("/", 1)[-1] else (image, "", "latest")
    return f"{repo}:{'latest-alpine' if tag.endswith('-alpine') else 'latest'}"


def _inspect(run: Run, what: str) -> dict[str, Any] | None:
    done = run(["docker", "inspect", what])
    if done.returncode != 0:
        return None
    try:
        return json.loads(done.stdout)[0]
    except (ValueError, IndexError):
        return None


def run_args(info: dict[str, Any], image_env: list[str], image: str) -> list[str]:
    """`docker run` arguments that recreate `info` on `image`; ValueError names what cannot be carried."""
    host = info.get("HostConfig") or {}
    conf = info.get("Config") or {}
    if host.get("Privileged") or host.get("Devices"):
        raise ValueError("it uses privileged mode or devices")
    if any(k.startswith("com.docker.compose.") for k in conf.get("Labels") or {}):
        raise ValueError("docker compose manages it")
    args = ["docker", "run", "-d", "--name", info["Name"].lstrip("/")]
    policy = (host.get("RestartPolicy") or {}).get("Name") or "no"
    args += ["--restart", policy]
    if host.get("NetworkMode") and host["NetworkMode"] != "default":
        args += ["--network", host["NetworkMode"]]
    for cap in host.get("CapAdd") or []:
        args += ["--cap-add", cap]
    for m in info.get("Mounts") or []:
        source = m.get("Name") if m.get("Type") == "volume" else m.get("Source")
        if m.get("Type") not in ("volume", "bind") or not source:
            raise ValueError(f"a {m.get('Type')} mount cannot be carried over")
        args += ["-v", f"{source}:{m['Destination']}{'' if m.get('RW', True) else ':ro'}"]
    for port, binds in (host.get("PortBindings") or {}).items():
        for b in binds or []:
            ip = f"{b['HostIp']}:" if b.get("HostIp") else ""
            args += ["-p", f"{ip}{b.get('HostPort', '')}:{port}"]
    log = host.get("LogConfig") or {}
    if log.get("Type"):
        args += ["--log-driver", log["Type"]]
    for key, value in (log.get("Config") or {}).items():
        args += ["--log-opt", f"{key}={value}"]
    for pair in conf.get("Env") or []:
        if pair not in image_env:
            args += ["-e", pair]
    return [*args, image, *(conf.get("Cmd") or [])]


def healthy(run: Run, name: str, wait_s: float = HEALTH_S, poll_s: float = 5) -> bool:
    """The container runs, has not restarted, and every service it reported is Running."""
    deadline = time.monotonic() + wait_s
    while True:
        info = _inspect(run, name) or {}
        state = info.get("State") or {}
        if state.get("Running") and not info.get("RestartCount"):
            logs = run(["docker", "logs", name])
            seen = dict(_SERVICE.findall(re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "",
                                                (logs.stdout or "") + (logs.stderr or ""))))
            if seen and all(s == "Running" for s in seen.values()):
                return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_s)


def update(run: Run = _real_run, wait_s: float = HEALTH_S, poll_s: float = 5) -> tuple[int, str]:
    name = container()
    if not shutil.which("docker") and run is _real_run:
        return 0, "Docker is not installed: no node on this box."
    info = _inspect(run, name)
    if info is None:
        return 0, f"No container named {name}: no node on this box."
    image = target(str((info.get("Config") or {}).get("Image") or ""))
    pulled = run(["docker", "pull", "-q", image])
    if pulled.returncode != 0:
        return 1, f"Pull of {image} failed: {(pulled.stderr or '').strip()[:300]}"
    new = _inspect(run, image) or {}
    if new.get("Id") == info.get("Image"):
        return 0, f"{name} already runs the newest {image}."
    old = _inspect(run, str(info.get("Image"))) or {}
    try:
        args = run_args(info, (old.get("Config") or {}).get("Env") or [], image)
    except ValueError as why:
        return 1, f"{name} left as it is: {why}."
    previous = f"{name}-previous"
    run(["docker", "rm", "-f", previous])
    for step in (["docker", "rename", name, previous], ["docker", "stop", previous],
                 ["docker", "update", "--restart=no", previous]):
        if run(step).returncode != 0:
            return 1, f"{name} left as it is: `{' '.join(step)}` failed."
    started = run(args)
    if started.returncode == 0 and healthy(run, name, wait_s, poll_s):
        return 0, f"{name} updated to the newest {image}; the old one is kept stopped as {previous}."
    run(["docker", "rm", "-f", name])
    run(["docker", "rename", previous, name])
    run(["docker", "update", f"--restart={(info.get('HostConfig') or {}).get('RestartPolicy', {}).get('Name') or 'no'}", name])
    run(["docker", "start", name])
    return 1, f"The new {image} did not come up healthy; {name} was put back on its old image."


if __name__ == "__main__":
    code, said = update()
    print(said)
    sys.exit(code)
