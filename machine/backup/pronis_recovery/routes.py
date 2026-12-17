"""Owner-supplied local paths only. A server is a pre-paired private POSIX mount."""

import hashlib
import json
import os
import re
import shutil
import stat
from pathlib import Path

from . import desk
from .policy import require

REMOTE = {"nfs", "nfs4", "cifs", "fuse.sshfs", "sshfs"}
GIB = 1024 ** 3


class CapacityError(ValueError):
    """A destination or scratch filesystem has insufficient headroom."""


def capacity(path, gib):
    if shutil.disk_usage(path).free < gib * GIB:
        location = "scratch" if path == desk.root() else "destination"
        raise CapacityError(f"Insufficient {location} capacity.")


def volume(path):
    # Pin the kernel's mount source and filesystem, not the name of a mount point.
    candidates = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        parts = left.split()
        mount = Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), parts[4]))
        if path.is_relative_to(mount):
            kind, source = right.split()[:2]
            candidates.append((len(mount.parts), source, kind, parts[3]))
    _, source, kind, sub = max(candidates)
    # A bind mount changes its subtree but not its failure domain.
    return [desk.digest(os.statvfs(path).f_fsid), kind, path.stat().st_ino, desk.digest([source, sub])]


def clean(value):
    require(isinstance(value, str) and value.isprintable() and len(value) <= 4096)
    path = Path(value)
    require(path.is_absolute() and path.resolve(strict=True) == path and path != Path("/") and
            path != Path.home().resolve(), "Use absolute, dedicated paths without links.")
    return path


def preview(state, *, staged=False, primary_only=False, proposed=None) -> dict:
    require(desk.approved(state), "Review and accept the current plan in private first.")
    base = desk.root()
    file = base / "routes.json"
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
        if name == "second" and primary_only:
            # Keep comparing the entire route file; do not even stat a disconnected mount.
            pinned = state["deployment"]
            markers[name], keys[name] = pinned["markers"][name], pinned["keys"][name]
            continue
        path = clean(value)
        require(all(not (path.is_relative_to(other) or other.is_relative_to(path)) for other in paths),
                "Sources, destinations and private state must not overlap.")
        paths.append(path)
        marker = volume(path)
        markers[name] = marker
        if name not in names:
            home = Path.home().resolve()
            if path.is_relative_to(home):
                require(not any(part.startswith(".") for part in path.relative_to(home).parts),
                        "Do not back up private configuration. Use a curated handoff.")
            info = path.stat()
            sqlite = x["sets"][int(name) - 1]["method"] == "sqlite"
            require(info.st_uid == os.getuid() and not info.st_mode & 0o022 and
                    (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 if sqlite else path.is_dir()),
                    "Use owned, non-writable-by-others sources of the chosen type.")
            continue
        desk.private(path, True)
        require(all(marker[0] != v[0] for k, v in markers.items() if k != name),
                "Use independent volumes for the sources and each repository.")
        role = x["target"] if name == "primary" else x["second"]
        require((role in ("server", "remote", "provider")) == (marker[1] in REMOTE),
                "Storage type changed. Check the paired mount.")
        reserve = plan["capacity"] if name not in state.get("repos", {}) else max(1, x["churn"] * 2)
        capacity(path, reserve)
        key = base / (name + ".key")
        # Only a proposed, unsaved mapping may be inspected before generation.
        if proposed is not None and not os.path.lexists(key):
            require(not state.get("repos"), "Recover missing passwords from offline storage.")
            keys[name] = None
            continue
        desk.private(key)
        require(20 <= key.stat().st_size <= 1024, "Use an independent high-entropy repository password.")
        secret = key.read_bytes().strip()
        require(len(secret) >= 20 and b"\n" not in secret and b"\r" not in secret)
        keys[name] = hashlib.sha256(secret).hexdigest()
        require(len(set(keys.values())) == len(keys), "Use different repository passwords.")
    return dict(spec=spec, markers=markers, keys=keys, revision=state["revision"],
                policy=desk.digest(x), tool=binary().stat().st_ctime_ns)


def install(pin):
    """Installer takes an unpacked executable and an independently authenticated digest."""
    candidate = desk.root() / "restic.download"
    desk.private(candidate)
    require(candidate.stat().st_size <= 256 * 1024 ** 2)
    raw = candidate.read_bytes()
    require(raw and hashlib.sha256(raw).hexdigest() == pin, "Digest mismatch. Not installed.")
    dest = desk.root() / "restic"
    with dest.open("xb") as f:
        f.write(raw)
    with (desk.root() / "restic.sha256").open("x") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(pin)
    dest.chmod(0o700)


def binary():
    dest = desk.root() / "restic"
    if not os.path.lexists(dest):
        return Path("/usr/bin/restic")
    pin = dest.with_suffix(".sha256")
    desk.private(dest)
    desk.private(pin)
    require(hashlib.sha256(dest.read_bytes()).hexdigest() == pin.read_text(), "Tool changed.")
    return dest
