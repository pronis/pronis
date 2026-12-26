"""Owner-supplied local paths only. A server is a pre-paired private POSIX mount."""

import contextlib
import hashlib
import ipaddress
import json
import os
import re
import shutil
import stat
from pathlib import Path

from . import capture, desk
from .policy import require

REMOTE = {"nfs", "nfs4", "cifs", "fuse.sshfs", "sshfs"}
GIB = 1024 ** 3


class CapacityError(ValueError):
    """A destination or scratch filesystem has insufficient headroom."""


def capacity(path, gib):
    if shutil.disk_usage(path).free < gib * GIB:
        location = "scratch" if path == desk.root() else "destination"
        raise CapacityError(f"Insufficient {location} capacity.")


def attributes(device):
    require(re.fullmatch(r"[0-9]+:[0-9]+", device), "Unknown block device.")
    try:
        values = (Path("/run/udev/data") / ("b" + device)).read_text().splitlines()
    except OSError:
        return {}
    return dict(v[2:].split("=", 1) for v in values if v.startswith("E:") and "=" in v)


def volume(path):
    # Device letters and superblock numbers change across boots. Only use them
    # to look up stable identifiers, never as evidence of independence.
    candidates = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        parts = left.split()
        mount = Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), parts[4]))
        if path.is_relative_to(mount):
            candidates.append((len(mount.parts), int(parts[0]), parts[2], parts[3], right.split()))
    _, _, device, sub, (kind, source, options) = max(candidates)
    if kind in REMOTE:
        address = next((v[5:] for v in options.split(",") if v.startswith("addr=")), "")
        require(address, "Cannot verify the paired server endpoint. Use NFS or SMB with a stable address.")
        ip = ipaddress.ip_address(address)
        require(not (ip.is_loopback or ip.is_unspecified or ip.is_multicast), "Use a separate server.")
        return [desk.digest(str(getattr(ip, "ipv4_mapped", None) or ip)), kind, desk.digest([source, sub])]
    if kind == "btrfs" and source.startswith("/dev/"):
        dev = Path(source).stat().st_rdev
        device = f"{os.major(dev)}:{os.minor(dev)}"
    props = attributes(device)
    uuid = props.get("ID_FS_UUID")
    # Mapper IDs name logical volumes, not independent pieces of hardware.
    seen = set()
    while props.get("DM_UUID"):
        children = list((Path("/sys/dev/block") / device / "slaves").iterdir())
        require(len(children) == 1 and device not in seen, "Cannot verify one underlying disk.")
        seen.add(device)
        device = (children[0] / "dev").read_text().strip()
        props = attributes(device)
    drive = props.get("ID_WWN") or props.get("ID_SERIAL")
    require(uuid and drive, "Cannot verify independent storage. Check disk UUID and hardware identity.")
    return [desk.digest(drive), kind, desk.digest(uuid), desk.digest(sub)]


def destination(path):
    info = path.lstat()
    require(path.resolve() == path and stat.S_ISDIR(info.st_mode), "Destination cannot use links.")
    marker = volume(path)
    if marker[1] in ("exfat", "vfat"):
        require(info.st_uid == os.getuid(), "Mount the removable disk under your login.")
    else:
        desk.private(path, True)
    return marker


@contextlib.contextmanager
def attached(path, marker):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        require(destination(path) == marker and os.path.samestat(os.fstat(fd), path.stat()),
                "Storage changed. Reconnect the original disk.")
        yield fd
    finally:
        os.close(fd)


def clean(value):
    require(isinstance(value, str) and value.isprintable() and len(value) <= 4096)
    path = Path(value)
    require(path.is_absolute() and path.resolve(strict=True) == path and path != Path("/") and
            path != Path.home().resolve(), "Use absolute, dedicated paths without links.")
    return path


def validate_source(path, method):
    info = path.stat()
    capture.curated(path.name, info)
    regular = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    require(regular if method == "sqlite" else stat.S_ISDIR(info.st_mode),
            "Use owner-controlled sources of the chosen type.")


def mapping(revision, initial=None):
    require(re.fullmatch(r"[a-f0-9]{32}", revision))
    revised = desk.root() / f"routes-{revision}.json"
    return revised if initial not in (None, revision) or os.path.lexists(revised) else desk.root() / "routes.json"


def preview(state, *, staged=False, primary_only=False, proposed=None, copy_only=False) -> dict:
    require(desk.approved(state), "Review and accept the current plan in private first.")
    base = desk.root()
    file = mapping(state["revision"], state.get("firstMapping"))
    if proposed is None:
        desk.private(file)
        spec = json.loads(file.read_bytes())
    else:
        spec = proposed
    plan, x = desk.report(state), state["answers"]
    names = ["primary", "second"][:plan["copies"]]
    require(isinstance(spec, dict) and spec.keys() == {"sources", *names})
    require(isinstance(spec["sources"], dict) and spec["sources"].keys() == set(map(str, plan["required"])),
            "Map exactly the required dataset numbers.")
    size = sum(x["sets"][i - 1]["gib"] for i in plan["required"])
    capacity(base, size * (1 if staged else 2) + 1)
    paths, markers, keys = [base], {}, {}
    for name, value in (spec["sources"] | {n: spec[n] for n in names}).items():
        if name not in names and (primary_only or copy_only):
            # Compare the complete spec. Check each source when actually captured,
            # never when copying an existing snapshot from its repository.
            markers[name] = state["deployment"]["markers"][name]
            continue
        if name == "second" and primary_only:
            # Keep comparing the entire route file; do not even stat a disconnected mount.
            pinned = state["deployment"]
            markers[name], keys[name] = pinned["markers"][name], pinned["keys"][name]
            continue
        path = clean(value)
        require(all(not (path.is_relative_to(other) or other.is_relative_to(path)) for other in paths),
                "Sources, destinations and private state must not overlap.")
        paths.append(path)
        marker = destination(path) if name in names else volume(path)
        markers[name] = marker
        if name not in names:
            home = Path.home().resolve()
            if path.is_relative_to(home):
                require(not any(part.startswith(".") for part in path.relative_to(home).parts),
                        "Keep private configuration out. Copy irreplaceable keys once, encrypted, beside primary.key.")
            validate_source(path, x["sets"][int(name) - 1]["method"])
            continue
        require(all(marker[0] != v[0] and (marker[1] in REMOTE or v[1] in REMOTE or marker[2] != v[2])
                    for k, v in markers.items() if k != name),
                "Use independent volumes for the sources and each repository.")
        role = x["target"] if name == "primary" else x["second"]
        require((role in ("server", "remote", "provider")) == (marker[1] in REMOTE),
                "Storage type changed. Check the paired mount.")
        enrolled = state.get("repos", {}).get(name)
        if enrolled and proposed is not None:
            require(enrolled["path"] == str(path / state["client"]) and
                    (state.get("legacy") or enrolled["marker"] == marker),
                    "Reconnect the original destination at its saved location.")
        reserve = 1 if enrolled else plan["capacity"]
        capacity(path, reserve)
        key = base / (name + ".key")
        # Only a proposed, unsaved mapping may be inspected before generation.
        if proposed is not None and not os.path.lexists(key):
            require(name not in state.get("repos", {}), "Recover missing passwords from offline storage.")
            keys[name] = None
            continue
        desk.private(key)
        require(20 <= key.stat().st_size <= 1024, "Use an independent high-entropy repository password.")
        secret = key.read_bytes().strip()
        require(len(secret) >= 20 and b"\n" not in secret and b"\r" not in secret)
        keys[name] = hashlib.sha256(secret).hexdigest()
        require(len(set(keys.values())) == len(keys), "Use different repository passwords.")
    return dict(spec=spec, markers=markers, keys=keys, revision=state["revision"],
                policy=desk.digest(x), tool=str(binary()))


def binary():
    path = Path("/usr/bin/restic")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
            and os.access(path, os.X_OK), "Ask an administrator to verify the distribution Restic package.")
    return path
