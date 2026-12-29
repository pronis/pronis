"""Job `myst-update`: move the Mysterium node's Docker container to a reviewed new release.

A container never updates itself, and a floating tag installs a release minutes after it is
published. So this job installs an exact version, and only after `release_gate.py` cleared it:
the newest GitHub release of `mysteriumnetwork/node` that is newer than the node's own version
(`docker exec <name> myst version`), not a draft or prerelease, and at least a day old
(`PRONIS_MYST_SOAK_HOURS`). The job's `min_interval` (a day) keeps installs to one a day,
since Mysterium can publish two releases the same day and each install drops live sessions. A model reviews each such version once for security,
with web search (the tier the job's model picker names); on INSTALL the job pulls `<repo>:<version>` in the flavour the container runs
(`-alpine` stays `-alpine`), recreates the container with the same settings, waits for the
node's services to report Running, and puts the old container back if they do not. The old
container is kept stopped as `<name>-previous` until the next update replaces it and deletes its image. On HOLD
nothing changes: the reasons go to the job's report and the owner may override with
`python background/release_gate.py allow myst <version>`. A version that rolled back is held too.

`--check` is the job's change check (`change_check` in `background/jobs.toml`): no pull and no
model, exit 0 when a candidate exists that is not held, 3 when there is nothing to do.

Only the settings this job knows how to carry over are accepted: restart policy, network mode,
added capabilities, named volumes and bind mounts, published ports, log options, extra
environment and the command. A container with anything else (devices, privileged mode, a
compose project) is left alone and the run fails with the reason, so nothing is recreated
with a setting silently dropped.

Off by default on every box (`background/jobs.toml`); the owner turns it on in the Background
panel. The container's name is `PRONIS_MYST_CONTAINER` (default `myst`), as for `myst.py`.
Exit 0: up to date, updated, held, or no node on this box. Exit 1: refused, rolled back, or
the version or GitHub could not be read.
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
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import release_gate  # noqa: E402

Run = Callable[[list[str]], "subprocess.CompletedProcess[str]"]

#: How long the new container gets to report its services Running before it is rolled back.
HEALTH_S = 180
REPO = "mysteriumnetwork/node"
GATE = "myst"
SOAK_HOURS = 24.0
_SERVICE = re.compile(r"Type:(\S+)\s+Status:([^\s}]+)")


def _real_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)


def container() -> str:
    return pronis_env("PRONIS_MYST_CONTAINER", "").strip() or "myst"


def soak_hours() -> float:
    try:
        return float(pronis_env("PRONIS_MYST_SOAK_HOURS", "") or SOAK_HOURS)
    except ValueError:
        return SOAK_HOURS


def image_for(image: str, version: str) -> str:
    """The exact tag of the same image and flavour: `repo:latest-alpine` → `repo:1.42.0-alpine`.

    A digest-only or untagged image names no flavour, so it gets the plain tag (what `latest` is)."""
    name = image.split("@", 1)[0]
    repo, tag = (name.rsplit(":", 1) if ":" in name.rsplit("/", 1)[-1] else (name, ""))
    return f"{repo}:{version}{'-alpine' if tag.endswith('-alpine') else ''}"


def _report(text: str) -> None:
    path = pronis_env("PRONIS_JOB_REPORT")
    if path:
        Path(path).write_text(text, encoding="utf-8")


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


def _node(run: Run) -> tuple[dict[str, Any] | None, str, str]:
    """(container info, running version, why not): info is None when this box has no node."""
    name = container()
    if not shutil.which("docker") and run is _real_run:
        return None, "", "Docker is not installed: no node on this box."
    info = _inspect(run, name)
    if info is None:
        return None, "", f"No container named {name}: no node on this box."
    done = run(["docker", "exec", name, "myst", "version"])
    found = re.search(r"Version:\s*(\S+)", done.stdout or "") if done.returncode == 0 else None
    return info, found.group(1) if found else "", "" if found else f"Could not read the version {name} runs."


def check(run: Run = _real_run, *, fetch=release_gate._fetch, now=release_gate._now) -> tuple[int, str]:
    """The change check: 0 when a release waits that is not held, 3 when nothing does, 1 when unknown."""
    info, version, why = _node(run)
    if info is None:
        return 3, why
    if not version:
        return 1, why
    try:
        release, reason = release_gate.candidate(REPO, version, soak_hours(), fetch=fetch, now=now)
        if release is None:
            return 3, reason
        known = release_gate.verdict_of(GATE, release["tag_name"], now=now)
    except release_gate.GateError as err:
        return 1, str(err)
    if known and known["verdict"] != "INSTALL":
        return 3, f"{release['tag_name']} is held: {known['reasons']}"
    return 0, reason


def update(run: Run = _real_run, wait_s: float = HEALTH_S, poll_s: float = 5, *,
           fetch=release_gate._fetch, now=release_gate._now, run_model=release_gate._model) -> tuple[int, str]:
    name = container()
    info, version, why = _node(run)
    if info is None:
        return 0, why
    if not version:
        return 1, why
    try:
        release, reason = release_gate.candidate(REPO, version, soak_hours(), fetch=fetch, now=now)
        if release is None:
            return 0, f"{name} runs {version}. {reason}"
        verdict = release_gate.review(GATE, REPO, version, release, fetch=fetch, run_model=run_model, now=now)
    except release_gate.GateError as err:
        return 1, str(err)
    tag = release["tag_name"]
    if verdict["verdict"] != "INSTALL":
        said = (f"{name} stays on {version}: {tag} is held back. {verdict['reasons']}\n"
                f"To install it anyway: python background/release_gate.py allow {GATE} {tag}")
        _report(said)
        return 0, said
    image = image_for(str((info.get("Config") or {}).get("Image") or ""), tag.removeprefix("v"))
    pulled = run(["docker", "pull", "-q", image])
    if pulled.returncode != 0:
        return 1, f"Pull of {image} failed: {(pulled.stderr or '').strip()[:300]}"
    new = _inspect(run, image) or {}
    if new.get("Id") == info.get("Image"):
        return 0, f"{name} already runs {image}."
    old = _inspect(run, str(info.get("Image"))) or {}
    try:
        args = run_args(info, (old.get("Config") or {}).get("Env") or [], image)
    except ValueError as why:
        return 1, f"{name} left as it is: {why}."
    previous = f"{name}-previous"
    older = str((_inspect(run, previous) or {}).get("Image") or "")
    run(["docker", "rm", "-f", previous])
    if older and older not in (info.get("Image"), new.get("Id")):
        # Each update would otherwise leave one more ~100 MB image behind; docker refuses one still in use.
        run(["docker", "image", "rm", older])
    for step in (["docker", "rename", name, previous], ["docker", "stop", previous],
                 ["docker", "update", "--restart=no", previous]):
        if run(step).returncode != 0:
            return 1, f"{name} left as it is: `{' '.join(step)}` failed."
    started = run(args)
    if started.returncode == 0 and healthy(run, name, wait_s, poll_s):
        said = f"{name} updated from {version} to {image}; the old one is kept stopped as {previous}."
        _report(said)
        return 0, said
    run(["docker", "rm", "-f", name])
    run(["docker", "rename", previous, name])
    run(["docker", "update", f"--restart={(info.get('HostConfig') or {}).get('RestartPolicy', {}).get('Name') or 'no'}", name])
    run(["docker", "start", name])
    # Held, so the change check does not try the same release again on every pass.
    release_gate.record(GATE, tag, "HOLD", "installed, but the node did not come up healthy and was rolled back", now=now)
    said = (f"{image} did not come up healthy; {name} was put back on {version}. "
            f"{tag} is held: python background/release_gate.py allow {GATE} {tag} to try again.")
    _report(said)
    return 1, said


if __name__ == "__main__":
    code, said = check() if "--check" in sys.argv[1:] else update()
    print(said)
    sys.exit(code)
